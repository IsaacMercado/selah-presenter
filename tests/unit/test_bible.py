"""Pruebas del gestor de Biblias y del catálogo MyBible (sin red)."""

from __future__ import annotations

import io
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from selah_presenter.bible import (
    BibleError,
    BibleFileConflictError,
    BibleManager,
    BibleSettingsError,
    JsonBible,
    MyBibleBible,
    clean_text,
)
from selah_presenter.mybible_registry import (
    CatalogBible,
    catalog_bible_path,
    download_catalog_bible,
    parse_registry,
)
from selah_presenter.storage import StorageError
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

    def test_invalid_structure_is_rejected(self) -> None:
        self.temp.cleanup()
        self.temp = tempfile.TemporaryDirectory()
        path = Path(self.temp.name) / "rv.json"
        path.write_text("[]", encoding="utf-8")
        with self.assertRaises(ValueError):
            JsonBible(path)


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
        self.manager.close()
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

    def test_install_conflict_requires_overwrite(self) -> None:
        destination = write_mybible(self.bibles_dir / "OTRO.SQLite3")
        original = destination.read_bytes()
        source = write_mybible(Path(self.temp.name) / "OTRO.SQLite3")

        with self.assertRaises(BibleFileConflictError):
            self.manager.install_file(source)
        self.assertEqual(destination.read_bytes(), original)

        version = self.manager.install_file(source, overwrite=True)
        self.assertEqual(version.meta.id, "OTRO")
        self.assertTrue(destination.with_name("OTRO.SQLite3.bak").exists())

    def test_invalid_import_is_reported(self) -> None:
        invalid = Path(self.temp.name) / "INVALIDO.SQLite3"
        invalid.write_bytes(b"no es sqlite")
        with self.assertRaises(BibleError):
            self.manager.install_file(invalid)

    def test_close_releases_versions(self) -> None:
        self.manager.close()
        self.assertEqual(self.manager.versions, [])

    def test_invalid_settings_fall_back(self) -> None:
        self.settings.write_text("[]", encoding="utf-8")
        with self.assertLogs("selah_presenter.bible", level="WARNING"):
            self.assertEqual(self.manager.selected_id(), "rv1960")

    def test_settings_write_failure_is_reported(self) -> None:
        with (
            patch(
                "selah_presenter.bible.atomic_write_json",
                side_effect=StorageError("disco lleno"),
            ),
            self.assertRaises(BibleSettingsError),
        ):
            self.manager.select("TEST")


def _zip_with(name: str, payload: bytes) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, payload)
    return buffer.getvalue()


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

    def test_http_only_hosts_are_ignored(self) -> None:
        data = {
            "hosts": [{"alias": "mz", "path": "http://example.com/%s.zip"}],
            "downloads": [
                {
                    "abr": "ESV",
                    "fil": "ESV",
                    "bkq": "66",
                    "lng": "es",
                    "url": ["{mz}ESV"],
                }
            ],
        }
        self.assertEqual(parse_registry(data).bibles, [])


class CatalogDownloadTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.bible = CatalogBible(
            abbreviation="ESV",
            description="Biblia de prueba",
            language="es",
            size="1M",
            filename="ESV",
            urls=("https://example.com/ESV.zip",),
            updated="",
            details="",
            hidden=False,
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_publishes_valid_module(self) -> None:
        module = write_mybible(self.root / "source.SQLite3")
        payload = _zip_with("ESV.SQLite3", module.read_bytes())
        with patch(
            "selah_presenter.mybible_registry._download_bytes",
            return_value=payload,
        ):
            destination = download_catalog_bible(self.bible, self.root / "bibles")

        self.assertTrue(destination.exists())
        bible = MyBibleBible(destination)
        try:
            self.assertEqual(bible.meta.id, "ESV")
        finally:
            bible.close()
        self.assertEqual(
            destination, catalog_bible_path(self.bible, self.root / "bibles")
        )

    def test_invalid_update_keeps_existing_module(self) -> None:
        destination = write_mybible(self.root / "bibles" / "ESV.SQLite3")
        original = destination.read_bytes()
        payload = _zip_with("ESV.SQLite3", b"esto no es sqlite")

        with (
            patch(
                "selah_presenter.mybible_registry._download_bytes",
                return_value=payload,
            ),
            self.assertRaises(sqlite3.DatabaseError),
        ):
            download_catalog_bible(self.bible, self.root / "bibles", overwrite=True)

        self.assertEqual(destination.read_bytes(), original)
        self.assertEqual(list(destination.parent.glob(".ESV-*.tmp")), [])

    def test_existing_module_requires_confirmation(self) -> None:
        write_mybible(self.root / "bibles" / "ESV.SQLite3")
        with (
            patch("selah_presenter.mybible_registry._download_bytes") as download,
            self.assertRaises(BibleFileConflictError),
        ):
            download_catalog_bible(self.bible, self.root / "bibles")
        download.assert_not_called()

    def test_rejects_unsafe_filename(self) -> None:
        unsafe = CatalogBible(
            abbreviation="ESV",
            description="Biblia de prueba",
            language="es",
            size="1M",
            filename="../ESV",
            urls=("https://example.com/ESV.zip",),
            updated="",
            details="",
            hidden=False,
        )
        with self.assertRaises(ValueError):
            catalog_bible_path(unsafe, self.root / "bibles")

    def test_rejects_http_only_module(self) -> None:
        bible = CatalogBible(
            abbreviation="ESV",
            description="Biblia de prueba",
            language="es",
            size="1M",
            filename="ESV",
            urls=("http://example.com/ESV.zip",),
            updated="",
            details="",
            hidden=False,
        )
        with (
            patch("selah_presenter.mybible_registry._download_bytes") as download,
            self.assertRaises(ValueError),
        ):
            download_catalog_bible(bible, self.root / "bibles")
        download.assert_not_called()


if __name__ == "__main__":
    unittest.main()
