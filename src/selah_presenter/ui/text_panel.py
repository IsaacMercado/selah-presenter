"""Panel que dibuja un título y un texto centrados sobre fondo negro."""

from __future__ import annotations

import wx


class TextPanel(wx.Panel):
    def __init__(self, parent: wx.Window) -> None:
        super().__init__(parent)
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetBackgroundColour(wx.BLACK)
        self._title = ""
        self._body = ""
        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_SIZE, self._on_size)

    def set_text(self, title: str, body: str) -> None:
        self._title = (title or "").strip()
        self._body = (body or "").strip()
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

    def _on_paint(self, _event: wx.PaintEvent) -> None:
        dc = wx.BufferedPaintDC(self)
        dc.SetBackground(wx.Brush(wx.BLACK))
        dc.Clear()
        dc.SetTextForeground(wx.WHITE)

        width, height = self.GetClientSize()
        if width < 40 or height < 40 or not (self._title or self._body):
            return

        max_width = max(120, int(width * 0.88))
        base_title = max(28, min(84, width // 18))
        base_body = max(18, min(60, width // 24))
        title_size = base_title
        body_size = base_body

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
        y = max(10, (height - total) // 2)

        if self._title:
            dc.SetFont(title_font)
            text_width, text_height = dc.GetTextExtent(self._title)
            dc.DrawText(self._title, (width - text_width) // 2, y)
            y += text_height + gap

        dc.SetFont(body_font)
        for line in lines:
            if line:
                text_width, _ = dc.GetTextExtent(line)
                dc.DrawText(line, (width - text_width) // 2, y)
            y += line_height
