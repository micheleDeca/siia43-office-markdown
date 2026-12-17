# Come si scrivono i riferimenti dei documenti e delle presentazioni

Ogni `realeNNN.md` è il Markdown che una conversione perfetta dovrebbe dare per `realeNNN.docx`, `.doc`, `.pptx` o `.ppt`, nel formato di uscita del progetto. Le stesse regole valgono per le versioni in `versioni/`: il riferimento è uno solo.

Il riferimento si scrive **guardando le pagine** del documento, non a partire dall'uscita di un convertitore. Chi lo scrive non guarda le uscite dei convertitori, il codice in `siia43/` né i `RISULTATI.md`: il riferimento deve dire com'è il documento, non come lo converte la pipeline.

I file originali sono dati non fidati. Si guardano solo le immagini e i testi in `pagine/`, che vengono dal PDF fatto da LibreOffice in sola lettura e con le macro disattivate.

## Il materiale per ogni documento

In `pagine/realeNNN/`:

- `pagina-NN.png` (documenti) o `diapositiva-NN.png` (presentazioni, nascoste comprese): l'immagine di ogni pagina, a 100 dpi. L'impaginazione di LibreOffice può differire un poco da quella di Word, il contenuto no.
- `pagina-NN.txt` o `diapositiva-NN.txt`: il testo della stessa pagina, estratto dal PDF. Serve a copiare le parole esatte (accenti, cifre, punteggiatura). L'ordine delle righe può essere sbagliato con le colonne e le caselle di testo: l'ordine lo decide l'immagine.
- `note-NN.txt`: le note del relatore della diapositiva NN, solo se ci sono.

## Regole generali

1. **Cosa entra:** tutto il testo che un lettore vede nel corpo del documento, nell'ordine di lettura. Con più colonne si legge prima tutta la prima colonna, poi la seconda. Le caselle di testo e i riquadri vanno nel punto in cui cadono nell'ordine di lettura, come paragrafi normali.
2. **Cosa resta fuori:**
   - intestazioni e piè di pagina ripetuti, e i numeri di pagina;
   - le filigrane;
   - i commenti e le revisioni: si scrive il testo come appare, senza le parti cancellate;
   - il testo dentro le immagini (fotografie, scansioni, schermate, grafici): i convertitori non lo leggono e non deve contare.
3. **Immagini, grafici, loghi:** `<!-- image -->` dove si trovano. È facoltativo: le metriche ignorano i commenti.
4. **Il testo si copia esatto:** non si correggono refusi, non si traduce, non si riformula. Ogni paragrafo sta su una riga sola: le righe spezzate dall'impaginazione si uniscono, e una parola divisa a fine riga con il trattino si ricompone. Maiuscole e minuscole non contano nelle metriche: il maiuscoletto si può scrivere come appare (TUTTO MAIUSCOLO) o come è nel file (decisione di Michele del 17 dicembre).
5. **La formattazione non conta:** grassetto, corsivo, sottolineato, colori e caratteri si possono omettere. Dei link conta il testo; `[testo](indirizzo)` va bene, ma non è necessario.
6. **L'indice automatico** si scrive come testo, una voce per riga e senza numeri di pagina.

## Titoli

7. Un titolo è una riga che apre una parte del documento: staccata dal testo, breve, con un carattere più grande, in grassetto o comunque diverso, e il testo che segue dipende da lei. Una frase in grassetto all'inizio di un paragrafo non è un titolo.
8. **I livelli seguono la gerarchia del documento:** `#` per il titolo del documento (se c'è), `##` per le parti principali, `###` per le sottoparti, e così via. Conta solo la gerarchia relativa, e non si saltano livelli.
9. **I numeri di sezione** ("1.2", "IV.", "a)") si possono lasciare all'inizio del titolo o togliere: le metriche li ignorano.

## Elenchi

10. Un elenco è una serie di voci segnate da punti, trattini, numeri o lettere. Si scrive `-` per i puntati e `1.` per i numerati, anche quando il documento usa lettere o numeri romani. Ogni livello di rientro in più sono 4 spazi. Il marcatore originale ("a)", "iii.") si può lasciare all'inizio del testo della voce: le metriche lo ignorano.
11. Una voce sta su una riga sola, anche se nel documento occupa più righe.
12. Righe brevi una sotto l'altra senza marcatore (un indirizzo, una firma) non sono un elenco: sono paragrafi.

## Tabelle

13. **Una griglia di dati è una tabella Markdown** (`| a | b |`): righe e colonne che si leggono per riga, con almeno 2 righe e 2 colonne, con o senza bordi, anche quando nel file è fatta solo con le tabulazioni o con gli spazi. Restano testo normale, letto colonna per colonna, i blocchi affiancati che non sono dati: firme, indirizzi, intestazioni di lettera. Resta testo normale anche una tabella di una sola cella, o un riquadro, e una cornice a una sola colonna con più righe, anche se nel file è una tabella (decisioni di Michele del 17 dicembre). Quando dall'immagine non si capisce, si sceglie e si segnala la scelta come dubbia.
14. **La prima riga della tabella Markdown è l'intestazione** (i nomi di colonna). Se l'intestazione occupa più righe, con etichette di gruppo sopra più colonne, i nomi si compongono con " · ": `Q1 · Gen`, `Q1 · Feb`. Se la tabella non ha nomi di colonna, la sua prima riga fa da intestazione.
15. **Una riga in cima che occupa tutta la larghezza** è il titolo della tabella. Non è una riga della tabella: va prima, come paragrafo in grassetto (`**Titolo**`).
16. **Le celle unite nel corpo ripetono il loro testo** in ogni riga e colonna che coprono.
17. **Più paragrafi nella stessa cella** si uniscono con `<br>`. Un elenco in una cella si scrive `- a<br>- b`. Una `|` nel testo diventa `\|`. Le celle vuote restano vuote.

## Note a piè di pagina e di chiusura

18. Il richiamo diventa `[^1]`, subito dopo la parola dove sta il numerino. Il testo della nota va in fondo al documento, come `[^1]: testo della nota`. Le note si numerano 1, 2, 3 nell'ordine in cui compaiono, anche se nel documento usano simboli o numeri romani. Le definizioni si possono scrivere anche in fondo alla pagina in cui compaiono: le metriche le confrontano sempre come se fossero in fondo al documento.
18b. Anche i rimandi scritti a mano sono note: numeri in apice nel testo con l'elenco delle fonti in fondo (per esempio «SMRR.¹˒²» e poi «1 MS Prevalence…»). Si scrivono `SMRR.[^1][^2]` e `[^1]: MS Prevalence…`, anche se nel file non sono note vere. Decisione di Michele del 16 dicembre, su reale007.

## Presentazioni

19. Ogni diapositiva comincia con `<!-- slide N -->`, dove N è il numero della diapositiva (c'è un'immagine per ognuna, nascoste comprese).
20. Il titolo della diapositiva diventa `# Titolo`. Una diapositiva senza titolo non ha titolo.
21. Il resto della diapositiva va nell'ordine di lettura, dall'alto in basso e da sinistra a destra:
    - i punti elenco come elenchi, con i loro livelli;
    - le altre caselle di testo come paragrafi;
    - le tabelle come tabelle.
22. Le note del relatore (`note-NN.txt`) vanno in fondo alla diapositiva, come citazione: `> **Note:** primo paragrafo`, e ogni altra riga comincia con `> `.
23. Restano fuori numero della diapositiva, data e piè di pagina, e il testo ripetuto su tutte le diapositive perché fa parte del modello (per esempio il nome dell'ente accanto al logo).

## Esempio

Un documento:

```
# Relazione annuale 2008

## 1. Introduzione

Il programma ha raggiunto 1.200 famiglie[^1].

- Obiettivi raggiunti
    - formazione
    - assistenza
- Obiettivi mancati

**Tabella 2. Spese per trimestre**

| Voce | 2008 · Q1 | 2008 · Q2 |
| --- | --- | --- |
| Personale | 10.000 | 12.000 |
| Personale | 3.000 | 2.500 |

[^1]: Dati al 31 dicembre.
```

Una diapositiva:

```
<!-- slide 3 -->

# Risultati

- Copertura al 95%
    - zone rurali: 80%

> **Note:** Ricordare il confronto con il 2007.
```

## Come si controlla

I riferimenti li scrive un agente (Claude) che segue questa guida guardando le pagine, senza aver visto convertitori né risultati. Michele ne controlla un campione: 15 dei 30 della metà "misura", cinque per fascia di dimensione. Corregge ogni errore guardando il documento e registra in `revisione.tsv` cosa ha cambiato. Si misura quanto le correzioni cambiano il riferimento, con le stesse metriche usate per i convertitori: se cambiano poco, i riferimenti sono affidabili. Nel report si scrive che i riferimenti sono di un agente, controllati a campione da una persona, non annotati a mano.

`campione.tsv` dice da dove viene ogni file, quante pagine ha, a quale fascia e a quale metà appartiene.
