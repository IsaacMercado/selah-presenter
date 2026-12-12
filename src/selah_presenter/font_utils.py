"""Filtro de fuentes aptas para texto (excluye símbolos, emoji e iconos)."""

from __future__ import annotations

from collections.abc import Iterable

_BLOCKED_TOKENS = (
    "symbol",
    "emoji",
    "dingbat",
    "webding",
    "wingding",
    "font awesome",
    "material icon",
    "material symbol",
    "signwriting",
    "braille",
    "music",
    "math",
    "chess",
    "domino",
    "ornament",
)


def is_text_font(name: str) -> bool:
    normalized = name.strip().casefold()
    if not normalized:
        return False
    return not any(token in normalized for token in _BLOCKED_TOKENS)


def filter_text_fonts(names: Iterable[str]) -> list[str]:
    return sorted(
        {name.strip() for name in names if is_text_font(name)},
        key=str.casefold,
    )
