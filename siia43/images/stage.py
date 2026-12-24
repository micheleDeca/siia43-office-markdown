"""La fase immagini: legge le immagini di USCITA/_immagini con il modello sulle GPU e riscrive i Markdown.

Un processo per GPU, ognuno con il suo vLLM; il processo principale distribuisce i gruppi di immagini,
registra ogni esito e alla fine riscrive i Markdown. Il primo Ctrl-C (o SIGTERM) finisce i gruppi in corso e
chiude in ordine, il secondo interrompe subito; in tutti e due i casi si riparte da dove era.

Di norma la lancia la riga di comando, `python -m siia43.cli images USCITA`, che tiene il lock, il log e il
resoconto: lo stato sta nel registro (pipeline/image_queue.ImageQueue). Lanciata da sola su una cartella che
un registro non ce l'ha, tiene lo stato in USCITA/_siia43/immagini.jsonl (FolderSource).
"""
import argparse
import importlib
import json
import multiprocessing as mp
import os
import queue
import signal
import sys
import time
from collections import Counter
import threading
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

from siia43.contracts import ImageJob, ImageOutcome
from siia43.images import apply as apply_module
from siia43.images import ocrcheck, prepare
from siia43.pipeline.image_queue import ImageQueue
from siia43.pipeline.log import JsonLog
from siia43.pipeline.processes import die_with_pipe

STATE = "_siia43"
LOG = "immagini.jsonl"
DEFAULT_MODEL = "Qwen/Qwen3-VL-8B-Instruct"   # scelto con la misura di Antonio: eval/images/RISULTATI.md
DEFAULT_BATCH = 512                            # con gruppi piccoli la GPU aspetta la risposta più lunga
ORIGINALS = {"png", "jpg", "gif", "bmp", "tif", "webp", "emf", "wmf"}


class FolderSource:
    """Le immagini da leggere sono i file di _immagini; gli esiti si aggiungono a un JSON a righe."""

    def __init__(self, output_root: Path, max_attempts: int = 3, limit: int | None = None):
        self.folder = output_root / apply_module.IMAGES_DIR
        self.log = output_root / STATE / LOG
        self.max_attempts = max_attempts
        self.outcomes: dict[str, ImageOutcome] = {}
        self.attempts: Counter = Counter()
        if self.log.exists():
            for line in self.log.read_text(encoding="utf-8").splitlines():
                try:
                    o = ImageOutcome(**json.loads(line))
                except (json.JSONDecodeError, TypeError):
                    continue                              # una riga a metà dopo un kill -9
                self.attempts[o.sha256] += 1
                self.outcomes[o.sha256] = o
        names = sorted(os.listdir(self.folder)) if self.folder.is_dir() else []
        vectors = {n.rsplit(".", 1)[0] for n in names if n.endswith((".emf", ".wmf"))}
        self._todo: list[ImageJob] = []
        for name in names:
            sha, _, ext = name.partition(".")
            if name.startswith(".") or ext not in ORIGINALS or len(sha) != 64:
                continue
            if ext == "png" and sha in vectors:
                continue                                  # è il raster di un EMF o WMF, non un'immagine sua
            done = self.outcomes.get(sha)
            if done is not None and done.status in ("done", "quarantined"):
                continue
            self._todo.append(ImageJob(sha, self.folder / name, self.attempts[sha] + 1))
        if limit is not None:
            self._todo = self._todo[:limit]
        self.total = len(self._todo)
        self._file = None

    def next_images(self, n: int) -> list[ImageJob]:
        jobs, self._todo = self._todo[:n], self._todo[n:]
        return jobs

    def report(self, outcome: ImageOutcome) -> None:
        if outcome.status == "failed" and self.attempts[outcome.sha256] + 1 >= self.max_attempts:
            outcome.status = "quarantined"
        if self._file is None:
            self.log.parent.mkdir(parents=True, exist_ok=True)
            self._file = open(self.log, "a", encoding="utf-8")
        self._file.write(json.dumps(asdict(outcome), ensure_ascii=False) + "\n")
        self.attempts[outcome.sha256] += 1
        self.outcomes[outcome.sha256] = outcome

    def flush(self) -> None:
        if self._file is not None:
            self._file.flush()
            os.fsync(self._file.fileno())


# --- il processo di una GPU ---

def _load(job: ImageJob):
    try:
        return prepare.load(job.path)
    except Exception as e:                                # file rotto: lo dice l'esito
        return e


def _check(args) -> tuple[float | None, str]:
    image, text = args
    seen = ocrcheck.ocr(image)
    return ocrcheck.agreement(text, seen), seen


def load_model(name: str):
    """Un modello di Hugging Face, letto con vLLM; "modulo:Classe" è un lettore nostro, come nei test."""
    if ":" in name:
        module, _, cls = name.partition(":")
        return getattr(importlib.import_module(module), cls)()
    from siia43.images.vlm import Model
    return Model(name)


def gpu_main(gpu: str, model_name: str, threshold: float, ocr_workers: int, tasks, results) -> None:
    """Tre stadi in fila, ognuno su un gruppo diverso, così la GPU non aspetta la CPU:
    preparazione (raster dei vettoriali e lettura dei file), modello, controllo con l'OCR ed esiti."""
    os.environ["CUDA_VISIBLE_DEVICES"] = gpu
    signal.signal(signal.SIGINT, signal.SIG_IGN)          # Ctrl-C lo gestisce il processo principale
    model = load_model(model_name)
    results.put(("pronto", gpu, None))
    prepared: queue.Queue = queue.Queue(maxsize=1)
    finishing: queue.Queue = queue.Queue(maxsize=1)
    failures: list[BaseException] = []

    def guarded(work):
        def body():
            try:
                work()
            except BaseException as e:                    # un errore qui deve fermare il processo, non bloccarlo
                failures.append(e)
                os._exit(1)
        return threading.Thread(target=body, daemon=True)

    def prepare_stage():
        with ThreadPoolExecutor(8) as readers:
            while (jobs := tasks.get()) is not None:
                start = time.perf_counter()
                prepare.rasterize([j.path for j in jobs])
                prepared.put((jobs, list(readers.map(_load, jobs)), start))
        prepared.put(None)

    def finish_stage(pool):
        while (item := finishing.get()) is not None:
            jobs, loaded, start, batch, readings = item
            outcomes: list[ImageOutcome | None] = [None] * len(jobs)
            for i, (job, image) in enumerate(zip(jobs, loaded)):
                if isinstance(image, Exception):
                    outcomes[i] = ImageOutcome(job.sha256, "failed", None, "", model.name, 0.0,
                                               error_class=type(image).__name__, error=str(image)[:300])
                elif image is None:
                    outcomes[i] = ImageOutcome(job.sha256, "done", "decorativa", "", None, 0.0)
            texts = [(i, r) for i, r in zip(batch, readings)
                     if not isinstance(r, Exception) and r.kind == "testo" and not ocrcheck.is_formula(r.text)]
            checks = dict(zip([i for i, _ in texts], pool.map(_check, [(loaded[i], r.text) for i, r in texts])))
            for i, reading in zip(batch, readings):
                job = jobs[i]
                if isinstance(reading, Exception):
                    outcomes[i] = ImageOutcome(job.sha256, "failed", None, "", model.name, 0.0,
                                               error_class=type(reading).__name__, error=str(reading)[:300])
                    continue
                kind, text, score = reading.kind, reading.text, None
                if kind == "testo":
                    score, seen = checks.get(i, (None, ""))   # le formule non si controllano: vedi is_formula
                    if not ocrcheck.trusted(text, score, threshold):   # trascrizione vuota o inventata: resta immagine
                        kind, text = "immagine", seen          # le parole sicure, per il testo alternativo
                outcomes[i] = ImageOutcome(job.sha256, "done", kind, text, model.name, 0.0, score)
            per_image = (time.perf_counter() - start) / max(1, len(jobs))
            for o in outcomes:
                o.seconds = round(per_image, 4)
            results.put(("esiti", gpu, outcomes))

    with ProcessPoolExecutor(ocr_workers, mp_context=mp.get_context("spawn")) as pool:
        preparer = guarded(prepare_stage)
        finisher = guarded(lambda: finish_stage(pool))
        preparer.start()
        finisher.start()
        while (item := prepared.get()) is not None:
            jobs, loaded, start = item
            batch = [i for i, image in enumerate(loaded) if image is not None and not isinstance(image, Exception)]
            readings = model.read([loaded[i] for i in batch]) if batch else []
            finishing.put((jobs, loaded, start, batch, readings))
        finishing.put(None)
        finisher.join()
    model.close()


# --- il processo principale ---

def run(output_root: Path, gpus: list[str], model: str = DEFAULT_MODEL, batch: int = DEFAULT_BATCH,
        threshold: float = 0.6, max_attempts: int = 3, limit: int | None = None, ocr_workers: int = 12,
        out=sys.stderr, source: ImageQueue | None = None) -> dict:
    """source: la coda del registro; senza, lo stato sta in un file (FolderSource)."""
    source = source or FolderSource(output_root, max_attempts, limit)
    print(f"immagini da leggere: {source.total}", file=out, flush=True)
    stats = Counter()
    if source.total:
        ctx = mp.get_context("spawn")
        results = ctx.Queue()
        tasks = {g: ctx.Queue() for g in gpus}
        # non daemon: vLLM e i processi dell'OCR sono figli loro, e un processo daemon non può averne
        procs = {g: ctx.Process(target=gpu_main, args=(g, model, threshold, ocr_workers, tasks[g], results))
                 for g in gpus}
        stopped: list[str] = []

        def on_signal(number, _frame):
            if stopped:
                raise KeyboardInterrupt                   # secondo segnale: subito
            stopped.append(signal.Signals(number).name)
            print(f"\n{stopped[0]}: finisco i gruppi in corso (di nuovo per interrompere subito)", file=out, flush=True)

        def wait_result():
            """Il prossimo messaggio di una GPU, o un errore se il suo processo è morto senza finire."""
            while True:
                try:
                    return results.get(timeout=2)
                except queue.Empty:
                    dead = [g for g, p in procs.items() if not p.is_alive() and (g not in ready or in_flight[g])]
                    if dead:
                        raise RuntimeError(f"il processo della GPU {dead[0]} si è fermato") from None
                    if stopped and len(ready) < len(gpus):
                        raise KeyboardInterrupt from None  # fermato mentre carica il modello: niente da finire

        previous = {s: signal.signal(s, on_signal) for s in (signal.SIGINT, signal.SIGTERM)}
        for p in procs.values():
            p.start()
        in_flight, ready = Counter(), set()
        start = time.monotonic()
        done, orderly = 0, False
        try:
            while len(ready) < len(gpus):                 # il modello si carica una volta per GPU
                ready.add(wait_result()[1])
            print(f"modello pronto su {len(gpus)} GPU in {time.monotonic() - start:.0f} s", file=out, flush=True)
            start = time.monotonic()
            for _ in range(3):                            # tre gruppi a testa: uno si prepara, uno è nel modello, uno all'OCR
                for g in gpus:
                    if not stopped and (jobs := source.next_images(batch)):
                        tasks[g].put(jobs)
                        in_flight[g] += 1
            while sum(in_flight.values()):
                _, g, outcomes = wait_result()
                in_flight[g] -= 1
                for o in outcomes:
                    source.report(o)
                    stats[o.kind if o.status == "done" else o.status] += 1
                source.flush()
                done += len(outcomes)
                if not stopped and (jobs := source.next_images(batch)):
                    tasks[g].put(jobs)
                    in_flight[g] += 1
                rate = done / max(1e-9, time.monotonic() - start)
                print(f"  {done}/{source.total} immagini, {rate:.1f}/s, {dict(stats)}", file=out, flush=True)
            orderly = True
        except KeyboardInterrupt:
            stopped = stopped or ["SIGINT"]
            print("\nfermato: gli esiti registrati restano, il prossimo giro riparte da lì", file=out, flush=True)
        finally:
            for g in gpus:
                tasks[g].put(None)
            for p in procs.values():
                p.join(60 if orderly else 1)
                if p.is_alive():
                    p.kill()
            for s, handler in previous.items():
                signal.signal(s, handler)
        if stopped:
            stats["fermato"] = stopped[0]
        stats["secondi"] = round(time.monotonic() - start, 1)
    files = source.markdown_files() if isinstance(source, ImageQueue) else None
    changed = apply_module.apply(output_root, source.outcomes, files)
    print(f"Markdown riscritti: {changed}", file=out, flush=True)
    return {**stats, "markdown": changed}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m siia43.images", description=__doc__.split("\n\n")[0])
    p.add_argument("uscita", type=Path, help="la cartella di uscita della conversione")
    p.add_argument("--modello", default=DEFAULT_MODEL)
    p.add_argument("--gpu", default="0", help="GPU da usare, separate da virgole (es. 0,1)")
    p.add_argument("--gruppo", type=int, default=DEFAULT_BATCH, help="immagini per gruppo, per GPU")
    p.add_argument("--soglia-ocr", type=float, default=0.6,
                   help="quota minima di parole trascritte ritrovate dall'OCR per fidarsi della trascrizione")
    p.add_argument("--tentativi", type=int, default=3)
    p.add_argument("--limite", type=int, default=None, help="solo le prime N immagini (per le prove)")
    p.add_argument("--ocr-worker", type=int, default=12, help="processi OCR per GPU")
    p.add_argument("--registro", type=Path, help=argparse.SUPPRESS)      # li passa siia43.cli images
    p.add_argument("--vivo-con", type=int, help=argparse.SUPPRESS)       # pipe che si chiude se la cli muore
    a = p.parse_args(argv)
    if a.vivo_con is not None:
        die_with_pipe(a.vivo_con)
    options = (a.uscita, a.gpu.split(","), a.modello, a.gruppo, a.soglia_ocr, a.tentativi, a.limite, a.ocr_worker)
    if a.registro is None:
        if (a.uscita / STATE / "registry.sqlite").exists():
            p.error("questa cartella ha un registro: usa python -m siia43.cli images USCITA")
        return 1 if run(*options).get("fermato") else 0
    with JsonLog(a.registro.parent / "log.jsonl") as log:
        source = ImageQueue(a.registro, a.uscita, a.tentativi, limit=a.limite, on_outcome=log.image)
        try:
            return 1 if run(*options, source=source).get("fermato") else 0
        finally:
            source.close()


if __name__ == "__main__":
    sys.exit(main())
