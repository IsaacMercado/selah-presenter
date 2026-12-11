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

    def test_set_note_updates_entry(self) -> None:
        plan = ServicePlan()
        plan.add(entry("A"))
        self.assertTrue(plan.set_note(0, "  Oración  "))
        self.assertEqual(plan[0].note, "Oración")
        self.assertFalse(plan.set_note(0, "Oración"))
        self.assertFalse(plan.set_note(9, "Fuera"))

    def test_duplicate_at_keeps_note_and_order(self) -> None:
        plan = ServicePlan()
        plan.add(entry("A"), note="Primera")
        plan.add(entry("B"))
        index = plan.duplicate_at(0)
        self.assertEqual(index, 1)
        self.assertEqual([item.item.title for item in plan], ["A", "A", "B"])
        self.assertEqual(plan[1].note, "Primera")
        self.assertIsNone(plan.duplicate_at(9))

    def test_save_as_updates_path(self) -> None:
        plan = ServicePlan()
        plan.add(entry("A"))
        plan.save(self.path)
        self.assertEqual(plan.path, self.path)

    def test_failed_load_keeps_previous_path(self) -> None:
        plan = ServicePlan()
        broken = Path(self.temp.name) / "roto.json"
        broken.write_text("no es json", encoding="utf-8")
        with self.assertRaises(ServicePlanError):
            plan.load(broken)
        self.assertIsNone(plan.path)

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
