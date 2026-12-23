"""Pool di worker: converte i job del registro in parallelo, isolando ogni documento.

- Processi, non thread: la conversione è CPU-bound e un crash resta confinato.
- Due gruppi: worker che convertono in Markdown e worker con LibreOffice acceso.
- Il processo principale non converte nulla: assegna i tentativi, controlla tempo e memoria,
  uccide chi sfora e fa proseguire il documento con il tool di riserva.
"""
import logging
import multiprocessing
import os
import shutil
import signal
import tempfile
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import wait as wait_futures
from dataclasses import asdict, dataclass, field
from multiprocessing.connection import wait
from pathlib import Path
from typing import Any

from siia43.contracts import Job, JobSource, Outcome
from siia43.pipeline import worker as worker_side
from siia43.converters.documents import images
from siia43.pipeline.output import output_path, write_atomic
from siia43.pipeline.processes import (
    forget,
    kill_group,
    memory_headroom_mb,
    memory_limit_mb,
    memory_pressure,
    private_mb,
    tree_rss_mb,
)
from siia43.pipeline.router import LIBREOFFICE, Router, Step, is_encrypted, sniff_unknown
from siia43.pipeline.worker import READY, Reply, Task

log = logging.getLogger(__name__)

_TICK = 0.1                      # ogni quanto si controllano tempo e memoria
_PREFIX = "siia43-run-"
_READERS = 16                    # thread che copiano in locale i file in arrivo
_MAX_STILLBORN = 3               # quanti worker di fila possono morire prima di essere pronti
_MAX_DEFERRALS = 3               # quante volte un tentativo si può rimandare per mancanza di memoria
_PRESSURE = 10.0                 # % di tempo in attesa di memoria oltre cui si rallenta
_CUT_EVERY = 2.0                 # secondi tra due riduzioni dei worker, per vedere l'effetto della prima
_GROW_EVERY = 10.0               # secondi di memoria abbondante prima di aggiungere worker
_IDLE_LIMIT = 30.0               # un worker fermo da più di così si chiude: tiene memoria per niente
_ENCRYPTED = ("Encrypted", "documento protetto da password")


@dataclass
class _Attempt:
    step: Step
    source: Path
    kind: str


def _local_name(path: Path, kind: str) -> str:
    """Nome della copia di lavoro: quello originale con l'estensione del tipo reale, entro 255 byte."""
    stem = Path(path).stem or "documento"
    room = 255 - len(kind) - 1
    raw = stem.encode(errors="surrogateescape")
    if len(raw) > room:
        stem = raw[:room].decode(errors="ignore") or "documento"
    return f"{stem}.{kind}"


@dataclass
class _JobState:
    job: Job
    target: Path
    scratch: Path
    source: Path = Path()                               # copia locale del documento
    queue: deque[_Attempt] = field(default_factory=deque)
    seconds: float = 0.0
    peak_mb: int = 0
    deferrals: int = 0                                  # tentativi rimandati per mancanza di memoria
    via: str = ""                                       # "libreoffice 24.2 + " per i formati legacy
    errors: list[tuple[str, str, str]] = field(default_factory=list)      # tool, classe, messaggio
    best: tuple[float, str, Path, list] | None = None    # miglior output tra quelli scartati, con le sue immagini


@dataclass(eq=False)
class _Worker:
    process: Any
    conn: Any
    lifeline: Any                                       # finché è aperta, il worker può vivere
    office: bool
    ready: bool = False
    idle_since: float = 0.0
    served: int = 0
    state: _JobState | None = None
    attempt: _Attempt | None = None
    task: Task | None = None
    started: float = 0.0
    peak_mb: int = 0


class WorkerError(RuntimeError):
    """I worker non riescono a partire: il problema è l'ambiente, non i documenti."""


class WorkerPool:
    """Executor: prende i job da una JobSource e riporta un Outcome per ciascuno.

    Lo script che lo usa deve avere "if __name__ == '__main__':", perché ogni worker lo reimporta.
    """

    def __init__(
        self,
        input_root: Path,
        output_root: Path,
        router: Router | None = None,
        workers: int | None = None,
        office_workers: int | None = None,
        max_attempts: int = 2,
        recycle_after: int = 500,
        recycle_mb: int = 1000,
        memory_reserve_mb: int | None = None,
        scratch_root: Path | None = None,
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ):
        """
        input_root, output_root: l'albero di cartelle di input_root si ripete in output_root. Un Job.path
            relativo vale rispetto a input_root; uno assoluto deve stare lì dentro.
        workers: quanti processi lavorano insieme, in tutto. Di norma uno per CPU.
        office_workers: quanti di questi possono essere LibreOffice. Di norma tre quarti: su un file
            legacy LibreOffice lavora circa il triplo del convertitore che viene dopo.
        max_attempts: al tentativo numero max_attempts (Job.attempt, che parte da 1) un file che
            fallisce ancora va in quarantena invece che tra i falliti.
        recycle_after, recycle_mb: un worker si rinnova dopo tanti documenti, o se tiene tanta memoria
            solo sua (i moduli condivisi con gli altri worker non contano).
        memory_reserve_mb: memoria da lasciare sempre libera, di norma il 20% del totale (o del tetto
            di systemd-run, se c'è). Sotto questa soglia non parte lavoro nuovo, i worker fermi si
            chiudono e i worker ammessi scendono di un quarto; tornano a salire piano quando la
            memoria è di nuovo abbondante. Sotto metà riserva si rimanda il tentativo più pesante.
            Un documento alla volta va sempre avanti. Senza questo, 64 worker possono finire la
            memoria del server, e systemd-oomd chiude l'intera sessione.
        scratch_root: disco locale per le copie di lavoro. Meglio veloce: di norma è /tmp.
        on_event: riceve un dizionario per ogni tentativo, anche fallito. È il gancio per il log JSON.
            status vale "ok", "rejected" (controlli non superati), "error", oppure "deferred": il
            tentativo è stato fermato per liberare memoria e verrà ripetuto, non è un errore.
        """
        self._input_root, self._output_root = Path(input_root).absolute(), Path(output_root).absolute()
        self._router = router or Router.from_yaml()
        self._limit = {False: workers or len(os.sched_getaffinity(0))}
        self._limit[True] = min(office_workers or max(1, self._limit[False] * 3 // 4), self._limit[False])
        self._max_attempts = max_attempts
        self._recycle_after, self._recycle_mb = recycle_after, recycle_mb
        self._reserve = memory_reserve_mb if memory_reserve_mb is not None else memory_limit_mb() // 5
        self._memory_low = False
        self._cap = self._limit[False]              # worker al lavoro ammessi ora: scende se la memoria manca
        self._last_change = 0.0
        self._scratch_root = Path(scratch_root or tempfile.gettempdir())
        self._on_event = on_event
        self._stopping = False

    # --- interfaccia Executor ---

    def run(self, source: JobSource) -> None:
        self._source = source
        self._stopping = False
        self._workers: list[_Worker] = []
        self._stillborn = 0
        self._check_memory()
        self._active: dict[int, _JobState] = {}
        self._ready: dict[bool, deque[tuple[_JobState, _Attempt]]] = {False: deque(), True: deque()}
        self._clean_old_scratch()
        self._scratch = Path(tempfile.mkdtemp(prefix=f"{_PREFIX}{os.getpid()}-", dir=self._scratch_root))
        self._prepare_forkserver()
        try:
            with ThreadPoolExecutor(_READERS) as self._threads:
                self._loop()
        finally:
            for w in self._workers:
                self._discard(w, remove=False)
            shutil.rmtree(self._scratch, ignore_errors=True)

    def stop(self) -> None:
        """Finisce i documenti in corso e poi run() ritorna. Si può chiamare da un gestore di segnali.

        I job presi e non ancora iniziati non vengono riportati: restano "in corso" nel registro,
        che alla ripresa li rimette da fare.
        """
        self._stopping = True

    # --- ciclo principale ---

    def _loop(self) -> None:
        capacity = 4 * self._limit[False]     # abbastanza da non avere in mano solo file legacy
        dry = False                       # il registro non ha altro da dare, per ora
        last_check = 0.0
        while True:
            if self._stopping:
                self._drop_waiting()
            elif not dry and len(self._active) <= capacity * 3 // 4:       # a blocchi, non uno alla volta
                while len(self._active) < capacity and not dry:
                    jobs = self._source.next_jobs(capacity - len(self._active))
                    dry = not jobs
                    self._accept(jobs)
            self._dispatch()
            if not self._active:
                if self._stopping or dry:
                    return
                continue
            busy = {w.conn: w for w in self._workers if w.state}
            before = len(self._active)
            for conn in wait(list(busy), timeout=_TICK):
                self._receive(busy[conn])
            now = time.monotonic()
            if now - last_check >= _TICK:
                last_check = now
                self._check_memory()
                self._enforce_limits(now)
            if len(self._active) < before:
                dry = False               # un job finito può essere tornato in coda nel registro

    def _drop_waiting(self) -> None:
        """Dopo stop(): scarta i job mai iniziati, lascia finire quelli a metà."""
        for queue in self._ready.values():
            for state, attempt in [x for x in queue if not x[0].seconds]:
                queue.remove((state, attempt))
                del self._active[state.job.id]

    def _fetch(self, state: _JobState) -> tuple[str, str] | None:
        """Copia il documento in locale e decide i tentativi. Restituisce il motivo se va scartato.

        L'originale si apre una volta sola: su un disco di rete ogni apertura costa millisecondi, e
        con 64 worker che riaprono lo stesso file più volte il disco diventa il collo di bottiglia.
        Gira in un thread, così il processo principale resta libero di dare lavoro ai worker.
        """
        job, state.source = state.job, state.scratch / "source"
        state.scratch.mkdir()
        shutil.copyfile(self._input_root / job.path, state.source)
        size = state.source.stat().st_size
        if size == 0:
            return "EmptyFile", "file di zero byte"
        kind = job.kind if job.kind != "unknown" else sniff_unknown(state.source)
        steps = self._router.plan(kind, size, state.source) if kind else ()
        if not steps:
            if is_encrypted(state.source):   # un .docx con password non è più uno ZIP: la scansione lo vede "unknown"
                return _ENCRYPTED
            return "UnsupportedFormat", f"formato {kind or 'sconosciuto'}"
        # i convertitori guardano l'estensione: qui è sempre quella del tipo reale. Il nome resta
        # quello del file, perché un campo "nome del file" lo scrive nel testo; la cartella a parte
        # evita che coincida con i file intermedi
        (state.scratch / "in").mkdir()
        state.source = state.source.rename(state.scratch / "in" / _local_name(job.path, kind))
        state.queue.extend(_Attempt(s, state.source, kind) for s in steps)
        return None

    def _accept(self, jobs: list[Job]) -> None:
        fetching = []
        for job in jobs:
            state = self._active[job.id] = _JobState(job, Path(), self._scratch / f"job-{job.id}")
            fetching.append((state, self._threads.submit(self._fetch, state)))
        for state, fetched in fetching:
            try:
                state.target = output_path(self._input_root / state.job.path, self._input_root, self._output_root)
                refusal = fetched.result()
            except (OSError, ValueError) as e:
                wait_futures([fetched])
                self._finish(state, self._failure_status(state.job), error=(type(e).__name__, str(e)))
                continue
            if refusal:
                self._finish(state, "quarantined", error=refusal)
            else:
                self._next_attempt(state)

    def _next_attempt(self, state: _JobState) -> None:
        # si controlla solo dopo un errore, così i documenti buoni non pagano niente
        if len(state.errors) == 1 and not state.best and is_encrypted(state.source):
            self._finish(state, "quarantined", error=_ENCRYPTED)
        elif state.queue:
            attempt = state.queue.popleft()
            self._ready[attempt.step.tool == LIBREOFFICE].append((state, attempt))
        elif state.best:
            # nessun tool ha superato i controlli: teniamo il migliore e lo diciamo
            ratio, tool, path, pictures = state.best
            write_atomic(state.target, path.read_text(encoding="utf-8"))
            self._finish(state, "done", tool=tool, error=("LowText", self._error_text(state)), images=pictures)
        else:
            self._finish(state, self._failure_status(state.job), error=(state.errors[0][1], self._error_text(state)))

    @staticmethod
    def _error_text(state: _JobState) -> str:
        return "; ".join(f"{tool}: {cls}: {message}" for tool, cls, message in state.errors)[:2000]

    def _failure_status(self, job: Job) -> str:
        return "quarantined" if job.attempt >= self._max_attempts else "failed"

    def _finish(self, state: _JobState, status: str, tool: str | None = None,
                error: tuple[str, str] = (None, None), images: list | None = None) -> None:
        del self._active[state.job.id]
        shutil.rmtree(state.scratch, ignore_errors=True)
        self._source.report(Outcome(
            job_id=state.job.id, status=status, tool=tool,
            output_path=state.target if status == "done" else None,
            seconds=round(state.seconds, 4), peak_mb=state.peak_mb, error_class=error[0], error=error[1],
            images=list(images or []) if status == "done" else []))

    # --- assegnazione ed esiti ---

    def _dispatch(self) -> None:
        busy = sum(w.state is not None for w in self._workers)
        if self._memory_low and busy:
            return                                       # con poca memoria, un documento alla volta
        for office in (True, False):                     # prima LibreOffice: crea lavoro per gli altri
            queue = self._ready[office]
            mine = [w for w in self._workers if w.office == office]
            idle = [w for w in mine if not w.state]
            while queue and busy < self._cap and (idle or len(mine) < self._limit[office]):
                if not idle:
                    idle.append(self._start_worker(office))
                    mine.append(idle[-1])
                self._send(idle.pop(), *queue.popleft())
                busy += 1

    def _send(self, w: _Worker, state: _JobState, attempt: _Attempt) -> None:
        step = attempt.step
        n = len(state.errors)
        if step.to_kind:
            target = state.scratch / f"converted-{n}.{step.to_kind}"
        else:
            target = state.target
        w.task = Task(step.tool, attempt.source, attempt.kind, target, state.scratch / f"rejected-{n}.md",
                      step.min_text_ratio, step.to_kind,
                      None if step.to_kind else self._output_root / images.IMAGES_DIR)
        w.state, w.attempt, w.started, w.peak_mb = state, attempt, time.monotonic(), 0
        try:
            w.conn.send(w.task)
        except OSError:          # morto mentre era fermo: lo si scopre qui, se ne occupa _receive
            pass

    def _receive(self, w: _Worker) -> None:
        try:
            reply: Reply = w.conn.recv()
        except (EOFError, OSError):
            w.process.join(5)
            code = w.process.exitcode
            reason = signal.Signals(-code).name if code is not None and code < 0 else f"codice {code}"
            if not w.ready:
                return self._retry_stillborn(w, reason)
            return self._lost(w, "WorkerCrash", f"processo terminato: {reason}")
        if reply == READY:
            w.ready, self._stillborn, w.started = True, 0, time.monotonic()
            return
        w.idle_since = time.monotonic()
        w.served += 1
        # un'istanza di LibreOffice che ha dato errore può essere rimasta in uno stato strano
        worn = w.served >= self._recycle_after or (w.office and reply.status == "error")
        state, attempt, task = w.state, w.attempt, w.task
        reply.peak_mb = max(reply.peak_mb, w.peak_mb)
        w.state = None
        # la memoria residente è sempre almeno quella privata: si guarda la seconda, più cara, solo se serve
        if worn or (tree_rss_mb(w.process.pid) > self._recycle_mb and private_mb(w.process.pid) > self._recycle_mb):
            self._discard(w)
        self._handle(state, attempt, task, reply)

    def _retry_stillborn(self, w: _Worker, reason: str) -> None:
        """Il worker è morto prima di guardare il documento: il documento non ha colpa e resta in coda."""
        self._stillborn += 1
        self._ready[w.office].appendleft((w.state, w.attempt))
        self._discard(w)
        if self._stillborn >= _MAX_STILLBORN:
            raise WorkerError(f"i worker muoiono all'avvio ({reason}). Lo script principale ha "
                              "'if __name__ == \"__main__\":'? L'errore vero è sullo standard error.")

    def _lost(self, w: _Worker, error_class: str, error: str) -> None:
        """Il worker è morto o va ucciso: il tentativo è fallito, il documento prosegue."""
        state, attempt, task = w.state, w.attempt, w.task
        reply = Reply("error", seconds=time.monotonic() - w.started, peak_mb=w.peak_mb,
                      error_class=error_class, error=error)
        self._discard(w)
        self._handle(state, attempt, task, reply)

    def _handle(self, state: _JobState, attempt: _Attempt, task: Task, reply: Reply) -> None:
        state.seconds += reply.seconds
        state.peak_mb = max(state.peak_mb, reply.peak_mb)
        self._emit(state, attempt, reply)
        if reply.status == "ok" and attempt.step.to_kind:
            # il file convertito rientra nel router come un file nuovo
            kind = attempt.step.to_kind
            steps = self._router.plan_converted(kind, task.target.stat().st_size, task.target)
            state.queue.extendleft(reversed([_Attempt(s, task.target, kind) for s in steps]))
            state.via = f"{reply.tool} + "
        elif reply.status == "ok":
            via = state.via if attempt.source.name.startswith("converted-") else ""
            return self._finish(state, "done", tool=via + reply.tool, images=reply.images)
        else:
            state.errors.append((attempt.step.tool, reply.error_class, reply.error))
            if reply.status == "rejected" and reply.ratio and (not state.best or reply.ratio > state.best[0]):
                via = state.via if attempt.source.name.startswith("converted-") else ""
                state.best = (reply.ratio, via + reply.tool, task.rejected, reply.images)
        self._next_attempt(state)

    def _emit(self, state: _JobState, attempt: _Attempt, reply: Reply) -> None:
        if self._on_event is None:
            return
        job = state.job
        fields = asdict(reply)
        fields["tool"] = reply.tool or attempt.step.tool
        fields["seconds"] = round(reply.seconds, 4)
        fields["images"] = [f"{p.sha256}.{p.ext}" for p in reply.images]
        self._on_event({"event": "attempt", "time": time.time(), "job_id": job.id, "path": str(job.path),
                        "sha256": job.sha256, "kind": attempt.kind, "to_kind": attempt.step.to_kind,
                        "job_attempt": job.attempt, **fields})

    # --- processi ---

    def _check_memory(self) -> None:
        """Tiene la memoria del sistema sopra la riserva, adattando il numero di worker al lavoro."""
        headroom, pressure, now = memory_headroom_mb(), memory_pressure(), time.monotonic()
        low = headroom < self._reserve or pressure > _PRESSURE
        busy = [w for w in self._workers if w.state]
        if low and now - self._last_change >= _CUT_EVERY:
            self._cap = max(1, min(self._cap, len(busy)) * 3 // 4)
            self._last_change = now
            log.warning("memoria scarsa (%d MB liberi, pressione %.0f%%): al massimo %d worker al lavoro",
                        headroom, pressure, self._cap)
        elif (not low and self._cap < self._limit[False] and headroom > 2 * self._reserve
              and now - self._last_change >= _GROW_EVERY):
            self._cap = min(self._limit[False], self._cap + max(1, self._limit[False] // 16))
            self._last_change = now
            log.info("memoria sufficiente: fino a %d worker al lavoro", self._cap)
        self._memory_low = low
        if not low:
            # chiudere e riaprire worker di continuo costa (LibreOffice ci mette secondi): solo quelli fermi da tanto
            for w in [w for w in self._workers if not w.state and w.ready and now - w.idle_since > _IDLE_LIMIT]:
                self._discard(w)
            return
        for w in [w for w in self._workers if not w.state]:
            self._discard(w)
        if headroom < self._reserve // 2 and len(busy) > 1:
            self._defer(max(busy, key=lambda w: tree_rss_mb(w.process.pid)))

    def _defer(self, w: _Worker) -> None:
        """Ferma il tentativo più pesante per liberare memoria. Non è colpa del documento: si ripete dopo."""
        state, attempt = w.state, w.attempt
        state.deferrals += 1
        if state.deferrals > _MAX_DEFERRALS:
            return self._lost(w, "MemoryLimit", "memoria del sistema esaurita più volte")
        reply = Reply("deferred", seconds=time.monotonic() - w.started, peak_mb=w.peak_mb,
                      error_class="Deferred", error="memoria del sistema scarsa: si riprova dopo")
        self._discard(w)
        self._ready[w.office].appendleft((state, attempt))
        self._emit(state, attempt, reply)

    def _enforce_limits(self, now: float) -> None:
        for w in [w for w in self._workers if w.state]:
            step = w.attempt.step
            used = tree_rss_mb(w.process.pid)
            w.peak_mb = max(w.peak_mb, used)
            if used > step.memory_mb:
                self._lost(w, "MemoryLimit", f"oltre {step.memory_mb} MB")
            elif now - w.started > step.timeout_s:
                self._lost(w, "Timeout", f"oltre {step.timeout_s:g} s")

    def _prepare_forkserver(self) -> None:
        """Il forkserver importa i convertitori una volta sola; i worker nascono già pronti."""
        package_root = str(Path(__file__).parents[2])
        os.environ["PYTHONPATH"] = os.pathsep.join(
            dict.fromkeys([package_root, *filter(None, os.environ.get("PYTHONPATH", "").split(os.pathsep))]))
        os.environ["SIIA43_PRELOAD"] = ",".join(s.module for s in self._router.converters.values())
        for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
            os.environ.setdefault(name, "1")      # il parallelismo è tra documenti, non dentro
        os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
        self._context = multiprocessing.get_context("forkserver")
        self._context.set_forkserver_preload(["siia43.pipeline.preload"])

    def _start_worker(self, office: bool) -> _Worker:
        ours, theirs = self._context.Pipe()
        their_lifeline, our_lifeline = self._context.Pipe(duplex=False)
        process = self._context.Process(
            target=worker_side.main, args=(theirs, their_lifeline, self._router.converters, self._scratch), daemon=True)
        process.start()
        theirs.close()                            # così, se il worker muore, la recv se ne accorge
        their_lifeline.close()
        w = _Worker(process, ours, our_lifeline, office)
        self._workers.append(w)
        return w

    def _discard(self, w: _Worker, remove: bool = True) -> None:
        kill_group(w.process.pid)
        forget(w.process.pid)
        w.conn.close()
        w.lifeline.close()
        w.process.join(5)
        shutil.rmtree(self._scratch / f"office-{w.process.pid}", ignore_errors=True)
        if remove:
            self._workers.remove(w)

    def _clean_old_scratch(self) -> None:
        """Toglie le cartelle temporanee lasciate da esecuzioni uccise."""
        for old in self._scratch_root.glob(f"{_PREFIX}*"):
            pid = old.name.removeprefix(_PREFIX).partition("-")[0]
            if pid.isdigit() and not Path(f"/proc/{pid}").exists():
                shutil.rmtree(old, ignore_errors=True)
