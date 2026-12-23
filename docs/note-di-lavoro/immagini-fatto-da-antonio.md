# Immagini: cosa ho fatto della mia colonna

*Antonio, 23 dicembre 2026. Risposta a `piano-immagini.md`. Niente è ancora committato: prima guardalo tu.*

## Il contratto

L'ho usato com'era nella tua proposta: `contracts.py` non l'ho toccato. `ImageQueue` (in `pipeline/image_queue.py`) implementa `ImageSource` e prende il posto di `FolderSource` quando la fase la lancia `siia43.cli images`.

## La mia colonna

| Punto del piano | Dove |
| --- | --- |
| Tabella delle immagini nel registro: stati, ripresa, tentativi, quarantena, legame file → immagini | `pipeline/image_queue.py` (tabelle `images` e `file_images`, con la posizione nel documento); `pipeline/registry.py` crea le tabelle, lega le immagini quando un file è fatto, rifà i legami se il file cambia, copia i legami dei doppioni |
| Eventi nel log e conteggi nel resoconto | `pipeline/log.py` (evento `image` per immagine), `pipeline/report.py` (sezione "Immagini", colonna "Comando" nelle esecuzioni) |
| Riga di comando | `cli.py images USCITA`: `--model --gpu --batch --ocr-threshold --max-attempts --limit --gpu-python`; il Python con vLLM si indica anche con `SIIA43_GPU_PYTHON` |
| Pagina web | pulsante "Leggi le immagini" (modello e GPU) e, per ogni file, una scheda "Immagini" con tipo, accordo con l'OCR e trascrizione |
| Immagini dentro i fogli | `converters/sheets/pictures.py`: .xlsx (disegni), .ods (content.xml), .xls (record MSODRAWING); vanno nel Markdown alla riga dove sono ancorate e in `Result.images` |
| Insieme di riferimento | `riferimento-immagini/`: 420 immagini, 300 a caso e 120 con almeno 20 parole per RapidOCR; guida in `ANNOTARE.md`; campione con `eval/images/sample.py` |
| Metriche e misura | `eval/images/metrics.py`, `eval/images/bench.py`, risultati in `eval/images/RISULTATI.md` |
| Sezione della relazione | capitolo 2, sezioni "Le immagini", "Come abbiamo misurato la lettura delle immagini" e "Risultati sulle immagini" |

Test nuovi: `test_image_queue.py`, `test_sheet_pictures.py`, `test_image_eval.py` e due in `test_web.py`. Tutta la suite: 237 passati.

## Cosa ho toccato nei tuoi file, e perché

Tutto è nel diff; nei tuoi file c'erano già modifiche tue non committate (`salvage` in `vlm.py`, i token in `bench.py`, altro in `stage.py`) e le ho lasciate com'erano.

- `images/stage.py`
  - `run(..., source=...)` accetta la coda del registro; `--registro` e `--vivo-con` (nascosti) per quando la lancia il comando: il processo del modello muore se muore il comando, e la GPU si libera.
  - I processi della GPU non sono più daemon: vLLM deve poter creare figli.
  - Primo SIGINT o SIGTERM: finisce i gruppi in corso e chiude in ordine; il secondo interrompe subito. Un processo della GPU morto ora dà un errore invece di bloccare tutto.
  - `load_model` accetta `modulo:Classe` per i lettori finti dei test.
  - Da sola, rifiuta di girare su una cartella che ha già un registro.
- `images/apply.py`: un elenco di file opzionale, così si riscrivono solo i Markdown che usano le immagini lette.
- `images/prepare.py`
  - Il PNG di un EMF/WMF ora si copia e poi si rinomina: `/tmp` sta su un altro disco e `os.replace` falliva.
  - I vettoriali si esportano grandi (A4 a 384 dpi) e si ritaglia il bianco: prima le scritte delle tabelle EMF arrivavano al modello alte pochi pixel.
  - `LOAD_TRUNCATED_IMAGES`: i JPEG a cui mancano gli ultimi byte si leggono lo stesso.
- `images/ocrcheck.py`: un thread per processo OCR (cv2 e onnxruntime). Con 12 processi che aprivano centinaia di thread a testa il carico della macchina era arrivato a 1.200.

## Cosa è venuto fuori

**La velocità era nei gruppi.** Con gruppi da 64 ogni chiamata a `model.read` aspetta la risposta più lunga (fino a 2.048 token) e la GPU resta quasi vuota: 2,4 immagini al secondo nella fase. Con gruppi da 512 la coda di vLLM (128 richieste) resta piena:

| | Gruppi da 64 | Gruppi da 512 |
| --- | --- | --- |
| 4B, solo il modello, 420 immagini | 2,6/s | 14,7/s (stesse risposte su 418) |
| 4B, fase intera, 3.000 immagini | 2,4/s | 12,0/s |
| 8B, fase intera, 3.000 immagini | – | 9,9/s |

In `cli.py` il default di `--batch` ora è 512. Restano a 64 il default di `stage.run` e `--gruppo` quando la fase si lancia da sola: decidi tu se alzarli.

**La scelta del modello.** Sulla metà di misura (210 immagini, 22 di testo):

| | Precisione testo | Richiamo testo | F1 | CER trascritte | TEDS tabelle |
| --- | --- | --- | --- | --- | --- |
| 2B | 0,23 | 0,82 | 0,36 | 0,099 | 0,20 |
| 4B | 0,69 | 0,91 | 0,78 | 0,098 | 0,24 |
| 8B | 0,70 | 0,86 | 0,78 | 0,052 | 0,34 |
| RapidOCR da solo | – | – | – | 0,108 | 0 |

Il 2B è da scartare: chiama testo quasi ogni grafico. Il 4B e l'8B hanno lo stesso F1 sulla misura. L'8B però è più preciso sulle immagini prese a caso (0,67 contro 0,56) e senza i casi dubbi (0,90 contro 0,87). Sulla messa a punto è nettamente meglio (0,81 contro 0,65) e sbaglia la metà dei caratteri. Io proporrei l'8B come modello di partenza: costa un quinto di tempo in più. Non ho cambiato `DEFAULT_MODEL`: è una scelta da fare insieme.

**La domanda.** Ho provato una variante che chiede le tabelle in modo esplicito e dice che una pagina con bordi o un logo piccolo resta testo (`eval/images/domanda-b.txt`), decidendo solo sulla messa a punto. Le tabelle migliorano (TEDS da 0,36 a 0,49 con il 4B), ma il tipo dell'8B scende da 0,81 a 0,71 di F1. Quindi la tua domanda resta com'è; per provarne altre c'è `bench leggi --prompt FILE --nome NOME`.

**Il controllo con l'OCR.** Con l'8B, sulle 420 immagini, ferma 3 figure scambiate per testo ma scarta 3 testi veri: una formula (il LaTeX non ha parole che l'OCR ritrovi; togliere i comandi LaTeX non basta, restano lettere singole) e due scansioni sgranate. Sulla messa a punto l'F1 più alto è senza controllo (0,86 contro 0,81). Il testo inventato su 420 immagini è troppo raro per misurarlo, quindi ho lasciato 0,6: se vuoi cambiarlo, i numeri per ogni soglia sono in `RISULTATI.md`.

**Le tabelle** escono spesso appiattite in una riga per cella, anche con l'8B. È la parte da migliorare.

## Le prove fatte

- 3.000 file a caso dai corpora (`prova-immagini/`, fuori dal repository): conversione in 5 minuti con 10 worker; 9.061 immagini diverse in 991 file. Lettura col 4B a gruppi da 64: 72 minuti, interrotta due volte con Ctrl-C e ripresa senza rileggere niente; 953 trascritte, 196 rifiutate dall'OCR, 7 PNG illeggibili in quarantena dopo 3 tentativi, 707 Markdown riscritti.
- Fogli: 6.000 fogli veri, 2.000 per formato, nessun errore nella lettura delle immagini.

## Da fare per te

- Nel capitolo 1 (`report/capitolo-documenti-presentazioni-prestazioni.md`, righe 9 e 168) c'è ancora scritto che delle immagini resta solo un segnaposto.
- La lettura delle immagini del corpus grande non l'abbiamo fatta: con l'8B a 10 immagini al secondo sono 6-8 ore su una GPU, la metà su due.
- Il modello di partenza e i default dei gruppi in `stage.py`, come sopra.
