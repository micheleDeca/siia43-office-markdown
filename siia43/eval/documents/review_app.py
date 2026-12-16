"""Pagina web per controllare i riferimenti scritti dall'agente senza aprire file a mano.

Uso:  python -m siia43.eval.documents.review serve CARTELLA [--host 127.0.0.1] [--port 8765]

Per ogni file di revisione.tsv mostra, pagina per pagina, l'immagine della pagina accanto al
riferimento come lo leggono le metriche (titoli con il livello, elenchi, tabelle), con i dubbi
dell'agente sulle pagine a cui si riferiscono. Le correzioni si fanno nella pagina e finiscono
nei file: realeNNN.md, le colonne stato e "cosa è cambiato" di revisione.tsv, e revisione.json
(giudizi sui dubbi e decisioni sulla guida). L'accordo tra la versione dell'agente (agente/) e
quella corretta si ricalcola da solo.

Si entra solo con il codice d'accesso del link stampato all'avvio; il codice resta lo stesso tra
un avvio e l'altro (~/.cache/siia43-revisione).
"""
import csv
import json
import os
import re
import secrets
import tempfile
import threading
from bisect import bisect_right
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from statistics import mean
from urllib.parse import parse_qs, urlparse

from markdown_it import MarkdownIt
from rapidfuzz.distance import Indel

from siia43.eval.documents.metrics import METRICS, score

FIELDS = ["nome", "famiglia", "fascia", "stato", "cosa è cambiato"]
NAMES = {"text": "Testo", "words": "Parole", "headings": "Titoli", "lists": "Elenchi", "tables": "Tabelle"}
QUESTIONS = [
    {"id": "griglia_tabulazioni",
     "domanda": "Righe di dati allineate con le tabulazioni, senza una tabella vera: sono una tabella?",
     "esempio": ["reale018", 1],
     "opzioni": [["sì", "Sì, sono una tabella", True], ["no", "No, sono righe di testo", False]]},
    {"id": "cornice_una_colonna",
     "domanda": "In una diapositiva, una cornice a una sola colonna con più righe: è una tabella?",
     "esempio": ["reale045", 2],
     "opzioni": [["no", "No, è testo", True], ["sì", "Sì, è una tabella", False]]},
    {"id": "maiuscole",
     "domanda": "Maiuscole e minuscole devono contare nelle metriche? (il maiuscoletto può essere "
                "scritto TUTTO MAIUSCOLO o Normale)",
     "esempio": ["reale012", 2],
     "opzioni": [["no", "No, le metriche le ignorano", True], ["sì", "Sì, contano", False]]},
]

_NAME = re.compile(r"reale\d{3}")
_IMAGE = re.compile(r"(?:pagina|diapositiva)-\d{2}\.png")
_TOKEN = re.compile(r"\w+")
_RULE = re.compile(r"\|?(\s*:?-+:?\s*\|)+\s*(:?-+:?\s*)?")       # riga di separazione di una tabella
_LEAD = re.compile(r"^\s*(?:#{1,6}\s+|>\s*|[-*+]\s+|\|\s*|\(?(?:\d+(?:\.\d+)*|[a-zA-Z]|[ivxlcdm]+)[.)]\s+)*")
_SLIDE = re.compile(r"^<!-- slide (\d+) -->[ \t]*$", re.M)
_REF = re.compile(r"\b(?:pp?\.|pagin[ae]|diapositiv[ae]|d\.)\s*((?:\d+\s*(?:[–-]\s*\d+)?\s*(?:,|e)\s*)*\d+(?:\s*[–-]\s*\d+)?)",
                  re.I)
_renderer = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])
_lock = threading.Lock()


# --- dati ---

def render(markdown: str) -> str:
    """HTML del Markdown, senza HTML grezzo: il testo viene da documenti scaricati."""
    text = _SLIDE.sub("", re.sub(r"<!--\s*image\s*-->", "⟦immagine⟧", markdown))
    out = _renderer.render(text)
    out = re.sub(r"&lt;br\s*/?&gt;", "<br>", out)
    return out.replace("⟦immagine⟧", '<span class="pic">immagine</span>')


def split_slides(markdown: str) -> dict[int, str]:
    marks = list(_SLIDE.finditer(markdown))
    if not marks:
        return {1: markdown}
    chunks = {}
    for i, mark in enumerate(marks):
        start = 0 if i == 0 else mark.start()
        end = marks[i + 1].start() if i + 1 < len(marks) else len(markdown)
        chunks[int(mark.group(1))] = chunks.get(int(mark.group(1)), "") + markdown[start:end]
    return chunks


def split_pages(markdown: str, page_texts: list[str]) -> list[str]:
    """Il Markdown in un pezzo per pagina, tagliando dove comincia il testo della pagina.

    Le parole delle pagine (dal PDF) e quelle del Markdown si allineano tutte insieme, come in un
    confronto tra due versioni: così un indice all'inizio o le note in fondo non ingannano. Si
    taglia sempre tra due righe: un paragrafo a cavallo resta con la pagina dove comincia. I pezzi
    messi in fila ridanno il Markdown intero, quindi si possono correggere uno per uno. Una pagina
    di cui non si ritrova il testo ha un pezzo vuoto. Una tabella su più pagine si taglia tra due
    righe (vedi table_head). Il testo delle note a piè di pagina, che nel Markdown sta tutto in
    fondo, resta con l'ultima pagina.
    """
    notes = [m.span() for m in re.finditer(r"^\[\^[^\]]+\]:.*$", markdown, re.M)]
    if notes:     # se le note stanno tutte in fondo, fuori anche i loro paragrafi successivi
        tail = [line for line in markdown[notes[0][0]:].splitlines() if line.strip()]
        if len(notes) >= len(tail) / 2:
            notes = [(notes[0][0], len(markdown))]
    words = [(m.group().lower(), m.start()) for m in _TOKEN.finditer(markdown)
             if not any(a <= m.start() < b for a, b in notes)]
    tokens, owner, page_start = [], [], []
    for k, text in enumerate(page_texts):
        page_start.append(len(tokens))
        for m in _TOKEN.finditer(text):
            tokens.append(m.group().lower())
            owner.append(k)
    first: list[tuple[int, int] | None] = [None] * len(page_texts)     # (posizione nel Markdown, parola)
    for op in Indel.opcodes(tokens, [w for w, _ in words]):
        if op.tag != "equal" or op.src_end - op.src_start < 3:
            continue
        for i in range(op.src_start, op.src_end - 2):
            if first[owner[i]] is None:
                first[owner[i]] = words[op.dest_start + i - op.src_start][1], i
    lines = markdown.splitlines(keepends=True)
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line))
    cuts: list[int | None] = [0]
    for k, found in enumerate(first[1:], start=1):
        if found is None:
            cuts.append(None)
            continue
        at, i = found
        line = bisect_right(starts, at) - 1
        # le parole prima di quella ritrovata, sulla stessa riga, sono le prime della pagina? Allora
        # la pagina comincia con la riga; se no comincia a metà di un paragrafo, che resta alla pagina prima
        before = "".join(_TOKEN.findall(_LEAD.sub("", markdown[starts[line]:at], count=1))).lower()
        if before and not "".join(tokens[page_start[k]:i]).endswith(before):
            line += 1
            while line < len(lines) and not lines[line].strip():
                line += 1
        if 0 < line < len(lines) and _RULE.fullmatch(lines[line].strip()):    # il separatore resta con l'intestazione
            line += 1
        cut = starts[min(line, len(lines))]
        cuts.append(cut if cut > max(c for c in cuts if c is not None) else None)
    cuts.append(len(markdown))
    for i in range(len(cuts) - 2, 0, -1):
        if cuts[i] is None:
            cuts[i] = cuts[i + 1]
    return [markdown[cuts[i]:cuts[i + 1]] for i in range(len(page_texts))]


def table_head(before: str, piece: str) -> str:
    """Intestazione e riga di separazione della tabella che il pezzo continua, o "".

    Serve solo a mostrare il pezzo: senza le due righe iniziali il resto di una tabella tagliata
    tra due pagine non si legge come tabella.
    """
    if not piece.startswith("|"):
        return ""
    rows = before.splitlines()
    start = len(rows)
    while start > 0 and rows[start - 1].startswith("|"):
        start -= 1
    block = rows[start:]
    if len(block) >= 2 and _RULE.fullmatch(block[1].strip()):
        return block[0] + "\n" + block[1] + "\n"
    return ""


def page_refs(text: str, count: int) -> list[int]:
    found = set()
    for match in _REF.finditer(text):
        for part in re.split(r"\s*(?:,|\be\b)\s*", match.group(1)):
            bounds = [int(n) for n in re.findall(r"\d+", part)]
            if len(bounds) == 2 and bounds[0] <= bounds[1]:
                found.update(range(bounds[0], bounds[1] + 1))
            elif bounds:
                found.add(bounds[0])
    return sorted(n for n in found if 1 <= n <= count)


def doubts(folder: Path) -> dict[str, list[str]]:
    out, current = {}, None
    path = folder / "dubbi-agente.md"
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            current = None
        elif m := re.match(r"\*\*(reale\d{3})\*\*\s*\(([^)]*)\)\s*:?\s*(.*)", line):
            current = m.group(1)
            out[current] = [m.group(3)] if m.group(3) else []
        elif current and line.strip():
            out[current].append(re.sub(r"^\d+\.\s*", "", line.strip()))
    return out


def _plain(text: str) -> str:
    """Testo confrontabile: senza segni Markdown, apostrofi e trattini uniformi, minuscolo."""
    text = text.translate(str.maketrans("’‘“”«»–—", "''\"\"\"\"--"))
    return " ".join(re.sub(r"[*_#>|\\`]", " ", text).lower().split())


def doubt_items(folder: Path, name: str, chunks: list[str], numbers: list[int]) -> list[dict]:
    """I dubbi di un file come domande semplici (dubbi-semplici.json), ognuna con le sue pagine.

    Se una domanda non dice le pagine, va nella prima pagina che contiene una delle parole che cita.
    Senza dubbi-semplici.json restano i dubbi dell'agente così come sono scritti.
    """
    raw = doubts(folder).get(name, [])
    path = folder / "dubbi-semplici.json"
    simple = json.loads(path.read_text(encoding="utf-8")).get(name) if path.exists() else None
    if simple is None:
        return [{"testo": d, "originale": "", "cerca": [], "pagine": page_refs(d, max(numbers, default=0))}
                for d in raw]
    out = []
    for d in simple:
        cerca = [q for q in d.get("cerca", []) if _plain(q)]
        where = [n for n in d.get("pagine", []) if n in numbers]
        if not where:
            where = next(([n] for q in cerca for n, chunk in zip(numbers, chunks) if _plain(q) in _plain(chunk)),
                         numbers[:1])
        original = d.get("originale") or "\n".join(raw[i] for i in d.get("da", []) if 0 <= i < len(raw))
        out.append({"testo": d["testo"], "originale": original, "cerca": cerca, "pagine": where})
    return out


def doubt_count(folder: Path, name: str) -> int:
    path = folder / "dubbi-semplici.json"
    simple = json.loads(path.read_text(encoding="utf-8")).get(name) if path.exists() else None
    return len(simple) if simple is not None else len(doubts(folder).get(name, []))


class Store:
    """Lettura e scrittura dei file della cartella; un solo utente alla volta."""

    def __init__(self, folder: Path):
        self.folder = folder

    def rows(self) -> list[dict]:
        with open(self.folder / "revisione.tsv", encoding="utf-8") as f:
            return list(csv.DictReader(f, delimiter="\t"))

    def extra(self) -> dict:
        path = self.folder / "revisione.json"
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        return {"dubbi": data.get("dubbi", {}), "guida": data.get("guida", {})}

    def _write(self, path: Path, text: str) -> None:
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        os.replace(tmp, path)

    def _write_rows(self, rows: list[dict]) -> None:
        import io
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=FIELDS, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        self._write(self.folder / "revisione.tsv", buffer.getvalue())

    def _write_extra(self, data: dict) -> None:
        self._write(self.folder / "revisione.json", json.dumps(data, indent=1, ensure_ascii=False) + "\n")

    def pages(self, name: str) -> list[dict]:
        folder = self.folder / "pagine" / name
        out = []
        for image in sorted(folder.glob("*-[0-9][0-9].png")):
            n = int(image.stem[-2:])
            text = image.with_suffix(".txt")
            notes = folder / f"note-{n:02}.txt"
            out.append({"n": n, "image": image.name,
                        "text": text.read_text(encoding="utf-8", errors="replace") if text.exists() else "",
                        "notes": notes.read_text(encoding="utf-8", errors="replace").strip() if notes.exists() else ""})
        return out

    def agreement(self, name: str) -> dict | None:
        corrected, original = self.folder / f"{name}.md", self.folder / "agente" / f"{name}.md"
        if not original.exists():
            return None
        return score(corrected.read_text(encoding="utf-8"), original.read_text(encoding="utf-8"))

    def state(self) -> dict:
        extra, files = self.extra(), []
        for row in self.rows():
            name = row["nome"]
            done = row["stato"].strip().lower() == "fatto"
            scores = self.agreement(name) if done else None
            files.append({**row, "fatto": done, "pagine": len(self.pages(name)),
                          "dubbi": doubt_count(self.folder, name), "accordo": scores})
        totals = {m: [f["accordo"][m] for f in files if f["accordo"] and f["accordo"][m] is not None] for m in METRICS}
        return {"files": files, "metriche": [[m, NAMES[m]] for m in METRICS],
                "media": {m: (mean(v) if v else None) for m, v in totals.items()},
                "domande": QUESTIONS, "guida": extra["guida"]}

    def file(self, name: str) -> dict:
        row = next(r for r in self.rows() if r["nome"] == name)
        markdown = (self.folder / f"{name}.md").read_text(encoding="utf-8")
        pages = self.pages(name)
        if row["famiglia"] == "presentazione":
            by_slide = split_slides(markdown)
            chunks = [by_slide.pop(p["n"], "") for p in pages]
            if by_slide:      # diapositive del Markdown senza immagine: in coda all'ultima
                chunks[-1] += "".join(by_slide.values())
        else:
            chunks = split_pages(markdown, [p["text"] for p in pages])
        items = doubt_items(self.folder, name, chunks, [p["n"] for p in pages])
        verdicts = self.extra()["dubbi"].get(name, {})
        names = [r["nome"] for r in self.rows()]
        shown, done = [], 0
        for chunk in chunks:
            head = table_head(markdown[:done], chunk)
            shown.append((head, render(head + chunk)))
            done += len(chunk)
        return {
            "nome": name, "famiglia": row["famiglia"], "fascia": row["fascia"], "fatto": row["stato"] == "fatto",
            "nota": row["cosa è cambiato"], "successivo": names[(names.index(name) + 1) % len(names)],
            "pagine": [{"n": p["n"], "image": p["image"], "notes": p["notes"], "md": chunk, "html": html,
                        "testa": head} for p, chunk, (head, html) in zip(pages, chunks, shown)],
            "dubbi": [{**d, "giudizio": verdicts.get(str(i), "")} for i, d in enumerate(items)],
            "accordo": self.agreement(name),
        }

    def save(self, name: str, markdown: str, done: bool, note: str, verdicts: dict) -> None:
        with _lock:
            self._write(self.folder / f"{name}.md", markdown)
            original = (self.folder / "agente" / f"{name}.md").read_text(encoding="utf-8")
            if markdown == original:
                summary = "nessuna modifica"
            else:
                scores = score(markdown, original)
                changed = [f"{NAMES[m]} {scores[m]:.3f}" for m in METRICS
                           if scores[m] is not None and scores[m] < 0.9995]
                summary = "accordo con l'agente: " + (", ".join(changed) or "modifiche minime")
            note = " ".join(note.split())
            rows = self.rows()
            for row in rows:
                if row["nome"] == name:
                    row["stato"] = "fatto" if done else "da controllare"
                    row["cosa è cambiato"] = summary + (f" | {note}" if note else "")
            self._write_rows(rows)
            extra = self.extra()
            extra["dubbi"][name] = {k: v for k, v in verdicts.items() if v in ("giusto", "sbagliato")}
            self._write_extra(extra)

    def decide(self, question: str, answer: str) -> None:
        if not any(q["id"] == question and answer in [o[0] for o in q["opzioni"]] for q in QUESTIONS):
            raise ValueError("domanda o risposta sconosciuta")
        with _lock:
            extra = self.extra()
            extra["guida"][question] = answer
            self._write_extra(extra)


# --- server ---

def _token() -> str:
    path = Path.home() / ".cache" / "siia43-revisione"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_urlsafe(18))
    return path.read_text().strip()


def make_handler(store: Store, token: str, page: bytes):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, status, body: bytes, kind="application/json; charset=utf-8", headers=()):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for key, value in headers:
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, data, status=HTTPStatus.OK):
            self._send(status, json.dumps(data, ensure_ascii=False).encode())

        def _allowed(self, query) -> bool:
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
            given = query.get("t", [""])[0] or (cookie["siia43"].value if "siia43" in cookie else "")
            return secrets.compare_digest(given, token)

        def do_GET(self):
            url = urlparse(self.path)
            query = parse_qs(url.query)
            if not self._allowed(query):
                return self._send(HTTPStatus.FORBIDDEN, "Serve il link con il codice d'accesso.".encode(), "text/plain; charset=utf-8")
            if "t" in query:      # il codice passa nel cookie, e l'indirizzo resta pulito
                return self._send(HTTPStatus.FOUND, b"", headers=[
                    ("Set-Cookie", f"siia43={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=2592000"),
                    ("Location", "/")])
            parts = url.path.strip("/").split("/")
            try:
                if url.path == "/":
                    return self._send(HTTPStatus.OK, page, "text/html; charset=utf-8")
                if parts == ["api", "stato"]:
                    return self._json(store.state())
                if len(parts) == 3 and parts[:2] == ["api", "file"] and _NAME.fullmatch(parts[2]):
                    return self._json(store.file(parts[2]))
                if len(parts) == 3 and parts[0] == "img" and _NAME.fullmatch(parts[1]) and _IMAGE.fullmatch(parts[2]):
                    image = store.folder / "pagine" / parts[1] / parts[2]
                    return self._send(HTTPStatus.OK, image.read_bytes(), "image/png")
            except (StopIteration, FileNotFoundError):
                pass
            self._send(HTTPStatus.NOT_FOUND, b"{}")

        def do_POST(self):
            url = urlparse(self.path)
            if not self._allowed({}) or self.headers.get("X-Siia43") != "1":
                return self._send(HTTPStatus.FORBIDDEN, b"{}")
            length = int(self.headers.get("Content-Length", 0))
            if length > 5_000_000:
                return self._send(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, b"{}")
            data = json.loads(self.rfile.read(length) or b"{}")
            names = {r["nome"] for r in store.rows()}
            try:
                if url.path == "/api/render":
                    return self._json({"html": render(str(data.get("md", "")))})
                if url.path == "/api/salva" and data.get("nome") in names:
                    store.save(data["nome"], str(data["md"]), bool(data.get("fatto")), str(data.get("nota", "")),
                               {str(k): str(v) for k, v in (data.get("giudizi") or {}).items()})
                    return self._json(store.file(data["nome"]))
                if url.path == "/api/decidi":
                    store.decide(str(data.get("id")), str(data.get("risposta")))
                    return self._json(store.state())
            except (KeyError, ValueError) as e:
                return self._json({"errore": str(e)}, HTTPStatus.BAD_REQUEST)
            self._send(HTTPStatus.NOT_FOUND, b"{}")

    return Handler


def serve(folder: Path, host: str, port: int) -> None:
    store = Store(folder.resolve())
    store.rows()      # se revisione.tsv manca, meglio saperlo subito
    page = (Path(__file__).with_name("review_app.html")).read_bytes()
    token = _token()
    server = ThreadingHTTPServer((host, port), make_handler(store, token, page))
    print(f"Pagina di controllo: http://{host}:{port}/?t={token}", flush=True)
    server.serve_forever()
