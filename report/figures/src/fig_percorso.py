"""Figura: il percorso di un .doc tra LibreOffice, i tool in ordine e il controllo."""
from collab_fig import Fig, C, node, save

TW = 455
W, H = TW, 168
f = Fig(W, H)
ROWS = [34, 74, 114]                  # le tre strategie, in ordine
PX, PW = 150, 78                      # colonna dei tool
DX = 262                              # colonna dei controlli (rombi)
lab = dict(size=6.5, weight=600, family="Outfit")

def pill(x, y, w, text, fill, color=C["white"]):
    f.rect(x, y - 7, w, 14, fill, 7)
    f.text(x + w / 2, y + 2.4, text, 6.5, 600, color, "Outfit", anchor="middle")

def diamond(cx, cy, r=7):
    f.add(f'<polygon points="{cx},{cy-r} {cx+r},{cy} {cx},{cy+r} {cx-r},{cy}" fill="{C["white"]}" stroke="{C["navy"]}" stroke-width="1"/>')

# il file e LibreOffice
node(f, 14, ROWS[0], 6, "outside")
f.text(14, ROWS[0] + 17, ".doc", 6.5, 400, C["ink"], "JetBrains Mono", anchor="middle")
f.arrow(22, ROWS[0], 33, ROWS[0], C["navy"], 1.0, 3.4)
f.rect(34, ROWS[0] - 9, 96, 18, C["strad_fill"], 7, C["strad_line"], 0.9)
f.text(82, ROWS[0] + 2.4, "LibreOffice → .docx", 6.5, 600, C["navy"], "Outfit", anchor="middle")
f.arrow(131, ROWS[0], PX - 1, ROWS[0], C["navy"], 1.0, 3.4)

# le tre strategie
for i, (y, name) in enumerate(zip(ROWS, ["1  Docling", "2  Pandoc", "3  MarkItDown"])):
    pill(PX, y, PW, name, C["navy"] if i == 0 else C["blue"])
    f.arrow(PX + PW + 1, y, DX - 8, y, C["navy"], 1.0, 3.4)
    diamond(DX, y)
    f.text(DX + 14, y - 3, "sì", **lab, color=C["navy"])
    f.arrow(DX + 8, y, 336, y, C["navy"], 1.0, 3.4) if i == 1 else f.line(DX + 8, y, 330, y, C["navy"], 1.0)
    if i < 2:   # no: si passa alla strategia dopo
        ny = ROWS[i + 1]
        f.poly([(DX, y + 8), (DX, y + 20), (PX + PW / 2, y + 20)], C["teal"], 1.0, dash="3 2")
        f.arrow(PX + PW / 2, y + 20, PX + PW / 2, ny - 8, C["teal"], 1.0, 3.4)
        f.text(DX + 5, y + 18, "no", **lab, color=C["teal"])
f.text(DX - 4, ROWS[0] - 12, "testo ≥ 60%?", 6.5, 600, C["navy"], "Outfit", anchor="end")
f.text(PX - 8, ROWS[0] + 24, "no: errore, tempo o memoria", 6, 400, C["dark"], anchor="end")
f.text(PX - 8, ROWS[0] + 32, "superati, testo perso", 6, 400, C["dark"], anchor="end")

# i tre sì convergono sulla scrittura
f.line(330, ROWS[0], 330, ROWS[2], C["navy"], 1.0)
f.rect(338, ROWS[1] - 16, 56, 32, C["surface"], 7)
f.text(366, ROWS[1] - 4, "Scrittura", 7, 600, C["navy"], "Outfit", anchor="middle")
f.text(366, ROWS[1] + 7, ".part → .md", 6, 400, C["dark"], "JetBrains Mono", anchor="middle")
f.arrow(395, ROWS[1], 405, ROWS[1], C["navy"], 1.0, 3.4)
f.rect(406, ROWS[1] - 16, 49, 32, C["navy"], 7)
f.text(430.5, ROWS[1] - 4, "Registro", 7, 600, C["white"], "Outfit", anchor="middle")
f.text(430.5, ROWS[1] + 7, "fatto", 6.5, 400, C["white"], anchor="middle")

# ultimo no e file cifrati: quarantena
QY = 152
f.poly([(DX, ROWS[2] + 8), (DX, QY)], C["teal"], 1.0, dash="3 2")
f.text(DX + 5, ROWS[2] + 18, "no", **lab, color=C["teal"])
f.rect(DX - 46, QY - 2, 92, 15, C["white"], 7, C["purple"], 1.0)
f.text(DX, QY + 8.4, "Quarantena", 6.5, 600, C["purple"], "Outfit", anchor="middle")
f.poly([(14, ROWS[0] + 22), (14, QY + 5.5), (DX - 47, QY + 5.5)], C["purple"], 1.0, dash="3 2")
f.text(20, QY + 2, "cifrato o illeggibile: subito", 6, 400, C["purple"])

save(f, "fig_percorso")
