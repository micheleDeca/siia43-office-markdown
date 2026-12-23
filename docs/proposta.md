# Proposal SIIA-43: pipeline di conversione Office → Markdown

Dec 5, 2026 · @Michele De Carolis

## Obiettivo e requisiti

Proponiamo una pipeline in Python che manda ogni documento al convertitore più adatto al suo formato e lo converte in un processo isolato. Ogni passo finisce in un registro su disco, così il lavoro si può fermare e riprendere senza riconvertire nulla.

In ingresso c'è una cartella con documenti Office moderni (.docx, .xlsx, .pptx), Office legacy (.doc, .xls, .ppt) e OpenDocument (.odt, .ods, .odp). In uscita c'è un file Markdown per ogni documento.

| Requisito | Come lo verifichiamo |
| --- | --- |
| Struttura il più possibile fedele all'originale | Confronto con un insieme di riferimento: titoli, elenchi, tabelle, celle unite, fogli |
| Scala oltre 100.000 documenti | Documenti al secondo e memoria di picco per worker, su corpus reali |
| Resilienza a errori e a stop e riavvii, con log di ogni operazione | Prova di interruzione e ripresa: nessun file perso o convertito due volte |
| Tool diversi scelti in base alla natura del documento | Router configurabile, con un convertitore di riserva per ogni formato |
| Massime prestazioni | Confronto con l'uso di un solo tool (MarkItDown o Docling) su tutto il corpus |

## Analisi dei tool esistenti

Nessun tool copre da solo tutti i formati con struttura fedele e velocità sufficiente. Docling ricostruisce meglio la struttura, Pandoc è il più solido su .docx e .odt, calamine è l'unico abbastanza veloce sui fogli grandi, LibreOffice serve per i formati legacy.

| Tool | Formati utili per noi | Tabelle e celle unite | Note per 100.000+ documenti |
| --- | --- | --- | --- |
| [MarkItDown](https://github.com/microsoft/markitdown) 0.1.10 (Microsoft) | .docx (via mammoth), .xlsx e .xls (via pandas), .pptx | Perde le celle unite, scrive "NaN" nelle celle vuote | Leggero e semplice; un foglio viene caricato tutto in memoria |
| [Docling](https://docling-project.github.io/docling/usage/supported_formats) 2.156 (IBM) | .docx, .xlsx, .pptx, .odt/.ods/.odp; .doc/.xls/.ppt solo tramite LibreOffice | Separa più tabelle nello stesso foglio e ripete l'intestazione unita su ogni colonna | Import e avvio da 3 a 10 s: servono worker persistenti; lento sui fogli grandi |
| [Pandoc](https://github.com/jgm/pandoc/releases) 3.9 | .docx, .odt; .pptx e .xlsx solo da 3.8.3 (dicembre 2025) | Conserva le celle unite, ma come tabella HTML dentro il Markdown | Binario unico, molto veloce su testi; non legge .ods, .odp né i formati legacy |
| LibreOffice headless ([unoserver](https://www.github.com/unoconv/unoserver)) | Legge tutto, legacy compresi | Non produce Markdown: lo usiamo per normalizzare .doc in .docx e simili | Per lavorare in parallelo serve un profilo utente separato per ogni istanza ([bug 106134](https://www.libreoffice.org/get-help/bug/show_bug.cgi?id=106134)) |
| [python-calamine](https://docs.rs/crate/calamine/0.36.1) 0.10 / fastexcel (Rust) | .xlsx, .xls, .xlsb, .ods | Restituisce valori e intervalli uniti (questi ultimi non per .ods), non gli stili | Base per il nostro serializzatore dei fogli di calcolo |
| openpyxl, python-docx, python-pptx, odfpy | Un formato ciascuno | Accesso completo a stili, celle unite, commenti | Per i casi che i convertitori sbagliano; openpyxl è lento sui fogli grandi |
| [Kreuzberg](https://github.com/Goldziher/kreuzberg) (Rust, binding Python) | Oltre 90 formati, ODF compresi | Da verificare | Ancora da provare: candidato come alternativa veloce a Docling. Il progetto sembra proseguire con il nome Xberg |

Ci sono anche convertitori .docx in Rust molto recenti, come [undocx](https://github.com/KimSeogyu/undocx), che dichiarano velocità molto superiori a Pandoc. Li includeremo nel benchmark solo se reggono le prove di fedeltà.

## Prove preliminari

Su file di prova costruiti apposta, nessun tool è corretto su tutto. Sui fogli grandi, una lettura diretta con calamine è da 41 a 422 volte più veloce dei convertitori completi.

I file contengono le strutture difficili: intestazioni unite su due righe, elenchi annidati, due tabelle nello stesso foglio, un foglio da 50.000 righe per 10 colonne, note del relatore. Ogni formato è stato poi salvato anche in versione OpenDocument e legacy con LibreOffice. Macchina: server a 64 CPU e 125 GB di RAM, con ogni processo fissato su 2 CPU. Il grafico riporta invece la prima esecuzione, su una VM con 2 vCPU e 7 GB di RAM.

&#91;embedded content: misurato da noi · VM 2 vCPU, 7 GB RAM · una esecuzione per tool, dicembre 2026\]

La memoria di picco segue lo stesso schema: tra 1 e 2,4 GB per i convertitori completi, meno di 100 MB per calamine.

| Formato | MarkItDown 0.1.10 | Pandoc 3.9 | Docling 2.156 |
| --- | --- | --- | --- |
| .docx | sì | sì | sì |
| .odt | no | sì | sì, con il pacchetto odfdo |
| .doc | no | no | sì, tramite LibreOffice |
| .xlsx | sì | sì | sì |
| .ods | no | no | sì, ma in 148 s |
| .xls | sì | no | sì, tramite LibreOffice |
| .pptx | sì | sì | sì |
| .odp | no | no | sì, con il pacchetto odfdo |
| .ppt | no | no | sì, tramite LibreOffice |

Cosa abbiamo visto sulla struttura:

- **Tabella Word con intestazione unita su due righe.** Pandoc conserva righe e colonne unite, ma scrive una tabella HTML. Docling la appiattisce ripetendo il valore unito ("Q1 | Q1"). MarkItDown sposta "Gen | Feb" sotto le colonne sbagliate.
- **Elenco annidato.** Tutti e tre i tool mantengono il rientro, in ogni formato che leggono. Se però il rientro viene solo dallo stile ("List Bullet 2"), lo ricostruisce soltanto Docling, e solo dal .docx.
- **Fogli di calcolo.** MarkItDown e Pandoc trattano ogni foglio come un'unica tabella. Il titolo diventa intestazione ("Unnamed: 1") e due tabelle separate diventano una griglia con 6 righe vuote. Pandoc scrive anche gli interi come 10.0.
- **Docling sui fogli** separa bene le tabelle e il titolo, ma perde i nomi dei fogli.
- **Presentazioni.** MarkItDown tiene le note del relatore ma appiattisce i livelli degli elenchi. Docling fa il contrario, Pandoc 3.9 perde le note.

Le prove sono poche e su file sintetici: servono a scegliere cosa misurare, non a decidere.

## Architettura proposta

Un registro SQLite tiene lo stato di ogni documento, un router sceglie il convertitore e un pool di processi converte in parallelo. Ogni risultato viene scritto in modo atomico prima di essere segnato come fatto.

&#91;embedded content: architettura proposta · dal file in ingresso al Markdown scritto\]

I formati legacy passano due volte dal router: prima verso LibreOffice, poi come file moderno.

1. **Scansione.** Per ogni file si registrano percorso, dimensione, hash SHA-256 e tipo reale. Il tipo si legge dai primi byte, non dall'estensione: capita spesso un .doc che è in realtà RTF o HTML. I file identici si convertono una volta sola.
2. **Registro.** Una tabella SQLite in modalità WAL con stato (da fare, in corso, fatto, fallito, in quarantena), tool usato, tentativi, durata ed errore. Riprendere il lavoro significa rilanciare lo stesso comando: i file fatti vengono saltati, quelli rimasti "in corso" tornano da fare.
3. **Router.** Una tabella di regole per formato e caratteristiche (dimensione, numero di celle, presenza di tabelle) dà il convertitore principale e quello di riserva. Le regole stanno in un file di configurazione, non nel codice.
4. **Worker.** Processi, non thread: la conversione è CPU-bound e il GIL bloccherebbe i thread. I worker restano vivi per non ripagare l'avvio di Docling, ma vengono riciclati dopo N documenti. Ogni documento ha un timeout e un limite di memoria; oltre i limiti il processo viene ucciso e il file passa al convertitore di riserva.
5. **LibreOffice.** Un piccolo pool di istanze unoserver, ognuna con il proprio profilo, converte i formati legacy in quelli moderni. Il risultato rientra nel router come un file nuovo.
6. **Controlli e scrittura.** Un output vuoto o con molto meno testo del documento originale fa scattare il convertitore di riserva. Il Markdown si scrive in un file temporaneo e poi si rinomina, così un'interruzione non lascia mai file a metà.
7. **Log.** Una riga JSON per ogni operazione: file, hash, tool e versione, durata, memoria di picco, esito, classe d'errore. Alla fine un report riassume tempi, errori e quarantena.

## Serializzazione di tabelle e fogli di calcolo

Per i fogli di calcolo scriviamo un serializzatore nostro sopra calamine: è la parte in cui i tool esistenti sbagliano di più ed è anche la più lenta. Per le tabelle dentro i documenti partiamo dall'output dei convertitori e ne normalizziamo il formato.

- **Un titolo per foglio.** Ogni foglio diventa una sezione `## <nome del foglio>`.
- **Più tabelle per foglio.** Le regioni di celle piene separate da righe o colonne vuote diventano tabelle distinte, ognuna con il proprio intervallo (A2:E7).
- **Titoli e intestazioni unite.** Una riga con una sola cella unita sopra una tabella è un titolo, non un'intestazione. Le intestazioni su più righe si fondono in nomi composti ("Q1 · Gen").
- **Valori.** Si usano i valori calcolati salvati nel file, con interi, decimali e date nel loro formato. Le formule senza valore salvato vengono segnalate nel log.
- **Tabelle lunghe.** Per l'uso in pipeline RAG le tabelle si dividono ogni N righe, ripetendo l'intestazione in ogni blocco, così nessun blocco perde il contesto delle colonne.
- **Celle unite nei documenti.** Le tabelle Markdown non sanno esprimerle. Offriamo due uscite: intestazioni appiattite (predefinita) e tabella HTML.

La scelta tra Markdown e HTML va misurata, non decisa a priori: [Sui et al. (WSDM 2024)](https://www.microsoft.com/en-us/research/publication/table-meets-llm-can-large-language-models-understand-structured-table-data-a-benchmark-and-empirical-study/) trovano che con GPT-3.5 e GPT-4 l'HTML aiuta la comprensione delle tabelle. L'HTML però occupa più token del Markdown.

Esempio dell'uscita che vogliamo per il foglio di prova:

```markdown
## Vendite

**Vendite 2026 per regione** (A1:E6)

| Regione | Q1 · Gen | Q1 · Feb | Q2 · Apr | Totale |
| --- | --- | --- | --- | --- |
| Puglia | 10 | 12 | 15 | 37 |
| Lazio | 7 | 9 | 11 | 27 |
| Veneto | 5 | 6 | 8 | 19 |
```

## Piano di valutazione

Misuriamo fedeltà su un piccolo insieme annotato a mano e velocità e robustezza su corpus pubblici da centinaia di migliaia di file.

| Dataset | Contenuto | Ci serve per |
| --- | --- | --- |
| [GovDocs1](https://digitalcorpora.org/corpora/files/) | Circa 1 milione di file da siti .gov, in 1.000 cartelle da 1.000 | Scala oltre 100.000 documenti, formati legacy, file rovinati |
| [FUSE](https://zenodo.org/record/581678) | 249.376 fogli di calcolo estratti da Common Crawl | Velocità e varietà dei fogli di calcolo |
| Fogli Enron | Circa 15.000 fogli aziendali dalle email Enron | Fogli con struttura complessa |
| Insieme di riferimento nostro | 100-200 documenti con Markdown di riferimento controllato a mano, anche in versione OpenDocument | Fedeltà della struttura |

| Aspetto | Metrica |
| --- | --- |
| Testo | Distanza di edit normalizzata rispetto al riferimento |
| Struttura | Titoli e livelli, voci di elenco e profondità, numero di tabelle e celle ritrovate |
| Tabelle | TEDS (similarità tra alberi delle tabelle) |
| Fogli di calcolo | Quota di celle non vuote ritrovate nella riga e colonna giuste, con openpyxl come riferimento indipendente |
| Velocità | Documenti e MB al secondo con 1, 2, 4, 8 e più worker; memoria di picco per worker |
| Robustezza | Fallimenti per formato e causa; interruzioni forzate a caso, poi ripresa: nessun file perso o doppio, output identici a un'esecuzione senza interruzioni |

Se resta tempo, aggiungiamo una prova a valle: domande su celle e righe poste a un LLM, con le tabelle serializzate in Markdown e in HTML.

## Fasi di lavoro

Prima misuriamo, poi costruiamo: la tabella di routing esce dal benchmark della fase 2, non da preferenze.

1. **Insieme di riferimento e banco di prova.** Raccolta e annotazione dei documenti di riferimento; script che eseguono ogni tool in un processo isolato e calcolano tempi, memoria e metriche.
2. **Benchmark dei tool.** Fedeltà sull'insieme di riferimento, velocità e fallimenti su un campione di 10.000 file da GovDocs1 e FUSE. Ne esce la prima tabella di routing.
3. **Serializzatore dei fogli di calcolo** su calamine, con rilevamento delle tabelle, intestazioni unite e divisione in blocchi.
4. **Pipeline completa.** Registro, router, worker, pool LibreOffice, controlli, log e ripresa.
5. **Prova su larga scala.** Oltre 100.000 documenti, curva di scalabilità al crescere dei worker, prove di interruzione e ripresa.
6. **Report finale.** Confronto con MarkItDown e Docling usati da soli su tutto il corpus.

## Domande aperte per il professore

Le risposte cambiano soprattutto il router e il serializzatore dei fogli.

- Esiste un corpus del caso d'uso reale, anche piccolo, o lavoriamo solo su corpus pubblici?
- Su che macchina deve girare la pipeline (core, RAM, GPU)?
- Le immagini nei documenti vanno estratte come file collegati, descritte con OCR o un modello, o ignorate?
- Per i fogli con centinaia di migliaia di righe: tutto in Markdown, un riepilogo con le prime righe, o Markdown più un CSV affiancato?
- Per le celle unite preferisce Markdown appiattito, HTML o entrambe le uscite?
- Vanno conservati commenti, revisioni, note a piè di pagina, intestazioni e piè di pagina, formule?
- Il Markdown servirà per una pipeline RAG? Se sì, la divisione in blocchi diventa parte del progetto.
- Possiamo usare componenti non Python richiamati da Python, come calamine (Rust) e Pandoc (Haskell)?
