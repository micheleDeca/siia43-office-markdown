"""Lettura dei numeri dei fogli per i grafici: tabelle di siia43/eval/sheets/RISULTATI.md."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RISULTATI = ROOT / "siia43/eval/sheets/RISULTATI.md"


def tables(heading: str) -> list[list[list[str]]]:
    """Tutte le tabelle tra il titolo che comincia con `heading` e il titolo dopo dello stesso livello."""
    text = RISULTATI.read_text(encoding="utf-8")
    level = heading.split(" ")[0]
    start = text.index("\n" + heading)
    out: list[list[list[str]]] = []
    current: list[list[str]] = []
    for line in text[start + 1:].splitlines()[1:]:
        if line.startswith(level + " "):
            break
        if line.startswith("|"):
            if not re.match(r"\|\s*-", line):
                current.append([c.strip() for c in line.strip().strip("|").split("|")])
        elif current:
            out.append(current)
            current = []
    if current:
        out.append(current)
    return out


def num(text: str) -> float:
    return float(text.replace("*", "").replace(",", "."))
