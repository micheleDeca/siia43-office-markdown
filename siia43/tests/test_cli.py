"""La riga di comando da capo a fondo, con il WorkerPool vero e convertitori finti: esecuzione, arresto, ripresa."""
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import openpyxl
import pytest
import yaml

from siia43 import cli
from siia43.pipeline.log import read
from siia43.tests.conftest import KINDS          # ogni formato di Kind vuole una regola

ROOT = Path(__file__).resolve().parents[2]


def _routing(tmp_path, tool="slow", cls="siia43.tests.cli_fakes:Slow"):
    path = tmp_path / "routing.yaml"
    path.write_text(yaml.safe_dump({"converters": {tool: {"class": cls}}, "defaults": {"timeout_s": 30},
                                    "rules": [{"kind": KINDS, "use": [tool]}]}))
    return path


def _workbooks(root: Path, n: int) -> Path:
    root.mkdir(parents=True)
    for i in range(n):
        wb = openpyxl.Workbook()
        wb.active.append(["file", "valore"])
        wb.active.append([f"f{i}", i])
        wb.save(root / f"f{i:02}.xlsx")
    (root / "leggimi.txt").write_text("non d'ufficio")
    return root


def _cli(*args, **kw):
    return subprocess.Popen([sys.executable, "-m", "siia43.cli", *map(str, args)], cwd=ROOT,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, **kw)


def _wait_outcomes(log: Path, n: int, timeout: float = 60) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if log.exists() and sum(e["event"] == "outcome" for e in read(log)) >= n:
            return
        time.sleep(0.05)
    raise TimeoutError(f"meno di {n} esiti in {timeout} s")


def _done_once(out: Path, n: int) -> None:
    events = read(out / "_siia43" / "log.jsonl")
    done = [e["path"] for e in events if e["event"] == "outcome" and e["status"] == "done"]
    assert sorted(done) == sorted(set(done)) and len(done) == n         # ognuno una volta sola
    assert len(list(out.glob("*.xlsx.md"))) == n


def test_run_with_real_sheets_converter(tmp_path):
    root = _workbooks(tmp_path / "in", 6)
    routing = _routing(tmp_path, "sheets", "siia43.converters.sheets:SheetsConverter")
    out = tmp_path / "out"
    p = _cli("run", root, out, "--workers", 2, "--routing", routing)
    _, err = p.communicate(timeout=180)
    assert p.returncode == 0, err
    assert "| f3 | 3 |" in (out / "f03.xlsx.md").read_text()
    report = json.loads((out / "_siia43" / "report.json").read_text())
    assert report["statuses"]["done"] == 6 and report["statuses"]["skipped"] == 1
    assert report["tools"]["sheets"]["files"] == 6
    events = {e["event"] for e in read(out / "_siia43" / "log.jsonl")}
    assert {"scan", "run_start", "attempt", "outcome", "run_end"} <= events


def test_sigint_stops_cleanly_and_resumes(tmp_path):
    root = _workbooks(tmp_path / "in", 24)
    routing, out = _routing(tmp_path), tmp_path / "out"
    p = _cli("run", root, out, "--workers", 2, "--routing", routing)
    _wait_outcomes(out / "_siia43" / "log.jsonl", 2)
    p.send_signal(signal.SIGINT)
    _, err = p.communicate(timeout=60)
    assert p.returncode == 1 and "SIGINT" in err
    report = json.loads((out / "_siia43" / "report.json").read_text())
    assert 0 < report["statuses"]["done"] < 24 and report["statuses"]["in_progress"] == 0
    assert report["runs"][-1]["stopped"] == "SIGINT"

    p = _cli("run", root, out, "--workers", 2, "--routing", routing)
    _, err = p.communicate(timeout=120)
    assert p.returncode == 0, err
    _done_once(out, 24)


def test_kill_9_resumes(tmp_path):
    root = _workbooks(tmp_path / "in", 16)
    routing, out = _routing(tmp_path), tmp_path / "out"
    p = _cli("run", root, out, "--workers", 2, "--routing", routing, start_new_session=True)
    _wait_outcomes(out / "_siia43" / "log.jsonl", 2)
    os.killpg(p.pid, signal.SIGKILL)               # anche i worker: come una macchina che si spegne
    p.communicate(timeout=30)

    p = _cli("run", root, out, "--workers", 2, "--routing", routing)
    _, err = p.communicate(timeout=120)
    assert p.returncode == 0, err
    assert "ripresa dopo un'interruzione" in err
    _done_once(out, 16)
    report = json.loads((out / "_siia43" / "report.json").read_text())
    assert report["runs"][0]["finished"] is False and report["runs"][1]["finished"] is True


def test_limit_and_report_command(tmp_path, capsys):
    root = _workbooks(tmp_path / "in", 5)
    routing, out = _routing(tmp_path), tmp_path / "out"
    p = _cli("run", root, out, "--workers", 2, "--routing", routing, "--limit", 2)
    _, err = p.communicate(timeout=120)
    assert p.returncode == 0, err
    assert len(list(out.glob("*.md"))) == 2
    assert cli.main(["report", str(out)]) == 0
    assert "Convertiti: 2 (40.0%)" in capsys.readouterr().out


def test_refuses_output_inside_input(tmp_path):
    root = _workbooks(tmp_path / "in", 1)
    with pytest.raises(SystemExit):
        cli.main(["scan", str(root), str(root / "out")])


class _PoolThatCannotStart:
    """Come WorkerPool quando i worker non partono: prende i job e solleva WorkerError."""

    def __init__(self, *args, **kwargs):
        pass

    def run(self, source):
        from siia43.pipeline.workers import WorkerError
        source.next_jobs(3)
        raise WorkerError("libreria mancante")

    def stop(self):
        pass


def test_worker_error_does_not_count_as_interruption(tmp_path, monkeypatch):
    """Un problema d'ambiente non è colpa dei file: rilanciando più volte non vanno in quarantena."""
    import sqlite3

    from siia43.pipeline import workers
    monkeypatch.setattr(workers, "WorkerPool", _PoolThatCannotStart)
    root = _workbooks(tmp_path / "in", 3)
    routing, out = _routing(tmp_path), tmp_path / "out"
    for _ in range(4):                                   # più di max_interrupts (3)
        with pytest.raises(workers.WorkerError):
            cli.main(["run", str(root), str(out), "--workers", "2", "--routing", str(routing)])
    db = sqlite3.connect(out / "_siia43" / "registry.sqlite")
    rows = db.execute("SELECT status, interrupts, attempt FROM files WHERE status != 'skipped'").fetchall()
    assert rows == [("todo", 0, 0)] * 3
