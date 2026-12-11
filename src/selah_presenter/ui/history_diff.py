"""Planificación de cambios para actualizar el historial sin reconstruirlo."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum


class HistoryChangeKind(StrEnum):
    NONE = "none"
    REPLACE = "replace"
    INSERT_FRONT = "insert_front"
    INSERT_FRONT_EVICT = "insert_front_evict"
    MOVE_TO_FRONT = "move_to_front"
    REMOVE = "remove"


@dataclass(frozen=True)
class HistoryChange:
    kind: HistoryChangeKind
    index: int = -1


def plan_history_change(
    current: Sequence[str],
    target: Sequence[str],
) -> HistoryChange:
    """Decide el cambio mínimo entre las claves visibles y las deseadas.

    El historial es MRU: los elementos nuevos o repetidos pasan al frente. Si la
    lista está llena, el último se descarta. El resto de los casos se resuelve
    con una reconstrucción completa.
    """
    current = list(current)
    target = list(target)

    if current == target:
        return HistoryChange(HistoryChangeKind.NONE)
    if not current or not target:
        return HistoryChange(HistoryChangeKind.REPLACE)

    if len(target) == len(current) - 1:
        for index in range(len(current)):
            if current[:index] + current[index + 1 :] == target:
                return HistoryChange(HistoryChangeKind.REMOVE, index)

    if len(target) == len(current) + 1 and target[1:] == current:
        return HistoryChange(HistoryChangeKind.INSERT_FRONT)

    if len(target) == len(current):
        if target[0] in current:
            index = current.index(target[0])
            without_moved = current[:index] + current[index + 1 :]
            if target[1:] == without_moved:
                return HistoryChange(HistoryChangeKind.MOVE_TO_FRONT, index)
        if target[1:] == current[:-1]:
            return HistoryChange(HistoryChangeKind.INSERT_FRONT_EVICT)

    return HistoryChange(HistoryChangeKind.REPLACE)
