"""Le immagini nel registro: quali ci sono, in quali file stanno, quali restano da leggere.

È la ImageSource della fase immagini (contracts.py). Sta in un modulo a parte perché la fase immagini gira
nell'ambiente con le GPU, che non ha le librerie della pipeline: qui si importa solo la libreria standard.

Due tabelle nello stesso registry.sqlite dei file:
    images        una riga per immagine (l'impronta), con lo stato e, dopo la lettura, tipo e testo
    file_images   quali immagini ha ogni file, da Outcome.images

Stati di un'immagine: todo, in_progress, done, failed (si riprova), quarantined; hanno lo stesso significato di
quelli dei file. Il logo ripetuto in mille documenti è una riga sola e si legge una volta. Si leggono solo le
immagini di file convertiti e ancora presenti: quelle di un file sparito o cambiato restano, ma non si danno.
"""
import sqlite3
import time
from collections.abc import Callable
from pathlib import Path

from siia43.contracts import ImageJob, ImageOutcome, Picture

IMAGES_DIR = "_immagini"               # come converters/documents/images.IMAGES_DIR
SCHEMA = """
CREATE TABLE IF NOT EXISTS images (
    sha256        TEXT PRIMARY KEY,
    ext           TEXT NOT NULL,
    width         INTEGER,                     -- NULL per i WMF
    height        INTEGER,
    status        TEXT NOT NULL,
    attempt       INTEGER NOT NULL DEFAULT 0,
    interrupts    INTEGER NOT NULL DEFAULT 0,
    kind          TEXT,                        -- testo, immagine, decorativa
    text          TEXT,
    model         TEXT,
    seconds       REAL,
    ocr_agreement REAL,
    error_class   TEXT,
    error         TEXT,
    updated       REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS images_queue ON images(status);
CREATE TABLE IF NOT EXISTS file_images (
    file_id  INTEGER NOT NULL,
    sha256   TEXT NOT NULL,
    position INTEGER NOT NULL,             -- l'ordine nel documento
    PRIMARY KEY (file_id, sha256)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS file_images_sha ON file_images(sha256);
"""
IMAGE_STATUSES = ("todo", "in_progress", "done", "failed", "quarantined")
# un'immagine conta se la usa almeno un file convertito e ancora nella cartella
_USED = ("EXISTS (SELECT 1 FROM file_images l JOIN files f ON f.id = l.file_id"
         " WHERE l.sha256 = images.sha256 AND f.status = 'done')")


def has_tables(db: sqlite3.Connection) -> bool:
    """I registri scritti prima della fase immagini non hanno le tabelle; chi legge soltanto non le crea."""
    return db.execute("SELECT COUNT(*) FROM sqlite_master WHERE name IN ('images', 'file_images')").fetchone()[0] == 2


def link(db: sqlite3.Connection, file_id: int, pictures: list[Picture]) -> None:
    """Le immagini di un file appena convertito. Si chiama dentro la transazione dell'esito del file."""
    unlink(db, file_id)
    kept = {p.sha256: p for p in pictures if p.sha256}          # le decorative non hanno impronta né file
    now = time.time()
    db.executemany("INSERT OR IGNORE INTO images (sha256, ext, width, height, status, updated)"
                   " VALUES (?, ?, ?, ?, 'todo', ?)", [(s, p.ext, p.width, p.height, now) for s, p in kept.items()])
    db.executemany("INSERT INTO file_images VALUES (?, ?, ?)", [(file_id, s, i) for i, s in enumerate(kept)])


def unlink(db: sqlite3.Connection, file_id: int) -> None:
    db.execute("DELETE FROM file_images WHERE file_id = ?", (file_id,))


def copy_links(db: sqlite3.Connection, source: int, target: int) -> None:
    """Un doppione ha le stesse immagini del file da cui si copia il Markdown."""
    unlink(db, target)
    db.execute("INSERT INTO file_images SELECT ?, sha256, position FROM file_images WHERE file_id = ?", (target, source))


class ImageQueue:
    """Le immagini da leggere e i loro esiti. Una alla volta per registro: la tiene il lock della riga di comando."""

    def __init__(self, db_path: Path, output_root: Path, max_attempts: int = 3, max_interrupts: int = 3,
                 limit: int | None = None, on_outcome: Callable[[ImageOutcome], None] | None = None):
        self.folder = Path(output_root) / IMAGES_DIR
        self.max_attempts, self.max_interrupts, self.on_outcome = max_attempts, max_interrupts, on_outcome
        self.db = sqlite3.connect(str(db_path), isolation_level=None, timeout=30)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)
        waiting = self.remaining()
        self.total = waiting if limit is None else min(limit, waiting)      # i tentativi ripetuti si aggiungono
        self._left = limit

    def close(self) -> None:
        self.db.close()

    # --- ripresa ---

    def recover(self) -> tuple[int, int]:
        """Dopo una caduta: le immagini a metà tornano in coda, (rimesse in coda, in quarantena).

        Un gruppo ne ha decine, e la colpa è al massimo di una: per questo next_images dà per ultime quelle già
        viste a un'interruzione, così le altre passano e solo chi c'è sempre arriva a max_interrupts.
        """
        now = time.time()
        with self.db:
            back = self.db.execute("UPDATE images SET status = 'todo', attempt = MAX(attempt - 1, 0),"
                                   " interrupts = interrupts + 1, updated = ? WHERE status = 'in_progress'",
                                   (now,)).rowcount
            bad = self.db.execute("UPDATE images SET status = 'quarantined', error_class = 'Interrupted',"
                                  " error = 'in lavorazione a ' || interrupts || ' interruzioni', updated = ?"
                                  " WHERE status = 'todo' AND interrupts >= ?", (now, self.max_interrupts)).rowcount
        return back - bad, bad

    def release(self) -> int:
        """Dopo un arresto ordinato: quelle prese e non lette tornano in coda senza contare niente."""
        with self.db:
            return self.db.execute("UPDATE images SET status = 'todo', attempt = MAX(attempt - 1, 0), updated = ?"
                                   " WHERE status = 'in_progress'", (time.time(),)).rowcount

    # --- ImageSource ---

    def next_images(self, n: int) -> list[ImageJob]:
        if self._left is not None:
            n = min(n, self._left)
        if n <= 0:
            return []
        rows = self.db.execute(
            f"SELECT sha256, ext, attempt FROM images WHERE status IN ('todo', 'failed') AND {_USED}"
            " ORDER BY interrupts, status = 'failed', rowid LIMIT ?", (n,)).fetchall()
        now = time.time()
        with self.db:
            self.db.executemany("UPDATE images SET status = 'in_progress', attempt = attempt + 1, updated = ?"
                                " WHERE sha256 = ?", [(now, r[0]) for r in rows])
        if self._left is not None:
            self._left -= len(rows)
        return [ImageJob(sha, self.folder / f"{sha}.{ext}", attempt + 1) for sha, ext, attempt in rows]

    def report(self, outcome: ImageOutcome) -> None:
        row = self.db.execute("SELECT status, attempt FROM images WHERE sha256 = ?", (outcome.sha256,)).fetchone()
        if row is None or row[0] != "in_progress":
            raise KeyError(f"esito per l'immagine {outcome.sha256}, che non è in lavorazione")
        if outcome.status == "failed":
            if row[1] >= self.max_attempts:
                outcome.status = "quarantined"
            elif self._left is None:
                self.total += 1                                   # torna in coda in questo stesso giro
        with self.db:
            self.db.execute(
                "UPDATE images SET status = ?, kind = ?, text = ?, model = ?, seconds = ?, ocr_agreement = ?,"
                " error_class = ?, error = ?, updated = ? WHERE sha256 = ?",
                (outcome.status, outcome.kind, outcome.text, outcome.model, outcome.seconds, outcome.ocr_agreement,
                 outcome.error_class, outcome.error, time.time(), outcome.sha256))
        if self.on_outcome:
            self.on_outcome(outcome)

    def flush(self) -> None:
        """Niente da fare: ogni esito è già una transazione. C'è perché la fase immagini la chiama a ogni gruppo."""

    # --- per riscrivere i Markdown e per i conteggi ---

    @property
    def outcomes(self) -> dict[str, ImageOutcome]:
        """Le immagini lette, anche nei giri precedenti: un file riconvertito ritrova quelle che aveva."""
        return {r[0]: ImageOutcome(r[0], "done", r[1], r[2] or "", r[3], r[4] or 0.0, r[5]) for r in self.db.execute(
            "SELECT sha256, kind, text, model, seconds, ocr_agreement FROM images WHERE status = 'done'")}

    def markdown_files(self) -> list[str]:
        """I Markdown, relativi alla cartella di uscita, con almeno un'immagine letta."""
        return [r[0] for r in self.db.execute(
            "SELECT DISTINCT f.output FROM files f JOIN file_images l ON l.file_id = f.id"
            " JOIN images i ON i.sha256 = l.sha256"
            " WHERE f.status = 'done' AND f.output IS NOT NULL AND i.status = 'done' ORDER BY f.output")]

    def remaining(self) -> int:
        return self.db.execute(f"SELECT COUNT(*) FROM images WHERE status IN ('todo', 'failed', 'in_progress')"
                               f" AND {_USED}").fetchone()[0]


def summary(db: sqlite3.Connection) -> dict:
    """I conteggi per il resoconto e per la pagina web, dalle immagini usate da almeno un file convertito."""
    if not has_tables(db):
        return {"images": 0}
    statuses = dict.fromkeys(IMAGE_STATUSES, 0)
    statuses.update(db.execute(f"SELECT status, COUNT(*) FROM images WHERE {_USED} GROUP BY status").fetchall())
    kinds = dict(db.execute(f"SELECT kind, COUNT(*) FROM images WHERE status = 'done' AND {_USED} GROUP BY kind").fetchall())
    files, uses = db.execute("SELECT COUNT(DISTINCT l.file_id), COUNT(*) FROM file_images l"
                             " JOIN files f ON f.id = l.file_id WHERE f.status = 'done'").fetchone()
    models = [{"model": m, "images": n, "seconds_mean": round(s or 0, 4)} for m, n, s in db.execute(
        f"SELECT model, COUNT(*), AVG(seconds) FROM images WHERE status = 'done' AND model IS NOT NULL AND {_USED}"
        " GROUP BY model ORDER BY 2 DESC").fetchall()]
    errors = [{"error_class": c, "status": s, "images": n, "example": e} for c, s, n, e in db.execute(
        "SELECT error_class, status, COUNT(*), MIN(sha256 || '.' || ext) FROM images"
        f" WHERE status IN ('failed', 'quarantined') AND {_USED} GROUP BY 1, 2 ORDER BY 3 DESC LIMIT 20").fetchall()]
    return {"images": sum(statuses.values()), "files": files, "uses": uses, "statuses": statuses, "kinds": kinds,
            "models": models, "errors": errors}
