"""Piccoli attrezzi Linux per controllare i processi: memoria, gruppi, morte insieme al principale."""
import fcntl
import os
import select
import signal
import time
from pathlib import Path

_PAGE = os.sysconf("SC_PAGE_SIZE")


def die_with_pipe(fd: int) -> None:
    """Quando l'altro capo della pipe si chiude, il kernel uccide questo processo e tutti i suoi figli.

    L'altro capo lo tiene solo il processo principale: funziona anche se muore con kill -9, e anche se
    questo processo è bloccato. Non basta guardare la morte del padre, perché il padre dei worker è il
    forkserver, che resta vivo finché vivono loro.
    """
    fcntl.fcntl(fd, fcntl.F_SETOWN, -os.getpgrp())
    fcntl.fcntl(fd, fcntl.F_SETSIG, signal.SIGKILL)
    fcntl.fcntl(fd, fcntl.F_SETFL, fcntl.fcntl(fd, fcntl.F_GETFL) | os.O_ASYNC)
    if select.select([fd], [], [], 0)[0]:        # il principale è morto prima che arrivassimo qui
        os.killpg(0, signal.SIGKILL)


def kill_group(pid: int) -> None:
    """Uccide il processo e tutti i suoi figli (il worker è capo del proprio gruppo)."""
    for kill in (os.killpg, os.kill):
        try:
            kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def children(pid: int) -> list[int]:
    """Figli diretti, di qualunque thread: oosplash, per esempio, avvia soffice.bin da un thread secondario."""
    found = []
    try:
        threads = os.listdir(f"/proc/{pid}/task")
    except OSError:
        return []
    for thread in threads:
        try:
            with open(f"/proc/{pid}/task/{thread}/children") as f:
                found.extend(int(p) for p in f.read().split())
        except OSError:
            continue
    return found


_FAMILY_MAX_AGE = 2.0
_families: dict[int, tuple[float, list[int]]] = {}


def family(pid: int) -> list[int]:
    """Il processo e tutti i discendenti. L'elenco si rilegge al massimo ogni 2 secondi: cercare i
    figli vuol dire leggere un file per ogni thread, e LibreOffice ne ha decine."""
    now = time.monotonic()
    cached = _families.get(pid)
    if cached and now - cached[0] < _FAMILY_MAX_AGE:
        return cached[1]
    found, todo = [], [pid]
    while todo:
        current = todo.pop()
        found.append(current)
        todo.extend(children(current))
    _families[pid] = (now, found)
    return found


def forget(pid: int) -> None:
    """Da chiamare quando il processo muore: il suo pid potrà essere riusato."""
    _families.pop(pid, None)


def tree_rss_mb(pid: int) -> int:
    """Memoria residente del processo e di tutti i discendenti."""
    total = 0
    for current in family(pid):
        try:
            with open(f"/proc/{current}/statm") as f:
                total += int(f.read().split()[1]) * _PAGE
        except (OSError, IndexError):
            continue
    return total >> 20


def private_mb(pid: int) -> int:
    """Memoria solo sua, del processo e dei discendenti: quella che si libera uccidendoli.

    La memoria residente conterebbe anche i moduli ereditati dal forkserver, che sono condivisi.
    """
    total = 0
    for current in family(pid):
        try:
            with open(f"/proc/{current}/smaps_rollup") as f:
                total += sum(int(line.split()[1]) for line in f
                             if line.startswith(("Private_Clean:", "Private_Dirty:", "Swap:")))
        except (OSError, ValueError, IndexError):
            continue
    return total >> 10


def _meminfo() -> dict[str, int]:
    with open("/proc/meminfo") as f:
        return {line.split(":")[0]: int(line.split()[1]) >> 10 for line in f}


def _cgroups() -> list[Path]:
    """Il gruppo di controllo di questo processo e quelli che lo contengono (systemd-run, slice utente)."""
    try:
        with open("/proc/self/cgroup") as f:
            path = next(line.split("::", 1)[1].strip() for line in f if line.startswith("0::"))
    except (OSError, StopIteration):
        return []
    group = Path("/sys/fs/cgroup") / path.lstrip("/")
    return [group, *group.parents][:-3]           # fino alla radice /sys/fs/cgroup, esclusa


def memory_limit_mb() -> int:
    """La memoria a disposizione: quella del sistema, o meno se un gruppo di controllo ha un tetto."""
    limit = _meminfo()["MemTotal"]
    for group in _cgroups():
        try:
            value = (group / "memory.max").read_text().strip()
        except OSError:
            continue
        if value != "max":
            limit = min(limit, int(value) >> 20)
    return limit


def memory_headroom_mb() -> int:
    """Quanta memoria si può ancora usare prima che il sistema vada in sofferenza."""
    headroom = _meminfo()["MemAvailable"]
    for group in _cgroups():
        try:
            value = (group / "memory.max").read_text().strip()
            if value == "max":
                continue
            stat = dict(line.split() for line in (group / "memory.stat").read_text().splitlines())
        except (OSError, ValueError):
            continue
        used = sum(int(stat.get(key, 0)) for key in ("anon", "shmem", "kernel"))     # la cache non conta
        headroom = min(headroom, (int(value) - used) >> 20)
    return headroom


def memory_pressure() -> float:
    """Quota di tempo (ultimi 10 s) in cui qualche processo ha atteso memoria. È ciò che guarda systemd-oomd."""
    try:
        with open("/proc/pressure/memory") as f:
            return float(f.readline().split()[1].partition("=")[2])
    except (OSError, IndexError, ValueError):
        return 0.0


def reset_peak() -> None:
    """Azzera il picco di memoria del processo, così peak_mb vale per un solo documento."""
    try:
        with open("/proc/self/clear_refs", "w") as f:
            f.write("5")
    except OSError:
        pass


def peak_mb() -> int:
    with open("/proc/self/status") as f:
        return next((int(line.split()[1]) >> 10 for line in f if line.startswith("VmHWM:")), 0)
