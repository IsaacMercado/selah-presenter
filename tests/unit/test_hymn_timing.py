"""Pruebas de la sincronización temporal de diapositivas."""

from __future__ import annotations

import unittest
from pathlib import Path

from selah_presenter.hymn_timing import slide_index
from selah_presenter.models import Slide

SLIDES = (
    Slide(0, Path("01.jpg")),
    Slide(1000, Path("02.jpg")),
    Slide(2500, Path("03.jpg")),
)


class SlideIndexTest(unittest.TestCase):
    def test_before_first_and_between_slides(self) -> None:
        self.assertEqual(slide_index(SLIDES, -100), 0)
        self.assertEqual(slide_index(SLIDES, 999), 0)
        self.assertEqual(slide_index(SLIDES, 1000), 1)
        self.assertEqual(slide_index(SLIDES, 2499), 1)
        self.assertEqual(slide_index(SLIDES, 2500), 2)

    def test_after_last_slide(self) -> None:
        self.assertEqual(slide_index(SLIDES, 99_000), 2)

    def test_empty_list(self) -> None:
        self.assertEqual(slide_index((), 0), -1)


if __name__ == "__main__":
    unittest.main()
