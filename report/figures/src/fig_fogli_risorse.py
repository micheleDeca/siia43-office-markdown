"""Grafico: tempo totale e memoria di picco sui 248 .xlsx reali che tutti e tre i tool convertono
(siia43/eval/sheets/RISULTATI.md, sezione 2)."""
import re

import matplotlib.pyplot as plt
from collab_fig import C, use_mpl
from dati_fogli import RISULTATI

use_mpl()
text = RISULTATI.read_text(encoding="utf-8")
line = next(l for l in text.splitlines() if l.startswith("Sui 248 .xlsx"))
seconds = [float(x.replace(",", ".")) for x in re.findall(r"([\d,]+) s", line)]      # nostro, Docling, MarkItDown
memory = re.search(r"è (\d+) MB contro ([\d,]+) e ([\d,]+) GB", line).groups()
mb = [float(memory[0]), float(memory[1].replace(",", ".")) * 1000, float(memory[2].replace(",", ".")) * 1000]
tools = ["nostro", "Docling", "MarkItDown"]
colors = [C["navy"], C["blue"], C["blue"]]

fig, (a, b) = plt.subplots(1, 2, figsize=(300 / 72, 110 / 72))
for ax, values, unit, title in ((a, seconds, "s", "tempo totale"), (b, mb, "MB", "memoria di picco")):
    ax.barh(range(3)[::-1], values, color=colors, height=0.6)
    for y, v in zip(range(3)[::-1], values):
        label = (f"{v:.1f} s" if unit == "s" and v < 100 else f"{v:.0f} s" if unit == "s"
                 else f"{v:.0f} MB" if v < 1000 else f"{v / 1000:.1f} GB").replace(".", ",")
        ax.text(v + max(values) * 0.02, y, label, va="center", fontsize=6, color=C["navy"])
    ax.set_yticks(range(3)[::-1], tools)
    ax.set_xlim(0, max(values) * 1.35)
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.set_title(title, loc="left", color=C["dark"])
b.set_yticks([])
fig.savefig("../fig_fogli_risorse.pdf")
fig.savefig("../fig_fogli_risorse.png")
