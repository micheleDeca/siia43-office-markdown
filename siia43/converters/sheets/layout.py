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
        # una tabella che riprende sotto, nelle stesse colonne; o una o due righe in parte di esse (i totali)
        previous = next((t for t in reversed(tables) if t.r1 < b.r0 and ((t.c0, t.c1) == (b.c0, b.c1) or
                         (t.c0 <= b.c0 and b.c1 <= t.c1 and b.r1 - b.r0 < 2))), None)
        if previous and _continues(grid, previous, b):
            previous.segments.append((b.r0, b.r1))
            previous.r1 = b.r1
        else:
            tables.append(Table(b.r0, b.c0, b.r1, b.c1, segments=[(b.r0, b.r1)]))
    # i testi rimasti dentro una tabella ricucita ("Subtotal" accanto ai suoi valori) ne fanno parte
    texts = [t for t in texts if not any(x.c0 <= t.c0 and t.c1 <= x.c1 and
                                         any(a <= t.r0 and t.r1 <= b for a, b in x.segments) for x in tables)]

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
    """Solo etichette, per lo più diverse tra loro: "XXXX" ripetuto in fila è un dato, non un nome."""
    cells = [grid.raw(r, c) for r in range(r0, r1 + 1) for c in grid.anchors(r, c0, c1)]
    return (bool(cells) and all(is_label(v) and len(fmt(v)) <= _HEADER_MAX_CHARS for v in cells)
            and 2 * len({fmt(v).casefold() for v in cells}) >= len(cells))


def _attach_headers(grid: Grid, tables: list[Table], texts: list[Text]) -> None:
    """Un'intestazione separata dai suoi dati da una riga vuota torna alla sua tabella.

    I blocchi di sole etichette (al massimo _MAX_HEADER_ROWS righe) subito sopra una tabella, entro
    _MAX_GAP righe vuote e dentro le sue colonne, ne diventano l'intestazione se coprono almeno metà
    delle colonne con numeri e se la tabella non ha già un'intestazione sua nella prima riga.
    Un'intestazione più larga dei dati (colonne a destra quasi vuote, tagliate via) allarga la
    tabella, e i pezzi che finiscono dentro il nuovo rettangolo ne fanno parte.
    """
    for table in sorted(tables, key=lambda t: t.r0):
        rows = [r for a, b in table.segments for r in range(a, b + 1) if grid.used(r, table.c0, table.c1)]
        if len(rows) < 2:
            continue
        cols = sorted({c for r in rows for c in grid.used(r, table.c0, table.c1)})
        numeric = _numeric_cols(grid, rows, cols)
        if not numeric:                             # tabella di soli testi: ogni riga sembra un'intestazione,
            _text_header_above(grid, table, cols, texts, tables)    # vale solo una riga di nomi sulle stesse
            continue                                                 # colonne
        if _header_like(grid, rows[0], cols, rows[1:], first=True):
            continue
        found = _header_above(grid, table, table.r0, [], numeric, texts, tables)
        if found is None:                           # l'intestazione è l'ultima riga del blocco dei titoli?
            found = _header_tail(grid, table, numeric, texts, tables)
            if found is not None:
                continue
        if found is None:                           # tra intestazione e dati c'è un'etichetta di sezione?
            section = [t for t in texts if 1 <= table.r0 - t.r1 - 1 <= _MAX_GAP and t.r0 == t.r1
                       and table.c0 <= t.c0 and t.c1 <= table.c1 and len(grid.anchors(t.r0, t.c0, t.c1)) == 1]
            if section:
                found = _header_above(grid, table, section[0].r0, section[:1], numeric, texts, tables)
        if found is None:
            continue
        above, inside, section, (r0, r1, c0, c1) = found
        for b in [*above, *inside, *section]:
            (texts if isinstance(b, Text) else tables).remove(b)
        table.segments[:0] = [(r0, r1), *((t.r0, t.r1) for t in section)]
        table.r0, table.c0, table.c1 = r0, c0, c1


def _text_header_above(grid: Grid, table: Table, cols: list[int], texts: list[Text], tables: list[Table]) -> None:
    """Sopra una tabella di soli testi, entro _MAX_GAP righe vuote, un blocco di sole etichette (fino a
    _MAX_HEADER_ROWS righe) sulle stesse colonne, con l'ultima riga fatta di nomi tutti diversi: è la
    sua intestazione, staccata da una riga vuota."""
    for b in tables:
        if b is table or b.r1 - b.r0 >= _MAX_HEADER_ROWS or not 1 <= table.r0 - b.r1 - 1 <= _MAX_GAP:
            continue
        if grid.used(b.r1, b.c0, b.c1) == cols and (b.c0, b.c1) == (table.c0, table.c1) and \
                len(cols) >= 2 and _labels_only(grid, b.r0, b.r1, b.c0, b.c1) and \
                len({fmt(grid.value(b.r1, c)).casefold() for c in cols}) == len(cols):
            tables.remove(b)
            table.segments.insert(0, (b.r0, b.r1))
            table.r0 = b.r0
            return


def _header_tail(grid: Grid, table: Table, numeric: set[int], texts: list[Text], tables: list[Table]):
    """Il blocco subito sopra finisce con una riga di sole etichette sopra le colonne con i numeri,
    mentre le sue righe prima sono titoli e note: quella riga è l'intestazione della tabella sotto."""
    for b in [*texts, *tables]:
        r = b.r1
        if b is table or not 1 <= table.r0 - r - 1 <= _MAX_GAP or b.r0 == r \
                or not (table.c0 <= b.c0 and b.c1 <= table.c1):
            continue
        cells = grid.anchors(r, b.c0, b.c1)
        if len(cells) < 2 or not _labels_only(grid, r, r, b.c0, b.c1) or 2 * len(numeric & set(cells)) < len(numeric):
            continue
        rest = [x for x in range(b.r0, r) if grid.used(x, b.c0, b.c1)]
        if not rest:
            continue
        if isinstance(b, Text):
            b.r1, b.lines = rest[-1], _lines(grid, b.r0, rest[-1], b.c0, b.c1)
        else:
            b.segments = [(x, min(y, rest[-1])) for x, y in b.segments if x <= rest[-1]]
            b.r1 = rest[-1]
        table.segments.insert(0, (r, r))
        table.r0 = r
        return True
    return None


def _header_above(grid: Grid, table: Table, top: int, section: list[Text], numeric: set[int],
                  texts: list[Text], tables: list[Table]):
    """Il blocco d'intestazione sopra la riga top, se c'è: (blocchi, pezzi assorbiti, sezione, rettangolo)."""
    above = [b for b in [*texts, *tables]
             if b is not table and b not in section and 1 <= top - b.r1 - 1 <= _MAX_GAP
             and b.r1 - b.r0 < _MAX_HEADER_ROWS
             and b.c0 <= table.c1 and table.c0 <= b.c1 and _labels_only(grid, b.r0, b.r1, b.c0, b.c1)]
    wide = [b for b in above if b.c0 <= table.c0 and table.c1 <= b.c1 and (b.c0, b.c1) != (table.c0, table.c1)]
    above = wide[:1] if wide else [b for b in above if table.c0 <= b.c0 and b.c1 <= table.c1]
    if not above:
        return None
    r0, r1 = min(b.r0 for b in above), max(b.r1 for b in above)
    c0, c1 = min(table.c0, *(b.c0 for b in above)), max(table.c1, *(b.c1 for b in above))
    covered = {c for r in range(r0, r1 + 1) for c in grid.used(r, c0, c1)}
    if 2 * len(numeric & covered) < len(numeric):
        return None
    box = Block(r0, c0, table.r1, c1)
    inside = [b for b in [*texts, *tables] if b is not table and b not in above and b not in section
              and _overlaps(box, Block(b.r0, b.c0, b.r1, b.c1))]
    if any(not _inside(Block(b.r0, b.c0, b.r1, b.c1), box) for b in inside):
        return None                                 # allargando si taglierebbe un altro blocco
    return above, inside, section, (r0, r1, c0, c1)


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
        col_runs = _spacers(_runs(sorted(used)))
        if depth >= _MAX_DEPTH:
            out.append(Block(a, col_runs[0][0], b, col_runs[-1][1]))
        elif len(row_runs) == 1 and len(col_runs) == 1 and (a, b, *col_runs[0]) == (r0, r1, c0, c1):
            out.append(Block(r0, c0, r1, c1))
        else:
            for x, y in col_runs:
                _cut(grid, a, b, x, y, out, depth + 1)


def _spacers(runs: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Colonne vuote di larghezza uno messe a intervalli regolari (una colonna di dati e una vuota,
    per tutta la tabella) sono spaziatori, non separano tabelle: almeno 3, e almeno metà dei salti."""
    gaps = [b[0] - a[1] - 1 for a, b in zip(runs, runs[1:])]
    if sum(g == 1 for g in gaps) < 3 or 2 * sum(g == 1 for g in gaps) < len(gaps):
        return runs
    merged = [runs[0]]
    for run, gap in zip(runs[1:], gaps):
        if gap == 1:
            merged[-1] = (merged[-1][0], run[1])
        else:
            merged.append(run)
    return merged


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
            if (common < 2 or common < _ALIGNED * max(a.r1 - a.r0 + 1, b.r1 - b.r0 + 1)) and \
                    not _same_header(grid, a, b) and not (common >= 2 and _aligned_rows(grid, a, b)):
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


def _aligned_rows(grid: Grid, a: Block, b: Block) -> bool:
    """Le righe con più celle di ognuno dei due blocchi stanno quasi tutte nelle righe dell'altro: i
    titoli e le note di una cella sola sopra o sotto non contano."""
    for x, y in ((a, b), (b, a)):
        rows = [r for r in range(x.r0, x.r1 + 1) if len(grid.anchors(r, x.c0, x.c1)) >= 2]
        if len(rows) < 2 or sum(y.r0 <= r <= y.r1 for r in rows) < _ALIGNED * len(rows):
            return False
    return True


def _same_header(grid: Grid, a: Block, b: Block) -> bool:
    """b è il resto dell'intestazione di a: a comincia con celle unite in verticale su più righe e b
    occupa esattamente quelle righe (i gruppi di colonne a destra di una tabella con dati radi)."""
    if b.r0 != a.r0 or b.r1 >= a.r1:
        return False
    reach = max((grid.span[(a.r0, c)][0] for c in grid.anchors(a.r0, a.c0, a.c1) if (a.r0, c) in grid.span),
                default=a.r0)
    return reach > a.r0 and b.r1 == reach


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
    """Il blocco b riprende la tabella dopo poche righe vuote, con dati dello stesso tipo?

    Se comincia con un'etichetta sola ("NHS board areas") è una sezione della stessa tabella quando
    sotto non c'è un'intestazione nuova ma righe come quelle di prima; altrimenti è il titolo di
    un'altra tabella.
    """
    if not 1 <= b.r0 - table.r1 - 1 <= _MAX_GAP:
        return False
    rows = [r for r in range(b.r0, min(b.r1, b.r0 + _MAX_TITLE_ROWS + 1) + 1) if grid.used(r, b.c0, b.c1)]
    first_row = b.r0
    cells = grid.anchors(b.r0, b.c0, b.c1)
    if len(cells) == 1 and is_label(grid.raw(b.r0, cells[0])):
        if len(rows) < 2 or len(grid.anchors(rows[1], b.c0, b.c1)) < 2:
            return False                                # titolo e sottotitolo, o testo: un'altra cosa
        cols = sorted({c for r in range(b.r0, b.r1 + 1) for c in grid.used(r, b.c0, b.c1)})
        if _header_like(grid, rows[1], cols, list(range(rows[1] + 1, b.r1 + 1)), first=True):
            return False                                # sotto c'è un'intestazione nuova: è un'altra tabella
        first_row = rows[1]
    elif _title_row(grid, rows, b.c0, b.c1):
        return False
    elif len(rows) > 1:
        cols = sorted({c for r in range(b.r0, b.r1 + 1) for c in grid.used(r, b.c0, b.c1)})
        if _header_like(grid, b.r0, cols, list(range(b.r0 + 1, b.r1 + 1)), first=True):
            return False                                # comincia con un'intestazione sua: è un'altra tabella
    first = _signature(grid, first_row, b.c0, b.c1)
    tail = [r for a, z in reversed(table.segments) for r in range(z, a - 1, -1)][:3]
    for r in tail:                                      # come una delle ultime righe (l'ultima può essere un totale)
        last = _signature(grid, r, b.c0, b.c1)
        compared = [(x, y) for x, y in zip(last, first) if x or y]
        if compared and sum(x == y for x, y in compared) / len(compared) >= _SIMILAR:
            return True
    return False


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


def _label_band(grid: Grid, rows: list[int], cols: list[int]) -> int | None:
    """Le prime righe (da 2 a _MAX_HEADER_ROWS) sono tutte etichette e solo i nomi composti sono
    diversi tra loro ("Gross" ripetuto sopra "Oct · YTD", "Avg · Spend"...): sono l'intestazione, se
    sotto cominciano i numeri e i nomi coprono almeno metà delle colonne con numeri."""
    band = 0
    for r in rows[:_MAX_HEADER_ROWS]:
        values = [grid.value(r, c) for c in cols if not is_empty(grid.value(r, c))]
        if not values or not all(is_label(v) and len(fmt(v)) <= _HEADER_MAX_CHARS for v in values):
            break
        band += 1
    if band < 2 or band >= len(rows):
        return None
    body = rows[band:]
    numeric = _numeric_cols(grid, body, cols)
    if not numeric or any(is_year(grid.value(body[0], c)) for c in numeric if not is_empty(grid.value(body[0], c))):
        return None
    names = [tuple(fmt(grid.value(r, c)) for r in rows[:band]) for c in cols]
    named = [n for c, n in zip(cols, names) if any(n)]
    if 2 * len({n for c, n in zip(cols, names) if c in numeric and any(n)}) < len(numeric):
        return None
    return band if 2 * len(set(named)) >= len(named) + 1 else None


def _group_row(grid: Grid, r: int, cols: list[int]) -> bool:
    """Riga di gruppi sopra l'intestazione: almeno due testi brevi e diversi, nient'altro."""
    values = [grid.raw(r, c) for c in grid.anchors(r, cols[0], cols[-1])]
    return (len(values) >= 2 and all(isinstance(v, str) and v.strip() and len(v) <= _HEADER_MAX_CHARS
                                     for v in values)
            and len({v.strip().casefold() for v in values}) == len(values))


def _date_group(grid: Grid, rows: list[int], cols: list[int]) -> bool:
    """Un testo solo sopra una fila di date o di anni, che comincia sotto di lui: è il nome del gruppo
    ("Dates" sopra 02/10, 03/10, ...). A sinistra della fila ci possono essere i nomi delle altre
    colonne; sotto le date non ci sono altre date."""
    if len(rows) < 3:
        return False
    cells = grid.anchors(rows[0], cols[0], cols[-1])
    if len(cells) != 1 or not isinstance(grid.raw(rows[0], cells[0]), str) or not grid.raw(rows[0], cells[0]).strip():
        return False
    g = cells[0]
    filled = {c: grid.value(rows[1], c) for c in cols if not is_empty(grid.value(rows[1], c))}
    right = [v for c, v in filled.items() if c >= g]
    if len(right) < 2 or g not in filled or any(isinstance(v, str) or not is_label(v) for v in right):
        return False
    if len({fmt(v) for v in right}) < len(right) or not all(isinstance(v, str) for c, v in filled.items() if c < g):
        return False
    return not any(is_label(grid.value(rows[2], c)) and not isinstance(grid.value(rows[2], c), str)
                   for c in filled if c >= g)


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
    while len(rows) > 2 and len(table.titles) < _MAX_TITLE_ROWS and not _date_group(grid, rows, cols):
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
    elif _date_group(grid, rows, cols):
        start = 2                                   # "Dates" sopra una fila di date
    elif len(rows) > 2 and _group_row(grid, rows[0], cols) and \
            _header_like(grid, rows[1], cols, rows[2:], first=True, group=rows[0]):
        start = 2                                   # gruppi sopra i nomi di colonna, senza celle unite
    else:
        start = _label_band(grid, rows, cols)       # più righe di sole etichette, distinte solo insieme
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
        for row in labels:                          # "Data:" seguito dal suo valore è un campo, non due nomi:
            pairs = [j for j in range(len(cols) - 1) if row[j].endswith(":") and row[j + 1]]   # va sopra la
            rest = sum(1 for j, text in enumerate(row) if text and j not in pairs and j - 1 not in pairs)  # tabella
            if pairs and rest >= 2:
                for j in pairs:
                    table.titles.append(f"{row[j]} {row[j + 1]}")
                    row[j] = row[j + 1] = ""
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
