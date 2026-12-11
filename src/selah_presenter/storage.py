"""Publicación atómica de archivos y recuperación de datos corruptos."""

from __future__ import annotations

import contextlib
import json
import os
import time
import uuid
from pathlib import Path
from typing import Any

from .errors import AppError


class StorageError(AppError):
    """Error al publicar un archivo de forma segura."""


class StorageConflictError(StorageError):
    """El destino ya existe y no se autorizó su reemplazo."""


def backup_path(path: Path | str) -> Path:
    """Devuelve la ruta de la última copia válida de ``path``."""
    path = Path(path)
    return path.with_name(f"{path.name}.bak")


def _temporary_path(path: Path) -> Path:
    return path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")


def _write_temporary(path: Path, data: bytes) -> Path:
    temporary = _temporary_path(path)
    try:
        with temporary.open("wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
    except OSError:
        with contextlib.suppress(OSError):
            temporary.unlink()
        raise
    return temporary


def _sync_directory(path: Path) -> None:
    """Persiste el rename en sistemas que permiten abrir el directorio."""
    with contextlib.suppress(OSError):
        descriptor = os.open(path, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def _replace(path: Path, data: bytes, *, overwrite: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not overwrite and path.exists():
        raise StorageConflictError(f"el archivo ya existe: {path}")

    temporary = _write_temporary(path, data)
    try:
        os.replace(temporary, path)
    except OSError:
        with contextlib.suppress(OSError):
            temporary.unlink()
        raise
    _sync_directory(path.parent)


def atomic_write_bytes(
    path: Path | str,
    data: bytes,
    *,
    backup: bool = True,
    overwrite: bool = True,
) -> None:
    """Escribe ``data`` mediante temporal, fsync y reemplazo atómico.

    Si ``backup`` está activo y el destino existe, primero publica una copia
    ``.bak``. Un fallo en cualquier paso deja intacto el archivo anterior.
    """
    path = Path(path)
    if not overwrite and path.exists():
        raise StorageConflictError(f"el archivo ya existe: {path}")

    try:
        if backup and path.exists():
            _replace(backup_path(path), path.read_bytes(), overwrite=True)
        _replace(path, data, overwrite=overwrite)
    except StorageConflictError:
        raise
    except OSError as exc:
        raise StorageError(f"no se pudo guardar {path}: {exc}") from exc


def atomic_write_text(
    path: Path | str,
    text: str,
    *,
    backup: bool = True,
    overwrite: bool = True,
) -> None:
    atomic_write_bytes(
        path,
        text.encode("utf-8"),
        backup=backup,
        overwrite=overwrite,
    )


def atomic_write_json(
    path: Path | str,
    payload: Any,
    *,
    backup: bool = True,
    overwrite: bool = True,
) -> None:
    atomic_write_text(
        path,
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        backup=backup,
        overwrite=overwrite,
    )


def quarantine_file(path: Path | str) -> Path | None:
    """Mueve un archivo inválido junto a su ubicación original.

    Devuelve la ruta de la copia o ``None`` si el archivo no existía. El nombre
    incluye un timestamp para no pisar recuperaciones anteriores.
    """
    path = Path(path)
    if not path.exists():
        return None
    destination = path.with_name(f"{path.name}.corrupt-{time.time_ns()}")
    try:
        os.replace(path, destination)
        _sync_directory(path.parent)
    except OSError as exc:
        raise StorageError(f"no se pudo preservar {path}: {exc}") from exc
    return destination
