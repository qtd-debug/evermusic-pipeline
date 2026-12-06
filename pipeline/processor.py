"""Transcoding, smart-passthrough remuxing, tagging, and target-library writing."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable

from .config import CODEC_PROFILES
from .index_store import load_index, resolve_collision, save_index_atomic
from .tagging import extract_and_resize_cover, write_tags_and_cover
from .utils import clean_str, file_signature, retry_io, sanitize, to_bool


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
    progress: Callable[..., Any] | None = None,
) -> str:
    """Process all checked rows from the preview table into target_dir (never mutating source_dir)."""
    if df is None or len(df) == 0:
        return "Keine Dateien in der Tabelle."

    src_root = Path(clean_str(source_dir))
    tgt_root = Path(clean_str(target_dir))
    tgt_root.mkdir(parents=True, exist_ok=True)
    index = load_index(tgt_root)
    profile = CODEC_PROFILES[codec_choice]

    selected_rows = [row for _, row in df.iterrows() if to_bool(row["Verarbeiten"])]
    total = len(selected_rows)
    if total == 0:
        return "Keine Zeilen zum Verarbeiten angehakt."

    folder_cover_cache: dict[str, bytes | None] = {}
    logs: list[str] = []
    processed_since_save = 0

    try:
        for i, row in enumerate(selected_rows, 1):
            rel_path = clean_str(row["Quellpfad"])
            if progress is not None:
                progress(i / total, desc=f"({i}/{total}) {rel_path}")
            src_path = src_root / rel_path

            if not src_path.exists():
                logs.append(f"[FEHLER] Quelle fehlt: {rel_path}")
                continue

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
            retry_io(lambda: raw_out_path.parent.mkdir(parents=True, exist_ok=True))
            out_path = resolve_collision(raw_out_path, rel_path, index, tgt_root)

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
                            logs.append(f"[FEHLER] Remux {rel_path}: {res.stderr.strip()}")
                            continue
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
                        logs.append(f"[FEHLER] ffmpeg {rel_path}: {res.stderr.strip()}")
                        continue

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
                    logs.append(f"[WARNUNG] Tagging {rel_path}: {e}")

                retry_io(lambda: shutil.copyfile(tmp_out, out_path))

            old_rel = index.get(rel_path, {}).get("target_rel")
            new_rel = str(out_path.relative_to(tgt_root))
            if old_rel and old_rel != new_rel:
                old_file = tgt_root / old_rel
                if old_file.exists():
                    old_file.unlink()

            index[rel_path] = {
                "sig": file_signature(src_path),
                "target_rel": new_rel,
                "codec": out_ext,
            }
            processed_since_save += 1
            if processed_since_save >= 10:
                save_index_atomic(tgt_root, index)
                processed_since_save = 0

            logs.append(f"[OK] {new_rel}")
    finally:
        save_index_atomic(tgt_root, index)

    ok_count = len([line for line in logs if line.startswith("[OK]")])
    return f"Fertig! {ok_count}/{total} Tracks erfolgreich.\n\n" + "\n".join(logs[-60:])
