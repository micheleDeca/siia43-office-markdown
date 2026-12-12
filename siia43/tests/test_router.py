import zipfile

import pytest

from siia43.pipeline.router import ConfigError, Router, has_notes, is_encrypted, sniff_unknown
from siia43.tests.conftest import FAKES

ALL = ["docx", "odt", "doc", "rtf", "pptx", "odp", "ppt", "xlsx", "xls", "ods", "html"]


def tools(steps):
    return [f"{s.tool}:{s.to_kind}" if s.to_kind else s.tool for s in steps]


def test_shipped_config_covers_every_format():
    router = Router.from_yaml()
    assert all(router.plan(kind, 1000) for kind in [*ALL, "rtf", "html", "xlsb"])
    assert tools(router.plan("doc", 1000))[0] == "libreoffice:docx"
    assert tools(router.plan("xlsb", 1000)) == ["libreoffice:xlsx", "sheets"]


def test_first_matching_rule_wins():
    router = Router({"converters": FAKES, "rules": [
        {"kind": ALL, "when": {"min_mb": 5}, "use": ["good"], "timeout_s": 300}, {"kind": ALL, "use": ["failing", "good"]}]})
    assert tools(router.plan("docx", 6_000_000)) == ["good"] and router.plan("docx", 6_000_000)[0].timeout_s == 300
    assert tools(router.plan("docx", 1000)) == ["failing", "good"]
    assert router.plan("sconosciuto", 1) == ()


def test_converted_files_do_not_go_back_to_libreoffice():
    router = Router({"converters": FAKES, "rules": [{"kind": ALL[:2], "use": ["good", "libreoffice:pptx"]},
                                                    {"kind": ALL[2:], "use": ["good"]}]})
    assert tools(router.plan_converted("docx", 1)) == ["good"]


def test_missing_converter_is_skipped():
    converters = {**FAKES, "sheets": {"class": "siia43.converters.non_esiste:X"}}
    router = Router({"converters": converters, "rules": [{"kind": ALL, "use": ["sheets", "good"]}]})
    assert tools(router.plan("xlsx", 1)) == ["good"] and "sheets" not in router.converters


@pytest.mark.parametrize("name, xml, expected", [
    ("word/footnotes.xml", '<w:footnote w:id="1"><w:p/></w:footnote>', True),
    ("word/endnotes.xml", '<w:endnote w:id="2" >', True),
    ("word/footnotes.xml", '<w:footnote w:type="separator" w:id="-1"/><w:footnote w:id="0" w:type="x">', False),
    ("content.xml", "x" * (1 << 20) + '<text:note text:id="1">', True),
    ("content.xml", "x" * ((1 << 20) - 5) + '<text:note text:id="1">', True),       # a cavallo di due blocchi
    ("content.xml", "<text:notes-configuration/>", False)])
def test_notes_choose_the_tool(tmp_path, name, xml, expected):
    path = tmp_path / "x.docx"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(name, xml)
    assert has_notes(path) == expected
    assert Router.from_yaml().plan("docx", 1, path)[0].tool == ("pandoc" if expected else "docling")


def test_notes_on_a_damaged_file(tmp_path):
    path = tmp_path / "x.docx"
    path.write_bytes(b"PK\x03\x04 rotto")
    assert not has_notes(path)


@pytest.mark.parametrize("rules", [
    [{"kind": ALL, "use": ["good"]}, {"kind": ALL, "when": {"has": "refusi"}, "use": ["good"]}],
    [{"kind": ALL, "use": ["inesistente"]}], [{"kind": ALL, "use": []}], [{"kind": ["pdf"], "use": ["good"]}],
    [{"kind": ALL, "use": ["good"], "timeot_s": 3}], [{"kind": ALL[1:], "use": ["good"]}],
    [{"kind": ALL, "when": {"min_mb": 1}, "use": ["good"]}], [{"kind": ALL, "use": ["libreoffice"]}],
    [{"kind": ALL, "use": ["good"]}, {"kind": "rtf", "use": ["libreoffice:rtf"]}],
    [{"kind": ALL, "use": ["good"]}, {"kind": "xlsb", "use": ["libreoffice:html"]}]])
def test_wrong_config_is_refused(rules):
    with pytest.raises(ConfigError):
        Router({"converters": FAKES, "rules": rules})


@pytest.mark.parametrize("content, kind", [
    (b"{\\rtf1\\ansi ciao}", "rtf"), (b"\xef\xbb\xbf <!DOCTYPE html><html>", "html"), (b"<!-- x --><HTML>", "html"),
    ("<html>".encode("utf-16"), "html"), (b"\xfe\x37\x00\x23", "doc"), (b"%PDF-1.4", None), (b"testo", None)])
def test_sniff(tmp_path, content, kind):
    path = tmp_path / "x.doc"
    path.write_bytes(content)
    assert sniff_unknown(path) == kind
    assert not is_encrypted(path)


@pytest.mark.parametrize("names, kind", [(["xl/workbook.bin", "xl/worksheets/sheet1.bin"], "xlsb"),
                                         (["xl/workbook.xml"], None), (["mimetype"], None)])
def test_sniff_zip(tmp_path, names, kind):
    path = tmp_path / "x.xlsx"
    with zipfile.ZipFile(path, "w") as z:
        for name in names:
            z.writestr(name, "x")
    assert sniff_unknown(path) == kind
    path.write_bytes(b"PK\x03\x04 rovinato")
    assert sniff_unknown(path) is None
