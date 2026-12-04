import os
import sys
from collections.abc import Sequence

# mpv solo puede incrustar video con `wid` en X11/XWayland. En GNOME/Wayland
# wxGTK usa Wayland por defecto, así que forzamos X11 salvo que se pida lo
# contrario con SELAH_PRESENTER_NATIVE_WAYLAND=1.
_native_wayland = os.environ.get(
    "SELAH_PRESENTER_NATIVE_WAYLAND",
    os.environ.get("HIMNARIO_NATIVE_WAYLAND"),
)
if sys.platform.startswith("linux"):
    if _native_wayland == "1":
        if os.environ.get("WAYLAND_DISPLAY"):
            os.environ["GDK_BACKEND"] = "wayland"
    else:
        # Se fuerza X11 (aunque el entorno ya diga wayland) para que `wid`
        # funcione. Para Wayland nativo: SELAH_PRESENTER_NATIVE_WAYLAND=1.
        os.environ["GDK_BACKEND"] = "x11"


def main(argv: Sequence[str] | None = None) -> None:
    # Import diferido: permite reenviar a otra instancia (o usar submódulos sin
    # GUI, como ``python -m selah_presenter.backgrounds``) sin cargar wx.
    from .app import main as run_app

    run_app(None if argv is None else list(argv))


__all__ = ["main"]
