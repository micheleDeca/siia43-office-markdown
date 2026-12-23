# Lettura delle immagini: risultati

Scritto da `python -m siia43.eval.images.bench misura`; come si misura è in `metrics.py`, come si annota in `riferimento-immagini/ANNOTARE.md`.

Riferimento: 420 immagini, 44 di testo (38 trascritte per intero), 4 vuote, 31 casi dubbi. Gruppo "caso": 300 immagini prese a caso; gruppo "parole": 120 in cui RapidOCR trova almeno 20 parole. Metà di ogni gruppo è messa a punto, metà misura: i numeri qui sotto sono sull'insieme di misura (210 immagini, 22 di testo), salvo dove è detto.

Le prove: i modelli Qwen3-VL-*-Instruct con vLLM, temperatura 0, con la domanda di `siia43/images/vlm.py`; "domanda B" è la variante in `domanda-b.txt`. Le immagini vanno al modello a gruppi di 512 ("gruppi da 64": come nella prima versione della fase). Lo stesso modello con gruppi diversi dà risposte diverse su qualche immagine, perché i calcoli in parallelo cambiano di poco: differenze di una o due immagini sono rumore.

## Tipo, con la soglia della fase (0,60)

Testo come classe positiva. "caso" dice com'è sul corpus vero; con "parole" le immagini di testo sono di più e il richiamo è meno incerto.

| Modello | Accuratezza (caso) | Precisione (caso) | Richiamo (caso) | Precisione (tutte) | Richiamo (tutte) | F1 (tutte) | F1 senza dubbi | Errori |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Qwen3-VL-2B (gruppi da 64) | 0,658 | 0,17 (10/58) | 0,83 (10/12) | 0,23 (18/80) | 0,82 (18/22) | 0,35 | 0,30 | 0 |
| Qwen3-VL-4B | 0,932 | 0,56 (10/18) | 0,83 (10/12) | 0,69 (20/29) | 0,91 (20/22) | 0,78 | 0,87 | 0 |
| Qwen3-VL-4B (gruppi da 64) | 0,932 | 0,56 (10/18) | 0,83 (10/12) | 0,69 (20/29) | 0,91 (20/22) | 0,78 | 0,87 | 0 |
| Qwen3-VL-4B, domanda B | 0,890 | 0,41 (9/22) | 0,75 (9/12) | 0,50 (18/36) | 0,82 (18/22) | 0,62 | 0,72 | 0 |
| Qwen3-VL-8B | 0,952 | 0,67 (10/15) | 0,83 (10/12) | 0,70 (19/27) | 0,86 (19/22) | 0,78 | 0,90 | 0 |
| Qwen3-VL-8B (gruppi da 64) | 0,952 | 0,67 (10/15) | 0,83 (10/12) | 0,71 (20/28) | 0,91 (20/22) | 0,80 | 0,90 | 0 |
| Qwen3-VL-8B, domanda B | 0,932 | 0,56 (10/18) | 0,83 (10/12) | 0,67 (20/30) | 0,91 (20/22) | 0,77 | 0,87 | 0 |

## Soglia dell'accordo con l'OCR

F1 del testo sulla messa a punto al variare della soglia ("nessuno": il tipo del modello senza controllo). La soglia scelta è quella con l'F1 più alto; sotto, quanto vale sulla misura.

| Modello | nessuno | 0,0 | 0,3 | 0,5 | 0,6 | 0,7 | 0,8 | 0,9 | Scelta | F1 misura |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Qwen3-VL-2B (gruppi da 64) | 0,39 | 0,42 | 0,45 | 0,43 | 0,43 | 0,43 | 0,43 | 0,45 | 0,9 | 0,36 |
| Qwen3-VL-4B | 0,69 | 0,69 | 0,68 | 0,67 | 0,68 | 0,68 | 0,70 | 0,65 | 0,8 | 0,76 |
| Qwen3-VL-4B (gruppi da 64) | 0,68 | 0,68 | 0,70 | 0,65 | 0,67 | 0,67 | 0,63 | 0,62 | 0,3 | 0,78 |
| Qwen3-VL-4B, domanda B | 0,68 | 0,68 | 0,67 | 0,65 | 0,67 | 0,67 | 0,67 | 0,62 | 0,0 | 0,59 |
| Qwen3-VL-8B | 0,86 | 0,86 | 0,88 | 0,83 | 0,83 | 0,83 | 0,81 | 0,80 | 0,3 | 0,80 |
| Qwen3-VL-8B (gruppi da 64) | 0,86 | 0,86 | 0,88 | 0,83 | 0,83 | 0,83 | 0,81 | 0,80 | 0,3 | 0,80 |
| Qwen3-VL-8B, domanda B | 0,76 | 0,76 | 0,78 | 0,73 | 0,73 | 0,75 | 0,76 | 0,72 | 0,3 | 0,77 |

## Trascrizioni

Sulle immagini di testo dell'insieme di misura trascritte per intero nel riferimento. CER e WER al massimo 1 per immagine; "tutte" conta 1 quelle che la fase non ha trascritto. RapidOCR: il suo testo così com'è, per tutte le immagini, come termine di confronto (non sa fare tabelle né ordine di lettura). Il TEDS su tutte le tabelle conta 0 quelle delle immagini non trascritte; tra parentesi quante sono.

| Lettore | Trascritte | CER (trascritte) | CER mediano (trascritte) | CER (tutte) | WER (tutte) | TEDS (tabelle trascritte) | TEDS (tutte le tabelle) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Qwen3-VL-2B (gruppi da 64) | 16/20 | 0,099 | 0,005 | 0,279 | 0,287 | 0,30 (6) | 0,20 (9) |
| Qwen3-VL-4B | 19/20 | 0,098 | 0,017 | 0,143 | 0,145 | 0,24 (9) | 0,24 (9) |
| Qwen3-VL-4B (gruppi da 64) | 19/20 | 0,096 | 0,006 | 0,141 | 0,142 | 0,24 (9) | 0,24 (9) |
| Qwen3-VL-4B, domanda B | 17/20 | 0,064 | 0,004 | 0,204 | 0,196 | 0,39 (7) | 0,30 (9) |
| Qwen3-VL-8B | 18/20 | 0,052 | 0,000 | 0,147 | 0,168 | 0,38 (8) | 0,34 (9) |
| Qwen3-VL-8B (gruppi da 64) | 19/20 | 0,058 | 0,000 | 0,105 | 0,127 | 0,34 (9) | 0,34 (9) |
| Qwen3-VL-8B, domanda B | 19/20 | 0,061 | 0,000 | 0,108 | 0,132 | 0,48 (9) | 0,48 (9) |
| RapidOCR | 20/20 | 0,108 | 0,012 | 0,108 | 0,147 | 0,00 (9) | 0,00 (9) |

## Velocità e tutte le 420

Immagini al secondo nella sola lettura del modello, su una GPU, con le immagini date al modello a gruppi (la macchina è condivisa: i tempi sono indicativi). Tipo su tutte le immagini, messa a punto compresa, con la soglia della fase.

| Modello | Gruppo | Immagini al secondo | Caricamento (s) | Precisione (tutte le 420) | Richiamo (tutte le 420) | F1 |
| --- | --- | --- | --- | --- | --- | --- |
| Qwen3-VL-2B (gruppi da 64) | 64 | 4,2 | 138 | 0,25 (37/146) | 0,84 (37/44) | 0,39 |
| Qwen3-VL-4B | 512 | 14,7 | 102 | 0,69 (35/51) | 0,80 (35/44) | 0,74 |
| Qwen3-VL-4B (gruppi da 64) | 64 | 2,6 | 99 | 0,69 (34/49) | 0,77 (34/44) | 0,73 |
| Qwen3-VL-4B, domanda B | 512 | 14,7 | 99 | 0,54 (35/65) | 0,80 (35/44) | 0,64 |
| Qwen3-VL-8B | 512 | 11,7 | 257 | 0,74 (39/53) | 0,89 (39/44) | 0,80 |
| Qwen3-VL-8B (gruppi da 64) | 64 | 3,1 | 168 | 0,74 (40/54) | 0,91 (40/44) | 0,82 |
| Qwen3-VL-8B, domanda B | 512 | 11,1 | 108 | 0,65 (39/60) | 0,89 (39/44) | 0,75 |
