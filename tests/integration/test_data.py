"""Pruebas de integración con el corpus real, si está disponible."""

from __future__ import annotations

import unittest

from selah_presenter.bible import BibleManager
from selah_presenter.config import (
    BIBLE_PATH,
    BIBLE_SETTINGS_PATH,
    BIBLES_DIR,
    EXT_XML_PATH,
    LETTERS_DIR,
    MEDIA_DIR,
)
from selah_presenter.library import HymnLibrary

HYMN_DATA_AVAILABLE = all(
    path.exists() for path in (EXT_XML_PATH, LETTERS_DIR, MEDIA_DIR)
)
BIBLE_DATA_AVAILABLE = BIBLE_PATH.exists()


@unittest.skipUnless(HYMN_DATA_AVAILABLE, "corpus de himnos no disponible")
class HymnLibraryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.library = HymnLibrary(EXT_XML_PATH, LETTERS_DIR, MEDIA_DIR)

    def test_hymn_count(self) -> None:
        self.assertEqual(len(self.library.hymns), 614)

    def test_search_by_number(self) -> None:
        results = self.library.search("570")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].num, "570")

    def test_first_hymn_has_slides_and_audio(self) -> None:
        hymn = self.library.hymns[0]
        self.assertEqual(hymn.num, "1")
        self.assertGreater(len(hymn.slides), 0)
        self.assertTrue(hymn.slides[0].image.exists())
        self.assertIsNotNone(hymn.audio)
        self.assertTrue(hymn.audio.exists())


@unittest.skipUnless(BIBLE_DATA_AVAILABLE, "Biblia JSON no disponible")
class BibleDataTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.manager = BibleManager(BIBLES_DIR, BIBLE_PATH, BIBLE_SETTINGS_PATH)
        cls.json = next(
            version for version in cls.manager.versions if version.meta.id == "rv1960"
        )

    @classmethod
    def tearDownClass(cls) -> None:
        for version in cls.manager.versions:
            close = getattr(version, "close", None)
            if close is not None:
                close()

    def test_bible_available(self) -> None:
        self.assertIsNotNone(self.json)

    def test_known_verse(self) -> None:
        book = next(book for book in self.json.books() if book.name == "San Juan")
        text = self.json.verse(book.number, 3, 16)
        self.assertIn("de tal manera amó Dios", text)

    def test_reference(self) -> None:
        book = next(book for book in self.json.books() if book.name == "San Juan")
        self.assertEqual(self.json.reference(book.number, 3, 16), "Jn 3:16")


if __name__ == "__main__":
    unittest.main()
