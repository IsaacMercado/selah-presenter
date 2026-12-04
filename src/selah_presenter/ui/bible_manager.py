"""Diálogos para seleccionar, descargar e importar versiones de la Biblia."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

import wx

from ..bible import (
    BibleError,
    BibleFileConflictError,
    BibleManager,
    BibleVersion,
)
from ..mybible_registry import (
    CatalogBible,
    Registry,
    catalog_bible_path,
    download_catalog_bible,
    fetch_registry,
)
from ..tasks import CancellationToken, TaskHandle, TaskManager, TaskResult

logger = logging.getLogger(__name__)


class BibleManagerDialog(wx.Dialog):
    def __init__(
        self,
        parent: wx.Window,
        manager: BibleManager,
        tasks: TaskManager,
        on_change: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(
            parent,
            title="Gestionar biblias",
            size=(860, 520),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self.manager = manager
        self.tasks = tasks
        self.on_change = on_change
        self.versions: list[BibleVersion] = []
        self._build_ui()
        self._refresh()
        self.CentreOnParent()

    def _build_ui(self) -> None:
        root = wx.BoxSizer(wx.VERTICAL)

        self.list = wx.ListCtrl(self, style=wx.LC_REPORT | wx.LC_SINGLE_SEL)
        for index, (label, width) in enumerate(
            [
                ("Versión", 360),
                ("Abrev.", 110),
                ("Idioma", 80),
                ("Libros", 70),
                ("Fuente", 100),
            ]
        ):
            self.list.InsertColumn(index, label, width=width)
        self.list.Bind(wx.EVT_LIST_ITEM_SELECTED, self._on_selection)
        self.list.Bind(wx.EVT_LIST_ITEM_DESELECTED, self._on_selection)
        root.Add(self.list, 1, wx.EXPAND | wx.ALL, 10)

        buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.use_btn = wx.Button(self, label="Usar seleccionada")
        self.use_btn.Bind(wx.EVT_BUTTON, self._use_selected)
        self.download_btn = wx.Button(self, label="Descargar…")
        self.download_btn.Bind(wx.EVT_BUTTON, self._download)
        self.import_btn = wx.Button(self, label="Importar archivo…")
        self.import_btn.Bind(wx.EVT_BUTTON, self._import_file)
        self.delete_btn = wx.Button(self, label="Eliminar")
        self.delete_btn.Bind(wx.EVT_BUTTON, self._delete)
        close_btn = wx.Button(self, label="Cerrar")
        close_btn.Bind(wx.EVT_BUTTON, lambda _event: self.EndModal(wx.ID_OK))
        for button in (
            self.use_btn,
            self.download_btn,
            self.import_btn,
            self.delete_btn,
            close_btn,
        ):
            buttons.Add(button, 0, wx.RIGHT, 6)
        root.Add(buttons, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        self.status = wx.StaticText(self, label="")
        root.Add(self.status, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        self.SetSizer(root)
        self.Bind(wx.EVT_CLOSE, lambda _event: self.EndModal(wx.ID_OK))

    def _refresh(self) -> None:
        self.versions = self.manager.versions
        self.list.DeleteAllItems()
        for index, version in enumerate(self.versions):
            self.list.InsertItem(index, version.meta.name)
            self.list.SetItem(index, 1, version.meta.abbreviation)
            self.list.SetItem(index, 2, version.meta.language or "—")
            self.list.SetItem(index, 3, str(version.meta.book_count))
            self.list.SetItem(index, 4, version.meta.source)

        selected_id = self.manager.selected_id()
        selected_index = next(
            (
                index
                for index, version in enumerate(self.versions)
                if version.meta.id == selected_id
            ),
            0,
        )
        if self.versions:
            self.list.Select(selected_index)
            self.list.Focus(selected_index)
            self.list.SetItemState(
                selected_index,
                wx.LIST_STATE_SELECTED | wx.LIST_STATE_FOCUSED,
                wx.LIST_STATE_SELECTED | wx.LIST_STATE_FOCUSED,
            )
        self._update_buttons()

    def _selected_version(self) -> BibleVersion | None:
        index = self.list.GetFirstSelected()
        if index == wx.NOT_FOUND or index >= len(self.versions):
            return None
        return self.versions[index]

    def _on_selection(self, _event: wx.ListEvent) -> None:
        self._update_buttons()

    def _update_buttons(self) -> None:
        version = self._selected_version()
        self.use_btn.Enable(version is not None)
        self.delete_btn.Enable(version is not None and version.meta.source == "MyBible")

    def _use_selected(self, _event: wx.CommandEvent) -> None:
        version = self._selected_version()
        if version is None:
            return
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
            return
        self.status.SetLabel(f"Versión seleccionada: {version.meta.name}")
        self._refresh()
        self._notify()

    def _download(self, _event: wx.CommandEvent) -> None:
        dialog = BibleCatalogDialog(
            self,
            self.manager,
            self.tasks,
            on_installed=self._installed,
        )
        try:
            dialog.ShowModal()
        finally:
            dialog.Destroy()

    def _installed(self) -> None:
        self._refresh()
        self._notify()

    def _import_file(self, _event: wx.CommandEvent) -> None:
        dialog = wx.FileDialog(
            self,
            "Importar módulo MyBible",
            wildcard=(
                "Módulos MyBible (*.SQLite3;*.sqlite3)|*.SQLite3;*.sqlite3"
                "|Todos los archivos (*.*)|*.*"
            ),
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
        )
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            path = dialog.GetPath()
        finally:
            dialog.Destroy()

        try:
            version = self.manager.install_file(Path(path))
        except BibleFileConflictError as exc:
            answer = wx.MessageBox(
                f"{exc}. ¿Reemplazar el módulo existente?",
                "Módulo duplicado",
                wx.YES_NO | wx.ICON_QUESTION,
                self,
            )
            if answer != wx.YES:
                self.status.SetLabel("Importación cancelada")
                return
            try:
                version = self.manager.install_file(Path(path), overwrite=True)
            except (BibleError, OSError) as overwrite_error:
                logger.error(
                    "No se pudo reemplazar el módulo: %s",
                    overwrite_error,
                    exc_info=True,
                )
                wx.MessageBox(
                    f"No se pudo reemplazar el módulo:\n{overwrite_error}",
                    "Gestionar biblias",
                    wx.OK | wx.ICON_ERROR,
                    self,
                )
                return
        except (BibleError, OSError) as exc:
            logger.error("No se pudo importar el módulo", exc_info=True)
            wx.MessageBox(
                f"No se pudo importar el módulo:\n{exc}",
                "Gestionar biblias",
                wx.OK | wx.ICON_ERROR,
                self,
            )
            return

        try:
            self.manager.select(version.meta.id)
        except BibleError as exc:
            self.status.SetLabel(f"Instalada, pero no seleccionada: {exc}")
        else:
            self.status.SetLabel(f"Instalada: {version.meta.name}")
        self._refresh()
        self._notify()

    def _delete(self, _event: wx.CommandEvent) -> None:
        version = self._selected_version()
        if version is None:
            return
        if version.meta.source != "MyBible":
            wx.MessageBox(
                "La versión JSON local no se puede eliminar desde aquí.",
                "Gestionar biblias",
                wx.OK | wx.ICON_INFORMATION,
                self,
            )
            return
        if (
            wx.MessageBox(
                f"¿Eliminar la versión «{version.meta.name}»?",
                "Gestionar biblias",
                wx.YES_NO | wx.ICON_QUESTION,
                self,
            )
            != wx.YES
        ):
            return
        try:
            removed = self.manager.remove(version.meta.id)
        except BibleError as exc:
            logger.error("No se pudo eliminar la versión: %s", exc)
            wx.MessageBox(
                str(exc),
                "No se pudo eliminar la versión",
                wx.OK | wx.ICON_ERROR,
                self,
            )
            return
        if removed:
            self.status.SetLabel(f"Eliminada: {version.meta.name}")
            self._refresh()
            self._notify()

    def _notify(self) -> None:
        if self.on_change is not None:
            self.on_change()


class BibleCatalogDialog(wx.Dialog):
    def __init__(
        self,
        parent: wx.Window,
        manager: BibleManager,
        tasks: TaskManager,
        on_installed: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(
            parent,
            title="Catálogo de Biblias MyBible",
            size=(900, 620),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self.manager = manager
        self.tasks = tasks
        self.on_installed = on_installed
        self.registry: Registry | None = None
        self.bibles: list[CatalogBible] = []
        self.visible: list[CatalogBible] = []
        self._busy = False
        self._catalog_task: TaskHandle | None = None
        self._download_task: TaskHandle | None = None
        self._timer = wx.Timer(self)
        self._build_ui()
        self.Bind(wx.EVT_TIMER, self._on_timer, self._timer)
        self.Bind(wx.EVT_CLOSE, self._on_close)
        self.CentreOnParent()
        self._load_catalog()

    def _build_ui(self) -> None:
        root = wx.BoxSizer(wx.VERTICAL)

        search_row = wx.BoxSizer(wx.HORIZONTAL)
        self.search = wx.TextCtrl(self)
        self.search.SetHint("Filtrar por nombre o abreviatura…")
        self.search.Bind(wx.EVT_TEXT, self._on_search)
        self.refresh_btn = wx.Button(self, label="Actualizar catálogo")
        self.refresh_btn.Bind(wx.EVT_BUTTON, lambda _event: self._load_catalog())
        search_row.Add(self.search, 1, wx.ALIGN_CENTER_VERTICAL)
        search_row.Add(self.refresh_btn, 0, wx.LEFT, 8)
        root.Add(search_row, 0, wx.EXPAND | wx.ALL, 10)

        self.list = wx.ListCtrl(self, style=wx.LC_REPORT | wx.LC_SINGLE_SEL)
        for index, (label, width) in enumerate(
            [("Abrev.", 110), ("Versión", 620), ("Tamaño", 90)]
        ):
            self.list.InsertColumn(index, label, width=width)
        self.list.Bind(wx.EVT_LIST_ITEM_SELECTED, self._on_selection)
        self.list.Bind(wx.EVT_LIST_ITEM_DESELECTED, self._on_selection)
        self.list.Bind(wx.EVT_LIST_ITEM_ACTIVATED, lambda _event: self._download())
        root.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)

        self.gauge = wx.Gauge(self, range=100, style=wx.GA_HORIZONTAL)
        self.gauge.Hide()
        root.Add(self.gauge, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 10)

        self.status = wx.StaticText(self, label="")
        root.Add(self.status, 0, wx.ALL, 10)

        buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.download_btn = wx.Button(self, label="Descargar seleccionada")
        self.download_btn.Bind(wx.EVT_BUTTON, lambda _event: self._download())
        self.close_btn = wx.Button(self, label="Cerrar")
        self.close_btn.Bind(wx.EVT_BUTTON, lambda _event: self._request_close())
        buttons.Add(self.download_btn, 0, wx.RIGHT, 6)
        buttons.Add(self.close_btn, 0)
        root.Add(buttons, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        self.SetSizer(root)

    def _set_busy(self, busy: bool, label: str = "") -> None:
        self._busy = busy
        self.search.Enable(not busy)
        self.refresh_btn.Enable(not busy)
        self.list.Enable(not busy)
        self.download_btn.Enable(not busy and bool(self.visible))
        self.close_btn.Enable(not busy)
        if busy:
            self.gauge.Show()
            self.gauge.Pulse()
            self._timer.Start(100)
        else:
            self._timer.Stop()
            self.gauge.Hide()
        if label:
            self.status.SetLabel(label)
        self.Layout()

    def _load_catalog(self) -> None:
        if self._busy:
            return
        self.registry = None
        self.bibles = []
        self.visible = []
        self.list.DeleteAllItems()
        self._set_busy(True, "Descargando catálogo MyBible…")
        self._catalog_task = self.tasks.submit(
            "bible-catalog",
            self._catalog_worker,
            self._catalog_ready,
            name="bible-catalog",
        )
        if self._catalog_task is None:
            self._set_busy(False, "La aplicación se está cerrando")

    def _catalog_worker(self, token: CancellationToken) -> Registry:
        token.raise_if_cancelled()
        registry = fetch_registry()
        token.raise_if_cancelled()
        return registry

    def _alive(self) -> bool:
        try:
            return not self.IsBeingDeleted()
        except RuntimeError:
            return False

    def _catalog_ready(self, result: TaskResult[Registry]) -> None:
        if not self._alive():
            return
        self._set_busy(False)
        if result.error is not None:
            self.status.SetLabel(
                "No se pudo descargar el catálogo. Revisa la conexión."
            )
            return
        if not result.ok:
            return

        self.registry = result.value
        self.bibles = list(result.value.bibles) if result.value else []
        self._populate()
        self.status.SetLabel(f"{len(self.bibles)} biblias en español disponibles")

    def _on_search(self, _event: wx.CommandEvent) -> None:
        self._populate()

    def _populate(self) -> None:
        query = self.search.GetValue().strip().casefold()
        self.visible = [
            bible
            for bible in self.bibles
            if not query
            or query in bible.abbreviation.casefold()
            or query in bible.description.casefold()
        ]
        self.list.DeleteAllItems()
        for index, bible in enumerate(self.visible):
            self.list.InsertItem(index, bible.abbreviation)
            self.list.SetItem(index, 1, bible.description)
            self.list.SetItem(index, 2, bible.size)
        if self.visible:
            self.list.Select(0)
            self.list.Focus(0)
            self.list.SetItemState(
                0,
                wx.LIST_STATE_SELECTED | wx.LIST_STATE_FOCUSED,
                wx.LIST_STATE_SELECTED | wx.LIST_STATE_FOCUSED,
            )
        self._update_download_button()

    def _on_selection(self, _event: wx.ListEvent) -> None:
        self._update_download_button()

    def _update_download_button(self) -> None:
        self.download_btn.Enable(not self._busy and bool(self._selected()))

    def _selected(self) -> CatalogBible | None:
        index = self.list.GetFirstSelected()
        if index == wx.NOT_FOUND or index >= len(self.visible):
            return None
        return self.visible[index]

    def _download(self) -> None:
        bible = self._selected()
        if bible is None or self._busy:
            return
        try:
            destination = catalog_bible_path(bible, self.manager.bibles_dir)
        except ValueError as exc:
            self.status.SetLabel(str(exc))
            return

        overwrite = False
        if destination.exists():
            answer = wx.MessageBox(
                f"Ya existe {destination.name}. ¿Reemplazar el módulo?",
                "Módulo duplicado",
                wx.YES_NO | wx.ICON_QUESTION,
                self,
            )
            if answer != wx.YES:
                return
            overwrite = True

        if (
            wx.MessageBox(
                f"¿Descargar «{bible.description}» ({bible.size})?",
                "Catálogo MyBible",
                wx.YES_NO | wx.ICON_QUESTION,
                self,
            )
            != wx.YES
        ):
            return

        if overwrite:
            # En Windows no se puede reemplazar un SQLite con conexiones abiertas.
            self.manager.close()

        self._set_busy(True, f"Descargando {bible.abbreviation}…")
        self._download_task = self.tasks.submit(
            "bible-download",
            lambda token: self._download_worker(bible, overwrite, token),
            lambda result: self._download_done(bible, result),
            name="bible-download",
        )
        if self._download_task is None:
            self._set_busy(False, "La aplicación se está cerrando")

    def _download_worker(
        self,
        bible: CatalogBible,
        overwrite: bool,
        token: CancellationToken,
    ) -> Path:
        token.raise_if_cancelled()
        path = download_catalog_bible(
            bible,
            self.manager.bibles_dir,
            overwrite=overwrite,
        )
        token.raise_if_cancelled()
        return path

    def _download_done(self, bible: CatalogBible, result: TaskResult[Path]) -> None:
        # El manager pudo cerrarse antes de reemplazar un módulo; siempre se
        # reabre aunque el diálogo ya no exista.
        self.manager.refresh()
        if not self._alive():
            return
        self._set_busy(False)
        if result.error is not None:
            self.status.SetLabel(
                f"No se pudo descargar: {str(result.error).splitlines()[0]}"
            )
            wx.MessageBox(
                f"No se pudo descargar «{bible.description}»:\n{result.error}",
                "Catálogo MyBible",
                wx.OK | wx.ICON_ERROR,
                self,
            )
            if self.on_installed is not None:
                self.on_installed()
            return
        if result.value is None:
            return

        path = result.value
        try:
            self.manager.select(path.stem)
        except BibleError as exc:
            logger.error("Módulo instalado, pero no seleccionado: %s", exc)
            self.status.SetLabel(f"Instalada, pero no seleccionada: {exc}")
        else:
            self.status.SetLabel(f"Instalada: {bible.description}")
        if self.on_installed is not None:
            self.on_installed()

    def _on_close(self, _event: wx.CloseEvent) -> None:
        if self._busy:
            wx.MessageBox(
                "Hay una operación en curso. Espera a que termine antes de cerrar.",
                "Catálogo MyBible",
                wx.OK | wx.ICON_INFORMATION,
                self,
            )
            return
        self.EndModal(wx.ID_OK)

    def _request_close(self) -> None:
        if self._busy:
            wx.MessageBox(
                "Hay una operación en curso. Espera a que termine antes de cerrar.",
                "Catálogo MyBible",
                wx.OK | wx.ICON_INFORMATION,
                self,
            )
            return
        self.EndModal(wx.ID_OK)

    def _on_timer(self, _event: wx.TimerEvent) -> None:
        self.gauge.Pulse()
