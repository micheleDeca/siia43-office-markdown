import sys, time, resource
from pathlib import Path
t0=time.perf_counter()
from docling.document_converter import DocumentConverter
conv = DocumentConverter()
print(f"import+init {time.perf_counter()-t0:.1f}s", flush=True)
out = Path("test/out")
for f in sys.argv[1:]:
    t=time.perf_counter()
    try:
        md = conv.convert(f).document.export_to_markdown()
        (out/f"{Path(f).name}.docling.md").write_text(md)
        print(Path(f).name, "ok", f"{time.perf_counter()-t:.2f}s", len(md), "chars", flush=True)
    except Exception as e:
        print(Path(f).name, "FAIL", type(e).__name__, str(e)[:150], flush=True)
print("peak MB", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss//1024)
