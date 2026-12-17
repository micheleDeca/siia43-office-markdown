"""Metriche di fedeltà: confrontano due Markdown guardando la struttura, non la sintassi.

I due testi passano dallo stesso parser, quindi "* voce" e "- voce", o "\\_" e "_", sono uguali.
Tutti i punteggi vanno da 0 a 1.

- text: 1 - distanza di edit normalizzata su tutto il testo, celle delle tabelle comprese (una
  riga di tabella è una riga di testo). Conta anche l'ordine: un blocco spostato costa caro
- words: F1 sulle parole di tutto il testo, senza guardare l'ordine né la struttura. Dice solo
  se del testo manca o è in più; non entra nella media del benchmark
- headings: F1 sui titoli; livello, testo e ordine devono coincidere. Se tutti i livelli sono
  spostati di uno non è un errore: conta la gerarchia, non da che livello parte
- lists: F1 sulle voci di elenco; profondità, tipo (puntato o numerato), testo e ordine

Nei titoli e nelle voci di elenco un marcatore iniziale ("1.2", "a)", "IV.", "(b)") non conta:
c'è chi riporta la numerazione del documento nel testo e chi la lascia al Markdown.
- tables: TEDS medio. Le tabelle si abbinano in ordine; una mancante o in più vale 0

Una metrica è None se l'elemento non c'è in nessuno dei due documenti.
"""
import re
from dataclasses import dataclass, field

from apted import APTED
from apted import Config as AptedConfig
from lxml import html as lxml_html
from markdown_it import MarkdownIt
from collections import Counter

from rapidfuzz.distance import LCSseq, Levenshtein

METRICS = ("text", "words", "headings", "lists", "tables")
AVERAGED = ("text", "headings", "lists", "tables")      # words misura lo stesso testo di text
_WORD = re.compile(r"\w+")
_parser = MarkdownIt("commonmark").enable(["table", "strikethrough"])
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_MARKER = re.compile(r"^(?:\(?(?:\d+(?:\.\d+)*|[a-zA-Z]|[ivxlcdmIVXLCDM]+)[.)]|\d+(?:\.\d+)+)\s+")

Table = list[list[str]]


def _clean(text: str) -> str:
    return " ".join(text.split())


@dataclass
class Structure:
    headings: list[tuple[int, str]] = field(default_factory=list)
    items: list[tuple[int, bool, str]] = field(default_factory=list)
    tables: list[Table] = field(default_factory=list)
    text: list[str] = field(default_factory=list)


def _inline(token) -> str:
    parts = []
    for t in token.children or []:
        if t.type in ("text", "code_inline"):
            parts.append(t.content)
        elif t.type in ("softbreak", "hardbreak") or (t.type == "html_inline" and t.content.startswith("<br")):
            parts.append(" ")
    return _clean("".join(parts))


def _html_tables(source: str) -> list[Table]:
    """Tabelle HTML, con le celle unite ripetute in ogni posizione che coprono."""
    tables = []
    for table in lxml_html.fragment_fromstring(source, create_parent="div").xpath(".//table[not(ancestor::table)]"):
        grid: dict[tuple[int, int], str] = {}
        rows = table.xpath("./tr | ./*/tr")
        for r, row in enumerate(rows):
            c = 0
            for cell in row.xpath("./td | ./th"):
                while (r, c) in grid:
                    c += 1
                height, width = int(cell.get("rowspan", 1)), int(cell.get("colspan", 1))
                for i in range(r, min(r + height, len(rows))):
                    for j in range(c, c + width):
                        grid[i, j] = _clean(" ".join(cell.itertext()))
                c += width
        width = max((j for _, j in grid), default=-1) + 1
        tables.append([[grid.get((r, j), "") for j in range(width)] for r in range(len(rows))])
    return tables


_NOTE = re.compile(r"\[\^[^\]\s]+\]:[ \t]*")


def _split_notes(markdown: str) -> tuple[str, list[tuple[str, str]]]:
    """Toglie dal testo le definizioni delle note ([^1]: …, con le righe rientrate che le continuano).

    In Markdown la loro posizione non cambia il documento: chi legge le trova sempre in fondo.
    """
    body, notes = [], []
    lines = markdown.splitlines(keepends=True)
    i = 0
    while i < len(lines):
        match = _NOTE.match(lines[i])
        if not match:
            body.append(lines[i])
            i += 1
            continue
        label, content = match.group(0).rstrip(" \t:"), [lines[i][match.end():]]
        i += 1
        while i < len(lines):
            nxt = next((l for l in lines[i:] if l.strip()), "")
            if lines[i].startswith(("    ", "\t")) or (not lines[i].strip() and nxt.startswith(("    ", "\t"))):
                content.append(lines[i][4:] if lines[i].startswith("    ") else lines[i].lstrip("\t"))
                i += 1
            else:
                break
        notes.append((label, "".join(content)))
    return "".join(body), notes


def parse(markdown: str) -> Structure:
    markdown, notes = _split_notes(markdown)
    out = _parse_body(markdown)
    for label, content in notes:     # in fondo, nell'ordine in cui sono scritte
        out.text.append(_clean(label + ": " + " ".join(_parse_body(content).text)))
    return out


def _parse_body(markdown: str) -> Structure:
    out = Structure()
    lists: list[bool] = []                 # elenchi aperti: True se numerati
    pending = False                        # la voce corrente aspetta ancora il suo testo
    heading = 0
    tokens = iter(_parser.parse(markdown))
    for token in tokens:
        kind = token.type
        if kind in ("bullet_list_open", "ordered_list_open"):
            lists.append(kind.startswith("ordered"))
        elif kind in ("bullet_list_close", "ordered_list_close"):
            lists.pop()
        elif kind == "list_item_open":
            pending = True
        elif kind == "heading_open":
            heading = int(token.tag[1])
        elif kind == "inline":
            if text := _inline(token):
                out.text.append(text)
                if heading:
                    out.headings.append((heading, _MARKER.sub("", text)))
                elif lists and pending:
                    out.items.append((len(lists), lists[-1], _MARKER.sub("", text)))
            heading, pending = 0, False
        elif kind in ("fence", "code_block"):
            out.text.append(_clean(token.content))
        elif kind == "html_block":
            source = _COMMENT.sub("", token.content)
            if "<table" in source:
                tables = _html_tables(source)
                out.tables.extend(tables)
                out.text.extend(" ".join(row) for table in tables for row in table)
            elif text := _clean(re.sub(r"<[^>]*>", " ", source)):
                out.text.append(text)
        elif kind == "table_open":
            rows: Table = []
            for t in tokens:
                if t.type == "tr_open":
                    rows.append([])
                elif t.type == "inline":
                    rows[-1].append(_inline(t))
                elif t.type == "table_close":
                    break
            out.tables.append(rows)
            out.text.extend(" ".join(row) for row in rows)
    return out


class _Node:
    __slots__ = ("tag", "text", "children")

    def __init__(self, tag, text="", children=()):
        self.tag, self.text, self.children = tag, text, children


class _Cost(AptedConfig):
    def rename(self, a, b):
        if a.tag != b.tag:
            return 1.0
        return Levenshtein.normalized_distance(a.text, b.text) if a.tag == "td" else 0.0

    def children(self, node):
        return node.children


def teds(a: Table, b: Table) -> float:
    """Tree-Edit-Distance-based Similarity: 1 se le tabelle coincidono."""
    if a == b:
        return 1.0

    def tree(table):
        return _Node("table", children=[_Node("tr", children=[_Node("td", c) for c in row]) for row in table])

    size = max(1 + len(t) + sum(map(len, t)) for t in (a, b))
    return max(0.0, 1 - APTED(tree(a), tree(b), _Cost()).compute_edit_distance() / size)


def _tables_score(ref: list[Table], got: list[Table]) -> float:
    """Miglior abbinamento che rispetta l'ordine, diviso per il numero medio di tabelle."""
    best = [[0.0] * (len(got) + 1) for _ in range(len(ref) + 1)]
    for i, a in enumerate(ref, 1):
        for j, b in enumerate(got, 1):
            best[i][j] = max(best[i - 1][j], best[i][j - 1], best[i - 1][j - 1] + teds(a, b))
    return 2 * best[-1][-1] / (len(ref) + len(got))


def _sequence_f1(ref: list, got: list) -> float:
    return 2 * LCSseq.similarity(ref, got) / (len(ref) + len(got))


def _headings_f1(ref: list, got: list) -> float:
    return max(_sequence_f1(ref, [(level + shift, text) for level, text in got]) for shift in (-1, 0, 1))


def _words_f1(ref: list[str], got: list[str]) -> float:
    a, b = (Counter(_WORD.findall(" ".join(t).casefold())) for t in (ref, got))
    if not a and not b:
        return 1.0
    common = sum((a & b).values())
    return 2 * common / (sum(a.values()) + sum(b.values()))


def _casefold(s: Structure) -> Structure:
    """Maiuscole e minuscole non contano: il maiuscoletto è uno stile, non contenuto."""
    return Structure(headings=[(level, text.casefold()) for level, text in s.headings],
                     items=[(depth, ordered, text.casefold()) for depth, ordered, text in s.items],
                     tables=[[[cell.casefold() for cell in row] for row in table] for table in s.tables],
                     text=[t.casefold() for t in s.text])


def score(reference: str, markdown: str) -> dict[str, float | None]:
    ref, got = _casefold(parse(reference)), _casefold(parse(markdown))
    return {
        "text": Levenshtein.normalized_similarity("\n".join(ref.text), "\n".join(got.text)),
        "words": _words_f1(ref.text, got.text),
        "headings": _headings_f1(ref.headings, got.headings) if ref.headings or got.headings else None,
        "lists": _sequence_f1(ref.items, got.items) if ref.items or got.items else None,
        "tables": _tables_score(ref.tables, got.tables) if ref.tables or got.tables else None,
    }
