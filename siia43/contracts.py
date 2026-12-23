"""Contratti tra le due metà della pipeline.

È il testo concordato in "Divisione dei compiti" (docs/divisione-dei-compiti.md): si cambia solo se siamo
d'accordo tutti e due.

12 dicembre 2026: aggiunti "rtf" e "html" a Kind, proposta di Antonio accettata da Michele
(docs/note-di-lavoro/punti-da-decidere-con-michele.md, punto 1).
14 dicembre 2026: aggiunto "xlsb", proposta di Michele (docs/note-di-lavoro/stato-del-progetto-per-antonio.md, punto 2):
così il resoconto conta gli Excel binari a parte.
23 dicembre 2026: aggiunti Picture, Result.images e Outcome.images, proposta di Michele
(docs/note-di-lavoro/piano-immagini.md): da confermare con Antonio.
"""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Protocol

Kind = Literal["docx", "odt", "doc", "rtf", "pptx", "odp", "ppt", "xlsx", "xls", "ods", "xlsb", "html", "unknown"]


@dataclass
class Job:              # dal registro (Antonio) all'esecuzione (Michele)
    id: int
    path: Path
    sha256: str
    kind: Kind          # tipo reale, letto dai primi byte
    attempt: int


@dataclass
class Picture:          # un'immagine trovata in un documento
    sha256: str         # vuoto per le decorative, che non si salvano
    ext: str            # png, jpg, gif, bmp, tif, webp, emf, wmf
    width: int | None   # None per i WMF
    height: int | None
    data: bytes = field(default=b"", repr=False)   # i byte originali, solo dentro il worker


@dataclass
class Result:           # da ogni convertitore all'esecuzione
    markdown: str
    tool: str           # nome e versione, es. "sheets 0.1"
    warnings: list[str] = field(default_factory=list)
    images: list[Picture] = field(default_factory=list)   # quelle del Markdown, con i byte


class Converter(Protocol):   # lo implementano i convertitori di tutti e due
    name: str
    def convert(self, path: Path) -> Result: ...   # se fallisce solleva un'eccezione


@dataclass
class Outcome:          # dall'esecuzione al registro; è anche la riga del log JSON
    job_id: int
    status: Literal["done", "failed", "quarantined"]
    tool: str | None
    output_path: Path | None
    seconds: float
    peak_mb: int
    error_class: str | None = None
    error: str | None = None
    images: list[Picture] = field(default_factory=list)   # senza byte: i file sono già in _immagini


class JobSource(Protocol):   # lo implementa Antonio (registro)
    def next_jobs(self, n: int) -> list[Job]: ...
    def report(self, outcome: Outcome) -> None: ...


class Executor(Protocol):    # lo implementa Michele (router e worker)
    def run(self, source: JobSource) -> None: ...


# --- Fase immagini (proposta di Michele, da confermare con Antonio) ---

ImageKind = Literal["testo", "immagine", "decorativa"]   # decorativa: piccola, scoperta solo dopo il raster


@dataclass
class ImageJob:         # dal registro (Antonio) alla fase immagini (Michele)
    sha256: str
    path: Path          # USCITA/_immagini/<sha256>.<ext>
    attempt: int


@dataclass
class ImageOutcome:     # dalla fase immagini al registro; è anche la riga del log
    sha256: str
    status: Literal["done", "failed", "quarantined"]
    kind: ImageKind | None
    text: str           # trascrizione (testo) o parole visibili, per il testo alternativo (immagine)
    model: str | None
    seconds: float
    ocr_agreement: float | None = None   # parole della trascrizione ritrovate dall'OCR classico
    error_class: str | None = None
    error: str | None = None


class ImageSource(Protocol):   # lo implementa Antonio (registro)
    def next_images(self, n: int) -> list[ImageJob]: ...
    def report(self, outcome: ImageOutcome) -> None: ...
