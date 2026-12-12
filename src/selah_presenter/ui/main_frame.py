"""Ventana principal: pestañas a la izquierda, historial y transporte a la derecha."""

from __future__ import annotations

import logging
import queue

import wx

from ..app_controller import AppController
from ..backgrounds.settings import BackgroundSettings
from ..errors import AppError
from ..library import HymnLibrary
from ..paths import AppPaths
from ..playlist import HistoryStore
from ..service_plan import ServicePlan
from ..tasks import TaskManager
from ..text_style import TextStyleStore
from .contexts import (
    HistoryContext,
    HymnsContext,
    LyricsContext,
    QuotesContext,
    ServiceContext,
    VideosContext,
)
from .history_panel import HistoryPanel
from .hymns_tab import HymnsTab
from .lyrics_tab import LyricsTab
from .playback_wx import create_playback_controller
from .projection import ProjectionFrame, StageMode
from .quotes_tab import QuotesTab
from .service_tab import ServiceTab
from .thumbnails import ThumbnailCache
from .videos_tab import VideosTab

HYMNS_PAGE = 0
QUOTES_PAGE = 1
VIDEOS_PAGE = 2
LYRICS_PAGE = 4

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
        self.history = HistoryStore(self.paths.history_path)
        self.thumbnails = ThumbnailCache(
            self.paths.thumbnails_dir,
            tasks=self.tasks,
        )
        self.controller = create_playback_controller(self, self)
        self.projection: ProjectionFrame | None = None
        self.text_style_store = TextStyleStore(
            self.paths.config_dir / "text_style.json"
        )
        self.text_style_warning: str | None = None
        self._prepare_text_style()
        self.app_controller = self._build_app_controller()

        self.CreateStatusBar()
        self.service_plan = ServicePlan()
        self.service_plan_warning: str | None = None
        self._prepare_service_plan()
        self.background_settings = BackgroundSettings(
            self.paths.config_dir / "background_settings.json"
        )
        self.background_settings_warning: str | None = None
        self._prepare_background_settings()

        self.splitter = wx.SplitterWindow(self, style=wx.SP_LIVE_UPDATE)
        self.splitter.SetMinimumPaneSize(320)

        self.notebook = wx.Notebook(self.splitter)
        self.hymns_tab = HymnsTab(
            self.notebook,
            HymnsContext(
                library=self.library,
                controller=self.controller,
                app=self.app_controller,
                show_status=self.show_status,
                set_title=self.SetTitle,
                is_showing_slides=self.is_showing_slides,
                default_background=lambda: self.background_settings.current,
            ),
        )
        self.quotes_tab = QuotesTab(
            self.notebook,
            QuotesContext(
                paths=self.paths,
                tasks=self.tasks,
                app=self.app_controller,
                show_status=self.show_status,
                default_background=lambda: self.background_settings.current,
            ),
        )
        self.videos_tab = VideosTab(
            self.notebook,
            VideosContext(
                controller=self.controller,
                tasks=self.tasks,
                thumbnails=self.thumbnails,
                app=self.app_controller,
                show_status=self.show_status,
            ),
        )
        self.service_tab = ServiceTab(
            self.notebook,
            ServiceContext(
                plan=self.service_plan,
                app=self.app_controller,
                show_status=self.show_status,
                user_data_dir=self.paths.user_data_dir,
            ),
        )
        self.lyrics_tab = LyricsTab(
            self.notebook,
            LyricsContext(
                backgrounds_dir=self.paths.backgrounds_dir,
                legacy_backgrounds_dir=self.paths.legacy_data_dir / "backgrounds",
                cache_dir=self.paths.cache_dir,
                background_settings=self.background_settings,
                text_style_store=self.text_style_store,
                app=self.app_controller,
                tasks=self.tasks,
                show_status=self.show_status,
            ),
        )
        self.notebook.AddPage(self.hymns_tab, " Himnos ")
        self.notebook.AddPage(self.quotes_tab, " Citas ")
        self.notebook.AddPage(self.videos_tab, " Videos ")
        self.notebook.AddPage(self.service_tab, " Servicio ")
        self.notebook.AddPage(self.lyrics_tab, " Letras ")

        self.history_panel = HistoryPanel(
            self.splitter,
            HistoryContext(
                history=self.history,
                controller=self.controller,
                thumbnails=self.thumbnails,
                app=self.app_controller,
                show_status=self.show_status,
                user_data_dir=self.paths.user_data_dir,
                add_to_service=self.service_tab.add_item,
            ),
        )
        sash = max(680, self.GetClientSize().width - HISTORY_WIDTH)
        self.splitter.SplitVertically(self.notebook, self.history_panel, sash)
        self.splitter.SetSashGravity(0.0)

        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.splitter, 1, wx.EXPAND)
        self.SetSizer(sizer)

        self.Bind(wx.EVT_CHAR_HOOK, self._on_char_hook)
        self.Bind(wx.EVT_CLOSE, self._on_close)
        self.notebook.Bind(wx.EVT_NOTEBOOK_PAGE_CHANGED, self._on_page_changed)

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
                self.service_plan_warning,
                self.background_settings_warning,
                self.text_style_warning,
                self.quotes_tab.store.load_warning,
                *self.quotes_tab.manager.load_warnings,
            )
            if warning
        ]
        if warnings:
            wx.CallAfter(self._show_startup_warnings, warnings)

        if initial_targets:
            wx.CallAfter(self.app_controller.enqueue_targets, initial_targets)

    def _build_app_controller(self) -> AppController:
        return AppController(
            library=self.library,
            history=self.history,
            transport=self.controller,
            ensure_projection=self.ensure_projection,
            start_hymn=lambda hymn, project: self.hymns_tab.start_hymn(
                hymn,
                project=project,
            ),
            start_video=lambda target, project, title: self.videos_tab.start_video(
                target,
                project=project,
                title=title,
            ),
            on_history_changed=lambda: self.history_panel.sync(),
            on_status=self.show_status,
            on_activate=self.Raise,
            default_style=lambda: self.text_style_store.current,
        )

    def _prepare_service_plan(self) -> None:
        default = self.paths.user_data_dir / "servicio.json"
        if not default.exists():
            self.service_plan.path = default
            return
        try:
            self.service_plan.load(default)
        except AppError as exc:
            self.service_plan_warning = f"No se pudo leer el plan de servicio: {exc}"
            logger.error(self.service_plan_warning)

    def _prepare_background_settings(self) -> None:
        try:
            self.background_settings.load()
        except AppError as exc:
            self.background_settings_warning = (
                f"No se pudo leer la preferencia de fondo: {exc}"
            )
            logger.error(self.background_settings_warning)

    def _prepare_text_style(self) -> None:
        try:
            self.text_style_store.load()
        except AppError as exc:
            self.text_style_warning = f"No se pudo leer el estilo de texto: {exc}"
            logger.error(self.text_style_warning)

    # ---- Servicios compartidos -----------------------

    def show_status(self, text: str) -> None:
        self.SetStatusText(text)

    def show_videos_page(self) -> None:
        if self.notebook.GetSelection() != VIDEOS_PAGE:
            self.notebook.SetSelection(VIDEOS_PAGE)

    def embedded_wid(self) -> int | None:
        return self.videos_tab.embedded_wid()

    def ensure_projection(self) -> ProjectionFrame:
        if self.projection is None:
            self.projection = ProjectionFrame(
                on_video_stopped=self.controller.on_projection_video_stopped,
                overlay_base=self.paths.cache_overlay_path,
            )
        return self.projection

    def is_showing_slides(self) -> bool:
        """La proyección está mostrando diapositivas (y puede seguirlas)."""
        return (
            self.projection is not None
            and self.projection.IsShown()
            and self.projection.mode is StageMode.SLIDE
        )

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

    # ---- Instancia única ----------------------------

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
                self.app_controller.enqueue_targets([str(target) for target in targets])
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

    def _on_page_changed(self, event: wx.BookCtrlEvent) -> None:
        if event.GetSelection() == LYRICS_PAGE:
            self.lyrics_tab.activate()
        event.Skip()

    def _on_close(self, _event: wx.CloseEvent) -> None:
        self._instance_timer.Stop()
        self.lyrics_tab.close()
        self.tasks.close()
        self.controller.close()
        self.quotes_tab.close()
        if self.projection is not None:
            self.projection.destroy()
            self.projection = None
        self.Destroy()
