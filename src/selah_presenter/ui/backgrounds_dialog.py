"""Ventana secundaria para generar fondos desde el editor de letras."""

from __future__ import annotations

import logging
from pathlib import Path

import wx

from ..backgrounds.palettes import PALETTES
from ..backgrounds.scenes import SCENES
from ..backgrounds.workflow import BackgroundRequest, render_still, render_video
from ..tasks import TaskHandle, TaskResult
from .contexts import LyricsContext
from .slide_panel import SlidePanel

logger = logging.getLogger(__name__)

SIZES = ("1280x720", "1920x1080")
FPS_CHOICES = ("24", "30")


class BackgroundGeneratorDialog(wx.Dialog):
    def __init__(self, parent: wx.Window, context: LyricsContext) -> None:
        super().__init__(
            parent,
            title="Generar fondo",
            size=(780, 660),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self.ctx = context
        self.generated_path: Path | None = None
        self._preview_task: TaskHandle | None = None
        self._render_task: TaskHandle | None = None
        self._busy = False
        self._build_ui()
        self.Bind(wx.EVT_CLOSE, self._on_close)

    def _build_ui(self) -> None:
        root = wx.BoxSizer(wx.VERTICAL)

        preview_box = wx.StaticBoxSizer(wx.VERTICAL, self, "Vista previa")
        self.preview = SlidePanel(preview_box.GetStaticBox())
        self.preview.SetMinSize((520, 292))
        preview_box.Add(self.preview, 1, wx.EXPAND | wx.ALL, 6)
        root.Add(preview_box, 1, wx.EXPAND | wx.ALL, 8)

        generator = wx.StaticBoxSizer(wx.VERTICAL, self, "Parámetros")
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

        buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.preview_btn = wx.Button(generator.GetStaticBox(), label="Vista previa")
        self.preview_btn.Bind(wx.EVT_BUTTON, self._generate_still)
        self.video_btn = wx.Button(generator.GetStaticBox(), label="Generar video")
        self.video_btn.Bind(wx.EVT_BUTTON, self._generate_video)
        close_btn = wx.Button(generator.GetStaticBox(), label="Cerrar")
        close_btn.Bind(wx.EVT_BUTTON, lambda _event: self._request_close())
        buttons.Add(self.preview_btn, 0, wx.RIGHT, 6)
        buttons.Add(self.video_btn, 0, wx.RIGHT, 6)
        buttons.Add(close_btn, 0)
        generator.Add(buttons, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)

        self.status = wx.StaticText(generator.GetStaticBox(), label="")
        self.status.SetForegroundColour(
            wx.SystemSettings.GetColour(wx.SYS_COLOUR_GRAYTEXT)
        )
        generator.Add(self.status, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
        root.Add(generator, 0, wx.EXPAND | wx.ALL, 8)
        self.SetSizer(root)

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
        self._busy = busy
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
            return
        self.generated_path = result.value
        self.preview.load_image(str(result.value))
        self.status.SetLabel(f"Fondo generado: {result.value.name}")

    def _request_close(self) -> None:
        if self._busy:
            wx.MessageBox(
                "Espera a que termine la generación antes de cerrar.",
                "Generar fondo",
                wx.OK | wx.ICON_INFORMATION,
                self,
            )
            return
        self.EndModal(wx.ID_OK)

    def _on_close(self, event: wx.CloseEvent) -> None:
        if self._busy:
            event.Veto()
            self._request_close()
            return
        self.EndModal(wx.ID_CANCEL)

    def close(self) -> None:
        self.ctx.tasks.cancel(self._preview_task)
        self.ctx.tasks.cancel(self._render_task)
