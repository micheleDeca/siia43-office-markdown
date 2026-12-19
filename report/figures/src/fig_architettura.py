"""Figura: come un file attraversa la pipeline, dalla cartella di ingresso al Markdown."""
from collab_fig import Fig, C, save

TW = 455                      # \textwidth: A4 con margini di 2,5 cm
W, H = TW, 196
f = Fig(W, H)
TOP, BH = 30, 70              # riga principale

def box(x, w, title, lines, fill=C["surface"]):
    f.rect(x, TOP, w, BH, fill, 7)
    f.text(x + w / 2, TOP + 14, title, 7, 600, C["navy"], "Outfit", anchor="middle")
    for i, s in enumerate(lines):
        f.text(x + w / 2, TOP + 27 + i * 8.5, s, 6, 400, C["dark"], anchor="middle")

cols = [(0, 52), (61, 56), (126, 58), (193, 48), (250, 90), (349, 48), (406, 49)]
box(*cols[0], "Ingresso", ["file Office", "di ogni tipo"])
box(*cols[1], "Scansione", ["tipo dai primi", "byte, sha256,", "doppioni"])
box(*cols[2], "Registro", ["SQLite: stato", "e tentativi", "di ogni file"])
box(*cols[3], "Router", ["regole per", "tipo in", "routing.yaml"])
box(*cols[4], "Worker", [])
box(*cols[5], "Controllo", ["testo ≥ 60%", "dell'originale"])
box(*cols[6], "Uscita", [".part, poi", "rinomina", "in .md"])

# i tool dentro il box dei worker
x0, w0 = cols[4]
for i, name in enumerate(["Docling", "Pandoc", "MarkItDown", "fogli"]):
    cx = x0 + 5 + (i % 2) * 41
    cy = TOP + 21 + (i // 2) * 14
    f.rect(cx, cy, 39, 11, C["navy"], 5.5)
    f.text(cx + 19.5, cy + 7.8, name, 6, 600, C["white"], "Outfit", anchor="middle")
f.text(x0 + w0 / 2, TOP + 59, "isolati, tempo e", 6, 400, C["dark"], anchor="middle")
f.text(x0 + w0 / 2, TOP + 67, "memoria limitati", 6, 400, C["dark"], anchor="middle")

# frecce della riga principale
mid = TOP + BH / 2
for (xa, wa), (xb, _) in zip(cols, cols[1:]):
    f.arrow(xa + wa + 1, mid, xb - 1, mid, C["navy"], 1.0, 3.6)

# riserva: dal controllo torna ai worker
rx0, rx1 = cols[5][0] + cols[5][1] / 2, cols[4][0] + cols[4][1] / 2
f.line(rx0, TOP - 1, rx0, 14, C["teal"], 1.0, "3 2")
f.line(rx0, 14, rx1, 14, C["teal"], 1.0, "3 2")
f.arrow(rx1, 14, rx1, TOP - 1, C["teal"], 1.0, 3.6)
f.text((rx0 + rx1) / 2, 10, "errore o testo perso: tool di riserva", 6.5, 600, C["teal"], "Outfit", anchor="middle")

# LibreOffice per i formati vecchi: esce dal router e ci rientra
LX, LW, LY, LH = 176, 116, 124, 34
f.rect(LX, LY, LW, LH, C["strad_fill"], 7, C["strad_line"], 0.9)
f.text(LX + LW / 2, LY + 13, "LibreOffice", 7, 600, C["navy"], "Outfit", anchor="middle")
f.text(LX + LW / 2, LY + 25, ".doc .rtf .ppt .xlsb → .docx .pptx .xlsx", 6, 400, C["dark"], anchor="middle")
rx, rw = cols[3]
f.arrow(rx + 14, TOP + BH + 1, rx + 14, LY - 1, C["strad_line"], 1.0, 3.6)
f.arrow(rx + 34, LY - 1, rx + 34, TOP + BH + 1, C["strad_line"], 1.0, 3.6)
f.text(rx + 40, TOP + BH + 15, "formati vecchi", 6.5, 600, C["strad_line"], "Outfit")

# quarantena
QX, QW = 328, 90
f.rect(QX, LY, QW, LH, C["white"], 7, C["purple"], 1.0)
f.text(QX + QW / 2, LY + 12, "Quarantena", 7, 600, C["purple"], "Outfit", anchor="middle")
f.text(QX + QW / 2, LY + 22, "cifrati, illeggibili,", 6, 400, C["dark"], anchor="middle")
f.text(QX + QW / 2, LY + 30, "tentativi finiti", 6, 400, C["dark"], anchor="middle")
cx = cols[5][0] + cols[5][1] / 2
f.arrow(cx, TOP + BH + 1, cx, LY - 1, C["purple"], 1.0, 3.6)

# log lungo tutta la pipeline
f.rect(0, 172, W, 20, C["surface"], 6)
f.text(W / 2, 185, "log JSON: una riga per ogni operazione, poi il resoconto finale", 6.5, 600, C["navy"], "Outfit", anchor="middle")
for x in (cols[1][0] + 28, cols[2][0] + 29, cols[6][0] + 24):
    f.line(x, TOP + BH + 1, x, 171, C["rule"], 0.8, "2 2")

save(f, "fig_architettura")
