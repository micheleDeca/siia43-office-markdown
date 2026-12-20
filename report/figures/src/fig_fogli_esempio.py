"""Figura: un foglio piccolo, come lo vede il convertitore, e il Markdown che ne esce.

Il foglio si scrive con openpyxl e si converte con il nostro convertitore, nell'ambiente del
progetto (.venv in cima al repository): il Markdown a destra è l'uscita vera, non una ricostruzione.
Il disegno si fa poi qui, nell'ambiente delle figure.
"""
import json
import subprocess
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, Rectangle
from collab_fig import C, use_mpl

ROOT = Path(__file__).resolve().parents[3]
ROWS = [["Vendite per ufficio"], ["migliaia di euro"], [None, 2024, None, 2025],
        ["Ufficio", "Q1", "Q2", "Q1", "Q2"], [], ["Bari", 120, 130, 140, 150], ["Lecce", 80, 85, 90, 95],
        ["Taranto", 60, 70, 75, 70], [], ["Totale", 260, 285, 305, 315]]
NOTE = {(6, 8): "Note", (7, 8): "dati provvisori"}              # riga, colonna (da 1): H6, H7
SAMPLE = Path(__file__).with_name("esempio_fogli.xlsx")

CONVERT = """
import json, sys
import openpyxl
sys.path.insert(0, sys.argv[1])
from siia43.converters.sheets import SheetsConverter
rows, notes, path = json.loads(sys.argv[2]), json.loads(sys.argv[3]), sys.argv[4]
wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Vendite"
for row in rows: ws.append(row)
for r, c, v in notes: ws.cell(r, c, v)
wb.save(path)
print(SheetsConverter().convert(path).markdown)
"""
md = subprocess.run([str(ROOT / ".venv/bin/python"), "-c", CONVERT, str(ROOT), json.dumps(ROWS),
                     json.dumps([[r, c, v] for (r, c), v in NOTE.items()]), str(SAMPLE)],
                    capture_output=True, text=True, check=True).stdout
SAMPLE.unlink()
table = [line for line in md.splitlines() if line.startswith("|") and not line.startswith("| ---")]
cells = [[c.strip() for c in line.strip("|").split("|")] for line in table]
assert cells[0] == ["Ufficio", "2024 · Q1", "2024 · Q2", "2025 · Q1", "2025 · Q2"], cells[0]

use_mpl(6.5)
fig = plt.figure(figsize=(455 / 72, 172 / 72))
ax = fig.add_axes([0, 0, 1, 1])
ax.set_xlim(0, 455)
ax.set_ylim(172, 0)
ax.axis("off")

# il foglio: colonne A..H, righe 1..10
X0, Y0, CW, RH = 14, 18, 26, 13.2
widths = [34, CW, CW, CW, CW, 10, 10, 50]
xs = [X0]
for w in widths:
    xs.append(xs[-1] + w)
BAND = {1: ("titolo", C["strad_fill"]), 2: ("titolo", C["strad_fill"]), 3: ("intestazione", C["surface"]),
        4: ("intestazione", C["surface"]), 6: ("dati", C["white"]), 7: ("dati", C["white"]),
        8: ("dati", C["white"]), 10: ("dati", C["white"])}
for j, letter in enumerate("ABCDEFGH"):
    ax.text((xs[j] + xs[j + 1]) / 2, Y0 - 4, letter, ha="center", fontsize=5.5, color=C["grey"])
for i in range(1, 11):
    y = Y0 + (i - 1) * RH
    ax.text(X0 - 4, y + RH / 2 + 2, str(i), ha="right", fontsize=5.5, color=C["grey"])
    kind = BAND.get(i)
    for j in range(8):
        fill = kind[1] if kind and j < 5 else C["white"]
        if (i, j + 1) in NOTE:
            fill = "#efe3ec"
        ax.add_patch(Rectangle((xs[j], y), widths[j], RH, facecolor=fill, edgecolor=C["rule"], lw=0.4))
    row = ROWS[i - 1] if i - 1 < len(ROWS) else []
    for j, v in enumerate(row):
        if v is None:
            continue
        number = isinstance(v, (int, float))
        ax.text(xs[j + 1] - 2 if number else xs[j] + 2, y + RH / 2 + 2, str(v), fontsize=5.5,
                ha="right" if number else "left", color=C["ink"])
    for (r, c), v in NOTE.items():
        if r == i:
            ax.text(xs[c - 1] + 2, y + RH / 2 + 2, v, fontsize=5.5, color=C["purple"])

# etichette dei ruoli, a sinistra del foglio non c'è posto: sotto, come legenda
legend = [("titolo", C["strad_fill"]), ("intestazione su due righe", C["surface"]), ("dati", C["white"]),
          ("testo fuori dalla tabella", "#efe3ec")]
lx = X0
for name, fill in legend:
    ax.add_patch(Rectangle((lx, 160), 8, 7, facecolor=fill, edgecolor=C["rule"], lw=0.4))
    ax.text(lx + 11, 166, name, fontsize=5.5, color=C["dark"])
    lx += 14 + 3.1 * len(name)

# freccia
ax.add_patch(FancyArrowPatch((xs[-1] + 6, 80), (xs[-1] + 26, 80), arrowstyle="-|>", mutation_scale=7,
                             color=C["navy"], lw=1.0))

# il Markdown, come tabella
MX = xs[-1] + 34
col_w = [36, 36, 36, 36, 36]
ax.text(MX, Y0 + 2, "Vendite per ufficio — migliaia di euro", fontsize=6, fontweight=700, color=C["navy"])
ty = Y0 + 12
for r, row in enumerate(cells):
    x = MX
    for j, text in enumerate(row):
        if r == 0:
            parts = text.split(" · ")
            ax.add_patch(Rectangle((x, ty), col_w[j], 2 * RH, facecolor=C["surface"], edgecolor=C["rule"], lw=0.4))
            for k, part in enumerate(parts):
                ax.text(x + col_w[j] / 2, ty + 9 + k * 8 + (4 if len(parts) == 1 else 0), part, fontsize=5.5,
                        ha="center", color=C["navy"], fontweight=600)
        else:
            ax.add_patch(Rectangle((x, ty), col_w[j], RH, facecolor=C["white"], edgecolor=C["rule"], lw=0.4))
            number = text.replace(".", "").isdigit()
            ax.text(x + col_w[j] - 2 if number else x + 2, ty + RH / 2 + 2, text, fontsize=5.5,
                    ha="right" if number else "left", color=C["ink"])
        x += col_w[j]
    ty += 2 * RH if r == 0 else RH
ax.text(MX, ty + 10, "Note", fontsize=5.5, color=C["purple"])
ax.text(MX, ty + 19, "dati provvisori", fontsize=5.5, color=C["purple"])
ax.text(MX + sum(col_w), ty + 10, "nomi composti: «2024 · Q1»", fontsize=5.5, ha="right", color=C["dark"])
ax.text(MX + sum(col_w), ty + 19, "righe vuote saltate, totale nella tabella", fontsize=5.5, ha="right",
        color=C["dark"])

fig.savefig("../fig_fogli_esempio.pdf")
fig.savefig("../fig_fogli_esempio.png")
