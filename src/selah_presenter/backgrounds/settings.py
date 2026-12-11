"""Preferencias del editor de fondos: fondo predeterminado para textos."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from ..errors import AppError
from ..storage import StorageError, atomic_write_json

logger = logging.getLogger(__name__)


class BackgroundSettingsError(AppError):
    """Error al leer o guardar la preferencia de fondo."""


class BackgroundSettings:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.current = ""

    def load(self) -> str:
        if not self.path.exists():
            self.current = ""
            return self.current
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise BackgroundSettingsError(
                f"no se pudo leer {self.path.name}: {exc}"
            ) from exc
        if not isinstance(raw, dict):
            raise BackgroundSettingsError("la configuración no es un objeto")
        value = raw.get("background", "")
        if not isinstance(value, str):
            raise BackgroundSettingsError("el fondo configurado no es texto")
        self.current = value.strip()
        return self.current

    def set(self, path: Path | str | None) -> None:
        value = ""
        if path is not None and str(path).strip():
            value = str(Path(path).expanduser().resolve())
        self.current = value
        try:
            atomic_write_json(self.path, {"background": value})
        except StorageError as exc:
            raise BackgroundSettingsError(
                f"no se pudo guardar {self.path.name}: {exc}"
            ) from exc
