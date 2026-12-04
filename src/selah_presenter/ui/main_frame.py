"""Ventana principal: pestañas a la izquierda, historial y transporte a la derecha."""

from __future__ import annotations

import logging
import queue
from pathlib import Path

import wx

from ..library import HymnLibrary
from ..paths import AppPaths
from ..playlist import (
    ItemKind,
    PlaylistError,
    PlaylistItem,
    PlaylistStore,
    hymn_item,
)
from ..tasks import TaskManager
from ..youtube import video_id_from_url
from .history_panel import HistoryPanel
from .hymns_tab import HymnsTab
from .playback import MediaKind, PlaybackController
from .projection import ProjectionFrame, StageMode
from .quotes_tab import QuotesTab
from .thumbnails import ThumbnailCache
from .videos_tab import VideosTab

HYMNS_PAGE = 0
QUOTES_PAGE = 1
VIDEOS_PAGE = 2

HISTORY_WIDTH = 380

logger = logging.getLogger(__name__)


class MainFrame(wx.Frame):
    def __init__(
        self,
        initial_targets: list[str] | None = None,
        *,
        instance_inbox: queue.SimpleQueue[dict] | None = None,
        paths: AppPaths | None = None,
    ) -> None:
        super().__init__(None, title="Selah Presenter", size=(1440, 860))
        self.SetMinSize((1120, 700))
        self._instance_inbox = instance_inbox or queue.SimpleQueue()
        self.paths = paths or AppPaths.discover()
        self.tasks = TaskManager(wx.CallAfter)

        self.library = HymnLibrary(
            self.paths.ext_xml_path,
            self.paths.letters_dir,
            self.paths.media_dir,
        )
        self.history = PlaylistStore(self.paths.history_path)
        self.thumbnails = ThumbnailCache(
            self.paths.thumbnails_dir,
            tasks=self.tasks,
        )
        self.controller = PlaybackController(self)
        self.projection: ProjectionFrame | None = None

        self.CreateStatusBar()

        self.splitter = wx.SplitterWindow(self, style=wx.SP_LIVE_UPDATE)
        self.splitter.SetMinimumPaneSize(320)

        self.notebook = wx.Notebook(self.splitter)
        self.hymns_tab = HymnsTab(self.notebook, self)
        self.quotes_tab = QuotesTab(self.notebook, self)
        self.videos_tab = VideosTab(self.notebook, self)
        self.notebook.AddPage(self.hymns_tab, " Himnos ")
        self.notebook.AddPage(self.quotes_tab, " Citas ")
        self.notebook.AddPage(self.videos_tab, " Videos ")

        self.history_panel = HistoryPanel(self.splitter, self)
        sash = max(680, self.GetClientSize().width - HISTORY_WIDTH)
        self.splitter.SplitVertically(self.notebook, self.history_panel, sash)
        self.splitter.SetSashGravity(0.0)

        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.splitter, 1, wx.EXPAND)
        self.SetSizer(sizer)

        self.Bind(wx.EVT_CHAR_HOOK, self._on_char_hook)
        self.Bind(wx.EVT_CLOSE, self._on_close)

        self._instance_timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self._drain_instance_inbox, self._instance_timer)
        self._instance_timer.Start(100)

        self.show_status("Listo")
        if not self.controller.available:
            self.show_status(
                f"mpv no disponible: {self.controller.audio.error or 'libmpv no encontrada'}"
            )

        warnings = [
            warning
            for warning in (
                self.history.load_warning,
                self.quotes_tab.store.load_warning,
                *self.quotes_tab.manager.load_warnings,
            )
            if warning
        ]
        if warnings:
            wx.CallAfter(self._show_startup_warnings, warnings)

        if initial_targets:
            wx.CallAfter(self.enqueue_targets, initial_targets)

    # ---- Servicios compartidos -----------------------

    def show_status(self, text: str) -> None:
        self.SetStatusText(text)

    def show_videos_page(self) -> None:
        if self.notebook.GetSelection() != VIDEOS_PAGE:
            self.notebook.SetSelection(VIDEOS_PAGE)

    def ensure_projection(self) -> ProjectionFrame:
        if self.projection is None:
            self.projection = ProjectionFrame(
                on_video_stopped=self.controller.on_projection_video_stopped,
                overlay_base=self.paths.cache_overlay_path,
            )
        return self.projection

    def is_projecting(self) -> bool:
        return self.projection is not None and self.projection.IsShown()

    def is_showing_slides(self) -> bool:
        """La proyección está mostrando diapositivas (y puede seguirlas)."""
        return (
            self.projection is not None
            and self.projection.IsShown()
            and self.projection.mode is StageMode.SLIDE
        )

    def project_slide(self, path: str) -> None:
        if self.controller.media is MediaKind.VIDEO:
            self.controller.stop()
        self.ensure_projection().show_slide(path)

    def project_text(self, title: str, body: str, *, background: str = "") -> None:
        # Un solo elemento activo: mostrar un texto corta el himno y el video.
        if self.controller.media is not MediaKind.NONE:
            self.controller.stop()
        self.ensure_projection().show_text(title, body, background=background or None)

    def hide_projection(self) -> None:
        if self.projection is not None:
            self.projection.clear()

    # ---- Historial y reproducción --------------------

    def record_item(self, item: PlaylistItem) -> None:
        try:
            self.history.add(item)
        except PlaylistError as exc:
            logger.error("No se pudo guardar el historial: %s", exc)
            self.show_status(f"No se pudo guardar el historial: {exc}")
        self.history_panel.refresh()

    def _show_startup_warnings(self, warnings: list[str]) -> None:
        message = "\n\n".join(dict.fromkeys(warnings))
        logger.warning("Advertencias al iniciar:\n%s", message)
        self.show_status("Se recuperaron datos; revisa el log")
        wx.MessageBox(
            message,
            "Datos recuperados",
            wx.OK | wx.ICON_WARNING,
            self,
        )

    def play_hymn(self, hymn, *, project: bool = False) -> None:
        self.record_item(hymn_item(hymn))
        self.hymns_tab.start_hymn(hymn, project=project)

    def play_video(
        self,
        target: str,
        *,
        project: bool,
        title: str,
        thumbnail: str = "",
        kind: ItemKind = ItemKind.YOUTUBE,
        duration: str = "",
    ) -> None:
        item = PlaylistItem(
            kind=kind,
            title=title or Path(target).name or target,
            ref=target,
            thumbnail=thumbnail,
            duration=duration,
        )
        self.record_item(item)
        self.videos_tab.start_video(target, project=project, title=item.title)

    def show_text(
        self,
        title: str,
        body: str,
        *,
        kind: ItemKind = ItemKind.VERSE,
        subtitle: str = "",
        background: str = "",
    ) -> None:
        self.record_item(
            PlaylistItem(
                kind=kind,
                title=title,
                body=body,
                subtitle=subtitle,
                background=background,
            )
        )
        self.project_text(title, body, background=background)

    def replay_item(self, item: PlaylistItem, *, project: bool) -> None:
        if item.kind is ItemKind.HYMN:
            hymn = self.library.by_num(item.ref)
            if hymn is None:
                self.show_status(f"No se encontró el himno {item.ref}")
                return
            self.play_hymn(hymn, project=project)
            return

        if item.kind in (ItemKind.VERSE, ItemKind.TEXT):
            self.show_text(
                item.title,
                item.body,
                kind=item.kind,
                subtitle=item.subtitle,
                background=item.background,
            )
            return

        if item.kind is ItemKind.VIDEO:
            path = Path(item.ref).expanduser()
            if not path.exists():
                self.show_status(f"No existe el archivo: {path}")
                return
            self.play_video(
                str(path),
                project=project,
                title=item.title,
                thumbnail=item.thumbnail,
                kind=ItemKind.VIDEO,
                duration=item.duration,
            )
            return

        self.play_video(
            item.ref,
            project=project,
            title=item.title,
            thumbnail=item.thumbnail,
            kind=ItemKind.YOUTUBE,
            duration=item.duration,
        )

    # ---- Instancia única ----------------------------

    def enqueue_targets(self, targets: list[str]) -> None:
        """Agrega archivos o URLs al historial (por «abrir con» o línea de comandos)."""
        added = 0
        for raw in targets:
            target = raw.strip()
            if not target:
                continue
            if target.startswith(("http://", "https://")):
                identifier = video_id_from_url(target)
                thumbnail = (
                    f"https://i.ytimg.com/vi/{identifier}/mqdefault.jpg"
                    if identifier
                    else ""
                )
                self.record_item(
                    PlaylistItem(
                        kind=ItemKind.YOUTUBE,
                        title=target,
                        ref=target,
                        thumbnail=thumbnail,
                    )
                )
                added += 1
                continue

            path = Path(target).expanduser()
            if not path.exists():
                self.show_status(f"No existe: {path}")
                continue
            if path.suffix.lower() == ".json":
                try:
                    count = self.history.load_from(path)
                except PlaylistError as exc:
                    self.show_status(str(exc))
                    continue
                self.history_panel.refresh()
                self.show_status(f"Lista cargada: {path.name} ({count} elementos)")
                added += count
                continue

            self.record_item(
                PlaylistItem(
                    kind=ItemKind.VIDEO,
                    title=path.stem,
                    ref=str(path.resolve()),
                    subtitle=str(path.parent),
                )
            )
            added += 1

        if added:
            self.show_status(f"{added} elemento(s) agregados a la lista")
            self.Raise()

    def _drain_instance_inbox(self, _event: wx.TimerEvent) -> None:
        while True:
            try:
                payload = self._instance_inbox.get_nowait()
            except queue.Empty:
                return
            self._apply_instance_message(payload)

    def _apply_instance_message(self, payload: dict) -> None:
        action = str(payload.get("action", ""))
        if action == "enqueue":
            targets = payload.get("targets") or []
            if isinstance(targets, list):
                self.enqueue_targets([str(target) for target in targets])
            return
        if action == "activate":
            self.Iconize(False)
            self.Show()
            self.Raise()

    # ---- Eventos ------------------------------------

    def _on_char_hook(self, event: wx.KeyEvent) -> None:
        if self.notebook.GetSelection() == HYMNS_PAGE:
            self.hymns_tab.on_key(event)
            return
        event.Skip()

    def _on_close(self, _event: wx.CloseEvent) -> None:
        self._instance_timer.Stop()
        self.tasks.close()
        self.controller.close()
        self.quotes_tab.close()
        if self.projection is not None:
            self.projection.destroy()
            self.projection = None
        self.Destroy()
