"""Panel derecho: historial de lo mostrado y controles de reproducción."""

from __future__ import annotations

import logging
from pathlib import Path

import wx

from ..playlist import ItemKind, PlaylistError, PlaylistItem
from .contexts import HistoryContext
from .history_diff import HistoryChangeKind, plan_history_change
from .media_row import MediaRow, RowAction
from .player_panel import PlayerPanel

LIST_WILDCARD = "Lista (*.json)|*.json|Todos los archivos (*.*)|*.*"
logger = logging.getLogger(__name__)


def _subtitle(item: PlaylistItem) -> str:
    parts = [item.kind_label]
    if item.subtitle and item.kind is not ItemKind.HYMN:
        parts.append(item.subtitle)
    if item.duration:
        parts.append(item.duration)
    if item.kind in (ItemKind.VERSE, ItemKind.TEXT) and item.body:
        parts.append(item.body.replace("\n", " ")[:70])
    return " · ".join(parts)


class HistoryPanel(wx.Panel):
    def __init__(self, parent: wx.Window, context: HistoryContext) -> None:
        super().__init__(parent)
        self.ctx = context
        self.store = context.history
        self._rows: list[MediaRow] = []
        self._separators: list[wx.Window] = []
        self._keys: list[str] = []
        self._empty: wx.StaticText | None = None
        self._build()
        self.refresh()

    # ---- Interfaz -----------------------------------

    def _build(self) -> None:
        self.SetMinSize((340, -1))

        self.title = wx.StaticText(self, label="Historial")
        title_font = self.title.GetFont()
        title_font.SetWeight(wx.FONTWEIGHT_BOLD)
        title_font.SetPointSize(title_font.GetPointSize() + 2)
        self.title.SetFont(title_font)

        self.count_label = wx.StaticText(self, label="")
        self.count_label.SetForegroundColour(
            wx.SystemSettings.GetColour(wx.SYS_COLOUR_GRAYTEXT)
        )

        header = wx.BoxSizer(wx.HORIZONTAL)
        header.Add(self.title, 0, wx.ALIGN_CENTER_VERTICAL)
        header.AddStretchSpacer(1)
        header.Add(self.count_label, 0, wx.ALIGN_CENTER_VERTICAL)

        self.open_btn = wx.Button(self, label="Abrir", style=wx.BU_EXACTFIT)
        self.open_btn.SetToolTip("Cargar una lista guardada")
        self.open_btn.Bind(wx.EVT_BUTTON, self._on_load)
        self.save_btn = wx.Button(self, label="Guardar", style=wx.BU_EXACTFIT)
        self.save_btn.SetToolTip("Guardar el historial como lista")
        self.save_btn.Bind(wx.EVT_BUTTON, self._on_save)
        self.clear_btn = wx.Button(self, label="Limpiar", style=wx.BU_EXACTFIT)
        self.clear_btn.SetToolTip("Vaciar el historial")
        self.clear_btn.Bind(wx.EVT_BUTTON, self._on_clear)

        actions = wx.BoxSizer(wx.HORIZONTAL)
        for button in (self.open_btn, self.save_btn, self.clear_btn):
            actions.Add(button, 0, wx.RIGHT, 6)

        self.list_panel = wx.ScrolledWindow(self, style=wx.VSCROLL | wx.BORDER_NONE)
        self.list_panel.SetScrollRate(0, 12)
        self.list_panel.SetBackgroundColour(self.GetBackgroundColour())
        self.list_sizer = wx.BoxSizer(wx.VERTICAL)
        self.list_panel.SetSizer(self.list_sizer)

        self.player = PlayerPanel(self, self.ctx.controller)

        root = wx.BoxSizer(wx.VERTICAL)
        root.Add(header, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 10)
        root.Add(actions, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP | wx.BOTTOM, 10)
        root.Add(wx.StaticLine(self), 0, wx.EXPAND)
        root.Add(self.list_panel, 1, wx.EXPAND)
        root.Add(wx.StaticLine(self), 0, wx.EXPAND)
        root.Add(self.player, 0, wx.EXPAND)
        self.SetSizer(root)

    # ---- Historial ----------------------------------

    def refresh(self) -> None:
        """Reconstruye el panel completo; se usa al cargar o ante cambios raros."""
        self.list_sizer.Clear()
        self.list_panel.DestroyChildren()
        self._rows.clear()
        self._separators.clear()
        self._keys.clear()
        self._empty = None

        for item in self.store.items:
            row = self._build_row(item)
            separator = self._separator()
            self._rows.append(row)
            self._separators.append(separator)
            self._keys.append(item.key)
            self.list_sizer.Add(row, 0, wx.EXPAND | wx.RIGHT, 10)
            self.list_sizer.Add(separator, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)

        if not self.store.items:
            self._show_empty()
        self._finish_sync()

    def sync(self) -> None:
        """Aplica el cambio mínimo entre las filas visibles y el historial."""
        items = list(self.store.items)
        change = plan_history_change(
            self._keys,
            [item.key for item in items],
        )
        if change.kind is HistoryChangeKind.NONE:
            self._update_summary()
            return
        if change.kind is HistoryChangeKind.REMOVE:
            self._remove_row_at(change.index)
        elif change.kind is HistoryChangeKind.INSERT_FRONT:
            self._insert_row(0, items[0])
        elif change.kind is HistoryChangeKind.INSERT_FRONT_EVICT:
            self._insert_row(0, items[0])
            self._remove_row_at(len(self._keys) - 1)
        elif change.kind is HistoryChangeKind.MOVE_TO_FRONT:
            self._move_row_to_front(change.index)
        else:
            self.refresh()
            return
        self._finish_sync()

    def _finish_sync(self) -> None:
        self.list_panel.Layout()
        self.list_panel.FitInside()
        self._update_summary()

    def _update_summary(self) -> None:
        count = len(self.store.items)
        self.count_label.SetLabel(f"{count} elemento{'s' if count != 1 else ''}")
        self.save_btn.Enable(count > 0)
        self.clear_btn.Enable(count > 0)

    def _show_empty(self) -> None:
        if self._empty is not None:
            return
        empty = wx.StaticText(
            self.list_panel,
            label="Todavía no se mostró nada en pantalla.",
        )
        empty.SetForegroundColour(wx.SystemSettings.GetColour(wx.SYS_COLOUR_GRAYTEXT))
        self.list_sizer.Add(empty, 0, wx.ALL, 14)
        self._empty = empty

    def _hide_empty(self) -> None:
        if self._empty is None:
            return
        self.list_sizer.Detach(self._empty)
        self._empty.Destroy()
        self._empty = None

    def _separator(self) -> wx.Window:
        return wx.StaticLine(self.list_panel)

    def _insert_row(self, index: int, item: PlaylistItem) -> None:
        self._hide_empty()
        row = self._build_row(item)
        separator = self._separator()
        position = index * 2
        self.list_sizer.Insert(position, row, 0, wx.EXPAND | wx.RIGHT, 10)
        self.list_sizer.Insert(
            position + 1, separator, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8
        )
        self._rows.insert(index, row)
        self._separators.insert(index, separator)
        self._keys.insert(index, item.key)

    def _remove_row_at(self, index: int) -> None:
        if not 0 <= index < len(self._rows):
            return
        row = self._rows.pop(index)
        separator = self._separators.pop(index)
        self._keys.pop(index)
        self.list_sizer.Detach(row)
        self.list_sizer.Detach(separator)
        row.Destroy()
        separator.Destroy()
        if not self._rows:
            self._show_empty()

    def _move_row_to_front(self, index: int) -> None:
        if not 0 < index < len(self._rows):
            return
        row = self._rows.pop(index)
        separator = self._separators.pop(index)
        key = self._keys.pop(index)
        self.list_sizer.Detach(row)
        self.list_sizer.Detach(separator)
        self.list_sizer.Insert(0, row, 0, wx.EXPAND | wx.RIGHT, 10)
        self.list_sizer.Insert(1, separator, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        self._rows.insert(0, row)
        self._separators.insert(0, separator)
        self._keys.insert(0, key)

    def _build_row(self, item: PlaylistItem) -> MediaRow:
        # Los refrescos destruyen las filas: se difieren para no borrar el
        # botón que está despachando el evento.
        actions: list[RowAction] = [
            RowAction(
                "project",
                "Mostrar en pantalla y reproducir"
                if item.can_play
                else "Mostrar en pantalla",
                lambda: wx.CallAfter(self.ctx.replay_item, item, project=True),
            ),
            RowAction(
                "play",
                "Solo reproducir",
                lambda: wx.CallAfter(self.ctx.replay_item, item, project=False),
                enabled=item.can_play,
            ),
        ]
        if self.ctx.add_to_service is not None:
            actions.append(
                RowAction(
                    "add",
                    "Añadir al plan de servicio",
                    lambda: wx.CallAfter(self.ctx.add_to_service, item),
                )
            )
        actions.append(
            RowAction(
                "trash",
                "Eliminar del historial",
                lambda: wx.CallAfter(self._remove, item),
            )
        )
        row = MediaRow(
            self.list_panel,
            title=item.title,
            subtitle=_subtitle(item),
            actions=tuple(actions),
            on_activate=lambda: wx.CallAfter(
                self.ctx.replay_item, item, project=not item.can_play
            ),
            background=self.list_panel.GetBackgroundColour(),
            placeholder_icon="video" if item.can_play else "text",
        )
        if item.thumbnail:
            bitmap = self.ctx.thumbnails.request(
                item.thumbnail,
                lambda loaded, row=row: self._thumbnail_ready(row, loaded),
            )
            if bitmap is not None:
                row.set_thumbnail(bitmap)
        return row

    def _thumbnail_ready(self, row: MediaRow, bitmap: wx.Bitmap | None) -> None:
        if bitmap is None or row not in self._rows:
            return
        try:
            if row.IsBeingDeleted():
                return
        except RuntimeError:
            return
        row.set_thumbnail(bitmap)

    def _remove(self, item: PlaylistItem) -> None:
        try:
            removed = self.store.remove(item)
        except PlaylistError as exc:
            logger.error("No se pudo actualizar el historial: %s", exc)
            wx.MessageBox(
                str(exc),
                "No se pudo actualizar el historial",
                wx.OK | wx.ICON_ERROR,
                self,
            )
            return
        if removed:
            self.sync()
            self.ctx.show_status(f"Quitado del historial: {item.title}")

    # ---- Archivos -----------------------------------

    def _on_save(self, _event: wx.CommandEvent) -> None:
        dialog = wx.FileDialog(
            self,
            "Guardar lista",
            defaultDir=str(self.ctx.user_data_dir),
            defaultFile="lista.json",
            wildcard=LIST_WILDCARD,
            style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT,
        )
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            path = Path(dialog.GetPath())
        finally:
            dialog.Destroy()

        try:
            self.store.save(path)
        except PlaylistError as exc:
            wx.MessageBox(str(exc), "No se pudo guardar", wx.OK | wx.ICON_ERROR, self)
            return
        self.ctx.show_status(f"Lista guardada: {path.name}")

    def _on_load(self, _event: wx.CommandEvent) -> None:
        dialog = wx.FileDialog(
            self,
            "Cargar lista",
            defaultDir=str(self.ctx.user_data_dir),
            wildcard=LIST_WILDCARD,
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
        )
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            path = Path(dialog.GetPath())
        finally:
            dialog.Destroy()

        try:
            count = self.store.load_from(path)
        except PlaylistError as exc:
            wx.MessageBox(str(exc), "No se pudo cargar", wx.OK | wx.ICON_ERROR, self)
            return
        self.refresh()
        self.ctx.show_status(f"Lista cargada: {path.name} ({count} elementos)")

    def _on_clear(self, _event: wx.CommandEvent) -> None:
        if not self.store.items:
            return
        answer = wx.MessageBox(
            "¿Vaciar todo el historial?",
            "Limpiar historial",
            wx.YES_NO | wx.ICON_QUESTION,
            self,
        )
        if answer != wx.YES:
            return
        try:
            self.store.clear()
        except PlaylistError as exc:
            logger.error("No se pudo limpiar el historial: %s", exc)
            wx.MessageBox(
                str(exc),
                "No se pudo limpiar el historial",
                wx.OK | wx.ICON_ERROR,
                self,
            )
            return
        self.refresh()
        self.ctx.show_status("Historial vaciado")
