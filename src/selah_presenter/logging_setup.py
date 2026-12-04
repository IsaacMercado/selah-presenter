"""Configuración mínima de logging y captura de errores no controlados."""

from __future__ import annotations

import logging
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path
from types import TracebackType

LOGGER_NAME = "selah_presenter"
_LOG_FILE_MAX_BYTES = 1_000_000
_LOG_FILE_BACKUPS = 3

_configured = False
_hooks_installed = False


def configure_logging(
    path: Path,
    *,
    level: int = logging.INFO,
    force: bool = False,
) -> logging.Logger:
    """Configura el logger de la aplicación y devuelve su instancia.

    La consola queda reservada para advertencias y errores. Si el archivo no
    puede abrirse, la aplicación sigue funcionando con la salida de consola.
    """
    global _configured

    logger = logging.getLogger(LOGGER_NAME)
    if _configured and not force:
        return logger

    for handler in tuple(logger.handlers):
        logger.removeHandler(handler)
        handler.close()

    logger.setLevel(level)
    logger.propagate = False

    formatter = logging.Formatter(
        "%(asctime)s %(levelname)-8s %(threadName)s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    console = logging.StreamHandler()
    console.setLevel(max(level, logging.WARNING))
    console.setFormatter(formatter)
    logger.addHandler(console)

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            path,
            maxBytes=_LOG_FILE_MAX_BYTES,
            backupCount=_LOG_FILE_BACKUPS,
            encoding="utf-8",
            delay=True,
        )
        file_handler.setLevel(level)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    except OSError as exc:
        logger.warning("No se pudo abrir el archivo de log %s: %s", path, exc)

    _configured = True
    return logger


def install_exception_hooks(logger: logging.Logger | None = None) -> None:
    """Registra excepciones del hilo principal y de hilos secundarios."""
    global _hooks_installed

    if _hooks_installed:
        return

    target_logger = logger or logging.getLogger(LOGGER_NAME)
    previous_sys_hook = sys.excepthook
    previous_thread_hook = threading.excepthook

    def sys_hook(
        exc_type: type[BaseException],
        exc_value: BaseException,
        traceback: TracebackType | None,
    ) -> None:
        target_logger.critical(
            "Excepción no controlada en el hilo principal",
            exc_info=(exc_type, exc_value, traceback),
        )
        previous_sys_hook(exc_type, exc_value, traceback)

    def thread_hook(args: threading.ExceptHookArgs) -> None:
        thread_name = args.thread.name if args.thread is not None else "desconocido"
        target_logger.critical(
            "Excepción no controlada en el hilo %s",
            thread_name,
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )
        previous_thread_hook(args)

    sys.excepthook = sys_hook
    threading.excepthook = thread_hook
    _hooks_installed = True
