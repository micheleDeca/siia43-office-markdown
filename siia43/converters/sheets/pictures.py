"""Le immagini posate sui fogli di calcolo: i byte originali e la riga a cui sono ancorate.

calamine legge solo le celle, quindi le immagini si prendono dal file:
- .xlsx: i disegni del foglio (xl/drawings) dicono dove sta ogni immagine e quale file di xl/media è;
- .ods: content.xml, con i file in Pictures/;
- .xls: i record MSODRAWING di Excel 97-2003. Le immagini stanno tutte insieme nella parte globale, e ogni
  foglio le richiama per numero.
Si prendono le immagini inserite nel foglio. Restano fuori i grafici (non hanno byte: i loro numeri sono già
nelle celle), le anteprime degli oggetti incorporati, gli sfondi e le immagini di intestazione e piè di pagina.
"""
import re
import struct
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path

from lxml import etree

from siia43.contracts import Picture
from siia43.converters.documents import images

_MAX_PER_SHEET = 1000
_FILE_PATH = re.compile(r"^\s*(?:[A-Za-z]:\\|\\\\|file:|https?://)", re.I)      # Excel ci mette da dove viene il file
_XLINK = "{http://www.w3.org/1999/xlink}href"
_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)


@dataclass
class Placed:
    row: int                    # riga dell'angolo in alto a sinistra, da 0
    alt: str                    # testo alternativo scritto da chi ha fatto il foglio
    picture: Picture


def read_pictures(path: Path, parts: dict[str, str] | None = None) -> dict[str, list[Placed]]:
    """Nome del foglio -> immagini, in ordine di riga. Ogni immagine compare una volta sola per foglio.

    parts: nome del foglio -> percorso del suo XML (reader._xlsx_sheet_parts), solo per i .xlsx.
    """
    suffix = path.suffix.lower()
    found: dict[str, list[tuple[int, str, bytes]]] = {}
    if suffix in (".xlsx", ".xlsm"):
        found = _xlsx(path, parts or {})
    elif suffix == ".ods":
        found = _ods(path)
    elif suffix == ".xls":
        found = _xls(path)
    out: dict[str, list[Placed]] = {}
    known: dict[bytes, Picture | None] = {}              # lo stesso logo su venti fogli si guarda una volta
    for sheet, items in found.items():
        placed, seen = [], set()
        for row, alt, data in sorted(items, key=lambda i: i[0])[:_MAX_PER_SHEET]:
            if data not in known:
                known[data] = images.picture(data)
            pic = known[data]
            if pic is not None and pic.sha256 and pic.sha256 not in seen:       # niente decorative
                seen.add(pic.sha256)
                placed.append(Placed(row, "" if _FILE_PATH.match(alt) else alt.strip(), pic))
        if placed:
            out[sheet] = placed
    return out


# --- .xlsx ---

def _name(element) -> str:
    return etree.QName(element).localname if isinstance(element.tag, str) else ""


def _relations(z: zipfile.ZipFile, part: str) -> dict[str, tuple[str, str]]:
    """Id -> (tipo, percorso nello zip) delle relazioni interne di una parte."""
    folder, _, name = part.rpartition("/")
    try:
        root = etree.fromstring(z.read(f"{folder}/_rels/{name}.rels"), _PARSER)
    except (KeyError, etree.XMLSyntaxError):
        return {}
    out = {}
    for rel in root:
        target = rel.get("Target") if isinstance(rel.tag, str) else None
        if not target or rel.get("TargetMode") == "External":
            continue
        steps = [] if target.startswith("/") else folder.split("/")
        for step in target.split("/"):
            if step == "..":
                del steps[-1:]
            elif step not in ("", "."):
                steps.append(step)
        out[rel.get("Id")] = (rel.get("Type", "").rsplit("/", 1)[-1], "/".join(steps))
    return out


def _attribute(element, name: str) -> str | None:
    return next((v for k, v in element.attrib.items() if etree.QName(k).localname == name), None)


def _xlsx(path: Path, parts: dict[str, str]) -> dict[str, list[tuple[int, str, bytes]]]:
    out: dict[str, list] = {}
    with zipfile.ZipFile(path) as z:
        sizes = {i.filename: i.file_size for i in z.infolist()}
        if not any(n.startswith("xl/drawings/") and n.endswith(".xml") for n in sizes):
            return {}
        cache: dict[str, bytes] = {}
        for sheet, part in parts.items():
            for kind, drawing in _relations(z, part).values():
                if kind != "drawing" or drawing not in sizes:
                    continue
                media = _relations(z, drawing)
                try:
                    root = etree.fromstring(z.read(drawing), _PARSER)
                except etree.XMLSyntaxError:
                    continue
                for anchor in root:
                    for pic in (e for e in anchor.iter() if _name(e) == "pic"):
                        blip = next((e for e in pic.iter() if _name(e) == "blip"), None)
                        _, target = media.get(_attribute(blip, "embed") if blip is not None else None, ("", ""))
                        if target not in sizes or sizes[target] > images.MAX_BYTES:
                            continue
                        if target not in cache:
                            cache[target] = z.read(target)
                        props = next((e for e in pic.iter() if _name(e) == "cNvPr"), None)
                        start = next((e for e in anchor if _name(e) == "from"), None)
                        row = next((e.text for e in start if _name(e) == "row"), "0") if start is not None else "0"
                        out.setdefault(sheet, []).append(
                            (int(row or 0), (props.get("descr") or "") if props is not None else "", cache[target]))
    return out


# --- .ods ---

_ODF = "{urn:oasis:names:tc:opendocument:xmlns:%s:1.0}"
_TABLE, _DRAW, _SVG = _ODF % "table", _ODF % "drawing", _ODF % "svg-compatible"


def _ods(path: Path) -> dict[str, list[tuple[int, str, bytes]]]:
    out: dict[str, list] = {}
    with zipfile.ZipFile(path) as z:
        sizes = {i.filename: i.file_size for i in z.infolist()}
        if not any(n.startswith("Pictures/") for n in sizes):
            return {}
        cache: dict[str, bytes] = {}
        sheet, row, depth = None, 0, 0
        with z.open("content.xml") as f:
            for event, e in etree.iterparse(f, events=("start", "end"), huge_tree=True, resolve_entities=False):
                tag = e.tag
                if event == "start":
                    if tag == f"{_TABLE}table":
                        depth += 1                          # una tabella dentro un grafico non è un foglio
                        if depth == 1:
                            sheet, row = e.get(f"{_TABLE}name", ""), 0
                    continue
                if tag == f"{_DRAW}frame" and sheet is not None:
                    for image in e.findall(f"{_DRAW}image"):       # la stessa immagine in più formati: il primo buono
                        name = (image.get(_XLINK) or "").removeprefix("./")
                        if not name.startswith("Pictures/") or sizes.get(name, images.MAX_BYTES + 1) > images.MAX_BYTES:
                            continue
                        data = cache.setdefault(name, z.read(name)) if name not in cache else cache[name]
                        if images.sniff(data) is None:
                            continue
                        alt = e.findtext(f"{_SVG}desc") or e.findtext(f"{_SVG}title") or ""
                        out.setdefault(sheet, []).append((row, alt, data))
                        break
                elif tag == f"{_TABLE}table-row" and depth == 1:
                    row += int(e.get(f"{_TABLE}number-rows-repeated", 1))
                    e.clear()
                elif tag == f"{_TABLE}table":
                    depth -= 1
                    if depth == 0:
                        sheet = None
                        e.clear()
    return out


# --- .xls ---

_BOF, _EOF, _SHEET, _CONTINUE, _GROUP, _DRAWING, _FILEPASS = 0x809, 0x0A, 0x85, 0x3C, 0xEB, 0xEC, 0x2F
_BSE, _SHAPE, _OPTIONS, _ANCHOR = 0xF007, 0xF004, 0xF00B, 0xF010
_METAFILES, _BITMAPS, _DIB = (0xF01A, 0xF01B), (0xF01D, 0xF01E, 0xF029, 0xF02A), 0xF01F
_PIB, _DESCRIPTION = 0x0104, 0x0381


def _xls(path: Path) -> dict[str, list[tuple[int, str, bytes]]]:
    import olefile
    with olefile.OleFileIO(str(path)) as ole:
        if not ole.exists("Workbook"):                    # Excel 5 e 95 tengono le immagini in un altro modo
            return {}
        book = ole.openstream("Workbook").read()
    group, sheets, current, last, depth = bytearray(), {}, None, None, 0
    drawings: dict[int, bytearray] = {}
    pos = 0
    while pos + 4 <= len(book):
        kind, size = struct.unpack_from("<HH", book, pos)
        data = book[pos + 4:pos + 4 + size]
        if kind == _FILEPASS:
            return {}
        if kind == _BOF:
            depth += 1
            if depth == 1:
                current = pos
        elif kind == _EOF:
            depth = max(0, depth - 1)
        elif kind == _SHEET and size > 8:
            offset, _, length, wide = struct.unpack_from("<IHBB", data)
            name = data[8:8 + length * 2].decode("utf-16-le", "replace") if wide & 1 else \
                data[8:8 + length].decode("latin-1")
            sheets[offset] = name
        elif kind == _GROUP or (kind == _CONTINUE and last == _GROUP):
            group += data
            kind = _GROUP
        elif depth == 1 and (kind == _DRAWING or (kind == _CONTINUE and last == _DRAWING)):
            drawings.setdefault(current, bytearray()).extend(data)
            kind = _DRAWING
        last = kind
        pos += 4 + size
    if not group or not drawings:
        return {}
    blips = [_blip(body) for kind, _, body in _records(bytes(group)) if kind == _BSE]
    out: dict[str, list] = {}
    for offset, data in drawings.items():
        if offset not in sheets:
            continue
        for kind, _, body in _records(bytes(data)):
            if kind != _SHAPE:
                continue
            index, alt, row = 0, "", 0
            for inner, instance, content in _records(body):
                if inner == _OPTIONS:
                    index, alt = _options(content, instance)
                elif inner == _ANCHOR and len(content) >= 18:
                    row = struct.unpack_from("<H", content, 6)[0]
            if 0 < index <= len(blips) and blips[index - 1]:
                out.setdefault(sheets[offset], []).append((row, alt, blips[index - 1]))
    return out


def _records(data: bytes, depth: int = 0):
    """I record di un flusso OfficeArt, contenitori compresi: (tipo, istanza, contenuto)."""
    pos = 0
    while pos + 8 <= len(data):
        head, kind, size = struct.unpack_from("<HHI", data, pos)
        body = data[pos + 8:pos + 8 + size]
        yield kind, head >> 4, body
        if head & 0xF == 0xF and kind != _BSE and depth < 16:
            yield from _records(body, depth + 1)
        pos += 8 + size


def _options(content: bytes, count: int) -> tuple[int, str]:
    """Il numero dell'immagine di una forma (0: nessuna) e la sua descrizione."""
    index, alt, extra = 0, "", count * 6
    for i in range(count):
        if i * 6 + 6 > len(content):
            break
        key, value = struct.unpack_from("<HI", content, i * 6)
        if key & 0x3FFF == _PIB and not key & 0x8000:
            index = value
        if key & 0x8000:                                  # il valore è la lunghezza, i dati stanno in fondo
            if key & 0x3FFF == _DESCRIPTION:
                alt = content[extra:extra + value].decode("utf-16-le", "replace").rstrip("\0")
            extra += value
    return index, alt


def _blip(bse: bytes) -> bytes:
    """I byte dell'immagine in una voce della parte globale; vuoto se manca o non sappiamo leggerla."""
    if len(bse) < 44:
        return b""
    start = 36 + bse[33]                                  # intestazione fissa, poi un nome facoltativo
    if start + 8 > len(bse):
        return b""
    head, kind, size = struct.unpack_from("<HHI", bse, start)
    body = bse[start + 8:start + 8 + size]
    body = body[32 if (head >> 4) & 1 else 16:]            # una o due impronte prima dei dati
    if kind in _METAFILES and len(body) > 34:
        if body[32] != 0:
            return body[34:]
        try:
            return zlib.decompressobj().decompress(body[34:], images.MAX_BYTES)
        except zlib.error:
            return b""
    if kind in _BITMAPS:
        return body[1:]
    if kind == _DIB and len(body) > 41:
        dib = body[1:]
        header, _, _, _, bits, compression, _, _, _, used = struct.unpack_from("<IiiHHIIiiI", dib)
        colours = used or (1 << bits if bits <= 8 else 0)
        offset = 14 + header + colours * 4 + (12 if compression == 3 and header == 40 else 0)
        return struct.pack("<2sIHHI", b"BM", 14 + len(dib), 0, 0, offset) + dib
    return b""
