"""Pruebas GUI del navegador bíblico de la pestaña Citas."""

from __future__ import annotations

import dataclasses
import os
import tempfile
import unittest
from pathlib import Path

from tests.fixtures import write_content_fixture, write_json_bible

RUN_GUI = os.environ.get("SELAH_PRESENTER_GUI_TESTS") == "1" and bool(
    os.environ.get("DISPLAY")
)


class _FakeApp:
    def __init__(self) -> None:
        self.projected: list[tuple[str, str, str]] = []

    def show_text(
        self,
        title: str,
        body: str,
        *,
        kind: object = None,
        subtitle: str = "",
        background: str = "",
    ) -> None:
        self.projected.append((title, body, subtitle))


@unittest.skipUnless(RUN_GUI, "define SELAH_PRESENTER_GUI_TESTS=1 con una pantalla")
class BibleNavigatorGuiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import wx

        cls.wx = wx
        cls.app = wx.GetApp() or wx.App(False)
        from selah_presenter.paths import AppPaths
        from selah_presenter.tasks import TaskManager
        from selah_presenter.ui.contexts import QuotesContext
        from selah_presenter.ui.quotes_tab import QuotesTab

        cls.AppPaths = AppPaths
        cls.TaskManager = TaskManager
        cls.QuotesContext = QuotesContext
        cls.QuotesTab = QuotesTab

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        books = {
            "Génesis": {"abbr": "Gn", "chapters": {"1": ["Uno", "Dos"]}},
            "San Juan": {"abbr": "Jn", "chapters": {"3": ["Tres", "Cuatro"]}},
        }
        self.paths = dataclasses.replace(
            self.AppPaths.discover(),
            content_path=root / "contenido.json",
            content_seed_path=write_content_fixture(root / "seed.json"),
            bibles_dir=root / "bibles",
            bible_json_path=write_json_bible(root / "biblia.json", books),
            bible_settings_path=root / "bible-settings.json",
        )
        self.tasks = self.TaskManager(self.wx.CallAfter)
        self.fake_app = _FakeApp()
        self.statuses: list[str] = []
        self.frame = self.wx.Frame(None, size=(1100, 760))
        self.tab = self.QuotesTab(
            self.frame,
            self.QuotesContext(
                paths=self.paths,
                tasks=self.tasks,
                app=self.fake_app,  # type: ignore[arg-type]
                show_status=self.statuses.append,
            ),
        )
        self.frame.Show()
        self.wx.Yield()

    def tearDown(self) -> None:
        self.tab.close()
        self.tasks.close()
        self.frame.Destroy()
        self.temp.cleanup()

    def test_book_filter_chapter_and_verse_navigation(self) -> None:
        self.assertEqual(len(self.tab._book_buttons), 2)
        first = self.tab.books[0]
        self.tab._select_book(first)
        self.assertEqual(len(self.tab._chapter_buttons), 1)
        self.assertEqual(self.tab._verse_numbers, [1, 2])
        self.assertIn("Gn 1:1", self.tab.preview.GetValue())

        juan = next(book for book in self.tab.books if book.name == "San Juan")
        self.tab._select_book(juan)
        self.tab._select_chapter(juan, 3)
        self.assertEqual(self.tab._verse_numbers, [1, 2])
        self.assertIn("Jn 3:1", self.tab.preview.GetValue())

        self.tab.book_filter.SetValue("Juan")
        self.wx.Yield()
        self.assertEqual(len(self.tab._book_buttons), 1)

        self.tab.book_filter.SetValue("")
        self.wx.Yield()
        self.assertEqual(len(self.tab._book_buttons), 2)

    def test_project_and_save_verse(self) -> None:
        juan = next(book for book in self.tab.books if book.name == "San Juan")
        self.tab._select_book(juan)
        self.tab._select_chapter(juan, 3)
        self.tab.verse_list.SetSelection(1)
        self.tab._project_verse(None)
        self.assertEqual(self.fake_app.projected[0][0], "Jn 3:2")

        before = self.tab.saved_list.GetCount()
        self.tab._save_verse(None)
        self.assertEqual(self.tab.saved_list.GetCount(), before + 1)


if __name__ == "__main__":
    unittest.main()
