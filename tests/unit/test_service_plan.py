"""Pruebas del plan de servicio separado del historial."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from selah_presenter.playlist import ItemKind, PlaylistItem
from selah_presenter.service_plan import (
    ServicePlan,
    ServicePlanError,
    service_plan_from_file,
)


def entry(title: str) -> PlaylistItem:
    return PlaylistItem(ItemKind.TEXT, title, body=f"Contenido {title}")


class ServicePlanTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "servicio.json"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_preserves_order_and_duplicates(self) -> None:
        plan = ServicePlan()
        plan.add(entry("A"))
        plan.add(entry("B"))
        plan.add(entry("A"))
        self.assertEqual([service.item.title for service in plan], ["A", "B", "A"])

    def test_insert_and_move(self) -> None:
        plan = ServicePlan()
        plan.add(entry("A"))
        plan.add(entry("C"))
        plan.add(entry("B"), position=1)
        plan.move(2, 0)
        self.assertEqual([service.item.title for service in plan], ["C", "A", "B"])

    def test_persists_notes_and_duplicates(self) -> None:
        plan = ServicePlan(self.path)
        plan.add(entry("A"), note="Primera")
        plan.add(entry("A"), note="Repetir")
        loaded = service_plan_from_file(self.path)
        self.assertEqual(len(loaded), 2)
        self.assertEqual(loaded[0].note, "Primera")
        self.assertEqual(loaded[1].note, "Repetir")

    def test_invalid_file_is_rejected(self) -> None:
        self.path.write_text('{"kind": "playlist", "version": 1}', encoding="utf-8")
        with self.assertRaises(ServicePlanError):
            service_plan_from_file(self.path)

    def test_invalid_entry_is_rejected(self) -> None:
        self.path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "kind": "service_plan",
                    "entries": [{"item": {"kind": "text", "title": "Sin cuerpo"}}],
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaises(ServicePlanError):
            service_plan_from_file(self.path)


if __name__ == "__main__":
    unittest.main()
