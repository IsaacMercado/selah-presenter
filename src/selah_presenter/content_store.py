"""Citas y textos editables, persistidos en JSON."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .errors import AppError
from .storage import (
    StorageError,
    atomic_write_json,
    backup_path,
    quarantine_file,
)

logger = logging.getLogger(__name__)

_ALLOWED_KINDS = frozenset({"versiculo", "texto"})


class ContentStoreError(AppError):
    """Error al leer o escribir citas y textos."""


@dataclass
class ContentItem:
    kind: str = "versiculo"
    title: str = ""
    body: str = ""

    @property
    def label(self) -> str:
        prefix = "Versículo" if self.kind == "versiculo" else "Texto"
        return f"{prefix} · {self.title}"

    def validate(self) -> None:
        if self.kind not in _ALLOWED_KINDS:
            raise ValueError(f"tipo de contenido desconocido: {self.kind!r}")
        if not self.title.strip():
            raise ValueError("la cita no tiene título")
        if not self.body.strip():
            raise ValueError("la cita no tiene contenido")


def _parse_items(raw: Any, path: Path) -> list[ContentItem]:
    if not isinstance(raw, list):
        raise ValueError(f"{path.name} no contiene una lista")
    items: list[ContentItem] = []
    for index, entry in enumerate(raw, 1):
        if not isinstance(entry, dict):
            raise ValueError(f"{path.name}: entrada {index} inválida")
        kind = entry.get("kind", "versiculo")
        title = entry.get("title")
        body = entry.get("body")
        if not isinstance(kind, str) or not isinstance(title, str):
            raise ValueError(f"{path.name}: entrada {index} inválida")
        if not isinstance(body, str):
            raise ValueError(f"{path.name}: entrada {index} inválida")
        item = ContentItem(kind=kind, title=title, body=body)
        item.validate()
        items.append(item)
    return items


def _read_items(path: Path) -> list[ContentItem]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"no se pudo leer {path.name}: {exc}") from exc
    return _parse_items(raw, path)


class ContentStore:
    def __init__(self, path: Path, seed_path: Path | None = None) -> None:
        self.path = Path(path)
        self.items: list[ContentItem] = []
        self.load_warning: str | None = None
        self._load(seed_path)

    def _load(self, seed_path: Path | None) -> None:
        if self.path.exists():
            try:
                self.items = _read_items(self.path)
                return
            except ValueError as exc:
                logger.error("Contenido inválido: %s", exc)
                self.load_warning = self._quarantine_corrupt(exc)
                if self._restore_backup():
                    return

        self._load_seed_or_default(seed_path)

    def _quarantine_corrupt(self, error: Exception) -> str:
        try:
            preserved = quarantine_file(self.path)
            detail = f" Se conservó como {preserved.name}." if preserved else ""
        except StorageError as exc:
            detail = f" No se pudo conservar la copia: {exc}."
        return f"No se pudo leer el contenido: {error}.{detail}"

    def _restore_backup(self) -> bool:
        backup = backup_path(self.path)
        if not backup.exists():
            return False
        try:
            restored = _read_items(backup)
        except ValueError as exc:
            logger.error("Tampoco se pudo leer la copia %s: %s", backup, exc)
            return False

        self.items = restored
        try:
            self._write(restored)
        except ContentStoreError as exc:
            logger.error("No se pudo restaurar la copia de contenido: %s", exc)
            self.load_warning = f"{self.load_warning} {exc}"
            return True
        self.load_warning = f"{self.load_warning} Se recuperó la última copia válida."
        return True

    def _load_seed_or_default(self, seed_path: Path | None) -> None:
        if seed_path is not None and seed_path.exists():
            try:
                self.items = _read_items(seed_path)
            except ValueError as exc:
                logger.error("Contenido inicial inválido en %s: %s", seed_path, exc)
                self.load_warning = (
                    f"{self.load_warning or ''} No se pudo leer el contenido inicial."
                ).strip()
                self._seed()
        else:
            self._seed()

        try:
            self._write(self.items)
        except ContentStoreError as exc:
            logger.error("No se pudo crear el contenido inicial: %s", exc)
            self.load_warning = (
                f"{self.load_warning or ''} No se pudo guardar el contenido inicial."
            ).strip()

    def _seed(self) -> None:
        self.items = [
            ContentItem(
                "versiculo",
                "Juan 3:16",
                "Porque de tal manera amó Dios al mundo, que ha dado a su Hijo "
                "unigénito, para que todo aquel que en él cree no se pierda, mas "
                "tenga vida eterna.",
            ),
            ContentItem(
                "versiculo",
                "Salmo 23:1",
                "Jehová es mi pastor; nada me faltará.",
            ),
            ContentItem(
                "texto",
                "Bienvenidos",
                "Sean todos bienvenidos a esta casa de oración.",
            ),
        ]

    def _write(self, items: list[ContentItem]) -> None:
        try:
            atomic_write_json(self.path, [asdict(item) for item in items])
        except StorageError as exc:
            raise ContentStoreError(
                f"no se pudo guardar {self.path.name}: {exc}"
            ) from exc

    def _commit(self, candidate: list[ContentItem]) -> None:
        self._write(candidate)
        self.items = candidate
        self.load_warning = None

    def add(self, item: ContentItem) -> None:
        try:
            item.validate()
        except ValueError as exc:
            raise ContentStoreError(str(exc)) from exc
        self._commit([*self.items, item])

    def remove(self, index: int) -> None:
        if not 0 <= index < len(self.items):
            return
        candidate = list(self.items)
        candidate.pop(index)
        self._commit(candidate)

    def save(self) -> None:
        self._write(self.items)
