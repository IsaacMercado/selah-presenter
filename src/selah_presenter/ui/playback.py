"""Controlador único de reproducción: audio, video incrustado y proyección.

Todas las pestañas delegan acá. El panel derecho (``PlayerPanel``) es la única
interfaz de transporte: play/pausa, detener, anterior/siguiente, posición,
volumen y calidad.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

import wx

from ..player import MPVAudio, MPVVideo, can_embed

if TYPE_CHECKING:
    from .main_frame import MainFrame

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


@dataclass(frozen=True)
class PlaybackState:
    mode: str = "idle"  # idle | audio | video
    title: str = ""
    playing: bool = False
    position: float | None = None
    duration: float | None = None
    loading: bool = False
    message: str = ""
    can_navigate: bool = False
    volume: int = 70
    video_height: int | None = None


class PlaybackController:
    def __init__(self, app: MainFrame) -> None:
        self.app = app
        self.audio = MPVAudio()
        self.timer = wx.Timer(app)
        app.Bind(wx.EVT_TIMER, self._on_timer, self.timer)

        self._listeners: list[Callable[[PlaybackState], None]] = []
        self._mode = "idle"
        self._title = ""
        self._active: MPVVideo | None = None
        self._embedded: MPVVideo | None = None
        self._window: MPVVideo | None = None
        self._on_finished: Callable[[], None] | None = None
        self._navigator: tuple[Callable[[], None], Callable[[], None]] | None = None
        self._loading = False
        self._loading_since = 0.0
        self._message = ""
        self._volume = 70
        self._quality_index = 0
        self._paused = False

    # ---- Estado -------------------------------------

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def available(self) -> bool:
        return self.audio.available

    def add_listener(self, listener: Callable[[PlaybackState], None]) -> None:
        self._listeners.append(listener)
        listener(self.state())

    def state(self) -> PlaybackState:
        position: float | None = None
        duration: float | None = None
        height: int | None = None

        if self._mode == "audio":
            position = self.audio.position()
            duration = self.audio.duration()
        elif self._mode == "video" and self._active is not None:
            position = self._active.position()
            duration = self._active.duration()
            height = self._active.video_height

        playing = self._mode != "idle" and not self._paused
        return PlaybackState(
            mode=self._mode,
            title=self._title,
            playing=playing,
            position=position,
            duration=duration,
            loading=self._loading,
            message=self._message,
            can_navigate=self._navigator is not None,
            volume=self._volume,
            video_height=height,
        )

    def _notify(self) -> None:
        state = self.state()
        for listener in list(self._listeners):
            listener(state)

    def _set_message(self, message: str) -> None:
        self._message = message
        self.app.show_status(message)

    # ---- Reproducción -------------------------------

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
                message=f"mpv no disponible: {self.audio.error or 'libmpv no encontrada'}"
            )
            return False

        self._stop_transports()
        self._mode = "audio"
        self._title = title
        self._on_finished = on_finished
        self._navigator = navigator
        self._loading = False
        self._message = ""
        self._paused = False
        self.audio.set_volume(self._volume)
        self.audio.play(path)
        self.timer.Start(TICK_MS)
        self._notify()
        return True

    def play_video(self, target: str, *, project: bool, title: str) -> bool:
        self._stop_transports()
        self._mode = "video"
        self._title = title
        self._on_finished = None
        self._navigator = None
        self._message = ""
        self._paused = False

        player: MPVVideo | None = None
        where = ""

        if project:
            projection = self.app.ensure_projection()
            player = projection.ensure_player()
            if player is not None:
                player.set_volume(self._volume)
                self._active = player
                self._begin_loading("Conectando con el video…")
                ok = projection.play_video(target, self._quality_format())
                where = (
                    f"Proyectando en la pantalla {projection.display_index + 1}"
                    if projection.display_index
                    else "Proyectando (una sola pantalla)"
                )
            else:
                player = self._ensure_window()
                if not player.available:
                    self.stop(message=f"mpv no disponible: {player.error or ''}")
                    return False
                self._active = player
                self._begin_loading("Conectando con el video…")
                display = 1 if wx.Display.GetCount() > 1 else 0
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
                self.stop(message=f"mpv no disponible: {player.error or ''}")
                return False
            self._active = player
            self._begin_loading("Cargando video…")
            ok = player.play(target, ytdl_format=self._quality_format())

        if not ok:
            self.stop(message="No se pudo reproducir el video")
            return False

        self.timer.Start(TICK_MS)
        self._set_message(where)
        self._notify()
        return True

    def toggle_pause(self) -> None:
        if self._mode == "audio":
            self.audio.toggle_pause()
        elif self._mode == "video" and self._active is not None:
            self._active.toggle_pause()
        else:
            return
        self._paused = not self._paused
        self._notify()

    def stop(self, *, message: str = "", notify: bool = True) -> None:
        self._stop_transports()
        self.timer.Stop()
        self._mode = "idle"
        self._title = ""
        self._on_finished = None
        self._navigator = None
        self._loading = False
        self._paused = False
        self._message = message
        if notify:
            self._notify()

    def seek_fraction(self, fraction: float) -> None:
        duration = self._duration()
        if duration is None or duration <= 0:
            return
        target = max(0.0, min(duration, fraction * duration))
        if self._mode == "audio":
            self.audio.seek(target)
        elif self._mode == "video" and self._active is not None:
            self._active.seek(target)
        self._notify()

    def set_volume(self, percent: float) -> None:
        self._volume = int(max(0, min(100, percent)))
        self.audio.set_volume(self._volume)
        for player in (self._embedded, self._window):
            if player is not None:
                player.set_volume(self._volume)
        projection = self.app.projection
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

    def _duration(self) -> float | None:
        if self._mode == "audio":
            return self.audio.duration()
        if self._mode == "video" and self._active is not None:
            return self._active.duration()
        return None

    def _stop_transports(self) -> None:
        self._mode = "idle"
        self._active = None
        self.audio.stop()
        for player in (self._embedded, self._window):
            if player is not None:
                player.stop()
        projection = self.app.projection
        if projection is not None:
            projection.stop_video(notify=False)

    def _ensure_embedded(self) -> MPVVideo | None:
        if self._embedded is not None and self._embedded.available:
            return self._embedded
        if not can_embed():
            return None

        self.app.show_videos_page()
        wid = self.app.videos_tab.embedded_wid()
        if not wid:
            return None

        self._embedded = MPVVideo(wid=wid)
        if not self._embedded.available:
            self._embedded.close()
            self._embedded = None
            return None
        self._embedded.set_volume(self._volume)
        self._embedded.bind_escape(lambda: wx.CallAfter(self.stop))
        return self._embedded

    def _ensure_window(self) -> MPVVideo:
        if self._window is None or not self._window.available:
            if self._window is not None:
                self._window.close()
            self._window = MPVVideo()
            if self._window.available:
                self._window.set_volume(self._volume)
                self._window.bind_escape(lambda: wx.CallAfter(self.stop))
        return self._window

    # ---- Temporizador -------------------------------

    def _on_timer(self, _event: wx.TimerEvent) -> None:
        if self._mode == "idle":
            self.timer.Stop()
            return

        if self._mode == "audio":
            position = self.audio.position()
            duration = self.audio.duration()
            if position is not None and duration and position >= duration - 0.3:
                self._finish()
                return
            self._notify()
            return

        player = self._active
        if player is None:
            self._finish()
            return
        if player.end_reason == "error" and player.position() is None:
            self.stop(message="No se pudo reproducir el video (error de mpv)")
            return
        if player.end_reason == "eof" or player.eof_reached:
            self._finish()
            return
        if player.core_idle or player.position() is None:
            self._update_loading()
            return

        if self._loading:
            self._loading = False
            height = player.video_height
            quality = f" en {height}p" if height else ""
            self._message = f"Reproduciendo{quality}"
        self._notify()

    def _begin_loading(self, message: str) -> None:
        self._loading = True
        self._loading_since = time.monotonic()
        self._message = message

    def _update_loading(self) -> None:
        elapsed = int(time.monotonic() - self._loading_since)
        if elapsed >= LOADING_TIMEOUT:
            self.stop(message="No se pudo iniciar el video (tiempo de espera agotado)")
            return
        self._message = f"Cargando video… {elapsed} s"
        self._notify()

    def _finish(self) -> None:
        callback = self._on_finished
        was_audio = self._mode == "audio"
        self.stop(message="Himno terminado" if was_audio else "Video terminado")
        if callback is not None:
            wx.CallAfter(callback)

    def on_projection_video_stopped(self) -> None:
        """La proyección dejó de mostrar el video (ESC o ventana cerrada)."""
        projection = self.app.projection
        if (
            self._mode == "video"
            and projection is not None
            and self._active is projection.player
        ):
            self.stop(message="Proyección detenida")

    # ---- Cierre -------------------------------------

    def close(self) -> None:
        self.stop(notify=False)
        self.timer.Stop()
        self.audio.close()
        for player in (self._embedded, self._window):
            if player is not None:
                player.close()
        self._embedded = None
        self._window = None
