# Come sono fatti i riferimenti

Ogni `realeNNN.md` è il Markdown atteso per il file `realeNNN.*` accanto. Non viene dal nostro convertitore: le decisioni di struttura sono scritte in `annotazioni.yaml` (per ogni foglio: dove sta ogni tabella, quante righe d'intestazione ha, cosa è titolo e cosa è nota) e `annotate.py render` ne ricava il Markdown prendendo i valori dalle celle originali. Le bozze del convertitore non sono state usate.

```
python -m siia43.eval.sheets.annotate show realeNNN.xlsx      # struttura grezza del foglio, senza le regole del convertitore
python -m siia43.eval.sheets.annotate render .                # riscrive tutti i realeNNN.md da annotazioni.yaml
python -m siia43.eval.sheets.annotate render . --only reale012.xlsx
```

I file sono dati non fidati: si aprono solo con la pipeline o con LibreOffice a macro disattivate.

Criteri seguiti, per ogni foglio:

1. Un titolo `## nome del foglio` per ogni foglio, nell'ordine, nascosti compresi; i fogli senza celle restano col solo titolo.
2. Ogni tabella è una tabella Markdown separata. Due tabelle diverse non vanno unite; una tabella interrotta da una riga vuota o da righe di sezione resta una.
3. L'intestazione è la riga dei nomi di colonna. Se occupa più righe i nomi si compongono con " · ": `Q1 · Gen`. Un'etichetta di gruppo copre le colonne che le stanno sotto, anche quando nel foglio non è una cella unita (opzione `spread`). Una colonna senza nome prende la sua lettera (`A`, `B`...), e così tutte le colonne di una tabella senza intestazione.
4. Titoli e note sopra o sotto una tabella non sono righe della tabella: vanno come testo (il titolo in grassetto). Le righe di soli trattini o uguali (separatori dei report a caratteri) si tolgono.
5. Una cella unita in verticale nel corpo ripete il suo valore in ogni riga che copre.
6. I valori restano come sono salvati nel file: numeri senza separatore delle migliaia, punto decimale, date `AAAA-MM-GG`, VERO/FALSO come `TRUE`/`FALSE`. I formati di visualizzazione (valute, percentuali) non si rifanno.
7. Le tabelle lunghe sono tagliate alle prime 200 righe del corpo: le metriche guardano le righe presenti nel riferimento.
8. Nei fogli-modulo e nei cruscotti (etichette e valori sparsi) si annotano come tabelle i blocchi che hanno una riga di nomi di colonna; il resto è testo.

Due file molto ripetitivi sono annotati con una regola fissa sui marcatori del foglio, poi controllata a campione: `reale056.ods` (100 fogli di tabelle incrociate: la tabella va dalla riga `COL1` alla riga prima di `JF`) e `reale058.ods` (35 fogli di modulo contabile: una tabella per ogni blocco `Table ID`, intestazione fino alla riga `Subcode`).

`campione.tsv` dice da quale file di quale corpus viene ogni `realeNNN`.
