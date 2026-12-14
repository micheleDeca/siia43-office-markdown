"""Metriche per i fogli di calcolo: un valore conta se sta nella riga giusta, sotto l'intestazione giusta.

Per un documento conta il testo; per un foglio conta sapere a quale colonna appartiene ogni
numero. "37" da solo non serve: serve "Totale = 37 per Puglia". Le metriche:

- cells: richiamo delle celle; una cella del riferimento è ritrovata se nell'uscita lo stesso
  valore sta nella stessa riga della tabella e sotto un'intestazione uguale. Se nel riferimento la
  tabella non ha intestazione (colonne A, B, C...), conta la posizione della colonna.
- headers: richiamo dei nomi di colonna (composti compresi: "Q1 · Gen").
- values: richiamo dei valori, ovunque stiano. Dice quanto contenuto resta, anche a struttura persa.
- tables: numero di tabelle, min/max tra riferimento e uscita (1 se coincide).
- sheets: F1 sui nomi dei fogli (i titoli del livello più alto, che sia # o ##).
- teds: TEDS medio sulle prime righe delle tabelle abbinate (vedi eval/documents/metrics.py).

Le tabelle divise in parti con l'intestazione ripetuta si ricuciono prima di confrontarle. I
valori si normalizzano: 10 e 10.0 sono uguali, come 2026-03-01 e 2026-03-01 00:00:00, e "nan"
(così pandas scrive le celle vuote) è vuoto.
"""
import math
import re
from collections import Counter
from dataclasses import dataclass

from siia43.eval.documents.metrics import parse, teds

METRICS = ("cells", "headers", "values", "tables", "sheets", "teds")
_LETTERS = re.compile(r"[a-z]{1,3}")
_UNNAMED = re.compile(r"unnamed: ?\d+(_level_\d+)?")
_MIDNIGHT = re.compile(r"(\d{4}-\d{2}-\d{2})[ t]00:00(:00)?")
_TEDS_ROWS = 30
_TEDS_COLS = 10      # TEDS costa come il cubo delle celle: 256 colonne × 30 righe sarebbero ore per tabella
_OFFSETS = 6                       # righe di scarto cercate tra riferimento e uscita


def norm(text: str) -> str:
    text = " ".join(text.replace("\\|", "|").split()).casefold()
    if text in ("nan", "none", "null", "nat"):
        return ""
    if m := _MIDNIGHT.fullmatch(text):
        return m.group(1)
    try:
        number = float(text.replace(",", "")) if re.fullmatch(r"[-+]?[\d,]*\.?\d+(e[-+]?\d+)?", text) else None
    except ValueError:
        number = None
    if number is not None and math.isfinite(number):
        return format(number, ".10g")
    return text


@dataclass
class LogicalTable:
    header: list[str]
    rows: list[list[str]]

    @property
    def positional(self) -> bool:
        """Senza intestazione vera: colonne chiamate A, B, C o vuote."""
        return all(not h or _LETTERS.fullmatch(h) or _UNNAMED.fullmatch(h) for h in self.header)


def _sections(markdown: str) -> list[str]:
    """Il Markdown diviso ai titoli del livello più alto presente: un pezzo per foglio."""
    levels = [len(m.group(1)) for m in re.finditer(r"^(#{1,6}) ", markdown, re.M)]
    if not levels:
        return [markdown]
    return re.split(rf"^(?={'#' * min(levels)} )", markdown, flags=re.M)


def tables(markdown: str) -> list[LogicalTable]:
    """Tabelle dell'uscita, normalizzate, con le parti consecutive della stessa tabella ricucite.

    Si ricuce solo dentro lo stesso foglio: due fogli con la stessa intestazione restano due tabelle."""
    out: list[LogicalTable] = []
    for section in _sections(markdown):
        last = None
        for raw in parse(section).tables:
            if not raw:
                continue
            header = [norm(h) for h in raw[0]]
            header = ["" if _UNNAMED.fullmatch(h) else h for h in header]
            rows = [[norm(c) for c in row] for row in raw[1:]]
            if last is not None and last.header == header:
                last.rows.extend(rows)          # parte successiva: intestazione ripetuta
            else:
                last = LogicalTable(header, rows)
                out.append(last)
    return out


def _values(table: LogicalTable) -> Counter:
    return Counter(v for row in table.rows for v in row if v)


def _column_map(ref: LogicalTable, got: LogicalTable) -> list[list[int]]:
    """Per ogni colonna del riferimento, le colonne dell'uscita che possono corrispondere."""
    if ref.positional:
        return [[j] for j in range(len(ref.header))]
    candidates = []
    for h in ref.header:
        candidates.append([k for k, g in enumerate(got.header) if g == h] if h else [])
    return candidates


def _cell_hits(ref: LogicalTable, got: LogicalTable) -> tuple[int, int]:
    """(celle ritrovate, celle piene del riferimento), al miglior allineamento di righe e colonne."""
    total = sum(1 for row in ref.rows for v in row if v)
    if not total or not got.rows:
        return 0, total
    columns = _column_map(ref, got)
    col_shifts = range(-len(ref.header), len(got.header) + 1) if ref.positional else (0,)

    def hits(row_shift: int, col_shift: int, rows: range) -> int:
        n = 0
        for i in rows:
            k = i + row_shift
            if not 0 <= k < len(got.rows):
                continue
            out_row = got.rows[k]
            for j, value in enumerate(ref.rows[i]):
                if value and any(0 <= c + col_shift < len(out_row) and out_row[c + col_shift] == value
                                 for c in columns[j]):
                    n += 1
        return n

    probe = range(min(len(ref.rows), 50))
    best = max(((r, c) for r in range(-_OFFSETS, _OFFSETS + 1) for c in col_shifts),
               key=lambda rc: (hits(rc[0], rc[1], probe), -abs(rc[0]) - abs(rc[1])))
    return hits(*best, range(len(ref.rows))), total


def _match(ref: list[LogicalTable], got: list[LogicalTable]) -> list[LogicalTable | None]:
    """Per ogni tabella del riferimento, la tabella dell'uscita con più valori in comune.

    Un'uscita può servire più tabelle del riferimento: chi mette tutto il foglio in una tabella sola
    conserva i valori, ma non le intestazioni.
    """
    bags = [_values(g) for g in got]
    sizes = [sum(b.values()) for b in bags]
    matched = []
    for table in ref:
        bag = _values(table)
        size = sum(bag.values())
        # a parità di valori in comune (tabelle simili, molti zeri) vince quella con la stessa
        # intestazione e poi quella di dimensione più vicina, non sempre la prima
        keys = [(sum((bag & other).values()), got[k].header == table.header, -abs(sizes[k] - size))
                for k, other in enumerate(bags)]
        best = max(range(len(got)), key=keys.__getitem__, default=None)
        matched.append(got[best] if best is not None and (keys[best][0] > 0 or keys[best][1]) else None)
    return matched


def _crop(table: LogicalTable) -> list[list[str]]:
    """L'angolo in alto a sinistra su cui si calcola TEDS: intestazione e prime righe, prime colonne."""
    return [row[:_TEDS_COLS] for row in [table.header, *table.rows[:_TEDS_ROWS]]]


def _sheets(markdown: str) -> list[str]:
    """Nomi dei fogli: i titoli del livello più alto presente (## per noi, # per altri)."""
    headings = parse(markdown).headings
    top = min((level for level, _ in headings), default=0)
    return [norm(text) for level, text in headings if level == top]


def score(reference: str, markdown: str) -> dict[str, float | None]:
    ref, got = tables(reference), tables(markdown)
    matched = _match(ref, got)
    found = total = 0
    headers_found = headers_total = 0
    for table, other in zip(ref, matched):
        hits, n = _cell_hits(table, other) if other else (0, sum(1 for row in table.rows for v in row if v))
        found, total = found + hits, total + n
        if not table.positional:
            names = [h for h in table.header if h]
            headers_total += len(names)
            if other:
                available = Counter(other.header)
                for h in names:
                    if available[h] > 0:
                        available[h] -= 1
                        headers_found += 1

    ref_values = sum((_values(t) for t in ref), Counter())
    text = Counter(norm(c) for t in parse(markdown).tables for row in t for c in row) + \
        Counter(norm(line) for line in parse(markdown).text)
    values = sum(min(n, text[v]) for v, n in ref_values.items()) / sum(ref_values.values()) if ref_values else None

    pairs = [(t, o) for t, o in zip(ref, matched) if o]
    teds_score = (sum(teds(_crop(t), _crop(o)) for t, o in pairs)
                  / len(ref)) if ref else None

    ref_sheets, got_sheets = _sheets(reference), _sheets(markdown)
    common = sum((Counter(ref_sheets) & Counter(got_sheets)).values())
    return {
        "cells": found / total if total else None,
        "headers": headers_found / headers_total if headers_total else None,
        "values": values,
        "tables": min(len(ref), len(got)) / max(len(ref), len(got)) if ref or got else None,
        "sheets": 2 * common / (len(ref_sheets) + len(got_sheets)) if ref_sheets or got_sheets else None,
        "teds": teds_score,
    }
