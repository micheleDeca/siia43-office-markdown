"""Converte UN file con UN tool e stampa una riga JSON con le misure su stderr.

Gira sempre in un processo nuovo (lanciato da run_tools.py): isola crash e
permette di misurare la memoria di picco di quel solo tool.

Uso:  python convert_one.py <tool> <file_input> <file_output.md>
"""
import json
import resource
import sys
import time
from pathlib import Path

T_START = time.perf_counter()


def md_table(rows):
    """Serializzazione minima di una griglia in tabella Markdown (prima riga = intestazione)."""
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    def fmt(v):
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        return str(v).replace("|", "\\|").replace("\n", " ")
    lines = []
    for i, r in enumerate(rows):
        cells = [fmt(v) for v in r] + [""] * (width - len(r))
        lines.append("| " + " | ".join(cells) + " |")
        if i == 0:
            lines.append("|" + " --- |" * width)
    return "\n".join(lines)


def convert(tool: str, src: str) -> str:
    if tool == "markitdown":
        from markitdown import MarkItDown
        conv = MarkItDown()
        t = time.perf_counter()
        out = conv.convert(src).text_content
    elif tool == "pandoc":
        import pypandoc
        t = time.perf_counter()
        out = pypandoc.convert_file(src, "gfm")
    elif tool == "docling":
        from docling.document_converter import DocumentConverter
        conv = DocumentConverter()
        t = time.perf_counter()
        out = conv.convert(src).document.export_to_markdown()
    elif tool == "calamine":
        # lettura diretta + serializzazione ingenua: un titolo e una tabella per foglio
        from python_calamine import CalamineWorkbook
        t = time.perf_counter()
        wb = CalamineWorkbook.from_path(src)
        parts = []
        for name in wb.sheet_names:
            rows = wb.get_sheet_by_name(name).to_python(skip_empty_area=True)
            parts.append(f"## {name}\n\n{md_table(rows)}\n")
        out = "\n".join(parts)
    else:
        raise SystemExit(f"tool sconosciuto: {tool}")
    convert.sec = time.perf_counter() - t
    return out


def peak_mb() -> int:
    self_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    child_kb = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss  # pandoc, soffice
    return round(max(self_kb, child_kb) / 1024)


def main():
    tool, src, dst = sys.argv[1:4]
    rec = {"tool": tool, "file": Path(src).name}
    try:
        md = convert(tool, src)
        Path(dst).write_text(md, encoding="utf-8")
        rec.update(ok=bool(md.strip()), chars=len(md), convert_sec=round(convert.sec, 3))
    except Exception as e:  # noqa: BLE001 - vogliamo classificare ogni errore
        Path(dst).with_suffix(".err.txt").write_text(f"{type(e).__name__}: {e}", encoding="utf-8")
        rec.update(ok=False, chars=0, error=f"{type(e).__name__}: {str(e)[:200]}")
    rec.update(process_sec=round(time.perf_counter() - T_START, 3), peak_mb=peak_mb())
    print("RESULT " + json.dumps(rec), file=sys.stderr)


if __name__ == "__main__":
    main()
