"""Unit tests for filename fallback parsing and subfolder discovery."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pipeline.config import ALL_FOLDERS_LABEL
from pipeline.scanner import fallback_parse_filename, list_subfolders_choices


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


if __name__ == "__main__":
    unittest.main()
