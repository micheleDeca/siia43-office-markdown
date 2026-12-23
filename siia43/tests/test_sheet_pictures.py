"""Le immagini nei fogli di calcolo: byte originali, foglio e riga giusti, per .xlsx, .ods e .xls."""
import io
import zipfile

import openpyxl
import pytest
from openpyxl.drawing.image import Image as SheetImage
from PIL import Image

from siia43.converters.documents.images import picture
from siia43.converters.sheets import SheetsConverter
from siia43.converters.sheets import pictures


def png(colour, size=(120, 90)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, "PNG")
    return out.getvalue()


RED, GREEN, TINY = png("red"), png("green"), png("blue", (20, 20))


def book(path):
    """Vendite: tabella, immagine rossa, un'altra tabella, la rossa di nuovo. Solo foto: la verde. Un'icona."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Vendite"
    for row in (["Mese", "Euro"], ["gennaio", 10], ["febbraio", 20]):
        ws.append(row)
    for r, row in enumerate((["Zona", "Pezzi"], ["nord", 1], ["sud", 2]), 20):
        for c, v in enumerate(row, 1):
            ws.cell(r, c, v)
    ws.add_image(SheetImage(io.BytesIO(RED)), "A6")
    ws.add_image(SheetImage(io.BytesIO(RED)), "A40")
    ws.add_image(SheetImage(io.BytesIO(TINY)), "D1")
    wb.create_sheet("Solo foto").add_image(SheetImage(io.BytesIO(GREEN)), "B2")
    wb.create_sheet("Vuoto")
    wb.save(path)


def check(result):
    red, green = result.images
    assert (red.width, red.height) == (120, 90) and green.sha256 != red.sha256
    md = result.markdown
    assert md.count("siia43-img/") == 2                                  # niente icona, niente ripetizione
    assert md.index("febbraio") < md.index(red.sha256) < md.index("Zona") < md.index("## Solo foto")
    assert md.index("## Solo foto") < md.index(green.sha256) < md.index("## Vuoto")
    assert md.count("_Foglio vuoto._") == 1


def test_xlsx(tmp_path):
    book(tmp_path / "a.xlsx")
    result = SheetsConverter().convert(tmp_path / "a.xlsx")
    check(result)
    assert [p.data for p in result.images] == [RED, GREEN]


@pytest.mark.parametrize("target", ["ods", "xls"])
def test_ods_and_xls_written_by_libreoffice(tmp_path, target):
    from siia43.pipeline.libreoffice import Office, OfficeError
    book(tmp_path / "a.xlsx")
    try:
        office = Office(tmp_path / "profilo")
    except OfficeError as e:
        pytest.skip(str(e))
    try:
        office.convert(tmp_path / "a.xlsx", tmp_path / f"b.{target}", target)
    finally:
        office.close()
    check(SheetsConverter().convert(tmp_path / f"b.{target}"))


def test_broken_drawing_keeps_the_cells(tmp_path, monkeypatch):
    book(tmp_path / "a.xlsx")

    def broken(*_):
        raise ValueError("disegno rotto")
    monkeypatch.setattr(pictures, "_xlsx", broken)
    result = SheetsConverter().convert(tmp_path / "a.xlsx")
    assert "febbraio" in result.markdown and result.images == []
    assert any("immagini non lette" in w for w in result.warnings)


def test_drawing_that_points_nowhere(tmp_path):
    book(tmp_path / "a.xlsx")
    with zipfile.ZipFile(tmp_path / "a.xlsx") as z, zipfile.ZipFile(tmp_path / "b.xlsx", "w") as out:
        for n in z.namelist():
            if not n.startswith("xl/media/"):
                out.writestr(n, z.read(n))
    result = SheetsConverter().convert(tmp_path / "b.xlsx")
    assert "febbraio" in result.markdown and result.images == []


@pytest.mark.parametrize("alt, kept", [(r"C:\Users\mario.rossi\foto.png", ""), ("https://x.it/a.png", ""),
                                       (" Logo dell'ente ", "Logo dell'ente")])
def test_alt_text_never_shows_where_the_file_was(tmp_path, monkeypatch, alt, kept):
    monkeypatch.setattr(pictures, "_xlsx", lambda *_: {"F": [(0, alt, RED)]})
    (placed,) = pictures.read_pictures(tmp_path / "a.xlsx")["F"]
    assert placed.alt == kept and placed.picture.sha256 == picture(RED).sha256
