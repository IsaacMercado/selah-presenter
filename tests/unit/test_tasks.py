"""Pruebas del gestor de tareas, generaciones y cancelación."""

from __future__ import annotations

import threading
import time
import unittest
from collections.abc import Callable

from selah_presenter.tasks import (
    CancellationToken,
    TaskCancelled,
    TaskManager,
    TaskResult,
)


class RecordingScheduler:
    def __init__(self) -> None:
        self._condition = threading.Condition()
        self.callbacks: list[Callable[[], None]] = []

    def __call__(self, callback: Callable[[], None]) -> None:
        with self._condition:
            self.callbacks.append(callback)
            self._condition.notify_all()

    def wait_for(self, count: int, timeout: float = 2.0) -> None:
        deadline = time.monotonic() + timeout
        with self._condition:
            while len(self.callbacks) < count:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise AssertionError(
                        f"faltan callbacks: {len(self.callbacks)}/{count}"
                    )
                self._condition.wait(remaining)

    def run_pending(self) -> None:
        while self.callbacks:
            self.callbacks.pop(0)()


class TaskManagerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.scheduler = RecordingScheduler()
        self.manager = TaskManager(self.scheduler)
        self.results: list[TaskResult] = []

    def tearDown(self) -> None:
        self.manager.close(wait=0.2)

    def test_delivers_result(self) -> None:
        self.manager.submit("demo", lambda _token: 42, self.results.append)
        self.scheduler.wait_for(1)
        self.scheduler.run_pending()
        self.assertEqual(self.results[0].value, 42)
        self.assertTrue(self.results[0].ok)

    def test_only_latest_generation_is_delivered(self) -> None:
        started = threading.Event()
        release = threading.Event()

        def slow(_token: object) -> str:
            started.set()
            release.wait(2)
            return "old"

        self.manager.submit("search", slow, self.results.append)
        self.assertTrue(started.wait(1))
        self.manager.submit("search", lambda _token: "new", self.results.append)

        self.scheduler.wait_for(1)
        self.scheduler.run_pending()
        release.set()
        time.sleep(0.05)
        self.scheduler.run_pending()
        self.assertEqual([result.value for result in self.results], ["new"])

    def test_cancelled_task_has_no_callback(self) -> None:
        started = threading.Event()
        release = threading.Event()

        def work(token: object) -> str:
            started.set()
            release.wait(2)
            return "done"

        handle = self.manager.submit("download", work, self.results.append)
        self.assertTrue(started.wait(1))
        self.manager.cancel(handle)
        release.set()
        time.sleep(0.05)
        self.scheduler.run_pending()
        self.assertEqual(self.results, [])

    def test_cancellation_token_raises(self) -> None:
        token = CancellationToken()
        token.cancel()
        self.assertTrue(token.cancelled)
        with self.assertRaises(TaskCancelled):
            token.raise_if_cancelled()

    def test_error_is_delivered(self) -> None:
        def work(_token: object) -> None:
            raise ValueError("fallo")

        with self.assertLogs("selah_presenter.tasks", level="ERROR"):
            self.manager.submit("demo", work, self.results.append)
            self.scheduler.wait_for(1)
        self.scheduler.run_pending()
        self.assertIsInstance(self.results[0].error, ValueError)

    def test_close_suppresses_pending_callbacks(self) -> None:
        self.manager.submit("demo", lambda _token: "ok", self.results.append)
        self.scheduler.wait_for(1)
        self.manager.close()
        self.scheduler.run_pending()
        self.assertEqual(self.results, [])


if __name__ == "__main__":
    unittest.main()
