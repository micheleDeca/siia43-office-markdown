"""Costruisce dai Markdown di Antonio i .tex della relazione, con le figure al loro posto.

    python report/costruisci_tex_fogli.py        (poi: cd report && latexmk -pdf main.tex)

    capitolo-fogli-registro-integrazione.md  ->  capitolo-fogli.tex
    introduzione.md, conclusioni.md          ->  introduzione.tex, conclusioni.tex (senza numero)

Come costruisci_tex.py per il capitolo di Michele: il testo si scrive nel .md, questo script lo
converte con Pandoc, toglie la nota di bozza, inserisce le figure e i rimandi. Le figure si rifanno
con gli script figures/src/fig_fogli_*.py; fig_web.png è una cattura della pagina web di prova.
"""
import re
from pathlib import Path

import pypandoc

HERE = Path(__file__).resolve().parent


def figure(name: str, caption: str, width: str = "\\textwidth", ext: str = "pdf") -> str:
    size = f"[width={width}]" if width else ""
    return ("\n```{=latex}\n\\begin{figure}[tbp]\n\\centering\n"
            f"\\includegraphics{size}{{figures/{name}.{ext}}}\n\\caption{{{caption}}}\n\\label{{fig:{name[4:]}}}\n"
            "\\end{figure}\n```\n")


def sub(text: str, old: str, new: str) -> str:
    assert text.count(old) == 1, old[:60]
    return text.replace(old, new)


def tabular(tex: str) -> str:
    """Le longtable di Pandoc diventano tabular centrate, come nel capitolo di Michele."""
    out, pos, opener = [], 0, "\\begin{longtable}[]{"
    while (i := tex.find(opener, pos)) >= 0:
        j, depth = i + len(opener), 1
        while depth:
            depth += {"{": 1, "}": -1}.get(tex[j], 0)
            j += 1
        end = tex.index("\\end{longtable}", j)
        inner = re.sub(r"\\bottomrule\\noalign\{\}\n\\endlastfoot\n", "", tex[j:end])
        inner = re.sub(r"\\end(first)?head\n", "", inner)
        out += [tex[pos:i], "\\begin{center}\\small\n\\begin{tabular}{", tex[i + len(opener):j],
                inner, "\\bottomrule\\noalign{}\n\\end{tabular}\n\\end{center}"]
        pos = end + len("\\end{longtable}")
    return "".join(out) + tex[pos:]


def read(name: str) -> str:
    s = (HERE / name).read_text(encoding="utf-8")
    return re.sub(r"\A(# .*\n)\n\*Bozza.*?\*\n", r"\1", s)          # la nota di bozza resta solo nel .md


def write(markdown: str, name: str, unnumbered: bool = False) -> None:
    if unnumbered:                                                     # introduzione e conclusioni: senza numero
        markdown = re.sub(r"^(#+ .*)$", r"\1 {.unnumbered}", markdown, flags=re.M)
    body = tabular(pypandoc.convert_text(markdown, "latex", format="markdown-auto_identifiers",
                                         extra_args=["--top-level-division=chapter", "--columns=110"]))
    (HERE / name).write_text(f"% Generato da costruisci_tex_fogli.py: si modifica il .md, non questo file.\n{body}",
                             encoding="utf-8")
    print("scritto", HERE / name)


def chapter() -> str:
    s = read("capitolo-fogli-registro-integrazione.md")
    s = sub(s, "quella differenza di memoria decide quanti processi ci stanno.\n",
            "quella differenza di memoria decide quanti processi ci stanno (\\figref{fig:fogli_risorse}).\n"
            + figure("fig_fogli_risorse", "Tempo totale e memoria di picco sui 248 .xlsx veri che i tre tool convertono "
                     "tutti senza errori, ogni tool in un suo processo, un file dopo l'altro. Dicembre 2026.", width=""))
    s = sub(s, "La figura con il foglio di esempio mostra il risultato su un foglio piccolo:",
            "La \\figref{fig:fogli_esempio} mostra il risultato su un foglio piccolo:")
    s = sub(s, "una nota a destra.\n",
            "una nota a destra.\n"
            + figure("fig_fogli_esempio", "Un foglio piccolo e la tabella che ne fa il convertitore. Le due righe di "
                     "titolo diventano la didascalia, gli anni scritti una volta sola si compongono con i trimestri sotto, "
                     "le righe vuote non spezzano la tabella e la nota resta testo. La tabella a destra è l'uscita vera del "
                     "convertitore su questo foglio."))
    s = sub(s, "La figura degli stati nel capitolo di Michele riassume questo percorso.",
            "La \\figref{fig:ripresa}, nel capitolo di Michele, riassume questo percorso.")
    s = sub(s, "Poi si lancia la conversione e si guarda cosa succede.\n",
            "Poi si lancia la conversione e si guarda cosa succede (\\figref{fig:web}).\n"
            + figure("fig_web", "La pagina di prova dopo una conversione: quattro file caricati, di cui uno non "
                     "d'ufficio e uno illeggibile, finito in quarantena. Sotto, il dettaglio del foglio di esempio della "
                     "\\figref{fig:fogli_esempio}: i tentativi presi dal log e il Markdown reso.",
                     width="0.78\\textwidth", ext="png"))
    s = sub(s, "Il nostro resta il migliore su tutte le metriche di struttura,",
            "La \\figref{fig:fogli_confronto} mette a confronto i tool. Il nostro resta il migliore su tutte le metriche di struttura,")
    s = sub(s, "e 9 sotto 0,1.\n",
            "e 9 sotto 0,1.\n"
            + figure("fig_fogli_confronto", "Celle al posto giusto e valori ritrovati ovunque sui 30 fogli veri della metà "
                     "«misura», per tool e formato. Sono riportati solo i formati che ogni tool legge nel nostro confronto. "
                     "Misure del 14 dicembre 2026.", width=""))
    s = sub(s, "Il secondo giro rende molto meno sulla misura che sulla messa a punto: +0,013 contro +0,112.",
            "Il secondo giro rende molto meno sulla misura che sulla messa a punto: +0,013 contro +0,112 "
            "(\\figref{fig:fogli_giri}).")
    s = sub(s, "e il numero da citare è quello della metà di misura.\n",
            "e il numero da citare è quello della metà di misura.\n"
            + figure("fig_fogli_giri", "Celle al posto giusto, media per file, nelle due metà dei 60 fogli di "
                     "riferimento: prima delle correzioni e dopo ciascuno dei due giri. Le regole si correggono solo "
                     "sulla metà di messa a punto.", width=""))
    return s


def introduction() -> str:
    s = read("introduzione.md")
    s = sub(s, "L'architettura è disegnata nel capitolo 1.", "L'architettura è nella \\figref{fig:architettura}, nel capitolo 1.")
    s = sub(s, "file per file; è descritta nel capitolo 2.", "file per file (\\figref{fig:web}, nel capitolo 2).")
    return s


if __name__ == "__main__":
    write(chapter(), "capitolo-fogli.tex")
    write(introduction(), "introduzione.tex", unnumbered=True)
    write(read("conclusioni.md"), "conclusioni.tex", unnumbered=True)
