"""Dobles de prueba reutilizables, sin dependencias de wx ni libmpv."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ManualClock:
    """Reloj monotónico controlado manualmente."""

    current: float = 0.0

    def monotonic(self) -> float:
        return self.current

    def advance(self, seconds: float) -> float:
        self.current += seconds
        return self.current


@dataclass
class ManualTimer:
    """Timer mínimo con una API independiente de la interfaz."""

    interval_ms: int | None = None
    running: bool = False
    ticks: int = 0

    def start(self, interval_ms: int) -> None:
        self.interval_ms = interval_ms
        self.running = True

    def stop(self) -> None:
        self.running = False

    def is_running(self) -> bool:
        return self.running

    def tick(self) -> bool:
        """Simula un disparo; devuelve si el timer estaba activo."""
        if not self.running:
            return False
        self.ticks += 1
        return True


@dataclass
class FakeMediaPlayer:
    """Reproductor compatible con el uso actual de ``MPVVideo``/``MPVAudio``."""

    available: bool = True
    error: str | None = None
    fail_play: bool = False
    end_reason: str | None = None
    eof_reached: bool = False
    core_idle: bool = True
    video_height: int | None = 720
    paused: bool = False
    volume: int = 70
    position_seconds: float | None = None
    duration_seconds: float | None = None
    play_calls: list[dict[str, Any]] = field(default_factory=list)
    seek_calls: list[float] = field(default_factory=list)
    escape_callbacks: list[Any] = field(default_factory=list)
    closed: bool = False

    def play(
        self,
        target: str,
        fullscreen: bool = False,
        display: int = 0,
        ytdl_format: str | None = None,
        *,
        loop: bool = False,
        muted: bool = False,
        subtitles: str | None = None,
    ) -> bool:
        self.play_calls.append(
            {
                "target": target,
                "fullscreen": fullscreen,
                "display": display,
                "ytdl_format": ytdl_format,
                "loop": loop,
                "muted": muted,
                "subtitles": subtitles,
            }
        )
        if self.fail_play or not self.available:
            self.end_reason = "error"
            return False
        self.end_reason = None
        self.eof_reached = False
        self.core_idle = False
        self.paused = False
        self.position_seconds = 0.0
        return True

    def finish(self, reason: str = "eof") -> None:
        self.end_reason = reason
        self.eof_reached = reason == "eof"
        self.core_idle = True

    def stop(self) -> None:
        self.end_reason = "stop"
        self.eof_reached = False
        self.core_idle = True
        self.paused = False
        self.position_seconds = None

    def pause(self) -> None:
        self.paused = True

    def unpause(self) -> None:
        self.paused = False

    def toggle_pause(self) -> None:
        self.paused = not self.paused

    def seek(self, seconds: float) -> None:
        self.seek_calls.append(seconds)
        self.position_seconds = seconds

    def set_volume(self, percent: float) -> None:
        self.volume = int(max(0, min(100, percent)))

    def position(self) -> float | None:
        return self.position_seconds

    def duration(self) -> float | None:
        return self.duration_seconds

    def bind_escape(self, callback: Any) -> None:
        self.escape_callbacks.append(callback)

    def emit_escape(self) -> None:
        for callback in tuple(self.escape_callbacks):
            callback()

    def close(self) -> None:
        self.closed = True
        self.available = False
        self.core_idle = True
