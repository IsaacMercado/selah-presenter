"""Gestión de versiones de la Biblia (JSON local y módulos MyBible SQLite)."""

from __future__ import annotations

import html
import json
import re
import shutil
import sqlite3
from dataclasses import dataclass
from pathlib import Path

_FOOTNOTE_RE = re.compile(r"<f>.*?</f>", re.DOTALL)
_STRONG_RE = re.compile(r"<S>.*?</S>", re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")


def clean_text(text: str) -> str:
    """Quita el marcado de los módulos MyBible y normaliza espacios."""
    text = _FOOTNOTE_RE.sub("", text)
    text = _STRONG_RE.sub("", text)
    text = _TAG_RE.sub("", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


@dataclass(frozen=True)
class BibleBook:
    number: int
    name: str
    abbr: str


@dataclass(frozen=True)
class BibleMeta:
    id: str
    name: str
    abbreviation: str
    language: str
    description: str
    source: str
    path: Path | None
    book_count: int


class BibleVersion:
    meta: BibleMeta
    _books: list[BibleBook]
    _index: dict[int, BibleBook]

    def books(self) -> list[BibleBook]:
        return list(self._books)

    def book(self, number: int) -> BibleBook | None:
        return self._index.get(number)

    def reference(
        self, book_number: int, chapter: int, verse: int | None = None
    ) -> str:
        book = self.book(book_number)
        abbr = book.abbr if book is not None else str(book_number)
        if verse is None:
            return f"{abbr} {chapter}"
        return f"{abbr} {chapter}:{verse}"

    def chapter_text(self, book_number: int, chapter: int) -> str:
        return "\n".join(
            f"{number}. {text}"
            for number, text in self.chapter_verses(book_number, chapter)
        )

    def chapter_count(self, book_number: int) -> int:
        raise NotImplementedError

    def verse_count(self, book_number: int, chapter: int) -> int:
        raise NotImplementedError

    def verse(self, book_number: int, chapter: int, verse: int) -> str:
        raise NotImplementedError

    def chapter_verses(self, book_number: int, chapter: int) -> list[tuple[int, str]]:
        raise NotImplementedError


class JsonBible(BibleVersion):
    """Biblia desde el JSON consolidado de `../himnario/Biblia/rv1960.json`."""

    def __init__(self, path: Path) -> None:
        data = json.loads(path.read_text(encoding="utf-8"))
        self._chapters: dict[int, dict[int, list[str]]] = {}
        self._books: list[BibleBook] = []

        for index, (name, info) in enumerate(data.items(), 1):
            number = index * 10
            abbr = info.get("abbr") or name[:3]
            self._books.append(BibleBook(number, name, abbr))
            self._chapters[number] = {
                int(chapter): list(verses)
                for chapter, verses in info["chapters"].items()
            }

        self._index = {book.number: book for book in self._books}
        self.meta = BibleMeta(
            id="rv1960",
            name="Reina Valera 1960",
            abbreviation="RV1960",
            language="es",
            description="Texto local en JSON (Biblia/rv1960.json)",
            source="JSON",
            path=path,
            book_count=len(self._books),
        )

    def chapter_count(self, book_number: int) -> int:
        chapters = self._chapters.get(book_number, {})
        return max(chapters) if chapters else 0

    def verse_count(self, book_number: int, chapter: int) -> int:
        return len(self._chapters.get(book_number, {}).get(chapter, []))

    def verse(self, book_number: int, chapter: int, verse: int) -> str:
        try:
            text = self._chapters[book_number][chapter][verse - 1]
        except (KeyError, IndexError) as exc:
            raise KeyError(f"{book_number} {chapter}:{verse}") from exc
        return clean_text(text)

    def chapter_verses(self, book_number: int, chapter: int) -> list[tuple[int, str]]:
        verses = self._chapters.get(book_number, {}).get(chapter, [])
        return [(index, clean_text(text)) for index, text in enumerate(verses, 1)]


class MyBibleBible(BibleVersion):
    """Biblia desde un módulo MyBible (archivo .SQLite3)."""

    def __init__(self, path: Path) -> None:
        path = path.expanduser().resolve()
        self.path = path
        self._con = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
        try:
            tables = {
                row[0]
                for row in self._con.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            if not {"info", "books", "verses"} <= tables:
                raise ValueError(f"No es un módulo de Biblia MyBible: {path}")

            info = dict(self._con.execute("SELECT name, value FROM info"))
            rows = list(
                self._con.execute(
                    "SELECT book_number, long_name, short_name FROM books "
                    "ORDER BY book_number"
                )
            )
        except Exception:
            self._con.close()
            raise

        if not rows:
            self._con.close()
            raise ValueError(f"El módulo no tiene libros: {path}")

        self._info = info
        self._books = [
            BibleBook(
                number=int(number),
                name=long_name or short_name or str(number),
                abbr=short_name or str(number),
            )
            for number, long_name, short_name in rows
        ]
        self._index = {book.number: book for book in self._books}
        self._chapter_counts: dict[int, int] = {}
        self._verse_counts: dict[tuple[int, int], int] = {}
        self._chapter_cache: dict[tuple[int, int], list[tuple[int, str]]] = {}

        description = info.get("description") or path.stem
        self.meta = BibleMeta(
            id=path.stem,
            name=description,
            abbreviation=path.stem,
            language=info.get("language", ""),
            description=clean_text(info.get("detailed_info") or description),
            source="MyBible",
            path=path,
            book_count=len(self._books),
        )

    def close(self) -> None:
        self._con.close()

    def chapter_count(self, book_number: int) -> int:
        if book_number not in self._chapter_counts:
            row = self._con.execute(
                "SELECT MAX(chapter) FROM verses WHERE book_number = ?",
                (book_number,),
            ).fetchone()
            self._chapter_counts[book_number] = int(row[0] or 0) if row else 0
        return self._chapter_counts[book_number]

    def verse_count(self, book_number: int, chapter: int) -> int:
        key = (book_number, chapter)
        if key not in self._verse_counts:
            row = self._con.execute(
                "SELECT MAX(verse) FROM verses WHERE book_number = ? AND chapter = ?",
                (book_number, chapter),
            ).fetchone()
            self._verse_counts[key] = int(row[0] or 0) if row else 0
        return self._verse_counts[key]

    def verse(self, book_number: int, chapter: int, verse: int) -> str:
        row = self._con.execute(
            "SELECT text FROM verses "
            "WHERE book_number = ? AND chapter = ? AND verse = ?",
            (book_number, chapter, verse),
        ).fetchone()
        if row is None:
            raise KeyError(f"{book_number} {chapter}:{verse}")
        return clean_text(row[0] or "")

    def chapter_verses(self, book_number: int, chapter: int) -> list[tuple[int, str]]:
        key = (book_number, chapter)
        if key not in self._chapter_cache:
            rows = self._con.execute(
                "SELECT verse, text FROM verses "
                "WHERE book_number = ? AND chapter = ? ORDER BY verse",
                (book_number, chapter),
            )
            self._chapter_cache[key] = [
                (int(number), clean_text(text or "")) for number, text in rows
            ]
        return list(self._chapter_cache[key])


class BibleManager:
    """Descubre, instala, selecciona y elimina versiones de la Biblia."""

    def __init__(
        self,
        bibles_dir: Path,
        json_path: Path | None,
        settings_path: Path,
    ) -> None:
        self.bibles_dir = bibles_dir
        self.json_path = json_path
        self.settings_path = settings_path
        self.versions: list[BibleVersion] = []
        self.refresh()

    def refresh(self) -> None:
        for version in self.versions:
            close = getattr(version, "close", None)
            if close is not None:
                close()

        versions: list[BibleVersion] = []
        if self.json_path is not None and self.json_path.exists():
            try:
                versions.append(JsonBible(self.json_path))
            except (OSError, ValueError, KeyError):
                pass

        if self.bibles_dir.exists():
            for path in sorted(self.bibles_dir.iterdir()):
                if path.suffix.lower() != ".sqlite3":
                    continue
                try:
                    versions.append(MyBibleBible(path))
                except (sqlite3.Error, ValueError, OSError):
                    continue

        self.versions = versions

    def get(self, version_id: str | None) -> BibleVersion | None:
        if version_id is None:
            return None
        return next(
            (v for v in self.versions if v.meta.id == version_id),
            None,
        )

    def selected_id(self) -> str | None:
        version_id = None
        if self.settings_path.exists():
            try:
                version_id = json.loads(
                    self.settings_path.read_text(encoding="utf-8")
                ).get("version")
            except (OSError, ValueError):
                version_id = None

        if self.get(version_id) is not None:
            return version_id
        return self.versions[0].meta.id if self.versions else None

    def selected(self) -> BibleVersion | None:
        return self.get(self.selected_id())

    def select(self, version_id: str) -> None:
        if self.get(version_id) is None:
            return
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        self.settings_path.write_text(
            json.dumps({"version": version_id}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def install_file(self, source: Path) -> BibleVersion:
        source = source.expanduser().resolve()
        probe = MyBibleBible(source)
        probe.close()

        self.bibles_dir.mkdir(parents=True, exist_ok=True)
        destination = self.bibles_dir / source.name
        if destination.resolve() != source:
            shutil.copy2(source, destination)

        self.refresh()
        version = self.get(destination.stem)
        if version is None:
            raise ValueError(f"No se pudo instalar {source.name}")
        return version

    def remove(self, version_id: str) -> bool:
        version = self.get(version_id)
        if version is None or version.meta.source != "MyBible":
            return False
        path = version.meta.path
        close = getattr(version, "close", None)
        if close is not None:
            close()
        if path is not None and path.exists():
            path.unlink()
        self.refresh()
        return True
