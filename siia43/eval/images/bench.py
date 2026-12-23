"""I modelli sull'insieme di riferimento delle immagini: prima si leggono, poi si misura.

    SIIA43_GPU_PYTHON=… $SIIA43_GPU_PYTHON -m siia43.eval.images.bench leggi Qwen/Qwen3-VL-4B-Instruct --gpu 0
    python -m siia43.eval.images.bench misura

"leggi" gira nell'ambiente con vLLM (si importano solo la libreria standard, PIL e siia43.images): dà al modello
le immagini di riferimento-immagini/elenco.tsv come le darebbe la fase vera, con lo stesso prompt, e scrive le
risposte in riferimento-immagini/risposte/MODELLO.json. Il testo che ritrova RapidOCR si calcola una volta sola
per tutti i modelli e sta in risposte/ocr.json: serve per il controllo contro il testo inventato, e da solo fa
da termine di confronto per le trascrizioni.

"misura" confronta le risposte con annotazioni.yaml (metrics.py) e scrive RISULTATI.md. Le risposte contengono
il testo delle immagini e restano fuori dal repository come le annotazioni; RISULTATI.md ha solo numeri.
"""
import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

REFERENCE = Path("riferimento-immagini")
ANSWERS = "risposte"
OCR = "ocr.json"


def rows(reference: Path) -> list[dict]:
    lines = (reference / "elenco.tsv").read_text(encoding="utf-8").splitlines()
    keys = lines[0].split("\t")
    return [dict(zip(keys, line.split("\t"))) for line in lines[1:]]


def paths(reference: Path) -> list[Path]:
    return [reference / "immagini" / f"{r['impronta']}.{r['estensione']}" for r in rows(reference)]


def _ocr(image) -> str:
    from siia43.images import ocrcheck
    return ocrcheck.ocr(image)


def _load(path: Path):
    from siia43.images import prepare
    try:
        return prepare.load(path)
    except Exception as e:                       # come nella fase: un file rotto è un errore, non un'immagine
        return e


def ocr_texts(reference: Path, workers: int = 4, ocr=None) -> dict[str, str]:
    """Il testo di RapidOCR per ogni immagine; si calcola la prima volta e poi si rilegge."""
    out = reference / ANSWERS / OCR
    if out.exists():
        return json.loads(out.read_text(encoding="utf-8"))
    from siia43.images import prepare
    files = paths(reference)
    prepare.rasterize(files)
    images = {p.stem: _load(p) for p in files}
    todo = {sha: im for sha, im in images.items() if im is not None and not isinstance(im, Exception)}
    if ocr is None:
        with ProcessPoolExecutor(workers) as pool:
            texts = dict(zip(todo, pool.map(_ocr, todo.values())))
    else:
        texts = {sha: ocr(im) for sha, im in todo.items()}
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(texts, ensure_ascii=False, indent=1), encoding="utf-8")
    return texts


def read(reference: Path, model_name: str, batch: int = 64, ocr=None, workers: int = 4, prompt: str | None = None,
         label: str | None = None) -> Path:
    """Le risposte di un modello per tutte le immagini, con il loro accordo con l'OCR.

    prompt sostituisce la domanda di images/vlm.py, per provarne una diversa; label dà il nome alle risposte.
    """
    from siia43.images import ocrcheck, prepare, vlm
    if prompt is not None:
        vlm.PROMPT = prompt
    from siia43.images.stage import load_model
    seen = ocr_texts(reference, workers, ocr)
    files = paths(reference)
    prepare.rasterize(files)
    images = [_load(p) for p in files]
    answers: dict[str, dict] = {}
    todo = []
    for path, image in zip(files, images):
        if isinstance(image, Exception):
            answers[path.stem] = {"errore": f"{type(image).__name__}: {image}"[:300]}
        elif image is None:
            answers[path.stem] = {"tipo": "decorativa", "testo": ""}
        else:
            todo.append((path.stem, image))
    t = time.perf_counter()
    model = load_model(model_name)
    load_s = time.perf_counter() - t
    t = time.perf_counter()
    for start in range(0, len(todo), batch):
        group = todo[start:start + batch]
        for (sha, _), reading in zip(group, model.read([im for _, im in group])):
            if isinstance(reading, Exception):
                answers[sha] = {"errore": f"{type(reading).__name__}: {reading}"[:300]}
                continue
            answer = {"tipo": reading.kind, "testo": reading.text}
            if reading.kind == "testo":
                answer["accordo"] = ocrcheck.agreement(reading.text, seen.get(sha, ""))
            answers[sha] = answer
    seconds = time.perf_counter() - t
    name = label or model_name
    out = reference / ANSWERS / f"{name.replace('/', '_').replace(':', '_')}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"modello": name, "immagini": len(todo), "secondi": round(seconds, 1), "gruppo": batch,
                               "caricamento_s": round(load_s, 1), "risposte": answers},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    model.close()
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m siia43.eval.images.bench")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("leggi", help="le risposte di un modello (nell'ambiente con vLLM)")
    r.add_argument("modello")
    r.add_argument("--gpu", default="0")
    r.add_argument("--gruppo", type=int, default=64)
    r.add_argument("--ocr-worker", type=int, default=4)
    r.add_argument("--riferimento", type=Path, default=REFERENCE)
    r.add_argument("--prompt", type=Path, help="un file con una domanda diversa da quella di images/vlm.py")
    r.add_argument("--nome", help="nome delle risposte nei risultati (di norma il modello)")
    m = sub.add_parser("misura", help="le metriche e RISULTATI.md")
    m.add_argument("--riferimento", type=Path, default=REFERENCE)
    m.add_argument("--soglia", type=float, default=0.6, help="soglia di accordo con l'OCR della fase vera")
    m.add_argument("--risultati", type=Path, default=None, help="dove scrivere il riassunto (di norma RISULTATI.md)")
    a = p.parse_args(argv)
    if a.cmd == "leggi":
        os.environ["CUDA_VISIBLE_DEVICES"] = a.gpu
        prompt = a.prompt.read_text(encoding="utf-8") if a.prompt else None
        out = read(a.riferimento, a.modello, a.gruppo, workers=a.ocr_worker, prompt=prompt, label=a.nome)
        print(out, flush=True)
        os._exit(0)                              # vLLM a volte resta appeso alla chiusura
    from siia43.eval.images import metrics
    text = metrics.report(a.riferimento, a.soglia)
    target = a.risultati or Path(__file__).with_name("RISULTATI.md")
    target.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
