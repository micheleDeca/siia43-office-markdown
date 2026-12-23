# Introduzione

*Bozza comune, 20 dicembre 2026, da rivedere insieme. I numeri vengono dai due capitoli che seguono.*

## Il compito

Il compito SIIA-43 chiedeva una pipeline che prenda una cartella di documenti Office di ogni tipo, compresi quelli OpenOffice, e scriva per ogni documento un file Markdown che ne riproduca il più fedelmente possibile struttura e contenuto. Le richieste erano cinque: conservare la struttura del documento di partenza; scalare oltre 100.000 documenti; resistere agli errori e alle interruzioni, registrando ogni operazione; usare tool diversi scegliendo quello adatto a ogni documento; e andare il più veloce possibile. Prima di scrivere codice andavano studiati i tool esistenti, per capire quali usare e come metterli insieme.

Un Markdown fedele serve soprattutto a chi viene dopo: un sistema di ricerca che spezza i documenti in pezzi, o un modello linguistico che deve leggerli. A loro servono il testo nell'ordine giusto, i titoli con il loro livello, gli elenchi, e le tabelle con ogni valore sotto la sua intestazione. Queste quattro cose sono anche quelle che abbiamo misurato.

## Cosa abbiamo costruito

La pipeline è un programma Python che si lancia da riga di comando su una cartella. Per ogni file legge il tipo reale dai primi byte, lo registra in un database, sceglie il convertitore con un file di regole e lo converte in un processo separato, con un limite di tempo e di memoria. Se il convertitore fallisce, o restituisce troppo poco testo, prova quello di riserva. Alla fine scrive il Markdown in modo atomico e registra l'esito. L'architettura è disegnata nel capitolo 1.

I convertitori sono quattro. Per documenti e presentazioni usiamo Docling, Pandoc e MarkItDown, ognuno con un adattatore che ne corregge i difetti noti; i formati vecchi (.doc, .rtf, .ppt, .xlsb) passano prima da LibreOffice, che li salva nel formato moderno. Per i fogli di calcolo abbiamo scritto un convertitore nostro, perché nessuno dei tool ne ricostruisce la struttura. Il router sceglie il convertitore in base al formato e al contenuto: per esempio un .docx con note a piè di pagina va a Pandoc, l'unico che tiene i richiami al loro posto.

Le immagini dentro i documenti si salvano a parte, una volta sola anche se compaiono in molti file, e nel Markdown resta un link. Una seconda fase, separata dalla conversione, le fa leggere a un modello su GPU: se un'immagine è solo testo, il testo prende il posto del link.

| Richiesta | Come risponde la pipeline |
| --- | --- |
| Struttura fedele | convertitori scelti e corretti formato per formato, misurati su riferimenti scritti a parte |
| Oltre 100.000 documenti | processi in parallelo, worker sempre accesi, scansione incrementale; provata su 105.348 file |
| Errori e interruzioni | registro su disco, ripresa dopo Ctrl-C o kill -9, quarantena con il motivo, log JSON di ogni passo |
| Tool diversi | router con un file di regole e un convertitore di riserva per ogni formato |
| Prestazioni | confronto con Docling e MarkItDown usati da soli sullo stesso corpus |

Per provarla senza la riga di comando c'è anche una pagina web: si caricano dei file, si lancia la conversione e si guardano gli esiti e il Markdown file per file; è descritta nel capitolo 2.

## Come ci siamo divisi il lavoro

Il lavoro è diviso in due metà con la stessa forma: ognuno ha portato una famiglia di formati dall'inizio alla fine, insieme a un pezzo dell'infrastruttura. Le due metà si parlano solo attraverso un file di contratti, `contracts.py`, scritto insieme il primo giorno: il registro passa all'esecuzione un `Job` per ogni file, l'esecuzione restituisce un `Outcome`, e ogni convertitore rispetta la stessa interfaccia `Converter`.

| | Michele De Carolis | Antonio Bottalico |
| --- | --- | --- |
| Formati | documenti e presentazioni | fogli di calcolo |
| Convertitori | adattatori per Docling, Pandoc e MarkItDown; LibreOffice per i formati vecchi | convertitore dei fogli su calamine |
| Infrastruttura | router, pool di worker, controlli, scrittura atomica | scansione, registro, log, resoconto, riga di comando, pagina web |
| Immagini | estrazione dai documenti, fase di lettura con il modello e controllo con l'OCR | immagini nel registro, nel comando e nella pagina web; immagini dei fogli; riferimento e misura |
| Valutazione | riferimenti e metriche per documenti e presentazioni; scalabilità; prova su oltre 100.000 file | riferimenti e metriche per i fogli; prova d'integrazione su 1.000 file |

## I dati

Tutti i file vengono da corpora pubblici: GovDocs1 (documenti da siti governativi statunitensi), NapierOne (un corpus per la ricerca forense, compresi file cifrati e rovinati apposta), i fogli di calcolo di Enron, docx-corpus e alcuni .xlsb dei test di Apache POI. Sono dati di cui non ci fidiamo: li apre solo la pipeline, con le macro disattivate, e non stanno nel repository. Uno script li riscarica e controlla l'impronta di ogni file, così il corpus si può ricostruire identico.

## Come è fatta la relazione

Il capitolo 1, di Michele, tratta documenti e presentazioni: i tool, il router, i worker, la fedeltà e le prestazioni, compresa la prova su oltre 100.000 file. Il capitolo 2, di Antonio, tratta i fogli di calcolo e quello che sta intorno ai convertitori: scansione, registro, log, riga di comando, la pagina web, la prova d'integrazione e la misura della lettura delle immagini. Le conclusioni riprendono le cinque richieste una per una. Ogni numero ha accanto, nel repository, il comando per rifare la misura.
