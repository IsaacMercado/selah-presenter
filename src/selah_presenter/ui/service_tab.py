"""Plan de servicio: orden manual, duplicados y notas por entrada."""

from __future__ import annotations

import logging
from pathlib import Path

import wx

from ..errors import AppError
from ..playlist import PlaylistItem
from .contexts import ServiceContext

PLAN_WILDCARD = "Plan de servicio (*.json)|*.json|Todos los archivos (*.*)|*.*"

logger = logging.getLogger(__name__)


class ServiceTab(wx.Panel):
    def __init__(self, parent: wx.Window, context: ServiceContext) -> None:
        super().__init__(parent)
        self.ctx = context
        self.plan = context.plan
        self._selected = -1
        self._build()
        self.refresh()

    # ---- Interfaz -----------------------------------

    def _build(self) -> None:
        title = wx.StaticText(self, label="Plan de servicio")
        font = title.GetFont()
        font.SetWeight(wx.FONTWEIGHT_BOLD)
        font.SetPointSize(font.GetPointSize() + 2)
        title.SetFont(font)
        self.count_label = wx.StaticText(self, label="")
        self.count_label.SetForegroundColour(
            wx.SystemSettings.GetColour(wx.SYS_COLOUR_GRAYTEXT)
        )

        header = wx.BoxSizer(wx.HORIZONTAL)
        header.Add(title, 0, wx.ALIGN_CENTER_VERTICAL)
        header.AddStretchSpacer(1)
        header.Add(self.count_label, 0, wx.ALIGN_CENTER_VERTICAL)

        self.list = wx.ListCtrl(
            self,
            style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.BORDER_SIMPLE,
        )
        for index, (label, width) in enumerate(
            [
                ("#", 44),
                ("Tipo", 100),
                ("Título", 380),
                ("Nota", 300),
            ]
        ):
            self.list.InsertColumn(index, label, width=width)
        self.list.Bind(wx.EVT_LIST_ITEM_SELECTED, self._on_selection)
        self.list.Bind(wx.EVT_LIST_ITEM_DESELECTED, self._on_selection)
        self.list.Bind(wx.EVT_LIST_ITEM_ACTIVATED, self._on_project)

        self.up_btn = wx.Button(self, label="Subir")
        self.up_btn.Bind(wx.EVT_BUTTON, self._on_up)
        self.down_btn = wx.Button(self, label="Bajar")
        self.down_btn.Bind(wx.EVT_BUTTON, self._on_down)
        self.duplicate_btn = wx.Button(self, label="Duplicar")
        self.duplicate_btn.Bind(wx.EVT_BUTTON, self._on_duplicate)
        self.note_btn = wx.Button(self, label="Nota…")
        self.note_btn.Bind(wx.EVT_BUTTON, self._on_note)
        self.remove_btn = wx.Button(self, label="Eliminar")
        self.remove_btn.Bind(wx.EVT_BUTTON, self._on_remove)
        self.clear_btn = wx.Button(self, label="Limpiar")
        self.clear_btn.Bind(wx.EVT_BUTTON, self._on_clear)

        order = wx.BoxSizer(wx.HORIZONTAL)
        for button in (
            self.up_btn,
            self.down_btn,
            self.duplicate_btn,
            self.note_btn,
            self.remove_btn,
            self.clear_btn,
        ):
            order.Add(button, 0, wx.RIGHT, 6)

        self.project_btn = wx.Button(self, label="Proyectar")
        self.project_btn.Bind(wx.EVT_BUTTON, self._on_project)
        self.play_btn = wx.Button(self, label="Reproducir")
        self.play_btn.Bind(wx.EVT_BUTTON, self._on_play)
        self.open_btn = wx.Button(self, label="Abrir…")
        self.open_btn.Bind(wx.EVT_BUTTON, self._on_open)
        self.save_btn = wx.Button(self, label="Guardar…")
        self.save_btn.Bind(wx.EVT_BUTTON, self._on_save)

        actions = wx.BoxSizer(wx.HORIZONTAL)
        for button in (
            self.project_btn,
            self.play_btn,
            self.open_btn,
            self.save_btn,
        ):
            actions.Add(button, 0, wx.RIGHT, 6)

        hint = wx.StaticText(
            self,
            label=(
                "Añade elementos desde el historial. El orden y los duplicados "
                "se conservan al guardar."
            ),
        )
        hint.SetForegroundColour(wx.SystemSettings.GetColour(wx.SYS_COLOUR_GRAYTEXT))
        hint.Wrap(720)

        root = wx.BoxSizer(wx.VERTICAL)
        root.Add(header, 0, wx.EXPAND | wx.ALL, 10)
        root.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        root.Add(order, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 10)
        root.Add(actions, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 10)
        root.Add(hint, 0, wx.ALL, 10)
        self.SetSizer(root)

    # ---- Actualización ------------------------------

    def refresh(self) -> None:
        selected = self._selected
        self.list.DeleteAllItems()
        for index, entry in enumerate(self.plan):
            self.list.InsertItem(index, str(index + 1))
            self.list.SetItem(index, 1, entry.item.kind_label)
            self.list.SetItem(index, 2, entry.item.title)
            self.list.SetItem(index, 3, entry.note.replace("\n", " "))

        if self.plan:
            self.list.Select(max(0, min(selected, len(self.plan) - 1)))
        else:
            self._selected = -1
        count = len(self.plan)
        self.count_label.SetLabel(f"{count} elemento{'s' if count != 1 else ''}")
        self._update_buttons()

    def add_item(self, item: PlaylistItem) -> None:
        try:
            self.plan.add(item)
        except AppError as exc:
            logger.error("No se pudo agregar al plan: %s", exc)
            self.ctx.show_status(f"No se pudo agregar al plan: {exc}")
            return
        self._selected = len(self.plan) - 1
        self.refresh()
        self.ctx.show_status(f"Agregado al servicio: {item.title}")

    # ---- Orden y notas ------------------------------

    def _selected_index(self) -> int:
        index = self.list.GetFirstSelected()
        return index if index != wx.NOT_FOUND else -1

    def _on_selection(self, _event: wx.ListEvent) -> None:
        self._selected = self._selected_index()
        self._update_buttons()

    def _update_buttons(self) -> None:
        index = self._selected_index()
        has_selection = 0 <= index < len(self.plan)
        self.up_btn.Enable(has_selection and index > 0)
        self.down_btn.Enable(has_selection and index < len(self.plan) - 1)
        self.duplicate_btn.Enable(has_selection)
        self.note_btn.Enable(has_selection)
        self.remove_btn.Enable(has_selection)
        self.project_btn.Enable(has_selection)
        self.play_btn.Enable(has_selection)
        self.clear_btn.Enable(bool(self.plan))
        self.save_btn.Enable(bool(self.plan))

    def _on_up(self, _event: wx.CommandEvent) -> None:
        index = self._selected_index()
        if index > 0:
            self.plan.move(index, index - 1)
            self._selected = index - 1
            self.refresh()

    def _on_down(self, _event: wx.CommandEvent) -> None:
        index = self._selected_index()
        if 0 <= index < len(self.plan) - 1:
            self.plan.move(index, index + 1)
            self._selected = index + 1
            self.refresh()

    def _on_duplicate(self, _event: wx.CommandEvent) -> None:
        index = self._selected_index()
        try:
            new_index = self.plan.duplicate_at(index)
        except AppError as exc:
            self.ctx.show_status(str(exc))
            return
        if new_index is not None:
            self._selected = new_index
            self.refresh()

    def _on_note(self, _event: wx.CommandEvent) -> None:
        index = self._selected_index()
        if not 0 <= index < len(self.plan):
            return
        entry = self.plan[index]
        dialog = wx.TextEntryDialog(
            self,
            f"Nota para «{entry.item.title}»:",
            "Nota del servicio",
            value=entry.note,
        )
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            note = dialog.GetValue()
        finally:
            dialog.Destroy()
        try:
            self.plan.set_note(index, note)
        except AppError as exc:
            self.ctx.show_status(str(exc))
            return
        self.refresh()

    def _on_remove(self, _event: wx.CommandEvent) -> None:
        index = self._selected_index()
        try:
            removed = self.plan.remove_at(index)
        except AppError as exc:
            self.ctx.show_status(str(exc))
            return
        if removed is not None:
            self._selected = min(index, len(self.plan) - 1)
            self.refresh()
            self.ctx.show_status(f"Quitado del servicio: {removed.item.title}")

    def _on_clear(self, _event: wx.CommandEvent) -> None:
        if not self.plan:
            return
        answer = wx.MessageBox(
            "¿Vaciar todo el plan de servicio?",
            "Limpiar plan",
            wx.YES_NO | wx.ICON_QUESTION,
            self,
        )
        if answer != wx.YES:
            return
        try:
            self.plan.clear()
        except AppError as exc:
            self.ctx.show_status(str(exc))
            return
        self._selected = -1
        self.refresh()
        self.ctx.show_status("Plan de servicio vaciado")

    # ---- Reproducción -------------------------------

    def _replay(self, *, project: bool) -> None:
        index = self._selected_index()
        if not 0 <= index < len(self.plan):
            return
        self.ctx.replay_item(self.plan[index].item, project=project)

    def _on_project(self, _event: wx.CommandEvent | wx.ListEvent) -> None:
        self._replay(project=True)

    def _on_play(self, _event: wx.CommandEvent) -> None:
        self._replay(project=False)

    # ---- Archivos -----------------------------------

    def _on_open(self, _event: wx.CommandEvent) -> None:
        dialog = wx.FileDialog(
            self,
            "Abrir plan de servicio",
            defaultDir=str(self.ctx.user_data_dir),
            wildcard=PLAN_WILDCARD,
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
        )
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            path = Path(dialog.GetPath())
        finally:
            dialog.Destroy()
        try:
            count = self.plan.load(path)
        except AppError as exc:
            logger.error("No se pudo cargar el plan: %s", exc)
            wx.MessageBox(str(exc), "No se pudo cargar", wx.OK | wx.ICON_ERROR, self)
            return
        self._selected = 0 if count else -1
        self.refresh()
        self.ctx.show_status(f"Plan cargado: {path.name} ({count} elementos)")

    def _on_save(self, _event: wx.CommandEvent) -> None:
        default = (
            self.plan.path
            if self.plan.path is not None
            else self.ctx.user_data_dir / "servicio.json"
        )
        dialog = wx.FileDialog(
            self,
            "Guardar plan de servicio",
            defaultDir=str(default.parent),
            defaultFile=default.name,
            wildcard=PLAN_WILDCARD,
            style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT,
        )
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            path = Path(dialog.GetPath())
        finally:
            dialog.Destroy()
        try:
            self.plan.save(path)
        except AppError as exc:
            logger.error("No se pudo guardar el plan: %s", exc)
            wx.MessageBox(str(exc), "No se pudo guardar", wx.OK | wx.ICON_ERROR, self)
            return
        self.ctx.show_status(f"Plan guardado: {path.name} ({len(self.plan)} elementos)")
