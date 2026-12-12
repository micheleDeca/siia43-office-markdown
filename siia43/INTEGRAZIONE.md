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

## Punti aperti da decidere insieme

1. `Kind` non ha `rtf` e `html`, che però hanno regole in `routing.yaml`: oggi arrivano come `unknown` e funzionano grazie a `sniff_unknown`. Va bene così o li aggiungiamo a `contracts.py`?
2. `.xlsb`: nessun convertitore lo legge, finisce in quarantena come `UnsupportedFormat`. Si potrebbe passare da LibreOffice (xlsb → xlsx).
3. `routing.yaml` cita `eval/documents/RISULTATI.md`, che non c'è ancora.
4. Non c'è ancora un repository git: i corpora e `riferimento-fogli/` (file originali) non vanno caricati, le annotazioni `.md` sì.
5. Il disco `/mnt/dati` è virtiofs: la prima scansione di Enron (15.929 file, 1,9 GB) richiede circa 2 minuti per leggere e fare l'impronta, la seconda 1,5 s. Anche la copia dei file nello scratch dei worker passa da lì.
6. Il campione di 1.000 file per l'integrazione: proposta 400 fogli (Enron, NapierOne, GovDocs), 600 documenti e presentazioni (docx-corpus, GovDocs, NapierOne, compresi i PASSWORD e NOMAGIC).

## Lavoro di Antonio ancora da fare (seconda metà)

- Prova di interruzione e ripresa su larga scala.
- Capitolo della relazione.
