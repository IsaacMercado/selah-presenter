"""Pruebas GUI de la proyección de letras de himnos extraídas."""

from __future__ import annotations

import os
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from tests.fixtures import write_hymn_fixture

RUN_GUI = os.environ.get("SELAH_PRESENTER_GUI_TESTS") == "1" and bool(
    os.environ.get("DISPLAY")
)


class _FakeApp:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, object, str]] = []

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
        self.calls.append((title, body, kind, background))


class _FakeController:
    def add_listener(self, _listener: object) -> None:
        return None


@unittest.skipUnless(RUN_GUI, "define SELAH_PRESENTER_GUI_TESTS=1 con una pantalla")
class HymnsLyricsGuiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import wx

        cls.wx = wx
        cls.app = wx.GetApp() or wx.App(False)
        from selah_presenter.library import HymnLibrary
        from selah_presenter.ui.contexts import HymnsContext
        from selah_presenter.ui.hymns_tab import HymnsTab

        cls.HymnLibrary = HymnLibrary
        cls.HymnsContext = HymnsContext
        cls.HymnsTab = HymnsTab

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        fixture = write_hymn_fixture(Path(self.temp.name))
        tree = ET.parse(fixture.xml_path)
        hymn = tree.getroot().find("h")
        assert hymn is not None
        text = ET.SubElement(hymn, "text")
        for number, content in (
            ("1", "Cantad alegres al Señor"),
            ("2", "Con gratitud canción alzad"),
        ):
            verse = ET.SubElement(text, "verse", {"n": number})
            verse.text = content
        tree.write(fixture.xml_path, encoding="utf-8", xml_declaration=True)
        self.library = self.HymnLibrary(
            fixture.xml_path,
            fixture.letters_dir,
            fixture.media_dir,
        )
        self.fake_app = _FakeApp()
        self.statuses: list[str] = []
        self.context = self.HymnsContext(
            library=self.library,
            controller=_FakeController(),  # type: ignore[arg-type]
            app=self.fake_app,  # type: ignore[arg-type]
            show_status=self.statuses.append,
            set_title=lambda _title: None,
            is_showing_slides=lambda: False,
            default_background=lambda: "/tmp/fondo.mp4",
        )
        self.frame = self.wx.Frame(None, size=(1100, 760))
        self.tab = self.HymnsTab(self.frame, self.context)
        self.frame.Show()
        self.wx.Yield()

    def tearDown(self) -> None:
        self.frame.Destroy()
        self.temp.cleanup()

    def test_projects_full_lyrics_and_selected_verse(self) -> None:
        hymn = self.library.by_num("1")
        assert hymn is not None
        self.tab._load_hymn(hymn)
        self.tab._project_lyrics(None)
        self.assertEqual(self.fake_app.calls[0][0], hymn.label)
        self.assertIn("Cantad alegres", self.fake_app.calls[0][1])
        self.assertIn("Con gratitud", self.fake_app.calls[0][1])
        self.assertEqual(self.fake_app.calls[0][3], "/tmp/fondo.mp4")

        self.tab.verse_choice.SetSelection(1)
        self.tab._project_lyrics(None)
        self.assertIn("· 1", self.fake_app.calls[1][0])
        self.assertEqual(
            self.fake_app.calls[1][1],
            "Cantad alegres al Señor",
        )


if __name__ == "__main__":
    unittest.main()
