"""Controlli sull'output: un Markdown vuoto o troppo corto fa provare il tool di riserva."""
import html
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

# Testo visibile nei formati che sono archivi di XML. Le espressioni regolari sui byte sono
# molto più veloci di un parser e qui basta una stima.
_DOCX_SKIP = re.compile(rb"<mc:Fallback\b.*?</mc:Fallback>", re.S)   # doppione delle caselle di testo
_DOCX_TEXT = re.compile(rb"<w:t(?:\s[^>]*)?>([^<]*)</w:t>")
_PPTX_TEXT = re.compile(rb"<a:t(?:\s[^>]*)?>([^<]*)</a:t>")
_ODF_SKIP = re.compile(
    rb"<(text:tracked-changes|office:annotation|presentation:notes|office:automatic-styles)\b.*?</\1>", re.S)
_TAG = re.compile(rb"<[^>]*>")
_SLIDE = re.compile(r"ppt/slides/slide\d+\.xml")

_MD_COMMENT = re.compile(r"<!--.*?-->", re.S)
_MD_TAG = re.compile(r"</?[a-zA-Z][^>]*>")
_MD_LINK = re.compile(r"\]\([^)\s]*\)")


@dataclass(frozen=True)
class Check:
    ok: bool
    ratio: float | None      # testo in uscita / testo in ingresso, None se non stimabile
    problem: str | None = None


def _visible(text: str) -> int:
    """Conta lettere e cifre: spazi, punteggiatura e marcatura non contano."""
    return sum(map(str.isalnum, text))


def source_chars(path: Path, kind: str) -> int | None:
    """Lettere e cifre nel documento di partenza; None se per quel formato non sappiamo stimarle."""
    if kind not in ("docx", "pptx", "odt", "odp"):
        return None
    with zipfile.ZipFile(path) as z:
        if kind == "docx":
            # la parte principale non si chiama sempre word/document.xml
            names = [n for n in z.namelist() if re.fullmatch(r"word/document\d*\.xml", n)]
            chunks = [t for n in names for t in _DOCX_TEXT.findall(_DOCX_SKIP.sub(b"", z.read(n)))]
        elif kind == "pptx":
            chunks = [t for n in z.namelist() if _SLIDE.fullmatch(n) for t in _PPTX_TEXT.findall(z.read(n))]
        else:
            chunks = [_TAG.sub(b" ", _ODF_SKIP.sub(b"", z.read("content.xml")))]
    return _visible(html.unescape(b" ".join(chunks).decode("utf-8", "replace")))


def markdown_chars(markdown: str) -> int:
    text = _MD_LINK.sub("]", _MD_TAG.sub(" ", _MD_COMMENT.sub(" ", markdown)))
    return _visible(html.unescape(text))


def check_output(markdown: str, expected_chars: int | None, min_ratio: float) -> Check:
    found = markdown_chars(markdown)
    if expected_chars == 0:
        return Check(True, None)            # documento senza testo (solo immagini): vuoto è giusto
    if found == 0:
        return Check(False, 0.0, "output vuoto")
    if expected_chars is None:
        return Check(True, None)
    ratio = found / expected_chars
    if ratio < min_ratio:
        return Check(False, ratio, f"solo il {ratio:.0%} del testo originale")
    return Check(True, ratio)
