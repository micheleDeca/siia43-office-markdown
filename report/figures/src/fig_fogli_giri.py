"""Grafico: celle al posto giusto nelle due metà dei 60 fogli di riferimento, prima e dopo i due giri di
correzioni (siia43/eval/sheets/RISULTATI.md, sezione 3, "Prima e dopo le correzioni")."""
import matplotlib.pyplot as plt
from collab_fig import C, use_mpl
from dati_fogli import tables, num

use_mpl()
rows = next(t for t in tables("## 3.") if t[0][0] == "Insieme")
stages = ["12 dicembre", "primo giro", "secondo giro"]
fig, ax = plt.subplots(figsize=(220 / 72, 140 / 72))
for row, color, style in zip(rows[1:], [C["blue"], C["navy"]], ["--", "-"]):
    values = [num(v) for v in row[1:4]]
    label = row[0].replace(" (30)", "")
    ax.plot(range(3), values, color=color, ls=style, marker="o", ms=3.2,
            label=label + (" (regole corrette qui)" if "messa" in label else " (mai guardata)"))
    for x, v in enumerate(values):
        ax.annotate(f"{v:.2f}".replace(".", ","), (x, v), xytext=(0, 5 if "messa" in label else -10),
                    textcoords="offset points", ha="center", fontsize=6, color=color)
ax.set_xticks(range(3), stages)
ax.set_xlim(-0.3, 2.3)
ax.set_ylim(0.3, 1.0)
ax.set_yticks([0.4, 0.6, 0.8, 1.0], ["0,4", "0,6", "0,8", "1"])
ax.set_ylabel("celle al posto giusto")
ax.legend(loc="upper left")
fig.savefig("../fig_fogli_giri.pdf")
fig.savefig("../fig_fogli_giri.png")
