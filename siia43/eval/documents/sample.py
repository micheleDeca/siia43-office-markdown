"""Sceglie 60 documenti e presentazioni reali da annotare e prepara quello che serve per farlo.

Uso:  python -m siia43.eval.documents.sample USCITA [--seed 0] [--corpora CARTELLA]

40 documenti e 20 presentazioni, da docx-corpus, GovDocs1 e NapierOne, divisi in parti uguali
tra piccoli, medi e grandi (in pagine o diapositive). Per ogni file scelto, in USCITA:

- realeNNN.ext: l'originale, con un nome corto;
- versioni/realeNNN.ext: le altre versioni della stessa famiglia fatte con LibreOffice
  (.docx e .doc, .odt; .pptx e .ppt, .odp), da misurare con lo stesso riferimento;
- pagine/realeNNN/: ogni pagina (o diapositiva) come immagine a 100 dpi e come testo, dal PDF di
  LibreOffice, e per le presentazioni le note del relatore. Servono a scrivere il riferimento
  guardando il documento, senza passare dai convertitori che si misurano.
- campione.tsv: origine, pagine, fascia di dimensione e metà. "messa a punto" si può guardare
  mentre si correggono gli adattatori; "misura" serve solo per il numero finale.

Il riferimento realeNNN.md si scrive dopo, seguendo ANNOTARE.md. I file sono dati non fidati:
LibreOffice li apre in sola lettura e con le macro disattivate.
"""
import argparse
import csv
import hashlib
import random
import shutil
import subprocess
import tempfile
from pathlib import Path

from siia43.pipeline.libreoffice import Office, OfficeError
from siia43.pipeline.router import is_encrypted

CORPORA = Path(__file__).resolve().parents[3] / "corpora"
PLAN = [                                  # famiglia, cartella nei corpora, estensione, quanti
    ("documento", "docx-corpus", ".docx", 14),
    ("documento", "napierone/DOCX-tiny", ".docx", 6),
    ("documento", "govdocs1/files", ".doc", 14),
    ("documento", "napierone/DOC-tiny", ".doc", 6),
    ("presentazione", "napierone/PPTX-tiny", ".pptx", 10),
    ("presentazione", "govdocs1/files", ".ppt", 6),
    ("presentazione", "napierone/PPT-tiny", ".ppt", 4),
]
BANDS = {"documento": {"piccolo": (1, 2), "medio": (3, 6), "grande": (7, 20)},
         "presentazione": {"piccolo": (1, 6), "medio": (7, 15), "grande": (16, 30)}}
VERSIONS = {".docx": ("doc", "odt"), ".doc": ("docx", "odt"), ".pptx": ("ppt", "odp"), ".ppt": ("pptx", "odp")}
MIN_CHARS = {"documento": 300, "presentazione": 200}    # sotto, è quasi solo immagini: non misura niente
MAX_BYTES = 20_000_000
DPI = 100


def _band(family: str, pages: int) -> str | None:
    return next((name for name, (low, high) in BANDS[family].items() if low <= pages <= high), None)


def _quotas(count: int) -> dict[str, int]:
    return {name: count // 3 + (i < count % 3) for i, name in enumerate(("piccolo", "medio", "grande"))}


def _pdf_text(pdf: Path) -> list[str]:
    text = subprocess.run(["pdftotext", "-enc", "UTF-8", str(pdf), "-"], capture_output=True, text=True,
                          timeout=120).stdout
    return text.split("\f")[:-1] if text.endswith("\f") else text.split("\f")


def _measure(office: Office, path: Path, scratch: Path) -> tuple[int, int, list[str], list[str] | None] | None:
    """Pagine, caratteri, testo per pagina e note; None se LibreOffice non lo apre."""
    pdf = scratch / "prova.pdf"
    try:
        notes = office.export_pdf(path, pdf)
    except OfficeError:
        return None
    pages = _pdf_text(pdf)
    return len(pages), sum(len(p.strip()) for p in pages), pages, notes


def choose(office: Office, corpora: Path, seed: int, scratch: Path) -> list[dict]:
    chosen, seen = [], set()
    for family, folder, ext, count in PLAN:
        files = sorted(p for p in (corpora / folder).iterdir() if p.suffix.lower() == ext)
        random.Random(f"{seed}-{folder}-{ext}").shuffle(files)
        quotas, spare = _quotas(count), []
        for path in files:
            if not any(quotas.values()):
                break
            if path.stat().st_size > MAX_BYTES:
                continue
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if digest in seen or is_encrypted(path):
                continue
            measured = _measure(office, path, scratch)
            if measured is None or measured[1] < MIN_CHARS[family]:
                continue
            seen.add(digest)
            band = _band(family, measured[0])
            entry = {"family": family, "path": path, "origin": path.relative_to(corpora).as_posix(),
                     "pages": measured[0], "chars": measured[1], "band": band}
            if band and quotas[band]:
                quotas[band] -= 1
                chosen.append(entry)
            elif band:
                spare.append(entry)
        for band, missing in quotas.items():      # fascia che il corpus non riempie: si prende dalle altre
            for entry in [e for e in spare if e["band"] != band][:missing]:
                spare.remove(entry)
                chosen.append(entry)
                print(f"{folder}: pochi file '{band}', preso un '{entry['band']}' al suo posto")
    return chosen


def prepare(office: Office, chosen: list[dict], out: Path, seed: int) -> None:
    rng, halves = random.Random(seed), ("messa a punto", "misura")
    cells: dict[tuple, list[dict]] = {}
    for entry in chosen:
        cells.setdefault((entry["path"].parent, entry["band"]), []).append(entry)
    turn = 0
    for cell in cells.values():                   # metà e metà in ogni corpus e fascia
        rng.shuffle(cell)
        for entry in cell:
            entry["half"], turn = halves[turn % 2], turn + 1

    (out / "versioni").mkdir(parents=True, exist_ok=True)
    rows = []
    for n, entry in enumerate(chosen, 1):
        name, ext = f"reale{n:03}", entry["path"].suffix.lower()
        original = out / f"{name}{ext}"
        shutil.copyfile(entry["path"], original)
        versions = []
        for kind in VERSIONS[ext]:
            try:
                office.convert(original, out / "versioni" / f"{name}.{kind}", kind)
                versions.append(kind)
            except OfficeError as e:
                print(f"{name}: versione .{kind} non riuscita ({e})")
        pages_dir = out / "pagine" / name
        pages_dir.mkdir(parents=True, exist_ok=True)
        pdf = pages_dir / f"{name}.pdf"
        notes = office.export_pdf(original, pdf)
        label = "diapositiva" if notes is not None else "pagina"
        subprocess.run(["pdftoppm", "-r", str(DPI), "-png", str(pdf), str(pages_dir / label)], check=True, timeout=600)
        for i, text in enumerate(_pdf_text(pdf), 1):
            (pages_dir / f"{label}-{i:02}.txt").write_text(text, encoding="utf-8")
        for png in list(pages_dir.glob(f"{label}-*.png")):       # pdftoppm numera con le cifre che servono: 2 sempre
            number = int(png.stem.rsplit("-", 1)[1])
            png.rename(pages_dir / f"{label}-{number:02}.png")
        for i, text in enumerate(notes or [], 1):
            if text:
                (pages_dir / f"note-{i:02}.txt").write_text(text + "\n", encoding="utf-8")
        pdf.unlink()
        rows.append({"nome": original.name, "origine": entry["origin"],
                     "famiglia": entry["family"], "pagine": entry["pages"], "caratteri": entry["chars"],
                     "fascia": entry["band"], "metà": entry["half"], "versioni": " ".join(versions),
                     "note": sum(1 for t in notes or [] if t)})
    with open(out / "campione.tsv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("out", type=Path)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--corpora", type=Path, default=CORPORA)
    args = ap.parse_args()
    if args.out.exists() and any(p.name != "ANNOTARE.md" for p in args.out.iterdir()):
        raise SystemExit(f"{args.out} non è vuota: il campione si prepara una volta sola")
    with tempfile.TemporaryDirectory() as tmp:
        office = Office(Path(tmp) / "profilo")
        try:
            chosen = choose(office, args.corpora, args.seed, Path(tmp))
            prepare(office, chosen, args.out, args.seed)
        finally:
            office.close()
    print(f"{len(chosen)} file in {args.out}; elenco in {args.out / 'campione.tsv'}")


if __name__ == "__main__":
    main()
