"""Ricuce gli elenchi dei file OpenDocument prima della conversione.

LibreOffice spesso scrive ogni voce come un elenco a sé: la terza voce di secondo livello diventa
un nuovo <text:list> con dentro una voce vuota, con dentro un <text:list>, con dentro la voce.
A video non si nota, ma Docling e Pandoc vedono tanti elenchi e perdono livelli e numerazione.
Qui gli elenchi vicini che ne formano uno solo tornano un elenco solo.
"""
import io
import zipfile
from pathlib import Path

from lxml import etree

_TEXT = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
_LIST, _ITEM, _HEADER = _TEXT + "list", _TEXT + "list-item", _TEXT + "list-header"


def _inner_list(item):
    """L'elenco contenuto in una voce vuota, quella che serve solo a scendere di un livello."""
    children = [c for c in item if isinstance(c.tag, str)]
    return children[0] if len(children) == 1 and children[0].tag == _LIST else None


def _continues(previous, current, slides: bool) -> bool:
    if previous is None or previous.tag != _LIST or len(previous) == 0 or len(current) == 0:
        return False
    if slides:                           # dentro un riquadro le voci formano un solo schema
        return True
    if current.get(_TEXT + "continue-numbering") == "true" or current.get(_TEXT + "continue-list"):
        return True
    same_style = previous.get(_TEXT + "style-name") == current.get(_TEXT + "style-name")
    return same_style and _inner_list(current[0]) is not None


def _merge(target, source) -> None:
    """Aggiunge in fondo a target le voci di source, ognuna al suo livello."""
    for item in list(source):
        inner = _inner_list(item) if item.tag in (_ITEM, _HEADER) else None
        if inner is None or len(target) == 0:
            target.append(item)
            continue
        last = target[-1]
        if len(last) and last[-1].tag == _LIST:
            _merge(last[-1], inner)
        else:
            last.append(inner)


def join_lists(root, slides: bool) -> int:
    """Modifica l'albero di content.xml. Restituisce quanti elenchi ha ricucito."""
    joined = 0
    for current in list(root.iter(_LIST)):
        parent = current.getparent()
        if parent is None or parent.tag in (_ITEM, _HEADER):
            continue                     # i livelli interni li sistema _merge
        previous = current.getprevious()
        if _continues(previous, current, slides):
            _merge(previous, current)
            previous.tail = current.tail
            parent.remove(current)
            joined += 1
    return joined


def read_with_joined_lists(path: Path) -> bytes:
    """Contenuto del file .odt o .odp, con gli elenchi ricuciti se serve."""
    data = path.read_bytes()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        content = z.read("content.xml")
        if content.count(b"<text:list ") + content.count(b"<text:list>") < 2:
            return data
        root = etree.fromstring(content, etree.XMLParser(resolve_entities=False, huge_tree=True))
        if not join_lists(root, slides=path.suffix.lower() == ".odp"):
            return data
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as new:
            for info in z.infolist():
                new.writestr(info.filename, etree.tostring(root, encoding="UTF-8", xml_declaration=True)
                             if info.filename == "content.xml" else z.read(info))
    return out.getvalue()
