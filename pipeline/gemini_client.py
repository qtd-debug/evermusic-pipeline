"""Batch metadata enrichment using Gemini (gemini-2.5-flash)."""

from __future__ import annotations

import json
import time
from typing import Any, Callable

from .config import load_gemini_api_key
from .utils import clean_str, to_bool

GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_BATCH_SIZE = 25


def parse_gemini_json(raw_text: str | None) -> dict[str, Any]:
    """Parse Gemini JSON response, tolerating optional markdown code fences."""
    text = (raw_text or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 2 and lines[-1].strip().startswith("```"):
            text = "\n".join(lines[1:-1]).strip()
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("Gemini-Antwort ist kein JSON-Objekt.")
    return parsed


def enrich_table_with_gemini(
    df,
    progress: Callable[..., Any] | None = None,
    api_key: str | None = None,
):
    """Enrich rows flagged with 'KI-Check' in batches of 25 via Gemini."""
    if df is None or len(df) == 0:
        return df, "Tabelle ist leer – zuerst scannen."

    resolved_key = api_key or load_gemini_api_key()
    if not resolved_key:
        return df, "Kein GEMINI_API_KEY in den Colab Secrets oder Umgebungsvariablen gefunden."

    from google import genai

    client = genai.Client(api_key=resolved_key)

    df = df.copy()
    targets: list[dict[str, Any]] = []
    for _, row in df.iterrows():
        if to_bool(row["Verarbeiten"]) and "KI-Check" in clean_str(row["Hinweis"]):
            targets.append(
                {
                    "rel_path": clean_str(row["Quellpfad"]),
                    "current": {
                        "artist": clean_str(row["Artist"]),
                        "album": clean_str(row["Album"]),
                        "title": clean_str(row["Title"]),
                        "track": clean_str(row["Track"]),
                    },
                }
            )

    if not targets:
        return df, "Keine als 'KI-Check empfohlen' markierten Zeilen vorhanden."

    updated = 0
    total_batches = (len(targets) + GEMINI_BATCH_SIZE - 1) // GEMINI_BATCH_SIZE

    for b in range(total_batches):
        if progress is not None:
            progress((b + 1) / total_batches, desc=f"Gemini Batch {b + 1}/{total_batches}")
        batch = targets[b * GEMINI_BATCH_SIZE : (b + 1) * GEMINI_BATCH_SIZE]
        prompt = (
            "Analysiere diese Musik-Dateipfade und unvollständigen Tags. "
            "Gib ein JSON-Objekt zurück: Key = exakter 'rel_path', Value = Objekt mit den Keys "
            "'album_artist', 'artist', 'album', 'disc' (leer bei Einzel-CD), 'track' (2-stellig oder ''), 'title'.\n"
            "Regeln: Compilations -> album_artist='Various Artists'; lose Tracks -> album='_Singles'; "
            "bereinige Dateinamen-Müll wie 'Final_Master', '320kbps', 'v2'. Nur valides JSON.\n\n"
            f"{json.dumps(batch, ensure_ascii=False)}"
        )
        try:
            suggestions: dict[str, Any] = {}
            last_err: Exception | None = None
            for attempt in range(3):
                try:
                    resp = client.models.generate_content(
                        model=GEMINI_MODEL,
                        contents=prompt,
                        config={"response_mime_type": "application/json"},
                    )
                    suggestions = parse_gemini_json(resp.text)
                    last_err = None
                    break
                except Exception as exc:
                    last_err = exc
                    err_str = str(exc)
                    is_transient = any(code in err_str for code in ("429", "500", "503", "RESOURCE_EXHAUSTED", "UNAVAILABLE"))
                    if not is_transient or attempt == 2:
                        raise
                    time.sleep(3.0 * (attempt + 1))
            if last_err is not None:
                raise last_err

            for idx, row in df.iterrows():
                rp = clean_str(row["Quellpfad"])
                s = suggestions.get(rp)
                if isinstance(s, dict):
                    df.at[idx, "AlbumArtist"] = clean_str(s.get("album_artist"), clean_str(row["AlbumArtist"]))
                    df.at[idx, "Artist"] = clean_str(s.get("artist"), clean_str(row["Artist"]))
                    df.at[idx, "Album"] = clean_str(s.get("album"), clean_str(row["Album"]))
                    df.at[idx, "Disc"] = clean_str(s.get("disc"), clean_str(row["Disc"]))
                    df.at[idx, "Track"] = clean_str(s.get("track"), clean_str(row["Track"]))
                    df.at[idx, "Title"] = clean_str(s.get("title"), clean_str(row["Title"]))
                    df.at[idx, "Hinweis"] = "Gemini-Vorschlag"
                    updated += 1
        except Exception as e:
            return df, f"Gemini-Fehler in Batch {b + 1}: {e} ({updated} Tracks bereits ergänzt)"
        if b < total_batches - 1:
            time.sleep(2.0)

    return df, f"Gemini hat {updated} unklare Tracks ergänzt. Bitte Tabelle kurz prüfen."
