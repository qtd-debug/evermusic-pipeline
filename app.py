"""Gradio UI & entry point for the Evermusic Cloud-Pipeline (Are.na Design Language)."""

from __future__ import annotations

import inspect

import gradio as gr

from pipeline.config import (
    ALL_FOLDERS_LABEL,
    CODEC_PROFILES,
    COLUMNS,
    DEFAULT_CODEC_PROFILE,
    DEFAULT_SOURCE_DIR,
    DEFAULT_TARGET_DIR,
    ORPHAN_COLUMNS,
    is_colab,
    load_gemini_api_key,
)
from pipeline.gemini_client import enrich_table_with_gemini
from pipeline.index_store import check_orphans, delete_orphans
from pipeline.processor import run_processing
from pipeline.scanner import (
    inspect_source_dir,
    list_drive_folders,
    list_subfolders_choices,
    scan_library,
)
from pipeline.utils import clean_str, to_bool

ARENA_FONT_SANS = [
    "Helvetica Neue",
    "Inter",
    "-apple-system",
    "BlinkMacSystemFont",
    "Helvetica",
    "Arial",
    "sans-serif",
]
ARENA_FONT_MONO = [
    "ui-monospace",
    "SFMono-Regular",
    "SF Mono",
    "Menlo",
    "Monaco",
    "Consolas",
    "monospace",
]

CUSTOM_CSS = """
/* === Are.na Minimalist Design System === */
:root,
.gradio-container,
.dark .gradio-container {
    --body-background-fill: #ffffff !important;
    --background-fill-primary: #ffffff !important;
    --background-fill-secondary: #fafafa !important;
    --border-color-primary: #e5e5e5 !important;
    --border-color-accent: #111111 !important;
    --body-text-color: #1a1a1a !important;
    --body-text-color-subdued: #666666 !important;
    --block-background-fill: #ffffff !important;
    --block-border-color: #e5e5e5 !important;
    --block-border-width: 1px !important;
    --block-radius: 2px !important;
    --block-shadow: none !important;
    --block-label-text-color: #666666 !important;
    --block-label-background-fill: transparent !important;
    --block-title-text-color: #1a1a1a !important;
    --input-background-fill: #ffffff !important;
    --input-border-color: #d8d8d8 !important;
    --input-border-color-focus: #111111 !important;
    --input-border-width: 1px !important;
    --input-radius: 2px !important;
    --input-shadow: none !important;
    --input-shadow-focus: none !important;
    --button-primary-background-fill: #111111 !important;
    --button-primary-background-fill-hover: #2a2a2a !important;
    --button-primary-border-color: #111111 !important;
    --button-primary-text-color: #ffffff !important;
    --button-secondary-background-fill: #ffffff !important;
    --button-secondary-background-fill-hover: #f5f5f5 !important;
    --button-secondary-border-color: #d8d8d8 !important;
    --button-secondary-text-color: #1a1a1a !important;
    --button-cancel-background-fill: #ffffff !important;
    --button-cancel-background-fill-hover: #fef2f2 !important;
    --button-cancel-border-color: #d98282 !important;
    --button-cancel-text-color: #b42318 !important;
    --button-border-width: 1px !important;
    --button-large-radius: 2px !important;
    --button-small-radius: 2px !important;
    --shadow-drop: none !important;
    --shadow-drop-lg: none !important;
    --shadow-inset: none !important;
    --color-accent: #111111 !important;
    --color-accent-soft: #f5f5f5 !important;
    --table-border-color: #e5e5e5 !important;
    --table-even-background-fill: #ffffff !important;
    --table-odd-background-fill: #fafafa !important;
    --table-row-focus: #f3f4f6 !important;
    --checkbox-background-color-selected: #111111 !important;
    --checkbox-border-color-selected: #111111 !important;
    --checkbox-border-color: #cfcfcf !important;
    --checkbox-border-radius: 2px !important;
    --slider-color: #111111 !important;
}

body,
.gradio-container {
    background-color: #ffffff !important;
    color: #1a1a1a !important;
    font-family: "Helvetica Neue", Inter, -apple-system, BlinkMacSystemFont, Helvetica, Arial, sans-serif !important;
    -webkit-font-smoothing: antialiased;
}

.gradio-container {
    max-width: 1120px !important;
    margin: 0 auto !important;
    padding: 28px 24px 64px 24px !important;
}

/* Strip residual shadows and large radii across Gradio 4/5/6 */
.gradio-container * {
    box-shadow: none !important;
}

/* Top Bar */
.arena-topbar {
    border-bottom: 1px solid #e5e5e5;
    padding-bottom: 18px;
    margin-bottom: 24px;
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
    gap: 12px 24px;
}

.arena-brand {
    display: flex;
    flex-direction: column;
    gap: 4px;
}

.arena-title {
    font-size: 20px;
    font-weight: 500;
    letter-spacing: -0.02em;
    color: #111111;
    margin: 0;
    line-height: 1.2;
}

.arena-subtitle {
    font-size: 13px;
    color: #666666;
    margin: 0;
    line-height: 1.45;
}

.arena-meta-strip {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
}

.arena-pill {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Monaco, Consolas, monospace;
    font-size: 11px;
    letter-spacing: 0.03em;
    color: #444444;
    background: #fafafa;
    border: 1px solid #e5e5e5;
    border-radius: 2px;
    padding: 4px 9px;
    line-height: 1.2;
}

.arena-dot {
    font-size: 10px;
    line-height: 1;
}

.arena-dot-green {
    color: #17ac10;
}

.arena-dot-muted {
    color: #999999;
}

/* Tabs */
.gradio-container .tab-nav {
    border-bottom: 1px solid #e5e5e5 !important;
    margin-bottom: 24px !important;
    gap: 24px !important;
    background: transparent !important;
}

.gradio-container .tab-nav button {
    border: none !important;
    border-bottom: 2px solid transparent !important;
    border-radius: 0 !important;
    background: transparent !important;
    color: #777777 !important;
    font-size: 13px !important;
    font-weight: 500 !important;
    letter-spacing: 0.01em !important;
    padding: 10px 2px !important;
    margin-bottom: -1px !important;
    transition: color 0.12s ease, border-color 0.12s ease;
}

.gradio-container .tab-nav button:hover {
    color: #111111 !important;
}

.gradio-container .tab-nav button.selected {
    color: #111111 !important;
    border-bottom: 2px solid #111111 !important;
    background: transparent !important;
}

/* Step Sections */
.arena-section {
    border: 1px solid #e5e5e5 !important;
    border-radius: 2px !important;
    background: #ffffff !important;
    padding: 24px 26px !important;
    margin-bottom: 22px !important;
}

.arena-section > .styler,
.arena-section .form {
    background: transparent !important;
    border: none !important;
}

.arena-step-head {
    border-bottom: 1px solid #efefef;
    padding-bottom: 12px;
    margin-bottom: 18px !important;
}

.arena-step-head-row {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 4px;
}

.arena-step-title {
    font-size: 15px;
    font-weight: 500;
    color: #111111;
    letter-spacing: -0.01em;
    margin: 0;
}

.arena-step-index {
    font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Monaco, Consolas, monospace;
    font-size: 12px;
    color: #777777;
    margin-right: 6px;
}

.arena-step-tag {
    font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Monaco, Consolas, monospace;
    font-size: 11px;
    color: #888888;
    letter-spacing: 0.03em;
}

.arena-step-desc {
    font-size: 13px;
    color: #666666;
    margin: 0;
    line-height: 1.5;
}

/* Status Bars & Inline Hints */
.arena-status-bar {
    background: #fafafa !important;
    border: 1px solid #e5e5e5 !important;
    border-radius: 2px !important;
    padding: 10px 14px !important;
    margin: 10px 0 14px 0 !important;
}

.arena-status-bar p {
    margin: 0 !important;
    font-size: 12.5px !important;
    color: #333333 !important;
    line-height: 1.5 !important;
}

.arena-status-bar code {
    font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Monaco, Consolas, monospace !important;
    font-size: 12px !important;
    background: #f0f0f0 !important;
    color: #1a1a1a !important;
    padding: 1px 5px !important;
    border-radius: 2px !important;
}

.arena-inline-hint {
    display: flex;
    align-items: center;
    padding: 8px 12px !important;
    background: #fafafa !important;
    border: 1px solid #e5e5e5 !important;
    border-radius: 2px !important;
}

.arena-inline-hint p {
    margin: 0 !important;
    font-size: 12.5px !important;
    color: #555555 !important;
}

.arena-inline-hint code {
    font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Monaco, Consolas, monospace !important;
    font-size: 11.5px !important;
    background: #efefef !important;
    padding: 1px 5px !important;
    border-radius: 2px !important;
}

/* Inputs, Dropdowns, Accordions */
.gradio-container label span,
.gradio-container .block > label > span {
    font-size: 12px !important;
    font-weight: 500 !important;
    color: #555555 !important;
    letter-spacing: 0.01em !important;
}

.gradio-container input[type="text"],
.gradio-container input[type="number"],
.gradio-container textarea,
.gradio-container select {
    border: 1px solid #d8d8d8 !important;
    border-radius: 2px !important;
    background: #ffffff !important;
    color: #1a1a1a !important;
    font-size: 13px !important;
}

.gradio-container input:focus,
.gradio-container textarea:focus {
    border-color: #111111 !important;
    outline: none !important;
}

.arena-mono input,
.arena-mono textarea {
    font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Monaco, Consolas, monospace !important;
    font-size: 12.5px !important;
    line-height: 1.55 !important;
    background: #fafafa !important;
    color: #1a1a1a !important;
}

/* Buttons */
.gradio-container button.primary {
    background: #111111 !important;
    color: #ffffff !important;
    border: 1px solid #111111 !important;
    border-radius: 2px !important;
    font-size: 13px !important;
    font-weight: 500 !important;
    letter-spacing: 0.01em !important;
    padding: 10px 18px !important;
    transition: background-color 0.12s ease;
}

.gradio-container button.primary:hover {
    background: #2b2b2b !important;
    border-color: #2b2b2b !important;
}

.gradio-container button.secondary {
    background: #ffffff !important;
    color: #1a1a1a !important;
    border: 1px solid #d8d8d8 !important;
    border-radius: 2px !important;
    font-size: 12.5px !important;
    font-weight: 500 !important;
    padding: 9px 14px !important;
    transition: background-color 0.12s ease, border-color 0.12s ease;
}

.gradio-container button.secondary:hover {
    background: #f5f5f5 !important;
    border-color: #b8b8b8 !important;
}

.gradio-container button.stop {
    background: #ffffff !important;
    color: #b42318 !important;
    border: 1px solid #d98282 !important;
    border-radius: 2px !important;
    font-size: 13px !important;
    font-weight: 500 !important;
    padding: 10px 18px !important;
    transition: background-color 0.12s ease, border-color 0.12s ease;
}

.gradio-container button.stop:hover {
    background: #fef2f2 !important;
    border-color: #b42318 !important;
}

/* Accordions */
.gradio-container .accordion {
    border: 1px solid #e5e5e5 !important;
    border-radius: 2px !important;
    background: #fafafa !important;
    margin-top: 12px !important;
    margin-bottom: 12px !important;
}

.gradio-container .accordion > button {
    font-size: 12.5px !important;
    font-weight: 500 !important;
    color: #444444 !important;
    padding: 10px 14px !important;
}

/* Dataframe */
.gradio-container table {
    border-collapse: collapse !important;
    font-size: 12.5px !important;
}

.gradio-container th {
    background: #fafafa !important;
    color: #555555 !important;
    font-weight: 500 !important;
    border-bottom: 1px solid #e5e5e5 !important;
    font-size: 11.5px !important;
    letter-spacing: 0.02em !important;
}

.gradio-container td {
    border-color: #efefef !important;
    color: #1a1a1a !important;
}

/* Footer subtle */
.gradio-container footer {
    margin-top: 32px !important;
    opacity: 0.55;
}
"""


def _format_source_status(raw: str) -> str:
    """Format inspect_source_dir output in calm Are.na typography without emojis."""
    text = raw.strip()
    if text.startswith("✅"):
        body = text[1:].strip()
        return f'<span class="arena-dot arena-dot-green">●</span> {body}'
    if text.startswith("⚠️"):
        body = text[1:].strip()
        return f'<span class="arena-dot arena-dot-muted">○</span> {body}'
    return f'<span class="arena-dot arena-dot-muted">○</span> {text}'


def _step_header_html(index: str, title: str, tag: str, description: str) -> str:
    """Render a typographic 01–04 step header in Are.na style."""
    return (
        '<div class="arena-step-head">'
        '<div class="arena-step-head-row">'
        f'<h3 class="arena-step-title"><span class="arena-step-index">{index} /</span>{title}</h3>'
        f'<span class="arena-step-tag">{tag}</span>'
        "</div>"
        f'<p class="arena-step-desc">{description}</p>'
        "</div>"
    )


def build_arena_theme() -> gr.themes.Base:
    """Create a calm monochrome Are.na-inspired Gradio theme with Gradio 4/5/6 safety."""
    try:
        theme = gr.themes.Base(
            font=ARENA_FONT_SANS,
            font_mono=ARENA_FONT_MONO,
        )
    except TypeError:
        theme = gr.themes.Base()

    try:
        theme = theme.set(
            body_background_fill="#ffffff",
            background_fill_primary="#ffffff",
            background_fill_secondary="#fafafa",
            border_color_primary="#e5e5e5",
            body_text_color="#1a1a1a",
            body_text_color_subdued="#666666",
            block_background_fill="#ffffff",
            block_border_color="#e5e5e5",
            block_border_width="1px",
            block_radius="2px",
            block_shadow="none",
            input_background_fill="#ffffff",
            input_border_color="#d8d8d8",
            input_border_color_focus="#111111",
            input_radius="2px",
            input_shadow="none",
            button_primary_background_fill="#111111",
            button_primary_background_fill_hover="#2a2a2a",
            button_primary_border_color="#111111",
            button_primary_text_color="#ffffff",
            button_secondary_background_fill="#ffffff",
            button_secondary_background_fill_hover="#f5f5f5",
            button_secondary_border_color="#d8d8d8",
            button_secondary_text_color="#1a1a1a",
            button_cancel_background_fill="#ffffff",
            button_cancel_background_fill_hover="#fef2f2",
            button_cancel_border_color="#d98282",
            button_cancel_text_color="#b42318",
            button_large_radius="2px",
            button_small_radius="2px",
            shadow_drop="none",
            shadow_drop_lg="none",
            shadow_inset="none",
        )
    except TypeError:
        # Fallback if a specific Gradio version renames a theme token; CUSTOM_CSS enforces styling.
        pass
    return theme


def refresh_drive_and_subfolders(source_dir: str):
    """Refresh top-level MyDrive folders, source status, and album/subfolder choices."""
    drive_folders = list_drive_folders()
    subs = list_subfolders_choices(source_dir)
    status = _format_source_status(inspect_source_dir(source_dir))
    selected_drive = source_dir if source_dir in drive_folders else None
    return (
        gr.update(choices=drive_folders, value=selected_drive),
        gr.update(choices=subs, value=subs[0]),
        status,
    )


def on_drive_folder_pick(picked_folder: str | None, current_source: str):
    """Apply a quick-picked Drive folder to the source path and refresh its subfolders."""
    new_source = picked_folder or current_source
    subs = list_subfolders_choices(new_source)
    status = _format_source_status(inspect_source_dir(new_source))
    return new_source, gr.update(choices=subs, value=subs[0]), status


def on_source_dir_check(source_dir: str):
    """Check manually entered source path and refresh subfolder choices."""
    subs = list_subfolders_choices(source_dir)
    status = _format_source_status(inspect_source_dir(source_dir))
    return gr.update(choices=subs, value=subs[0]), status


def scan_library_ui(
    source_dir: str,
    target_dir: str,
    subfolder: str,
    codec_choice: str,
    smart_passthrough: bool,
    force_rescan: bool,
    max_tracks: int,
    progress=gr.Progress(),
):
    return scan_library(
        source_dir=source_dir,
        target_dir=target_dir,
        subfolder=subfolder,
        codec_choice=codec_choice,
        smart_passthrough=smart_passthrough,
        force_rescan=force_rescan,
        max_tracks=int(max_tracks or 0),
        progress=progress,
    )


def enrich_table_ui(df, progress=gr.Progress()):
    return enrich_table_with_gemini(df=df, progress=progress)


def run_processing_ui(
    df,
    source_dir: str,
    target_dir: str,
    codec_choice: str,
    max_workers: int,
    force_rescan: bool,
    progress=gr.Progress(),
):
    import pandas as pd

    log = run_processing(
        df=df,
        source_dir=source_dir,
        target_dir=target_dir,
        codec_choice=codec_choice,
        max_workers=int(max_workers or 3),
        force_reprocess=bool(force_rescan),
        progress=progress,
    )
    if log.startswith("Fertig!"):
        empty_df = pd.DataFrame(columns=COLUMNS)
        next_hint = (
            "● Durchgang abgeschlossen — Tabelle automatisch geleert. "
            "Starte „02 / Ordner scannen“ für den nächsten Batch."
        )
        return log, empty_df, next_hint
    return log, df, gr.update()


def bulk_edit_table(df, new_album_artist: str, new_album: str):
    """Overwrite AlbumArtist and/or Album for all currently checked rows."""
    if df is None or len(df) == 0:
        return df, "Tabelle ist leer."
    aa = clean_str(new_album_artist)
    alb = clean_str(new_album)
    if not aa and not alb:
        return df, "Bitte mindestens AlbumArtist oder Album eingeben."
    df = df.copy()
    count = 0
    for idx, row in df.iterrows():
        if to_bool(row["Verarbeiten"]):
            if aa:
                df.at[idx, "AlbumArtist"] = aa
            if alb:
                df.at[idx, "Album"] = alb
            count += 1
    return df, f"Bulk-Edit auf {count} markierte Tracks angewendet."


def set_all_selected(df, selected: bool):
    """Check or uncheck all rows in the preview table."""
    if df is None or len(df) == 0:
        return df
    df = df.copy()
    df["Verarbeiten"] = selected
    return df


def create_app(theme=None, css: str | None = None) -> gr.Blocks:
    """Build and return the guided 4-step Gradio Blocks application in Are.na style."""
    has_gemini_key = bool(load_gemini_api_key())
    initial_drive_folders = list_drive_folders()
    initial_subs = list_subfolders_choices(DEFAULT_SOURCE_DIR)
    initial_status = _format_source_status(inspect_source_dir(DEFAULT_SOURCE_DIR))

    gemini_pill = (
        '<span class="arena-pill"><span class="arena-dot arena-dot-green">●</span>GEMINI AKTIV</span>'
        if has_gemini_key
        else '<span class="arena-pill"><span class="arena-dot arena-dot-muted">○</span>GEMINI INAKTIV</span>'
    )

    blocks_kwargs: dict = {"title": "Evermusic Cloud-Pipeline"}
    if theme is not None:
        blocks_kwargs["theme"] = theme
    if css is not None:
        blocks_kwargs["css"] = css

    with gr.Blocks(**blocks_kwargs) as demo:
        gr.HTML(
            f"""
            <div class="arena-topbar">
                <div class="arena-brand">
                    <h1 class="arena-title">Evermusic Cloud-Pipeline</h1>
                    <p class="arena-subtitle">
                        Read-Only-Workflow für Google Drive → Evermusic. Originaldateien bleiben unverändert;
                        verarbeitete Tracks werden automatisch übersprungen.
                    </p>
                </div>
                <div class="arena-meta-strip">
                    <span class="arena-pill"><span class="arena-dot arena-dot-green">●</span>READ-ONLY QUELLE</span>
                    {gemini_pill}
                    <span class="arena-pill">BATCH · AUTO-SKIP</span>
                </div>
            </div>
            """
        )

        with gr.Tab("Pipeline"):
            # --- 01 / QUELLE ---
            with gr.Group(elem_classes=["arena-section"]):
                gr.HTML(
                    _step_header_html(
                        "01",
                        "Quelle",
                        "READ-ONLY",
                        "Musik-Ordner aus Google Drive wählen und optional auf ein einzelnes Test-Album oder einen Unterordner eingrenzen.",
                    )
                )
                with gr.Row():
                    drive_picker_dd = gr.Dropdown(
                        label="Google Drive Ordner (MyDrive / Computer)",
                        choices=initial_drive_folders,
                        value=DEFAULT_SOURCE_DIR if DEFAULT_SOURCE_DIR in initial_drive_folders else None,
                        allow_custom_value=False,
                        interactive=True,
                        scale=4,
                    )
                    refresh_drive_btn = gr.Button("Drive-Ordner aktualisieren", scale=1)

                source_status_md = gr.Markdown(initial_status, elem_classes=["arena-status-bar"])

                with gr.Row():
                    subfolder_dd = gr.Dropdown(
                        label="Umfang / Unterordner",
                        choices=initial_subs,
                        value=initial_subs[0],
                        scale=4,
                    )
                    check_src_btn = gr.Button("Unterordner prüfen", scale=1)

                with gr.Accordion("Manuelle Pfade — Quell- & Zielordner", open=False):
                    with gr.Row():
                        source_input = gr.Textbox(
                            label="Quellordner (Read-Only Backup)",
                            value=DEFAULT_SOURCE_DIR,
                            elem_classes=["arena-mono"],
                        )
                        target_input = gr.Textbox(
                            label="Zielordner (Evermusic-Bibliothek)",
                            value=DEFAULT_TARGET_DIR,
                            elem_classes=["arena-mono"],
                        )

            # --- 02 / SCAN ---
            with gr.Group(elem_classes=["arena-section"]):
                gr.HTML(
                    _step_header_html(
                        "02",
                        "Scan",
                        "BATCH 250 · SMART-PASSTHROUGH",
                        "Liest vorhandene Audio-Tags und erkennt automatisch Lossless-Konvertierung (FLAC/WAV → MP3) sowie verlustfreies Passthrough.",
                    )
                )
                with gr.Row():
                    max_tracks_num = gr.Number(
                        label="Max. neue Tracks pro Batch (0 = alle · empfohlen: 200–300)",
                        value=250,
                        minimum=0,
                        step=50,
                        precision=0,
                        scale=2,
                    )
                    scan_btn = gr.Button(
                        "02 / Ordner scannen",
                        variant="primary",
                        size="lg",
                        scale=2,
                    )

                with gr.Accordion(
                    "Qualitäts- & Scan-Einstellungen (Standard: MP3 320k · Smart-Passthrough · 3 Worker)",
                    open=False,
                ):
                    with gr.Row():
                        codec_dd = gr.Dropdown(
                            label="Ziel-Codec (für Lossless wie FLAC, WAV, ALAC)",
                            choices=list(CODEC_PROFILES.keys()),
                            value=DEFAULT_CODEC_PROFILE,
                        )
                        passthrough_cb = gr.Checkbox(
                            label="Smart-Passthrough (MP3/AAC/Opus nicht neu kodieren)",
                            value=True,
                        )
                        rescan_cb = gr.Checkbox(
                            label="Bereits verarbeitete Dateien erneut scannen (Force)",
                            value=False,
                        )
                    workers_slider = gr.Slider(
                        label="Parallele Worker beim Konvertieren (empfohlen: 3)",
                        minimum=1,
                        maximum=4,
                        step=1,
                        value=3,
                    )

                scan_status = gr.Textbox(
                    label="Batch-Status",
                    value="○ Noch nicht gescannt — Ordner in 01 wählen und „02 / Ordner scannen“ starten.",
                    interactive=False,
                    elem_classes=["arena-mono"],
                )

            # --- 03 / REVIEW ---
            with gr.Group(elem_classes=["arena-section"]):
                gr.HTML(
                    _step_header_html(
                        "03",
                        "Review",
                        "EDITIERBARE TABELLE",
                        "Alle Zellen sind direkt editierbar. Über die Checkbox links wird festgelegt, welche Tracks im Export verarbeitet werden.",
                    )
                )
                with gr.Row():
                    gemini_btn = gr.Button(
                        "Unklare Tracks mit Gemini ergänzen",
                        interactive=has_gemini_key,
                        scale=2,
                    )
                    gemini_hint = gr.Markdown(
                        '<span class="arena-dot arena-dot-green">●</span> Gemini bereit (`GEMINI_API_KEY` aktiv · `gemini-3.5-flash-lite`).'
                        if has_gemini_key
                        else '<span class="arena-dot arena-dot-muted">○</span> Optional: `GEMINI_API_KEY` in den Colab-Secrets hinterlegen.',
                        elem_classes=["arena-inline-hint"],
                    )

                with gr.Accordion("Bulk-Edit & Auswahl (für alle markierten Zeilen)", open=False):
                    with gr.Row():
                        bulk_aa_input = gr.Textbox(
                            label="AlbumArtist überschreiben (z. B. Various Artists)",
                            placeholder="Leer lassen = unverändert",
                        )
                        bulk_album_input = gr.Textbox(
                            label="Album überschreiben",
                            placeholder="Leer lassen = unverändert",
                        )
                    with gr.Row():
                        bulk_apply_btn = gr.Button("Auf markierte Zeilen anwenden")
                        select_all_btn = gr.Button("Alle auswählen")
                        select_none_btn = gr.Button("Alle abwählen")

                preview_df = gr.Dataframe(
                    headers=COLUMNS,
                    datatype=["bool", "str", "str", "str", "str", "str", "str", "str", "str", "str", "str"],
                    interactive=True,
                    label="Track-Vorschau",
                )

            # --- 04 / EXPORT ---
            with gr.Group(elem_classes=["arena-section"]):
                gr.HTML(
                    _step_header_html(
                        "04",
                        "Export",
                        "ALBUMARTIST / ALBUM / TRACK",
                        "Erzeugt die saubere Evermusic-Ordnerstruktur inklusive komprimierter Cover im Zielordner und leert die Tabelle nach Abschluss.",
                    )
                )
                run_btn = gr.Button(
                    "04 / Markierte Tracks konvertieren & speichern",
                    variant="primary",
                    size="lg",
                )
                run_log = gr.Textbox(
                    label="Verarbeitungs-Log",
                    lines=10,
                    placeholder="Protokoll pro Track erscheint hier nach dem Start...",
                    interactive=False,
                    elem_classes=["arena-mono"],
                )

            # Event Wiring (1:1 preserved)
            refresh_drive_btn.click(
                refresh_drive_and_subfolders,
                inputs=[source_input],
                outputs=[drive_picker_dd, subfolder_dd, source_status_md],
            )
            drive_picker_dd.change(
                on_drive_folder_pick,
                inputs=[drive_picker_dd, source_input],
                outputs=[source_input, subfolder_dd, source_status_md],
            )
            check_src_btn.click(
                on_source_dir_check,
                inputs=[source_input],
                outputs=[subfolder_dd, source_status_md],
            )
            source_input.submit(
                on_source_dir_check,
                inputs=[source_input],
                outputs=[subfolder_dd, source_status_md],
            )
            scan_btn.click(
                scan_library_ui,
                inputs=[source_input, target_input, subfolder_dd, codec_dd, passthrough_cb, rescan_cb, max_tracks_num],
                outputs=[preview_df, scan_status],
            )
            bulk_apply_btn.click(
                bulk_edit_table,
                inputs=[preview_df, bulk_aa_input, bulk_album_input],
                outputs=[preview_df, scan_status],
            )
            select_all_btn.click(lambda df: set_all_selected(df, True), inputs=[preview_df], outputs=[preview_df])
            select_none_btn.click(lambda df: set_all_selected(df, False), inputs=[preview_df], outputs=[preview_df])
            gemini_btn.click(enrich_table_ui, inputs=[preview_df], outputs=[preview_df, scan_status])
            run_btn.click(
                run_processing_ui,
                inputs=[preview_df, source_input, target_input, codec_dd, workers_slider, rescan_cb],
                outputs=[run_log, preview_df, scan_status],
            )

        with gr.Tab("Cleanup"):
            with gr.Group(elem_classes=["arena-section"]):
                gr.HTML(
                    _step_header_html(
                        "05",
                        "Verwaiste Dateien",
                        "MANUELLE PRÜFUNG",
                        "Findet Dateien im Zielordner, deren Original nicht mehr in der Quelle existiert. Es wird nichts automatisch gelöscht — Auswahl erfolgt explizit per Checkbox.",
                    )
                )
                orphan_btn = gr.Button("Verwaiste Dateien suchen")
                orphan_status = gr.Textbox(
                    label="Status",
                    interactive=False,
                    elem_classes=["arena-mono"],
                )
                orphan_df = gr.Dataframe(
                    headers=ORPHAN_COLUMNS,
                    datatype=["bool", "str", "str"],
                    interactive=True,
                    label="Gefundene verwaiste Dateien",
                )
                del_btn = gr.Button(
                    "Markierte Dateien aus Zielordner löschen",
                    variant="stop",
                )
                del_status = gr.Textbox(
                    label="Ergebnis",
                    interactive=False,
                    elem_classes=["arena-mono"],
                )

                orphan_btn.click(check_orphans, inputs=[source_input, target_input], outputs=[orphan_df, orphan_status])
                del_btn.click(delete_orphans, inputs=[orphan_df, target_input], outputs=[del_status])

    return demo


def main() -> None:
    theme = build_arena_theme()
    launch_params = inspect.signature(gr.Blocks.launch).parameters
    if "theme" in launch_params and "css" in launch_params:
        # Gradio 6+: theme and css are passed to launch()
        demo = create_app()
        try:
            demo.launch(share=is_colab(), debug=False, theme=theme, css=CUSTOM_CSS)
            return
        except TypeError:
            pass

    # Gradio 4/5 fallback: theme and css are passed to Blocks()
    try:
        demo = create_app(theme=theme, css=CUSTOM_CSS)
    except TypeError:
        demo = create_app()
    demo.launch(share=is_colab(), debug=False)


if __name__ == "__main__":
    main()
