"""Pezzi finti per provare ogni metà senza l'altra.

- ListSource sta al posto del registro: serve a Michele per provare router e worker.
- FakeExecutor sta al posto dei worker: serve ad Antonio per provare registro e ripresa.
- I convertitori finti si comportano male apposta: si bloccano, crollano, mangiano memoria.
"""
import os
import random
import signal
import time
from pathlib import Path

from siia43.contracts import Job, Outcome, Result


class ListSource:
    """JobSource in memoria. Con max_attempts > 1 rimette in coda i job falliti."""

    def __init__(self, jobs, max_attempts=1):
        self._todo = list(jobs)
        self._by_id = {j.id: j for j in self._todo}
        self._max_attempts = max_attempts
        self.in_progress: set[int] = set()
        self.outcomes: list[Outcome] = []

    def next_jobs(self, n):
        batch, self._todo = self._todo[:n], self._todo[n:]
        self.in_progress.update(j.id for j in batch)
        return batch

    def report(self, outcome):
        self.in_progress.remove(outcome.job_id)   # KeyError se arriva due volte
        self.outcomes.append(outcome)
        job = self._by_id[outcome.job_id]
        if outcome.status == "failed" and job.attempt < self._max_attempts:
            job.attempt += 1
            self._todo.append(job)

    def outcome(self, job_id):
        """Ultimo esito del job."""
        return [o for o in self.outcomes if o.job_id == job_id][-1]


class FakeExecutor:
    """Executor in un solo processo: aspetta un tempo a caso e ogni tanto fallisce."""

    def __init__(self, fail_rate=0.1, max_sleep=0.01, seed=0):
        self._rng = random.Random(seed)
        self._fail_rate, self._max_sleep = fail_rate, max_sleep

    def run(self, source):
        while jobs := source.next_jobs(4):
            for job in jobs:
                seconds = self._rng.random() * self._max_sleep
                time.sleep(seconds)
                if self._rng.random() < self._fail_rate:
                    out = Outcome(job.id, "failed", None, None, seconds, 1, "FakeError", "fallimento finto")
                else:
                    out = Outcome(job.id, "done", "fake 1.0", Path(f"{job.path}.md"), seconds, 1)
                source.report(out)


# --- convertitori finti: il nome della classe dice come si comportano ---

class Good:
    name = "good"

    def convert(self, path):
        return Result(f"# {path.name}\n\n{path.read_bytes()[:200]!r}\n", "good 1.0")


class Pid(Good):
    """Scrive il pid del processo: serve a verificare il riciclo dei worker."""
    name = "pid"

    def convert(self, path):
        return Result(f"{os.getpid()}\n", "pid 1.0")


class Slow(Good):
    """Lavora mezzo secondo e scrive quando: serve a vedere quanti documenti girano insieme."""
    name = "slow"

    def convert(self, path):
        start = time.time()
        time.sleep(0.5)
        return Result(f"{start} {time.time()}\n", "slow 1.0")


class Failing:
    name = "failing"

    def convert(self, path):
        raise ValueError("file illeggibile")


class Panic(BaseException):
    """Come pyo3_runtime.PanicException: un errore di una libreria in Rust, che non è un Exception."""


class Panicking:
    name = "panicking"

    def convert(self, path):
        raise Panic("no entry found for key")


class Empty:
    name = "empty"

    def convert(self, path):
        return Result("  \n", "empty 1.0")


class Hanging:
    name = "hanging"

    def convert(self, path):
        time.sleep(3600)


class HangingChild:
    """Si blocca in un processo figlio, come farebbe Pandoc o LibreOffice."""
    name = "hanging_child"

    def convert(self, path):
        import subprocess
        subprocess.run(["sleep", "3599"])


class MemoryHog:
    name = "memory_hog"

    def convert(self, path):
        blocks = []
        while True:
            blocks.append(bytearray(os.urandom(1 << 20)) * 20)
            time.sleep(0.005)


class Segfault:
    name = "segfault"

    def convert(self, path):
        os.kill(os.getpid(), signal.SIGSEGV)
