"""Riconverte un campione di file già convertiti e confronta il Markdown byte per byte.

    python -m siia43.eval.riproducibilita INGRESSO CARTELLA_PROVA [--n 2000] [--workers 64]

Prende a caso n file "done" dal registro di CARTELLA_PROVA/uscita, li collega (hard link, niente
copie) in CARTELLA_PROVA/riprova/ingresso con lo stesso percorso, li converte in riprova/uscita e
confronta ogni Markdown con quello della prova. Scrive riprova/riproducibilita.json: quanti uguali,
quanti diversi per tipo e strumento, e per i primi 30 diversi la prima riga che cambia.
"""
import argparse
import json
import os
import random
import shutil
import sqlite3
import subprocess
import sys
from collections import Counter
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input", type=Path)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--n", type=int, default=2000)
    ap.add_argument("--workers", type=int, default=64)
    args = ap.parse_args()
    root, folder = args.input.resolve(), args.folder.resolve()
    con = sqlite3.connect(f"file:{folder / 'uscita/_siia43/registry.sqlite'}?mode=ro", uri=True)
    rows = con.execute("SELECT path, output, kind, tool FROM files WHERE status = 'done' ORDER BY path").fetchall()
    con.close()
    sample = random.Random(43).sample(rows, min(args.n, len(rows)))

    again = folder / "riprova"
    for path, *_ in sample:
        target = again / "ingresso" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            try:
                os.link(root / path, target)
            except OSError:
                shutil.copy2(root / path, target)
    subprocess.run([sys.executable, "-m", "siia43.cli", "run", str(again / "ingresso"), str(again / "uscita"),
                    "--workers", str(args.workers)], check=True, cwd=Path(__file__).parents[2],
                   stdout=open(again / "cli.log", "a"), stderr=subprocess.STDOUT)

    same, different, examples = 0, Counter(), []
    for path, output, kind, tool in sample:
        a = (folder / "uscita" / output).read_bytes()
        b_path = again / "uscita" / output
        b = b_path.read_bytes() if b_path.exists() else b""
        if a == b:
            same += 1
            continue
        different[f"{kind} · {tool}"] += 1
        if len(examples) < 30:
            la, lb = a.decode(errors="replace").splitlines(), b.decode(errors="replace").splitlines()
            i = next((i for i, (x, y) in enumerate(zip(la, lb)) if x != y), min(len(la), len(lb)))
            examples.append({"file": path, "riga": i + 1,
                             "prima": la[i][:200] if i < len(la) else None, "dopo": lb[i][:200] if i < len(lb) else None})
    result = {"campione": len(sample), "uguali": same, "diversi": dict(different), "esempi": examples}
    (again / "riproducibilita.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")
    print(f"{same}/{len(sample)} uguali byte per byte")


if __name__ == "__main__":
    main()
