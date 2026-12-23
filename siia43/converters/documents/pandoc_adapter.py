"""Pandoc: un processo esterno che resta acceso e converte un documento alla volta."""
import re
import subprocess
import zipfile
from pathlib import Path

import pypandoc
from lxml import etree

from siia43.contracts import Result
from siia43.converters.documents import images
from siia43.converters.documents.odf_lists import read_with_joined_lists
from siia43.converters.documents.postprocess import finish, mark_code, shift_headings
from siia43.converters.documents.tables import Mode, render_html_table

_FILTER = Path(__file__).with_name("pandoc.lua")
_SERVER = Path(__file__).with_name("pandoc_server.lua")
_FORMATS = {".docx": "docx", ".odt": "odt", ".pptx": "pptx", ".rtf": "rtf", ".html": "html", ".htm": "html"}
_ODF = {
    "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
    "style": "urn:oasis:names:tc:opendocument:xmlns:style:1.0",
    "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
}


class PandocError(RuntimeError):
    pass


def _odt_title(path: Path) -> str | None:
    """Testo del primo paragrafo, se è in stile Titolo: Pandoc lo scrive come testo normale."""
    with zipfile.ZipFile(path) as z:
        root = etree.fromstring(z.read("content.xml"), etree.XMLParser(resolve_entities=False, huge_tree=True))
    first = next((e for e in root.iterfind(".//office:text/*", _ODF)
                  if e.tag in (f"{{{_ODF['text']}}}p", f"{{{_ODF['text']}}}h") and "".join(e.itertext()).strip()), None)
    if first is None:
        return None
    style = first.get(f"{{{_ODF['text']}}}style-name")
    for s in root.iterfind(".//office:automatic-styles/style:style", _ODF):
        if s.get(f"{{{_ODF['style']}}}name") == style:
            style = s.get(f"{{{_ODF['style']}}}parent-style-name")
            break
    return " ".join("".join(first.itertext()).split()) if style == "Title" else None


def _restore_title(markdown: str, title: str) -> str:
    first, _, rest = markdown.lstrip("\n").partition("\n")
    plain = re.sub(r"[\\*_]", "", first)
    if plain.split() != re.sub(r"[\\*_]", "", title).split():
        return markdown
    return f"# {first}\n" + shift_headings(rest, 1)


def _replace_tables(markdown: str, mode: Mode) -> str:
    """Le tabelle che Pandoc lascia in HTML (celle unite, più paragrafi) passano dal nostro modello."""
    if "<table" not in markdown:
        return markdown
    out: list[str] = []
    block: list[str] = []
    depth = 0
    for line, code in mark_code(markdown.split("\n")):
        if not depth and (code or not line.lstrip().startswith("<table")):
            out.append(line)
            continue
        depth += line.count("<table") - line.count("</table>")
        block.append(line)
        if depth <= 0:
            indent = block[0][: len(block[0]) - len(block[0].lstrip())]
            rendered = render_html_table("\n".join(block), mode)
            out.extend(indent + row if row else row for row in rendered.split("\n"))
            block, depth = [], 0
    return "\n".join(out + block)


class PandocConverter:
    name = "pandoc"

    def __init__(self, tables: Mode = "flat"):
        self._pandoc = pypandoc.get_pandoc_path()
        self._process: subprocess.Popen | None = None        # si avvia al primo documento
        self._tables: Mode = tables
        self._tool = f"pandoc {pypandoc.get_pandoc_version()}"

    def convert(self, path: Path) -> Result:
        source = _FORMATS.get(path.suffix.lower())
        if source is None:
            raise PandocError(f"formato non supportato: {path.suffix}")
        data = read_with_joined_lists(path) if source == "odt" else path.read_bytes()
        text, warnings = self._ask(source, data)
        markdown, pictures = _pictures(_replace_tables(text, self._tables), path)
        if source == "odt" and (title := _odt_title(path)):
            markdown = _restore_title(markdown, title)
        markdown = finish(markdown, headings_from_bold=source != "pptx")
        return Result(markdown, self._tool, warnings, [p for p in pictures if p.sha256 in markdown])

    def _ask(self, source: str, data: bytes) -> tuple[str, list[str]]:
        if self._process is None or self._process.poll() is not None:
            self._process = subprocess.Popen([self._pandoc, "lua", str(_SERVER), str(_FILTER)],
                                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        stdin, stdout = self._process.stdin, self._process.stdout
        try:
            stdin.write(f"{source} {len(data)}\n".encode())
            stdin.write(data)
            stdin.flush()
            status, *sizes = stdout.readline().split()
            text, notes = (stdout.read(int(size)).decode("utf-8", "replace") for size in sizes)
        except (OSError, ValueError) as e:                   # risposta assente o a metà: il processo è morto
            self.close()
            raise PandocError(f"Pandoc si è interrotto: {e}") from e
        if status != b"ok":
            raise PandocError(text[-500:])
        return text, notes.splitlines()

    def close(self) -> None:
        if self._process:
            self._process.kill()
            self._process.communicate()
            self._process = None


_SRC = re.compile(r"<!-- siia43-src:(\S*) alt:(.*?) -->")


def _pictures(markdown: str, path: Path) -> tuple[str, list]:
    """I segnaposto del filtro Lua diventano quelli di images, con i byte letti dal pacchetto originale."""
    if "<!-- siia43-src:" not in markdown:
        return markdown, []
    collector = images.Collector()
    try:
        package = zipfile.ZipFile(path)
        names = set(package.namelist())
    except (OSError, zipfile.BadZipFile):
        package, names = None, set()

    def swap(m: re.Match) -> str:
        src, alt = m[1].replace("%20", " "), m[2].strip()
        data = None
        for name in (src, f"word/{src}", f"ppt/{src}"):
            if package is not None and name in names:
                data = package.read(name)
                break
        pic = collector.add(data)
        if pic is None:
            return f"<!-- image: {alt} -->" if alt else "<!-- image -->"
        return images.token(pic, alt)
    markdown = _SRC.sub(swap, markdown)
    if package is not None:
        package.close()
    return markdown, list(collector.images.values())
