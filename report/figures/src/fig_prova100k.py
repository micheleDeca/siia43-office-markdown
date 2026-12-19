"""Grafico: file finiti nel tempo durante la prova su 105.348 file, con le interruzioni forzate."""
import matplotlib.pyplot as plt
from collab_fig import C, use_mpl
from dati import samples, trial

use_mpl()
s = samples("principale")
fasi = trial("principale")["fasi"]
t = [x["t"] / 60 for x in s]
done = [(x["fatti"] + x["quarantena"]) / 1000 for x in s]
stati = trial("principale")["stati"]
office = stati["done"] + stati["quarantined"]          # senza gli 8 file non d'ufficio
total = office / 1000
# il momento in cui sono stati uccisi worker e LibreOffice: primo campione della terza fase oltre il 70%
k70 = next(x["t"] for x in s if x["fase"].startswith("fino alla fine") and (x["fatti"] + x["quarantena"]) >= 0.7 * office)
marks = [(fasi[0]["fine_s"], "Ctrl-C"), (fasi[1]["fine_s"], "kill -9"),
         (k70, "LibreOffice e\nworker uccisi"), (fasi[3]["inizio_s"], "seconda passata")]

fig, ax = plt.subplots(figsize=(455 / 72, 150 / 72))
first = next(x["t"] for x in s if x["fatti"] > 0) / 60
ax.axvspan(0, first, color=C["surface"], lw=0)
ax.text(first / 2, total * 0.5, "scansione", ha="center", fontsize=6.5, color=C["dark"])
ax.axhline(total, color=C["rule"], lw=0.8, ls=(0, (4, 3)))
ax.text(1, total + 2, f"{office:,.0f} file d'ufficio".replace(",", "."), fontsize=6, color=C["grey"])
ax.plot(t, done, color=C["navy"])
for i, (sec, name) in enumerate(marks):
    ax.axvline(sec / 60, color=C["strad_line"], lw=0.9, ls=(0, (2, 2)))
    ax.text(sec / 60 - 0.6, 6 + 13 * (i % 2), name, fontsize=6.5, color=C["strad_line"], ha="right",
            fontweight=600, family="Outfit")
ax.set_xlim(0, t[-1] + 1)
ax.set_ylim(0, total * 1.12)
ax.set_xlabel("minuti dall'avvio")
ax.set_ylabel("file finiti (migliaia)")
fig.savefig("../fig_prova100k.pdf")
fig.savefig("../fig_prova100k.png")
