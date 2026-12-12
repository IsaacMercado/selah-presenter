"""Pruebas del estilo de texto y su persistencia, sin wx."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from selah_presenter.text_style import (
    TextStyle,
    TextStyleError,
    TextStyleStore,
)


class TextStyleTest(unittest.TestCase):
    def test_default_is_valid_and_normalized(self) -> None:
        style = TextStyle()
        style.validate()
        self.assertEqual(style.normalized_color(), "#FFFFFF")
        self.assertEqual(style.ass_color(), "&H00FFFFFF")
        self.assertEqual(style.ass_alignment(), 5)
        self.assertEqual(style.scaled_title_size(720), 55)
        self.assertEqual(style.scaled_body_size(720), 39)

    def test_alignment_and_color(self) -> None:
        style = TextStyle(color="#ff8800", alignment="left")
        style.validate()
        self.assertEqual(style.normalized_color(), "#FF8800")
        self.assertEqual(style.ass_color(), "&H000088FF")
        self.assertEqual(style.ass_alignment(), 4)

    def test_invalid_values(self) -> None:
        for style in (
            TextStyle(color="rojo"),
            TextStyle(alignment="justify"),
            TextStyle(title_size=2),
            TextStyle(body_size=500),
            TextStyle(outline=-1),
            TextStyle(margin_h=50),
            TextStyle(font_family=" "),
            TextStyle(font_family="Noto Sans Symbols"),
        ):
            with self.subTest(style=style), self.assertRaises(ValueError):
                style.validate()


class TextStyleStoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "text_style.json"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_missing_file_uses_defaults(self) -> None:
        store = TextStyleStore(self.path)
        self.assertEqual(store.load(), TextStyle())

    def test_roundtrip(self) -> None:
        store = TextStyleStore(self.path)
        style = TextStyle(
            font_family="Georgia",
            title_size=90,
            body_size=44,
            color="#112233",
            title_bold=False,
            body_bold=True,
            italic=True,
            alignment="right",
            outline=5,
            shadow=1,
            margin_h=10,
            margin_v=12,
        )
        store.save(style)
        loaded = TextStyleStore(self.path)
        self.assertEqual(loaded.load(), style)

    def test_corrupt_file_raises(self) -> None:
        self.path.write_text("no es json", encoding="utf-8")
        with self.assertRaises(TextStyleError):
            TextStyleStore(self.path).load()

    def test_symbol_font_is_replaced_with_default(self) -> None:
        self.path.write_text(
            '{"font_family": "Noto Sans Symbols", "title_size": 99}',
            encoding="utf-8",
        )
        with self.assertLogs("selah_presenter.text_style", level="WARNING"):
            style = TextStyleStore(self.path).load()
        self.assertEqual(style.font_family, TextStyle.font_family)
        self.assertEqual(style.title_size, 99)

    def test_invalid_saved_style_is_rejected(self) -> None:
        self.path.write_text('{"alignment": "justify"}', encoding="utf-8")
        with self.assertRaises(TextStyleError):
            TextStyleStore(self.path).load()


if __name__ == "__main__":
    unittest.main()
