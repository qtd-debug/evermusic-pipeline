"""Cover art extraction/resizing and Mutagen audio tagging."""

from __future__ import annotations

import base64
import subprocess
from pathlib import Path
from typing import Any

from .config import IMAGE_EXTS
from .utils import retry_io


def extract_and_resize_cover(
    local_src: Path,
    orig_parent: Path,
    tmp_dir: Path,
    folder_cover_cache: dict[str, bytes | None],
) -> bytes | None:
    """Extract embedded cover or folder cover, resize to max 1000x1000 JPEG (Q88), and cache."""
    from PIL import Image

    cover_file = tmp_dir / "embedded.jpg"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(local_src),
            "-an",
            "-vcodec",
            "mjpeg",
            "-frames:v",
            "1",
            str(cover_file),
        ],
        capture_output=True,
    )
    if cover_file.exists() and cover_file.stat().st_size > 100:
        try:
            with Image.open(cover_file) as img:
                img = img.convert("RGB")
                img.thumbnail((1000, 1000), Image.Resampling.LANCZOS)
                out = tmp_dir / "emb_resized.jpg"
                img.save(out, format="JPEG", quality=88, optimize=True)
                return out.read_bytes()
        except Exception:
            pass

    folder_key = str(orig_parent)
    if folder_key in folder_cover_cache:
        return folder_cover_cache[folder_key]

    cover_bytes: bytes | None = None
    try:
        entries = retry_io(lambda: list(orig_parent.iterdir()))
    except OSError:
        entries = []
    candidates = [
        p
        for p in entries
        if p.is_file() and not p.name.startswith("._") and p.suffix.lower() in IMAGE_EXTS
    ]
    priority = ["cover", "folder", "front", "artwork", "album"]
    candidates.sort(key=lambda p: next((i for i, kw in enumerate(priority) if kw in p.stem.lower()), 99))
    if candidates:
        try:
            with Image.open(candidates[0]) as img:
                img = img.convert("RGB")
                img.thumbnail((1000, 1000), Image.Resampling.LANCZOS)
                out = tmp_dir / "folder_resized.jpg"
                img.save(out, format="JPEG", quality=88, optimize=True)
                cover_bytes = out.read_bytes()
        except Exception:
            cover_bytes = None

    folder_cover_cache[folder_key] = cover_bytes
    return cover_bytes


def write_tags_and_cover(file_path: Path, meta: dict[str, Any], cover_bytes: bytes | None) -> None:
    """Write normalized metadata and optional JPEG cover art to MP3, M4A, Opus, or Ogg."""
    from mutagen.flac import Picture
    from mutagen.id3 import APIC, ID3, ID3NoHeaderError, TALB, TIT2, TPE1, TPE2, TPOS, TRCK
    from mutagen.mp4 import MP4, MP4Cover
    from mutagen.oggopus import OggOpus
    from mutagen.oggvorbis import OggVorbis

    ext = file_path.suffix.lower()
    artist = meta["artist"]
    album_artist = meta["album_artist"]
    album = meta["album"]
    title = meta["title"]
    track = meta["track"]
    disc = meta["disc"]

    if ext == ".mp3":
        try:
            tags = ID3(file_path)
        except ID3NoHeaderError:
            tags = ID3()
        tags["TIT2"] = TIT2(encoding=3, text=title)
        tags["TPE1"] = TPE1(encoding=3, text=artist)
        tags["TPE2"] = TPE2(encoding=3, text=album_artist)
        tags["TALB"] = TALB(encoding=3, text=album)
        if track:
            tags["TRCK"] = TRCK(encoding=3, text=track)
        if disc:
            tags["TPOS"] = TPOS(encoding=3, text=disc)
        if cover_bytes:
            tags.delall("APIC")
            tags["APIC"] = APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=cover_bytes)
        tags.save(file_path, v2_version=3)

    elif ext == ".m4a":
        audio = MP4(file_path)
        audio["\xa9nam"] = [title]
        audio["\xa9ART"] = [artist]
        audio["aART"] = [album_artist]
        audio["\xa9alb"] = [album]
        if track.isdigit():
            audio["trkn"] = [(int(track), 0)]
        if disc.isdigit():
            audio["disk"] = [(int(disc), 0)]
        if cover_bytes:
            audio["covr"] = [MP4Cover(cover_bytes, imageformat=MP4Cover.FORMAT_JPEG)]
        audio.save()

    elif ext in {".opus", ".ogg"}:
        audio = OggOpus(file_path) if ext == ".opus" else OggVorbis(file_path)
        audio["title"] = [title]
        audio["artist"] = [artist]
        audio["albumartist"] = [album_artist]
        audio["album"] = [album]
        if track:
            audio["tracknumber"] = [track]
        if disc:
            audio["discnumber"] = [disc]
        if cover_bytes:
            pic = Picture()
            pic.data = cover_bytes
            pic.type = 3
            pic.mime = "image/jpeg"
            audio["metadata_block_picture"] = [base64.b64encode(pic.write()).decode("ascii")]
        audio.save()
