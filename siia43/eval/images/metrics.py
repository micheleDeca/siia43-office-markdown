"""Le misure della lettura delle immagini, contro riferimento-immagini/annotazioni.yaml.

Tipo. Conta il tipo che esce dalla fase: il modello dice "testo" e l'OCR ritrova almeno una quota (la soglia) delle
parole trascritte; altrimenti è un'immagine. Si guarda il testo come classe positiva: precisione (delle immagini
trascritte, quante lo erano davvero) e richiamo (delle immagini di testo, quante sono state trascritte). Le vuote
non contano; una risposta che non si capisce è un errore e conta come "immagine", perché così finisce nel Markdown.
I numeri si danno con e senza i casi che nell'annotazione sono segnati come dubbi.

Trascrizione. Sulle immagini di testo trascritte per intero (non "parziale"). I due Markdown passano dallo stesso
parser della valutazione dei documenti (documents/metrics.py), quindi la sintassi non conta: si confronta il testo,
riga per riga, e le tabelle cella per cella. Le file di punti degli indici ("Capitolo 1 ....... 7") non contano.
- CER: distanza di edit sui caratteri divisa per la lunghezza del riferimento, al massimo 1 per immagine. Su quelle
  che la fase ha trascritto, e su tutte, contando 1 quelle che non ha trascritto (il testo per chi legge è perso)
- WER: lo stesso sulle parole
- tabelle: TEDS medio sulle immagini che nel riferimento hanno una tabella
"""
import re
from dataclasses import dataclass
from pathlib import Path
from statistics import median

import yaml
from rapidfuzz.distance import Levenshtein

from siia43.eval.documents.metrics import _tables_score, parse
from siia43.images import ocrcheck

ANNOTATIONS = "annotazioni.yaml"
THRESHOLDS = (0.0, 0.3, 0.5, 0.6, 0.7, 0.8, 0.9)
_LEADERS = re.compile(r"(?:\s*[.·…_]){3,}\s*")


@dataclass
class Item:
    sha: str
    group: str          # caso, parole
    split: str          # messa-a-punto, misura
    kind: str           # testo, immagine, vuota
    doubt: bool
    partial: bool
    text: str


def reference(folder: Path) -> list[Item]:
    from siia43.eval.images.bench import rows
    notes = yaml.safe_load((folder / ANNOTATIONS).read_text(encoding="utf-8")) or {}
    items = []
    for r in rows(folder):
        n = notes.get(r["impronta"][:12])
        if n is None:
            raise ValueError(f"{r['impronta'][:12]} non è annotata")
        items.append(Item(r["impronta"], r["gruppo"], r["insieme"], n["tipo"], bool(n.get("dubbio")),
                          bool(n.get("parziale")), n.get("testo") or ""))
    return items


def answers(folder: Path) -> dict[str, dict]:
    """Modello -> il file delle sue risposte (senza ocr.json)."""
    import json
    out = {}
    for f in sorted((folder / "risposte").glob("*.json")):
        if f.name != "ocr.json":
            data = json.loads(f.read_text(encoding="utf-8"))
            out[data["modello"]] = data
    return dict(sorted(out.items()))


def decided(answer: dict | None, threshold: float | None) -> tuple[str, str]:
    """Tipo e testo come li decide la fase; threshold None vuol dire senza il controllo dell'OCR."""
    if not answer or "errore" in answer:
        return "errore", ""
    kind = answer["tipo"]
    if kind == "testo" and not ocrcheck.trusted(answer.get("testo", ""), answer.get("accordo"), threshold):
        return "immagine", ""
    return kind, answer.get("testo", "") if kind == "testo" else ""


def plain(markdown: str) -> str:
    """Il testo del Markdown senza sintassi, righe unite da uno spazio."""
    lines = [_LEADERS.sub(" ", line) for line in parse(markdown).text]
    return " ".join(" ".join(lines).split())


def cer(ref: str, got: str) -> float:
    a, b = plain(ref), plain(got)
    return min(1.0, Levenshtein.distance(a, b) / max(1, len(a)))


def wer(ref: str, got: str) -> float:
    a, b = plain(ref).split(), plain(got).split()
    return min(1.0, Levenshtein.distance(a, b) / max(1, len(a)))


def tables(ref: str, got: str) -> float | None:
    """TEDS medio; None se il riferimento non ha tabelle."""
    a = parse(ref).tables
    return _tables_score(a, parse(got).tables) if a else None


@dataclass
class Kinds:
    tp: int = 0
    fp: int = 0
    fn: int = 0
    tn: int = 0
    errors: int = 0

    @property
    def precision(self) -> float | None:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else None

    @property
    def recall(self) -> float | None:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else None

    @property
    def f1(self) -> float | None:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)

    @property
    def accuracy(self) -> float | None:
        n = self.tp + self.fp + self.fn + self.tn
        return (self.tp + self.tn) / n if n else None


def kinds(items: list[Item], responses: dict, threshold: float | None, doubts: bool = True) -> Kinds:
    k = Kinds()
    for it in items:
        if it.kind == "vuota" or (it.doubt and not doubts):
            continue
        got, _ = decided(responses.get(it.sha), threshold)
        k.errors += got == "errore"
        if it.kind == "testo":
            if got == "testo":
                k.tp += 1
            else:
                k.fn += 1
        elif got == "testo":
            k.fp += 1
        else:
            k.tn += 1
    return k


@dataclass
class Transcriptions:
    n: int = 0              # immagini di testo con la trascrizione intera
    read: int = 0           # di queste, quelle trascritte dalla fase
    cer_read: list = None
    cer_all: list = None
    wer_all: list = None
    teds: list = None       # tutte le tabelle del riferimento, 0 se l'immagine non è trascritta
    teds_read: list = None  # solo quelle delle immagini trascritte


def transcriptions(items: list[Item], texts: dict[str, str | None]) -> Transcriptions:
    """texts: impronta -> testo trascritto, None se la fase non l'ha trascritta."""
    t = Transcriptions(cer_read=[], cer_all=[], wer_all=[], teds=[], teds_read=[])
    for it in items:
        if it.kind != "testo" or it.partial or not it.text.strip():
            continue
        t.n += 1
        got = texts.get(it.sha)
        if got is None:
            t.cer_all.append(1.0)
            t.wer_all.append(1.0)
            if parse(it.text).tables:
                t.teds.append(0.0)
            continue
        t.read += 1
        c = cer(it.text, got)
        t.cer_read.append(c)
        t.cer_all.append(c)
        t.wer_all.append(wer(it.text, got))
        if (s := tables(it.text, got)) is not None:
            t.teds.append(s)
            t.teds_read.append(s)
    return t


def _mean(values: list) -> float | None:
    return sum(values) / len(values) if values else None


def _f(value: float | None, digits: int = 2) -> str:
    return "–" if value is None else f"{value:.{digits}f}".replace(".", ",")


def _ratio(a: int, b: int) -> str:
    return f"{a}/{b}"


def best_threshold(items: list[Item], responses: dict) -> float:
    """La soglia con l'F1 più alto sulla messa a punto; a pari merito la più vicina a quella della fase."""
    tuning = [it for it in items if it.split == "messa-a-punto"]
    return max(THRESHOLDS, key=lambda s: ((kinds(tuning, responses, s).f1 or 0), -abs(s - 0.6)))


def report(folder: Path, threshold: float = 0.6) -> str:
    import json
    items = reference(folder)
    models = answers(folder)
    ocr_file = folder / "risposte" / "ocr.json"
    ocr = json.loads(ocr_file.read_text(encoding="utf-8")) if ocr_file.exists() else {}
    measure = [it for it in items if it.split == "misura"]
    random_part = [it for it in measure if it.group == "caso"]

    def count(sel, kind):
        return sum(it.kind == kind for it in sel)

    out = ["# Lettura delle immagini: risultati", "",
           "Scritto da `python -m siia43.eval.images.bench misura`; come si misura è in `metrics.py`, come si annota "
           "in `riferimento-immagini/ANNOTARE.md`.", "",
           f"Riferimento: {len(items)} immagini, {count(items, 'testo')} di testo "
           f"({sum(it.kind == 'testo' and not it.partial for it in items)} trascritte per intero), "
           f"{count(items, 'vuota')} vuote, {sum(it.doubt for it in items)} casi dubbi. Gruppo \"caso\": "
           f"{sum(it.group == 'caso' for it in items)} immagini prese a caso; gruppo \"parole\": "
           f"{sum(it.group == 'parole' for it in items)} in cui RapidOCR trova almeno 20 parole. Metà di ogni gruppo "
           "è messa a punto, metà misura: i numeri qui sotto sono sull'insieme di misura "
           f"({len(measure)} immagini, {count(measure, 'testo')} di testo), salvo dove è detto.", "",
           "Le prove: i modelli Qwen3-VL-*-Instruct con vLLM, temperatura 0, con la domanda di `siia43/images/vlm.py`; "
           "\"domanda B\" è la variante in `domanda-b.txt`. Le immagini vanno al modello a gruppi di 512 (\"gruppi da 64\": "
           "come nella prima versione della fase). Lo stesso modello con gruppi diversi dà risposte diverse su qualche "
           "immagine, perché i calcoli in parallelo cambiano di poco: differenze di una o due immagini sono rumore.", ""]
    if not models:
        out.append("Nessuna risposta in riferimento-immagini/risposte: prima `bench leggi`.")
        return "\n".join(out) + "\n"

    out += [f"## Tipo, con la soglia della fase ({_f(threshold)})", "",
            "Testo come classe positiva. \"caso\" dice com'è sul corpus vero; con \"parole\" le immagini di testo "
            "sono di più e il richiamo è meno incerto.", "",
            "| Modello | Accuratezza (caso) | Precisione (caso) | Richiamo (caso) | Precisione (tutte) | Richiamo (tutte) "
            "| F1 (tutte) | F1 senza dubbi | Errori |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for name, data in models.items():
        r = data["risposte"]
        c, a, nd = kinds(random_part, r, threshold), kinds(measure, r, threshold), kinds(measure, r, threshold, False)
        out.append(f"| {name} | {_f(c.accuracy, 3)} | {_f(c.precision)} ({_ratio(c.tp, c.tp + c.fp)}) "
                   f"| {_f(c.recall)} ({_ratio(c.tp, c.tp + c.fn)}) | {_f(a.precision)} ({_ratio(a.tp, a.tp + a.fp)}) "
                   f"| {_f(a.recall)} ({_ratio(a.tp, a.tp + a.fn)}) | {_f(a.f1)} | {_f(nd.f1)} | {a.errors} |")

    out += ["", "## Soglia dell'accordo con l'OCR", "",
            "F1 del testo sulla messa a punto al variare della soglia (\"nessuno\": il tipo del modello senza controllo). "
            "La soglia scelta è quella con l'F1 più alto; sotto, quanto vale sulla misura.", "",
            "| Modello | nessuno | " + " | ".join(_f(s, 1) for s in THRESHOLDS) + " | Scelta | F1 misura |",
            "| --- | --- | " + " | ".join("---" for _ in THRESHOLDS) + " | --- | --- |"]
    tuning = [it for it in items if it.split == "messa-a-punto"]
    for name, data in models.items():
        r = data["risposte"]
        best = best_threshold(items, r)
        out.append(f"| {name} | {_f(kinds(tuning, r, None).f1)} | "
                   + " | ".join(_f(kinds(tuning, r, s).f1) for s in THRESHOLDS)
                   + f" | {_f(best, 1)} | {_f(kinds(measure, r, best).f1)} |")

    out += ["", "## Trascrizioni", "",
            "Sulle immagini di testo dell'insieme di misura trascritte per intero nel riferimento. CER e WER al massimo 1 "
            "per immagine; \"tutte\" conta 1 quelle che la fase non ha trascritto. RapidOCR: il suo testo così com'è, "
            "per tutte le immagini, come termine di confronto (non sa fare tabelle né ordine di lettura). Il TEDS su "
            "tutte le tabelle conta 0 quelle delle immagini non trascritte; tra parentesi quante sono.", "",
            "| Lettore | Trascritte | CER (trascritte) | CER mediano (trascritte) | CER (tutte) | WER (tutte) "
            "| TEDS (tabelle trascritte) | TEDS (tutte le tabelle) |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for name, data in models.items():
        r = data["risposte"]
        texts = {it.sha: (t if k == "testo" else None) for it in measure
                 for k, t in [decided(r.get(it.sha), threshold)]}
        t = transcriptions(measure, texts)
        out.append(f"| {name} | {_ratio(t.read, t.n)} | {_f(_mean(t.cer_read), 3)} "
                   f"| {_f(median(t.cer_read) if t.cer_read else None, 3)} | {_f(_mean(t.cer_all), 3)} "
                   f"| {_f(_mean(t.wer_all), 3)} | {_f(_mean(t.teds_read))} ({len(t.teds_read)}) | {_f(_mean(t.teds))} ({len(t.teds)}) |")
    if ocr:
        t = transcriptions(measure, {it.sha: ocr.get(it.sha, "") for it in measure})
        out.append(f"| RapidOCR | {_ratio(t.read, t.n)} | {_f(_mean(t.cer_read), 3)} "
                   f"| {_f(median(t.cer_read) if t.cer_read else None, 3)} | {_f(_mean(t.cer_all), 3)} "
                   f"| {_f(_mean(t.wer_all), 3)} | {_f(_mean(t.teds_read))} ({len(t.teds_read)}) | {_f(_mean(t.teds))} ({len(t.teds)}) |")

    out += ["", "## Velocità e tutte le 420", "",
            "Immagini al secondo nella sola lettura del modello, su una GPU, con le immagini date al modello a gruppi "
            "(la macchina è condivisa: i tempi sono indicativi). Tipo su tutte le immagini, messa a punto compresa, con "
            "la soglia della fase.", "",
            "| Modello | Gruppo | Immagini al secondo | Caricamento (s) | Precisione (tutte le 420) "
            "| Richiamo (tutte le 420) | F1 |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for name, data in models.items():
        k = kinds(items, data["risposte"], threshold)
        speed = data["immagini"] / data["secondi"] if data.get("secondi") else None
        out.append(f"| {name} | {data.get('gruppo', 64)} | {_f(speed, 1)} | {_f(data.get('caricamento_s'), 0)} "
                   f"| {_f(k.precision)} ({_ratio(k.tp, k.tp + k.fp)}) | {_f(k.recall)} ({_ratio(k.tp, k.tp + k.fn)}) "
                   f"| {_f(k.f1)} |")
    return "\n".join(out) + "\n"
