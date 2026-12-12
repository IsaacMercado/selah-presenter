"""Pruebas de los adaptadores mpv con un core falso."""

from __future__ import annotations

import ctypes.util
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from selah_presenter import player as player_module
from selah_presenter.player import MPVAudio, MPVVideo


class FakeMPVCore:
    def __init__(self, **_kwargs: object) -> None:
        self.pause = False
        self.volume = 70
        self.played: str | None = None
        self.stopped = False
        self.terminated = False
        self.fail_subtitles = False
        self.handlers: dict[str, object] = {}

    def event_callback(self, name: str):
        def register(handler: object) -> object:
            self.handlers[name] = handler
            return handler

        return register

    def play(self, target: str) -> None:
        self.played = target

    def stop(self) -> None:
        self.stopped = True

    def terminate(self) -> None:
        self.terminated = True

    def command(self, *args: object) -> None:
        if args and args[0] == "sub-add" and self.fail_subtitles:
            raise RuntimeError("libass no disponible")


class PlayerAdapterTest(unittest.TestCase):
    def setUp(self) -> None:
        self.mpv_patch = patch.object(
            player_module,
            "mpv",
            SimpleNamespace(MPV=FakeMPVCore),
        )
        self.have_patch = patch.object(player_module, "HAVE_MPV", True)
        self.error_patch = patch.object(player_module, "MPV_ERROR", None)
        self.mpv_patch.start()
        self.have_patch.start()
        self.error_patch.start()
        self.addCleanup(self.mpv_patch.stop)
        self.addCleanup(self.have_patch.stop)
        self.addCleanup(self.error_patch.stop)

    def test_audio_end_event_is_recorded(self) -> None:
        audio = MPVAudio()
        try:
            self.assertTrue(audio.play("himno.mp3"))
            core = audio.core
            assert core is not None
            event = SimpleNamespace(as_dict=lambda: {"reason": b"eof"})
            core.handlers["end-file"](event)
            self.assertEqual(audio.end_reason, "eof")
        finally:
            audio.close()

    def test_video_play_fails_if_ass_cannot_load(self) -> None:
        video = MPVVideo(wid=1)
        try:
            core = video.core
            assert core is not None
            core.fail_subtitles = True
            self.assertFalse(video.play("fondo.mp4", subtitles="/tmp/texto.ass"))
            self.assertTrue(core.stopped)
            self.assertIn("ASS", video.error or "")
        finally:
            video.close()

    def test_ass_styles_are_not_overridden_by_mpv(self) -> None:
        video = MPVVideo(wid=1)
        try:
            core = video.core
            assert core is not None
            self.assertTrue(video.play("fondo.mp4", subtitles="/tmp/texto.ass"))
            self.assertEqual(core.sub_ass_override, "no")
            self.assertEqual(core.sub_scale, 1.0)
            self.assertTrue(core.sub_visibility)
        finally:
            video.close()

    def test_pause_property_reflects_core(self) -> None:
        video = MPVVideo(wid=1)
        try:
            core = video.core
            assert core is not None
            self.assertFalse(video.paused)
            video.pause()
            self.assertTrue(video.paused)
        finally:
            video.close()

    def test_ctypes_find_library_is_restored(self) -> None:
        self.assertIs(
            ctypes.util.find_library,
            player_module._ORIGINAL_FIND_LIBRARY,
        )

    def test_brew_lookup_has_timeout(self) -> None:
        import subprocess

        with patch(
            "selah_presenter.player.subprocess.run",
            side_effect=subprocess.TimeoutExpired("brew", 5),
        ):
            self.assertIsNone(player_module._brew_prefix())


if __name__ == "__main__":
    unittest.main()
