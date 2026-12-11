"""Iconos vectoriales dibujados en memoria.

No se usan archivos ni fuentes: cada icono se dibuja con ``wx.GraphicsContext``
sobre un bitmap del color del panel, así se ve igual en cualquier tema. Los
bitmaps quedan cacheados por (nombre, tamaño, colores).
"""

from __future__ import annotations

from collections.abc import Callable

import wx

DrawFunction = Callable[[wx.GraphicsContext, float, wx.Colour, wx.Colour], None]


def _pen(color: wx.Colour, size: float, factor: float) -> wx.Pen:
    # wx.Pen exige un ancho entero.
    return wx.Pen(color, max(1, round(size * factor)))


def _play(gc: wx.GraphicsContext, s: float, color: wx.Colour, _bg: wx.Colour) -> None:
    pen = _pen(color, s, 0.07)
    pen.SetJoin(wx.JOIN_ROUND)
    pen.SetCap(wx.CAP_ROUND)
    gc.SetPen(pen)
    gc.SetBrush(wx.Brush(color))
    path = gc.CreatePath()
    path.MoveToPoint(s * 0.32, s * 0.20)
    path.AddLineToPoint(s * 0.78, s * 0.50)
    path.AddLineToPoint(s * 0.32, s * 0.80)
    path.CloseSubpath()
    gc.FillPath(path)
    gc.StrokePath(path)


def _pause(gc: wx.GraphicsContext, s: float, color: wx.Colour, _bg: wx.Colour) -> None:
    gc.SetPen(wx.TRANSPARENT_PEN)
    gc.SetBrush(wx.Brush(color))
    gc.DrawRoundedRectangle(s * 0.28, s * 0.20, s * 0.16, s * 0.60, s * 0.05)
    gc.DrawRoundedRectangle(s * 0.56, s * 0.20, s * 0.16, s * 0.60, s * 0.05)


def _stop(gc: wx.GraphicsContext, s: float, color: wx.Colour, _bg: wx.Colour) -> None:
    gc.SetPen(wx.TRANSPARENT_PEN)
    gc.SetBrush(wx.Brush(color))
    gc.DrawRoundedRectangle(s * 0.27, s * 0.27, s * 0.46, s * 0.46, s * 0.06)


def _add(gc: wx.GraphicsContext, s: float, color: wx.Colour, _bg: wx.Colour) -> None:
    pen = _pen(color, s, 0.08)
    pen.SetCap(wx.CAP_ROUND)
    gc.SetPen(pen)
    path = gc.CreatePath()
    path.MoveToPoint(s * 0.5, s * 0.22)
    path.AddLineToPoint(s * 0.5, s * 0.78)
    path.MoveToPoint(s * 0.22, s * 0.5)
    path.AddLineToPoint(s * 0.78, s * 0.5)
    gc.StrokePath(path)


def _skip(
    gc: wx.GraphicsContext, s: float, color: wx.Colour, _bg: wx.Colour, direction: float
) -> None:
    gc.SetPen(wx.TRANSPARENT_PEN)
    gc.SetBrush(wx.Brush(color))
    bar_x = s * 0.18 if direction > 0 else s * 0.73
    gc.DrawRoundedRectangle(bar_x, s * 0.22, s * 0.09, s * 0.56, s * 0.03)

    pen = _pen(color, s, 0.07)
    pen.SetJoin(wx.JOIN_ROUND)
    gc.SetPen(pen)
    path = gc.CreatePath()
    if direction > 0:
        path.MoveToPoint(s * 0.34, s * 0.22)
        path.AddLineToPoint(s * 0.78, s * 0.50)
        path.AddLineToPoint(s * 0.34, s * 0.78)
    else:
        path.MoveToPoint(s * 0.66, s * 0.22)
        path.AddLineToPoint(s * 0.22, s * 0.50)
        path.AddLineToPoint(s * 0.66, s * 0.78)
    path.CloseSubpath()
    gc.FillPath(path)
    gc.StrokePath(path)


def _prev(gc: wx.GraphicsContext, s: float, color: wx.Colour, bg: wx.Colour) -> None:
    _skip(gc, s, color, bg, -1.0)


def _next(gc: wx.GraphicsContext, s: float, color: wx.Colour, bg: wx.Colour) -> None:
    _skip(gc, s, color, bg, 1.0)


def _volume(gc: wx.GraphicsContext, s: float, color: wx.Colour, _bg: wx.Colour) -> None:
    gc.SetPen(wx.TRANSPARENT_PEN)
    gc.SetBrush(wx.Brush(color))
    path = gc.CreatePath()
    path.MoveToPoint(s * 0.14, s * 0.40)
    path.AddLineToPoint(s * 0.30, s * 0.40)
    path.AddLineToPoint(s * 0.47, s * 0.24)
    path.AddLineToPoint(s * 0.47, s * 0.76)
    path.AddLineToPoint(s * 0.30, s * 0.60)
    path.AddLineToPoint(s * 0.14, s * 0.60)
    path.CloseSubpath()
    gc.FillPath(path)

    pen = _pen(color, s, 0.08)
    pen.SetCap(wx.CAP_ROUND)
    pen.SetJoin(wx.JOIN_ROUND)
    gc.SetPen(pen)
    for offset, reach in ((0.0, 0.10), (0.10, 0.18)):
        wave = gc.CreatePath()
        wave.MoveToPoint(s * (0.56 + offset), s * (0.50 - reach))
        wave.AddLineToPoint(s * (0.62 + offset), s * 0.50)
        wave.AddLineToPoint(s * (0.56 + offset), s * (0.50 + reach))
        gc.StrokePath(wave)


def _project(
    gc: wx.GraphicsContext, s: float, color: wx.Colour, _bg: wx.Colour
) -> None:
    pen = _pen(color, s, 0.075)
    pen.SetJoin(wx.JOIN_ROUND)
    gc.SetPen(pen)
    gc.SetBrush(wx.TRANSPARENT_BRUSH)
    gc.DrawRoundedRectangle(s * 0.12, s * 0.16, s * 0.76, s * 0.54, s * 0.07)
    gc.StrokeLine(s * 0.50, s * 0.70, s * 0.50, s * 0.80)
    gc.StrokeLine(s * 0.32, s * 0.82, s * 0.68, s * 0.82)

    gc.SetPen(wx.TRANSPARENT_PEN)
    gc.SetBrush(wx.Brush(color))
    triangle = gc.CreatePath()
    triangle.MoveToPoint(s * 0.42, s * 0.30)
    triangle.AddLineToPoint(s * 0.62, s * 0.43)
    triangle.AddLineToPoint(s * 0.42, s * 0.56)
    triangle.CloseSubpath()
    gc.FillPath(triangle)


def _trash(gc: wx.GraphicsContext, s: float, color: wx.Colour, bg: wx.Colour) -> None:
    gc.SetPen(wx.TRANSPARENT_PEN)
    gc.SetBrush(wx.Brush(color))
    gc.DrawRoundedRectangle(s * 0.20, s * 0.24, s * 0.60, s * 0.09, s * 0.03)
    gc.DrawRoundedRectangle(s * 0.38, s * 0.15, s * 0.24, s * 0.07, s * 0.02)

    body = gc.CreatePath()
    body.MoveToPoint(s * 0.27, s * 0.37)
    body.AddLineToPoint(s * 0.73, s * 0.37)
    body.AddLineToPoint(s * 0.68, s * 0.85)
    body.AddLineToPoint(s * 0.32, s * 0.85)
    body.CloseSubpath()
    gc.FillPath(body)

    gc.SetPen(_pen(bg, s, 0.06))
    gc.StrokeLine(s * 0.42, s * 0.46, s * 0.42, s * 0.76)
    gc.StrokeLine(s * 0.58, s * 0.46, s * 0.58, s * 0.76)


def _text(gc: wx.GraphicsContext, s: float, color: wx.Colour, _bg: wx.Colour) -> None:
    pen = _pen(color, s, 0.075)
    pen.SetCap(wx.CAP_ROUND)
    gc.SetPen(pen)
    for index in range(3):
        y = s * (0.30 + index * 0.20)
        width = 0.62 if index < 2 else 0.38
        gc.StrokeLine(s * 0.19, y, s * (0.19 + width), y)


def _video(gc: wx.GraphicsContext, s: float, color: wx.Colour, _bg: wx.Colour) -> None:
    pen = _pen(color, s, 0.075)
    gc.SetPen(pen)
    gc.SetBrush(wx.TRANSPARENT_BRUSH)
    gc.DrawRoundedRectangle(s * 0.14, s * 0.22, s * 0.72, s * 0.56, s * 0.08)
    gc.SetPen(wx.TRANSPARENT_PEN)
    gc.SetBrush(wx.Brush(color))
    triangle = gc.CreatePath()
    triangle.MoveToPoint(s * 0.44, s * 0.36)
    triangle.AddLineToPoint(s * 0.64, s * 0.50)
    triangle.AddLineToPoint(s * 0.44, s * 0.64)
    triangle.CloseSubpath()
    gc.FillPath(triangle)


_DRAWERS: dict[str, DrawFunction] = {
    "play": _play,
    "pause": _pause,
    "stop": _stop,
    "add": _add,
    "prev": _prev,
    "next": _next,
    "volume": _volume,
    "project": _project,
    "trash": _trash,
    "text": _text,
    "video": _video,
}

_CACHE: dict[tuple[str, int, tuple[int, ...], tuple[int, ...]], wx.Bitmap] = {}


def window_colour() -> wx.Colour:
    return wx.SystemSettings.GetColour(wx.SYS_COLOUR_WINDOW)


def text_colour() -> wx.Colour:
    return wx.SystemSettings.GetColour(wx.SYS_COLOUR_WINDOWTEXT)


def muted_colour() -> wx.Colour:
    return wx.SystemSettings.GetColour(wx.SYS_COLOUR_GRAYTEXT)


def icon(
    name: str,
    size: int = 24,
    *,
    foreground: wx.Colour | None = None,
    background: wx.Colour | None = None,
) -> wx.Bitmap:
    try:
        drawer = _DRAWERS[name]
    except KeyError as exc:
        raise KeyError(f"icono desconocido: {name}") from exc

    fg = foreground or text_colour()
    bg = background or window_colour()
    key = (name, size, fg.Get(False), bg.Get(False))
    cached = _CACHE.get(key)
    if cached is not None:
        return cached

    bitmap = wx.Bitmap(size, size, 32)
    dc = wx.MemoryDC(bitmap)
    dc.SetBackground(wx.Brush(bg))
    dc.Clear()
    gc = wx.GraphicsContext.Create(dc)
    if gc is not None:
        gc.SetInterpolationQuality(wx.INTERPOLATION_BEST)
        drawer(gc, float(size), fg, bg)
    dc.SelectObject(wx.NullBitmap)
    _CACHE[key] = bitmap
    return bitmap


def placeholder(
    width: int,
    height: int,
    name: str = "video",
    *,
    background: wx.Colour | None = None,
) -> wx.Bitmap:
    """Miniatura vacía: un rectángulo suave con el icono del tipo centrado."""
    bg = background or window_colour()
    key = (
        f"placeholder:{name}",
        width * 10000 + height,
        muted_colour().Get(False),
        bg.Get(False),
    )
    cached = _CACHE.get(key)
    if cached is not None:
        return cached

    bitmap = wx.Bitmap(width, height, 32)
    dc = wx.MemoryDC(bitmap)
    dc.SetBackground(wx.Brush(bg))
    dc.Clear()
    gc = wx.GraphicsContext.Create(dc)
    if gc is not None:
        gc.SetPen(wx.TRANSPARENT_PEN)
        shade = wx.Colour(
            max(0, bg.Red() - 18),
            max(0, bg.Green() - 18),
            max(0, bg.Blue() - 18),
        )
        gc.SetBrush(wx.Brush(shade))
        gc.DrawRoundedRectangle(0, 0, width, height, 6)
        size = min(width, height) * 0.45
        gc.PushState()
        gc.Translate((width - size) / 2, (height - size) / 2)
        _DRAWERS.get(name, _video)(gc, size, muted_colour(), shade)
        gc.PopState()
    dc.SelectObject(wx.NullBitmap)
    _CACHE[key] = bitmap
    return bitmap
