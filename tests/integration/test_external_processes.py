"""Pruebas de integración con ffmpeg y libmpv reales."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from selah_presenter.backgrounds.encode import VideoWriter, write_png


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

    def test_video_writer_publishes_atomically(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "video.mp4"
            frame = bytes([32, 64, 128]) * (32 * 18)
            with VideoWriter(
                output,
                32,
                18,
                5,
                x264_preset="ultrafast",
                timeout=30,
            ) as writer:
                writer.write(frame)
                writer.write(frame)
            self.assertTrue(output.exists())
            self.assertGreater(output.stat().st_size, 0)
            self.assertEqual(list(Path(directory).glob(".*.tmp.mp4")), [])

    def test_cancelled_encoding_preserves_previous_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "video.mp4"
            output.write_bytes(b"anterior")
            frame = bytes([32, 64, 128]) * (32 * 18)
            with (
                self.assertRaises(RuntimeError),
                VideoWriter(
                    output,
                    32,
                    18,
                    5,
                    x264_preset="ultrafast",
                    timeout=30,
                ) as writer,
            ):
                writer.write(frame)
                raise RuntimeError("cancelar")
            self.assertEqual(output.read_bytes(), b"anterior")
            self.assertEqual(list(Path(directory).glob(".*.tmp.mp4")), [])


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
