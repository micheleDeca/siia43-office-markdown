"""Sceglie fogli reali da annotare a mano e prepara una bozza di riferimento per ciascuno.

Uso:  python -m siia43.eval.sheets.sample USCITA [--count 60] [--seed 0] [--corpora CARTELLA]

Pesca dai corpora (Enron, GovDocs1, NapierOne) un campione vario: metà .xlsx, un quarto .xls,
un quarto .ods se ci sono, e per ogni tipo file piccoli, medi e grandi. Copia ogni file in
USCITA con un nome corto (reale001.xlsx...) e accanto scrive reale001.md, l'uscita del nostro
convertitore: è solo una bozza. Va corretta a mano seguendo ANNOTARE.md, che spiega cosa
controllare; finché nessuno l'ha corretta, misurare il nostro convertitore su quella bozza
darebbe 1 per costruzione. Per questo ogni bozza comincia con un commento da togliere quando
è stata rivista: bench.py salta i riferimenti che lo hanno ancora.

L'elenco dei file scelti, con il percorso d'origine, è in USCITA/campione.tsv.
"""
import argparse
import random
import shutil
from pathlib import Path

from siia43.converters.sheets import SheetsConverter

CORPORA = Path(__file__).resolve().parents[3] / "corpora"
DRAFT = "<!-- BOZZA: da rivedere a mano, vedi ANNOTARE.md; togliere questa riga quando è corretta -->\n"
GUIDE = """# Come annotare i fogli

Ogni `realeNNN.md` è l'uscita del nostro convertitore, da correggere finché non è quello che una persona scriverebbe guardando il foglio. Aprire il foglio con LibreOffice a macro disattivate (sono file non fidati).

Cosa controllare, per ogni foglio:

1. Un titolo `## nome del foglio` per ogni foglio, nell'ordine, nascosti compresi.
2. Ogni tabella è una tabella Markdown separata. Due tabelle diverse non vanno unite; una tabella interrotta da una riga vuota resta una.
3. L'intestazione è la riga dei nomi di colonna. Se occupa più righe (celle unite "Q1" sopra "Gen" e "Feb") i nomi si compongono con " · ": `Q1 · Gen`. Una colonna senza nome prende la sua lettera (`A`, `B`...), e così tutte le colonne di una tabella senza intestazione.
4. Titoli e note sopra o sotto una tabella non sono righe della tabella: vanno come testo (il titolo in grassetto).
5. Una cella unita in verticale nel corpo ripete il suo valore in ogni riga che copre.
6. I valori restano come sono salvati nel file: numeri senza separatore delle migliaia, punto decimale, date `AAAA-MM-GG`, VERO/FALSO come `TRUE`/`FALSE`. Non serve rifare i formati di visualizzazione (valute, percentuali).
7. Le tabelle lunghe si possono tagliare alle prime 200 righe: le metriche guardano tutte le righe del riferimento, quindi basta che quelle presenti siano giuste.

Didascalie come `**Tabella A1:E6**` e righe `_Righe 2–201..._` si possono lasciare o togliere: le metriche guardano tabelle e nomi dei fogli.

Finito un file, togliere la prima riga (`<!-- BOZZA ... -->`).
"""


def candidates(corpora: Path) -> dict[str, list[Path]]:
    found: dict[str, list[Path]] = {"xlsx": [], "xls": [], "ods": []}
    for folder in ("enron/files", "govdocs1/files", "napierone/XLSX-tiny", "napierone/XLS-tiny", "napierone/ODS-tiny"):
        for path in sorted((corpora / folder).glob("*")):
            kind = path.suffix[1:].lower()
            if kind in found and path.is_file():
                found[kind].append(path)
    return found


def _stratified(rng: random.Random, files: list[Path], n: int) -> list[Path]:
    """n file presi in parti uguali da tre fasce di dimensione."""
    files = sorted(files, key=lambda p: p.stat().st_size)
    thirds = [files[i * len(files) // 3:(i + 1) * len(files) // 3] for i in range(3)]
    chosen: list[Path] = []
    for i, band in enumerate(thirds):
        want = n // 3 + (1 if i < n % 3 else 0)
        chosen += rng.sample(band, min(want, len(band)))
    return chosen


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("output", type=Path)
    p.add_argument("--count", type=int, default=60)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--corpora", type=Path, default=CORPORA)
    args = p.parse_args()
    rng = random.Random(args.seed)
    found = candidates(args.corpora)
    quota = {"xlsx": args.count // 2, "xls": args.count // 4}
    quota["ods"] = args.count - quota["xlsx"] - quota["xls"] if found["ods"] else 0
    if not found["ods"]:
        quota["xlsx"] = args.count - quota["xls"]
    converter = SheetsConverter()
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "ANNOTARE.md").write_text(GUIDE, encoding="utf-8")
    lines = ["nome\torigine\tbyte\tavvisi"]
    n = 0
    for kind in ("xlsx", "xls", "ods"):
        for source in _stratified(rng, found[kind], quota[kind]):
            n += 1
            target = args.output / f"reale{n:03}.{kind}"
            shutil.copyfile(source, target)
            try:
                result = converter.convert(target)
                draft, warnings = DRAFT + result.markdown, "; ".join(result.warnings)
            except Exception as e:          # il convertitore non ce la fa: la bozza è da scrivere da zero
                draft, warnings = DRAFT, f"{type(e).__name__}: {e}"
            target.with_suffix(".md").write_text(draft, encoding="utf-8")
            lines.append(f"{target.name}\t{source.relative_to(args.corpora)}\t{source.stat().st_size}\t{warnings[:300]}")
    (args.output / "campione.tsv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{n} fogli in {args.output}: correggere le bozze seguendo ANNOTARE.md")


if __name__ == "__main__":
    main()
