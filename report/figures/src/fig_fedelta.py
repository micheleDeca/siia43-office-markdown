"""Grafico: fedeltà della pipeline sui 30 file veri della metà "misura" (RISULTATI.md, sezione 6)."""
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from collab_fig import C, use_mpl
from dati import table, num

use_mpl()
rows = table("6.")
names = ["Testo", "Parole", "Titoli", "Elenchi", "Tabelle", "Media"]
kinds = [f".{r[0]}" for r in rows]
vals = [[num(x) for x in r[3:9]] for r in rows]
cmap = LinearSegmentedColormap.from_list("collab", [C["white"], C["tail"], C["navy"]])
fig, ax = plt.subplots(figsize=(300 / 72, 132 / 72))
ax.imshow(vals, cmap=cmap, vmin=0, vmax=1, aspect="auto")
for i, row in enumerate(vals):
    for j, v in enumerate(row):
        ax.text(j, i, f"{v:.2f}".replace(".", ","), ha="center", va="center", fontsize=6.5,
                color=C["white"] if v > 0.62 else C["ink"], fontweight=700 if j == 5 else 400)
ax.set_xticks(range(len(names)), names)
ax.set_yticks(range(len(kinds)), kinds)
ax.xaxis.tick_top()
ax.tick_params(length=0)
for side in ("left", "bottom", "top", "right"):
    ax.spines[side].set_visible(False)
ax.axvline(4.5, color=C["white"], lw=2)
fig.savefig("../fig_fedelta.pdf")
fig.savefig("../fig_fedelta.png")
