import pytest

from siia43.eval.documents.metrics import score, teds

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
    assert all(v == 1 for name, v in scores.items() if name not in (metric, "text", "lists"))


def test_headings_shifted_together_are_fine():
    assert score("# A\n\n## B", "## A\n\n### B")["headings"] == 1
    assert score("# A\n\n## B", "# A\n\n# B")["headings"] < 1


def test_teds_is_symmetric_and_bounded():
    a, b = [["a", "b"], ["1", "2"]], [["a", "b"]]
    assert teds(a, a) == 1 and 0 < teds(a, b) == teds(b, a) < 1
