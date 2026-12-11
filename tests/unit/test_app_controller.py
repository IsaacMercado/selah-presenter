"""Pruebas de los casos de uso de AppController sin wx."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from selah_presenter.app_controller import AppController
from selah_presenter.library import HymnLibrary
from selah_presenter.models import Hymn
from selah_presenter.playback import MediaKind
from selah_presenter.playlist import (
    HistoryStore,
    ItemKind,
    PlaylistError,
    PlaylistItem,
    write_items,
)
from selah_presenter.text_style import TextStyle
from tests.fixtures import write_hymn_fixture


class FakeTransport:
    def __init__(self) -> None:
        self.media = MediaKind.NONE
        self.stopped: list[str] = []

    def stop(
        self, *, message: str = "", notify: bool = True, error: bool = False
    ) -> None:
        self.stopped.append(message)


class FakeProjection:
    def __init__(self) -> None:
        self.slides: list[str] = []
        self.texts: list[tuple[str, str, str | None]] = []
        self.styles: list[object] = []

    def show_slide(self, path: str) -> bool:
        self.slides.append(path)
        return True

    def show_text(
        self,
        title: str,
        body: str,
        *,
        background: str | None = None,
        style: object = None,
    ) -> None:
        self.texts.append((title, body, background))
        self.styles.append(style)


class BrokenHistory(HistoryStore):
    def add(self, item: PlaylistItem) -> bool:
        raise PlaylistError("disco lleno")


class AppControllerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        fixture = write_hymn_fixture(self.root)
        self.library = HymnLibrary(
            fixture.xml_path,
            fixture.letters_dir,
            fixture.media_dir,
        )
        self.history = HistoryStore(self.root / "historial.json")
        self.transport = FakeTransport()
        self.projection = FakeProjection()
        self.started_hymns: list[tuple[Hymn, bool]] = []
        self.started_videos: list[tuple[str, bool, str]] = []
        self.statuses: list[str] = []
        self.refreshes = 0
        self.activations = 0
        self.controller = AppController(
            library=self.library,
            history=self.history,
            transport=self.transport,
            ensure_projection=lambda: self.projection,
            start_hymn=lambda hymn, project: self.started_hymns.append((hymn, project)),
            start_video=lambda target, project, title: self.started_videos.append(
                (target, project, title)
            ),
            on_history_changed=self._refreshed,
            on_status=self.statuses.append,
            on_activate=self._activated,
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _refreshed(self) -> None:
        self.refreshes += 1

    def _activated(self) -> None:
        self.activations += 1

    def test_play_hymn_records_and_starts(self) -> None:
        hymn = self.library.hymns[0]
        self.controller.play_hymn(hymn, project=True)
        self.assertEqual(self.history[0].kind, ItemKind.HYMN)
        self.assertEqual(self.started_hymns, [(hymn, True)])
        self.assertGreaterEqual(self.refreshes, 1)

    def test_play_video_records_and_starts(self) -> None:
        self.controller.play_video(
            "https://youtu.be/dQw4w9WgXcQ",
            project=False,
            title="Video",
            thumbnail="thumb.jpg",
            kind=ItemKind.YOUTUBE,
        )
        self.assertEqual(self.history[0].kind, ItemKind.YOUTUBE)
        self.assertEqual(
            self.started_videos,
            [("https://youtu.be/dQw4w9WgXcQ", False, "Video")],
        )

    def test_show_text_stops_playback_and_projects(self) -> None:
        self.transport.media = MediaKind.VIDEO
        self.controller.show_text(
            "Juan 3:16",
            "Texto",
            kind=ItemKind.VERSE,
            subtitle="RV1960",
            background="fondo.mp4",
        )
        self.assertEqual(self.transport.stopped, [""])
        self.assertEqual(
            self.projection.texts,
            [("Juan 3:16", "Texto", "fondo.mp4")],
        )
        self.assertEqual(self.history[0].kind, ItemKind.VERSE)

    def test_replay_missing_hymn_reports_status(self) -> None:
        self.controller.replay_item(
            PlaylistItem(ItemKind.HYMN, "Himno", ref="999"),
            project=False,
        )
        self.assertTrue(any("No se encontró" in status for status in self.statuses))
        self.assertEqual(self.started_hymns, [])

    def test_enqueue_file_url_and_list(self) -> None:
        video = self.root / "culto.mp4"
        video.write_bytes(b"video")
        other = self.root / "lista.json"
        write_items(other, [PlaylistItem(ItemKind.TEXT, "Uno", body="Contenido")])

        added = self.controller.enqueue_targets(
            [
                "https://youtu.be/dQw4w9WgXcQ",
                str(video),
                str(other),
            ]
        )

        self.assertEqual(added, 3)
        self.assertEqual(len(self.history), 1)
        self.assertEqual(self.history[0].title, "Uno")
        self.assertEqual(self.activations, 1)
        self.assertTrue(any("Lista cargada" in status for status in self.statuses))

    def test_history_failure_does_not_prevent_playback(self) -> None:
        controller = AppController(
            library=self.library,
            history=BrokenHistory(self.root / "roto.json"),
            transport=self.transport,
            ensure_projection=lambda: self.projection,
            start_hymn=lambda hymn, project: self.started_hymns.append((hymn, project)),
            start_video=lambda target, project, title: None,
            on_status=self.statuses.append,
        )
        hymn = self.library.hymns[0]
        with self.assertLogs("selah_presenter.app_controller", level="ERROR"):
            controller.play_hymn(hymn)
        self.assertEqual(self.started_hymns, [(hymn, False)])
        self.assertTrue(any("No se pudo guardar" in status for status in self.statuses))

    def test_default_style_is_passed_to_projection(self) -> None:
        style = TextStyle(title_size=99, color="#FFCC00")
        controller = AppController(
            library=self.library,
            history=self.history,
            transport=self.transport,
            ensure_projection=lambda: self.projection,
            start_hymn=lambda hymn, project: None,
            start_video=lambda target, project, title: None,
            default_style=lambda: style,
        )
        controller.show_text("Título", "Cuerpo")
        self.assertEqual(self.projection.styles[-1], style)


if __name__ == "__main__":
    unittest.main()
