"""Punto de entrada de la aplicación."""

from __future__ import annotations

import argparse
import sys

from .config import DATA_ROOT, EXT_XML_PATH, LOG_PATH
from .instance import send_message
from .logging_setup import configure_logging, install_exception_hooks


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

    logger = configure_logging(LOG_PATH)
    install_exception_hooks(logger)
    logger.info("Iniciando Selah Presenter; datos en %s", DATA_ROOT)

    # Se intenta antes de crear wx: si ya hay una instancia, esta termina acá.
    payload = (
        {"action": "enqueue", "targets": targets} if targets else {"action": "activate"}
    )
    if send_message(payload):
        logger.info("Solicitud reenviada a la instancia en ejecución")
        print("Reenviado a la instancia en ejecución.", file=sys.stderr)
        return

    # Import diferido: el reenvío no necesita cargar wx ni GTK.
    import wx

    from .ui.main_frame import MainFrame

    app = wx.App(False)

    if not EXT_XML_PATH.exists():
        logger.error("No se encontró el himnario en %s", EXT_XML_PATH)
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
    logger.info("Selah Presenter finalizado")
