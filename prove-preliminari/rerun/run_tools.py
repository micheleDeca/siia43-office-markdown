"""Esegue ogni tool su ogni file di prova, un processo isolato per conversione.

Misura: tempo totale del processo (import + avvio + conversione), tempo della sola
conversione, memoria di picco, esito, numero di caratteri. Scrive output/*.md e
output/results.json.

Uso:  python run_tools.py [--samples DIR] [--out DIR] [--cpus 0,1] [--timeout 900]
"""
import argparse
import json
import os
import platform
import subprocess
import sys
import time
from importlib.metadata import version
from pathlib import Path

HERE = Path(__file__).parent.resolve()
TOOLS = ["markitdown", "pandoc", "docling", "calamine"]
CALAMINE_EXT = {".xlsx", ".xls", ".ods"}  # calamine legge solo fogli di calcolo

ap = argparse.ArgumentParser()
ap.add_argument("--samples", type=Path, default=HERE / "samples")
ap.add_argument("--out", type=Path, default=HERE / "output")
ap.add_argument("--cpus", default="0,1", help="CPU su cui fissare i processi (come la VM a 2 vCPU); '' = nessun vincolo")
ap.add_argument("--timeout", type=int, default=900)
ap.add_argument("--tools", default=",".join(TOOLS))
args = ap.parse_args()
args.out.mkdir(parents=True, exist_ok=True)

import pypandoc  # noqa: E402  (solo per la versione)

env_info = {
    "python": platform.python_version(),
    "machine": f"{os.cpu_count()} CPU logiche, processi fissati su CPU [{args.cpus or 'tutte'}]",
    "versions": {
        "markitdown": version("markitdown"), "docling": version("docling"),
        "pandoc": pypandoc.get_pandoc_version(), "python-calamine": version("python-calamine"),
    },
    "date": time.strftime("%Y-%m-%d %H:%M"),
}
print(json.dumps(env_info, indent=1), flush=True)

results = []
files = sorted(f for f in args.samples.iterdir() if f.is_file())
for f in files:
    for tool in args.tools.split(","):
        if tool == "calamine" and f.suffix not in CALAMINE_EXT:
            continue
        dst = args.out / f"{f.name}.{tool}.md"
        dst.unlink(missing_ok=True)
        dst.with_suffix(".err.txt").unlink(missing_ok=True)
        cmd = [sys.executable, str(HERE / "convert_one.py"), tool, str(f), str(dst)]
        if args.cpus:
            cmd = ["taskset", "-c", args.cpus] + cmd
        t0 = time.perf_counter()
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=args.timeout,
                               env={**os.environ, "OMP_NUM_THREADS": "2"})
            lines = [l for l in p.stderr.splitlines() if l.startswith("RESULT ")]
            if lines:
                rec = json.loads(lines[-1][7:])
            else:  # processo morto senza riga di esito (segfault, OOM...)
                rec = {"tool": tool, "file": f.name, "ok": False, "chars": 0,
                       "error": f"exit {p.returncode}: {p.stderr[-300:]}"}
        except subprocess.TimeoutExpired:
            rec = {"tool": tool, "file": f.name, "ok": False, "chars": 0,
                   "error": f"timeout {args.timeout}s"}
        rec["wall_sec"] = round(time.perf_counter() - t0, 2)
        results.append(rec)
        print(json.dumps(rec), flush=True)
        json.dump({"env": env_info, "results": results},
                  open(args.out / "results.json", "w"), indent=1)
