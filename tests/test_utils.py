"""Unit tests for sanitization, coercion, and numeric tag parsing."""

from __future__ import annotations

import unittest

from pipeline.utils import clean_str, parse_num_pair, sanitize, to_bool


class TestCleanStr(unittest.TestCase):
    def test_handles_none_and_nan(self) -> None:
        self.assertEqual(clean_str(None, "fallback"), "fallback")
        self.assertEqual(clean_str(float("nan"), "fallback"), "fallback")
        self.assertEqual(clean_str("NaN", "fallback"), "fallback")
        self.assertEqual(clean_str("none", "fallback"), "fallback")
        self.assertEqual(clean_str("   ", "fallback"), "fallback")
        self.assertEqual(clean_str("<NA>", "fallback"), "fallback")

    def test_trims_valid_values(self) -> None:
        self.assertEqual(clean_str("  Daft Punk  "), "Daft Punk")
        self.assertEqual(clean_str(42), "42")


class TestToBool(unittest.TestCase):
    def test_booleans_and_strings(self) -> None:
        self.assertTrue(to_bool(True))
        self.assertFalse(to_bool(False))
        for truthy in ("true", "True", "1", "yes", "JA", " ja "):
            self.assertTrue(to_bool(truthy), f"Expected True for {truthy!r}")
        for falsy in ("false", "0", "no", "nein", "", None):
            self.assertFalse(to_bool(falsy), f"Expected False for {falsy!r}")


class TestSanitize(unittest.TestCase):
    def test_strips_illegal_chars_and_trailing_dots(self) -> None:
        self.assertEqual(sanitize('AC/DC: "Back*In?Black"...'), "ACDC BackInBlack")
        self.assertEqual(sanitize("Track\x00\x1f  Name"), "Track Name")

    def test_collapses_whitespace_and_truncates(self) -> None:
        self.assertEqual(sanitize("  Hello   \t  World  "), "Hello World")
        long_name = "A" * 200
        self.assertEqual(len(sanitize(long_name, max_len=50)), 50)

    def test_fallback_on_empty_or_nan(self) -> None:
        self.assertEqual(sanitize("///...", fallback="Unknown Artist"), "Unknown Artist")
        self.assertEqual(sanitize(float("nan"), fallback="_Singles"), "_Singles")
        self.assertEqual(sanitize(None, fallback="Unknown"), "Unknown")


class TestParseNumPair(unittest.TestCase):
    def test_parses_pairs_and_singles(self) -> None:
        self.assertEqual(parse_num_pair("3/12"), ("3", 12))
        self.assertEqual(parse_num_pair("02\\10"), ("02", 10))
        self.assertEqual(parse_num_pair("7"), ("7", 0))
        self.assertEqual(parse_num_pair("Disc 2 of 3"), ("23", 0))
        self.assertEqual(parse_num_pair(""), ("", 0))
        self.assertEqual(parse_num_pair(None), ("", 0))


if __name__ == "__main__":
    unittest.main()
