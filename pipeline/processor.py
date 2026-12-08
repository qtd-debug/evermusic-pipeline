"""Transcoding, smart-passthrough remuxing, tagging, and parallel target-library writing."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable

from .config import CODEC_PROFILES
from .index_store import load_index, resolve_collision, save_index_atomic
from .tagging import extract_and_resize_cover, write_tags_and_cover
from .utils import clean_str, file_signature, retry_io, sanitize, to_bool


def validate_source_target_dirs(src_root: Path, tgt_root: Path) -> str | None:
    """Ensure source_dir and target_dir are distinct and not nested (protects Read-Only backup)."""
    src_resolved = src_root.resolve()
    tgt_resolved = tgt_root.resolve()
    if src_resolved == tgt_resolved:
        return "[FEHLER] Quellordner und Zielordner dürfen nicht identisch sein!"
    if tgt_resolved.is_relative_to(src_resolved):
        return "[FEHLER] Zielordner darf nicht innerhalb des Quellordners liegen!"
    if src_resolved.is_relative_to(tgt_resolved):
        return "[FEHLER] Quellordner darf nicht innerhalb des Zielordners liegen!"
    return None


def build_target_path(
    tgt_root: Path,
    album_artist: str,
    artist: str,
    album: str,
    disc: str,
    track: str,
    title: str,
    out_ext: str,
) -> Path:
    """Compute the canonical Evermusic output path for a track."""
    out_dir = (tgt_root / artist / "_Singles") if album == "_Singles" else (tgt_root / album_artist / album)
    prefix = f"{disc}-{track} - " if (disc and track) else (f"{track} - " if track else "")
    return out_dir / f"{prefix}{title}{out_ext}"


def run_processing(
    df,
    source_dir: str,
    target_dir: str,
    codec_choice: str,
    max_workers: int = 3,
    force_reprocess: bool = False,
    progress: Callable[..., Any] | None = None,
) -> str:
    """Process all checked rows from the preview table into target_dir (never mutating source_dir)."""
    if df is None or len(df) == 0:
        return "Keine Dateien in der Tabelle."

    src_root = Path(clean_str(source_dir))
    tgt_root = Path(clean_str(target_dir))
    dir_error = validate_source_target_dirs(src_root, tgt_root)
    if dir_error:
        return dir_error

    tgt_root.mkdir(parents=True, exist_ok=True)
    index = load_index(tgt_root)
    profile = CODEC_PROFILES[codec_choice]

    selected_rows = [row.to_dict() for _, row in df.iterrows() if to_bool(row["Verarbeiten"])]
    total = len(selected_rows)
    if total == 0:
        return "Keine Zeilen zum Verarbeiten angehakt."

    worker_count = max(1, min(int(max_workers or 1), 4))
    folder_cover_cache: dict[str, bytes | None] = {}
    in_flight_targets: set[str] = set()
    index_lock = threading.Lock()
    cover_lock = threading.Lock()
    logs: list[str] = []
    processed_since_save = 0

    def process_one(row: dict[str, Any]) -> list[str]:
        nonlocal processed_since_save
        row_logs: list[str] = []
        rel_path = clean_str(row["Quellpfad"])
        src_path = src_root / rel_path

        if not src_path.exists():
            return [f"[FEHLER] Quelle fehlt: {rel_path}"]

        if not force_reprocess:
            cur_sig = file_signature(src_path)
            with index_lock:
                existing = index.get(rel_path)
            if existing and existing.get("sig") == cur_sig:
                existing_target = existing.get("target_rel", "")
                if existing_target and (tgt_root / existing_target).exists():
                    return [f"[ÜBERSPRUNGEN] {rel_path} (bereits verarbeitet)"]

        is_passthrough = clean_str(row["Aktion"]).startswith("Passthrough")
        src_ext = src_path.suffix.lower()
        if is_passthrough:
            out_ext = ".m4a" if src_ext == ".aac" else src_ext
        else:
            out_ext = str(profile["ext"])

        album_artist = sanitize(row["AlbumArtist"], "Unknown Artist")
        artist = sanitize(row["Artist"], album_artist)
        album = sanitize(row["Album"], "_Singles")
        title = sanitize(row["Title"], src_path.stem)
        track = re.sub(r"\D", "", clean_str(row["Track"]))
        track = track.zfill(2) if track else ""
        disc = re.sub(r"\D", "", clean_str(row["Disc"]))

        raw_out_path = build_target_path(
            tgt_root=tgt_root,
            album_artist=album_artist,
            artist=artist,
            album=album,
            disc=disc,
            track=track,
            title=title,
            out_ext=out_ext,
        )

        with index_lock:
            out_path = resolve_collision(raw_out_path, rel_path, index, tgt_root, reserved=in_flight_targets)
            new_rel = str(out_path.relative_to(tgt_root))
            in_flight_targets.add(new_rel)

        try:
            retry_io(lambda: out_path.parent.mkdir(parents=True, exist_ok=True))

            with tempfile.TemporaryDirectory() as td:
                tmp_dir = Path(td)
                tmp_in = tmp_dir / f"input{src_ext}"
                tmp_out = tmp_dir / f"output{out_ext}"

                retry_io(lambda: shutil.copyfile(src_path, tmp_in))

                if is_passthrough:
                    if src_ext == ".aac":
                        cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(tmp_in), "-c:a", "copy", str(tmp_out)]
                        res = subprocess.run(cmd, capture_output=True, text=True)
                        if res.returncode != 0:
                            return [f"[FEHLER] Remux {rel_path}: {res.stderr.strip()}"]
                    else:
                        shutil.copyfile(tmp_in, tmp_out)
                else:
                    cmd = (
                        ["ffmpeg", "-y", "-v", "error", "-i", str(tmp_in), "-vn", "-map_metadata", "0"]
                        + list(profile["args"])
                        + [str(tmp_out)]
                    )
                    res = subprocess.run(cmd, capture_output=True, text=True)
                    if res.returncode != 0:
                        return [f"[FEHLER] ffmpeg {rel_path}: {res.stderr.strip()}"]

                with cover_lock:
                    cover_bytes = extract_and_resize_cover(tmp_in, src_path.parent, tmp_dir, folder_cover_cache)

                try:
                    write_tags_and_cover(
                        tmp_out,
                        {
                            "album_artist": album_artist,
                            "artist": artist,
                            "album": album,
                            "title": title,
                            "track": track,
                            "disc": disc,
                        },
                        cover_bytes,
                    )
                except Exception as e:
                    row_logs.append(f"[WARNUNG] Tagging {rel_path}: {e}")

                retry_io(lambda: shutil.copyfile(tmp_out, out_path))

            sig = file_signature(src_path)
            with index_lock:
                old_rel = index.get(rel_path, {}).get("target_rel")
                if old_rel and old_rel != new_rel:
                    old_file = tgt_root / old_rel
                    if old_file.exists():
                        old_file.unlink()

                index[rel_path] = {
                    "sig": sig,
                    "target_rel": new_rel,
                    "codec": out_ext,
                }
                processed_since_save += 1
                if processed_since_save >= 10:
                    save_index_atomic(tgt_root, index)
                    processed_since_save = 0

            row_logs.append(f"[OK] {new_rel}")
            return row_logs
        except Exception as e:
            return [f"[FEHLER] {rel_path}: {e}"]
        finally:
            with index_lock:
                in_flight_targets.discard(new_rel)

    try:
        with ThreadPoolExecutor(max_workers=worker_count) as ex:
            futures = {ex.submit(process_one, row): clean_str(row["Quellpfad"]) for row in selected_rows}
            for completed, fut in enumerate(as_completed(futures), 1):
                rel_path = futures[fut]
                if progress is not None:
                    progress(completed / total, desc=f"({completed}/{total}) {rel_path}")
                logs.extend(fut.result())
    finally:
        with index_lock:
            save_index_atomic(tgt_root, index)

    ok_count = len([line for line in logs if line.startswith("[OK]")])
    skipped_count = len([line for line in logs if line.startswith("[ÜBERSPRUNGEN]")])
    skip_info = f", {skipped_count} bereits erledigt übersprungen" if skipped_count else ""
    return f"Fertig! {ok_count}/{total} Tracks neu gespeichert{skip_info} ({worker_count} Worker).\n\n" + "\n".join(logs[-60:])
