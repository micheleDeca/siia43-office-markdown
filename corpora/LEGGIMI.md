# Corpora di prova

File pubblici scaricati il 10 dicembre 2026. Sono dati non fidati: si aprono solo con la pipeline (macro
disattivate), non a mano. Da non caricare su git.

- `govdocs1/`: cartella 000 di GovDocs1 (digitalcorpora.org), circa 1.000 file misti da siti .gov
- `napierone/`: sottoinsiemi "tiny" di NapierOne, 100 file per formato; `PASSWORD` = protetti, `NOMAGIC` = primi byte rovinati
- `docx-corpus/`: 300 .docx italiani da docxcorp.us, presi dall'inizio del loro elenco
- `xlsb-poi/`: gli 11 .xlsb dei file di prova di Apache POI (github.com/apache/poi, `test-data/spreadsheet`), scaricati il 12 dicembre 2026; `protected_passtika.xlsb` ha la password, `Simple.xlsb` fa andare in panico calamine

Aggiunti il 18 dicembre 2026 con `siia43/eval/scarica_corpora.py` (elenco con sha256 in `ELENCO-100k.tsv`, registro in `scaricamento.log`):
- `govdocs1/001` … `govdocs1/300`: archivi 001-300 di GovDocs1, tenuti solo i file Office
- `napierone/*-total`: set completi di NapierOne (5.000 file per formato), più `DOC-` e `DOCX-PASSWORD-small` e `-NOMAGIC-small`
- `docx-corpus/00` … `ff`: 100 .docx scelti a caso dall'elenco completo; poi docxcorp.us ha bloccato i download (429 per 13 ore)
