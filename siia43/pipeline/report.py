"""Resoconto di un'esecuzione, letto dal registro: quanti file, come sono andati, quanto tempo e memoria.

Si scrive in Markdown (da leggere) e in JSON (da confrontare tra esecuzioni o mettere nella relazione).
Il registro è in WAL: il resoconto si può fare anche mentre la pipeline lavora.
"""
import json
import sqlite3
import statistics
import time
from pathlib import Path
from typing import Any

from siia43.pipeline import image_queue
from siia43.pipeline.registry import STATUSES


def _percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    values = sorted(values)
    return values[min(len(values) - 1, int(q * len(values)))]


def build(db_path: Path) -> dict[str, Any]:
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        by_status = dict(db.execute("SELECT status, COUNT(*) FROM files GROUP BY status"))
        statuses = {s: by_status.get(s, 0) for s in STATUSES}

        kinds: dict[str, dict[str, int]] = {}
        for kind, status, n in db.execute(
                "SELECT COALESCE(kind, '-'), status, COUNT(*) FROM files WHERE status != 'skipped'"
                " GROUP BY 1, 2 ORDER BY 1"):
            kinds.setdefault(kind, {})[status] = n

        tools = {}
        rows = db.execute("SELECT tool, seconds, peak_mb FROM files WHERE status = 'done' AND seconds > 0").fetchall()
        for tool in sorted({r[0] for r in rows}, key=str):
            seconds = [r[1] for r in rows if r[0] == tool]
            memory = [r[2] for r in rows if r[0] == tool and r[2] is not None]
            tools[tool] = {
                "files": len(seconds),
                "seconds_median": round(statistics.median(seconds), 4),
                "seconds_p95": round(_percentile(seconds, 0.95), 4),
                "seconds_max": round(max(seconds), 4),
                "seconds_total": round(sum(seconds), 1),
                "peak_mb_median": statistics.median(memory) if memory else None,
                "peak_mb_max": max(memory) if memory else None,
            }

        errors = [
            {"error_class": cls, "status": status, "files": n, "example": example}
            for cls, status, n, example in db.execute(
                "SELECT error_class, status, COUNT(*), MIN(path) FROM files"
                " WHERE error_class IS NOT NULL AND status IN ('failed', 'quarantined', 'done')"
                " GROUP BY 1, 2 ORDER BY 3 DESC LIMIT 20")]

        slowest = [{"path": p, "tool": t, "seconds": s, "peak_mb": m} for p, t, s, m in db.execute(
            "SELECT path, tool, seconds, peak_mb FROM files WHERE status = 'done' ORDER BY seconds DESC LIMIT 10")]

        runs = []
        for rid, started, ended, stopped, options in db.execute(
                "SELECT id, started, ended, stopped, options FROM runs ORDER BY id"):
            end = ended or time.time()
            done = db.execute("SELECT COUNT(*) FROM files WHERE status IN ('done', 'quarantined', 'failed')"
                              " AND updated BETWEEN ? AND ?", (started, end)).fetchone()[0]
            runs.append({"id": rid, "started": started, "seconds": round(end - started, 1),
                         "finished": ended is not None, "stopped": stopped, "files_handled": done,
                         "files_per_second": round(done / (end - started), 2) if end > started else None,
                         "options": json.loads(options) if options else None})
        meta = dict(db.execute("SELECT key, value FROM meta"))
        images = image_queue.summary(db)
    finally:
        db.close()
    office = sum(n for s, n in statuses.items() if s not in ("skipped", "missing"))
    return {"input_root": meta.get("input_root"), "output_root": meta.get("output_root"),
            "office_files": office, "statuses": statuses, "kinds": kinds, "tools": tools,
            "errors": errors, "slowest": slowest, "runs": runs, "images": images,
            "done_ratio": round(statuses["done"] / office, 4) if office else None}


def _table(header: list[str], rows: list[list[Any]]) -> str:
    def text(v: Any) -> str:
        return "" if v is None else str(v).replace("|", "\\|").replace("\n", " ")
    lines = ["| " + " | ".join(header) + " |", "|" + " --- |" * len(header)]
    lines += ["| " + " | ".join(text(v) for v in row) + " |" for row in rows]
    return "\n".join(lines)


def to_markdown(report: dict[str, Any]) -> str:
    s = report["statuses"]
    out = ["# Resoconto della conversione", "",
           f"Ingresso: `{report['input_root']}`  ", f"Uscita: `{report['output_root']}`", "",
           f"File d'ufficio: {report['office_files']}. Convertiti: {s['done']}"
           + (f" ({100 * report['done_ratio']:.1f}%)" if report["done_ratio"] is not None else "")
           + f". In quarantena: {s['quarantined']}. Da rifare: {s['failed']}. Da fare: {s['todo']}."
           + f" Saltati perché non d'ufficio: {s['skipped']}.", "",
           "## Stati", "", _table(["Stato", "File"], [[k, v] for k, v in s.items() if v]), "",
           "## Per tipo", ""]
    columns = ["done", "duplicate", "failed", "quarantined", "todo", "in_progress", "missing"]
    out += [_table(["Tipo", *columns], [[k, *(v.get(c, 0) for c in columns)] for k, v in report["kinds"].items()]), ""]
    out += ["## Per convertitore", "", "Tempi in secondi per file convertito, memoria di picco in MB.", "",
            _table(["Convertitore", "File", "Mediana s", "p95 s", "Max s", "Totale s", "Mediana MB", "Max MB"],
                   [[t, v["files"], v["seconds_median"], v["seconds_p95"], v["seconds_max"], v["seconds_total"],
                     v["peak_mb_median"], v["peak_mb_max"]] for t, v in report["tools"].items()]), ""]
    if report["images"]["images"]:
        out += _images(report["images"])
    if report["errors"]:
        out += ["## Errori più frequenti", "", "Anche i file convertiti possono avere un avviso (per esempio LowText).", "",
                _table(["Classe", "Stato", "File", "Esempio"],
                       [[e["error_class"], e["status"], e["files"], e["example"]] for e in report["errors"]]), ""]
    if report["slowest"]:
        out += ["## I più lenti", "", _table(["File", "Convertitore", "Secondi", "MB"],
                                             [[x["path"], x["tool"], x["seconds"], x["peak_mb"]]
                                              for x in report["slowest"]]), ""]
    if report["runs"]:
        out += ["## Esecuzioni", "", _table(
            ["#", "Comando", "Inizio", "Durata s", "Esito", "File trattati", "File/s"],
            [[r["id"], (r["options"] or {}).get("command", "run"), time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r["started"])), r["seconds"],
              "finita" if r["finished"] and not r["stopped"] else (r["stopped"] or "in corso o caduta"),
              r["files_handled"], r["files_per_second"]] for r in report["runs"]]), ""]
    return "\n".join(out)


def _images(images: dict[str, Any]) -> list[str]:
    s, k = images["statuses"], images["kinds"]
    out = ["## Immagini", "",
           f"Immagini diverse: {images['images']}, usate {images['uses']} volte in {images['files']} file. "
           f"Lette: {s['done']}, di cui {k.get('testo', 0)} trascritte, {k.get('immagine', 0)} rimaste immagini e "
           f"{k.get('decorativa', 0)} decorative. Da leggere: {s['todo'] + s['failed'] + s['in_progress']}. "
           f"In quarantena: {s['quarantined']}.", ""]
    if images["models"]:
        out += [_table(["Modello", "Immagini", "Secondi per immagine"],
                       [[m["model"], m["images"], m["seconds_mean"]] for m in images["models"]]), ""]
    if images["errors"]:
        out += [_table(["Classe", "Stato", "Immagini", "Esempio"],
                       [[e["error_class"], e["status"], e["images"], e["example"]] for e in images["errors"]]), ""]
    return out


def write(db_path: Path, folder: Path) -> dict[str, Any]:
    """Scrive report.md e report.json in folder e restituisce il resoconto."""
    report = build(db_path)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    (folder / "report.md").write_text(to_markdown(report), encoding="utf-8")
    return report
