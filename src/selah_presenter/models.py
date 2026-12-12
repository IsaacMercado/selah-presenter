"""Modelos de datos del himnario."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Slide:
    start_ms: int
    image: Path


@dataclass(frozen=True)
class Verse:
    number: int
    text: str


@dataclass(frozen=True)
class Hymn:
    num: str
    title: str
    folder: str
    slides: tuple[Slide, ...]
    audio: Path | None
    verses: tuple[Verse, ...] = ()

    @property
    def label(self) -> str:
        return f"{self.num.zfill(3)} · {self.title}"

    @property
    def first_slide(self) -> Slide | None:
        return self.slides[0] if self.slides else None
