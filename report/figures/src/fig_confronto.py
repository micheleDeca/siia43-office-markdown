"""Grafico: quota di file convertiti per formato, pipeline contro Docling e MarkItDown da soli."""
from collections import defaultdict
import matplotlib.pyplot as plt
from collab_fig import C, use_mpl
from dati import trial

use_mpl()
runs = [("principale", "pipeline", C["navy"]), ("solo-docling", "Docling da solo", C["blue"]),
        ("solo-markitdown", "MarkItDown da solo", C["tail"])]
count = defaultdict(lambda: defaultdict(int))
done = defaultdict(lambda: defaultdict(int))
for run, *_ in runs:
    for kind, status, n in trial(run)["per_tipo"]:
        if kind in (None, "unknown"):
            continue
        count[run][kind] += n
        if status == "done":
            done[run][kind] += n
kinds = sorted(count["principale"], key=lambda k: -count["principale"][k])
fig, ax = plt.subplots(figsize=(455 / 72, 150 / 72))
bw = 0.26
for j, (run, label, color) in enumerate(runs):
    xs = [i + (j - 1) * bw for i in range(len(kinds))]
    ys = [100 * done[run][k] / count[run][k] for k in kinds]
    ax.bar(xs, ys, bw * 0.92, color=color, label=label)
ax.set_xticks(range(len(kinds)), [f".{k}\n{count['principale'][k]:,}".replace(",", ".") for k in kinds])
ax.set_ylabel("convertiti (%)")
ax.set_ylim(0, 112)
ax.set_yticks([0, 25, 50, 75, 100])
ax.legend(loc="upper center", ncol=3, bbox_to_anchor=(0.5, 1.12))
fig.savefig("../fig_confronto.pdf")
fig.savefig("../fig_confronto.png")
