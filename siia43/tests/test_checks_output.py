from pathlib import Path

import pytest

from siia43.pipeline.checks import check_output, source_chars
from siia43.pipeline.output import output_path, write_atomic
from siia43.tests.conftest import minimal_docx


def test_ratio_decides():
    assert check_output("abcdefgh", 10, 0.6).ok
    short = check_output("abc", 10, 0.6)
    assert not short.ok and short.ratio == pytest.approx(0.3)
    assert not check_output("<!-- image -->", 10, 0.6).ok          # i segnaposto non sono testo
    assert check_output("", 0, 0.6).ok                              # documento di sole immagini
    assert not check_output("", None, 0.6).ok and check_output("x", None, 0.6).ok


def test_source_chars_ignores_textbox_duplicates(tmp_path):
    path = tmp_path / "a.docx"
    minimal_docx(path, "per&#242;</w:t><mc:Fallback><w:t>doppio</w:t></mc:Fallback><w:t xml:space='preserve'> ok")
    assert source_chars(path, "docx") == 6
    assert source_chars(path, "xls") is None


def test_output_path_mirrors_the_input_tree():
    root, out = Path("/dati/in"), Path("/dati/out")
    assert output_path(Path("a/b.doc"), root, out) == Path("/dati/out/a/b.doc.md")
    assert output_path(Path("/dati/in/a/b.docx"), root, out) == Path("/dati/out/a/b.docx.md")
    for bad in ("/etc/passwd", "../x.doc"):
        with pytest.raises(ValueError):
            output_path(Path(bad), root, out)
    long = output_path(Path("è" * 125 + ".doc"), root, out)
    assert len(long.name.encode()) <= 240 and long.name.endswith(".md")


def test_write_atomic_replaces_and_cleans(tmp_path):
    path = tmp_path / "sub" / "a.md"
    write_atomic(path, "uno")
    write_atomic(path, "due \udcff")                                # surrogato: non deve far fallire la scrittura
    assert path.read_text() == "due ?" and [p.name for p in path.parent.iterdir()] == ["a.md"]
