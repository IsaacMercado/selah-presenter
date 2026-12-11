"""Controlador único de reproducción: audio, video incrustado y proyección.

Todas las pestañas delegan acá. El panel derecho (``PlayerPanel``) es la única
interfaz de transporte: play/pausa, detener, anterior/siguiente, posición,
volumen y calidad.

La lógica usa un reloj, un timer y una fábrica de reproductores inyectables para
poder probarse sin wx ni libmpv.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from .text_style import TextStyle

logger = logging.getLogger(__name__)

# 50 ms: la diapositiva cambia como máximo 50 ms después del tiempo del XML.
# Con 200 ms la letra se percibía claramente tarde.
TICK_MS = 50
LOADING_TIMEOUT = 90

QUALITY_FORMATS: dict[str, str | None] = {
    "Auto": None,
    "1080p": "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best",
    "720p": "bestvideo[height<=720]+bestaudio/best[height<=720]/best",
    "480p": "bestvideo[height<=480]+bestaudio/best[height<=480]/best",
    "360p": "bestvideo[height<=360]+bestaudio/best[height<=360]/best",
    "240p": "bestvideo[height<=240]+bestaudio/best[height<=240]/best",
}


class MediaKind(StrEnum):
    NONE = "none"
    AUDIO = "audio"
    VIDEO = "video"


class PlaybackStatus(StrEnum):
    IDLE = "idle"
    LOADING = "loading"
    PLAYING = "playing"
    PAUSED = "paused"
    ERROR = "error"


@dataclass(frozen=True)
class PlaybackState:
    media: MediaKind = MediaKind.NONE
    status: PlaybackStatus = PlaybackStatus.IDLE
    title: str = ""
    position: float | None = None
    duration: float | None = None
    message: str = ""
    can_navigate: bool = False
    volume: int = 70
    video_height: int | None = None

    @property
    def playing(self) -> bool:
        return self.status is PlaybackStatus.PLAYING

    @property
    def loading(self) -> bool:
        return self.status is PlaybackStatus.LOADING


class TimerPort(Protocol):
    def start(self, interval_ms: int) -> None: ...

    def stop(self) -> None: ...


class AudioPort(Protocol):
    available: bool
    error: str | None
    end_reason: str | None
    paused: bool

    def play(self, path: str) -> bool: ...

    def stop(self) -> None: ...

    def toggle_pause(self) -> None: ...

    def set_volume(self, percent: float) -> None: ...

    def seek(self, seconds: float) -> None: ...

    def position(self) -> float | None: ...

    def duration(self) -> float | None: ...

    def close(self) -> None: ...


class VideoPort(AudioPort, Protocol):
    eof_reached: bool
    core_idle: bool
    video_height: int | None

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
    ) -> bool: ...

    def bind_escape(self, callback: Callable[[], None]) -> None: ...


class ProjectionPort(Protocol):
    display_index: int
    player: VideoPort | None

    def ensure_player(self) -> VideoPort | None: ...

    def play_video(self, target: str, ytdl_format: str | None = None) -> bool: ...

    def stop_video(self, *, notify: bool = False) -> None: ...

    def show_slide(self, path: str) -> bool: ...

    def show_text(
        self,
        title: str,
        body: str,
        *,
        background: str | None = None,
        style: TextStyle | None = None,
    ) -> None: ...

    def clear(self) -> None: ...


class PlaybackHost(Protocol):
    projection: ProjectionPort | None

    def show_status(self, text: str) -> None: ...

    def show_videos_page(self) -> None: ...

    def ensure_projection(self) -> ProjectionPort: ...

    def embedded_wid(self) -> int | None: ...


def _is_paused(player: AudioPort) -> bool:
    return bool(getattr(player, "paused", False))


def _end_reason(player: AudioPort) -> str | None:
    return getattr(player, "end_reason", None)


class PlaybackController:
    def __init__(
        self,
        host: PlaybackHost,
        *,
        audio: AudioPort,
        video_factory: Callable[[int | None], VideoPort],
        can_embed: Callable[[], bool],
        schedule: Callable[[Callable[[], None]], None],
        timer: TimerPort | None = None,
        timer_factory: Callable[
            [Callable[[object], None]],
            TimerPort,
        ]
        | None = None,
        clock: Callable[[], float] = time.monotonic,
        display_count: Callable[[], int] | None = None,
    ) -> None:
        self.host = host
        self.audio = audio
        self._video_factory = video_factory
        self._can_embed = can_embed
        self._schedule = schedule
        self._clock = clock

        if timer is not None:
            self._timer = timer
        elif timer_factory is not None:
            self._timer = timer_factory(self._on_timer)
        else:
            raise ValueError("se requiere timer o timer_factory")
        self._display_count = display_count or (lambda: 1)

        self._listeners: list[Callable[[PlaybackState], None]] = []
        self._media = MediaKind.NONE
        self._status = PlaybackStatus.IDLE
        self._title = ""
        self._active: VideoPort | None = None
        self._embedded: VideoPort | None = None
        self._window: VideoPort | None = None
        self._on_finished: Callable[[], None] | None = None
        self._navigator: tuple[Callable[[], None], Callable[[], None]] | None = None
        self._loading_since = 0.0
        self._message = ""
        self._volume = 70
        self._quality_index = 0
        self._transitioning = False

    # ---- Estado -------------------------------------

    @property
    def media(self) -> MediaKind:
        return self._media

    @property
    def status(self) -> PlaybackStatus:
        return self._status

    @property
    def available(self) -> bool:
        return self.audio.available

    def add_listener(self, listener: Callable[[PlaybackState], None]) -> None:
        self._listeners.append(listener)
        listener(self.state())

    def state(self) -> PlaybackState:
        player = self._current_player()
        position: float | None = None
        duration: float | None = None
        height: int | None = None
        if player is not None:
            position = player.position()
            duration = player.duration()
            if self._media is MediaKind.VIDEO:
                height = getattr(player, "video_height", None)

        return PlaybackState(
            media=self._media,
            status=self._status,
            title=self._title,
            position=position,
            duration=duration,
            message=self._message,
            can_navigate=self._navigator is not None,
            volume=self._volume,
            video_height=height,
        )

    def _current_player(self) -> AudioPort | VideoPort | None:
        if self._media is MediaKind.AUDIO:
            return self.audio
        if self._media is MediaKind.VIDEO:
            return self._active
        return None

    def _notify(self) -> None:
        state = self.state()
        for listener in list(self._listeners):
            listener(state)

    def _set_message(self, message: str) -> None:
        self._message = message
        self.host.show_status(message)

    # ---- Reproducción -------------------------------

    def _begin_transition(self) -> None:
        self._timer.stop()
        self._transitioning = True
        self._stop_transports()
        self._title = ""
        self._on_finished = None
        self._navigator = None
        self._message = ""

    def _complete_start(self, message: str) -> None:
        self._transitioning = False
        self._message = message
        self._timer.start(TICK_MS)
        self._notify()

    def _begin_loading(self, message: str) -> None:
        self._status = PlaybackStatus.LOADING
        self._loading_since = self._clock()
        self._message = message

    def play_audio(
        self,
        path: str,
        *,
        title: str,
        on_finished: Callable[[], None] | None = None,
        navigator: tuple[Callable[[], None], Callable[[], None]] | None = None,
    ) -> bool:
        if not self.audio.available:
            self.stop(
                message=f"mpv no disponible: {self.audio.error or 'libmpv no encontrada'}",
                error=True,
            )
            return False

        self._begin_transition()
        self._media = MediaKind.AUDIO
        self._title = title
        self._on_finished = on_finished
        self._navigator = navigator
        self._begin_loading("Cargando audio…")
        try:
            self.audio.set_volume(self._volume)
            started = self.audio.play(str(path))
        except Exception as exc:  # noqa: BLE001 - frontera con libmpv
            logger.exception("No se pudo iniciar el audio")
            self.stop(message=f"No se pudo reproducir el audio: {exc}", error=True)
            return False

        if not started:
            self.stop(message="No se pudo reproducir el audio", error=True)
            return False
        self._complete_start("Reproduciendo")
        return True

    def play_video(self, target: str, *, project: bool, title: str) -> bool:
        self._begin_transition()
        self._media = MediaKind.VIDEO
        self._title = title
        self._begin_loading("Conectando con el video…")

        try:
            player: VideoPort | None
            where = ""
            if project:
                projection = self.host.ensure_projection()
                player = projection.ensure_player()
                if player is not None:
                    player.set_volume(self._volume)
                    self._active = player
                    ok = projection.play_video(target, self._quality_format())
                    where = (
                        f"Proyectando en la pantalla {projection.display_index + 1}"
                        if projection.display_index
                        else "Proyectando (una sola pantalla)"
                    )
                else:
                    # Wayland o embedding no disponible: ventana externa real.
                    player = self._ensure_window()
                    if not player.available:
                        self.stop(
                            message=f"mpv no disponible: {player.error or ''}",
                            error=True,
                        )
                        return False
                    self._active = player
                    display = 1 if self._display_count() > 1 else 0
                    ok = player.play(
                        target,
                        fullscreen=True,
                        display=display,
                        ytdl_format=self._quality_format(),
                    )
                    where = (
                        "Proyectando en la pantalla 2"
                        if display
                        else "Proyectando (una sola pantalla)"
                    )
            else:
                player = self._ensure_embedded()
                if player is not None:
                    where = "Reproduciendo aquí"
                else:
                    player = self._ensure_window()
                    where = "Reproduciendo en ventana de mpv"
                if not player.available:
                    self.stop(
                        message=f"mpv no disponible: {player.error or ''}",
                        error=True,
                    )
                    return False
                self._active = player
                ok = player.play(target, ytdl_format=self._quality_format())
        except Exception as exc:  # noqa: BLE001 - frontera con mpv/GUI
            logger.exception("No se pudo iniciar el video")
            self.stop(message=f"No se pudo reproducir el video: {exc}", error=True)
            return False

        if not ok:
            self.stop(message="No se pudo reproducir el video", error=True)
            return False

        self._complete_start(where)
        return True

    def toggle_pause(self) -> None:
        player = self._current_player()
        if player is None:
            return
        try:
            player.toggle_pause()
        except Exception:  # noqa: BLE001 - frontera con libmpv
            logger.exception("No se pudo cambiar la pausa")
            return
        self._sync_pause(player)
        self._notify()

    def stop(
        self,
        *,
        message: str = "",
        notify: bool = True,
        error: bool = False,
    ) -> None:
        self._transitioning = False
        self._timer.stop()
        self._stop_transports()
        self._media = MediaKind.NONE
        self._status = PlaybackStatus.ERROR if error else PlaybackStatus.IDLE
        self._title = ""
        self._on_finished = None
        self._navigator = None
        self._message = message
        if notify:
            self._notify()

    def seek_fraction(self, fraction: float) -> None:
        player = self._current_player()
        duration = player.duration() if player is not None else None
        if player is None or duration is None or duration <= 0:
            return
        target = max(0.0, min(duration, fraction * duration))
        player.seek(target)
        self._notify()

    def set_volume(self, percent: float) -> None:
        self._volume = int(max(0, min(100, percent)))
        self.audio.set_volume(self._volume)
        for player in (self._embedded, self._window):
            if player is not None:
                player.set_volume(self._volume)
        projection = self.host.projection
        if projection is not None and projection.player is not None:
            projection.player.set_volume(self._volume)
        self._notify()

    def set_quality(self, index: int) -> None:
        if 0 <= index < len(QUALITY_FORMATS):
            self._quality_index = index

    def _quality_format(self) -> str | None:
        names = list(QUALITY_FORMATS)
        return QUALITY_FORMATS[names[self._quality_index]]

    def navigate_previous(self) -> None:
        if self._navigator is not None:
            self._navigator[0]()

    def navigate_next(self) -> None:
        if self._navigator is not None:
            self._navigator[1]()

    # ---- Transportes --------------------------------

    def _stop_transports(self) -> None:
        self._media = MediaKind.NONE
        self._status = PlaybackStatus.IDLE
        self._active = None
        self.audio.stop()
        for player in (self._embedded, self._window):
            if player is not None:
                player.stop()
        projection = self.host.projection
        if projection is not None:
            projection.stop_video(notify=False)

    def _ensure_embedded(self) -> VideoPort | None:
        if self._embedded is not None and self._embedded.available:
            return self._embedded
        if not self._can_embed():
            return None

        self.host.show_videos_page()
        wid = self.host.embedded_wid()
        if not wid:
            return None

        self._embedded = self._video_factory(wid)
        if not self._embedded.available:
            self._embedded.close()
            self._embedded = None
            return None
        self._embedded.set_volume(self._volume)
        self._embedded.bind_escape(lambda: self._schedule(self.stop))
        return self._embedded

    def _ensure_window(self) -> VideoPort:
        if self._window is None or not self._window.available:
            if self._window is not None:
                self._window.close()
            self._window = self._video_factory(None)
            if self._window.available:
                self._window.set_volume(self._volume)
                self._window.bind_escape(lambda: self._schedule(self.stop))
        return self._window

    # ---- Temporizador --------------------------------

    def _on_timer(self, _event: object = None) -> None:
        if self._transitioning:
            return
        if self._media is MediaKind.NONE:
            self._timer.stop()
            return

        player = self._current_player()
        if player is None:
            self.stop(message="No hay un reproductor activo", error=True)
            return

        reason = _end_reason(player)
        if reason == "error":
            self.stop(message="No se pudo reproducir el contenido", error=True)
            return
        if reason == "eof" or bool(getattr(player, "eof_reached", False)):
            self._finish()
            return

        position = player.position()
        if self._status is PlaybackStatus.LOADING:
            if position is not None:
                self._mark_loaded(player)
            else:
                self._update_loading()
                return
        else:
            if (
                self._media is MediaKind.AUDIO
                and position is not None
                and (duration := player.duration())
                and position >= duration - 0.3
            ):
                self._finish()
                return
            self._sync_pause(player)
        self._notify()

    def _mark_loaded(self, player: AudioPort) -> None:
        self._status = (
            PlaybackStatus.PAUSED if _is_paused(player) else PlaybackStatus.PLAYING
        )
        height = getattr(player, "video_height", None)
        quality = f" en {height}p" if height and self._media is MediaKind.VIDEO else ""
        self._message = f"Reproduciendo{quality}"

    def _sync_pause(self, player: AudioPort) -> None:
        if self._status in (PlaybackStatus.PLAYING, PlaybackStatus.PAUSED):
            self._status = (
                PlaybackStatus.PAUSED if _is_paused(player) else PlaybackStatus.PLAYING
            )

    def _update_loading(self) -> None:
        elapsed = int(max(0.0, self._clock() - self._loading_since))
        if elapsed >= LOADING_TIMEOUT:
            self.stop(
                message="No se pudo iniciar la reproducción (tiempo de espera agotado)",
                error=True,
            )
            return
        self._message = f"Cargando… {elapsed} s"
        self._notify()

    def _finish(self) -> None:
        callback = self._on_finished
        message = (
            "Himno terminado" if self._media is MediaKind.AUDIO else "Video terminado"
        )
        self.stop(message=message)
        if callback is not None:
            self._schedule(callback)

    def on_projection_video_stopped(self) -> None:
        """La proyección dejó de mostrar el video (ESC o ventana cerrada)."""
        projection = self.host.projection
        if (
            self._media is MediaKind.VIDEO
            and projection is not None
            and self._active is projection.player
        ):
            self.stop(message="Proyección detenida")

    # ---- Cierre -------------------------------------

    def close(self) -> None:
        self.stop(notify=False)
        self._timer.stop()
        self.audio.close()
        for player in (self._embedded, self._window):
            if player is not None:
                player.close()
        self._embedded = None
        self._window = None
