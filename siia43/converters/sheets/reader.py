"""Lettura dei fogli di calcolo con calamine: valori, posizione e celle unite di ogni foglio.

calamine restituisce i valori calcolati salvati nel file, la posizione della prima cella usata e
le celle unite dei .xlsx e dei .xls. Per i .ods le celle unite non le restituisce: le leggiamo
dal content.xml. Per i .xlsx contiamo anche le formule senza valore salvato, che calamine
restituisce come celle vuote.
"""
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import python_calamine as calamine
from lxml import etree

from siia43.converters.sheets.pictures import Placed, read_pictures

# prima riga, prima colonna, ultima riga, ultima colonna: da 0, estremi compresi
Merge = tuple[int, int, int, int]

_TABLE_NS = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
_T = f"{{{_TABLE_NS}}}"
_ODS_CELLS = (f"{_T}table-cell", f"{_T}covered-table-cell")
_XLSX_CELL = re.compile(rb"<c\b[^>]*?(?:/>|>(.*?)</c>)", re.S)
_XLSX_SHEET = re.compile(rb'<sheet\b[^>]*?name="([^"]*)"[^>]*?r:id="([^"]*)"')
_XLSX_REL = re.compile(rb'<Relationship\b[^>]*?Id="([^"]*)"[^>]*?Target="([^"]*)"')
_XLSX_REL_REVERSED = re.compile(rb'<Relationship\b[^>]*?Target="([^"]*)"[^>]*?Id="([^"]*)"')
_BLOCK = 4 << 20
_XLSX_MERGE = re.compile(rb'<mergeCell\b[^>]*?ref="([^"]+)"')
_A1 = re.compile(r"([A-Za-z]{1,3})([0-9]{1,7})")


@dataclass
class Sheet:
    name: str
    hidden: bool
    top: int                     # riga della prima cella usata, da 0
    left: int                    # colonna della prima cella usata, da 0
    rows: list[list[Any]]        # valori da (top, left) in poi; "" è una cella vuota
    merges: list[Merge] = field(default_factory=list)   # coordinate assolute nel foglio
    other: str = ""              # non un foglio di dati: "grafico", "macro", "dialogo"
    pictures: list[Placed] = field(default_factory=list)


@dataclass
class Workbook:
    sheets: list[Sheet]
    warnings: list[str] = field(default_factory=list)


class CalaminePanic(RuntimeError):
    """calamine è andato in panico. pyo3 lo solleva come PanicException, che deriva da BaseException
    e sfugge a ogni "except Exception": qui diventa un errore normale."""


def read_workbook(path: Path) -> Workbook:
    workbook = _read_cells(Path(path))
    _add_pictures(Path(path), workbook)
    return workbook


def _add_pictures(path: Path, workbook: Workbook) -> None:
    """Un file con le celle buone e un disegno rotto si converte lo stesso, con un avviso."""
    try:
        parts = None
        if path.suffix.lower() in (".xlsx", ".xlsm"):
            with zipfile.ZipFile(path) as z:
                parts = _xlsx_sheet_parts(z)
        pictures = read_pictures(path, parts)
    except Exception as e:
        workbook.warnings.append(f"immagini non lette ({type(e).__name__}: {e})"[:300])
        return
    for sheet in workbook.sheets:
        sheet.pictures = pictures.get(sheet.name, [])


def _read_cells(path: Path) -> Workbook:
    try:
        return _read_workbook(path)
    except BaseException as e:
        if type(e).__name__ != "PanicException":
            raise
        if path.suffix.lower() not in (".xlsx", ".xlsm"):
            raise CalaminePanic(f"calamine: {e}") from e
        warnings = [f"calamine in panico ({e}); letto con openpyxl"[:300]]
        return Workbook(read_with_openpyxl(path, {}, warnings), warnings)


def _read_workbook(path: Path) -> Workbook:
    suffix = path.suffix.lower()
    warnings: list[str] = []
    ods_merges: dict[str, list[Merge]] = {}
    if suffix == ".ods":
        try:
            ods_merges = read_ods_merges(path)
        except (KeyError, zipfile.BadZipFile, etree.XMLSyntaxError, OSError) as e:
            warnings.append(f"celle unite non lette ({type(e).__name__}): le intestazioni unite possono mancare")
    missing: dict[str, int] = {}
    if suffix in (".xlsx", ".xlsm"):
        try:
            missing = count_formulas_without_value(path)
        except (KeyError, zipfile.BadZipFile, OSError):
            pass                                   # se il file è rovinato lo dirà calamine

    try:
        workbook = calamine.CalamineWorkbook.from_path(str(path))
    except calamine.CalamineError as e:
        if suffix not in (".xlsx", ".xlsm"):
            raise
        # calamine rifiuta alcuni .xlsx validi per Excel (per esempio con fogli di dialogo di
        # Excel 5): li leggiamo con openpyxl, più lento ma più tollerante
        warnings.append(f"calamine: {e}; letto con openpyxl")
        return Workbook(read_with_openpyxl(path, missing, warnings), warnings)
    sheets = []
    try:
        for meta in workbook.sheets_metadata:
            if meta.typ != calamine.SheetTypeEnum.WorkSheet:
                kind = str(meta.typ).rsplit(".", 1)[-1]
                other = {"ChartSheet": "grafico", "MacroSheet": "macro", "DialogSheet": "dialogo"}.get(kind, kind)
                sheets.append(Sheet(meta.name, meta.visible != calamine.SheetVisibleEnum.Visible, 0, 0, [],
                                    other=other))
                continue
            try:
                raw = workbook.get_sheet_by_name(meta.name)
                if raw.start is None:
                    top, left, rows = 0, 0, []
                else:
                    (top, left), rows = raw.start, raw.to_python(skip_empty_area=True)
                merges = ods_merges.get(meta.name, []) if suffix == ".ods" else list(raw.merged_cell_ranges or [])
            except calamine.CalamineError as e:
                warnings.append(f"foglio {meta.name!r} non leggibile: {type(e).__name__}: {e}"[:300])
                continue
            if suffix != ".ods":
                merges = [(r0, c0, r1, c1) for (r0, c0), (r1, c1) in merges]
            sheets.append(Sheet(meta.name, meta.visible != calamine.SheetVisibleEnum.Visible, top, left, rows, merges))
            if missing.get(meta.name):
                warnings.append(f"foglio {meta.name!r}: {missing[meta.name]} formule senza valore salvato, "
                                "lasciate vuote")
    finally:
        workbook.close()
    return Workbook(sheets, warnings)


def read_with_openpyxl(path: Path, missing: dict[str, int], warnings: list[str]) -> list[Sheet]:
    """Riserva per i .xlsx che calamine rifiuta.

    openpyxl in sola lettura non legge le tabelle pivot né i disegni (in modo completo un file
    con una cache pivot da 10 MB richiede un minuto) ma non vede le celle unite: quelle le
    prendiamo dall'XML dei fogli.
    """
    import warnings as python_warnings

    import openpyxl
    merges = read_xlsx_merges(path)
    sheets = []
    with python_warnings.catch_warnings():
        python_warnings.simplefilter("ignore")          # intestazioni di stampa, nomi definiti...
        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            for ws in book.worksheets:
                sheets.append(_openpyxl_sheet(ws, merges.get(ws.title, [])))
                if missing.get(ws.title):
                    warnings.append(f"foglio {ws.title!r}: {missing[ws.title]} formule senza valore salvato, "
                                    "lasciate vuote")
        finally:
            book.close()
    return sheets


def _openpyxl_sheet(ws, merges: list[Merge]) -> Sheet:
    ws.reset_dimensions()               # le dimensioni dichiarate possono essere 65.536 righe vuote
    cells = {(c.row - 1, c.column - 1): c.value for row in ws.iter_rows() for c in row
             if getattr(c, "value", None) not in (None, "")}
    top = min((r for r, _ in cells), default=0)
    left = min((c for _, c in cells), default=0)
    rows: list[list[Any]] = [[] for _ in range(max((r for r, _ in cells), default=top - 1) - top + 1)]
    for (r, c), v in sorted(cells.items()):
        row = rows[r - top]
        row.extend([""] * (c - left - len(row)))
        row.append(v)
    return Sheet(ws.title, ws.sheet_state != "visible", top, left, rows, merges)


def _xlsx_sheet_parts(z: zipfile.ZipFile) -> dict[str, str]:
    """Nome del foglio -> percorso del suo XML dentro lo zip."""
    names = set(z.namelist())
    workbook = z.read("xl/workbook.xml")
    rels = z.read("xl/_rels/workbook.xml.rels") if "xl/_rels/workbook.xml.rels" in names else b""
    targets = {i: t for i, t in _XLSX_REL.findall(rels)} | {i: t for t, i in _XLSX_REL_REVERSED.findall(rels)}
    parts = {}
    for name, rid in _XLSX_SHEET.findall(workbook):
        target = targets.get(rid, b"").decode()
        part = target.lstrip("/") if target.startswith("/") else f"xl/{target}"
        if part in names:
            parts[_unescape(name)] = part
    return parts


def _cell_ref(ref: str) -> tuple[int, int]:
    m = _A1.fullmatch(ref.replace("$", ""))
    if not m:
        raise ValueError(ref)
    col = 0
    for ch in m.group(1).upper():
        col = col * 26 + ord(ch) - 64
    return int(m.group(2)) - 1, col - 1


def read_xlsx_merges(path: Path) -> dict[str, list[Merge]]:
    merges: dict[str, list[Merge]] = {}
    with zipfile.ZipFile(path) as z:
        for name, part in _xlsx_sheet_parts(z).items():
            found = []
            with z.open(part) as f:
                tail = b""
                while block := f.read(_BLOCK):
                    data = tail + block
                    cut = data.rfind(b">") + 1          # un elemento non resta mai a metà
                    data, tail = data[:cut], data[cut:]
                    for ref in _XLSX_MERGE.findall(data):
                        first, _, last = ref.decode().partition(":")
                        try:
                            found.append((*_cell_ref(first), *_cell_ref(last or first)))
                        except ValueError:
                            pass
            merges[name] = sorted(set(found))
    return merges


def read_ods_merges(path: Path) -> dict[str, list[Merge]]:
    """Celle unite di ogni foglio di un .ods, lette dal content.xml senza caricarlo tutto in memoria.

    Le righe e le celle possono essere ripetute (number-rows-repeated, number-columns-repeated):
    è così che un .ods descrive in poco spazio migliaia di righe vuote.
    """
    merges: dict[str, list[Merge]] = {}
    current: list[Merge] | None = None
    row = col = 0
    with zipfile.ZipFile(path) as z, z.open("content.xml") as f:
        for event, elem in etree.iterparse(f, events=("start", "end"), huge_tree=True):
            tag = elem.tag
            if event == "start":
                if tag == f"{_T}table":
                    current = merges.setdefault(elem.get(f"{_T}name", ""), [])
                    row = 0
                elif tag == f"{_T}table-row":
                    col = 0
                elif tag in _ODS_CELLS and current is not None:
                    spans = int(elem.get(f"{_T}number-rows-spanned", 1)), int(elem.get(f"{_T}number-columns-spanned", 1))
                    if tag == _ODS_CELLS[0] and spans != (1, 1):
                        current.append((row, col, row + spans[0] - 1, col + spans[1] - 1))
                    col += int(elem.get(f"{_T}number-columns-repeated", 1))
            elif tag == f"{_T}table-row":
                row += int(elem.get(f"{_T}number-rows-repeated", 1))
                elem.clear()
            elif tag == f"{_T}table":
                current = None
                elem.clear()
    return merges


def count_formulas_without_value(path: Path) -> dict[str, int]:
    """Per ogni foglio di un .xlsx, quante celle hanno una formula ma nessun valore salvato.

    Succede con i file scritti da programmi che non calcolano le formule (openpyxl, molti
    esportatori): Excel le calcola all'apertura, noi no.
    """
    with zipfile.ZipFile(path) as z:
        return {name: _count_in_part(z, part) for name, part in _xlsx_sheet_parts(z).items()}


def _count_in_part(z: zipfile.ZipFile, part: str) -> int:
    """Legge il foglio a blocchi: un foglio grande può superare il gigabyte una volta decompresso."""
    count, tail = 0, b""
    with z.open(part) as f:
        while block := f.read(_BLOCK):
            data = tail + block
            cut = data.rfind(b"</c>")           # una cella con formula finisce sempre con </c>
            if cut < 0:
                tail = data
                continue
            ready, tail = data[: cut + 4], data[cut + 4:]
            count += _formulas_without_value(ready)
    return count + _formulas_without_value(tail)


def _formulas_without_value(xml: bytes) -> int:
    if b"<f" not in xml:
        return 0
    return sum(1 for m in _XLSX_CELL.finditer(xml)
               if m.group(1) and b"<f" in m.group(1) and not re.search(rb"<v>[^<]", m.group(1)))


def _unescape(raw: bytes) -> str:
    text = raw.decode("utf-8", "replace")
    for entity, char in (("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&apos;", "'"), ("&amp;", "&")):
        text = text.replace(entity, char)
    return text
