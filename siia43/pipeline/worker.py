"""Codice che gira dentro un worker: riceve un compito alla volta e risponde con l'esito."""
import importlib
import logging
import os
import resource
import signal
import time
import warnings
from dataclasses import dataclass, field
from pathlib import Path

from siia43.contracts import Picture
from siia43.converters.documents import images
from siia43.pipeline.checks import check_output, source_chars
from siia43.pipeline.output import write_atomic
from siia43.pipeline.processes import die_with_pipe, peak_mb, reset_peak
from siia43.pipeline.router import LIBREOFFICE, ConverterSpec


@dataclass
class Task:
    tool: str
    source: Path
    kind: str
    target: Path                     # Markdown finale, o file convertito da LibreOffice
    rejected: Path | None = None     # dove mettere un Markdown che non supera i controlli
    min_text_ratio: float = 0.0
    to_kind: str | None = None
    images_dir: Path | None = None   # USCITA/_immagini; None: le immagini restano <!-- image -->


@dataclass
class Reply:
    status: str                      # "ok", "rejected" (controlli non superati), "error"; "deferred" lo usa il pool
    tool: str | None = None
    seconds: float = 0.0
    peak_mb: int = 0
    ratio: float | None = None
    warnings: list[str] = field(default_factory=list)
    error_class: str | None = None
    error: str | None = None
    images: list[Picture] = field(default_factory=list)   # senza byte: sono già in images_dir


def _load(spec: ConverterSpec):
    module, _, cls = spec.target.partition(":")
    return getattr(importlib.import_module(module), cls)(**spec.options)


class _Runner:
    def __init__(self, specs: dict[str, ConverterSpec], scratch: Path):
        self._specs = specs
        self._scratch = scratch
        self._converters = {}
        self._office = None

    def _convert(self, task: Task) -> Reply:
        if task.tool not in self._converters:
            self._converters[task.tool] = _load(self._specs[task.tool])
        result = self._converters[task.tool].convert(task.source)
        check = check_output(result.markdown, source_chars(task.source, task.kind), task.min_text_ratio)
        reply = Reply("ok", result.tool, ratio=check.ratio, warnings=list(result.warnings))
        # i link si calcolano dal Markdown finale anche per uno scartato: se è il migliore, finisce lì
        markdown = images.place(result.markdown, task.target, task.images_dir)
        keep = check.ok or bool(check.ratio)
        if keep and task.images_dir is not None:
            images.save(result.images, task.images_dir)
            reply.images = [Picture(p.sha256, p.ext, p.width, p.height) for p in result.images]
        if check.ok:
            write_atomic(task.target, markdown)
        else:
            reply.status, reply.error_class, reply.error = "rejected", "LowText", check.problem
            if check.ratio:
                write_atomic(task.rejected, markdown)
        return reply

    def _to_office(self, task: Task) -> Reply:
        if self._office is None:
            from siia43.pipeline.libreoffice import Office
            self._office = Office(self._scratch / f"office-{os.getpid()}")
        task.target.parent.mkdir(parents=True, exist_ok=True)
        self._office.convert(task.source, task.target, task.to_kind)
        return Reply("ok", f"{LIBREOFFICE} {self._office.version}")

    def run(self, task: Task) -> Reply:
        reset_peak()
        start = time.perf_counter()
        try:
            reply = self._to_office(task) if task.tool == LIBREOFFICE else self._convert(task)
        except (KeyboardInterrupt, SystemExit):
            raise
        except BaseException as e:      # anche PanicException delle librerie in Rust (calamine), che non è un Exception
            reply = Reply("error", error_class=type(e).__name__, error=" ".join(str(e).split())[:500])
        reply.seconds = time.perf_counter() - start
        reply.peak_mb = peak_mb()
        return reply


READY = "ready"                                            # primo messaggio di ogni worker


def main(conn, lifeline, specs: dict[str, ConverterSpec], scratch: Path) -> None:
    os.setsid()                                            # gruppo proprio: si uccide con tutti i figli
    die_with_pipe(lifeline.fileno())
    signal.signal(signal.SIGINT, signal.SIG_IGN)           # Ctrl-C lo gestisce il processo principale
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    warnings.simplefilter("ignore")
    logging.disable(logging.WARNING)
    runner = _Runner(specs, scratch)
    conn.send(READY)
    while True:
        try:
            task = conn.recv()
        except EOFError:                                   # il processo principale non c'è più
            return
        conn.send(runner.run(task))
