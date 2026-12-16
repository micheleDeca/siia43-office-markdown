"""Controllo a campione dei riferimenti scritti dall'agente.

Uso:  python -m siia43.eval.documents.review prepara CARTELLA [--seed 0]
      python -m siia43.eval.documents.review serve CARTELLA [--host 127.0.0.1] [--port 8765]
      python -m siia43.eval.documents.review accordo CARTELLA

prepara: sceglie 15 file della metà "misura" (5 per fascia di dimensione), copia i loro
riferimenti così come li ha scritti l'agente in CARTELLA/agente/ e scrive CARTELLA/revisione.tsv.
Poi una persona corregge ogni realeNNN.md scelto guardando il documento, e alla fine scrive
"fatto" nella colonna stato, con una riga su cosa ha cambiato.

accordo: per ogni file controllato confronta la versione dell'agente con quella corretta, con le
stesse metriche usate per i convertitori. Se i punteggi sono vicini a 1, le correzioni hanno
cambiato poco e i riferimenti dell'agente sono affidabili; dove si allontanano si vede su cosa.

serve: la pagina web per fare il controllo senza aprire file a mano (review_app.py).
"""
import argparse
import csv
import random
import shutil
from pathlib import Path
from statistics import mean

from siia43.eval.documents.metrics import METRICS, score

PER_BAND = 5
FIELDS = ["nome", "famiglia", "fascia", "stato", "cosa è cambiato"]


def _sample(folder: Path) -> list[dict]:
    with open(folder / "campione.tsv", encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def prepare(folder: Path, seed: int) -> None:
    if (folder / "revisione.tsv").exists():
        raise SystemExit("revisione.tsv c'è già: il campione da controllare si sceglie una volta sola")
    rng, chosen = random.Random(seed), []
    for band in ("piccolo", "medio", "grande"):
        rows = sorted((r for r in _sample(folder) if r["metà"] == "misura" and r["fascia"] == band),
                      key=lambda r: r["nome"])
        chosen += rng.sample(rows, min(PER_BAND, len(rows)))
    (folder / "agente").mkdir(exist_ok=True)
    for row in chosen:
        name = Path(row["nome"]).stem
        reference = folder / f"{name}.md"
        if not reference.exists():
            raise SystemExit(f"manca {reference}: prima l'agente deve scrivere i riferimenti")
        shutil.copyfile(reference, folder / "agente" / f"{name}.md")
    with open(folder / "revisione.tsv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, delimiter="\t")
        writer.writeheader()
        for row in sorted(chosen, key=lambda r: r["nome"]):
            writer.writerow({"nome": Path(row["nome"]).stem, "famiglia": row["famiglia"], "fascia": row["fascia"],
                             "stato": "da controllare", "cosa è cambiato": ""})
    print(f"{len(chosen)} file da controllare: elenco in {folder / 'revisione.tsv'}")


def agreement(folder: Path) -> None:
    with open(folder / "revisione.tsv", encoding="utf-8") as f:
        done = [r for r in csv.DictReader(f, delimiter="\t") if r["stato"].strip().lower() == "fatto"]
    if not done:
        raise SystemExit("nessun file con stato 'fatto' in revisione.tsv")
    names = {"text": "Testo", "words": "Parole", "headings": "Titoli", "lists": "Elenchi", "tables": "Tabelle"}
    print("| File | " + " | ".join(names[m] for m in METRICS) + " | Cosa è cambiato |")
    print("|" + " --- |" * (len(METRICS) + 2))
    totals = {m: [] for m in METRICS}
    for row in done:
        corrected = (folder / f"{row['nome']}.md").read_text(encoding="utf-8")
        original = (folder / "agente" / f"{row['nome']}.md").read_text(encoding="utf-8")
        scores = score(corrected, original)
        cells = []
        for m in METRICS:
            if scores[m] is None:
                cells.append("–")
            else:
                totals[m].append(scores[m])
                cells.append(f"{scores[m]:.3f}")
        print(f"| {row['nome']} | " + " | ".join(cells) + f" | {row['cosa è cambiato']} |")
    print(f"| **media su {len(done)}** | "
          + " | ".join(f"**{mean(v):.3f}**" if v else "–" for v in totals.values()) + " | |")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=["prepara", "serve", "accordo"])
    ap.add_argument("folder", type=Path)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    if args.command == "serve":
        from siia43.eval.documents.review_app import serve
        serve(args.folder, args.host, args.port)
    else:
        prepare(args.folder, args.seed) if args.command == "prepara" else agreement(args.folder)


if __name__ == "__main__":
    main()
