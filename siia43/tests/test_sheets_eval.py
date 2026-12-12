"""Metriche dei fogli e generatore sintetico: il riferimento contro sé stesso vale 1, gli errori tipici costano."""
import random

from siia43.converters.sheets import SheetsConverter
from siia43.eval.sheets.metrics import norm, score, tables
from siia43.eval.sheets.synth import make_workbook

REF = """## Vendite

**Vendite 2026** (A1:E6)

| Regione | Q1 · Gen | Q1 · Feb | Totale |
| --- | --- | --- | --- |
| Puglia | 10 | 12 | 37 |
| Lazio | 7 | 9 | 27 |

## Altro

| A | B |
| --- | --- |
| 1 | 2 |
"""


def test_identical_is_one():
    assert set(score(REF, REF).values()) == {1.0}


def test_normalisation():
    assert norm("10.0") == norm("10") == "10"
    assert norm("2026-03-01 00:00:00") == "2026-03-01"
    assert norm("NaN") == norm("") == ""
    assert norm("a\\|b") == "a|b" and norm("  Due   parole ") == "due parole"


def test_lost_composite_header_costs_cells_not_values():
    flat = REF.replace("| Regione | Q1 · Gen | Q1 · Feb | Totale |", "| Regione | Q1 | Q1 | Totale |")
    s = score(REF, flat)
    assert s["values"] == 1.0 and s["headers"] == 0.5 and s["cells"] == 6 / 10     # 4 su 8, più 2 su 2


def test_chunks_are_stitched():
    chunked = REF.replace("| Lazio | 7 | 9 | 27 |",
                          "\n_Righe 3–3_\n\n| Regione | Q1 · Gen | Q1 · Feb | Totale |\n| --- | --- | --- | --- |\n"
                          "| Lazio | 7 | 9 | 27 |")
    assert len(tables(chunked)) == 2
    assert score(REF, chunked)["cells"] == 1.0


def test_shifted_rows_and_positional_columns():
    # tutto il foglio in una tabella, come MarkItDown: la tabella senza intestazione si ritrova per posizione
    whole = "## Altro\n\n| Unnamed: 0 | Unnamed: 1 |\n| --- | --- |\n| NaN | NaN |\n| 1.0 | 2.0 |\n"
    s = score("## Altro\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n", whole)
    assert s["cells"] == 1.0 and s["headers"] is None


def test_missing_sheet_and_table():
    half = REF.split("## Altro")[0]
    s = score(REF, half)
    assert s["sheets"] == 2 / 3 and s["tables"] == 0.5 and s["cells"] == 8 / 10


def test_synthetic_reference_matches_converter(tmp_path):
    rng = random.Random(5)
    for i in range(4):
        path = tmp_path / f"s{i}.xlsx"
        reference = make_workbook(path, rng)
        got = SheetsConverter().convert(path).markdown
        assert score(reference, got)["cells"] == 1.0
