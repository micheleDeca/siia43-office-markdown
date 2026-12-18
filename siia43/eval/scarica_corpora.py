"""Scarica i corpora per la prova su oltre 100.000 file, in modo ripetibile.

Tutto finisce in `corpora/` (su /mnt/dati, mai sul disco di sistema): anche gli archivi, che si
cancellano appena estratti. Si può rilanciare: quello che c'è già non si riscarica. Alla fine
`corpora/ELENCO-100k.tsv` dice, per ogni file nuovo, fonte, percorso, dimensione e sha256.

I file sono dati non fidati: qui si aprono solo gli archivi zip, e di ogni voce si tiene il nome
finale (mai il percorso), solo per le estensioni Office e sotto i 500 MB.

    python -I siia43/eval/scarica_corpora.py corpora [--govdocs 80] [--docx 35000]
"""
import argparse
import hashlib
import random
import re
import sys
import time
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock

HEADERS = {"User-Agent": "siia43-corpus/1.0"}
GOVDOCS = "https://digitalcorpora.s3.amazonaws.com/corpora/files/govdocs1/zipfiles/{:03d}.zip"
NAPIER = "https://s3.eu-north-1.amazonaws.com/napierone.com/NapierOne/Data/{}.zip"
NAPIER_SETS = ["DOC/DOC-total", "DOCX/DOCX-total", "PPT/PPT-total", "PPTX/PPTX-total", "XLS/XLS-total",
               "XLSX/XLSX-total", "ODS/ODS-total", "DOC/DOC-PASSWORD-small", "DOCX/DOCX-PASSWORD-small",
               "DOC/DOC-NOMAGIC-small", "DOCX/DOCX-NOMAGIC-small"]
DOCX_LIST = "https://api.docxcorp.us/manifest"
DOCX_URL = re.compile(r"https://docxcorp\.us/documents/([0-9a-f]{64})\.docx")
OFFICE = {".doc", ".dot", ".docx", ".docm", ".dotx", ".xls", ".xlsx", ".xlsm", ".xlsb", ".ppt", ".pps",
          ".pptx", ".pptm", ".ppsx", ".odt", ".ods", ".odp", ".rtf"}
MAX_BYTES = 500 * 2**20
SEED = 43

_lock = Lock()
_out = None                     # ELENCO-100k.tsv, scritto riga per riga
_count = 0


def log(message: str) -> None:
    print(time.strftime("%H:%M:%S"), message, flush=True)


def fetch(url: str, dest: Path, tries: int = 4) -> Path:
    """Scarica in dest.part e poi rinomina: un file a metà non sembra mai finito."""
    if dest.exists():
        return dest
    part = dest.with_name(dest.name + ".part")
    for attempt in range(1, tries + 1):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=120) as r, \
                    open(part, "wb") as out:
                while chunk := r.read(1 << 20):
                    out.write(chunk)
            part.rename(dest)
            return dest
        except Exception as e:                       # rete: si riprova con pause crescenti
            if attempt == tries:
                part.unlink(missing_ok=True)
                raise RuntimeError(f"{url}: {e}") from e
            time.sleep(10 * attempt)
    return dest


def _record(source: str, path: Path, root: Path) -> None:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    global _count
    with _lock:
        _out.write(f"{source}\t{path.relative_to(root)}\t{path.stat().st_size}\t{h.hexdigest()}\n")
        _out.flush()
        _count += 1


def extract(archive: Path, folder: Path, source: str, root: Path) -> int:
    """Tiene solo i file Office, col solo nome finale; poi cancella l'archivio."""
    folder.mkdir(parents=True, exist_ok=True)
    kept = 0
    with zipfile.ZipFile(archive) as zf:
        for info in zf.infolist():
            name = Path(info.filename.replace("\\", "/")).name
            suffix = Path(name).suffix.lower()
            if info.is_dir() or suffix not in OFFICE or info.file_size > MAX_BYTES or name.startswith("."):
                continue
            target, n = folder / name, 1
            while target.exists():
                target, n = folder / f"{Path(name).stem}-{n}{suffix}", n + 1
            tmp = target.with_name(target.name + ".part")
            written = 0
            with zf.open(info) as src, open(tmp, "wb") as out:
                while chunk := src.read(1 << 20):
                    written += len(chunk)
                    if written > MAX_BYTES:
                        break
                    out.write(chunk)
            if written > MAX_BYTES:
                tmp.unlink()
                continue
            tmp.rename(target)
            _record(source, target, root)
            kept += 1
    (folder / ".fatto").touch()
    archive.unlink()
    return kept


def zip_job(url: str, folder: Path, source: str, root: Path) -> None:
    if (folder / ".fatto").exists():
        return
    archive = fetch(url, root / "_zip" / (source.replace("/", "_") + ".zip"))
    log(f"{source}: {extract(archive, folder, source, root)} file Office")


def docx_job(url: str, folder: Path, root: Path) -> None:
    digest = DOCX_URL.fullmatch(url).group(1)
    dest = folder / digest[:2] / f"{digest}.docx"
    if dest.exists():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    fetch(url, dest, tries=3)
    _record("docx-corpus", dest, root)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path, help="cartella corpora/")
    ap.add_argument("--govdocs", type=int, default=300, help="archivi di GovDocs1 da 001 in poi")
    ap.add_argument("--docx", type=int, default=0, help=".docx scelti a caso da docx-corpus")
    args = ap.parse_args()
    root = args.root.resolve()
    (root / "_zip").mkdir(parents=True, exist_ok=True)
    global _out
    _out = open(root / "ELENCO-100k.tsv", "a", encoding="utf-8")
    errors = 0

    jobs = [(NAPIER.format(s), root / "napierone" / s.split("/")[1], "napierone/" + s.split("/")[1]) for s in NAPIER_SETS]
    jobs += [(GOVDOCS.format(i), root / "govdocs1" / f"{i:03d}", f"govdocs1/{i:03d}") for i in range(1, args.govdocs + 1)]

    listing = fetch(DOCX_LIST, root / "docx-corpus" / "elenco-completo.txt")
    urls = sorted(u for u in listing.read_text().split() if DOCX_URL.fullmatch(u))
    chosen = random.Random(SEED).sample(urls, min(args.docx, len(urls)))
    log(f"{len(jobs)} archivi, {len(chosen)} .docx su {len(urls)}")

    with ThreadPoolExecutor(6) as zips, ThreadPoolExecutor(8) as docs:
        futures = [zips.submit(zip_job, url, folder, source, root) for url, folder, source in jobs]
        futures += [docs.submit(docx_job, url, root / "docx-corpus", root) for url in chosen]
        for i, f in enumerate(futures, 1):
            try:
                f.result()
            except Exception as e:
                errors += 1
                log(f"ERRORE {e}")
            if i % 5000 == 0:
                log(f"{i}/{len(futures)} fatti")

    _out.close()
    log(f"finito: {_count} file nuovi, {errors} errori")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
