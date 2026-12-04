"""Pruebas del controlador de reproducción sin wx ni libmpv."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from selah_presenter.ui.playback import (
    LOADING_TIMEOUT,
    MediaKind,
    PlaybackController,
    PlaybackStatus,
)
from tests.fakes import FakeMediaPlayer, ManualClock, ManualTimer


class FakeProjection:
    def __init__(self, player: FakeMediaPlayer | None) -> None:
        self.player = player
        self.display_index = 1
        self.on_ensure = None
        self.stopped = 0

    def ensure_player(self) -> FakeMediaPlayer | None:
        if self.on_ensure is not None:
            self.on_ensure()
        return self.player

    def play_video(self, target: str, ytdl_format: str | None = None) -> bool:
        if self.player is None:
            return False
        return self.player.play(target, ytdl_format=ytdl_format)

    def stop_video(self, *, notify: bool = False) -> None:
        self.stopped += 1
        if self.player is not None:
            self.player.stop()


class FakeApp:
    def __init__(self) -> None:
        self.projection = None
        self.videos_tab = SimpleNamespace(embedded_wid=lambda: None)
        self.statuses: list[str] = []

    def show_status(self, text: str) -> None:
        self.statuses.append(text)

    def ensure_projection(self) -> FakeProjection:
        if self.projection is None:
            self.projection = FakeProjection(FakeMediaPlayer())
        return self.projection

    def show_videos_page(self) -> None:
        return


class PlaybackControllerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.embed_patch = patch(
            "selah_presenter.ui.playback.can_embed",
            return_value=False,
        )
        self.embed_patch.start()
        self.addCleanup(self.embed_patch.stop)

        self.app = FakeApp()
        self.audio = FakeMediaPlayer(duration_seconds=10.0)
        self.video = FakeMediaPlayer(duration_seconds=30.0)
        self.clock = ManualClock()
        self.timer = ManualTimer()
        self.scheduled: list[object] = []
        self.controller = PlaybackController(
            self.app,
            audio=self.audio,
            timer=self.timer,
            video_factory=lambda _wid: self.video,
            clock=self.clock.monotonic,
            schedule=self.scheduled.append,
            display_count=lambda: 1,
        )
        self.addCleanup(self.controller.close)

    def test_timer_from_previous_playback_cannot_abort_video_start(self) -> None:
        self.assertTrue(self.controller.play_audio("himno.mp3", title="Himno"))
        projection = FakeProjection(self.video)
        projection.on_ensure = lambda: self.controller._on_timer()
        self.app.projection = projection

        self.assertTrue(
            self.controller.play_video("video.mp4", project=True, title="Video")
        )
        self.assertEqual(self.controller.media, MediaKind.VIDEO)
        self.assertEqual(self.controller.status, PlaybackStatus.LOADING)
        self.assertTrue(self.timer.running)

    def test_audio_eof_triggers_finished_callback(self) -> None:
        finished: list[str] = []
        self.assertTrue(
            self.controller.play_audio(
                "himno.mp3",
                title="Himno",
                on_finished=lambda: finished.append("done"),
            )
        )
        self.controller._on_timer()
        self.assertEqual(self.controller.status, PlaybackStatus.PLAYING)

        self.audio.finish("eof")
        self.controller._on_timer()
        self.assertEqual(len(self.scheduled), 1)
        self.scheduled[0]()
        self.assertEqual(finished, ["done"])
        self.assertEqual(self.controller.media, MediaKind.NONE)

    def test_audio_error_does_not_advance(self) -> None:
        finished: list[str] = []
        self.controller.play_audio(
            "himno.mp3",
            title="Himno",
            on_finished=lambda: finished.append("done"),
        )
        self.audio.finish("error")
        self.controller._on_timer()
        self.assertEqual(finished, [])
        self.assertEqual(self.controller.status, PlaybackStatus.ERROR)
        self.assertIn("No se pudo", self.controller.state().message)

    def test_loading_timeout_only_applies_while_loading(self) -> None:
        self.assertTrue(
            self.controller.play_video("video.mp4", project=False, title="Video")
        )
        self.video.position_seconds = None
        self.clock.advance(LOADING_TIMEOUT + 1)
        self.controller._on_timer()
        self.assertEqual(self.controller.status, PlaybackStatus.ERROR)

    def test_transient_idle_after_loaded_does_not_timeout(self) -> None:
        self.assertTrue(
            self.controller.play_video("video.mp4", project=False, title="Video")
        )
        self.controller._on_timer()
        self.assertEqual(self.controller.status, PlaybackStatus.PLAYING)

        self.clock.advance(LOADING_TIMEOUT + 1)
        self.video.position_seconds = None
        self.video.core_idle = True
        self.controller._on_timer()
        self.assertEqual(self.controller.media, MediaKind.VIDEO)
        self.assertEqual(self.controller.status, PlaybackStatus.PLAYING)

    def test_pause_state_follows_backend(self) -> None:
        self.controller.play_audio("himno.mp3", title="Himno")
        self.controller._on_timer()
        self.audio.paused = True
        self.controller._on_timer()
        self.assertEqual(self.controller.status, PlaybackStatus.PAUSED)

        self.controller.toggle_pause()
        self.assertFalse(self.audio.paused)
        self.assertEqual(self.controller.status, PlaybackStatus.PLAYING)

    def test_failed_video_play_ends_in_error(self) -> None:
        self.video.fail_play = True
        self.assertFalse(
            self.controller.play_video("video.mp4", project=False, title="Video")
        )
        self.assertEqual(self.controller.media, MediaKind.NONE)
        self.assertEqual(self.controller.status, PlaybackStatus.ERROR)
        self.assertTrue(self.controller.state().message)

    def test_without_embedding_uses_fullscreen_external_window(self) -> None:
        self.app.projection = FakeProjection(None)
        self.controller._display_count = lambda: 2
        self.assertTrue(
            self.controller.play_video("video.mp4", project=True, title="Video")
        )
        call = self.video.play_calls[-1]
        self.assertTrue(call["fullscreen"])
        self.assertEqual(call["display"], 1)


if __name__ == "__main__":
    unittest.main()
