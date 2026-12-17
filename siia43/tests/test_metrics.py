import pytest

from siia43.eval.documents.metrics import parse, score, teds

DOC = "# T\n\n- x\n    1. y\n\n| a | b |\n| --- | --- |\n| 1 | 2<br>3 |\n"


def test_syntax_does_not_matter():
    same = "T\n=\n\n* x\n   1) y\n\n<table><tr><th>a</th><th>b</th></tr><tr><td>1</td><td>2<br>3</td></tr></table>"
    assert set(score(DOC, same).values()) == {1.0}


@pytest.mark.parametrize("change, metric", [
    (("# T", "**T**"), "headings"), (("    1. y", "- y"), "lists"), (("1. y", "- y"), "lists"),
    (("| 1 | 2<br>3 |\n", ""), "tables"), (("x", "xyz"), "text")])
def test_each_metric_sees_its_own_damage(change, metric):
    scores = score(DOC, DOC.replace(*change))
    assert scores[metric] < 1
    assert all(v == 1 for name, v in scores.items() if name not in (metric, "text", "words", "lists"))


def test_headings_shifted_together_are_fine():
    assert score("# A\n\n## B", "## A\n\n### B")["headings"] == 1
    assert score("# A\n\n## B", "# A\n\n# B")["headings"] < 1


def test_teds_is_symmetric_and_bounded():
    a, b = [["a", "b"], ["1", "2"]], [["a", "b"]]
    assert teds(a, a) == 1 and 0 < teds(a, b) == teds(b, a) < 1


def test_numbering_written_in_the_text_does_not_matter():
    assert score("# 1.2 Scopo\n\n1. a) primo\n2. b) secondo", "# Scopo\n\n1. primo\n2. secondo")["headings"] == 1
    assert score("- (iv) voce", "- voce")["lists"] == 1
    assert score("# Scopo del lavoro", "# Fine del lavoro")["headings"] < 1


def test_text_does_not_depend_on_what_is_called_a_table():
    """Una griglia vista come tabella da una parte e come righe di testo dall'altra: nessuna parola persa."""
    grid = "| Nome | Telefono |\n| --- | --- |\n| Anna | 0123 |\n| Bruno | 0456 |\n"
    lines = "Nome Telefono\n\nAnna 0123\n\nBruno 0456\n"
    scores = score(grid, lines)
    assert scores["words"] == 1 and scores["text"] == 1 and scores["tables"] == 0


def test_words_ignore_order_text_does_not():
    a, b = "Primo blocco di testo.\n\nSecondo blocco, diverso.", "Secondo blocco, diverso.\n\nPrimo blocco di testo."
    assert score(a, b)["words"] == 1 and score(a, b)["text"] < 1
    assert score(a, "Primo blocco di testo.")["words"] < 1


def test_notes_count_the_same_wherever_they_are_written():
    at_end = "# T\n\nUno[^1] due.\n\nTesto finale.\n\n[^1]: Nota.\n\n    Secondo paragrafo della nota.\n"
    on_page = "# T\n\nUno[^1] due.\n\n[^1]: Nota.\n\n    Secondo paragrafo della nota.\n\nTesto finale.\n"
    assert score(on_page, at_end)["text"] == 1.0
    assert parse(on_page).text[-1] == "[^1]: Nota. Secondo paragrafo della nota."


def test_upper_and_lower_case_do_not_count():
    small_caps = "# EXECUTIVE SUMMARY\n\n- PRIMA VOCE\n\n| A | B |\n| --- | --- |\n| UNO | DUE |\n\nTESTO.\n"
    as_saved = "# Executive Summary\n\n- Prima voce\n\n| a | b |\n| --- | --- |\n| uno | due |\n\nTesto.\n"
    assert all(v == 1.0 for v in score(small_caps, as_saved).values())
