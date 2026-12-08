"""Atomic library index persistence, collision resolution, and orphan cleanup."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .config import ORPHAN_COLUMNS
from .utils import clean_str, retry_io, to_bool


def get_index_path(target_dir: str | Path) -> Path:
    """Return the path to library_index.json inside target_dir."""
    return Path(target_dir) / "library_index.json"


def load_index(target_dir: str | Path) -> dict[str, dict[str, Any]]:
    """Load library_index.json, returning an empty dict if missing or corrupted."""
    p = get_index_path(target_dir)
    if p.exists():
        try:
            return json.loads(retry_io(lambda: p.read_text(encoding="utf-8")))
        except Exception:
            return {}
    return {}


def save_index_atomic(target_dir: str | Path, index: dict[str, dict[str, Any]]) -> None:
    """Write library_index.json atomically via a temporary file and os.replace."""
    p = get_index_path(target_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    payload = json.dumps(index, indent=2, ensure_ascii=False)
    retry_io(lambda: tmp.write_text(payload, encoding="utf-8"))
    retry_io(lambda: os.replace(tmp, p))


def resolve_collision(
    out_path: Path,
    rel_path: str,
    index: dict[str, dict[str, Any]],
    tgt_root: Path,
    reserved: set[str] | None = None,
) -> Path:
    """Avoid overwriting another source's output file by appending ' (2)', ' (3)', ..."""
    claimed = {meta.get("target_rel"): src for src, meta in index.items()}
    reserved_set = reserved or set()
    candidate = out_path
    counter = 2
    while True:
        rel_cand = str(candidate.relative_to(tgt_root))
        owner = claimed.get(rel_cand)
        if rel_cand not in reserved_set and (owner == rel_path or (not candidate.exists() and owner is None)):
            return candidate
        candidate = out_path.with_name(f"{out_path.stem} ({counter}){out_path.suffix}")
        counter += 1


def find_orphans(source_dir: str | Path, target_dir: str | Path) -> list[dict[str, Any]]:
    """Find indexed target files whose original source file no longer exists."""
    src_root = Path(clean_str(source_dir))
    tgt_root = Path(clean_str(target_dir))
    index = load_index(tgt_root)
    orphans: list[dict[str, Any]] = []

    for rel_src, meta in index.items():
        if not (src_root / rel_src).exists():
            tgt_rel = meta.get("target_rel", "")
            if tgt_rel and (tgt_root / tgt_rel).exists():
                orphans.append(
                    {
                        "Löschen": True,
                        "Evermusic-Pfad": tgt_rel,
                        "Fehlende Quelle": rel_src,
                    }
                )
    return orphans


def check_orphans(source_dir: str, target_dir: str):
    """Gradio callback returning a DataFrame of orphaned target files and a status string."""
    import pandas as pd

    orphans = find_orphans(source_dir, target_dir)
    if not orphans:
        return (
            pd.DataFrame(columns=ORPHAN_COLUMNS),
            "Alles sauber – keine verwaisten Dateien.",
        )
    return pd.DataFrame(orphans, columns=ORPHAN_COLUMNS), f"{len(orphans)} verwaiste Dateien gefunden."


def remove_orphan_rows(rows: list[dict[str, Any]], target_dir: str | Path) -> int:
    """Delete selected orphan files from target_dir and prune empty parent dirs + index entries."""
    tgt_root = Path(clean_str(target_dir))
    index = load_index(tgt_root)
    deleted = 0

    for row in rows:
        if not to_bool(row.get("Löschen", False)):
            continue
        tgt_rel = clean_str(row.get("Evermusic-Pfad"))
        if tgt_rel:
            tgt_file = tgt_root / tgt_rel
            if tgt_file.exists():
                tgt_file.unlink()
                deleted += 1
                for parent in (tgt_file.parent, tgt_file.parent.parent):
                    if parent != tgt_root and parent.exists() and not any(parent.iterdir()):
                        parent.rmdir()
        missing_src = clean_str(row.get("Fehlende Quelle"))
        if missing_src:
            index.pop(missing_src, None)

    save_index_atomic(tgt_root, index)
    return deleted


def delete_orphans(df, target_dir: str) -> str:
    """Gradio callback to delete checked orphan files from Musik_Evermusic."""
    if df is None or len(df) == 0:
        return "Nichts zu löschen."
    rows = [row.to_dict() for _, row in df.iterrows()]
    deleted = remove_orphan_rows(rows, target_dir)
    return f"{deleted} verwaiste Dateien aus Musik_Evermusic entfernt (Originale unangetastet)."
