"""Costruisce capitolo-fogli.tex dal capitolo in Markdown di Antonio, con le figure al loro posto.

    python report/costruisci_tex_fogli.py        (poi: cd report && latexmk -pdf main.tex)

Come costruisci_tex.py per il capitolo di Michele: il testo si scrive nel .md, questo script lo
converte con Pandoc, toglie la nota di bozza, inserisce le figure e i rimandi. Le figure si rifanno
con gli script figures/src/fig_fogli_*.py.
"""
import re
from pathlib import Path

import pypandoc

HERE = Path(__file__).resolve().parent
MD = HERE / "capitolo-fogli-registro-integrazione.md"


def figure(name: str, caption: str, full: bool = True) -> str:
    width = "[width=\\textwidth]" if full else ""
    return ("\n```{=latex}\n\\begin{figure}[tbp]\n\\centering\n"
            f"\\includegraphics{width}{{figures/{name}.pdf}}\n\\caption{{{caption}}}\n\\label{{fig:{name[4:]}}}\n"
            "\\end{figure}\n```\n")


def sub(text: str, old: str, new: str) -> str:
    assert text.count(old) == 1, old[:60]
    return text.replace(old, new)


s = MD.read_text(encoding="utf-8")
s = re.sub(r"\A(# .*\n)\n\*Bozza.*?\*\n", r"\1", s)          # la nota di bozza resta solo nel .md

s = sub(s, "quella differenza di memoria decide quanti processi ci stanno.\n",
        "quella differenza di memoria decide quanti processi ci stanno (\\figref{fig:fogli_risorse}).\n"
        + figure("fig_fogli_risorse", "Tempo totale e memoria di picco sui 248 .xlsx veri che i tre tool convertono "
                 "tutti senza errori, ogni tool in un suo processo, un file dopo l'altro. Dicembre 2026.", full=False))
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
s = sub(s, "Il nostro resta il migliore su tutte le metriche di struttura,",
        "La \\figref{fig:fogli_confronto} mette a confronto i tool. Il nostro resta il migliore su tutte le metriche di struttura,")
s = sub(s, "e 9 sotto 0,1.\n",
        "e 9 sotto 0,1.\n"
        + figure("fig_fogli_confronto", "Celle al posto giusto e valori ritrovati ovunque sui 30 fogli veri della metà "
                 "«misura», per tool e formato. Sono riportati solo i formati che ogni tool legge nel nostro confronto. "
                 "Misure del 14 dicembre 2026.", full=False))
s = sub(s, "Il secondo giro rende molto meno sulla misura che sulla messa a punto: +0,013 contro +0,112.",
        "Il secondo giro rende molto meno sulla misura che sulla messa a punto: +0,013 contro +0,112 "
        "(\\figref{fig:fogli_giri}).")
s = sub(s, "e il numero da citare è quello della metà di misura.\n",
        "e il numero da citare è quello della metà di misura.\n"
        + figure("fig_fogli_giri", "Celle al posto giusto, media per file, nelle due metà dei 60 fogli di "
                 "riferimento: prima delle correzioni e dopo ciascuno dei due giri. Le regole si correggono solo "
                 "sulla metà di messa a punto.", full=False))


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


body = tabular(pypandoc.convert_text(s, "latex", format="markdown-auto_identifiers",
                                     extra_args=["--top-level-division=chapter", "--columns=110"]))
(HERE / "capitolo-fogli.tex").write_text("% Generato da costruisci_tex_fogli.py: si modifica il .md, non questo file.\n"
                                         + body, encoding="utf-8")
print("scritto", HERE / "capitolo-fogli.tex")
