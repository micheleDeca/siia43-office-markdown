"""Router: dato un file, dice quali tentativi fare e in che ordine.

Le regole stanno in config/routing.yaml. Guardano formato, dimensione e, solo se una regola lo
chiede, il contenuto: in quel caso si legge la parte che serve, senza interpretare il documento.
"""
import importlib.util
import logging
import re
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, get_args

import yaml

from siia43.contracts import Kind
from siia43.pipeline.libreoffice import FILTERS

log = logging.getLogger(__name__)

DEFAULT_CONFIG = Path(__file__).parent.parent / "config" / "routing.yaml"
LIBREOFFICE = "libreoffice"
_WORD_MAC = b"\xfe\x37\x00"                              # Word 4 e 5 per Macintosh, prima dei file OLE
_POWERPOINT_ENCRYPTED = b"\xdf\xc4\xd1\xf3"              # headerToken dello stream "Current User"
_EXTRA_KINDS = ("xlsb",)                              # lo riconosce solo sniff_unknown
_KINDS = {k for k in get_args(Kind) if k != "unknown"} | set(_EXTRA_KINDS)
_LIMITS = ("timeout_s", "memory_mb", "min_text_ratio")
_CONDITIONS = {
    "min_mb": lambda size, limit: size >= limit * 1e6,
    "max_mb": lambda size, limit: size <= limit * 1e6,
}
_HAS = "has"                                          # condizione sul contenuto: has: notes


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class ConverterSpec:
    name: str
    target: str                                       # "modulo:Classe"
    options: dict[str, Any] = field(default_factory=dict, hash=False)

    @property
    def module(self) -> str:
        return self.target.partition(":")[0]

    def available(self) -> bool:
        try:
            return importlib.util.find_spec(self.module) is not None
        except ModuleNotFoundError:
            return False


@dataclass(frozen=True)
class Step:
    """Un tentativo: un convertitore, oppure LibreOffice verso un altro formato (to_kind)."""
    tool: str
    timeout_s: float
    memory_mb: int
    min_text_ratio: float
    to_kind: str | None = None


@dataclass(frozen=True)
class _Rule:
    kinds: frozenset[str]
    when: dict[str, Any] = field(hash=False)
    steps: tuple[Step, ...]

    def matches(self, kind: str, size: int, path: Path | None) -> bool:
        if kind not in self.kinds or not all(_CONDITIONS[k](size, v) for k, v in self.when.items() if k != _HAS):
            return False
        return _HAS not in self.when or (path is not None and _FEATURES[self.when[_HAS]](path))


class Router:
    def __init__(self, config: dict[str, Any]):
        self.converters: dict[str, ConverterSpec] = {}
        for name, spec in (config.get("converters") or {}).items():
            if name == LIBREOFFICE or not re.fullmatch(r"[\w.]+:\w+", spec.get("class", "")):
                raise ConfigError(f"convertitore {name!r}: serve class: modulo:Classe")
            self.converters[name] = ConverterSpec(name, spec["class"], spec.get("options") or {})

        missing = {n for n, s in self.converters.items() if not s.available()}
        for name in sorted(missing):
            log.warning("convertitore %r non ancora disponibile (%s): uso le riserve", name, self.converters[name].module)

        defaults = {"timeout_s": 60, "memory_mb": 2048, "min_text_ratio": 0.6, **(config.get("defaults") or {})}
        self._rules = [self._parse_rule(r, defaults, missing) for r in config.get("rules") or []]
        for name in missing:
            del self.converters[name]

        for kind in sorted(_KINDS - set(_EXTRA_KINDS)):
            if not any(kind in r.kinds and not r.when for r in self._rules):
                raise ConfigError(f"manca una regola senza condizioni per il formato {kind!r}")

    @classmethod
    def from_yaml(cls, path: Path = DEFAULT_CONFIG) -> "Router":
        with open(path, encoding="utf-8") as f:
            return cls(yaml.safe_load(f) or {})

    def _parse_rule(self, raw: dict[str, Any], defaults: dict[str, Any], missing: set[str]) -> _Rule:
        if unknown := set(raw) - {"kind", "when", "use", *_LIMITS}:
            raise ConfigError(f"regola {raw}: chiavi sconosciute {sorted(unknown)}")
        kinds = [raw["kind"]] if isinstance(raw.get("kind"), str) else raw.get("kind") or []
        if not kinds or not set(kinds) <= _KINDS:
            raise ConfigError(f"regola {raw}: formati non validi, quelli ammessi sono {sorted(_KINDS)}")
        when = raw.get("when") or {}
        if not set(when) <= {*_CONDITIONS, _HAS}:
            raise ConfigError(f"regola {raw}: condizioni ammesse {sorted([*_CONDITIONS, _HAS])}")
        if when.get(_HAS, "notes") not in _FEATURES:
            raise ConfigError(f"regola {raw}: {_HAS} ammette {sorted(_FEATURES)}")
        limits = {k: raw.get(k, defaults[k]) for k in _LIMITS}

        steps = []
        for tool in raw.get("use") or []:
            name, _, to_kind = tool.partition(":")
            if name == LIBREOFFICE:
                if to_kind not in FILTERS or to_kind in kinds:
                    raise ConfigError(f"regola {raw}: {tool!r} deve indicare un altro formato di arrivo")
                steps.append(Step(LIBREOFFICE, to_kind=to_kind, **limits))
            elif to_kind or name not in self.converters:
                raise ConfigError(f"regola {raw}: convertitore sconosciuto {tool!r}")
            elif name not in missing:
                steps.append(Step(name, **limits))
        if not steps:
            raise ConfigError(f"regola {raw}: nessun convertitore disponibile")
        return _Rule(frozenset(kinds), when, tuple(steps))

    def plan(self, kind: str, size: int, path: Path | None = None) -> tuple[Step, ...]:
        """Tentativi da fare, in ordine. Vuoto se il formato non è gestito.

        Senza path le regole sul contenuto non valgono mai.
        """
        return next((r.steps for r in self._rules if r.matches(kind, size, path)), ())

    def plan_converted(self, kind: str, size: int, path: Path | None = None) -> tuple[Step, ...]:
        """Come plan, per un file appena uscito da LibreOffice: non ci deve tornare."""
        return tuple(s for s in self.plan(kind, size, path) if s.tool != LIBREOFFICE)


def has_notes(path: Path) -> bool:
    """Il .docx o .odt ha note a piè di pagina o di chiusura?"""
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            for name in ("word/footnotes.xml", "word/endnotes.xml"):
                # Word ci mette sempre anche i separatori, che sono note con un attributo w:type
                if name in names and re.search(rb"<w:(?:foot|end)note\s(?![^>]*w:type=)", z.read(name)):
                    return True
            if "content.xml" in names:
                with z.open("content.xml") as f:
                    tail = b""
                    while block := f.read(1 << 20):
                        if b"<text:note " in tail + block:
                            return True
                        tail = block[-16:]
    except (zipfile.BadZipFile, zlib.error, NotImplementedError, RuntimeError, OSError):
        pass                                          # file rovinato o cifrato: lo dirà il convertitore
    return False


_FEATURES = {"notes": has_notes}


def sniff_unknown(path: Path) -> str | None:
    """Riconosce RTF, HTML e vecchi Word per Mac con un'estensione di Office (nei corpora reali capita
    spesso), e gli Excel binari .xlsb, che la scansione lascia "unknown"."""
    with open(path, "rb") as f:
        head = f.read(2048)
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(path) as z:
                return "xlsb" if "xl/workbook.bin" in z.namelist() else None
        except (zipfile.BadZipFile, OSError, ValueError):
            return None
    if head.startswith(_WORD_MAC):
        return "doc"
    if head.startswith((b"\xff\xfe", b"\xfe\xff")):
        head = head.decode("utf-16", "ignore").encode()
    head = head.removeprefix(b"\xef\xbb\xbf").lstrip().lower()
    if head.startswith(b"{\\rtf"):
        return "rtf"
    if re.match(rb"(<\?xml[^>]*\?>\s*)?(<!--.*?-->\s*)*<(!doctype\s+html|html|head|body)\b", head, re.S):
        return "html"
    return None


def is_encrypted(path: Path) -> bool:
    """Documento protetto da password: nessun convertitore può leggerlo."""
    with open(path, "rb") as f:
        head = f.read(8)
        if head == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":         # contenitore OLE
            import olefile
            try:
                with olefile.OleFileIO(path) as ole:
                    if ole.exists("EncryptedPackage"):           # .docx, .xlsx, .pptx con password
                        return True
                    if ole.exists("WordDocument"):               # .doc: bit fEncrypted del FIB
                        fib = ole.openstream("WordDocument").read(12)
                        return len(fib) == 12 and bool(fib[11] & 0x01)
                    if ole.exists("Current User"):               # .ppt
                        return ole.openstream("Current User").read(16)[12:] == _POWERPOINT_ENCRYPTED
            except OSError:
                return False
        if head[:4] == b"PK\x03\x04":                            # OpenDocument
            try:
                with zipfile.ZipFile(path) as z:
                    return b"manifest:encryption-data" in z.read("META-INF/manifest.xml")
            except (KeyError, zipfile.BadZipFile, OSError):
                return False
    return False
