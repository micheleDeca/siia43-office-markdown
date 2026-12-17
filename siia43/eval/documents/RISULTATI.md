# Documenti e presentazioni: risultati a metà lavoro

Misure del 10 e del 12 dicembre 2026 sulla macchina del progetto: 64 CPU, 125 GB, disco `/mnt/dati` virtiofs. Versioni: Docling 2.156.0, Pandoc 3.9, MarkItDown 0.1.10, LibreOffice 24.2.7.2. Tutti i comandi sono in fondo.

## 1. Fedeltà su documenti sintetici

`synth.py` genera 30 documenti e 15 presentazioni (seme 0), ognuno nel formato moderno, in OpenDocument e nel formato legacy fatto con LibreOffice, con il Markdown atteso. I documenti contengono titoli su più livelli, elenchi puntati e numerati annidati fino a tre livelli, tabelle con intestazioni raggruppate, titoli sopra la tabella, celle unite nel corpo, celle con più paragrafi, e caratteri da proteggere (`R&D`, `a < b`, `x|y`). Le presentazioni contengono elenchi su tre livelli, tabelle e note del relatore.

Ogni tool converte i file uno dopo l'altro, già caldo. Per .doc e .ppt il tempo comprende LibreOffice.

| Tipo | Tool | Falliti | Mediana s | p95 s | Testo | Titoli | Elenchi | Tabelle | Media |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| docx | **Docling + adattatore** | 0 | 0.044 | 0.066 | 1.000 | 1.000 | 1.000 | 1.000 | **1.000** |
| docx | MarkItDown + adattatore | 0 | 0.361 | 0.602 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| docx | Pandoc + adattatore | 0 | 0.105 | 0.139 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| docx | Pandoc | 0 | 0.280 | 0.335 | 0.985 | 0.904 | 1.000 | 0.942 | 0.958 |
| docx | Docling | 0 | 0.052 | 0.074 | 0.996 | 1.000 | 0.833 | 0.942 | 0.943 |
| docx | MarkItDown | 0 | 0.504 | 0.608 | 0.998 | 0.904 | 1.000 | 0.758 | 0.915 |
| odt | **Docling + adattatore** | 0 | 0.030 | 0.053 | 1.000 | 1.000 | 1.000 | 1.000 | **1.000** |
| odt | Pandoc + adattatore | 0 | 0.039 | 0.068 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| odt | Docling | 0 | 0.033 | 0.056 | 0.998 | 1.000 | 1.000 | 0.942 | 0.985 |
| odt | Pandoc | 0 | 0.143 | 0.170 | 0.998 | 0.904 | 1.000 | 0.882 | 0.946 |
| doc | **Docling + adattatore** | 0 | 0.096 | 0.163 | 1.000 | 1.000 | 1.000 | 1.000 | **1.000** |
| doc | Pandoc + adattatore | 0 | 0.115 | 0.219 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| doc | MarkItDown + adattatore | 0 | 0.105 | 0.537 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| pptx | **Docling + adattatore** | 0 | 0.024 | 0.040 | 1.000 | 1.000 | 1.000 | 1.000 | **1.000** |
| pptx | Docling | 0 | 0.031 | 0.059 | 0.767 | 1.000 | 1.000 | 1.000 | 0.942 |
| pptx | MarkItDown + adattatore | 0 | 0.019 | 0.026 | 0.985 | 1.000 | 0.000 | 1.000 | 0.746 |
| pptx | Pandoc + adattatore | 0 | 0.019 | 0.023 | 0.767 | 1.000 | 0.000 | 1.000 | 0.692 |
| odp | **Docling + adattatore** | 0 | 0.019 | 0.034 | 1.000 | 1.000 | 1.000 | 1.000 | **1.000** |
| odp | Docling | 0 | 0.019 | 0.043 | 0.767 | 1.000 | 0.874 | 1.000 | 0.910 |
| ppt | **Docling + adattatore** | 0 | 0.140 | 0.270 | 1.000 | 1.000 | 1.000 | 1.000 | **1.000** |
| ppt | Pandoc + adattatore | 0 | 0.147 | 0.283 | 0.767 | 1.000 | 0.535 | 1.000 | 0.825 |
| ppt | MarkItDown + adattatore | 0 | 0.133 | 0.260 | 0.985 | 1.000 | 0.000 | 1.000 | 0.746 |

Alcune righe dei tool senza adattatore sono omesse: sui formati legacy sono come quelle dei formati moderni. La tabella completa si ottiene con il comando in fondo.

Le metriche (`metrics.py`) leggono i due Markdown con lo stesso parser, quindi "* voce" e "- voce" sono uguali:

- **Testo:** 1 meno la distanza di edit normalizzata, su tutto il testo, celle delle tabelle comprese. Conta anche l'ordine.
- **Parole:** F1 sulle parole, senza ordine né struttura: dice solo se manca testo o ce n'è in più. Non entra nella media.
- **Titoli:** F1 su livello, testo e ordine. Tutti i livelli spostati di uno non sono un errore.
- **Elenchi:** F1 sulle voci, con profondità e tipo puntato o numerato.
- **Tabelle:** TEDS medio, con le celle unite ripetute; una tabella mancante vale 0.

In tutte le misure maiuscole e minuscole non contano (il maiuscoletto è uno stile, non contenuto), i numeri di sezione e i marcatori degli elenchi all'inizio di titoli e voci sono ignorati, e le definizioni delle note `[^1]: …` contano come se fossero in fondo al documento, perché in Markdown la loro posizione non cambia il documento.

Come leggerla:

- **L'1.000 degli adattatori è un tetto, non una misura.** Il generatore contiene i casi che conosciamo, e su quelli abbiamo scritto gli adattatori. La misura su documenti veri è nelle sezioni 2 e 6.
- Con gli adattatori i tre tool danno lo stesso Markdown. Il tool di riserva non cambia lo stile dell'uscita.
- Da soli i tool perdono cose diverse:
  - Pandoc mette il titolo del documento nei metadati, e in Markdown sparisce (Titoli 0,904).
  - MarkItDown perde le celle unite (Tabelle 0,758).
  - Docling numera gli elenchi annidati come "2.1." e senza note del relatore perde testo nelle presentazioni (0,767).
  - MarkItDown e Pandoc appiattiscono gli elenchi delle diapositive (Elenchi 0).
- Negli .odp e in molti .odt scritti da LibreOffice ogni voce di elenco è un elenco a sé. Senza la ricucitura di `odf_lists.py` Docling perde il terzo livello (Elenchi 0,874 sugli .odp).

## 2. Struttura conservata su .docx veri

Sui documenti veri non c'è un Markdown di riferimento. `recall.py` usa come riferimento l'XML del file stesso: titoli (stili Heading e Title), voci di elenco, testo delle caselle di testo, celle, link esterni, note a piè di pagina e di chiusura. Poi conta quanti arrivano nel Markdown dentro l'elemento giusto. Misura ciò che si perde, non ciò che si aggiunge per errore.

I documenti sono 400: 300 .docx italiani di docx-corpus e 100 .docx di NapierOne.

| Tool | Testo | Caselle di testo | Titoli | Elenchi | Celle | Link | Note | ms mediani |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Pandoc + adattatore | 0.993 | 0.645 | 0.924 | 0.966 | 0.992 | 0.992 | 0.946 | 61 |
| Docling + adattatore | **1.000** | **0.991** | 0.920 | 0.977 | **1.000** | 0.992 | 0.950 | 127 |
| MarkItDown + adattatore | 0.999 | 0.917 | 0.983 | 0.979 | 0.993 | 0.969 | 0.995 | 56 |
| documenti che ne hanno | 400 | 45 | 95 | 231 | 193 | 128 | 65 | |

Gli stessi 400, passati prima a .odt con LibreOffice, misurano i lettori di OpenDocument. Due file LibreOffice non li apre.

| Tool | Testo | Caselle di testo | Titoli | Elenchi | Celle | Link | Note | ms mediani |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Pandoc + adattatore | 0.970 | 0.223 | 0.886 | 0.974 | 0.906 | 0.948 | 0.904 | 35 |
| Docling + adattatore | **0.995** | **0.991** | 0.824 | **0.999** | **0.949** | **1.000** | **0.977** | 43 |

Come leggerla:

- **Pandoc perde il testo delle caselle di testo**, che compaiono in un documento su nove (45 su 400). La soglia sul testo se ne accorge solo quando manca molto.
- **Docling conserva i numeri e le lettere veri degli elenchi** ("a) di possedere…", "I) 524/2022"). Pandoc li sostituisce con "1.", "2.", e negli atti amministrativi "lettera a)" è un riferimento.
- **Solo Pandoc lascia i richiami delle note al loro posto** (`testo[^1]`). Docling ne conserva il testo, che mettiamo in fondo al documento, ma non dice dove stava il richiamo. Le note compaiono in un documento su sei (65 su 400).
- I titoli mancanti sono quasi tutti paragrafi in stile "Titolo" nel mezzo del documento: Pandoc e Docling li scrivono come testo, MarkItDown come titoli. Non è un difetto: l'autore ha usato lo stile come formattazione.
- I tempi di questa tabella sono di 16 processi in parallelo sulla stessa macchina, quindi sono più alti di quelli della sezione 1.

## 3. Robustezza su file veri

1.303 file pubblici, convertiti dalla pipeline completa con 16 worker:

- **GovDocs1** (cartella 000): 111 .doc, 88 .ppt, 4 .rtf.
- **NapierOne** (sottoinsiemi "tiny"): 100 .doc, 100 .docx, 100 .ppt e 100 .pptx, più 100 .doc, 100 .docx e 100 .ppt protetti da password e 100 .docx con l'intestazione rovinata.
- **docx-corpus:** 300 .docx italiani.

| Gruppo | File | Esito |
| --- | --- | --- |
| file leggibili (tutti i gruppi tranne i tre sotto) | 903 | **903 done** |
| NapierOne PASSWORD (.doc, .docx, .ppt) | 300 | 300 quarantined, Encrypted |
| NapierOne NOMAGIC (.docx con i primi 4 byte azzerati) | 100 | 100 quarantined, UnsupportedFormat |

| Tool | Tipo | Tentativi | Riusciti | Mediana s | p95 s | Max s | Picco MB |
| --- | --- | --- | --- | --- | --- | --- | --- |
| docling | docx | 523 | 523 | 0.080 | 0.55 | 5.9 | 861 |
| pandoc | docx (con note) | 93 | 92 | 0.219 | 1.48 | 3.1 | 813 |
| docling | pptx | 288 | 288 | 0.081 | 0.29 | 1.5 | 926 |
| libreoffice | doc → docx | 311 | 211 | 0.152 | 0.88 | 2.1 | 1224 |
| libreoffice | ppt → pptx | 288 | 188 | 0.432 | 1.17 | 12.6 | 1800 |
| libreoffice | rtf → docx | 4 | 4 | 0.650 | 0.79 | 0.8 | 877 |

I 200 tentativi falliti di LibreOffice sono i .doc e .ppt con password. Al primo errore la pipeline guarda se il file è cifrato e lo mette in quarantena senza altri tentativi: i file buoni non pagano questo controllo. Il .docx che Pandoc scarta (solo il 68% del testo) passa a Docling. Il picco di LibreOffice comprende le sue librerie condivise.

Tre cose che le prove su file veri hanno fatto correggere:

- **.ppt con password:** si riconoscono dal campo `headerToken` dello stream "Current User", non dallo stream `EncryptedSummary`, che spesso non c'è.
- **.docx con password:** non sono più archivi ZIP ma contenitori OLE con `EncryptedPackage`. La scansione li vede "unknown", e la pipeline li riconosce prima di dichiararli non supportati.
- **Word 4 e 5 per Macintosh** salvati con estensione .doc: si riconoscono dai primi byte e LibreOffice li converte. In GovDocs1 sono 2 su 111.

## 4. Le scelte di routing che ne derivano

| Formato | Primo tool | Riserve | Perché |
| --- | --- | --- | --- |
| docx, odt | Docling | Pandoc, MarkItDown | perde meno testo, tiene caselle di testo e numeri veri degli elenchi |
| docx, odt con note | Pandoc, soglia di testo 90% | Docling, MarkItDown | il solo che lascia i richiami delle note al loro posto. Se perde una casella di testo, la soglia passa a Docling |
| pptx, odp | Docling | MarkItDown | il solo che tiene i livelli degli elenchi e le note del relatore |
| doc, rtf | LibreOffice → .docx | LibreOffice → .odt | poi come i .docx |
| ppt | LibreOffice → .pptx | LibreOffice → .odp | poi come i .pptx |

**Excel binario (.xlsb).** Sugli 11 .xlsb di prova di Apache POI (`corpora/xlsb-poi`) il convertitore dei fogli, letto direttamente con calamine, dà lo stesso Markdown della strada LibreOffice → .xlsx su 8 file, ed è 20-50 volte più veloce (3-6 ms contro 60-290 ms). Però calamine non legge le celle unite dei .xlsb, che servono a propagare le intestazioni. Su un file va in panico, e su un altro LibreOffice scrive 1 e 0 al posto di VERO e FALSO. I .xlsb sono pochi, quindi vince la fedeltà: prima LibreOffice, poi la lettura diretta come riserva. Il file con password va in quarantena come gli altri.

La condizione "con note" (`has: notes` in `routing.yaml`) legge solo `word/footnotes.xml` e `word/endnotes.xml`, o il `content.xml` di un .odt, senza interpretare il documento.

## 5. Velocità e memoria con molti worker

Campione fisso di 240 documenti leggibili dei corpora (docx, doc, pptx e ppt mescolati). Con molti worker si usano più copie del campione, così ogni misura dura abbastanza. "A regime" vuol dire tra il 10% e il 90% dei documenti: senza l'avvio dei worker e senza gli ultimi file lenti, che su 100.000 documenti non si notano. La prova gira in un gruppo di controllo da 100 GB (`systemd-run`).

| Worker | Documenti | Documenti/s a regime | Resa per worker rispetto a 1 | CPU del processo principale |
| --- | --- | --- | --- | --- |
| 1 | 240 | 2.4 | – | 3% |
| 2 | 240 | 3.5 | 72% | 5% |
| 4 | 480 | 9.9 | 102% | 10% |
| 8 | 960 | 17.9 | 92% | 22% |
| 16 | 1920 | 34.8 | 89% | 38% |
| 32 | 3840 | 63.3 | 81% | 45% |
| 64 | 7680 | **92.1** | 59% | 58% |

Con 64 worker il picco di memoria è 58,6 GB e la pressione sulla memoria resta a 0. A 92 documenti al secondo, 100.000 documenti di questo tipo si convertono in circa 18 minuti. Sopra i 32 worker la resa scende: con 64 processi la banda di memoria della macchina è satura (una copia di memoria pura è 2 volte più lenta con 64 processi che con 32, e 7 volte più lenta che con uno solo).

Cosa ha portato la velocità da circa 43 a 92 documenti al secondo:

- **Ogni documento si legge una volta sola**, in una copia locale. Il disco virtiofs serve le aperture una alla volta: un file costa 2,6 ms da solo e 145 ms con 64 richieste insieme, e ogni documento veniva aperto più volte.
- **Docling si prepara una volta nel processo che genera i worker.** La prima conversione apriva 154 file della libreria dal disco lento, in ogni worker.
- **Pandoc resta acceso** e riceve i documenti su una pipe: circa 5 volte più veloce, uscita identica byte per byte su 898 documenti.
- **Docling non ricodifica più le immagini in PNG** e non avvia un LibreOffice per ogni immagine EMF: la presentazione più lenta passa da 9,3 s a 0,14 s. Delle immagini teniamo solo il segnaposto.

**La memoria.** Il 10 dicembre una prova a 64 worker, senza limiti sulla memoria totale, ha fatto intervenire `systemd-oomd`, che ha chiuso l'intera sessione dell'utente. Ora la pipeline tiene libero il 20% della memoria (o del tetto di `systemd-run`):

- sotto la riserva non dà lavoro nuovo, chiude i worker fermi e riduce i worker ammessi di un quarto;
- quando la memoria torna abbondante li rialza piano;
- sotto metà riserva rimanda il documento più pesante (esito `deferred` nel log), senza contarlo come errore.

Due difetti trovati misurando:

- La memoria di LibreOffice non veniva contata, perché `soffice.bin` nasce da un thread secondario di `oosplash`.
- I worker fermi di un gruppo restavano vivi mentre lavorava l'altro.

Per le prove grandi conviene comunque un tetto esterno:

```
systemd-run --user --scope -p MemoryMax=100G -p MemorySwapMax=0 -- python -m siia43.cli run ...
```

## 6. Fedeltà su documenti veri

Sono i 30 file della metà "misura" del campione di `riferimento-documenti/` (20 documenti, 10 presentazioni), ognuno misurato anche nelle due versioni fatte con LibreOffice: 90 conversioni. I riferimenti li ha scritti un agente guardando le pagine, secondo `ANNOTARE.md`, e Michele ne ha controllati 15 (sotto). La riga è la pipeline intera, con il router e le riserve:

| Tipo | File | Mediana s | Testo | Parole | Titoli | Elenchi | Tabelle | Media |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| docx | 20 | 0,092 | 0,960 | 0,982 | 0,508 | 0,662 | 0,680 | 0,703 |
| odt | 20 | 0,067 | 0,958 | 0,981 | 0,417 | 0,662 | 0,672 | 0,677 |
| doc | 20 | 0,379 | 0,960 | 0,982 | 0,524 | 0,662 | 0,667 | 0,703 |
| pptx | 10 | 0,094 | 0,828 | 0,952 | 0,526 | 0,753 | 0,582 | 0,672 |
| odp | 10 | 0,341 | 0,573 | 0,750 | 0,242 | 0,765 | 0,443 | 0,506 |
| ppt | 10 | 0,488 | 0,817 | 0,942 | 0,420 | 0,750 | 0,564 | 0,638 |

Nessun file fallito (MarkItDown da solo fallisce su un .ppt). Con la regola sui titoli in grassetto (sotto) i tre tool con l'adattatore sono vicini: sui .docx MarkItDown fa 0,719, la pipeline 0,703, Docling 0,698; sulla metà "messa a punto" l'ordine è opposto (Docling 0,550, MarkItDown 0,526). Su 20 documenti per metà la differenza sta nel rumore, e il router non si sceglie guardando la metà con cui si misura: resta Docling, che sulle caselle di testo e sugli elenchi è più solido. Come leggerla:

- **Il testo c'è quasi tutto** (Parole 0,98 sui documenti, 0,95 sulle presentazioni). Testo è più basso perché nelle diapositive l'ordine delle caselle è spesso ambiguo: in reale060 le parole coincidono al 99,9% e Testo vale 0,48, solo per l'ordine.
- **I titoli erano il problema vero, e ora lo sono meno.** Nei 20 documenti i riferimenti hanno 205 titoli, ma solo 90 paragrafi hanno uno stile da titolo, quasi tutti in 2 documenti; gli altri sono righe brevi in grassetto, che i tool scrivono `**testo**`. Sulla metà "messa a punto" (116 titoli trovati nei .docx) 23 hanno uno stile da titolo, 70 sono tutti in grassetto, 15 hanno solo un carattere più grande, 22 nessuno dei due. Da lì la regola di `postprocess.bold_headings`, per i documenti e non per le diapositive: diventa titolo una riga sola tutta in grassetto, di al massimo 12 parole, che comincia con una maiuscola o una cifra, non finisce col punto, non ha tabulazioni né puntini da compilare, ed è seguita da testo normale (anche una voce di elenco) di più di 12 parole o che finisce col punto; il livello è uno sotto l'ultimo titolo vero, o 1 per la prima riga e 2 per le altre se non ce ne sono. Sulla metà "messa a punto" i titoli dei .docx passano da 0,126 a 0,262; poi, a regola fissata, una sola misura sulla metà "misura": da 0,165 a 0,508 sui .docx, da 0,165 a 0,524 sui .doc, da 0,173 a 0,417 sugli .odt, e la media dei .docx da 0,617 a 0,703. Sui sintetici non cambia niente (1,000). Restano fuori i titoli solo sottolineati o solo più grandi (il Markdown dei tool non lo dice), e una riga in grassetto seguita da un'altra riga in grassetto.
- **Le tabelle dipendono da cosa si chiama tabella.** Una griglia allineata con le tabulazioni (reale018) per chi guarda è una tabella, per i tool è testo; al contrario le cornici a una colonna delle diapositive (reale045) per i tool sono tabelle, per chi guarda no.
- **Gli .odp perdono testo** (Parole 0,75 contro 0,95 dei .pptx da cui sono fatti). Da capire se la perdita è nella conversione di LibreOffice o nella lettura di Docling.
- La prima versione della metrica Testo guardava solo il testo fuori dalle tabelle, e un disaccordo su cosa è tabella la mandava a 0,07 anche senza parole perse. Ora le celle contano come testo, e c'è la colonna Parole; sui sintetici non cambia nulla (sezione 1).

### Il controllo dei riferimenti

Michele ha controllato 15 dei 30 riferimenti, 5 per fascia di dimensione (`revisione.tsv`), con la pagina `review.py serve`: per ogni pagina il documento vero accanto al riferimento, e i dubbi dell'agente (67, riscritti come domande semplici in `dubbi-semplici.json`) accanto al punto di cui parlano, da confermare o correggere.

- **63 dubbi confermati, 3 sbagliati, 1 senza giudizio.** I 3 sbagliati hanno portato a due regole nuove della guida: le note si possono scrivere anche in fondo alla pagina, e la metrica le confronta sempre come se fossero in fondo al documento (regola 18); i rimandi scritti a mano, numeri in apice con l'elenco delle fonti in fondo, sono note `[^n]` anche se nel file non lo sono (regola 18b, su reale007).
- **Le tre decisioni sulla guida** rimaste aperte le ha prese Michele il 17 dicembre: una griglia allineata con tabulazioni o spazi è una tabella; una cornice a una colonna in una diapositiva è testo; maiuscole e minuscole non contano nelle metriche.
- **Accordo tra il riferimento dell'agente e quello controllato**, con le stesse metriche dei convertitori, media sui 15 file: Testo 1,000, Parole 1,000, Titoli 1,000, Elenchi 0,982, Tabelle 1,000. È cambiato solo reale007.
- **Il limite.** Il controllo è partito dalle scelte dell'agente, da confermare con un sì o un no, e così si tende a confermare: l'accordo dice che Michele non ha trovato errori, non che due persone indipendenti scriverebbero lo stesso riferimento. Per misurarlo servirebbe una seconda annotazione fatta da zero sugli stessi file.

## 7. Cosa manca

- **La metà "messa a punto"** ha i suoi 30 riferimenti, scritti dagli agenti con la guida aggiornata il 17 dicembre (dubbi in `dubbi-agente.md`, lotti 8–14) e non controllati da Michele: servono solo a mettere a punto gli adattatori. Restano da fare lì le cornici a una colonna delle diapositive e la perdita di testo degli .odp.
- **.odt e .odp veri.** Nei corpora scaricati non ce ne sono: NapierOne ha solo .ods, la cartella 000 di GovDocs1 nessuno. Gli .odt della sezione 2 sono fatti con LibreOffice.
- Docling non dice dove stavano i richiami delle note, e su un paragrafo con una formula ha perso link e barrato. Le note decidono già il tool. Le formule sono in 1 documento su 400.

## Comandi

```
python -m siia43.eval.documents.synth SINTETICI                        # 30 documenti, 15 presentazioni
python -m siia43.eval.documents.bench SINTETICI --json bench.json      # sezione 1
python -m siia43.eval.documents.recall CARTELLA_DOCX                   # sezione 2
python -m siia43.eval.documents.recall CARTELLA_DOCX --via odt
python -m siia43.eval.documents.run_folder CORPORA USCITA --workers 16 --kinds doc,docx,ppt,pptx,odt,odp,rtf   # sezione 3
python -m siia43.eval.documents.scaling CORPORA --workers 1,2,4,8,16,32,64                                      # sezione 5
python -m siia43.eval.documents.bench riferimento-documenti --half misura --pipeline --json reali.json          # sezione 6
python -m siia43.eval.documents.review prepara riferimento-documenti    # sceglie i 15 file da controllare
python -m siia43.eval.documents.review accordo riferimento-documenti    # quanto le correzioni hanno cambiato
python -m siia43.eval.documents.review serve riferimento-documenti --host INDIRIZZO --port 8765   # la pagina per il controllo
```

I corpora sono in `/mnt/dati/semantics/corpora` (vedi `LEGGIMI.md` lì dentro). Le copie di lavoro vanno su un disco locale: di norma `/tmp`.
