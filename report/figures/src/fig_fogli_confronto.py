"""Grafico: celle al posto giusto e valori ritrovati sui 30 fogli della metà "misura", per tool e formato
(siia43/eval/sheets/RISULTATI.md, sezione 3)."""
import matplotlib.pyplot as plt
from collab_fig import C, use_mpl
from dati_fogli import tables, num

use_mpl()
rows = tables("## 3.")[0]
head, rows = rows[0], rows[1:]
i_tool, i_kind, i_cells, i_vals = head.index("Tool"), head.index("Tipo"), head.index("Celle"), head.index("Valori")
names = {"sheets (nostro)": "nostro"}
bars = [(f"{names.get(r[i_tool], r[i_tool])}  .{r[i_kind]}", num(r[i_cells]), num(r[i_vals]), r[i_tool].startswith("sheets"))
        for r in rows]
fig, ax = plt.subplots(figsize=(300 / 72, 150 / 72))
y = list(range(len(bars)))[::-1]
h = 0.38
ax.barh([v + h / 2 for v in y], [b[1] for b in bars], h, color=[C["navy"] if b[3] else C["blue"] for b in bars],
        label="celle al posto giusto")
ax.barh([v - h / 2 for v in y], [b[2] for b in bars], h, color=C["wait"], label="valori ritrovati, ovunque")
for v, b in zip(y, bars):
    ax.text(b[1] + 0.01, v + h / 2, f"{b[1]:.2f}".replace(".", ","), va="center", fontsize=5.5,
            color=C["navy"], fontweight=700 if b[3] else 400)
ax.set_yticks(y, [b[0] for b in bars])
ax.set_xlim(0, 1.08)
ax.set_xticks([0, 0.25, 0.5, 0.75, 1], ["0", "0,25", "0,5", "0,75", "1"])
ax.tick_params(axis="y", length=0)
ax.legend(loc="upper center", bbox_to_anchor=(0.45, -0.1), ncol=2)
fig.savefig("../fig_fogli_confronto.pdf")
fig.savefig("../fig_fogli_confronto.png")
