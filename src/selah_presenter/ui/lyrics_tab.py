"""Editor de letras: tipografía, color, sombra, márgenes y fondo."""

from __future__ import annotations

import logging
from pathlib import Path

import wx

from ..backgrounds.library import (
    BackgroundAsset,
    discover_backgrounds,
    import_background,
)
from ..backgrounds.preview import extract_preview
from ..errors import AppError
from ..font_utils import filter_text_fonts
from ..playlist import ItemKind
from ..tasks import TaskHandle, TaskResult
from ..text_style import TextStyle
from .backgrounds_dialog import BackgroundGeneratorDialog
from .contexts import LyricsContext
from .text_panel import TextPanel

logger = logging.getLogger(__name__)

IMAGE_WILDCARD = (
    "Imágenes (*.png;*.jpg;*.jpeg)|*.png;*.jpg;*.jpeg|Todos los archivos (*.*)|*.*"
)
ALIGNMENTS = (("left", "Izquierda"), ("center", "Centro"), ("right", "Derecha"))


class LyricsTab(wx.Panel):
    def __init__(self, parent: wx.Window, context: LyricsContext) -> None:
        super().__init__(parent)
        self.ctx = context
        self._assets: list[BackgroundAsset] = []
        self._selected_background: BackgroundAsset | None = None
        self._preview_task: TaskHandle | None = None
        self._style = context.text_style_store.current
        self._save_timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self._save_style, self._save_timer)
        self._build_ui()
        self._populate_style(self._style)
        self.refresh_backgrounds()

    # ---- Interfaz -----------------------------------

    def _build_ui(self) -> None:
        splitter = wx.SplitterWindow(self, style=wx.SP_LIVE_UPDATE)
        splitter.SetMinimumPaneSize(300)

        left = wx.ScrolledWindow(splitter, style=wx.VSCROLL)
        left.SetScrollRate(0, 12)
        left_sizer = wx.BoxSizer(wx.VERTICAL)
        left_sizer.Add(self._build_style_box(left), 0, wx.EXPAND | wx.ALL, 6)
        left_sizer.Add(self._build_sample_box(left), 0, wx.EXPAND | wx.ALL, 6)
        left_sizer.Add(self._build_background_box(left), 0, wx.EXPAND | wx.ALL, 6)
        left.SetSizer(left_sizer)

        right = wx.Panel(splitter)
        right_sizer = wx.BoxSizer(wx.VERTICAL)
        preview_box = wx.StaticBoxSizer(wx.VERTICAL, right, "Vista previa")
        self.preview = TextPanel(preview_box.GetStaticBox())
        self.preview.SetMinSize((640, 360))
        self.preview.set_stage_aspect(16 / 9)
        preview_box.Add(self.preview, 1, wx.EXPAND | wx.ALL, 6)
        right_sizer.Add(preview_box, 1, wx.EXPAND | wx.ALL, 6)
        hint = wx.StaticText(
            right,
            label=(
                "La vista previa usa el estilo actual. Los cambios se guardan "
                "automáticamente y se aplican a los textos proyectados."
            ),
        )
        hint.SetForegroundColour(wx.SystemSettings.GetColour(wx.SYS_COLOUR_GRAYTEXT))
        hint.Wrap(560)
        right_sizer.Add(hint, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        right.SetSizer(right_sizer)

        splitter.SplitVertically(left, right, 390)
        root = wx.BoxSizer(wx.VERTICAL)
        root.Add(splitter, 1, wx.EXPAND | wx.ALL, 6)
        self.SetSizer(root)

    def _build_style_box(self, parent: wx.Window) -> wx.StaticBoxSizer:
        box = wx.StaticBoxSizer(wx.VERTICAL, parent, "Estilo del texto")
        grid = wx.FlexGridSizer(cols=2, vgap=6, hgap=8)
        grid.AddGrowableCol(1, 1)

        self.font_choice = wx.ComboBox(
            box.GetStaticBox(),
            choices=filter_text_fonts(wx.FontEnumerator.GetFacenames()),
            style=wx.CB_READONLY,
        )
        self.font_choice.Bind(wx.EVT_COMBOBOX, self._on_style_changed)
        self.title_size = wx.SpinCtrl(
            box.GetStaticBox(),
            min=12,
            max=300,
            initial=self._style.title_size,
        )
        self.title_size.Bind(wx.EVT_SPINCTRL, self._on_style_changed)
        self.body_size = wx.SpinCtrl(
            box.GetStaticBox(),
            min=12,
            max=300,
            initial=self._style.body_size,
        )
        self.body_size.Bind(wx.EVT_SPINCTRL, self._on_style_changed)
        self.color_picker = wx.ColourPickerCtrl(
            box.GetStaticBox(),
            colour=wx.Colour(self._style.color),
        )
        self.color_picker.Bind(wx.EVT_COLOURPICKER_CHANGED, self._on_style_changed)
        self.title_bold = wx.CheckBox(box.GetStaticBox(), label="Título en negrita")
        self.title_bold.SetValue(self._style.title_bold)
        self.title_bold.Bind(wx.EVT_CHECKBOX, self._on_style_changed)
        self.body_bold = wx.CheckBox(box.GetStaticBox(), label="Cuerpo en negrita")
        self.body_bold.SetValue(self._style.body_bold)
        self.body_bold.Bind(wx.EVT_CHECKBOX, self._on_style_changed)
        self.italic = wx.CheckBox(box.GetStaticBox(), label="Cursiva")
        self.italic.SetValue(self._style.italic)
        self.italic.Bind(wx.EVT_CHECKBOX, self._on_style_changed)
        self.alignment = wx.Choice(
            box.GetStaticBox(),
            choices=[label for _key, label in ALIGNMENTS],
        )
        self.alignment.SetSelection(self._alignment_index(self._style.alignment))
        self.alignment.Bind(wx.EVT_CHOICE, self._on_style_changed)
        self.outline = wx.SpinCtrl(
            box.GetStaticBox(),
            min=0,
            max=20,
            initial=self._style.outline,
        )
        self.outline.Bind(wx.EVT_SPINCTRL, self._on_style_changed)
        self.shadow = wx.SpinCtrl(
            box.GetStaticBox(),
            min=0,
            max=20,
            initial=self._style.shadow,
        )
        self.shadow.Bind(wx.EVT_SPINCTRL, self._on_style_changed)
        self.margin_h = wx.SpinCtrl(
            box.GetStaticBox(),
            min=0,
            max=40,
            initial=self._style.margin_h,
        )
        self.margin_h.Bind(wx.EVT_SPINCTRL, self._on_style_changed)
        self.margin_v = wx.SpinCtrl(
            box.GetStaticBox(),
            min=0,
            max=40,
            initial=self._style.margin_v,
        )
        self.margin_v.Bind(wx.EVT_SPINCTRL, self._on_style_changed)

        for label, control in (
            ("Fuente", self.font_choice),
            ("Tamaño título", self.title_size),
            ("Tamaño cuerpo", self.body_size),
            ("Color", self.color_picker),
            ("", self.title_bold),
            ("", self.body_bold),
            ("", self.italic),
            ("Alineación", self.alignment),
            ("Contorno", self.outline),
            ("Sombra", self.shadow),
            ("Margen H (%)", self.margin_h),
            ("Margen V (%)", self.margin_v),
        ):
            if label:
                grid.Add(
                    wx.StaticText(box.GetStaticBox(), label=label),
                    0,
                    wx.ALIGN_CENTER_VERTICAL,
                )
            else:
                grid.Add(wx.StaticText(box.GetStaticBox(), label=""), 0)
            grid.Add(control, 1, wx.EXPAND)
        box.Add(grid, 0, wx.EXPAND | wx.ALL, 6)

        buttons = wx.GridSizer(cols=2, vgap=4, hgap=4)
        apply_btn = wx.Button(box.GetStaticBox(), label="Aplicar a los textos")
        apply_btn.Bind(wx.EVT_BUTTON, self._apply_style)
        test_btn = wx.Button(box.GetStaticBox(), label="Probar en pantalla")
        test_btn.Bind(wx.EVT_BUTTON, self._test_on_screen)
        reset_btn = wx.Button(box.GetStaticBox(), label="Restablecer")
        reset_btn.Bind(wx.EVT_BUTTON, self._reset_style)
        buttons.Add(apply_btn, 1, wx.EXPAND)
        buttons.Add(test_btn, 1, wx.EXPAND)
        buttons.Add(reset_btn, 1, wx.EXPAND)
        box.Add(buttons, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)

        note = wx.StaticText(
            box.GetStaticBox(),
            label=(
                "Este estilo se aplica a todos los textos proyectados: "
                "Citas, historial y prueba en pantalla."
            ),
        )
        note.SetForegroundColour(wx.SystemSettings.GetColour(wx.SYS_COLOUR_GRAYTEXT))
        note.Wrap(330)
        box.Add(note, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)

        self.style_status = wx.StaticText(box.GetStaticBox(), label="")
        self.style_status.SetForegroundColour(
            wx.SystemSettings.GetColour(wx.SYS_COLOUR_GRAYTEXT)
        )
        box.Add(self.style_status, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
        return box

    def _build_sample_box(self, parent: wx.Window) -> wx.StaticBoxSizer:
        box = wx.StaticBoxSizer(wx.VERTICAL, parent, "Texto de muestra")
        self.sample_title = wx.TextCtrl(
            box.GetStaticBox(),
            value="Salmo 23:1",
        )
        self.sample_title.Bind(wx.EVT_TEXT, self._on_sample_changed)
        box.Add(self.sample_title, 0, wx.EXPAND | wx.ALL, 6)
        self.sample_body = wx.TextCtrl(
            box.GetStaticBox(),
            value="Jehová es mi pastor; nada me faltará.",
            style=wx.TE_MULTILINE,
            size=(-1, 70),
        )
        self.sample_body.Bind(wx.EVT_TEXT, self._on_sample_changed)
        box.Add(self.sample_body, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
        return box

    def _build_background_box(self, parent: wx.Window) -> wx.StaticBoxSizer:
        box = wx.StaticBoxSizer(wx.VERTICAL, parent, "Fondo")
        self.background_list = wx.ListBox(box.GetStaticBox(), style=wx.LB_SINGLE)
        self.background_list.Bind(wx.EVT_LISTBOX, self._on_background_select)
        box.Add(self.background_list, 1, wx.EXPAND | wx.ALL, 6)
        self.background_status = wx.StaticText(box.GetStaticBox(), label="")
        self.background_status.SetForegroundColour(
            wx.SystemSettings.GetColour(wx.SYS_COLOUR_GRAYTEXT)
        )
        box.Add(self.background_status, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)

        buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.use_background_btn = wx.Button(box.GetStaticBox(), label="Usar fondo")
        self.use_background_btn.Bind(wx.EVT_BUTTON, self._use_background)
        self.clear_background_btn = wx.Button(
            box.GetStaticBox(),
            label="Quitar",
        )
        self.clear_background_btn.Bind(wx.EVT_BUTTON, self._clear_background)
        buttons.Add(self.use_background_btn, 0, wx.RIGHT, 6)
        buttons.Add(self.clear_background_btn, 0)
        box.Add(buttons, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)

        more = wx.BoxSizer(wx.HORIZONTAL)
        choose_btn = wx.Button(box.GetStaticBox(), label="Elegir imagen…")
        choose_btn.Bind(wx.EVT_BUTTON, self._choose_image)
        generate_btn = wx.Button(box.GetStaticBox(), label="Generar fondo…")
        generate_btn.Bind(wx.EVT_BUTTON, self._open_generator)
        more.Add(choose_btn, 0, wx.RIGHT, 6)
        more.Add(generate_btn, 0)
        box.Add(more, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
        return box

    # ---- Estilo -------------------------------------

    @staticmethod
    def _alignment_index(value: str) -> int:
        for index, (key, _label) in enumerate(ALIGNMENTS):
            if key == value:
                return index
        return 1

    def _populate_style(self, style: TextStyle) -> None:
        choices = filter_text_fonts(wx.FontEnumerator.GetFacenames())
        if style.font_family not in choices:
            fallback = TextStyle().font_family
            style = style.with_updates(font_family=fallback)
            self.style_status.SetLabel(
                f"Fuente no disponible para texto; se usa {fallback}"
            )
        self.font_choice.Set(choices)
        self.font_choice.SetValue(style.font_family)
        self._style = style
        self.title_size.SetValue(style.title_size)
        self.body_size.SetValue(style.body_size)
        self.color_picker.SetColour(wx.Colour(style.color))
        self.title_bold.SetValue(style.title_bold)
        self.body_bold.SetValue(style.body_bold)
        self.italic.SetValue(style.italic)
        self.alignment.SetSelection(self._alignment_index(style.alignment))
        self.outline.SetValue(style.outline)
        self.shadow.SetValue(style.shadow)
        self.margin_h.SetValue(style.margin_h)
        self.margin_v.SetValue(style.margin_v)
        self._update_preview(style)

    def _collect_style(self) -> TextStyle | None:
        colour = self.color_picker.GetColour()
        alignment = ALIGNMENTS[self.alignment.GetSelection()][0]
        font = self.font_choice.GetValue()
        try:
            style = TextStyle(
                font_family=font or self._style.font_family,
                title_size=self.title_size.GetValue(),
                body_size=self.body_size.GetValue(),
                color=f"#{colour.Red():02X}{colour.Green():02X}{colour.Blue():02X}",
                title_bold=self.title_bold.GetValue(),
                body_bold=self.body_bold.GetValue(),
                italic=self.italic.GetValue(),
                alignment=alignment,
                outline=self.outline.GetValue(),
                shadow=self.shadow.GetValue(),
                margin_h=self.margin_h.GetValue(),
                margin_v=self.margin_v.GetValue(),
            )
            style.validate()
        except ValueError as exc:
            self.style_status.SetLabel(str(exc))
            return None
        return style

    def _on_style_changed(self, _event: wx.CommandEvent) -> None:
        style = self._collect_style()
        if style is None:
            return
        self._style = style
        self._update_preview(style)
        self._save_timer.StartOnce(300)

    def _on_sample_changed(self, _event: wx.CommandEvent) -> None:
        self._update_preview(self._style)

    def _update_preview(self, style: TextStyle | None = None) -> None:
        style = style or self._collect_style()
        if style is None:
            return
        self.preview.set_style(style)
        self.preview.set_text(
            self.sample_title.GetValue(),
            self.sample_body.GetValue(),
        )

    def _save_style(self, _event: wx.Event | None = None) -> None:
        style = self._collect_style()
        if style is None:
            return
        try:
            self.ctx.text_style_store.save(style)
        except AppError as exc:
            self.style_status.SetLabel(str(exc))
            return
        self._style = self.ctx.text_style_store.current
        self.style_status.SetLabel("Estilo guardado")

    def _apply_style(self, _event: wx.CommandEvent | None = None) -> None:
        self._save_style()
        self.ctx.show_status("Estilo aplicado a todos los textos")

    def _test_on_screen(self, _event: wx.CommandEvent) -> None:
        style = self._collect_style()
        if style is None:
            return
        try:
            self.ctx.text_style_store.save(style)
        except AppError as exc:
            self.style_status.SetLabel(str(exc))
            return
        title = self.sample_title.GetValue().strip() or "Texto de prueba"
        body = self.sample_body.GetValue().strip() or "Contenido de prueba"
        self.ctx.app.show_text(
            title,
            body,
            kind=ItemKind.TEXT,
            background=self.ctx.background_settings.current,
            style=style,
        )
        self.ctx.show_status("Texto de prueba proyectado")

    def _reset_style(self, _event: wx.CommandEvent) -> None:
        self._populate_style(TextStyle())
        self._save_style()

    # ---- Fondos -------------------------------------

    def refresh_backgrounds(self, select: Path | None = None) -> None:
        current = select or (
            self._selected_background.path
            if self._selected_background is not None
            else None
        )
        self._assets = discover_backgrounds(
            [
                self.ctx.backgrounds_dir,
                self.ctx.legacy_backgrounds_dir,
            ]
        )
        labels = []
        for asset in self._assets:
            marker = (
                "★ " if str(asset.path) == self.ctx.background_settings.current else ""
            )
            kind = "Video" if asset.is_video else "Imagen"
            labels.append(f"{marker}{asset.path.name} · {kind}")
        self.background_list.Set(labels)
        self._update_background_status()
        if not self._assets:
            self._selected_background = None
            self.preview.set_background_image(None)
            self._update_background_buttons()
            return

        default_path = (
            Path(self.ctx.background_settings.current)
            if self.ctx.background_settings.current
            else None
        )
        target = current or default_path
        index = next(
            (index for index, asset in enumerate(self._assets) if asset.path == target),
            0,
        )
        self.background_list.SetSelection(index)
        self._selected_background = self._assets[index]
        self._update_background_buttons()
        if self.IsShownOnScreen():
            self._load_background_preview(self._assets[index])

    def activate(self) -> None:
        if self._selected_background is not None:
            self._load_background_preview(self._selected_background)

    def _update_background_status(self) -> None:
        current = self.ctx.background_settings.current
        if current:
            self.background_status.SetLabel(f"Fondo activo: {Path(current).name}")
        else:
            self.background_status.SetLabel("Fondo activo: ninguno (texto sobre negro)")

    def _update_background_buttons(self) -> None:
        selected = self._selected_background is not None
        self.use_background_btn.Enable(selected)
        self.clear_background_btn.Enable(bool(self.ctx.background_settings.current))

    def _on_background_select(self, _event: wx.CommandEvent) -> None:
        index = self.background_list.GetSelection()
        if index == wx.NOT_FOUND or index >= len(self._assets):
            return
        self._selected_background = self._assets[index]
        self._update_background_buttons()
        self._load_background_preview(self._assets[index])

    def _load_background_preview(self, asset: BackgroundAsset) -> None:
        if not asset.is_video:
            image = wx.Image(str(asset.path), wx.BITMAP_TYPE_ANY)
            if image.IsOk():
                self.preview.set_background_image(image)
            else:
                self.background_status.SetLabel(f"No se pudo abrir {asset.path.name}")
            return
        self._preview_task = self.ctx.tasks.submit(
            "lyrics-background-preview",
            lambda _token: extract_preview(asset.path, self.ctx.cache_dir),
            lambda result: self._background_preview_ready(asset, result),
            name="lyrics-background",
        )
        if self._preview_task is None:
            self.background_status.SetLabel("No se pudo iniciar la vista previa")

    def _background_preview_ready(
        self,
        asset: BackgroundAsset,
        result: TaskResult[Path],
    ) -> None:
        if (
            self._selected_background is None
            or self._selected_background.path != asset.path
        ):
            return
        if not result.ok or result.value is None:
            self.background_status.SetLabel(
                f"No se pudo previsualizar {asset.path.name}"
            )
            return
        image = wx.Image(str(result.value), wx.BITMAP_TYPE_ANY)
        if image.IsOk():
            self.preview.set_background_image(image)

    def _use_background(self, _event: wx.CommandEvent) -> None:
        if self._selected_background is None:
            return
        try:
            self.ctx.background_settings.set(self._selected_background.path)
        except AppError as exc:
            self.background_status.SetLabel(str(exc))
            return
        self.refresh_backgrounds(select=self._selected_background.path)
        self.ctx.show_status(
            f"Fondo para textos: {self._selected_background.path.name}"
        )

    def _clear_background(self, _event: wx.CommandEvent) -> None:
        try:
            self.ctx.background_settings.set(None)
        except AppError as exc:
            self.background_status.SetLabel(str(exc))
            return
        self.preview.set_background_image(None)
        self.refresh_backgrounds()
        self.ctx.show_status("Fondo para textos desactivado")

    def _choose_image(self, _event: wx.CommandEvent) -> None:
        dialog = wx.FileDialog(
            self,
            "Elegir imagen de fondo",
            defaultDir=str(self.ctx.backgrounds_dir),
            wildcard=IMAGE_WILDCARD,
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
        )
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            source = Path(dialog.GetPath())
        finally:
            dialog.Destroy()
        try:
            destination = import_background(source, self.ctx.backgrounds_dir)
            self.ctx.background_settings.set(destination)
        except (OSError, AppError) as exc:
            wx.MessageBox(
                str(exc),
                "No se pudo agregar la imagen",
                wx.OK | wx.ICON_ERROR,
                self,
            )
            return
        self.refresh_backgrounds(select=destination)
        self.ctx.show_status(f"Fondo agregado: {destination.name}")

    def _open_generator(self, _event: wx.CommandEvent) -> None:
        dialog = BackgroundGeneratorDialog(self, self.ctx)
        try:
            dialog.ShowModal()
            generated = dialog.generated_path
        finally:
            dialog.Destroy()
        if generated is None:
            return
        try:
            self.ctx.background_settings.set(generated)
        except AppError as exc:
            self.background_status.SetLabel(str(exc))
            return
        self.refresh_backgrounds(select=generated)
        self.ctx.show_status(f"Fondo generado y activado: {generated.name}")

    def close(self) -> None:
        self._save_timer.Stop()
        self.ctx.tasks.cancel(self._preview_task)
