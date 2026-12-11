"""Pruebas de resolución de rutas y migración de datos locales."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from selah_presenter.paths import AppPaths


class AppPathsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project = self.root / "project"
        self.project.mkdir()
        self.env = {
            "SELAH_PRESENTER_USER_DATA": str(self.root / "user"),
            "SELAH_PRESENTER_CONFIG": str(self.root / "config"),
            "SELAH_PRESENTER_CACHE": str(self.root / "cache"),
            "SELAH_PRESENTER_LOG_DIR": str(self.root / "logs"),
        }

    def tearDown(self) -> None:
        self.temp.cleanup()

    def discover(self) -> AppPaths:
        return AppPaths.discover(project_root=self.project, environ=self.env)

    def test_discovers_sibling_media_and_local_xml(self) -> None:
        sibling = self.root / "himnario"
        for directory in ("Letra", "Musica", "Biblia", "Contenido"):
            (sibling / directory).mkdir(parents=True, exist_ok=True)
        (sibling / "Biblia" / "rv1960.json").write_text("{}", encoding="utf-8")
        (sibling / "Contenido" / "contenido.json").write_text("[]", encoding="utf-8")
        (self.project / "data").mkdir()
        (self.project / "data" / "data.xml").write_text("<himnos/>", encoding="utf-8")

        paths = self.discover()
        self.assertEqual(paths.media_root, sibling.resolve())
        self.assertEqual(paths.ext_xml_path, self.project / "data" / "data.xml")
        self.assertEqual(paths.letters_dir, sibling / "Letra")
        self.assertEqual(paths.bible_json_path, sibling / "Biblia" / "rv1960.json")
        self.assertEqual(
            paths.content_seed_path, sibling / "Contenido" / "contenido.json"
        )
        self.assertEqual(paths.user_data_dir, self.root / "user")
        self.assertEqual(paths.backgrounds_dir, self.root / "user" / "backgrounds")
        self.assertEqual(paths.log_path, self.root / "logs" / "selah-presenter.log")

    def test_explicit_media_root_and_legacy_env(self) -> None:
        media = self.root / "media"
        media.mkdir()
        env = {**self.env, "HIMNARIO_DATA": str(media)}
        paths = AppPaths.discover(project_root=self.project, environ=env)
        self.assertEqual(paths.media_root, media.resolve())
        self.assertEqual(paths.ext_xml_path, media / "data.xml")
        self.assertEqual(paths.letters_dir, media / "Letra")
        self.assertEqual(paths.media_dir, media / "Musica")
        self.assertEqual(paths.content_path, self.root / "user" / "contenido.json")

    def test_prepare_migrates_legacy_data_without_deleting(self) -> None:
        legacy = self.project / "data"
        (legacy / "bibles").mkdir(parents=True)
        (legacy / "thumbnails").mkdir()
        (legacy / "contenido.json").write_text("legacy", encoding="utf-8")
        (legacy / "historial.json").write_text("history", encoding="utf-8")
        (legacy / "bible_settings.json").write_text("settings", encoding="utf-8")
        (legacy / "bibles" / "TEST.SQLite3").write_bytes(b"bible")
        (legacy / "thumbnails" / "thumb.jpg").write_bytes(b"thumb")

        paths = self.discover()
        messages = paths.prepare()

        self.assertEqual(paths.content_path.read_text(encoding="utf-8"), "legacy")
        self.assertTrue(paths.history_path.exists())
        self.assertTrue(paths.bible_settings_path.exists())
        self.assertTrue((paths.bibles_dir / "TEST.SQLite3").exists())
        self.assertTrue((paths.thumbnails_dir / "thumb.jpg").exists())
        self.assertTrue((legacy / "contenido.json").exists())
        self.assertTrue(messages)
        self.assertTrue(paths.user_data_dir.exists())
        self.assertTrue(paths.log_dir.exists())

    def test_prepare_does_not_overwrite_existing_destination(self) -> None:
        legacy = self.project / "data"
        legacy.mkdir()
        (legacy / "contenido.json").write_text("legacy", encoding="utf-8")
        paths = self.discover()
        paths.content_path.parent.mkdir(parents=True)
        paths.content_path.write_text("actual", encoding="utf-8")

        paths.prepare()
        self.assertEqual(paths.content_path.read_text(encoding="utf-8"), "actual")


if __name__ == "__main__":
    unittest.main()
