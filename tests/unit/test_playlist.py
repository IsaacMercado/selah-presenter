"""Pruebas del historial y las listas de reproducción (sin GUI)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from selah_presenter.models import Hymn, Slide
from selah_presenter.playlist import (
    HistoryStore,
    ItemKind,
    PlaylistError,
    PlaylistItem,
    PlaylistStore,
    hymn_item,
    read_items,
    write_items,
)
from tests.fixtures import write_history_fixture


def text_item(
    title: str = "Salmo 23:1", body: str = "Jehová es mi pastor"
) -> PlaylistItem:
    return PlaylistItem(kind=ItemKind.VERSE, title=title, body=body)


class PlaylistItemTest(unittest.TestCase):
    def test_keys_distinguish_kinds(self) -> None:
        verse = text_item()
        same = text_item()
        other = text_item(body="Otra cosa")
        self.assertEqual(verse.key, same.key)
        self.assertNotEqual(verse.key, other.key)
        self.assertTrue(verse.key.startswith("verse:"))

    def test_key_for_media_uses_reference(self) -> None:
        video = PlaylistItem(kind=ItemKind.VIDEO, title="A", ref="/tmp/a.mp4")
        same = PlaylistItem(kind=ItemKind.VIDEO, title="B", ref="/tmp/a.mp4")
        self.assertEqual(video.key, same.key)
        youtube = PlaylistItem(
            kind=ItemKind.YOUTUBE, title="A", ref="https://youtu.be/x"
        )
        self.assertTrue(youtube.key.startswith("youtube:"))

    def test_youtube_key_is_canonical_across_urls(self) -> None:
        short = PlaylistItem(
            kind=ItemKind.YOUTUBE,
            title="A",
            ref="https://youtu.be/dQw4w9WgXcQ?t=10",
        )
        watch = PlaylistItem(
            kind=ItemKind.YOUTUBE,
            title="B",
            ref="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        )
        self.assertEqual(short.key, watch.key)

    def test_playable_kinds(self) -> None:
        self.assertTrue(PlaylistItem(ItemKind.HYMN, "1").can_play)
        self.assertTrue(PlaylistItem(ItemKind.VIDEO, "a", ref="/a").can_play)
        self.assertTrue(PlaylistItem(ItemKind.YOUTUBE, "a", ref="u").can_play)
        self.assertFalse(text_item().can_play)
        self.assertTrue(text_item().can_show)

    def test_roundtrip(self) -> None:
        item = PlaylistItem(
            kind=ItemKind.YOUTUBE,
            title="Coro",
            ref="https://youtu.be/x",
            subtitle="Canal",
            duration="3:32",
            thumbnail="https://img/x.jpg",
        )
        restored = PlaylistItem.from_dict(item.to_dict())
        self.assertEqual(restored, item)

    def test_background_roundtrip(self) -> None:
        item = PlaylistItem(
            kind=ItemKind.VERSE,
            title="Salmo 23:1",
            body="Jehová es mi pastor",
            background="/tmp/fondo.mp4",
        )
        restored = PlaylistItem.from_dict(item.to_dict())
        self.assertEqual(restored.background, "/tmp/fondo.mp4")

    def test_empty_fields_are_omitted(self) -> None:
        data = text_item().to_dict()
        self.assertNotIn("thumbnail", data)
        self.assertNotIn("duration", data)

    def test_unknown_kind_rejected(self) -> None:
        with self.assertRaises(PlaylistError):
            PlaylistItem.from_dict({"kind": "podcast", "title": "x"})

    def test_missing_title_rejected(self) -> None:
        with self.assertRaises(PlaylistError):
            PlaylistItem.from_dict({"kind": "text", "body": "x"})

    def test_missing_required_fields_rejected(self) -> None:
        for entry in (
            {"kind": "video", "title": "Video"},
            {"kind": "youtube", "title": "YouTube"},
            {"kind": "verse", "title": "Versículo"},
            {"kind": "text", "title": "Texto"},
        ):
            with self.subTest(entry=entry), self.assertRaises(PlaylistError):
                PlaylistItem.from_dict(entry)

    def test_hymn_item(self) -> None:
        hymn = Hymn(
            num="1",
            title="Cantad alegres",
            folder="001",
            slides=(Slide(0, Path("/tmp/001/01.jpg")),),
            audio=Path("/tmp/001.mp3"),
        )
        item = hymn_item(hymn)
        self.assertEqual(item.kind, ItemKind.HYMN)
        self.assertEqual(item.ref, "1")
        self.assertEqual(item.title, "001 · Cantad alegres")
        self.assertEqual(item.thumbnail, "/tmp/001/01.jpg")


class PlaylistStoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.path = Path(self._temp.name) / "historial.json"

    def tearDown(self) -> None:
        self._temp.cleanup()

    def test_add_newest_first(self) -> None:
        store = PlaylistStore(self.path)
        self.assertTrue(store.add(text_item("A")))
        self.assertTrue(store.add(text_item("B")))
        self.assertEqual([item.title for item in store.items], ["B", "A"])

    def test_add_existing_moves_to_top(self) -> None:
        store = PlaylistStore(self.path)
        store.add(text_item("A"))
        store.add(text_item("B"))
        self.assertFalse(store.add(text_item("A")))
        self.assertEqual([item.title for item in store.items], ["A", "B"])

    def test_limit(self) -> None:
        store = PlaylistStore(self.path, limit=3)
        for index in range(5):
            store.add(text_item(f"T{index}"))
        self.assertEqual(len(store), 3)
        self.assertEqual([item.title for item in store.items], ["T4", "T3", "T2"])

    def test_remove(self) -> None:
        store = PlaylistStore(self.path)
        item = text_item("A")
        store.add(item)
        store.add(text_item("B"))
        self.assertTrue(store.remove(item))
        self.assertFalse(store.remove(item))
        self.assertEqual([other.title for other in store.items], ["B"])

    def test_remove_at(self) -> None:
        store = PlaylistStore(self.path)
        store.add(text_item("A"))
        removed = store.remove_at(0)
        self.assertIsNotNone(removed)
        self.assertEqual(len(store), 0)
        self.assertIsNone(store.remove_at(3))

    def test_clear(self) -> None:
        store = PlaylistStore(self.path)
        store.add(text_item("A"))
        store.clear()
        self.assertEqual(len(store), 0)
        self.assertTrue(self.path.exists())

    def test_loads_history_fixture(self) -> None:
        write_history_fixture(self.path)
        store = PlaylistStore(self.path)
        self.assertEqual(
            [item.title for item in store], ["Aviso", "001 · Cantad alegres"]
        )
        self.assertEqual(store[1].kind, ItemKind.HYMN)

    def test_persist_and_reload(self) -> None:
        store = PlaylistStore(self.path)
        store.add(text_item("A"))
        store.add(PlaylistItem(ItemKind.HYMN, title="001 · Himno", ref="1"))

        reloaded = PlaylistStore(self.path)
        self.assertEqual(len(reloaded), 2)
        self.assertEqual(reloaded[0].kind, ItemKind.HYMN)
        self.assertEqual(reloaded[1].title, "A")

    def test_load_from_replaces_and_saves(self) -> None:
        other = Path(self._temp.name) / "lista.json"
        write_items(other, [text_item("Guardado")])
        store = PlaylistStore(self.path)
        store.add(text_item("Actual"))
        count = store.load_from(other)

        self.assertEqual(count, 1)
        self.assertEqual(store[0].title, "Guardado")
        self.assertEqual(PlaylistStore(self.path)[0].title, "Guardado")

    def test_accepts_string_paths(self) -> None:
        store = PlaylistStore(str(self.path))
        store.add(text_item("A"))
        target = str(Path(self._temp.name) / "otra.json")
        store.save(target)
        store.clear()
        self.assertEqual(store.load_from(target), 1)
        self.assertEqual(store[0].title, "A")

    def test_corrupt_history_is_preserved(self) -> None:
        self.path.write_text("{esto no es json", encoding="utf-8")
        with self.assertLogs("selah_presenter.playlist", level="ERROR"):
            store = PlaylistStore(self.path)
        self.assertEqual(len(store), 0)
        self.assertIsNotNone(store.load_warning)
        preserved = list(Path(self._temp.name).glob("historial.json.corrupt-*"))
        self.assertEqual(len(preserved), 1)
        self.assertEqual(preserved[0].read_text(encoding="utf-8"), "{esto no es json")

    def test_restores_valid_backup(self) -> None:
        store = PlaylistStore(self.path)
        store.add(text_item("Primero"))
        store.add(text_item("Segundo"))
        self.path.write_text("{corrupto", encoding="utf-8")

        with self.assertLogs("selah_presenter.playlist", level="WARNING"):
            restored = PlaylistStore(self.path)
        self.assertIsNotNone(restored.load_warning)
        self.assertIn("copia", restored.load_warning or "")
        self.assertEqual([item.title for item in restored], ["Primero"])
        self.assertEqual(PlaylistStore(self.path)[0].title, "Primero")

    def test_save_failure_does_not_change_memory(self) -> None:
        store = PlaylistStore(self.path)
        with (
            patch(
                "selah_presenter.playlist.write_items",
                side_effect=PlaylistError("disco lleno"),
            ),
            self.assertRaises(PlaylistError),
        ):
            store.add(text_item("No persistido"))
        self.assertEqual(len(store), 0)

    def test_load_invalid_file_raises(self) -> None:
        broken = Path(self._temp.name) / "roto.json"
        broken.write_text('{"items": "no es una lista"}', encoding="utf-8")
        store = PlaylistStore(self.path)
        with self.assertRaises(PlaylistError):
            store.load_from(broken)

    def test_payload_without_list_raises(self) -> None:
        broken = Path(self._temp.name) / "roto2.json"
        broken.write_text('{"version": 1}', encoding="utf-8")
        with self.assertRaises(PlaylistError):
            read_items(broken)

    def test_missing_file_raises_on_explicit_load(self) -> None:
        store = PlaylistStore(self.path)
        with self.assertRaises(PlaylistError):
            store.load_from(Path(self._temp.name) / "no-existe.json")

    def test_invalid_entries_are_rejected_on_import(self) -> None:
        payload = {
            "version": 1,
            "items": [
                {"kind": "text", "title": "Uno", "body": "a"},
                {"kind": "desconocido", "title": "Dos"},
                {"kind": "hymn"},
                "cadena",
            ],
        }
        self.path.write_text(json.dumps(payload), encoding="utf-8")
        with (
            self.assertLogs("selah_presenter.playlist", level="WARNING"),
            self.assertRaises(PlaylistError),
        ):
            read_items(self.path)

    def test_history_loads_valid_entries_and_warns(self) -> None:
        payload = {
            "version": 1,
            "items": [
                {"kind": "text", "title": "Uno", "body": "a"},
                {"kind": "desconocido", "title": "Dos"},
            ],
        }
        self.path.write_text(json.dumps(payload), encoding="utf-8")
        with self.assertLogs("selah_presenter.playlist", level="WARNING"):
            store = PlaylistStore(self.path)
        self.assertEqual([item.title for item in store], ["Uno"])
        self.assertIn("1 elemento", store.load_warning or "")

    def test_unsupported_version_rejected(self) -> None:
        self.path.write_text(json.dumps({"version": 99, "items": []}), encoding="utf-8")
        with self.assertRaises(PlaylistError):
            read_items(self.path)

    def test_accepts_bare_list(self) -> None:
        self.path.write_text(
            json.dumps([{"kind": "text", "title": "Suelto", "body": "x"}]),
            encoding="utf-8",
        )
        items = read_items(self.path)
        self.assertEqual(items[0].title, "Suelto")

    def test_v1_youtube_refs_are_canonicalized(self) -> None:
        self.path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "items": [
                        {
                            "kind": "youtube",
                            "title": "Video",
                            "ref": "https://youtu.be/dQw4w9WgXcQ?t=10",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        item = read_items(self.path)[0]
        self.assertEqual(
            item.ref,
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        )

    def test_writes_current_schema_version(self) -> None:
        write_items(self.path, [text_item("A")])
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(raw["version"], 2)

    def test_history_store_is_mru(self) -> None:
        store = HistoryStore(self.path)
        store.add(text_item("A"))
        store.add(text_item("B"))
        self.assertEqual([item.title for item in store], ["B", "A"])


if __name__ == "__main__":
    unittest.main()
