# Prove preliminari: riesecuzione ripetibile

Versione portabile di `../make_samples.py`, `../run_tools.py` e `../run_docling.py`. Nel codice non ci sono percorsi fissi. Anche i file OpenDocument e legacy si generano da script, e c'è in più la prova con calamine.

## Ambiente

```bash
cd /mnt/dati/semantics
python3 -m venv .venv
.venv/bin/pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
.venv/bin/pip install "markitdown[all]==0.1.10" "docling==2.156.0" pypandoc_binary \
    python-calamine python-docx openpyxl python-pptx odfdo
```

Serve anche LibreOffice (`soffice`) nel PATH. `pypandoc_binary` include già Pandoc 3.9.

## Esecuzione

```bash
cd prove-preliminari/rerun
../../.venv/bin/python make_samples.py   # crea samples/ (9 file)
../../.venv/bin/python run_tools.py      # crea output/*.md e output/results.json
```

- Ogni conversione gira in un **processo nuovo** (`convert_one.py`). Così un crash resta isolato e la memoria di picco misurata è quella del solo tool.
- Di default i processi sono fissati sulle CPU 0 e 1, per confrontare i tempi con la VM a 2 vCPU della proposta. Con `--cpus ''` il vincolo si toglie.
- `results.json` riporta per ogni coppia (file, tool):
  - `process_sec`: tempo totale del processo, avvio e import compresi;
  - `convert_sec`: tempo della sola conversione, quello che conta con worker persistenti;
  - `peak_mb`, `ok`, `chars`, ed `error` se la conversione fallisce.
- calamine viene provato solo sui fogli di calcolo (.xlsx, .xls, .ods). Fa una lettura diretta e una serializzazione ingenua: un titolo e una tabella per foglio, senza rilevare le tabelle né gestire le celle unite. È il limite inferiore di tempo per il nostro serializzatore.
