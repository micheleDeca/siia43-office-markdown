"""Lettura dei dati veri per i grafici: tabelle di RISULTATI.md e file della prova su 100.000 file."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RISULTATI = ROOT / "siia43/eval/documents/RISULTATI.md"
PROVA = ROOT / "prova-100k"


def table(section: str) -> list[list[str]]:
    """Righe della prima tabella dopo il titolo di sezione che comincia con `section`."""
    text = RISULTATI.read_text(encoding="utf-8")
    start = text.index("\n## " + section)
    rows = []
    for line in text[start + 1:].splitlines()[1:]:
        if line.startswith("## "):
            break
        if re.match(r"\|\s*-", line):
            continue                     # riga di separazione
        if line.startswith("|"):
            rows.append([c.strip().strip("*") for c in line.strip().strip("|").split("|")])
        elif rows:
            break
    return rows[1:]                      # senza intestazione


def num(s: str) -> float:
    return float(s.replace(",", ".").replace("%", ""))


def samples(run: str) -> list[dict]:
    """campioni.csv: il nome della fase può contenere virgole, i numeri sono gli ultimi 8 campi."""
    out = []
    for line in (PROVA / run / "campioni.csv").read_text().splitlines()[1:]:
        parts = line.split(",")
        nums = [float(x) for x in parts[-8:]]
        out.append({"t": float(parts[0]), "fase": ",".join(parts[1:-8]),
                    **dict(zip(["totale", "fatti", "quarantena", "falliti", "in_corso", "da_fare", "memoria_mb", "processi"], nums))})
    return out


def trial(run: str) -> dict:
    return json.loads((PROVA / run / "prova.json").read_text())
