"""Riga di comando della pipeline.

    python -m siia43.cli run INGRESSO USCITA [--workers N] [--limit N] ...
    python -m siia43.cli scan INGRESSO USCITA        solo la scansione, per vedere cosa c'è
    python -m siia43.cli images USCITA               legge le immagini trovate da run, con un modello su GPU
    python -m siia43.cli report USCITA               rifà il resoconto dal registro

Lo stato sta in USCITA/_siia43 (o in --state): registry.sqlite, log.jsonl, report.md, report.json.
Rilanciare lo stesso comando riprende da dove si era fermato: i file convertiti non si rifanno,
quelli cambiati sì.

Arresto: il primo Ctrl-C (o SIGTERM) finisce i documenti in corso e chiude in ordine; il secondo
interrompe subito. Anche dopo un arresto brusco (kill -9, macchina spenta) il comando riparte.

images gira nell'ambiente con le GPU, che è diverso da quello della pipeline: il suo Python si indica con
--gpu-python o con la variabile SIIA43_GPU_PYTHON.
"""
import argparse
import fcntl
import importlib.util
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from siia43.pipeline import report as report_module
from siia43.pipeline.image_queue import ImageQueue
from siia43.pipeline.log import JsonLog
from siia43.pipeline.processes import kill_group
from siia43.pipeline.registry import Registry

STATE = "_siia43"
GPU_PYTHON = "SIIA43_GPU_PYTHON"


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


def gpu_python(given: str | None = None) -> str | None:
    """Il Python con vLLM: quello indicato, o questo stesso se ce l'ha. None se non c'è."""
    chosen = given or os.environ.get(GPU_PYTHON)
    if chosen:
        return chosen if os.access(chosen, os.X_OK) else None
    return sys.executable if importlib.util.find_spec("vllm") else None


def cmd_images(args) -> int:
    """La fase immagini. Il modello gira in un altro processo, con il Python delle GPU; qui restano il lock, la
    ripresa, il log dell'esecuzione e il resoconto. Se questo processo muore, il kernel uccide anche l'altro."""
    output_root = Path(args.output).absolute()
    state = Path(args.state).absolute() if args.state else output_root / STATE
    db_path = state / "registry.sqlite"
    if not db_path.exists():
        sys.exit(f"nessun registro in {state}: prima serve la conversione (run)")
    python = gpu_python(args.gpu_python)
    if python is None:
        sys.exit(f"serve un Python con vLLM: indicalo con --gpu-python o con la variabile {GPU_PYTHON}")
    with _lock(state), JsonLog(state / "log.jsonl") as log:
        queue = ImageQueue(db_path, output_root)
        requeued, quarantined = queue.recover()
        if requeued or quarantined:
            log.write("recover", images=True, requeued=requeued, quarantined=quarantined)
            print(f"ripresa dopo un'interruzione: {requeued} immagini rimesse in coda, {quarantined} in quarantena",
                  file=sys.stderr)
        options = {k: v for k, v in vars(args).items() if k != "func"}
        with queue.db:
            run_id = queue.db.execute("INSERT INTO runs (started, options) VALUES (?, ?)",
                                      (time.time(), json.dumps(options))).lastrowid
        log.write("run_start", run=run_id, pid=os.getpid(), **options)

        theirs, ours = os.pipe()               # finché teniamo aperto ours, il figlio vive
        command = [python, "-m", "siia43.images", str(output_root), "--registro", str(db_path), "--vivo-con", str(theirs),
                   "--modello", args.model, "--gpu", args.gpu, "--gruppo", str(args.batch),
                   "--soglia-ocr", str(args.ocr_threshold), "--tentativi", str(args.max_attempts)]
        if args.limit is not None:
            command += ["--limite", str(args.limit)]
        root = str(Path(__file__).resolve().parents[1])
        env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [root, os.environ.get("PYTHONPATH")]))}
        stopped: list[str] = []
        child: subprocess.Popen | None = None

        def on_signal(number, _frame):
            stopped.append(signal.Signals(number).name)
            if child is not None and child.poll() is None:
                child.send_signal(signal.SIGINT)         # il primo e il secondo li conta lui

        previous = {s: signal.signal(s, on_signal) for s in (signal.SIGINT, signal.SIGTERM)}
        code = None
        try:
            child = subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, pass_fds=(theirs,),
                                     start_new_session=True)        # Ctrl-C arriva solo a noi, e lo passiamo noi
            os.close(theirs)
            if stopped:
                child.send_signal(signal.SIGINT)
            code = child.wait()
        finally:
            if child is not None:
                kill_group(child.pid)                    # vLLM a volte lascia vivo il processo del motore
            for s, handler in previous.items():
                signal.signal(s, handler)
            os.close(ours)
            reason = stopped[0] if stopped else None if code == 0 else f"la fase immagini è uscita con {code}"
            if stopped or code == 0:
                released = queue.release()
            else:
                released = queue.recover()[0]            # caduta: conta come un'interruzione
            with queue.db:
                queue.db.execute("UPDATE runs SET ended = ?, stopped = ? WHERE id = ?", (time.time(), reason, run_id))
            queue.close()
            report = report_module.write(db_path, state)
            log.write("run_end", run=run_id, stopped=reason, released=released, images=report["images"].get("statuses"))
            statuses = report["images"].get("statuses", {})
            print(f"fine: {statuses.get('done', 0)} immagini lette, {statuses.get('quarantined', 0)} in quarantena, "
                  f"{statuses.get('todo', 0) + statuses.get('failed', 0)} da leggere. Resoconto in {state / 'report.md'}",
                  file=sys.stderr)
    return 0 if code == 0 and not stopped else 1


def cmd_report(args) -> int:
    state = Path(args.state).absolute() if args.state else Path(args.output).absolute() / STATE
    if not (state / "registry.sqlite").exists():
        sys.exit(f"nessun registro in {state}")
    report_module.write(state / "registry.sqlite", state)
    print((state / "report.md").read_text(encoding="utf-8"))
    return 0


def parser() -> argparse.ArgumentParser:
    from siia43.images.stage import DEFAULT_MODEL       # import qui: serve solo al testo dell'aiuto e al default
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

    images = sub.add_parser("images", help="legge le immagini dei documenti convertiti, con un modello su GPU")
    images.add_argument("output", help="cartella dei Markdown di una conversione già fatta")
    images.add_argument("--state", help=f"cartella di stato (di norma USCITA/{STATE})")
    images.add_argument("--model", default=DEFAULT_MODEL, help="modello di Hugging Face (di norma %(default)s)")
    images.add_argument("--gpu", default="0", help="GPU da usare, separate da virgole (es. 0,1)")
    images.add_argument("--batch", type=int, default=512,
                        help="immagini per gruppo, per GPU: gruppi grandi tengono piena la coda del modello")
    images.add_argument("--ocr-threshold", type=float, default=0.6,
                        help="quota minima di parole trascritte che l'OCR deve ritrovare")
    images.add_argument("--max-attempts", type=int, default=3, help="tentativi per immagine prima della quarantena")
    images.add_argument("--limit", type=int, help="legge al massimo tante immagini e si ferma")
    images.add_argument("--gpu-python", help=f"il Python dell'ambiente con vLLM (di norma ${GPU_PYTHON})")
    images.set_defaults(func=cmd_images)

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
