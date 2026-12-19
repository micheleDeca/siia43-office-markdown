"""Grafico: documenti al secondo al crescere dei worker (RISULTATI.md, sezione 5)."""
import matplotlib.pyplot as plt
from collab_fig import C, use_mpl
from dati import table, num

use_mpl()
rows = table("5.")
w = [int(r[0]) for r in rows]
v = [num(r[2]) for r in rows]
fig, ax = plt.subplots(figsize=(270 / 72, 150 / 72))
ax.plot(w, [v[0] * x for x in w], color=C["rule"], lw=1.0, ls=(0, (4, 3)), label="proporzionale a 1 worker")
ax.plot(w, v, color=C["navy"], marker="o", ms=3.2, label="misurato")
for x, y in zip(w, v):
    ax.annotate(f"{y:.1f}".replace(".", ","), (x, y), xytext=(0, 5), textcoords="offset points",
                ha="center", fontsize=6, color=C["navy"])
ax.set_xscale("log", base=2)
ax.set_xticks(w, [str(x) for x in w])
ax.set_xlabel("worker")
ax.set_ylabel("documenti al secondo")
ax.set_ylim(0, 160)
ax.legend(loc="upper left")
fig.savefig("../fig_scalabilita.pdf")
fig.savefig("../fig_scalabilita.png")
