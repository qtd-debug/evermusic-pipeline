"""Gradio UI & entry point for the Evermusic Cloud-Pipeline."""

from __future__ import annotations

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

CUSTOM_CSS = """
.step-card {
    border: 1px solid var(--border-color-primary);
    border-radius: 12px;
    padding: 16px 18px;
    margin-bottom: 14px;
    background: var(--background-fill-secondary);
}
.step-header h3 {
    margin-top: 0 !important;
    margin-bottom: 4px !important;
}
.step-header p {
    margin-top: 0 !important;
    opacity: 0.85;
}
"""


def refresh_drive_and_subfolders(source_dir: str):
    """Refresh top-level MyDrive folders, source status, and album/subfolder choices."""
    drive_folders = list_drive_folders()
    subs = list_subfolders_choices(source_dir)
    status = inspect_source_dir(source_dir)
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
    status = inspect_source_dir(new_source)
    return new_source, gr.update(choices=subs, value=subs[0]), status


def on_source_dir_check(source_dir: str):
    """Check manually entered source path and refresh subfolder choices."""
    subs = list_subfolders_choices(source_dir)
    status = inspect_source_dir(source_dir)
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
            "✅ Durchgang abgeschlossen! Tabelle wurde automatisch geleert – "
            "klicke jetzt auf „🔍 Schritt 2: Ausgewählten Ordner scannen“ für den nächsten Batch."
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


def create_app() -> gr.Blocks:
    """Build and return the guided 4-step Gradio Blocks application."""
    has_gemini_key = bool(load_gemini_api_key())
    initial_drive_folders = list_drive_folders()
    initial_subs = list_subfolders_choices(DEFAULT_SOURCE_DIR)
    initial_status = inspect_source_dir(DEFAULT_SOURCE_DIR)

    with gr.Blocks(title="Evermusic Library Pipeline") as demo:
        gr.Markdown(
            """
            # 🎵 Evermusic Cloud-Pipeline
            **Sicherer Read-Only-Workflow:** Deine Originaldateien werden **niemals** verändert oder gelöscht.
            Du kannst problemlos mit **2–3 Test-Alben** starten – bereits verarbeitete Tracks werden später automatisch übersprungen.
            """
        )

        with gr.Tab("🎵 Musik verarbeiten"):
            # --- SCHRITT 1 ---
            with gr.Group(elem_classes=["step-card"]):
                gr.Markdown(
                    """
                    ### Schritt 1 · Ordner & Test-Album auswählen
                    Wähle deinen Musik-Ordner aus Google Drive (oder gib den Pfad direkt ein) und entscheide, ob du nur ein Test-Album oder alles scannen willst.
                    """,
                    elem_classes=["step-header"],
                )
                with gr.Row():
                    drive_picker_dd = gr.Dropdown(
                        label="Schnellauswahl aus deinem Google Drive (MyDrive)",
                        choices=initial_drive_folders,
                        value=DEFAULT_SOURCE_DIR if DEFAULT_SOURCE_DIR in initial_drive_folders else None,
                        allow_custom_value=False,
                        interactive=True,
                        scale=4,
                    )
                    refresh_drive_btn = gr.Button("🔄 Drive-Ordner neu laden", scale=1)

                source_status_md = gr.Markdown(initial_status)

                with gr.Row():
                    subfolder_dd = gr.Dropdown(
                        label="Was möchtest du testen / verarbeiten?",
                        choices=initial_subs,
                        value=initial_subs[0],
                        scale=4,
                    )
                    check_src_btn = gr.Button("📂 Unterordner aktualisieren", scale=1)

                with gr.Accordion("📁 Pfade manuell anpassen (Quell- & Zielordner)", open=False):
                    with gr.Row():
                        source_input = gr.Textbox(
                            label="Quellordner (Read-Only Backup)",
                            value=DEFAULT_SOURCE_DIR,
                        )
                        target_input = gr.Textbox(
                            label="Zielordner (fertige Evermusic-Bibliothek)",
                            value=DEFAULT_TARGET_DIR,
                        )

            # --- SCHRITT 2 ---
            with gr.Group(elem_classes=["step-card"]):
                gr.Markdown(
                    """
                    ### Schritt 2 · Scannen & Vorschau erstellen
                    Liest alle vorhandenen Tags und erkennt automatisch, was konvertiert (z. B. FLAC/WAV → MP3) und was verlustfrei übernommen wird.
                    """,
                    elem_classes=["step-header"],
                )
                with gr.Row():
                    max_tracks_num = gr.Number(
                        label="Max. neue Tracks pro Durchgang (0 = alle auf einmal; empfohlen: 200–300)",
                        value=250,
                        minimum=0,
                        step=50,
                        precision=0,
                    )

                with gr.Accordion(
                    "⚙️ Qualitäts- & Scan-Einstellungen (Standard: MP3 320k · Smart-Passthrough aktiv)",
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

                scan_btn = gr.Button("🔍 Schritt 2: Ausgewählten Ordner scannen", variant="primary", size="lg")
                scan_status = gr.Textbox(
                    label="Scan-Ergebnis",
                    value="Noch nicht gescannt – wähle oben deinen Ordner und klicke auf Scannen.",
                    interactive=False,
                )

            # --- SCHRITT 3 ---
            with gr.Group(elem_classes=["step-card"]):
                gr.Markdown(
                    """
                    ### Schritt 3 · Metadaten prüfen & bei Bedarf anpassen
                    Jede Zelle in der Tabelle ist direkt editierbar. Über die Checkbox links bestimmst du, welche Tracks verarbeitet werden.
                    """,
                    elem_classes=["step-header"],
                )
                with gr.Row():
                    gemini_btn = gr.Button(
                        "✨ Unklare Tracks automatisch mit Gemini ergänzen",
                        interactive=has_gemini_key,
                        scale=2,
                    )
                    gemini_hint = gr.Markdown(
                        "✅ Gemini bereit (`GEMINI_API_KEY` aktiv)."
                        if has_gemini_key
                        else "ℹ️ Optional: Für KI-Tagging `GEMINI_API_KEY` in den Colab-Secrets hinterlegen.",
                    )

                with gr.Accordion("✏️ Bulk-Edit & Auswahl (für alle angehakten Zeilen)", open=False):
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
                        select_all_btn = gr.Button("☑️ Alle anhaken")
                        select_none_btn = gr.Button("☐ Alle abwählen")

                preview_df = gr.Dataframe(
                    headers=COLUMNS,
                    datatype=["bool", "str", "str", "str", "str", "str", "str", "str", "str", "str", "str"],
                    interactive=True,
                    label="Track-Vorschau",
                )

            # --- SCHRITT 4 ---
            with gr.Group(elem_classes=["step-card"]):
                gr.Markdown(
                    """
                    ### Schritt 4 · Für Evermusic konvertieren & speichern
                    Erzeugt die saubere Ordnerstruktur (`AlbumArtist/Album/01 - Title.ext`) inklusive komprimierter Cover im Zielordner.
                    """,
                    elem_classes=["step-header"],
                )
                run_btn = gr.Button(
                    "🚀 Schritt 4: Markierte Tracks konvertieren & speichern",
                    variant="primary",
                    size="lg",
                )
                run_log = gr.Textbox(
                    label="Verarbeitungs-Log",
                    lines=10,
                    placeholder="Hier erscheint nach dem Start das Protokoll pro Track...",
                    interactive=False,
                )

            # Event Wiring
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

        with gr.Tab("🧹 Cleanup (Verwaiste Dateien)"):
            with gr.Group(elem_classes=["step-card"]):
                gr.Markdown(
                    """
                    ### Verwaiste Dateien prüfen
                    Findet Dateien in `Musik_Evermusic`, deren Original nicht mehr im Quellordner liegt.
                    Es wird **niemals** etwas automatisch gelöscht – du entscheidest per Haken selbst.
                    """,
                    elem_classes=["step-header"],
                )
                orphan_btn = gr.Button("🔍 Verwaiste Dateien suchen")
                orphan_status = gr.Textbox(label="Status", interactive=False)
                orphan_df = gr.Dataframe(
                    headers=ORPHAN_COLUMNS,
                    datatype=["bool", "str", "str"],
                    interactive=True,
                    label="Gefundene verwaiste Dateien",
                )
                del_btn = gr.Button("🗑️ Markierte aus Musik_Evermusic löschen", variant="stop")
                del_status = gr.Textbox(label="Ergebnis", interactive=False)

                orphan_btn.click(check_orphans, inputs=[source_input, target_input], outputs=[orphan_df, orphan_status])
                del_btn.click(delete_orphans, inputs=[orphan_df, target_input], outputs=[del_status])

    return demo


def main() -> None:
    demo = create_app()
    theme = gr.themes.Soft(primary_hue="indigo", neutral_hue="slate")
    try:
        demo.launch(share=is_colab(), debug=False, theme=theme, css=CUSTOM_CSS)
    except TypeError:
        # Fallback for Gradio 4/5 where theme/css are accepted on Blocks rather than launch()
        demo.launch(share=is_colab(), debug=False)


if __name__ == "__main__":
    main()
