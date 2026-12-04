"""Pestaña de himnos: lista, diapositivas y reproducción delegada al panel."""

from __future__ import annotations

from typing import TYPE_CHECKING

import wx

from ..models import Hymn
from ..playlist import hymn_item
from .slide_panel import SlidePanel

if TYPE_CHECKING:
    from .main_frame import MainFrame
    from .playback import PlaybackState


def _slide_index(slides, position_ms: float) -> int:
    index = 0
    for i, slide in enumerate(slides):
        if slide.start_ms <= position_ms:
            index = i
        else:
            break
    return index


class HymnsTab(wx.Panel):
    def __init__(self, parent: wx.Window, app: MainFrame) -> None:
        super().__init__(parent)
        self.app = app
        self.library = app.library
        self.visible: list[Hymn] = []
        self.current: Hymn | None = None
        self.current_slide = -1
        self._sync: Hymn | None = None
        self._projecting = False

        self._build_ui()
        self._populate("")
        app.controller.add_listener(self.on_playback_state)

    # ---- Interfaz -----------------------------------

    def _build_ui(self) -> None:
        splitter = wx.SplitterWindow(self, style=wx.SP_LIVE_UPDATE)
        splitter.SetMinimumPaneSize(280)

        left_panel = wx.Panel(splitter)
        self.search = wx.TextCtrl(left_panel, style=wx.TE_PROCESS_ENTER)
        self.search.SetHint("Buscar por número o título…")
        self.search.Bind(wx.EVT_TEXT, self._on_search)
        clear_btn = wx.Button(left_panel, label="Limpiar", style=wx.BU_EXACTFIT)
        clear_btn.Bind(wx.EVT_BUTTON, self._on_clear_search)

        search_row = wx.BoxSizer(wx.HORIZONTAL)
        search_row.Add(self.search, 1, wx.ALIGN_CENTER_VERTICAL)
        search_row.Add(clear_btn, 0, wx.LEFT | wx.ALIGN_CENTER_VERTICAL, 4)

        self.count_label = wx.StaticText(left_panel, label="")
        self.listbox = wx.ListBox(left_panel, style=wx.LB_SINGLE | wx.LB_NEEDED_SB)
        self.listbox.Bind(wx.EVT_LISTBOX, self._on_select)
        self.listbox.Bind(wx.EVT_LISTBOX_DCLICK, self._on_play)

        left = wx.BoxSizer(wx.VERTICAL)
        left.Add(search_row, 0, wx.EXPAND | wx.ALL, 6)
        left.Add(self.listbox, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 6)
        left.Add(self.count_label, 0, wx.ALL, 6)
        left_panel.SetSizer(left)

        right_panel = wx.Panel(splitter)
        self.preview = SlidePanel(right_panel)
        self.preview.SetMinSize((480, 360))

        play_btn = wx.Button(right_panel, label="Reproducir")
        play_btn.Bind(wx.EVT_BUTTON, self._on_play)
        project_btn = wx.Button(right_panel, label="Proyectar")
        project_btn.Bind(wx.EVT_BUTTON, lambda _event: self._project())

        hint = wx.StaticText(
            right_panel,
            label=(
                "Pausa, posición, volumen y anterior/siguiente están en el "
                "panel derecho."
            ),
        )
        hint.SetForegroundColour(wx.SystemSettings.GetColour(wx.SYS_COLOUR_GRAYTEXT))

        buttons = wx.BoxSizer(wx.HORIZONTAL)
        buttons.Add(play_btn, 0, wx.RIGHT, 6)
        buttons.Add(project_btn, 0)

        right = wx.BoxSizer(wx.VERTICAL)
        right.Add(self.preview, 1, wx.EXPAND | wx.ALL, 6)
        right.Add(buttons, 0, wx.LEFT | wx.RIGHT, 6)
        right.Add(hint, 0, wx.ALL, 6)
        right_panel.SetSizer(right)

        splitter.SplitVertically(left_panel, right_panel, 340)

        root = wx.BoxSizer(wx.VERTICAL)
        root.Add(splitter, 1, wx.EXPAND)
        self.SetSizer(root)

    # ---- Lista y búsqueda ---------------------------

    def _on_search(self, _event: wx.CommandEvent) -> None:
        self._populate(self.search.GetValue())

    def _on_clear_search(self, _event: wx.CommandEvent) -> None:
        self.search.SetValue("")
        self._populate("")

    def _populate(self, query: str) -> None:
        selected = self.current.num if self.current is not None else None
        self.visible = self.library.search(query)
        self.listbox.Set([hymn.label for hymn in self.visible])
        self.count_label.SetLabel(f"{len(self.visible)} himnos")

        if selected is not None:
            for index, hymn in enumerate(self.visible):
                if hymn.num == selected:
                    self.listbox.SetSelection(index)
                    return

        if self.current is None and self.visible:
            self.listbox.SetSelection(0)
            self._load_hymn(self.visible[0])

    def _selected_hymn(self) -> Hymn | None:
        selection = self.listbox.GetSelection()
        if selection == wx.NOT_FOUND or selection >= len(self.visible):
            return None
        return self.visible[selection]

    def _select_hymn(self, hymn: Hymn) -> None:
        for index, other in enumerate(self.visible):
            if other.num == hymn.num:
                self.listbox.SetSelection(index)
                return

    def _on_select(self, _event: wx.CommandEvent) -> None:
        hymn = self._selected_hymn()
        if hymn is not None:
            self._load_hymn(hymn)

    # ---- Carga y diapositivas -----------------------

    def _load_hymn(self, hymn: Hymn) -> None:
        self.current = hymn
        self.current_slide = -1
        self.app.SetTitle(f"Selah Presenter — {hymn.label}")
        self.app.show_status(hymn.label)
        self._show_slide(0)

    def _show_slide(self, index: int, project: bool = False) -> None:
        if self.current is None or not self.current.slides:
            self.preview.set_image(None)
            return

        index = max(0, min(index, len(self.current.slides) - 1))
        slide = self.current.slides[index]
        self.current_slide = index

        if not slide.image.exists():
            self.app.show_status(f"Diapositiva no encontrada: {slide.image}")
            self.preview.set_image(None)
            return

        self.preview.load_image(str(slide.image))
        if project and self.app.is_showing_slides():
            self.app.project_slide(str(slide.image))

    def _project(self, *, record: bool = True) -> None:
        if self.current is None or self.current_slide < 0:
            self.app.show_status("Selecciona un himno primero")
            return
        slide = self.current.slides[self.current_slide]
        if not slide.image.exists():
            self.app.show_status(f"Diapositiva no encontrada: {slide.image}")
            return
        if record:
            self.app.record_item(hymn_item(self.current))
        self.app.project_slide(str(slide.image))
        self._projecting = True

    # ---- Reproducción -------------------------------

    def start_hymn(self, hymn: Hymn, *, project: bool = False) -> None:
        self._select_hymn(hymn)
        self._load_hymn(hymn)
        self._projecting = project
        if project:
            self._project(record=False)

        audio = hymn.audio
        if audio is None or not audio.exists():
            self.app.show_status(f"Audio no encontrado: {audio}")
            self._sync = None
            return

        self._sync = hymn
        started = self.app.controller.play_audio(
            str(audio),
            title=hymn.label,
            on_finished=self._auto_next,
            navigator=(self._prev_hymn, self._next_hymn),
        )
        if not started:
            self._sync = None

    def _on_play(self, _event: wx.CommandEvent | None = None) -> None:
        hymn = self.current or self._selected_hymn()
        if hymn is None:
            if not self.visible:
                self.app.show_status("No hay himnos que coincidan")
                return
            hymn = self.visible[0]
        self.app.play_hymn(hymn, project=self._projecting)

    def _auto_next(self) -> None:
        self._next_hymn()

    def _prev_hymn(self) -> None:
        if self.current is None or not self.visible:
            return
        index = next(
            (i for i, hymn in enumerate(self.visible) if hymn.num == self.current.num),
            None,
        )
        if index is None or index == 0:
            return
        self.app.play_hymn(self.visible[index - 1], project=self._projecting)

    def _next_hymn(self) -> None:
        if self.current is None or not self.visible:
            return
        index = next(
            (i for i, hymn in enumerate(self.visible) if hymn.num == self.current.num),
            None,
        )
        if index is None or index + 1 >= len(self.visible):
            return
        self.app.play_hymn(self.visible[index + 1], project=self._projecting)

    # ---- Estado del reproductor ---------------------

    def on_playback_state(self, state: PlaybackState) -> None:
        if self._sync is None:
            return
        if state.mode != "audio":
            self._sync = None
            return
        if self.current is not self._sync or state.position is None:
            return
        if not self.current.slides:
            return

        index = _slide_index(self.current.slides, state.position * 1000)
        if index != self.current_slide:
            self._show_slide(index, project=True)

    # ---- Atajos -------------------------------------

    def on_key(self, event: wx.KeyEvent) -> None:
        key = event.GetKeyCode()
        if self.search.HasFocus():
            event.Skip()
            return
        if key == wx.WXK_SPACE:
            self.app.controller.toggle_pause()
        elif key == wx.WXK_LEFT:
            self._prev_hymn()
        elif key == wx.WXK_RIGHT:
            self._next_hymn()
        elif key in (ord("P"), ord("p")):
            self._project()
        elif key == wx.WXK_ESCAPE:
            self.app.controller.stop(message="Detenido")
        else:
            event.Skip()
