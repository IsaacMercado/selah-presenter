"""Descubrimiento de fondos disponibles para la UI."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

VIDEO_SUFFIXES = frozenset({".mp4", ".webm", ".mov", ".mkv"})
IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg"})


@dataclass(frozen=True)
class BackgroundAsset:
    path: Path
    kind: str

    @property
    def is_video(self) -> bool:
        return self.kind == "video"


def discover_backgrounds(directories: Sequence[Path]) -> list[BackgroundAsset]:
    """Lista videos e imágenes; el primer directorio gana ante nombres repetidos."""
    seen: set[str] = set()
    assets: list[BackgroundAsset] = []
    for directory in directories:
        directory = Path(directory)
        if not directory.is_dir():
            continue
        for path in sorted(directory.iterdir()):
            if not path.is_file() or path.name.startswith("."):
                continue
            suffix = path.suffix.lower()
            if suffix in VIDEO_SUFFIXES:
                kind = "video"
            elif suffix in IMAGE_SUFFIXES:
                kind = "image"
            else:
                continue
            if path.name in seen:
                continue
            seen.add(path.name)
            assets.append(BackgroundAsset(path, kind))
    return assets
