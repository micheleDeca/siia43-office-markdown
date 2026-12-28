"""Figura: il percorso di un'immagine, dalla conversione al Markdown finale."""
from collab_fig import Fig, C, node, save

TW = 455
W, H = TW, 128
f = Fig(W, H)
Y, TOP, BOT = 66, 32, 106            # corsia centrale, esito "testo", esito "figura"
lab = dict(size=6.5, weight=600, family="Outfit")


def box(x, w, cy, h, fill, lines, stroke=None, dash=None):
    """Un riquadro con righe di testo: (testo, misura, peso, colore, famiglia)."""
    f.rect(x, cy - h / 2, w, h, fill, 7, stroke, 0.9 if stroke else None, dash)
    n = len(lines)
    for i, (t, size, weight, color, family) in enumerate(lines):
        f.text(x + w / 2, cy + (i - (n - 1) / 2) * 9.5 + size * 0.36, t, size, weight, color, family, anchor="middle")


def diamond(cx, cy, r=7):
    f.add(f'<polygon points="{cx},{cy-r} {cx+r},{cy} {cx},{cy+r} {cx-r},{cy}" fill="{C["white"]}" '
          f'stroke="{C["navy"]}" stroke-width="1"/>')


ink, dark, navy, white = C["ink"], C["dark"], C["navy"], C["white"]

# il documento
node(f, 10, Y, 6, "outside")
f.text(10, Y + 17, ".pptx", 6.5, 400, ink, "JetBrains Mono", anchor="middle")
f.arrow(18, Y, 25, Y, navy, 1.0, 3.4)

# 1. la conversione salva le immagini
box(26, 68, Y, 40, C["surface"], [("Conversione", 7, 600, navy, "Outfit"),
                                   ("byte originali", 6, 400, dark, "Manrope"),
                                   ("< 64 px: tolte", 6, 400, dark, "Manrope")])
f.arrow(95, Y, 104, Y, navy, 1.0, 3.4)
box(105, 72, Y, 40, C["surface"], [("_immagini/", 6.5, 400, navy, "JetBrains Mono"),
                                    ("un file per impronta", 6, 400, dark, "Manrope"),
                                    ("link nel .md", 6, 400, dark, "Manrope")])
f.arrow(178, Y, 187, Y, navy, 1.0, 3.4)

# 2. la fase immagini: il modello sulle GPU
box(188, 64, Y, 34, navy, [("Qwen3-VL-8B", 7, 600, white, "Outfit"),
                           ("vLLM, 2 GPU", 6, 400, white, "Manrope")])
f.arrow(253, Y, 262, Y, navy, 1.0, 3.4)

# solo testo?
D1, D2, RX = 270, 322, 372
diamond(D1, Y)
f.text(D1 + 10, Y + 2.4, "solo testo?", **lab, color=navy)
f.poly([(D1, Y - 7), (D1, TOP), (D2 - 11, TOP)], navy, 1.0)
f.arrow(D2 - 12, TOP, D2 - 7.5, TOP, navy, 1.0, 3.4)
f.text(D1 + 4, Y - 13, "sì", **lab, color=navy)

# l'OCR ritrova le parole?
diamond(D2, TOP)
f.text(D2, TOP - 20, "OCR ritrova ≥ 60%?", **lab, color=navy, anchor="middle")
f.text(D2, TOP - 11, "(formule escluse)", 6, 400, dark, anchor="middle")
f.arrow(D2 + 8, TOP, RX - 1, TOP, navy, 1.0, 3.4)
f.text(D2 + 12, TOP - 3, "sì", **lab, color=navy)

# i due no finiscono nella figura
f.poly([(D1, Y + 7), (D1, BOT), (RX - 5, BOT)], C["teal"], 1.0, dash="3 2")
f.arrow(RX - 6, BOT, RX - 1, BOT, C["teal"], 1.0, 3.4)
f.text(D1 + 4, Y + 21, "no", **lab, color=C["teal"])
f.poly([(D2, TOP + 7), (D2, BOT)], C["teal"], 1.0, dash="3 2")
f.text(D2 + 4, TOP + 22, "no", **lab, color=C["teal"])

# gli esiti nel Markdown
box(RX, W - RX - 1, TOP, 36, C["strad_fill"], [("la trascrizione al posto", 6.5, 600, navy, "Outfit"),
                                                ("del link: 29.245 immagini", 6.5, 600, navy, "Outfit"),
                                                ("# Titolo  - punto", 6, 400, ink, "JetBrains Mono")],
    stroke=C["strad_line"])
box(RX, W - RX - 1, BOT, 36, C["white"], [("resta il link, le parole", 6.5, 600, navy, "Outfit"),
                                           ("nel testo alternativo", 6.5, 600, navy, "Outfit"),
                                           ("![Vendite 2024](…)", 6, 400, ink, "JetBrains Mono")],
    stroke=navy)

save(f, "fig_immagini")
