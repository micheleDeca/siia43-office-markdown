"""I Markdown dopo la lettura delle immagini: trascrizioni al posto delle immagini di testo, parole nel testo alternativo.

Si può rilanciare quante volte si vuole: un'immagine già sostituita non ha più il suo link, e un link
con il testo alternativo giusto resta uguale.
"""
import os
import re
from pathlib import Path

from siia43.contracts import ImageOutcome

IMAGES_DIR = "_immagini"
_LINK = re.compile(r"!\[([^\]\n]*)\]\(((?:\.\./)*" + IMAGES_DIR + r"/([0-9a-f]{64})\.([a-z0-9]{2,4}))\)")
MAX_ALT = 300


def alt_text(text: str) -> str:
    return " ".join(text.replace("[", "(").replace("]", ")").split())[:MAX_ALT]


def rewrite(markdown: str, readings: dict[str, ImageOutcome], rasters: set[str]) -> str:
    """readings: impronta → esito; rasters: impronte dei vettoriali che hanno il loro PNG."""
    def swap(m: re.Match) -> str:
        alt, target, sha, ext = m[1], m[2], m[3], m[4]
        if sha in rasters and ext in ("emf", "wmf"):
            target = target[: -len(ext)] + "png"          # il browser non mostra gli EMF
        outcome = readings.get(sha)
        if outcome is None or outcome.status != "done":
            return f"![{alt}]({target})"
        if outcome.kind == "decorativa":
            return ""
        if outcome.kind == "testo" and outcome.text.strip():
            body = outcome.text.strip()
            whole_line = (m.start() == 0 or m.string[m.start() - 1] == "\n") and \
                         (m.end() == len(m.string) or m.string[m.end()] == "\n")
            if whole_line:                                # un blocco suo: si può tenere il Markdown
                return f"<!-- testo dall'immagine {target} -->\n\n{body}\n\n<!-- fine del testo dall'immagine -->"
            return " ".join(body.split())                 # dentro una riga: solo il testo, su una riga
        return f"![{alt_text(outcome.text) or alt}]({target})"
    out = _LINK.sub(swap, markdown)
    return re.sub(r"\n{3,}", "\n\n", out) if out != markdown else out


def apply(output_root: Path, readings: dict[str, ImageOutcome], files: list[str] | None = None) -> int:
    """Riscrive in modo atomico i Markdown di output_root che contengono immagini lette. Torna quanti.

    files: i Markdown da guardare, relativi a output_root; senza, si aprono tutti quelli della cartella.
    """
    folder = output_root / IMAGES_DIR
    names = [p.name for p in folder.iterdir()] if folder.is_dir() else []
    vectors = {n.rsplit(".", 1)[0] for n in names if n.endswith((".emf", ".wmf"))}
    rasters = {n[:-4] for n in names if n.endswith(".png") and n[:-4] in vectors}
    changed = 0
    paths = output_root.rglob("*.md") if files is None else (output_root / f for f in files)
    for path in paths:
        if path.name.startswith(".") or "_siia43" in path.parts or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        if f"{IMAGES_DIR}/" not in text:
            continue
        new = rewrite(text, readings, rasters)
        if new != text:
            tmp = path.with_name(f".{path.name}.part")
            with open(tmp, "w", encoding="utf-8", newline="\n") as f:
                f.write(new)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
            changed += 1
    return changed
