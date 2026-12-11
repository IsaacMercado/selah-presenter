"""Pruebas de la agrupación visual de libros bíblicos."""

from __future__ import annotations

import unittest

from selah_presenter.bible import BibleBook
from selah_presenter.bible_navigation import group_books


class BibleNavigationTest(unittest.TestCase):
    def test_canonical_books_keep_category_order_and_counts(self) -> None:
        books = [
            BibleBook(index * 10, f"Libro {index}", f"L{index}")
            for index in range(1, 67)
        ]
        groups = group_books(books)
        self.assertEqual(
            [group.name for group in groups],
            [
                "Pentateuco",
                "Históricos",
                "Poéticos",
                "Profetas mayores",
                "Profetas menores",
                "Evangelios y Hechos",
                "Cartas de Pablo",
                "Cartas generales",
                "Apocalipsis",
            ],
        )
        self.assertEqual(
            [len(group.books) for group in groups],
            [5, 12, 5, 5, 12, 5, 13, 8, 1],
        )

    def test_unknown_number_falls_back_to_position(self) -> None:
        books = [
            BibleBook(9999, "Génesis", "Gn"),
            BibleBook(9998, "Éxodo", "Ex"),
        ]
        groups = group_books(books)
        self.assertEqual(groups[0].name, "Pentateuco")
        self.assertEqual(len(groups[0].books), 2)

    def test_empty_input_returns_no_groups(self) -> None:
        self.assertEqual(group_books([]), [])


if __name__ == "__main__":
    unittest.main()
