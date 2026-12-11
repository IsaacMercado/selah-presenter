"""Pruebas de la preferencia de fondo predeterminado."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from selah_presenter.backgrounds.settings import (
    BackgroundSettings,
    BackgroundSettingsError,
)


class BackgroundSettingsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "backgrounds.json"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_missing_file_is_empty(self) -> None:
        self.assertEqual(BackgroundSettings(self.path).load(), "")

    def test_roundtrip_absolute_path(self) -> None:
        settings = BackgroundSettings(self.path)
        background = Path(self.temp.name) / "fondo.mp4"
        background.write_bytes(b"x")
        settings.set(background)
        loaded = BackgroundSettings(self.path)
        self.assertEqual(loaded.load(), str(background.resolve()))

    def test_clear_removes_value(self) -> None:
        settings = BackgroundSettings(self.path)
        settings.set(Path(self.temp.name) / "fondo.mp4")
        settings.set(None)
        loaded = BackgroundSettings(self.path)
        self.assertEqual(loaded.load(), "")

    def test_corrupt_file_raises(self) -> None:
        self.path.write_text("no es json", encoding="utf-8")
        with self.assertRaises(BackgroundSettingsError):
            BackgroundSettings(self.path).load()

    def test_non_text_value_raises(self) -> None:
        self.path.write_text('{"background": 3}', encoding="utf-8")
        with self.assertRaises(BackgroundSettingsError):
            BackgroundSettings(self.path).load()


if __name__ == "__main__":
    unittest.main()
