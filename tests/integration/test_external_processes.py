"""Pruebas de integración con ffmpeg y libmpv reales."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from selah_presenter.backgrounds.encode import write_png


class FFmpegIntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if shutil.which("ffmpeg") is None:
            raise unittest.SkipTest("ffmpeg no está instalado")

    def test_write_png(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "frame.png"
            write_png(output, bytes([32, 64, 128]) * (16 * 16), 16, 16)
            self.assertTrue(output.exists())
            self.assertTrue(output.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))


class MPVIntegrationTest(unittest.TestCase):
    def test_audio_core_initializes(self) -> None:
        from selah_presenter.player import HAVE_MPV, MPVAudio

        if not HAVE_MPV:
            self.skipTest("libmpv no está disponible")

        audio = MPVAudio()
        try:
            self.assertTrue(audio.available, audio.error)
        finally:
            audio.close()


if __name__ == "__main__":
    unittest.main()
