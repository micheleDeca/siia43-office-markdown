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


_BOLD_LINE = re.compile(r"(\*\*\*?|___?)(?=\S)(.+?)(?<=\S)\1")
_LEADER = re.compile(r"…{2,}|\.{4,}|_{3,}")
_NOT_TEXT = re.compile(r"\s*(?:#|\||<!--|\[\^)")            # titolo, tabella, commento, nota
_ITEM = re.compile(r"\s*(?:[-*+>]|\d+[.)])\s+")                # voce di elenco o citazione
_MAX_WORDS = 12


def _paragraphs(lines: list[tuple[str, bool]]) -> list[tuple[int, int]]:
    """Inizio e fine (esclusa) di ogni paragrafo: righe di seguito, non vuote e fuori dal codice."""
    spans, start = [], None
    for i, (line, code) in enumerate(lines + [("", False)]):
        if line.strip() and not code:
            start = i if start is None else start
        elif start is not None:
            spans.append((start, i))
            start = None
    return spans


def bold_headings(markdown: str) -> str:
    """Promuove a titolo i paragrafi brevi tutti in grassetto che aprono una parte del documento.

    Nei documenti veri la maggior parte dei titoli non ha uno stile da titolo: è una riga in
    grassetto, staccata, seguita dal testo. La regola chiede tutto: una riga sola tutta in grassetto,
    al massimo 12 parole, che comincia con una maiuscola o una cifra e non finisce col punto (una
    frase intera in grassetto non è un titolo), senza tabulazioni né puntini da compilare, seguita da testo normale, anche una voce di elenco (più di 12 parole, o che
    finisce col punto).
    Il livello è uno sotto l'ultimo titolo vero; senza titoli veri, 1 per la prima riga del
    documento e 2 per le altre. Messa a punto sulla metà "messa a punto" del campione.
    """
    lines = list(mark_code(markdown.split("\n")))
    spans = _paragraphs(lines)
    out = [line for line, _ in lines]
    last = 0                      # livello dell'ultimo titolo vero
    seen_text = False
    for k, (start, end) in enumerate(spans):
        first = lines[start][0]
        if m := _HEADING.match(first):
            last = len(m.group(1))
            seen_text = True
            continue
        m = _BOLD_LINE.fullmatch(first.strip())
        inner = m.group(2).strip() if m and end - start == 1 else ""
        nxt = spans[k + 1] if k + 1 < len(spans) else None
        if inner and nxt and len(inner.split()) <= _MAX_WORDS and (inner[0].isupper() or inner[0].isdigit()) \
                and "\t" not in inner and not _LEADER.search(inner) and "**" not in inner \
                and not inner.endswith((".", ";", ",")):
            body = _ITEM.sub("", " ".join(lines[i][0].strip() for i in range(*nxt)), count=1)
            if not _NOT_TEXT.match(lines[nxt[0]][0]) and not _BOLD_LINE.fullmatch(body) \
                    and (len(body.split()) > 12 or body.endswith(".")):
                level = min(last + 1, 6) if last else (1 if not seen_text else 2)
                out[start] = "#" * level + " " + inner
                continue
        if not first.lstrip().startswith("<!--"):
            seen_text = True
    return "\n".join(out)


def finish(markdown: str, headings_from_bold: bool = False) -> str:
    """Titoli a partire dal livello 1, tabelle compatte, mai più di una riga vuota di fila.

    Con headings_from_bold anche le righe in grassetto che fanno da titolo diventano titoli
    (bold_headings); vale per i documenti, non per le diapositive."""
    marked = list(mark_code(markdown.replace("\r\n", "\n").split("\n")))
    levels = [len(m.group(1)) for line, code in marked if not code and (m := _HEADING.match(line))]
    lift = 1 - min(levels, default=1)       # Docling fa partire i titoli dal livello 2
    if headings_from_bold:
        marked = list(mark_code(bold_headings(shift_headings(markdown.replace("\r\n", "\n"), lift)).split("\n")))
        lift = 0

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
