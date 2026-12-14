"""Valori delle celle: come diventano testo, e coordinate nel formato di Excel (A1, B2...)."""
import datetime as dt
import math
from typing import Any


def is_empty(value: Any) -> bool:
    """Vuota anche se contiene solo spazi: a vederla è vuota, e spesso serve solo a "pulire" la cella."""
    return value is None or value == "" or (isinstance(value, str) and not value.strip())


def fmt(value: Any) -> str:
    """Il valore come lo leggerebbe una persona: interi senza ".0", date ISO, 15 cifre significative.

    Le 15 cifre sono quelle che mostra Excel: 0.1 + 0.2 resta 0.3, non 0.30000000000000004.
    """
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, float):
        if math.isnan(value):
            return ""
        if value.is_integer() and abs(value) < 1e15:
            return str(int(value))
        return format(value, ".15g")
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, dt.datetime):
        if value.time() == dt.time(0):
            return value.date().isoformat()
        return value.isoformat(sep=" ", timespec="seconds" if value.second or value.microsecond else "minutes")
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, dt.time):
        return value.isoformat(timespec="seconds" if value.second or value.microsecond else "minutes")
    if isinstance(value, dt.timedelta):
        seconds = round(value.total_seconds())
        sign, seconds = ("-", -seconds) if seconds < 0 else ("", seconds)
        return f"{sign}{seconds // 3600}:{seconds % 3600 // 60:02}:{seconds % 60:02}"
    return "" if value is None else str(value).strip()


def kind_of(value: Any) -> str:
    """Tipo grossolano della cella: s testo, n numero, d data o ora, b vero/falso, "" vuota."""
    if is_empty(value):
        return ""
    if isinstance(value, str):
        return "s"
    if isinstance(value, bool):
        return "b"
    if isinstance(value, (int, float)):
        return "n"
    return "d"


def is_year(value: Any) -> bool:
    """Intestazioni come 2024, 2025 sono spesso numeri: vanno riconosciute come etichette."""
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and float(value).is_integer() and 1900 <= value <= 2100)


def is_label(value: Any) -> bool:
    """Può fare da intestazione di colonna: un testo, un anno o una data (i mesi di un rendiconto)."""
    if isinstance(value, str):
        return bool(value.strip())
    return is_year(value) or isinstance(value, (dt.date, dt.time))


def column_letter(col: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA."""
    letters = ""
    col += 1
    while col:
        col, rest = divmod(col - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def a1(row: int, col: int) -> str:
    return f"{column_letter(col)}{row + 1}"
