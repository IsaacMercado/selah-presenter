"""Gestor de tareas en segundo plano con generaciones y cancelación."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T")


class TaskCancelled(Exception):
    """La tarea fue cancelada antes de completar su trabajo."""


class CancellationToken:
    def __init__(self) -> None:
        self._event = threading.Event()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def cancel(self) -> None:
        self._event.set()

    def raise_if_cancelled(self) -> None:
        if self.cancelled:
            raise TaskCancelled


@dataclass(frozen=True, eq=False)
class TaskHandle:
    key: str
    generation: int
    name: str
    token: CancellationToken

    def cancel(self) -> None:
        self.token.cancel()


@dataclass(frozen=True)
class TaskResult[T]:
    key: str
    value: T | None = None
    error: BaseException | None = None
    cancelled: bool = False

    @property
    def ok(self) -> bool:
        return self.error is None and not self.cancelled


class TaskManager:
    """Ejecuta trabajos bloqueantes y entrega solo el resultado más reciente.

    ``schedule`` decide cómo volver al hilo de interfaz, por ejemplo
    ``wx.CallAfter``. Los callbacks de tareas obsoletas, canceladas o posteriores
    al cierre se descartan.
    """

    def __init__(
        self,
        schedule: Callable[[Callable[[], None]], None],
    ) -> None:
        self._schedule = schedule
        self._lock = threading.Lock()
        self._latest: dict[str, int] = {}
        self._handles: set[TaskHandle] = set()
        self._threads: set[threading.Thread] = set()
        self._closed = False

    def submit(
        self,
        key: str,
        work: Callable[[CancellationToken], T],
        on_done: Callable[[TaskResult[T]], None],
        *,
        name: str | None = None,
    ) -> TaskHandle | None:
        with self._lock:
            if self._closed:
                return None
            generation = self._latest.get(key, 0) + 1
            self._latest[key] = generation
            handle = TaskHandle(
                key=key,
                generation=generation,
                name=name or key,
                token=CancellationToken(),
            )
            thread = threading.Thread(
                target=self._run,
                args=(handle, work, on_done),
                name=f"task-{handle.name}",
                daemon=True,
            )
            self._handles.add(handle)
            self._threads.add(thread)
        thread.start()
        return handle

    def cancel(self, handle: TaskHandle | None) -> None:
        if handle is not None:
            handle.cancel()

    def cancel_key(self, key: str) -> None:
        with self._lock:
            handles = [handle for handle in self._handles if handle.key == key]
        for handle in handles:
            handle.cancel()

    def close(self, *, wait: float = 0.5) -> None:
        with self._lock:
            self._closed = True
            handles = list(self._handles)
            threads = list(self._threads)
        for handle in handles:
            handle.cancel()

        deadline = time.monotonic() + max(0.0, wait)
        for thread in threads:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            thread.join(timeout=remaining)

    def _run(
        self,
        handle: TaskHandle,
        work: Callable[[CancellationToken], T],
        on_done: Callable[[TaskResult[T]], None],
    ) -> None:
        result: TaskResult[T]
        try:
            handle.token.raise_if_cancelled()
            value = work(handle.token)
            result = TaskResult(key=handle.key, value=value)
        except TaskCancelled:
            result = TaskResult(key=handle.key, cancelled=True)
        except Exception as exc:  # noqa: BLE001 - se entrega a la interfaz
            logger.error("Tarea %s falló", handle.name, exc_info=True)
            result = TaskResult(key=handle.key, error=exc)
        finally:
            with self._lock:
                self._handles.discard(handle)
                self._threads.discard(threading.current_thread())

        if self._closed or handle.token.cancelled or not self._is_current(handle):
            return
        self._schedule(lambda: self._deliver(handle, result, on_done))

    def _is_current(self, handle: TaskHandle) -> bool:
        with self._lock:
            return self._latest.get(handle.key) == handle.generation

    def _deliver(
        self,
        handle: TaskHandle,
        result: TaskResult[T],
        on_done: Callable[[TaskResult[T]], None],
    ) -> None:
        if self._closed or handle.token.cancelled or not self._is_current(handle):
            return
        on_done(result)
