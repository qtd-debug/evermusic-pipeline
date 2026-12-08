"""Unit tests for atomic index persistence, collision resolution, and orphan cleanup."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pipeline.gemini_client import parse_gemini_json
from pipeline.index_store import (
    find_orphans,
    get_index_path,
    load_index,
    remove_orphan_rows,
    resolve_collision,
    save_index_atomic,
)
from pipeline.processor import build_target_path, validate_source_target_dirs


class TestIndexStore(unittest.TestCase):
    def test_atomic_save_and_load_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tgt = Path(td)
            payload = {
                "Artist/Album/01.flac": {
                    "sig": "12345_1700000000",
                    "target_rel": "Artist/Album/01 - Song.mp3",
                    "codec": ".mp3",
                }
            }
            save_index_atomic(tgt, payload)
            self.assertTrue(get_index_path(tgt).exists())
            self.assertFalse(get_index_path(tgt).with_suffix(".json.tmp").exists())
            self.assertEqual(load_index(tgt), payload)

    def test_load_missing_or_corrupted_returns_empty_dict(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tgt = Path(td)
            self.assertEqual(load_index(tgt), {})
            get_index_path(tgt).write_text("{not valid json", encoding="utf-8")
            self.assertEqual(load_index(tgt), {})


class TestCollisionResolution(unittest.TestCase):
    def test_no_collision_returns_original_path(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tgt = Path(td)
            out_path = tgt / "Artist" / "Album" / "01 - Track.mp3"
            resolved = resolve_collision(out_path, "src/01.flac", {}, tgt)
            self.assertEqual(resolved, out_path)

    def test_same_owner_overwrites_in_place(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tgt = Path(td)
            out_path = tgt / "Artist" / "Album" / "01 - Track.mp3"
            out_path.parent.mkdir(parents=True)
            out_path.write_bytes(b"existing")
            index = {"src/01.flac": {"target_rel": "Artist/Album/01 - Track.mp3"}}

            resolved = resolve_collision(out_path, "src/01.flac", index, tgt)
            self.assertEqual(resolved, out_path)

    def test_different_owner_appends_incrementing_suffix(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tgt = Path(td)
            out_path = tgt / "Artist" / "Album" / "01 - Track.mp3"
            out_path.parent.mkdir(parents=True)
            out_path.write_bytes(b"existing-1")
            second_path = tgt / "Artist" / "Album" / "01 - Track (2).mp3"
            second_path.write_bytes(b"existing-2")

            index = {
                "src/a.flac": {"target_rel": "Artist/Album/01 - Track.mp3"},
                "src/b.flac": {"target_rel": "Artist/Album/01 - Track (2).mp3"},
            }
            resolved = resolve_collision(out_path, "src/c.flac", index, tgt)
            self.assertEqual(resolved, tgt / "Artist" / "Album" / "01 - Track (3).mp3")

    def test_index_only_claim_also_prevents_collision(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tgt = Path(td)
            out_path = tgt / "Artist" / "Album" / "01 - Track.mp3"
            index = {"src/a.flac": {"target_rel": "Artist/Album/01 - Track.mp3"}}

            resolved = resolve_collision(out_path, "src/b.flac", index, tgt)
            self.assertEqual(resolved, tgt / "Artist" / "Album" / "01 - Track (2).mp3")

    def test_reserved_in_flight_targets_prevent_parallel_collision(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tgt = Path(td)
            out_path = tgt / "Artist" / "Album" / "01 - Track.mp3"
            reserved = {"Artist/Album/01 - Track.mp3"}

            resolved = resolve_collision(out_path, "src/b.flac", {}, tgt, reserved=reserved)
            self.assertEqual(resolved, tgt / "Artist" / "Album" / "01 - Track (2).mp3")


class TestOrphanCleanup(unittest.TestCase):
    def test_find_and_remove_orphans_without_touching_valid_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "Musik_Originale"
            tgt = Path(td) / "Musik_Evermusic"
            (src / "Keep").mkdir(parents=True)
            (src / "Keep" / "ok.flac").write_bytes(b"ok")

            keep_tgt = tgt / "Keep" / "Album" / "01 - Keep.mp3"
            keep_tgt.parent.mkdir(parents=True)
            keep_tgt.write_bytes(b"mp3-ok")

            orphan_tgt = tgt / "Gone" / "OldAlbum" / "01 - Gone.mp3"
            orphan_tgt.parent.mkdir(parents=True)
            orphan_tgt.write_bytes(b"mp3-gone")

            save_index_atomic(
                tgt,
                {
                    "Keep/ok.flac": {"sig": "2_1", "target_rel": "Keep/Album/01 - Keep.mp3", "codec": ".mp3"},
                    "Gone/deleted.flac": {"sig": "2_1", "target_rel": "Gone/OldAlbum/01 - Gone.mp3", "codec": ".mp3"},
                },
            )

            orphans = find_orphans(src, tgt)
            self.assertEqual(len(orphans), 1)
            self.assertEqual(orphans[0]["Evermusic-Pfad"], "Gone/OldAlbum/01 - Gone.mp3")

            deleted = remove_orphan_rows(orphans, tgt)
            self.assertEqual(deleted, 1)
            self.assertFalse(orphan_tgt.exists())
            self.assertFalse((tgt / "Gone").exists())  # empty parent dirs pruned
            self.assertTrue(keep_tgt.exists())
            self.assertEqual(list(load_index(tgt).keys()), ["Keep/ok.flac"])


class TestBuildTargetPath(unittest.TestCase):
    def test_standard_album_multidisc_and_singles(self) -> None:
        root = Path("/tgt")
        self.assertEqual(
            build_target_path(root, "Daft Punk", "Daft Punk", "Discovery", "", "01", "One More Time", ".mp3"),
            Path("/tgt/Daft Punk/Discovery/01 - One More Time.mp3"),
        )
        self.assertEqual(
            build_target_path(root, "Various Artists", "Artist X", "Comp", "2", "04", "Track", ".m4a"),
            Path("/tgt/Various Artists/Comp/2-04 - Track.m4a"),
        )
        self.assertEqual(
            build_target_path(root, "Various Artists", "Bonobo", "_Singles", "", "", "Kerala", ".mp3"),
            Path("/tgt/Bonobo/_Singles/Kerala.mp3"),
        )


class TestSafetyAndGeminiParsing(unittest.TestCase):
    def test_validate_source_target_dirs_blocks_overlap(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            src = base / "Musik_Originale"
            tgt = base / "Musik_Evermusic"
            self.assertIsNone(validate_source_target_dirs(src, tgt))
            self.assertIsNotNone(validate_source_target_dirs(src, src))
            self.assertIsNotNone(validate_source_target_dirs(src, src / "nested"))
            self.assertIsNotNone(validate_source_target_dirs(tgt / "nested", tgt))

    def test_parse_gemini_json_handles_plain_and_fenced(self) -> None:
        self.assertEqual(parse_gemini_json('{"a.flac": {"title": "X"}}'), {"a.flac": {"title": "X"}})
        fenced = '```json\n{"a.flac": {"title": "Y"}}\n```'
        self.assertEqual(parse_gemini_json(fenced), {"a.flac": {"title": "Y"}})
        with self.assertRaises(ValueError):
            parse_gemini_json('["not", "a", "dict"]')


if __name__ == "__main__":
    unittest.main()
