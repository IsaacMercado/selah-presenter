"""Pruebas GUI de la galería y preferencia de fondos."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

RUN_GUI = os.environ.get("SELAH_PRESENTER_GUI_TESTS") == "1" and bool(
    os.environ.get("DISPLAY")
)


@unittest.skipUnless(RUN_GUI, "define SELAH_PRESENTER_GUI_TESTS=1 con una pantalla")
class BackgroundsTabGuiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import wx

        cls.wx = wx
        cls.app = wx.GetApp() or wx.App(False)
        from selah_presenter.backgrounds.settings import BackgroundSettings
        from selah_presenter.tasks import TaskManager
        from selah_presenter.ui.backgrounds_tab import BackgroundsTab
        from selah_presenter.ui.contexts import BackgroundsContext

        cls.BackgroundSettings = BackgroundSettings
        cls.TaskManager = TaskManager
        cls.BackgroundsTab = BackgroundsTab
        cls.BackgroundsContext = BackgroundsContext

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.user = self.root / "backgrounds"
        self.legacy = self.root / "legacy"
        self.cache = self.root / "cache"
        self.user.mkdir()
        self.legacy.mkdir()
        self.cache.mkdir()
        self.image_path = self.user / "fondo.png"
        image = self.wx.Image(160, 90)
        image.SetRGB(self.wx.Rect(0, 0, 160, 90), 20, 30, 40)
        image.SaveFile(str(self.image_path), self.wx.BITMAP_TYPE_PNG)

        self.settings = self.BackgroundSettings(self.root / "backgrounds.json")
        self.settings.load()
        self.tasks = self.TaskManager(self.wx.CallAfter)
        self.statuses: list[str] = []
        self.frame = self.wx.Frame(None, size=(1100, 760))
        self.tab = self.BackgroundsTab(
            self.frame,
            self.BackgroundsContext(
                backgrounds_dir=self.user,
                legacy_backgrounds_dir=self.legacy,
                cache_dir=self.cache,
                settings=self.settings,
                tasks=self.tasks,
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

    def test_lists_and_previews_image(self) -> None:
        self.assertEqual(self.tab.list.GetCount(), 1)
        self.tab.list.SetSelection(0)
        self.tab._on_select(None)
        self.assertTrue(self.tab.preview.has_image)

    def test_sets_and_clears_default_background(self) -> None:
        self.tab.list.SetSelection(0)
        self.tab._on_select(None)
        self.tab._set_default(None)
        self.assertEqual(self.settings.current, str(self.image_path.resolve()))
        self.assertTrue(self.tab.list.GetString(0).startswith("★"))
        self.assertIn("fondo.png", self.tab.default_label.GetLabel())

        self.tab._clear_default(None)
        self.assertEqual(self.settings.current, "")
        self.assertFalse(self.tab.list.GetString(0).startswith("★"))

    def test_form_builds_valid_request(self) -> None:
        request = self.tab._form_request()
        self.assertIsNotNone(request)
        assert request is not None
        self.assertTrue(request.output_name(".mp4").endswith(".mp4"))


if __name__ == "__main__":
    unittest.main()
