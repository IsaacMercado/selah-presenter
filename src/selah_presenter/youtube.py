"""Búsqueda de videos en YouTube usando yt-dlp."""

from __future__ import annotations

import re
from dataclasses import dataclass

import yt_dlp

_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,64}$")
_YOUTUBE_DOMAINS = frozenset({"youtube.com", "youtube-nocookie.com"})


def _is_youtube_host(hostname: str | None) -> bool:
    if not hostname:
        return False
    host = hostname.casefold().rstrip(".")
    if host == "youtu.be":
        return True
    return any(
        host == domain or host.endswith(f".{domain}") for domain in _YOUTUBE_DOMAINS
    )


def _valid_video_id(value: str) -> str:
    value = value.strip()
    return value if _VIDEO_ID_RE.fullmatch(value) else ""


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
    if parsed.scheme not in ("http", "https"):
        return ""
    if not _is_youtube_host(parsed.hostname):
        return ""

    host = (parsed.hostname or "").casefold().rstrip(".")
    if host == "youtu.be":
        parts = [part for part in parsed.path.split("/") if part]
        return _valid_video_id(parts[0]) if parts else ""

    values = parse_qs(parsed.query).get("v")
    if values:
        return _valid_video_id(values[0])
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) >= 2 and parts[0] in ("shorts", "embed", "live"):
        return _valid_video_id(parts[1])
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
        "noplaylist": True,
        "socket_timeout": 15,
        "retries": 1,
        "fragment_retries": 0,
        "extractor_retries": 1,
    }

    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(f"ytsearch{limit}:{query}", download=False)
    if not isinstance(info, dict):
        return []

    results: list[YouTubeResult] = []
    for entry in info.get("entries") or []:
        if not isinstance(entry, dict):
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
