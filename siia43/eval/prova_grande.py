"""Prova su larga scala: conversione completa con interruzioni forzate, poi una seconda passata.

    python -m siia43.eval.prova_grande INGRESSO CARTELLA [--workers 64] [--routing FILE] [--senza-interruzioni]

Va lanciata dentro un'unità systemd con MemoryMax: la memoria che registra è quella del proprio
cgroup, cioè pipeline, worker e LibreOffice insieme. Scrive in CARTELLA (tutta su /mnt/dati):
uscita/ (Markdown, e in uscita/_siia43 registro, log e resoconto), cli.log, campioni.csv (ogni 5 s)
e prova.json (fasi, interruzioni, conti e controlli finali).

Interruzioni, come le subirebbe una conversione vera:
1. al 20% Ctrl-C (SIGINT alla riga di comando, come fa il terminale);
2. al 45% kill -9 della sola riga di comando: si contano i processi rimasti orfani, poi si uccidono;
3. al 70% kill -9 di un worker e di un LibreOffice a caso, senza fermare la pipeline.
Dopo la fine, una seconda passata che non deve rifare niente.
"""
import argparse
import json
import os
import random
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

PERIOD = 5.0


def _cgroup() -> Path:
    return Path("/sys/fs/cgroup" + Path("/proc/self/cgroup").read_text().strip().split("::")[-1])


def _ancestors() -> set[int]:
    """Questo processo e quelli che l'hanno lanciato (la shell della catena): mai da uccidere."""
    pids, pid = set(), os.getpid()
    while pid > 1:
        pids.add(pid)
        try:
            pid = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
        except (OSError, IndexError, ValueError):
            break
    return pids


def _procs(cgroup: Path) -> list[tuple[int, str]]:
    """Processi del cgroup, tranne questo e i suoi antenati."""
    out, mine = [], _ancestors()
    for pid in (cgroup / "cgroup.procs").read_text().split():
        if int(pid) not in mine:
            try:
                out.append((int(pid), Path(f"/proc/{pid}/comm").read_text().strip()))
            except OSError:
                pass
    return out


def _query(db: Path, sql: str) -> list | None:
    if not db.exists():
        return []
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=10)
        try:
            return con.execute(sql).fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return None


class Trial:
    def __init__(self, args):
        self.input, self.folder = args.input.resolve(), args.folder.resolve()
        self.output = self.folder / "uscita"
        self.db = self.output / "_siia43" / "registry.sqlite"
        self.cmd = [sys.executable, "-m", "siia43.cli", "run", str(self.input), str(self.output),
                    "--workers", str(args.workers)] + (["--routing", str(args.routing.resolve())] if args.routing else [])
        self.cgroup = _cgroup()
        self.phase = "avvio"
        self.phases: list[dict] = []
        self.status: dict = {}
        self.t0 = time.time()
        self.folder.mkdir(parents=True, exist_ok=True)
        self.cli_log = open(self.folder / "cli.log", "a")
        threading.Thread(target=self._sample, daemon=True).start()

    def _sample(self):
        new = not (self.folder / "campioni.csv").exists()
        with open(self.folder / "campioni.csv", "a") as f:
            if new:
                f.write("t,fase,totale,fatti,quarantena,falliti,in_corso,da_fare,memoria_mb,processi\n")
            while True:
                rows = _query(self.db, "SELECT status, COUNT(*) FROM files GROUP BY status")
                if rows is not None:
                    self.status = dict(rows)
                s = self.status
                mem = int((self.cgroup / "memory.current").read_text()) / 2**20
                f.write(f"{time.time() - self.t0:.1f},{self.phase},{sum(s.values())},{s.get('done', 0)},"
                        f"{s.get('quarantined', 0)},{s.get('failed', 0)},{s.get('in_progress', 0)},"
                        f"{s.get('todo', 0)},{mem:.0f},{len(_procs(self.cgroup))}\n")
                f.flush()
                time.sleep(PERIOD)

    def fraction(self) -> float:
        """Quota dei file d'ufficio finiti; 0 finché la scansione non ha registrato niente da fare."""
        s = self.status
        finished = sum(s.get(k, 0) for k in ("done", "quarantined", "duplicate"))
        total = finished + sum(s.get(k, 0) for k in ("todo", "in_progress", "failed"))
        return finished / total if total else 0.0

    def start(self, name: str) -> subprocess.Popen:
        self.phase = name
        self.cli_log.write(f"\n===== {name} {time.strftime('%F %T')}\n")
        self.cli_log.flush()
        self.phases.append({"fase": name, "inizio_s": round(time.time() - self.t0, 1)})
        return subprocess.Popen(self.cmd, stdout=self.cli_log, stderr=subprocess.STDOUT, cwd=Path(__file__).parents[2])

    def end(self, p: subprocess.Popen, **extra):
        self.phases[-1].update(fine_s=round(time.time() - self.t0, 1), uscita=p.returncode, **extra)

    def wait_for(self, p: subprocess.Popen, threshold: float) -> bool:
        """Aspetta che la conversione arrivi a threshold; False se la pipeline finisce prima."""
        while p.poll() is None:
            if self.fraction() >= threshold:
                return True
            time.sleep(2)
        return False

    def run(self, interrupts: bool, second_pass: bool) -> dict:
        if interrupts:
            p = self.start("fino al 20%, poi Ctrl-C")
            if self.wait_for(p, 0.20):
                t = time.time()
                p.send_signal(signal.SIGINT)
                try:
                    p.wait(600)
                except subprocess.TimeoutExpired:
                    p.kill(); p.wait()
                time.sleep(5)
                self.end(p, secondi_per_fermarsi=round(time.time() - t, 1), processi_rimasti=len(_procs(self.cgroup)))
            else:
                self.end(p)

            p = self.start("fino al 45%, poi kill -9 della riga di comando")
            if self.wait_for(p, 0.45):
                p.kill(); p.wait()
                time.sleep(15)
                left = _procs(self.cgroup)
                for pid, _ in left:
                    try:
                        os.kill(pid, signal.SIGKILL)
                    except OSError:
                        pass
                time.sleep(3)
                self.end(p, orfani_dopo_15_s=len(left), orfani=sorted({c for _, c in left}))
            else:
                self.end(p)

            p = self.start("fino alla fine, con un worker e un LibreOffice uccisi al 70%")
            killed = []
            if self.wait_for(p, 0.70):
                procs = [(pid, c) for pid, c in _procs(self.cgroup) if pid != p.pid]
                rng = random.Random(43)
                for pick in ([x for x in procs if x[1] == "soffice.bin"], [x for x in procs if x[1] != "soffice.bin"]):
                    if pick:
                        pid, comm = rng.choice(pick)
                        try:
                            os.kill(pid, signal.SIGKILL)
                            killed.append(comm)
                        except OSError:
                            pass
            p.wait()
            self.end(p, uccisi=killed)
        else:
            p = self.start("conversione completa")
            p.wait()
            self.end(p)

        if second_pass:
            before = _query(self.db, "SELECT COUNT(*), SUM(attempt) FROM files WHERE status = 'done'")
            p = self.start("seconda passata")
            p.wait()
            after = _query(self.db, "SELECT COUNT(*), SUM(attempt) FROM files WHERE status = 'done'")
            self.end(p, invariata=before == after)

        self.phase = "resoconto"
        subprocess.run([sys.executable, "-m", "siia43.cli", "report", str(self.output)],
                       stdout=self.cli_log, stderr=subprocess.STDOUT, cwd=Path(__file__).parents[2])
        return self.check()

    def check(self) -> dict:
        done = _query(self.db, "SELECT output FROM files WHERE status = 'done' AND output IS NOT NULL")
        missing = sum(not (self.output / out).exists() for (out,) in done)
        md = parts = 0
        for folder, dirs, files in os.walk(self.output):
            dirs[:] = [d for d in dirs if d != "_siia43"]
            md += sum(f.endswith(".md") for f in files)
            parts += sum(f.endswith(".part") for f in files)
        by_kind = _query(self.db, "SELECT kind, status, COUNT(*) FROM files GROUP BY kind, status")
        return {
            "comando": self.cmd[1:],
            "fasi": self.phases,
            "stati": dict(_query(self.db, "SELECT status, COUNT(*) FROM files GROUP BY status")),
            "per_tipo": [list(r) for r in by_kind],
            "strumenti": [list(r) for r in _query(self.db, "SELECT tool, COUNT(*) FROM files WHERE status = 'done' GROUP BY tool")],
            "interruzioni_contate": _query(self.db, "SELECT SUM(interrupts), COUNT(*) FILTER (WHERE interrupts > 0) FROM files")[0],
            "controlli": {"fatti_senza_file": missing, "markdown_su_disco": md, "fatti_nel_registro": len(done),
                          "file_a_metà": parts},
        }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input", type=Path)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--workers", type=int, default=64)
    ap.add_argument("--routing", type=Path)
    ap.add_argument("--senza-interruzioni", action="store_true")
    args = ap.parse_args()
    trial = Trial(args)
    result = trial.run(interrupts=not args.senza_interruzioni, second_pass=not args.senza_interruzioni)
    (trial.folder / "prova.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps(result["controlli"], ensure_ascii=False))


if __name__ == "__main__":
    main()
