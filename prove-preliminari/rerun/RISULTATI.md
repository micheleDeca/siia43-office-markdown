# Prove preliminari: risultati della riesecuzione (10 dicembre 2026)

**Macchina:** server a 64 CPU e 125 GB di RAM. Ogni conversione gira in un processo nuovo, fissato sulle CPU 0 e 1, con la macchina scarica e una sola esecuzione per coppia (file, tool).

**Versioni:** MarkItDown 0.1.10, Docling 2.156.0, Pandoc 3.9 (pypandoc_binary), python-calamine 0.10.0, LibreOffice 24.2.7.

**Esecuzione:** quella delle 15:34, che sostituisce quella delle 10:32. Nel frattempo è stato corretto l'elenco annidato di `make_samples.py`, che non era davvero annidato (vedi sotto). Tutti gli altri output sono rimasti identici.

Dati grezzi in `output/results.json`, output completi (non troncati) in `output/*.md`. Le conversioni fallite hanno un file `*.err.txt` con il messaggio d'errore.

## Formati supportati

| Formato | MarkItDown | Pandoc | Docling | calamine |
| --- | --- | --- | --- | --- |
| .docx | sì | sì | sì | n/a |
| .odt | no | sì | sì | n/a |
| .doc | no | no | sì (via LibreOffice) | n/a |
| .xlsx | sì | sì | sì | sì |
| .ods | no | no | sì, ma in 148 s | sì |
| .xls | sì | no | **sì** (prima "non provato") | sì |
| .pptx | sì | sì | sì | n/a |
| .odp | no | no | sì | n/a |
| .ppt | no | no | **sì** (file nuovo) | n/a |

## Fogli di calcolo grandi (foglio da 50.000 × 10 più due fogli piccoli)

`conv` è il tempo della sola conversione. `proc` è il tempo dell'intero processo, avvio e import compresi.

| File | Tool | conv (s) | proc (s) | Memoria di picco (MB) |
| --- | --- | --- | --- | --- |
| .xlsx | MarkItDown | 19,6 | 24,0 | 999 |
| .xlsx | Pandoc | 15,3 | 15,4 | 2.368 |
| .xlsx | Docling | 16,6 | 31,5 | 1.833 |
| .xlsx | **calamine** | **0,37** | **0,45** | **52** |
| .xls | MarkItDown | 17,9 | 24,4 | 1.000 |
| .xls | Docling | 19,0 | 31,4 | 1.842 |
| .xls | **calamine** | **0,19** | **0,23** | **78** |
| .ods | Docling | 147,6 | 158,0 | 2.408 |
| .ods | **calamine** | **0,35** | **0,39** | **73** |

- **calamine è da 41 a 422 volte più veloce** sulla sola conversione, e da 34 a 407 volte se si conta l'intero processo. La proposta diceva "da 34 a 580 volte". Le cifre cambiano perché qui la CPU è più veloce: Docling sul file .ods ci mette 148 s invece di 296. L'ordine di grandezza è confermato.
- **Memoria:** da 1,0 a 2,4 GB per i convertitori completi, meno di 80 MB per calamine. La proposta diceva da 1 a 2,9 GB: confermato.
- **Documenti e presentazioni piccoli:** la conversione vera e propria dura al massimo 1 s con tutti i tool. Il costo è l'avvio: circa 9-15 s di import per Docling e 4-6 s per MarkItDown, contro meno di 0,2 s per Pandoc. Con migliaia di file servono quindi **worker persistenti**.

## Struttura: osservazioni della proposta riverificate

A parte l'elenco annidato, gli output sono identici a quelli della prima esecuzione; cambia solo il ritorno a capo finale.

| Osservazione nella proposta | Esito |
| --- | --- |
| Tabella Word con intestazione unita: Pandoc scrive HTML con rowspan e colspan, Docling ripete "Q1 \| Q1", MarkItDown sposta "Gen \| Feb" | Confermata |
| Elenco annidato: solo Docling, e solo dal .docx | **Smentita.** Con un elenco annidato vero il rientro lo tengono tutti: Pandoc (.docx, .odt), Docling (.docx, .odt, .doc) e MarkItDown (.docx) |
| Fogli: MarkItDown e Pandoc fanno un'unica tabella per foglio, il titolo diventa "Unnamed: 1", due tabelle diventano una griglia con 6 righe vuote | Confermata. MarkItDown scrive anche "NaN" nelle celle vuote |
| Pandoc scrive gli interi come 10.0 | Confermata |
| Docling separa le tabelle ma perde i nomi dei fogli | Confermata. Da .xlsx e .xls separa anche il titolo; da .ods invece il titolo finisce dentro la tabella, ripetuto su ogni colonna |
| Presentazioni: MarkItDown tiene le note ma appiattisce i livelli, Docling il contrario, Pandoc perde le note | Confermata, anche per .ppt e .odp con Docling |

## Osservazioni nuove

- **L'elenco annidato delle prime prove non era annidato.** Usava lo stile "List Bullet 2", che in Word crea un secondo elenco separato e di primo livello, solo più rientrato. Ora il campione usa un elenco multilivello (`w:ilvl`). Il caso vecchio può comunque capitare nei documenti reali: lì solo Docling, dal .docx, ricostruiva il rientro.
- **calamine non dà le celle unite dei file .ods.** `merged_cell_ranges` è corretto su .xlsx e .xls, ma su .ods restituisce `None`. Per le intestazioni unite dei .ods il nostro serializzatore avrà bisogno di un'altra fonte.
- **Pandoc perde il titolo del documento Word.** Il paragrafo in stile Titolo ("Relazione trimestrale") sparisce dal .docx, mentre dal .odt resta. Probabilmente Pandoc lo mette nei metadati, che con `gfm` non vengono scritti. Si può recuperare con `--standalone` o con un filtro.
- **Docling legge anche .xls e .ppt.** L'output da .xls è identico a quello da .xlsx.
- **calamine con la serializzazione ingenua ha gli stessi difetti di Pandoc sui fogli:** un'unica griglia e un titolo usato come intestazione. È previsto: il rilevamento delle tabelle e la gestione delle intestazioni unite sono il lavoro del nostro serializzatore. Qui calamine serve solo a misurare la velocità.
