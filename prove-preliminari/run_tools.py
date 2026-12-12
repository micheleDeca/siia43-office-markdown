"""Converte ogni file di prova con MarkItDown e Pandoc, misura tempo e memoria."""
import json
import resource
import subprocess
import sys
import time
from pathlib import Path

SRC = Path("/home/claude/siia43/test/src")
OUT = Path("/home/claude/siia43/test/out")
OUT.mkdir(exist_ok=True)

TOOL_SNIPPETS = {
    "markitdown": "from markitdown import MarkItDown; import sys; print(MarkItDown().convert(sys.argv[1]).text_content)",
    "pandoc": "import pypandoc, sys; print(pypandoc.convert_file(sys.argv[1], 'gfm'))",
}
PY = "/home/claude/siia43/venv/bin/python"
PEAK = "\nimport resource as _r, sys as _s; print(max(_r.getrusage(_r.RUSAGE_SELF).ru_maxrss, _r.getrusage(_r.RUSAGE_CHILDREN).ru_maxrss), file=_s.stderr)"

results = []
for f in sorted(SRC.iterdir()):
    for tool, code in TOOL_SNIPPETS.items():
        t0 = time.perf_counter()
        # un processo per conversione: isola crash e misura la memoria di picco
        p = subprocess.run(
            [PY, "-c", code + PEAK, str(f)],
            capture_output=True, text=True, timeout=300,
        )
        dt = time.perf_counter() - t0
        peak_kb = p.stderr.strip().splitlines()[-1] if p.stderr.strip() else "?"
        ok = p.returncode == 0 and p.stdout.strip() != ""
        out = OUT / f"{f.name}.{tool}.md"
        out.write_text(p.stdout if ok else p.stderr[-3000:])
        results.append(dict(file=f.name, tool=tool, ok=ok, sec=round(dt, 2),
                            peak_mb=round(int(peak_kb) / 1024) if peak_kb.isdigit() else None,
                            chars=len(p.stdout)))
        print(results[-1], flush=True)
json.dump(results, open(OUT / "results.json", "w"), indent=1)
