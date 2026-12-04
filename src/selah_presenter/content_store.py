"""Citas y textos editables, persistidos en JSON."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass
class ContentItem:
    kind: str = "versiculo"
    title: str = ""
    body: str = ""

    @property
    def label(self) -> str:
        prefix = "Versículo" if self.kind == "versiculo" else "Texto"
        return f"{prefix} · {self.title}"


class ContentStore:
    def __init__(self, path: Path, seed_path: Path | None = None) -> None:
        self.path = path
        self.items: list[ContentItem] = []
        self._load(seed_path)

    def _load(self, seed_path: Path | None) -> None:
        if self.path.exists():
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self.items = [ContentItem(**entry) for entry in raw]
            return

        if seed_path is not None and seed_path.exists():
            raw = json.loads(seed_path.read_text(encoding="utf-8"))
            self.items = [ContentItem(**entry) for entry in raw]
            self.save()
            return

        self._seed()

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

    def add(self, item: ContentItem) -> None:
        self.items.append(item)
        self.save()

    def remove(self, index: int) -> None:
        if 0 <= index < len(self.items):
            del self.items[index]
            self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = [asdict(item) for item in self.items]
        self.path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
