"""Dal file in _immagini all'immagine da dare al modello: raster dei vettoriali, colori, dimensione."""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

Image.MAX_IMAGE_PIXELS = 300_000_000            # oltre, quasi sicuramente un file rotto o una bomba
VECTOR = {"emf", "wmf"}
MAX_SIDE = 1600                                 # il modello non legge meglio oltre, e costa di più
MIN_SIDE = 64                                   # come converters/documents/images.MIN_SIDE


def raster_path(path: Path) -> Path:
    """Dove sta il PNG di un'immagine vettoriale: accanto, con lo stesso nome."""
    return path.with_suffix(".png")


def rasterize(paths: list[Path], timeout: float = 300) -> None:
    """EMF e WMF in PNG con LibreOffice, a gruppi; i temporanei restano in una cartella che si cancella."""
    todo = [p for p in paths if p.suffix[1:] in VECTOR and not raster_path(p).exists()]
    if not todo:
        return
    program = shutil.which("soffice") or shutil.which("libreoffice")
    if program is None:
        return
    with tempfile.TemporaryDirectory(prefix="siia43-raster-") as tmp:
        tmp = Path(tmp)
        env = {**os.environ, "TMPDIR": str(tmp), "TMP": str(tmp)}
        for start in range(0, len(todo), 200):
            chunk = todo[start:start + 200]
            try:
                subprocess.run([program, f"-env:UserInstallation={(tmp / 'profilo').as_uri()}", "--headless",
                                "--norestore", "--convert-to", "png", "--outdir", str(tmp / "png"), *map(str, chunk)],
                               env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=timeout)
            except subprocess.TimeoutExpired:
                continue
            for p in chunk:
                made = tmp / "png" / f"{p.stem}.png"
                if made.exists():
                    os.replace(made, raster_path(p))


def load(path: Path) -> Image.Image | None:
    """L'immagine pronta per il modello, in RGB e al massimo MAX_SIDE per lato; None se è decorativa."""
    source = raster_path(path) if path.suffix[1:] in VECTOR else path
    with Image.open(source) as im:
        if im.format == "JPEG":
            im.draft("RGB", (MAX_SIDE, MAX_SIDE))  # i JPEG grandi si decodificano già ridotti
        if min(im.size) < MIN_SIDE:
            return None
        im.seek(0)                                # GIF e TIFF animati o a più pagine: la prima
        if im.mode in ("RGBA", "LA", "P"):
            rgba = im.convert("RGBA")
            image = Image.new("RGB", rgba.size, "white")
            image.paste(rgba, mask=rgba.getchannel("A"))   # le trasparenze su bianco, come nella pagina
        else:
            image = im.convert("RGB")
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    return image
