"""Búsqueda de videos en YouTube usando yt-dlp."""

from __future__ import annotations

from dataclasses import dataclass

import yt_dlp


@dataclass(frozen=True)
class YouTubeResult:
    title: str
    url: str
    channel: str
    duration: str
    video_id: str = ""

    @property
    def thumbnail_url(self) -> str:
        identifier = self.video_id or video_id_from_url(self.url)
        if not identifier:
            return ""
        return f"https://i.ytimg.com/vi/{identifier}/mqdefault.jpg"

    @property
    def label(self) -> str:
        parts = [self.title]
        if self.channel:
            parts.append(f"— {self.channel}")
        if self.duration:
            parts.append(f"({self.duration})")
        return " ".join(parts)


def video_id_from_url(url: str) -> str:
    """Extrae el id de un enlace de YouTube (``watch?v=``, ``youtu.be/``, shorts)."""
    from urllib.parse import parse_qs, urlparse

    parsed = urlparse(url)
    if parsed.hostname and "youtu.be" in parsed.hostname:
        return parsed.path.lstrip("/").split("/")[0]
    values = parse_qs(parsed.query).get("v")
    if values:
        return values[0]
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) >= 2 and parts[0] in ("shorts", "embed", "live"):
        return parts[1]
    return ""


def format_duration(seconds: float | None) -> str:
    if not seconds:
        return ""
    total = int(seconds)
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def search_youtube(query: str, limit: int = 10) -> list[YouTubeResult]:
    options = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "skip_download": True,
    }

    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(f"ytsearch{limit}:{query}", download=False)

    results: list[YouTubeResult] = []
    for entry in info.get("entries") or []:
        if not entry:
            continue
        video_id = entry.get("id")
        if not video_id:
            continue
        results.append(
            YouTubeResult(
                title=entry.get("title") or "(sin título)",
                url=f"https://www.youtube.com/watch?v={video_id}",
                channel=entry.get("channel") or entry.get("uploader") or "",
                duration=format_duration(entry.get("duration"))
                or entry.get("duration_string")
                or "",
                video_id=str(video_id),
            )
        )
    return results
