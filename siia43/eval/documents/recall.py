"""Sui .docx veri non c'è un Markdown di riferimento: il riferimento è l'XML del file stesso.

Uso:  python -m siia43.eval.documents.recall CARTELLA [--via odt] [--limit N] [--json FILE]

Dall'XML si legge quali titoli, voci di elenco, celle, link e note ci sono, e si conta quanti
arrivano nel Markdown dentro l'elemento giusto. Misura ciò che si perde, non ciò che si
aggiunge per errore: va letto insieme a bench.py.

Le tabelle di una sola cella e le righe di titolo non contano come celle: le rendiamo apposta
come testo. Con --via odt i documenti passano prima da LibreOffice: così si misurano i lettori
di .odt su documenti veri, con lo stesso riferimento.
"""
import argparse
import json
import logging
import re
import tempfile
import time
import warnings
import zipfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from statistics import mean, median

from lxml import etree

from siia43.eval.documents.metrics import parse

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_XML = etree.XMLParser(resolve_entities=False, huge_tree=True)
_SKIP = {_W + "del", _W + "moveFrom", _MC + "Fallback"}           # testo cancellato, o doppione
FIELDS = ("text", "boxes", "headings", "lists", "cells", "links", "notes")


def _key(text: str) -> str:
    return re.sub(r"[\W_]+", "", text).casefold()


def _walk(node):
    for child in node:
        if child.tag not in _SKIP:
            yield child
            yield from _walk(child)


def _own_text(p) -> str:
    """Testo del paragrafo, senza quello delle caselle di testo ancorate lì."""
    parts = []

    def visit(node):
        for child in node:
            if child.tag in _SKIP or child.tag == _W + "txbxContent":
                continue
            if child.tag == _W + "t":
                parts.append(child.text or "")
            elif child.tag in (_W + "tab", _W + "br"):
                parts.append(" ")
            visit(child)
    visit(p)
    return "".join(parts).strip()


def _styles(z: zipfile.ZipFile) -> tuple[set[str], set[str]]:
    """Stili che rendono un paragrafo un titolo, e stili che lo rendono voce di elenco."""
    if "word/styles.xml" not in z.namelist():
        return set(), set()
    parent, heading, numbered = {}, {}, {}
    for s in etree.fromstring(z.read("word/styles.xml"), _XML).iter(_W + "style"):
        sid = s.get(_W + "styleId")
        based, name = s.find(_W + "basedOn"), s.find(_W + "name")
        parent[sid] = based.get(_W + "val") if based is not None else None
        if name is not None and re.fullmatch(r"(?i)heading [1-6]|title", name.get(_W + "val", "")):
            heading[sid] = True
        num = s.find(f"{_W}pPr/{_W}numPr/{_W}numId")
        if num is not None:
            numbered[sid] = num.get(_W + "val") != "0"

    def inherits(sid, table):
        seen = set()
        while sid and sid not in seen:
            if sid in table:
                return table[sid]
            seen.add(sid)
            sid = parent.get(sid)
        return False
    return {s for s in parent if inherits(s, heading)}, {s for s in parent if inherits(s, numbered)}


def source(path: Path) -> dict[str, Counter]:
    out = {f: Counter() for f in FIELDS}
    with zipfile.ZipFile(path) as z:
        headings, numbered = _styles(z)
        names = set(z.namelist())
        rels = {}
        if "word/_rels/document.xml.rels" in names:
            rels = {r.get("Id"): r.get("Target", "") for r in etree.fromstring(z.read("word/_rels/document.xml.rels"), _XML)
                    if r.get("TargetMode") == "External"}
        body = etree.fromstring(z.read("word/document.xml"), _XML)
        for e in _walk(body):
            if e.tag == _W + "hyperlink" and rels.get(e.get(_R + "id"), "").startswith(("http", "mailto")):
                if _own_text(e):
                    out["links"][rels[e.get(_R + "id")].removeprefix("mailto:").rstrip("/")] += 1
            if e.tag != _W + "p" or not (text := _own_text(e)) or not (key := _key(text)):
                continue
            out["text"].update(w for w in re.findall(r"\w+", text.casefold()))
            above = {a.tag for a in e.iterancestors()}
            style = e.find(f"{_W}pPr/{_W}pStyle")
            style = style.get(_W + "val") if style is not None else None
            num = e.find(f"{_W}pPr/{_W}numPr/{_W}numId")
            if _W + "txbxContent" in above:
                out["boxes"][key] += 1
            elif _W + "tc" in above:
                row = next(a for a in e.iterancestors() if a.tag == _W + "tr")
                if len(row.findall(_W + "tc")) > 1:
                    out["cells"][key] += 1
            elif style in headings:
                out["headings"][key] += 1
            elif (num.get(_W + "val") != "0") if num is not None else style in numbered:
                out["lists"][key] += 1
        for part in ("word/footnotes.xml", "word/endnotes.xml"):
            if part in names:
                for note in etree.fromstring(z.read(part), _XML):
                    if note.get(_W + "type") is None and (key := _key("".join(map(_own_text, note.iter(_W + "p"))))):
                        out["notes"][key] += 1
    return out


def recall(reference: dict[str, Counter], markdown: str) -> dict[str, float | None]:
    got = parse(markdown)
    words = Counter(re.findall(r"\w+", re.sub(r"\\(?=\W|_)", "", markdown).casefold()))
    everything = _key(re.sub(r"<br>", " ", markdown))
    items, cells = Counter(_key(t) for _, _, t in got.items), _key(" ".join(c for t in got.tables for r in t for c in r))
    titles = Counter(_key(t) for _, t in got.headings)
    found = {
        "text": sum((reference["text"] & words).values()),
        "boxes": sum(n for k, n in reference["boxes"].items() if k in everything),
        "headings": sum(n for k, n in reference["headings"].items() if titles[k] or any(t.endswith(k) for t in titles)),
        # "a) testo" va bene: il numero o la lettera veri stanno davanti
        "lists": sum(n for k, n in reference["lists"].items() if items[k] or any(t.endswith(k) for t in items)),
        "cells": sum(n for k, n in reference["cells"].items() if k in cells),
        "links": sum(n for k, n in reference["links"].items() if k in markdown.replace("\\", "").replace("&amp;", "&")),
        "notes": sum(n for k, n in reference["notes"].items() if k in everything),
    }
    return {f: found[f] / total if (total := sum(reference[f].values())) else None for f in FIELDS}


def _via_office(files: list[Path], kind: str, folder: Path) -> list[tuple[Path, Path]]:
    """Converte i documenti con LibreOffice. Quelli che non apre li salta, e lo dice."""
    from siia43.pipeline.libreoffice import Office, OfficeError
    office, pairs = Office(folder / "profile"), []
    try:
        for path in files:
            target = folder / f"{path.stem}.{kind}"
            try:
                office.convert(path, target, kind)
                pairs.append((path, target))
            except OfficeError as e:
                print(f"saltato {path.name}: {e}")
    finally:
        office.close()
    return pairs


_tools = None


def _measure(original: Path, path: Path) -> list[dict]:
    """original dà il riferimento, path è il file da convertire: senza --via sono lo stesso."""
    global _tools
    if _tools is None:
        warnings.simplefilter("ignore")
        logging.disable(logging.WARNING)
        from siia43.converters.documents.docling_adapter import DoclingConverter
        from siia43.converters.documents.markitdown_adapter import MarkItDownConverter
        from siia43.converters.documents.pandoc_adapter import PandocConverter
        _tools = [PandocConverter(), DoclingConverter(), MarkItDownConverter()]
    rows, reference = [], source(original)
    for tool in _tools:
        if path.suffix == ".odt" and tool.name == "markitdown":     # non legge OpenDocument
            continue
        row = {"file": original.name, "tool": tool.name}
        start = time.perf_counter()
        try:
            markdown = tool.convert(path).markdown
            row |= {"ms": (time.perf_counter() - start) * 1000, **recall(reference, markdown)}
        except Exception as e:
            row["error"] = f"{type(e).__name__}: {e}"[:200]
        rows.append(row)
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--via", choices=["odt"])
    ap.add_argument("--limit", type=int)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args()
    files = [p for p in sorted(args.folder.rglob("*.docx")) if zipfile.is_zipfile(p)][: args.limit]
    with tempfile.TemporaryDirectory() as tmp:
        pairs = _via_office(files, args.via, Path(tmp)) if args.via else [(p, p) for p in files]
        # "spawn": importare uno cambia __import__, e i processi figli non devono ereditarlo
        with ProcessPoolExecutor(args.workers, mp_context=get_context("spawn")) as pool:
            rows = [row for group in pool.map(_measure, *zip(*pairs)) for row in group]
    if args.json:
        args.json.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    print(f"{len(pairs)} documenti\n")
    print("| Tool | Testo | Caselle di testo | Titoli | Elenchi | Celle | Link | Note | ms mediani | ms medi | Errori |\n|"
          + " --- |" * 11)
    for tool in dict.fromkeys(r["tool"] for r in rows):
        mine = [r for r in rows if r["tool"] == tool]
        good = [r for r in mine if "error" not in r]
        values = [mean(v) if (v := [r[f] for r in good if r[f] is not None]) else 0 for f in FIELDS]
        ms = [r["ms"] for r in good]
        print(f"| {tool} | " + " | ".join(f"{v:.3f}" for v in values)
              + f" | {median(ms):.0f} | {mean(ms):.0f} | {len(mine) - len(good)} |")
    print("| documenti che ne hanno | " + " | ".join(
        str(sum(r.get(f) is not None for r in rows if r["tool"] == rows[0]["tool"])) for f in FIELDS) + " | | | |")


if __name__ == "__main__":
    main()
