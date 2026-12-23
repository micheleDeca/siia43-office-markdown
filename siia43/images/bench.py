"""Velocità dei modelli sulla GPU, sulle stesse immagini: python -m siia43.images.bench CARTELLA MODELLO [--n 200]

Scrive accanto, in bench-<modello>.json, tempi e risposte, da guardare a mano. La qualità vera si misura
sull'insieme di riferimento di Antonio; qui si guarda la velocità e se le risposte hanno senso.
"""
import argparse
import json
import os
import random
import sys
import time
from collections import Counter
from pathlib import Path

from siia43.images import prepare


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("cartella", type=Path, help="una cartella _immagini")
    p.add_argument("modello")
    p.add_argument("--n", type=int, default=200)
    p.add_argument("--gpu", default="0")
    p.add_argument("--gruppo", type=int, default=64)
    a = p.parse_args(argv)
    os.environ["CUDA_VISIBLE_DEVICES"] = a.gpu
    files = sorted(f for f in a.cartella.iterdir() if f.suffix[1:] in prepare.VECTOR | {"png", "jpg", "gif", "bmp", "tif"})
    random.Random(43).shuffle(files)
    prepare.rasterize([f for f in files if f.suffix[1:] in prepare.VECTOR])
    images, names = [], []
    for f in files:
        try:
            im = prepare.load(f)
        except Exception:
            continue
        if im is not None:
            images.append(im)
            names.append(f.name)
        if len(images) == a.n:
            break
    from siia43.images.vlm import Model
    t = time.perf_counter()
    model = Model(a.modello)
    load_s = time.perf_counter() - t
    model.read(images[:4])                                 # riscaldamento
    t = time.perf_counter()
    readings, tokens = [], 0
    for start in range(0, len(images), a.gruppo):
        readings += model.read(images[start:start + a.gruppo])
        tokens += model.tokens
    seconds = time.perf_counter() - t
    kinds = Counter("errore" if isinstance(r, Exception) else r.kind for r in readings)
    summary = {"modello": a.modello, "immagini": len(images), "secondi": round(seconds, 1),
               "immagini_al_secondo": round(len(images) / seconds, 2), "caricamento_s": round(load_s, 1),
               "token_in_uscita_medi": round(tokens / max(1, len(images))), "tipi": dict(kinds)}
    print(json.dumps(summary, ensure_ascii=False), flush=True)
    out = a.cartella.parent / f"bench-{a.modello.replace('/', '_')}.json"
    out.write_text(json.dumps({**summary, "risposte": [
        {"file": n, **({"errore": str(r)} if isinstance(r, Exception) else {"tipo": r.kind, "testo": r.text})}
        for n, r in zip(names, readings)]}, ensure_ascii=False, indent=1))
    sys.stdout.flush()
    model.close()
    os._exit(0)                                            # vLLM a volte resta appeso alla chiusura


if __name__ == "__main__":
    sys.exit(main())
