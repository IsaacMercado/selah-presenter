"""Pruebas del descubrimiento de fondos, sin wx."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from selah_presenter.backgrounds.library import (
    discover_backgrounds,
    import_background,
)


class BackgroundLibraryTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.user = self.root / "user"
        self.legacy = self.root / "legacy"
        self.user.mkdir()
        self.legacy.mkdir()

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_discovers_videos_and_images(self) -> None:
        (self.user / "a.mp4").write_bytes(b"v")
        (self.user / "b.png").write_bytes(b"i")
        (self.user / "nota.txt").write_text("ignorar", encoding="utf-8")
        assets = discover_backgrounds([self.user, self.legacy])
        self.assertEqual([asset.path.name for asset in assets], ["a.mp4", "b.png"])
        self.assertTrue(assets[0].is_video)
        self.assertFalse(assets[1].is_video)

    def test_user_directory_wins_on_duplicate_names(self) -> None:
        (self.user / "fondo.mp4").write_bytes(b"user")
        (self.legacy / "fondo.mp4").write_bytes(b"legacy")
        assets = discover_backgrounds([self.user, self.legacy])
        self.assertEqual(len(assets), 1)
        self.assertEqual(assets[0].path, self.user / "fondo.mp4")

    def test_missing_directories_are_ignored(self) -> None:
        self.assertEqual(discover_backgrounds([self.root / "nope"]), [])

    def test_import_copies_without_overwriting(self) -> None:
        source = self.root / "elegida.png"
        source.write_bytes(b"imagen")
        first = import_background(source, self.user)
        second = import_background(source, self.user)
        self.assertEqual(first.name, "elegida.png")
        self.assertEqual(second.name, "elegida-1.png")
        self.assertEqual(first.read_bytes(), b"imagen")


if __name__ == "__main__":
    unittest.main()
