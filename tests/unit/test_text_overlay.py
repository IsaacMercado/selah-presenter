"""Pruebas del texto superpuesto a video (ASS)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from selah_presenter.ui.text_overlay import (
    build_ass,
    unique_overlay_path,
    write_ass,
)


def _dialogue(ass: str) -> str:
    return next(line for line in ass.splitlines() if line.startswith("Dialogue:"))


class AssTest(unittest.TestCase):
    def test_header_uses_resolution(self) -> None:
        ass = build_ass("Salmo 23:1", "Jehová es mi pastor", 1280, 720)
        self.assertIn("PlayResX: 1280", ass)
        self.assertIn("PlayResY: 720", ass)
        self.assertIn("[V4+ Styles]", ass)
        self.assertIn("[Events]", ass)

    def test_title_and_body(self) -> None:
        ass = build_ass("Título", "Cuerpo del texto", 1920, 1080)
        dialogue = _dialogue(ass)
        self.assertIn("Título", dialogue)
        self.assertIn("Cuerpo del texto", dialogue)
        self.assertIn(r"\N\N", dialogue)
        self.assertIn(r"\b1", dialogue)

    def test_only_body(self) -> None:
        ass = build_ass("", "Solo cuerpo", 1920, 1080)
        dialogue = _dialogue(ass)
        self.assertIn("Solo cuerpo", dialogue)
        self.assertNotIn(r"\b1", dialogue)

    def test_newlines_become_breaks(self) -> None:
        ass = build_ass("T", "línea 1\nlínea 2", 1920, 1080)
        dialogue = _dialogue(ass)
        self.assertIn(r"línea 1\Nlínea 2", dialogue)

    def test_braces_are_neutralized(self) -> None:
        ass = build_ass("{malicioso}", "a{b}c", 1920, 1080)
        self.assertNotIn("{malicioso}", ass)
        self.assertIn("(malicioso)", ass)
        self.assertIn("a(b)c", ass)

    def test_empty_text_rejected(self) -> None:
        with self.assertRaises(ValueError):
            build_ass("", "", 1920, 1080)

    def test_write_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sub" / "texto.ass"
            written = write_ass(path, "T", "B", 1920, 1080)
            self.assertTrue(written.exists())
            self.assertIn("Dialogue:", written.read_text(encoding="utf-8"))

    def test_unique_overlay_paths_do_not_collide(self) -> None:
        base = Path("/tmp/cache/texto.ass")
        first = unique_overlay_path(base)
        second = unique_overlay_path(base)
        self.assertNotEqual(first, second)
        self.assertEqual(first.suffix, ".ass")
        self.assertEqual(first.parent, base.parent)


if __name__ == "__main__":
    unittest.main()
