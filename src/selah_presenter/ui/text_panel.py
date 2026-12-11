"""Panel que dibuja un título y un texto centrados sobre fondo negro."""

from __future__ import annotations

from dataclasses import dataclass

import wx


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


class TextPanel(wx.Panel):
    def __init__(self, parent: wx.Window) -> None:
        super().__init__(parent)
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetBackgroundColour(wx.BLACK)
        self._title = ""
        self._body = ""
        self._layout_key: tuple[str, str, int, int] | None = None
        self._layout: _TextLayout | None = None
        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_SIZE, self._on_size)

    def set_text(self, title: str, body: str) -> None:
        self._title = (title or "").strip()
        self._body = (body or "").strip()
        self._layout_key = None
        self._layout = None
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

    def _compute_layout(
        self,
        dc: wx.DC,
        width: int,
        height: int,
    ) -> _TextLayout | None:
        """Calcula el layout completo; se cachea por texto y tamaño."""
        if width < 40 or height < 40 or not (self._title or self._body):
            return None

        max_width = max(120, int(width * 0.88))
        title_size = max(28, min(84, width // 18))
        body_size = max(18, min(60, width // 24))

        title_font = wx.Font(
            title_size,
            wx.FONTFAMILY_SWISS,
            wx.FONTSTYLE_NORMAL,
            wx.FONTWEIGHT_BOLD,
        )
        body_font = wx.Font(
            body_size,
            wx.FONTFAMILY_SWISS,
            wx.FONTSTYLE_NORMAL,
            wx.FONTWEIGHT_NORMAL,
        )
        lines: list[str] = []
        line_height = 0
        title_height = 0
        title_width = 0
        gap = 0

        # Primero se reduce el cuerpo; si aún no cabe, también el título.
        while True:
            dc.SetFont(body_font)
            lines = self._wrap(dc, self._body, max_width)
            line_height = dc.GetTextExtent("Ag")[1] + max(4, body_size // 4)

            dc.SetFont(title_font)
            title_width, title_height = (
                dc.GetTextExtent(self._title) if self._title else (0, 0)
            )
            gap = max(8, body_size // 2) if self._title and lines else 0
            total = title_height + gap + len(lines) * line_height

            fits = total <= int(height * 0.9)
            title_fits = title_width <= max_width
            if fits and title_fits:
                break
            if not title_fits and title_size > 18:
                title_size -= 2
            elif body_size > 10:
                body_size -= 2
            elif title_size > 18:
                title_size -= 2
            else:
                break

            title_font = wx.Font(
                title_size,
                wx.FONTFAMILY_SWISS,
                wx.FONTSTYLE_NORMAL,
                wx.FONTWEIGHT_BOLD,
            )
            body_font = wx.Font(
                body_size,
                wx.FONTFAMILY_SWISS,
                wx.FONTSTYLE_NORMAL,
                wx.FONTWEIGHT_NORMAL,
            )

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
        )

    def _ensure_layout(
        self,
        dc: wx.DC,
        width: int,
        height: int,
    ) -> _TextLayout | None:
        key = (self._title, self._body, width, height)
        if key != self._layout_key:
            self._layout_key = key
            self._layout = self._compute_layout(dc, width, height)
        return self._layout

    def _on_paint(self, _event: wx.PaintEvent) -> None:
        dc = wx.BufferedPaintDC(self)
        dc.SetBackground(wx.Brush(wx.BLACK))
        dc.Clear()
        dc.SetTextForeground(wx.WHITE)

        width, height = self.GetClientSize()
        layout = self._ensure_layout(dc, width, height)
        if layout is None:
            return

        y = max(10, (height - layout.total_height) // 2)

        if self._title:
            dc.SetFont(layout.title_font)
            dc.DrawText(self._title, (width - layout.title_width) // 2, y)
            y += layout.title_height + layout.gap

        dc.SetFont(layout.body_font)
        for line in layout.lines:
            if line:
                text_width, _ = dc.GetTextExtent(line)
                dc.DrawText(line, (width - text_width) // 2, y)
            y += layout.line_height
