"""Pruebas del filtro de fuentes de texto."""

from __future__ import annotations

import unittest

from selah_presenter.font_utils import filter_text_fonts, is_text_font


class FontUtilsTest(unittest.TestCase):
    def test_accepts_text_fonts(self) -> None:
        for name in (
            "DejaVu Sans",
            "Arial",
            "Noto Sans",
            "Georgia",
            "Liberation Serif",
        ):
            with self.subTest(name=name):
                self.assertTrue(is_text_font(name))

    def test_rejects_symbol_and_icon_fonts(self) -> None:
        for name in (
            "Noto Sans Symbols",
            "Noto Sans Symbols SemiBold",
            "Noto Color Emoji",
            "Font Awesome 6 Free",
            "Material Icons",
            "Noto Music",
            "Noto Sans Math",
            "Webdings",
            "Wingdings",
            "Segoe UI Symbol",
        ):
            with self.subTest(name=name):
                self.assertFalse(is_text_font(name))

    def test_filter_is_sorted_and_unique(self) -> None:
        fonts = filter_text_fonts(
            ["Noto Sans Symbols", "Georgia", "Arial", "Georgia", " "]
        )
        self.assertEqual(fonts, ["Arial", "Georgia"])


if __name__ == "__main__":
    unittest.main()
