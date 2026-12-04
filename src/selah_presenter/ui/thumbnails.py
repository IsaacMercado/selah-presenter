"""Miniaturas de YouTube y de archivos locales, con caché en memoria y disco."""

from __future__ import annotations

import hashlib
import threading
import urllib.request
from collections.abc import Callable
from pathlib import Path

import wx

THUMBNAIL_SIZE = (96, 54)
USER_AGENT = "Mozilla/5.0 (compatible; SelahPresenter/0.1)"


def _cover(image: wx.Image, size: tuple[int, int]) -> wx.Bitmap | None:
    width, height = size
    source_width, source_height = image.GetSize()
    if source_width <= 0 or source_height <= 0:
        return None
    scale = max(width / source_width, height / source_height)
    new_width = max(width, round(source_width * scale))
    new_height = max(height, round(source_height * scale))
    image = image.Scale(new_width, new_height, wx.IMAGE_QUALITY_HIGH)
    x = (new_width - width) // 2
    y = (new_height - height) // 2
    return wx.Bitmap(image.GetSubImage(wx.Rect(x, y, width, height)))


class ThumbnailCache:
    """Devuelve miniaturas ya listas y descarga las remotas en segundo plano.

    ``request`` retorna el bitmap si ya está disponible o ``None`` y llama a
    ``callback(bitmap)`` cuando termina la descarga. Los bitmaps se crean
    siempre en el hilo principal (wx no es thread-safe).
    """

    def __init__(
        self,
        directory: Path,
        size: tuple[int, int] = THUMBNAIL_SIZE,
    ) -> None:
        self.directory = directory
        self.size = size
        self._memory: dict[str, wx.Bitmap | None] = {}
        self._pending: set[str] = set()

    def request(
        self,
        source: str,
        callback: Callable[[wx.Bitmap | None], None],
    ) -> wx.Bitmap | None:
        if not source:
            return None
        if source in self._memory:
            return self._memory[source]

        if source.startswith(("http://", "https://")):
            cached = self.cached_path(source)
            if cached.exists():
                bitmap = self._load(cached)
                self._memory[source] = bitmap
                return bitmap
            self._start_download(source, callback)
            return None

        bitmap = self._load(Path(source))
        self._memory[source] = bitmap
        return bitmap

    def cached_path(self, source: str) -> Path:
        digest = hashlib.sha1(source.encode("utf-8")).hexdigest()
        return self.directory / f"{digest}.jpg"

    def _load(self, path: Path) -> wx.Bitmap | None:
        if not path.exists():
            return None
        with wx.LogNull():
            image = wx.Image(str(path), wx.BITMAP_TYPE_ANY)
        if not image.IsOk():
            return None
        return _cover(image, self.size)

    def _start_download(
        self,
        source: str,
        callback: Callable[[wx.Bitmap | None], None],
    ) -> None:
        if source in self._pending:
            return
        self._pending.add(source)
        thread = threading.Thread(
            target=self._download,
            args=(source, callback),
            daemon=True,
        )
        thread.start()

    def _download(
        self,
        source: str,
        callback: Callable[[wx.Bitmap | None], None],
    ) -> None:
        target = self.cached_path(source)
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            request = urllib.request.Request(source, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=10) as response:
                data = response.read(4 * 1024 * 1024)
            temporary = target.with_suffix(".tmp")
            temporary.write_bytes(data)
            temporary.replace(target)
        except Exception:  # noqa: BLE001, S110 - red, HTTP, disco: se usa el placeholder
            pass
        wx.CallAfter(self._delivered, source, callback)

    def _delivered(
        self,
        source: str,
        callback: Callable[[wx.Bitmap | None], None],
    ) -> None:
        self._pending.discard(source)
        bitmap = self._load(self.cached_path(source))
        self._memory[source] = bitmap
        callback(bitmap)
