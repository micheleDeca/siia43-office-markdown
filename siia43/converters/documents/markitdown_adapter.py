"""MarkItDown: più semplice degli altri, ci serve come riserva."""
import re
from importlib.metadata import version
from pathlib import Path

import mammoth
from lxml import html as lxml_html
from markitdown import MarkItDown
from markitdown.converters import HtmlConverter

from siia43.contracts import Result
from siia43.converters.documents.postprocess import finish
from siia43.converters.documents.tables import Mode, cells_from_html, render

# mammoth non riconosce il titolo: gli diamo il livello 1 e spostiamo gli altri
_STYLES = "\n".join(
    ["p[style-name='Title'] => h1:fresh", "p[style-name='Subtitle'] => p:fresh"]
    + [f"p[style-name='{name} {n}'] => h{n + 1}:fresh" for name in ("heading", "Heading") for n in range(1, 6)])
_SLIDE = re.compile(r"<!-- Slide number: (\d+) -->")
_NOTES = re.compile(r"^### Notes:\n(.*?)(?=\n*<!-- slide \d+ -->|\Z)", re.S | re.M)


class MarkItDownConverter:
    name = "markitdown"

    def __init__(self, tables: Mode = "flat"):
        self._markitdown = MarkItDown(enable_plugins=False)
        self._html = HtmlConverter()
        self._tables: Mode = tables
        self._tool = f"markitdown {version('markitdown')}"

    def convert(self, path: Path) -> Result:
        suffix = path.suffix.lower()
        warnings: list[str] = []
        if suffix == ".docx":
            markdown, warnings = self._docx(path)
        else:
            markdown = self._markitdown.convert(str(path)).text_content
        if suffix == ".pptx":
            markdown = _NOTES.sub(self._quote_notes, _SLIDE.sub(r"<!-- slide \1 -->\n", markdown))
        return Result(finish(markdown, headings_from_bold=suffix != ".pptx"), self._tool, warnings)

    def _docx(self, path: Path) -> tuple[str, list[str]]:
        """Come fa MarkItDown (mammoth, poi markdownify), ma con le tabelle passate al nostro modello."""
        with open(path, "rb") as f:
            result = mammoth.convert_to_html(f, style_map=_STYLES, convert_image=mammoth.images.img_element(
                lambda image: {"src": "", "alt": image.alt_text or ""}))
        warnings = [m.message for m in result.messages if m.type != "warning"][:20]
        if not result.value.strip():
            return "", warnings
        root = lxml_html.fragment_fromstring(result.value, create_parent="div")
        tables: dict[str, str] = {}
        for table in root.xpath(".//table[not(ancestor::table)]"):
            token = f"TABELLA{len(tables)}SIIA"
            tables[token] = render(*self._args(table))
            mark = lxml_html.Element("p")
            mark.text, mark.tail = token, table.tail
            table.getparent().replace(table, mark)
        markdown = self._html.convert_string(lxml_html.tostring(root, encoding="unicode")).text_content
        markdown = re.sub(r"!\[(.*?)\]\([^)]*\)", lambda m: f"<!-- image: {m[1]} -->" if m[1] else "<!-- image -->", markdown)
        return re.sub(r"TABELLA\d+SIIA", lambda m: tables.get(m[0], m[0]), markdown), warnings

    def _args(self, table):
        cells, header = cells_from_html(table)
        return cells, self._tables, header

    @staticmethod
    def _quote_notes(match: re.Match) -> str:
        text = match[1].strip()
        return "\n".join(f"> {line}".rstrip() for line in f"**Note:** {text}".split("\n")) if text else ""
