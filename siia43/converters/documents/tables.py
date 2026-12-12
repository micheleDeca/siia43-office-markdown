"""Tabelle con celle unite: un solo modello e una sola resa per tutti i convertitori.

Il Markdown non sa esprimere le celle unite. Due uscite:
- "flat" (predefinita): ogni cella unita ripete il suo testo, e le intestazioni su più righe
  si fondono in un nome composto ("Q1 · Gen");
- "html": le tabelle con celle unite restano in HTML con rowspan e colspan. Quelle semplici
  sono comunque in Markdown.
"""
import re
from dataclasses import dataclass
from typing import Literal

from lxml import html as lxml_html
from markdown_it import MarkdownIt

Mode = Literal["flat", "html"]
HEADER_SEPARATOR = " · "

_inline = MarkdownIt("commonmark", {"html": True})


@dataclass(frozen=True)
class Cell:
    row: int
    col: int
    text: str                 # Markdown in linea; "\n" separa i paragrafi
    rowspan: int = 1
    colspan: int = 1


def _one_line(text: str) -> str:
    text = re.sub(r"\s*\n\s*", "<br>", text.strip())
    return re.sub(r"(?<!\\)\|", r"\\|", text)


def _grid(cells: list[Cell]) -> list[list[Cell | None]]:
    n_rows = max(c.row + c.rowspan for c in cells)
    n_cols = max(c.col + c.colspan for c in cells)
    grid: list[list[Cell | None]] = [[None] * n_cols for _ in range(n_rows)]
    for cell in cells:
        for r in range(cell.row, cell.row + cell.rowspan):
            for c in range(cell.col, cell.col + cell.colspan):
                grid[r][c] = cell
    return grid


def _count_header_rows(grid: list[list[Cell | None]], hint: int) -> int:
    """Quante righe formano l'intestazione.

    Se la prima riga raggruppa più colonne ("Q1" sopra "Gen" e "Feb"), l'intestazione arriva
    fin dove arrivano le celle unite in verticale accanto al gruppo.
    """
    n_rows, n_cols = len(grid), len(grid[0])
    count = max(1, min(hint, n_rows))
    while True:
        cells = {c for row in grid[:count] for c in row if c}
        grouped = any(1 < c.colspan < n_cols for c in cells)
        reach = max((c.row + c.rowspan for c in cells), default=1) if grouped else count
        if reach <= count:
            break
        count = reach
    return count if count < n_rows else 1


def _flat(grid: list[list[Cell | None]], header_rows: int) -> str:
    def header(col: int) -> str:
        parts: list[str] = []
        seen: set[Cell] = set()
        for row in grid[:header_rows]:
            cell = row[col]
            if cell and cell not in seen and cell.text.strip():
                seen.add(cell)
                parts.append(_one_line(cell.text))
        return HEADER_SEPARATOR.join(parts)

    n_cols = len(grid[0])
    lines = ["| " + " | ".join(header(c) for c in range(n_cols)) + " |", "|" + " --- |" * n_cols]
    for row in grid[header_rows:]:
        lines.append("| " + " | ".join(_one_line(c.text) if c else "" for c in row) + " |")
    return "\n".join(lines)


def _html(grid: list[list[Cell | None]], header_rows: int) -> str:
    lines = ["<table>"]
    for r, row in enumerate(grid):
        tag = "th" if r < header_rows else "td"
        out = []
        for c, cell in enumerate(row):
            if cell is None:
                out.append(f"<{tag}></{tag}>")
            elif (cell.row, cell.col) == (r, c):
                spans = "".join(f' {name}="{n}"' for name, n in
                                (("rowspan", cell.rowspan), ("colspan", cell.colspan)) if n > 1)
                text = _inline.renderInline(re.sub(r"\s*\n\s*", "<br>", cell.text.strip()))
                out.append(f"<{tag}{spans}>{text}</{tag}>")
        lines.append("<tr>" + "".join(out) + "</tr>")
    lines.append("</table>")
    return "\n".join(lines)


def render(cells: list[Cell], mode: Mode = "flat", header_hint: int = 1) -> str:
    """Tabella in Markdown (o HTML). header_hint: righe che il convertitore segna come intestazione."""
    if not cells:
        return ""
    grid = _grid(cells)
    if len(grid) == 1 and len(grid[0]) == 1:      # riquadro: non è una tabella
        return re.sub(r"\s*\n\s*", "\n\n", cells[0].text.strip())

    title = ""
    first = grid[0][0]
    if first and first.rowspan == 1 and first.colspan == len(grid[0]) > 1 and len(grid) > 2:
        # una sola cella unita sopra la tabella è un titolo, non un'intestazione
        title = first.text.strip()
        grid = _grid([Cell(c.row - 1, c.col, c.text, c.rowspan, c.colspan) for c in cells if c is not first])
        header_hint -= 1

    header_rows = _count_header_rows(grid, header_hint)
    merged = any(c.rowspan > 1 or c.colspan > 1 for c in cells if c is not first or not title)
    body = _html(grid, header_rows) if mode == "html" and merged else _flat(grid, header_rows)
    title = re.sub(r"\s*\n\s*", " ", title).strip("* ")
    return f"**{title}**\n\n{body}" if title else body


# --- lettura da HTML (Pandoc e mammoth) ---

_BLOCKS = {"p", "div", "ul", "ol", "pre", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6", "tr"}
_MARKS = {"strong": "**", "b": "**", "em": "*", "i": "*", "code": "`", "del": "~~", "s": "~~"}


def _escape(text: str) -> str:
    text = re.sub(r"\s+", " ", text)
    return re.sub(r"([\\*_`\[\]])", r"\\\1", text).replace("&", "&amp;").replace("<", "&lt;")


def _inner(element) -> str:
    parts = [_escape(element.text or "")]
    for child in element:
        if isinstance(child.tag, str):
            parts.append(_to_markdown(child))
        parts.append(_escape(child.tail or ""))
    return "".join(parts)


def _to_markdown(element) -> str:
    tag = element.tag
    if tag == "br":
        return "\n"
    if tag == "img":
        return "<!-- image -->"
    if tag == "code":
        return f"`{element.text_content()}`"
    text = _inner(element)
    if tag in _MARKS:
        core = text.strip()
        if not core:
            return text
        left, right = text[: len(text) - len(text.lstrip())], text[len(text.rstrip()):]
        return f"{left}{_MARKS[tag]}{core}{_MARKS[tag]}{right}"
    if tag == "a" and (href := element.get("href", "")) and not href.startswith("#"):
        return f"[{text.strip()}]({href.replace(' ', '%20')})"
    if tag == "li":
        parent = element.getparent()
        mark = f"{parent.index(element) + 1}." if parent is not None and parent.tag == "ol" else "-"
        return f"\n{mark} {text.strip()}\n"
    if tag in ("td", "th"):                       # tabella dentro una cella
        return f"{text.strip()} "
    if tag in _BLOCKS:
        return f"\n{text.strip()}\n"
    return text


def _span(element, name: str) -> int:
    value = element.get(name, "1")
    return min(max(int(value), 1), 1000) if value.isdigit() else 1


def cells_from_html(table) -> tuple[list[Cell], int]:
    """Celle di un elemento <table> di lxml, e numero di righe dentro <thead> o fatte di soli <th>."""
    rows = table.xpath("./tr | ./thead/tr | ./tbody/tr | ./tfoot/tr")
    cells: list[Cell] = []
    taken: set[tuple[int, int]] = set()
    header = 0
    for r, row in enumerate(rows):
        tds = row.xpath("./td | ./th")
        if header == r and tds and (row.getparent().tag == "thead" or all(td.tag == "th" for td in tds)):
            header += 1
        c = 0
        for td in tds:
            while (r, c) in taken:
                c += 1
            rowspan, colspan = min(_span(td, "rowspan"), len(rows) - r), _span(td, "colspan")
            taken.update((i, j) for i in range(r, r + rowspan) for j in range(c, c + colspan))
            cells.append(Cell(r, c, re.sub(r"\n+", "\n", _inner(td)).strip(), rowspan, colspan))
            c += colspan
    return cells, header


def render_html_table(source: str, mode: Mode = "flat") -> str:
    table = lxml_html.fragment_fromstring(source)
    if table.tag != "table":
        table = table.find(".//table")
    cells, header = cells_from_html(table)
    if header and all(not c.text for c in cells if c.row < header):   # <thead> vuoto: non conta
        cells = [Cell(c.row - header, c.col, c.text, c.rowspan, c.colspan) for c in cells if c.row >= header]
        header = 0
    return render(cells, mode, header)
