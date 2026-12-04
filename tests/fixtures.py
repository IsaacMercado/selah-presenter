"""Constructores de datos pequeños y herméticos para las pruebas."""

from __future__ import annotations

import json
import sqlite3
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any

HymnSpec = tuple[str, str, str, tuple[str, ...]]

DEFAULT_HYMNS: tuple[HymnSpec, ...] = (
    ("1", "Cantad alegres", "001", ("01.jpg", "02.jpg")),
    ("2", "Da gloria al Señor", "002", ("01.jpg",)),
    ("10", "Alabanzas sin cesar", "010", ("01.jpg", "02.jpg", "03.jpg")),
)

DEFAULT_BIBLE_BOOKS: dict[str, Any] = {
    "Génesis": {"abbr": "Gn", "chapters": {"1": ["Uno", "Dos"]}},
    "San Juan": {
        "abbr": "Jn",
        "chapters": {"3": ["Tres", "Cuatro", "De tal manera amó Dios"]},
    },
}

DEFAULT_CONTENT: list[dict[str, str]] = [
    {
        "kind": "versiculo",
        "title": "Salmo 23:1",
        "body": "Jehová es mi pastor; nada me faltará.",
    },
    {
        "kind": "texto",
        "title": "Bienvenidos",
        "body": "Sean todos bienvenidos.",
    },
]

DEFAULT_HISTORY: list[dict[str, str]] = [
    {"kind": "text", "title": "Aviso", "body": "Texto de prueba"},
    {"kind": "hymn", "title": "001 · Cantad alegres", "ref": "1"},
]


@dataclass(frozen=True)
class HymnFixture:
    xml_path: Path
    letters_dir: Path
    media_dir: Path


def _write_json(path: Path, payload: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path


def write_hymn_fixture(
    root: Path,
    hymns: tuple[HymnSpec, ...] = DEFAULT_HYMNS,
) -> HymnFixture:
    """Crea un himnario mínimo con XML, diapositivas y audio."""
    root = Path(root)
    letters_dir = root / "Letra"
    media_dir = root / "Musica"
    xml_path = root / "data.xml"

    xml_root = ET.Element("himnos")
    for number, title, folder, slides in hymns:
        hymn = ET.SubElement(xml_root, "h", {"n": number, "t": title})
        if slides:
            lyrics = ET.SubElement(hymn, "lyrics", {"folder": folder})
            for index, name in enumerate(slides):
                ET.SubElement(
                    lyrics,
                    "lyric",
                    {"name": name, "start": str(index * 1000)},
                )
            slide_dir = letters_dir / folder
            slide_dir.mkdir(parents=True, exist_ok=True)
            for name in slides:
                (slide_dir / name).write_bytes(b"imagen-de-prueba")
        if folder:
            audio = media_dir / "Cantado" / f"{folder}.mp3"
            audio.parent.mkdir(parents=True, exist_ok=True)
            audio.write_bytes(b"audio-de-prueba")

    ET.ElementTree(xml_root).write(xml_path, encoding="utf-8", xml_declaration=True)
    return HymnFixture(xml_path=xml_path, letters_dir=letters_dir, media_dir=media_dir)


def write_json_bible(
    path: Path,
    books: dict[str, Any] | None = None,
) -> Path:
    """Crea una Biblia JSON compatible con ``JsonBible``."""
    return _write_json(Path(path), DEFAULT_BIBLE_BOOKS if books is None else books)


def write_mybible(path: Path) -> Path:
    """Crea un módulo MyBible mínimo y válido."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    try:
        connection.executescript(
            """
            CREATE TABLE info (name TEXT, value TEXT);
            CREATE TABLE books (
                book_number NUMERIC, book_color TEXT, short_name TEXT,
                long_name TEXT, sorting_order NUMERIC
            );
            CREATE TABLE verses (
                book_number NUMERIC, chapter NUMERIC, verse NUMERIC, text TEXT
            );
            """
        )
        connection.executemany(
            "INSERT INTO info VALUES (?, ?)",
            [
                ("description", "Biblia de prueba"),
                ("language", "es"),
                ("detailed_info", "Prueba"),
            ],
        )
        connection.executemany(
            "INSERT INTO books VALUES (?, ?, ?, ?, ?)",
            [
                (10, "#fff", "Gn", "Génesis", 1),
                (430, "#fff", "Jn", "Juan", 43),
            ],
        )
        connection.executemany(
            "INSERT INTO verses VALUES (?, ?, ?, ?)",
            [
                (10, 1, 1, "<pb/>En el principio creó Dios los cielos y la tierra."),
                (430, 3, 16, "Porque de tal manera amó Dios. <f>[1†]</f>"),
            ],
        )
        connection.commit()
    finally:
        connection.close()
    return path


def write_content_fixture(
    path: Path,
    items: list[dict[str, str]] | None = None,
) -> Path:
    """Escribe citas/textos con el formato persistido por ``ContentStore``."""
    return _write_json(Path(path), DEFAULT_CONTENT if items is None else items)


def write_history_fixture(
    path: Path,
    items: list[dict[str, str]] | None = None,
) -> Path:
    """Escribe un historial válido con el formato de ``PlaylistStore``."""
    payload = {"version": 1, "items": DEFAULT_HISTORY if items is None else items}
    return _write_json(Path(path), payload)
