"""COLLAB figure kit: palette, the deck's visual vocabulary, vector PDF + PNG export.

Diagrams: f = Fig(w_pt, h_pt); draw with the helpers (units are PostScript points);
          save(f, "name") -> name.pdf (vector, fonts embedded) and name.png (preview).
Charts from data: use_mpl(); then plain matplotlib; fig.savefig("name.pdf").
Fonts: static TTFs of Outfit, Manrope, JetBrains Mono in $COLLAB_FONTS (default ../fonts).
Chromium: $COLLAB_CHROME, if set, is the browser binary used for the export.
Language: COLLAB_LANG=en translates every label with the table in en.py and writes <name>_en.*; strings
          missing from the table are listed in $COLLAB_MISSING (default .missing_en.txt).
"""
import math
import os
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
FONTS = Path(os.environ.get("COLLAB_FONTS", HERE.parent / "fonts")).resolve()
OUT = Path(os.environ.get("COLLAB_OUT", HERE.parent))
LANG = os.environ.get("COLLAB_LANG", "it")


def tr(s):
    """The label in the figure's language: Italian as written, English from en.py."""
    if LANG == "it" or not isinstance(s, str):
        return s
    if not any(ch.isalpha() for ch in s):
        return s.translate({ord(","): ".", ord("."): ","})   # 0,54 -> 0.54; 105.348 -> 105,348
    from en import EN
    if s in EN:
        return EN[s]
    with open(os.environ.get("COLLAB_MISSING", HERE / ".missing_en.txt"), "a", encoding="utf-8") as out:
        out.write(repr(s) + "\n")
    return s


def suffixed(name: str) -> str:
    """fig_x -> fig_x_en in English; also for paths like ../fig_x.pdf."""
    if LANG == "it":
        return name
    p = Path(name)
    return str(p.with_name(p.stem + f"_{LANG}" + p.suffix))

C = {
    "navy": "#143d59", "amber": "#f4b41c", "teal": "#0f7d82", "purple": "#7e3a73",
    "surface": "#e8f0f6", "blue": "#5a8fb5", "wait": "#cbdce8", "tail": "#9cbbd1",
    "clean": "#d5dee5", "grey": "#55636d", "dark": "#3d4c57", "rule": "#c6cfd5",
    "strad_fill": "#fdeec4", "strad_line": "#d0940f", "hit": "#fde3a0", "ink": "#0e1a24",
    "white": "#ffffff",
}
CLASS = {"Step": C["amber"], "Broken correlation": C["teal"], "Slow drift": C["purple"]}
COL1, COL2 = 252, 516  # IEEE one column / two columns in pt; check \columnwidth of the template

FONT_FILES = {
    ("Outfit", 400): "Outfit_400Regular.ttf", ("Outfit", 600): "Outfit_600SemiBold.ttf",
    ("Outfit", 700): "Outfit_700Bold.ttf", ("Manrope", 400): "Manrope_400Regular.ttf",
    ("Manrope", 600): "Manrope_600SemiBold.ttf", ("Manrope", 700): "Manrope_700Bold.ttf",
    ("JetBrains Mono", 400): "JetBrainsMono_400Regular.ttf",
}


def _a(**kw):
    out = []
    for k, v in kw.items():
        if v is None:
            continue
        out.append(f'{k.rstrip("_").replace("_", "-")}="{v}"')
    return " ".join(out)


class Fig:
    """An SVG canvas measured in points."""

    def __init__(self, w, h):
        self.w, self.h, self.parts, self._id = w, h, [], 0

    def uid(self, p="c"):
        self._id += 1
        return f"{p}{self._id}"

    def add(self, s):
        self.parts.append(s)
        return self

    def rect(self, x, y, w, h, fill, r=0, stroke=None, sw=None, dash=None, opacity=None):
        return self.add(f"<rect {_a(x=x, y=y, width=w, height=h, rx=r, fill=fill, stroke=stroke, stroke_width=sw, stroke_dasharray=dash, fill_opacity=opacity)}/>")

    def line(self, x1, y1, x2, y2, color=C["navy"], sw=1.0, dash=None, cap="round"):
        return self.add(f"<line {_a(x1=x1, y1=y1, x2=x2, y2=y2, stroke=color, stroke_width=sw, stroke_dasharray=dash, stroke_linecap=cap)}/>")

    def poly(self, pts, color=C["navy"], sw=1.2, fill="none", dash=None):
        p = " ".join(f"{x:.2f},{y:.2f}" for x, y in pts)
        return self.add(f"<polyline {_a(points=p, fill=fill, stroke=color, stroke_width=sw, stroke_linejoin='round', stroke_dasharray=dash)}/>")

    def circle(self, cx, cy, r, fill, stroke=None, sw=None):
        return self.add(f"<circle {_a(cx=cx, cy=cy, r=r, fill=fill, stroke=stroke, stroke_width=sw)}/>")

    def text(self, x, y, s, size=7, weight=400, color=C["ink"], family="Manrope", anchor="start", italic=False):
        """y is the baseline. Keep size >= 6 pt at print size."""
        st = "font-style:italic;" if italic else ""
        s = tr(s)
        return self.add(f'<text x="{x}" y="{y}" font-family="{family}" font-size="{size}" font-weight="{weight}" '
                        f'fill="{color}" text-anchor="{anchor}" style="{st}">{escape(s)}</text>')

    def arrow(self, x1, y1, x2, y2, color=C["navy"], sw=1.0, head=4.0):
        a = math.atan2(y2 - y1, x2 - x1)
        bx, by = x2 - head * math.cos(a), y2 - head * math.sin(a)
        self.line(x1, y1, bx, by, color, sw)
        l = (bx - head * 0.55 * math.sin(a), by + head * 0.55 * math.cos(a))
        r = (bx + head * 0.55 * math.sin(a), by - head * 0.55 * math.cos(a))
        return self.add(f'<polygon points="{x2},{y2} {l[0]:.2f},{l[1]:.2f} {r[0]:.2f},{r[1]:.2f}" fill="{color}"/>')

    def svg(self):
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}pt" height="{self.h}pt" '
                f'viewBox="0 0 {self.w} {self.h}">' + "".join(self.parts) + "</svg>")


# ---------- the deck's vocabulary ----------

def runbar(f, x, y, w, h, wait, fault, labels=("wait", "fault", "tail"), size=6.5):
    """A run: wait (light), fault (amber), tail (blue-grey). wait/fault are widths in pt."""
    cid = f.uid("rb")
    f.add(f'<defs><clipPath id="{cid}"><rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{h/2}"/></clipPath></defs>'
          f'<g clip-path="url(#{cid})">'
          f'<rect x="{x}" y="{y}" width="{wait}" height="{h}" fill="{C["wait"]}"/>'
          f'<rect x="{x+wait}" y="{y}" width="{fault}" height="{h}" fill="{C["amber"]}"/>'
          f'<rect x="{x+wait+fault}" y="{y}" width="{w-wait-fault}" height="{h}" fill="{C["tail"]}"/></g>')
    if labels:
        base = y + h / 2 + size * 0.36
        for x0, t in zip((x, x + wait, x + wait + fault), labels):
            f.text(x0 + 4, base, t, size, 600, C["navy"], "Outfit")


def windows(f, x, y, w, h, n, fault=(), straddle=(), gap=1.2):
    """n ten-second windows; indices in `fault` amber, in `straddle` dashed, others clean grey."""
    cw = (w - gap * (n - 1)) / n
    for i in range(n):
        xx = x + i * (cw + gap)
        if i in straddle:
            f.rect(xx + 0.4, y + 0.4, cw - 0.8, h - 0.8, C["strad_fill"], 1.5, C["strad_line"], 0.8, "2 1.5")
        else:
            f.rect(xx, y, cw, h, C["amber"] if i in fault else C["clean"], 1.5)


def node(f, cx, cy, r, kind="plain"):
    """real = /move_group (amber, navy ring); dummy = our node (navy, amber ring);
    outside = process outside ROS (white square); plain = any other node."""
    if kind == "real":
        f.circle(cx, cy, r, C["amber"], C["navy"], r * 0.32)
    elif kind == "dummy":
        f.circle(cx, cy, r, C["navy"], C["amber"], r * 0.32)
    elif kind == "outside":
        f.rect(cx - r, cy - r, 2 * r, 2 * r, C["white"], r * 0.3, C["navy"], r * 0.3)
    else:
        f.circle(cx, cy, r, C["tail"])


def twins(f, cx, cy, r=3.2, color=C["teal"]):
    """Two rings: same fault on the dummy node and on /move_group, same random draws."""
    for dx in (-r * 0.6, r * 0.6):
        f.circle(cx + dx, cy, r, "none", color, r * 0.35)


def boot(f, x, y, s, role="train"):
    """One boot as a square. judged amber, train navy, select light blue, sealed white with navy border."""
    fill = {"judged": C["amber"], "train": C["navy"], "select": C["blue"], "unused": C["surface"]}.get(role)
    if role == "sealed":
        f.rect(x + 0.4, y + 0.4, s - 0.8, s - 0.8, C["white"], s * 0.2, C["navy"], 0.8)
    else:
        f.rect(x, y, s, s, fill, s * 0.2)


def bell(f, cx, cy, s=8, color=C["navy"], rings=True):
    """Alarm bell glyph, about s pt tall, centred on (cx, cy)."""
    k = s / 10
    p = (f"M{cx-4*k:.2f},{cy+2*k:.2f} C{cx-4*k:.2f},{cy-3.5*k:.2f} {cx-2.4*k:.2f},{cy-5*k:.2f} {cx:.2f},{cy-5*k:.2f} "
         f"C{cx+2.4*k:.2f},{cy-5*k:.2f} {cx+4*k:.2f},{cy-3.5*k:.2f} {cx+4*k:.2f},{cy+2*k:.2f} "
         f"L{cx+5*k:.2f},{cy+3.4*k:.2f} L{cx-5*k:.2f},{cy+3.4*k:.2f} Z")
    f.add(f'<path d="{p}" fill="{color}"/>')
    f.circle(cx, cy + 4.6 * k, 1.1 * k, color)
    if rings:
        f.line(cx + 6.0 * k, cy - 2.4 * k, cx + 8.4 * k, cy - 3.6 * k, C["amber"], 0.9 * k)
        f.line(cx + 6.0 * k, cy + 0.6 * k, cx + 8.4 * k, cy + 1.8 * k, C["amber"], 0.9 * k)


# ---------- export ----------

def _page(f):
    faces = "".join(
        f"@font-face{{font-family:'{fam}';font-weight:{wt};src:url('file://{FONTS / fn}') format('truetype')}}"
        for (fam, wt), fn in FONT_FILES.items() if (FONTS / fn).exists())
    return (f"<!doctype html><html><head><meta charset='utf-8'><style>{faces}"
            f"@page{{size:{f.w}pt {f.h}pt;margin:0}}html,body{{margin:0;padding:0;background:#fff}}"
            f"svg{{display:block}}</style></head><body>{f.svg()}</body></html>")


def save(f, name, png_scale=4, out=None):
    """Write <name>.pdf (vector, fonts embedded), <name>.png and <name>.svg."""
    from playwright.sync_api import sync_playwright
    name = suffixed(name)
    out = Path(out or OUT).resolve()
    out.mkdir(parents=True, exist_ok=True)
    tmp = out / f".{name}.html"
    tmp.write_text(_page(f), encoding="utf-8")
    (out / f"{name}.svg").write_text(f.svg(), encoding="utf-8")
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=os.environ.get("COLLAB_CHROME") or None)
        pg = b.new_page(viewport={"width": math.ceil(f.w * 4 / 3), "height": math.ceil(f.h * 4 / 3)},
                        device_scale_factor=png_scale)
        pg.goto(tmp.as_uri())
        pg.evaluate("document.fonts.ready")
        pg.wait_for_timeout(200)
        pg.pdf(path=str(out / f"{name}.pdf"), width=f"{f.w / 72:.4f}in", height=f"{f.h / 72:.4f}in",
               print_background=True, page_ranges="1")
        pg.locator("svg").screenshot(path=str(out / f"{name}.png"))
        b.close()
    tmp.unlink()
    return out / f"{name}.pdf"


def use_mpl(size=7):
    """matplotlib in COLLAB style, for charts drawn from real data."""
    import matplotlib as mpl
    from matplotlib import font_manager
    if LANG != "it" and not getattr(mpl, "_collab_tr", False):
        import matplotlib.figure
        import matplotlib.text
        set_text, savefig = matplotlib.text.Text.set_text, matplotlib.figure.Figure.savefig
        matplotlib.text.Text.set_text = lambda self, s: set_text(self, tr(s) if isinstance(s, str) else s)
        matplotlib.figure.Figure.savefig = lambda self, fname, *a, **k: savefig(
            self, suffixed(fname) if isinstance(fname, str) else fname, *a, **k)
        mpl._collab_tr = True
    for fn in FONT_FILES.values():
        if (FONTS / fn).exists():
            font_manager.fontManager.addfont(str(FONTS / fn))
    mpl.rcParams.update({
        "font.family": "Manrope", "font.size": size, "axes.titlesize": size, "axes.labelsize": size,
        "xtick.labelsize": size - 1, "ytick.labelsize": size - 1, "legend.fontsize": size - 1,
        "axes.edgecolor": C["rule"], "axes.labelcolor": C["dark"], "xtick.color": C["grey"],
        "ytick.color": C["grey"], "axes.spines.top": False, "axes.spines.right": False,
        "axes.prop_cycle": mpl.cycler(color=[C["navy"], C["amber"], C["teal"], C["purple"], C["blue"]]),
        "lines.linewidth": 1.2, "legend.frameon": False, "pdf.fonttype": 42, "ps.fonttype": 42,
        "savefig.bbox": "tight", "savefig.pad_inches": 0.02, "figure.dpi": 150, "savefig.dpi": 300,
    })
