# Fogli di calcolo: risultati a metà lavoro

Misure dell'11 dicembre 2026 sulla macchina del progetto (64 CPU, disco `/mnt/dati` virtiofs). Ogni tool gira in un suo processo e converte i file uno dopo l'altro: tempi da worker caldo, memoria come picco del processo (import compresi). Comandi in fondo.

## 1. Fedeltà su cartelle di lavoro sintetiche

60 cartelle di lavoro generate con `synth.py --seed 1`, ognuna in .xlsx, .xls e .ods, con il Markdown atteso. Contengono i casi difficili: tabelle non in A1, titoli sopra, intestazioni su due righe con celle unite, celle unite in verticale nel corpo, più tabelle nello stesso foglio, tabelle senza intestazione, note, fogli nascosti e vuoti, 4 tabelle da 3.000 a 20.000 righe.

| Tool | Tipo | Falliti | Mediana s | p95 s | Picco MB | Celle | Intestazioni | Valori | Tabelle | Fogli | TEDS |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| sheets (nostro) | xlsx | 0 | 0.0009 | 0.073 | 50 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| sheets (nostro) | xls | 0 | 0.0005 | 0.045 | 50 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| sheets (nostro) | ods | 0 | 0.0021 | 0.235 | 50 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| MarkItDown | xlsx, xls | 0 | 0.030 | 2.26 | 292 | 0.155 | 0.102 | 0.939 | 0.693 | 1.000 | 0.493 |
| MarkItDown + adattatore | xlsx, xls | 0 | 0.051 | 2.33 | 266 | 0.155 | 0.102 | 0.939 | 0.693 | 1.000 | 0.493 |
| Docling | xlsx | 0 | 0.009 | 1.36 | 546 | 0.450 | 0.437 | 0.915 | 0.891 | 0.000 | 0.898 |
| Docling + adattatore | xlsx | 0 | 0.009 | 1.35 | 550 | 0.558 | 0.547 | 0.915 | 0.960 | 0.000 | 0.906 |
| Pandoc | xlsx | 60 su 60 | – | – | 138 | – | – | – | – | – | – |

Le metriche (`metrics.py`): **Celle** è la quota di celle ritrovate nella riga giusta e sotto l'intestazione giusta; **Intestazioni** i nomi di colonna ritrovati, composti compresi ("Q1 · Gen"); **Valori** i valori ritrovati ovunque; **Tabelle** il rapporto tra numero di tabelle; **Fogli** l'F1 sui nomi dei fogli.

Come leggerla:

- **Il nostro 1.000 è un tetto, non una misura.** Generatore e convertitore seguono le stesse regole e li abbiamo scritti noi; questo insieme (seme 1) non è servito a mettere a punto le regole, ma i casi che contiene sono quelli che le regole prevedono. La misura vera è sui 60 fogli reali con riferimento (sezione 3).
- MarkItDown e Docling tengono quasi tutti i valori (0,92–0,94) ma pochissimi al posto giusto (0,16 e 0,45–0,56): mettono tutto il foglio in una tabella, prendono la prima riga come intestazione ("Unnamed: 0" quando è vuota), perdono le intestazioni composte. È proprio la propagazione delle intestazioni che il catalogo chiede.
- Docling perde i nomi dei fogli (Fogli = 0).
- Pandoc 3.9 non apre nessun .xlsx scritto da openpyxl: non segue i percorsi assoluti nel pacchetto (`xl//xl/worksheets/sheet1.xml`). Nessun tool tranne il nostro legge gli .ods; MarkItDown legge gli .xls, Docling e Pandoc no.
- Sulle tabelle grandi il nostro è 30–50 volte più veloce di MarkItDown (0,05 s contro 2–3 s per un .xls da 20.000 righe).

## 2. Robustezza e velocità su fogli reali

570 file reali, senza riferimento: 150 .xlsx e 58 .xls di Enron, 62 .xls di GovDocs1, 100 .xlsx, 100 .xls e 100 .ods di NapierOne.

| Tool | Tipo | File | Falliti | Mediana s | p95 s | Picco MB |
| --- | --- | --- | --- | --- | --- | --- |
| sheets (nostro) | xlsx | 250 | 0 | 0.014 | 0.36 | 346 |
| sheets (nostro) | xls | 220 | 0 | 0.022 | 0.36 | 346 |
| sheets (nostro) | ods | 100 | 0 | 0.099 | 0.82 | 346 |
| MarkItDown | xlsx | 250 | 2 | 0.102 | 8.39 | 3180 |
| MarkItDown | xls | 220 | 11 | 0.077 | 13.81 | 3180 |
| Docling | xlsx | 250 | 0 | 0.059 | 7.98 | 2620 |
| Pandoc | xlsx | 250 | 6 | 0.232 | 6.75 | 135 |

Sui 248 .xlsx che tutti e tre convertono senza errori il tempo totale è 20,5 s per il nostro, 308 s per Docling (15 volte), 352 s per MarkItDown (17 volte); la memoria di picco è 346 MB contro 2,6 e 3,2 GB. Con 64 worker, quella differenza di memoria decide quanti processi stanno sulla macchina.

Su un campione più largo di Enron (3.000 file a caso, solo il nostro convertitore) i file convertiti sono 2.998: mediana 8 ms, massimo 2 s, picco 183 MB. I due che falliscono sono .xlsx con un collegamento esterno rotto, che non aprono né calamine né openpyxl; nella pipeline passano ai convertitori di riserva.

Per arrivarci sono serviti due accorgimenti nel lettore: circa il 2% degli .xlsx Enron (quelli con vecchi fogli di dialogo di Excel 5) calamine li rifiuta, e li rileggiamo con openpyxl in sola lettura, con le celle unite prese dall'XML; in modo completo openpyxl impiegava fino a 75 s su file con una cache pivot da 10 MB, in sola lettura 1–3 s.

## 3. Fogli reali con riferimento

`sample.py` ha scelto 60 fogli reali (30 .xlsx, 15 .xls, 15 .ods; piccoli, medi e grandi in parti uguali) in `/mnt/dati/semantics/riferimento-fogli/`. I riferimenti non vengono dal nostro convertitore: le decisioni di struttura (dove sta ogni tabella, quante righe d'intestazione, cosa è titolo e cosa è nota) sono scritte in `annotazioni.yaml` guardando le celle grezze, e `annotate.py` ne ricava il Markdown con i valori presi dalle celle. Metodo e criteri sono in `ANNOTARE.md`. In tutto 353 tabelle; due file molto ripetitivi (056 e 058) seguono una regola fissa sui marcatori del foglio.

| Tool | Tipo | File | Falliti | Mediana s | p95 s | Picco MB | Celle | Intestazioni | Valori | Tabelle | Fogli | TEDS |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| sheets (nostro) | xlsx | 30 | 0 | 0.0071 | 0.069 | 96 | 0.397 | 0.358 | 0.989 | 0.594 | 1.000 | 0.680 |
| sheets (nostro) | xls | 15 | 0 | 0.0046 | 0.278 | 96 | 0.388 | 0.304 | 0.989 | 0.629 | 1.000 | 0.676 |
| sheets (nostro) | ods | 15 | 0 | 0.0152 | 0.815 | 96 | 0.732 | 0.740 | 1.000 | 0.826 | 1.000 | 0.891 |
| MarkItDown | xlsx | 30 | 0 | 0.092 | 1.12 | 879 | 0.150 | 0.141 | 0.961 | 0.729 | 0.983 | 0.500 |
| MarkItDown | xls | 15 | 1 | 0.050 | 14.37 | 879 | 0.231 | 0.150 | 0.846 | 0.742 | 1.000 | 0.590 |
| Docling | xlsx | 30 | 0 | 0.059 | 6.09 | 1503 | 0.226 | 0.259 | 0.911 | 0.189 | 0.000 | 0.535 |
| Pandoc | xlsx | 30 | 0 | 0.181 | 1.10 | 772 | 0.126 | 0.156 | 0.930 | 0.701 | 1.000 | 0.463 |

Gli adattatori di MarkItDown e Docling danno gli stessi numeri del tool da solo, a parte Tabelle per Docling (0,241). TEDS è calcolato sulle prime 30 righe e 10 colonne di ogni tabella: costa come il cubo delle celle, e su tabelle da 256 colonne richiederebbe ore.

Come leggerla:

- **Questa è la misura vera, ed è molto sotto il tetto della sezione 1.** Il nostro resta il migliore su tutte le metriche di struttura (celle al posto giusto 0,39–0,73 contro 0,13–0,23), tiene quasi tutti i valori (0,99) e non fallisce mai, ma su .xlsx e .xls più di metà delle celle non sta sotto l'intestazione giusta.
- La metrica Celle è severa: se il nome di una colonna non coincide, tutte le celle di quella colonna contano come perse. Un errore sull'intestazione azzera la tabella.
- Sui 58 file che hanno tabelle: 19 sono sopra 0,9 (quasi tutti tabelle semplici, molti .ods di dati aperti), 22 sotto 0,1.
- Pandoc qui apre i .xlsx (sono scritti da Excel, non da openpyxl), ma ne ricava poca struttura.

Le cause principali delle perdite, viste file per file:

1. **Titolo o nota attaccati all'intestazione, senza riga vuota** (015, 031, 055 e simili): finiscono nella tabella come prima riga, l'intestazione non viene riconosciuta e le colonne prendono le lettere.
2. **Riga vuota tra intestazione e dati** (050, 020): l'intestazione resta staccata come testo e la prima riga di dati diventa l'intestazione.
3. **Fogli-modulo e cruscotti** (011, 012, 024, 025, 027, 028): la tabella viene spezzata in molte piccole (025: 167 contro 1) o diversi blocchi vengono uniti.
4. **Intestazioni su molte righe senza celle unite** (044, 056, 058): i gruppi non si propagano alle colonne sotto.

Le prime due sono regole generali da correggere nel convertitore. Per non misurare il convertitore sugli stessi file su cui lo si corregge, conviene dividere i 60 in due metà: una per mettere a punto, l'altra solo per la misura.

## Limiti noti

- I numeri sono i valori salvati, non come appaiono: 0.15 resta 0.15 e non diventa 15%, le valute non hanno simbolo. calamine non legge i formati di visualizzazione.
- Le formule senza valore salvato (file scritti da programmi che non calcolano) restano vuote, con un avviso.
- Righe e colonne nascoste si convertono come le altre.
- Le regole su titoli e intestazioni sono euristiche: un foglio-modulo (etichette e valori sparsi) dà tabelle piccole e testo, non sempre come lo leggerebbe una persona.

## Comandi

```
python -m siia43.eval.sheets.synth CARTELLA --files 60 --seed 1
python -m siia43.eval.sheets.bench CARTELLA --tools sheets,markitdown,docling,pandoc,markitdown_adapter,docling_adapter
python -m siia43.eval.sheets.sample /mnt/dati/semantics/riferimento-fogli --count 60
```
