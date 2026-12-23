"""Dal foglio analizzato al Markdown.

Ogni foglio diventa una sezione "## nome". Ogni tabella ha una riga con il titolo (se c'è) e
l'intervallo di celle, così chi legge sa da dove vengono i dati. Le tabelle lunghe sono divise in
parti di chunk_rows righe e ogni parte ripete l'intestazione: un pezzo di tabella preso da solo,
per esempio da un sistema di ricerca che spezza il testo, resta comprensibile.
"""
import html
import re
from typing import Literal

from siia43.converters.documents import images
from siia43.converters.sheets.layout import Grid, Table, Text, analyse
from siia43.converters.sheets.reader import Sheet
from siia43.converters.sheets.values import a1, fmt

Mode = Literal["flat", "html"]

_LEADING_MARK = re.compile(r"^(\s*)([#>+\-*=]|\d+[.)])(?=\s|$)")


def render_sheet(sheet: Sheet, mode: Mode = "flat", chunk_rows: int = 200,
                 max_rows: int | None = None) -> tuple[str, list[str]]:
    """Markdown della sezione di un foglio e avvisi."""
    warnings: list[str] = []
    out = [f"## {_heading(sheet.name)}"]
    if sheet.hidden:
        out.append("_Foglio nascosto._")
    if sheet.other:
        out.append(f"_Foglio {sheet.other}: nessuna cella di dati._")
        out.extend(images.token(p.picture, p.alt) for p in sheet.pictures)
        return "\n\n".join(out), warnings
    grid, items = analyse(sheet)
    if not items and not sheet.pictures:
        out.append("_Foglio vuoto._")
    waiting = list(sheet.pictures)             # in ordine di riga, come items: ognuna prima di ciò che le sta sotto
    for item in items:
        while waiting and waiting[0].row < item.r0 + grid.top:
            out.append(images.token(waiting[0].picture, waiting.pop(0).alt))
        if isinstance(item, Text):
            out.extend(_paragraph(line) for line in item.lines)
        elif item.body or item.header:
            out.append(_table(grid, item, mode, chunk_rows, max_rows, sheet.name, warnings))
    out.extend(images.token(p.picture, p.alt) for p in waiting)
    return "\n\n".join(out), warnings


def _heading(name: str) -> str:
    return re.sub(r"\s+", " ", name).strip() or "(senza nome)"


def _paragraph(line: str) -> str:
    return _LEADING_MARK.sub(lambda m: f"{m.group(1)}\\{m.group(2)}", line.replace("\n", "  \n"))


def cell_text(value) -> str:
    """Testo di una cella dentro una tabella Markdown: su una riga, con le | protette."""
    text = fmt(value)
    if "\n" in text or "\r" in text:
        text = re.sub(r"\s*[\r\n]+\s*", "<br>", text)
    return text.replace("|", "\\|") if "|" in text else text


def _range(grid: Grid, r0: int, c0: int, r1: int, c1: int) -> str:
    return f"{a1(r0 + grid.top, c0 + grid.left)}:{a1(r1 + grid.top, c1 + grid.left)}"


def _table(grid: Grid, table: Table, mode: Mode, chunk_rows: int, max_rows: int | None,
           sheet_name: str, warnings: list[str]) -> str:
    where = _range(grid, table.r0, table.c0, table.r1, table.c1)
    title = " — ".join(t for t in table.titles if t)
    caption = f"**{cell_text(title)}** ({where})" if title else f"**Tabella {where}**"

    body = table.body
    if max_rows is not None and len(body) > max_rows:
        warnings.append(f"foglio {sheet_name!r}, tabella {where}: tenute le prime {max_rows} "
                        f"righe di {len(body)}")
        body = body[:max_rows]
    size = chunk_rows if chunk_rows and chunk_rows > 0 else max(len(body), 1)
    chunks = [body[i:i + size] for i in range(0, len(body), size)] or [[]]

    use_html = mode == "html" and _has_merges(grid, table)
    parts = [caption]
    for n, rows in enumerate(chunks, 1):
        if len(chunks) > 1:
            first, last = rows[0] + grid.top + 1, rows[-1] + grid.top + 1
            parts.append(f"_Righe {first}–{last} del foglio (parte {n} di {len(chunks)})_")
        parts.append(_html(grid, table, rows) if use_html else _markdown(grid, table, rows))
    return "\n\n".join(parts)


def _markdown(grid: Grid, table: Table, rows: list[int]) -> str:
    cols = table.cols
    width = len(cols)
    lines = ["| " + " | ".join(cell_text(name) for name in table.columns) + " |", "|" + " --- |" * width]
    contiguous = cols[-1] - cols[0] + 1 == width and not grid.owner
    for r in rows:
        if r in table.section_rows:
            values = [grid.raw(r, cols[0])] + [""] * (width - 1)
        elif contiguous:                      # il caso comune, senza celle unite: una fetta della riga
            values = grid.rows[r][cols[0]:cols[-1] + 1]
            values = list(values) + [""] * (width - len(values))
        else:
            values = [grid.value(r, c) for c in cols]
        lines.append("| " + " | ".join(cell_text(v) for v in values) + " |")
    return "\n".join(lines)


def _has_merges(grid: Grid, table: Table) -> bool:
    rows = set(table.header) | set(table.body)
    return any(r in rows and table.c0 <= c <= table.c1 for r, c in grid.span)


def _html(grid: Grid, table: Table, rows: list[int]) -> str:
    """Tabella HTML con rowspan e colspan; l'intestazione è ripetuta in ogni parte."""
    cols = table.cols
    included = set(cols)
    shown = set(table.header) | set(rows)
    lines = ["<table>"]
    if not table.header:
        lines.append("<tr>" + "".join(f"<th>{html.escape(n)}</th>" for n in table.columns) + "</tr>")
    for tag, group in (("th", table.header), ("td", rows)):
        for r in group:
            cells = []
            for c in cols:
                anchor = grid.anchor(r, c)
                if anchor != (r, c):
                    # coperta: la scrive la cella unita, se la sua riga è in questa parte
                    if anchor[0] in shown and anchor[0] in group:
                        continue
                    value = grid.value(r, c)
                    cells.append(f"<{tag}>{_html_text(value)}</{tag}>")
                    continue
                end_r, end_c = grid.span.get((r, c), (r, c))
                rowspan = sum(1 for x in group if r <= x <= end_r)
                colspan = sum(1 for x in range(c, end_c + 1) if x in included)
                spans = (f' rowspan="{rowspan}"' if rowspan > 1 else "") + \
                        (f' colspan="{colspan}"' if colspan > 1 else "")
                cells.append(f"<{tag}{spans}>{_html_text(grid.raw(r, c))}</{tag}>")
            lines.append("<tr>" + "".join(cells) + "</tr>")
    lines.append("</table>")
    return "\n".join(lines)


def _html_text(value) -> str:
    return re.sub(r"\s*[\r\n]+\s*", "<br>", html.escape(fmt(value), quote=False))
