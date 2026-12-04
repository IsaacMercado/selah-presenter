"""Segunda pantalla única: máquina de estados para todo lo que se proyecta.

Modos (siempre uno solo visible):

- ``hidden``: pantalla negra (o ventana oculta).
- ``slide``: imagen de diapositiva (himnos).
- ``text``: título y texto dibujados por wx.
- ``video``: video de mpv incrustado.
- ``text_video``: video de fondo en bucle + texto como subtítulo ASS.

Así la proyección de himnos, citas y videos comparte una sola ventana y no se
apilan dos frames distintos.
"""

from __future__ import annotations

from collections.abc import Callable
from enum import StrEnum

import wx

from ..config import OVERLAY_PATH
from ..player import MPVVideo, can_embed
from .slide_panel import SlidePanel
from .text_overlay import write_ass
from .text_panel import TextPanel

SECOND_DISPLAY_SIZE = (1100, 700)
BACKGROUND_VIDEO_SIZE = (1920, 1080)


class StageMode(StrEnum):
    HIDDEN = "hidden"
    SLIDE = "slide"
    TEXT = "text"
    VIDEO = "video"
    TEXT_VIDEO = "text_video"


class ProjectionFrame(wx.Frame):
    def __init__(
        self,
        on_video_stopped: Callable[[], None] | None = None,
    ) -> None:
        self._on_video_stopped = on_video_stopped
        self._display_index = 1 if wx.Display.GetCount() > 1 else 0
        self._second_display = self._display_index > 0
        self._mode = StageMode.HIDDEN

        if self._second_display:
            geometry = wx.Display(self._display_index).GetGeometry()
            super().__init__(
                None,
                title="Proyección",
                pos=geometry.GetPosition(),
                size=geometry.GetSize(),
                style=wx.BORDER_NONE,
            )
        else:
            super().__init__(None, title="Proyección", size=SECOND_DISPLAY_SIZE)

        self.SetBackgroundColour(wx.BLACK)
        self.image_panel = SlidePanel(self)
        self.text_panel = TextPanel(self)
        self.video_panel = wx.Panel(self)
        self.video_panel.SetBackgroundColour(wx.BLACK)
        self.text_panel.Hide()
        self.video_panel.Hide()

        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.image_panel, 1, wx.EXPAND)
        sizer.Add(self.text_panel, 1, wx.EXPAND)
        sizer.Add(self.video_panel, 1, wx.EXPAND)
        self.SetSizer(sizer)

        self.player: MPVVideo | None = None

        self.Bind(wx.EVT_CLOSE, self._close)
        self.Bind(wx.EVT_CHAR_HOOK, self._on_key)

        if not self._second_display:
            self.Centre()

        self.SetFocus()

    # ---- Estado -------------------------------------

    @property
    def mode(self) -> StageMode:
        return self._mode

    @property
    def display_index(self) -> int:
        return self._display_index

    @property
    def is_borderless(self) -> bool:
        return self._second_display

    @property
    def showing_video(self) -> bool:
        return self._mode in (StageMode.VIDEO, StageMode.TEXT_VIDEO)

    def ensure_player(self) -> MPVVideo | None:
        """Crea (una sola vez) el mpv incrustado en el panel de video."""
        if self.player is not None and self.player.available:
            return self.player
        if self.player is not None:
            self.player.close()
            self.player = None

        self.Show()
        self._show_only(self.video_panel)
        self.Layout()
        self.Update()
        wx.YieldIfNeeded()

        wid = 0
        if can_embed():
            try:
                wid = int(self.video_panel.GetHandle())
            except (TypeError, ValueError, RuntimeError):
                wid = 0

        self.player = MPVVideo(wid=wid) if wid else MPVVideo()
        if not self.player.available:
            self.player.close()
            self.player = None
            return None

        self.player.bind_escape(lambda: wx.CallAfter(self.clear))
        return self.player

    # ---- Transiciones -------------------------------

    def show_slide(self, path: str) -> bool:
        self._stop_player()
        self._mode = StageMode.SLIDE
        ok = self.image_panel.load_image(path)
        self._show_only(self.image_panel)
        self._present()
        return ok

    def show_text(
        self,
        title: str,
        body: str,
        *,
        background: str | None = None,
    ) -> None:
        self._stop_player()

        if background and self._play_text_background(background, title, body):
            return

        self._mode = StageMode.TEXT
        self.text_panel.set_text(title, body)
        self._show_only(self.text_panel)
        self._present()

    def play_video(self, target: str, ytdl_format: str | None = None) -> bool:
        player = self.ensure_player()
        if player is None:
            return False

        self._mode = StageMode.VIDEO
        self._show_only(self.video_panel)
        self._present()
        self.video_panel.SetFocus()
        return player.play(target, ytdl_format=ytdl_format)

    def stop_video(self, *, notify: bool = False) -> None:
        had_video = self.showing_video
        self._stop_player()
        if self._mode in (StageMode.VIDEO, StageMode.TEXT_VIDEO):
            self._mode = StageMode.HIDDEN
            self._show_only(None)
        if notify and had_video and self._on_video_stopped is not None:
            self._on_video_stopped()

    def clear(self) -> None:
        """Detiene todo, deja la pantalla en negro y oculta la ventana."""
        self.stop_video(notify=True)
        self._mode = StageMode.HIDDEN
        self.image_panel.set_image(None)
        self.text_panel.set_text("", "")
        self._show_only(None)
        self.Hide()

    def destroy(self) -> None:
        if self.player is not None:
            self.player.close()
            self.player = None
        self.Destroy()

    # ---- Internos -----------------------------------

    def _play_text_background(self, video: str, title: str, body: str) -> bool:
        player = self.ensure_player()
        if player is None:
            return False

        # El ASS se mapea al frame de video (16:9), no al tamaño de la ventana.
        width, height = BACKGROUND_VIDEO_SIZE

        try:
            overlay = write_ass(OVERLAY_PATH, title, body, width, height)
        except OSError as exc:
            wx.LogWarning(f"No se pudo generar el texto: {exc}")
            return False

        self._mode = StageMode.TEXT_VIDEO
        self._show_only(self.video_panel)
        self._present()
        self.video_panel.SetFocus()
        if not player.play(
            video,
            loop=True,
            muted=True,
            subtitles=str(overlay),
        ):
            self._mode = StageMode.TEXT
            return False
        return True

    def _stop_player(self) -> None:
        if self.player is not None:
            self.player.stop()

    def _show_only(self, panel: wx.Window | None) -> None:
        for candidate in (self.image_panel, self.text_panel, self.video_panel):
            if candidate is panel:
                candidate.Show()
            else:
                candidate.Hide()
        self.Layout()

    def _present(self) -> None:
        if not self.IsShown():
            self.Show()
        self.Raise()
        self.SetFocus()

    # ---- Eventos ------------------------------------

    def _on_key(self, event: wx.KeyEvent) -> None:
        key = event.GetKeyCode()
        if key == wx.WXK_ESCAPE:
            self.clear()
            return
        if key == wx.WXK_F11 and not self._second_display:
            self.ShowFullScreen(not self.IsFullScreen())
            return
        event.Skip()

    def _close(self, _event: wx.CloseEvent) -> None:
        # Cerrar la ventana equivale a dejar de proyectar, sin destruirla.
        self.clear()
