"""Pruebas de persistencia de citas y textos."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from selah_presenter.content_store import ContentItem, ContentStore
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


if __name__ == "__main__":
    unittest.main()
