"""Scansione e registro, senza worker veri: FakeExecutor fa da esecuzione (vedi fakes.py)."""
import os
import zipfile
from pathlib import Path

import pytest

from siia43.contracts import Outcome
from siia43.pipeline.output import write_atomic
from siia43.pipeline.registry import Registry
from siia43.pipeline.scan import sniff_kind, walk
from siia43.tests.fakes import FakeExecutor

SAMPLES = Path(__file__).resolve().parents[2] / "prove-preliminari" / "rerun" / "samples"


def _zip(path, names, mimetype=None):
    with zipfile.ZipFile(path, "w") as z:
        if mimetype:
            z.writestr("mimetype", mimetype)
        for name in names:
            z.writestr(name, "<x/>")
    return path


def _corpus(root: Path, n: int = 20) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        folder = root / f"cartella{i % 3}"
        folder.mkdir(exist_ok=True)
        _zip(folder / f"foglio{i:02}.xlsx", ["xl/workbook.xml", f"xl/n{i}.xml"])
    (root / "note.txt").write_text("non è un documento")
    (root / ".nascosto.docx").write_text("saltato")
    return root


class Executor(FakeExecutor):
    """Come FakeExecutor, ma scrive davvero il Markdown: serve per i doppioni."""

    def __init__(self, output_root, **kw):
        super().__init__(**kw)
        self.output_root = output_root

    def run(self, source):
        class Writing:
            def next_jobs(_, n):
                return source.next_jobs(n)

            def report(_, outcome):
                if outcome.status == "done":
                    target = self.output_root / f"{outcome.output_path}"
                    write_atomic(target, f"# {outcome.job_id}\n")
                    outcome = Outcome(**{**outcome.__dict__, "output_path": target})
                source.report(outcome)
        super().run(Writing())


def _registry(tmp_path, **kw):
    out = tmp_path / "out"
    return Registry(tmp_path / "state" / "registry.sqlite", tmp_path / "in", out, **kw), out


def test_sniff_kind(tmp_path):
    assert sniff_kind(_zip(tmp_path / "a.bin", ["word/document.xml"])) == "docx"
    assert sniff_kind(_zip(tmp_path / "b.xls", ["xl/workbook.xml"])) == "xlsx"       # estensione sbagliata
    assert sniff_kind(_zip(tmp_path / "c", ["ppt/presentation.xml"])) == "pptx"
    assert sniff_kind(_zip(tmp_path / "d.ods", ["content.xml"], "application/vnd.oasis.opendocument.spreadsheet")) == "ods"
    assert sniff_kind(_zip(tmp_path / "e.xlsb", ["xl/workbook.bin"])) == "xlsb"
    (tmp_path / "f.doc").write_text("{\\rtf1 testo}")
    assert sniff_kind(tmp_path / "f.doc") == "rtf"
    (tmp_path / "h.xls").write_text("<!DOCTYPE html><html><body>x</body></html>")
    assert sniff_kind(tmp_path / "h.xls") == "html"
    (tmp_path / "g.docx").write_bytes(b"PK\x03\x04 rotto")
    assert sniff_kind(tmp_path / "g.docx") == "unknown"


@pytest.mark.skipif(not SAMPLES.exists(), reason="servono i campioni delle prove preliminari")
def test_sniff_kind_ole():
    assert sniff_kind(SAMPLES / "foglio.xls") == "xls"
    assert sniff_kind(SAMPLES / "documento.doc") == "doc"
    assert sniff_kind(SAMPLES / "presentazione.ppt") == "ppt"


def test_walk_skips_hidden_and_marks_office(tmp_path):
    root = _corpus(tmp_path / "in", 4)
    entries = {e.path: e for e in walk(root)}
    assert ".nascosto.docx" not in entries
    assert entries["note.txt"].office is False
    assert entries["cartella0/foglio00.xlsx"].office is True
    assert list(entries) == sorted(entries)


def test_scan_then_run_until_all_done(tmp_path):
    _corpus(tmp_path / "in")
    registry, out = _registry(tmp_path)
    stats = registry.scan()
    assert (stats.new, stats.skipped, stats.duplicates) == (20, 1, 0)
    assert registry.counts()["todo"] == 20
    jobs = registry.next_jobs(3)
    assert [j.attempt for j in jobs] == [1, 1, 1] and all(j.kind == "xlsx" and len(j.sha256) == 64 for j in jobs)
    assert registry.counts()["in_progress"] == 3
    registry.release()
    FakeExecutor(fail_rate=0.3, seed=1).run(registry)
    counts = registry.counts()
    # FakeExecutor fallisce a caso: con max_attempts=2 un file fallito due volte va in quarantena
    assert counts["done"] + counts["quarantined"] == 20 and counts["in_progress"] == counts["todo"] == 0
    assert registry.db.execute("SELECT MAX(attempt) FROM files").fetchone()[0] <= 2


def test_always_failing_ends_in_quarantine(tmp_path):
    _corpus(tmp_path / "in", 5)
    registry, _ = _registry(tmp_path, max_attempts=3)
    registry.scan()
    FakeExecutor(fail_rate=1.0).run(registry)
    assert registry.counts()["quarantined"] == 5
    assert registry.db.execute("SELECT MIN(attempt), MAX(attempt) FROM files WHERE status = 'quarantined'"
                               ).fetchone() == (3, 3)


def test_report_twice_is_an_error(tmp_path):
    _corpus(tmp_path / "in", 2)
    registry, _ = _registry(tmp_path)
    registry.scan()
    job = registry.next_jobs(1)[0]
    registry.report(Outcome(job.id, "done", "t", None, 0.1, 1))
    with pytest.raises(KeyError):
        registry.report(Outcome(job.id, "done", "t", None, 0.1, 1))


def test_resume_after_crash_and_after_stop(tmp_path):
    _corpus(tmp_path / "in", 10)
    registry, _ = _registry(tmp_path, max_interrupts=2)
    registry.scan()
    taken = registry.next_jobs(4)
    registry.report(Outcome(taken[0].id, "done", "t", None, 0.1, 1))
    registry.close()                               # caduta brusca: 3 restano in_progress

    registry, _ = _registry(tmp_path, max_interrupts=2)
    assert registry.recover() == (3, 0)
    counts = registry.counts()
    assert (counts["in_progress"], counts["todo"], counts["done"]) == (0, 9, 1)
    again = registry.next_jobs(1)[0]
    assert again.id == taken[1].id and again.attempt == 1       # il tentativo interrotto non conta
    registry.close()

    registry, _ = _registry(tmp_path, max_interrupts=2)
    assert registry.recover() == (0, 1)            # seconda caduta con lo stesso file: quarantena
    row = registry.db.execute("SELECT status, error_class FROM files WHERE id = ?", (again.id,)).fetchone()
    assert row == ("quarantined", "Interrupted")

    registry.next_jobs(2)
    assert registry.release() == 2                 # arresto ordinato: nessuna interruzione contata
    assert registry.db.execute("SELECT MAX(interrupts) FROM files WHERE status = 'todo'").fetchone()[0] == 1


def test_rescan_is_incremental(tmp_path):
    root = _corpus(tmp_path / "in", 6)
    registry, out = _registry(tmp_path)
    registry.scan()
    FakeExecutor(fail_rate=0).run(registry)
    assert registry.counts()["done"] == 6

    stats = registry.scan()
    assert (stats.new, stats.changed, stats.unchanged) == (0, 0, 7)

    changed = root / "cartella0" / "foglio00.xlsx"
    _zip(changed, ["xl/workbook.xml", "xl/diverso.xml"])
    touched = root / "cartella1" / "foglio01.xlsx"
    os.utime(touched, ns=(1, 1))                   # stessa impronta, data diversa: non si rifà
    (root / "cartella2" / "foglio02.xlsx").unlink()
    _zip(root / "nuovo.xlsx", ["xl/workbook.xml", "xl/nuovo.xml"])

    stats = registry.scan()
    assert (stats.new, stats.changed, stats.missing) == (1, 2, 1)
    status = dict(registry.db.execute("SELECT path, status FROM files"))
    assert status["cartella0/foglio00.xlsx"] == "todo"
    assert status["cartella1/foglio01.xlsx"] == "done"
    assert status["cartella2/foglio02.xlsx"] == "missing"
    assert status["nuovo.xlsx"] == "todo"


def test_duplicates_are_converted_once(tmp_path):
    root = _corpus(tmp_path / "in", 3)
    first = root / "cartella0" / "foglio00.xlsx"
    (root / "copie").mkdir()
    for name in ("a.xlsx", "b.xlsx"):
        (root / "copie" / name).write_bytes(first.read_bytes())
    registry, out = _registry(tmp_path)
    assert registry.scan().duplicates == 2
    assert registry.counts()["duplicate"] == 2

    seen = []
    registry.on_outcome = lambda outcome, path: seen.append((path, outcome.error_class))
    Executor(out, fail_rate=0).run(registry)
    assert registry.counts()["done"] == 5
    assert (out / "copie" / "a.xlsx.md").read_text() == (out / "cartella0" / "foglio00.xlsx.md").read_text()
    assert ("copie/b.xlsx", "Duplicate") in seen

    # una nuova copia di un file già fatto si risolve subito, alla scansione
    (root / "copie" / "c.xlsx").write_bytes(first.read_bytes())
    registry.scan()
    assert (out / "copie" / "c.xlsx.md").exists() and registry.counts()["duplicate"] == 0


def test_duplicates_follow_quarantine(tmp_path):
    root = _corpus(tmp_path / "in", 1)
    (root / "copia.xlsx").write_bytes((root / "cartella0" / "foglio00.xlsx").read_bytes())
    registry, _ = _registry(tmp_path)
    registry.scan()
    job = registry.next_jobs(5)
    assert len(job) == 1                             # il doppione non si dà ai worker
    registry.report(Outcome(job[0].id, "quarantined", None, None, 0.1, 1, "Encrypted", "con password"))
    assert registry.counts()["quarantined"] == 2


def test_registry_belongs_to_one_input(tmp_path):
    _corpus(tmp_path / "in", 1)
    registry, _ = _registry(tmp_path)
    registry.close()
    with pytest.raises(ValueError):
        Registry(tmp_path / "state" / "registry.sqlite", tmp_path / "altro", tmp_path / "out")
