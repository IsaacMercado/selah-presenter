"""Punto de entrada de la aplicación."""

from __future__ import annotations

import argparse
import queue
import sys

from .instance import (
    DeliveryResult,
    InstanceServerGroup,
    ProcessLock,
    StartupResult,
    acquire_primary,
    default_address,
    default_lock_path,
    deliver_message,
    legacy_address,
)
from .logging_setup import configure_logging, install_exception_hooks
from .paths import AppPaths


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

    paths = AppPaths.discover()
    logger = configure_logging(paths.log_path)
    install_exception_hooks(logger)
    logger.info(
        "Iniciando Selah Presenter; datos de usuario en %s; medios en %s",
        paths.user_data_dir,
        paths.media_root,
    )
    try:
        paths.prepare(logger)
    except OSError as exc:
        logger.exception("No se pudieron preparar las rutas de la aplicación")
        print(f"No se pudieron crear las carpetas de datos: {exc}", file=sys.stderr)
        return

    payload = (
        {"action": "enqueue", "targets": targets} if targets else {"action": "activate"}
    )
    address = default_address(paths.user_data_dir)
    old_address = legacy_address(paths.media_root)
    lock = ProcessLock(default_lock_path(paths.user_data_dir))
    server: InstanceServerGroup | None = None
    addresses = (address, old_address)

    try:
        startup = acquire_primary(lock, payload, addresses)
        if startup is StartupResult.FORWARDED:
            logger.info("Solicitud reenviada a la instancia en ejecución")
            print("Reenviado a la instancia en ejecución.", file=sys.stderr)
            return
        if startup is StartupResult.UNAVAILABLE:
            logger.error("Otra instancia mantiene los datos pero no responde")
            print(
                "Otra instancia está en ejecución pero no responde. "
                "Ciérrala antes de volver a intentar.",
                file=sys.stderr,
            )
            return

        # Una versión anterior no conoce este lock. Si sigue viva, se le
        # reenvía el pedido y se libera el lock sin abrir una segunda UI.
        if deliver_message(payload, address=old_address) is DeliveryResult.SENT:
            logger.info("Solicitud reenviada a una versión anterior en ejecución")
            print(
                "Reenviado a una versión anterior de Selah Presenter.",
                file=sys.stderr,
            )
            return

        inbox: queue.SimpleQueue[dict] = queue.SimpleQueue()
        server = InstanceServerGroup(
            inbox.put,
            addresses=(address,),
            legacy_addresses=(old_address,),
        )
        if not server.start():
            for address in addresses:
                if deliver_message(payload, address=address) is DeliveryResult.SENT:
                    logger.info("Solicitud reenviada tras fallar el listener")
                    print(
                        "Reenviado a la instancia en ejecución.",
                        file=sys.stderr,
                    )
                    return
            logger.error("No se pudo iniciar el canal de instancia única")
            print(
                "No se pudo iniciar el canal de instancia única; "
                "no se abrirá una segunda ventana.",
                file=sys.stderr,
            )
            return

        # Import diferido: el reenvío no necesita cargar wx ni GTK.
        import wx

        from .ui.main_frame import MainFrame

        app = wx.App(False)

        if not paths.ext_xml_path.exists():
            logger.error("No se encontró el himnario en %s", paths.ext_xml_path)
            wx.MessageBox(
                f"No se encontró el himnario en:\n{paths.ext_xml_path}\n\n"
                f"Data root actual: {paths.media_root}\n"
                "Define SELAH_PRESENTER_DATA con la ruta correcta.",
                "Selah Presenter",
                wx.OK | wx.ICON_ERROR,
            )
            return

        frame = MainFrame(
            initial_targets=targets,
            instance_inbox=inbox,
            paths=paths,
        )
        frame.Show()
        app.MainLoop()
        logger.info("Selah Presenter finalizado")
    finally:
        if server is not None:
            server.close()
        lock.release()
