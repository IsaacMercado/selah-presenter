"""Agrupación visual de los libros de una Biblia por categoría canónica."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from .bible import BibleBook

# Los módulos listan los libros en orden canónico, aunque la numeración interna
# cambie entre JSON y MyBible. Por eso se agrupa por posición, no por número.
_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("Pentateuco", "#e2b36b"),
    ("Históricos", "#d9c15a"),
    ("Poéticos", "#a98bc9"),
    ("Profetas mayores", "#c96b6b"),
    ("Profetas menores", "#c77fa8"),
    ("Evangelios y Hechos", "#6fae7a"),
    ("Cartas de Pablo", "#4f9aa6"),
    ("Cartas generales", "#5b86c4"),
    ("Apocalipsis", "#93a94a"),
)

_INDEX_RANGES: tuple[tuple[int, int], ...] = (
    (0, 5),
    (5, 17),
    (17, 22),
    (22, 27),
    (27, 39),
    (39, 44),
    (44, 57),
    (57, 65),
    (65, 66),
)


@dataclass(frozen=True)
class BookGroup:
    name: str
    color: str
    books: tuple[BibleBook, ...]


def _category_index(position: int) -> int:
    for index, (start, end) in enumerate(_INDEX_RANGES):
        if start <= position < end:
            return index
    return len(_CATEGORIES) - 1


def group_books(books: Sequence[BibleBook]) -> list[BookGroup]:
    """Devuelve solo las categorías que tienen libros, en orden canónico."""
    grouped: list[list[BibleBook]] = [[] for _ in _CATEGORIES]
    for position, book in enumerate(books):
        grouped[_category_index(position)].append(book)
    return [
        BookGroup(name, color, tuple(grouped[index]))
        for index, (name, color) in enumerate(_CATEGORIES)
        if grouped[index]
    ]
