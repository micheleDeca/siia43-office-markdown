"""Scansione della cartella di ingresso: quali file ci sono, di che tipo sono davvero, che impronta hanno.

- Il tipo si legge dai primi byte, non dall'estensione: nei corpora reali tanti .xls sono pagine
  HTML, tanti .doc sono RTF, e un .docx con password è un contenitore OLE.
- L'impronta sha256 serve a riconoscere i doppioni (si convertono una volta sola) e a capire se
  un file è cambiato dall'ultima volta. Si calcola con più thread: hashlib lascia libero il GIL.
- È incrementale: se percorso, dimensione e data di modifica sono quelli già nel registro, il
  file non si riapre.

I file con estensione d'ufficio, o senza estensione, si guardano dentro. Gli altri (PDF,
immagini...) si registrano come "skipped" senza aprirli, così il resoconto dice quanti erano.
"""
import hashlib
import os
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import olefile

from siia43.pipeline.router import sniff_unknown

OFFICE_EXTENSIONS = frozenset(
    "doc dot docx docm dotx dotm odt ott rtf "
    "xls xlt xlsx xlsm xltx xltm xlsb ods ots "
    "ppt pps pot pptx pptm ppsx potx odp otp".split())
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_OOXML = (("word/", "docx"), ("xl/", "xlsx"), ("ppt/", "pptx"))
_ODF = {"application/vnd.oasis.opendocument.text": "odt",
        "application/vnd.oasis.opendocument.text-template": "odt",
        "application/vnd.oasis.opendocument.spreadsheet": "ods",
        "application/vnd.oasis.opendocument.spreadsheet-template": "ods",
        "application/vnd.oasis.opendocument.presentation": "odp",
        "application/vnd.oasis.opendocument.presentation-template": "odp"}
_OLE_STREAMS = (("WordDocument", "doc"), ("Workbook", "xls"), ("Book", "xls"), ("PowerPoint Document", "ppt"))
_CHUNK = 1 << 20


@dataclass
class Entry:
    path: str               # relativo alla cartella di ingresso, con "/" come separatore
    size: int
    mtime_ns: int
    office: bool            # da guardare dentro (estensione d'ufficio o nessuna estensione)


def walk(root: Path) -> Iterator[Entry]:
    """Tutti i file sotto root, in ordine alfabetico di percorso. Salta i file nascosti e i collegamenti simbolici."""
    yield from _walk(Path(root), "")


def _walk(folder: Path, prefix: str) -> Iterator[Entry]:
    try:
        with os.scandir(folder) as it:
            items = sorted(it, key=lambda e: e.name)
    except OSError:
        return                                      # cartella illeggibile: la scansione va avanti
    for item in items:
        if item.name.startswith(".") or item.is_symlink():
            continue
        if item.is_dir(follow_symlinks=False):
            yield from _walk(Path(item.path), f"{prefix}{item.name}/")
        elif item.is_file(follow_symlinks=False):
            try:
                st = item.stat(follow_symlinks=False)
            except OSError:
                continue
            extension = item.name.rpartition(".")[2].lower() if "." in item.name else ""
            yield Entry(prefix + item.name, st.st_size, st.st_mtime_ns,
                        extension in OFFICE_EXTENSIONS or not extension)


def sniff_kind(path: Path) -> str:
    """Tipo reale del file. "unknown" se non è un formato d'ufficio che sappiamo riconoscere.

    RTF, HTML e Word per Mac si riconoscono con router.sniff_unknown, lo stesso controllo dei worker.
    Per "unknown" i worker controllano ancora se il file è cifrato (router.is_encrypted).
    """
    try:
        with open(path, "rb") as f:
            head = f.read(8)
        if head == _OLE:
            with olefile.OleFileIO(str(path)) as ole:
                return next((kind for stream, kind in _OLE_STREAMS if ole.exists(stream)), "unknown")
        if head[:4] == b"PK\x03\x04":
            with zipfile.ZipFile(path) as z:
                names = z.namelist()
                if "mimetype" in names:
                    return _ODF.get(z.read("mimetype").decode("ascii", "ignore").strip(), "unknown")
                if "xl/workbook.bin" in names:
                    return "xlsb"                          # Excel binario: passa da LibreOffice
                return next((kind for prefix, kind in _OOXML if any(n.startswith(prefix) for n in names)),
                            "unknown")
        return sniff_unknown(path) or "unknown"           # RTF, HTML, Word per Mac con estensione d'ufficio
    except (OSError, zipfile.BadZipFile, ValueError, KeyError, RuntimeError):
        pass                                               # rovinato: lo dirà il convertitore
    return "unknown"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(_CHUNK):
            digest.update(block)
    return digest.hexdigest()


def inspect(root: Path, entry: Entry) -> tuple[str, str]:
    """(sha256, tipo) di un file d'ufficio."""
    path = Path(root) / entry.path
    return sha256(path), sniff_kind(path)


def inspect_many(root: Path, entries: list[Entry], threads: int = 16) -> Iterator[tuple[Entry, str | None, str | None, str | None]]:
    """(entry, sha256, tipo, errore) per ogni file, nello stesso ordine. Lavora in parallelo a blocchi."""
    with ThreadPoolExecutor(threads) as pool:
        for start in range(0, len(entries), 4 * threads):
            chunk = entries[start:start + 4 * threads]
            futures = [pool.submit(inspect, root, e) for e in chunk]
            for entry, future in zip(chunk, futures):
                try:
                    digest, kind = future.result()
                    yield entry, digest, kind, None
                except OSError as e:
                    yield entry, None, None, f"{type(e).__name__}: {e}"
