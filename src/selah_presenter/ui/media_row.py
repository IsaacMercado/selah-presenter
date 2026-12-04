"""Fila reutilizable con miniatura, textos y botones de acción."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import wx

from . import icons

THUMBNAIL_SIZE = (96, 54)
_CURSORS: dict[bool, wx.Cursor] = {}


def _cursor(hand: bool) -> wx.Cursor:
    # Se crean al primer uso: wx.Cursor necesita que wx.App ya exista.
    if hand not in _CURSORS:
        _CURSORS[hand] = wx.Cursor(wx.CURSOR_HAND if hand else wx.CURSOR_ARROW)
    return _CURSORS[hand]


@dataclass(frozen=True)
class RowAction:
    icon: str
    tooltip: str
    callback: Callable[[], None]
    enabled: bool = True


class IconButton(wx.StaticBitmap):
    """Icono clicable sin el marco de un botón."""

    def __init__(
        self,
        parent: wx.Window,
        *,
        name: str,
        tooltip: str,
        on_click: Callable[[], None],
        size: int = 22,
        background: wx.Colour | None = None,
        enabled: bool = True,
    ) -> None:
        self._name = name
        self._size = size
        self._background = background or parent.GetBackgroundColour()
        self._on_click = on_click
        self._enabled = enabled
        super().__init__(parent, bitmap=self._bitmap())
        self.SetToolTip(tooltip)
        self.SetCursor(_cursor(enabled))
        self.Bind(wx.EVT_LEFT_UP, self._clicked)

    def _bitmap(self) -> wx.Bitmap:
        foreground = icons.text_colour() if self._enabled else icons.muted_colour()
        return icons.icon(
            self._name,
            self._size,
            foreground=foreground,
            background=self._background,
        )

    def set_enabled(self, enabled: bool) -> None:
        if enabled == self._enabled:
            return
        self._enabled = enabled
        self.SetBitmap(self._bitmap())
        self.SetCursor(_cursor(enabled))
        self.Enable(enabled)
        self.Refresh()

    def set_icon(self, name: str) -> None:
        if name == self._name:
            return
        self._name = name
        self.SetBitmap(self._bitmap())
        self.Refresh()

    def _clicked(self, _event: wx.MouseEvent) -> None:
        if self._enabled:
            self._on_click()


class MediaRow(wx.Panel):
    """Miniatura a la izquierda, título/subtítulo y acciones a la derecha."""

    def __init__(
        self,
        parent: wx.Window,
        *,
        title: str,
        subtitle: str = "",
        thumbnail: wx.Bitmap | None = None,
        actions: tuple[RowAction, ...] = (),
        on_activate: Callable[[], None] | None = None,
        background: wx.Colour | None = None,
        placeholder_icon: str = "video",
    ) -> None:
        background = background or parent.GetBackgroundColour()
        super().__init__(parent)
        self.SetBackgroundColour(background)
        self._on_activate = on_activate
        self._buttons: list[IconButton] = []

        self._thumbnail = wx.StaticBitmap(
            self,
            bitmap=thumbnail
            or icons.placeholder(
                *THUMBNAIL_SIZE, placeholder_icon, background=background
            ),
        )

        self._title = wx.StaticText(self, label=title, style=wx.ST_ELLIPSIZE_END)
        title_font = self._title.GetFont()
        title_font.SetWeight(wx.FONTWEIGHT_BOLD)
        self._title.SetFont(title_font)
        self._title.SetMinSize((80, -1))
        self._title.SetForegroundColour(icons.text_colour())

        self._subtitle = wx.StaticText(self, label=subtitle, style=wx.ST_ELLIPSIZE_END)
        self._subtitle.SetMinSize((80, -1))
        self._subtitle.SetForegroundColour(icons.muted_colour())

        texts = wx.BoxSizer(wx.VERTICAL)
        texts.Add(self._title, 0, wx.EXPAND)
        if subtitle:
            texts.Add(self._subtitle, 0, wx.EXPAND | wx.TOP, 2)

        buttons = wx.BoxSizer(wx.HORIZONTAL)
        for action in actions:
            button = IconButton(
                self,
                name=action.icon,
                tooltip=action.tooltip,
                on_click=action.callback,
                size=20,
                background=background,
                enabled=action.enabled,
            )
            button.SetMinSize((28, 28))
            buttons.Add(button, 0, wx.LEFT, 2)
            self._buttons.append(button)

        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(self._thumbnail, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 10)
        row.Add(texts, 1, wx.ALIGN_CENTER_VERTICAL)
        row.Add(buttons, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 4)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(row, 1, wx.EXPAND | wx.ALL, 6)
        self.SetSizer(outer)
        self.SetMinSize((-1, 66))

        if on_activate is not None:
            for window in (self, self._thumbnail, self._title, self._subtitle):
                window.SetCursor(_cursor(True))
                window.Bind(wx.EVT_LEFT_DCLICK, self._activate)

    def set_thumbnail(self, bitmap: wx.Bitmap) -> None:
        self._thumbnail.SetBitmap(bitmap)
        self._thumbnail.Refresh()

    def _activate(self, _event: wx.MouseEvent) -> None:
        if self._on_activate is not None:
            self._on_activate()
