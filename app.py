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
from pipeline.scanner import list_subfolders_choices, scan_library


def list_subfolders(source_dir: str):
    """Gradio callback to populate the subfolder dropdown."""
    subs = list_subfolders_choices(source_dir)
    return gr.update(choices=subs, value=subs[0])


def scan_library_ui(
    source_dir: str,
    target_dir: str,
    subfolder: str,
    codec_choice: str,
    smart_passthrough: bool,
    force_rescan: bool,
    progress=gr.Progress(),
):
    return scan_library(
        source_dir=source_dir,
        target_dir=target_dir,
        subfolder=subfolder,
        codec_choice=codec_choice,
        smart_passthrough=smart_passthrough,
        force_rescan=force_rescan,
        progress=progress,
    )


def enrich_table_ui(df, progress=gr.Progress()):
    return enrich_table_with_gemini(df=df, progress=progress)


def run_processing_ui(df, source_dir: str, target_dir: str, codec_choice: str, progress=gr.Progress()):
    return run_processing(
        df=df,
        source_dir=source_dir,
        target_dir=target_dir,
        codec_choice=codec_choice,
        progress=progress,
    )


def create_app() -> gr.Blocks:
    """Build and return the Gradio Blocks application."""
    has_gemini_key = bool(load_gemini_api_key())

    with gr.Blocks(title="Evermusic Library Pipeline") as demo:
        gr.Markdown("## Evermusic Cloud-Pipeline (Read-Only Backup → Komprimierte Bibliothek)")

        with gr.Row():
            source_input = gr.Textbox(label="Quellordner (Read-Only Backup)", value=DEFAULT_SOURCE_DIR)
            target_input = gr.Textbox(label="Zielordner (für Evermusic)", value=DEFAULT_TARGET_DIR)

        with gr.Tab("1. Scan, Review & Konvertieren"):
            with gr.Row():
                subfolder_dd = gr.Dropdown(
                    label="Bereich / Test-Album",
                    choices=[ALL_FOLDERS_LABEL],
                    value=ALL_FOLDERS_LABEL,
                    scale=3,
                )
                refresh_btn = gr.Button("Ordner laden", scale=1)

            with gr.Row():
                codec_dd = gr.Dropdown(
                    label="Ziel-Codec (für Lossless)",
                    choices=list(CODEC_PROFILES.keys()),
                    value=DEFAULT_CODEC_PROFILE,
                )
                passthrough_cb = gr.Checkbox(
                    label="Smart-Passthrough (Lossy nicht neu kodieren)",
                    value=True,
                )
                rescan_cb = gr.Checkbox(
                    label="Bereits verarbeitete neu scannen (Force)",
                    value=False,
                )

            with gr.Row():
                scan_btn = gr.Button("1. Scannen & Vorschau erstellen", variant="primary")
                gemini_btn = gr.Button(
                    "1b. Nur unklare Tracks mit Gemini ergänzen",
                    interactive=has_gemini_key,
                )

            scan_status = gr.Textbox(label="Status", interactive=False)

            preview_df = gr.Dataframe(
                headers=COLUMNS,
                datatype=["bool", "str", "str", "str", "str", "str", "str", "str", "str", "str", "str"],
                interactive=True,
                label="Vorschau (Alle Felder sind direkt editierbar)",
            )

            run_btn = gr.Button("2. Markierte Tracks konvertieren & speichern", variant="primary")
            run_log = gr.Textbox(label="Verarbeitungs-Log", lines=10, interactive=False)

            refresh_btn.click(list_subfolders, inputs=[source_input], outputs=[subfolder_dd])
            scan_btn.click(
                scan_library_ui,
                inputs=[source_input, target_input, subfolder_dd, codec_dd, passthrough_cb, rescan_cb],
                outputs=[preview_df, scan_status],
            )
            gemini_btn.click(enrich_table_ui, inputs=[preview_df], outputs=[preview_df, scan_status])
            run_btn.click(
                run_processing_ui,
                inputs=[preview_df, source_input, target_input, codec_dd],
                outputs=[run_log],
            )

        with gr.Tab("2. Cleanup-Check (Verwaiste Dateien)"):
            gr.Markdown("Findet Dateien in `Musik_Evermusic`, deren Original nicht mehr in `Musik_Originale` liegt.")
            orphan_btn = gr.Button("Verwaiste Dateien suchen")
            orphan_status = gr.Textbox(label="Status", interactive=False)
            orphan_df = gr.Dataframe(
                headers=ORPHAN_COLUMNS,
                datatype=["bool", "str", "str"],
                interactive=True,
            )
            del_btn = gr.Button("Markierte aus Musik_Evermusic löschen", variant="stop")
            del_status = gr.Textbox(label="Ergebnis", interactive=False)

            orphan_btn.click(check_orphans, inputs=[source_input, target_input], outputs=[orphan_df, orphan_status])
            del_btn.click(delete_orphans, inputs=[orphan_df, target_input], outputs=[del_status])

    return demo


def main() -> None:
    demo = create_app()
    demo.launch(share=is_colab(), debug=False)


if __name__ == "__main__":
    main()
