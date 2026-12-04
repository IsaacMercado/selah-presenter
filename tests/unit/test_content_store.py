"""Pruebas de persistencia de citas y textos."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from selah_presenter.content_store import (
    ContentItem,
    ContentStore,
    ContentStoreError,
)
from selah_presenter.storage import StorageError
from tests.fixtures import write_content_fixture


class ContentStoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.path = self.root / "contenido.json"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_loads_existing_fixture(self) -> None:
        write_content_fixture(self.path)
        store = ContentStore(self.path)
        self.assertEqual(
            [item.title for item in store.items], ["Salmo 23:1", "Bienvenidos"]
        )

    def test_seeds_target_from_seed_file(self) -> None:
        seed = write_content_fixture(self.root / "seed.json")
        store = ContentStore(self.path, seed_path=seed)
        self.assertEqual(len(store.items), 2)
        self.assertTrue(self.path.exists())
        self.assertEqual(ContentStore(self.path).items, store.items)

    def test_add_remove_and_persist(self) -> None:
        store = ContentStore(self.path)
        store.add(ContentItem("texto", "Nuevo", "Contenido"))
        self.assertEqual(store.items[-1].title, "Nuevo")
        self.assertEqual(ContentStore(self.path).items[-1].title, "Nuevo")

        store.remove(len(store.items) - 1)
        self.assertNotEqual(ContentStore(self.path).items[-1].title, "Nuevo")

    def test_corrupt_file_is_preserved_and_rebuilt(self) -> None:
        self.path.write_text("{roto", encoding="utf-8")
        with self.assertLogs("selah_presenter.content_store", level="ERROR"):
            store = ContentStore(self.path)
        self.assertIsNotNone(store.load_warning)
        preserved = list(self.root.glob("contenido.json.corrupt-*"))
        self.assertEqual(len(preserved), 1)
        self.assertTrue(self.path.exists())
        self.assertEqual(len(store.items), 3)

    def test_restores_valid_backup(self) -> None:
        write_content_fixture(self.path)
        store = ContentStore(self.path)
        store.add(ContentItem("texto", "Nuevo", "Contenido"))
        self.path.write_text("{roto", encoding="utf-8")

        with self.assertLogs("selah_presenter.content_store", level="ERROR"):
            restored = ContentStore(self.path)
        self.assertIn("copia", restored.load_warning or "")
        self.assertEqual(
            [item.title for item in restored.items], ["Salmo 23:1", "Bienvenidos"]
        )

    def test_write_failure_does_not_change_memory(self) -> None:
        store = ContentStore(self.path)
        before = list(store.items)
        with (
            patch(
                "selah_presenter.content_store.atomic_write_json",
                side_effect=StorageError("disco lleno"),
            ),
            self.assertRaises(ContentStoreError),
        ):
            store.add(ContentItem("texto", "Nuevo", "Contenido"))
        self.assertEqual(store.items, before)

    def test_invalid_item_is_rejected(self) -> None:
        store = ContentStore(self.path)
        with self.assertRaises(ContentStoreError):
            store.add(ContentItem("otro", "Título", "Contenido"))


if __name__ == "__main__":
    unittest.main()
