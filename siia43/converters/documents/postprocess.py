"""Ritocchi finali uguali per tutti i convertitori, così l'uscita non dipende dal tool usato."""
import re
from collections.abc import Iterator

_FENCE = re.compile(r"\s*(?:[-*+>]\s+|\d+[.)]\s+)*(`{3,}|~{3,})")
_HEADING = re.compile(r"(#{1,6})(?=\s)")
_PIPE_ROW = re.compile(r"\s*\|.*\|\s*$")
_SEPARATOR = re.compile(r"\s*\|(\s*:?-+:?\s*\|)+\s*$")


def mark_code(lines: list[str]) -> Iterator[tuple[str, bool]]:
    """Per ogni riga dice se sta dentro un blocco di codice (recinti ``` e ~~~ compresi)."""
    fence = None
    for line in lines:
        m = _FENCE.match(line)
        if fence:
            yield line, True
            if m and m.group(1).startswith(fence) and not line.strip().strip(fence[0]):
                fence = None
        else:
            fence = m.group(1) if m else None
            yield line, m is not None


def _shift(line: str, by: int) -> str:
    m = _HEADING.match(line)
    return "#" * min(max(len(m.group(1)) + by, 1), 6) + line[m.end():] if m else line


def shift_headings(markdown: str, by: int) -> str:
    """Sposta tutti i titoli di `by` livelli (negativo = verso l'alto)."""
    return "\n".join(line if code else _shift(line, by) for line, code in mark_code(markdown.split("\n")))


def _compact_row(line: str) -> str:
    """Toglie gli spazi di allineamento dalle tabelle: sono token sprecati."""
    if not _PIPE_ROW.match(line):
        return line
    if _SEPARATOR.match(line):
        return "|" + " --- |" * (line.count("|") - 1)
    cells = re.split(r"(?<!\\)\|", line.strip()[1:-1])
    return "| " + " | ".join(c.strip() for c in cells) + " |"


def finish(markdown: str) -> str:
    """Titoli a partire dal livello 1, tabelle compatte, mai più di una riga vuota di fila."""
    marked = list(mark_code(markdown.replace("\r\n", "\n").split("\n")))
    levels = [len(m.group(1)) for line, code in marked if not code and (m := _HEADING.match(line))]
    lift = 1 - min(levels, default=1)       # Docling fa partire i titoli dal livello 2

    out: list[str] = []
    for line, code in marked:
        if code:
            out.append(line)
            continue
        line = _compact_row(_shift(line, lift))
        if not line.strip():
            line = ""
            if out and out[-1] == "":
                continue
        elif (len(out) >= 2 and _SEPARATOR.match(out[-1]) and _PIPE_ROW.match(line)
              and out[-2].startswith("|") and not out[-2].replace("|", "").strip()):
            # intestazione vuota: la prima riga di dati prende il suo posto
            out[-2] = line
            continue
        out.append(line)
    text = "\n".join(out).strip("\n")
    return text + "\n" if text.strip() else ""
