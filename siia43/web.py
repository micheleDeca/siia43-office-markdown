"""Pagina web per provare tutta la pipeline: si caricano dei file, o si indica una cartella, si lancia la
conversione vera e si guarda cosa succede, file per file.

Uso:  python -m siia43.web [--host 127.0.0.1] [--port 8780] [--cartella ~/.cache/siia43-web]

Ogni prova è una cartella di ingresso e una di uscita. La conversione la fa la riga di comando
(python -m siia43.cli run) in un processo a parte, come la si lancerebbe a mano: scansione, registro,
worker, router, LibreOffice e riserve sono quelli veri. La pagina legge il registro (in sola lettura:
è in WAL, non disturba chi scrive), il log e i Markdown, e mostra:
  - i conteggi per stato in diretta e le ultime righe della riga di comando;
  - per ogni file: tipo, stato, convertitore, tempo, memoria, errori, i tentativi presi dal log, il
    Markdown (reso e come testo) e, per i fogli di calcolo, le celle originali;
  - per ogni file, le sue immagini con il tipo e la trascrizione;
  - il resoconto.
La lettura delle immagini (python -m siia43.cli images) si lancia da qui se c'è un ambiente con le GPU, indicato
nella variabile SIIA43_GPU_PYTHON.
La conversione si può fermare come con Ctrl-C, interrompere di colpo come con kill -9, e riprendere:
è il modo più rapido per vedere la ripresa.

I file caricati sono dati non fidati: li apre solo la pipeline, e per mostrare le celle dei fogli
calamine, in un processo a parte con tempo e memoria limitati. Il Markdown si mostra senza HTML.
Si entra solo con il codice d'accesso del link stampato all'avvio, che resta lo stesso tra un avvio e
l'altro (nella cartella delle prove, file "codice").
"""
import argparse
import io
import json
import os
import re
import resource
import secrets
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import time
import zipfile
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PurePosixPath
from urllib.parse import parse_qs, quote, urlparse

from markdown_it import MarkdownIt

from siia43.cli import GPU_PYTHON, STATE, gpu_python
from siia43.pipeline import image_queue
from siia43.pipeline import report as report_module
from siia43.pipeline.registry import STATUSES

ROOT = Path(__file__).resolve().parents[1]           # la cartella che contiene il pacchetto
MAX_UPLOAD = 512 * 2**20                             # un file caricato
MAX_SHOWN = 2 * 2**20                                # quanto Markdown si mostra nella pagina
SHEETS = {"xlsx", "xls", "ods", "xlsb"}
COLUMNS = ("id", "path", "kind", "status", "tool", "output", "seconds", "peak_mb", "error_class", "error",
           "attempt", "interrupts", "primary_id", "size")
_MD = MarkdownIt("commonmark", {"html": False}).enable("table")
_ID = re.compile(r"\d{3,6}")
_MODEL = re.compile(r"[\w.-]+/[\w.-]+")               # un nome di Hugging Face
_COMMENT = re.compile(r"^<!--.*?-->[ \t]*$", re.M)      # i segni che la pipeline lascia per le macchine: resi non si vedono
_MD_IMAGE = re.compile(r"(?:\.\./)*" + image_queue.IMAGES_DIR + r"/([0-9a-f]{64})\.(\w{2,5})")
_IMAGE_SRC = re.compile(r'src="(?:\.\./)*' + image_queue.IMAGES_DIR + r'/([0-9a-f]{64}\.\w{2,5})"')
IMAGE_TYPES = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "bmp": "image/bmp", "webp": "image/webp"}

# Le celle di un foglio, lette in un processo a parte: il file non è fidato e calamine può andare in panico.
_CELLS = r"""
import datetime, json, sys
from python_calamine import CalamineWorkbook
ROWS, COLS, SHEETS = 200, 40, 30

def text(v):
    if v is None or v == "":
        return ""
    if isinstance(v, bool):
        return "VERO" if v else "FALSO"
    if isinstance(v, float):
        return f"{v:.15g}"
    if isinstance(v, (datetime.datetime, datetime.date, datetime.time)):
        return v.isoformat()
    return str(v)

wb = CalamineWorkbook.from_path(sys.argv[1])
out = []
for name in wb.sheet_names[:SHEETS]:
    sheet = wb.get_sheet_by_name(name)
    start = sheet.start or (0, 0)
    rows = []
    for i, row in enumerate(sheet.iter_rows()):          # righe da 1, colonne dalla prima usata
        if i >= ROWS:
            break
        rows.append([text(v) for v in row[:COLS]])
    out.append({"nome": name, "prima_colonna": start[1], "righe": rows,
                "altezza": (sheet.end or (-1, 0))[0] + 1, "larghezza": sheet.width,
                "unite": [[list(a), list(b)] for a, b in (sheet.merged_cell_ranges or [])][:500]})
print(json.dumps(out, ensure_ascii=False))
"""


class Errore(Exception):
    """Un errore da mostrare a chi usa la pagina, con il suo codice HTTP."""

    def __init__(self, message: str, status: HTTPStatus = HTTPStatus.BAD_REQUEST):
        super().__init__(message)
        self.status = status


def relative(path: str) -> PurePosixPath:
    """Il percorso di un file caricato, dentro la cartella di ingresso: niente "..", niente percorsi assoluti."""
    parts = [p for p in path.replace("\\", "/").split("/") if p not in ("", ".")]
    if not parts or path.startswith("/") or ".." in parts or len(parts) > 12 or any("\0" in p for p in parts):
        raise Errore(f"percorso non valido: {path!r}")
    if parts[0] == STATE:
        raise Errore(f"{STATE} è il nome della cartella di stato")
    return PurePosixPath(*parts)


def render(markdown: str, images: str = "") -> str:
    """Il Markdown in HTML. images: l'indirizzo da cui la pagina prende le immagini, che nel file sono relative."""
    html = _MD.render(_COMMENT.sub("", markdown))
    return _IMAGE_SRC.sub(lambda m: f'src="{images}/{m[1]}" loading="lazy"', html) if images else html


def _alive_cli(pid: int) -> bool:
    try:
        return b"siia43.cli" in Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return False


def _tail(path: Path, lines: int = 40) -> list[str]:
    if not path.exists():
        return []
    with open(path, "rb") as f:
        f.seek(max(0, f.seek(0, os.SEEK_END) - 64 * 1024))
        return f.read().decode("utf-8", "replace").splitlines()[-lines:]


class Prove:
    """Le prove: una cartella ciascuna, con prova.json, l'ingresso e l'uscita (o i percorsi di cartelle già sul disco)."""

    def __init__(self, base: Path):
        self.base = base
        (base / "prove").mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._processes: dict[str, subprocess.Popen] = {}

    # --- le prove ---

    def _dir(self, pid: str) -> Path:
        folder = self.base / "prove" / pid
        if not _ID.fullmatch(pid) or not (folder / "prova.json").exists():
            raise Errore("prova inesistente", HTTPStatus.NOT_FOUND)
        return folder

    def info(self, pid: str) -> dict:
        return json.loads((self._dir(pid) / "prova.json").read_text(encoding="utf-8"))

    def create(self, name: str, input_dir: str | None = None, output_dir: str | None = None) -> dict:
        with self._lock:
            numbers = [int(d.name) for d in (self.base / "prove").iterdir() if _ID.fullmatch(d.name)]
            pid = f"{max(numbers, default=0) + 1:03}"
            folder = self.base / "prove" / pid
            if input_dir:
                source = Path(input_dir).expanduser().absolute()
                if not source.is_dir():
                    raise Errore(f"la cartella {source} non esiste")
                target = Path(output_dir).expanduser().absolute() if output_dir else folder / "uscita"
                if target == source or target.is_relative_to(source):
                    raise Errore("la cartella di uscita non può stare dentro quella di ingresso")
                uploaded = False
            else:
                source, target, uploaded = folder / "ingresso", folder / "uscita", True
            folder.mkdir()
            if uploaded:
                source.mkdir()
            info = {"id": pid, "nome": name.strip()[:120] or f"Prova {pid}", "ingresso": str(source),
                    "uscita": str(target), "caricati": uploaded, "creata": time.time()}
            (folder / "prova.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
            return info

    def delete(self, pid: str) -> None:
        """Toglie la prova dall'elenco. Le cartelle di chi ha indicato un percorso sul disco non si toccano."""
        folder = self._dir(pid)
        if self.running(pid):
            raise Errore("la conversione è in corso: prima fermala", HTTPStatus.CONFLICT)
        shutil.rmtree(folder)

    def upload(self, pid: str, path: str, body, length: int) -> dict:
        info = self.info(pid)
        if not info["caricati"]:
            raise Errore("in questa prova l'ingresso è una cartella sul disco")
        if length > MAX_UPLOAD:
            raise Errore(f"file troppo grande (massimo {MAX_UPLOAD // 2**20} MB)", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        if self.running(pid):
            raise Errore("la conversione è in corso: aggiungi i file dopo", HTTPStatus.CONFLICT)
        target = Path(info["ingresso"]) / relative(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name(f".{target.name}.caricamento")
        left = length
        with open(part, "wb") as f:
            while left:
                chunk = body.read(min(left, 1 << 20))
                if not chunk:
                    break
                f.write(chunk)
                left -= len(chunk)
        if left:
            part.unlink(missing_ok=True)
            raise Errore("caricamento interrotto")
        os.replace(part, target)
        return {"percorso": str(relative(path)), "byte": length}

    # --- la riga di comando ---

    def _state(self, info: dict) -> Path:
        return Path(info["uscita"]) / STATE

    def _cli_pid(self, pid: str) -> int | None:
        """Il processo della riga di comando che lavora su questa prova: lanciato da qui o da una shell."""
        process = self._processes.get(pid)
        if process is not None and process.poll() is None:
            return process.pid
        try:
            other = int((self._state(self.info(pid)) / "lock").read_text().strip())
        except (OSError, ValueError):
            return None
        return other if _alive_cli(other) else None

    def running(self, pid: str) -> bool:
        return self._cli_pid(pid) is not None

    def start(self, pid: str, workers: int, limit: int | None) -> None:
        info = self.info(pid)
        self._launch(pid, ["run", info["ingresso"], info["uscita"],
                           "--workers", str(max(1, min(workers, os.cpu_count() or 1))),
                           *(["--limit", str(limit)] if limit else [])])

    def read_images(self, pid: str, model: str | None = None, gpu: str = "0", limit: int | None = None) -> None:
        """La fase immagini, sulle immagini trovate dalla conversione."""
        info = self.info(pid)
        if gpu_python() is None:
            raise Errore(f"qui non c'è un ambiente con le GPU: va indicato all'avvio nella variabile {GPU_PYTHON}")
        if not (self._state(info) / "registry.sqlite").exists():
            raise Errore("prima serve la conversione")
        self._launch(pid, ["images", info["uscita"], "--gpu", gpu, *(["--model", model] if model else []),
                           *(["--limit", str(limit)] if limit else [])])

    def _launch(self, pid: str, arguments: list[str]) -> None:
        with self._lock:
            if self.running(pid):
                raise Errore("c'è già un comando in corso su questa prova", HTTPStatus.CONFLICT)
            command = [sys.executable, "-m", "siia43.cli", *arguments]
            log = open(self._dir(pid) / "comandi.log", "a", encoding="utf-8")
            log.write(f"\n$ python {' '.join(command[1:])}\n")
            log.flush()
            process = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                       env={**os.environ, "PYTHONUNBUFFERED": "1"}, start_new_session=True)
            log.close()
            self._processes[pid] = process

        def wait() -> None:
            code = process.wait()
            with open(self._dir(pid) / "comandi.log", "a", encoding="utf-8") as f:
                f.write(f"[uscita {code}{' (ucciso)' if code == -signal.SIGKILL else ''}]\n")
        threading.Thread(target=wait, daemon=True).start()

    def send(self, pid: str, number: int) -> None:
        """SIGINT: come Ctrl-C (il secondo interrompe subito). SIGKILL: come kill -9; i worker muoiono con lei."""
        cli = self._cli_pid(pid)
        if cli is None:
            raise Errore("nessuna conversione in corso", HTTPStatus.CONFLICT)
        os.kill(cli, number)

    # --- cosa si legge ---

    def _db(self, info: dict) -> sqlite3.Connection | None:
        path = self._state(info) / "registry.sqlite"
        if not path.exists():
            return None
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        db.row_factory = sqlite3.Row
        return db

    def status(self, pid: str) -> dict:
        info = self.info(pid)
        counts, kinds, runs, images = dict.fromkeys(STATUSES, 0), {}, [], {"images": 0}
        db = self._db(info)
        if db is not None:
            with db:
                counts.update(dict(db.execute("SELECT status, COUNT(*) FROM files GROUP BY status").fetchall()))
                for kind, status, n in db.execute("SELECT COALESCE(kind, '-'), status, COUNT(*) FROM files "
                                                  "WHERE status != 'skipped' GROUP BY 1, 2"):
                    kinds.setdefault(kind, {})[status] = n
                runs = [dict(r) for r in db.execute("SELECT id, started, ended, stopped FROM runs ORDER BY id DESC LIMIT 8")]
                images = image_queue.summary(db)
            db.close()
        files = 0
        if info["caricati"]:
            files = sum(1 for p in Path(info["ingresso"]).rglob("*") if p.is_file() and not p.name.startswith("."))
        return {**info, "in_corso": self.running(pid), "conteggi": counts, "tipi": kinds, "esecuzioni": runs,
                "file_caricati": files, "righe": _tail(self._dir(pid) / "comandi.log"),
                "resoconto": (self._state(info) / "report.md").exists(), "immagini": images,
                "gpu": gpu_python() is not None}

    def files(self, pid: str, status: str | None, query: str | None, offset: int = 0, limit: int = 300) -> dict:
        db = self._db(self.info(pid))
        if db is None:
            return {"file": [], "totale": 0}
        where, args = [], []
        if status:
            where.append("status = ?")
            args.append(status)
        if query:
            where.append("path LIKE ? ESCAPE '\\'")
            args.append("%" + re.sub(r"([\\%_])", r"\\\1", query) + "%")
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        with db:
            total = db.execute(f"SELECT COUNT(*) FROM files{clause}", args).fetchone()[0]
            rows = db.execute(f"SELECT {', '.join(COLUMNS)} FROM files{clause} ORDER BY path LIMIT ? OFFSET ?",
                              [*args, limit, offset]).fetchall()
        db.close()
        return {"file": [dict(r) for r in rows], "totale": total}

    def _row(self, pid: str, fid: int) -> tuple[dict, dict]:
        info = self.info(pid)
        db = self._db(info)
        row = None
        if db is not None:
            with db:
                row = db.execute(f"SELECT {', '.join(COLUMNS)} FROM files WHERE id = ?", (fid,)).fetchone()
            db.close()
        if row is None:
            raise Errore("file inesistente", HTTPStatus.NOT_FOUND)
        return info, dict(row)

    def _markdown_path(self, info: dict, row: dict) -> Path | None:
        if not row["output"]:
            return None
        root = Path(info["uscita"]).resolve()
        path = (root / row["output"]).resolve()
        return path if path.is_relative_to(root) and path.is_file() else None

    def detail(self, pid: str, fid: int) -> dict:
        info, row = self._row(pid, fid)
        markdown, cut = None, False
        path = self._markdown_path(info, row)
        if path is not None:
            with open(path, encoding="utf-8", errors="replace") as f:
                markdown = f.read(MAX_SHOWN + 1)
            cut = len(markdown) > MAX_SHOWN
            markdown = markdown[:MAX_SHOWN]
        primary = None
        if row["primary_id"]:
            primary = self._row(pid, row["primary_id"])[1]["path"]
        html = render(markdown, f"/api/prove/{pid}/immagine") if markdown is not None else None
        return {**row, "markdown": markdown, "html": html, "immagini": self.images(info, fid),
                "tagliato": cut, "originale_di": primary, "tentativi": self.attempts(info, row["path"]),
                "foglio": row["kind"] in SHEETS}

    def images(self, info: dict, fid: int, most: int = 300) -> list[dict]:
        """Le immagini di un file, nell'ordine in cui la conversione le ha trovate."""
        db = self._db(info)
        with db:
            rows = [] if not image_queue.has_tables(db) else [dict(r) for r in db.execute(
                "SELECT i.sha256 || '.' || i.ext AS nome, i.ext, width, height, status, kind, text, model, seconds,"
                " ocr_agreement, attempt, error_class, error,"
                " (SELECT COUNT(*) FROM file_images x WHERE x.sha256 = i.sha256) AS usi"
                " FROM file_images l JOIN images i ON i.sha256 = l.sha256 WHERE l.file_id = ? ORDER BY l.position LIMIT ?",
                (fid, most))]
        db.close()
        folder = Path(info["uscita"]) / image_queue.IMAGES_DIR
        for r in rows:                                   # EMF, WMF e TIFF il browser non li sa mostrare
            r["visibile"] = r["ext"] in IMAGE_TYPES or (folder / f"{r['nome'].split('.')[0]}.png").is_file()
        return rows

    def image_file(self, pid: str, name: str) -> tuple[str, bytes]:
        """(tipo, byte) di un'immagine; dei disegni EMF e WMF il PNG fatto dalla fase immagini, se c'è già."""
        folder = Path(self.info(pid)["uscita"]) / image_queue.IMAGES_DIR
        sha, _, ext = name.partition(".")
        path = folder / (f"{sha}.{ext}" if ext in IMAGE_TYPES else f"{sha}.png")
        if path.is_symlink() or not path.is_file():
            raise Errore("immagine non disponibile", HTTPStatus.NOT_FOUND)
        return IMAGE_TYPES[path.suffix[1:]], path.read_bytes()

    def attempts(self, info: dict, path: str, most: int = 60) -> list[dict]:
        """Tentativi ed esiti di un file, dal log: quale convertitore, com'è andata, quanto ci ha messo."""
        log = self._state(info) / "log.jsonl"
        if not log.exists():
            return []
        needle = json.dumps(path, ensure_ascii=False)
        found = []
        with open(log, encoding="utf-8", errors="replace") as f:
            for line in f:
                if needle not in line:
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if event.get("path") == path and event.get("event") in ("attempt", "outcome"):
                    found.append({k: event.get(k) for k in ("event", "time", "tool", "kind", "to_kind", "status",
                                                            "seconds", "peak_mb", "ratio", "warnings", "error_class",
                                                            "error", "job_attempt")})
        return found[-most:]

    def markdown_file(self, pid: str, fid: int) -> tuple[str, bytes, str]:
        """(nome, byte, tipo) da scaricare: il Markdown da solo, o uno zip con le sue immagini se ne ha.

        Nello zip i link puntano a immagini/<impronta>.<ext>, accanto al Markdown; degli EMF e WMF c'è il PNG
        fatto dalla fase immagini, se c'è, perché i programmi che mostrano il Markdown non leggono i vettoriali.
        """
        info, row = self._row(pid, fid)
        path = self._markdown_path(info, row)
        if path is None:
            raise Errore("questo file non ha un Markdown", HTTPStatus.NOT_FOUND)
        text = path.read_text(encoding="utf-8")
        folder = Path(info["uscita"]) / image_queue.IMAGES_DIR
        files: dict[str, Path] = {}

        def relink(m: re.Match) -> str:
            sha, ext = m[1], m[2]
            if ext in ("emf", "wmf") and (folder / f"{sha}.png").is_file():
                ext = "png"
            source = folder / f"{sha}.{ext}"
            if not source.is_file() or source.is_symlink():
                return m[0]
            files[f"{sha}.{ext}"] = source
            return f"immagini/{sha}.{ext}"

        text = _MD_IMAGE.sub(relink, text)
        if not files:
            return path.name, path.read_bytes(), "text/markdown; charset=utf-8"
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(path.name, text)
            for name, source in sorted(files.items()):
                z.write(source, f"immagini/{name}", compress_type=zipfile.ZIP_STORED)   # già compresse
        return path.name.removesuffix(".md") + ".zip", buffer.getvalue(), "application/zip"

    def cells(self, pid: str, fid: int) -> list[dict]:
        info, row = self._row(pid, fid)
        if row["kind"] not in SHEETS:
            raise Errore("non è un foglio di calcolo")
        source = Path(info["ingresso"]) / row["path"]

        def limits() -> None:
            resource.setrlimit(resource.RLIMIT_AS, (3 * 2**30, 3 * 2**30))
        try:
            done = subprocess.run([sys.executable, "-I", "-c", _CELLS, str(source)], capture_output=True, text=True,
                                  timeout=60, preexec_fn=limits, cwd=self.base)
        except subprocess.TimeoutExpired:
            raise Errore("lettura delle celle troppo lunga (oltre 60 s)") from None
        if done.returncode:
            last = (done.stderr.strip().splitlines() or ["errore"])[-1]
            raise Errore(f"calamine non legge il file: {last[:300]}")
        return json.loads(done.stdout)

    def report(self, pid: str, rebuild: bool = False) -> dict:
        info = self.info(pid)
        state = self._state(info)
        if rebuild:
            if not (state / "registry.sqlite").exists():
                raise Errore("la prova non è ancora partita")
            report_module.write(state / "registry.sqlite", state)
        path = state / "report.md"
        if not path.exists():
            raise Errore("nessun resoconto: si scrive alla fine di ogni conversione", HTTPStatus.NOT_FOUND)
        text = path.read_text(encoding="utf-8", errors="replace")
        return {"markdown": text, "html": render(text)}

    def overview(self) -> list[dict]:
        out = []
        for folder in sorted((self.base / "prove").iterdir(), reverse=True):
            if not (_ID.fullmatch(folder.name) and (folder / "prova.json").exists()):
                continue
            info = self.info(folder.name)
            counts = {}
            db = self._db(info)
            if db is not None:
                try:
                    with db:
                        counts = dict(db.execute("SELECT status, COUNT(*) FROM files GROUP BY status").fetchall())
                except sqlite3.Error:
                    pass
                db.close()
            out.append({**info, "in_corso": self.running(folder.name), "conteggi": counts})
        return out


def token(base: Path) -> str:
    path = base / "codice"
    if path.exists():
        return path.read_text().strip()
    value = secrets.token_urlsafe(18)
    path.write_text(value)
    path.chmod(0o600)
    return value


def make_handler(prove: Prove, code: str, page: bytes, hosts: set[str]):
    routes = re.compile(r"/api/prove(?:/(\d+)(?:/(carica|avvia|immagini|ferma|uccidi|resoconto|file)(?:/(\d+)(?:/(celle|md))?)?)?)?")
    image_route = re.compile(r"/api/prove/(\d+)/immagine/([0-9a-f]{64}\.\w{2,5})")

    class Handler(BaseHTTPRequestHandler):
        server_version = "siia43"
        protocol_version = "HTTP/1.1"

        def log_message(self, *_):
            pass

        def _send(self, status: int, body: bytes, kind: str, headers: dict | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'unsafe-inline'; "
                             "style-src 'unsafe-inline'; img-src 'self' data:")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, value, status: int = 200) -> None:
            self._send(status, json.dumps(value, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def _allowed(self) -> bool:
            if self.headers.get("Host") not in hosts:
                return False
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
            return "siia43" in cookie and secrets.compare_digest(cookie["siia43"].value, code)

        def _body(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if length > 1 << 16:
                raise Errore("richiesta troppo grande")
            return json.loads(self.rfile.read(length) or b"{}")

        def _handle(self, method: str) -> None:
            url = urlparse(self.path)
            query = {k: v[-1] for k, v in parse_qs(url.query).items()}
            if method == "GET" and url.path == "/":
                if secrets.compare_digest(query.get("codice", ""), code) and self.headers.get("Host") in hosts:
                    return self._send(303, b"", "text/plain", {
                        "Location": "/", "Set-Cookie": f"siia43={code}; Path=/; HttpOnly; SameSite=Strict"})
                if not self._allowed():
                    return self._send(403, "Serve il link con il codice d'accesso, stampato all'avvio.".encode(),
                                      "text/plain; charset=utf-8")
                return self._send(200, page, "text/html; charset=utf-8")
            if not self._allowed():
                return self._json({"errore": "accesso negato"}, 403)
            if method != "GET" and self.headers.get("X-Siia43") != "1":      # niente richieste da altri siti
                return self._json({"errore": "richiesta senza intestazione"}, 403)
            if method == "GET" and (match := image_route.fullmatch(url.path)):
                kind, data = prove.image_file(*match.groups())
                return self._send(200, data, kind)
            match = routes.fullmatch(url.path)
            if not match:
                return self._json({"errore": "indirizzo sconosciuto"}, 404)
            pid, action, fid, extra = match.groups()
            route = (method, action, extra) if pid else (method, "elenco", None)
            if route == ("GET", "elenco", None):
                return self._json(prove.overview())
            if route == ("POST", "elenco", None):
                body = self._body()
                return self._json(prove.create(str(body.get("nome", "")), body.get("ingresso") or None,
                                               body.get("uscita") or None), 201)
            if route == ("GET", None, None):
                return self._json(prove.status(pid))
            if route == ("DELETE", None, None):
                prove.delete(pid)
                return self._json({"ok": True})
            if route == ("PUT", "carica", None):
                length = int(self.headers.get("Content-Length") or 0)
                return self._json(prove.upload(pid, query.get("percorso", ""), self.rfile, length), 201)
            if route == ("POST", "avvia", None):
                body = self._body()
                limit = int(body["limite"]) if body.get("limite") else None
                prove.start(pid, int(body.get("worker") or 4), limit)
                return self._json({"ok": True})
            if route == ("POST", "immagini", None):
                body = self._body()
                model, gpu = str(body.get("modello") or ""), str(body.get("gpu") or "0")
                if (model and not _MODEL.fullmatch(model)) or not re.fullmatch(r"\d+(,\d+)*", gpu):
                    raise Errore("modello o GPU non validi")
                prove.read_images(pid, model or None, gpu, int(body["limite"]) if body.get("limite") else None)
                return self._json({"ok": True})
            if route == ("POST", "ferma", None):
                prove.send(pid, signal.SIGINT)
                return self._json({"ok": True})
            if route == ("POST", "uccidi", None):
                prove.send(pid, signal.SIGKILL)
                return self._json({"ok": True})
            if action == "resoconto" and method in ("GET", "POST") and not fid:
                return self._json(prove.report(pid, rebuild=method == "POST"))
            if route == ("GET", "file", None) and not fid:
                return self._json(prove.files(pid, query.get("stato") or None, query.get("cerca") or None,
                                              int(query.get("da") or 0)))
            if method == "GET" and action == "file" and fid:
                if extra is None:
                    return self._json(prove.detail(pid, int(fid)))
                if extra == "celle":
                    return self._json(prove.cells(pid, int(fid)))
                name, data, kind = prove.markdown_file(pid, int(fid))
                return self._send(200, data, kind, {
                    "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})
            return self._json({"errore": "metodo non ammesso"}, 405)

        def _dispatch(self, method: str) -> None:
            try:
                self._handle(method)
            except Errore as e:
                if method == "PUT":
                    self.close_connection = True          # il corpo non letto non deve finire nella richiesta dopo
                self._json({"errore": str(e)}, e.status)
            except (ValueError, KeyError, json.JSONDecodeError) as e:
                self.close_connection = True
                self._json({"errore": f"richiesta non valida: {e}"}, 400)
            except BrokenPipeError:
                pass

        def do_GET(self):
            self._dispatch("GET")

        def do_POST(self):
            self._dispatch("POST")

        def do_PUT(self):
            self._dispatch("PUT")

        def do_DELETE(self):
            self._dispatch("DELETE")

    return Handler


def serve(base: Path, host: str, port: int) -> None:
    base = base.expanduser().absolute()
    prove = Prove(base)
    code = token(base)
    page = (Path(__file__).with_name("web.html")).read_bytes()
    server = ThreadingHTTPServer((host, port), None)
    port = server.server_address[1]
    hosts = {f"{h}:{port}" for h in (host, "127.0.0.1", "localhost", "[::1]")}
    server.RequestHandlerClass = make_handler(prove, code, page, hosts)
    shown = "127.0.0.1" if host in ("0.0.0.0", "") else host
    print(f"prove in {base}\napri http://{shown}:{port}/?codice={code}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nchiuso; le conversioni in corso continuano da sole", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m siia43.web", description=__doc__.split("\n\n")[0])
    p.add_argument("--host", default="127.0.0.1", help="indirizzo su cui ascoltare (di norma solo questa macchina)")
    p.add_argument("--port", type=int, default=8780)
    p.add_argument("--cartella", default="~/.cache/siia43-web", help="dove tenere le prove e i file caricati")
    args = p.parse_args(argv)
    serve(Path(args.cartella), args.host, args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
