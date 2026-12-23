"""Registro dei file: cosa c'è da fare, cosa è fatto, cosa è andato storto. Un database SQLite.

È la JobSource della pipeline (vedi contracts.py) e l'unica memoria tra un'esecuzione e l'altra.

Stati di un file:
    todo         da convertire
    in_progress  dato ai worker; se lo troviamo così all'avvio, l'esecuzione prima è stata interrotta
    done         convertito; "output" dice dove
    failed       fallito, si riprova (fino a max_attempts tentativi in tutto, poi quarantined)
    quarantined  non ci si riprova: cifrato, formato non supportato, troppi fallimenti o interruzioni
    duplicate    stesso contenuto di un altro file (primary_id): prende il suo Markdown, senza convertire
    skipped      non è un documento d'ufficio
    missing      era nella cartella, all'ultima scansione non c'è più

Ripresa: dopo un arresto ordinato (Ctrl-C, SIGTERM) i job presi e mai iniziati tornano "todo"
(release). Dopo una caduta brusca (kill -9, macchina spenta) li trova all'avvio recover: tornano
"todo", il tentativo in corso non conta, ma conta l'interruzione. Un file che era in lavorazione
a max_interrupts cadute è probabilmente lui a farle, e va in quarantena.

Le immagini trovate nei documenti stanno in altre due tabelle dello stesso database: vedi image_queue.py.

Modalità WAL: chi legge (il resoconto, un'altra shell con sqlite3) non blocca chi scrive.
Si fa commit a ogni esito: dopo un'interruzione non si perde più dell'ultimo file.
"""
import os
import re
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from siia43.contracts import Job, Outcome
from siia43.pipeline import image_queue
from siia43.pipeline.output import output_path, write_atomic
from siia43.pipeline.scan import Entry, inspect_many, walk

SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    id          INTEGER PRIMARY KEY,
    path        TEXT NOT NULL UNIQUE,      -- relativo alla cartella di ingresso
    size        INTEGER NOT NULL,
    mtime_ns    INTEGER NOT NULL,
    sha256      TEXT,
    kind        TEXT,
    status      TEXT NOT NULL,
    attempt     INTEGER NOT NULL DEFAULT 0,   -- tentativi finiti (o in corso, se in_progress)
    interrupts  INTEGER NOT NULL DEFAULT 0,
    primary_id  INTEGER,                      -- per i duplicate: il file che si converte davvero
    tool        TEXT,
    output      TEXT,                         -- relativo alla cartella di uscita
    seconds     REAL,
    peak_mb     INTEGER,
    error_class TEXT,
    error       TEXT,
    updated     REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS files_queue ON files(status, id);
CREATE INDEX IF NOT EXISTS files_sha ON files(sha256);
CREATE TABLE IF NOT EXISTS runs (
    id          INTEGER PRIMARY KEY,
    started     REAL NOT NULL,
    ended       REAL,
    stopped     TEXT,                         -- NULL: finito; altrimenti il motivo (SIGINT, errore...)
    options     TEXT
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""
STATUSES = ("todo", "in_progress", "done", "failed", "quarantined", "duplicate", "skipped", "missing")
_IMAGE_LINK = re.compile(r"(?:\.\./)*" + image_queue.IMAGES_DIR + r"/(?=[0-9a-f]{64}\.)")
_LIVE = ("todo", "failed", "done", "quarantined", "duplicate")   # stati di un file presente e d'ufficio


@dataclass
class ScanStats:
    seen: int = 0
    new: int = 0
    changed: int = 0
    unchanged: int = 0
    skipped: int = 0
    missing: int = 0
    unreadable: int = 0
    duplicates: int = 0
    seconds: float = 0.0


class Registry:
    def __init__(self, db_path: Path, input_root: Path, output_root: Path, max_attempts: int = 2,
                 max_interrupts: int = 3, on_outcome: Callable[[Outcome, str], None] | None = None):
        """on_outcome riceve ogni esito con il percorso del file: è il gancio per il log."""
        self.input_root, self.output_root = Path(input_root).absolute(), Path(output_root).absolute()
        self.max_attempts, self.max_interrupts = max_attempts, max_interrupts
        self.on_outcome = on_outcome
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(db_path), isolation_level=None, timeout=30)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")      # con WAL resta coerente anche se il sistema cade
        self.db.executescript(SCHEMA)
        self.db.executescript(image_queue.SCHEMA)
        self._check_roots()

    def close(self) -> None:
        self.db.close()

    def _check_roots(self) -> None:
        """Un registro appartiene a una coppia ingresso-uscita: mischiarle darebbe risultati sbagliati."""
        stored = dict(self.db.execute("SELECT key, value FROM meta"))
        wanted = {"input_root": str(self.input_root), "output_root": str(self.output_root)}
        for key, value in wanted.items():
            if key in stored and stored[key] != value:
                raise ValueError(f"il registro è per {key} = {stored[key]}, non {value}")
        with self.db:
            self.db.executemany("INSERT OR IGNORE INTO meta VALUES (?, ?)", wanted.items())

    # --- avvio ---

    def recover(self) -> tuple[int, int]:
        """Dopo un'interruzione brusca: rimette in coda i file rimasti a metà.

        Restituisce (rimessi in coda, messi in quarantena perché presenti a troppe interruzioni).
        """
        now = time.time()
        with self.db:
            interrupted = self.db.execute(
                "UPDATE files SET status = 'todo', attempt = MAX(attempt - 1, 0), interrupts = interrupts + 1,"
                " updated = ? WHERE status = 'in_progress'", (now,)).rowcount
            quarantined = self.db.execute(
                "UPDATE files SET status = 'quarantined', error_class = 'Interrupted',"
                " error = 'in lavorazione a ' || interrupts || ' interruzioni', updated = ?"
                " WHERE status = 'todo' AND interrupts >= ?", (now, self.max_interrupts)).rowcount
        if quarantined:
            self._propagate_quarantine()
        return interrupted - quarantined, quarantined

    def release(self) -> int:
        """Dopo un arresto ordinato (WorkerPool.stop): i job presi ma mai iniziati tornano in coda.

        Non è un'interruzione: il tentativo non conta e il file non rischia la quarantena.
        """
        with self.db:
            return self.db.execute(
                "UPDATE files SET status = 'todo', attempt = MAX(attempt - 1, 0), updated = ?"
                " WHERE status = 'in_progress'", (time.time(),)).rowcount

    def scan(self, threads: int = 16, progress: Callable[[int], None] | None = None) -> ScanStats:
        """Allinea il registro alla cartella di ingresso. Solo i file nuovi o cambiati si riaprono."""
        started = time.monotonic()
        stats = ScanStats()
        known = {path: (fid, size, mtime, status) for fid, path, size, mtime, status in
                 self.db.execute("SELECT id, path, size, mtime_ns, status FROM files")}
        seen: set[str] = set()
        to_inspect: list[Entry] = []
        now = time.time()
        with self.db:
            for entry in walk(self.input_root):
                stats.seen += 1
                seen.add(entry.path)
                old = known.get(entry.path)
                if old and old[1:3] == (entry.size, entry.mtime_ns) and old[3] != "missing":
                    stats.unchanged += 1
                elif not entry.office:
                    stats.skipped += 1
                    self._upsert(entry, None, None, "skipped", old, now)
                else:
                    to_inspect.append(entry)
                if progress and stats.seen % 10_000 == 0:
                    progress(stats.seen)

        batch: list[tuple] = []
        for entry, digest, kind, error in inspect_many(self.input_root, to_inspect, threads):
            old = known.get(entry.path)
            if error:
                stats.unreadable += 1
            if old is None:
                stats.new += 1
            else:
                stats.changed += 1
            batch.append((entry, digest, kind or "unknown", old))
            if len(batch) >= 1000:
                self._write_inspected(batch, now)
                batch = []
        self._write_inspected(batch, now)

        gone = [(now, fid) for path, (fid, _, _, status) in known.items() if path not in seen and status != "missing"]
        with self.db:
            self.db.executemany("UPDATE files SET status = 'missing', updated = ? WHERE id = ?", gone)
        stats.missing = len(gone)
        stats.duplicates = self.dedupe()
        stats.seconds = round(time.monotonic() - started, 3)
        return stats

    def _write_inspected(self, batch: list[tuple], now: float) -> None:
        with self.db:
            for entry, digest, kind, old in batch:
                if old is not None:
                    same = self.db.execute("SELECT sha256 FROM files WHERE id = ?", (old[0],)).fetchone()[0]
                    if same == digest and digest is not None and old[3] not in ("skipped", "missing"):
                        # stesso contenuto, data cambiata (copiato, toccato): non si riconverte
                        self.db.execute("UPDATE files SET size = ?, mtime_ns = ?, updated = ? WHERE id = ?",
                                        (entry.size, entry.mtime_ns, now, old[0]))
                        continue
                self._upsert(entry, digest, kind, "todo", old, now)

    def _upsert(self, entry: Entry, digest: str | None, kind: str | None, status: str, old, now: float) -> None:
        if old is None:
            self.db.execute("INSERT INTO files (path, size, mtime_ns, sha256, kind, status, updated)"
                            " VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (entry.path, entry.size, entry.mtime_ns, digest, kind, status, now))
        else:
            self.db.execute(
                "UPDATE files SET size = ?, mtime_ns = ?, sha256 = ?, kind = ?, status = ?, attempt = 0,"
                " interrupts = 0, primary_id = NULL, tool = NULL, output = NULL, seconds = NULL, peak_mb = NULL,"
                " error_class = NULL, error = NULL, updated = ? WHERE id = ?",
                (entry.size, entry.mtime_ns, digest, kind, status, now, old[0]))
            image_queue.unlink(self.db, old[0])         # il contenuto è cambiato: le immagini di prima non valgono

    def dedupe(self) -> int:
        """Per ogni contenuto presente più volte, se ne converte uno solo. Restituisce i file in attesa di copia.

        Il primario è quello già convertito, se c'è, altrimenti il primo per id.
        """
        rows = self.db.execute(
            "SELECT id, sha256, status FROM files WHERE status IN (?, ?, ?, ?, ?) AND sha256 IN ("
            " SELECT sha256 FROM files WHERE sha256 IS NOT NULL AND status IN (?, ?, ?, ?, ?)"
            " GROUP BY sha256 HAVING COUNT(*) > 1) ORDER BY sha256, id", _LIVE + _LIVE).fetchall()
        groups: dict[str, list[tuple[int, str]]] = {}
        for fid, digest, status in rows:
            groups.setdefault(digest, []).append((fid, status))
        waiting = 0
        with self.db:
            for members in groups.values():
                primary = next((fid for fid, status in members if status == "done"), None)
                primary = primary or next((fid for fid, status in members if status != "duplicate"), members[0][0])
                for fid, status in members:
                    if fid != primary and status in ("todo", "failed", "duplicate"):
                        self.db.execute("UPDATE files SET status = 'duplicate', primary_id = ? WHERE id = ?",
                                        (primary, fid))
                        waiting += 1
                if any(fid == primary and status == "duplicate" for fid, status in members):
                    self.db.execute("UPDATE files SET status = 'todo', primary_id = NULL WHERE id = ?", (primary,))
        for (primary,) in self.db.execute(
                "SELECT DISTINCT p.id FROM files d JOIN files p ON d.primary_id = p.id"
                " WHERE d.status = 'duplicate' AND p.status IN ('done', 'quarantined')").fetchall():
            self._resolve_duplicates(primary)
        return waiting

    # --- JobSource ---

    def next_jobs(self, n: int) -> list[Job]:
        rows = self.db.execute(
            "SELECT id, path, sha256, kind, attempt FROM files WHERE status IN ('todo', 'failed')"
            " ORDER BY status = 'failed', id LIMIT ?", (n,)).fetchall()
        if not rows:
            return []
        with self.db:
            self.db.executemany("UPDATE files SET status = 'in_progress', attempt = attempt + 1, updated = ?"
                                " WHERE id = ?", [(time.time(), r[0]) for r in rows])
        return [Job(fid, Path(path), digest or "", kind or "unknown", attempt + 1)
                for fid, path, digest, kind, attempt in rows]

    def report(self, outcome: Outcome) -> None:
        row = self.db.execute("SELECT path, status, attempt FROM files WHERE id = ?", (outcome.job_id,)).fetchone()
        if row is None or row[1] != "in_progress":
            raise KeyError(f"esito per il job {outcome.job_id}, che non è in lavorazione")
        status = outcome.status
        if status == "failed" and row[2] >= self.max_attempts:
            status = "quarantined"          # il limite lo tiene il registro, qualunque cosa dica l'esecuzione
        output = None
        if outcome.output_path is not None:
            output = Path(outcome.output_path).absolute()
            output = output.relative_to(self.output_root).as_posix() if output.is_relative_to(self.output_root) \
                else str(output)
        with self.db:
            self.db.execute(
                "UPDATE files SET status = ?, tool = ?, output = ?, seconds = ?, peak_mb = ?, error_class = ?,"
                " error = ?, updated = ? WHERE id = ?",
                (status, outcome.tool, output, outcome.seconds, outcome.peak_mb, outcome.error_class,
                 outcome.error, time.time(), outcome.job_id))
            if status == "done":
                image_queue.link(self.db, outcome.job_id, outcome.images)
        if status != outcome.status:
            outcome = Outcome(**{**vars(outcome), "status": status})
        self._notify(outcome, row[0])
        if status in ("done", "quarantined"):
            self._resolve_duplicates(outcome.job_id)

    # --- doppioni ---

    def _resolve_duplicates(self, primary: int) -> None:
        status, tool, output, error_class, error = self.db.execute(
            "SELECT status, tool, output, error_class, error FROM files WHERE id = ?", (primary,)).fetchone()
        waiting = self.db.execute("SELECT id, path FROM files WHERE status = 'duplicate' AND primary_id = ?",
                                  (primary,)).fetchall()
        if not waiting:
            return
        now = time.time()
        if status == "quarantined":
            note = f"stesso contenuto del file {primary}: {error}"[:2000]
            with self.db:
                self.db.executemany(
                    "UPDATE files SET status = 'quarantined', error_class = ?, error = ?, updated = ? WHERE id = ?",
                    [(error_class, note, now, fid) for fid, _ in waiting])
            for fid, path in waiting:
                self._notify(Outcome(fid, "quarantined", None, None, 0.0, 0, error_class, note), path)
            return
        source = self.output_root / output
        try:
            text = source.read_text(encoding="utf-8")
        except OSError as e:
            # il Markdown del primario è sparito: si torna a convertire ciascuno per conto suo
            with self.db:
                self.db.executemany("UPDATE files SET status = 'todo', primary_id = NULL, error_class = ?,"
                                    " error = ?, updated = ? WHERE id = ?",
                                    [(type(e).__name__, str(e)[:2000], now, fid) for fid, _ in waiting])
            return
        note = f"copia del file {primary}"
        for fid, path in waiting:
            target = output_path(Path(path), self.input_root, self.output_root)
            # i link alle immagini sono relativi al Markdown: in un'altra cartella cambia il percorso
            folder = Path(os.path.relpath(self.output_root / image_queue.IMAGES_DIR, target.parent)).as_posix()
            write_atomic(target, _IMAGE_LINK.sub(f"{folder}/", text))
            with self.db:
                self.db.execute(
                    "UPDATE files SET status = 'done', tool = ?, output = ?, seconds = 0, error_class = 'Duplicate',"
                    " error = ?, updated = ? WHERE id = ?",
                    (tool, target.relative_to(self.output_root).as_posix(), note, now, fid))
                image_queue.copy_links(self.db, primary, fid)
            self._notify(Outcome(fid, "done", tool, target, 0.0, 0, "Duplicate", note), path)

    def _notify(self, outcome: Outcome, path: str) -> None:
        if self.on_outcome:
            self.on_outcome(outcome, path)

    def _propagate_quarantine(self) -> None:
        for (primary,) in self.db.execute(
                "SELECT DISTINCT p.id FROM files d JOIN files p ON d.primary_id = p.id"
                " WHERE d.status = 'duplicate' AND p.status = 'quarantined'").fetchall():
            self._resolve_duplicates(primary)

    # --- esecuzioni e conteggi ---

    def begin_run(self, options: str) -> int:
        with self.db:
            return self.db.execute("INSERT INTO runs (started, options) VALUES (?, ?)",
                                   (time.time(), options)).lastrowid

    def end_run(self, run_id: int, stopped: str | None) -> None:
        with self.db:
            self.db.execute("UPDATE runs SET ended = ?, stopped = ? WHERE id = ?", (time.time(), stopped, run_id))

    def counts(self) -> dict[str, int]:
        found = dict(self.db.execute("SELECT status, COUNT(*) FROM files GROUP BY status"))
        return {status: found.get(status, 0) for status in STATUSES}

    def remaining(self) -> int:
        return self.db.execute(
            "SELECT COUNT(*) FROM files WHERE status IN ('todo', 'failed', 'in_progress', 'duplicate')").fetchone()[0]
