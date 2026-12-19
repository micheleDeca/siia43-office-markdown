"""LibreOffice come servizio: un'istanza sempre accesa per ogni worker, con il proprio profilo.

Tenerla accesa conta: 0,03-0,15 s per documento, contro circa 0,65 s avviando soffice ogni volta.
È lo stesso meccanismo di unoserver (UNO su una pipe locale), senza il server in mezzo: se
un documento blocca LibreOffice, il pool uccide il worker con tutti i suoi figli.
"""
import os
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

FILTERS = {
    "docx": "MS Word 2007 XML", "pptx": "Impress MS PowerPoint 2007 XML", "xlsx": "Calc MS Excel 2007 XML",
    "odt": "writer8", "odp": "impress8", "ods": "calc8",
    "doc": "MS Word 97", "ppt": "MS PowerPoint 97", "xls": "MS Excel 97",     # servono solo per i campioni di prova
}
_SYSTEM_PACKAGES = "/usr/lib/python3/dist-packages"    # dove Debian e Ubuntu mettono python3-uno
_START_TIMEOUT = 60


class OfficeError(RuntimeError):
    pass


def _import_uno():
    try:
        import uno
    except ImportError:
        sys.path.append(_SYSTEM_PACKAGES)               # in coda: i pacchetti del venv hanno la precedenza
        try:
            import uno
        except ImportError as e:
            raise OfficeError(f"modulo uno non disponibile (pacchetto python3-uno): {e}") from e
    return uno


_NAME_AND_EXT = 3      # com.sun.star.text.FilenameDisplayFormat.NAME_AND_EXT


def _file_names_without_path(document) -> None:
    """I campi "nome del file" mostrano solo nome ed estensione, mai il percorso.

    LibreOffice li ricalcola all'apertura: con il percorso scriverebbero nel Markdown quello della
    copia di lavoro (/tmp/siia43-run-…/job-N/…), diverso a ogni esecuzione e nostro, non del
    documento. Il nome invece è quello originale: il pool dà alla copia il nome del file.
    """
    fields = getattr(document, "getTextFields", None)    # solo i documenti di testo hanno campi
    if fields is None:
        return
    found = fields().createEnumeration()
    while found.hasMoreElements():
        field = found.nextElement()
        if field.supportsService("com.sun.star.text.TextField.FileName"):
            field.setPropertyValue("FileFormat", _NAME_AND_EXT)


class Office:
    """Un'istanza di LibreOffice, una per worker. Nei worker la chiude il pool, uccidendo il gruppo di processi."""

    def __init__(self, profile_dir: Path):
        program = shutil.which("soffice") or shutil.which("libreoffice")
        if program is None:
            raise OfficeError("LibreOffice non trovato: serve soffice nel PATH")
        self._uno = _import_uno()
        self._pipe = f"siia43-{os.getpid()}-{time.monotonic_ns()}"
        # I file temporanei di LibreOffice (lu…tmp) stanno dentro il profilo, che si cancella con il worker:
        # in /tmp restavano a ogni LibreOffice ucciso, e il 18-12 ne erano rimasti 62 GB sul disco di sistema.
        self.temp_dir = profile_dir / "tmp"
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        env = {**os.environ, "TMPDIR": str(self.temp_dir.resolve()), "TMP": str(self.temp_dir.resolve())}
        self._process = subprocess.Popen([
            program, f"-env:UserInstallation={profile_dir.resolve().as_uri()}",
            "--headless", "--invisible", "--norestore", "--nologo", "--nodefault", "--nolockcheck", "--nofirststartwizard",
            f"--accept=pipe,name={self._pipe};urp;StarOffice.ComponentContext",
        ], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
        self._desktop = self._connect()
        self.version = self._read_version()

    def _connect(self):
        local = self._uno.getComponentContext()
        resolver = local.ServiceManager.createInstanceWithContext("com.sun.star.bridge.UnoUrlResolver", local)
        deadline = time.monotonic() + _START_TIMEOUT
        while time.monotonic() < deadline:
            if (code := self._process.poll()) is not None:
                raise OfficeError(f"LibreOffice si è chiuso all'avvio con codice {code}")
            try:
                self._context = resolver.resolve(f"uno:pipe,name={self._pipe};urp;StarOffice.ComponentContext")
                return self._context.ServiceManager.createInstanceWithContext(
                    "com.sun.star.frame.Desktop", self._context)
            except Exception:                           # NoConnectException: non è ancora pronto
                time.sleep(0.05)
        raise OfficeError(f"LibreOffice non risponde dopo {_START_TIMEOUT} s")

    def _read_version(self) -> str:
        provider = self._context.ServiceManager.createInstanceWithContext(
            "com.sun.star.configuration.ConfigurationProvider", self._context)
        node = provider.createInstanceWithArguments(
            "com.sun.star.configuration.ConfigurationAccess",
            (self._property("nodepath", "/org.openoffice.Setup/Product"),))
        return node.getByName("ooSetupVersionAboutBox")

    def _property(self, name, value):
        prop = self._uno.createUnoStruct("com.sun.star.beans.PropertyValue")
        prop.Name, prop.Value = name, value
        return prop

    @contextmanager
    def _open(self, source: Path):
        document = self._desktop.loadComponentFromURL(source.resolve().as_uri(), "_blank", 0, (
            self._property("Hidden", True),
            self._property("ReadOnly", True),
            self._property("MacroExecutionMode", 0),    # mai eseguire macro
            self._property("UpdateDocMode", 0),         # mai aggiornare collegamenti esterni
        ))
        if document is None:
            raise OfficeError("LibreOffice non riesce ad aprire il file")
        try:
            yield document
        finally:
            document.close(True)

    def convert(self, source: Path, target: Path, kind: str) -> None:
        with self._open(source) as document:
            _file_names_without_path(document)
            document.storeToURL(target.resolve().as_uri(), (self._property("FilterName", FILTERS[kind]),))
        if not target.exists() or target.stat().st_size == 0:
            raise OfficeError("LibreOffice non ha scritto nulla")

    def export_pdf(self, source: Path, target: Path) -> list[str] | None:
        """PDF del documento, per guardarlo pagina per pagina (eval/documents/sample.py).

        Per le presentazioni il PDF ha una pagina per diapositiva, nascoste comprese, e si
        restituisce il testo delle note del relatore di ogni diapositiva ("" se non ne ha).
        """
        with self._open(source) as document:
            _file_names_without_path(document)
            slides = document.supportsService("com.sun.star.presentation.PresentationDocument")
            options = (self._property("ExportHiddenSlides", True),) if slides else ()
            document.storeToURL(target.resolve().as_uri(), (
                self._property("FilterName", "impress_pdf_Export" if slides else "writer_pdf_Export"),
                self._property("FilterData", self._uno.Any("[]com.sun.star.beans.PropertyValue", options))))
            if not slides:
                return None
            pages, notes = document.getDrawPages(), []
            for i in range(pages.getCount()):
                page = pages.getByIndex(i).getNotesPage()
                texts = [page.getByIndex(j).getString() for j in range(page.getCount())
                         if page.getByIndex(j).getShapeType() == "com.sun.star.presentation.NotesShape"]
                notes.append("\n".join(t.strip() for t in texts if t.strip()))
            return notes

    def close(self) -> None:
        try:
            self._desktop.terminate()
        except Exception:                               # la connessione cade mentre si chiude: è normale
            pass
        self._process.wait(10)
