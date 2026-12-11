"""Panel que dibuja una imagen escalada y centrada sobre fondo negro."""

from __future__ import annotations

import wx

FINAL_SCALE_DELAY_MS = 160
INTERACTIVE_QUALITY = wx.IMAGE_QUALITY_NEAREST
FINAL_QUALITY = wx.IMAGE_QUALITY_HIGH


class SlidePanel(wx.Panel):
    def __init__(self, parent: wx.Window) -> None:
        super().__init__(parent)
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetBackgroundColour(wx.BLACK)
        self._image: wx.Image | None = None
        self._bitmap: wx.Bitmap | None = None
        self._last_size: tuple[int, int] | None = None
        self._last_quality: int | None = None
        self._final_scale: wx.CallLater | None = None

        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_SIZE, self._on_size)
        self.Bind(wx.EVT_WINDOW_DESTROY, self._on_destroy)

    def set_image(self, image: wx.Image | None) -> None:
        self._cancel_final_scale()
        self._image = image if image is not None and image.IsOk() else None
        self._last_size = None
        self._last_quality = None
        self._rescale(FINAL_QUALITY)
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

    def _rescale(self, quality: int) -> None:
        if self._image is None:
            self._bitmap = None
            self._last_size = None
            self._last_quality = None
            return

        width, height = self.GetClientSize()
        image_width = self._image.GetWidth()
        image_height = self._image.GetHeight()
        if width <= 0 or height <= 0 or image_width <= 0 or image_height <= 0:
            self._bitmap = None
            return

        if (
            self._bitmap is not None
            and (width, height) == self._last_size
            and quality == self._last_quality
        ):
            return

        scale = min(width / image_width, height / image_height)
        new_width = max(1, int(image_width * scale))
        new_height = max(1, int(image_height * scale))
        if (new_width, new_height) != (image_width, image_height):
            image = self._image.Scale(new_width, new_height, quality)
        else:
            image = self._image
        self._bitmap = wx.Bitmap(image)
        self._last_size = (width, height)
        self._last_quality = quality

    def _on_size(self, event: wx.SizeEvent) -> None:
        if self._image is not None:
            # Durante el arrastre se usa la calidad más barata; al soltar se
            # reemplaza por la versión de alta calidad.
            self._rescale(INTERACTIVE_QUALITY)
            self._schedule_final_scale()
        self.Refresh(eraseBackground=False)
        event.Skip()

    def _schedule_final_scale(self) -> None:
        self._cancel_final_scale()
        self._final_scale = wx.CallLater(FINAL_SCALE_DELAY_MS, self._finalize_scale)

    def _cancel_final_scale(self) -> None:
        if self._final_scale is not None:
            self._final_scale.Stop()
            self._final_scale = None

    def _finalize_scale(self) -> None:
        self._final_scale = None
        if self._image is None:
            return
        self._rescale(FINAL_QUALITY)
        self.Refresh(eraseBackground=False)

    def _on_destroy(self, event: wx.WindowDestroyEvent) -> None:
        self._cancel_final_scale()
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
