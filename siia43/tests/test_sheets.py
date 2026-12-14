"""Il convertitore dei fogli di calcolo: tabelle, intestazioni, celle unite, valori, divisione in parti."""
import datetime as dt
import zipfile

import openpyxl
import pytest

from siia43.converters.sheets import SheetsConverter
from siia43.converters.sheets.reader import read_ods_merges
from siia43.converters.sheets.values import column_letter, fmt


def _book(path, fill):
    wb = openpyxl.Workbook()
    fill(wb)
    wb.save(path)
    return path


def _sales(ws):
    ws["A1"] = "Vendite 2026"
    ws.merge_cells("A1:E1")
    ws["A2"], ws["B2"], ws["D2"], ws["E2"] = "Regione", "Q1", "Q2", "Totale"
    ws.merge_cells("A2:A3")
    ws.merge_cells("B2:C2")
    ws.merge_cells("E2:E3")
    ws["B3"], ws["C3"], ws["D3"] = "Gen", "Feb", "Apr"
    for row in (["Puglia", 10, 12, 15, 37], ["Lazio", 7, 9, 11, 27], ["Veneto", 5, 6, 8, 19]):
        ws.append(row)


def test_composite_header_and_title(tmp_path):
    path = _book(tmp_path / "v.xlsx", lambda wb: _sales(wb.active))
    md = SheetsConverter().convert(path).markdown
    assert "**Vendite 2026** (A1:E6)" in md
    assert "| Regione | Q1 · Gen | Q1 · Feb | Q2 · Apr | Totale |" in md
    assert "| Puglia | 10 | 12 | 15 | 37 |" in md
    assert md.count("\n| --- ") == 1          # una sola tabella


def test_two_tables_and_offset(tmp_path):
    def fill(wb):
        ws = wb.active
        ws.title = "Due"
        for r, row in enumerate([["Prodotto", "Prezzo"], ["Mela", 1.2], ["Pera", 1.5]], 1):
            for c, v in enumerate(row, 1):
                ws.cell(r, c, v)
        for r, row in enumerate([["Fornitore", "Città"], ["Rossi", "Bari"], ["Bianchi", "Fasano"]], 10):
            for c, v in enumerate(row, 5):
                ws.cell(r, c, v)
    md = SheetsConverter().convert(_book(tmp_path / "d.xlsx", fill)).markdown
    assert md.startswith("## Due\n")
    assert "**Tabella A1:B3**" in md and "**Tabella E10:F12**" in md
    assert "| Fornitore | Città |" in md and "| Bianchi | Fasano |" in md


def test_values(tmp_path):
    def fill(wb):
        ws = wb.active
        ws.append(["Nome", "Valore"])
        for row in (["intero", 3.0], ["somma", 0.1 + 0.2], ["data", dt.datetime(2026, 3, 1)],
                    ["vero", True], ["barra", "a|b"], ["a capo", "x\ny"], ["grande", 1234567.891]):
            ws.append(row)
    md = SheetsConverter().convert(_book(tmp_path / "v.xlsx", fill)).markdown
    for line in ("| intero | 3 |", "| somma | 0.3 |", "| data | 2026-03-01 |", "| vero | TRUE |",
                 "| barra | a\\|b |", "| a capo | x<br>y |", "| grande | 1234567.891 |"):
        assert line in md


def test_fmt():
    assert fmt(2.0) == "2" and fmt(-0.5) == "-0.5" and fmt(1e20) == "1e+20"
    assert fmt(dt.time(9, 30)) == "09:30" and fmt(dt.datetime(2026, 1, 2, 3, 4, 5)) == "2026-01-02 03:04:05"
    assert fmt(dt.timedelta(hours=26, minutes=3)) == "26:03:00"
    assert [column_letter(i) for i in (0, 25, 26, 701, 702)] == ["A", "Z", "AA", "ZZ", "AAA"]


def test_chunks_repeat_header(tmp_path):
    def fill(wb):
        ws = wb.active
        ws.append(["id", "x"])
        for i in range(450):
            ws.append([i, i * 2])
    md = SheetsConverter(chunk_rows=200).convert(_book(tmp_path / "c.xlsx", fill)).markdown
    assert md.count("| id | x |") == 3
    assert "_Righe 2–201 del foglio (parte 1 di 3)_" in md
    assert "_Righe 402–451 del foglio (parte 3 di 3)_" in md
    assert "| 449 | 898 |" in md
    single = SheetsConverter(chunk_rows=0).convert(tmp_path / "c.xlsx").markdown
    assert single.count("| id | x |") == 1 and "parte" not in single


def test_max_rows_warns(tmp_path):
    def fill(wb):
        ws = wb.active
        ws.append(["id", "x"])
        for i in range(30):
            ws.append([i, i])
    result = SheetsConverter(max_rows=10).convert(_book(tmp_path / "m.xlsx", fill))
    assert "| 9 | 9 |" in result.markdown and "| 10 | 10 |" not in result.markdown
    assert any("prime 10 righe di 30" in w for w in result.warnings)


def test_hidden_and_empty_sheets(tmp_path):
    def fill(wb):
        wb.active.title = "Vuoto"
        hidden = wb.create_sheet("Nascosto")
        hidden.append(["a", "b"])
        hidden.append([1, 2])
        hidden.sheet_state = "hidden"
    path = _book(tmp_path / "h.xlsx", fill)
    md = SheetsConverter().convert(path).markdown
    assert "## Vuoto\n\n_Foglio vuoto._" in md
    assert "## Nascosto\n\n_Foglio nascosto._" in md
    result = SheetsConverter(hidden=False).convert(path)
    assert "Nascosto" not in result.markdown and result.warnings


def test_formula_without_cached_value_warns(tmp_path):
    def fill(wb):
        ws = wb.active
        ws.append(["a", "b"])
        ws.append([1, "=A2*2"])
        ws.append([2, "=A3*2"])
    result = SheetsConverter().convert(_book(tmp_path / "f.xlsx", fill))
    assert any("2 formule senza valore salvato" in w for w in result.warnings)


def test_html_mode_keeps_spans(tmp_path):
    def fill(wb):
        _sales(wb.active)
        simple = wb.create_sheet("Semplice")
        simple.append(["a", "b"])
        simple.append([1, 2])
    path = _book(tmp_path / "h.xlsx", fill)
    md = SheetsConverter(tables="html").convert(path).markdown
    assert '<th rowspan="2">Regione</th><th colspan="2">Q1</th>' in md
    assert "<tr><td>Puglia</td><td>10</td>" in md
    assert "| a | b |" in md                    # senza celle unite resta Markdown
    with pytest.raises(ValueError):
        SheetsConverter(tables="csv")


def test_headerless_numbers_use_column_letters(tmp_path):
    def fill(wb):
        for row in ([1, 2, 3], [4, 5, 6], [7, 8, 9]):
            wb.active.append(row)
    md = SheetsConverter().convert(_book(tmp_path / "n.xlsx", fill)).markdown
    assert "| A | B | C |\n| --- | --- | --- |\n| 1 | 2 | 3 |" in md


def test_two_row_header_without_merges_and_side_by_side(tmp_path):
    def fill(wb):
        ws = wb.active
        ws["A1"], ws["B1"], ws["E1"] = "Voce", "Importo", "Quota"
        ws["B2"], ws["E2"] = "EUR", "% sul totale"
        for r, (name, amount, share) in enumerate([("Affitto", 100, 0.5), ("Luce", 60, 0.3), ("Acqua", 40, 0.2)], 3):
            ws.cell(r, 1, name)
            ws.cell(r, 2, amount)
            ws.cell(r, 5, share)
    md = SheetsConverter().convert(_book(tmp_path / "s.xlsx", fill)).markdown
    assert "| Voce | Importo · EUR | Quota · % sul totale |" in md
    assert "| Luce | 60 | 0.3 |" in md


def _ods(path, rows_xml):
    content = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"'
        ' xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"'
        ' xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" office:version="1.2">'
        '<office:body><office:spreadsheet><table:table table:name="S">'
        f'{rows_xml}</table:table></office:spreadsheet></office:body></office:document-content>')
    manifest = (
        '<?xml version="1.0" encoding="UTF-8"?><manifest:manifest'
        ' xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2">'
        '<manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.spreadsheet"/>'
        '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/></manifest:manifest>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet", compress_type=zipfile.ZIP_STORED)
        z.writestr("content.xml", content)
        z.writestr("META-INF/manifest.xml", manifest)
    return path


def _s(text, **span):
    attrs = "".join(f' table:number-{k}-spanned="{v}"' for k, v in span.items())
    return f'<table:table-cell office:value-type="string"{attrs}><text:p>{text}</text:p></table:table-cell>'


def _n(value):
    return f'<table:table-cell office:value-type="float" office:value="{value}"><text:p>{value}</text:p></table:table-cell>'


_COVERED = "<table:covered-table-cell/>"


def test_ods_merged_header(tmp_path):
    rows = [
        _s("Regione", rows=2) + _s("Q1", columns=2) + _COVERED + _s("Q2"),
        _COVERED + _s("Gen") + _s("Feb") + _s("Apr"),
        _s("Puglia") + _n(10) + _n(12) + _n(15),
        _s("Lazio") + _n(7) + _n(9) + _n(11),
    ]
    xml = '<table:table-row table:number-rows-repeated="2"><table:table-cell table:number-columns-repeated="4"/></table:table-row>'
    xml += "".join(f"<table:table-row><table:table-cell table:number-columns-repeated=\"2\"/>{r}</table:table-row>"
                   for r in rows)
    path = _ods(tmp_path / "m.ods", xml)
    assert read_ods_merges(path) == {"S": [(2, 2, 3, 2), (2, 3, 2, 4)]}
    md = SheetsConverter().convert(path).markdown
    assert "**Tabella C3:F6**" in md
    assert "| Regione | Q1 · Gen | Q1 · Feb | Q2 · Apr |" in md
    assert "| Lazio | 7 | 9 | 11 |" in md


def test_broken_file_raises(tmp_path):
    path = tmp_path / "rotto.xlsx"
    path.write_bytes(b"PK\x03\x04 non sono uno zip")
    with pytest.raises(Exception):
        SheetsConverter().convert(path)


class PanicException(BaseException):
    """Come pyo3_runtime.PanicException: non deriva da Exception."""


def test_calamine_panic_becomes_normal_error(tmp_path, monkeypatch):
    from siia43.converters.sheets import reader

    def panic(_path):
        raise PanicException("no entry found for key")
    monkeypatch.setattr(reader.calamine.CalamineWorkbook, "from_path", panic)
    xlsx = _book(tmp_path / "a.xlsx", lambda wb: wb.active.append(["nome", "valore"]))
    result = SheetsConverter().convert(xlsx)                      # .xlsx: si rilegge con openpyxl
    assert "| nome | valore |" in result.markdown and "panico" in " ".join(result.warnings)
    (tmp_path / "b.xls").write_bytes(b"x")
    with pytest.raises(reader.CalaminePanic):                    # gli altri: un errore normale
        SheetsConverter().convert(tmp_path / "b.xls")


def test_titles_and_group_row_without_merges(tmp_path):
    """Due righe di titolo attaccate, poi gruppi scritti una volta sola sopra i nomi di colonna."""
    def fill(wb):
        ws = wb.active
        ws.append(["Tabella 1.3 Popolazione e nascite"])
        ws.append(["per area, 2003"])
        ws.append([None, "Popolazione", None, "Nascite", None])
        ws.append(["Area", "Maschi", "Femmine", "Numero", "Tasso"])
        ws.append(["Puglia", 1900, 2000, 30, 7.5])
        ws.append(["Lazio", 2800, 2900, 45, 8.1])
    md = SheetsConverter().convert(_book(tmp_path / "t.xlsx", fill)).markdown
    assert "| Area | Popolazione · Maschi | Popolazione · Femmine | Nascite · Numero | Nascite · Tasso |" in md
    assert "Tabella 1.3 Popolazione e nascite" in md and "| Puglia | 1900 |" in md


def test_header_separated_by_blank_row(tmp_path):
    def fill(wb):
        ws = wb.active
        ws.append(["Data", "Prezzo", "Volume"])
        ws.append([])
        ws.append([dt.date(2001, 2, 20), 262.61, 9200])
        ws.append([dt.date(2001, 2, 19), 262.12, 13200])
        ws.append([dt.date(2001, 2, 18), 261.52, 23280])
    md = SheetsConverter().convert(_book(tmp_path / "b.xlsx", fill)).markdown
    assert "| Data | Prezzo | Volume |" in md and "| 2001-02-20 | 262.61 | 9200 |" in md


def test_note_above_header_is_a_title(tmp_path):
    def fill(wb):
        ws = wb.active
        ws["C1"] = "*vedi il foglio dei codici"
        ws.append(["N", "Nome", "Ore"])
        ws.append([1, "Rossi", 0.5])
        ws.append([2, "Bianchi", 1.2])
    md = SheetsConverter().convert(_book(tmp_path / "n.xlsx", fill)).markdown
    assert "| N | Nome | Ore |" in md and "*vedi il foglio dei codici" in md


def test_first_data_row_of_text_is_not_a_subheader(tmp_path):
    def fill(wb):
        ws = wb.active
        ws.append(["Codice", "Nome", "Zona", "Quantità"])
        ws.append(["DMOJAVE", "Mojave Pipeline", "CA", None])
        ws.append(["DPGE", "Pacific Gas", "CA", 16450])
        ws.append(["DSWG", "Southwest Gas", "NV", 1200])
    md = SheetsConverter().convert(_book(tmp_path / "s.xlsx", fill)).markdown
    assert "| Codice | Nome | Zona | Quantità |" in md and "| DMOJAVE | Mojave Pipeline | CA |  |" in md


def test_blank_strings_are_empty_cells(tmp_path):
    """Una cella con solo spazi non tiene insieme due blocchi e non diventa una colonna."""
    def fill(wb):
        ws = wb.active
        ws["A1"], ws["B1"] = "Rapporto mensile", "   "
        ws.append([])
        ws.append(["Voce", "Importo"])
        ws.append(["Affitto", 900])
        ws.append(["Luce", 80])
    md = SheetsConverter().convert(_book(tmp_path / "w.xlsx", fill)).markdown
    assert "**Rapporto mensile**" in md and "| Voce | Importo |" in md


def test_text_group_over_dates(tmp_path):
    """"Date" scritto una volta sopra una fila di date è il gruppo di quelle colonne, non un titolo."""
    def fill(wb):
        ws = wb.active
        ws["C1"] = "Date"
        ws.append(["Codice", "Lavoro", dt.date(2000, 10, 2), dt.date(2000, 10, 3)])
        ws.append([297314, "Revisione", "X", None])
        ws.append([297315, "Collaudo", None, "X"])
    md = SheetsConverter().convert(_book(tmp_path / "d.xlsx", fill)).markdown
    assert "| Codice | Lavoro | Date · 2000-10-02 | Date · 2000-10-03 |" in md


def test_spacer_columns_and_repeated_group_labels(tmp_path):
    """Una colonna vuota tra ogni colonna di dati non spezza la tabella; "Lordo" ripetuto su ogni colonna
    è un'intestazione su più righe, distinta solo nei nomi composti."""
    def fill(wb):
        ws = wb.active
        ws.append([None, None, "Lordo", None, "Lordo", None, "Lordo", None, "Lordo"])
        ws.append(["Reparto", None, "Ott", None, "Media", None, "Nov", None, "Dic"])
        ws.append(["Nord", None, 746, None, 74.6, None, 807, None, 944])
        ws.append(["Sud", None, 225, None, 22.5, None, 91, None, 42])
        ws.append(["Est", None, 270, None, 27.0, None, 223, None, 195])
    md = SheetsConverter().convert(_book(tmp_path / "s.xlsx", fill)).markdown
    assert "| Reparto | Lordo · Ott | Lordo · Media | Lordo · Nov | Lordo · Dic |" in md
    assert md.count("\n| --- ") == 1


def test_sections_and_totals_stay_in_the_table(tmp_path):
    """Intestazione, riga vuota, etichetta di sezione, dati, totali con le colonne in mezzo vuote:
    una tabella sola."""
    def fill(wb):
        ws = wb.active
        ws.append(["N", "Voce", "Fornitore", "Importo", "Pagato"])
        ws.append([])
        ws.append([None, "Spese trasferibili"])
        ws.append([])
        ws.append([3, "Progetto", "Studio Rossi", 37800, 0])
        ws.append([4, "Sondaggi", "Geo Srl", 2150, 0])
        ws.append([])
        ws.append([None, "Subtotale", None, 39950, 0])
        ws.append([])
        ws.append([None, "Spese non trasferibili"])
        ws.append([1, "Terreno", "Bianchi", 15000, 15000])
        ws.append([2, "Architetto", "Verdi", 23600, 2375])
    md = SheetsConverter().convert(_book(tmp_path / "t.xlsx", fill)).markdown
    assert "| N | Voce | Fornitore | Importo | Pagato |" in md
    assert "|  | Subtotale |  | 39950 | 0 |" in md and "| 2 | Architetto | Verdi | 23600 | 2375 |" in md
    assert md.count("\n| --- ") == 1


def test_header_at_the_bottom_of_the_title_block(tmp_path):
    def fill(wb):
        ws = wb.active
        ws["C1"] = "Nomina gas del giorno"
        ws["C2"], ws["D2"] = "Prezzo", 3.805
        ws["C3"], ws["D3"], ws["E3"] = "Unità 1", "Unità 2", "Totale MW"
        ws.append([])
        ws.append(["h 6", None, 0, 0, 354])
        ws.append(["h 7", None, 0, 10, 482])
    md = SheetsConverter().convert(_book(tmp_path / "h.xlsx", fill)).markdown
    assert "| A | Unità 1 | Unità 2 | Totale MW |" in md and "| h 7 | 0 | 10 | 482 |" in md


def test_label_with_colon_and_its_value_are_not_column_names(tmp_path):
    def fill(wb):
        ws = wb.active
        ws.append([None, "Oggi è:", dt.date(2014, 9, 4), "Oggi", "Ieri"])
        ws.append(["Ovest", "Allen", None, -167867.7, 574857.3])
        ws.append(["Est", "Grigsby", None, 104116.7, -3920811.8])
    md = SheetsConverter().convert(_book(tmp_path / "c.xlsx", fill)).markdown
    assert "| A | B | C | Oggi | Ieri |" in md


def test_text_table_header_separated_by_blank_row(tmp_path):
    """Tabella di soli testi con l'intestazione staccata da una riga di spazi: resta una tabella con nomi."""
    def fill(wb):
        ws = wb.active
        ws.append(["Ragione sociale", "Tipo", "Sigla"])
        ws.append(["  ", " ", ""])
        ws.append(["Adams Marketing", "tutti", "ADAMS"])
        ws.append(["AEC Storage", "fisico", "AECSTO"])
        ws.append(["AIG Trading", "tutti", "AIGTRA"])
    md = SheetsConverter().convert(_book(tmp_path / "x.xlsx", fill)).markdown
    assert "| Ragione sociale | Tipo | Sigla |" in md and "| AEC Storage | fisico | AECSTO |" in md
    assert md.count("\n| --- ") == 1
