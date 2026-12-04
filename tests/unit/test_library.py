"""Pruebas herméticas de carga y búsqueda del himnario."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from selah_presenter.library import HymnLibrary
from tests.fixtures import write_hymn_fixture


class HymnLibraryTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.fixture = write_hymn_fixture(Path(self.temp.name))
        self.library = HymnLibrary(
            self.fixture.xml_path,
            self.fixture.letters_dir,
            self.fixture.media_dir,
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_loads_and_sorts_numerically(self) -> None:
        self.assertEqual([hymn.num for hymn in self.library.hymns], ["1", "2", "10"])

    def test_resolves_slides_and_audio(self) -> None:
        hymn = self.library.by_num("10")
        self.assertIsNotNone(hymn)
        assert hymn is not None
        self.assertEqual(len(hymn.slides), 3)
        self.assertTrue(all(slide.image.exists() for slide in hymn.slides))
        self.assertIsNotNone(hymn.audio)
        assert hymn.audio is not None
        self.assertTrue(hymn.audio.exists())

    def test_search_and_lookup(self) -> None:
        self.assertEqual(
            [hymn.num for hymn in self.library.search("gloria")],
            ["2"],
        )
        self.assertEqual(self.library.search("inexistente"), [])
        self.assertEqual(self.library.by_num("1").title, "Cantad alegres")
        self.assertIsNone(self.library.by_num("99"))


if __name__ == "__main__":
    unittest.main()
