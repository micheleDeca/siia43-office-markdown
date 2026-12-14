"""Struttura di un foglio: dove stanno le tabelle e, in ogni tabella, titoli, intestazione e dati.

1. Blocchi. Le celle piene separate da righe o colonne vuote formano blocchi distinti. Si taglia
   il foglio lungo le righe vuote, poi ogni striscia lungo le colonne vuote, e così via finché
   non resta niente da tagliare (taglio XY). Una cella unita conta come piena in tutta la sua area.
2. Testi e tabelle. Un blocco dove ogni riga ha una sola cella (una colonna di poche righe di
   testo, etichette unite una sotto l'altra) è testo. Gli altri blocchi sono tabelle.
3. Ricuciture. Due blocchi affiancati sulle stesse righe (le etichette in A, i valori in E) sono
   una tabella sola. Una tabella interrotta da una o due righe vuote, che riprende con le stesse
   colonne e lo stesso tipo di dati, resta una tabella sola. Un testo subito sopra una tabella ne
   diventa il titolo.
4. Dentro la tabella. Le prime righe con una sola cella sono titoli. Poi viene l'intestazione: la
   prima riga se è fatta di etichette (testi, anni o date) sopra le colonne con i numeri, più le
   righe sotto che le sue celle unite si portano dietro o che sono ancora etichette sopra i
   numeri. Le intestazioni su più righe diventano nomi composti ("Q1 · Gen", "2001-09 · YTD").

Tutte le coordinate qui sono relative alla prima cella usata del foglio (Grid.top, Grid.left).
"""
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from typing import Any

from siia43.converters.sheets.reader import Sheet
from siia43.converters.sheets.values import column_letter, fmt, is_empty, is_label, is_year, kind_of

SEPARATOR = " · "              # come in converters/documents/tables.py
_MAX_DEPTH = 64                # tagli XY annidati: oltre, il blocco resta intero
_MAX_COVER = 1_000_000         # celle coperte da celle unite che seguiamo una per una
_MAX_GAP = 2                   # righe vuote che possono interrompere una tabella senza spezzarla
_MAX_TITLE_ROWS = 3
_MAX_HEADER_ROWS = 4
_TEXT_LINES = 3                # una colonna di al massimo tante righe di testo è testo, non tabella
_HEADER_MAX_CHARS = 200        # un'etichetta più lunga è un paragrafo, non un'intestazione
_SIMILAR = 0.7                 # quota di colonne con lo stesso tipo per ricucire due pezzi
_SIDE_GAP = 3                  # colonne vuote tra etichette e valori allineati sulle stesse righe
_ALIGNED = 0.8                 # quota di righe in comune per unire due blocchi affiancati
_MAX_JOIN = 2000               # oltre tanti blocchi non si prova a unirli
_LOOKAHEAD = 10                # righe sotto l'intestazione guardate per capire quali colonne hanno numeri


class Grid:
    """Il foglio come griglia, con le celle unite risolte."""

    def __init__(self, sheet: Sheet):
        self.top, self.left = sheet.top, sheet.left
        self.rows = sheet.rows
        self.height = len(self.rows)
        self.width = max(map(len, self.rows), default=0)
        self.span: dict[tuple[int, int], tuple[int, int]] = {}      # cella unita -> ultima cella
        self.owner: dict[tuple[int, int], tuple[int, int]] = {}     # cella coperta -> cella unita
        cols = [[c for c, v in enumerate(row) if not is_empty(v)] for row in self.rows]
        budget = _MAX_COVER
        for r0, c0, r1, c1 in sheet.merges:
            r0, c0, r1, c1 = r0 - self.top, c0 - self.left, r1 - self.top, c1 - self.left
            r1, c1 = min(r1, self.height - 1), min(c1, self.width - 1)
            if r0 < 0 or c0 < 0 or r1 < r0 or c1 < c0 or (r0, c0) == (r1, c1):
                continue                    # fuori dai dati o di una sola cella: non cambia niente
            self.span[(r0, c0)] = (r1, c1)
            if is_empty(self.raw(r0, c0)) or (r1 - r0 + 1) * (c1 - c0 + 1) > budget:
                continue
            budget -= (r1 - r0 + 1) * (c1 - c0 + 1)
            for r in range(r0, r1 + 1):
                for c in range(c0, c1 + 1):
                    if (r, c) != (r0, c0):
                        self.owner[(r, c)] = (r0, c0)
                        cols[r].append(c)
        self.cols = [sorted(set(c)) if self.owner else c for c in cols]

    def raw(self, r: int, c: int) -> Any:
        row = self.rows[r]
        return row[c] if c < len(row) else ""

    def value(self, r: int, c: int) -> Any:
        """Valore visibile: una cella coperta da una cella unita mostra il valore di quella."""
        v = self.raw(r, c)
        if is_empty(v) and (r, c) in self.owner:
            return self.raw(*self.owner[(r, c)])
        return v

    def anchor(self, r: int, c: int) -> tuple[int, int]:
        return self.owner.get((r, c), (r, c))

    def used(self, r: int, c0: int, c1: int) -> list[int]:
        """Colonne piene della riga r tra c0 e c1."""
        cols = self.cols[r]
        return cols[bisect_left(cols, c0):bisect_right(cols, c1)]

    def has(self, r: int, c0: int, c1: int) -> bool:
        cols = self.cols[r]
        i = bisect_left(cols, c0)
        return i < len(cols) and cols[i] <= c1

    def anchors(self, r: int, c0: int, c1: int) -> list[int]:
        """Colonne della riga r con un valore proprio (le celle coperte non contano)."""
        return [c for c in self.used(r, c0, c1) if (r, c) not in self.owner]


@dataclass
class Block:
    r0: int
    c0: int
    r1: int
    c1: int


@dataclass
class Text:
    r0: int
    c0: int
    r1: int
    c1: int
    lines: list[str]


@dataclass
class Table:
    r0: int                         # rettangolo intero, titoli compresi
    c0: int
    r1: int
    c1: int
    titles: list[str] = field(default_factory=list)
    header: list[int] = field(default_factory=list)       # righe d'intestazione
    body: list[int] = field(default_factory=list)         # righe di dati, in ordine
    cols: list[int] = field(default_factory=list)         # colonne con dati (senza quelle vuote in mezzo)
    columns: list[str] = field(default_factory=list)      # un nome per colonna di cols
    named: bool = False             # False: i nomi delle colonne sono solo le lettere
    section_rows: set[int] = field(default_factory=set)   # righe di dati fatte da una sola cella unita
    segments: list[tuple[int, int]] = field(default_factory=list)


def analyse(sheet: Sheet) -> tuple[Grid, list[Text | Table]]:
    """Testi e tabelle del foglio, nell'ordine di lettura: dall'alto in basso, poi da sinistra."""
    grid = Grid(sheet)
    texts: list[Text] = []
    tables: list[Table] = []
    for b in join_side_by_side(grid, find_blocks(grid)):
        if _is_text(grid, b):
            texts.append(Text(b.r0, b.c0, b.r1, b.c1, _lines(grid, b.r0, b.r1, b.c0, b.c1)))
            continue
        previous = next((t for t in reversed(tables) if (t.c0, t.c1) == (b.c0, b.c1)), None)
        if previous and _continues(grid, previous, b):
            previous.segments.append((b.r0, b.r1))
            previous.r1 = b.r1
        else:
            tables.append(Table(b.r0, b.c0, b.r1, b.c1, segments=[(b.r0, b.r1)]))

    _attach_headers(grid, tables, texts)
    for text in sorted(texts, key=lambda t: -t.r0):       # dal basso: titolo e sottotitolo si sommano
        below = [t for t in tables if 1 <= t.r0 - text.r1 - 1 <= _MAX_GAP and t.c0 <= text.c0 <= t.c1]
        if below:
            table = min(below, key=lambda t: t.r0)
            table.titles = text.lines + table.titles
            table.r0 = text.r0
            text.lines = []
    items: list[Text | Table] = [t for t in texts if t.lines]
    for table in tables:
        items.append(_structure(grid, table))
    return grid, sorted(items, key=lambda i: (i.r0, i.c0))


def _labels_only(grid: Grid, r0: int, r1: int, c0: int, c1: int) -> bool:
    cells = [grid.raw(r, c) for r in range(r0, r1 + 1) for c in grid.anchors(r, c0, c1)]
    return bool(cells) and all(_text_label(v) and len(fmt(v)) <= _HEADER_MAX_CHARS for v in cells)


def _attach_headers(grid: Grid, tables: list[Table], texts: list[Text]) -> None:
    """Un'intestazione separata dai suoi dati da una riga vuota torna alla sua tabella.

    I blocchi di sole etichette (al massimo _MAX_HEADER_ROWS righe) subito sopra una tabella, entro
    _MAX_GAP righe vuote e dentro le sue colonne, ne diventano l'intestazione se coprono almeno metà
    delle colonne con numeri e se la tabella non ha già un'intestazione sua nella prima riga.
    """
    for table in sorted(tables, key=lambda t: t.r0):
        rows = [r for a, b in table.segments for r in range(a, b + 1) if grid.used(r, table.c0, table.c1)]
        if len(rows) < 2:
            continue
        cols = sorted({c for r in rows for c in grid.used(r, table.c0, table.c1)})
        numeric = _numeric_cols(grid, rows, cols)
        if not numeric or _header_like(grid, rows[0], cols, rows[1:], first=True):
            continue
        above = [b for b in [*texts, *tables]
                 if b is not table and 1 <= table.r0 - b.r1 - 1 <= _MAX_GAP and b.r1 - b.r0 < _MAX_HEADER_ROWS
                 and table.c0 <= b.c0 and b.c1 <= table.c1 and _labels_only(grid, b.r0, b.r1, b.c0, b.c1)]
        if not above:
            continue
        r0, r1 = min(b.r0 for b in above), max(b.r1 for b in above)
        covered = {c for r in range(r0, r1 + 1) for c in grid.used(r, table.c0, table.c1)}
        if 2 * len(numeric & covered) < len(numeric):
            continue
        for b in above:
            (texts if isinstance(b, Text) else tables).remove(b)
        table.segments.insert(0, (r0, r1))
        table.r0 = r0


# --- 1. blocchi ---

def find_blocks(grid: Grid) -> list[Block]:
    blocks: list[Block] = []
    if grid.height and grid.width:
        _cut(grid, 0, grid.height - 1, 0, grid.width - 1, blocks, 0)
    return blocks


def _runs(values: list[int]) -> list[tuple[int, int]]:
    """[1, 2, 3, 7, 8] -> [(1, 3), (7, 8)]"""
    runs: list[tuple[int, int]] = []
    for v in values:
        if runs and v == runs[-1][1] + 1:
            runs[-1] = (runs[-1][0], v)
        else:
            runs.append((v, v))
    return runs


def _cut(grid: Grid, r0: int, r1: int, c0: int, c1: int, out: list[Block], depth: int) -> None:
    row_runs = _runs([r for r in range(r0, r1 + 1) if grid.has(r, c0, c1)])
    for a, b in row_runs:
        used: set[int] = set()
        for r in range(a, b + 1):
            used.update(grid.used(r, c0, c1))
        col_runs = _runs(sorted(used))
        if depth >= _MAX_DEPTH:
            out.append(Block(a, col_runs[0][0], b, col_runs[-1][1]))
        elif len(row_runs) == 1 and len(col_runs) == 1 and (a, b, *col_runs[0]) == (r0, r1, c0, c1):
            out.append(Block(r0, c0, r1, c1))
        else:
            for x, y in col_runs:
                _cut(grid, a, b, x, y, out, depth + 1)


def join_side_by_side(grid: Grid, blocks: list[Block]) -> list[Block]:
    """Unisce i blocchi vicini che occupano le stesse righe: etichette in A e valori in E sono una tabella.

    Un solo passaggio da sinistra a destra; un blocco unito può unirsi ancora con quello dopo.
    Sui fogli con troppi blocchi (moduli, griglie sparse) non si prova: il costo cresce col quadrato.
    """
    if len(blocks) > _MAX_JOIN:
        return sorted(blocks, key=lambda b: (b.r0, b.c0))
    blocks = sorted(blocks, key=lambda b: (b.c0, b.r0))
    alive = [True] * len(blocks)
    for i in range(len(blocks)):
        if not alive[i]:
            continue
        a = blocks[i]
        for j in range(i + 1, len(blocks)):
            b = blocks[j]
            if b.c0 - a.c1 - 1 > _SIDE_GAP:
                break                                   # ordinati per colonna: i prossimi sono più lontani
            if not alive[j] or b.c0 <= a.c1:
                continue
            common = min(a.r1, b.r1) - max(a.r0, b.r0) + 1
            if common < 2 or common < _ALIGNED * max(a.r1 - a.r0 + 1, b.r1 - b.r0 + 1):
                continue
            joined = Block(min(a.r0, b.r0), a.c0, max(a.r1, b.r1), b.c1)
            touched = [k for k, o in enumerate(blocks) if alive[k] and k not in (i, j)
                       and o.c0 <= joined.c1 and o.c1 >= joined.c0 and _overlaps(joined, o)]
            if any(not _inside(blocks[k], joined) for k in touched):
                continue                                # unendo si taglierebbe un altro blocco
            for k in touched:                           # i pezzi tutti dentro (intestazioni tagliate da una
                alive[k] = False                        # riga vuota in quelle colonne) entrano nell'unione
            alive[j] = False
            a = blocks[i] = joined
    return sorted((b for b, keep in zip(blocks, alive) if keep), key=lambda b: (b.r0, b.c0))


def _inside(a: Block, b: Block) -> bool:
    return b.r0 <= a.r0 and a.r1 <= b.r1 and b.c0 <= a.c0 and a.c1 <= b.c1


def _overlaps(a: Block, b: Block) -> bool:
    return a.r0 <= b.r1 and b.r0 <= a.r1 and a.c0 <= b.c1 and b.c0 <= a.c1


# --- 2 e 3. testi, tabelle, ricuciture ---

def _is_text(grid: Grid, b: Block) -> bool:
    per_row = [grid.anchors(r, b.c0, b.c1) for r in range(b.r0, b.r1 + 1)]
    cells = [(r, c) for r, cols in zip(range(b.r0, b.r1 + 1), per_row) for c in cols]
    if len(cells) <= 1:
        return True
    if any(len(cols) > 1 for cols in per_row):
        return False
    if b.c0 != b.c1:
        return True                 # una cella per riga, unite o sfalsate: righe di testo
    return len(cells) <= _TEXT_LINES and all(isinstance(grid.raw(r, c), str) for r, c in cells)


def _lines(grid: Grid, r0: int, r1: int, c0: int, c1: int) -> list[str]:
    lines = []
    for r in range(r0, r1 + 1):
        words = [fmt(grid.raw(r, c)) for c in grid.anchors(r, c0, c1)]
        if any(words):
            lines.append(" ".join(w for w in words if w))
    return lines


def _signature(grid: Grid, r: int, c0: int, c1: int) -> list[str]:
    return [kind_of(grid.value(r, c)) for c in range(c0, c1 + 1)]


def _continues(grid: Grid, table: Table, b: Block) -> bool:
    """Il blocco b riprende la tabella dopo poche righe vuote, con dati dello stesso tipo?"""
    if not 1 <= b.r0 - table.r1 - 1 <= _MAX_GAP or _title_row(grid, [r for r in range(b.r0, min(b.r1, b.r0 + _MAX_TITLE_ROWS + 1) + 1) if grid.used(r, b.c0, b.c1)], b.c0, b.c1):
        return False
    last = _signature(grid, table.r1, b.c0, b.c1)
    first = _signature(grid, b.r0, b.c0, b.c1)
    compared = [(x, y) for x, y in zip(last, first) if x or y]
    return bool(compared) and sum(x == y for x, y in compared) / len(compared) >= _SIMILAR


# --- 4. dentro la tabella ---

def _single_label(grid: Grid, r: int, c0: int, c1: int) -> bool:
    """Una sola etichetta, in prima colonna o larga quasi quanto la tabella."""
    cells = grid.anchors(r, c0, c1)
    if len(cells) != 1 or not is_label(grid.raw(r, cells[0])):
        return False
    c = cells[0]
    width = grid.span.get((r, c), (r, c))[1] - c + 1
    return c == c0 or width >= 0.75 * (c1 - c0 + 1)


def _title_row(grid: Grid, rows: list[int], c0: int, c1: int) -> bool:
    """La prima riga è un titolo: un'etichetta sola, seguita (anche dopo altre righe di titolo o
    note, fino a _MAX_TITLE_ROWS) da una riga piena."""
    if c0 == c1 or len(rows) < 2:
        return False
    for k, r in enumerate(rows[:_MAX_TITLE_ROWS + 1]):
        if _single_label(grid, r, c0, c1):
            continue
        return k > 0 and len(grid.used(r, c0, c1)) >= 2
    return False


def _numeric_cols(grid: Grid, rows: list[int], cols: list[int]) -> set[int]:
    return {c for r in rows[:_LOOKAHEAD] for c in cols if kind_of(grid.value(r, c)) in ("n", "b")}


def _header_like(grid: Grid, r: int, cols: list[int], below: list[int], first: bool,
                 group: int | None = None) -> bool:
    """La riga è fatta di etichette sopra i dati?

    Etichette: testi, anni o date, per lo più diversi tra loro. Devono stare sopra almeno metà delle
    colonne con numeri nelle righe sotto (o metà di tutte, se di numeri non ce ne sono): le
    colonne delle descrizioni spesso non hanno intestazione. La prima riga deve avere almeno un
    testo o due anni o date; le righe dopo devono essere solo testi (o anni) e stare sopra una
    riga che non è fatta di soli testi.
    """
    if not below:
        return False
    filled = {c: grid.value(r, c) for c in cols if not is_empty(grid.value(r, c))}
    label = is_label if first else _text_label      # date come etichette solo nella prima riga
    if not filled or not all(label(v) for v in filled.values()):
        return False
    years = [c for c, v in filled.items() if is_year(v)]
    if not first and years and (len(years) < 2 or len(years) < len(filled)):
        return False                                # anni sotto un'intestazione: solo una riga di soli anni
    for c in years:
        below_values = [grid.value(x, c) for x in below[:_LOOKAHEAD]]
        if 2 * sum(map(is_year, below_values)) >= len(below_values):
            return False                            # sotto ci sono altri anni: è una colonna di dati
    own = [grid.raw(r, c) for c in grid.anchors(r, cols[0], cols[-1])]
    if any(isinstance(v, str) and len(v) > _HEADER_MAX_CHARS for v in own):
        return False
    anchors = grid.anchors(r, cols[0], cols[-1])
    labels = [fmt(v).casefold() for v in own]
    if group is not None:                       # sotto una riga di gruppi le etichette si ripetono per gruppo
        current, keyed = "", []
        for c, label in zip(anchors, labels):
            above = grid.value(group, c)
            current = fmt(above).casefold() if not is_empty(above) else current
            keyed.append((current, label))
        labels = keyed
    if 2 * len(set(labels)) < len(labels):      # tante ripetizioni: sono dati ("sì", "no", "sì"...)
        return False
    if not first:                                   # riga di sotto-intestazione: copre solo i suoi gruppi,
        numeric = _numeric_cols(grid, below, cols)  # ma sta sopra colonne di numeri, non sopra altri testi
        if len(filled) < 2 or 2 * len(numeric & filled.keys()) < len(filled):
            return False
        following = [grid.value(below[0], c) for c in cols]
        return not all(isinstance(v, str) or is_empty(v) for v in following)
    numeric = _numeric_cols(grid, below, cols)
    target = numeric or set(cols)
    if 2 * len(target & filled.keys()) < len(target):
        return False
    if first:
        return any(isinstance(v, str) for v in own) or len(own) >= 2
    following = [grid.value(below[0], c) for c in cols]
    return not all(isinstance(v, str) or is_empty(v) for v in following)


def _group_row(grid: Grid, r: int, cols: list[int]) -> bool:
    """Riga di gruppi sopra l'intestazione: almeno due testi brevi e diversi, nient'altro."""
    values = [grid.raw(r, c) for c in grid.anchors(r, cols[0], cols[-1])]
    return (len(values) >= 2 and all(isinstance(v, str) and v.strip() and len(v) <= _HEADER_MAX_CHARS
                                     for v in values)
            and len({v.strip().casefold() for v in values}) == len(values))


def _header_labels(grid: Grid, header: list[int], cols: list[int]) -> list[list[str]]:
    """Testi dell'intestazione, riga per riga. In una riga che non è l'ultima, un'etichetta senza cella
    unita vale anche per le celle vuote alla sua destra, se sono nello stesso gruppo delle righe sopra
    e la loro colonna ha un nome più in basso: è un gruppo scritto una volta sola ("Live births"
    sopra "Number" e "Rate")."""
    labels = [[fmt(grid.value(r, c)) for c in cols] for r in header]
    for k in range(len(labels) - 1):
        row = labels[k]
        for j in range(1, len(cols)):
            if row[j] or not row[j - 1]:
                continue
            if all(g[j] == g[j - 1] for g in labels[:k]) and any(g[j] for g in labels[k + 1:]):
                row[j] = row[j - 1]
    return labels


def _text_label(value) -> bool:
    return (isinstance(value, str) and bool(value.strip())) or is_year(value)


def _structure(grid: Grid, table: Table) -> Table | Text:
    rows = [r for a, b in table.segments for r in range(a, b + 1)]
    c0, c1 = table.c0, table.c1
    for _ in range(_MAX_TITLE_ROWS):
        if not _title_row(grid, rows, c0, c1):
            break
        r = rows.pop(0)
        table.titles.append(fmt(grid.raw(r, grid.anchors(r, c0, c1)[0])))
    cols = sorted({c for r in rows for c in grid.used(r, c0, c1)})
    while len(rows) > 2 and len(table.titles) < _MAX_TITLE_ROWS:
        # una nota sola, in qualunque colonna, sopra una riga che è un'intestazione: è un titolo
        cells = grid.anchors(rows[0], c0, c1)
        if len(cells) != 1 or not is_label(grid.raw(rows[0], cells[0])) or \
                not _header_like(grid, rows[1], cols, rows[2:], first=True):
            break
        r = rows.pop(0)
        table.titles.append(fmt(grid.raw(r, cells[0])))
    if all(len(grid.anchors(r, c0, c1)) <= 1 for r in rows):
        # tolti i titoli resta una cella per riga: è testo, non una tabella
        lines = table.titles + [line for r in rows for line in _lines(grid, r, r, c0, c1)]
        return Text(table.r0, c0, table.r1, c1, lines)

    cols = sorted({c for r in rows for c in grid.used(r, c0, c1)})
    table.cols = cols
    header: list[int] = []
    start = None
    if _header_like(grid, rows[0], cols, rows[1:], first=True):
        start = 1
    elif len(rows) > 2 and _group_row(grid, rows[0], cols) and \
            _header_like(grid, rows[1], cols, rows[2:], first=True, group=rows[0]):
        start = 2                                   # gruppi sopra i nomi di colonna, senza celle unite
    if start:
        header = rows[:start]
        i = start
        limit = min(_MAX_HEADER_ROWS, max(1, len(rows) // 2))
        while i < len(rows) - 1 and len(header) < limit:
            anchors = [(r, c) for r in header for c in grid.anchors(r, c0, c1)]
            reach = max((grid.span[a][0] for a in anchors if a in grid.span), default=header[-1])
            if header[-1] < rows[i] <= reach or _header_like(grid, rows[i], cols, rows[i + 1:], first=False,
                                                                     group=header[-1]):
                header.append(rows[i])
                i += 1
            else:
                break
    table.header = header
    table.body = rows[len(header):]

    if header:
        labels = _header_labels(grid, header, cols)
        names = []
        for j, c in enumerate(cols):
            parts: list[str] = []
            for row in labels:
                text = row[j]
                if text and (not parts or parts[-1] != text):
                    parts.append(text)
            names.append(SEPARATOR.join(parts) or column_letter(c + grid.left))
        table.columns = _unique(names)
        table.named = True
    else:
        table.columns = [column_letter(c + grid.left) for c in cols]

    for r in table.body:          # riga di gruppo: una sola cella unita larga quanto la tabella
        cells = grid.anchors(r, c0, c1)
        if len(cells) == 1 and cells[0] == cols[0] and grid.span.get((r, cells[0]), (r, 0))[1] >= cols[-1] > cols[0]:
            table.section_rows.add(r)
    return table


def _unique(names: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for name in names:
        seen[name] = seen.get(name, 0) + 1
        out.append(name if seen[name] == 1 else f"{name} ({seen[name]})")
    return out
