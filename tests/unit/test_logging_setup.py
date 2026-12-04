"""Pruebas del logging local y la captura global de excepciones."""

from __future__ import annotations

import logging
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from selah_presenter.logging_setup import configure_logging, install_exception_hooks


class LoggingSetupTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.log_path = Path(self.temp.name) / "logs" / "app.log"
        self.logger = configure_logging(self.log_path, force=True)
        for handler in self.logger.handlers:
            if not isinstance(handler, logging.FileHandler):
                handler.setLevel(logging.CRITICAL + 1)

    def tearDown(self) -> None:
        for handler in tuple(self.logger.handlers):
            self.logger.removeHandler(handler)
            handler.close()
        self.temp.cleanup()

    def _read_log(self) -> str:
        for handler in self.logger.handlers:
            handler.flush()
        return self.log_path.read_text(encoding="utf-8")

    def test_writes_rotating_file(self) -> None:
        self.logger.info("mensaje de prueba")
        self.assertIn("mensaje de prueba", self._read_log())

    def test_exception_hooks_record_and_delegate(self) -> None:
        original_sys_hook = sys.excepthook
        original_thread_hook = threading.excepthook
        delegated: list[BaseException] = []

        def sentinel_sys_hook(
            _exc_type: type[BaseException],
            exc_value: BaseException,
            _traceback: object,
        ) -> None:
            delegated.append(exc_value)

        def sentinel_thread_hook(_args: threading.ExceptHookArgs) -> None:
            return

        sys.excepthook = sentinel_sys_hook
        threading.excepthook = sentinel_thread_hook
        try:
            install_exception_hooks(self.logger)
            try:
                raise RuntimeError("fallo de prueba")
            except RuntimeError:
                sys.excepthook(*sys.exc_info())
            self.assertEqual(len(delegated), 1)
            self.assertIn("fallo de prueba", self._read_log())
        finally:
            sys.excepthook = original_sys_hook
            threading.excepthook = original_thread_hook


if __name__ == "__main__":
    unittest.main()
