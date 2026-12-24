# Documenti, presentazioni e prestazioni

*Bozza del capitolo di Michele De Carolis, 19 dicembre 2026. I numeri vengono da `siia43/eval/documents/RISULTATI.md`, che ha anche i comandi per rifare ogni misura.*

## Il problema

Questa metà della pipeline converte documenti di testo e presentazioni: .docx, .odt, .doc e .rtf da una parte, .pptx, .odp e .ppt dall'altra. Per noi una conversione è fedele quando nel Markdown arriva tutto il testo, nell'ordine giusto, insieme alla struttura che serve a chi lo leggerà dopo, persona o modello che sia: i titoli con il loro livello, gli elenchi con rientro e tipo (puntato o numerato), le tabelle con le celle unite, le note a piè di pagina e, nelle presentazioni, la divisione in diapositive e le note del relatore.

Quello che non è contenuto lo lasciamo fuori di proposito: intestazioni e piè di pagina ripetuti su ogni pagina, numeri di pagina, filigrane, commenti, parti cancellate nelle revisioni. Su commenti e intestazioni avevamo chiesto un parere nella proposta; senza una risposta abbiamo scelto così. Sulle immagini il prof ha risposto: se un'immagine contiene solo testo, il testo va nel documento; altrimenti resta l'immagine, salvata a parte, con un riferimento. Le scelte stanno nella guida per i riferimenti e negli adattatori, e si possono cambiare senza toccare il resto.

## I tool, e perché nessuno basta da solo

Abbiamo provato tre convertitori che scrivono Markdown, più LibreOffice per i formati vecchi.

**Docling** (IBM, versione 2.156) è quello che ricostruisce meglio la struttura. È l'unico che tiene i livelli degli elenchi nelle diapositive e le note del relatore, che conserva il testo delle caselle di testo e i numeri veri degli elenchi ("a)", "I)"), che negli atti amministrativi sono riferimenti. Non legge però i formati vecchi, e numera gli elenchi annidati a modo suo ("2.1.").

**Pandoc** (3.9) è veloce e solido su .docx e .odt, ed è il solo che lascia i richiami delle note al loro posto nel testo. In compenso perde il testo delle caselle di testo, che compaiono in un documento su nove, mette il titolo del documento nei metadati, dove in Markdown sparisce, e nelle diapositive appiattisce gli elenchi.

**MarkItDown** (Microsoft, 0.1.10) è leggero, ma perde le celle unite, appiattisce gli elenchi delle diapositive e non legge .odt, .odp né i formati vecchi.

**LibreOffice** (24.2) legge tutto, ma non scrive Markdown. Lo usiamo per trasformare .doc e .rtf in .docx e .ppt in .pptx: il file nuovo segue poi la strada normale.

| Formato | Docling | Pandoc | MarkItDown |
| --- | --- | --- | --- |
| .docx | sì | sì | sì |
| .odt | sì | sì | no |
| .doc, .rtf | solo via LibreOffice | solo via LibreOffice | solo via LibreOffice |
| .pptx | sì | sì | sì |
| .odp | sì | no | no |
| .ppt | solo via LibreOffice | solo via LibreOffice | solo via LibreOffice |

Il peso di questa tabella si vede su un corpus vero. Su 105.348 file Office pubblici, Docling da solo ne converte il 33,7% e MarkItDown da solo il 45,1%: non perché sbaglino i file che leggono, ma perché due terzi del corpus sono .doc, .ppt e .xls.

## Come la pipeline sceglie il tool

Le regole stanno in un file di configurazione (`config/routing.yaml`), non nel codice. Per ogni tipo di file danno il tool principale e quelli di riserva:

| Formato | Primo tool | Riserve | Perché |
| --- | --- | --- | --- |
| .docx, .odt | Docling | Pandoc, MarkItDown | perde meno testo, tiene le caselle di testo e i numeri veri degli elenchi |
| .docx, .odt con note | Pandoc | Docling, MarkItDown | il solo che lascia i richiami delle note al loro posto |
| .pptx, .odp | Docling | MarkItDown | il solo che tiene i livelli degli elenchi e le note del relatore |
| .doc, .rtf | LibreOffice → .docx | LibreOffice → .odt | poi come i .docx |
| .ppt | LibreOffice → .pptx | LibreOffice → .odp | poi come i .pptx |

Per sapere se un documento ha note il router guarda solo se nel file esiste la parte delle note, senza interpretarlo. Il tipo di un file si legge dai primi byte, non dall'estensione: in GovDocs1 capitano .doc che sono in realtà RTF o documenti di Word per Macintosh.

Ogni uscita passa poi da un **adattatore**, uno per tool, che porta tutti allo stesso stile. Lo stesso documento dà lo stesso Markdown qualunque tool lo converta, e una riserva non cambia l'aspetto dell'uscita. Gli adattatori fanno partire i titoli dal livello 1, ripetono il valore di una cella unita in ogni cella che copre, rimettono i numeri degli elenchi annidati, scrivono le diapositive come `<!-- slide N -->` con le note del relatore citate, e mettono le note a piè di pagina in fondo come `[^1]`. Due correzioni sono nate dai file veri. La prima ricuce gli elenchi degli .odp e .odt scritti da LibreOffice, dove ogni voce è un elenco a sé: senza, Docling perde il terzo livello. La seconda riconosce come titoli le righe brevi tutte in grassetto, perché nei documenti veri la maggior parte dei titoli non usa uno stile da titolo (sotto, nei risultati).

Dopo la conversione c'è un **controllo**. Se l'uscita è vuota, o ha meno del 60% del testo del documento originale (il 90% per Pandoc sui documenti con note, così una casella di testo persa fa passare a Docling), si prova il tool di riserva. Un file cifrato va subito in quarantena, senza altri tentativi.

## Come gira

La conversione è lavoro di CPU, quindi usa processi e non thread. I processi restano accesi tra un documento e l'altro: Docling impiega da 3 a 10 secondi solo per avviarsi. Lo prepariamo una volta sola nel processo che genera i worker, e Pandoc riceve i documenti su una pipe invece di ripartire ogni volta, il che lo rende circa 5 volte più veloce con un'uscita identica byte per byte.

Un file difettoso non deve poter fermare la conversione degli altri. Ogni worker ha un suo gruppo di processi, con un tempo massimo e un limite di memoria per documento che contano anche i processi figli, LibreOffice compreso. Chi li supera viene ucciso con tutti i figli, e il documento passa alla riserva. Le istanze di LibreOffice hanno ciascuna il proprio profilo, perché due istanze sullo stesso profilo si bloccano a vicenda.

Due problemi li abbiamo trovati solo misurando. Il disco condiviso del server serve le aperture dei file una alla volta: un file costa 2,6 ms da solo e 145 ms con 64 richieste insieme, e ogni documento veniva aperto più volte. Ora ogni documento si copia una volta in locale e si lavora sulla copia. Il secondo problema riguarda la memoria: in una prova con 64 worker la memoria del server si è esaurita, e il sistema ha chiuso l'intera sessione dell'utente. Da allora la pipeline tiene sempre libero il 20% della memoria: quando scende sotto, smette di dare lavoro nuovo, chiude i worker fermi e rimanda il documento più pesante.

**Le immagini.** I tre adattatori restituiscono le immagini con i loro byte originali, senza ricodificarle: in Docling sostituiamo i punti in cui il backend apre l'immagine con la libreria di grafica, in Pandoc il filtro Lua lascia il percorso dell'immagine nel pacchetto e i byte si leggono dal file, in MarkItDown li passa mammoth. Formato e dimensioni si leggono dai primi byte, anche per EMF e WMF. Le immagini sotto i 64 pixel per lato (icone, puntini degli elenchi, linee) si tolgono. Le altre si salvano una volta sola per impronta in `USCITA/_immagini/`, e nel Markdown al loro posto c'è un link relativo: il logo ripetuto su venti diapositive è un file solo. Le immagini di intestazioni e piè di pagina restano fuori, come il resto di quelle parti. La lettura delle immagini con il modello è una fase separata, descritta nel capitolo di Antonio insieme alla misura.

Il Markdown si scrive in un file temporaneo che poi si rinomina, così un'interruzione non lascia mai un file a metà. Lo stato di ogni documento sta nel registro SQLite di Antonio, descritto nel suo capitolo.

## Come abbiamo misurato la fedeltà

Abbiamo usato tre livelli, dal più facile al più vicino all'uso vero.

1. **Documenti sintetici.** Un generatore scrive 30 documenti e 15 presentazioni insieme al Markdown atteso: titoli su più livelli, elenchi annidati fino a tre livelli, tabelle con intestazioni unite e celle unite nel corpo, note del relatore, caratteri da proteggere. Ogni file esiste in formato moderno, OpenDocument e vecchio. È un tetto, non una misura: il generatore contiene i casi che conosciamo, e gli adattatori li abbiamo scritti su quelli.
2. **Cosa si perde su 400 .docx veri** (300 italiani di docx-corpus e 100 di NapierOne). Il riferimento è il file stesso: dall'XML si contano titoli, voci di elenco, caselle di testo, celle, link e note, e si controlla quanti arrivano nel Markdown nell'elemento giusto. Misura ciò che si perde, non ciò che si aggiunge per errore.
3. **60 file veri con un riferimento scritto a mano**: 40 documenti e 20 presentazioni scelti in modo ripetibile da GovDocs1, NapierOne e docx-corpus, divisi in due metà. Sulla metà "messa a punto" abbiamo corretto gli adattatori; la metà "misura" l'abbiamo misurata una volta sola, a correzioni finite, così il numero non è gonfiato. Ogni file è misurato anche nelle due versioni fatte con LibreOffice (.odt e .doc, o .odp e .ppt), con lo stesso riferimento.

I riferimenti del terzo livello li ha scritti un agente (Claude) guardando le pagine del documento come immagini, secondo una guida scritta prima (`riferimento-documenti/ANNOTARE.md`), senza vedere né le uscite dei tool né gli adattatori. Ne ho controllati 15 su 30 della metà "misura" con una pagina web che mostra ogni pagina vera accanto al riferimento, e i dubbi dell'agente accanto al punto di cui parlano. Dei 67 dubbi ne ho confermati 63; i 3 sbagliati hanno portato a due regole nuove della guida, e 1 è rimasto senza giudizio. Tra il riferimento dell'agente e quello controllato l'accordo è 1,000 su testo, parole, titoli e tabelle e 0,982 sugli elenchi. Il limite va detto: chi conferma con un sì o un no tende a confermare. L'accordo dice che non ho trovato errori, non che due persone indipendenti scriverebbero lo stesso riferimento; per misurarlo servirebbe una seconda annotazione fatta da zero.

Le metriche leggono riferimento e uscita con lo stesso parser Markdown:

- **Testo:** uno meno la distanza di edit normalizzata su tutto il testo, celle comprese; conta anche l'ordine.
- **Parole:** F1 sulle parole, senza ordine; dice solo se manca testo o ce n'è in più.
- **Titoli:** F1 su livello, testo e ordine; tutti i livelli spostati di uno non sono un errore.
- **Elenchi:** F1 sulle voci, con profondità e tipo.
- **Tabelle:** TEDS medio, con le celle unite ripetute; una tabella mancante vale 0.

Maiuscole e minuscole non contano, i numeri di sezione e i marcatori degli elenchi sono ignorati, e le note contano come se fossero in fondo al documento, dove il Markdown le mette comunque.

## Risultati di fedeltà

**Sui sintetici**, con gli adattatori, i tre tool arrivano a 1,000 su tutte le metriche e in tutti i formati. Da soli si fermano più in basso, e ciascuno perde cose diverse: sui .docx Pandoc fa 0,958 (il titolo del documento finisce nei metadati), Docling 0,943 (gli elenchi annidati numerati a modo suo), MarkItDown 0,915 (le celle unite). Sulle presentazioni MarkItDown e Pandoc perdono tutti i livelli degli elenchi.

**Su 400 .docx veri**, con gli adattatori, Docling conserva tutto il testo e tutte le celle, e il 99% del testo delle caselle di testo, che Pandoc conserva solo al 65%. Pandoc in compenso è il solo che lascia i richiami delle note al loro posto. Da qui le prime due righe della tabella del router.

| Tool | Testo | Caselle di testo | Titoli | Elenchi | Celle | Link | Note |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Pandoc + adattatore | 0,993 | 0,645 | 0,924 | 0,966 | 0,992 | 0,992 | 0,946 |
| Docling + adattatore | **1,000** | **0,991** | 0,920 | 0,977 | **1,000** | 0,992 | 0,950 |
| MarkItDown + adattatore | 0,999 | 0,917 | 0,983 | 0,979 | 0,993 | 0,969 | 0,995 |

**Sui 30 file della metà "misura"**, la pipeline intera, con router e riserve:

| Tipo | File | Testo | Parole | Titoli | Elenchi | Tabelle | Media |
| --- | --- | --- | --- | --- | --- | --- | --- |
| .docx | 20 | 0,960 | 0,982 | 0,508 | 0,662 | 0,680 | 0,703 |
| .odt | 20 | 0,958 | 0,981 | 0,417 | 0,662 | 0,672 | 0,677 |
| .doc | 20 | 0,960 | 0,982 | 0,524 | 0,662 | 0,667 | 0,703 |
| .pptx | 10 | 0,828 | 0,952 | 0,526 | 0,753 | 0,582 | 0,672 |
| .odp | 10 | 0,573 | 0,750 | 0,242 | 0,765 | 0,443 | 0,506 |
| .ppt | 10 | 0,817 | 0,942 | 0,420 | 0,750 | 0,564 | 0,638 |

Il testo arriva quasi tutto: il 98% delle parole nei documenti, il 95% nelle presentazioni. Nelle diapositive la metrica Testo è più bassa perché l'ordine delle caselle è spesso ambiguo: in un file le parole coincidono al 99,9% e Testo vale 0,48, solo per l'ordine.

I titoli erano il punto debole, e la ragione è nei documenti, non nei tool. Nei 20 documenti i riferimenti hanno 205 titoli, ma solo 90 paragrafi usano uno stile da titolo, quasi tutti in due documenti. Gli altri sono righe brevi in grassetto, che i tool scrivono giustamente come testo in grassetto. Sulla metà "messa a punto" abbiamo contato come sono fatti: su 116 titoli, 23 hanno uno stile da titolo, 70 sono tutti in grassetto, 15 hanno solo un carattere più grande, 22 nessuno dei due. Da lì una regola: una riga sola, tutta in grassetto, di al massimo 12 parole, che non finisce col punto ed è seguita da testo normale, diventa un titolo. Fissata la regola sulla metà "messa a punto", l'abbiamo misurata una volta sola sulla metà "misura": i titoli dei .docx passano da 0,165 a 0,508, e la media da 0,617 a 0,703. Sui sintetici non cambia niente. Restano fuori i titoli solo sottolineati o solo più grandi, perché il Markdown dei tool non lo dice.

Le tabelle dipendono da cosa si chiama tabella. Una griglia di dati allineata con le tabulazioni, per chi guarda è una tabella e per i tool è testo; le cornici a una colonna di certe diapositive, per i tool sono tabelle e per chi guarda no. Nella guida abbiamo scelto lo sguardo di chi legge, quindi la misura conta come errori dei tool entrambi i casi.

Gli .odp perdono un quarto delle parole rispetto ai .pptx da cui li abbiamo ricavati. Non abbiamo ancora capito se la perdita avvenga nella conversione di LibreOffice o nella lettura di Docling. Gli .odp veri, però, sono rari: nei corpora pubblici che abbiamo usato ce n'è uno solo.

Sui documenti i tre tool con l'adattatore sono vicini: sui .docx della metà "misura" MarkItDown fa 0,719, la pipeline 0,703, Docling 0,698, mentre sulla metà "messa a punto" vince Docling. Con 20 documenti per metà la differenza sta nel rumore, e il router non si sceglie guardando la metà con cui si misura. Resta Docling, che sulle caselle di testo e sugli elenchi è più solido.

## Robustezza

Una prima prova su 1.303 file pubblici, tra cui 300 protetti da password e 100 con l'intestazione rovinata apposta, ha convertito tutti i 903 file leggibili e messo in quarantena gli altri con il motivo giusto. Nel farlo ha fatto correggere tre cose: i .ppt con password si riconoscono da un campo dello stream "Current User", non dallo stream che di solito lo segnala e che spesso manca; i .docx con password non sono archivi ZIP ma contenitori OLE, e la scansione li vedeva come file sconosciuti; i documenti di Word per Macintosh salvati come .doc si riconoscono dai primi byte e LibreOffice li converte.

La prova grande, su 105.348 file, è nella sezione successiva. Dei 4.906 file in quarantena, 4.810 non erano leggibili da nessuno: 2.476 di formato non riconosciuto, 2.307 cifrati, 27 con password. Gli errori veri sono 96, cioè lo 0,1% dei file leggibili: 31 oltre il limite di memoria, 30 oltre il tempo massimo, 29 casi di LibreOffice caduto, 6 altri.

## Prestazioni

**Quanti worker.** Su un campione fisso di documenti leggibili (.docx, .doc, .pptx e .ppt mescolati), contando la velocità a regime, cioè tra il 10% e il 90% dei documenti:

| Worker | Documenti al secondo | Resa per worker rispetto a uno |
| --- | --- | --- |
| 1 | 2,4 | – |
| 4 | 9,9 | 102% |
| 8 | 17,9 | 92% |
| 16 | 34,8 | 89% |
| 32 | 63,3 | 81% |
| 64 | **92,1** | 59% |

Fino a 32 worker la velocità cresce quasi in proporzione. Sopra cala la resa per worker, perché con 64 processi la banda di memoria della macchina è satura: una semplice copia di memoria è due volte più lenta con 64 processi che con 32. Il picco di memoria con 64 worker è 58,6 GB. Prima delle correzioni descritte sopra (una sola lettura per documento, Docling preparato una volta, Pandoc sempre acceso, niente ricodifica delle immagini che poi scartiamo) la pipeline si fermava a circa 43 documenti al secondo.

**La prova su oltre 100.000 file.** Il professore chiedeva una pipeline che scali oltre 100.000 documenti e che regga errori e interruzioni. L'abbiamo provata su 105.348 file Office veri e pubblici, 109 GB: 300 archivi di GovDocs1, i set completi di NapierOne compresi 2.000 file con password e 2.000 con l'intestazione rovinata, i fogli Enron e qualche file da altre fonti. Lo script che li scarica tiene l'impronta di ogni file, quindi il corpus si può rifare identico. La conversione è stata interrotta apposta tre volte, come succederebbe in un uso vero.

| Cosa | Risultato |
| --- | --- |
| Convertiti | 100.442 su 105.348 (95,3%); tra i file leggibili, 99,9% |
| Tempo totale | 70 minuti con 64 worker, di cui 18 di scansione |
| Velocità a regime | 32,4 file al secondo |
| Ctrl-C al 20% | la pipeline si ferma in 60 secondi e non lascia processi accesi |
| kill -9 al 45% | nessun processo orfano; alla ripresa 216 file in lavorazione tornano in coda, nessuno perso |
| Un LibreOffice ucciso al 70% | la pipeline continua, il file passa al tentativo dopo |
| Seconda passata | 18 secondi, non rifà niente |
| Controlli finali | ogni file convertito ha il suo Markdown, nessun file scritto a metà |
| Riproducibilità | 2.000 file riconvertiti: tutti uguali lo stesso giorno, 1.994 il giorno dopo (6 campi data) |

La velocità è un terzo di quella del campione sopra perché il corpus è diverso: due terzi sono .doc, .ppt e .xls, e quasi la metà dei file (47.817) è passata da LibreOffice, che costa molto più di una lettura diretta. La scansione, che calcola l'impronta di 109 GB sul disco condiviso, occupa un quarto del tempo.

Lo stesso corpus, con gli stessi worker, convertito da un tool solo:

| | Convertiti | Tempo |
| --- | --- | --- |
| La pipeline | 100.442 (95,3%) | 70 min |
| Docling da solo | 35.452 (33,7%) | 75 min |
| MarkItDown da solo | 47.556 (45,1%) | 76 min |

**Le immagini del corpus grande.** Abbiamo riconvertito lo stesso corpus salvando le immagini, e poi le abbiamo fatte leggere tutte dal modello scelto con la misura di Antonio (Qwen3-VL-8B, con vLLM sulle due GPU H200 del server):

| Cosa | Risultato |
| --- | --- |
| Immagini diverse | 287.096, usate 332.895 volte in 34.440 file |
| Lette | 286.976; 120 PNG rotti in quarantena |
| Trascritte al posto dell'immagine | 29.245 (10,2%), di cui 2.465 formule accettate senza il controllo dell'OCR |
| Rimaste immagini | 257.689, 154.397 con le parole visibili nel testo alternativo |
| Fermate dal controllo con l'OCR | 2.407 trascrizioni non ritrovate dall'OCR, rimaste immagini |
| Markdown riscritti | 32.102 |
| Tempo | 6 ore e un quarto, 13 immagini al secondo |

All'inizio la lettura andava a 7 immagini al secondo: ogni processo della GPU preparava un gruppo di immagini, lo passava al modello e poi faceva l'OCR, uno dopo l'altro, e la GPU restava ferma metà del tempo. Ora i tre passi lavorano su gruppi diversi nello stesso momento. Una prima conversione era andata a 1,7 file al secondo, con 12.784 file falliti, perché avevamo messo le copie di lavoro sul disco condiviso: lì LibreOffice si chiude all'avvio. Con le copie sul disco locale la conversione è tornata alla velocità solita, e la ripresa dal registro ha rifatto solo i file mancanti.

Da soli i due tool impiegano di più convertendo due o tre volte meno file: i fogli grandi li fanno più lentamente del convertitore dei fogli di Antonio, e i file che non sanno leggere vengono riprovati prima di finire in quarantena.

## Limiti

- **I riferimenti** li ha scritti un agente e li ha controllati una persona sola, confermando o correggendo. Una seconda annotazione indipendente misurerebbe quanto sono solidi.
- **I .docx moderni sono pochi nella prova grande** (circa 5.700), perché la fonte più ricca, docx-corpus, blocca i download dopo un centinaio di file. **.odt e .odp veri** non ne abbiamo trovati: quelli misurati li abbiamo ricavati noi con LibreOffice.
- **I titoli solo sottolineati o solo più grandi** non si recuperano dal Markdown dei tool; servirebbe leggere la formattazione dal file.
- **Gli .odp perdono un quarto delle parole**, e non sappiamo ancora dove.
- **I grafici disegnati dal programma** (i grafici di Word e PowerPoint, gli oggetti incorporati) non sono immagini nel file: restano fuori, o al massimo come segnaposto, senza i loro dati.
- **La riproducibilità dipende dal giorno in 6 file su 2.000.** Riconvertiti lo stesso giorno, i 2.000 file sono tutti uguali byte per byte; riconvertiti il giorno dopo, 6 cambiano, tutti .doc e .ppt passati da LibreOffice, perché contengono un campo data automatico ("Last updated on …", la data a piè di diapositiva) che LibreOffice ricalcola all'apertura, come farebbero Word e PowerPoint. Il Markdown mostra quindi la data della conversione, non quella in cui il documento è stato salvato. Per evitarlo bisognerebbe leggere il valore salvato del campo prima che LibreOffice lo aggiorni.
