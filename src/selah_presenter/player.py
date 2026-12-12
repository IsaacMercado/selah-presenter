"""Reproducción de audio con mpv.

La detección de libmpv sigue el patrón probado en `../himnario/main_mpv.py`:
se envuelve ``ctypes.util.find_library`` para localizarla en Homebrew.
"""

from __future__ import annotations

import contextlib
import ctypes.util
import importlib
import os
import subprocess
import sys
from pathlib import Path

_ORIGINAL_FIND_LIBRARY = ctypes.util.find_library


def _brew_prefix() -> str | None:
    try:
        return subprocess.run(
            ["brew", "--prefix"],
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        ).stdout.strip()
    except (
        FileNotFoundError,
        subprocess.CalledProcessError,
        subprocess.TimeoutExpired,
    ):
        return None


def _find_library_wrapper(name: str) -> str | None:
    if library := _ORIGINAL_FIND_LIBRARY(name):
        return library

    if brew_prefix := _brew_prefix():
        brew_prefix_lib = Path(brew_prefix).resolve() / "lib"
        os.environ["LD_LIBRARY_PATH"] = (
            f"{brew_prefix_lib}:{os.environ.get('LD_LIBRARY_PATH', '')}"
        )

        if library := _ORIGINAL_FIND_LIBRARY(name):
            if os.path.exists(library):
                return library
            if (brew_prefix_lib / library).exists():
                return str(brew_prefix_lib / library)

    return None


def _load_mpv_module() -> object:
    """Importa python-mpv con el wrapper de Homebrew, sin dejar estado global."""
    previous_ld_path = os.environ.get("LD_LIBRARY_PATH")
    ctypes.util.find_library = _find_library_wrapper
    try:
        return importlib.import_module("mpv")
    finally:
        ctypes.util.find_library = _ORIGINAL_FIND_LIBRARY
        if previous_ld_path is None:
            os.environ.pop("LD_LIBRARY_PATH", None)
        else:
            os.environ["LD_LIBRARY_PATH"] = previous_ld_path


try:
    mpv = _load_mpv_module()

    HAVE_MPV = True
    MPV_ERROR: str | None = None
except (ImportError, OSError) as exc:  # pragma: no cover - depende del sistema
    mpv = None
    HAVE_MPV = False
    MPV_ERROR = str(exc)


def _event_reason(event: object) -> str:
    try:
        payload = event.as_dict()  # type: ignore[attr-defined]
        reason = payload.get("reason") or ""
        if isinstance(reason, bytes):
            reason = reason.decode("utf-8", "replace")
        return str(reason)
    except Exception:  # noqa: BLE001 - evento inesperado
        return "error"


class MPVAudio:
    """Reproductor de audio sin ventana."""

    def __init__(self, volume: int = 60) -> None:
        self.core = None
        self.error = MPV_ERROR
        self.end_reason: str | None = None
        if not HAVE_MPV:
            return
        try:
            self.core = mpv.MPV(ytdl=False, video=False)
            self.core.volume = volume
            self.core.event_callback("end-file")(self._handle_end_file)
        except Exception as exc:  # noqa: BLE001 - libmpv puede fallar de muchas formas
            self.core = None
            self.error = str(exc)

    def _handle_end_file(self, event: object) -> None:
        self.end_reason = _event_reason(event)

    @property
    def available(self) -> bool:
        return self.core is not None

    @property
    def paused(self) -> bool:
        if self.core is None:
            return False
        try:
            return bool(self.core.pause)
        except Exception:  # noqa: BLE001
            return False

    def play(self, path: str) -> bool:
        if self.core is None:
            return False
        try:
            self.end_reason = None
            self.error = None
            self.core.pause = False
            self.core.play(str(path))
            return True
        except Exception as exc:  # noqa: BLE001
            self.error = str(exc)
            return False

    @property
    def is_playing(self) -> bool:
        if self.core is None:
            return False
        try:
            return not self.core.pause and self.core.time_pos is not None
        except Exception:  # noqa: BLE001
            return False

    def pause(self) -> None:
        if self.core is not None:
            self.core.pause = True

    def unpause(self) -> None:
        if self.core is not None:
            self.core.pause = False

    def toggle_pause(self) -> None:
        if self.core is None:
            return
        with contextlib.suppress(Exception):
            self.core.pause = not self.core.pause

    def stop(self) -> None:
        if self.core is not None:
            self.core.stop()

    def set_volume(self, percent: float) -> None:
        if self.core is not None:
            self.core.volume = int(max(0, min(100, percent)))

    def seek(self, seconds: float) -> None:
        if self.core is None:
            return
        with contextlib.suppress(Exception):
            self.core.seek(float(seconds), reference="absolute")

    def position(self) -> float | None:
        if self.core is None:
            return None
        try:
            return float(self.core.time_pos)
        except Exception:  # noqa: BLE001
            return None

    def duration(self) -> float | None:
        if self.core is None:
            return None
        try:
            return float(self.core.duration)
        except Exception:  # noqa: BLE001
            return None

    def close(self) -> None:
        if self.core is not None:
            with contextlib.suppress(Exception):
                self.core.terminate()
            self.core = None


def can_embed() -> bool:
    """`wid` solo permite incrustar en X11/XWayland (Linux)."""
    if not sys.platform.startswith("linux"):
        return False
    return "x11" in os.environ.get("GDK_BACKEND", "")


class MPVVideo:
    """Reproductor mpv: ventana propia o incrustado con ``wid`` (X11)."""

    def __init__(self, wid: int | None = None) -> None:
        self.core = None
        self.error = MPV_ERROR
        self.end_reason: str | None = None
        if not HAVE_MPV:
            return

        embedded = wid is not None
        base: dict = {
            "ytdl": True,
            "keep_open": False,
            # El ASS define fuente, tamaño, color y sombra. Si mpv tiene
            # configurado sub-ass-override=force/strip, el texto pierde todo.
            "sub_ass_override": "no",
            "sub_auto": False,
            "sub_visibility": True,
            # En una ventana propia se dejan los atajos de mpv (ESC/q cierran).
            # Incrustado el teclado lo maneja wx para no perder el foco.
            "input_default_bindings": not embedded,
            "input_vo_keyboard": not embedded,
        }
        if embedded:
            base["wid"] = int(wid)
            base["osc"] = False

        if sys.platform.startswith("linux") and wid is not None:
            configs = [
                {**base, "vo": "gpu,x11,xv", "gpu_context": "x11egl"},
                {**base, "vo": "gpu,x11,xv", "gpu_context": "x11vk"},
                {**base, "vo": "x11"},
                base,
            ]
        else:
            configs = [base]

        for config in configs:
            try:
                self.core = mpv.MPV(**config)
                self.core.volume = 70
                break
            except Exception as exc:  # noqa: BLE001 - libmpv puede fallar
                self.core = None
                self.error = str(exc)

        if self.core is not None:
            with contextlib.suppress(Exception):
                self.core.event_callback("end-file")(self._handle_end_file)

    def _handle_end_file(self, event: object) -> None:
        self.end_reason = _event_reason(event)

    @property
    def available(self) -> bool:
        return self.core is not None

    def play(
        self,
        target: str,
        fullscreen: bool = False,
        display: int = 0,
        ytdl_format: str | None = None,
        *,
        loop: bool = False,
        muted: bool = False,
        subtitles: str | None = None,
    ) -> bool:
        if self.core is None:
            return False
        try:
            self.end_reason = None
            self.error = None
            with contextlib.suppress(Exception):
                self.core.ytdl_format = ytdl_format or ""
            with contextlib.suppress(Exception):
                self.core.fs_screen = int(display)
            with contextlib.suppress(Exception):
                self.core.loop_file = "inf" if loop else "no"
            with contextlib.suppress(Exception):
                self.core.mute = muted
            with contextlib.suppress(Exception):
                self.core.sub_ass_override = "no"
            with contextlib.suppress(Exception):
                self.core.sub_scale = 1.0
            with contextlib.suppress(Exception):
                self.core.sub_visibility = True
            with contextlib.suppress(Exception):
                self.core.command("sub-remove")
            self.core.pause = False
            self.core.play(target)
            if subtitles:
                try:
                    self.core.command("sub-add", subtitles, "select")
                except Exception as exc:  # noqa: BLE001
                    self.error = f"no se pudo cargar el texto ASS: {exc}"
                    self.stop()
                    return False
            if fullscreen:
                self.core.fullscreen = True
            return True
        except Exception as exc:  # noqa: BLE001
            self.error = str(exc)
            return False

    def bind_escape(self, callback: object) -> None:
        """Ejecuta ``callback`` con ESC o Q dentro del video incrustado."""
        if self.core is None:
            return
        for key in ("ESC", "q"):

            def handler(func: object = callback) -> None:
                func()  # type: ignore[operator]

            with contextlib.suppress(Exception):
                self.core.on_key_press(key)(handler)  # type: ignore[operator]

    @property
    def core_idle(self) -> bool:
        if self.core is None:
            return True
        try:
            return bool(self.core.core_idle)
        except Exception:  # noqa: BLE001
            return True

    @property
    def buffering(self) -> bool:
        if self.core is None:
            return False
        try:
            if self.core.paused_for_cache:
                return True
            state = self.core.cache_buffering_state
            return state is not None and float(state) < 100
        except Exception:  # noqa: BLE001
            return False

    @property
    def eof_reached(self) -> bool:
        if self.core is None:
            return False
        try:
            return bool(self.core.eof_reached)
        except Exception:  # noqa: BLE001
            return False

    @property
    def video_height(self) -> int | None:
        if self.core is None:
            return None
        try:
            params = self.core.video_params
        except Exception:  # noqa: BLE001
            return None
        if not params:
            return None
        height = params.get("h")
        return int(height) if height else None

    @property
    def is_playing(self) -> bool:
        if self.core is None:
            return False
        try:
            return not self.core.pause and self.core.time_pos is not None
        except Exception:  # noqa: BLE001
            return False

    @property
    def paused(self) -> bool:
        if self.core is None:
            return False
        try:
            return bool(self.core.pause)
        except Exception:  # noqa: BLE001
            return False

    def pause(self) -> None:
        if self.core is not None:
            self.core.pause = True

    def unpause(self) -> None:
        if self.core is not None:
            self.core.pause = False

    def toggle_pause(self) -> None:
        if self.core is None:
            return
        with contextlib.suppress(Exception):
            self.core.pause = not self.core.pause

    def stop(self) -> None:
        if self.core is None:
            return
        with contextlib.suppress(Exception):
            self.core.stop()
            self.core.fullscreen = False

    def set_volume(self, percent: float) -> None:
        if self.core is not None:
            self.core.volume = int(max(0, min(100, percent)))

    def seek(self, seconds: float) -> None:
        if self.core is None:
            return
        with contextlib.suppress(Exception):
            self.core.seek(float(seconds), reference="absolute")

    def position(self) -> float | None:
        if self.core is None:
            return None
        try:
            return float(self.core.time_pos)
        except Exception:  # noqa: BLE001
            return None

    def duration(self) -> float | None:
        if self.core is None:
            return None
        try:
            return float(self.core.duration)
        except Exception:  # noqa: BLE001
            return None

    def close(self) -> None:
        if self.core is not None:
            with contextlib.suppress(Exception):
                self.core.terminate()
            self.core = None
