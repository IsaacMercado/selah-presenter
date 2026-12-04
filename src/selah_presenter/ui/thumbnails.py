"""Miniaturas de YouTube y de archivos locales, con caché en memoria y disco."""

from __future__ import annotations

import contextlib
import hashlib
import logging
import time
import urllib.request
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..storage import StorageError, atomic_write_bytes
from ..tasks import CancellationToken, TaskManager, TaskResult

if TYPE_CHECKING:
    import wx

THUMBNAIL_SIZE = (96, 54)
USER_AGENT = "Mozilla/5.0 (compatible; SelahPresenter/0.1)"
MAX_DOWNLOAD_BYTES = 4 * 1024 * 1024
MAX_MEMORY_ITEMS = 256
MAX_DISK_FILES = 512
DISK_TTL_SECONDS = 7 * 24 * 60 * 60

logger = logging.getLogger(__name__)

BitmapLoader = Callable[[Path, tuple[int, int]], Any | None]
Downloader = Callable[[str, CancellationToken], bytes]


def _cover(image: wx.Image, size: tuple[int, int]) -> wx.Bitmap | None:
    import wx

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


def _wx_loader(path: Path, size: tuple[int, int]) -> wx.Bitmap | None:
    import wx

    with wx.LogNull():
        image = wx.Image(str(path), wx.BITMAP_TYPE_ANY)
    if not image.IsOk():
        return None
    return _cover(image, size)


def _download_remote(source: str, token: CancellationToken) -> bytes:
    request = urllib.request.Request(source, headers={"User-Agent": USER_AGENT})
    chunks: list[bytes] = []
    total = 0
    with urllib.request.urlopen(request, timeout=10) as response:
        declared = response.headers.get("Content-Length")
        if declared is not None and int(declared) > MAX_DOWNLOAD_BYTES:
            raise ValueError("la miniatura excede el tamaño permitido")
        while chunk := response.read(64 * 1024):
            token.raise_if_cancelled()
            total += len(chunk)
            if total > MAX_DOWNLOAD_BYTES:
                raise ValueError("la miniatura excede el tamaño permitido")
            chunks.append(chunk)
    return b"".join(chunks)


class ThumbnailCache:
    """Devuelve miniaturas listas y descarga las remotas en segundo plano.

    ``request`` retorna el bitmap si ya está disponible o ``None`` y llama a
    ``callback(bitmap)`` cuando termina la descarga. Todas las solicitudes
    concurrentes de una misma URL reciben notificación. Los fallos no se
    memorizan como definitivos.
    """

    def __init__(
        self,
        directory: Path,
        *,
        tasks: TaskManager,
        size: tuple[int, int] = THUMBNAIL_SIZE,
        loader: BitmapLoader | None = None,
        downloader: Downloader | None = None,
        clock: Callable[[], float] = time.time,
        max_memory_items: int = MAX_MEMORY_ITEMS,
        max_disk_files: int = MAX_DISK_FILES,
        disk_ttl_seconds: float = DISK_TTL_SECONDS,
    ) -> None:
        self.directory = Path(directory)
        self.size = size
        self.tasks = tasks
        self._loader = loader or _wx_loader
        self._downloader = downloader or _download_remote
        self._clock = clock
        self._max_memory_items = max(1, max_memory_items)
        self._max_disk_files = max(1, max_disk_files)
        self._disk_ttl_seconds = disk_ttl_seconds
        self._memory: OrderedDict[str, Any] = OrderedDict()
        self._pending: dict[str, list[Callable[[Any | None], None]]] = {}

    def request(
        self,
        source: str,
        callback: Callable[[Any | None], None],
    ) -> Any | None:
        if not source:
            return None
        if source in self._memory:
            self._memory.move_to_end(source)
            return self._memory[source]

        if source.startswith(("http://", "https://")):
            cached = self.cached_path(source)
            if cached.exists() and self._is_fresh(cached):
                bitmap = self._load(cached)
                if bitmap is not None:
                    self._remember(source, bitmap)
                    return bitmap
                with contextlib.suppress(OSError):
                    cached.unlink()
            self._start_download(source, callback)
            return None

        bitmap = self._load(Path(source))
        if bitmap is not None:
            self._remember(source, bitmap)
        return bitmap

    def cached_path(self, source: str) -> Path:
        digest = hashlib.sha1(source.encode("utf-8")).hexdigest()
        return self.directory / f"{digest}.jpg"

    def _is_fresh(self, path: Path) -> bool:
        try:
            age = self._clock() - path.stat().st_mtime
        except OSError:
            return False
        return age <= self._disk_ttl_seconds

    def _load(self, path: Path) -> Any | None:
        if not path.exists():
            return None
        try:
            bitmap = self._loader(path, self.size)
        except Exception:  # noqa: BLE001 - imagen inválida o backend gráfico
            logger.warning("No se pudo cargar la miniatura %s", path, exc_info=True)
            return None
        if bitmap is None:
            return None
        return bitmap

    def _remember(self, source: str, bitmap: Any) -> None:
        self._memory[source] = bitmap
        self._memory.move_to_end(source)
        while len(self._memory) > self._max_memory_items:
            self._memory.popitem(last=False)

    def _start_download(
        self,
        source: str,
        callback: Callable[[Any | None], None],
    ) -> None:
        callbacks = self._pending.get(source)
        if callbacks is not None:
            callbacks.append(callback)
            return

        self._pending[source] = [callback]
        handle = self.tasks.submit(
            f"thumbnail:{source}",
            lambda token: self._fetch(source, token),
            lambda result: self._delivered(source, result),
            name="thumbnail",
        )
        if handle is None:
            self._pending.pop(source, None)
            callback(None)

    def _fetch(self, source: str, token: CancellationToken) -> Path:
        payload = self._downloader(source, token)
        token.raise_if_cancelled()
        target = self.cached_path(source)
        try:
            atomic_write_bytes(target, payload, backup=False)
        except StorageError as exc:
            raise OSError(f"no se pudo guardar la miniatura: {exc}") from exc
        self._prune_disk()
        return target

    def _delivered(
        self,
        source: str,
        result: TaskResult[Path],
    ) -> None:
        callbacks = self._pending.pop(source, [])
        bitmap: Any | None = None
        if result.ok and result.value is not None:
            bitmap = self._load(result.value)
            if bitmap is not None:
                self._remember(source, bitmap)
        elif result.error is not None:
            logger.warning(
                "No se pudo descargar la miniatura %s: %s", source, result.error
            )

        for callback in callbacks:
            try:
                callback(bitmap)
            except Exception:  # noqa: BLE001 - una fila no debe bloquear las demás
                # La fila pudo destruirse mientras la imagen estaba en vuelo.
                logger.debug("Callback de miniatura descartado", exc_info=True)

    def _prune_disk(self) -> None:
        with contextlib.suppress(OSError):
            files = sorted(
                self.directory.glob("*.jpg"),
                key=lambda path: path.stat().st_mtime,
                reverse=True,
            )
            for path in files[self._max_disk_files :]:
                with contextlib.suppress(OSError):
                    path.unlink()
