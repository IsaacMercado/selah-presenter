"""Panel que dibuja una imagen escalada y centrada sobre fondo negro."""

from __future__ import annotations

import wx


class SlidePanel(wx.Panel):
    def __init__(self, parent: wx.Window) -> None:
        super().__init__(parent)
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetBackgroundColour(wx.BLACK)
        self._image: wx.Image | None = None
        self._bitmap: wx.Bitmap | None = None

        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_SIZE, self._on_size)

    def set_image(self, image: wx.Image | None) -> None:
        self._image = image if image is not None and image.IsOk() else None
        self._rescale()
        self.Refresh(eraseBackground=False)

    def load_image(self, path: str) -> bool:
        image = wx.Image(path, wx.BITMAP_TYPE_ANY)
        if not image.IsOk():
            self.set_image(None)
            return False
        self.set_image(image)
        return True

    @property
    def has_image(self) -> bool:
        return self._bitmap is not None

    def _rescale(self) -> None:
        if self._image is None:
            self._bitmap = None
            return

        width, height = self.GetClientSize()
        image_width = self._image.GetWidth()
        image_height = self._image.GetHeight()
        if width <= 0 or height <= 0 or image_width <= 0 or image_height <= 0:
            self._bitmap = None
            return

        scale = min(width / image_width, height / image_height)
        new_width = max(1, int(image_width * scale))
        new_height = max(1, int(image_height * scale))
        if (new_width, new_height) != (image_width, image_height):
            image = self._image.Scale(new_width, new_height, wx.IMAGE_QUALITY_HIGH)
        else:
            image = self._image
        self._bitmap = wx.Bitmap(image)

    def _on_size(self, event: wx.SizeEvent) -> None:
        self._rescale()
        self.Refresh(eraseBackground=False)
        event.Skip()

    def _on_paint(self, _event: wx.PaintEvent) -> None:
        dc = wx.BufferedPaintDC(self)
        dc.SetBackground(wx.Brush(wx.BLACK))
        dc.Clear()
        if self._bitmap is None:
            return
        width, height = self.GetClientSize()
        x = (width - self._bitmap.GetWidth()) // 2
        y = (height - self._bitmap.GetHeight()) // 2
        dc.DrawBitmap(self._bitmap, x, y, True)
