"""Renderizado offline con moderngl: shader → framebuffer → bytes RGB."""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass, field
from typing import Any, Self

from .scenes import HEADER, VERTEX_SHADER, Scene

MAX_DIMENSION = 7680


def _load_moderngl() -> Any:
    try:
        import moderngl
    except ImportError as exc:  # pragma: no cover - depende del entorno
        raise RuntimeError(
            "Falta moderngl. Instalá el grupo dev: ./scripts/uv sync"
        ) from exc
    return moderngl


def _backend_candidates() -> list[str | None]:
    if sys.platform.startswith("linux"):
        return ["egl", "glx", None]
    if sys.platform == "win32":
        return ["wgl", None]
    return ["cgl", None]


def create_context() -> Any:
    """Crea un contexto OpenGL standalone, sin ventana.

    En Linux intenta EGL (headless, sin X) y cae a GLX. En Windows usa WGL y en
    macOS CGL. Si ningún backend funciona, el error incluye lo que dijo cada uno.
    """
    moderngl = _load_moderngl()
    errors: list[str] = []
    for backend in _backend_candidates():
        try:
            if backend is None:
                return moderngl.create_standalone_context()
            return moderngl.create_standalone_context(backend=backend)
        except Exception as exc:  # noqa: BLE001 - se reportan todos los backends
            errors.append(f"{backend or 'default'}: {type(exc).__name__}: {exc}")
    detail = "\n  ".join(errors)
    raise RuntimeError(f"No se pudo crear un contexto OpenGL headless:\n  {detail}")


@dataclass(frozen=True)
class RenderSettings:
    width: int = 1920
    height: int = 1080
    colors: tuple[tuple[float, float, float], ...] = field(default_factory=tuple)
    seed: float = 0.0
    zoom: float = 1.0
    detail: int = 4
    safe: float = 0.35
    vignette: float = 0.45
    grain: float = 0.02

    @property
    def frame_size(self) -> int:
        return self.width * self.height * 3

    def validate(self) -> None:
        if not (0 < self.width <= MAX_DIMENSION and 0 < self.height <= MAX_DIMENSION):
            raise ValueError(f"el tamaño debe estar entre 1 y {MAX_DIMENSION}")
        if self.width % 2 or self.height % 2:
            raise ValueError("ancho y alto deben ser pares (yuv420p)")
        if len(self.colors) != 4:
            raise ValueError(f"se esperaban 4 colores, llegaron {len(self.colors)}")
        for color in self.colors:
            if len(color) != 3 or not all(
                math.isfinite(channel) and 0.0 <= channel <= 1.0 for channel in color
            ):
                raise ValueError(f"color inválido: {color!r}")
        if not math.isfinite(self.seed):
            raise ValueError("seed debe ser finito")
        if not math.isfinite(self.zoom) or not 0.05 <= self.zoom <= 10.0:
            raise ValueError("zoom debe estar entre 0.05 y 10")
        if not 1 <= self.detail <= 6:
            raise ValueError("detail debe estar entre 1 y 6")
        for name, value in (
            ("safe", self.safe),
            ("vignette", self.vignette),
            ("grain", self.grain),
        ):
            if not math.isfinite(value) or not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} debe estar entre 0 y 1")


class GLRenderer:
    """Renderiza una escena a frames RGB de tamaño fijo.

    ``render(phase)`` acepta ``phase`` en 0..1; ``phase = 1.0`` produce el mismo
    frame que ``0.0``, que es lo que cierra el bucle.
    """

    def __init__(self, scene: Scene, settings: RenderSettings) -> None:
        moderngl = _load_moderngl()
        self._moderngl = moderngl
        self.scene = scene
        self.settings = settings
        settings.validate()

        self.ctx = create_context()
        try:
            self.program = self.ctx.program(
                vertex_shader=VERTEX_SHADER,
                fragment_shader=HEADER + scene.fragment,
            )
            self.texture = self.ctx.texture((settings.width, settings.height), 3)
            self.framebuffer = self.ctx.framebuffer(color_attachments=[self.texture])
            self.vertex_array = self.ctx.vertex_array(self.program, [])
        except Exception:
            self.ctx.release()
            raise

        self._apply_constants()

    def _uniform(self, name: str, value: Any) -> None:
        try:
            uniform = self.program[name]
        except KeyError:
            return  # el compilador lo eliminó por no usarse en esta escena
        uniform.value = value

    def _apply_constants(self) -> None:
        settings = self.settings
        self._uniform("u_resolution", (float(settings.width), float(settings.height)))
        self._uniform("u_seed", float(settings.seed))
        self._uniform("u_zoom", float(settings.zoom))
        self._uniform("u_detail", float(settings.detail))
        self._uniform("u_safe", float(settings.safe))
        self._uniform("u_vignette", float(settings.vignette))
        self._uniform("u_grain", float(settings.grain))
        names = ("u_c0", "u_c1", "u_c2", "u_c3")
        for name, color in zip(names, settings.colors, strict=True):
            self._uniform(name, color)

    def render(self, phase: float) -> bytes:
        self._uniform("u_phase", float(phase % 1.0))
        self.framebuffer.use()
        self.vertex_array.render(self._moderngl.TRIANGLES, vertices=3)
        return self.framebuffer.read(components=3, alignment=1)

    def close(self) -> None:
        self.vertex_array.release()
        self.framebuffer.release()
        self.texture.release()
        self.program.release()
        self.ctx.release()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()
