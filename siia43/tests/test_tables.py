from siia43.converters.documents.tables import Cell, render, render_html_table


def table(*rows):
    """Righe di celle semplici."""
    return [Cell(r, c, text) for r, row in enumerate(rows) for c, text in enumerate(row)]


GROUPED = [Cell(0, 0, "Regione", 2, 1), Cell(0, 1, "Q1", 1, 2), Cell(0, 3, "Totale", 2, 1),
           Cell(1, 1, "Gen"), Cell(1, 2, "Feb"),
           Cell(2, 0, "Puglia"), Cell(2, 1, "10"), Cell(2, 2, "12"), Cell(2, 3, "22")]


def test_grouped_header_becomes_compound_names():
    assert render(GROUPED) == ("| Regione | Q1 · Gen | Q1 · Feb | Totale |\n| --- | --- | --- | --- |\n"
                               "| Puglia | 10 | 12 | 22 |")


def test_html_mode_keeps_spans_only_where_needed():
    out = render(GROUPED, "html")
    assert '<th rowspan="2">Regione</th><th colspan="2">Q1</th>' in out and "<td>Puglia</td>" in out
    assert render(table("AB", "12"), "html") == render(table("AB", "12"))


def test_merged_first_row_is_a_title():
    cells = [Cell(0, 0, "Vendite", 1, 2)] + [Cell(c.row + 1, c.col, c.text) for c in table("AB", "12", "34")]
    assert render(cells) == "**Vendite**\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n| 3 | 4 |"


def test_vertical_merge_in_body_is_repeated():
    cells = [Cell(0, 0, "A"), Cell(0, 1, "B"), Cell(1, 0, "x", 2, 1), Cell(1, 1, "1"), Cell(2, 1, "2")]
    assert render(cells).endswith("| x | 1 |\n| x | 2 |")


def test_header_never_swallows_the_whole_table():
    cells = [Cell(0, 0, "lato", 3, 1), Cell(0, 1, "gruppo", 1, 2), Cell(0, 3, "z"),
             *(Cell(r, c, f"{r}{c}") for r in (1, 2) for c in (1, 2, 3))]
    assert len(render(cells).splitlines()) == 4


def test_pipes_and_paragraphs_in_cells():
    assert render(table(["A", "B"], ["x|y", "uno\n\ndue"])).endswith("| x\\|y | uno<br>due |")


def test_single_cell_is_plain_text():
    assert render([Cell(0, 0, "Attenzione\nleggere")]) == "Attenzione\n\nleggere"


def test_html_input_with_lists_and_links():
    html = ("<table><thead><tr><th>A</th><th>B</th></tr></thead><tbody><tr><td><p>p1</p><p>p2</p></td>"
            '<td><ul><li>x <strong>y</strong></li><li><a href="http://e.org">z</a></li></ul></td></tr></tbody></table>')
    assert render_html_table(html).endswith("| p1<br>p2 | - x **y**<br>- [z](http://e.org) |")


def test_huge_span_is_limited():
    assert render_html_table('<table><tr><td rowspan="99999">a</td><td>b</td></tr></table>').startswith("| a | b |")
