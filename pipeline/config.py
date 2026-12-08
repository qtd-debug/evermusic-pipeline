"""Configuration constants and runtime environment helpers."""

from __future__ import annotations

import importlib.util
import os
import sys

AUDIO_EXTS: set[str] = {
    ".wav",
    ".flac",
    ".aiff",
    ".aif",
    ".m4a",
    ".m4b",
    ".alac",
    ".mp3",
    ".ogg",
    ".opus",
    ".aac",
    ".wv",
    ".ape",
    ".wma",
}

LOSSY_CODECS: set[str] = {"mp3", "aac", "opus", "vorbis"}

IMAGE_EXTS: set[str] = {".jpg", ".jpeg", ".png", ".webp"}

CODEC_PROFILES: dict[str, dict[str, object]] = {
    "MP3 320k CBR (Evermusic Standard)": {
        "ext": ".mp3",
        "args": ["-c:a", "libmp3lame", "-b:a", "320k", "-id3v2_version", "3"],
    },
    "MP3 V0 VBR (kleiner, top Qualität)": {
        "ext": ".mp3",
        "args": ["-c:a", "libmp3lame", "-q:a", "0", "-id3v2_version", "3"],
    },
    "AAC 256k (.m4a, Apple-nativ)": {
        "ext": ".m4a",
        "args": ["-c:a", "aac", "-b:a", "256k"],
    },
    "Opus 160k (.opus, kleinste Größe)": {
        "ext": ".opus",
        "args": ["-c:a", "libopus", "-b:a", "160k"],
    },
}

DEFAULT_CODEC_PROFILE = "MP3 320k CBR (Evermusic Standard)"

COLUMNS: list[str] = [
    "Verarbeiten",
    "Quellpfad",
    "Quell-Codec",
    "Aktion",
    "AlbumArtist",
    "Artist",
    "Album",
    "Disc",
    "Track",
    "Title",
    "Hinweis",
]

ORPHAN_COLUMNS: list[str] = ["Löschen", "Evermusic-Pfad", "Fehlende Quelle"]

ALL_FOLDERS_LABEL = "[Gesamter Quellordner]"
DEFAULT_SOURCE_DIR = "/content/drive/MyDrive/Musik_Originale"
DEFAULT_TARGET_DIR = "/content/drive/MyDrive/Musik_Evermusic"


def is_colab() -> bool:
    """Return True when running inside Google Colab (kernel or subprocess)."""
    if "COLAB_RELEASE_TAG" in os.environ or "COLAB_GPU" in os.environ:
        return True
    if "google.colab" in sys.modules:
        return True
    return importlib.util.find_spec("google.colab") is not None


def load_gemini_api_key() -> str | None:
    """Load GEMINI_API_KEY from environment or Google Colab Secrets."""
    env_key = os.environ.get("GEMINI_API_KEY")
    if env_key:
        return env_key.strip() or None
    try:
        from google.colab import userdata  # type: ignore[import-not-found]

        secret = userdata.get("GEMINI_API_KEY")
        return secret.strip() if secret else None
    except Exception:
        return None
