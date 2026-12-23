"""Campione di 1.000 file per la prova d'integrazione: copia i file scelti dai corpora in una cartella.

    python -m siia43.eval.campione_integrazione /mnt/dati/semantics/campione-integrazione

Composizione decisa insieme (docs/note-di-lavoro/punti-da-decidere-con-michele.md, punto 6, e docs/note-di-lavoro/stato-del-progetto-per-antonio.md,
punto 6): circa 400 fogli e 600 documenti e presentazioni, più gli 11 .xlsb di Apache POI
e i 4 .rtf di GovDocs1, così ogni strada del router passa almeno una volta. Con lo stesso seme esce
lo stesso campione. I file si copiano senza aprirli (sono dati non fidati), con la struttura di
cartelle dei corpora, e accanto si scrive elenco.tsv con l'origine di ognuno.
"""
import argparse
import random
import shutil
from pathlib import Path

CORPORA = Path("/mnt/dati/semantics/corpora")

# (cartella nei corpora, estensione, quanti; None = tutti)
COMPOSITION = [
    # fogli: 411
    ("enron/files", ".xlsx", 170),
    ("enron/files", ".xls", 30),
    ("napierone/XLSX-tiny", ".xlsx", 50),
    ("napierone/XLS-tiny", ".xls", 50),
    ("napierone/ODS-tiny", ".ods", 50),
    ("govdocs1/files", ".xls", 50),
    ("xlsb-poi", ".xlsb", None),
    # documenti e presentazioni: 589
    ("docx-corpus", ".docx", 165),
    ("napierone/DOCX-tiny", ".docx", 60),
    ("napierone/DOC-tiny", ".doc", 60),
    ("napierone/PPTX-tiny", ".pptx", 60),
    ("napierone/PPT-tiny", ".ppt", 60),
    ("napierone/DOCX-PASSWORD-tiny", ".docx", 20),
    ("napierone/DOC-PASSWORD-tiny", ".doc", 20),
    ("napierone/PPT-PASSWORD-tiny", ".ppt", 20),
    ("napierone/DOCX-NOMAGIC-tiny", ".docx", 20),
    ("govdocs1/files", ".doc", 50),
    ("govdocs1/files", ".ppt", 50),
    ("govdocs1/files", ".rtf", None),
]


def choose(seed: int = 2026) -> list[Path]:
    """I file del campione, relativi a CORPORA, nell'ordine della composizione."""
    rng = random.Random(seed)
    chosen: list[Path] = []
    for folder, suffix, count in COMPOSITION:
        files = sorted(p for p in (CORPORA / folder).iterdir()
                       if p.is_file() and not p.is_symlink() and p.suffix.lower() == suffix)
        if count is not None:
            if len(files) < count:
                raise SystemExit(f"{folder}: servono {count} file {suffix}, ce ne sono {len(files)}")
            files = sorted(rng.sample(files, count))
        chosen += [p.relative_to(CORPORA) for p in files]
    return chosen


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("target", type=Path)
    p.add_argument("--seed", type=int, default=2026)
    args = p.parse_args()
    if args.target.exists() and any(args.target.iterdir()):
        raise SystemExit(f"{args.target} non è vuota")
    chosen = choose(args.seed)
    lines = ["file\tbyte"]
    for rel in chosen:
        dest = args.target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(CORPORA / rel, dest)
        lines.append(f"{rel}\t{dest.stat().st_size}")
    (args.target / "elenco.tsv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(chosen)} file copiati in {args.target}")


if __name__ == "__main__":
    main()
