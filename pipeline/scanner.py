"""Audio file discovery, fast metadata probing, and filename fallback parsing."""

from __future__ import annotations

import json
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable

from .config import ALL_FOLDERS_LABEL, AUDIO_EXTS, CODEC_PROFILES, COLUMNS, LOSSY_CODECS
from .index_store import load_index
from .utils import clean_str, file_signature, parse_num_pair, retry_io


def fast_probe_audio(path: Path) -> dict[str, Any]:
    """Read codec and tags quickly via mutagen, falling back to ffprobe when needed."""
    import mutagen

    ext = path.suffix.lower()
    tags: dict[str, str] = {}
    codec = "unknown"

    try:
        m = mutagen.File(path, easy=True)
        m_raw = mutagen.File(path)
        if m_raw is not None:
            cls_name = m_raw.__class__.__name__.lower()
            if "mp3" in cls_name:
                codec = "mp3"
            elif "flac" in cls_name:
                codec = "flac"
            elif "oggopus" in cls_name:
                codec = "opus"
            elif "oggvorbis" in cls_name:
                codec = "vorbis"
            elif "aiff" in cls_name:
                codec = "aiff"
            elif "wave" in cls_name:
                codec = "pcm"
            elif "mp4" in cls_name:
                info_codec = getattr(m_raw.info, "codec", "").lower()
                codec = "alac" if "alac" in info_codec else "aac"

        if m is not None and m.tags:
            for k in ["artist", "albumartist", "album", "title", "tracknumber", "discnumber"]:
                if k in m.tags and m.tags[k]:
                    tags[k] = str(m.tags[k][0]).strip()
    except Exception:
        pass

    if codec == "unknown" or (ext == ".wav" and not tags):
        cmd = [
            "ffprobe",
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(path),
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            if res.returncode == 0 and res.stdout:
                data = json.loads(res.stdout)
                for s in data.get("streams", []):
                    if s.get("codec_type") == "audio":
                        codec = s.get("codec_name", "unknown").lower()
                        break
                raw_tags = data.get("format", {}).get("tags", {}) or {}
                for s in data.get("streams", []):
                    if s.get("codec_type") == "audio" and s.get("tags"):
                        raw_tags.update(s.get("tags"))
                for k, v in raw_tags.items():
                    kl = k.lower()
                    if kl in {"artist", "album", "title"} and kl not in tags:
                        tags[kl] = str(v).strip()
                    elif kl in {"album_artist", "albumartist"} and "albumartist" not in tags:
                        tags["albumartist"] = str(v).strip()
                    elif kl in {"track", "tracknumber"} and "tracknumber" not in tags:
                        tags["tracknumber"] = str(v).strip()
                    elif kl in {"disc", "discnumber"} and "discnumber" not in tags:
                        tags["discnumber"] = str(v).strip()
        except Exception:
            pass

    return {"codec": codec, "tags": tags}


def fallback_parse_filename(path: Path) -> tuple[str, str, str, str]:
    """Parse (artist, title, disc, track) from a filename stem when tags are missing."""
    stem = path.stem
    disc, track, rest = "", "", stem

    m_disc = re.match(r"^(\d)[-.](\d{1,3})[\s._-]+(.+)$", stem)
    m_trk = re.match(r"^(\d{1,3})[\s._-]+(.+)$", stem)
    if m_disc:
        disc, track, rest = m_disc.group(1), m_disc.group(2).zfill(2), m_disc.group(3)
    elif m_trk:
        track, rest = m_trk.group(1).zfill(2), m_trk.group(2)

    if " - " in rest:
        artist, title = rest.split(" - ", 1)
        return artist.strip(), title.strip(), disc, track
    return "", rest.strip(), disc, track


def list_drive_folders(base_dir: str = "/content/drive/MyDrive") -> list[str]:
    """Return full paths of non-hidden top-level folders in MyDrive (and Othercomputers if mounted)."""
    root = Path(clean_str(base_dir))
    folders: list[str] = []
    if root.exists() and root.is_dir():
        folders.extend(
            str(item)
            for item in sorted(root.iterdir())
            if item.is_dir() and not item.name.startswith(".")
        )

    # Also surface folders synced via Google Drive Desktop ("Computers / Meine Computer")
    other_computers = root.parent / "Othercomputers"
    if base_dir == "/content/drive/MyDrive" and other_computers.exists() and other_computers.is_dir():
        for comp in sorted(other_computers.iterdir()):
            if comp.is_dir() and not comp.name.startswith("."):
                for sub in sorted(comp.iterdir()):
                    if sub.is_dir() and not sub.name.startswith("."):
                        folders.append(str(sub))
    return folders


def inspect_source_dir(source_dir: str) -> str:
    """Return a friendly status summary indicating whether source_dir exists and what it contains."""
    p = Path(clean_str(source_dir))
    if not clean_str(source_dir):
        return "⚠️ Bitte einen Quellordner angeben."
    if not p.exists():
        return (
            f"⚠️ Ordner existiert noch nicht: `{p}` — "
            "wähle oben einen vorhandenen Google-Drive-Ordner oder lade dort erst 2–3 Test-Alben hoch."
        )
    if not p.is_dir():
        return f"⚠️ Pfad ist kein Ordner: `{p}`"

    subdirs = [d for d in p.iterdir() if d.is_dir() and not d.name.startswith(".")]
    audio_top = [
        f
        for f in p.iterdir()
        if f.is_file() and not f.name.startswith(".") and f.suffix.lower() in AUDIO_EXTS
    ]
    return f"✅ Quellordner bereit: **{len(subdirs)} Unterordner**, {len(audio_top)} direkte Audiodateien gefunden."


def list_subfolders_choices(source_dir: str) -> list[str]:
    """Return top-level and second-level non-hidden subfolders for the scope dropdown."""
    p = Path(clean_str(source_dir))
    if not p.exists():
        return [ALL_FOLDERS_LABEL]
    subs = [ALL_FOLDERS_LABEL]
    for item in sorted(p.iterdir()):
        if item.is_dir() and not item.name.startswith("."):
            subs.append(item.name)
            for sub in sorted(item.iterdir()):
                if sub.is_dir() and not sub.name.startswith("."):
                    subs.append(f"{item.name}/{sub.name}")
    return subs


def walk_audio_files(scan_root: Path) -> tuple[list[Path], set[str], list[str]]:
    """Resiliently walk scan_root with FUSE retries, symlink support, and error reporting."""
    all_files: list[Path] = []
    cue_folders: set[str] = set()
    walk_errors: list[str] = []
    seen_dirs: set[str] = set()

    stack: list[Path] = [scan_root]
    while stack:
        current = stack.pop()
        try:
            dir_key = str(current.resolve())
            if dir_key in seen_dirs:
                continue
            seen_dirs.add(dir_key)
            entries = retry_io(lambda c=current: list(os.scandir(c)))
        except OSError as exc:
            walk_errors.append(f"{current.name}: {exc}")
            continue

        subdirs: list[Path] = []
        files: list[Path] = []
        for entry in entries:
            name = entry.name
            if name.startswith(".") or name.startswith("._"):
                continue
            try:
                if entry.is_dir(follow_symlinks=True):
                    subdirs.append(Path(entry.path))
                elif entry.is_file(follow_symlinks=True):
                    files.append(Path(entry.path))
            except OSError as exc:
                walk_errors.append(f"{name}: {exc}")

        if any(f.suffix.lower() == ".cue" for f in files):
            cue_folders.add(str(current))

        for fpath in sorted(files, key=lambda p: p.name.lower()):
            if fpath.suffix.lower() in AUDIO_EXTS:
                all_files.append(fpath)

        # Push in reverse sorted order so LIFO stack processes directories A -> Z
        for subdir in sorted(subdirs, key=lambda p: p.name.lower(), reverse=True):
            stack.append(subdir)

    return all_files, cue_folders, walk_errors


def scan_library(
    source_dir: str,
    target_dir: str,
    subfolder: str,
    codec_choice: str,
    smart_passthrough: bool,
    force_rescan: bool,
    max_tracks: int = 0,
    progress: Callable[..., Any] | None = None,
):
    """Scan source_dir (read-only), skip unchanged indexed files, and return preview DataFrame."""
    import pandas as pd

    src_root = Path(clean_str(source_dir))
    if not src_root.exists():
        return pd.DataFrame(columns=COLUMNS), f"Quellordner nicht gefunden: {source_dir}"

    scan_root = src_root if subfolder == ALL_FOLDERS_LABEL else src_root / subfolder
    if not scan_root.exists():
        return pd.DataFrame(columns=COLUMNS), f"Unterordner nicht gefunden: {scan_root}"

    index = load_index(target_dir)
    all_files, cue_folders, walk_errors = walk_audio_files(scan_root)

    if not all_files:
        err_hint = f" (Lese-Fehler: {'; '.join(walk_errors[:3])})" if walk_errors else ""
        return pd.DataFrame(columns=COLUMNS), f"Keine Audiodateien in diesem Ordner gefunden.{err_hint}"

    skipped = 0
    to_probe: list[tuple[Path, str]] = []
    remaining_after_batch = 0
    limit = int(max_tracks or 0)
    tgt_root = Path(clean_str(target_dir))

    for idx_pos, fpath in enumerate(all_files):
        rel_path = str(fpath.relative_to(src_root))
        if limit > 0 and len(to_probe) >= limit:
            # Fast in-memory count of remaining unindexed files (avoids thousands of FUSE stat calls)
            for rem_path in all_files[idx_pos:]:
                rem_rel = str(rem_path.relative_to(src_root))
                if force_rescan or rem_rel not in index:
                    remaining_after_batch += 1
                else:
                    skipped += 1
            break

        if not force_rescan and rel_path in index:
            sig = file_signature(fpath)
            if index[rel_path].get("sig") == sig and (tgt_root / index[rel_path]["target_rel"]).exists():
                skipped += 1
                continue
        to_probe.append((fpath, rel_path))

    def probe_worker(item: tuple[Path, str]) -> dict[str, Any]:
        fpath, rel_path = item
        info = fast_probe_audio(fpath)
        codec = info["codec"]
        tags = info["tags"]

        is_lossy = codec in LOSSY_CODECS
        if smart_passthrough and is_lossy:
            out_hint = ".m4a (Remux)" if fpath.suffix.lower() == ".aac" else fpath.suffix.lower()
            action = f"Passthrough ({out_hint})"
        else:
            action = f"Transcode -> {CODEC_PROFILES[codec_choice]['ext']}"

        fb_artist, fb_title, fb_disc, fb_track = fallback_parse_filename(fpath)
        artist = tags.get("artist") or fb_artist
        album_artist = tags.get("albumartist") or artist
        album = tags.get("album") or (fpath.parent.name if fpath.parent != src_root else "_Singles")
        title = tags.get("title") or fb_title

        trk_num, _ = parse_num_pair(tags.get("tracknumber", ""))
        track = trk_num.zfill(2) if trk_num else fb_track

        dsc_num, dsc_tot = parse_num_pair(tags.get("discnumber", ""))
        disc = dsc_num if (dsc_tot > 1 or (dsc_num.isdigit() and int(dsc_num) > 1)) else fb_disc

        notes: list[str] = []
        if str(fpath.parent) in cue_folders:
            notes.append(".cue erkannt")
        if (not artist) or (artist.lower() in {"unknown", "unknown artist"}) or (not tags.get("title")):
            notes.append("KI-Check empfohlen")
        if not notes:
            notes.append("OK (Tags)")

        return {
            "Verarbeiten": True,
            "Quellpfad": rel_path,
            "Quell-Codec": codec,
            "Aktion": action,
            "AlbumArtist": album_artist or "Unknown Artist",
            "Artist": artist or "Unknown Artist",
            "Album": album or "_Singles",
            "Disc": disc,
            "Track": track,
            "Title": title or fpath.stem,
            "Hinweis": " | ".join(notes),
        }

    rows: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=4) as ex:
        futures = {ex.submit(probe_worker, item): item for item in to_probe}
        for i, fut in enumerate(as_completed(futures), 1):
            if progress is not None:
                progress(i / max(len(to_probe), 1), desc=f"Scanne ({i}/{len(to_probe)})")
            rows.append(fut.result())

    rows.sort(key=lambda r: r["Quellpfad"])
    df = pd.DataFrame(rows, columns=COLUMNS)
    unclear_cnt = sum("KI-Check" in r["Hinweis"] for r in rows)
    extra = f" | Noch {remaining_after_batch} weitere offen für die nächsten Durchgänge." if remaining_after_batch else ""
    err_note = f" | ⚠️ {len(walk_errors)} Ordner nicht lesbar ({walk_errors[0]})" if walk_errors else ""
    msg = (
        f"Scan fertig: {len(rows)} Dateien bereit ({unclear_cnt} unklar), "
        f"{skipped} bereits erledigt.{extra}{err_note}"
    )
    return df, msg
