"""Confronta i tool sui fogli di calcolo: fedeltà (se c'è il riferimento), tempo, memoria, file falliti.

Uso:  python -m siia43.eval.sheets.bench CARTELLA [--tools sheets,markitdown,...] [--limit N] [--json FILE]

Per ogni file della cartella (.xlsx, .xls, .ods) cerca il riferimento NOME.md (quello di synth.py
o uno annotato a mano): se c'è calcola le metriche di eval/sheets/metrics.py, se no misura solo
tempo, memoria e fallimenti, come serve sui corpora reali.

Ogni tool gira in un suo processo, che converte tutti i file uno dopo l'altro: i tempi sono quelli
di un worker caldo, la memoria è il picco di quel processo (import compresi). Le metriche si
calcolano dopo, nel processo principale, e non pesano sulla memoria misurata. Un file che supera
--timeout secondi conta come fallito.
"""
import argparse
import json
import multiprocessing
import random
import resource
import shutil
import signal
import statistics
import tempfile
import time
import traceback
import warnings
from pathlib import Path

from siia43.eval.sheets.metrics import METRICS, score

KINDS = ("xlsx", "xls", "ods")
SUPPORT = {"markitdown": {"xlsx", "xls"}, "docling": {"xlsx"}, "pandoc": {"xlsx"},
           "markitdown_adapter": {"xlsx", "xls"}, "docling_adapter": {"xlsx"}, "sheets": set(KINDS)}
LABELS = {"sheets": "sheets (nostro)", "markitdown": "MarkItDown", "docling": "Docling", "pandoc": "Pandoc",
          "markitdown_adapter": "MarkItDown + adattatore", "docling_adapter": "Docling + adattatore"}


class _Timeout(Exception):
    pass


def _load(tool: str):
    """Funzione da percorso a Markdown, già pronta (import e modelli caricati)."""
    if tool == "sheets":
        from siia43.converters.sheets import SheetsConverter
        converter = SheetsConverter()
        return lambda p: converter.convert(p).markdown
    if tool == "markitdown":
        from markitdown import MarkItDown
        md = MarkItDown()
        return lambda p: md.convert(str(p)).text_content
    if tool == "docling":
        from docling.document_converter import DocumentConverter
        dc = DocumentConverter()
        return lambda p: dc.convert(p).document.export_to_markdown()
    if tool == "pandoc":
        import pypandoc
        return lambda p: pypandoc.convert_file(str(p), "gfm")
    if tool == "markitdown_adapter":
        from siia43.converters.documents.markitdown_adapter import MarkItDownConverter
        converter = MarkItDownConverter()
        return lambda p: converter.convert(p).markdown
    if tool == "docling_adapter":
        from siia43.converters.documents.docling_adapter import DoclingConverter
        converter = DoclingConverter()
        return lambda p: converter.convert(p).markdown
    raise ValueError(f"tool sconosciuto: {tool}")


def _alarm(_signum, _frame):
    raise _Timeout()


def _worker(tool: str, files: list[str], timeout: int, out: str, queue) -> None:
    warnings.simplefilter("ignore")
    started = time.perf_counter()
    convert = _load(tool)
    load_seconds = time.perf_counter() - started
    signal.signal(signal.SIGALRM, _alarm)
    rows = []
    for name in files:
        path = Path(name)
        row = {"tool": tool, "file": path.name, "kind": path.suffix[1:].lower(), "size": path.stat().st_size}
        t = time.perf_counter()
        signal.alarm(timeout)
        try:
            markdown = convert(path)
            row["seconds"] = time.perf_counter() - t
            row["ok"] = bool(markdown.strip())
            row["error"] = None if row["ok"] else "uscita vuota"
            row["output"] = str(Path(out) / f"{path.name}.{tool}.md")
            Path(row["output"]).write_text(markdown, encoding="utf-8")
        except _Timeout:
            row.update(seconds=float(timeout), ok=False, error=f"oltre {timeout} s")
        except Exception as e:                 # un tool che cade su un file non deve fermare il confronto
            row.update(seconds=time.perf_counter() - t, ok=False,
                       error=f"{type(e).__name__}: {e}"[:200] or traceback.format_exc(limit=1))
        finally:
            signal.alarm(0)
        rows.append(row)
    queue.put({"tool": tool, "rows": rows, "load_seconds": load_seconds,
               "peak_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024})


def run(files: list[Path], tools: list[str], timeout: int = 300) -> tuple[list[dict], dict[str, dict]]:
    """Righe per (tool, file) e, per tool, tempo di avvio e memoria di picco del processo."""
    context = multiprocessing.get_context("spawn")
    rows, processes = [], {}
    out = tempfile.mkdtemp(prefix="bench-sheets-")
    for tool in tools:
        mine = [str(f) for f in files if f.suffix[1:].lower() in SUPPORT[tool]]
        if not mine:
            continue
        queue = context.Queue()
        process = context.Process(target=_worker, args=(tool, mine, timeout, out, queue))
        process.start()
        try:
            result = queue.get()
        except KeyboardInterrupt:
            process.kill()
            raise
        process.join()
        for row, name in zip(result["rows"], mine):
            reference = Path(name).with_suffix(".md")
            if row.get("output"):
                # una bozza non rivista (vedi sample.py) non è un riferimento
                if row["ok"] and reference.exists() and not reference.read_text(encoding="utf-8").startswith("<!-- BOZZA"):
                    row.update(score(reference.read_text(encoding="utf-8"), Path(row["output"]).read_text(encoding="utf-8")))
                Path(row.pop("output")).unlink()
        rows += result["rows"]
        processes[tool] = {"load_seconds": round(result["load_seconds"], 2), "peak_mb": result["peak_mb"]}
        print(f"  {LABELS[tool]}: {len(mine)} file, picco {result['peak_mb']} MB", flush=True)
    shutil.rmtree(out, ignore_errors=True)
    return rows, processes


def _mean(values: list[float | None]) -> float | None:
    values = [v for v in values if v is not None]
    return statistics.fmean(values) if values else None


def summary(rows: list[dict], processes: dict[str, dict]) -> list[dict]:
    out = []
    for tool in processes:
        for kind in KINDS:
            mine = [r for r in rows if r["tool"] == tool and r["kind"] == kind]
            if not mine:
                continue
            seconds = sorted(r["seconds"] for r in mine if r["ok"])
            entry = {"tool": tool, "kind": kind, "files": len(mine), "failed": sum(not r["ok"] for r in mine),
                     "seconds_median": statistics.median(seconds) if seconds else None,
                     "seconds_p95": seconds[min(len(seconds) - 1, int(0.95 * len(seconds)))] if seconds else None,
                     "seconds_total": sum(r["seconds"] for r in mine), **processes[tool]}
            # le metriche sui soli file riusciti, più la stessa media contando 0 i falliti
            for metric in METRICS:
                entry[metric] = _mean([r.get(metric) for r in mine if r["ok"]])
            if any("cells" in r for r in mine):
                entry["cells_all"] = _mean([r.get("cells") if r["ok"] else 0.0 for r in mine
                                            if r.get("cells") is not None or not r["ok"]])
            out.append(entry)
    return out


def _f(value, digits=3) -> str:
    return "–" if value is None else f"{value:.{digits}f}"


def report(entries: list[dict]) -> str:
    quality = any(e.get("cells") is not None for e in entries)
    header = ["Tool", "Tipo", "File", "Falliti", "Mediana s", "p95 s", "Picco MB"]
    if quality:
        header += ["Celle", "Celle (falliti = 0)", "Intestazioni", "Valori", "Tabelle", "Fogli", "TEDS"]
    lines = ["| " + " | ".join(header) + " |", "|" + " --- |" * len(header)]
    for e in entries:
        row = [LABELS[e["tool"]], e["kind"], str(e["files"]), str(e["failed"]), _f(e["seconds_median"], 4),
               _f(e["seconds_p95"], 4), str(e["peak_mb"])]
        if quality:
            row += [_f(e.get(m)) for m in ("cells", "cells_all", "headers", "values", "tables", "sheets", "teds")]
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("folder", type=Path)
    p.add_argument("--tools", default="sheets,markitdown,docling,pandoc")
    p.add_argument("--limit", type=int, help="al massimo tanti file a caso per tipo")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--timeout", type=int, default=300)
    p.add_argument("--json", type=Path, help="dove salvare righe e riepilogo")
    p.add_argument("--subset", help="solo i file con questo insieme in CARTELLA/divisione.tsv "
                                    "(messa-a-punto o misura)")
    args = p.parse_args()
    files = sorted(f for f in args.folder.rglob("*") if f.suffix[1:].lower() in KINDS and f.is_file())
    if args.subset:
        chosen = {line.split("\t")[0] for line in (args.folder / "divisione.tsv").read_text().splitlines()
                  if not line.startswith("#") and line.rstrip().endswith("\t" + args.subset)}
        files = [f for f in files if f.name in chosen]
    if args.limit:
        rng = random.Random(args.seed)
        by_kind = {k: [f for f in files if f.suffix[1:].lower() == k] for k in KINDS}
        files = sorted(f for k in KINDS for f in rng.sample(by_kind[k], min(args.limit, len(by_kind[k]))))
    print(f"{len(files)} file", flush=True)
    rows, processes = run(files, args.tools.split(","), args.timeout)
    entries = summary(rows, processes)
    print(report(entries))
    errors: dict[tuple[str, str], int] = {}
    for r in rows:
        if not r["ok"]:
            key = (r["tool"], (r["error"] or "")[:90])
            errors[key] = errors.get(key, 0) + 1
    for (tool, error), n in sorted(errors.items(), key=lambda x: -x[1])[:15]:
        print(f"  {LABELS[tool]}: {n} × {error}")
    if args.json:
        args.json.write_text(json.dumps({"rows": rows, "summary": entries}, indent=1, default=str))


if __name__ == "__main__":
    main()
