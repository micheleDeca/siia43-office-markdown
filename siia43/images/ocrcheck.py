"""Il controllo contro il testo inventato: le parole trascritte dal modello le ritrova anche un OCR classico?

Un VLM a volte "legge" parole che non ci sono. RapidOCR non inventa: se ritrova troppo poche delle
parole del modello, la trascrizione non si usa e l'immagine resta un'immagine.
"""
import re
import unicodedata
from collections import Counter

_WORD = re.compile(r"\w{2,}", re.UNICODE)
_MATH = re.compile(r"\$\$.*?\$\$|\$[^$\n]+\$|\\\[.*?\\\]|\\\(.*?\\\)|\\begin\{(\w+\*?)\}.*?\\end\{\1\}", re.S)
_COMMAND = re.compile(r"\\[A-Za-z]+")
_MATH_COMMAND = re.compile(r"\\(?:frac|dfrac|sqrt|sum|prod|int|oint|lim|cdot|times|div|pm|mp|partial|nabla|infty|"
                           r"leq?|geq?|neq|approx|equiv|sim|propto|to|rightarrow|Rightarrow|log|ln|exp|sin|cos|tan|"
                           r"mathrm|mathbf|mathit|operatorname|text|left|right|begin|end|hat|bar|vec|dot|tilde|overline|"
                           r"alpha|beta|gamma|delta|epsilon|varepsilon|zeta|eta|theta|vartheta|kappa|lambda|mu|nu|xi|"
                           r"pi|rho|sigma|tau|phi|varphi|chi|psi|omega|Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|Phi|Psi|Omega)"
                           r"(?![A-Za-z])")
_PROSE = re.compile(r"[^\W\d_]{3,}", re.UNICODE)
_ENGINE = None


def words(text: str) -> Counter:
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"[|*#_`>\-]+", " ", text)          # segni del Markdown e bordi delle tabelle
    return Counter(_WORD.findall(text))


def agreement(transcription: str, ocr_text: str) -> float | None:
    """Quota delle parole della trascrizione che l'OCR ritrova; None se la trascrizione non ha parole."""
    mine, theirs = words(transcription), words(ocr_text)
    total = sum(mine.values())
    return None if total == 0 else sum((mine & theirs).values()) / total


def is_formula(text: str) -> bool:
    """Una trascrizione che è quasi solo matematica in LaTeX: l'OCR non la può ritrovare, quindi non la si controlla."""
    signals = len(_MATH_COMMAND.findall(text)) + len(re.findall(r"[=^_]", text))
    if signals < 2:
        return False                                    # niente matematica: comandi veri, uguali, apici, pedici
    outside = _COMMAND.sub(" ", _MATH.sub(" ", text))
    return len(_PROSE.findall(outside)) <= 3


def trusted(text: str, score: float | None, threshold: float | None) -> bool:
    """Si usa la trascrizione? È la regola della fase, la stessa che usa la misura (eval/images/metrics.py)."""
    if threshold is None or is_formula(text):
        return True
    return score is not None and score >= threshold


def ocr(image) -> str:
    """Il testo dell'immagine secondo RapidOCR (CPU); l'istanza si crea una volta per processo."""
    global _ENGINE
    if _ENGINE is None:
        import cv2
        from rapidocr import RapidOCR
        # un thread per processo: di norma ognuno ne apre uno per ogni processore, e dodici processi si intralciano
        cv2.setNumThreads(1)
        _ENGINE = RapidOCR(params={"Global.log_level": "error", "EngineConfig.onnxruntime.intra_op_num_threads": 1,
                                   "EngineConfig.onnxruntime.inter_op_num_threads": 1})
    import numpy
    result = _ENGINE(numpy.asarray(image))
    return " ".join(getattr(result, "txts", None) or ())
