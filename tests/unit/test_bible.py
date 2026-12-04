"""Pruebas del gestor de Biblias y del catálogo MyBible (sin red)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from selah_presenter.bible import BibleManager, JsonBible, MyBibleBible, clean_text
from selah_presenter.mybible_registry import parse_registry
from tests.fixtures import write_json_bible, write_mybible


class MyBibleTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.path = write_mybible(Path(self.temp.name) / "TEST.SQLite3")
        self.bible = MyBibleBible(self.path)

    def tearDown(self) -> None:
        self.bible.close()
        self.temp.cleanup()

    def test_metadata(self) -> None:
        self.assertEqual(self.bible.meta.name, "Biblia de prueba")
        self.assertEqual(self.bible.meta.language, "es")
        self.assertEqual(self.bible.meta.book_count, 2)

    def test_books_and_reference(self) -> None:
        self.assertEqual([book.abbr for book in self.bible.books()], ["Gn", "Jn"])
        self.assertEqual(self.bible.reference(430, 3, 16), "Jn 3:16")

    def test_verses_and_markup(self) -> None:
        self.assertEqual(self.bible.chapter_count(430), 3)
        self.assertEqual(self.bible.verse_count(430, 3), 16)
        self.assertEqual(
            self.bible.verse(430, 3, 16),
            "Porque de tal manera amó Dios.",
        )
        self.assertIn("1. En el principio", self.bible.chapter_text(10, 1))

    def test_clean_text(self) -> None:
        self.assertEqual(clean_text("<pb/>Hola <f>[1]</f> mundo"), "Hola mundo")


class JsonBibleTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        path = write_json_bible(Path(self.temp.name) / "rv.json")
        self.bible = JsonBible(path)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_books_and_verses(self) -> None:
        self.assertEqual(self.bible.meta.id, "rv1960")
        self.assertEqual(self.bible.reference(20, 3, 2), "Jn 3:2")
        self.assertEqual(self.bible.verse(20, 3, 2), "Cuatro")
        self.assertEqual(self.bible.chapter_count(10), 1)


class BibleManagerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.json_path = write_json_bible(root / "rv.json")
        self.bibles_dir = root / "bibles"
        self.bibles_dir.mkdir()
        self.module_path = write_mybible(self.bibles_dir / "TEST.SQLite3")
        self.settings = root / "settings.json"
        self.manager = BibleManager(self.bibles_dir, self.json_path, self.settings)

    def tearDown(self) -> None:
        for version in self.manager.versions:
            close = getattr(version, "close", None)
            if close is not None:
                close()
        self.temp.cleanup()

    def test_lists_json_and_mybible(self) -> None:
        ids = {version.meta.id for version in self.manager.versions}
        self.assertEqual(ids, {"rv1960", "TEST"})

    def test_select_persists(self) -> None:
        self.manager.select("TEST")
        self.assertEqual(self.manager.selected_id(), "TEST")
        self.assertTrue(self.settings.exists())

    def test_install_and_remove(self) -> None:
        source = write_mybible(Path(self.temp.name) / "OTRO.SQLite3")
        version = self.manager.install_file(source)
        self.assertEqual(version.meta.id, "OTRO")
        self.assertTrue((self.bibles_dir / "OTRO.SQLite3").exists())
        self.assertTrue(self.manager.remove("OTRO"))
        self.assertIsNone(self.manager.get("OTRO"))


class RegistryTest(unittest.TestCase):
    def test_filters_spanish_bibles_and_resolves_urls(self) -> None:
        data = {
            "hosts": [{"alias": "mz", "path": "https://example.com/%s.zip"}],
            "downloads": [
                {
                    "abr": "ESV",
                    "fil": "ESV",
                    "bkq": "66",
                    "lng": "es",
                    "des": "Biblia",
                    "siz": "1M",
                    "url": ["{mz}ESV"],
                },
                {
                    "abr": "KJV",
                    "fil": "KJV",
                    "bkq": "66",
                    "lng": "en",
                    "des": "English",
                    "url": ["{mz}KJV"],
                },
                {
                    "abr": "DIC",
                    "fil": "DIC.dictionary",
                    "bkq": "bbl",
                    "lng": "es",
                    "des": "Diccionario",
                    "url": ["{mz}DIC.dictionary"],
                },
            ],
        }
        registry = parse_registry(data)
        self.assertEqual(len(registry.bibles), 1)
        entry = registry.bibles[0]
        self.assertEqual(entry.abbreviation, "ESV")
        self.assertEqual(entry.urls, ("https://example.com/ESV.zip",))


if __name__ == "__main__":
    unittest.main()
