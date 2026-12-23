"""Log JSON, una riga per evento: si legge con jq, con pandas o a occhio, e un'interruzione rovina al massimo l'ultima riga.

Eventi:
    run_start, run_end   inizio e fine di un'esecuzione, con le opzioni e i conteggi
    recover, scan        ripresa dopo un'interruzione e scansione della cartella
    attempt              un tentativo di un convertitore su un file (dal WorkerPool, anche fallito)
    outcome              l'esito finale di un file (dal registro)
    image                l'esito della lettura di un'immagine (dal registro, nella fase immagini)
    signal               arrivato un segnale di arresto
"""
import json
import os
import threading
import time
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any

from siia43.contracts import ImageOutcome, Outcome


class JsonLog:
    def __init__(self, path: Path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._file = open(path, "a", encoding="utf-8", buffering=1)      # una riga, una scrittura
        self._lock = threading.Lock()
        self._pid = os.getpid()

    def write(self, event: str, **fields: Any) -> None:
        record = {"event": event, "time": round(time.time(), 3), **fields}
        line = json.dumps(record, ensure_ascii=False, default=_plain)
        with self._lock:
            self._file.write(line + "\n")

    def attempt(self, fields: dict[str, Any]) -> None:
        """Il gancio on_event del WorkerPool: il dizionario ha già "event" e "time"."""
        fields = dict(fields)
        fields.pop("event", None)
        fields.pop("time", None)
        self.write("attempt", **fields)

    def outcome(self, outcome: Outcome, path: str) -> None:
        """Il gancio on_outcome del registro."""
        fields = asdict(outcome)
        fields["images"] = [f"{p.sha256}.{p.ext}" for p in outcome.images]      # i nomi bastano, come in attempt
        self.write("outcome", path=path, **fields)

    def image(self, outcome: ImageOutcome) -> None:
        """Il gancio on_outcome della coda delle immagini."""
        self.write("image", **asdict(outcome))

    def close(self) -> None:
        with self._lock:
            self._file.close()

    def __enter__(self) -> "JsonLog":
        return self

    def __exit__(self, *_) -> None:
        self.close()


def _plain(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, (set, frozenset, tuple)):
        return list(value)
    return str(value)


def read(path: Path) -> list[dict[str, Any]]:
    """Gli eventi del log. Una riga troncata da un'interruzione si salta."""
    events = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return events
