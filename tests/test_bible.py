"""Pruebas del gestor de Biblias y del catálogo MyBible (sin red)."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from selah_presenter.bible import BibleManager, JsonBible, MyBibleBible, clean_text
from selah_presenter.mybible_registry import parse_registry


def create_json_bible(path: Path) -> None:
    data = {
        "Génesis": {"abbr": "Gn", "chapters": {"1": ["Uno", "Dos"]}},
        "San Juan": {"abbr": "Jn", "chapters": {"3": ["Tres", "Cuatro"]}},
    }
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def create_mybible(path: Path) -> None:
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE info (name TEXT, value TEXT);
        CREATE TABLE books (
            book_number NUMERIC, book_color TEXT, short_name TEXT,
            long_name TEXT, sorting_order NUMERIC
        );
        CREATE TABLE verses (
            book_number NUMERIC, chapter NUMERIC, verse NUMERIC, text TEXT
        );
        """
    )
    con.executemany(
        "INSERT INTO info VALUES (?, ?)",
        [
            ("description", "Biblia de prueba"),
            ("language", "es"),
            ("detailed_info", "Prueba"),
        ],
    )
    con.executemany(
        "INSERT INTO books VALUES (?, ?, ?, ?, ?)",
        [
            (10, "#fff", "Gn", "Génesis", 1),
            (430, "#fff", "Jn", "Juan", 43),
        ],
    )
    con.executemany(
        "INSERT INTO verses VALUES (?, ?, ?, ?)",
        [
            (10, 1, 1, "<pb/>En el principio creó Dios los cielos y la tierra."),
            (430, 3, 16, "Porque de tal manera amó Dios. <f>[1†]</f>"),
        ],
    )
    con.commit()
    con.close()


class MyBibleTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "TEST.SQLite3"
        create_mybible(self.path)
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
        path = Path(self.temp.name) / "rv.json"
        create_json_bible(path)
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
        self.json_path = root / "rv.json"
        create_json_bible(self.json_path)
        self.bibles_dir = root / "bibles"
        self.bibles_dir.mkdir()
        self.module_path = self.bibles_dir / "TEST.SQLite3"
        create_mybible(self.module_path)
        self.settings = root / "settings.json"
        self.manager = BibleManager(self.bibles_dir, self.json_path, self.settings)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_lists_json_and_mybible(self) -> None:
        ids = {version.meta.id for version in self.manager.versions}
        self.assertEqual(ids, {"rv1960", "TEST"})

    def test_select_persists(self) -> None:
        self.manager.select("TEST")
        self.assertEqual(self.manager.selected_id(), "TEST")
        self.assertTrue(self.settings.exists())

    def test_install_and_remove(self) -> None:
        source = Path(self.temp.name) / "OTRO.SQLite3"
        create_mybible(source)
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
