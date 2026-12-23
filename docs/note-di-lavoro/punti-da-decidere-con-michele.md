# Prima integrazione: punti da decidere insieme

Ciao Michele, la mia metà è pronta per l'integrazione: convertitore dei fogli, scansione, registro, log, resoconto, riga di comando e valutazione dei fogli. Non ho toccato nessuno dei tuoi file: ho solo aggiunto file nelle mie cartelle e in `tests/`, e tutta la suite passa, i tuoi test compresi. Il quadro completo, con come le due metà si parlano, è in `siia43/INTEGRAZIONE.md`.

Prima di provare insieme sul campione ci sono sei punti da decidere. Per ognuno scrivo la situazione e cosa proporrei; dimmi se sei d'accordo o se preferisci un'altra strada.

## 1. `rtf` e `html` nei tipi riconosciuti

**Situazione:** in `contracts.py` il tipo `Kind` non ha `rtf` né `html`, ma `config/routing.yaml` ha delle regole per tutti e due. Oggi questi file arrivano come `unknown` e funzionano solo perché `sniff_unknown` li riconosce nel worker.

**Proposta:** aggiungerli a `Kind`, così la scansione li riconosce subito dai primi byte, il resoconto li conta a parte e le regole di `routing.yaml` valgono senza passare da `unknown`. Il file è tuo, quindi decidi tu; se mi dici di sì, adatto io `pipeline/scan.py`.

## 2. I file `.xlsb`

**Situazione:** nessun convertitore legge l'Excel binario. Oggi un `.xlsb` finisce in quarantena come `UnsupportedFormat`.

**Proposta:** una regola in `routing.yaml` che lo converte prima in `.xlsx` con LibreOffice, nello stesso processo `soffice` usato per gli altri formati vecchi, e poi lo passa al convertitore dei fogli. Sono pochi file, quindi se preferisci si può anche lasciarli in quarantena per ora e scriverlo tra i limiti.

## 3. `eval/documents/RISULTATI.md`

**Situazione:** `routing.yaml` rimanda a `eval/documents/RISULTATI.md` per giustificare le scelte su documenti e presentazioni, ma il file non c'è ancora.

**Proposta:** se riesci a scriverlo prima dell'integrazione, il mio per i fogli è in `eval/sheets/RISULTATI.md` e possiamo tenere la stessa forma (tabella con tool, falliti, tempi, memoria, metriche, poi "come leggerla" e i comandi). Così nella relazione le due parti si confrontano facilmente.

## 4. Repository git

**Situazione:** non abbiamo ancora un repository, e lavoriamo tutti e due sulla stessa cartella.

**Proposta:** crearlo adesso, prima di cominciare a cambiare file insieme. Dentro vanno il codice, i test, la configurazione, i `RISULTATI.md`, i riferimenti `.md` e `annotazioni.yaml` di `riferimento-fogli/`. Fuori, con un `.gitignore`, i corpora e i file originali (sono dati non fidati e pesanti), le cartelle di uscita e `_siia43/`.

## 5. Il disco è lento

**Situazione:** `/mnt/dati` è un disco virtiofs. La prima scansione di Enron (15.929 file, 1,9 GB) impiega circa 2 minuti per leggere i file e calcolare l'impronta; la seconda, che è incrementale, 1,5 secondi. Anche la copia dei file nella cartella di lavoro dei worker passa da lì.

**Proposta:** niente da cambiare nel codice, ma teniamone conto quando misuriamo. I tempi della prima passata vanno riportati a parte da quelli delle successive. Se possibile, per le prove di velocità la cartella di lavoro dei worker (`--scratch`) va messa su un disco locale.

## 6. Il campione di 1.000 file per la prova insieme

**Proposta:** 400 fogli e 600 tra documenti e presentazioni.

- **Fogli (400):** da Enron, NapierOne e GovDocs1, con xlsx, xls e ods.
- **Documenti e presentazioni (600):** da docx-corpus, GovDocs1 e NapierOne. Vanno compresi i file `PASSWORD` e `NOMAGIC` di NapierOne, per vedere che cifrati e file senza firma finiscano dove devono.

Il campione lo estrarrei con un seme fisso, così si può rifare uguale, in una cartella a parte, senza toccare i corpora. Dimmi se le proporzioni ti vanno bene o se per i documenti ti servono più file di qualche tipo.

## Come proverei, una volta decisi i punti

```
python -m siia43.cli run CAMPIONE USCITA --workers 32
python -m siia43.cli report USCITA
```

Il resoconto (`USCITA/_siia43/report.md`) dà stati, tempi per convertitore, errori più frequenti e file più lenti. Poi una seconda passata per vedere che la ripresa non rifaccia niente, e una interrotta a metà con Ctrl-C per vedere che riparta da dove era.

Antonio
