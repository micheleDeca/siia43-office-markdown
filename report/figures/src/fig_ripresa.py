"""Figura: gli stati di un file nel registro, e cosa succede quando la pipeline si ferma."""
from collab_fig import Fig, C, save

TW = 455
W, H = TW, 150
f = Fig(W, H)
lab = dict(size=6.5, weight=600, family="Outfit")
S = {"da fare": (40, 70), "in corso": (200, 70), "fatto": (370, 70),
     "fallito": (200, 128), "quarantena": (370, 128)}

def state(name, fill, color, stroke=None):
    x, y = S[name]
    f.rect(x - 34, y - 10, 68, 20, fill, 10, stroke, 1.0 if stroke else None)
    f.text(x, y + 2.6, name, 7, 600, color, "Outfit", anchor="middle")

state("da fare", C["surface"], C["navy"])
state("in corso", C["navy"], C["white"])
state("fatto", C["teal"], C["white"])
state("fallito", C["surface"], C["navy"])
state("quarantena", C["white"], C["purple"], C["purple"])

def arrow_label(x, y, text, color=C["navy"], anchor="middle", size=6):
    f.text(x, y, text, size, 400, color, anchor=anchor)

# percorso normale
f.arrow(75, 70, 165, 70, C["navy"], 1.0, 3.6)
arrow_label(120, 64, "un worker lo prende")
f.arrow(235, 70, 335, 70, C["navy"], 1.0, 3.6)
arrow_label(285, 64, "Markdown scritto")

# interruzioni: in corso torna da fare (arco sopra)
f.poly([(200, 59), (200, 26), (40, 26)], C["strad_line"], 1.0, dash="3 2")
f.arrow(40, 26, 40, 59, C["strad_line"], 1.0, 3.6)
f.text(120, 14, "Ctrl-C: il file si rilascia", 6.5, 600, C["strad_line"], "Outfit", anchor="middle")
f.text(120, 22, "kill -9: alla ripresa torna in coda, +1 interruzione", 6, 400, C["dark"], anchor="middle")

# errori
f.arrow(200, 81, 200, 117, C["navy"], 1.0, 3.6)
arrow_label(204, 102, "errore", anchor="start")
f.poly([(166, 128), (40, 128)], C["teal"], 1.0, dash="3 2")
f.arrow(40, 128, 40, 81, C["teal"], 1.0, 3.6)
f.text(103, 140, "riprova, fino al massimo di tentativi", 6, 400, C["teal"], anchor="middle")
f.arrow(235, 128, 335, 128, C["purple"], 1.0, 3.6)
arrow_label(285, 141, "tentativi o interruzioni finiti", C["purple"])
f.line(226, 80, 343, 117, C["purple"], 1.0, "3 2")
arrow_label(300, 92, "cifrato o illeggibile", C["purple"], "start")

# seconda passata
f.text(370, 46, "rilanciare lo stesso", 6, 400, C["dark"], anchor="middle")
f.text(370, 54, "comando lo salta", 6, 400, C["dark"], anchor="middle")

save(f, "fig_ripresa")
