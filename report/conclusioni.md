# Conclusioni

*Bozza comune, 20 dicembre 2026, da rivedere insieme.*

## Le cinque richieste

**Conservare la struttura.** Nei documenti il testo arriva quasi tutto: il 98% delle parole nei documenti e il 95% nelle presentazioni, sulla metà dei riferimenti che non abbiamo usato per mettere a punto le regole. Elenchi e tabelle arrivano per due terzi. I titoli sono la parte più debole, perché molti documenti non li segnano con uno stile da titolo ma solo con il grassetto. Una regola su questo ha portato i titoli dei .docx da 0,17 a 0,51. Nei fogli di calcolo il nostro convertitore mette sotto il nome di colonna giusto tra il 54% e il 63% delle celle, secondo il formato. Gli altri tool si fermano tra il 20% e il 32%, anche se quasi tutti i valori arrivano con ogni tool. Su file costruiti apposta, con i casi difficili noti, i convertitori arrivano al massimo; sui file veri la distanza dal massimo resta grande, e il capitolo di ciascuno spiega dove.

**Scalare oltre 100.000 documenti.** La pipeline ha convertito 105.348 file pubblici, 109 GB, in 70 minuti con 64 worker: 100.442 file, il 95,3% del totale e il 99,9% di quelli leggibili. Fino a 32 worker la velocità cresce quasi in proporzione al loro numero; sopra la frena la banda di memoria della macchina.

**Resistere a errori e interruzioni.** Nella prova grande la conversione è stata fermata con Ctrl-C, uccisa con kill -9 e privata di un LibreOffice a metà lavoro. Ogni volta è ripartita senza perdere file e senza convertirne nessuno due volte, e la seconda passata è durata 18 secondi. Nella prova d'integrazione su 1.000 file, la ripresa dopo un kill -9 ha dato gli stessi Markdown, byte per byte, di una conversione senza interruzioni. Le due eccezioni sono state trovate così e corrette. I file illeggibili (cifrati, rovinati, di formato sconosciuto) vanno in quarantena con il motivo. Gli errori veri sono stati lo 0,1% dei file leggibili.

**Scegliere il tool.** Il router manda ogni formato al convertitore che lo tratta meglio e ha sempre una riserva. Sullo stesso corpus e con gli stessi worker, Docling da solo converte il 33,7% dei file e MarkItDown da solo il 45,1%, contro il 95,3% della pipeline.

**Prestazioni.** Su un campione di documenti leggibili la pipeline converte 92 documenti al secondo con 64 worker. Sul corpus grande la velocità scende a un terzo, perché quasi metà dei file passa da LibreOffice. Sui fogli il convertitore nostro impiega in mediana 0,18 secondi a file dentro la pipeline. Sui 248 .xlsx che tutti e tre i tool convertono senza errori, ci mette 20 secondi contro i 308 di Docling e i 352 di MarkItDown.

## Cosa abbiamo imparato

- **Nessun tool basta da solo.** Ciascuno sbaglia cose diverse, e la scelta per formato, con le correzioni degli adattatori e una riserva, vale più di qualunque tool singolo.
- **L'estensione non dice tutto.** Nella prova grande 1.100 .docx con password erano contenitori OLE e non archivi ZIP, 500 .pps erano presentazioni .ppt, e 2.476 file con i primi byte rovinati non erano niente di riconoscibile. Leggendo il tipo dai primi byte ognuno ha preso la strada giusta, quarantena compresa, senza far perdere tempo ai convertitori.
- **I file costruiti apposta non bastano.** Su quelli entrambe le metà arrivano al massimo, sui file veri no. Le misure che contano sono quelle sui file veri.
- **Il numero onesto è quello sulla metà mai guardata.** Abbiamo diviso i riferimenti in due metà: una per correggere le regole, l'altra solo per misurare. Le regole rendono molto meno sulla seconda metà che sulla prima, ed è il numero della seconda quello da citare.
- **Prima di comprare velocità, guardare dove si aspetta.** La lettura delle immagini andava a 2,4 al secondo; non serviva una GPU in più, bastava dare al modello gruppi più grandi, e la stessa fase è passata a 10-12 immagini al secondo.
- **Le prove di interruzione trovano errori veri.** Il campo "nome del file" dei .doc, aggiornato da LibreOffice a ogni conversione, lo ha trovato il confronto byte per byte dopo un kill -9.

## Cosa resta da fare

- **Riferimenti più solidi.** I riferimenti sono 60 documenti e 60 fogli, annotati una volta sola. Una seconda annotazione indipendente direbbe quanto sono affidabili; servirebbero anche più file per tipo, e .odt e .odp veri, che nei corpora pubblici non abbiamo trovato.
- **Fogli-modulo e cruscotti.** Sono la causa principale delle celle perse nei fogli veri, e le regole generali lì rischiano di peggiorare i fogli normali. Servirebbe un modo diverso di riconoscere le tabelle, per esempio imparato dai riferimenti.
- **Titoli dalla formattazione.** I titoli solo sottolineati o solo più grandi si recuperano solo leggendo la formattazione dal file, non dal Markdown dei tool.
- **Immagini.** Le immagini ora si salvano e un modello le legge: su 420 immagini di riferimento il modello da 8 miliardi riconosce quasi nove immagini di testo su dieci e, quando trascrive, sbaglia il 5% dei caratteri. Restano da fare le tabelle, che escono spesso appiattite in righe, le formule, che il controllo con l'OCR scarta, e un riferimento con più immagini di testo. La lettura delle immagini del corpus grande, 6-8 ore su una GPU, non l'abbiamo ancora fatta.
- **Casi rari.** I fogli con collegamenti esterni rotti o con codifiche insolite, le date automatiche che LibreOffice ricalcola all'apertura, e gli .odp che perdono un quarto delle parole.
