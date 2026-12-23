"""Le immagini nel registro e il comando images, da capo a fondo con un lettore finto al posto del modello."""
import json
import os
import signal
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest
from docx import Document
from PIL import Image, ImageDraw, ImageFont

from siia43.contracts import ImageOutcome, Outcome, Picture
from siia43.pipeline import image_queue, report
from siia43.pipeline.image_queue import ImageQueue
from siia43.pipeline.log import read
from siia43.pipeline.registry import Registry
from siia43.tests.image_fakes import TEXT

ROOT = Path(__file__).resolve().parents[2]
SHA_A, SHA_B, SHA_C = "a" * 64, "b" * 64, "c" * 64


def pics(*shas):
    return [Picture(s, "png", 100, 80) for s in shas]


def registry(tmp_path, files):
    """Un registro con i file dati (nome → contenuto), già scanditi."""
    root = tmp_path / "in"
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    reg = Registry(tmp_path / "out" / "_siia43" / "registry.sqlite", root, tmp_path / "out")
    reg.scan()
    return reg


def convert(reg, images):
    """Finge la conversione di tutto quello che è in coda; images: nome del file → impronte."""
    for job in reg.next_jobs(100):
        target = reg.output_root / f"{job.path}.md"
        target.parent.mkdir(parents=True, exist_ok=True)
        up = "../" * (len(job.path.parts) - 1)
        shas = images.get(job.path.name, [])
        target.write_text("".join(f"![]({up}_immagini/{s}.png)\n" for s in shas) or "testo\n")
        reg.report(Outcome(job.id, "done", "finto", target, 0.1, 10, images=pics(*shas)))


def queue(reg, **kw):
    return ImageQueue(reg.output_root / "_siia43" / "registry.sqlite", reg.output_root, **kw)


def done(sha, kind="immagine", text=""):
    return ImageOutcome(sha, "done", kind, text, "m", 0.1)


def test_each_image_is_read_once_and_linked_to_its_files(tmp_path):
    reg = registry(tmp_path, {"a.docx": b"PK1", "b.docx": b"PK2"})
    convert(reg, {"a.docx": [SHA_A, SHA_B], "b.docx": [SHA_A]})
    q = queue(reg)
    assert q.total == 2
    jobs = q.next_images(10)
    assert [j.sha256 for j in jobs] == [SHA_A, SHA_B] and jobs[0].path == reg.output_root / "_immagini" / f"{SHA_A}.png"
    q.report(done(SHA_A, "testo", "Ciao"))
    assert q.markdown_files() == ["a.docx.md", "b.docx.md"] and q.outcomes[SHA_A].text == "Ciao"
    with pytest.raises(KeyError):
        q.report(done(SHA_A))                                   # un esito solo per volta
    s = image_queue.summary(reg.db)
    assert (s["images"], s["files"], s["uses"], s["kinds"]) == (2, 2, 3, {"testo": 1})


def test_failures_are_retried_then_quarantined(tmp_path):
    reg = registry(tmp_path, {"a.docx": b"PK1"})
    convert(reg, {"a.docx": [SHA_A, SHA_B]})
    q = queue(reg, max_attempts=2)
    bad = lambda sha: ImageOutcome(sha, "failed", None, "", None, 0.0, error_class="ValueError", error="x")
    assert len(q.next_images(1)) == 1
    q.report(bad(SHA_A))
    assert [j.sha256 for j in q.next_images(10)] == [SHA_B, SHA_A]        # prima quelle nuove
    q.report(bad(SHA_A))
    q.report(done(SHA_B))
    assert q.next_images(10) == [] and q.total == 3
    assert image_queue.summary(reg.db)["statuses"]["quarantined"] == 1


def test_recover_puts_suspects_last_and_release_counts_nothing(tmp_path):
    reg = registry(tmp_path, {"a.docx": b"PK1"})
    convert(reg, {"a.docx": [SHA_A, SHA_B, SHA_C]})
    q = queue(reg, max_interrupts=2)
    q.next_images(1)
    assert q.recover() == (1, 0)
    assert [j.sha256 for j in q.next_images(3)] == [SHA_B, SHA_C, SHA_A]
    assert q.release() == 3
    assert [j.attempt for j in q.next_images(3)] == [1, 1, 1]
    assert q.recover() == (2, 1)                                # A era in lavorazione tutte e due le volte
    assert image_queue.summary(reg.db)["errors"][0]["error_class"] == "Interrupted"


def test_limit(tmp_path):
    reg = registry(tmp_path, {"a.docx": b"PK1"})
    convert(reg, {"a.docx": [SHA_A, SHA_B, SHA_C]})
    q = queue(reg, limit=2)
    assert q.total == 2 and len(q.next_images(10)) == 2 and q.next_images(10) == []


def test_changed_and_missing_files_leave_their_images_out(tmp_path):
    reg = registry(tmp_path, {"a.docx": b"PK1", "b.docx": b"PK2"})
    convert(reg, {"a.docx": [SHA_A], "b.docx": [SHA_B]})
    (tmp_path / "in" / "a.docx").write_bytes(b"PK1 cambiato")
    (tmp_path / "in" / "b.docx").unlink()
    reg.scan()
    q = queue(reg)
    assert q.total == 0 and q.next_images(10) == []
    convert(reg, {"a.docx": [SHA_C]})
    assert [j.sha256 for j in q.next_images(10)] == [SHA_C]


def test_duplicates_get_links_that_work_from_their_folder(tmp_path):
    reg = registry(tmp_path, {"a.docx": b"PK1", "x/y/copia.docx": b"PK1"})
    convert(reg, {"a.docx": [SHA_A]})
    copy = tmp_path / "out" / "x" / "y" / "copia.docx.md"
    assert copy.read_text() == f"![](../../_immagini/{SHA_A}.png)\n"
    assert reg.db.execute("SELECT COUNT(*) FROM file_images").fetchone()[0] == 2


def test_old_registry_without_image_tables_still_has_a_report(tmp_path):
    reg = registry(tmp_path, {"a.docx": b"PK1"})
    convert(reg, {})
    reg.db.executescript("DROP TABLE images; DROP TABLE file_images")
    r = report.build(tmp_path / "out" / "_siia43" / "registry.sqlite")
    assert r["images"] == {"images": 0} and "## Immagini" not in report.to_markdown(r)


# --- il comando images ---

def text_image(path):
    im = Image.new("RGB", (700, 120), "white")
    ImageDraw.Draw(im).text((30, 35), TEXT, "black", font=ImageFont.load_default(44))
    im.save(path)


def documents(tmp_path, extra=0) -> Path:
    """Un .docx con testo come immagine, una foto e una che il lettore non capisce; extra foto in altri file."""
    root = tmp_path / "in" / "sotto"
    root.mkdir(parents=True)
    text_image(tmp_path / "testo.png")
    Image.new("RGB", (120, 90), (200, 30, 30)).save(tmp_path / "foto.png")
    Image.new("RGB", (120, 90), (0, 0, 255)).save(tmp_path / "blu.png")
    d = Document()
    d.add_paragraph("Prima")
    for name in ("testo", "foto", "blu"):
        d.add_picture(str(tmp_path / f"{name}.png"))
    d.save(root / "x.docx")
    for i in range(extra):
        Image.new("RGB", (120, 90), (100 + i, 30, 30)).save(tmp_path / "e.png")
        d = Document()
        d.add_paragraph(f"File {i}")
        d.add_picture(str(tmp_path / "e.png"))
        d.save(root / f"e{i:02}.docx")
    return tmp_path / "in"


def cli(*args, **kw):
    return subprocess.Popen([sys.executable, "-m", "siia43.cli", *map(str, args)], cwd=ROOT,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, **kw)


def images(out, model="Fake", batch=64, **kw):
    return cli("images", out, "--gpu-python", sys.executable, "--model", f"siia43.tests.image_fakes:{model}",
               "--batch", batch, **kw)


def converted(tmp_path, extra=0) -> Path:
    out = tmp_path / "out"
    p = cli("run", documents(tmp_path, extra), out, "--workers", 2)
    _, err = p.communicate(timeout=300)
    assert p.returncode == 0, err
    return out


def outcomes(out) -> list[dict]:
    return [e for e in read(out / "_siia43" / "log.jsonl") if e["event"] == "image"]


def test_images_command_end_to_end(tmp_path):
    out = converted(tmp_path)
    p = images(out)
    _, err = p.communicate(timeout=200)
    assert p.returncode == 0, err
    md = (out / "sotto" / "x.docx.md").read_text()
    assert f"# {TEXT}" in md and "![Vendite; Q1](../_immagini/" in md and md.count("![](../_immagini/") == 1
    data = json.loads((out / "_siia43" / "report.json").read_text())["images"]
    assert data["statuses"]["done"] == 2 and data["statuses"]["quarantined"] == 1
    assert data["kinds"] == {"testo": 1, "immagine": 1}
    assert "1 trascritte, 1 rimaste immagini" in (out / "_siia43" / "report.md").read_text()
    assert len(outcomes(out)) == 5                              # due lette, e la blu tre volte
    p = images(out)                                             # rilanciato: niente da fare, niente cambia
    _, err = p.communicate(timeout=200)
    assert p.returncode == 0 and "immagini da leggere: 0" in err and "Markdown riscritti: 0" in err


def _members(group: int) -> list[int]:
    """I processi vivi di un gruppo: quelli della fase immagini hanno tutti lo stesso."""
    found = []
    for path in Path("/proc").glob("[0-9]*/stat"):
        try:
            fields = path.read_text().rsplit(")", 1)[1].split()
        except OSError:
            continue
        if int(fields[2]) == group and fields[0] != "Z":
            found.append(int(path.parent.name))
    return found


def _wait(out, n):
    end = time.monotonic() + 120
    while len(outcomes(out)) < n:
        assert time.monotonic() < end
        time.sleep(0.05)


@pytest.mark.parametrize("how", [signal.SIGINT, signal.SIGKILL])
def test_images_stop_and_resume(tmp_path, how):
    out = converted(tmp_path, extra=14)
    p = images(out, "Slow", batch=2)
    _wait(out, 2)
    (group,) = [int(x) for x in Path(f"/proc/{p.pid}/task/{p.pid}/children").read_text().split()]
    assert len(_members(group)) > 2                             # la fase, il processo della GPU, quelli dell'OCR
    p.send_signal(how)
    _, err = p.communicate(timeout=60)
    assert p.returncode != 0
    if how == signal.SIGINT:
        assert "finisco i gruppi in corso" in err
    end = time.monotonic() + 10
    while _members(group):                                      # anche dopo kill -9 non resta niente sulla GPU
        assert time.monotonic() < end
        time.sleep(0.1)
    db = sqlite3.connect(out / "_siia43" / "registry.sqlite")
    left = db.execute("SELECT COUNT(*) FROM images WHERE status = 'in_progress'").fetchone()[0]
    assert (left == 0) if how == signal.SIGINT else (left > 0)
    p = images(out)
    _, err = p.communicate(timeout=200)
    assert p.returncode == 0, err
    assert ("ripresa dopo un'interruzione" in err) == (how == signal.SIGKILL)
    ok = [e["sha256"] for e in outcomes(out) if e["status"] == "done"]
    assert len(ok) == len(set(ok)) == 16                        # ognuna letta una volta sola
    assert all("![Vendite; Q1]" in (out / "sotto" / f"e{i:02}.docx.md").read_text() for i in range(14))


def test_a_dead_model_process_is_an_error_not_a_hang(tmp_path):
    out = converted(tmp_path)
    p = images(out, "Dying")
    _, err = p.communicate(timeout=120)
    assert p.returncode == 1 and "si è fermato" in err
    db = sqlite3.connect(out / "_siia43" / "registry.sqlite")
    assert db.execute("SELECT DISTINCT status, interrupts FROM images").fetchall() == [("todo", 1)]


def test_images_needs_a_conversion_and_a_gpu_python(tmp_path):
    p = cli("images", tmp_path)
    assert "nessun registro" in p.communicate(timeout=60)[1] and p.returncode == 1
    reg = registry(tmp_path, {"a.docx": b"PK1"})
    reg.close()
    p = cli("images", tmp_path / "out", env={k: v for k, v in os.environ.items() if k != "SIIA43_GPU_PYTHON"})
    assert "--gpu-python" in p.communicate(timeout=60)[1] and p.returncode == 1
