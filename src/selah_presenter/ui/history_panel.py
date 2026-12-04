"""Panel derecho: historial de lo mostrado y controles de reproducción."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

import wx

from ..playlist import ItemKind, PlaylistError, PlaylistItem
from .media_row import MediaRow, RowAction
from .player_panel import PlayerPanel

if TYPE_CHECKING:
    from .main_frame import MainFrame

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
    def __init__(self, parent: wx.Window, app: MainFrame) -> None:
        super().__init__(parent)
        self.app = app
        self.store = app.history
        self._rows: list[MediaRow] = []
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

        self.player = PlayerPanel(self, self.app.controller)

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
        self.list_sizer.Clear()
        self.list_panel.DestroyChildren()
        self._rows.clear()

        if not self.store.items:
            empty = wx.StaticText(
                self.list_panel,
                label="Todavía no se mostró nada en pantalla.",
            )
            empty.SetForegroundColour(
                wx.SystemSettings.GetColour(wx.SYS_COLOUR_GRAYTEXT)
            )
            self.list_sizer.Add(empty, 0, wx.ALL, 14)
        else:
            for item in self.store.items:
                row = self._build_row(item)
                self._rows.append(row)
                self.list_sizer.Add(row, 0, wx.EXPAND | wx.RIGHT, 10)
                self.list_sizer.Add(
                    wx.StaticLine(self.list_panel), 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8
                )

        self.list_panel.Layout()
        self.list_panel.FitInside()
        count = len(self.store.items)
        self.count_label.SetLabel(f"{count} elemento{'s' if count != 1 else ''}")
        self.save_btn.Enable(count > 0)
        self.clear_btn.Enable(count > 0)

    def _build_row(self, item: PlaylistItem) -> MediaRow:
        # Los refrescos destruyen las filas: se difieren para no borrar el
        # botón que está despachando el evento.
        actions = (
            RowAction(
                "project",
                "Mostrar en pantalla y reproducir"
                if item.can_play
                else "Mostrar en pantalla",
                lambda: wx.CallAfter(self.app.replay_item, item, project=True),
            ),
            RowAction(
                "play",
                "Solo reproducir",
                lambda: wx.CallAfter(self.app.replay_item, item, project=False),
                enabled=item.can_play,
            ),
            RowAction(
                "trash",
                "Eliminar del historial",
                lambda: wx.CallAfter(self._remove, item),
            ),
        )
        row = MediaRow(
            self.list_panel,
            title=item.title,
            subtitle=_subtitle(item),
            actions=actions,
            on_activate=lambda: wx.CallAfter(
                self.app.replay_item, item, project=not item.can_play
            ),
            background=self.list_panel.GetBackgroundColour(),
            placeholder_icon="video" if item.can_play else "text",
        )
        if item.thumbnail:
            bitmap = self.app.thumbnails.request(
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
            self.refresh()
            self.app.show_status(f"Quitado del historial: {item.title}")

    # ---- Archivos -----------------------------------

    def _on_save(self, _event: wx.CommandEvent) -> None:
        dialog = wx.FileDialog(
            self,
            "Guardar lista",
            defaultDir=str(self.app.paths.user_data_dir),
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
        self.app.show_status(f"Lista guardada: {path.name}")

    def _on_load(self, _event: wx.CommandEvent) -> None:
        dialog = wx.FileDialog(
            self,
            "Cargar lista",
            defaultDir=str(self.app.paths.user_data_dir),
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
        self.app.show_status(f"Lista cargada: {path.name} ({count} elementos)")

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
        self.app.show_status("Historial vaciado")
