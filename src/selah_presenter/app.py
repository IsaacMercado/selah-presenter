"""Punto de entrada de la aplicación."""

from __future__ import annotations

import argparse
import sys

from .config import DATA_ROOT, EXT_XML_PATH
from .instance import send_message


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="selah-presenter",
        description=(
            "Himnario, citas y videos. Los archivos, URLs o listas indicados "
            "se agregan al historial de la instancia abierta."
        ),
    )
    parser.add_argument(
        "targets",
        nargs="*",
        metavar="ARCHIVO",
        help="video, URL de YouTube o lista .json para agregar al historial",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    targets = [str(target) for target in args.targets]

    # Se intenta antes de crear wx: si ya hay una instancia, esta termina acá.
    payload = (
        {"action": "enqueue", "targets": targets} if targets else {"action": "activate"}
    )
    if send_message(payload):
        print("Reenviado a la instancia en ejecución.", file=sys.stderr)
        return

    # Import diferido: el reenvío no necesita cargar wx ni GTK.
    import wx

    from .ui.main_frame import MainFrame

    app = wx.App(False)

    if not EXT_XML_PATH.exists():
        wx.MessageBox(
            f"No se encontró el himnario en:\n{EXT_XML_PATH}\n\n"
            f"Data root actual: {DATA_ROOT}\n"
            "Define SELAH_PRESENTER_DATA con la ruta correcta.",
            "Selah Presenter",
            wx.OK | wx.ICON_ERROR,
        )
        return

    frame = MainFrame(initial_targets=targets)
    frame.Show()
    app.MainLoop()
