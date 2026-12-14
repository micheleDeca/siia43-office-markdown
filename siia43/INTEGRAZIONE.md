# Verso la prima integrazione (metà lavoro)

Stato della metà di Antonio al momento in cui serve la prima integrazione sul campione di 1.000 file. Le parti di Michele non sono state toccate: solo file nuovi nelle cartelle di Antonio e in `tests/`.

## Cosa c'è

| Pezzo | File | Note |
| --- | --- | --- |
| Convertitore dei fogli | `converters/sheets/` | `SheetsConverter`, già indicato in `config/routing.yaml`; opzioni `tables` (flat/html), `chunk_rows` (200), `max_rows`, `hidden` |
| Scansione | `pipeline/scan.py` | tipo dai primi byte, sha256 in parallelo, incrementale |
| Registro | `pipeline/registry.py` | SQLite WAL, è la `JobSource`; ripresa, nuovi tentativi, quarantena, doppioni |
| Log | `pipeline/log.py` | JSON a righe; `JsonLog.attempt` è il gancio `on_event` del `WorkerPool` |
| Resoconto | `pipeline/report.py` | `report.md` e `report.json` dal registro |
| Riga di comando | `cli.py` | `run`, `scan`, `report`; stato in `USCITA/_siia43/` |
| Valutazione fogli | `eval/sheets/` | `synth.py`, `metrics.py`, `bench.py`, `sample.py`, `RISULTATI.md` |
| Test | `tests/test_sheets.py`, `test_registry.py`, `test_cli.py`, `test_sheets_eval.py`, `cli_fakes.py` | 36 test; tutta la suite (anche quelli di Michele) passa |

Uso:

```
python -m siia43.cli run INGRESSO USCITA --workers 32
python -m siia43.cli report USCITA
```

`eval/documents/run_folder.py` serviva "finché non c'è cli.py": ora si può usare la CLI.

## Come le due metà si parlano (da verificare insieme)

- `next_jobs` dà `Job.path` relativo alla cartella di ingresso e `Job.attempt` che parte da 1. Il tentativo si conta quando il job viene preso.
- `report`: un esito per job in lavorazione, altrimenti `KeyError` (come `ListSource`). Un `failed` torna in coda; se il tentativo era l'ultimo il registro lo mette comunque in quarantena, qualunque cosa dica l'esecuzione.
- `WorkerPool.stop()`: dopo che `run()` ritorna, la CLI chiama `registry.release()` e i job presi e mai iniziati tornano `todo` senza costi. Dopo una caduta brusca (kill -9) li rimette in coda `recover()` all'avvio, contando un'interruzione; a 3 interruzioni il file va in quarantena (`Interrupted`).
- Doppioni (stesso sha256): se ne dà ai worker uno solo; quando è fatto il registro copia il suo Markdown agli altri (`error_class = Duplicate`), se va in quarantena ci vanno anche loro.
- File `unknown` con estensione d'ufficio (RTF, HTML travestiti, .docx cifrati, .xlsb) vanno ai worker: li riconoscono `sniff_unknown` e `is_encrypted`. I file non d'ufficio sono `skipped` e non si aprono.
- La cartella di uscita non può stare dentro quella di ingresso (la CLI si rifiuta).

## Punti decisi insieme (11–14 dicembre)

1. `rtf`, `html` e `xlsb` sono in `Kind`; `scan.py` li riconosce subito dai primi byte (con `sniff_unknown` di Michele) e l'estensione `.xlsb` è tra quelle d'ufficio.
2. `.xlsb`: LibreOffice in .xlsx e poi il convertitore dei fogli; se LibreOffice fallisce, lettura diretta.
3. `eval/documents/RISULTATI.md` c'è.
4. Repository git in `/mnt/dati/semantics`, tutti e due su `main`, ognuno aggiunge solo i propri file.
5. Disco lento: le copie di lavoro del pool stanno in `/tmp`; i tempi della prima scansione si riportano a parte.
6. Campione: `eval/campione_integrazione.py`, 1.000 file con seme fisso.

## Prova d'integrazione (14 dicembre 2026)

Campione di 1.000 file (`python -m siia43.eval.campione_integrazione /mnt/dati/semantics/campione-integrazione`): 411 fogli (Enron, NapierOne, GovDocs1, gli 11 .xlsb di Apache POI) e 589 documenti e presentazioni (docx-corpus, NapierOne compresi 60 file con password e 20 NOMAGIC, GovDocs1 compresi i 4 .rtf). 32 worker, tetto di memoria 100 GB.

| Prova | Risultato |
| --- | --- |
| Prima passata | 1.000 file in 41 s (24 file/s): 919 convertiti, 81 in quarantena, uscita 0 |
| Quarantena | 61 `Encrypted` (i 60 con password e il .xlsb con password), 20 `UnsupportedFormat` (i NOMAGIC): tutti e soli quelli attesi |
| Strade del router | fogli: 400 dal convertitore dei fogli, 10 .xlsb via LibreOffice + fogli, nessuno alle riserve; .docx: 185 Docling, 40 Pandoc (note a piè di pagina); .doc: 99 LibreOffice + Docling, 11 LibreOffice + Pandoc; .ppt e .rtf: LibreOffice + Docling; .pptx: Docling |
| Seconda passata | scansione 0,25 s, niente da rifare |
| Ctrl-C a 300 esiti | arresto ordinato in 8 s, uscita 1, i job presi tornano in coda senza costi |
| `kill -9` a 600 esiti, worker compresi | nessun processo rimasto; alla ripresa 102 file rimessi in coda, nessuno in quarantena |
| Ripresa fino alla fine | stessi stati della prima passata per tutti i 1.000 file, nessun file convertito due volte, 917 Markdown su 919 identici byte per byte |

I 2 Markdown diversi sono .doc di NapierOne con un campo "nome del file": LibreOffice lo aggiorna e ci scrive il percorso della copia di lavoro (`/tmp/siia43-run-…/job-541/source.doc`), che cambia a ogni esecuzione. È da correggere nel pool LibreOffice (nome originale nella copia di lavoro, o campi non aggiornati).

## Lavoro di Antonio ancora da fare (seconda metà)

- Prova di interruzione e ripresa su larga scala (oltre 100.000 file, quando ci sono i corpora).
- Le cause d'errore rimaste nel convertitore dei fogli (`eval/sheets/RISULTATI.md`, sezione 3).
- Capitolo della relazione.
