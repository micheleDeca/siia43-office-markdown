"""Immagini nei documenti: byte originali, decorative tolte, un file per impronta, link relativi."""
import hashlib
import io
import struct
from pathlib import Path

from docx import Document
from PIL import Image
from pptx import Presentation
from pptx.util import Inches

from siia43.contracts import Picture
from siia43.converters.documents import images

def png(width: int, height: int, color: str = "red") -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buffer, "PNG")
    return buffer.getvalue()


def emf(width: int, height: int) -> bytes:
    header = struct.pack("<II4i4i", 1, 88, 0, 0, width - 1, height - 1, 0, 0, 100, 100)
    return header + b"\x00" * (40 - len(header)) + b" EMF" + b"\x00" * 44


# --- il modulo images ---

def test_picture_reads_format_and_size_without_pixels():
    data = png(200, 100)
    pic = images.picture(data)
    assert (pic.ext, pic.width, pic.height) == ("png", 200, 100)
    assert pic.sha256 == hashlib.sha256(data).hexdigest() and pic.data == data
    vector = images.picture(emf(300, 150))
    assert (vector.ext, vector.width, vector.height) == ("emf", 300, 150)
    assert images.picture(b"non sono un'immagine") is None
    assert images.picture(None) is None


def test_small_pictures_are_decorative():
    pic = images.picture(png(40, 300))
    assert pic.sha256 == "" and pic.data == b""
    assert images.token(pic) == f"![]({images.TOKEN}/decorativa)"


def test_place_writes_relative_links_and_drops_decorative(tmp_path):
    pic = images.picture(png(100, 100))
    text = f"Prima\n\n{images.token(pic, 'Un [grafico]')}\n\n{images.token(images.picture(png(8, 8)))}\n\nDopo\n"
    out = images.place(text, tmp_path / "a" / "b" / "x.docx.md", tmp_path / images.IMAGES_DIR)
    assert out == f"Prima\n\n![Un (grafico)](../../_immagini/{pic.sha256}.png)\n\nDopo\n"
    assert images.place(text, None, None) == "Prima\n\n<!-- image: Un (grafico) -->\n\nDopo\n"


def test_save_writes_each_picture_once(tmp_path):
    pic = images.picture(png(100, 100))
    folder = tmp_path / images.IMAGES_DIR
    images.save([pic, pic, images.picture(png(5, 5))], folder)
    path = folder / f"{pic.sha256}.png"
    assert path.read_bytes() == pic.data and len(list(folder.iterdir())) == 1
    before = path.stat().st_mtime_ns
    images.save([pic], folder)
    assert path.stat().st_mtime_ns == before


# --- i convertitori ---

def word_with_pictures(tmp_path: Path) -> tuple[Path, bytes]:
    big = png(160, 90, "blue")
    (tmp_path / "big.png").write_bytes(big)
    (tmp_path / "tiny.png").write_bytes(png(10, 10))
    document = Document()
    document.add_paragraph("Testo prima")
    document.add_picture(str(tmp_path / "big.png"))
    document.add_picture(str(tmp_path / "tiny.png"))
    document.add_paragraph("Testo dopo")
    document.save(tmp_path / "x.docx")
    return tmp_path / "x.docx", big


def check(result, big: bytes) -> None:
    sha = hashlib.sha256(big).hexdigest()
    assert f"](siia43-img/{sha}.png)" in result.markdown
    assert "decorativa" not in images.place(result.markdown, None, None)
    assert [(p.sha256, p.data) for p in result.images] == [(sha, big)]


def test_docling_keeps_word_pictures(tmp_path):
    from siia43.converters.documents.docling_adapter import DoclingConverter
    path, big = word_with_pictures(tmp_path)
    check(DoclingConverter().convert(path), big)


def test_pandoc_keeps_word_pictures(tmp_path):
    from siia43.converters.documents.pandoc_adapter import PandocConverter
    path, big = word_with_pictures(tmp_path)
    converter = PandocConverter()
    try:
        check(converter.convert(path), big)
    finally:
        converter.close()


def test_markitdown_keeps_word_pictures(tmp_path):
    from siia43.converters.documents.markitdown_adapter import MarkItDownConverter
    path, big = word_with_pictures(tmp_path)
    check(MarkItDownConverter().convert(path), big)


def test_docling_keeps_slide_pictures_once(tmp_path):
    from siia43.converters.documents.docling_adapter import DoclingConverter
    logo = png(120, 120, "green")
    (tmp_path / "logo.png").write_bytes(logo)
    deck = Presentation()
    for _ in range(3):                                 # lo stesso logo su tre diapositive
        slide = deck.slides.add_slide(deck.slide_layouts[5])
        slide.shapes.title.text = "Titolo"
        slide.shapes.add_picture(str(tmp_path / "logo.png"), Inches(1), Inches(1))
    deck.save(tmp_path / "x.pptx")
    result = DoclingConverter().convert(tmp_path / "x.pptx")
    sha = hashlib.sha256(logo).hexdigest()
    assert result.markdown.count(f"siia43-img/{sha}.png") == 3
    assert [p.sha256 for p in result.images] == [sha]


# --- nel worker ---

def test_worker_saves_pictures_and_links_them(tmp_path):
    from siia43.pipeline.router import ConverterSpec
    from siia43.pipeline.worker import Task, _Runner
    path, big = word_with_pictures(tmp_path)
    spec = ConverterSpec("docling", "siia43.converters.documents.docling_adapter:DoclingConverter", {})
    runner = _Runner({"docling": spec}, tmp_path / "scratch")
    target = tmp_path / "uscita" / "cartella" / "x.docx.md"
    folder = tmp_path / "uscita" / images.IMAGES_DIR
    reply = runner.run(Task("docling", path, "docx", target, tmp_path / "scartato.md", images_dir=folder))
    sha = hashlib.sha256(big).hexdigest()
    assert reply.status == "ok", reply.error
    assert f"![](../{images.IMAGES_DIR}/{sha}.png)" in target.read_text()
    assert (folder / f"{sha}.png").read_bytes() == big
    assert reply.images == [Picture(sha, "png", 160, 90)]
