"""Le immagini del riferimento: si scelgono dei file dai corpora, si convertono, e da lì si prendono le immagini.

    python -m siia43.eval.images.sample documenti prova-immagini/ingresso
    python -m siia43.cli run prova-immagini/ingresso prova-immagini/uscita
    python -m siia43.eval.images.sample immagini prova-immagini/uscita riferimento-immagini
    python -m siia43.eval.images.sample parole prova-immagini/uscita riferimento-immagini

I file sono presi a caso da tutti i corpora, senza quelli protetti e quelli senza intestazione. Da ogni file si
prende al massimo un'immagine: altrimenti poche presentazioni piene di foto farebbero da sole mezzo campione.
Le decorative non ci sono, perché la conversione le ha già tolte. Con lo stesso seme esce la stessa scelta.

Le immagini a caso (gruppo "caso") dicono quanto spesso il tipo è giusto sul corpus vero, ma quelle di solo testo
sono poche, una su dodici, e per misurare le trascrizioni non bastano. Per questo c'è un secondo gruppo, "parole":
immagini in cui un OCR classico (RapidOCR) trova almeno 20 parole. Non le sceglie nessuno dei modelli da valutare.

In riferimento-immagini si scrive elenco.tsv (impronta, estensione, insieme, gruppo, file da cui viene) e una cartella
immagini/ con le copie da guardare, che resta fuori dal repository come le trascrizioni: sono documenti di altri.
"""
import argparse
import multiprocessing
import random
import shutil
import sqlite3
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from siia43.eval.campione_integrazione import CORPORA

SUFFIXES = {".docx", ".doc", ".odt", ".rtf", ".pptx", ".ppt", ".odp", ".xlsx", ".xls", ".ods", ".xlsb"}
LEFT_OUT = ("PASSWORD", "NOMAGIC")
SETS = ("messa-a-punto", "misura")
LIST = "elenco.tsv"
HEADER = "impronta\testensione\tinsieme\tgruppo\tfile"
MIN_WORDS = 20


def documents(target: Path, count: int, seed: int) -> int:
    if target.exists() and any(target.iterdir()):
        raise SystemExit(f"{target} non è vuota")
    files = sorted(p for p in CORPORA.rglob("*") if p.suffix.lower() in SUFFIXES and p.is_file() and not p.is_symlink()
                   and not any(w in str(p) for w in LEFT_OUT))
    chosen = random.Random(seed).sample(files, count)
    for source in chosen:
        dest = target / source.relative_to(CORPORA)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)
    return len(chosen)


def by_file(output: Path) -> dict[str, list[tuple[str, str]]]:
    """File convertito -> le sue immagini (impronta, estensione)."""
    db = sqlite3.connect(f"file:{output / '_siia43' / 'registry.sqlite'}?mode=ro", uri=True)
    found: dict[str, list[tuple[str, str]]] = {}
    for path, sha, ext in db.execute(
            "SELECT f.path, i.sha256, i.ext FROM files f JOIN file_images l ON l.file_id = f.id"
            " JOIN images i ON i.sha256 = l.sha256 WHERE f.status = 'done' ORDER BY f.path, i.sha256"):
        found.setdefault(path, []).append((sha, ext))
    return found


def choose(images: dict[str, list[tuple[str, str]]], count: int, seed: int) -> list[tuple[str, str, str, str]]:
    """(impronta, estensione, insieme, file): un'immagine per file, metà per insieme, in ordine casuale."""
    rng = random.Random(seed)
    files = list(images)
    rng.shuffle(files)
    taken: dict[str, tuple[str, str]] = {}
    for path in files:
        if len(taken) == count:
            break
        free = [x for x in images[path] if x[0] not in taken]      # lo stesso logo sta in più file
        if free:
            sha, ext = rng.choice(free)
            taken[sha] = (ext, path)
    if len(taken) < count:
        raise SystemExit(f"servono {count} immagini, ce ne sono {len(taken)}: converti più file")
    return [(sha, ext, SETS[i % 2], path) for i, (sha, (ext, path)) in enumerate(taken.items())]


def add(output: Path, target: Path, rows: list[tuple[str, str, str, str]], group: str) -> int:
    folder = target / "immagini"
    folder.mkdir(parents=True, exist_ok=True)
    for sha, ext, _, _ in rows:
        shutil.copyfile(output / "_immagini" / f"{sha}.{ext}", folder / f"{sha}.{ext}")
    path = target / LIST
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else [HEADER]
    lines += ["\t".join((sha, ext, part, group, name)) for sha, ext, part, name in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(rows)


def listed(target: Path) -> list[dict[str, str]]:
    if not (target / LIST).exists():
        return []
    head, *lines = (target / LIST).read_text(encoding="utf-8").splitlines()
    return [dict(zip(head.split("\t"), line.split("\t"))) for line in lines]


def pictures(output: Path, target: Path, count: int, seed: int) -> int:
    if listed(target):
        raise SystemExit(f"{target / LIST} esiste già: le etichette sono legate a quella scelta")
    return add(output, target, choose(by_file(output), count, seed), "caso")


def _words(path: Path) -> int:
    from siia43.images import ocrcheck, prepare
    try:
        image = prepare.load(path)
        return 0 if image is None else sum(ocrcheck.words(ocrcheck.ocr(image)).values())
    except Exception:                                 # file rotto
        return 0


def wordy(output: Path, target: Path, count: int, seed: int, workers: int = 10) -> int:
    """Il gruppo "parole": fra al massimo tre immagini per file, quelle in cui l'OCR trova abbastanza parole."""
    from siia43.images import prepare
    old = listed(target)
    if not old or any(r["gruppo"] == "parole" for r in old):
        raise SystemExit("prima serve il gruppo a caso" if not old else "il gruppo c'è già")
    taken, rng = {r["impronta"] for r in old}, random.Random(seed + 1)
    pool: dict[str, tuple[str, str]] = {}
    for path, images in sorted(by_file(output).items()):
        images = [x for x in images if x[0] not in taken]
        for sha, ext in rng.sample(images, min(3, len(images))):
            pool.setdefault(sha, (ext, path))
    with tempfile.TemporaryDirectory(prefix="siia43-parole-") as tmp:
        paths = [Path(tmp) / f"{sha}.{ext}" for sha, (ext, _) in pool.items()]
        for p in paths:
            shutil.copyfile(output / "_immagini" / p.name, p)
        prepare.rasterize(paths)
        with ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("spawn")) as ex:
            words = dict(zip(pool, ex.map(_words, paths, chunksize=8)))
    images: dict[str, list[tuple[str, str]]] = {}
    for sha, (ext, path) in pool.items():
        if words[sha] >= MIN_WORDS:
            images.setdefault(path, []).append((sha, ext))
    return add(output, target, choose(images, count, seed), "parole")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--seed", type=int, default=2026)
    sub = p.add_subparsers(dest="what", required=True)
    d = sub.add_parser("documenti", help="copia dei file a caso dai corpora")
    d.add_argument("target", type=Path)
    d.add_argument("--quanti", type=int, default=3000)
    i = sub.add_parser("immagini", help="sceglie le immagini da una conversione finita")
    i.add_argument("output", type=Path)
    i.add_argument("target", type=Path)
    i.add_argument("--quante", type=int, default=300)
    w = sub.add_parser("parole", help="aggiunge immagini con molte parole secondo l'OCR")
    w.add_argument("output", type=Path)
    w.add_argument("target", type=Path)
    w.add_argument("--quante", type=int, default=120)
    a = p.parse_args()
    if a.what == "documenti":
        print(f"{documents(a.target, a.quanti, a.seed)} file copiati in {a.target}")
    elif a.what == "parole":
        print(f"{wordy(a.output, a.target, a.quante, a.seed)} immagini aggiunte in {a.target}")
    else:
        print(f"{pictures(a.output, a.target, a.quante, a.seed)} immagini in {a.target}")


if __name__ == "__main__":
    main()
