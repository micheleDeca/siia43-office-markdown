# Fogli di calcolo: risultati

Misure dell'11 e del 14 dicembre 2026 sulla macchina del progetto (64 CPU, disco `/mnt/dati` virtiofs). Ogni tool gira in un suo processo e converte i file uno dopo l'altro: tempi da worker caldo, memoria come picco del processo (import compresi). Comandi in fondo.

## 1. Fedeltà su cartelle di lavoro sintetiche

60 cartelle di lavoro generate con `synth.py --seed 1`, ognuna in .xlsx, .xls e .ods, con il Markdown atteso. Contengono i casi difficili: tabelle non in A1, titoli sopra, intestazioni su due righe con celle unite, celle unite in verticale nel corpo, più tabelle nello stesso foglio, tabelle senza intestazione, note, fogli nascosti e vuoti, 4 tabelle da 3.000 a 20.000 righe.

| Tool | Tipo | Falliti | Mediana s | p95 s | Picco MB | Celle | Intestazioni | Valori | Tabelle | Fogli | TEDS |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| sheets (nostro) | xlsx | 0 | 0.0009 | 0.073 | 50 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| sheets (nostro) | xls | 0 | 0.0005 | 0.045 | 50 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| sheets (nostro) | ods | 0 | 0.0021 | 0.235 | 50 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| MarkItDown | xlsx, xls | 0 | 0.024 | 2.17 | 281 | 0.159 | 0.102 | 0.939 | 0.697 | 1.000 | 0.502 |
| MarkItDown + adattatore | xlsx, xls | 0 | 0.026 | 2.22 | 299 | 0.159 | 0.102 | 0.939 | 0.697 | 1.000 | 0.502 |
| Docling | xlsx | 0 | 0.009 | 1.36 | 546 | 0.450 | 0.437 | 0.915 | 0.891 | 0.000 | 0.898 |
| Docling + adattatore | xlsx | 0 | 0.009 | 1.35 | 550 | 0.558 | 0.547 | 0.915 | 0.960 | 0.000 | 0.906 |
| Pandoc | xlsx | 60 su 60 | – | – | 138 | – | – | – | – | – | – |

Le metriche (`metrics.py`): **Celle** è la quota di celle ritrovate nella riga giusta e sotto l'intestazione giusta; **Intestazioni** i nomi di colonna ritrovati, composti compresi ("Q1 · Gen"); **Valori** i valori ritrovati ovunque; **Tabelle** il rapporto tra numero di tabelle; **Fogli** l'F1 sui nomi dei fogli. Le tabelle si abbinano una a una (a parità di valori in comune vince quella con la stessa intestazione), e le tabelle con la stessa intestazione si ricuciono solo dentro lo stesso foglio. Rimisurato il 14 dicembre con questa versione: per il nostro e per gli altri cambia al massimo la terza cifra.

Come leggerla:

- **Il nostro 1.000 è un tetto, non una misura.** Generatore e convertitore seguono le stesse regole e li abbiamo scritti noi; questo insieme (seme 1) non è servito a mettere a punto le regole, ma i casi che contiene sono quelli che le regole prevedono. La misura vera è sui 60 fogli reali con riferimento (sezione 3).
- MarkItDown e Docling tengono quasi tutti i valori (0,92–0,94) ma pochissimi al posto giusto (0,16 e 0,45–0,56): mettono tutto il foglio in una tabella, prendono la prima riga come intestazione ("Unnamed: 0" quando è vuota), perdono le intestazioni composte. È proprio la propagazione delle intestazioni che il catalogo chiede.
- Docling perde i nomi dei fogli (Fogli = 0).
- Pandoc 3.9 non apre nessun .xlsx scritto da openpyxl: non segue i percorsi assoluti nel pacchetto (`xl//xl/worksheets/sheet1.xml`). MarkItDown legge gli .xls, Docling e Pandoc no. Gli .ods qui li abbiamo dati solo al nostro: MarkItDown non li legge, Docling sì (nella prova su oltre 100.000 file di Michele, da solo, ne converte 4.662 su 5.100).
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

`sample.py` ha scelto 60 fogli reali (30 .xlsx, 15 .xls, 15 .ods; piccoli, medi e grandi in parti uguali) in `/mnt/dati/semantics/riferimento-fogli/`. I riferimenti non vengono dal nostro convertitore: le decisioni di struttura (dove sta ogni tabella, quante righe d'intestazione, cosa è titolo e cosa è nota) sono scritte in `annotazioni.yaml` guardando le celle grezze, e `annotate.py` ne ricava il Markdown con i valori presi dalle celle. Metodo e criteri sono in `ANNOTARE.md`. In tutto 459 tabelle; due file molto ripetitivi (056 e 058) seguono una regola fissa sui marcatori del foglio.

I 60 sono divisi a caso in due metà con la stessa proporzione di tipi (`divisione.tsv`, seme 2026): sulla **messa a punto** si sono corrette le regole del convertitore, la **misura** serve solo per il numero finale.

### Il confronto, sulla metà di misura

30 file (15 .xlsx, 7 .xls, 8 .ods), con il convertitore già corretto:

| Tool | Tipo | File | Falliti | Mediana s | p95 s | Picco MB | Celle | Intestazioni | Valori | Tabelle | Fogli | TEDS |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| sheets (nostro) | xlsx | 15 | 0 | 0.013 | 0.18 | 90 | 0.541 | 0.526 | 0.996 | 0.726 | 1.000 | 0.812 |
| sheets (nostro) | xls | 7 | 0 | 0.004 | 0.10 | 90 | 0.625 | 0.517 | 0.995 | 0.629 | 1.000 | 0.665 |
| sheets (nostro) | ods | 8 | 0 | 0.048 | 0.75 | 90 | 0.626 | 0.636 | 1.000 | 0.856 | 1.000 | 0.842 |
| MarkItDown | xlsx | 15 | 0 | 0.151 | 16.23 | 877 | 0.213 | 0.229 | 0.987 | 0.899 | 0.965 | 0.670 |
| MarkItDown | xls | 7 | 0 | 0.080 | 2.99 | 877 | 0.292 | 0.143 | 0.899 | 0.638 | 1.000 | 0.518 |
| Docling | xlsx | 15 | 0 | 0.129 | 58.24 | 1500 | 0.323 | 0.405 | 0.932 | 0.285 | 0.000 | 0.651 |
| Pandoc | xlsx | 15 | 0 | 0.191 | 4.50 | 779 | 0.196 | 0.259 | 0.920 | 0.899 | 1.000 | 0.625 |

Gli adattatori di MarkItDown e Docling danno gli stessi numeri del tool da solo, a parte Tabelle per Docling (0,308). TEDS è calcolato sulle prime 30 righe e 10 colonne di ogni tabella: costa come il cubo delle celle, e su tabelle da 256 colonne richiederebbe ore.

### Prima e dopo le correzioni

Celle al posto giusto, media per file, con la stessa metrica. Le correzioni sono state fatte in due giri, il 14 dicembre:

| Insieme | 12 dicembre | Primo giro | Secondo giro |
| --- | --- | --- | --- |
| messa a punto (30) | 0.561 | 0.734 | 0.846 |
| misura (30) | 0.443 | 0.570 | 0.583 |

Le correzioni (`converters/sheets/layout.py` e `values.py`), tutte regole generali. Primo giro:

1. **Titoli su più righe e note sopra l'intestazione.** Fino a tre righe di un'etichetta sola sono titolo se sotto c'è una riga piena; una nota sola in qualunque colonna è titolo se sotto c'è un'intestazione.
2. **Righe di gruppo senza celle unite** ("Live births" sopra "Number" e "Rate"): la riga dei gruppi entra nell'intestazione, le ripetizioni sotto ("Number", "Rate", "Number"...) si giudicano insieme al gruppo, e il gruppo vale per le colonne vuote alla sua destra che hanno un nome più in basso.
3. **Sotto-intestazioni:** non devono più coprire metà delle colonne, ma metà delle loro etichette deve stare sopra colonne di numeri. Così la prima riga di dati fatta di soli testi non entra nell'intestazione.
4. **Intestazione separata dai dati da una riga vuota:** un blocco di sole etichette subito sopra una tabella, entro due righe, diventa la sua intestazione se copre metà delle colonne di numeri.
5. **Colonne vuote tra i gruppi:** unendo blocchi affiancati, i pezzi che stanno tutti dentro l'unione entrano nell'unione invece di impedirla.

Secondo giro:

6. **Celle di soli spazi** contano come vuote: non tengono insieme blocchi diversi e non diventano colonne.
7. **Un testo solo sopra una fila di date** ("Dates" sopra 02/10, 03/10...) è il gruppo di quelle colonne, non un titolo.
8. **Intestazioni staccate, casi in più:** l'intestazione più larga dei dati (colonne a destra quasi vuote) allarga la tabella; tra intestazione e dati ci può essere un'etichetta di sezione; l'intestazione può essere l'ultima riga del blocco dei titoli; nelle tabelle di soli testi vale un blocco di etichette sulle stesse colonne, con l'ultima riga di nomi tutti diversi.
9. **Sezioni e totali:** una tabella che riprende dopo una riga vuota con un'etichetta di sezione ("NHS board areas") e dati come quelli di prima è la stessa tabella; così le righe dei totali (una o due righe con le colonne in mezzo vuote) e le etichette rimaste accanto ai loro valori ("Subtotal"). Un pezzo che comincia con un'intestazione sua è invece una tabella nuova.
10. **Colonne spaziatrici:** colonne vuote larghe una, messe a intervalli regolari (almeno 3 e almeno metà dei salti), non separano tabelle.
11. **Intestazioni su più righe con etichette ripetute** ("Gross" su ogni colonna sopra "Oct · YTD", "Avg · Spend"): righe di sole etichette, distinte solo nei nomi composti, sopra i numeri.
12. **Gruppi a destra di un'intestazione con celle unite in verticale** ("San Juan · Bondad Station · Qty"): si uniscono alla tabella anche se i dati a destra sono radi. Unendo blocchi affiancati non contano i titoli e le note di una cella sola.
13. **"Etichetta:" seguita dal suo valore** in una riga d'intestazione ("Today is: 2014-09-04") è un campo, non due nomi di colonna: va sopra la tabella come testo, se nella riga restano almeno due nomi veri.

I fogli sintetici restano a 1,000 con i semi 0 e 1, tutti i test passano, e su 3.000 file Enron a caso tempi e memoria non cambiano (mediana 7 ms, picco 176 MB; 3 file non letti per collegamenti esterni rotti, che nella pipeline passano alle riserve). La prova d'integrazione sui 1.000 file dà lo stesso esito di prima.

Come leggerla:

- **Questa è la misura vera, ed è molto sotto il tetto della sezione 1.** Il nostro resta il migliore su tutte le metriche di struttura (celle al posto giusto 0,54–0,63 contro 0,20–0,32), tiene quasi tutti i valori (0,99–1,00) e non fallisce mai, ma circa metà delle celle non sta ancora sotto l'intestazione giusta.
- **Il secondo giro rende molto meno sulla misura che sulla messa a punto** (+0,013 contro +0,112): buona parte delle regole nuove copre forme che nella metà di misura sono rare. È il motivo per cui la divisione serve, e il numero da citare è quello della misura.
- La metrica Celle è severa: se il nome di una colonna non coincide, tutte le celle di quella colonna contano come perse. Un errore sull'intestazione azzera la tabella.
- Sui 30 file di misura: 14 sono sopra 0,9 (quasi tutti tabelle semplici, molti .ods di dati aperti), 9 sotto 0,1.
- Pandoc qui apre i .xlsx (sono scritti da Excel, non da openpyxl), ma ne ricava poca struttura.

Cautele, per onestà:

- Le quattro cause del primo giro sono state viste sui 60 file prima di dividerli, e due degli esempi (015 e 050) sono finiti nella metà di misura. Le correzioni non li hanno risolti (restano a 0) e non sono state ritoccate per farlo.
- La metà di misura è stata misurata tre volte: dopo il primo giro (0,570), a metà del secondo (0,550) e alla fine (0,583). A metà del secondo giro un file di misura era sceso da 1 a 0. Quel file non è stato aperto: la causa (una riga di soli spazi tra intestazione e dati in una tabella di soli testi, resa vuota dalla regola 6) è stata trovata confrontando la versione vecchia e la nuova su 1.500 fogli Enron, NapierOne e GovDocs1 senza riferimento. Poi è stata corretta con la regola 8 e un test. Il numero finale ha quindi visto la metà di misura una volta in più di quanto vorrebbe una divisione pulita.
- Il criterio 3 di `ANNOTARE.md` dice che un'etichetta di gruppo copre le colonne sotto anche senza cella unita, ma in alcuni riferimenti l'opzione `spread` non è stata messa dove il criterio la vorrebbe (per esempio "Dates" in 007, che per questo resta a 0,35). I riferimenti non sono stati corretti per non adattarli al convertitore.

Cosa resta, sulla metà di misura:

1. **Fogli-modulo e cruscotti** (011, 014, 028): la tabella viene spezzata in molte piccole (011: 73 contro 8) o diversi blocchi vengono uniti. Una regola generale qui rischia di fare più danni che altro.
2. **Intestazioni a pannelli e a marcatori** (044, 056, 058): pannelli affiancati con un'area per gruppo di colonne, o tabelle incrociate con codici di riga.
3. **Intestazioni con titolo unito in verticale o riga vuota sotto** (015, 020, 050): casi che le regole non coprono.
4. **Intestazioni da rendiconto molto alte** (anche nella messa a punto: 025 ha 9 righe d'intestazione, 027 ha prezzi e numeri dentro l'intestazione): oltre il limite di 4 righe, e con numeri non distinguibili dai dati.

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
python -m siia43.eval.sheets.annotate render /mnt/dati/semantics/riferimento-fogli
python -m siia43.eval.sheets.bench /mnt/dati/semantics/riferimento-fogli --subset misura --tools sheets,markitdown,docling,pandoc,markitdown_adapter,docling_adapter
```
