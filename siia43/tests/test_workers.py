"""Il pool deve sopravvivere a qualsiasi convertitore, e riportare ogni job una volta sola."""
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import psutil
import pytest

from siia43.contracts import Job
from siia43.pipeline.workers import WorkerPool
from siia43.tests.fakes import ListSource


def run(root, jobs, router, max_attempts_source=1, **options):
    events = []
    source = ListSource(jobs, max_attempts_source)
    options.setdefault("workers", 4)
    WorkerPool(root, root.parent / "out", router, on_event=events.append, **options).run(source)
    assert not source.in_progress
    return source, events


def sleeping_children():
    """I processi lanciati da HangingChild ancora vivi."""
    return subprocess.run(["pgrep", "-u", str(os.getuid()), "-f", "^sleep 3599$"], capture_output=True, text=True).stdout.split()


def test_every_job_is_reported_once(make_jobs, fake_router, tmp_path):
    root, jobs = make_jobs(60)
    source, events = run(root, jobs, fake_router("good"))
    assert sorted(o.job_id for o in source.outcomes) == list(range(60))
    assert all(o.status == "done" and o.tool == "good 1.0" and o.output_path.read_text() for o in source.outcomes)
    assert len(events) == 60
    assert not list(tmp_path.rglob("*.part"))


@pytest.mark.parametrize("bad, error_class", [
    ("failing", "ValueError"), ("panicking", "Panic"), ("empty", "LowText"), ("segfault", "WorkerCrash"),
    ("hanging", "Timeout"), ("hanging_child", "Timeout"), ("memory_hog", "MemoryLimit")])
def test_fallback_saves_the_document(make_jobs, fake_router, bad, error_class):
    root, jobs = make_jobs(3)
    limits = {"timeout_s": 1.5} if error_class == "Timeout" else {"memory_mb": 700}
    source, events = run(root, jobs, fake_router(bad, "good", **limits))
    assert [o.status for o in source.outcomes] == ["done"] * 3
    assert {o.tool for o in source.outcomes} == {"good 1.0"}
    assert [e["error_class"] for e in events if e["status"] != "ok"] == [error_class] * 3   # il tentativo fallito resta nel log


def test_killed_worker_leaves_no_children(make_jobs, fake_router):
    root, jobs = make_jobs(2)
    run(root, jobs, fake_router("hanging_child", timeout_s=1))
    assert sleeping_children() == []


def test_failed_then_quarantined(make_jobs, fake_router):
    root, jobs = make_jobs(1)
    source, _ = run(root, jobs, fake_router("failing", "segfault"), max_attempts_source=2)
    assert [o.status for o in source.outcomes] == ["failed", "quarantined"]
    last = source.outcomes[-1]
    assert last.error_class == "ValueError" and last.output_path is None
    assert "failing: ValueError: file illeggibile" in last.error and "segfault: WorkerCrash" in last.error


def test_files_that_cannot_be_converted(make_jobs, fake_router):
    root, jobs = make_jobs(3)
    jobs[0].path.write_bytes(b"")
    jobs[1].kind = "unknown"
    jobs[2].path.unlink()
    jobs.append(Job(3, Path("/etc/hostname"), "x", "doc", 1))
    source, _ = run(root, jobs, fake_router("good"))
    result = {o.job_id: (o.status, o.error_class) for o in source.outcomes}
    assert result == {0: ("quarantined", "EmptyFile"), 1: ("quarantined", "UnsupportedFormat"),
                      2: ("failed", "FileNotFoundError"), 3: ("failed", "ValueError")}


def test_wrong_extension_uses_the_real_kind(make_jobs, fake_router):
    root, jobs = make_jobs(1, suffix="doc", kind="xls")
    source, _ = run(root, jobs, fake_router("good"))
    out = source.outcomes[0].output_path
    # la copia di lavoro ha il nome del file e l'estensione del tipo vero
    assert out.name == "file000.doc.md" and out.read_text().startswith("# file000.xls")


def test_workers_are_recycled(make_jobs, fake_router):
    root, jobs = make_jobs(12)
    source, _ = run(root, jobs, fake_router("pid"), workers=1, recycle_after=4)
    pids = [o.output_path.read_text() for o in source.outcomes]
    assert len(set(pids)) == 3


def test_stop_finishes_running_jobs_only(make_jobs, fake_router):
    root, jobs = make_jobs(200)
    source = ListSource(jobs)
    pool = WorkerPool(root, root.parent / "out", fake_router("good"), workers=2,
                      on_event=lambda e: pool.stop() if e["job_id"] >= 5 else None)
    pool.run(source)
    assert 5 <= len(source.outcomes) < 30
    assert all(o.status == "done" for o in source.outcomes)


def test_same_name_different_extension(make_jobs, fake_router):
    root, jobs = make_jobs(1, "xls")
    twin = root / "file000.ods"
    twin.write_bytes(b"gemello")
    source, _ = run(root, [*jobs, Job(1, twin, "y", "ods", 1)], fake_router("good"))
    assert len({o.output_path for o in source.outcomes}) == 2


SCRIPT = """
import sys
from pathlib import Path
from siia43.contracts import Job
from siia43.pipeline.router import Router
from siia43.pipeline.workers import WorkerPool
from siia43.tests.conftest import FAKES, KINDS
from siia43.tests.fakes import ListSource

if __name__ == "__main__":
    root = Path(sys.argv[1])
    router = Router({"converters": FAKES, "rules": [{"use": ["hanging_child"], "timeout_s": 300,
        "kind": KINDS}]})
    jobs = [Job(i, p, "", "xls", 1) for i, p in enumerate(sorted(root.iterdir()))]
    WorkerPool(root, root.parent / "out", router, workers=4, scratch_root=root.parent).run(ListSource(jobs))
"""


def test_kill_9_leaves_nothing_behind(make_jobs, fake_router, tmp_path):
    """Se il processo principale viene ucciso, muoiono anche worker e figli; la ripresa pulisce i resti."""
    root, jobs = make_jobs(4)
    script = tmp_path / "main_da_uccidere.py"
    script.write_text(SCRIPT)
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).parents[2])}
    main = subprocess.Popen([sys.executable, script, root], env=env)
    deadline = time.monotonic() + 60
    while len(sleeping_children()) < 4 and time.monotonic() < deadline:
        time.sleep(0.1)
    family = psutil.Process(main.pid).children(recursive=True)
    assert len(family) >= 9                        # forkserver, 4 worker e 4 figli
    main.send_signal(signal.SIGKILL)
    main.wait()
    assert psutil.wait_procs(family, timeout=10)[1] == [] and sleeping_children() == []
    assert list(tmp_path.glob("siia43-run-*"))
    source, _ = run(root, jobs, fake_router("good"), scratch_root=tmp_path)
    assert len(source.outcomes) == 4 and not list(tmp_path.glob("siia43-run-*"))


def test_broken_environment_stops_instead_of_failing_documents(make_jobs, fake_router, tmp_path):
    """Uno script senza la guardia __main__ fa morire ogni worker: nessun documento va segnato come fallito."""
    root, jobs = make_jobs(5)
    script = tmp_path / "senza_guardia.py"
    script.write_text(f"""
from pathlib import Path
from siia43.contracts import Job
from siia43.pipeline.router import Router
from siia43.pipeline.workers import WorkerPool
from siia43.tests.conftest import FAKES
from siia43.tests.fakes import ListSource
from siia43.tests.test_router import ALL
root = Path({str(root)!r})
source = ListSource([Job(i, p, "", "docx", 1) for i, p in enumerate(sorted(root.iterdir()))])
try:
    WorkerPool(root, root / "out", Router({{"converters": FAKES, "rules": [{{"kind": ALL, "use": ["good"]}}]}}), workers=2).run(source)
finally:
    print("ESITI", len(source.outcomes))
""")
    run = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=120,
                         env={**os.environ, "PYTHONPATH": str(Path(__file__).parents[2])})
    assert run.returncode != 0 and "WorkerError" in run.stderr, run.stderr[-2000:]
    assert run.stdout.strip().splitlines()[-1] == "ESITI 0"


def overlaps(source):
    """Quante volte un documento è partito mentre un altro era ancora in corso."""
    spans = sorted(tuple(map(float, o.output_path.read_text().split())) for o in source.outcomes)
    return sum(start < end for (_, end), (start, _) in zip(spans, spans[1:]))


def test_little_memory_means_one_document_at_a_time(make_jobs, fake_router, monkeypatch):
    monkeypatch.setattr("siia43.pipeline.workers.memory_headroom_mb", lambda: 0)
    root, jobs = make_jobs(5)
    source, events = run(root, jobs, fake_router("slow"))
    assert [o.status for o in source.outcomes] == ["done"] * 5 and overlaps(source) == 0
    assert all(e["status"] == "ok" for e in events)


def test_memory_emergency_defers_without_failing(make_jobs, fake_router, monkeypatch):
    calls = []

    def headroom():          # memoria abbondante all'inizio, poi finisce di colpo
        calls.append(1)
        return 10**9 if len(calls) == 1 else 0
    monkeypatch.setattr("siia43.pipeline.workers.memory_headroom_mb", headroom)
    root, jobs = make_jobs(4)
    source, events = run(root, jobs, fake_router("slow"), memory_reserve_mb=1000)
    assert [o.status for o in source.outcomes] == ["done"] * 4
    assert [e["status"] for e in events].count("deferred") >= 1
    assert not [e for e in events if e.get("error_class") == "MemoryLimit"]


def test_memory_limits_are_read(tmp_path):
    from siia43.pipeline.processes import (
        memory_headroom_mb, memory_limit_mb, memory_pressure, private_mb, tree_rss_mb)
    assert 0 < memory_headroom_mb() <= memory_limit_mb() and 0 <= memory_pressure() <= 100
    child = subprocess.Popen([sys.executable, "-c", "import time; x = bytearray(200 << 20); time.sleep(30)"])
    try:
        time.sleep(1.5)
        assert 190 < private_mb(child.pid) <= tree_rss_mb(child.pid) + 16     # la memoria del figlio è solo sua
    finally:
        child.kill()




def test_long_idle_workers_are_closed(make_jobs, monkeypatch, tmp_path):
    from siia43.pipeline.router import Router
    from siia43.tests.conftest import FAKES, KINDS
    monkeypatch.setattr("siia43.pipeline.workers._IDLE_LIMIT", 0.3)
    root, jobs = make_jobs(1, suffix="docx")
    root, more = make_jobs(1)
    more[0].id = 1
    router = Router({"converters": FAKES, "defaults": {"timeout_s": 2}, "rules": [
        {"kind": "docx", "use": ["hanging", "good"]},
        {"kind": [k for k in KINDS if k != "docx"], "use": ["good"]}]})
    pool = WorkerPool(root, tmp_path / "out", router, workers=2)
    closed_while_busy = []
    original = pool._discard

    def watched(w, remove=True):
        if w.state is None and any(x.state for x in pool._workers if x is not w):
            closed_while_busy.append(w)
        original(w, remove)
    pool._discard = watched
    source = ListSource(jobs + more)
    pool.run(source)
    assert [o.status for o in source.outcomes] == ["done", "done"] and closed_while_busy
