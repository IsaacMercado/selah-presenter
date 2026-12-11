"""Panel de transporte: la única interfaz de reproducción de la aplicación."""

from __future__ import annotations

import time

import wx

from . import icons
from .media_row import IconButton
from ..playback import (
    QUALITY_FORMATS,
    MediaKind,
    PlaybackController,
    PlaybackState,
)


def _format_time(seconds: float | None) -> str:
    if seconds is None or seconds < 0:
        seconds = 0
    total = int(seconds)
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


class PlayerPanel(wx.Panel):
    def __init__(self, parent: wx.Window, controller: PlaybackController) -> None:
        super().__init__(parent)
        self.controller = controller
        self._last_seek = 0.0
        self._build()
        controller.add_listener(self.apply_state)

    def _build(self) -> None:
        background = self.GetBackgroundColour()

        self.title = wx.StaticText(
            self, label="Sin reproducción", style=wx.ST_ELLIPSIZE_END
        )
        title_font = self.title.GetFont()
        title_font.SetWeight(wx.FONTWEIGHT_BOLD)
        self.title.SetFont(title_font)
        self.title.SetMinSize((80, -1))

        self.prev_btn = IconButton(
            self,
            name="prev",
            tooltip="Anterior",
            on_click=self.controller.navigate_previous,
            size=22,
            background=background,
            enabled=False,
        )
        self.play_btn = IconButton(
            self,
            name="play",
            tooltip="Reproducir / pausar",
            on_click=self.controller.toggle_pause,
            size=30,
            background=background,
        )
        self.stop_btn = IconButton(
            self,
            name="stop",
            tooltip="Detener",
            on_click=lambda: self.controller.stop(message="Detenido"),
            size=22,
            background=background,
        )
        self.next_btn = IconButton(
            self,
            name="next",
            tooltip="Siguiente",
            on_click=self.controller.navigate_next,
            size=22,
            background=background,
            enabled=False,
        )

        self.time_label = wx.StaticText(self, label="00:00 / 00:00")

        transport = wx.BoxSizer(wx.HORIZONTAL)
        transport.Add(self.prev_btn, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 4)
        transport.Add(self.play_btn, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 4)
        transport.Add(self.stop_btn, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 4)
        transport.Add(self.next_btn, 0, wx.ALIGN_CENTER_VERTICAL)
        transport.AddStretchSpacer(1)
        transport.Add(self.time_label, 0, wx.ALIGN_CENTER_VERTICAL)

        self.seek = wx.Slider(
            self, value=0, minValue=0, maxValue=1000, style=wx.SL_HORIZONTAL
        )
        self.seek.SetToolTip("Posición")
        self.seek.Bind(wx.EVT_SLIDER, self._on_seek)

        volume_icon = wx.StaticBitmap(
            self, bitmap=icons.icon("volume", 18, background=background)
        )
        self.volume = wx.Slider(self, value=70, minValue=0, maxValue=100, size=(90, -1))
        self.volume.SetToolTip("Volumen")
        self.volume.Bind(wx.EVT_SLIDER, self._on_volume)

        quality_label = wx.StaticText(self, label="Calidad")
        self.quality = wx.Choice(self, choices=list(QUALITY_FORMATS), size=(92, -1))
        self.quality.SetSelection(0)
        self.quality.SetToolTip("Calidad para YouTube y otros sitios (siguiente video)")
        self.quality.Bind(wx.EVT_CHOICE, self._on_quality)

        options = wx.BoxSizer(wx.HORIZONTAL)
        options.Add(volume_icon, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 4)
        options.Add(self.volume, 0, wx.ALIGN_CENTER_VERTICAL)
        options.AddStretchSpacer(1)
        options.Add(quality_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        options.Add(self.quality, 0, wx.ALIGN_CENTER_VERTICAL)

        self.message = wx.StaticText(self, label="", style=wx.ST_ELLIPSIZE_END)
        self.message.SetForegroundColour(icons.muted_colour())
        self.message.SetMinSize((80, -1))

        root = wx.BoxSizer(wx.VERTICAL)
        root.Add(self.title, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 10)
        root.Add(transport, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 10)
        root.Add(self.seek, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 10)
        root.Add(options, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 10)
        root.Add(self.message, 0, wx.EXPAND | wx.ALL, 10)
        self.SetSizer(root)

    # ---- Estado -------------------------------------

    def apply_state(self, state: PlaybackState) -> None:
        if self.IsBeingDeleted():
            return

        self.title.SetLabel(state.title or "Sin reproducción")

        position = state.position or 0.0
        duration = state.duration or 0.0
        self.time_label.SetLabel(f"{_format_time(position)} / {_format_time(duration)}")

        if duration > 0 and time.monotonic() - self._last_seek > 0.6:
            value = int(min(1.0, position / duration) * 1000)
            if value != self.seek.GetValue():
                self.seek.SetValue(value)

        active = state.media is not MediaKind.NONE
        self.seek.Enable(duration > 0 or active)
        self.play_btn.set_enabled(active)
        self.stop_btn.set_enabled(active)
        self.play_btn.set_icon("pause" if state.playing else "play")
        self.prev_btn.set_enabled(state.can_navigate)
        self.next_btn.set_enabled(state.can_navigate)

        if self.volume.GetValue() != state.volume:
            self.volume.SetValue(state.volume)

        label = state.message
        if state.loading and state.position is None:
            label = label or "Cargando…"
        self.message.SetLabel(label)

    # ---- Eventos ------------------------------------

    def _on_seek(self, _event: wx.CommandEvent) -> None:
        self._last_seek = time.monotonic()
        self.controller.seek_fraction(self.seek.GetValue() / 1000)

    def _on_volume(self, _event: wx.CommandEvent) -> None:
        self.controller.set_volume(self.volume.GetValue())

    def _on_quality(self, _event: wx.CommandEvent) -> None:
        self.controller.set_quality(self.quality.GetSelection())
