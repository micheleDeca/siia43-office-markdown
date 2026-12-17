from siia43.converters.documents.postprocess import bold_headings, finish, shift_headings


def test_headings_start_from_one():
    assert finish("## A\n\n### B") == "# A\n\n## B\n"
    assert finish("# A\n\n### B") == "# A\n\n### B\n"


def test_code_is_untouched():
    code = "```\n# commento\n\n\n\n|  a  |  b  |\n```"
    assert finish(code) == code + "\n"
    assert shift_headings(code, 1) == code


def test_tables_are_compact_and_have_a_header():
    assert finish("|   |   |\n|---|:-:|\n| A   | B\\|C |\n| 1 |  |") == "| A | B\\|C |\n| --- | --- |\n| 1 |  |\n"


def test_blank_lines_and_empty_output():
    assert finish("a\n\n\n \n\nb\n\n") == "a\n\nb\n"
    assert finish(" \n\n") == ""


BODY = "Un paragrafo di testo normale, abbastanza lungo da non sembrare un titolo nella pagina."


def test_bold_line_before_text_becomes_a_heading():
    md = f"**Verbale della riunione**\n\n{BODY}\n\n**1. Presenti**\n\n{BODY}\n"
    assert finish(md, headings_from_bold=True) == f"# Verbale della riunione\n\n{BODY}\n\n## 1. Presenti\n\n{BODY}\n"


def test_bold_heading_goes_under_the_last_real_heading():
    md = f"# Titolo\n\n## Sezione\n\n**Sottosezione**\n\n{BODY}\n"
    assert bold_headings(md).split("\n")[4] == "### Sottosezione"


def test_numbered_paragraph_after_counts_as_text():
    md = f"## Altro\n\n**SUBJECT MATTER**\n\n1. {BODY}\n"
    assert "### SUBJECT MATTER" in bold_headings(md)


def test_bold_lines_that_are_not_headings_stay_bold():
    cases = [
        f"**Una frase intera in grassetto che finisce col punto.**\n\n{BODY}\n",
        f"**Data ………… Firma ……**\n\n{BODY}\n",
        f"**Teoria:\t300 ore**\n\n{BODY}\n",
        f"**comincia con la minuscola**\n\n{BODY}\n",
        "**Riga in grassetto**\n\nseguita da poco\n",
        f"**Prima riga**\n\n**Seconda riga**\n\n| a | b |\n| --- | --- |\n| 1 | 2 |\n",
        f"**{' '.join(['parola'] * 13).capitalize()}**\n\n{BODY}\n",
    ]
    for md in cases:
        assert bold_headings(md) == md, md


def test_slides_are_left_alone():
    md = f"<!-- slide 1 -->\n\n**Riga in grassetto**\n\n{BODY}\n"
    assert finish(md) == md
