"""Cálculo puro de la diapositiva visible para un tiempo de reproducción."""

from __future__ import annotations

from collections.abc import Sequence

from .models import Slide


def slide_index(slides: Sequence[Slide], position_ms: float) -> int:
    """Devuelve el índice de la última diapositiva iniciada en ``position_ms``."""
    if not slides:
        return -1
    index = 0
    for candidate, slide in enumerate(slides):
        if slide.start_ms <= position_ms:
            index = candidate
        else:
            break
    return index
