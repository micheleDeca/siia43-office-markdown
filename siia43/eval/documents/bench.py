"""Confronta i tool così come sono e i nostri adattatori sull'insieme di riferimento.

Uso:  python -m siia43.eval.documents.bench CARTELLA [--json FILE]

CARTELLA contiene i documenti e, per ognuno, un .md con lo stesso nome e il risultato atteso:
va bene quella di synth.py, e va bene quella dei documenti annotati a mano.
Tutto gira in un processo solo, a convertitori già avviati: i tempi sono quelli di un worker caldo.
I formati .doc e .ppt passano da LibreOffice, e il suo tempo è compreso.
"""
import argparse
import json
import logging
import tempfile
import time
import warnings
from collections import defaultdict
from pathlib import Path
from statistics import mean

from siia43.eval.documents.metrics import METRICS, score
from siia43.pipeline.libreoffice import Office

MODERN = {"doc": "docx", "ppt": "pptx"}
KINDS = ("docx", "odt", "doc", "pptx", "odp", "ppt")
SUPPORT = {"markitdown": {"docx", "pptx"}, "pandoc": {"docx", "odt", "pptx"}, "docling": {"docx", "odt", "pptx", "odp"}}


def load_tools():
    """nome -> (tool, funzione da percorso a Markdown)."""
    import pypandoc
    from docling.document_converter import DocumentConverter
    from markitdown import MarkItDown

    from siia43.converters.documents.docling_adapter import DoclingConverter
    from siia43.converters.documents.markitdown_adapter import MarkItDownConverter
    from siia43.converters.documents.pandoc_adapter import PandocConverter
    docling, markitdown = DocumentConverter(), MarkItDown()
    tools = {
        "MarkItDown": ("markitdown", lambda p: markitdown.convert(str(p)).text_content),
        "Pandoc": ("pandoc", lambda p: pypandoc.convert_file(str(p), "gfm")),
        "Docling": ("docling", lambda p: docling.convert(p).document.export_to_markdown()),
    }
    for label, cls in (("MarkItDown", MarkItDownConverter), ("Pandoc", PandocConverter), ("Docling", DoclingConverter)):
        converter = cls()
        tools[f"{label} + adattatore"] = (cls.name, lambda p, c=converter: c.convert(p).markdown)
    return tools


def run(folder: Path) -> list[dict]:
    tools, rows = load_tools(), []
    files = [p for p in sorted(folder.iterdir()) if p.suffix[1:] in KINDS and p.with_suffix(".md").exists()]
    with tempfile.TemporaryDirectory() as tmp:
        office = Office(Path(tmp) / "profile")
        try:
            for path in files:
                kind, source, extra = path.suffix[1:], path, 0.0
                reference = path.with_suffix(".md").read_text(encoding="utf-8")
                if kind in MODERN:
                    source = Path(tmp) / f"{path.stem}.{MODERN[kind]}"
                    start = time.perf_counter()
                    office.convert(path, source, MODERN[kind])
                    extra = time.perf_counter() - start
                for label, (tool, convert) in tools.items():
                    if source.suffix[1:] not in SUPPORT[tool]:
                        continue
                    row = {"file": path.name, "kind": kind, "tool": label}
                    start = time.perf_counter()
                    try:
                        markdown = convert(source)
                        row |= {"ms": (time.perf_counter() - start + extra) * 1000, "chars": len(markdown),
                                **score(reference, markdown)}
                    except Exception as e:
                        row |= {"error": f"{type(e).__name__}: {e}"[:300]}
                    rows.append(row)
        finally:
            office.close()
    return rows


def _quantile(values: list[float], q: float) -> float:
    values = sorted(values)
    return values[min(len(values) - 1, int(q * len(values)))] if values else 0.0


def report(rows: list[dict]) -> str:
    """Una riga per formato e tool, il migliore per primo; stessa forma di eval/sheets/RISULTATI.md."""
    groups = defaultdict(list)
    for r in rows:
        groups[r["kind"], r["tool"]].append(r)
    names = {"text": "Testo", "headings": "Titoli", "lists": "Elenchi", "tables": "Tabelle"}
    lines = ["| Tipo | Tool | Falliti | Mediana s | p95 s | " + " | ".join(names[m] for m in METRICS) + " | Media |",
             "|" + " --- |" * (len(METRICS) + 6)]
    for kind in KINDS:
        block = []
        for (k, tool), group in groups.items():
            if k != kind:
                continue
            good = [r for r in group if "error" not in r]
            values = [mean([r[m] for r in good if r[m] is not None] or [0]) for m in METRICS]
            seconds = [r["ms"] / 1000 for r in good]
            block.append((mean(values), tool, values, seconds, len(group) - len(good)))
        for i, (average, tool, values, seconds, errors) in enumerate(sorted(block, key=lambda b: (-b[0], b[1]))):
            cells = [f"{v:.3f}" for v in (*values, average)]
            if i == 0:
                tool, cells[-1] = f"**{tool}**", f"**{cells[-1]}**"
            lines.append(f"| {kind} | {tool} | {errors} | {_quantile(seconds, .5):.3f} | {_quantile(seconds, .95):.3f} | "
                         + " | ".join(cells) + " |")
    return "\n".join(lines)


if __name__ == "__main__":
    warnings.simplefilter("ignore")
    logging.disable(logging.WARNING)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--json", type=Path, help="salva anche il punteggio di ogni file")
    args = ap.parse_args()
    result = run(args.folder)
    if args.json:
        args.json.write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    print(report(result))
