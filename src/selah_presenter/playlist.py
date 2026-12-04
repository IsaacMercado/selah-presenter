"""Modelo del historial y de las listas de reproducción.

Un ``PlaylistItem`` representa cualquier cosa que se haya mostrado o
reproducido: un himno, un versículo, un texto, un video local o un video de
YouTube. El mismo modelo sirve para el historial (automático) y para las listas
que el usuario guarda y carga desde el panel derecho.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from .models import Hymn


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


class PlaylistError(Exception):
    """Error al leer o escribir una lista."""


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
            return f"youtube:{self.ref}"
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
        title = str(data.get("title", "")).strip()
        if not title:
            raise PlaylistError("el elemento no tiene título")
        return cls(
            kind=kind,
            title=title,
            ref=str(data.get("ref", "")),
            subtitle=str(data.get("subtitle", "")),
            body=str(data.get("body", "")),
            thumbnail=str(data.get("thumbnail", "")),
            duration=str(data.get("duration", "")),
            background=str(data.get("background", "")),
        )


def hymn_item(hymn: Hymn) -> PlaylistItem:
    thumbnail = str(hymn.first_slide.image) if hymn.first_slide is not None else ""
    return PlaylistItem(
        kind=ItemKind.HYMN,
        title=hymn.label,
        ref=hymn.num,
        subtitle=hymn.title,
        thumbnail=thumbnail,
    )


def read_items(path: Path | str) -> list[PlaylistItem]:
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise PlaylistError(f"no existe el archivo: {path}") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise PlaylistError(f"no se pudo leer {path.name}: {exc}") from exc

    entries = raw.get("items") if isinstance(raw, dict) else raw
    if not isinstance(entries, list):
        raise PlaylistError("el archivo no tiene una lista de elementos")

    items: list[PlaylistItem] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        try:
            items.append(PlaylistItem.from_dict(entry))
        except PlaylistError:
            continue
    return items


def write_items(path: Path | str, items: list[PlaylistItem]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 1,
        "items": [item.to_dict() for item in items],
    }
    try:
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError as exc:
        raise PlaylistError(f"no se pudo guardar {path.name}: {exc}") from exc


class PlaylistStore:
    """Lista ordenada de elementos, con el más reciente primero.

    Se persiste sola en ``path`` (el historial entre sesiones) y además puede
    exportarse a cualquier otro archivo.
    """

    def __init__(self, path: Path | str | None = None, limit: int = 200) -> None:
        self.path = Path(path) if path is not None else None
        self.limit = limit
        self.items: list[PlaylistItem] = []
        if self.path is not None and self.path.exists():
            try:
                self.items = read_items(self.path)[: self.limit]
            except PlaylistError:
                # Un historial corrupto no debe impedir abrir la aplicación.
                self.items = []

    def __len__(self) -> int:
        return len(self.items)

    def __iter__(self):
        return iter(self.items)

    def __getitem__(self, index: int) -> PlaylistItem:
        return self.items[index]

    def add(self, item: PlaylistItem) -> bool:
        """Agrega al principio; si ya existía, lo mueve al principio.

        Devuelve ``True`` si el elemento es nuevo (no estaba en la lista).
        """
        key = item.key
        existing = next(
            (index for index, other in enumerate(self.items) if other.key == key),
            None,
        )
        if existing is not None:
            self.items.pop(existing)
        self.items.insert(0, item)
        del self.items[self.limit :]
        self.save()
        return existing is None

    def remove(self, item: PlaylistItem) -> bool:
        key = item.key
        for index, other in enumerate(self.items):
            if other.key == key:
                del self.items[index]
                self.save()
                return True
        return False

    def remove_at(self, index: int) -> PlaylistItem | None:
        if 0 <= index < len(self.items):
            item = self.items.pop(index)
            self.save()
            return item
        return None

    def clear(self) -> None:
        self.items.clear()
        self.save()

    def replace(self, items: list[PlaylistItem]) -> None:
        self.items = list(items)[: self.limit]
        self.save()

    def save(self, path: Path | str | None = None) -> None:
        destination = Path(path) if path is not None else self.path
        if destination is None:
            return
        write_items(destination, self.items)

    def load_from(self, path: Path | str) -> int:
        """Reemplaza la lista con la de ``path`` y la persiste como historial."""
        items = read_items(path)
        self.replace(items)
        return len(self.items)
