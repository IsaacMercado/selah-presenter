"""Pestaña de citas: navegador bíblico visual, textos guardados y nueva cita."""

from __future__ import annotations

import logging

import wx

from ..bible import BibleBook, BibleError, BibleManager, BibleVersion
from ..bible_navigation import group_books
from ..content_store import ContentItem, ContentStore, ContentStoreError
from ..playlist import ItemKind
from .bible_manager import BibleManagerDialog
from .contexts import QuotesContext

logger = logging.getLogger(__name__)

BOOK_COLUMNS = 4
CHAPTER_COLUMNS = 7


class QuotesTab(wx.Panel):
    def __init__(self, parent: wx.Window, context: QuotesContext) -> None:
        super().__init__(parent)
        self.ctx = context
        self.store = ContentStore(
            context.paths.content_path,
            seed_path=context.paths.content_seed_path,
        )
        self.manager = BibleManager(
            context.paths.bibles_dir,
            context.paths.bible_json_path,
            context.paths.bible_settings_path,
        )
        self.version: BibleVersion | None = None
        self.books: list[BibleBook] = []
        self._selected_book: BibleBook | None = None
        self._selected_chapter = 1
        self._verse_numbers: list[int] = []
        self._book_buttons: dict[int, wx.ToggleButton] = {}
        self._chapter_buttons: dict[int, wx.ToggleButton] = {}
        self._loading_versions = False

        self._build_ui()
        self._refresh_saved()
        self._load_versions()

    # ---- Interfaz -----------------------------------

    def _build_ui(self) -> None:
        splitter = wx.SplitterWindow(self, style=wx.SP_LIVE_UPDATE)
        splitter.SetMinimumPaneSize(250)

        bible_panel = self._build_bible_panel(splitter)
        side_panel = self._build_side_panel(splitter)
        splitter.SplitVertically(bible_panel, side_panel, 430)
        splitter.SetSashGravity(0.62)

        root = wx.BoxSizer(wx.VERTICAL)
        root.Add(splitter, 1, wx.EXPAND | wx.ALL, 6)
        self.SetSizer(root)

    def _build_bible_panel(self, parent: wx.Window) -> wx.Panel:
        panel = wx.Panel(parent)
        sizer = wx.BoxSizer(wx.VERTICAL)

        version_row = wx.BoxSizer(wx.HORIZONTAL)
        version_row.Add(
            wx.StaticText(panel, label="Versión"),
            0,
            wx.ALIGN_CENTER_VERTICAL,
        )
        self.version_choice = wx.Choice(panel, size=(250, -1))
        self.version_choice.Bind(wx.EVT_CHOICE, self._on_version)
        manage_btn = wx.Button(panel, label="Gestionar biblias…")
        manage_btn.Bind(wx.EVT_BUTTON, self._manage_bibles)
        version_row.Add(self.version_choice, 1, wx.LEFT | wx.ALIGN_CENTER_VERTICAL, 6)
        version_row.Add(manage_btn, 0, wx.LEFT, 6)
        sizer.Add(version_row, 0, wx.EXPAND | wx.ALL, 6)

        self.book_filter = wx.TextCtrl(panel, style=wx.TE_PROCESS_ENTER)
        self.book_filter.SetHint("Filtrar libro por nombre o abreviatura…")
        self.book_filter.Bind(wx.EVT_TEXT, self._on_filter_books)
        self.book_filter.Bind(wx.EVT_TEXT_ENTER, self._on_filter_books)
        sizer.Add(self.book_filter, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 6)

        self.book_scroll = wx.ScrolledWindow(
            panel,
            style=wx.VSCROLL | wx.BORDER_SIMPLE,
        )
        self.book_scroll.SetScrollRate(0, 12)
        self.book_sizer = wx.BoxSizer(wx.VERTICAL)
        self.book_scroll.SetSizer(self.book_sizer)
        sizer.Add(self.book_scroll, 3, wx.EXPAND | wx.ALL, 6)

        chapters_label = wx.StaticText(panel, label="Capítulos")
        font = chapters_label.GetFont()
        font.SetWeight(wx.FONTWEIGHT_BOLD)
        chapters_label.SetFont(font)
        sizer.Add(chapters_label, 0, wx.LEFT | wx.RIGHT | wx.TOP, 6)

        self.chapter_scroll = wx.ScrolledWindow(
            panel,
            style=wx.VSCROLL | wx.BORDER_SIMPLE,
        )
        self.chapter_scroll.SetScrollRate(0, 12)
        self.chapter_sizer = wx.BoxSizer(wx.VERTICAL)
        self.chapter_scroll.SetSizer(self.chapter_sizer)
        sizer.Add(self.chapter_scroll, 2, wx.EXPAND | wx.LEFT | wx.RIGHT, 6)

        self.verse_label = wx.StaticText(panel, label="")
        verse_font = self.verse_label.GetFont()
        verse_font.SetWeight(wx.FONTWEIGHT_BOLD)
        self.verse_label.SetFont(verse_font)
        sizer.Add(self.verse_label, 0, wx.ALL, 6)

        self.verse_list = wx.ListBox(panel, style=wx.LB_SINGLE | wx.LB_NEEDED_SB)
        self.verse_list.Bind(wx.EVT_LISTBOX, self._on_verse_selected)
        sizer.Add(self.verse_list, 2, wx.EXPAND | wx.LEFT | wx.RIGHT, 6)

        self.preview = wx.TextCtrl(
            panel,
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_WORDWRAP,
            size=(-1, 86),
        )
        sizer.Add(self.preview, 1, wx.EXPAND | wx.ALL, 6)

        buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.verse_btn = wx.Button(panel, label="Proyectar versículo")
        self.verse_btn.Bind(wx.EVT_BUTTON, self._project_verse)
        self.chapter_btn = wx.Button(panel, label="Proyectar capítulo")
        self.chapter_btn.Bind(wx.EVT_BUTTON, self._project_chapter)
        self.save_btn = wx.Button(panel, label="Guardar como cita")
        self.save_btn.Bind(wx.EVT_BUTTON, self._save_verse)
        buttons.Add(self.verse_btn, 0, wx.RIGHT, 6)
        buttons.Add(self.chapter_btn, 0, wx.RIGHT, 6)
        buttons.Add(self.save_btn, 0)
        sizer.Add(buttons, 0, wx.ALL, 6)

        self.bible_status = wx.StaticText(panel, label="")
        sizer.Add(self.bible_status, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)

        panel.SetSizer(sizer)
        return panel

    def _build_side_panel(self, parent: wx.Window) -> wx.Panel:
        panel = wx.Panel(parent)
        sizer = wx.BoxSizer(wx.VERTICAL)

        saved_box = wx.StaticBoxSizer(wx.VERTICAL, panel, "Citas y textos guardados")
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
        sizer.Add(saved_box, 1, wx.EXPAND | wx.ALL, 6)

        new_box = wx.StaticBoxSizer(wx.VERTICAL, panel, "Nueva cita o texto")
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
        sizer.Add(new_box, 1, wx.EXPAND | wx.ALL, 6)

        panel.SetSizer(sizer)
        return panel

    # ---- Versiones de la Biblia ---------------------

    def _load_versions(self) -> None:
        self._loading_versions = True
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
            self._clear_navigator()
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
        previous = self._selected_book.number if self._selected_book else None
        self.version = version
        self.books = version.books()
        self._set_bible_enabled(bool(self.books))
        if not self.books:
            self._clear_navigator()
            return
        self._render_books()
        target = next(
            (book for book in self.books if book.number == previous),
            self.books[0],
        )
        self._select_book(target)

    def _set_bible_enabled(self, enabled: bool) -> None:
        for control in (
            self.book_filter,
            self.verse_btn,
            self.chapter_btn,
            self.save_btn,
        ):
            control.Enable(enabled)

    def _clear_navigator(self) -> None:
        self._selected_book = None
        self._selected_chapter = 1
        self._verse_numbers = []
        self._book_buttons.clear()
        self._chapter_buttons.clear()
        self.book_sizer.Clear()
        self.book_scroll.DestroyChildren()
        self.chapter_sizer.Clear()
        self.chapter_scroll.DestroyChildren()
        self.verse_label.SetLabel("")
        self.verse_list.Clear()
        self.preview.SetValue("")
        self.book_scroll.Layout()
        self.chapter_scroll.Layout()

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
            self._load_versions()
            return
        self._set_version(version)

    def _refresh_after_bible_change(self) -> None:
        self._load_versions()

    def _manage_bibles(self, _event: wx.CommandEvent) -> None:
        dialog = BibleManagerDialog(
            self,
            self.manager,
            self.ctx.tasks,
            on_change=self._refresh_after_bible_change,
        )
        try:
            dialog.ShowModal()
        finally:
            dialog.Destroy()

    def close(self) -> None:
        self.manager.close()

    # ---- Navegador de libros y capítulos ------------

    def _on_filter_books(self, _event: wx.CommandEvent) -> None:
        self._render_books()

    def _render_books(self) -> None:
        self.book_scroll.Freeze()
        try:
            self.book_sizer.Clear()
            self.book_scroll.DestroyChildren()
            self._book_buttons.clear()

            query = self.book_filter.GetValue().strip().casefold()
            groups = group_books(self.books)
            visible_groups = 0
            for group in groups:
                visible = [
                    book
                    for book in group.books
                    if not query
                    or query in book.name.casefold()
                    or query in book.abbr.casefold()
                ]
                if not visible:
                    continue
                visible_groups += 1
                label = wx.StaticText(self.book_scroll, label=group.name)
                label_font = label.GetFont()
                label_font.SetWeight(wx.FONTWEIGHT_BOLD)
                label.SetFont(label_font)
                label.SetForegroundColour(wx.Colour(group.color))
                self.book_sizer.Add(label, 0, wx.LEFT | wx.TOP | wx.BOTTOM, 4)

                grid = wx.GridSizer(cols=BOOK_COLUMNS, vgap=4, hgap=4)
                for book in visible:
                    button = wx.ToggleButton(
                        self.book_scroll,
                        label=f"{book.abbr}\n{book.name}",
                        size=(92, 44),
                    )
                    button.SetBackgroundColour(wx.Colour(group.color))
                    button.SetForegroundColour(wx.Colour("#202020"))
                    button.SetToolTip(f"{book.name} ({book.abbr})")
                    button.Bind(
                        wx.EVT_TOGGLEBUTTON,
                        lambda _event, value=book: self._on_book_clicked(value),
                    )
                    grid.Add(button, 0, wx.EXPAND)
                    self._book_buttons[book.number] = button
                self.book_sizer.Add(grid, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 4)

            if not visible_groups:
                empty = wx.StaticText(
                    self.book_scroll,
                    label="No hay libros que coincidan con el filtro.",
                )
                empty.SetForegroundColour(
                    wx.SystemSettings.GetColour(wx.SYS_COLOUR_GRAYTEXT)
                )
                self.book_sizer.Add(empty, 0, wx.ALL, 8)
            self._sync_book_toggles()
            self.book_scroll.Layout()
            self.book_scroll.FitInside()
        finally:
            self.book_scroll.Thaw()

    def _sync_book_toggles(self) -> None:
        selected = self._selected_book.number if self._selected_book else None
        for number, button in self._book_buttons.items():
            button.SetValue(number == selected)

    def _on_book_clicked(self, book: BibleBook) -> None:
        self._select_book(book)

    def _select_book(self, book: BibleBook) -> None:
        self._selected_book = book
        self._sync_book_toggles()
        self._render_chapters(book)

    def _render_chapters(self, book: BibleBook) -> None:
        self.chapter_scroll.Freeze()
        try:
            self.chapter_sizer.Clear()
            self.chapter_scroll.DestroyChildren()
            self._chapter_buttons.clear()
            if self.version is None:
                return
            count = self.version.chapter_count(book.number)
            grid = wx.GridSizer(cols=CHAPTER_COLUMNS, vgap=4, hgap=4)
            for chapter in range(1, count + 1):
                button = wx.ToggleButton(
                    self.chapter_scroll,
                    label=str(chapter),
                    size=(38, 28),
                )
                button.Bind(
                    wx.EVT_TOGGLEBUTTON,
                    lambda _event, value=chapter: self._on_chapter_clicked(
                        book,
                        value,
                    ),
                )
                grid.Add(button, 0)
                self._chapter_buttons[chapter] = button
            self.chapter_sizer.Add(grid, 0, wx.ALL, 4)
            self.chapter_scroll.Layout()
            self.chapter_scroll.FitInside()
        finally:
            self.chapter_scroll.Thaw()
        self._select_chapter(book, 1)

    def _on_chapter_clicked(self, book: BibleBook, chapter: int) -> None:
        self._select_chapter(book, chapter)

    def _select_chapter(self, book: BibleBook, chapter: int) -> None:
        self._selected_chapter = chapter
        for number, button in self._chapter_buttons.items():
            button.SetValue(number == chapter)
        self._render_verses(book, chapter)

    def _render_verses(self, book: BibleBook, chapter: int) -> None:
        if self.version is None:
            return
        try:
            verses = self.version.chapter_verses(book.number, chapter)
        except (KeyError, IndexError, ValueError) as exc:
            self.bible_status.SetLabel(f"No se pudo leer el capítulo: {exc}")
            self._verse_numbers = []
            self.verse_list.Clear()
            self.preview.SetValue("")
            return
        self._verse_numbers = [number for number, _ in verses]
        self.verse_list.Set(
            [f"{number}. {text}" for number, text in verses],
        )
        self.verse_label.SetLabel(f"{book.name} {chapter}")
        if self._verse_numbers:
            self.verse_list.SetSelection(0)
        self._update_preview()

    # ---- Lectura y proyección -----------------------

    def _verse_value(self) -> int:
        selection = self.verse_list.GetSelection()
        if selection != wx.NOT_FOUND and selection < len(self._verse_numbers):
            return self._verse_numbers[selection]
        return self._verse_numbers[0] if self._verse_numbers else 1

    def _on_verse_selected(self, _event: wx.CommandEvent) -> None:
        self._update_preview()

    def _update_preview(self) -> None:
        book = self._selected_book
        if book is None or self.version is None or not self._verse_numbers:
            self.preview.SetValue("")
            return
        chapter = self._selected_chapter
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
        book = self._selected_book
        if book is None or self.version is None:
            return
        chapter = self._selected_chapter
        verse = self._verse_value()
        reference = self.version.reference(book.number, chapter, verse)
        text = self.version.verse(book.number, chapter, verse)
        self.ctx.show_text(
            reference,
            text,
            subtitle=self.version.meta.name,
            background=self.ctx.default_background(),
        )

    def _project_chapter(self, _event: wx.CommandEvent) -> None:
        book = self._selected_book
        if book is None or self.version is None:
            return
        chapter = self._selected_chapter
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
        self.ctx.show_text(
            reference,
            text,
            subtitle=self.version.meta.name,
            background=self.ctx.default_background(),
        )

    def _save_verse(self, _event: wx.CommandEvent) -> None:
        book = self._selected_book
        if book is None or self.version is None:
            return
        chapter = self._selected_chapter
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
        self.ctx.show_status(f"Guardado: {reference}")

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
        self.ctx.show_text(
            item.title,
            item.body,
            kind=ItemKind.TEXT,
            background=self.ctx.default_background(),
        )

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
            self.ctx.show_status("El título y el contenido son obligatorios")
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
        self.ctx.show_status(f"Agregado: {title}")
