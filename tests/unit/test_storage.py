"""Pruebas del helper de publicación atómica."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from selah_presenter.storage import (
    StorageConflictError,
    StorageError,
    atomic_write_bytes,
    backup_path,
    quarantine_file,
)


class AtomicWriteTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.path = self.root / "datos.json"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_writes_and_preserves_backup(self) -> None:
        self.path.write_text("anterior", encoding="utf-8")
        atomic_write_bytes(self.path, b"nuevo")
        self.assertEqual(self.path.read_bytes(), b"nuevo")
        self.assertEqual(backup_path(self.path).read_text(encoding="utf-8"), "anterior")

    def test_failure_keeps_previous_file(self) -> None:
        self.path.write_text("anterior", encoding="utf-8")
        with (
            patch(
                "selah_presenter.storage.os.replace",
                side_effect=OSError("fallo inyectado"),
            ),
            self.assertRaises(StorageError),
        ):
            atomic_write_bytes(self.path, b"nuevo")
        self.assertEqual(self.path.read_text(encoding="utf-8"), "anterior")

    def test_refuses_overwrite_when_requested(self) -> None:
        self.path.write_text("anterior", encoding="utf-8")
        with self.assertRaises(StorageConflictError):
            atomic_write_bytes(self.path, b"nuevo", overwrite=False)
        self.assertEqual(self.path.read_text(encoding="utf-8"), "anterior")

    def test_quarantine_preserves_file(self) -> None:
        self.path.write_text("roto", encoding="utf-8")
        preserved = quarantine_file(self.path)
        self.assertIsNotNone(preserved)
        assert preserved is not None
        self.assertFalse(self.path.exists())
        self.assertTrue(preserved.name.startswith("datos.json.corrupt-"))
        self.assertEqual(preserved.read_text(encoding="utf-8"), "roto")


if __name__ == "__main__":
    unittest.main()
