"""Pestaña de citas: textos guardados y selección de la Biblia."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import wx

from ..bible import BibleBook, BibleError, BibleManager, BibleVersion
from ..config import (
    BIBLE_PATH,
    BIBLE_SETTINGS_PATH,
    BIBLES_DIR,
    CONTENT_PATH,
    DATA_ROOT,
)
from ..content_store import ContentItem, ContentStore, ContentStoreError
from ..playlist import ItemKind
from .bible_manager import BibleManagerDialog

if TYPE_CHECKING:
    from .main_frame import MainFrame

SEED_PATH = DATA_ROOT / "Contenido" / "contenido.json"
logger = logging.getLogger(__name__)


class QuotesTab(wx.Panel):
    def __init__(self, parent: wx.Window, app: MainFrame) -> None:
        super().__init__(parent)
        self.app = app
        self.store = ContentStore(CONTENT_PATH, seed_path=SEED_PATH)
        self.manager = BibleManager(BIBLES_DIR, BIBLE_PATH, BIBLE_SETTINGS_PATH)
        self.version: BibleVersion | None = None
        self.books: list[BibleBook] = []
        self._verse_numbers: list[int] = []
        self._loading_versions = False

        self._build_ui()
        self._refresh_saved()
        self._load_versions(refresh=False)

    # ---- Interfaz -----------------------------------

    def _build_ui(self) -> None:
        root = wx.BoxSizer(wx.HORIZONTAL)

        left = wx.Panel(self)
        saved_box = wx.StaticBoxSizer(wx.VERTICAL, left, "Citas y textos guardados")
        self.saved_list = wx.ListBox(saved_box.GetStaticBox())
        self.saved_list.Bind(wx.EVT_LISTBOX_DCLICK, self._project_saved)
        saved_box.Add(self.saved_list, 1, wx.EXPAND | wx.ALL, 6)

        saved_buttons = wx.BoxSizer(wx.HORIZONTAL)
        project_btn = wx.Button(saved_box.GetStaticBox(), label="Proyectar")
        project_btn.Bind(wx.EVT_BUTTON, self._project_saved)
        delete_btn = wx.Button(saved_box.GetStaticBox(), label="Eliminar")
        delete_btn.Bind(wx.EVT_BUTTON, self._remove_saved)
        saved_buttons.Add(project_btn, 0, wx.RIGHT, 6)
        saved_buttons.Add(delete_btn, 0)
        saved_box.Add(saved_buttons, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
        left.SetSizer(saved_box)

        right = wx.Panel(self)
        right_sizer = wx.BoxSizer(wx.VERTICAL)

        bible_box = wx.StaticBoxSizer(wx.VERTICAL, right, "Biblia")
        version_row = wx.BoxSizer(wx.HORIZONTAL)
        version_row.Add(
            wx.StaticText(bible_box.GetStaticBox(), label="Versión"),
            0,
            wx.ALIGN_CENTER_VERTICAL,
        )
        self.version_choice = wx.Choice(bible_box.GetStaticBox(), size=(320, -1))
        self.version_choice.Bind(wx.EVT_CHOICE, self._on_version)
        manage_btn = wx.Button(bible_box.GetStaticBox(), label="Gestionar biblias…")
        manage_btn.Bind(wx.EVT_BUTTON, self._manage_bibles)
        version_row.Add(self.version_choice, 1, wx.LEFT | wx.ALIGN_CENTER_VERTICAL, 6)
        version_row.Add(manage_btn, 0, wx.LEFT, 6)
        bible_box.Add(version_row, 0, wx.EXPAND | wx.ALL, 6)

        selector = wx.FlexGridSizer(cols=6, vgap=6, hgap=6)
        selector.AddGrowableCol(1, 1)
        selector.Add(
            wx.StaticText(bible_box.GetStaticBox(), label="Libro"),
            0,
            wx.ALIGN_CENTER_VERTICAL,
        )
        self.book_choice = wx.Choice(bible_box.GetStaticBox())
        self.book_choice.Bind(wx.EVT_CHOICE, self._on_book)
        selector.Add(self.book_choice, 1, wx.EXPAND)
        selector.Add(
            wx.StaticText(bible_box.GetStaticBox(), label="Capítulo"),
            0,
            wx.ALIGN_CENTER_VERTICAL,
        )
        self.chapter_choice = wx.Choice(bible_box.GetStaticBox(), size=(80, 34))
        self.chapter_choice.Bind(wx.EVT_CHOICE, self._on_chapter)
        selector.Add(self.chapter_choice, 0, wx.ALIGN_CENTER_VERTICAL)
        selector.Add(
            wx.StaticText(bible_box.GetStaticBox(), label="Versículo"),
            0,
            wx.ALIGN_CENTER_VERTICAL,
        )
        self.verse_choice = wx.Choice(bible_box.GetStaticBox(), size=(80, 34))
        self.verse_choice.Bind(wx.EVT_CHOICE, self._on_verse)
        selector.Add(self.verse_choice, 0, wx.ALIGN_CENTER_VERTICAL)
        bible_box.Add(selector, 0, wx.EXPAND | wx.ALL, 6)

        self.preview = wx.TextCtrl(
            bible_box.GetStaticBox(),
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_WORDWRAP,
            size=(-1, 110),
        )
        bible_box.Add(self.preview, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 6)

        bible_buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.verse_btn = wx.Button(
            bible_box.GetStaticBox(), label="Proyectar versículo"
        )
        self.verse_btn.Bind(wx.EVT_BUTTON, self._project_verse)
        self.chapter_btn = wx.Button(
            bible_box.GetStaticBox(), label="Proyectar capítulo"
        )
        self.chapter_btn.Bind(wx.EVT_BUTTON, self._project_chapter)
        self.save_btn = wx.Button(bible_box.GetStaticBox(), label="Guardar como cita")
        self.save_btn.Bind(wx.EVT_BUTTON, self._save_verse)
        bible_buttons.Add(self.verse_btn, 0, wx.RIGHT, 6)
        bible_buttons.Add(self.chapter_btn, 0, wx.RIGHT, 6)
        bible_buttons.Add(self.save_btn, 0)
        bible_box.Add(bible_buttons, 0, wx.ALL, 6)

        self.bible_status = wx.StaticText(bible_box.GetStaticBox(), label="")
        bible_box.Add(self.bible_status, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
        right_sizer.Add(bible_box, 1, wx.EXPAND | wx.ALL, 6)

        new_box = wx.StaticBoxSizer(wx.VERTICAL, right, "Nueva cita o texto")
        form = wx.FlexGridSizer(cols=2, vgap=6, hgap=6)
        form.AddGrowableCol(1, 1)
        form.Add(
            wx.StaticText(new_box.GetStaticBox(), label="Tipo"),
            0,
            wx.ALIGN_CENTER_VERTICAL,
        )
        self.kind_choice = wx.Choice(
            new_box.GetStaticBox(), choices=["Versículo", "Texto"]
        )
        self.kind_choice.SetSelection(0)
        form.Add(self.kind_choice, 0)
        form.Add(
            wx.StaticText(new_box.GetStaticBox(), label="Título"),
            0,
            wx.ALIGN_CENTER_VERTICAL,
        )
        self.title_ctrl = wx.TextCtrl(new_box.GetStaticBox())
        form.Add(self.title_ctrl, 1, wx.EXPAND)
        new_box.Add(form, 0, wx.EXPAND | wx.ALL, 6)

        self.body_ctrl = wx.TextCtrl(
            new_box.GetStaticBox(),
            style=wx.TE_MULTILINE | wx.TE_WORDWRAP,
            size=(-1, 90),
        )
        new_box.Add(self.body_ctrl, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 6)

        add_btn = wx.Button(new_box.GetStaticBox(), label="Agregar")
        add_btn.Bind(wx.EVT_BUTTON, self._add_item)
        new_box.Add(add_btn, 0, wx.ALL, 6)
        right_sizer.Add(new_box, 1, wx.EXPAND | wx.ALL, 6)

        right.SetSizer(right_sizer)

        root.Add(left, 2, wx.EXPAND | wx.ALL, 6)
        root.Add(right, 3, wx.EXPAND | wx.ALL, 6)
        self.SetSizer(root)

    # ---- Versiones de la Biblia ---------------------

    def _load_versions(self, *, refresh: bool = True) -> None:
        self._loading_versions = True
        if refresh:
            self.manager.refresh()
        versions = self.manager.versions
        self.version_choice.Set(
            [
                f"{version.meta.name} ({version.meta.abbreviation})"
                for version in versions
            ]
        )

        if not versions:
            self.version = None
            self.books = []
            self.version_choice.Disable()
            self._set_bible_enabled(False)
            self.book_choice.Clear()
            self.chapter_choice.Clear()
            self.verse_choice.Clear()
            self.preview.SetValue("")
            self.bible_status.SetLabel(
                "No hay biblias instaladas. Usa «Gestionar biblias…»."
            )
            self._loading_versions = False
            return

        selected_id = self.manager.selected_id()
        selected_index = next(
            (
                index
                for index, version in enumerate(versions)
                if version.meta.id == selected_id
            ),
            0,
        )
        self.version_choice.SetSelection(selected_index)
        self.version_choice.Enable()
        self._set_version(versions[selected_index])
        if self.manager.load_warnings:
            self.bible_status.SetLabel(
                f"{len(self.manager.load_warnings)} módulo(s) no se pudieron cargar"
            )
        self._loading_versions = False

    def _set_version(self, version: BibleVersion) -> None:
        previous = self._selected_book()
        previous_number = previous.number if previous is not None else None

        self.version = version
        self.books = version.books()
        self.book_choice.Set([book.name for book in self.books])
        self._set_bible_enabled(bool(self.books))

        if not self.books:
            self.chapter_choice.Clear()
            self.verse_choice.Clear()
            self.preview.SetValue("")
            return

        selected_index = next(
            (
                index
                for index, book in enumerate(self.books)
                if book.number == previous_number
            ),
            0,
        )
        self.book_choice.SetSelection(selected_index)
        self._on_book(None)

    def _set_bible_enabled(self, enabled: bool) -> None:
        for control in (
            self.book_choice,
            self.chapter_choice,
            self.verse_choice,
            self.verse_btn,
            self.chapter_btn,
            self.save_btn,
        ):
            control.Enable(enabled)

    def _on_version(self, _event: wx.CommandEvent) -> None:
        if self._loading_versions:
            return
        index = self.version_choice.GetSelection()
        if index == wx.NOT_FOUND or index >= len(self.manager.versions):
            return
        version = self.manager.versions[index]
        try:
            self.manager.select(version.meta.id)
        except BibleError as exc:
            logger.error("No se pudo guardar la versión bíblica: %s", exc)
            wx.MessageBox(
                str(exc),
                "No se pudo guardar la versión",
                wx.OK | wx.ICON_ERROR,
                self,
            )
            self._load_versions(refresh=False)
            return
        self._set_version(version)

    def _refresh_after_bible_change(self) -> None:
        self._load_versions(refresh=False)

    def _manage_bibles(self, _event: wx.CommandEvent) -> None:
        dialog = BibleManagerDialog(
            self,
            self.manager,
            self.app.tasks,
            on_change=self._refresh_after_bible_change,
        )
        try:
            dialog.ShowModal()
        finally:
            dialog.Destroy()
        self._load_versions(refresh=False)

    def close(self) -> None:
        self.manager.close()

    # ---- Biblia -------------------------------------

    def _selected_book(self) -> BibleBook | None:
        index = self.book_choice.GetSelection()
        if index == wx.NOT_FOUND or index >= len(self.books):
            return None
        return self.books[index]

    def _on_book(self, _event: wx.CommandEvent | None) -> None:
        book = self._selected_book()
        if book is None or self.version is None:
            return
        chapters = [
            str(number)
            for number in range(1, self.version.chapter_count(book.number) + 1)
        ]
        self.chapter_choice.Set(chapters)
        self.chapter_choice.SetSelection(0)
        self._on_chapter(None)

    def _chapter_value(self) -> int:
        selection = self.chapter_choice.GetSelection()
        return selection + 1 if selection != wx.NOT_FOUND else 1

    def _verse_value(self) -> int:
        selection = self.verse_choice.GetSelection()
        if selection != wx.NOT_FOUND and selection < len(self._verse_numbers):
            return self._verse_numbers[selection]
        return 1

    def _on_chapter(self, _event: wx.CommandEvent | None) -> None:
        book = self._selected_book()
        if book is None or self.version is None:
            return
        verses = self.version.chapter_verses(book.number, self._chapter_value())
        self._verse_numbers = [number for number, _ in verses]
        self.verse_choice.Set([str(number) for number in self._verse_numbers])
        if self._verse_numbers:
            self.verse_choice.SetSelection(0)
        self._update_preview()

    def _on_verse(self, _event: wx.CommandEvent | None) -> None:
        self._update_preview()

    def _update_preview(self) -> None:
        book = self._selected_book()
        if book is None or self.version is None:
            return
        if not self._verse_numbers:
            self.preview.SetValue("")
            return
        chapter = self._chapter_value()
        verse = self._verse_value()
        try:
            reference = self.version.reference(book.number, chapter, verse)
            text = self.version.verse(book.number, chapter, verse)
        except (KeyError, IndexError, ValueError) as exc:
            self.bible_status.SetLabel(f"No se pudo leer el versículo: {exc}")
            return
        self.bible_status.SetLabel("")
        self.preview.SetValue(f"{reference}\n\n{text}")

    def _project_verse(self, _event: wx.CommandEvent) -> None:
        book = self._selected_book()
        if book is None or self.version is None:
            return
        chapter = self._chapter_value()
        verse = self._verse_value()
        reference = self.version.reference(book.number, chapter, verse)
        text = self.version.verse(book.number, chapter, verse)
        self.app.show_text(reference, text, subtitle=self.version.meta.name)

    def _project_chapter(self, _event: wx.CommandEvent) -> None:
        book = self._selected_book()
        if book is None or self.version is None:
            return
        chapter = self._chapter_value()
        verses = self.version.verse_count(book.number, chapter)
        if verses > 60:
            self.bible_status.SetLabel(
                f"El capítulo tiene {verses} versículos; proyecta un versículo "
                "o guárdalo como cita."
            )
            return
        reference = self.version.reference(book.number, chapter)
        text = self.version.chapter_text(book.number, chapter)
        self.bible_status.SetLabel("")
        self.app.show_text(reference, text, subtitle=self.version.meta.name)

    def _save_verse(self, _event: wx.CommandEvent) -> None:
        book = self._selected_book()
        if book is None or self.version is None:
            return
        chapter = self._chapter_value()
        verse = self._verse_value()
        reference = self.version.reference(book.number, chapter, verse)
        text = self.version.verse(book.number, chapter, verse)
        try:
            self.store.add(ContentItem("versiculo", reference, text))
        except ContentStoreError as exc:
            logger.error("No se pudo guardar la cita: %s", exc)
            wx.MessageBox(
                str(exc),
                "No se pudo guardar la cita",
                wx.OK | wx.ICON_ERROR,
                self,
            )
            return
        self._refresh_saved()
        self.app.show_status(f"Guardado: {reference}")

    # ---- Citas guardadas ----------------------------

    def _refresh_saved(self) -> None:
        self.saved_list.Set([item.label for item in self.store.items])

    def _selected_saved_index(self) -> int | None:
        index = self.saved_list.GetSelection()
        if index == wx.NOT_FOUND or index >= len(self.store.items):
            return None
        return index

    def _project_saved(self, _event: wx.CommandEvent) -> None:
        index = self._selected_saved_index()
        if index is None:
            return
        item = self.store.items[index]
        self.app.show_text(item.title, item.body, kind=ItemKind.TEXT)

    def _remove_saved(self, _event: wx.CommandEvent) -> None:
        index = self._selected_saved_index()
        if index is None:
            return
        try:
            self.store.remove(index)
        except ContentStoreError as exc:
            logger.error("No se pudo eliminar la cita: %s", exc)
            wx.MessageBox(
                str(exc),
                "No se pudo eliminar la cita",
                wx.OK | wx.ICON_ERROR,
                self,
            )
            return
        self._refresh_saved()

    def _add_item(self, _event: wx.CommandEvent) -> None:
        title = self.title_ctrl.GetValue().strip()
        body = self.body_ctrl.GetValue().strip()
        if not title or not body:
            self.app.show_status("El título y el contenido son obligatorios")
            return
        kind = "versiculo" if self.kind_choice.GetSelection() == 0 else "texto"
        try:
            self.store.add(ContentItem(kind, title, body))
        except ContentStoreError as exc:
            logger.error("No se pudo agregar el texto: %s", exc)
            wx.MessageBox(
                str(exc),
                "No se pudo agregar el texto",
                wx.OK | wx.ICON_ERROR,
                self,
            )
            return
        self.title_ctrl.SetValue("")
        self.body_ctrl.SetValue("")
        self._refresh_saved()
        self.app.show_status(f"Agregado: {title}")
