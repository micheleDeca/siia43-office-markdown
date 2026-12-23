# Divisione dei compiti SIIA-43

10 dicembre 2026 · Antonio Bottalico

Il lavoro è diviso in due metà con la stessa forma: ognuno porta una famiglia di formati dall'inizio alla fine e un pezzo dell'infrastruttura. Le due metà valgono 28 giorni stimati ciascuna e si parlano solo attraverso un file di contratti scritto insieme il primo giorno.

## Le due metà

Ogni riga è lo stesso tipo di lavoro, fatto da ognuno sui propri formati.

| Attività | Antonio: fogli di calcolo e stato della pipeline | Giorni (stima) | Michele: documenti, presentazioni ed esecuzione | Giorni (stima) |
| --- | --- | --- | --- | --- |
| Insieme di riferimento | 60 fogli annotati a mano, anche in versione .ods e .xls | 4 | 60 documenti e presentazioni annotati a mano, anche in versione .odt, .doc, .odp e .ppt | 4 |
| Benchmark dei tool e metriche | MarkItDown, Docling e calamine su FUSE, Enron e i fogli di GovDocs1; metrica: celle ritrovate nella riga e colonna giuste | 4 | MarkItDown, Pandoc e Docling sui documenti di GovDocs1; metriche: distanza di edit, titoli, elenchi, TEDS sulle tabelle | 4 |
| Convertitore | Serializzatore dei fogli su calamine: una sezione per foglio, rilevamento delle tabelle, intestazioni unite, valori, divisione in blocchi | 10 | Adattatori per Docling, Pandoc e MarkItDown; tabelle con celle unite appiattite o in HTML; titolo perso da Pandoc; note del relatore | 6 |
| Infrastruttura | Scansione (hash, tipo reale, duplicati), registro SQLite, ripresa dopo uno stop, log JSON, report finale, comando principale | 6 | Router e file di regole, pool di worker (processi persistenti, riciclo, timeout, limite di memoria, tool di riserva), pool LibreOffice per .doc e .ppt, controlli, scrittura atomica | 10 |
| Prova su larga scala | Interruzioni forzate e ripresa: nessun file perso o convertito due volte | 2 | Curva di scalabilità con 1, 2, 4, 8 e più worker | 2 |
| Report | Capitolo su fogli di calcolo e ripresa | 2 | Capitolo su documenti, presentazioni e prestazioni | 2 |
| **Totale** | | **28** | | **28** |

I giorni sono stime: servono a confrontare le due metà, non a fissare scadenze.

## Perché è equa

- **Stessa forma:** ognuno ha un insieme di riferimento, un benchmark, un convertitore, un pezzo di infrastruttura, una prova su larga scala e un capitolo del report.
- **Pesante più leggero:** Antonio ha il convertitore più pesante (il serializzatore da zero, 10 giorni) e l'infrastruttura più leggera (6). Michele ha il convertitore più leggero, perché parte da tool esistenti (6), e l'infrastruttura più pesante (10).
- **Scambiabile:** le due metà si possono scambiare in blocco, se Michele preferisce i fogli di calcolo.
- **Ribilanciamento:** a metà lavoro confrontiamo le stime con i giorni reali. Se una metà supera l'altra di più di 3 giorni, un compito passa all'altro: per esempio il report finale o il pool LibreOffice.

## Chi possiede cosa

![Pipeline: ogni pezzo colorato per proprietario](divisione-compiti-diagramma.png)

Il serializzatore dei fogli di Antonio gira dentro il pool di worker di Michele: si incontrano solo attraverso l'interfaccia `Converter`. Registro ed esecuzione si scambiano soltanto `Job` e `Outcome`.

## Come si lavora senza l'altro

Le due metà si toccano solo nel file `contracts.py`, scritto insieme il primo giorno. Dopo si cambia solo se siamo d'accordo tutti e due.

```python
# contracts.py
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Protocol

Kind = Literal["docx", "odt", "doc", "pptx", "odp", "ppt", "xlsx", "xls", "ods", "unknown"]

@dataclass
class Job:              # dal registro (Antonio) all'esecuzione (Michele)
    id: int
    path: Path
    sha256: str
    kind: Kind          # tipo reale, letto dai primi byte
    attempt: int

@dataclass
class Result:           # da ogni convertitore all'esecuzione
    markdown: str
    tool: str           # nome e versione, es. "sheets 0.1"
    warnings: list[str] = field(default_factory=list)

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

class JobSource(Protocol):   # lo implementa Antonio (registro)
    def next_jobs(self, n: int) -> list[Job]: ...
    def report(self, outcome: Outcome) -> None: ...

class Executor(Protocol):    # lo implementa Michele (router e worker)
    def run(self, source: JobSource) -> None: ...
```

Nel frattempo ognuno prova il proprio lavoro con pezzi finti al posto di quelli dell'altro:

- **Antonio** prova registro e ripresa con un esecutore finto: un ciclo semplice in un solo processo, con un convertitore che aspetta un tempo a caso e ogni tanto fallisce. Il serializzatore si prova da solo, da riga di comando.
- **Michele** prova router e worker con una lista di `Job` in memoria al posto del registro, e con convertitori finti che si bloccano o consumano troppa memoria, per verificare timeout e limiti.
- Ognuno registra i propri convertitori con un nome. Il file di regole del router li richiama per nome: `sheets` è di Antonio, `docling`, `pandoc` e `markitdown` sono di Michele.

## Cartelle del repository

Ognuno modifica solo le proprie cartelle, così non ci sono conflitti su git. Ognuno lavora sul proprio branch e fa merge su `main` quando i test passano.

```text
siia43/
  contracts.py              insieme
  pipeline/
    scan.py                 Antonio
    registry.py             Antonio
    log.py                  Antonio
    report.py               Antonio
    router.py               Michele
    workers.py              Michele
    libreoffice.py          Michele
    checks.py               Michele
  converters/
    sheets/                 Antonio
    documents/              Michele
  eval/
    sheets/                 Antonio
    documents/              Michele
  config/routing.yaml       Michele
  cli.py                    Antonio
  tests/fakes.py            insieme
```

## Momenti di lavoro insieme

Sono tre, e fuori da questi ognuno procede da solo.

1. **Primo giorno, mezza giornata:** scriviamo `contracts.py` e `tests/fakes.py`, e fissiamo l'elenco dei tipi in `Kind` e il formato del file di regole.
2. **A metà lavoro, mezza giornata:** prima integrazione, cioè il registro di Antonio con i worker di Michele e i convertitori veri su un campione di 1.000 file. Confrontiamo i giorni reali con le stime e, se serve, ribilanciamo.
3. **Alla fine, 2 giorni:** prova su oltre 100.000 documenti con tutta la pipeline. Poi scriviamo insieme introduzione e conclusioni del report.
