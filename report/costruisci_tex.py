"""Costruisce capitolo-documenti.tex dal capitolo in Markdown, con le figure al loro posto.

    python report/costruisci_tex.py        (poi: cd report && latexmk -pdf main.tex)

Il testo si scrive nel .md; questo script lo converte con Pandoc, toglie le due tabelle che le
figure sostituiscono e inserisce le figure. Le figure si rifanno con gli script in figures/src.
"""
import re
import subprocess
from pathlib import Path

import pypandoc

HERE = Path(__file__).resolve().parent
MD = HERE / "capitolo-documenti-presentazioni-prestazioni.md"


def figure(name: str, caption: str, full: bool = True) -> str:
    width = "[width=\\textwidth]" if full else ""
    return ("\n```{=latex}\n\\begin{figure}[tbp]\n\\centering\n"
            f"\\includegraphics{width}{{figures/{name}.pdf}}\n\\caption{{{caption}}}\n\\label{{fig:{name[4:]}}}\n"
            "\\end{figure}\n```\n")


def drop_table(text: str, first_row: str) -> str:
    """Toglie la tabella Markdown che comincia con la riga first_row."""
    start = text.index(first_row)
    end = start
    for line in text[start:].splitlines(keepends=True):
        if not line.startswith("|"):
            break
        end += len(line)
    return text[:start] + text[end:]


def sub(text: str, old: str, new: str) -> str:
    assert text.count(old) == 1, old[:60]
    return text.replace(old, new)


s = MD.read_text(encoding="utf-8")
s = re.sub(r"\A(# .*\n)\n\*Bozza.*?\*\n", r"\1", s)          # la nota di bozza resta solo nel .md

s = sub(s, "## Come la pipeline sceglie il tool\n",
        "## Come la pipeline sceglie il tool\n\nLa \\figref{fig:architettura} mostra tutto il percorso di un file, dalla cartella di ingresso al Markdown.\n"
        + figure("fig_architettura", "Il percorso di un file nella pipeline. I formati vecchi passano da LibreOffice e rientrano nel router come file moderni; se un tool fallisce o perde testo, il controllo passa al tool di riserva; i file cifrati, illeggibili o che esauriscono i tentativi vanno in quarantena. Ogni operazione finisce nel log."))
s = sub(s, "Un file cifrato va subito in quarantena, senza altri tentativi.\n",
        "Un file cifrato va subito in quarantena, senza altri tentativi. La \\figref{fig:percorso} segue un .doc lungo questa strada.\n"
        + figure("fig_percorso", "Un file .doc tra i tool in ordine. Dopo ogni tool c'è il controllo sul testo: al primo esito positivo il Markdown si scrive e il registro segna il file come fatto. Un file cifrato o illeggibile va in quarantena senza tentativi."))
s = sub(s, "Lo stato di ogni documento sta nel registro SQLite di Antonio, descritto nel suo capitolo.\n",
        "Lo stato di ogni documento sta nel registro SQLite di Antonio, descritto nel suo capitolo; la \\figref{fig:ripresa} riassume gli stati che un file attraversa e cosa succede quando la pipeline si ferma.\n"
        + figure("fig_ripresa", "Gli stati di un file nel registro. Un Ctrl-C rilascia i file in lavorazione; dopo un'interruzione brusca, alla ripresa tornano in coda con un'interruzione in più. Rilanciare lo stesso comando salta i file già fatti."))

s = drop_table(s, "| Tipo | File | Testo | Parole | Titoli | Elenchi | Tabelle | Media |")
s = sub(s, "**Sui 30 file della metà \"misura\"**, la pipeline intera, con router e riserve:\n",
        "**Sui 30 file della metà \"misura\"** la pipeline intera, con router e riserve, dà i valori della \\figref{fig:fedelta}.\n"
        + figure("fig_fedelta", "Fedeltà della pipeline sui 30 file veri della metà «misura», per formato: 20 documenti e 10 presentazioni, ciascuno anche nelle due versioni fatte con LibreOffice. Riferimenti scritti dall'agente, 15 controllati a mano. Misure del 17 dicembre 2026.", full=False))

s = drop_table(s, "| Worker | Documenti al secondo | Resa per worker rispetto a uno |")
s = sub(s, "contando la velocità a regime, cioè tra il 10% e il 90% dei documenti:\n",
        "contando la velocità a regime, cioè tra il 10% e il 90% dei documenti, la velocità cresce come nella \\figref{fig:scalabilita}.\n"
        + figure("fig_scalabilita", "Documenti al secondo a regime al crescere dei worker, su un campione fisso di .docx, .doc, .pptx e .ppt leggibili. La linea tratteggiata è la velocità di un worker moltiplicata per il numero di worker. Server a 64 CPU e 125 GB, dicembre 2026.", full=False))

s = sub(s, "\nLa velocità è un terzo di quella del campione sopra",
        "\nLa \\figref{fig:prova100k} mostra l'avanzamento nel tempo, con le tre interruzioni.\n"
        + figure("fig_prova100k", "Avanzamento della prova su 105.348 file Office con 64 worker: file finiti, convertiti o in quarantena, nel tempo. Le linee tratteggiate segnano le interruzioni forzate e l'inizio della seconda passata; dopo ogni interruzione la pipeline riparte da dove era. Server a 64 CPU, 18 dicembre 2026.")
        + "\nLa velocità è un terzo di quella del campione sopra")
s = sub(s, "\nDa soli i due tool impiegano di più",
        "\nLa \\figref{fig:confronto} divide il risultato per formato.\n"
        + figure("fig_confronto", "Quota di file convertiti per formato sullo stesso corpus e con gli stessi worker: la pipeline, Docling da solo e MarkItDown da solo. Sotto ogni formato il numero di file; esclusi i 3.578 file di formato non riconosciuto. 18 dicembre 2026.")
        + "\nDa soli i due tool impiegano di più")

def tabular(tex: str) -> str:
    """Le longtable di Pandoc diventano tabular centrate: sono tabelle brevi, e una longtable sotto
    due figure in cima alla pagina fa uscire il testo dal fondo."""
    out, pos, opener = [], 0, "\\begin{longtable}[]{"
    while (i := tex.find(opener, pos)) >= 0:
        j, depth = i + len(opener), 1
        while depth:                                   # fine della specifica delle colonne
            depth += {"{": 1, "}": -1}.get(tex[j], 0)
            j += 1
        end = tex.index("\\end{longtable}", j)
        inner = re.sub(r"\\bottomrule\\noalign\{\}\n\\endlastfoot\n", "", tex[j:end])
        inner = re.sub(r"\\end(first)?head\n", "", inner)
        out += [tex[pos:i], "\\begin{center}\\small\n\\begin{tabular}{", tex[i + len(opener):j],
                inner, "\\bottomrule\\noalign{}\n\\end{tabular}\n\\end{center}"]
        pos = end + len("\\end{longtable}")
    return "".join(out) + tex[pos:]


body = tabular(pypandoc.convert_text(s, "latex", format="markdown",
                                     extra_args=["--top-level-division=chapter", "--columns=110"]))
(HERE / "capitolo-documenti.tex").write_text("% Generato da costruisci_tex.py: si modifica il .md, non questo file.\n" + body, encoding="utf-8")
print("scritto", HERE / "capitolo-documenti.tex")
