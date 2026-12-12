"""Strumenti per scrivere i riferimenti dei fogli reali a partire dalle celle originali.

    python -m siia43.eval.sheets.annotate show FILE [--sheet NOME] [--width 14]
    python -m siia43.eval.sheets.annotate render CARTELLA [--only reale001.xlsx,...]

show stampa la struttura grezza del foglio, senza nessuna delle regole del convertitore: per
ogni riga il tipo di ogni cella (s testo, n numero, d data, b vero/falso, . vuota), i testi, le
celle unite. Le righe consecutive con lo stesso schema e senza testi nuovi si riassumono in una.

render legge CARTELLA/annotazioni.yaml, dove per ogni foglio sono scritte le decisioni
(dove sta ogni tabella, quante righe d'intestazione ha, cosa è titolo e cosa è nota), e scrive
CARTELLA/NOME.md. I valori li prende dalle celle; le decisioni sono solo quelle del file yaml.

Formato di annotazioni.yaml:

    reale002.xlsx:
      Sheet1:
        - text: A1:C2                   # righe di testo (titoli o note non legati a una tabella)
        - table: A4:I32                 # rettangolo della tabella, intestazione compresa
          header: 1                     # righe d'intestazione (0 = nessuna: colonne A, B, C...)
          title: A3                     # facoltativo: celle (o intervalli) del titolo, in grassetto
          exclude: [B4:C4]              # facoltativo: celle dentro il rettangolo che non sono tabella (note)
          names: {B: "Gas Daily · Mid 13", D: "=D3:D4"}   # facoltativo: nome deciso a mano, o preso da celle
          drop: [A9:T9]                 # facoltativo: celle da togliere (righe di trattini)
          spread: [2]                   # facoltativo: in quella riga d'intestazione un'etichetta copre le celle vuote a destra
      "*": []                           # tutti gli altri fogli: vuoti
    reale027.xlsx:
      "MARCH(*)":                       # stessa struttura per tutti i fogli con questo schema di nome
        - table: A1:J53
          header: 1

Nel corpo di una tabella le celle unite ripetono il loro valore; nell'intestazione i nomi su
più righe si compongono con " · ". Le colonne del rettangolo senza nessun valore si saltano. Il
corpo si ferma a 200 righe (la guida lo permette: le metriche contano le righe presenti).
"""
import argparse
import fnmatch
import re
import sys
from pathlib import Path

import yaml

from siia43.converters.sheets.reader import Sheet, read_workbook
from siia43.converters.sheets.values import a1, column_letter, fmt, kind_of

SEPARATOR = " · "
MAX_BODY = 200
_REF = re.compile(r"([A-Za-z]{1,3})(\d+)")


def parse_ref(ref: str) -> tuple[int, int]:
    m = _REF.fullmatch(ref.strip().replace("$", ""))
    if not m:
        raise ValueError(f"cella non valida: {ref}")
    col = 0
    for ch in m.group(1).upper():
        col = col * 26 + ord(ch) - 64
    return int(m.group(2)) - 1, col - 1


def parse_range(text: str) -> tuple[int, int, int, int]:
    first, _, last = text.partition(":")
    r0, c0 = parse_ref(first)
    r1, c1 = parse_ref(last) if last else (r0, c0)
    return min(r0, r1), min(c0, c1), max(r0, r1), max(c0, c1)


class Cells:
    """Il foglio in coordinate assolute, con le celle unite."""

    def __init__(self, sheet: Sheet):
        self.sheet = sheet
        self.values: dict[tuple[int, int], object] = {}
        for i, row in enumerate(sheet.rows):
            for j, v in enumerate(row):
                if isinstance(v, str) and not v.strip():
                    continue                    # solo spazi: a vederla è vuota
                if v != "" and v is not None:
                    self.values[(sheet.top + i, sheet.left + j)] = v
        self.owner: dict[tuple[int, int], tuple[int, int]] = {}
        self.merges = sheet.merges
        for r0, c0, r1, c1 in sheet.merges:
            if (r1 - r0 + 1) * (c1 - c0 + 1) > 200_000:
                continue
            for r in range(r0, r1 + 1):
                for c in range(c0, c1 + 1):
                    if (r, c) != (r0, c0):
                        self.owner[(r, c)] = (r0, c0)

    def raw(self, r: int, c: int):
        return self.values.get((r, c), "")

    def value(self, r: int, c: int):
        v = self.raw(r, c)
        if v == "" and (r, c) in self.owner:
            return self.raw(*self.owner[(r, c)])
        return v


# --- show ---

def show(path: Path, only: str | None, width: int) -> None:
    for sheet in read_workbook(path).sheets:
        if only and not fnmatch.fnmatch(sheet.name, only):
            continue
        head = f"=== {sheet.name!r}" + (" [nascosto]" if sheet.hidden else "") + (f" [{sheet.other}]" if sheet.other else "")
        if not sheet.rows:
            print(head, "vuoto")
            continue
        cells = Cells(sheet)
        rows = sorted({r for r, _ in cells.values})
        cols = sorted({c for _, c in cells.values})
        print(head, f"righe {rows[0] + 1}-{rows[-1] + 1}, colonne {column_letter(cols[0])}-{column_letter(cols[-1])}, "
                    f"{len(cells.values)} celle, {len(sheet.merges)} unite")
        if sheet.merges:
            shown = ", ".join(f"{a1(r0, c0)}:{a1(r1, c1)}" for r0, c0, r1, c1 in sheet.merges[:40])
            print("  unite:", shown + (" ..." if len(sheet.merges) > 40 else ""))
        previous, run_start, run_count = None, None, 0

        def flush():
            if run_count > 1:
                print(f"  ... altre {run_count - 1} righe uguali fino a {run_start + run_count}")

        for r in range(rows[0], rows[-1] + 1):
            row_cols = [c for c in cols if (r, c) in cells.values]
            if not row_cols:
                mask = None
            else:
                mask = tuple((c, kind_of(cells.raw(r, c))) for c in row_cols)
            texts = [(c, fmt(cells.raw(r, c))) for c in row_cols if isinstance(cells.raw(r, c), str)]
            signature = (tuple((c, k) for c, k in mask) if mask else None,
                         tuple(t for t in texts) if len(texts) > 2 and len(set(t for _, t in texts)) > 0 else None)
            same_shape = mask is not None and previous is not None and previous[0] == signature[0]
            repetitive = same_shape and (not texts or len(texts) <= 2)
            if repetitive:
                run_count += 1
                continue
            flush()
            run_start, run_count = r, 1
            previous = signature
            if mask is None:
                print(f"  {r + 1:>5}  (vuota)")
                previous = None
                continue
            parts = []
            for c in row_cols:
                v = cells.raw(r, c)
                k = kind_of(v)
                if k == "s":
                    parts.append(f"{column_letter(c)}={fmt(v)[:width]!r}")
                else:
                    parts.append(f"{column_letter(c)}:{k}" + (f"={fmt(v)[:10]}" if k in ("d",) or len(parts) < 3 else ""))
            print(f"  {r + 1:>5}  " + " ".join(parts))
        flush()


# --- render ---

def _cell_text(value) -> str:
    text = fmt(value).replace("|", "\\|")
    return re.sub(r"\s*[\r\n]+\s*", "<br>", text)


def _text_lines(cells: Cells, spec: str) -> list[str]:
    lines = []
    for part in spec.split(","):
        r0, c0, r1, c1 = parse_range(part)
        for r in range(r0, r1 + 1):
            words = [fmt(cells.raw(r, c)) for c in range(c0, c1 + 1) if cells.raw(r, c) != ""]
            if words:
                lines.append(" ".join(words))
    return lines


def _table(cells: Cells, item: dict) -> str:
    r0, c0, r1, c1 = parse_range(item["table"])
    for part in item.get("drop", []):                # celle da togliere del tutto (righe di trattini)
        e0, f0, e1, f1 = parse_range(part)
        for r in range(e0, e1 + 1):
            for c in range(f0, f1 + 1):
                cells.values.pop((r, c), None)
    excluded = []
    for part in item.get("exclude", []):
        e0, f0, e1, f1 = parse_range(part)
        for r in range(e0, e1 + 1):
            words = [fmt(cells.values.pop((r, c))) for c in range(f0, f1 + 1) if (r, c) in cells.values]
            if words:
                excluded.append(" ".join(words))
    header = int(item.get("header", 1))
    skip = {parse_ref(f"{c}1")[1] for c in item.get("skip_cols", [])}
    used = [c for c in range(c0, c1 + 1) if c not in skip and
            any(cells.value(r, c) != "" for r in range(r0, r1 + 1))]
    grid = [[fmt(cells.value(r, c)) for c in used] for r in range(r0, r0 + header)]
    for k in item.get("spread", []):                 # riga d'intestazione k: un'etichetta vale anche per
        row = grid[k - 1]                            # le celle vuote alla sua destra, nello stesso gruppo
        for j in range(1, len(row)):
            if not row[j] and row[j - 1] and all(g[j] == g[j - 1] for g in grid[:k - 1]):
                row[j] = row[j - 1]
    names = []
    for j, c in enumerate(used):
        if header == 0:
            names.append(column_letter(c))
            continue
        parts: list[str] = []
        for g in grid:
            text = g[j]
            if text and (not parts or parts[-1] != text):
                parts.append(text)
        names.append(SEPARATOR.join(parts) or column_letter(c))
    for letter, name in (item.get("names") or {}).items():       # nomi decisi a mano, dove il foglio non li dice
        c = parse_ref(f"{letter}1")[1]
        if isinstance(name, str) and name.startswith("="):  # "=D3:D4": i testi di quelle celle
            name = SEPARATOR.join(_text_lines(cells, name[1:]))
        if c in used:
            names[used.index(c)] = name
    seen: dict[str, int] = {}
    unique = []
    for n in names:
        seen[n] = seen.get(n, 0) + 1
        unique.append(n if seen[n] == 1 else f"{n} ({seen[n]})")
    body = [r for r in range(r0 + header, r1 + 1) if any(cells.value(r, c) != "" for c in used)]
    body = body[:MAX_BODY]
    lines = ["| " + " | ".join(_cell_text(n) for n in unique) + " |", "|" + " --- |" * len(used)]
    for r in body:
        lines.append("| " + " | ".join(_cell_text(cells.value(r, c)) for c in used) + " |")
    out = [_cell_text(line) for line in excluded]
    if item.get("title"):
        title = " — ".join(_text_lines(cells, item["title"]))
        out.append(f"**{_cell_text(title)}**")
    out.append("\n".join(lines))
    return "\n\n".join(out)


def _spec_for(specs: dict, name: str):
    if name in specs:
        return specs[name]
    for pattern, spec in specs.items():
        if pattern != "*" and fnmatch.fnmatchcase(name, pattern):
            return spec
    return specs.get("*")


def render_file(path: Path, specs: dict) -> str:
    out = []
    for sheet in read_workbook(path).sheets:
        out.append(f"## {re.sub(r'\s+', ' ', sheet.name).strip()}")
        if sheet.hidden:
            out.append("_Foglio nascosto._")
        if sheet.other:
            out.append(f"_Foglio {sheet.other}: nessuna cella di dati._")
            continue
        spec = _spec_for(specs, sheet.name)
        if spec is None:
            if sheet.rows:
                raise ValueError(f"{path.name}: manca l'annotazione del foglio {sheet.name!r}")
            spec = []
        if not spec:
            if sheet.rows:
                raise ValueError(f"{path.name}: il foglio {sheet.name!r} ha celle ma è annotato vuoto")
            out.append("_Foglio vuoto._")
            continue
        cells = Cells(sheet)
        for item in spec:
            if "text" in item:
                out.extend(_cell_text(line) for line in _text_lines(cells, item["text"]))
            else:
                out.append(_table(cells, item))
    return "\n\n".join(out) + "\n"


def render(folder: Path, only: set[str] | None) -> None:
    specs = yaml.safe_load((folder / "annotazioni.yaml").read_text(encoding="utf-8")) or {}
    for name, sheets in specs.items():
        if only and name not in only:
            continue
        path = folder / name
        path.with_suffix(".md").write_text(render_file(path, sheets or {}), encoding="utf-8")
        print("scritto", path.with_suffix(".md").name)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("show")
    s.add_argument("file", type=Path)
    s.add_argument("--sheet")
    s.add_argument("--width", type=int, default=14)
    r = sub.add_parser("render")
    r.add_argument("folder", type=Path)
    r.add_argument("--only")
    args = p.parse_args()
    if args.command == "show":
        show(args.file, args.sheet, args.width)
    else:
        render(args.folder, set(args.only.split(",")) if args.only else None)


if __name__ == "__main__":
    sys.exit(main())
