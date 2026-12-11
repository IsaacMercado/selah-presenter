"""Editor y galería de fondos para textos."""

from __future__ import annotations

import logging
from pathlib import Path

import wx

from ..backgrounds.library import BackgroundAsset, discover_backgrounds
from ..backgrounds.palettes import PALETTES
from ..backgrounds.preview import extract_preview
from ..backgrounds.scenes import SCENES
from ..backgrounds.workflow import BackgroundRequest, render_still, render_video
from ..errors import AppError
from ..tasks import TaskHandle, TaskResult
from .contexts import BackgroundsContext
from .slide_panel import SlidePanel

logger = logging.getLogger(__name__)

SIZES = ("1280x720", "1920x1080")
FPS_CHOICES = ("24", "30")


class BackgroundsTab(wx.Panel):
    def __init__(self, parent: wx.Window, context: BackgroundsContext) -> None:
        super().__init__(parent)
        self.ctx = context
        self._assets: list[BackgroundAsset] = []
        self._selected_asset: BackgroundAsset | None = None
        self._preview_task: TaskHandle | None = None
        self._render_task: TaskHandle | None = None
        self._build_ui()
        self.refresh()

    # ---- Interfaz -----------------------------------

    def _build_ui(self) -> None:
        root = wx.BoxSizer(wx.HORIZONTAL)

        left = wx.Panel(self)
        left_sizer = wx.BoxSizer(wx.VERTICAL)
        gallery = wx.StaticBoxSizer(wx.VERTICAL, left, "Fondos disponibles")
        self.list = wx.ListBox(gallery.GetStaticBox(), style=wx.LB_SINGLE)
        self.list.Bind(wx.EVT_LISTBOX, self._on_select)
        gallery.Add(self.list, 1, wx.EXPAND | wx.ALL, 6)

        self.default_label = wx.StaticText(gallery.GetStaticBox(), label="")
        self.default_label.SetForegroundColour(
            wx.SystemSettings.GetColour(wx.SYS_COLOUR_GRAYTEXT)
        )
        gallery.Add(self.default_label, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)

        buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.default_btn = wx.Button(gallery.GetStaticBox(), label="Usar para textos")
        self.default_btn.Bind(wx.EVT_BUTTON, self._set_default)
        self.clear_btn = wx.Button(gallery.GetStaticBox(), label="Quitar fondo")
        self.clear_btn.Bind(wx.EVT_BUTTON, self._clear_default)
        refresh_btn = wx.Button(gallery.GetStaticBox(), label="Actualizar")
        refresh_btn.Bind(wx.EVT_BUTTON, lambda _event: self.refresh())
        for button in (self.default_btn, self.clear_btn, refresh_btn):
            buttons.Add(button, 0, wx.RIGHT, 6)
        gallery.Add(buttons, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
        left_sizer.Add(gallery, 1, wx.EXPAND | wx.ALL, 6)
        left.SetSizer(left_sizer)

        right = wx.Panel(self)
        right_sizer = wx.BoxSizer(wx.VERTICAL)

        preview_box = wx.StaticBoxSizer(wx.VERTICAL, right, "Vista previa")
        self.preview = SlidePanel(preview_box.GetStaticBox())
        self.preview.SetMinSize((480, 270))
        preview_box.Add(self.preview, 1, wx.EXPAND | wx.ALL, 6)
        right_sizer.Add(preview_box, 1, wx.EXPAND | wx.ALL, 6)

        generator = wx.StaticBoxSizer(wx.VERTICAL, right, "Generar fondo")
        form = wx.FlexGridSizer(cols=2, vgap=6, hgap=8)
        form.AddGrowableCol(1, 1)
        self.scene_choice = wx.Choice(
            generator.GetStaticBox(),
            choices=[f"{scene.title} ({key})" for key, scene in SCENES.items()],
        )
        self.scene_choice.SetSelection(0)
        self.palette_choice = wx.Choice(
            generator.GetStaticBox(),
            choices=[f"{palette.title} ({key})" for key, palette in PALETTES.items()],
        )
        self.palette_choice.SetSelection(0)
        self.size_choice = wx.Choice(generator.GetStaticBox(), choices=list(SIZES))
        self.size_choice.SetSelection(0)
        self.fps_choice = wx.Choice(generator.GetStaticBox(), choices=list(FPS_CHOICES))
        self.fps_choice.SetSelection(0)
        self.seed_ctrl = wx.SpinCtrlDouble(
            generator.GetStaticBox(),
            min=0.0,
            max=999.0,
            initial=0.0,
            inc=0.1,
        )
        self.seed_ctrl.SetDigits(1)
        self.phase_ctrl = wx.SpinCtrlDouble(
            generator.GetStaticBox(),
            min=0.0,
            max=1.0,
            initial=0.35,
            inc=0.05,
        )
        self.phase_ctrl.SetDigits(2)
        self.duration_ctrl = wx.SpinCtrlDouble(
            generator.GetStaticBox(),
            min=1.0,
            max=30.0,
            initial=6.0,
            inc=1.0,
        )
        self.duration_ctrl.SetDigits(1)

        for label, control in (
            ("Escena", self.scene_choice),
            ("Paleta", self.palette_choice),
            ("Tamaño", self.size_choice),
            ("FPS", self.fps_choice),
            ("Semilla", self.seed_ctrl),
            ("Fase", self.phase_ctrl),
            ("Duración (s)", self.duration_ctrl),
        ):
            form.Add(
                wx.StaticText(generator.GetStaticBox(), label=label),
                0,
                wx.ALIGN_CENTER_VERTICAL,
            )
            form.Add(control, 1, wx.EXPAND)
        generator.Add(form, 0, wx.EXPAND | wx.ALL, 6)

        actions = wx.BoxSizer(wx.HORIZONTAL)
        self.preview_btn = wx.Button(generator.GetStaticBox(), label="Vista previa")
        self.preview_btn.Bind(wx.EVT_BUTTON, self._generate_still)
        self.video_btn = wx.Button(generator.GetStaticBox(), label="Generar video")
        self.video_btn.Bind(wx.EVT_BUTTON, self._generate_video)
        actions.Add(self.preview_btn, 0, wx.RIGHT, 6)
        actions.Add(self.video_btn, 0)
        generator.Add(actions, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)

        self.status = wx.StaticText(generator.GetStaticBox(), label="")
        self.status.SetForegroundColour(
            wx.SystemSettings.GetColour(wx.SYS_COLOUR_GRAYTEXT)
        )
        generator.Add(self.status, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
        right_sizer.Add(generator, 0, wx.EXPAND | wx.ALL, 6)

        right.SetSizer(right_sizer)
        root.Add(left, 2, wx.EXPAND | wx.ALL, 6)
        root.Add(right, 3, wx.EXPAND | wx.ALL, 6)
        self.SetSizer(root)

    # ---- Galería ------------------------------------

    def refresh(self, select: Path | None = None) -> None:
        current = select or (
            self._selected_asset.path if self._selected_asset is not None else None
        )
        self._assets = discover_backgrounds(
            [
                self.ctx.backgrounds_dir,
                self.ctx.legacy_backgrounds_dir,
            ]
        )
        labels = []
        for asset in self._assets:
            marker = "★ " if str(asset.path) == self.ctx.settings.current else ""
            kind = "Video" if asset.is_video else "Imagen"
            labels.append(f"{marker}{asset.path.name} · {kind}")
        self.list.Set(labels)
        self._update_default_label()
        if not self._assets:
            self._selected_asset = None
            self.preview.set_image(None)
            self._update_buttons()
            return

        index = next(
            (
                index
                for index, asset in enumerate(self._assets)
                if asset.path == current
            ),
            0,
        )
        self.list.SetSelection(index)
        if self.IsShownOnScreen():
            self._show_asset(self._assets[index])
        else:
            self._selected_asset = self._assets[index]
            self._update_buttons()

    def activate(self) -> None:
        """Carga la vista previa cuando el usuario abre la pestaña."""
        if self._selected_asset is not None:
            self._show_asset(self._selected_asset)

    def _update_default_label(self) -> None:
        current = self.ctx.settings.current
        if current:
            self.default_label.SetLabel(f"Fondo para textos: {Path(current).name}")
        else:
            self.default_label.SetLabel("Fondo para textos: automático (sin video)")

    def _update_buttons(self) -> None:
        selected = self._selected_asset is not None
        self.default_btn.Enable(selected)
        self.clear_btn.Enable(bool(self.ctx.settings.current))

    def _on_select(self, _event: wx.CommandEvent) -> None:
        index = self.list.GetSelection()
        if index == wx.NOT_FOUND or index >= len(self._assets):
            return
        self._show_asset(self._assets[index])

    def _show_asset(self, asset: BackgroundAsset) -> None:
        if (
            self._selected_asset is not None
            and self._selected_asset.path == asset.path
            and self.preview.has_image
        ):
            self._update_buttons()
            return
        self._selected_asset = asset
        self._update_buttons()
        if not asset.is_video:
            if not self.preview.load_image(str(asset.path)):
                self.status.SetLabel(f"No se pudo abrir {asset.path.name}")
            return
        self.preview.set_image(None)
        self.status.SetLabel("Preparando vista previa…")
        self._preview_task = self.ctx.tasks.submit(
            "background-preview",
            lambda _token: extract_preview(asset.path, self.ctx.cache_dir),
            lambda result: self._preview_ready(asset, result),
            name="background-preview",
        )
        if self._preview_task is None:
            self.status.SetLabel("No se pudo iniciar la vista previa")

    def _preview_ready(
        self,
        asset: BackgroundAsset,
        result: TaskResult[Path],
    ) -> None:
        if self._selected_asset is None or self._selected_asset.path != asset.path:
            return
        if not result.ok or result.value is None:
            self.status.SetLabel(f"No se pudo previsualizar {asset.path.name}")
            return
        if not self.preview.load_image(str(result.value)):
            self.status.SetLabel(f"No se pudo mostrar {asset.path.name}")
            return
        self.status.SetLabel(asset.path.name)

    def _set_default(self, _event: wx.CommandEvent) -> None:
        if self._selected_asset is None:
            return
        try:
            self.ctx.settings.set(self._selected_asset.path)
        except AppError as exc:
            self.status.SetLabel(str(exc))
            return
        self.refresh(select=self._selected_asset.path)
        self.ctx.show_status(f"Fondo para textos: {self._selected_asset.path.name}")

    def _clear_default(self, _event: wx.CommandEvent) -> None:
        try:
            self.ctx.settings.set(None)
        except AppError as exc:
            self.status.SetLabel(str(exc))
            return
        self.refresh()
        self.ctx.show_status("Fondo para textos desactivado")

    # ---- Generación ---------------------------------

    def _form_request(self) -> BackgroundRequest | None:
        try:
            width, height = (
                int(part) for part in self.size_choice.GetStringSelection().split("x")
            )
            request = BackgroundRequest(
                scene=list(SCENES)[self.scene_choice.GetSelection()],
                palette=list(PALETTES)[self.palette_choice.GetSelection()],
                seed=self.seed_ctrl.GetValue(),
                width=width,
                height=height,
                duration=self.duration_ctrl.GetValue(),
                fps=int(self.fps_choice.GetStringSelection()),
                phase=self.phase_ctrl.GetValue(),
            )
            request.validate()
        except (ValueError, KeyError, IndexError) as exc:
            self.status.SetLabel(str(exc))
            return None
        return request

    def _set_busy(self, busy: bool, message: str = "") -> None:
        self.preview_btn.Enable(not busy)
        self.video_btn.Enable(not busy)
        if message:
            self.status.SetLabel(message)

    def _generate_still(self, _event: wx.CommandEvent) -> None:
        request = self._form_request()
        if request is None:
            return
        output = (
            self.ctx.cache_dir / "background-previews" / request.output_name(".png")
        )
        self._set_busy(True, "Generando vista previa…")
        self._preview_task = self.ctx.tasks.submit(
            "background-still",
            lambda _token: render_still(request, output),
            self._still_done,
            name="background-still",
        )
        if self._preview_task is None:
            self._set_busy(False, "No se pudo iniciar la vista previa")

    def _still_done(self, result: TaskResult[Path]) -> None:
        self._set_busy(False)
        if not result.ok or result.value is None:
            self.status.SetLabel(f"No se pudo generar la vista: {result.error}")
            return
        if not self.preview.load_image(str(result.value)):
            self.status.SetLabel("La vista previa no se pudo abrir")
            return
        self.status.SetLabel(f"Vista previa: {result.value.name}")

    def _generate_video(self, _event: wx.CommandEvent) -> None:
        request = self._form_request()
        if request is None:
            return
        output = self.ctx.backgrounds_dir / request.output_name(".mp4")
        if output.exists():
            answer = wx.MessageBox(
                f"¿Reemplazar «{output.name}»?",
                "Fondo existente",
                wx.YES_NO | wx.ICON_QUESTION,
                self,
            )
            if answer != wx.YES:
                return
        self._set_busy(True, "Generando fondo; puede tardar varios minutos…")
        self._render_task = self.ctx.tasks.submit(
            "background-video",
            lambda _token: render_video(request, output),
            self._video_done,
            name="background-video",
        )
        if self._render_task is None:
            self._set_busy(False, "No se pudo iniciar la generación")

    def _video_done(self, result: TaskResult[Path]) -> None:
        self._set_busy(False)
        if not result.ok or result.value is None:
            message = f"No se pudo generar el fondo: {result.error}"
            logger.error(message)
            self.status.SetLabel(message)
            wx.MessageBox(
                message,
                "Fondo no generado",
                wx.OK | wx.ICON_ERROR,
                self,
            )
            return
        self.refresh(select=result.value)
        self.status.SetLabel(f"Fondo generado: {result.value.name}")

    def close(self) -> None:
        self.ctx.tasks.cancel(self._preview_task)
        self.ctx.tasks.cancel(self._render_task)
