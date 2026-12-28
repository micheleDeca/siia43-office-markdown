# SIIA-43: pipeline di conversione da documenti Office a Markdown

Antonio Bottalico e Michele De Carolis, corso SIIA 2026/2027, tutor prof. Basile.

La pipeline prende una cartella di documenti Office e OpenDocument e scrive un file Markdown per ogni documento, nello stesso albero di cartelle. Per ogni formato sceglie il tool che conserva meglio la struttura, passa a un tool di riserva se il primo fallisce o perde testo, riparte da dove si era fermata dopo uno stop e registra ogni operazione.

**Versione breve (7 pagine): [`report/sintesi.pdf`](report/sintesi.pdf)**: come funziona, cosa abbiamo fatto e perché, con schemi e grafici.

La relazione completa è [`report/main.pdf`](report/main.pdf) (26 pagine): introduzione, documenti e presentazioni, fogli di calcolo e registro, conclusioni.

**Technical report in English (10 pages): [`report/technical-report.pdf`](report/technical-report.pdf)**: architecture, converters, fault tolerance, scale, images, evaluation.

## I requisiti del task e dove sono soddisfatti

La consegna del prof è in [`docs/consegna-del-prof.txt`](docs/consegna-del-prof.txt).

| Requisito | Come | Dove si vede |
| --- | --- | --- |
| Conservare la struttura | titoli, elenchi, tabelle, note e diapositive in Markdown; fedeltà misurata su documenti sintetici e su 60 documenti veri con riferimento | relazione, cap. 1 e 2; [`siia43/eval/documents/RISULTATI.md`](siia43/eval/documents/RISULTATI.md), [`siia43/eval/sheets/RISULTATI.md`](siia43/eval/sheets/RISULTATI.md) |
| Scalare oltre 100.000 documenti | worker in processi separati; prova su 105.348 file Office pubblici: 100.442 convertiti in 70 minuti con 64 worker | relazione, cap. 1, «Prestazioni»; `RISULTATI.md` dei documenti, sez. 7 |
| Resistere a errori, stop e riavvii, con log | registro SQLite, scrittura atomica, quarantena, log JSON di ogni operazione; nella prova grande un Ctrl-C, un `kill -9` e un LibreOffice ucciso, senza file persi né doppi | relazione, cap. 2; [`siia43/INTEGRAZIONE.md`](siia43/INTEGRAZIONE.md) |
| Più tool, scelti per tipo di documento | router con regole in [`siia43/config/routing.yaml`](siia43/config/routing.yaml): Docling, Pandoc, MarkItDown, LibreOffice per i formati vecchi, un convertitore nostro per i fogli | relazione, cap. 1, «Come la pipeline sceglie il tool» |
| Massime prestazioni | da 2,4 a 92 documenti al secondo passando da 1 a 64 worker; Docling e MarkItDown da soli convertono il 34% e il 45% dei file, la pipeline il 95% | relazione, figure 1.5–1.7 |
| Analisi dei tool esistenti | prove preliminari e confronto per formato | [`docs/proposta.md`](docs/proposta.md), [`prove-preliminari/`](prove-preliminari/) |

## Formati

| Formato | Tool, in ordine |
| --- | --- |
| .docx, .odt | Docling; Pandoc se ci sono note a piè di pagina; MarkItDown come riserva |
| .pptx, .odp | Docling, poi MarkItDown |
| .doc, .rtf, .ppt | LibreOffice li porta in .docx o .pptx, poi come sopra |
| .xlsx, .xls, .ods | il convertitore dei fogli, poi MarkItDown e Docling |
| .xlsb | LibreOffice in .xlsx, poi il convertitore dei fogli |

PDF, immagini e altri file non si convertono: si contano come «saltati» nel resoconto. Le immagini dentro i documenti invece si salvano in `USCITA/_immagini/` e, con una GPU, un modello le legge: quelle di solo testo diventano testo nel Markdown (vedi [`siia43/README.md`](siia43/README.md), «Immagini»).

## Installazione

Python 3.12 su Linux:

```
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
sudo apt install libreoffice-core libreoffice-writer libreoffice-calc libreoffice-impress python3-uno
```

## Uso

```
.venv/bin/python -m siia43.cli run INGRESSO USCITA --workers 8     # converte; rilanciato, riprende
.venv/bin/python -m siia43.cli images USCITA --gpu 0              # legge le immagini (serve SIIA43_GPU_PYTHON)
.venv/bin/python -m siia43.cli report USCITA                       # resoconto
.venv/bin/python -m siia43.web                                     # pagina web per provarla
```

In `USCITA` ci sono i `.md` e la cartella `_siia43/` con registro, log e resoconto. Dettagli e opzioni: [`siia43/README.md`](siia43/README.md).

## Come rifare le misure

| Cosa | Comando |
| --- | --- |
| Tutte le prove automatiche | `.venv/bin/python -m pytest -q siia43/tests` |
| Fedeltà su documenti e presentazioni | `.venv/bin/python -m siia43.eval.documents.bench …` (vedi `RISULTATI.md` dei documenti) |
| Fedeltà sui fogli | `.venv/bin/python -m siia43.eval.sheets.bench …` (vedi `RISULTATI.md` dei fogli) |
| Lettura delle immagini | `$SIIA43_GPU_PYTHON -m siia43.eval.images.bench leggi MODELLO`, poi `.venv/bin/python -m siia43.eval.images.bench misura` (vedi [`siia43/eval/images/RISULTATI.md`](siia43/eval/images/RISULTATI.md)) |
| Scaricare i corpora pubblici | `python -I siia43/eval/scarica_corpora.py corpora` (fonti in [`corpora/LEGGIMI.md`](corpora/LEGGIMI.md)) |
| Prova su oltre 100.000 file | `.venv/bin/python -m siia43.eval.prova_grande corpora prova-100k/principale --workers 64` |
| Relazione | `cd report && latexmk -pdf main.tex`; le figure si rifanno con gli script in `report/figures/src` |

I corpora (109 GB) e i risultati della prova grande non sono nel repository: si scaricano e si rifanno con i comandi sopra.

Non sono pubblicati nemmeno i Markdown di riferimento dei 120 file veri (60 documenti e presentazioni, 60 fogli): trascrivono documenti reali e contengono nomi e indirizzi email di persone. Nel repository ci sono la guida con cui sono stati scritti e l'elenco dei file, presi da corpora pubblici; i riferimenti si possono chiedere agli autori. Lo stesso vale per le copie e le trascrizioni delle 420 immagini di riferimento.

## Struttura

```
siia43/                  il codice
  cli.py                 riga di comando
  web.py, web.html       pagina web per provarla
  contracts.py           i tipi condivisi tra le due metà
  config/routing.yaml    le regole del router
  pipeline/              scansione, registro, log, router, worker, LibreOffice, controlli, scrittura, resoconto
  converters/            adattatori di Docling, Pandoc e MarkItDown; convertitore dei fogli
  eval/                  benchmark, metriche, campioni, prova grande, download dei corpora
  tests/                 prove automatiche
report/                  la relazione in LaTeX, con figure e script delle figure
riferimento-documenti/   guida per scrivere i riferimenti, elenco dei 60 documenti e presentazioni, esito del controllo
riferimento-fogli/       guida e elenco dei 60 fogli
riferimento-immagini/    guida e elenco delle 420 immagini di riferimento
prove-preliminari/       le prove sui tool fatte per la proposta
corpora/LEGGIMI.md       da dove vengono i corpora e come scaricarli
docs/                    consegna, proposta, divisione dei compiti, note di lavoro tra noi due
```

## Chi ha fatto cosa

La divisione è in [`docs/divisione-dei-compiti.md`](docs/divisione-dei-compiti.md).

- **Antonio:** convertitore dei fogli, scansione, registro, log, resoconto, riga di comando, pagina web, valutazione dei fogli, capitolo 2 della relazione; per le immagini: registro, riga di comando, pagina web, immagini nei fogli, insieme di riferimento e misura.
- **Michele:** adattatori di Docling, Pandoc e MarkItDown, router, worker, LibreOffice, controlli, scrittura atomica, valutazione di documenti e presentazioni, prova su oltre 100.000 file, capitolo 1 della relazione.
- **Insieme:** proposta, contratti tra le due metà, introduzione e conclusioni.

## Licenza

MIT: vedi [`LICENSE`](LICENSE). Vale per il codice e i documenti di questo repository; gli strumenti che la pipeline usa (Docling, Pandoc, MarkItDown, LibreOffice, i modelli Qwen) hanno le loro licenze. I corpora non sono nel repository.
