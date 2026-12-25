# Immagini: cosa decidere insieme

*Antonio, 23 dicembre 2026. I dettagli sono in `immagini-fatto-da-antonio.md` e in `siia43/eval/images/RISULTATI.md`.*

**Aggiornamento del 25 dicembre: deciso tutto.** 8B come modello predefinito, gruppi da 512 anche per la fase lanciata da sola, soglia a 0,6 con le formule esenti dal controllo, domanda di Michele, corpus grande letto (287.096 immagini in 6 ore e un quarto). Michele ha committato tutto.

## 1. Il modello di partenza

Oggi `DEFAULT_MODEL` in `images/stage.py` è il 4B. Numeri sulla metà di misura (210 immagini, 22 di testo):

| | Precisione testo | Richiamo testo | F1 | Errori sui caratteri | Immagini/s nella fase |
| --- | --- | --- | --- | --- | --- |
| 4B | 0,69 | 0,91 | 0,78 | 9,8% | 12,0 |
| 8B | 0,70 | 0,86 | 0,78 | 5,2% | 9,9 |

Sulla misura il 4B e l'8B pareggiano, ma l'8B:
- è più preciso sulle immagini prese a caso (0,67 contro 0,56);
- è meglio senza i casi dubbi (F1 0,90 contro 0,87);
- sulla messa a punto stacca il 4B (F1 0,81 contro 0,65);
- sbaglia la metà dei caratteri.

**Proposta:** passare all'8B, che costa un quinto di tempo in più. Il 2B è da scartare (precisione 0,23).

## 2. La dimensione dei gruppi

Con gruppi da 64 la GPU aspetta la risposta più lunga di ogni gruppo: la fase va a 2,4 immagini al secondo. Con gruppi da 512 va a 12 (4B) e a 10 (8B). In `cli.py` ho già messo 512 come default di `--batch`.

**Da decidere:** se alzare anche il default di `stage.run` e di `--gruppo`, quando la fase si lancia da sola (oggi 64). Con gruppi più grandi un Ctrl-C ci mette di più a chiudere, perché finisce i gruppi in corso: circa un minuto e mezzo invece di qualche secondo.

## 3. La soglia del controllo con l'OCR

Con l'8B, sulle 420 immagini, il controllo a 0,6 ferma 3 figure scambiate per testo. Ma scarta anche 3 testi veri: una formula in LaTeX, che l'OCR non può ritrovare, e due scansioni sgranate. Sulla messa a punto l'F1 più alto si ha senza controllo (0,86 contro 0,81).

**Proposta:** lasciarlo a 0,6. Serve contro il testo inventato, che su 420 immagini è troppo raro per misurarlo. Le formule però non passeranno mai: o accettiamo così, o trattiamo a parte le trascrizioni che sono quasi solo LaTeX.

## 4. La domanda al modello

Ho provato una variante (`siia43/eval/images/domanda-b.txt`), decidendo solo sulla metà di messa a punto. La variante:
- chiede le tabelle in Markdown in modo esplicito;
- dice che una pagina con bordi o un logo piccolo resta testo.

Le tabelle migliorano (TEDS da 0,36 a 0,49 con il 4B), ma il tipo dell'8B peggiora (F1 da 0,81 a 0,71).

**Proposta:** tenere la tua domanda. Il problema delle tabelle resta: escono spesso appiattite in una riga per cella. Altre varianti si provano con `bench leggi --prompt FILE --nome NOME`.

## 5. Il capitolo 1 e la relazione

- Nel tuo capitolo (`report/capitolo-documenti-presentazioni-prestazioni.md`, righe 9 e 168) c'è ancora scritto che delle immagini resta solo un segnaposto.
- Introduzione e conclusioni le ho aggiornate. Nella tabella della divisione del lavoro ti ho messo "estrazione dai documenti, fase di lettura con il modello e controllo con l'OCR": controlla che ti torni.

## 6. Il corpus grande

Le immagini del corpus da 105.348 file non le abbiamo ancora lette. Con l'8B a 10 immagini al secondo, le 200-300 mila stimate richiedono dalle 6 alle 8 ore su una GPU, la metà su due.

**Da decidere:**
- se farlo prima della consegna;
- su quale GPU: la 1 di solito è occupata da altri.

## 7. Il commit

I miei file e le modifiche ai tuoi (`stage.py`, `apply.py`, `prepare.py`, `ocrcheck.py`) sono tutti da committare. Nei tuoi file ci sono anche modifiche tue non committate di prima, che ho lasciato com'erano.

**Da decidere:** se committi tu tutto insieme, o se committo io i miei file e tu i tuoi.
