"""Pruebas GUI del plan de servicio."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

RUN_GUI = os.environ.get("SELAH_PRESENTER_GUI_TESTS") == "1" and bool(
    os.environ.get("DISPLAY")
)


@unittest.skipUnless(RUN_GUI, "define SELAH_PRESENTER_GUI_TESTS=1 con una pantalla")
class ServicePlanGuiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import wx

        cls.wx = wx
        cls.app = wx.GetApp() or wx.App(False)
        from selah_presenter.playlist import ItemKind, PlaylistItem
        from selah_presenter.service_plan import ServicePlan
        from selah_presenter.ui.contexts import ServiceContext
        from selah_presenter.ui.service_tab import ServiceTab

        cls.ItemKind = ItemKind
        cls.PlaylistItem = PlaylistItem
        cls.ServicePlan = ServicePlan
        cls.ServiceContext = ServiceContext
        cls.ServiceTab = ServiceTab

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.plan = self.ServicePlan()
        self.replayed: list[tuple[str, bool]] = []
        self.statuses: list[str] = []
        self.frame = self.wx.Frame(None, size=(900, 500))
        self.tab = self.ServiceTab(
            self.frame,
            self.ServiceContext(
                plan=self.plan,
                app=_FakeApp(self.replayed),  # type: ignore[arg-type]
                show_status=self.statuses.append,
                user_data_dir=Path(self.temp.name),
            ),
        )
        self.frame.Show()
        self.wx.Yield()

    def tearDown(self) -> None:
        self.frame.Destroy()
        self.temp.cleanup()

    def item(self, title: str, *, body: str = "Contenido") -> object:
        return self.PlaylistItem(self.ItemKind.TEXT, title, body=body)

    def titles(self) -> list[str]:
        return [entry.item.title for entry in self.plan]

    def test_add_duplicate_move_note_and_remove(self) -> None:
        for title in ("A", "B", "C"):
            self.tab.add_item(self.item(title))
        self.assertEqual(self.titles(), ["A", "B", "C"])
        self.assertEqual(self.tab.list.GetItemCount(), 3)

        self.plan.set_note(1, "Oración")
        self.tab.refresh()
        self.tab.list.Select(1)
        self.tab._on_duplicate(None)
        self.assertEqual(self.titles(), ["A", "B", "B", "C"])
        self.assertEqual(self.plan[2].note, "Oración")

        self.tab.list.Select(2)
        self.tab._on_down(None)
        self.assertEqual(self.titles(), ["A", "B", "C", "B"])
        self.assertEqual(self.plan[3].note, "Oración")

        self.tab.list.Select(2)
        self.tab._on_remove(None)
        self.assertEqual(self.titles(), ["A", "B", "B"])

    def test_replay_projects_selected_item(self) -> None:
        self.tab.add_item(self.item("A"))
        self.tab.list.Select(0)
        self.tab._on_project(None)
        self.assertEqual(self.replayed, [("A", True)])

    def test_clear_empties_plan(self) -> None:
        self.tab.add_item(self.item("A"))
        with patch.object(self.wx, "MessageBox", return_value=self.wx.YES):
            self.tab._on_clear(None)
        self.assertEqual(self.titles(), [])
        self.assertEqual(self.tab.list.GetItemCount(), 0)

    def test_invalid_item_is_reported(self) -> None:
        self.tab.add_item(self.item("", body=""))
        self.assertEqual(self.titles(), [])
        self.assertTrue(any("No se pudo agregar" in text for text in self.statuses))


class _FakeApp:
    def __init__(self, calls: list[tuple[str, bool]]) -> None:
        self.calls = calls

    def replay_item(self, item, *, project: bool) -> None:
        self.calls.append((item.title, project))


if __name__ == "__main__":
    unittest.main()
