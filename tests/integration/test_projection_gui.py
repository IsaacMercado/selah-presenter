"""Pruebas de proyección que requieren una sesión gráfica wx."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.fakes import FakeMediaPlayer

RUN_GUI = os.environ.get("SELAH_PRESENTER_GUI_TESTS") == "1" and bool(
    os.environ.get("DISPLAY")
)


@unittest.skipUnless(RUN_GUI, "define SELAH_PRESENTER_GUI_TESTS=1 con una pantalla")
class ProjectionGuiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import wx

        cls.app = wx.App(False)
        from selah_presenter.ui.projection import ProjectionFrame

        cls.frame_class = ProjectionFrame

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        overlay = Path(self.temp.name) / "texto.ass"
        self.frame = self.frame_class(overlay_base=overlay)

    def tearDown(self) -> None:
        self.frame.destroy()
        self.temp.cleanup()

    def test_without_embedding_does_not_show_black_projection(self) -> None:
        with patch(
            "selah_presenter.ui.projection.can_embed",
            return_value=False,
        ):
            self.assertIsNone(self.frame.ensure_player())
        self.assertFalse(self.frame.IsShown())

    def test_ass_failure_falls_back_to_text_panel(self) -> None:
        self.frame.player = FakeMediaPlayer(fail_play=True)
        with self.assertLogs("selah_presenter.ui.projection", level="ERROR"):
            self.frame.show_text(
                "Salmo 23:1",
                "Jehová es mi pastor",
                background="fondo.mp4",
            )
        from selah_presenter.ui.projection import StageMode

        self.assertIs(self.frame.mode, StageMode.TEXT)
        self.assertTrue(self.frame.text_panel.IsShown())
        self.assertFalse(self.frame.video_panel.IsShown())


if __name__ == "__main__":
    unittest.main()
