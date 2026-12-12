"""Genera i documenti di prova con le strutture difficili per i convertitori.

Contenuto identico a ../make_samples.py, tranne l'elenco annidato (vedi bullet_list);
in piu' crea con LibreOffice le versioni OpenDocument e legacy (prima fatte a mano) e
ricalcola le formule del foglio, cosi' nel file .xlsx ci sono i valori in cache.

Uso:  python make_samples.py [cartella_output]   (default: ./samples)
"""
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from openpyxl import Workbook
from openpyxl.styles import Font
from pptx import Presentation
from pptx.util import Inches

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent / "samples").resolve()
OUT.mkdir(parents=True, exist_ok=True)


# ---------- DOCX ----------
def bullet_list(doc, items, num_id=100):
    """Aggiunge un elenco puntato multilivello vero: items = [(testo, livello), ...].

    Lo stile "List Bullet 2" di python-docx non basta: crea un secondo elenco, separato
    e di primo livello, solo piu' rientrato. L'annidamento in Word sta in w:ilvl.
    """
    levels = "".join(
        f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="bullet"/>'
        f'<w:lvlText w:val="{"•◦"[i % 2]}"/><w:lvlJc w:val="left"/>'
        f'<w:pPr><w:ind w:left="{720 * (i + 1)}" w:hanging="360"/></w:pPr></w:lvl>'
        for i in range(9))
    numbering = doc.part.numbering_part.element
    # nello schema tutti gli abstractNum stanno prima dei num
    numbering.insert(0, parse_xml(
        f'<w:abstractNum {nsdecls("w")} w:abstractNumId="{num_id}">'
        f'<w:multiLevelType w:val="hybridMultilevel"/>{levels}</w:abstractNum>'))
    numbering.append(parse_xml(
        f'<w:num {nsdecls("w")} w:numId="{num_id}"><w:abstractNumId w:val="{num_id}"/></w:num>'))
    for text, level in items:
        num_pr = doc.add_paragraph(text, style="List Paragraph")._p.get_or_add_pPr().get_or_add_numPr()
        num_pr.get_or_add_ilvl().val = level
        num_pr.get_or_add_numId().val = num_id


d = Document()
d.add_heading("Relazione trimestrale", level=0)
d.add_heading("1. Introduzione", level=1)
p = d.add_paragraph("Testo con ")
p.add_run("grassetto").bold = True
p.add_run(", ")
p.add_run("corsivo").italic = True
p.add_run(" e una parola normale.")
d.add_heading("1.1 Obiettivi", level=2)
bullet_list(d, [("Primo punto", 0), ("Sottopunto annidato", 1), ("Secondo punto", 0)])
d.add_paragraph("Passo uno", style="List Number")
d.add_paragraph("Passo due", style="List Number")
d.add_heading("2. Dati", level=1)
t = d.add_table(rows=4, cols=4)
t.style = "Table Grid"
hdr = t.rows[0].cells
hdr[0].text = "Regione"
a = hdr[1].merge(hdr[2])  # header unito orizzontalmente
a.text = "Q1"
hdr[3].text = "Totale"
sub = t.rows[1].cells
sub[1].text = "Gen"
sub[2].text = "Feb"
v = t.cell(0, 0).merge(t.cell(1, 0))  # header unito verticalmente
v.text = "Regione"
v2 = t.cell(0, 3).merge(t.cell(1, 3))
v2.text = "Totale"
for r, (reg, g, f) in enumerate([("Puglia", 10, 12), ("Lazio", 7, 9)], start=2):
    c = t.rows[r].cells
    c[0].text, c[1].text, c[2].text, c[3].text = reg, str(g), str(f), str(g + f)
d.add_paragraph("Nota: la tabella ha intestazioni unite su due righe.")
d.save(OUT / "documento.docx")

# ---------- XLSX ----------
wb = Workbook()
ws = wb.active
ws.title = "Vendite"
ws["A1"] = "Vendite 2026 per regione"
ws["A1"].font = Font(bold=True, size=14)
ws.merge_cells("A1:E1")
ws["A2"], ws["B2"], ws["D2"], ws["E2"] = "Regione", "Q1", "Q2", "Totale"
ws.merge_cells("B2:C2")
ws.merge_cells("A2:A3")
ws.merge_cells("E2:E3")
ws["B3"], ws["C3"], ws["D3"] = "Gen", "Feb", "Apr"
rows = [("Puglia", 10, 12, 15), ("Lazio", 7, 9, 11), ("Veneto", 5, 6, 8)]
for i, (reg, a1, b1, c1) in enumerate(rows, start=4):
    ws.cell(i, 1, reg)
    ws.cell(i, 2, a1)
    ws.cell(i, 3, b1)
    ws.cell(i, 4, c1)
    ws.cell(i, 5, f"=SUM(B{i}:D{i})")  # formula: serve il valore in cache
ws2 = wb.create_sheet("Due tabelle")
ws2["A1"], ws2["B1"] = "Prodotto", "Prezzo"
ws2.append(["Mela", 1.2])
ws2.append(["Pera", 1.5])
ws2["E10"], ws2["F10"] = "Fornitore", "Città"  # seconda tabella staccata
ws2["E11"], ws2["F11"] = "Rossi", "Bari"
ws2["E12"], ws2["F12"] = "Bianchi", "Fasano"
ws3 = wb.create_sheet("Grande")
ws3.append([f"col_{j}" for j in range(10)])
random.seed(0)
for i in range(50_000):
    ws3.append([i] + [round(random.random() * 100, 2) for _ in range(9)])
wb.save(OUT / "foglio_openpyxl.xlsx")

# ---------- PPTX ----------
prs = Presentation()
s = prs.slides.add_slide(prs.slide_layouts[1])
s.shapes.title.text = "Risultati del progetto"
body = s.placeholders[1].text_frame
body.text = "Punto principale"
para = body.add_paragraph()
para.text = "Dettaglio di secondo livello"
para.level = 1
s.notes_slide.notes_text_frame.text = "Note del relatore: ricordare i numeri."
s2 = prs.slides.add_slide(prs.slide_layouts[5])
s2.shapes.title.text = "Tabella"
tbl = s2.shapes.add_table(3, 3, Inches(1), Inches(2), Inches(6), Inches(1.5)).table
for r, row in enumerate([["Regione", "Q1", "Q2"], ["Puglia", "10", "15"], ["Lazio", "7", "11"]]):
    for c, val in enumerate(row):
        tbl.cell(r, c).text = val
prs.save(OUT / "presentazione.pptx")


# ---------- Versioni OpenDocument e legacy via LibreOffice ----------
def soffice(src: Path, fmt: str, dst: Path) -> None:
    """Converte src nel formato fmt e lo salva come dst (profilo LibreOffice isolato)."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        cmd = ["soffice", f"-env:UserInstallation=file://{tmp}/profile", "--headless",
               "--convert-to", fmt, "--outdir", str(tmp / "out"), str(src)]
        subprocess.run(cmd, check=True, capture_output=True, timeout=600)
        (produced,) = (tmp / "out").iterdir()
        shutil.copyfile(produced, dst)  # solo il contenuto: dst puo' essere di un altro utente


# xlsx scritto da openpyxl non ha i valori delle formule: LibreOffice li ricalcola e li salva
soffice(OUT / "foglio_openpyxl.xlsx", "xlsx:Calc MS Excel 2007 XML", OUT / "foglio.xlsx")
(OUT / "foglio_openpyxl.xlsx").unlink()
for src, fmt, dst in [
    ("foglio.xlsx", "ods", "foglio.ods"),
    ("foglio.xlsx", "xls:MS Excel 97", "foglio.xls"),
    ("documento.docx", "odt", "documento.odt"),
    ("documento.docx", "doc:MS Word 97", "documento.doc"),
    ("presentazione.pptx", "odp", "presentazione.odp"),
    ("presentazione.pptx", "ppt:MS PowerPoint 97", "presentazione.ppt"),
]:
    soffice(OUT / src, fmt, OUT / dst)

for f in sorted(OUT.iterdir()):
    print(f"{f.name:22} {f.stat().st_size:>10,} B")
