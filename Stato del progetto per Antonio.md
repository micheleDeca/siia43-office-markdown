# Stato del progetto: risposte ai tuoi punti e cosa manca

13 dicembre 2026 · Michele De Carolis

Ciao Antonio, rispondo ai sei punti di "Punti da decidere con Michele" e ti racconto a che punto è la mia metà, cosa abbiamo misurato e cosa manca per chiudere il progetto. I numeri completi sono in `siia43/eval/documents/RISULTATI.md`. Qui ci sono quelli che servono per decidere.

## In breve

- **La mia metà:** codice e infrastruttura sono completi, benchmark e curva di scalabilità sono fatti. Mancano i 60 documenti annotati a mano e il capitolo del report.
- **I tuoi sei punti:** 1, 2, 3 e 4 sono fatti; il 5 era già risolto nel pool; per il 6 ti propongo due aggiunte.
- **Il repository git esiste**, in `/mnt/dati/semantics`. Prima di usarlo devi fare due cose (sezione 2, punto 4).
- **Ho toccato una riga di un tuo file:** l'elenco dei tipi in `tests/test_cli.py`, perché la modifica a `Kind` faceva fallire 4 tuoi test. Non ho toccato nient'altro di tuo.
- **Tutti i 143 test passano**, i tuoi e i miei.
- **Ho provato la tua riga di comando con la pipeline completa** su 60 file misti: 50 convertiti; i 10 con password o rovinati sono in quarantena; la seconda passata non rifà niente.
- **Prossimo passo:** l'integrazione sul campione di 1.000 file. Siamo pronti.
- **Per finire servono:** i miei 60 documenti annotati, più di 80.000 file in più per la prova da 100.000, e i capitoli del report.

## 1. Cosa abbiamo fatto

### La mia metà, pezzo per pezzo

| Attività (dalla divisione dei compiti) | Stato | Dove |
| --- | --- | --- |
| Adattatori per Docling, Pandoc e MarkItDown | fatto | `converters/documents/` |
| Router e file di regole | fatto | `pipeline/router.py`, `config/routing.yaml` |
| Pool di worker: processi persistenti, riciclo, timeout, limite di memoria, tool di riserva | fatto | `pipeline/workers.py`, `worker.py`, `processes.py` |
| Pool LibreOffice per .doc, .ppt, .rtf, .xlsb | fatto | `pipeline/libreoffice.py` |
| Controlli sull'uscita e scrittura atomica | fatto | `pipeline/checks.py`, `output.py` |
| Benchmark dei tool e metriche | fatto, su documenti sintetici e su file veri senza riferimento | `eval/documents/` |
| Curva di scalabilità | fatto, da 1 a 64 worker | `eval/documents/scaling.py` |
| 60 documenti e presentazioni annotati a mano | **da fare** | sezione 4 |
| Capitolo su documenti, presentazioni e prestazioni | **da fare** | |

In più ho scritto `siia43/README.md` (installazione, uso, struttura) e `siia43/requirements.txt`, con le versioni bloccate di tutte e due le metà.

### Le scelte di routing, e perché

Il router sceglie il tool in base al formato e, se serve, al contenuto. Le regole sono in `config/routing.yaml`:

| Formato | Primo tool | Riserve | Perché |
| --- | --- | --- | --- |
| docx, odt | Docling | Pandoc, MarkItDown | perde meno testo, tiene le caselle di testo e le lettere vere degli elenchi ("a)", "I)") |
| docx, odt con note | Pandoc | Docling, MarkItDown | è il solo che lascia i richiami delle note al loro posto. Se perde più del 10% del testo, passa a Docling |
| pptx, odp | Docling | MarkItDown | è il solo che tiene i livelli degli elenchi e le note del relatore |
| doc, rtf | LibreOffice → .docx | LibreOffice → .odt | poi come i .docx |
| ppt | LibreOffice → .pptx | LibreOffice → .odp | poi come i .pptx |
| xlsx, xls, ods | il tuo convertitore | MarkItDown, Docling | |
| xlsb | LibreOffice → .xlsx | il tuo convertitore, direttamente | sezione 2, punto 2 |

Per capire se un documento ha note, il router legge solo `word/footnotes.xml` ed `endnotes.xml` (o il `content.xml` di un .odt), senza convertire il documento.

### Cosa ho dovuto correggere dopo le prove su file veri

Le prove su file veri hanno fatto emergere difetti che i test sintetici non mostravano:

- **Velocità.** Il collo di bottiglia era il disco `/mnt/dati`, non i tool: serve l'apertura dei file uno alla volta (2,6 ms per un file da solo, 145 ms con 64 aperture insieme), e ogni documento veniva aperto più volte. Ora ogni documento si legge una volta sola, in una copia locale. Pandoc resta acceso tra un documento e l'altro (5 volte più veloce, uscita identica). Docling non ricodifica più le immagini che poi scartiamo (la presentazione più lenta passa da 9,3 s a 0,14 s). Siamo passati da circa 43 a 92 documenti al secondo.
- **Memoria.** Il 10 dicembre una mia prova a 64 worker ha fatto intervenire `systemd-oomd`, che ha chiuso tutta la mia sessione (253 processi). Ora il pool tiene libero il 20% della memoria. Sotto quella soglia non dà lavoro nuovo e chiude i worker fermi; in emergenza rimanda il documento più pesante, senza contarlo come errore.
- **LibreOffice.** La sua memoria non veniva contata, perché `soffice.bin` nasce da un thread secondario di `oosplash`. Contandola, una presentazione grande arriva a 1,8 GB, quindi per i formati che passano da LibreOffice il limite per documento ora è 4 GB.
- **File con password.** I .ppt protetti si riconoscono da un campo dello stream "Current User". I .docx protetti non sono più archivi ZIP ma contenitori OLE: la tua scansione li segna "unknown", e il pool li riconosce prima di dichiararli non supportati.
- **Word per Macintosh** salvati come .doc: si riconoscono dai primi byte e LibreOffice li converte.
- **Elenchi negli .odp e .odt.** LibreOffice scrive ogni voce di elenco come un elenco a sé, e Docling perdeva il terzo livello. `odf_lists.py` li ricuce prima della conversione.

## 2. Risposte ai tuoi sei punti

### Punto 1. `rtf` e `html` in `Kind`: fatto

- `contracts.py` ora ha `Kind = Literal["docx", "odt", "doc", "rtf", "pptx", "odp", "ppt", "xlsx", "xls", "ods", "html", "unknown"]`, con data e motivo nel commento.
- **`scan.py` resta a te**, come avevi offerto. Finché non restituisce `rtf` e `html` funziona lo stesso: i file arrivano "unknown" e li riconosce `sniff_unknown` nel worker.
- **Il router vuole una regola senza condizioni per ogni tipo di `Kind`.** Per questo i tuoi 4 test di `test_cli.py` fallivano: l'elenco `KINDS` scritto a mano non aveva i due tipi nuovi. Ho aggiunto `"rtf"` e `"html"` a quella riga e basta. Nei miei test l'elenco ora viene da `Kind` (`siia43.tests.conftest.KINDS`); se vuoi, puoi usarlo anche tu, così la prossima modifica non rompe niente.

### Punto 2. `.xlsb`: fatto, con una differenza dalla tua proposta

- `sniff_unknown` riconosce i .xlsb da `xl/workbook.bin`. La tua scansione può continuare a restituire "unknown", come si aspetta il tuo `test_registry.py`.
- **La strada è quella che proponevi:** prima LibreOffice in .xlsx, poi il tuo convertitore. In più ho aggiunto una riserva: se LibreOffice fallisce, il tuo convertitore legge il .xlsb direttamente.
- **Perché non direttamente.** Ho confrontato le due strade sugli 11 .xlsb pubblici dei file di prova di Apache POI (`corpora/xlsb-poi`). La lettura diretta con calamine dà lo stesso Markdown su 8 file ed è 20-50 volte più veloce (3-6 ms contro 60-290 ms). Però calamine sui .xlsb non restituisce le celle unite (`merged_cell_ranges` è `None`), che per le tue intestazioni sono essenziali. Su un file (`Simple.xlsb`) va in errore. Sono pochi file, quindi ho scelto la fedeltà.
- **Risultato:** 10 convertiti su 11; quello con password è in quarantena come `Encrypted`.
- **Da sapere per il tuo codice.** Su `Simple.xlsb` calamine solleva `PanicException`, un errore della parte in Rust che **non deriva da `Exception`** ma direttamente da `BaseException`. Nel worker uccideva il processo invece di passare alla riserva: l'ho corretto, e vale anche per .xlsx e .xls. Negli script tuoi che girano fuori dal pool, come `eval/sheets/bench.py` e `sample.py`, l'`except Exception` non lo prende.
- **Da decidere insieme:** se vuoi che il resoconto conti i .xlsb a parte, si può aggiungere `"xlsb"` a `Kind` come abbiamo fatto per `rtf` e `html`. A me va bene in tutti e due i modi.

### Punto 3. `eval/documents/RISULTATI.md`: fatto

L'ho scritto nella stessa forma del tuo: tabelle con tool, falliti, tempi e metriche, poi "come leggerla" e i comandi. Il riassunto è nella sezione 3 di questo documento.

### Punto 4. Repository git: fatto

- **Dove:** `/mnt/dati/semantics`, ramo `main`, condiviso con il gruppo `michele.antonio`. Ci sono 3 commit: lo stato al 12 dicembre, le modifiche dei punti 1 e 2, README e requirements.
- **Cosa c'è dentro:** il codice, i test, la configurazione, i `RISULTATI.md`, i documenti di progetto, `riferimento-fogli/*.md`, `annotazioni.yaml`, `campione.tsv`, e i `LEGGIMI.md` dei corpora (anche quello tuo di Enron).
- **Cosa resta fuori (`.gitignore`):** i corpora, i file originali di `riferimento-fogli/`, i campioni e le uscite di `prove-preliminari/rerun/` che gli script rigenerano, `_siia43/`, `.venv/` e i documenti d'ufficio sparsi, come il catalogo dei task.
- **Prima di usarlo devi fare due cose**, una volta sola:

  ```
  git config --global --add safe.directory /mnt/dati/semantics
  git config --global user.name "Antonio Bottalico"
  git config --global user.email "la tua email"
  ```

  La prima serve perché la cartella è tua e `.git` è mio: senza, git si rifiuta di lavorare ("dubious ownership").
- **Niente branch separati.** La divisione dei compiti prevedeva un branch a testa, ma lavoriamo nella stessa cartella: se uno cambia branch, cambiano i file sotto i piedi dell'altro. Propongo di fare tutti e due commit su `main`, ognuno solo sui propri file (`git add` con i percorsi, non `git add -A`). Se preferisci i branch, serve una cartella di lavoro a testa (`git worktree add`).
- **Una stranezza del disco.** Su `/mnt/dati` git lasciava in `.git/objects` dei file `.nfs…`: quando si cancella un file ancora aperto dalla macchina che ospita il disco, il file viene rinominato invece che cancellato. Ho impostato `core.createObject=rename` e non succede più. I 159 file rimasti dal primo tentativo sono innocui e spariranno da soli. `git fsck` li segnala come "garbage".

### Punto 5. Il disco lento: già risolto nel pool

- Il pool copia ogni documento una volta sola su un disco locale (`--scratch`, di norma `/tmp`), con 16 thread, e tutti i tentativi lavorano sulla copia. È questo che ha portato la velocità da 43 a 92 documenti al secondo.
- Ho controllato anche il tuo registro: SQLite in modalità WAL su `/mnt/dati`, con 4 processi che scrivono insieme, ha scritto 2.000 righe su 2.000 e `integrity_check` è ok. Quindi `_siia43/` può stare su quel disco.
- Sono d'accordo a riportare a parte i tempi della prima scansione.

### Punto 6. Il campione di 1.000 file: va bene, con due aggiunte

Le proporzioni vanno bene, compresi i PASSWORD e i NOMAGIC di NapierOne. Aggiungerei:

- **gli 11 .xlsb di Apache POI** e **i 4 .rtf di GovDocs1**, per avere ogni strada del router almeno una volta;
- **.odt e .odp veri, se troviamo una fonte.** Nei corpora scaricati non ce ne sono: dei sottoinsiemi di NapierOne che abbiamo, l'unico OpenDocument è .ods, e la cartella 000 di GovDocs1 non ne ha. Oggi gli .odt e .odp sono provati solo come uscite di LibreOffice, e nel report va scritto.

## 3. I risultati, in sintesi

### Quanto si perde sui documenti veri

Su 400 .docx veri (300 italiani di docx-corpus e 100 di NapierOne), il riferimento è l'XML del documento stesso. Per ogni elemento si conta quanti arrivano nel Markdown come l'elemento giusto (un titolo come titolo, una cella in una tabella):

| Tool | Testo | Caselle di testo | Titoli | Elenchi | Celle | Link | Note |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Docling + adattatore | 1.000 | 0.991 | 0.920 | 0.977 | 1.000 | 0.992 | 0.950 |
| Pandoc + adattatore | 0.993 | 0.645 | 0.924 | 0.966 | 0.992 | 0.992 | 0.946 |
| MarkItDown + adattatore | 0.999 | 0.917 | 0.983 | 0.979 | 0.993 | 0.969 | 0.995 |

Pandoc perde un terzo del testo delle caselle di testo, che compaiono in un documento su nove. Passando da .odt ne perde quasi l'80%. Per questo Docling è il primo tool.

### Fedeltà sui documenti sintetici

Con l'adattatore, Docling dà 1,000 su testo, titoli, elenchi e tabelle in tutti i formati: .docx, .odt, .doc, .pptx, .odp, .ppt. Anche Pandoc e MarkItDown arrivano a 1,000 sui documenti che sanno leggere, ma sulle presentazioni appiattiscono gli elenchi (media tra 0,69 e 0,83). Senza adattatori i tool da soli stanno tra 0,69 e 0,99. Ma questo 1,000, come il tuo, è un tetto e non una misura: generatore e adattatori li ho scritti io, pensando agli stessi casi.

### Resistenza agli errori

1.303 file pubblici veri convertiti con la pipeline completa:

| Gruppo | File | Esito |
| --- | --- | --- |
| leggibili (docx-corpus, GovDocs1, NapierOne) | 903 | 903 convertiti |
| NapierOne con password (.doc, .docx, .ppt) | 300 | in quarantena, `Encrypted` |
| NapierOne con l'intestazione rovinata | 100 | in quarantena, `UnsupportedFormat` |

Nessun processo bloccato e nessun file perso.

### Velocità e memoria

Campione di documenti veri misti (.docx, .doc, .pptx, .ppt), dentro un tetto di memoria da 100 GB:

| Worker | Documenti al secondo | Resa per worker rispetto a 1 |
| --- | --- | --- |
| 1 | 2,4 | – |
| 4 | 9,9 | 102% |
| 8 | 17,9 | 92% |
| 16 | 34,8 | 89% |
| 32 | 63,3 | 81% |
| 64 | 92,1 | 59% |

- **Con 64 worker:** 100.000 documenti in circa 18 minuti. Picco di memoria 58,6 GB, nessuna pressione sulla memoria.
- **Sopra 32 worker la resa per worker scende:** la banda di memoria della macchina si satura (una semplice copia in memoria è 2 volte più lenta con 64 processi che con 32).

## 4. Cosa manca

### I miei 60 documenti annotati a mano: il pezzo più importante

Oggi non sappiamo quanto è fedele la conversione dei documenti veri. La misura sui .docx veri dice solo se i pezzi arrivano. Non dice:

- se un titolo ha il livello giusto;
- se un elenco è annidato bene;
- se una cella sta nella riga e nella colonna giuste;
- se l'ordine di lettura è quello del documento;
- se il tool aggiunge testo che non c'è.

Su presentazioni, .doc, .ppt e .odp veri non c'è nessuna misura di fedeltà: sappiamo solo che si convertono senza errori.

Il tuo caso dice che il rischio è concreto: 1,000 sui fogli sintetici, tra 0,39 e 0,73 sui 60 fogli annotati, e da quei 60 sono uscite le quattro cause d'errore da correggere. Mi aspetto qualcosa di simile per i documenti.

Come pensavo di farli, sullo stesso schema dei tuoi:

- **Quali:** 40 documenti e 20 presentazioni veri, scelti con un seme fisso, da docx-corpus, GovDocs1 e NapierOne, piccoli, medi e grandi in parti uguali.
- **Formati:** dai 60 originali in .docx e .pptx si ricavano con LibreOffice le versioni .doc, .odt, .ppt e .odp, come prevede la divisione. Il riferimento resta lo stesso, quindi si misura anche quanto si perde passando dai formati vecchi.
- **Il riferimento:** una guida con i criteri, come il tuo `ANNOTARE.md` (cosa conta come titolo, tabelle con celle unite, intestazioni e piè di pagina, immagini, caselle di testo, note). La bozza di ogni riferimento viene dal contenuto del documento, non da uno dei tool che misuriamo, così non ne favorisce nessuno. Poi la controllo e la correggo a mano guardando il documento aperto.
- **Due metà, come proponi tu:** 30 per correggere gli adattatori e 30 solo per misurare, così il numero finale non è gonfiato.

Nella divisione erano stimati 4 giorni.

### Il resto della mia metà

- Il capitolo su documenti, presentazioni e prestazioni. La base è `eval/documents/RISULTATI.md`.
- Le correzioni agli adattatori che usciranno dai 60 documenti.

### Il resto della tua metà (dal tuo `INTEGRAZIONE.md`, più due cose nuove)

- La prova di interruzione e ripresa su larga scala, e il tuo capitolo.
- Le quattro cause d'errore nel convertitore dei fogli che hai trovato con i 60 fogli annotati.
- `scan.py`: restituire `rtf` e `html` (punto 1).
- **Un suggerimento su `cli.py`.** Se i worker non riescono a partire, `WorkerPool.run()` solleva `WorkerError`. Succede quando il problema è l'ambiente (una libreria che manca, uno script senza `if __name__ == "__main__"`), non i documenti, e il pool non segna nessun documento come fallito. Però la tua CLI tratta ogni eccezione che non sia Ctrl-C come un crash e chiama `registry.recover()`, che conta un'interruzione ai job già presi, fino a 256 con 64 worker. Rilanciando tre volte con lo stesso problema d'ambiente, quei file finirebbero in quarantena come `Interrupted` senza colpa. Con `WorkerError` userei `registry.release()`, come per Ctrl-C. L'ho visto leggendo il codice, non l'ho provato.

### Da fare insieme

1. **L'integrazione sul campione di 1.000 file: è il prossimo passo.** Come proponi tu: una passata, il resoconto, una seconda passata che non deve rifare niente, una interrotta con Ctrl-C e una con `kill -9`. La divisione prevede anche di confrontare i giorni reali con le stime e, se serve, di ribilanciare.
2. **La prova su più di 100.000 documenti.** Oggi i corpora hanno 17.605 file d'ufficio:

   | Corpus | File |
   | --- | --- |
   | Enron (fogli) | 15.929 |
   | NapierOne, sottoinsiemi da 100 file | 1.100 |
   | docx-corpus | 300 |
   | GovDocs1, cartella 000 | 265 |
   | .xlsb di Apache POI | 11 |

   Ne servono più di 80.000 in più. Nella cartella 000 di GovDocs1 è d'ufficio un file su quattro, quasi tutti in formati vecchi: per arrivarci solo con GovDocs1 servirebbero circa 300 cartelle. Meglio mescolare: altre cartelle di GovDocs1, i set completi di NapierOne, altri .docx di docx-corpus, così ci sono anche .docx, .pptx e OpenDocument. Lo spazio c'è (1,2 TB liberi su `/mnt/dati`). La conversione con 64 worker richiede meno di un'ora, prima scansione compresa. Il tempo lo prende soprattutto lo scaricamento.
3. Introduzione e conclusioni del report.

## 5. Cose da sapere sul server

- **Le conversioni grandi e i test vanno lanciati dentro un tetto di memoria**, altrimenti `systemd-oomd` può chiudere l'intera sessione tmux, non solo il programma:

  ```
  systemd-run --user --scope -p MemoryMax=100G -p MemorySwapMax=0 -- .venv/bin/python -m siia43.cli run ...
  ```

  Con 64 worker servono circa 60 GB.
- **Copie di lavoro su disco locale.** `/mnt/dati` apre i file uno alla volta. Il pool usa `/tmp` di norma; se cambi `--scratch`, scegli un disco locale.
- **Cancellare file su `/mnt/dati`** a volte lascia file `.nfs…` per un po'. Sono innocui e spariscono da soli.
- **I corpora sono dati non fidati:** si aprono solo con la pipeline, con le macro disattivate. Le fonti sono in `corpora/LEGGIMI.md`.

Se ti va, ci vediamo per l'integrazione appena hai sistemato `scan.py` e git. Dimmi anche cosa ne pensi del punto 6 e del suggerimento su `WorkerError`.

Michele
