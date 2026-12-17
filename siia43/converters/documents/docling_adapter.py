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
from docling_core.types.doc.document import (
    ContentLayer,
    DoclingDocument,
    ListItem,
    RichTableCell,
    TableItem,
    TextItem,
)
from docling_core.types.doc.labels import DocItemLabel

from siia43.contracts import Result
from siia43.converters.documents.odf_lists import read_with_joined_lists
from siia43.converters.documents.postprocess import finish
from siia43.converters.documents.tables import Cell, Mode, render

logging.getLogger("docling").setLevel(logging.ERROR)


class _NoPixels:
    """Al posto di ImageRef: l'immagine resta nel documento, ma senza i suoi pixel."""

    @staticmethod
    def from_pil(image, dpi):
        return None


# Delle immagini ci serve solo il segnaposto. Docling invece le ricodifica tutte in PNG (il 90% del
# tempo, sulle presentazioni pesanti) e per ogni EMF o WMF avvia un LibreOffice nuovo.
# Sono dettagli interni di Docling: la versione è fissata in requirements.txt e c'è un test.
for _backend in (msword_backend, mspowerpoint_backend, msexcel_backend, opendocument_backend):
    _backend.ImageRef = _NoPixels
for _backend in (msword_backend, mspowerpoint_backend):
    _backend.get_docx_to_pdf_converter = lambda: None
mspowerpoint_backend.MsPowerpointDocumentBackend._decode_picture = lambda self, image_bytes, dpi: None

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
        doc = self._converter.convert(source).document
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
            params=MarkdownParams(layers=layers),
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
        return Result(finish(markdown + self._footnotes(doc), headings_from_bold=not slides), self._tool)

    @staticmethod
    def _footnotes(doc: DoclingDocument) -> str:
        """Docling non dice dove erano i richiami: il testo delle note va in fondo, per non perderlo."""
        notes = [t.text.strip() for t in doc.texts
                 if t.label == DocItemLabel.FOOTNOTE and t.content_layer == ContentLayer.FURNITURE and t.text.strip()]
        return "".join(f"\n\n{'---' + chr(10) * 2 if i == 1 else ''}Nota {i}: {text}" for i, text in enumerate(notes, 1))
