"""Converte una cartella senza registro: serve per le prove, finché non c'è cli.py.

Uso:  python -m siia43.eval.documents.run_folder INGRESSO USCITA [--workers N] [--limit N]

Scrive in USCITA i Markdown, _outcomes.jsonl (un esito per documento) e _events.jsonl (un
evento per tentativo). Il tipo si legge dall'estensione e dai primi byte: è una versione
minima della scansione, quella vera è pipeline/scan.py.
"""
import argparse
import json
import os
import time
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from typing import get_args

from siia43.contracts import Job, Kind
from siia43.pipeline.router import Router
from siia43.pipeline.workers import WorkerPool

_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_KINDS = set(get_args(Kind)) - {"unknown"}
_OOXML = {"word/": "docx", "ppt/": "pptx", "xl/": "xlsx"}
_ODF = {"text": "odt", "presentation": "odp", "spreadsheet": "ods"}


def guess_kind(path: Path) -> str:
    """Per i contenitori ZIP guarda dentro; per quelli OLE si fida dell'estensione."""
    extension = path.suffix.lower().lstrip(".")
    with open(path, "rb") as f:
        head = f.read(8)
    if head == _OLE:
        return extension if extension in ("doc", "ppt", "xls") else "unknown"
    if head[:4] == b"PK\x03\x04":
        try:
            with zipfile.ZipFile(path) as z:
                names = z.namelist()
                if "mimetype" in names:
                    return _ODF.get(z.read("mimetype").decode("ascii", "ignore").rpartition(".")[2], "unknown")
            return next((kind for prefix, kind in _OOXML.items() if any(n.startswith(prefix) for n in names)), "unknown")
        except (zipfile.BadZipFile, OSError):
            return extension if extension in _KINDS else "unknown"
    return "unknown"


class FolderSource:
    """JobSource su una cartella: un solo tentativo per file, esiti su file JSONL."""

    def __init__(self, files: list[Path], outcomes):
        with ThreadPoolExecutor(16) as threads:          # come farebbe la scansione, prima di cominciare
            self._files = enumerate(zip(files, list(threads.map(guess_kind, files))))
        self._out = outcomes
        self._paths: dict[int, Path] = {}
        self.outcomes: list = []

    def next_jobs(self, n):
        jobs = []
        for i, (path, kind) in self._files:
            jobs.append(Job(i, path, "", kind, 1))
            self._paths[i] = path
            if len(jobs) == n:
                break
        return jobs

    def report(self, outcome):
        self.outcomes.append(outcome)
        self._out.write(json.dumps({"path": str(self._paths.pop(outcome.job_id)), **asdict(outcome)}, default=str) + "\n")


def find_documents(root: Path, kinds: set[str] = _KINDS) -> list[Path]:
    return sorted(Path(d) / f for d, _, files in os.walk(root) for f in files
                  if f.rpartition(".")[2].lower() in kinds and not f.startswith("."))


def convert_folder(root: Path, out: Path, files: list[Path] | None = None, router: Router | None = None, **options):
    """Converte e restituisce (esiti, secondi totali)."""
    root = root.absolute()               # i percorsi relativi dei Job valgono rispetto alla cartella di ingresso
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "_outcomes.jsonl", "w") as outcomes, open(out / "_events.jsonl", "w") as events:
        source = FolderSource(find_documents(root) if files is None else files, outcomes)
        pool = WorkerPool(root, out, router, on_event=lambda e: events.write(json.dumps(e, default=str) + "\n"), **options)
        start = time.perf_counter()
        pool.run(source)
        return source.outcomes, time.perf_counter() - start


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--workers", type=int)
    ap.add_argument("--office-workers", type=int)
    ap.add_argument("--kinds", default=",".join(sorted(_KINDS)), help="formati da convertire, separati da virgola")
    ap.add_argument("--limit", type=int)
    args = ap.parse_args()
    files = find_documents(args.input.absolute(), set(args.kinds.split(",")))[: args.limit]
    outcomes, seconds = convert_folder(args.input, args.output, files,
                                       workers=args.workers, office_workers=args.office_workers)
    print(f"{len(outcomes)} documenti in {seconds:.1f} s ({len(outcomes) / seconds:.1f} al secondo)")
    for (status, error), n in Counter((o.status, o.error_class) for o in outcomes).most_common():
        print(f"  {n:>7}  {status}{f' ({error})' if error else ''}")


if __name__ == "__main__":
    main()
