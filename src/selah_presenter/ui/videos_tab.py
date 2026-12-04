"""Pestaña de videos: búsqueda en YouTube con miniaturas y reproducción."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import wx

from ..player import can_embed
from ..playlist import ItemKind
from ..tasks import TaskHandle, TaskResult
from ..youtube import YouTubeResult, search_youtube, video_id_from_url
from .media_row import MediaRow, RowAction

if TYPE_CHECKING:
    from .main_frame import MainFrame

VIDEO_WILDCARD = (
    "Videos (*.mp4;*.mkv;*.webm;*.avi;*.mov;*.m4v)|*.mp4;*.mkv;*.webm;*.avi;*.mov;*.m4v"
    "|Todos los archivos (*.*)|*.*"
)


class VideosTab(wx.Panel):
    def __init__(self, parent: wx.Window, app: MainFrame) -> None:
        super().__init__(parent)
        self.app = app
        self.results: list[YouTubeResult] = []
        self._rows: list[MediaRow] = []
        self._searching = False
        self._search_task: TaskHandle | None = None
        self._build_ui()

    # ---- Interfaz -----------------------------------

    def _build_ui(self) -> None:
        root = wx.BoxSizer(wx.VERTICAL)

        intro = wx.StaticText(
            self,
            label=(
                "Busca en YouTube o usa una URL/archivo. Doble clic reproduce "
                "aquí; los botones de cada resultado permiten reproducir o "
                "proyectar en la pantalla."
            ),
        )
        root.Add(intro, 0, wx.ALL, 10)

        splitter = wx.SplitterWindow(self, style=wx.SP_LIVE_UPDATE)
        splitter.SetMinimumPaneSize(280)

        left = wx.Panel(splitter)
        search_box = wx.StaticBoxSizer(wx.VERTICAL, left, "Buscar en YouTube")
        search_row = wx.BoxSizer(wx.HORIZONTAL)
        self.search_input = wx.TextCtrl(
            search_box.GetStaticBox(), style=wx.TE_PROCESS_ENTER
        )
        self.search_input.SetHint("Canción, predicación, artista…")
        self.search_input.Bind(wx.EVT_TEXT_ENTER, self._on_search)
        self.search_btn = wx.Button(search_box.GetStaticBox(), label="Buscar")
        self.search_btn.Bind(wx.EVT_BUTTON, self._on_search)
        search_row.Add(self.search_input, 1, wx.ALIGN_CENTER_VERTICAL)
        search_row.Add(self.search_btn, 0, wx.LEFT, 8)
        search_box.Add(search_row, 0, wx.EXPAND | wx.ALL, 6)

        self.results_panel = wx.ScrolledWindow(
            search_box.GetStaticBox(), style=wx.VSCROLL | wx.BORDER_NONE
        )
        self.results_panel.SetScrollRate(0, 12)
        self.results_panel.SetMinSize((280, 220))
        self.results_sizer = wx.BoxSizer(wx.VERTICAL)
        self.results_panel.SetSizer(self.results_sizer)
        search_box.Add(self.results_panel, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 6)

        self.search_status = wx.StaticText(
            search_box.GetStaticBox(),
            label="Escribe un término y pulsa Buscar",
        )
        search_box.Add(self.search_status, 0, wx.ALL, 6)
        left.SetSizer(search_box)

        right = wx.Panel(splitter)
        video_box = wx.StaticBoxSizer(wx.VERTICAL, right, "Vista integrada")
        self.video_panel = wx.Panel(video_box.GetStaticBox())
        self.video_panel.SetBackgroundColour(wx.BLACK)
        self.video_panel.SetMinSize((420, 236))
        video_box.Add(self.video_panel, 1, wx.EXPAND | wx.ALL, 6)
        right.SetSizer(video_box)

        splitter.SplitVertically(left, right, 460)
        root.Add(splitter, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)

        target_row = wx.BoxSizer(wx.HORIZONTAL)
        self.target = wx.TextCtrl(self, style=wx.TE_PROCESS_ENTER)
        self.target.SetHint("https://www.youtube.com/watch?v=…  o  /ruta/video.mp4")
        self.target.Bind(wx.EVT_TEXT_ENTER, lambda _event: self._play(False))
        browse_btn = wx.Button(self, label="Examinar…")
        browse_btn.Bind(wx.EVT_BUTTON, self._browse)
        target_row.Add(self.target, 1, wx.ALIGN_CENTER_VERTICAL)
        target_row.Add(browse_btn, 0, wx.LEFT, 8)
        root.Add(target_row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)

        buttons = wx.BoxSizer(wx.HORIZONTAL)
        play_btn = wx.Button(self, label="Reproducir aquí")
        play_btn.Bind(wx.EVT_BUTTON, lambda _event: self._play(False))
        project_btn = wx.Button(self, label="Proyectar")
        project_btn.Bind(wx.EVT_BUTTON, lambda _event: self._play(True))
        buttons.Add(play_btn, 0, wx.RIGHT, 6)
        buttons.Add(project_btn, 0)
        root.Add(buttons, 0, wx.ALL, 10)

        hint = wx.StaticText(
            self,
            label="Pausa, posición, volumen y calidad están en el panel derecho.",
        )
        hint.SetForegroundColour(wx.SystemSettings.GetColour(wx.SYS_COLOUR_GRAYTEXT))
        root.Add(hint, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        self.SetSizer(root)

    # ---- Búsqueda -----------------------------------

    def _on_search(self, _event: wx.CommandEvent) -> None:
        query = self.search_input.GetValue().strip()
        if not query:
            self._set_search_status("Escribe un término para buscar")
            return

        self.app.tasks.cancel(self._search_task)
        self._searching = True
        self.search_btn.Disable()
        self._clear_results()
        self._set_search_status("Buscando…")
        self._search_task = self.app.tasks.submit(
            "youtube-search",
            lambda _token: search_youtube(query, limit=10),
            self._show_results,
            name="youtube-search",
        )
        if self._search_task is None:
            self._searching = False
            self.search_btn.Enable()
            self._set_search_status("La aplicación se está cerrando")

    def _show_results(
        self,
        result: TaskResult[list[YouTubeResult]],
    ) -> None:
        if self.IsBeingDeleted():
            return
        self._searching = False
        self.search_btn.Enable()

        if result.error is not None:
            self._set_search_status(f"No se pudo buscar: {result.error}")
            return
        if not result.ok:
            return

        results = result.value or []
        self.results = results
        self._clear_results()
        for result in results:
            row = self._build_result_row(result)
            self._rows.append(row)
            self.results_sizer.Add(row, 0, wx.EXPAND | wx.RIGHT, 10)
            self.results_sizer.Add(
                wx.StaticLine(self.results_panel), 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8
            )
        self.results_panel.Layout()
        self.results_panel.FitInside()
        self._set_search_status(
            f"{len(results)} resultados" if results else "Sin resultados"
        )

    def _clear_results(self) -> None:
        self.results_sizer.Clear()
        self.results_panel.DestroyChildren()
        self._rows.clear()
        self.results_panel.Layout()

    def _build_result_row(self, result: YouTubeResult) -> MediaRow:
        row = MediaRow(
            self.results_panel,
            title=result.title,
            subtitle=" · ".join(
                part for part in (result.channel, result.duration) if part
            ),
            actions=(
                RowAction(
                    "project",
                    "Proyectar en la pantalla",
                    lambda result=result: self._play_result(result, True),
                ),
                RowAction(
                    "play",
                    "Reproducir aquí",
                    lambda result=result: self._play_result(result, False),
                ),
            ),
            on_activate=lambda result=result: self._play_result(result, False),
            background=self.results_panel.GetBackgroundColour(),
            placeholder_icon="video",
        )
        bitmap = self.app.thumbnails.request(
            result.thumbnail_url,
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

    def _play_result(self, result: YouTubeResult, project: bool) -> None:
        self.target.SetValue(result.url)
        self.app.play_video(
            result.url,
            project=project,
            title=result.title,
            thumbnail=result.thumbnail_url,
            kind=ItemKind.YOUTUBE,
            duration=result.duration,
        )

    # ---- Reproducción -------------------------------

    def start_video(self, target: str, *, project: bool, title: str) -> None:
        self.target.SetValue(target)
        self.app.controller.play_video(target, project=project, title=title)

    def embedded_wid(self) -> int | None:
        """XID del panel negro donde mpv incrusta el video (X11)."""
        if not can_embed():
            return None
        self.video_panel.Update()
        try:
            wid = int(self.video_panel.GetHandle())
        except (TypeError, ValueError, RuntimeError):
            return None
        return wid or None

    def _browse(self, _event: wx.CommandEvent) -> None:
        dialog = wx.FileDialog(
            self,
            "Seleccionar video",
            wildcard=VIDEO_WILDCARD,
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
        )
        try:
            if dialog.ShowModal() == wx.ID_OK:
                self.target.SetValue(dialog.GetPath())
        finally:
            dialog.Destroy()

    def _resolve_target(self) -> str | None:
        target = self.target.GetValue().strip()
        if not target:
            self._set_search_status("Escribe una URL o elige un archivo")
            return None

        if target.startswith(("http://", "https://")):
            return target

        path = Path(target).expanduser()
        if not path.exists():
            self._set_search_status(f"No existe el archivo: {path}")
            return None
        return str(path.resolve())

    def _play(self, project: bool) -> None:
        target = self._resolve_target()
        if target is None:
            return

        if target.startswith(("http://", "https://")):
            kind = ItemKind.YOUTUBE
            title = target
            identifier = video_id_from_url(target)
            thumbnail = (
                f"https://i.ytimg.com/vi/{identifier}/mqdefault.jpg"
                if identifier
                else ""
            )
        else:
            kind = ItemKind.VIDEO
            title = Path(target).stem
            thumbnail = ""

        self.app.play_video(
            target,
            project=project,
            title=title,
            thumbnail=thumbnail,
            kind=kind,
        )

    def _set_search_status(self, text: str) -> None:
        self.search_status.SetLabel(text)
        self.app.show_status(text)
