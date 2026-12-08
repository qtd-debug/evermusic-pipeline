"""Unit tests for filename fallback parsing and subfolder discovery."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pipeline.config import ALL_FOLDERS_LABEL
from pipeline.scanner import (
    fallback_parse_filename,
    inspect_source_dir,
    list_drive_folders,
    list_subfolders_choices,
    walk_audio_files,
)


class TestFallbackParseFilename(unittest.TestCase):
    def test_disc_and_track_with_artist_and_title(self) -> None:
        artist, title, disc, track = fallback_parse_filename(Path("2-03 - Daft Punk - Aerodynamic.flac"))
        self.assertEqual((artist, title, disc, track), ("Daft Punk", "Aerodynamic", "2", "03"))

    def test_disc_dot_track_without_artist(self) -> None:
        artist, title, disc, track = fallback_parse_filename(Path("1.5_Digital Love.wav"))
        self.assertEqual((artist, title, disc, track), ("", "Digital Love", "1", "05"))

    def test_track_only_with_artist_and_title(self) -> None:
        artist, title, disc, track = fallback_parse_filename(Path("7 - Miles Davis - So What.aiff"))
        self.assertEqual((artist, title, disc, track), ("Miles Davis", "So What", "", "07"))

    def test_track_only_without_artist(self) -> None:
        artist, title, disc, track = fallback_parse_filename(Path("01. Intro Track.mp3"))
        self.assertEqual((artist, title, disc, track), ("", "Intro Track", "", "01"))

    def test_artist_and_title_without_track(self) -> None:
        artist, title, disc, track = fallback_parse_filename(Path("Bonobo - Kerala.mp3"))
        self.assertEqual((artist, title, disc, track), ("Bonobo", "Kerala", "", ""))

    def test_plain_title_only(self) -> None:
        artist, title, disc, track = fallback_parse_filename(Path("Untitled Demo.wav"))
        self.assertEqual((artist, title, disc, track), ("", "Untitled Demo", "", ""))


class TestListSubfoldersChoices(unittest.TestCase):
    def test_lists_two_levels_and_ignores_hidden(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "Artist A" / "Album 1").mkdir(parents=True)
            (root / "Artist A" / ".hidden_album").mkdir(parents=True)
            (root / ".git").mkdir(parents=True)
            (root / "Artist B").mkdir(parents=True)
            (root / "loose.flac").write_bytes(b"")

            choices = list_subfolders_choices(str(root))
            self.assertEqual(
                choices,
                [ALL_FOLDERS_LABEL, "Artist A", "Artist A/Album 1", "Artist B"],
            )

    def test_missing_dir_returns_default_only(self) -> None:
        self.assertEqual(list_subfolders_choices("/nonexistent/path/xyz"), [ALL_FOLDERS_LABEL])


class TestDriveAndSourceHelpers(unittest.TestCase):
    def test_list_drive_folders_filters_hidden_and_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "Musik_Originale").mkdir()
            (root / "Test_Alben").mkdir()
            (root / ".hidden").mkdir()
            (root / "readme.txt").write_text("hi", encoding="utf-8")

            folders = list_drive_folders(str(root))
            self.assertEqual(
                folders,
                [str(root / "Musik_Originale"), str(root / "Test_Alben")],
            )

    def test_inspect_source_dir_missing_and_ready(self) -> None:
        self.assertIn("⚠️", inspect_source_dir("/nonexistent/folder/123"))
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "Album 1").mkdir()
            (root / "Album 2").mkdir()
            (root / "single.flac").write_bytes(b"")
            status = inspect_source_dir(str(root))
            self.assertIn("✅", status)
            self.assertIn("2 Unterordner", status)
            self.assertIn("1 direkte Audiodateien", status)

    def test_walk_audio_files_follows_symlinks_avoids_cycles_and_sorts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            picard = root / "Music Libary (Picard)" / "Artist B"
            picard.mkdir(parents=True)
            (picard / "02.flac").write_bytes(b"")
            (picard / "._02.flac").write_bytes(b"")
            (picard / "album.cue").write_text("", encoding="utf-8")

            ext_album = root / "External_Album"
            ext_album.mkdir()
            (ext_album / "01.mp3").write_bytes(b"")

            scan_dir = root / "MUSIC"
            scan_dir.mkdir()
            (scan_dir / "Linked_Picard").symlink_to(root / "Music Libary (Picard)")
            (scan_dir / "Artist A").symlink_to(ext_album)
            # Symlink cycle back to scan_dir
            (scan_dir / "Cycle").symlink_to(scan_dir)

            files, cue_folders, errors = walk_audio_files(scan_dir)
            self.assertEqual(errors, [])
            self.assertEqual([f.name for f in files], ["01.mp3", "02.flac"])
            self.assertEqual(len(cue_folders), 1)


if __name__ == "__main__":
    unittest.main()
