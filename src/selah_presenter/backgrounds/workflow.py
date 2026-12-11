"""Generación de fondos desde la UI, sin depender de wx."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

from .encode import DEFAULT_ENCODE_TIMEOUT, VideoWriter, write_png
from .palettes import DEFAULT_PALETTE, resolve_colors
from .renderer import GLRenderer, RenderSettings
from .scenes import DEFAULT_SCENE, get_scene

MAX_DURATION = 600.0
MAX_FPS = 240
MAX_FRAMES = 200_000


def _slug_number(value: float) -> str:
    return f"{value:g}".replace(".", "p").replace("-", "m")


@dataclass(frozen=True)
class BackgroundRequest:
    scene: str = DEFAULT_SCENE
    palette: str = DEFAULT_PALETTE
    seed: float = 0.0
    width: int = 1280
    height: int = 720
    duration: float = 6.0
    fps: int = 30
    phase: float = 0.35

    def settings(self) -> RenderSettings:
        scene = get_scene(self.scene)
        colors = resolve_colors(self.palette)
        defaults = scene.defaults
        settings = RenderSettings(
            width=self.width,
            height=self.height,
            colors=colors,
            seed=self.seed,
            zoom=1.0,
            detail=int(defaults["detail"]),
            safe=defaults["safe"],
            vignette=defaults["vignette"],
            grain=defaults["grain"],
        )
        settings.validate()
        return settings

    def validate(self) -> None:
        try:
            self.settings()
        except KeyError as exc:
            raise ValueError(str(exc)) from exc
        if not math.isfinite(self.phase) or not 0.0 <= self.phase <= 1.0:
            raise ValueError("la fase debe estar entre 0 y 1")
        if not math.isfinite(self.duration) or not 0 < self.duration <= MAX_DURATION:
            raise ValueError(f"la duración debe estar entre 0 y {MAX_DURATION:g}")
        if not 1 <= self.fps <= MAX_FPS:
            raise ValueError(f"fps debe estar entre 1 y {MAX_FPS}")
        total = max(2, round(self.duration * self.fps))
        if total > MAX_FRAMES:
            raise ValueError(f"la salida tendría demasiados frames: {total}")

    def output_name(self, suffix: str) -> str:
        parts = [
            self.scene,
            self.palette,
            f"s{_slug_number(self.seed)}",
            f"{self.width}x{self.height}",
        ]
        if suffix == ".png":
            parts.append(f"p{_slug_number(self.phase)}")
        else:
            parts.extend((f"{self.fps}fps", f"{_slug_number(self.duration)}s"))
        return "-".join(parts) + suffix


def render_still(request: BackgroundRequest, output: Path | str) -> Path:
    request.validate()
    settings = request.settings()
    scene = get_scene(request.scene)
    destination = Path(output)
    with GLRenderer(scene, settings) as renderer:
        frame = renderer.render(request.phase)
    write_png(destination, frame, settings.width, settings.height)
    return destination


def render_video(
    request: BackgroundRequest,
    output: Path | str,
    *,
    crf: int = 20,
    x264_preset: str = "medium",
    timeout: float = DEFAULT_ENCODE_TIMEOUT,
) -> Path:
    request.validate()
    settings = request.settings()
    scene = get_scene(request.scene)
    destination = Path(output)
    total = max(2, round(request.duration * request.fps))
    with (
        GLRenderer(scene, settings) as renderer,
        VideoWriter(
            destination,
            settings.width,
            settings.height,
            request.fps,
            crf=crf,
            x264_preset=x264_preset,
            timeout=timeout,
        ) as writer,
    ):
        for index in range(total):
            writer.write(renderer.render(index / total))
    return destination
