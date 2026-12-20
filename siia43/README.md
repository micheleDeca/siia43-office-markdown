# SIIA-43: da documenti Office a Markdown

Converte una cartella di documenti Office e OpenDocument in un Markdown per documento, nello stesso albero di cartelle. Il tool si sceglie in base al formato e al contenuto del documento. La conversione riparte da dove si era fermata e registra ogni operazione.

| Formato | Come si converte |
| --- | --- |
| .docx, .odt | Docling; Pandoc se il documento ha note a piè di pagina; MarkItDown come riserva |
| .pptx, .odp | Docling, poi MarkItDown |
| .doc, .rtf, .ppt | LibreOffice in .docx o .pptx, poi come sopra |
| .xlsx, .xls, .ods | il convertitore dei fogli su calamine, poi MarkItDown e Docling |
| .xlsb | LibreOffice in .xlsx, poi il convertitore dei fogli |

Le regole sono in `config/routing.yaml`. Le misure che le giustificano sono in `eval/documents/RISULTATI.md` e in `eval/sheets/RISULTATI.md`.

## Installazione

```
python3.12 -m venv .venv
.venv/bin/pip install -r siia43/requirements.txt
sudo apt install libreoffice-core libreoffice-writer libreoffice-calc libreoffice-impress python3-uno
```

## Uso

```
python -m siia43.cli run INGRESSO USCITA --workers 32
python -m siia43.cli report USCITA
```

- `run` scansiona l'ingresso, converte i file nuovi o cambiati e scrive `USCITA/percorso/nome.ext.md`.
- Registro, log JSON e resoconto stanno in `USCITA/_siia43/`.
- Se la conversione viene interrotta, con Ctrl-C o con un'uscita brusca, basta rilanciare lo stesso comando: rifà solo ciò che manca.
- I file che nessun tool riesce a convertire, o protetti da password, vanno in quarantena con il motivo.

Altre opzioni:

- `--workers`: di norma uno per CPU.
- `--office-workers`: quanti worker possono usare LibreOffice, di norma 3/4.
- `--scratch`: dove vanno le copie di lavoro, di norma `/tmp`. Conviene un disco locale.
- `--limit`: converte al massimo tanti file e poi si ferma.

## Interfaccia web

```
python -m siia43.web            stampa un link con il codice d'accesso: http://127.0.0.1:8780/?codice=...
```

Serve per provare l'applicazione intera senza la riga di comando. Si caricano dei file, anche cartelle intere trascinandole nella pagina, oppure si indica una cartella già sul disco. Poi si lancia la conversione e si guarda il risultato.

- La conversione la fa `siia43.cli run`, in un processo a parte: scansione, registro, worker, router, LibreOffice e riserve sono quelli veri.
- La pagina mostra in diretta i conteggi per stato e le righe della riga di comando.
- Per ogni file mostra convertitore, tempo, memoria, errore, i tentativi presi dal log, il Markdown (reso e come testo) e, per i fogli di calcolo, le celle originali. C'è anche il resoconto.
- Ci sono tre pulsanti: "Ferma" fa come Ctrl-C, "Interrompi di colpo" come kill -9, "Riprendi" rilancia lo stesso comando. Così si vede la ripresa.
- Le prove stanno in `~/.cache/siia43-web` (si cambia con `--cartella`). Il server ascolta solo su questa macchina e chiede il codice d'accesso.

**Sul server del progetto** le conversioni grandi vanno lanciate dentro un tetto di memoria:

```
systemd-run --user --scope -p MemoryMax=100G -p MemorySwapMax=0 -- .venv/bin/python -m siia43.cli run ...
```

La pipeline lascia libero il 20% della memoria, ma se il sistema va in sofferenza `systemd-oomd` chiude l'intera sessione dell'utente. Il tetto limita il danno alla sola conversione. Con 64 worker servono circa 60 GB.

## Struttura

```
contracts.py                tipi scambiati tra le due metà (Job, Outcome, Converter, Kind)
cli.py                      riga di comando
web.py, web.html            interfaccia web per provare la pipeline
config/routing.yaml         regole del router
pipeline/
  scan.py                   tipo reale dai primi byte, impronta, file nuovi e cambiati
  registry.py               registro SQLite: ripresa, tentativi, quarantena, doppioni
  log.py, report.py         log JSON e resoconto
  router.py                 dal formato e dal contenuto ai tentativi da fare
  workers.py, worker.py     pool di processi: tempi, memoria, riciclo, riserve
  libreoffice.py            LibreOffice sempre acceso dentro il worker
  checks.py, output.py      controlli sull'uscita, scrittura atomica
converters/
  documents/                adattatori per Docling, Pandoc e MarkItDown
  sheets/                   convertitore dei fogli di calcolo
eval/
  documents/, sheets/       benchmark, metriche e RISULTATI.md
tests/                      pytest; fakes.py contiene i convertitori finti
```

## Test

```
systemd-run --user --scope -q -p MemoryMax=24G -p MemorySwapMax=0 -- .venv/bin/python -m pytest -q siia43/tests
```

Alcuni test usano LibreOffice o i file pubblici in `../corpora`, e senza vengono saltati.
