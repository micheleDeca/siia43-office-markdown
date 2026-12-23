# Immagini: piano e divisione del lavoro

*Michele, 23 dicembre 2026. Da rivedere insieme ad Antonio prima di toccare `contracts.py`.*

## Cosa ha detto il prof

> In teoria l'immagine dovrebbe essere inviata a un OCR e, nel caso venga estratto del testo, andrebbe inserito il testo nel documento; altrimenti andrebbe inserito un riferimento all'immagine e l'immagine salvata da qualche parte. Docling ha strumenti potenti di OCR […] il problema è che risulta estremamente lento. Altrimenti bisogna provare a optare per LLM leggeri che, data un'immagine, estraggono il testo.

## La regola

Un modello leggero che legge immagini (VLM) guarda ogni immagine e dice di che tipo è:

| Tipo | Esempi | Cosa finisce nel Markdown |
| --- | --- | --- |
| **testo** | pagina scansionata, testo incollato come immagine, tabella fotografata | la trascrizione in Markdown, tabelle comprese, al posto dell'immagine |
| **immagine** | foto, schema, grafico, logo grande, immagine con qualche scritta | il link all'immagine salvata; se dentro c'è del testo, va nel testo alternativo: `![Vendite 2024; Q1 120; …](../_immagini/ab12….png)` |
| **decorativa** | icone, puntini, linee: sotto i 64×64 pixel | niente: non si salva e non va al modello |

Decisioni prese da Michele il 23-12: il testo delle immagini miste va nel testo alternativo; le immagini minuscole spariscono.

## Quante sono

Su 300 `.docx` e 300 `.pptx` veri presi dai corpora: 1,4 immagini per `.docx`, 15 per `.pptx`, un terzo sotto i 20 KB. Sul corpus da 105.348 file, con i 19.000 `.ppt`, sono 200-300 mila immagini prima di togliere doppioni e decorazioni. Il server ha due GPU H200 da 70 GB: un VLM piccolo su GPU ne legge decine al secondo.

## Come funziona: due fasi

1. **Conversione (come oggi).** L'adattatore prende i byte originali di ogni immagine, senza ricodificarli, li salva una volta sola in `USCITA/_immagini/<sha256>.<estensione>` e nel Markdown scrive il link `![](../_immagini/<sha256>.png)`. Se la fase 2 non gira mai, il Markdown è già giusto: le immagini ci sono, come file collegati.
2. **Fase immagini.** Prende le immagini uniche non ancora lette, le passa al VLM sulla GPU a gruppi, controlla le trascrizioni con un OCR classico (contro il testo inventato), e riscrive i Markdown che le contengono, sempre in modo atomico.

Perché due fasi e non dentro i worker: la conversione resta veloce; la GPU è una sola risorsa e lavora meglio a gruppi; il logo ripetuto su 40 diapositive si legge una volta; la fase immagini riprende dopo uno stop come la conversione; si può cambiare modello senza riconvertire niente.

## Contratto proposto (da aggiungere a `contracts.py` se sei d'accordo)

```python
@dataclass
class Picture:            # un'immagine trovata in un documento
    sha256: str
    ext: str              # png, jpg, gif, bmp, tif, webp, emf, wmf
    width: int | None     # None per i formati vettoriali (emf, wmf)
    height: int | None
    data: bytes = field(default=b"", repr=False)   # solo dentro il worker

# Result.images: list[Picture] = []   il convertitore le restituisce con i byte
# Outcome.images: list[Picture] = []  al registro arrivano senza byte (il file è già in _immagini)

ImageKind = Literal["testo", "immagine"]

@dataclass
class ImageJob:           # dal registro (Antonio) alla fase immagini (Michele)
    sha256: str
    path: Path            # USCITA/_immagini/<sha256>.<ext>
    attempt: int

@dataclass
class ImageOutcome:       # dalla fase immagini al registro; è anche la riga del log
    sha256: str
    status: Literal["done", "failed", "quarantined"]
    kind: ImageKind | None
    text: str             # trascrizione (testo) o testo alternativo (immagine)
    model: str | None
    seconds: float
    error_class: str | None = None
    error: str | None = None

class ImageSource(Protocol):   # lo implementa Antonio (registro)
    def next_images(self, n: int) -> list[ImageJob]: ...
    def report(self, outcome: ImageOutcome) -> None: ...
```

Michele intanto lavora contro un `ImageSource` finto nei test e uno minimo su file, da buttare quando c'è la tabella nel registro.

## Divisione

| Michele | Antonio |
| --- | --- |
| Estrarre le immagini con i byte originali negli adattatori di documenti e presentazioni (Docling, Pandoc, MarkItDown), `.doc` e `.ppt` compresi | Tabella delle immagini nel registro (`ImageSource`): stati, ripresa, tentativi, quarantena; legame file → immagini da `Outcome.images` |
| Salvare le immagini in `_immagini` e mettere i link nel Markdown | Eventi nel log e conteggi nel resoconto (trascritte, immagini, decorative, fallite) |
| Ambiente GPU, worker del VLM a gruppi, domanda al modello, limiti di tempo | Riga di comando per la fase immagini; immagini e trascrizioni nella pagina web |
| Raster dei formati vettoriali (EMF, WMF) con LibreOffice | Immagini dentro i fogli di calcolo |
| Controllo delle trascrizioni con un OCR classico | **Insieme di riferimento:** ~300 immagini dal corpus, etichettate testo o immagine, con la trascrizione giusta per quelle di testo; metà per mettere a punto, metà per misurare |
| Confronto dei modelli per velocità sulla GPU; riscrittura dei Markdown a fine fase | Metriche: tipo giusto, errori di trascrizione (CER), tabelle |
| Fase immagini sul corpus grande: tempo, uso delle GPU | Sezione della relazione sulla misura |

**Insieme:** il contratto qui sopra, la domanda al modello, la scelta del modello (velocità di Michele più qualità di Antonio), la sezione della relazione.
