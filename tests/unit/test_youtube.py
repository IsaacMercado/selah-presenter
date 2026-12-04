"""Pruebas de utilidades de YouTube (sin red)."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from selah_presenter.youtube import (
    YouTubeResult,
    format_duration,
    search_youtube,
    video_id_from_url,
)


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
        for url in (
            "https://example.com/video",
            "https://example.com/watch?v=dQw4w9WgXcQ",
            "https://example.com/shorts/dQw4w9WgXcQ",
            "https://notyoutu.be/dQw4w9WgXcQ",
            "https://youtube.com.evil.example/watch?v=dQw4w9WgXcQ",
        ):
            with self.subTest(url=url):
                self.assertEqual(video_id_from_url(url), "")

    def test_extra_query_params(self) -> None:
        self.assertEqual(
            video_id_from_url("https://www.youtube.com/watch?v=id1&t=42"), ""
        )
        self.assertEqual(
            video_id_from_url("https://www.youtube.com/watch?v=abcdefghijk&t=42"),
            "abcdefghijk",
        )

    def test_invalid_id(self) -> None:
        self.assertEqual(video_id_from_url("https://youtu.be/x"), "")
        self.assertEqual(
            video_id_from_url("https://www.youtube.com/watch?v=bad%20id"),
            "",
        )

    def test_accepted_hosts(self) -> None:
        self.assertEqual(
            video_id_from_url("https://youtube-nocookie.com/embed/abcdefghijk"),
            "abcdefghijk",
        )
        self.assertEqual(
            video_id_from_url("https://m.youtube.com/live/abcdefghijk"),
            "abcdefghijk",
        )


class SearchTest(unittest.TestCase):
    def test_parses_results_and_sets_network_limits(self) -> None:
        with patch("selah_presenter.youtube.yt_dlp.YoutubeDL") as youtube_dl:
            instance = youtube_dl.return_value.__enter__.return_value
            instance.extract_info.return_value = {
                "entries": [
                    {
                        "id": "abcdefghijk",
                        "title": "Tema",
                        "channel": "Canal",
                        "duration": 157,
                    },
                    "entrada inválida",
                    None,
                ]
            }
            results = search_youtube("adoración", limit=3)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].url, "https://www.youtube.com/watch?v=abcdefghijk")
        self.assertEqual(results[0].duration, "2:37")
        options = youtube_dl.call_args.args[0]
        self.assertEqual(options["socket_timeout"], 15)
        self.assertEqual(options["retries"], 1)
        instance.extract_info.assert_called_once_with(
            "ytsearch3:adoración",
            download=False,
        )

    def test_non_dict_info_returns_empty(self) -> None:
        with patch("selah_presenter.youtube.yt_dlp.YoutubeDL") as youtube_dl:
            youtube_dl.return_value.__enter__.return_value.extract_info.return_value = (
                None
            )
            self.assertEqual(search_youtube("x"), [])


class ThumbnailTest(unittest.TestCase):
    def test_from_video_id(self) -> None:
        result = YouTubeResult(
            "Tema",
            "https://youtu.be/abcdefghijk",
            "",
            "",
            video_id="abcdefghijk",
        )
        self.assertEqual(
            result.thumbnail_url,
            "https://i.ytimg.com/vi/abcdefghijk/mqdefault.jpg",
        )

    def test_from_url_when_id_missing(self) -> None:
        result = YouTubeResult("Tema", "https://youtu.be/abcdefghijk", "", "")
        self.assertIn("/vi/abcdefghijk/", result.thumbnail_url)

    def test_without_id(self) -> None:
        result = YouTubeResult("Tema", "https://example.com", "", "")
        self.assertEqual(result.thumbnail_url, "")


if __name__ == "__main__":
    unittest.main()
