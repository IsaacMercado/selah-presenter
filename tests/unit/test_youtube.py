"""Pruebas de utilidades de YouTube (sin red)."""

from __future__ import annotations

import unittest

from selah_presenter.youtube import YouTubeResult, format_duration, video_id_from_url


class DurationTest(unittest.TestCase):
    def test_seconds(self) -> None:
        self.assertEqual(format_duration(19), "0:19")

    def test_minutes(self) -> None:
        self.assertEqual(format_duration(157), "2:37")

    def test_hours(self) -> None:
        self.assertEqual(format_duration(3725), "1:02:05")

    def test_empty(self) -> None:
        self.assertEqual(format_duration(None), "")


class ResultLabelTest(unittest.TestCase):
    def test_label(self) -> None:
        result = YouTubeResult("Tema", "https://example.com", "Canal", "0:19")
        self.assertEqual(result.label, "Tema — Canal (0:19)")

    def test_label_without_channel(self) -> None:
        result = YouTubeResult("Tema", "https://example.com", "", "0:19")
        self.assertEqual(result.label, "Tema (0:19)")


class VideoIdTest(unittest.TestCase):
    def test_watch_url(self) -> None:
        self.assertEqual(
            video_id_from_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
            "dQw4w9WgXcQ",
        )

    def test_short_url(self) -> None:
        self.assertEqual(
            video_id_from_url("https://youtu.be/dQw4w9WgXcQ"), "dQw4w9WgXcQ"
        )

    def test_shorts_url(self) -> None:
        self.assertEqual(
            video_id_from_url("https://www.youtube.com/shorts/abc123"), "abc123"
        )

    def test_not_youtube(self) -> None:
        self.assertEqual(video_id_from_url("https://example.com/video"), "")

    def test_extra_query_params(self) -> None:
        self.assertEqual(
            video_id_from_url("https://www.youtube.com/watch?v=id1&t=42"), "id1"
        )


class ThumbnailTest(unittest.TestCase):
    def test_from_video_id(self) -> None:
        result = YouTubeResult("Tema", "https://youtu.be/x", "", "", video_id="x")
        self.assertEqual(result.thumbnail_url, "https://i.ytimg.com/vi/x/mqdefault.jpg")

    def test_from_url_when_id_missing(self) -> None:
        result = YouTubeResult("Tema", "https://youtu.be/xyz", "", "")
        self.assertIn("/vi/xyz/", result.thumbnail_url)

    def test_without_id(self) -> None:
        result = YouTubeResult("Tema", "https://example.com", "", "")
        self.assertEqual(result.thumbnail_url, "")


if __name__ == "__main__":
    unittest.main()
