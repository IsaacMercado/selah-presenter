"""Pruebas de la caché de miniaturas sin wx."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from typing import Any

from selah_presenter.tasks import (
    CancellationToken,
    TaskHandle,
    TaskResult,
)
from selah_presenter.ui.thumbnails import ThumbnailCache


class FakeTasks:
    def __init__(self) -> None:
        self.pending: list[tuple[Any, Any, str]] = []
        self.counter = 0

    def submit(
        self, key: str, work: Any, on_done: Any, *, name: str = ""
    ) -> TaskHandle:
        self.counter += 1
        handle = TaskHandle(key, self.counter, name or key, CancellationToken())
        self.pending.append((work, on_done, key))
        return handle

    def complete_next(self, error: BaseException | None = None) -> None:
        work, on_done, key = self.pending.pop(0)
        token = CancellationToken()
        if error is not None:
            result = TaskResult(key=key, error=error)
        else:
            result = TaskResult(key=key, value=work(token))
        on_done(result)


class ThumbnailCacheTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.tasks = FakeTasks()
        self.downloads: list[str] = []
        self.cache = ThumbnailCache(
            Path(self.temp.name),
            tasks=self.tasks,  # type: ignore[arg-type]
            loader=lambda path, _size: path.read_bytes(),
            downloader=self._download,
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _download(self, source: str, _token: CancellationToken) -> bytes:
        self.downloads.append(source)
        return f"imagen:{source}".encode()

    def test_all_waiting_callbacks_are_notified(self) -> None:
        source = "https://example.com/thumb.jpg"
        deliveries: list[list[bytes | None]] = [[], []]

        self.assertIsNone(self.cache.request(source, deliveries[0].append))
        self.assertIsNone(self.cache.request(source, deliveries[1].append))
        self.assertEqual(len(self.tasks.pending), 1)
        self.tasks.complete_next()

        self.assertEqual(deliveries[0], [f"imagen:{source}".encode()])
        self.assertEqual(deliveries[1], [f"imagen:{source}".encode()])

    def test_one_failed_callback_does_not_block_others(self) -> None:
        source = "https://example.com/thumb.jpg"
        delivered: list[bytes | None] = []

        def broken(_bitmap: bytes | None) -> None:
            raise RuntimeError("fila destruida")

        self.cache.request(source, broken)
        self.cache.request(source, delivered.append)
        with self.assertLogs("selah_presenter.ui.thumbnails", level="DEBUG"):
            self.tasks.complete_next()
        self.assertEqual(delivered, [f"imagen:{source}".encode()])

    def test_failure_can_be_retried(self) -> None:
        source = "https://example.com/thumb.jpg"
        failures: list[bytes | None] = []
        success: list[bytes | None] = []

        self.cache.request(source, failures.append)
        with self.assertLogs("selah_presenter.ui.thumbnails", level="WARNING"):
            self.tasks.complete_next(OSError("red caída"))
        self.assertEqual(failures, [None])

        self.cache.request(source, success.append)
        self.assertEqual(len(self.tasks.pending), 1)
        self.tasks.complete_next()
        self.assertEqual(success, [f"imagen:{source}".encode()])

    def test_success_is_cached_in_memory(self) -> None:
        source = "https://example.com/thumb.jpg"
        self.cache.request(source, lambda _bitmap: None)
        self.tasks.complete_next()

        calls: list[bytes | None] = []
        bitmap = self.cache.request(source, calls.append)
        self.assertEqual(bitmap, f"imagen:{source}".encode())
        self.assertEqual(calls, [])
        self.assertEqual(self.downloads, [source])

    def test_stale_disk_entry_is_downloaded_again(self) -> None:
        source = "https://example.com/stale.jpg"
        cached = self.cache.cached_path(source)
        cached.write_bytes(b"vieja")
        os.utime(cached, (0, 0))

        self.assertIsNone(self.cache.request(source, lambda _bitmap: None))
        self.assertEqual(len(self.tasks.pending), 1)
        self.tasks.complete_next()
        self.assertEqual(self.downloads, [source])

    def test_memory_cache_respects_lru_limit(self) -> None:
        cache = ThumbnailCache(
            Path(self.temp.name),
            tasks=self.tasks,  # type: ignore[arg-type]
            loader=lambda path, _size: path.read_bytes(),
            downloader=self._download,
            max_memory_items=2,
        )
        sources: list[str] = []
        for index in range(3):
            path = Path(self.temp.name) / f"local-{index}.jpg"
            path.write_bytes(f"imagen-{index}".encode())
            source = str(path)
            sources.append(source)
            self.assertEqual(
                cache.request(source, lambda _bitmap: None), path.read_bytes()
            )

        self.assertEqual(list(cache._memory), sources[1:])

        # Volver a pedir la primera la reinserta y desplaza la segunda.
        cache.request(sources[0], lambda _bitmap: None)
        self.assertEqual(list(cache._memory), [sources[2], sources[0]])

    def test_disk_cache_respects_lru_limit(self) -> None:
        cache = ThumbnailCache(
            Path(self.temp.name),
            tasks=self.tasks,  # type: ignore[arg-type]
            loader=lambda path, _size: path.read_bytes(),
            downloader=self._download,
            max_disk_files=2,
        )
        for index in range(3):
            source = f"https://example.com/{index}.jpg"
            cache.request(source, lambda _bitmap: None)
            self.tasks.complete_next()
        self.assertEqual(len(list(Path(self.temp.name).glob("*.jpg"))), 2)


if __name__ == "__main__":
    unittest.main()
