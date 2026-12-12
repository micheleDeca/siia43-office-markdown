"""Curva di scalabilità: documenti al secondo al crescere dei worker, su file veri.

Uso:  python -m siia43.eval.documents.scaling CARTELLA [--workers 1,2,4,8,16,32,64] [--sample 240]

Prende un campione fisso di documenti leggibili, e ne usa più copie quando i worker sono tanti,
così ogni misura dura abbastanza. La velocità "a regime" si conta tra il 10% e il 90% dei
documenti: senza l'avvio dei worker e senza la coda degli ultimi file lenti, che su 100.000
documenti non si notano.
"""
import argparse
import json
import os
import random
import tempfile
import time
from pathlib import Path

from siia43.eval.documents.run_folder import convert_folder, find_documents, guess_kind
from siia43.pipeline.router import is_encrypted

KINDS = {"docx", "odt", "doc", "pptx", "odp", "ppt"}


def measure(files: list[Path], workers: int, copies: int) -> dict:
    with tempfile.TemporaryDirectory(prefix="siia43-scaling-") as tmp:
        root = Path(tmp) / "in"
        for c in range(copies):
            (root / f"{c:03}").mkdir(parents=True)
            for i, path in enumerate(files):
                (root / f"{c:03}" / f"{i:05}{path.suffix}").symlink_to(path)
        links = find_documents(root)
        random.Random(0).shuffle(links)
        cpu = time.process_time()
        outcomes, seconds = convert_folder(root, Path(tmp) / "out", links, workers=workers)
        cpu = time.process_time() - cpu
        with open(Path(tmp) / "out" / "_events.jsonl") as f:
            times = sorted(json.loads(line)["time"] for line in f)
    low, high = times[len(times) // 10], times[len(times) * 9 // 10]
    return {"workers": workers, "documents": len(outcomes), "seconds": round(seconds, 2),
            "per_second": round(0.8 * len(outcomes) / max(high - low, 1e-9), 2), "done": sum(o.status == "done" for o in outcomes),
            "main_cpu": round(cpu / seconds, 3)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--workers", default="1,2,4,8,16,32,64")
    ap.add_argument("--sample", type=int, default=240)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args()
    files = [p for p in find_documents(args.folder.absolute(), KINDS) if guess_kind(p) in KINDS and not is_encrypted(p)]
    files = random.Random(0).sample(files, min(args.sample, len(files)))
    start = time.perf_counter()
    measure(files[:2], 1, 1)
    print(f"{len(files)} documenti diversi, {len(os.sched_getaffinity(0))} CPU, avvio {time.perf_counter() - start:.0f} s\n")
    print("| Worker | Documenti | Secondi in tutto | Documenti/s a regime | Resa rispetto al primo | CPU del processo principale |")
    print("|" + " --- |" * 6)
    rows = []
    for n in map(int, args.workers.split(",")):
        rows.append(r := measure(files, n, max(1, n // 2)))
        base = rows[0]["per_second"] / rows[0]["workers"]
        efficiency = f"{r['per_second'] / n / base:.0%}" if n != rows[0]["workers"] else "-"
        print(f"| {n} | {r['documents']} | {r['seconds']:.1f} | {r['per_second']:.1f} | "
              f"{efficiency} | {r['main_cpu']:.0%} |", flush=True)
    if args.json:
        args.json.write_text(json.dumps(rows, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
