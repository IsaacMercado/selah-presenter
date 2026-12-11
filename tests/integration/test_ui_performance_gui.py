"""Pruebas de las optimizaciones de UI que necesitan una sesión wx."""

from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest.mock import patch

RUN_GUI = os.environ.get("SELAH_PRESENTER_GUI_TESTS") == "1" and bool(
    os.environ.get("DISPLAY")
)


@unittest.skipUnless(RUN_GUI, "define SELAH_PRESENTER_GUI_TESTS=1 con una pantalla")
class UiPerformanceGuiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import wx

        cls.wx = wx
        cls.app = wx.GetApp() or wx.App(False)
        from selah_presenter.ui.slide_panel import SlidePanel
        from selah_presenter.ui.text_panel import TextPanel

        cls.SlidePanel = SlidePanel
        cls.TextPanel = TextPanel

    def test_text_layout_is_cached_for_same_content_and_size(self) -> None:
        wx = self.wx
        frame = wx.Frame(None, size=(1280, 720))
        panel = self.TextPanel(frame)
        panel.set_text("Título", "Contenido de prueba")
        dc = wx.MemoryDC(wx.Bitmap(1280, 720))
        try:
            first = panel._ensure_layout(dc, 1280, 720)
            self.assertIsNotNone(first)
            with patch.object(
                panel,
                "_compute_layout",
                side_effect=AssertionError("no debería recalcular"),
            ):
                second = panel._ensure_layout(dc, 1280, 720)
            self.assertIs(first, second)

            with patch.object(
                panel,
                "_compute_layout",
                wraps=panel._compute_layout,
            ) as compute:
                third = panel._ensure_layout(dc, 800, 600)
            compute.assert_called_once()
            self.assertIsNot(first, third)
        finally:
            dc.SelectObject(wx.NullBitmap)
            frame.Destroy()

    def test_slide_panel_uses_fast_quality_during_resize(self) -> None:
        wx = self.wx
        from selah_presenter.ui.slide_panel import (
            FINAL_QUALITY,
            INTERACTIVE_QUALITY,
        )

        frame = wx.Frame(None, size=(800, 450))
        panel = self.SlidePanel(frame)
        image = wx.Image(1600, 900)
        image.SetRGB(wx.Rect(0, 0, 1600, 900), 10, 10, 10)
        panel.set_image(image)
        panel.SetSize((640, 360))
        try:
            panel._on_size(wx.SizeEvent((640, 360)))
            self.assertEqual(panel._last_quality, INTERACTIVE_QUALITY)
            scheduled = panel._final_scale
            self.assertIsNotNone(scheduled)
            scheduled.Stop()

            panel._finalize_scale()
            self.assertEqual(panel._last_quality, FINAL_QUALITY)
            self.assertIsNone(panel._final_scale)
        finally:
            panel._cancel_final_scale()
            frame.Destroy()

    def test_history_panel_applies_incremental_changes(self) -> None:
        wx = self.wx
        from selah_presenter.playlist import HistoryStore, ItemKind, PlaylistItem
        from selah_presenter.ui.contexts import HistoryContext
        from selah_presenter.ui.history_panel import HistoryPanel

        class FakeController:
            def add_listener(self, _listener: object) -> None:
                return None

            def navigate_previous(self) -> None:
                return None

            def navigate_next(self) -> None:
                return None

            def toggle_pause(self) -> None:
                return None

            def stop(self, **_kwargs: object) -> None:
                return None

        class FakeThumbnails:
            def request(self, _source: str, _callback: object) -> None:
                return None

        def item(title: str) -> PlaylistItem:
            return PlaylistItem(ItemKind.TEXT, title, body=f"Cuerpo {title}")

        store = HistoryStore(limit=3)
        for title in ("a", "b", "c"):
            store.add(item(title))

        frame = wx.Frame(None, size=(420, 800))
        panel = HistoryPanel(
            frame,
            HistoryContext(
                history=store,
                controller=FakeController(),  # type: ignore[arg-type]
                thumbnails=FakeThumbnails(),  # type: ignore[arg-type]
                app=None,  # type: ignore[arg-type]
                show_status=lambda _text: None,
                user_data_dir=Path("/tmp"),
            ),
        )
        try:
            self.assertEqual(
                panel._keys, [item(title).key for title in ("c", "b", "a")]
            )

            store.add(item("d"))
            panel.sync()
            self.assertEqual(
                panel._keys, [item(title).key for title in ("d", "c", "b")]
            )
            self.assertEqual(len(panel._rows), 3)

            store.remove(store[1])
            panel.sync()
            self.assertEqual(panel._keys, [item(title).key for title in ("d", "b")])

            store.add(item("b"))
            panel.sync()
            self.assertEqual(panel._keys, [item(title).key for title in ("b", "d")])
            self.assertEqual(len(panel._rows), 2)
        finally:
            frame.Destroy()


if __name__ == "__main__":
    unittest.main()
