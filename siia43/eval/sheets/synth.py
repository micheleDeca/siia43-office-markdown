"""Cartelle di lavoro sintetiche con il Markdown atteso: per misurare senza annotare a mano.

Uso:  python -m siia43.eval.sheets.synth CARTELLA [--files 60] [--seed 0] [--no-office]

Per ogni cartella di lavoro scrive NOME.xlsx, NOME.md (il risultato atteso) e, con LibreOffice,
NOME.ods e NOME.xls con lo stesso contenuto. Ogni foglio mescola a caso i casi difficili:
tabelle non in A1, titoli sopra, intestazioni su due righe con celle unite, celle unite in
verticale nel corpo, più tabelle nello stesso foglio, tabelle senza intestazione, note sotto,
fogli nascosti o vuoti, e qualche tabella lunga migliaia di righe.

Il Markdown atteso segue le regole di converters/sheets (intestazioni composte "Q1 · Gen",
celle unite ripetute, colonne A, B, C se manca l'intestazione) ma è scritto qui, da zero: le
metriche guardano le tabelle e i nomi dei fogli, non le didascalie.
"""
import argparse
import datetime as dt
import random
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import openpyxl

from siia43.converters.sheets.values import column_letter, fmt

SEPARATOR = " · "
WORDS = ("Regione Provincia Comune Prodotto Categoria Cliente Fornitore Codice Descrizione Stato Note Responsabile "
         "Ufficio Progetto Voce Conto Canale Magazzino Linea Reparto").split()
MEASURES = ("Quantità Importo Prezzo Costo Ricavo Margine Ore Pezzi Peso Sconto Totale Media Budget Consuntivo "
            "Scostamento").split()
NAMES = ("Bari Lecce Taranto Foggia Brindisi Andria Barletta Trani Altamura Molfetta Monopoli Fasano Ostuni "
         "Martina Bitonto Gioia Matera Potenza Napoli Roma Milano Torino Genova Bologna").split()
GROUPS = ("Q1 Q2 Q3 Q4".split(), "Gen Feb Mar Apr Mag Giu".split(), ["2024", "2025", "2026"])


@dataclass
class Table:
    top: int
    left: int
    header: list[list[str]]                   # righe d'intestazione, già con le celle unite ripetute
    rows: list[list[object]]
    titles: list[str] = field(default_factory=list)
    merges: list[tuple[int, int, int, int]] = field(default_factory=list)    # relative a (top, left)
    body_merges: list[tuple[int, int, int]] = field(default_factory=list)    # (colonna, prima riga, ultima riga)
    note: str = ""

    @property
    def width(self) -> int:
        return len(self.rows[0]) if self.rows else len(self.header[-1])

    @property
    def height(self) -> int:
        return len(self.titles) + len(self.header) + len(self.rows)

    def names(self) -> list[str]:
        if not self.header:
            return [column_letter(self.left + c) for c in range(self.width)]
        names = []
        for c in range(self.width):
            parts: list[str] = []
            for row in self.header:
                if row[c] and (not parts or parts[-1] != row[c]):
                    parts.append(row[c])
            names.append(SEPARATOR.join(parts))
        return names


def _value(rng: random.Random, kind: str, i: int) -> object:
    if kind == "name":
        return rng.choice(NAMES) + ("" if rng.random() < 0.7 else f" {rng.randint(1, 99)}")
    if kind == "int":
        return rng.randint(-50, 5000)
    if kind == "float":
        return round(rng.uniform(-1000, 100000), 2)
    if kind == "date":
        return dt.datetime(2024, 1, 1) + dt.timedelta(days=rng.randint(0, 900))
    if kind == "bool":
        return rng.random() < 0.5
    if kind == "code":
        return f"{rng.choice('ABCDEFG')}{i:04}"
    if kind == "text":
        text = rng.choice(["consegna parziale", "da verificare", "ok", "in attesa | sollecito", "riga 1\nriga 2"])
        return text
    raise ValueError(kind)


def _columns(rng: random.Random, n: int) -> list[str]:
    kinds = ["name" if rng.random() < 0.6 else "code"]
    kinds += [rng.choice(["int", "float", "float", "int", "date", "bool", "text"]) for _ in range(n - 1)]
    return kinds


def _table(rng: random.Random, top: int, left: int, rows: int, style: str) -> Table:
    if style == "grouped":
        groups, leaves = rng.sample(GROUPS, 2)
        groups, leaves = groups[:rng.randint(2, 3)], leaves[:rng.randint(2, 3)]
        label, extra = rng.choice(WORDS), rng.choice(MEASURES)
        top_row, bottom_row, merges = [label], [label], [(0, 0, 1, 0)]
        for g in groups:
            merges.append((0, len(top_row), 0, len(top_row) + len(leaves) - 1))
            top_row += [g] * len(leaves)
            bottom_row += leaves
        merges.append((0, len(top_row), 1, len(top_row)))
        top_row.append(extra)
        bottom_row.append(extra)
        kinds = ["name"] + [rng.choice(["int", "float"]) for _ in range(len(top_row) - 1)]
        header = [top_row, bottom_row]
    else:
        width = rng.randint(2, 7)
        kinds = _columns(rng, width)
        names = rng.sample(WORDS, 1) + rng.sample(MEASURES, width - 1)
        header = [] if style == "headerless" else [names]
        merges = []
        if style == "headerless":
            kinds = [rng.choice(["int", "float"]) for _ in range(width)]
    body = [[_value(rng, k, i) for k in kinds] for i in range(rows)]
    table = Table(top, left, header, body, merges=merges)
    if style == "category" and rows >= 6:
        # prima colonna: gruppi di righe con la stessa categoria, in celle unite in verticale
        start = 0
        while start < rows:
            span = min(rng.randint(2, 4), rows - start)
            value = rng.choice(["Nord", "Centro", "Sud", "Isole", "Estero"])
            for i in range(start, start + span):
                body[i][0] = value
            if span > 1:
                table.body_merges.append((0, start, start + span - 1))
            start += span
    return table


def make_sheet(rng: random.Random, big: bool) -> list[Table]:
    """Tabelle di un foglio: in fila verso il basso, ogni tanto una accanto all'altra."""
    tables: list[Table] = []
    first_left = rng.choice([0, 0, 1, 2])
    band, left, bottom = rng.choice([0, 0, 1, 2, 4]), first_left, 0
    count = 1 if big else rng.choice([1, 1, 1, 2, 2, 3])
    for n in range(count):
        style = rng.choice(["plain", "plain", "grouped", "category", "headerless"])
        rows = rng.randint(3000, 20000) if big and n == 0 else rng.randint(3, 40)
        table = _table(rng, band, left, rows, style)
        if rng.random() < 0.4 and style != "headerless":
            table.titles = [rng.choice(["Riepilogo", "Situazione", "Report", "Dati"]) + " " +
                            rng.choice(["vendite", "acquisti", "ore", "magazzino"]) + f" {rng.randint(2020, 2026)}"]
        if rng.random() < 0.2:
            table.note = rng.choice(["Fonte: elaborazione interna", "Valori in euro", "Dati provvisori"])
        tables.append(table)
        bottom = max(bottom, band + table.height + (2 if table.note else 0))
        if rng.random() < 0.3:
            left += table.width + rng.randint(4, 6)            # accanto, dopo almeno 4 colonne vuote
        else:
            # sotto, dopo righe vuote; dopo una nota almeno 3, se no la nota sembra il titolo della prossima
            band, left = bottom + rng.randint(3 if table.note else 2, 4), first_left
    return tables


def write_tables(ws, tables: list[Table]) -> None:
    for t in tables:
        r = t.top + 1
        for title in t.titles:
            ws.cell(r, t.left + 1, title)
            r += 1
        header_top = r
        for row in t.header:
            for c, value in enumerate(row):
                ws.cell(r, t.left + 1 + c, value)
            r += 1
        for r0, c0, r1, c1 in t.merges:
            for rr in range(r0, r1 + 1):
                for cc in range(c0, c1 + 1):
                    if (rr, cc) != (r0, c0):
                        ws.cell(header_top + rr, t.left + 1 + cc).value = None
            ws.merge_cells(start_row=header_top + r0, start_column=t.left + 1 + c0,
                           end_row=header_top + r1, end_column=t.left + 1 + c1)
        body_top = r
        for row in t.rows:
            for c, value in enumerate(row):
                ws.cell(r, t.left + 1 + c, value)
            r += 1
        for c, first, last in t.body_merges:
            for i in range(first + 1, last + 1):
                ws.cell(body_top + i, t.left + 1 + c).value = None
            ws.merge_cells(start_row=body_top + first, start_column=t.left + 1 + c,
                           end_row=body_top + last, end_column=t.left + 1 + c)
        if t.note:
            ws.cell(r + 1, t.left + 1, t.note)


def _cell(value: object) -> str:
    text = fmt(value).replace("|", "\\|")
    return "<br>".join(line.strip() for line in text.splitlines()) if "\n" in text else text


def expected(sheets: list[tuple[str, bool, list[Table]]]) -> str:
    out = []
    for name, hidden, tables in sheets:
        out.append(f"## {name}")
        if hidden:
            out.append("_Foglio nascosto._")
        if not tables:
            out.append("_Foglio vuoto._")
        for t in sorted(tables, key=lambda t: (t.top, t.left)):
            if t.titles:
                out.append(f"**{' — '.join(t.titles)}**")
            lines = ["| " + " | ".join(n.replace("|", "\\|") for n in t.names()) + " |", "|" + " --- |" * t.width]
            lines += ["| " + " | ".join(_cell(v) for v in row) + " |" for row in t.rows]
            out.append("\n".join(lines))
            if t.note:
                out.append(t.note)
    return "\n\n".join(out) + "\n"


def make_workbook(path: Path, rng: random.Random, big: bool = False) -> str:
    wb = openpyxl.Workbook()
    sheets = []
    for i in range(1 if big else rng.choice([1, 1, 2, 3])):
        ws = wb.active if i == 0 else wb.create_sheet()
        ws.title = f"{rng.choice(['Dati', 'Foglio', 'Riepilogo', 'Vendite', 'Costi'])} {i + 1}"
        if i > 0 and rng.random() < 0.15:
            sheets.append((ws.title, False, []))           # foglio vuoto
            continue
        tables = make_sheet(rng, big and i == 0)
        write_tables(ws, tables)
        hidden = i > 0 and rng.random() < 0.2
        if hidden:
            ws.sheet_state = "hidden"
        sheets.append((ws.title, hidden, tables))
    wb.save(path)
    return expected(sheets)


def to_office_formats(folder: Path, files: list[Path]) -> None:
    """Copie .ods e .xls fatte da LibreOffice, con un profilo usa e getta."""
    with tempfile.TemporaryDirectory() as profile:
        for fmt_name in ("ods", "xls"):
            subprocess.run(["soffice", f"-env:UserInstallation=file://{profile}", "--headless", "--convert-to",
                            fmt_name, "--outdir", str(folder), *map(str, files)],
                           check=True, capture_output=True, timeout=1800)


def generate(out: Path, files: int, seed: int, office: bool = True, big_every: int = 15) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    made = []
    for i in range(files):
        path = out / f"sintetico{i:03}.xlsx"
        reference = make_workbook(path, rng, big=big_every > 0 and i % big_every == big_every - 1)
        path.with_suffix(".md").write_text(reference, encoding="utf-8")
        made.append(path)
    if office and shutil.which("soffice"):
        to_office_formats(out, made)
    return made


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("folder", type=Path)
    p.add_argument("--files", type=int, default=60)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--no-office", action="store_true", help="solo .xlsx, senza LibreOffice")
    args = p.parse_args()
    made = generate(args.folder, args.files, args.seed, not args.no_office)
    print(f"{len(made)} cartelle di lavoro in {args.folder}")


if __name__ == "__main__":
    main()
