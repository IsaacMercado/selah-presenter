"""Planificación de servicio: orden manual y duplicados intencionales.

A diferencia del historial MRU, un plan de servicio conserva el orden elegido,
permite repetir el mismo elemento y añadir notas por entrada.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .errors import AppError
from .playlist import PlaylistError, PlaylistItem
from .storage import StorageError, atomic_write_json

_SCHEMA_VERSION = 1


class ServicePlanError(AppError):
    """Error al leer o escribir una planificación de servicio."""


@dataclass(frozen=True)
class ServiceEntry:
    item: PlaylistItem
    note: str = ""


class ServicePlan:
    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path is not None else None
        self.entries: list[ServiceEntry] = []

    def __len__(self) -> int:
        return len(self.entries)

    def __iter__(self):
        return iter(self.entries)

    def __getitem__(self, index: int) -> ServiceEntry:
        return self.entries[index]

    def add(
        self,
        item: PlaylistItem,
        *,
        note: str = "",
        position: int | None = None,
    ) -> None:
        item.validate()
        entry = ServiceEntry(item, note.strip())
        candidate = list(self.entries)
        if position is None:
            candidate.append(entry)
        else:
            if not 0 <= position <= len(candidate):
                raise ServicePlanError(f"posición fuera de rango: {position}")
            candidate.insert(position, entry)
        self._commit(candidate)

    def remove_at(self, index: int) -> ServiceEntry | None:
        if not 0 <= index < len(self.entries):
            return None
        candidate = list(self.entries)
        removed = candidate.pop(index)
        self._commit(candidate)
        return removed

    def move(self, source: int, target: int) -> None:
        if not 0 <= source < len(self.entries) or not 0 <= target < len(self.entries):
            raise ServicePlanError("origen o destino fuera de rango")
        candidate = list(self.entries)
        entry = candidate.pop(source)
        candidate.insert(target, entry)
        self._commit(candidate)

    def set_note(self, index: int, note: str) -> bool:
        if not 0 <= index < len(self.entries):
            return False
        cleaned = note.strip()
        if cleaned == self.entries[index].note:
            return False
        candidate = list(self.entries)
        candidate[index] = ServiceEntry(candidate[index].item, cleaned)
        self._commit(candidate)
        return True

    def duplicate_at(self, index: int) -> int | None:
        if not 0 <= index < len(self.entries):
            return None
        entry = self.entries[index]
        self.add(entry.item, note=entry.note, position=index + 1)
        return index + 1

    def clear(self) -> None:
        self._commit([])

    def save(self, path: Path | str | None = None) -> None:
        destination = Path(path) if path is not None else self.path
        if destination is None:
            return
        payload = {
            "version": _SCHEMA_VERSION,
            "kind": "service_plan",
            "entries": [
                {"item": entry.item.to_dict(), "note": entry.note}
                for entry in self.entries
            ],
        }
        try:
            atomic_write_json(destination, payload)
        except StorageError as exc:
            raise ServicePlanError(
                f"no se pudo guardar {destination.name}: {exc}"
            ) from exc
        self.path = destination

    def load(self, path: Path | str | None = None) -> int:
        source = Path(path) if path is not None else self.path
        if source is None:
            raise ServicePlanError("el plan no tiene archivo")
        entries = self._read(source)
        self.path = source
        self.entries = entries
        return len(entries)

    @staticmethod
    def _read(path: Path) -> list[ServiceEntry]:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise ServicePlanError(f"no existe el archivo: {path}") from exc
        except (OSError, json.JSONDecodeError) as exc:
            raise ServicePlanError(f"no se pudo leer {path.name}: {exc}") from exc

        if not isinstance(raw, dict) or raw.get("kind") != "service_plan":
            raise ServicePlanError("el archivo no es una planificación de servicio")
        version = raw.get("version")
        if version != _SCHEMA_VERSION:
            raise ServicePlanError(f"versión de plan no soportada: {version!r}")
        raw_entries = raw.get("entries")
        if not isinstance(raw_entries, list):
            raise ServicePlanError("el plan no tiene una lista de entradas")

        entries: list[ServiceEntry] = []
        for index, entry in enumerate(raw_entries, 1):
            if not isinstance(entry, dict) or not isinstance(entry.get("item"), dict):
                raise ServicePlanError(f"entrada {index} inválida")
            note = entry.get("note", "")
            if not isinstance(note, str):
                raise ServicePlanError(f"nota inválida en la entrada {index}")
            try:
                item = PlaylistItem.from_dict(entry["item"])
            except PlaylistError as exc:
                raise ServicePlanError(f"entrada {index}: {exc}") from exc
            entries.append(ServiceEntry(item, note.strip()))
        return entries

    def _commit(self, candidate: list[ServiceEntry]) -> None:
        previous = self.entries
        self.entries = candidate
        if self.path is None:
            return
        try:
            self.save()
        except ServicePlanError:
            self.entries = previous
            raise


def service_plan_from_file(path: Path | str) -> ServicePlan:
    plan = ServicePlan(path)
    plan.load()
    return plan
