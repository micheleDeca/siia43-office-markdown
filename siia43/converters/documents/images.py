"""Le immagini dei documenti: i byte originali, un file per impronta, un link nel Markdown.

I convertitori scrivono nel Markdown un segnaposto `![alt](siia43-img/<sha256>.<ext>)` e restituiscono
le immagini in Result.images. Il worker le salva in USCITA/_immagini e trasforma il segnaposto nel
percorso relativo dal Markdown (place). Le immagini decorative, sotto i MIN_SIDE pixel per lato,
non si salvano e spariscono dal Markdown: icone, puntini degli elenchi, linee.
"""
import hashlib
import io
import os
import re
import struct
from pathlib import Path

from PIL import Image

from siia43.contracts import Picture

TOKEN = "siia43-img"
SKIP = f"{TOKEN}/decorativa"           # segnaposto di un'immagine decorativa: sparisce
IMAGES_DIR = "_immagini"
MIN_SIDE = 64
MAX_BYTES = 64 * 2**20                 # un'immagine più grande è quasi certamente un file rotto

_MAGIC = [
    (b"\x89PNG\r\n\x1a\n", "png"), (b"\xff\xd8\xff", "jpg"), (b"GIF87a", "gif"), (b"GIF89a", "gif"),
    (b"BM", "bmp"), (b"II*\x00", "tif"), (b"MM\x00*", "tif"), (b"\xd7\xcd\xc6\x9a", "wmf"),
]
_TOKEN_RE = re.compile(r"!\[([^\]\n]*)\]\(" + TOKEN + r"/([0-9a-f]{64}\.[a-z0-9]{2,4}|decorativa)\)")


def sniff(data: bytes) -> str | None:
    """Il formato dai primi byte; None se non è un'immagine che sappiamo trattare."""
    for magic, ext in _MAGIC:
        if data.startswith(magic):
            return ext
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if len(data) >= 44 and data[:4] == b"\x01\x00\x00\x00" and data[40:44] == b" EMF":
        return "emf"
    if data[:4] == b"\x01\x00\x09\x00" or data[:4] == b"\x02\x00\x09\x00":    # WMF senza intestazione
        return "wmf"
    return None


def _size(data: bytes, ext: str) -> tuple[int | None, int | None]:
    if ext == "emf":                                  # rettangolo in pixel di riferimento, nell'intestazione
        left, top, right, bottom = struct.unpack_from("<4i", data, 8)
        return max(0, right - left + 1), max(0, bottom - top + 1)
    if ext == "wmf":
        return None, None
    try:
        with Image.open(io.BytesIO(data)) as im:      # legge solo l'intestazione, niente pixel
            return im.size
    except Exception:
        return None, None


def picture(data: bytes | None) -> Picture | None:
    """L'immagine pronta da salvare, None se non è un'immagine. Una decorativa ha sha256 vuoto."""
    if not data or len(data) > MAX_BYTES or (ext := sniff(data)) is None:
        return None
    width, height = _size(data, ext)
    if width is not None and height is not None and (width < MIN_SIDE or height < MIN_SIDE):
        return Picture("", ext, width, height)
    return Picture(hashlib.sha256(data).hexdigest(), ext, width, height, data)


def token(pic: Picture | None, alt: str = "") -> str:
    """Il segnaposto da mettere nel Markdown; stringa vuota se non è un'immagine."""
    if pic is None:
        return ""
    alt = " ".join(alt.replace("[", "(").replace("]", ")").split())[:300]
    target = f"{pic.sha256}.{pic.ext}" if pic.sha256 else "decorativa"
    return f"![{alt}]({TOKEN}/{target})"


class Collector:
    """Le immagini di un documento, senza doppioni, nell'ordine in cui compaiono."""

    def __init__(self):
        self.images: dict[str, Picture] = {}
        self.pending: bytes | None = None

    def add(self, data: bytes | None) -> Picture | None:
        pic = picture(data)
        if pic is not None and pic.sha256:
            self.images.setdefault(pic.sha256, pic)
        return pic


def save(images: list[Picture], folder: Path) -> None:
    """Scrive ogni immagine una volta sola: se il file c'è già (stessa impronta), non si tocca."""
    for pic in images:
        if not pic.sha256 or not pic.data:
            continue
        path = folder / f"{pic.sha256}.{pic.ext}"
        if path.exists():
            continue
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / f".{path.name}.{os.getpid()}.part"
        with open(tmp, "wb") as f:
            f.write(pic.data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)


def place(markdown: str, md_path: Path | None, folder: Path | None) -> str:
    """Trasforma i segnaposto in link relativi al Markdown; senza cartella, nel solito `<!-- image -->`."""
    def link(m: re.Match) -> str:
        alt, target = m[1], m[2]
        if target == "decorativa":
            return ""
        if folder is None or md_path is None:
            return f"<!-- image: {alt} -->" if alt else "<!-- image -->"
        relative = Path(os.path.relpath(folder / target, md_path.parent)).as_posix()
        return f"![{alt}]({relative})"
    out = _TOKEN_RE.sub(link, markdown)
    return re.sub(r"\n{3,}", "\n\n", out) if out != markdown else out
