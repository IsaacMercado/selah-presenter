"""Modelo del historial y de las listas de reproducción.

Un ``PlaylistItem`` representa cualquier cosa que se haya mostrado o
reproducido: un himno, un versículo, un texto, un video local o un video de
YouTube. El mismo modelo sirve para el historial (automático) y para las listas
que el usuario guarda y carga desde el panel derecho.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from .errors import AppError
from .models import Hymn
from .storage import StorageError, atomic_write_json, backup_path, quarantine_file
from .youtube import video_id_from_url

logger = logging.getLogger(__name__)


class ItemKind(StrEnum):
    HYMN = "hymn"
    VERSE = "verse"
    TEXT = "text"
    VIDEO = "video"
    YOUTUBE = "youtube"


KIND_LABELS: dict[ItemKind, str] = {
    ItemKind.HYMN: "Himno",
    ItemKind.VERSE: "Versículo",
    ItemKind.TEXT: "Texto",
    ItemKind.VIDEO: "Video",
    ItemKind.YOUTUBE: "YouTube",
}

PLAYABLE_KINDS = frozenset({ItemKind.HYMN, ItemKind.VIDEO, ItemKind.YOUTUBE})
_SCHEMA_VERSION = 2


class PlaylistError(AppError):
    """Error al leer o escribir una lista."""


@dataclass(frozen=True)
class LoadResult:
    items: tuple[PlaylistItem, ...]
    skipped: int = 0


@dataclass(frozen=True)
class PlaylistItem:
    kind: ItemKind
    title: str
    ref: str = ""
    subtitle: str = ""
    body: str = ""
    thumbnail: str = ""
    duration: str = ""
    background: str = ""

    @property
    def key(self) -> str:
        """Identidad para no duplicar el mismo elemento en el historial."""
        if self.kind is ItemKind.HYMN:
            return f"hymn:{self.ref or self.title}"
        if self.kind is ItemKind.VIDEO:
            return f"video:{self.ref}"
        if self.kind is ItemKind.YOUTUBE:
            identifier = video_id_from_url(self.ref)
            return f"youtube:{identifier or self.ref}"
        digest = hashlib.sha1(self.body.encode("utf-8")).hexdigest()[:16]
        return f"{self.kind}:{self.title}:{digest}"

    @property
    def can_play(self) -> bool:
        return self.kind in PLAYABLE_KINDS

    @property
    def can_show(self) -> bool:
        return True

    @property
    def kind_label(self) -> str:
        return KIND_LABELS[self.kind]

    def to_dict(self) -> dict[str, str]:
        data = {
            "kind": str(self.kind),
            "title": self.title,
            "ref": self.ref,
            "subtitle": self.subtitle,
            "body": self.body,
            "thumbnail": self.thumbnail,
            "duration": self.duration,
            "background": self.background,
        }
        return {key: value for key, value in data.items() if value}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PlaylistItem:
        try:
            kind = ItemKind(str(data.get("kind", "")))
        except ValueError as exc:
            raise PlaylistError(f"tipo desconocido: {data.get('kind')!r}") from exc

        title = _string_field(data, "title").strip()
        if not title:
            raise PlaylistError("el elemento no tiene título")

        item = cls(
            kind=kind,
            title=title,
            ref=_string_field(data, "ref"),
            subtitle=_string_field(data, "subtitle"),
            body=_string_field(data, "body"),
            thumbnail=_string_field(data, "thumbnail"),
            duration=_string_field(data, "duration"),
            background=_string_field(data, "background"),
        )
        item.validate()
        return item

    def validate(self) -> None:
        """Valida los campos que cada tipo necesita para poder reutilizarse."""
        if (
            self.kind
            in (
                ItemKind.HYMN,
                ItemKind.VIDEO,
                ItemKind.YOUTUBE,
            )
            and not self.ref.strip()
        ):
            raise PlaylistError(f"el elemento {self.kind.value} no tiene referencia")
        if self.kind in (ItemKind.VERSE, ItemKind.TEXT) and not self.body.strip():
            raise PlaylistError(f"el elemento {self.kind.value} no tiene contenido")


def _string_field(data: dict[str, Any], key: str) -> str:
    value = data.get(key, "")
    if value is None:
        return ""
    if not isinstance(value, str):
        raise PlaylistError(f"el campo {key!r} debe ser texto")
    return value


def hymn_item(hymn: Hymn) -> PlaylistItem:
    thumbnail = str(hymn.first_slide.image) if hymn.first_slide is not None else ""
    return PlaylistItem(
        kind=ItemKind.HYMN,
        title=hymn.label,
        ref=hymn.num,
        subtitle=hymn.title,
        thumbnail=thumbnail,
    )


def load_items(path: Path | str) -> LoadResult:
    """Lee una lista y conserva cuántas entradas inválidas fueron omitidas."""
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise PlaylistError(f"no existe el archivo: {path}") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise PlaylistError(f"no se pudo leer {path.name}: {exc}") from exc

    if isinstance(raw, dict):
        version = raw.get("version", 1)
        if not isinstance(version, int) or isinstance(version, bool):
            raise PlaylistError("la versión del archivo no es válida")
        if version < 1 or version > _SCHEMA_VERSION:
            raise PlaylistError(f"versión de lista no soportada: {version}")
        entries = raw.get("items")
    else:
        version = 1
        entries = raw

    if not isinstance(entries, list):
        raise PlaylistError("el archivo no tiene una lista de elementos")
    if version < 2:
        entries = _migrate_v1_entries(entries)

    items: list[PlaylistItem] = []
    skipped = 0
    for entry in entries:
        if not isinstance(entry, dict):
            skipped += 1
            continue
        try:
            items.append(PlaylistItem.from_dict(entry))
        except PlaylistError as exc:
            logger.warning("Entrada de lista omitida: %s", exc)
            skipped += 1
    return LoadResult(tuple(items), skipped)


def _migrate_v1_entries(entries: list[Any]) -> list[Any]:
    """Normaliza enlaces de YouTube para que la identidad sea estable."""
    migrated: list[Any] = []
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("kind") != ItemKind.YOUTUBE:
            migrated.append(entry)
            continue
        identifier = video_id_from_url(str(entry.get("ref", "")))
        if not identifier:
            migrated.append(entry)
            continue
        updated = dict(entry)
        updated["ref"] = f"https://www.youtube.com/watch?v={identifier}"
        migrated.append(updated)
    return migrated


def read_items(path: Path | str, *, strict: bool = True) -> list[PlaylistItem]:
    """Lee una lista; por defecto rechaza el archivo si omite entradas."""
    result = load_items(path)
    if strict and result.skipped:
        raise PlaylistError(
            f"{Path(path).name}: {result.skipped} elemento(s) inválido(s)"
        )
    return list(result.items)


def write_items(path: Path | str, items: list[PlaylistItem]) -> None:
    path = Path(path)
    payload = {
        "version": _SCHEMA_VERSION,
        "items": [item.to_dict() for item in items],
    }
    try:
        atomic_write_json(path, payload)
    except StorageError as exc:
        raise PlaylistError(f"no se pudo guardar {path.name}: {exc}") from exc


class PlaylistStore:
    """Almacén persistente ordenado de elementos.

    Las mutaciones se guardan antes de reemplazar el estado en memoria. El
    historial usa :class:`HistoryStore`; una planificación de servicio debe usar
    :class:`selah_presenter.service_plan.ServicePlan`, que preserva duplicados y
    orden manual.
    """

    def __init__(self, path: Path | str | None = None, limit: int = 200) -> None:
        self.path = Path(path) if path is not None else None
        self.limit = limit
        self.items: list[PlaylistItem] = []
        self.load_warning: str | None = None
        if self.path is not None and self.path.exists():
            self._load_history()

    def _load_history(self) -> None:
        assert self.path is not None
        try:
            result = load_items(self.path)
        except PlaylistError as exc:
            warning = self._quarantine_corrupt(exc)
            if self._restore_backup(warning):
                return
            self.items = []
            self.load_warning = warning
            return

        self.items = list(result.items)[: self.limit]
        if result.skipped:
            self.load_warning = (
                f"El historial tenía {result.skipped} elemento(s) inválido(s); "
                "se cargaron los demás."
            )
            logger.warning(self.load_warning)

    def _quarantine_corrupt(self, error: PlaylistError) -> str:
        assert self.path is not None
        try:
            preserved = quarantine_file(self.path)
            detail = f" Se conservó como {preserved.name}." if preserved else ""
        except StorageError as exc:
            detail = f" No se pudo conservar la copia: {exc}."
        logger.error("Historial corrupto: %s.%s", error, detail)
        return f"No se pudo leer el historial: {error}.{detail}"

    def _restore_backup(self, warning: str) -> bool:
        assert self.path is not None
        backup = backup_path(self.path)
        if not backup.exists():
            return False
        try:
            result = load_items(backup)
        except PlaylistError as exc:
            logger.error("Tampoco se pudo leer la copia %s: %s", backup, exc)
            return False

        self.items = list(result.items)[: self.limit]
        message = f"{warning} Se recuperó la última copia válida."
        if result.skipped:
            message += f" Se omitieron {result.skipped} elemento(s) inválido(s)."
        try:
            write_items(self.path, self.items)
        except PlaylistError as exc:
            logger.error("No se pudo restaurar el historial desde la copia: %s", exc)
            message += " No se pudo volver a escribir el historial."
        self.load_warning = message
        logger.warning(message)
        return True

    def __len__(self) -> int:
        return len(self.items)

    def __iter__(self):
        return iter(self.items)

    def __getitem__(self, index: int) -> PlaylistItem:
        return self.items[index]

    def _commit(self, candidate: list[PlaylistItem]) -> None:
        if self.path is not None:
            write_items(self.path, candidate)
        self.items = candidate
        self.load_warning = None

    def add(self, item: PlaylistItem) -> bool:
        """Agrega al principio; si ya existía, lo mueve al principio.

        Devuelve ``True`` si el elemento es nuevo (no estaba en la lista).
        """
        item.validate()
        key = item.key
        existing = next(
            (index for index, other in enumerate(self.items) if other.key == key),
            None,
        )
        candidate = list(self.items)
        if existing is not None:
            candidate.pop(existing)
        candidate.insert(0, item)
        del candidate[self.limit :]
        self._commit(candidate)
        return existing is None

    def remove(self, item: PlaylistItem) -> bool:
        key = item.key
        candidate = [other for other in self.items if other.key != key]
        if len(candidate) == len(self.items):
            return False
        self._commit(candidate)
        return True

    def remove_at(self, index: int) -> PlaylistItem | None:
        if not 0 <= index < len(self.items):
            return None
        candidate = list(self.items)
        removed = candidate.pop(index)
        self._commit(candidate)
        return removed

    def clear(self) -> None:
        self._commit([])

    def replace(self, items: list[PlaylistItem]) -> None:
        candidate = list(items)[: self.limit]
        for item in candidate:
            item.validate()
        self._commit(candidate)

    def save(self, path: Path | str | None = None) -> None:
        destination = Path(path) if path is not None else self.path
        if destination is None:
            return
        write_items(destination, self.items)

    def load_from(self, path: Path | str) -> int:
        """Reemplaza la lista con la de ``path`` y la persiste como historial."""
        items = read_items(path, strict=True)
        self.replace(items)
        return len(self.items)


class HistoryStore(PlaylistStore):
    """Historial MRU: deduplica por ``PlaylistItem.key`` y limita su tamaño."""
