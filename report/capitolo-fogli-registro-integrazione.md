# Fogli di calcolo, registro e riga di comando

*Bozza del capitolo di Antonio Bottalico, 20 dicembre 2026. I numeri vengono da `siia43/eval/sheets/RISULTATI.md` e `siia43/INTEGRAZIONE.md`, che hanno anche i comandi per rifare ogni misura.*

## Il problema

Questa metà della pipeline fa due cose. La prima è convertire i fogli di calcolo (.xlsx, .xls, .ods e .xlsb). La seconda è tutto quello che sta intorno ai convertitori: trovare i file nella cartella di ingresso, ricordare cosa è stato fatto, scrivere il log e il resoconto, e la riga di comando che tiene insieme il resto.

Un foglio non è un documento. In un documento conta il testo nell'ordine giusto; in un foglio conta sapere a quale riga e a quale colonna appartiene ogni valore. "37" da solo non serve a niente: serve "Totale = 37 per Puglia". Per questo la domanda principale non è se il testo arriva nel Markdown, ma se ogni numero arriva sotto il nome di colonna giusto.

I fogli veri rendono la cosa difficile. Le tabelle non cominciano in A1, sopra hanno titoli e sotto note; le intestazioni occupano due o tre righe, a volte con celle unite e a volte no; nello stesso foglio ci sono più tabelle, affiancate o una sotto l'altra; righe vuote interrompono una tabella senza finirla; e molti fogli sono moduli o cruscotti, con etichette e valori sparsi. Una tabella Markdown invece ha una sola riga di intestazione e nessuna cella unita. Convertire un foglio vuol dire quindi decidere dove stanno le tabelle, quali righe sono intestazione e come comporre i nomi di colonna.

## Perché un convertitore nostro

I tre tool del capitolo di Michele leggono anche i fogli, ma nessuno ricostruisce la struttura. MarkItDown e Docling mettono tutto il foglio in una tabella sola e prendono la prima riga come intestazione: un titolo in A1 diventa il nome della prima colonna, e le colonne sotto una cella vuota si chiamano "Unnamed: 0". Le intestazioni su più righe si perdono. Docling perde anche i nomi dei fogli. Pandoc legge solo i .xlsx, e non apre quelli scritti da openpyxl, perché non segue i percorsi assoluti dentro il pacchetto. Quanto ai formati, MarkItDown legge .xlsx e .xls ma non .ods, Docling .xlsx e .ods ma non .xls, e nessuno dei tre legge i .xlsb.

Poi ci sono tempo e memoria. Sui 248 .xlsx veri che tutti e tre convertono senza errori, il nostro convertitore impiega 20,5 secondi in tutto, Docling 308 e MarkItDown 352; la memoria di picco è 346 MB contro 2,6 e 3,2 GB. Con 64 worker sulla stessa macchina, quella differenza di memoria decide quanti processi ci stanno.

## Come funziona il convertitore

**Lettura.** Leggiamo i file con calamine, una libreria in Rust, attraverso il suo modulo Python. Restituisce i valori calcolati salvati nel file, la posizione della prima cella usata e le celle unite dei .xlsx e dei .xls; per i .ods le celle unite le leggiamo noi dal `content.xml`. Usiamo i valori salvati e non quelli mostrati: 0,15 resta 0,15 e non diventa 15%, perché calamine non legge i formati di visualizzazione. Le date si scrivono `AAAA-MM-GG` e i numeri con 15 cifre significative, quelle che mostra Excel: 0,1 + 0,2 resta 0,3. Le formule senza un valore salvato (file scritti da programmi che non calcolano) restano vuote, con un avviso.

Tre accorgimenti sono nati dai file veri. Circa il 2% dei .xlsx di Enron, quelli con vecchi fogli di dialogo di Excel 5, calamine li rifiuta: li rileggiamo con openpyxl in sola lettura, prendendo le celle unite dall'XML. Su alcuni file calamine va in panico, un errore di Rust che in Python non è un'eccezione normale e sfuggiva ai controlli: ora lo trasformiamo in un errore normale e, per i .xlsx, riproviamo con openpyxl. I .xlsb non li legge bene nessuno: il router li fa passare da LibreOffice, che li salva in .xlsx, e poi dal nostro convertitore.

**Dove sono le tabelle.** L'analisi di un foglio procede in quattro passi.

1. *Blocchi.* Le celle piene separate da righe o colonne vuote formano blocchi distinti. Si taglia il foglio lungo le righe vuote, poi ogni striscia lungo le colonne vuote, e così via finché non resta niente da tagliare. Una cella unita conta come piena in tutta la sua area, e una cella che contiene solo spazi conta come vuota. Le colonne vuote larghe una e messe a intervalli regolari (una colonna di dati, una vuota, per tutta la tabella) sono spaziatori e non tagliano.
2. *Testi e tabelle.* Un blocco con una sola cella per riga è testo: un titolo, una nota, un paragrafo. Gli altri blocchi sono tabelle.
3. *Ricuciture.* Due blocchi affiancati sulle stesse righe, per esempio le etichette in A e i valori in E, sono una tabella sola. Una tabella interrotta da una o due righe vuote che riprende con lo stesso tipo di dati resta una, anche quando riprende con un'etichetta di sezione o con una riga di totali che lascia vuote le colonne in mezzo. Un'intestazione separata dai dati da una riga vuota torna alla sua tabella, anche quando è più larga dei dati o tra le due c'è un'etichetta di sezione. Un testo subito sopra una tabella ne diventa il titolo.
4. *Dentro la tabella.* Le prime righe con un'etichetta sola sono titoli. Poi viene l'intestazione: la prima riga se è fatta di etichette (testi, anni o date) sopra le colonne con i numeri, più le righe sotto che le sue celle unite si portano dietro o che sono ancora etichette sopra i numeri. Le intestazioni su più righe diventano nomi composti ("2024 · Q1"). Un'etichetta di gruppo scritta una volta sola, senza cella unita, vale per le colonne vuote alla sua destra che hanno un nome più in basso. Una coppia "Data:" seguita dal suo valore è un campo, non due nomi di colonna, e va sopra la tabella come testo.

La figura con il foglio di esempio mostra il risultato su un foglio piccolo: due righe di titolo, un'intestazione su due righe con gli anni scritti una volta sola, una riga vuota prima dei dati e una prima del totale, una nota a destra.

**Il Markdown.** Ogni foglio diventa una sezione con il suo nome, nell'ordine del file; i fogli nascosti si convertono e si segnano come tali. Ogni tabella ha una riga con il titolo, se c'è, e l'intervallo di celle da cui viene (`A1:E10`), così chi legge sa da dove vengono i dati. Una cella unita nel corpo ripete il suo valore in ogni cella che copre. Le tabelle lunghe si dividono in parti di 200 righe e ogni parte ripete l'intestazione: un pezzo di tabella preso da solo, per esempio da un sistema di ricerca che spezza il testo, resta comprensibile. In alternativa il convertitore scrive tabelle HTML con le celle unite vere; la scelta sta nel file delle regole, con il numero di righe per parte e se tenere i fogli nascosti.

## Registro, log e riga di comando

**La scansione.** Il primo passo di ogni esecuzione è guardare la cartella di ingresso. Il tipo di un file si legge dai primi byte, non dall'estensione. Nella prova grande, per esempio, 1.100 .docx con password non erano archivi ZIP ma contenitori OLE, 500 .pps erano presentazioni .ppt, e 2.476 file con i primi byte rovinati non erano niente di riconoscibile: ognuno ha preso la sua strada, quarantena compresa, senza far perdere tempo ai convertitori. Lo stesso controllo riconosce un documento RTF o HTML salvato con l'estensione di Word. I .xlsb si riconoscono dal contenuto del pacchetto; nelle prime versioni venivano saltati, perché la loro estensione non era tra quelle d'ufficio. Per ogni file si calcola un'impronta sha256, con più thread in parallelo: due file con la stessa impronta si convertono una volta sola, e un file con un'impronta diversa da quella registrata è cambiato e va rifatto. La scansione è incrementale: se percorso, dimensione e data di modifica sono quelli già registrati, il file non si riapre. I file che non sono d'ufficio (PDF, immagini) si registrano come saltati senza aprirli, così il resoconto dice quanti erano.

**Il registro.** Lo stato di ogni file sta in un database SQLite, che è l'unica memoria tra un'esecuzione e l'altra. Un file può essere da fare, in lavorazione, fatto, fallito (si riprova, al massimo due tentativi in tutto), in quarantena (non ci si riprova: cifrato, formato non supportato, troppi fallimenti), doppione di un altro file, saltato perché non d'ufficio, o sparito dalla cartella. Si salva a ogni esito, così un'interruzione non fa perdere più dell'ultimo file. Il database è in modalità WAL: il resoconto, o un'altra shell, può leggerlo mentre la pipeline scrive.

La ripresa distingue due casi. Dopo un arresto ordinato (Ctrl-C o SIGTERM) i file presi e non ancora iniziati tornano da fare, senza costi. Dopo una caduta brusca (kill -9, macchina spenta) all'avvio si trovano file ancora segnati in lavorazione: tornano da fare, il tentativo in corso non conta, ma si conta un'interruzione. Un file che era in lavorazione durante tre cadute è probabilmente lui a provocarle, e va in quarantena. Se invece è il gruppo dei worker a non partire, i file tornano da fare senza contare interruzioni: è un errore della macchina, non dei file. La figura degli stati nel capitolo di Michele riassume questo percorso.

**Il log e il resoconto.** Il log è in JSON, una riga per evento: inizio e fine di ogni esecuzione con le opzioni, scansione, ripresa, ogni tentativo di un convertitore su un file (anche fallito), l'esito finale di ogni file e i segnali di arresto. Si legge con jq, con pandas o a occhio, e un'interruzione rovina al massimo l'ultima riga. Il resoconto si ricava dal registro, in Markdown da leggere e in JSON da confrontare tra esecuzioni: quanti file per stato e per tipo, tempi e memoria per convertitore (mediana, 95° percentile, massimo), gli errori più frequenti con un esempio, i file più lenti e l'elenco delle esecuzioni.

**La riga di comando.** Tre comandi: `run` converte, `scan` fa solo la scansione per vedere cosa c'è, `report` rifà il resoconto. I Markdown finiscono in un albero di cartelle uguale a quello di ingresso, con ".md" aggiunto in fondo al nome: `relazione.doc` e `relazione.docx` danno due file diversi, e i nomi troppo lunghi per il filesystem si accorciano con un'impronta. Le opzioni principali sono il numero di worker, quanti di questi possono usare LibreOffice, e dove fare le copie di lavoro. Rilanciare lo stesso comando riprende da dove si era fermato: i file convertiti non si rifanno, quelli cambiati sì. Il primo Ctrl-C finisce i documenti in corso e chiude in ordine; il secondo interrompe subito.

## Una pagina per provarla

Per provare la pipeline senza la riga di comando c'è una pagina web, `python -m siia43.web`. Si caricano dei file, anche cartelle intere trascinandole nella pagina, oppure si indica una cartella già sul disco. Poi si lancia la conversione e si guarda cosa succede.

La pagina non ha una pipeline sua. Lancia `siia43.cli run` in un processo a parte, come lo si lancerebbe a mano, e legge quello che la pipeline lascia sul disco: il registro, in sola lettura (essendo in WAL non disturba chi scrive), il log e i Markdown. Quello che si vede è quindi il comportamento vero, con scansione, router, worker, LibreOffice e riserve. Mentre la conversione gira, la pagina mostra i conteggi per stato e le righe della riga di comando. Per ogni file mostra:

- il convertitore usato, il tempo, la memoria e l'eventuale errore;
- i tentativi presi dal log, cioè quale convertitore ha provato, com'è andata e se è passato alla riserva;
- il Markdown, reso e come testo;
- per i fogli di calcolo, le celle originali lette con calamine, con le celle unite evidenziate, per confrontarle con le tabelle che ne sono uscite.

Tre pulsanti fanno vedere la ripresa: "Ferma" fa come Ctrl-C, "Interrompi di colpo" come kill -9, "Riprendi" rilancia lo stesso comando. Su 400 fogli Enron, dopo un kill -9 a metà, la ripresa ha rimesso in coda i 14 file che erano in lavorazione e ha finito tutti i 400 file senza convertirne nessuno due volte.

I file caricati restano dati non fidati. Li apre solo la pipeline, e calamine per mostrare le celle, in un processo a parte con tempo e memoria limitati. Il Markdown si mostra senza lasciar passare HTML: un foglio con `<script>` in una cella mostra il testo, non lo esegue. Il server ascolta solo sulla macchina locale e chiede un codice d'accesso, stampato all'avvio.

## Come abbiamo misurato i fogli

**Le metriche.** La metrica principale, *celle al posto giusto*, è la quota di celle del riferimento che nell'uscita stanno nella stessa riga della tabella e sotto un nome di colonna uguale; se nel riferimento la tabella non ha intestazione, conta la posizione della colonna. È severa: se il nome di una colonna non coincide, tutte le celle di quella colonna contano come perse. Accanto misuriamo i nomi di colonna ritrovati, composti compresi; i *valori ritrovati ovunque*, che dicono quanto contenuto resta anche a struttura persa; il rapporto tra numero di tabelle; i nomi dei fogli; e il TEDS, una distanza tra alberi usata per le tabelle, calcolato sulle prime 30 righe e 10 colonne perché il suo costo cresce come il cubo delle celle. Le tabelle dell'uscita si abbinano una a una a quelle del riferimento, e le parti di una tabella divisa si ricuciscono, ma solo dentro lo stesso foglio.

**Fogli sintetici.** Un generatore scrive 60 cartelle di lavoro, ognuna in .xlsx, .xls e .ods, insieme al Markdown atteso. Ogni foglio mescola a caso i casi difficili: tabelle non in A1, titoli sopra, intestazioni su due righe con celle unite, celle unite in verticale nel corpo, più tabelle nello stesso foglio, tabelle senza intestazione, note, fogli nascosti e vuoti, tabelle da migliaia di righe. Il Markdown atteso è scritto dal generatore, da zero, ma segue le stesse regole del convertitore: su questi fogli il nostro 1,000 è un tetto, non una misura.

**Fogli veri con riferimento.** La misura vera è su 60 fogli veri presi da Enron, GovDocs1 e NapierOne: 30 .xlsx, 15 .xls e 15 .ods, piccoli, medi e grandi in parti uguali. I riferimenti non vengono dal nostro convertitore: le decisioni di struttura di ogni foglio (dove sta ogni tabella, quante righe ha l'intestazione, cosa è titolo e cosa è nota) sono scritte in un file di annotazioni guardando le celle grezze, secondo criteri fissati in una guida, e uno script ne ricava il Markdown prendendo i valori dalle celle. In tutto sono 459 tabelle; due file molto ripetitivi seguono una regola fissa sui marcatori del foglio, controllata a campione.

I 60 fogli sono divisi a caso in due metà con la stessa proporzione di tipi. Sulla prima, la *messa a punto*, abbiamo corretto le regole del convertitore; la seconda, la *misura*, serve solo per il numero finale, e non l'abbiamo aperta mentre correggevamo.

## Risultati

**Sui fogli sintetici** il nostro convertitore ritrova tutte le celle al posto giusto in tutti e tre i formati. MarkItDown ne ritrova il 16%, Docling il 45% (il 56% con il suo adattatore), Pandoc non apre nessuno dei 60 .xlsx. Quelli che aprono i file tengono però più del 90% dei valori: il contenuto c'è, è la struttura che manca.

**Sui 30 fogli veri della metà "misura"** il nostro convertitore mette al posto giusto tra il 54% e il 63% delle celle, secondo il formato; gli altri tool tra il 20% e il 32%. Tutti e quattro ritrovano quasi tutti i valori, dall'89% in su; nessun file fallisce. Il nostro resta il migliore su tutte le metriche di struttura, ma circa metà delle celle non sta ancora sotto il nome di colonna giusto. Sui 30 file, 14 sono sopra 0,9, quasi tutti tabelle semplici e molti .ods di dati aperti, e 9 sotto 0,1.

**Le correzioni.** Le regole del convertitore le abbiamo corrette in due giri, sempre e solo sulla metà di messa a punto. Guardando i fogli uno per uno, le perdite venivano soprattutto da quattro cause: titoli o note attaccati all'intestazione, una riga vuota tra intestazione e dati, fogli-modulo e cruscotti, intestazioni su più righe senza celle unite. Il primo giro ha affrontato le tre che si possono risolvere con regole generali, più le colonne vuote tra i gruppi. Il secondo ha aggiunto le sezioni, i totali, le colonne spaziatrici, le intestazioni con etichette ripetute su ogni colonna, i gruppi di colonne radi a destra di un'intestazione con celle unite, e altri casi di intestazione staccata dai dati. Ogni regola ha un test.

Il secondo giro rende molto meno sulla misura che sulla messa a punto: +0,013 contro +0,112. Buona parte delle regole nuove copre forme che nell'altra metà sono rare. È esattamente il motivo per cui abbiamo diviso i fogli, e il numero da citare è quello della metà di misura.

Tre cautele. Le quattro cause del primo giro le avevamo viste su tutti i 60 fogli prima di dividerli, e due degli esempi sono finiti nella metà di misura; le correzioni non li hanno risolti e non li abbiamo ritoccati per farlo. La metà di misura l'abbiamo misurata tre volte invece di una: a metà del secondo giro un suo file era sceso da 1 a 0, e senza aprirlo abbiamo cercato la causa confrontando la versione vecchia e la nuova su 1.500 fogli senza riferimento. Era una riga di soli spazi tra intestazione e dati in una tabella di soli testi, diventata vuota con la regola sugli spazi; l'abbiamo corretta con una regola e un test. Infine, in alcuni riferimenti un'etichetta di gruppo non copre le colonne sotto, come invece vorrebbe la guida; non li abbiamo corretti, per non adattare i riferimenti al convertitore.

**Robustezza e velocità.** Su 570 fogli veri senza riferimento (Enron, GovDocs1, NapierOne) il nostro convertitore non fallisce su nessun file; MarkItDown fallisce su 13, Pandoc su 6. La conversione di un foglio richiede in mediana da 14 a 99 millesimi di secondo secondo il formato. Su 3.000 file Enron a caso, dopo tutte le correzioni, la mediana è 7 millesimi e la memoria di picco 176 MB: le regole nuove non hanno rallentato niente.

**Nella prova su oltre 100.000 file** descritta nel capitolo di Michele i fogli erano 42.692. Il nostro convertitore ne ha convertiti 42.641; i 10 .xlsb sono passati da LibreOffice e poi da lui. Dodici file sono passati alla riserva MarkItDown, che li ha convertiti: .xlsx con collegamenti esterni rotti, che non aprono né calamine né openpyxl, e .xls scritti con una codifica che calamine non conosce. In quarantena sono finiti 27 .xls con password e 2 .xlsx illeggibili. Dentro la pipeline, con 64 worker in parallelo e la copia di ogni file in locale, un foglio richiede in mediana 0,18 secondi e nel 99% dei casi meno di 1,4; il più lento, un .ods molto grande, 123 secondi. Sullo stesso corpus, da soli, Docling non converte nessun .xls e MarkItDown nessun .ods.

## La prova d'integrazione

Prima della prova grande abbiamo messo insieme le due metà su un campione di 1.000 file, scelto con un seme fisso da uno script: 411 fogli (Enron, NapierOne, GovDocs1 e gli 11 .xlsb di Apache POI) e 589 documenti e presentazioni (docx-corpus, NapierOne compresi 60 file con password e 20 con i primi byte rovinati, GovDocs1 compresi i suoi 4 .rtf). La prova è girata con 32 worker e un tetto di memoria di 100 GB.

| Prova | Risultato |
| --- | --- |
| Prima passata | 1.000 file in 41 s: 919 convertiti, 81 in quarantena |
| Quarantena | 61 cifrati e 20 di formato non riconosciuto: tutti e soli i file attesi |
| Seconda passata | scansione in 0,25 s, niente da rifare |
| Ctrl-C dopo circa 300 file | arresto ordinato in 8 s |
| kill -9 dopo circa 600 file, worker compresi | nessun processo rimasto; alla ripresa 102 file rimessi in coda, nessuno in quarantena |
| Ripresa fino alla fine | stessi stati della prima passata per tutti i 1.000 file, nessun file convertito due volte |

Confrontando i Markdown della prima passata con quelli della passata interrotta, 917 su 919 erano identici byte per byte. I due diversi erano .doc con un campo "nome del file", che LibreOffice aggiornava scrivendoci il percorso della copia di lavoro, diverso a ogni esecuzione. Michele l'ha corretto nella sua parte. Su tutti gli altri la ripresa dà esattamente lo stesso risultato di una conversione senza interruzioni.

La stessa prova, su scala cento volte più grande e con le interruzioni nel mezzo di una conversione di 70 minuti, è nel capitolo di Michele.

## Limiti

- **Metà delle celle dei fogli veri** non sta ancora sotto il nome di colonna giusto. Le cause che restano sono i fogli-modulo e i cruscotti, dove la tabella si spezza in molte piccole o blocchi diversi si uniscono; le intestazioni a pannelli, con un'area per ogni gruppo di colonne; i titoli uniti in verticale accanto all'intestazione; e le intestazioni da rendiconto alte più di quattro righe o con numeri dentro. Lì una regola generale rischia di peggiorare i fogli normali.
- Un'etichetta di sezione subito sotto un'intestazione su due righe la ferma alla prima riga. L'abbiamo trovato preparando l'esempio di questo capitolo.
- I numeri sono i valori salvati, non come appaiono: niente percentuali, niente simboli di valuta.
- Righe e colonne nascoste si convertono come le altre.
- I .xlsx con collegamenti esterni rotti e i .xls con codifiche che calamine non conosce li lasciamo alle riserve o alla quarantena: nella prova grande sono 14 fogli su 42.692.
