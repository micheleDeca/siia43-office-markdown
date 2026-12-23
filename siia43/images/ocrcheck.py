"""Il controllo contro il testo inventato: le parole trascritte dal modello le ritrova anche un OCR classico?

Un VLM a volte "legge" parole che non ci sono. RapidOCR non inventa: se ritrova troppo poche delle
parole del modello, la trascrizione non si usa e l'immagine resta un'immagine.
"""
import re
import unicodedata
from collections import Counter

_WORD = re.compile(r"\w{2,}", re.UNICODE)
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
