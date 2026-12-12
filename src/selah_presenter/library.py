"""Carga del himnario desde `data/data.xml` y `Letra/`."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from .models import Hymn, Slide, Verse


def _num_key(num: str) -> tuple[int, str]:
    try:
        return (int(num), "")
    except ValueError:
        return (10**9, num)


class HymnLibrary:
    def __init__(self, xml_path: Path, letters_dir: Path, media_dir: Path) -> None:
        self.xml_path = xml_path
        self.letters_dir = letters_dir
        self.media_dir = media_dir
        self.hymns: list[Hymn] = []
        self.load()

    def load(self) -> None:
        root = ET.parse(self.xml_path).getroot()
        hymns: list[Hymn] = []

        for element in root.findall("h"):
            num = element.attrib.get("n")
            title = element.attrib.get("t")
            if not num or not title:
                continue

            lyrics = element.find("lyrics")
            folder = lyrics.attrib.get("folder", "") if lyrics is not None else ""
            slides: list[Slide] = []
            if lyrics is not None:
                for lyric in lyrics.findall("lyric"):
                    name = lyric.attrib.get("name")
                    if not name:
                        continue
                    slides.append(
                        Slide(
                            start_ms=int(lyric.attrib.get("start", 0)),
                            image=self.letters_dir / folder / name,
                        )
                    )

            audio = self.media_dir / "Cantado" / f"{folder}.mp3" if folder else None
            text = element.find("text")
            verses: list[Verse] = []
            if text is not None:
                for verse in text.findall("verse"):
                    raw = (verse.text or "").strip()
                    if not raw:
                        continue
                    try:
                        number = int(verse.attrib.get("n", len(verses) + 1))
                    except ValueError:
                        number = len(verses) + 1
                    verses.append(Verse(number, raw))
            hymns.append(
                Hymn(
                    num=num,
                    title=title,
                    folder=folder,
                    slides=tuple(slides),
                    audio=audio,
                    verses=tuple(verses),
                )
            )

        hymns.sort(key=lambda hymn: _num_key(hymn.num))
        self.hymns = hymns

    def search(self, text: str) -> list[Hymn]:
        query = text.strip().casefold()
        if not query:
            return list(self.hymns)
        return [
            hymn
            for hymn in self.hymns
            if query in hymn.title.casefold() or query in hymn.num.casefold()
        ]

    def by_num(self, num: str) -> Hymn | None:
        for hymn in self.hymns:
            if hymn.num == num:
                return hymn
        return None
