"""I convertitori veri, su documenti generati qui. Durano qualche secondo: importano Docling."""
import hashlib
import random
import shutil
from pathlib import Path

import pypandoc
import pytest
from docx import Document
from docx.oxml import parse_xml
from PIL import Image

from siia43.converters.documents import docling_adapter
from siia43.converters.documents.docling_adapter import DoclingConverter
from siia43.converters.documents.markitdown_adapter import MarkItDownConverter
from siia43.converters.documents.pandoc_adapter import PandocConverter, PandocError
from siia43.eval.documents.metrics import parse, score
from siia43.eval.documents.synth import make_document, make_slides
from siia43.pipeline.libreoffice import Office, OfficeError
from siia43.pipeline.router import Router, is_encrypted
from siia43.pipeline.workers import WorkerPool
from siia43.contracts import Job
from siia43.tests.fakes import ListSource

CORPORA = Path(__file__).parents[2] / "corpora"
needs_office = pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice non installato")
needs_corpora = pytest.mark.skipif(not CORPORA.exists(), reason="corpora non scaricati")


@pytest.fixture(scope="module", params=[PandocConverter, DoclingConverter, MarkItDownConverter], ids=lambda c: c.name)
def converter(request):
    return request.param()


@pytest.fixture(scope="module")
def docling():
    return DoclingConverter()


@pytest.fixture
def pandoc():
    converter = PandocConverter()
    yield converter
    converter.close()


@pytest.fixture(scope="module")
def office(tmp_path_factory):
    office = Office(tmp_path_factory.mktemp("profile"))
    yield office
    office.close()


# --- fedeltà ---

@pytest.mark.parametrize("seed", range(4))
def test_docx_structure_is_identical_with_every_tool(converter, tmp_path, seed):
    reference = make_document(tmp_path / "x.docx", random.Random(seed))
    scores = score(reference, converter.convert(tmp_path / "x.docx").markdown)
    assert all(v is None or v > 0.995 for v in scores.values()), scores


def test_slides(docling, tmp_path):
    reference = make_slides(tmp_path / "x.pptx", random.Random(1))
    markdown = docling.convert(tmp_path / "x.pptx").markdown
    assert all(v is None or v == 1 for v in score(reference, markdown).values())
    assert markdown.count("<!-- slide ") == reference.count("<!-- slide ") and "> **Note:** " in markdown


def test_pandoc_keeps_footnotes_in_place(pandoc, tmp_path):
    pypandoc.convert_text("Prima[^1] dopo.\n\n[^1]: Testo della nota.", "docx", "md", outputfile=tmp_path / "x.docx")
    markdown = pandoc.convert(tmp_path / "x.docx").markdown
    assert "Prima[^1] dopo." in markdown and "[^1]: Testo della nota." in markdown
    assert Router.from_yaml().plan("docx", 1, tmp_path / "x.docx")[0].tool == "pandoc"


def test_docling_keeps_text_boxes(docling, tmp_path):
    document = Document()
    document.add_paragraph("Fuori")._p.append(parse_xml(
        '<w:r xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:v="urn:schemas-microsoft-com:vml">'
        "<w:pict><v:shape><v:textbox><w:txbxContent><w:p><w:r><w:t>Dentro la casella</w:t></w:r></w:p></w:txbxContent>"
        "</v:textbox></v:shape></w:pict></w:r>"))
    document.save(tmp_path / "x.docx")
    assert "Dentro la casella" in docling.convert(tmp_path / "x.docx").markdown


def test_docling_does_not_encode_images(docling, tmp_path, monkeypatch):
    """Se un aggiornamento di Docling scavalca la nostra modifica, questo test se ne accorge."""
    def forbidden(*args, **kwargs):
        raise AssertionError("Docling sta ricodificando le immagini")
    monkeypatch.setattr("docling_core.types.doc.document.ImageRef.from_pil", forbidden)
    Image.new("RGB", (64, 64), "red").save(tmp_path / "x.png")
    document = Document()
    document.add_paragraph("Testo")
    document.add_picture(str(tmp_path / "x.png"))
    document.save(tmp_path / "x.docx")
    result = docling.convert(tmp_path / "x.docx")
    data = (tmp_path / "x.png").read_bytes()                  # i byte originali, non ricodificati
    sha = hashlib.sha256(data).hexdigest()
    assert result.markdown == f"Testo\n\n![](siia43-img/{sha}.png)\n"
    assert [(p.sha256, p.data) for p in result.images] == [(sha, data)]
    assert docling_adapter.msword_backend.get_docx_to_pdf_converter() is None


# --- il processo Pandoc che resta acceso ---

def test_pandoc_survives_a_damaged_file(pandoc, tmp_path):
    (tmp_path / "rotto.docx").write_bytes(b"PK\x03\x04 non e' uno zip")
    make_document(tmp_path / "x.docx", random.Random(0))
    with pytest.raises(PandocError):
        pandoc.convert(tmp_path / "rotto.docx")
    process = pandoc._process
    assert pandoc.convert(tmp_path / "x.docx").markdown and pandoc._process is process


def test_pandoc_restarts_if_it_dies(pandoc, tmp_path):
    make_document(tmp_path / "x.docx", random.Random(0))
    before = pandoc.convert(tmp_path / "x.docx").markdown
    pandoc._process.kill()
    pandoc._process.wait()
    assert pandoc.convert(tmp_path / "x.docx").markdown == before


# --- LibreOffice ---

@needs_office
def test_legacy_round_trip(office, docling, tmp_path):
    reference = make_document(tmp_path / "x.docx", random.Random(2))
    office.convert(tmp_path / "x.docx", tmp_path / "x.doc", "doc")
    office.convert(tmp_path / "x.doc", tmp_path / "y.docx", "docx")
    got = docling.convert(tmp_path / "y.docx").markdown
    assert parse(got).headings == parse(reference).headings and parse(got).tables == parse(reference).tables


@needs_office
def test_pdf_export_for_annotation(office, tmp_path):
    """Una pagina per diapositiva, nascoste comprese, e le note del relatore di ognuna."""
    from pptx import Presentation
    deck = Presentation()
    for i in range(3):
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text = f"Diapositiva {i + 1}"
    deck.slides[0].notes_slide.notes_text_frame.text = "nota uno"
    deck.slides[1]._element.set("show", "0")
    deck.save(tmp_path / "p.pptx")
    assert office.export_pdf(tmp_path / "p.pptx", tmp_path / "p.pdf") == ["nota uno", "", ""]
    if shutil.which("pdftotext"):
        import subprocess
        pages = subprocess.run(["pdftotext", tmp_path / "p.pdf", "-"], capture_output=True, text=True).stdout.split("\f")
        assert [p.strip() for p in pages[:3]] == ["Diapositiva 1", "Diapositiva 2", "Diapositiva 3"]
    make_document(tmp_path / "d.docx", random.Random(4))
    assert office.export_pdf(tmp_path / "d.docx", tmp_path / "d.pdf") is None
    assert (tmp_path / "d.pdf").read_bytes().startswith(b"%PDF")


@needs_office
def test_temp_files_stay_in_profile(office):
    """LibreOffice scrive i suoi temporanei nel profilo, non in /tmp: un LibreOffice ucciso non lascia niente sul disco di sistema."""
    ours = list(office.temp_dir.glob("lu*.tmp"))     # il pid nel nome è quello di soffice.bin, non dello script
    assert ours
    for d in ours:
        pid = d.name[2:].split("o")[0]
        assert not list(Path("/tmp").glob(f"lu{pid}*.tmp"))


@needs_office
def test_file_name_fields_show_no_path(office, tmp_path):
    """LibreOffice ricalcola il campo all'apertura: il percorso sarebbe quello della copia di lavoro."""
    import zipfile
    from docx.oxml.ns import nsdecls
    folder = tmp_path / "copia di lavoro"
    folder.mkdir()
    document = Document()
    paragraph = document.add_paragraph("Riferimento: ")
    paragraph._p.append(parse_xml(f'<w:fldSimple {nsdecls("w")} w:instr=" FILENAME \\p ">'
                                  '<w:r><w:t>C:\\vecchio\\Relazione finale.docx</w:t></w:r></w:fldSimple>'))
    document.save(folder / "Relazione finale.docx")
    office.convert(folder / "Relazione finale.docx", tmp_path / "out.odt", "odt")
    content = zipfile.ZipFile(tmp_path / "out.odt").read("content.xml").decode()
    assert "<text:file-name" in content and "Relazione finale.docx" in content
    assert str(folder) not in content and "vecchio" not in content


@needs_office
def test_damaged_legacy_file(office, tmp_path):
    (tmp_path / "x.doc").write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600)
    with pytest.raises(OfficeError):
        office.convert(tmp_path / "x.doc", tmp_path / "x.docx", "docx")


@needs_office
def test_whole_pipeline_with_the_shipped_config(office, tmp_path):
    root = tmp_path / "in"
    root.mkdir()
    reference = make_document(root / "a.docx", random.Random(3))
    office.convert(root / "a.docx", root / "a.doc", "doc")
    office.convert(root / "a.docx", root / "a.odt", "odt")
    before = sorted(p.name for p in root.iterdir())
    source = ListSource([Job(i, p, "", p.suffix[1:], 1) for i, p in enumerate(sorted(root.iterdir()))])
    WorkerPool(root, tmp_path / "out", workers=2, scratch_root=tmp_path).run(source)
    assert [o.status for o in source.outcomes] == ["done"] * 3, source.outcomes
    for kind in ("docx", "doc", "odt"):
        assert score(reference, (tmp_path / "out" / f"a.{kind}.md").read_text())["text"] > 0.99
    assert sorted(p.name for p in root.iterdir()) == before              # la cartella d'ingresso non si tocca


# --- .xlsb ---

@needs_office
@needs_corpora
def test_xlsb_files_from_apache_poi(tmp_path):
    """11 .xlsb pubblici di Apache POI: uno fa andare in panico calamine, uno ha la password."""
    folder = CORPORA / "xlsb-poi"
    if not folder.exists():
        pytest.skip("corpora/xlsb-poi non scaricata")
    jobs = [Job(i, p.relative_to(folder), f"sha{i}", "unknown", 1) for i, p in enumerate(sorted(folder.iterdir()))]
    source = ListSource(jobs)
    WorkerPool(folder, tmp_path / "out", workers=2, scratch_root=tmp_path).run(source)
    outcomes = {jobs[o.job_id].path.name: o for o in source.outcomes}
    assert outcomes.pop("protected_passtika.xlsb").error_class == "Encrypted"
    assert {o.status for o in outcomes.values()} == {"done"}
    assert {o.tool.split()[0] for o in outcomes.values()} == {"libreoffice"}


# --- password ---

@needs_corpora
@pytest.mark.parametrize("folder", ["DOC", "DOCX", "PPT"])
def test_password_is_recognised(folder):
    assert all(map(is_encrypted, (CORPORA / "napierone" / f"{folder}-PASSWORD-tiny").iterdir()))
    assert not any(map(is_encrypted, (CORPORA / "napierone" / f"{folder}-tiny").iterdir()))
