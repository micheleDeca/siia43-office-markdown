import zipfile

import pytest

from siia43.contracts import Job
from siia43.pipeline.router import Router

FAKES = {name: {"class": f"siia43.tests.fakes:{cls}"} for name, cls in {
    "good": "Good", "pid": "Pid", "slow": "Slow", "failing": "Failing", "empty": "Empty", "hanging": "Hanging",
    "hanging_child": "HangingChild", "memory_hog": "MemoryHog", "segfault": "Segfault"}.items()}


@pytest.fixture
def fake_router():
    """Router in cui ogni formato usa i convertitori finti indicati."""
    def make(*use, **limits):
        kinds = ["docx", "odt", "doc", "pptx", "odp", "ppt", "xlsx", "xls", "ods"]
        return Router({"converters": FAKES, "defaults": {"timeout_s": 20, **limits},
                       "rules": [{"kind": kinds, "use": list(use)}]})
    return make


def minimal_docx(path, text="testo"):
    """Archivio con il solo pezzo che guarda source_chars: non è un .docx apribile."""
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f"<w:document><w:t>{text}</w:t></w:document>")


@pytest.fixture
def make_jobs(tmp_path):
    """Crea n file finti (.xls: per questo formato i controlli guardano solo se l'uscita è vuota)."""
    root = tmp_path / "in"

    def make(n, suffix="xls", kind=None):
        root.mkdir(exist_ok=True)
        jobs = []
        for i in range(n):
            path = root / f"file{i:03}.{suffix}"
            if suffix == "docx":
                minimal_docx(path)
            else:
                path.write_bytes(b"contenuto %d" % i)
            jobs.append(Job(i, path, f"sha{i}", kind or suffix, 1))
        return root, jobs
    return make
