# Riferimento per le immagini

420 immagini prese dai documenti dei corpora, una per file, scelte da `siia43/eval/images/sample.py`. Servono a misurare la fase che legge le immagini: se riconosce quelle che sono testo, e quanto le trascrive bene.

Sono due gruppi. "caso" (300) sono immagini prese a caso: dicono quanto spesso il tipo è giusto sul corpus vero, ma solo una su dodici è testo. "parole" (120) sono immagini in cui RapidOCR trova almeno 20 parole: servono ad avere abbastanza immagini di testo per misurare le trascrizioni. Nessuno dei modelli da valutare ha scelto le immagini.

`elenco.tsv` dice quali sono (impronta, estensione, insieme, gruppo, file da cui vengono). Ogni gruppo è diviso a metà: `messa-a-punto` si può guardare per cambiare prompt e soglie, `misura` si usa solo per i numeri del rapporto. Le immagini (`immagini/`), le trascrizioni (`annotazioni.yaml`) e le risposte dei modelli (`risposte/`) restano sul server e fuori dal repository: vengono da documenti di altri e contengono nomi e indirizzi.

Le misure: `python -m siia43.eval.images.bench leggi MODELLO` nell'ambiente con vLLM, poi `python -m siia43.eval.images.bench misura`, che scrive `siia43/eval/images/RISULTATI.md`. Come si conta è spiegato in `siia43/eval/images/metrics.py`.
## Come si annota

Una voce per immagine in `annotazioni.yaml`, con le prime 12 cifre dell'impronta:

```yaml
0a1b2c3d4e5f:
  tipo: testo
  testo: |
    # Titolo
    Il testo, riga per riga.
4f5e6d7c8b9a:
  tipo: immagine
```

Si annota guardando l'immagine, senza vedere le risposte dei modelli.

**testo**: tutto quello che l'immagine dice sono parole, numeri o formule. Pagine scansionate, tabelle, formule, testo catturato dallo schermo, titoli e scritte decorative, diapositive di solo testo. Bordi, righe, sfondi e colori non contano.

**immagine**: tutto il resto. Foto, grafici, schemi, disegni, mappe, loghi (anche quelli fatti di sole lettere), firme, schermate di programmi con pulsanti e finestre, e le figure che contengono anche del testo.

**vuota**: non si vede niente (un'immagine tutta di un colore). Non entra nelle misure.

Nei casi in mezzo ci si chiede: se al posto dell'immagine ci fosse solo la sua trascrizione, si perderebbe qualcosa? Se sì, è un'immagine. Chi annota aggiunge `dubbio: true`: le misure si danno con e senza questi casi.

## Trascrizioni

- Il testo com'è scritto, errori compresi, nell'ordine di lettura e nella sua lingua. Niente correzioni, traduzioni, descrizioni.
- Una tabella diventa una tabella Markdown; la prima riga è l'intestazione, se c'è.
- Le formule in LaTeX tra `$`.
- Quello che non si legge nemmeno ingrandendo si scrive `[?]`, una volta per ogni parola.
- Le file di punti degli indici ("Capitolo 1 ........ 7") non si scrivono: le metriche le tolgono comunque.
- `parziale: true` se il testo è troppo lungo o troppo piccolo per trascriverlo tutto: allora l'immagine conta per il tipo ma non per gli errori di trascrizione.
- Le lettere e i moduli compilati con nomi, indirizzi o firme di persone non si trascrivono: sono `parziale: true` con il testo vuoto. Contano per il tipo, non per gli errori.
