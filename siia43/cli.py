"""Riga di comando della pipeline.

    python -m siia43.cli run INGRESSO USCITA [--workers N] [--limit N] ...
    python -m siia43.cli scan INGRESSO USCITA        solo la scansione, per vedere cosa c'è
    python -m siia43.cli report USCITA               rifà il resoconto dal registro

Lo stato sta in USCITA/_siia43 (o in --state): registry.sqlite, log.jsonl, report.md, report.json.
Rilanciare lo stesso comando riprende da dove si era fermato: i file convertiti non si rifanno,
quelli cambiati sì.

Arresto: il primo Ctrl-C (o SIGTERM) finisce i documenti in corso e chiude in ordine; il secondo
interrompe subito. Anche dopo un arresto brusco (kill -9, macchina spenta) il comando riparte.
"""
import argparse
import fcntl
import json
import os
import signal
import sys
import time
from pathlib import Path

from siia43.pipeline import report as report_module
from siia43.pipeline.log import JsonLog
from siia43.pipeline.registry import Registry

STATE = "_siia43"


class _Limited:
    """JobSource che dà al massimo n job: per le prove su un campione."""

    def __init__(self, source: Registry, limit: int):
        self._source, self._left = source, limit

    def next_jobs(self, n: int):
        jobs = self._source.next_jobs(min(n, self._left)) if self._left > 0 else []
        self._left -= len(jobs)
        return jobs

    def report(self, outcome) -> None:
        self._source.report(outcome)


class _Progress:
    """Una riga su stderr ogni tanto: quanti file, a che velocità."""

    def __init__(self, total: int, every: float = 10.0):
        self.total, self.every = total, every
        self.done = self.failed = 0
        self.started = self.last = time.monotonic()

    def __call__(self, outcome, path: str) -> None:
        if outcome.status == "done":
            self.done += 1
        else:
            self.failed += 1
        now = time.monotonic()
        if now - self.last >= self.every:
            self.last = now
            rate = (self.done + self.failed) / (now - self.started)
            print(f"  {self.done + self.failed}/{self.total} file, {self.failed} non convertiti, "
                  f"{rate:.1f} file/s", file=sys.stderr, flush=True)


def _lock(state: Path):
    """Un'esecuzione alla volta per cartella di stato: due registri sullo stesso file si pesterebbero i piedi."""
    state.mkdir(parents=True, exist_ok=True)
    handle = open(state / "lock", "w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit(f"un'altra esecuzione sta già usando {state}")
    handle.write(str(os.getpid()))
    handle.flush()
    return handle


def _paths(args) -> tuple[Path, Path, Path]:
    input_root = Path(args.input).absolute()
    output_root = Path(args.output).absolute()
    if not input_root.is_dir():
        sys.exit(f"la cartella di ingresso {input_root} non esiste")
    if output_root == input_root or output_root.is_relative_to(input_root):
        sys.exit("la cartella di uscita non può stare dentro quella di ingresso: la scansione la rileggerebbe")
    state = Path(args.state).absolute() if args.state else output_root / STATE
    return input_root, output_root, state


def _open(args, log: JsonLog, on_outcome=None) -> tuple[Registry, Path]:
    input_root, output_root, state = _paths(args)
    registry = Registry(state / "registry.sqlite", input_root, output_root, max_attempts=args.max_attempts,
                        max_interrupts=args.max_interrupts, on_outcome=on_outcome)
    requeued, quarantined = registry.recover()
    if requeued or quarantined:
        log.write("recover", requeued=requeued, quarantined=quarantined)
        print(f"ripresa dopo un'interruzione: {requeued} file rimessi in coda, {quarantined} in quarantena",
              file=sys.stderr)
    stats = registry.scan(threads=args.scan_threads,
                          progress=lambda n: print(f"  scansione: {n} file", file=sys.stderr, flush=True))
    log.write("scan", **vars(stats))
    print(f"scansione: {stats.seen} file in {stats.seconds} s; nuovi {stats.new}, cambiati {stats.changed}, "
          f"uguali {stats.unchanged}, non d'ufficio {stats.skipped}, spariti {stats.missing}, "
          f"doppioni {stats.duplicates}", file=sys.stderr)
    return registry, state


def cmd_scan(args) -> int:
    _, _, state = _paths(args)
    with _lock(state), JsonLog(state / "log.jsonl") as log:
        registry, state = _open(args, log)
        print(json.dumps(registry.counts(), indent=2))
        registry.close()
    return 0


def cmd_run(args) -> int:
    from siia43.pipeline.router import Router          # import qui: scan e report non caricano i worker
    from siia43.pipeline.workers import WorkerError, WorkerPool

    input_root, output_root, state = _paths(args)
    with _lock(state), JsonLog(state / "log.jsonl") as log:
        progress = _Progress(0)

        def on_outcome(outcome, path):
            log.outcome(outcome, path)
            progress(outcome, path)

        registry, state = _open(args, log, on_outcome)
        progress.total = registry.remaining() if args.limit is None else min(args.limit, registry.remaining())
        router = Router.from_yaml(Path(args.routing)) if args.routing else Router.from_yaml()
        pool = WorkerPool(input_root, output_root, router=router, workers=args.workers,
                          office_workers=args.office_workers, max_attempts=args.max_attempts,
                          scratch_root=Path(args.scratch) if args.scratch else None, on_event=log.attempt)

        stopped: list[str] = []

        def on_signal(number, _frame):
            name = signal.Signals(number).name
            if stopped:
                raise KeyboardInterrupt(name)              # secondo segnale: subito
            stopped.append(name)
            pool.stop()
            print(f"\n{name}: finisco i documenti in corso (di nuovo per interrompere subito)",
                  file=sys.stderr, flush=True)

        previous = {s: signal.signal(s, on_signal) for s in (signal.SIGINT, signal.SIGTERM)}
        options = {k: v for k, v in vars(args).items() if k != "func"}
        run_id = registry.begin_run(json.dumps(options))
        log.write("run_start", run=run_id, pid=os.getpid(), **options)
        source = _Limited(registry, args.limit) if args.limit is not None else registry
        reason = None
        crashed = False
        try:
            pool.run(source)
        except BaseException as e:
            reason = f"{type(e).__name__}: {e}"[:500]
            # il secondo Ctrl-C non è colpa dei file, e nemmeno i worker che non partono (WorkerError:
            # libreria mancante, ambiente rotto): i job presi tornano in coda senza contare un'interruzione
            crashed = not isinstance(e, (KeyboardInterrupt, WorkerError))
            raise
        finally:
            for s, handler in previous.items():
                signal.signal(s, handler)
            if crashed:
                released = registry.recover()[0]          # errore del programma: conta come un'interruzione
            else:
                # fine, arresto ordinato o interrotto a mano: i job rimasti tornano in coda senza colpa
                released = registry.release()
                reason = reason or (stopped[0] if stopped else None)
            registry.end_run(run_id, reason)
            counts = registry.counts()
            log.write("run_end", run=run_id, stopped=reason, released=released, counts=counts)
            report = report_module.write(state / "registry.sqlite", state)
            registry.close()
            print(f"fine: {counts['done']} convertiti, {counts['quarantined']} in quarantena, "
                  f"{counts['failed'] + counts['todo']} da fare. Resoconto in {state / 'report.md'}",
                  file=sys.stderr)
    return 0 if not stopped and report["statuses"]["failed"] == 0 else 1


def cmd_report(args) -> int:
    state = Path(args.state).absolute() if args.state else Path(args.output).absolute() / STATE
    if not (state / "registry.sqlite").exists():
        sys.exit(f"nessun registro in {state}")
    report_module.write(state / "registry.sqlite", state)
    print((state / "report.md").read_text(encoding="utf-8"))
    return 0


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m siia43.cli", description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="command", required=True)

    def common(q):
        q.add_argument("input", help="cartella con i documenti")
        q.add_argument("output", help="cartella dei Markdown (stesso albero dell'ingresso)")
        q.add_argument("--state", help=f"dove tenere registro, log e resoconto (di norma USCITA/{STATE})")
        q.add_argument("--scan-threads", type=int, default=16, help="thread per leggere e fare l'impronta dei file")
        q.add_argument("--max-attempts", type=int, default=2, help="tentativi per file prima della quarantena")
        q.add_argument("--max-interrupts", type=int, default=3,
                       help="cadute brusche con il file in lavorazione prima della quarantena")

    run = sub.add_parser("run", help="scansione e conversione")
    common(run)
    run.add_argument("--workers", type=int, help="processi di conversione (di norma uno per CPU)")
    run.add_argument("--office-workers", type=int, help="quanti di questi possono essere LibreOffice")
    run.add_argument("--routing", help="file delle regole (di norma config/routing.yaml)")
    run.add_argument("--scratch", help="cartella per le copie di lavoro (di norma /tmp)")
    run.add_argument("--limit", type=int, help="converte al massimo tanti file e si ferma")
    run.set_defaults(func=cmd_run)

    scan = sub.add_parser("scan", help="solo la scansione")
    common(scan)
    scan.set_defaults(func=cmd_scan)

    rep = sub.add_parser("report", help="rifà il resoconto dal registro")
    rep.add_argument("output", help="cartella dei Markdown")
    rep.add_argument("--state", help=f"cartella di stato (di norma USCITA/{STATE})")
    rep.set_defaults(func=cmd_report)
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
