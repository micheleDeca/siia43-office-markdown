"""Convertitore dei fogli di calcolo (.xlsx, .xls, .ods): calamine per leggere, poi la nostra serializzazione.

Perché non un convertitore generico: MarkItDown, Docling e Pandoc caricano tutto il file con
librerie lente, perdono le celle unite o le intestazioni, e su un foglio di 50.000 righe
impiegano da decine a centinaia di volte di più (vedi prove-preliminari/rerun/RISULTATI.md).

Le immagini inserite nei fogli finiscono nel Markdown come link, alla loro riga (vedi pictures.py).

Opzioni (in config/routing.yaml, sotto converters.sheets.options):
- tables: "flat" (predefinito) o "html" per tenere le celle unite con rowspan e colspan;
- chunk_rows: righe per parte; ogni parte ripete l'intestazione (0 = nessuna divisione);
- max_rows: righe di dati tenute per tabella (None = tutte);
- hidden: se False, i fogli nascosti sono saltati.
"""
from pathlib import Path

import python_calamine  # noqa: F401  importato qui perché il processo che genera i worker lo carichi una volta

from siia43.contracts import Result
from siia43.converters.sheets.reader import read_workbook
from siia43.converters.sheets.render import Mode, render_sheet


class SheetsConverter:
    name = "sheets"

    def __init__(self, tables: Mode = "flat", chunk_rows: int = 200, max_rows: int | None = None,
                 hidden: bool = True):
        if tables not in ("flat", "html"):
            raise ValueError(f"tables deve essere 'flat' o 'html', non {tables!r}")
        self.tables, self.chunk_rows, self.max_rows, self.hidden = tables, chunk_rows, max_rows, hidden

    def convert(self, path: Path) -> Result:
        workbook = read_workbook(Path(path))
        warnings = list(workbook.warnings)
        sections = []
        for sheet in workbook.sheets:
            if sheet.hidden and not self.hidden:
                warnings.append(f"foglio nascosto {sheet.name!r} saltato")
                continue
            text, more = render_sheet(sheet, self.tables, self.chunk_rows, self.max_rows)
            sections.append(text)
            warnings.extend(more)
        pictures = {p.picture.sha256: p.picture for sheet in workbook.sheets if self.hidden or not sheet.hidden
                    for p in sheet.pictures}
        return Result("\n\n".join(sections) + "\n" if sections else "", self.name, warnings, list(pictures.values()))
