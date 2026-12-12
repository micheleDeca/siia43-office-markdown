"""Genera documenti e presentazioni con il loro Markdown di riferimento, noto per costruzione.

Uso:  python -m siia43.eval.documents.synth CARTELLA [--documents 30] [--slides 15] [--seed 0]

Per ogni documento: il file Office moderno, le versioni OpenDocument e legacy fatte con
LibreOffice, e un .md con il risultato atteso. Non sostituisce i 60 documenti annotati a mano:
misura le strutture che conosciamo già, non le sorprese dei documenti veri.
"""
import argparse
import random
import tempfile
from pathlib import Path

from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from pptx import Presentation
from pptx.util import Inches

_WORDS = """analisi bilancio regione contratto fornitore qualità consegna magazzino ordine cliente servizio
progetto risorsa tempo costo margine previsione obiettivo riunione verbale decisione scadenza budget rete
laboratorio esame studente corso ricerca metodo risultato campione misura errore modello verifica città però
attività università perché così già""".split()
_SPECIAL = ["R&D", "a < b", "nome_file_lungo", "5 * 3", "art. 12", "50%", "C#", "[bozza]", "«virgolette»", "l'articolo", "x|y"]


def _escape(text: str) -> str:
    for char in "\\*_[]`":
        text = text.replace(char, "\\" + char)
    return text.replace("&", "&amp;").replace("<", "&lt;")


def _row(cells) -> str:
    return "| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |"


class _Text:
    def __init__(self, rng: random.Random):
        self.rng = rng

    def words(self, low: int, high: int, special: float = 0.15) -> str:
        rng = self.rng
        words = [rng.choice(_WORDS) for _ in range(rng.randint(low, high))]
        if len(words) > 2 and rng.random() < special:
            words[rng.randrange(1, len(words))] = rng.choice(_SPECIAL)
        return " ".join(words).capitalize()

    def value(self) -> str:
        return self.rng.choice([str(self.rng.randint(0, 9999)), f"{self.rng.random() * 100:.2f}".replace(".", ","),
                                self.words(1, 2, 0)])

    def items(self, max_depth: int) -> list[tuple[int, str]]:
        """Voci di elenco (livello, testo): si scende di un livello alla volta."""
        out, level = [], 0
        for _ in range(self.rng.randint(3, 8)):
            out.append((level, self.words(2, 7)))
            level = min(self.rng.randint(0, level + 1), max_depth - 1)
        return out


# --- Word ---

class _Word:
    """Scrive insieme il .docx e il suo Markdown."""

    def __init__(self, rng: random.Random):
        self.rng, self.text = rng, _Text(rng)
        self.doc = Document()
        self.md: list[str] = []
        self.offset = 0
        self.next_list = 100

    def heading(self, level: int):
        text = self.text.words(2, 6)
        self.doc.add_heading(text, level)
        self.md.append("#" * (level + self.offset) + " " + _escape(text))

    def title(self):
        text = self.text.words(3, 6)
        self.doc.add_heading(text, 0)
        self.md.append("# " + _escape(text))
        self.offset = 1

    def paragraph(self):
        p, md = self.doc.add_paragraph(), []
        for i in range(self.rng.randint(1, 4)):
            text = self.text.words(4, 20)
            style = self.rng.choice(["", "", "bold", "italic"])
            run = p.add_run(text)
            mark = {"": "", "bold": "**", "italic": "*"}[style]
            if style:
                setattr(run, style, True)
            md.append(f"{mark}{_escape(text)}{mark}")
            p.add_run(". ")
        self.md.append(". ".join(md) + ".")

    def list(self):
        ordered, num_id = self.rng.random() < 0.4, self.next_list
        self.next_list += 1
        levels = "".join(
            f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="{"decimal" if ordered else "bullet"}"/>'
            f'<w:lvlText w:val="{f"%{i + 1}." if ordered else "•"}"/><w:lvlJc w:val="left"/>'
            f'<w:pPr><w:ind w:left="{720 * (i + 1)}" w:hanging="360"/></w:pPr></w:lvl>' for i in range(9))
        numbering = self.doc.part.numbering_part.element
        numbering.insert(0, parse_xml(
            f'<w:abstractNum {nsdecls("w")} w:abstractNumId="{num_id}"><w:multiLevelType w:val="multilevel"/>'
            f'{levels}</w:abstractNum>'))
        numbering.append(parse_xml(
            f'<w:num {nsdecls("w")} w:numId="{num_id}"><w:abstractNumId w:val="{num_id}"/></w:num>'))
        lines = []
        for level, text in self.text.items(3):
            p = self.doc.add_paragraph(text, style="List Paragraph")
            num = p._p.get_or_add_pPr().get_or_add_numPr()
            num.get_or_add_ilvl().val, num.get_or_add_numId().val = level, num_id
            lines.append("    " * level + ("1. " if ordered else "- ") + _escape(text))
        self.md.append("\n".join(lines))
        self.paragraph()             # due elenchi attaccati sarebbero ambigui

    def table(self):
        kind = self.rng.choice(["plain", "plain", "grouped", "titled", "merged_rows", "paragraphs"])
        n_rows, text = self.rng.randint(2, 7), self.text
        if kind == "grouped":
            groups = [(text.words(1, 1, 0), [text.words(1, 2, 0) for _ in range(self.rng.randint(2, 3))])
                      for _ in range(self.rng.randint(1, 2))]
            header = [text.words(1, 1, 0)] + [f"{g} · {s}" for g, subs in groups for s in subs] + ["Totale"]
            t = self._new_table(n_rows + 2, len(header))
            for col, name in ((0, header[0]), (len(header) - 1, "Totale")):
                t.cell(0, col).merge(t.cell(1, col)).text = name
            col = 1
            for name, subs in groups:
                t.cell(0, col).merge(t.cell(0, col + len(subs) - 1)).text = name
                for s in subs:
                    t.cell(1, col).text = s
                    col += 1
            first = 2
        else:
            header = [text.words(1, 2, 0) for _ in range(self.rng.randint(2, 5))]
            first = 2 if kind == "titled" else 1
            t = self._new_table(n_rows + first, len(header))
            if kind == "titled":
                title = text.words(2, 5, 0)
                t.cell(0, 0).merge(t.cell(0, len(header) - 1)).text = title
                self.md.append(f"**{title}**")
            for c, name in enumerate(header):
                t.cell(first - 1, c).text = name
        rows = [[text.value() for _ in header] for _ in range(n_rows)]
        if kind == "merged_rows":
            last = self.rng.randint(1, n_rows - 1)
            for r in range(last + 1):
                rows[r][0] = rows[0][0]
            t.cell(first, 0).merge(t.cell(first + last, 0)).text = rows[0][0]
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                if kind == "merged_rows" and c == 0 and r <= last:
                    continue
                cell = t.cell(first + r, c)
                cell.text = value
                if kind == "paragraphs" and self.rng.random() < 0.3:
                    second = text.words(1, 3, 0)
                    cell.add_paragraph(second)
                    row[c] = f"{value}<br>{second}"
        self.md.append("\n".join([_row(header), "|" + " --- |" * len(header), *map(_row, rows)]))
        self.paragraph()

    def _new_table(self, rows: int, cols: int):
        t = self.doc.add_table(rows, cols)
        t.style = "Table Grid"
        return t


def make_document(path: Path, rng: random.Random) -> str:
    w = _Word(rng)
    if rng.random() < 0.7:
        w.title()
    for _ in range(rng.randint(2, 4)):
        w.heading(1)
        w.paragraph()
        for _ in range(rng.randint(1, 4)):
            rng.choice([w.paragraph, w.list, w.table, lambda: w.heading(2) or w.paragraph()])()
    w.doc.save(path)
    return "\n\n".join(w.md) + "\n"


# --- PowerPoint ---

def make_slides(path: Path, rng: random.Random) -> str:
    text, deck, md = _Text(rng), Presentation(), []
    for n in range(1, rng.randint(3, 10)):
        with_table = rng.random() < 0.3
        slide = deck.slides.add_slide(deck.slide_layouts[5 if with_table else 1])
        title = text.words(2, 6)
        slide.shapes.title.text = title
        md += [f"<!-- slide {n} -->", "# " + _escape(title)]
        if with_table:
            rows = [[text.value() for _ in range(3)] for _ in range(rng.randint(3, 6))]
            table = slide.shapes.add_table(len(rows), 3, Inches(1), Inches(2), Inches(6), Inches(2)).table
            for r, row in enumerate(rows):
                for c, value in enumerate(row):
                    table.cell(r, c).text = value
            md.append("\n".join([_row(rows[0]), "| --- | --- | --- |", *map(_row, rows[1:])]))
        else:
            frame, lines = slide.placeholders[1].text_frame, []
            for i, (level, item) in enumerate(text.items(3)):
                p = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
                p.text, p.level = item, level
                lines.append("    " * level + "- " + _escape(item))
            md.append("\n".join(lines))
        if rng.random() < 0.5:
            note = text.words(5, 20)
            slide.notes_slide.notes_text_frame.text = note
            md.append("> **Note:** " + _escape(note))
    deck.save(path)
    return "\n\n".join(md) + "\n"


def generate(out: Path, documents: int, slides: int, seed: int) -> None:
    from siia43.pipeline.libreoffice import Office
    out.mkdir(parents=True, exist_ok=True)
    made = []
    for prefix, n, make, kinds in (("doc", documents, make_document, ("docx", "odt", "doc")),
                                   ("pres", slides, make_slides, ("pptx", "odp", "ppt"))):
        for i in range(n):
            path = out / f"{prefix}{i:03}.{kinds[0]}"
            path.with_suffix(".md").write_text(make(path, random.Random(f"{seed}-{prefix}-{i}")), encoding="utf-8")
            made.append((path, kinds[1:]))
    with tempfile.TemporaryDirectory() as profile:
        office = Office(Path(profile))
        try:
            for path, kinds in made:
                for kind in kinds:
                    office.convert(path, path.with_suffix(f".{kind}"), kind)
        finally:
            office.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path)
    ap.add_argument("--documents", type=int, default=30)
    ap.add_argument("--slides", type=int, default=15)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    generate(args.out, args.documents, args.slides, args.seed)
    print(f"{args.documents} documenti e {args.slides} presentazioni, ognuno in tre formati, in {args.out}")
