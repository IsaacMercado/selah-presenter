"""Pruebas del planificador incremental del historial, sin wx."""

from __future__ import annotations

import unittest

from selah_presenter.ui.history_diff import (
    HistoryChangeKind,
    plan_history_change,
)


class HistoryDiffTest(unittest.TestCase):
    def test_unchanged(self) -> None:
        change = plan_history_change(["a", "b"], ["a", "b"])
        self.assertIs(change.kind, HistoryChangeKind.NONE)

    def test_empty_target_replaces(self) -> None:
        change = plan_history_change(["a"], [])
        self.assertIs(change.kind, HistoryChangeKind.REPLACE)

    def test_insert_at_front(self) -> None:
        change = plan_history_change(["a", "b"], ["c", "a", "b"])
        self.assertIs(change.kind, HistoryChangeKind.INSERT_FRONT)

    def test_insert_at_front_with_eviction(self) -> None:
        change = plan_history_change(["a", "b", "c"], ["d", "a", "b"])
        self.assertIs(change.kind, HistoryChangeKind.INSERT_FRONT_EVICT)

    def test_move_existing_to_front(self) -> None:
        change = plan_history_change(["a", "b", "c"], ["c", "a", "b"])
        self.assertIs(change.kind, HistoryChangeKind.MOVE_TO_FRONT)
        self.assertEqual(change.index, 2)

    def test_remove_any_position(self) -> None:
        change = plan_history_change(["a", "b", "c"], ["a", "c"])
        self.assertIs(change.kind, HistoryChangeKind.REMOVE)
        self.assertEqual(change.index, 1)

    def test_reorder_falls_back_to_replace(self) -> None:
        change = plan_history_change(["a", "b", "c"], ["b", "c", "a"])
        self.assertIs(change.kind, HistoryChangeKind.REPLACE)


if __name__ == "__main__":
    unittest.main()
