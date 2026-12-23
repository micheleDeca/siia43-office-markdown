"""La misura della lettura delle immagini: metriche, e il giro completo leggi -> misura con il lettore finto."""
import json

import pytest
import yaml
from PIL import Image

from siia43.eval.images import bench, metrics
from siia43.tests.image_fakes import TEXT

FAKE = "siia43.tests.image_fakes:Fake"


def test_syntax_and_leaders_do_not_count():
    assert metrics.plain("# Indice\n\n- Capitolo 1 ........ 7\n") == "Indice Capitolo 1 7"
    assert metrics.cer("Uno due\ntre", "**Uno** due tre") == 0
    assert metrics.cer("abcd", "abxd") == 0.25
    assert metrics.cer("abc", "una risposta molto più lunga") == 1.0          # al massimo 1 per immagine
    assert metrics.wer("uno due tre quattro", "uno tre tre quattro") == 0.25


def test_tables_are_compared_cell_by_cell():
    ref = "| a | b |\n| --- | --- |\n| 1 | 2 |\n"
    assert metrics.tables(ref, "<table><tr><td>a</td><td>b</td></tr><tr><td>1</td><td>2</td></tr></table>") == 1
    assert metrics.tables(ref, "a b 1 2") == 0
    assert 0 < metrics.tables(ref, "| a | b |\n| --- | --- |\n| 1 | 3 |\n") < 1
    assert metrics.tables("solo testo", ref) is None


@pytest.mark.parametrize("answer, threshold, expected", [
    ({"tipo": "testo", "testo": "x", "accordo": 0.9}, 0.6, "testo"),
    ({"tipo": "testo", "testo": "x", "accordo": 0.5}, 0.6, "immagine"),
    ({"tipo": "testo", "testo": "x", "accordo": None}, 0.0, "immagine"),
    ({"tipo": "testo", "testo": "x", "accordo": 0.1}, None, "testo"),
    ({"tipo": "immagine", "testo": "a; b"}, 0.6, "immagine"),
    ({"errore": "ValueError"}, 0.6, "errore"),
    (None, 0.6, "errore")])
def test_the_phase_decides_with_the_ocr(answer, threshold, expected):
    assert metrics.decided(answer, threshold)[0] == expected


def _item(kind, doubt=False, text="", partial=False, split="misura"):
    return metrics.Item(f"{kind}{doubt}{text}{split}", "caso", split, kind, doubt, partial, text)


def test_kinds_count_text_as_positive():
    items = [_item("testo", text="a"), _item("testo", text="b"), _item("immagine"), _item("immagine", True),
             _item("vuota")]
    r = {items[0].sha: {"tipo": "testo", "testo": "a", "accordo": 1.0},
         items[1].sha: {"errore": "x"},
         items[2].sha: {"tipo": "immagine", "testo": ""},
         items[3].sha: {"tipo": "testo", "testo": "c", "accordo": 1.0},
         items[4].sha: {"tipo": "testo", "testo": "", "accordo": None}}
    k = metrics.kinds(items, r, 0.6)
    assert (k.tp, k.fp, k.fn, k.tn, k.errors) == (1, 1, 1, 1, 1)
    assert k.precision == k.recall == 0.5
    k = metrics.kinds(items, r, 0.6, doubts=False)
    assert (k.tp, k.fp, k.fn, k.tn) == (1, 0, 1, 1)


def test_missed_and_partial_transcriptions():
    items = [_item("testo", text="abcd"), _item("testo", text="efgh"), _item("testo", text="x", partial=True)]
    t = metrics.transcriptions(items, {items[0].sha: "abxd", items[1].sha: None, items[2].sha: "y"})
    assert (t.n, t.read) == (2, 1)
    assert t.cer_read == [0.25] and t.cer_all == [0.25, 1.0]


def _reference(folder):
    """Quattro immagini: due bianche (testo per il lettore finto), una rossa, una minuscola (decorativa)."""
    images = folder / "immagini"
    images.mkdir(parents=True)
    rows, notes = [], {}
    spec = [("a" * 64, "white", (200, 100), "testo", "messa-a-punto"), ("b" * 64, "white", (200, 100), "testo", "misura"),
            ("c" * 64, "red", (200, 100), "immagine", "misura"), ("d" * 64, "white", (20, 20), "immagine", "misura")]
    for sha, color, size, kind, split in spec:
        Image.new("RGB", size, color).save(images / f"{sha}.png")
        rows.append(f"{sha}\tpng\t{split}\tcaso\tdoc.docx")
        notes[sha[:12]] = {"tipo": kind, **({"testo": f"# {TEXT}\n"} if kind == "testo" else {})}
    (folder / "elenco.tsv").write_text("impronta\testensione\tinsieme\tgruppo\tfile\n" + "\n".join(rows) + "\n")
    (folder / "annotazioni.yaml").write_text(yaml.safe_dump(notes))


def test_read_then_measure(tmp_path):
    _reference(tmp_path)
    out = bench.read(tmp_path, FAKE, batch=2, ocr=lambda im: TEXT if im.getpixel((0, 0)) == (255, 255, 255) else "")
    data = json.loads(out.read_text())
    r = data["risposte"]
    assert r["a" * 64] == {"tipo": "testo", "testo": f"# {TEXT}", "accordo": 1.0}
    assert r["c" * 64]["tipo"] == "immagine" and r["d" * 64]["tipo"] == "decorativa"
    assert json.loads((tmp_path / "risposte" / "ocr.json").read_text())["b" * 64] == TEXT
    text = metrics.report(tmp_path)
    line = next(l for l in text.splitlines() if l.startswith(f"| {FAKE} | 1,000"))
    assert "1,00 (1/1)" in line
    assert f"| {FAKE} | 1/1 | 0,000 |" in text
    assert "| RapidOCR | 1/1 | 0,000 |" in text


def test_unannotated_images_are_an_error(tmp_path):
    _reference(tmp_path)
    (tmp_path / "annotazioni.yaml").write_text("{}")
    with pytest.raises(ValueError, match="non è annotata"):
        metrics.reference(tmp_path)
