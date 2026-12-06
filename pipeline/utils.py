"""Shared pure-Python helper utilities for sanitization, coercion, and resilient I/O."""

from __future__ import annotations

import math
import re
import time
from pathlib import Path
from typing import Callable, TypeVar

T = TypeVar("T")


def clean_str(val: object, fallback: str = "") -> str:
    """Normalize arbitrary values (including None / NaN / Pandas NA) into clean strings."""
    if val is None:
        return fallback
    if isinstance(val, float) and math.isnan(val):
        return fallback
    s = str(val).strip()
    return fallback if s.lower() in {"", "nan", "none", "<na>"} else s


def to_bool(val: object) -> bool:
    """Convert Gradio/DataFrame checkbox values (bool, str, int) reliably to bool."""
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() in {"true", "1", "yes", "ja"}


def sanitize(name: object, fallback: str = "Unknown", max_len: int = 120) -> str:
    """Sanitize a string for safe cross-platform filesystem paths."""
    cleaned = re.sub(r'[\\/*?:"<>|\x00-\x1f]', "", clean_str(name)).strip().rstrip(".")
    cleaned = re.sub(r"\s+", " ", cleaned)[:max_len].strip()
    return cleaned if cleaned else fallback


def retry_io(fn: Callable[[], T], retries: int = 3, delay: float = 1.5) -> T:
    """Retry transient OSError calls (e.g. Google Drive FUSE hiccups) with linear backoff."""
    for attempt in range(retries):
        try:
            return fn()
        except OSError:
            if attempt == retries - 1:
                raise
            time.sleep(delay * (attempt + 1))
    raise RuntimeError("retry_io exhausted without returning or raising")


def file_signature(path: Path) -> str:
    """Compute a fast change-detection signature from file size and integer mtime."""
    st = retry_io(path.stat)
    return f"{st.st_size}_{int(st.st_mtime)}"


def parse_num_pair(raw: object) -> tuple[str, int]:
    """Parse track/disc strings like '3/12' or '02' into (number_digits, total_int)."""
    text = clean_str(raw)
    if not text:
        return "", 0
    parts = re.split(r"[/\\]", text)
    num = re.sub(r"\D", "", parts[0])
    total_digits = re.sub(r"\D", "", parts[1]) if len(parts) > 1 else ""
    total = int(total_digits) if total_digits else 0
    return num, total
