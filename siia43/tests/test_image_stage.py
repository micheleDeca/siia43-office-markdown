"""Fase immagini senza GPU: risposta del modello, controllo OCR, riscrittura dei Markdown, ripresa."""
import io

import pytest
from PIL import Image

from siia43.contracts import ImageOutcome
from siia43.images import apply, ocrcheck, prepare, stage, vlm

SHA_A, SHA_B, SHA_C = "a" * 64, "b" * 64, "c" * 64


def done(sha, kind, text=""):
    return ImageOutcome(sha, "done", kind, text, "modello", 0.1)


def test_parse_accepts_the_json_and_rejects_the_rest():
    r = vlm.parse('{"kind": "text", "content": "# Titolo\\n\\nRiga"}')
    assert (r.kind, r.text) == ("testo", "# Titolo\n\nRiga")
    assert vlm.parse('ecco: {"kind": "Picture", "content": " Vendite 2024 "}').kind == "immagine"
    with pytest.raises(ValueError):
        vlm.parse("non so")
    with pytest.raises(ValueError):
        vlm.parse('{"kind": "photo", "content": ""}')


def test_agreement_catches_invented_text():
    assert ocrcheck.agreement("| Totale | 120 |\n| --- | --- |", "Totale 120") == 1.0
    assert ocrcheck.agreement("Relazione annuale sulla qualità", "Relazione annuale") == 0.5
    assert ocrcheck.agreement("", "qualcosa") is None


def test_rewrite_puts_text_in_place_of_text_images():
    md = (f"Prima\n\n![](../_immagini/{SHA_A}.png)\n\n"
          f"Riga con ![](../_immagini/{SHA_B}.jpg) dentro\n\n![vecchio](../_immagini/{SHA_C}.emf)\n")
    readings = {SHA_A: done(SHA_A, "testo", "# Titolo\n\n- uno\n- due"),
                SHA_B: done(SHA_B, "immagine", "Vendite [2024]\nQ1"),
                SHA_C: done(SHA_C, "decorativa")}
    out = apply.rewrite(md, readings, set())
    assert out == ("Prima\n\n<!-- testo dall'immagine ../_immagini/" + SHA_A + ".png -->\n\n# Titolo\n\n- uno\n- due\n\n"
                   "<!-- fine del testo dall'immagine -->\n\n"
                   f"Riga con ![Vendite (2024) Q1](../_immagini/{SHA_B}.jpg) dentro\n\n")
    assert apply.rewrite(out, readings, set()) == out          # si può rilanciare


def test_rewrite_inline_text_stays_on_its_line_and_vectors_point_to_png():
    md = f"Vedi ![](_immagini/{SHA_A}.png) qui e ![](_immagini/{SHA_C}.emf)\n"
    out = apply.rewrite(md, {SHA_A: done(SHA_A, "testo", "uno\ndue")}, {SHA_C})
    assert out == f"Vedi uno due qui e ![](_immagini/{SHA_C}.png)\n"


def test_failed_images_stay_links():
    md = f"![](_immagini/{SHA_A}.png)\n"
    failed = ImageOutcome(SHA_A, "quarantined", None, "", None, 0.0, error_class="ValueError")
    assert apply.rewrite(md, {SHA_A: failed}, set()) == md


def image_file(folder, sha, size=(100, 80)):
    folder.mkdir(parents=True, exist_ok=True)
    buffer = io.BytesIO()
    Image.new("RGBA", size, (255, 0, 0, 0)).save(buffer, "PNG")
    (folder / f"{sha}.png").write_bytes(buffer.getvalue())


def test_folder_source_resumes_and_quarantines(tmp_path):
    folder = tmp_path / "_immagini"
    for sha in (SHA_A, SHA_B, SHA_C):
        image_file(folder, sha)
    (folder / f"{SHA_C}.emf").write_bytes(b"x")              # il PNG di C è il raster di un EMF
    source = stage.FolderSource(tmp_path, max_attempts=2)
    assert {j.path.name for j in source.next_images(10)} == {f"{SHA_A}.png", f"{SHA_B}.png", f"{SHA_C}.emf"}
    source.report(done(SHA_A, "immagine"))
    source.report(ImageOutcome(SHA_B, "failed", None, "", None, 0.0, error_class="X"))
    source.flush()
    again = stage.FolderSource(tmp_path, max_attempts=2)
    jobs = {j.sha256: j for j in again.next_images(10)}
    assert set(jobs) == {SHA_B, SHA_C} and jobs[SHA_B].attempt == 2
    again.report(ImageOutcome(SHA_B, "failed", None, "", None, 0.0, error_class="X"))
    assert again.outcomes[SHA_B].status == "quarantined"
    again.flush()
    with open(tmp_path / "_siia43" / "immagini.jsonl", "a") as f:
        f.write('{"sha256": "rotto')                          # riga a metà dopo un kill -9
    assert {j.sha256 for j in stage.FolderSource(tmp_path, 2).next_images(10)} == {SHA_C}


def test_load_flattens_transparency_and_skips_small(tmp_path):
    image_file(tmp_path, SHA_A, (3000, 400))
    image = prepare.load(tmp_path / f"{SHA_A}.png")
    assert image.mode == "RGB" and max(image.size) == prepare.MAX_SIDE and image.getpixel((0, 0)) == (255, 255, 255)
    image_file(tmp_path, SHA_B, (40, 40))
    assert prepare.load(tmp_path / f"{SHA_B}.png") is None


def test_apply_rewrites_only_files_with_read_images(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "x.docx.md").write_text(f"![](../_immagini/{SHA_A}.png)\n")
    (tmp_path / "y.docx.md").write_text("niente immagini\n")
    assert apply.apply(tmp_path, {SHA_A: done(SHA_A, "testo", "Ciao")}) == 1
    assert "Ciao" in (tmp_path / "a" / "x.docx.md").read_text()


def test_salvage_keeps_a_cut_answer_as_picture():
    r = vlm.salvage('{"kind": "text", "content": "Riga uno\\nRiga uno\\nRiga uno\\nRi')
    assert (r.kind, r.text) == ("immagine", "Riga uno Riga uno Riga uno Ri")
    assert vlm.salvage("niente") is None


def test_formulas_skip_the_ocr_check():
    assert ocrcheck.is_formula(r"$$E = \frac{m v^2}{2}$$")
    assert ocrcheck.is_formula(r"\begin{equation} \sum_{i=1}^n x_i \end{equation}")
    assert not ocrcheck.is_formula("Relazione annuale sulla qualità del servizio")
    assert not ocrcheck.is_formula(r"Il costo totale è $C = a + b$ come spiegato nella sezione precedente")
    assert ocrcheck.trusted(r"$x^2 + y^2 = r^2$", None, 0.6)
    assert ocrcheck.is_formula(r"Q_f = λ_w · 2 · π · \frac{B_a^2}{μ_o} · ω · τ_f")
    assert not ocrcheck.is_formula("to\\$ce\\nto\\$ce\\")          # risposta rotta, non una formula
    assert not ocrcheck.trusted("Testo inventato", 0.2, 0.6)
    assert ocrcheck.trusted("Testo vero", 0.9, 0.6)
