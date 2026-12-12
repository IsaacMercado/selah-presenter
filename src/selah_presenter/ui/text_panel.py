"""Panel que dibuja título y texto con estilo sobre negro o una imagen."""

from __future__ import annotations

from dataclasses import dataclass

import wx

from ..text_style import TextStyle


_HEIGHT_PER_POINT: dict[str, float] = {}


def _height_per_point(family: str) -> float:
    """Altura real de una línea por punto, para igualar el tamaño del ASS."""
    cached = _HEIGHT_PER_POINT.get(family)
    if cached is not None:
        return cached
    dc = wx.ScreenDC()
    font = wx.Font(
        100,
        wx.FONTFAMILY_DEFAULT,
        wx.FONTSTYLE_NORMAL,
        wx.FONTWEIGHT_NORMAL,
        faceName=family,
    )
    dc.SetFont(font)
    height = dc.GetTextExtent("Ag")[1]
    factor = height / 100.0 if height > 0 else 1.5
    _HEIGHT_PER_POINT[family] = factor
    return factor


@dataclass(frozen=True)
class _TextLayout:
    title_font: wx.Font
    body_font: wx.Font
    lines: tuple[str, ...]
    line_height: int
    title_width: int
    title_height: int
    gap: int
    total_height: int
    left: int
    right: int


class TextPanel(wx.Panel):
    def __init__(self, parent: wx.Window) -> None:
        super().__init__(parent)
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetBackgroundColour(wx.BLACK)
        self._title = ""
        self._body = ""
        self._style = TextStyle()
        self._background: wx.Image | None = None
        self._background_bitmap: wx.Bitmap | None = None
        self._background_size: tuple[int, int] | None = None
        self._stage_aspect: float | None = None
        self._layout_key: tuple[object, ...] | None = None
        self._layout: _TextLayout | None = None
        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_SIZE, self._on_size)

    def set_text(self, title: str, body: str) -> None:
        self._title = (title or "").strip()
        self._body = (body or "").strip()
        self._layout_key = None
        self._layout = None
        self.Refresh(eraseBackground=False)

    def set_style(self, style: TextStyle) -> None:
        self._style = style
        self._layout_key = None
        self._layout = None
        self.Refresh(eraseBackground=False)

    def set_background_image(self, image: wx.Image | None) -> None:
        self._background = image if image is not None and image.IsOk() else None
        self._background_bitmap = None
        self._background_size = None
        self.Refresh(eraseBackground=False)

    def set_stage_aspect(self, aspect: float | None) -> None:
        """Limita el contenido a un rectángulo con esta relación de aspecto."""
        self._stage_aspect = aspect if aspect and aspect > 0 else None
        self._layout_key = None
        self._background_bitmap = None
        self._background_size = None
        self.Refresh(eraseBackground=False)

    def _on_size(self, event: wx.SizeEvent) -> None:
        self.Refresh(eraseBackground=False)
        event.Skip()

    @staticmethod
    def _wrap(dc: wx.DC, text: str, max_width: int) -> list[str]:
        lines: list[str] = []
        for paragraph in text.splitlines():
            words = paragraph.split()
            if not words:
                lines.append("")
                continue
            current = words[0]
            for word in words[1:]:
                candidate = f"{current} {word}"
                if dc.GetTextExtent(candidate)[0] <= max_width:
                    current = candidate
                else:
                    lines.append(current)
                    current = word
            lines.append(current)
        return lines

    def _font(self, size: int, bold: bool) -> wx.Font:
        points = max(1, round(size / _height_per_point(self._style.font_family)))
        return wx.Font(
            points,
            wx.FONTFAMILY_DEFAULT,
            wx.FONTSTYLE_ITALIC if self._style.italic else wx.FONTSTYLE_NORMAL,
            wx.FONTWEIGHT_BOLD if bold else wx.FONTWEIGHT_NORMAL,
            faceName=self._style.font_family,
        )

    def _compute_layout(
        self,
        dc: wx.DC,
        width: int,
        height: int,
    ) -> _TextLayout | None:
        if width < 40 or height < 40 or not (self._title or self._body):
            return None

        left = int(width * self._style.margin_h / 100)
        right = width - left
        max_width = max(120, right - left)
        title_size = max(10, self._style.scaled_title_size(height))
        body_size = max(10, self._style.scaled_body_size(height))
        title_font = self._font(title_size, self._style.title_bold)
        body_font = self._font(body_size, self._style.body_bold)
        lines: list[str] = []
        line_height = 0
        title_height = 0
        title_width = 0
        gap = 0

        while True:
            dc.SetFont(body_font)
            lines = self._wrap(dc, self._body, max_width)
            line_height = dc.GetTextExtent("Ag")[1] + max(2, body_size // 5)

            dc.SetFont(title_font)
            title_width, title_height = (
                dc.GetTextExtent(self._title) if self._title else (0, 0)
            )
            gap = max(8, body_size // 2) if self._title and lines else 0
            total = title_height + gap + len(lines) * line_height

            fits = total <= int(height * (1 - 2 * self._style.margin_v / 100))
            title_fits = title_width <= max_width
            if fits and title_fits:
                break
            if not title_fits and title_size > 10:
                title_size -= 2
            elif body_size > 10:
                body_size -= 2
            elif title_size > 10:
                title_size -= 2
            else:
                break
            title_font = self._font(title_size, self._style.title_bold)
            body_font = self._font(body_size, self._style.body_bold)

        total = title_height + gap + len(lines) * line_height
        return _TextLayout(
            title_font=title_font,
            body_font=body_font,
            lines=tuple(lines),
            line_height=line_height,
            title_width=title_width,
            title_height=title_height,
            gap=gap,
            total_height=total,
            left=left,
            right=right,
        )

    def _ensure_layout(
        self,
        dc: wx.DC,
        width: int,
        height: int,
    ) -> _TextLayout | None:
        key = (self._title, self._body, width, height, self._style.cache_key())
        if key != self._layout_key:
            self._layout_key = key
            self._layout = self._compute_layout(dc, width, height)
        return self._layout

    def _background_image(self, width: int, height: int) -> wx.Bitmap | None:
        if self._background is None:
            return None
        if self._background_bitmap is not None and self._background_size == (
            width,
            height,
        ):
            return self._background_bitmap
        image_width = self._background.GetWidth()
        image_height = self._background.GetHeight()
        if image_width <= 0 or image_height <= 0:
            return None
        scale = max(width / image_width, height / image_height)
        new_width = max(width, round(image_width * scale))
        new_height = max(height, round(image_height * scale))
        scaled = self._background.Scale(
            new_width,
            new_height,
            wx.IMAGE_QUALITY_HIGH,
        )
        x = (new_width - width) // 2
        y = (new_height - height) // 2
        self._background_bitmap = wx.Bitmap(
            scaled.GetSubImage(wx.Rect(x, y, width, height))
        )
        self._background_size = (width, height)
        return self._background_bitmap

    def _draw_text(
        self,
        dc: wx.DC,
        text: str,
        font: wx.Font,
        x: int,
        y: int,
        color: wx.Colour,
        outline: int,
        shadow: int,
    ) -> None:
        dc.SetFont(font)
        if shadow > 0:
            dc.SetTextForeground(wx.BLACK)
            dc.DrawText(text, x + shadow, y + shadow)
        if outline > 0:
            dc.SetTextForeground(wx.BLACK)
            for dx, dy in (
                (-outline, 0),
                (outline, 0),
                (0, -outline),
                (0, outline),
                (-outline, -outline),
                (outline, -outline),
                (-outline, outline),
                (outline, outline),
            ):
                dc.DrawText(text, x + dx, y + dy)
        dc.SetTextForeground(color)
        dc.DrawText(text, x, y)

    def _stage_rect(self, width: int, height: int) -> tuple[int, int, int, int]:
        if self._stage_aspect is None or width <= 0 or height <= 0:
            return (0, 0, width, height)
        if width / height > self._stage_aspect:
            stage_height = height
            stage_width = round(height * self._stage_aspect)
        else:
            stage_width = width
            stage_height = round(width / self._stage_aspect)
        x = (width - stage_width) // 2
        y = (height - stage_height) // 2
        return (x, y, stage_width, stage_height)

    def _line_x(self, dc: wx.DC, text: str, layout: _TextLayout) -> int:
        if self._style.alignment == "left":
            return layout.left
        text_width, _ = dc.GetTextExtent(text)
        if self._style.alignment == "right":
            return layout.right - text_width
        return (layout.left + layout.right - text_width) // 2

    def _on_paint(self, _event: wx.PaintEvent) -> None:
        dc = wx.BufferedPaintDC(self)
        dc.SetBackground(wx.Brush(wx.BLACK))
        dc.Clear()

        width, height = self.GetClientSize()
        stage_x, stage_y, stage_width, stage_height = self._stage_rect(width, height)
        background = self._background_image(stage_width, stage_height)
        if background is not None:
            dc.DrawBitmap(background, stage_x, stage_y, True)

        layout = self._ensure_layout(dc, stage_width, stage_height)
        if layout is None:
            return

        color = wx.Colour(self._style.normalized_color())
        outline = self._style.scaled_outline(stage_height)
        shadow = self._style.scaled_shadow(stage_height)
        y = stage_y + max(10, (stage_height - layout.total_height) // 2)

        if self._title:
            dc.SetFont(layout.title_font)
            x = self._line_x(dc, self._title, layout) + stage_x
            self._draw_text(
                dc,
                self._title,
                layout.title_font,
                x,
                y,
                color,
                outline,
                shadow,
            )
            y += layout.title_height + layout.gap

        for line in layout.lines:
            if line:
                dc.SetFont(layout.body_font)
                x = self._line_x(dc, line, layout) + stage_x
                self._draw_text(
                    dc,
                    line,
                    layout.body_font,
                    x,
                    y,
                    color,
                    outline,
                    shadow,
                )
            y += layout.line_height
