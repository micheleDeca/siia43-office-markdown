"""Docling: legge tutti i formati Office moderni e OpenDocument senza avviare altri processi."""
import io
import logging
import re
from functools import cache
from importlib.metadata import version
from pathlib import Path

from docling.backend import msexcel_backend, mspowerpoint_backend, msword_backend, opendocument_backend
from docling.datamodel.base_models import DocumentStream, InputFormat
from docling.document_converter import DocumentConverter
from docling_core.transforms.serializer.base import SerializationResult
from docling_core.transforms.serializer.common import create_ser_result
from docling_core.transforms.serializer.markdown import (
    MarkdownDocSerializer,
    MarkdownParams,
    MarkdownTableSerializer,
    MarkdownTextSerializer,
)
from docling_core.types.doc.base import ImageRefMode, Size
from docling_core.types.doc.document import (
    ContentLayer,
    DoclingDocument,
    ImageRef,
    ListItem,
    RichTableCell,
    TableItem,
    TextItem,
)
from docling_core.types.doc.labels import DocItemLabel

from siia43.contracts import Result
from siia43.converters.documents import images
from siia43.converters.documents.odf_lists import read_with_joined_lists
from siia43.converters.documents.postprocess import finish
from siia43.converters.documents.tables import Cell, Mode, render

logging.getLogger("docling").setLevel(logging.ERROR)


class _NoPixels:
    """Al posto di ImageRef: l'immagine resta nel documento, ma senza i suoi pixel."""

    @staticmethod
    def from_pil(image, dpi):
        return None


# Docling ricodifica ogni immagine in PNG (il 90% del tempo, sulle presentazioni pesanti) e per ogni EMF
# o WMF avvia un LibreOffice nuovo. A noi servono i byte originali: li prendiamo dove Docling li legge dal
# pacchetto, li diamo a images.Collector e mettiamo nel documento un ImageRef con il segnaposto come uri.
# Grafici e SmartArt non hanno byte: restano <!-- image -->. Sono dettagli interni di Docling: la versione
# è fissata in requirements.txt e ci sono i test.
for _backend in (msword_backend, mspowerpoint_backend, msexcel_backend, opendocument_backend):
    _backend.ImageRef = _NoPixels
for _backend in (msword_backend, mspowerpoint_backend):
    _backend.get_docx_to_pdf_converter = lambda: None

_COLLECTOR: images.Collector | None = None          # quello del documento in corso; uno per processo
_MIME = {"jpg": "image/jpeg", "tif": "image/tiff", "emf": "image/emf", "wmf": "image/wmf"}


def _ref(data: bytes | None) -> ImageRef | None:
    if _COLLECTOR is None or (pic := _COLLECTOR.add(data)) is None:
        return None
    target = f"{pic.sha256}.{pic.ext}" if pic.sha256 else "decorativa"
    return ImageRef(mimetype=_MIME.get(pic.ext, f"image/{pic.ext}"), dpi=72,
                    size=Size(width=pic.width or 0, height=pic.height or 0), uri=Path(images.TOKEN) / target)


_word_image_bytes = msword_backend.MsWordDocumentBackend._get_image_from_relationship


def _word_get_image(self, *args, **kwargs):
    data = _word_image_bytes(self, *args, **kwargs)
    if _COLLECTOR is not None:
        _COLLECTOR.pending = data
    return data


def _word_add_picture(self, doc, parent, pil_image, is_spacer=False):
    data = _COLLECTOR.pending if _COLLECTOR is not None else None
    if _COLLECTOR is not None:
        _COLLECTOR.pending = None
    layer = ContentLayer.INVISIBLE if is_spacer else self.content_layer
    ref = None
    if data is not None and not is_spacer:
        size = images.picture(data)
        # i byte devono essere quelli dell'immagine che Docling ha aperto (un SmartArt reso non ne ha)
        if pil_image is None or size is None or size.width is None or (size.width, size.height) == pil_image.size:
            ref = _ref(data)
    return doc.add_picture(parent=parent, image=ref, caption=None, content_layer=layer).get_ref()


msword_backend.MsWordDocumentBackend._get_image_from_relationship = _word_get_image
msword_backend.MsWordDocumentBackend._add_picture_to_doc = _word_add_picture
mspowerpoint_backend.MsPowerpointDocumentBackend._decode_picture = lambda self, image_bytes, dpi: _ref(image_bytes)


def _odf_image_ref(odf_obj, image, *, image_loader=None):
    """Come _image_ref_from_odf_image di Docling, ma senza aprire i pixel e senza cercare file esterni."""
    url = opendocument_backend._odf_image_href(image)
    if not opendocument_backend._odf_image_can_be_bitmap(image, url):
        return None
    data = image.get_data() if callable(getattr(image, "get_data", None)) else None
    if data is None and odf_obj is not None and url:
        try:
            data = odf_obj.get_part(url)
        except Exception:
            data = None
    return _ref(data)


opendocument_backend._image_ref_from_odf_image = _odf_image_ref

_FORMATS = [InputFormat.DOCX, InputFormat.PPTX, InputFormat.XLSX,
            InputFormat.ODT, InputFormat.ODP, InputFormat.ODS]
_SLIDES = {".pptx", ".odp"}
_ODF = {".odt", ".odp"}


class _TableSerializer(MarkdownTableSerializer):
    """Passa le tabelle al nostro modello, che sa trattare le celle unite."""

    def __init__(self, mode: Mode):
        self.mode: Mode = mode

    def serialize(self, *, item: TableItem, doc_serializer, doc: DoclingDocument, **kwargs) -> SerializationResult:
        if kwargs.get("_nested_in_table"):
            return super().serialize(item=item, doc_serializer=doc_serializer, doc=doc, **kwargs)
        parts = [doc_serializer.serialize_captions(item=item, **kwargs)]
        if item.self_ref not in doc_serializer.get_excluded_refs(**kwargs):
            cells, header = [], 0
            for c in item.data.table_cells:
                if isinstance(c, RichTableCell):
                    text = doc_serializer.serialize(
                        item=c.ref.resolve(doc=doc), **{**kwargs, "_nested_in_table": True, "in_table_cell": True}).text
                else:
                    text = doc_serializer.post_process(c.text or "")
                cells.append(Cell(c.start_row_offset_idx, c.start_col_offset_idx, text, c.row_span, c.col_span))
                if c.column_header:
                    header = max(header, c.start_row_offset_idx + 1)
            parts.append(create_ser_result(text=render(cells, self.mode, header), span_source=item))
        parts.append(doc_serializer.serialize_footnotes(item=item, **kwargs))
        parts = [p for p in parts if p.text]
        return create_ser_result(text="\n\n".join(p.text for p in parts), span_source=parts)


class _TextSerializer(MarkdownTextSerializer):
    """Riconosce le note del relatore, che Docling legge ma di norma non esporta."""

    def serialize(self, *, item: TextItem, doc_serializer, doc: DoclingDocument, **kwargs) -> SerializationResult:
        res = super().serialize(item=item, doc_serializer=doc_serializer, doc=doc, **kwargs)
        if item.content_layer == ContentLayer.NOTES and res.text.strip():
            quoted = "\n".join(f"> {line}".rstrip() for line in f"**Note:** {res.text.strip()}".split("\n"))
            return create_ser_result(text=quoted, span_source=item)
        return res


@cache
def _docling() -> DocumentConverter:
    """Una sola istanza per processo, con tutto ciò che Docling di solito carica al primo documento."""
    converter = DocumentConverter(allowed_formats=_FORMATS)
    for input_format in _FORMATS:
        converter.initialize_pipeline(input_format)
    return converter


warm_up = _docling                # lo chiama preload.py, così i worker nascono già pronti


class DoclingConverter:
    name = "docling"

    def __init__(self, tables: Mode = "flat", speaker_notes: bool = True):
        self._converter = _docling()
        self._tables: Mode = tables
        self._speaker_notes = speaker_notes
        self._tool = f"docling {version('docling')}"

    def convert(self, path: Path) -> Result:
        source = path
        if path.suffix.lower() in _ODF:
            source = DocumentStream(name=path.name, stream=io.BytesIO(read_with_joined_lists(path)))
        global _COLLECTOR
        _COLLECTOR = images.Collector()
        try:
            doc = self._converter.convert(source).document
            pictures = _COLLECTOR
        finally:
            _COLLECTOR = None
        for item in doc.texts:
            # "2.1.3." non è un numero di elenco valido in Markdown: il livello lo dà già il rientro
            if isinstance(item, ListItem) and item.enumerated and re.fullmatch(r"(\d+\.)+", item.marker):
                item.marker = item.marker.rstrip(".").rpartition(".")[2] + "."
        slides = path.suffix.lower() in _SLIDES
        layers = {ContentLayer.BODY}
        if slides and self._speaker_notes:
            layers.add(ContentLayer.NOTES)
        serializer = MarkdownDocSerializer(
            doc=doc,
            table_serializer=_TableSerializer(self._tables),
            text_serializer=_TextSerializer(),
            params=MarkdownParams(layers=layers, image_mode=ImageRefMode.REFERENCED),
        )
        if slides:
            # ogni gruppo di primo livello è una diapositiva
            parts = []
            for n, ref in enumerate(doc.body.children, start=1):
                text = serializer.serialize(item=ref.resolve(doc)).text.strip()
                parts.append(f"<!-- slide {n} -->\n\n{text}")
            markdown = "\n\n".join(parts)
        else:
            markdown = serializer.serialize().text
        markdown = finish(markdown.replace(f"![Image]({images.TOKEN}/", f"![]({images.TOKEN}/") + self._footnotes(doc),
                          headings_from_bold=not slides)
        used = [p for p in pictures.images.values() if p.sha256 in markdown]
        return Result(markdown, self._tool, images=used)

    @staticmethod
    def _footnotes(doc: DoclingDocument) -> str:
        """Docling non dice dove erano i richiami: il testo delle note va in fondo, per non perderlo."""
        notes = [t.text.strip() for t in doc.texts
                 if t.label == DocItemLabel.FOOTNOTE and t.content_layer == ContentLayer.FURNITURE and t.text.strip()]
        return "".join(f"\n\n{'---' + chr(10) * 2 if i == 1 else ''}Nota {i}: {text}" for i, text in enumerate(notes, 1))
