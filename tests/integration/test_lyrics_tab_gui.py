"""Pruebas GUI del editor de letras y del generador de fondos."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

RUN_GUI = os.environ.get("SELAH_PRESENTER_GUI_TESTS") == "1" and bool(
    os.environ.get("DISPLAY")
)


class _FakeApp:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, object, object, object]] = []

    def show_text(
        self,
        title: str,
        body: str,
        *,
        kind: object = None,
        subtitle: str = "",
        background: str = "",
        style: object = None,
    ) -> None:
        self.calls.append((title, body, kind, background, style))


@unittest.skipUnless(RUN_GUI, "define SELAH_PRESENTER_GUI_TESTS=1 con una pantalla")
class LyricsTabGuiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import wx

        cls.wx = wx
        cls.app = wx.GetApp() or wx.App(False)
        from selah_presenter.backgrounds.settings import BackgroundSettings
        from selah_presenter.tasks import TaskManager
        from selah_presenter.text_style import TextStyleStore
        from selah_presenter.ui.backgrounds_dialog import BackgroundGeneratorDialog
        from selah_presenter.ui.contexts import LyricsContext
        from selah_presenter.ui.lyrics_tab import LyricsTab
        from selah_presenter.ui.text_panel import TextPanel

        cls.BackgroundSettings = BackgroundSettings
        cls.TextStyleStore = TextStyleStore
        cls.TaskManager = TaskManager
        cls.LyricsContext = LyricsContext
        cls.LyricsTab = LyricsTab
        cls.TextPanel = TextPanel
        cls.BackgroundGeneratorDialog = BackgroundGeneratorDialog

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.user = self.root / "backgrounds"
        self.legacy = self.root / "legacy"
        self.cache = self.root / "cache"
        for directory in (self.user, self.legacy, self.cache):
            directory.mkdir()
        self.image_path = self.user / "fondo.png"
        image = self.wx.Image(320, 180)
        image.SetRGB(self.wx.Rect(0, 0, 320, 180), 30, 40, 50)
        image.SaveFile(str(self.image_path), self.wx.BITMAP_TYPE_PNG)

        self.backgrounds = self.BackgroundSettings(self.root / "backgrounds.json")
        self.backgrounds.load()
        self.styles = self.TextStyleStore(self.root / "text_style.json")
        self.styles.load()
        self.tasks = self.TaskManager(self.wx.CallAfter)
        self.statuses: list[str] = []
        self.fake_app = _FakeApp()
        self.context = self.LyricsContext(
            backgrounds_dir=self.user,
            legacy_backgrounds_dir=self.legacy,
            cache_dir=self.cache,
            background_settings=self.backgrounds,
            text_style_store=self.styles,
            app=self.fake_app,  # type: ignore[arg-type]
            tasks=self.tasks,
            show_status=self.statuses.append,
        )
        self.frame = self.wx.Frame(None, size=(1200, 800))
        self.tab = self.LyricsTab(self.frame, self.context)
        self.frame.Show()
        self.wx.Yield()

    def tearDown(self) -> None:
        self.tab.close()
        self.tasks.close()
        self.frame.Destroy()
        self.temp.cleanup()

    def test_style_changes_are_saved_and_previewed(self) -> None:
        self.tab.title_size.SetValue(100)
        self.tab.body_size.SetValue(44)
        self.tab.color_picker.SetColour(self.wx.Colour("#FF8800"))
        self.tab.alignment.SetSelection(0)
        self.tab._on_style_changed(None)
        self.tab._save_style(None)
        style = self.styles.current
        self.assertEqual(style.title_size, 100)
        self.assertEqual(style.body_size, 44)
        self.assertEqual(style.color, "#FF8800")
        self.assertEqual(style.alignment, "left")
        self.assertEqual(self.tab.preview._style.title_size, 100)

    def test_sample_text_and_background_preview(self) -> None:
        self.tab.sample_body.SetValue("Texto de prueba")
        self.tab._on_sample_changed(None)
        self.assertEqual(self.tab.preview._body, "Texto de prueba")

        self.tab.background_list.SetSelection(0)
        self.tab._on_background_select(None)
        self.wx.Yield()
        self.assertIsNotNone(self.tab.preview._background)

        self.tab._use_background(None)
        self.assertEqual(
            self.backgrounds.current,
            str(self.image_path.resolve()),
        )

    def test_generator_dialog_has_valid_form(self) -> None:
        dialog = self.BackgroundGeneratorDialog(self.frame, self.context)
        try:
            request = dialog._form_request()
            self.assertIsNotNone(request)
            assert request is not None
            self.assertTrue(request.output_name(".mp4").endswith(".mp4"))
        finally:
            dialog.Destroy()

    def test_font_selector_excludes_symbol_fonts(self) -> None:
        choices = [
            self.tab.font_choice.GetString(index)
            for index in range(self.tab.font_choice.GetCount())
        ]
        self.assertTrue(choices)
        self.assertFalse(
            any("symbol" in name.casefold() for name in choices),
            choices,
        )

    def test_apply_and_project_sample_text(self) -> None:
        self.tab.title_size.SetValue(104)
        self.tab.sample_title.SetValue("Hola")
        self.tab.sample_body.SetValue("Mundo")
        self.tab._apply_style(None)
        self.assertEqual(self.styles.current.title_size, 104)
        self.assertIn("Estilo aplicado", self.statuses[-1])

        self.tab._test_on_screen(None)
        self.assertEqual(self.fake_app.calls[0][0], "Hola")
        self.assertEqual(self.fake_app.calls[0][1], "Mundo")
        self.assertEqual(self.fake_app.calls[0][4].title_size, 104)  # type: ignore[union-attr]

    def test_text_panel_draws_with_style_and_background(self) -> None:
        panel = self.TextPanel(self.frame)
        panel.SetSize((640, 360))
        panel.set_style(self.tab._style)
        panel.set_text("Título", "Cuerpo")
        image = self.wx.Image(str(self.image_path), self.wx.BITMAP_TYPE_ANY)
        panel.set_background_image(image)
        dc = self.wx.MemoryDC(self.wx.Bitmap(640, 360))
        try:
            layout = panel._ensure_layout(dc, 640, 360)
            self.assertIsNotNone(layout)
            self.assertIsNotNone(panel._background_image(640, 360))
            dc.SetFont(layout.body_font)
            self.assertLessEqual(
                abs(dc.GetTextExtent("Ag")[1] - panel._style.scaled_body_size(360)),
                2,
            )
        finally:
            dc.SelectObject(self.wx.NullBitmap)
            panel.Destroy()

    def test_preview_uses_a_16_9_stage(self) -> None:
        panel = self.TextPanel(self.frame)
        panel.SetSize((640, 640))
        panel.set_stage_aspect(16 / 9)
        panel.set_text("Título", "Cuerpo")
        x, y, width, height = panel._stage_rect(640, 640)
        self.assertEqual(x, 0)
        self.assertGreater(y, 0)
        self.assertEqual((width, height), (640, 360))
        dc = self.wx.MemoryDC(self.wx.Bitmap(640, 640))
        try:
            layout = panel._ensure_layout(dc, width, height)
            self.assertIsNotNone(layout)
            dc.SetFont(layout.body_font)
            self.assertLessEqual(
                abs(dc.GetTextExtent("Ag")[1] - panel._style.scaled_body_size(height)),
                2,
            )
        finally:
            dc.SelectObject(self.wx.NullBitmap)
            panel.Destroy()


if __name__ == "__main__":
    unittest.main()
