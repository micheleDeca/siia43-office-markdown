"""Dove finisce ogni Markdown e come viene scritto."""
import hashlib
import os
from pathlib import Path

_MAX_NAME = 240  # i filesystem comuni si fermano a 255 byte: lasciamo posto a ".part"


def output_path(source: Path, input_root: Path, output_root: Path) -> Path:
    """Stesso albero di cartelle dell'ingresso, con ".md" aggiunto in fondo al nome.

    L'estensione originale resta: relazione.doc e relazione.docx danno due file diversi.
    """
    absolute = input_root / source  # se source è assoluto, input_root viene ignorato
    try:
        relative = absolute.relative_to(input_root)
    except ValueError:
        raise ValueError(f"{absolute} non sta nella cartella di ingresso {input_root}") from None
    if ".." in relative.parts:
        raise ValueError(f"{source} esce dalla cartella di ingresso")
    name = relative.name + ".md"
    if len(os.fsencode(name)) > _MAX_NAME:
        digest = hashlib.sha256(os.fsencode(relative.name)).hexdigest()[:16]
        name = os.fsdecode(os.fsencode(relative.name)[:200]).rstrip() + f"~{digest}.md"
    return output_root / relative.parent / name


def write_atomic(path: Path, text: str) -> None:
    """Scrive in un file temporaneo e lo rinomina: path è sempre intero, o non c'è.

    Il nome temporaneo è fisso, così il resto di un'interruzione viene riusato al giro dopo.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.part")
    with open(tmp, "w", encoding="utf-8", errors="replace", newline="\n") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
