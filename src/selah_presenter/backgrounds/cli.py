"""CLI del generador de fondos.

python -m selah_presenter.backgrounds list
python -m selah_presenter.backgrounds still aurora --out /tmp/aurora.png
python -m selah_presenter.backgrounds generate aurora --palette dusk
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .encode import VideoWriter, write_png
from .palettes import DEFAULT_PALETTE, PALETTES, resolve_colors
from .renderer import GLRenderer, RenderSettings
from .scenes import DEFAULT_SCENE, SCENES, Scene, get_scene

DEFAULT_SIZE = "1920x1080"
DEFAULT_DURATION = 12.0
DEFAULT_FPS = 30


def _parse_size(value: str) -> tuple[int, int]:
    parts = value.lower().replace("×", "x").split("x")
    if len(parts) != 2:
        raise argparse.ArgumentTypeError("el tamaño debe ser ANCHOxALTO, ej. 1920x1080")
    try:
        width, height = (int(part) for part in parts)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("ancho y alto deben ser enteros") from exc
    if width <= 0 or height <= 0:
        raise argparse.ArgumentTypeError("ancho y alto deben ser positivos")
    return width, height


def _parse_phase(value: str) -> float:
    try:
        phase = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "la fase debe ser un número entre 0 y 1"
        ) from exc
    if not 0.0 <= phase <= 1.0:
        raise argparse.ArgumentTypeError("la fase debe estar entre 0 y 1")
    return phase


def _add_render_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--size",
        type=_parse_size,
        default=_parse_size(DEFAULT_SIZE),
        help="resolución ANCHOxALTO (por defecto 1920x1080)",
    )
    parser.add_argument(
        "--palette",
        default=DEFAULT_PALETTE,
        choices=sorted(PALETTES),
        help=f"paleta de color (por defecto {DEFAULT_PALETTE})",
    )
    parser.add_argument(
        "--colors",
        default=None,
        help="colores propios separados por comas (#rrggbb,...), reemplaza --palette",
    )
    parser.add_argument(
        "--seed", type=float, default=0.0, help="semilla de la variación"
    )
    parser.add_argument("--zoom", type=float, default=1.0, help="zoom del encuadre")
    parser.add_argument("--detail", type=int, default=None, help="octavas de ruido")
    parser.add_argument(
        "--safe", type=float, default=None, help="oscurecido del centro (0-1)"
    )
    parser.add_argument("--vignette", type=float, default=None, help="viñeta (0-1)")
    parser.add_argument("--grain", type=float, default=None, help="grano (0-1)")


def _settings_from_args(args: argparse.Namespace, scene: Scene) -> RenderSettings:
    defaults = scene.defaults

    def pick(name: str) -> float:
        value = getattr(args, name)
        return defaults[name] if value is None else value

    try:
        colors = resolve_colors(args.palette, args.colors)
    except (KeyError, ValueError) as exc:
        raise SystemExit(f"error: {exc}") from exc

    width, height = args.size
    settings = RenderSettings(
        width=width,
        height=height,
        colors=colors,
        seed=args.seed,
        zoom=args.zoom,
        detail=int(pick("detail")),
        safe=pick("safe"),
        vignette=pick("vignette"),
        grain=pick("grain"),
    )
    try:
        settings.validate()
    except ValueError as exc:
        raise SystemExit(f"error: {exc}") from exc
    return settings


def _default_output(scene: Scene, args: argparse.Namespace) -> Path:
    palette = "custom" if args.colors else args.palette
    seed = f"{args.seed:g}".replace(".", "p").replace("-", "m")
    return Path("data/backgrounds") / f"{scene.key}-{palette}-s{seed}.mp4"


def _resolve_output(args: argparse.Namespace, scene: Scene, suffix: str) -> Path:
    if args.out is None:
        default = _default_output(scene, args)
        return default if suffix == ".mp4" else default.with_suffix(suffix)

    out = Path(args.out)
    # Sin extensión (o con "/" final) se interpreta como carpeta de destino.
    if out.is_dir() or not out.suffix:
        return out / _default_output(scene, args).with_suffix(suffix).name
    return out


def _print_scene_table() -> None:
    print("Escenas:")
    for scene in SCENES.values():
        print(f"  {scene.key:<9} {scene.title}")
        print(f"  {'':<9} {scene.description}")
        defaults = ", ".join(
            f"{key}={value:g}" for key, value in scene.defaults.items()
        )
        print(f"  {'':<9} por defecto: {defaults}")
    print()
    print("Paletas:")
    for palette in PALETTES.values():
        swatches = " ".join(palette.colors)
        print(f"  {palette.key:<8} {palette.title}")
        print(f"  {'':<8} {swatches}")


def _command_list(_args: argparse.Namespace) -> int:
    _print_scene_table()
    return 0


def _command_still(args: argparse.Namespace) -> int:
    try:
        scene = get_scene(args.scene)
    except KeyError as exc:
        raise SystemExit(f"error: {exc}") from exc
    settings = _settings_from_args(args, scene)
    output = _resolve_output(args, scene, ".png")

    with GLRenderer(scene, settings) as renderer:
        frame = renderer.render(args.phase)
    write_png(output, frame, settings.width, settings.height)
    print(f"frame {settings.width}x{settings.height} · fase {args.phase:g} → {output}")
    return 0


def _command_generate(args: argparse.Namespace) -> int:
    try:
        scene = get_scene(args.scene)
    except KeyError as exc:
        raise SystemExit(f"error: {exc}") from exc
    settings = _settings_from_args(args, scene)
    output = _resolve_output(args, scene, ".mp4")

    if args.fps <= 0:
        raise SystemExit("error: --fps debe ser positivo")
    if args.duration <= 0:
        raise SystemExit("error: --duration debe ser positivo")

    total = max(2, round(args.duration * args.fps))
    check_loop = not args.no_loop_check
    diffs: list[float] = []
    first_sample = None
    previous_sample = None

    last_frame: bytes | None = None

    try:
        import numpy as np
    except ImportError:  # pragma: no cover - numpy está en dev
        np = None  # type: ignore[assignment]

    print(
        f"generando {scene.key} · {settings.width}x{settings.height} · "
        f"{args.fps} fps · {total} frames",
        file=sys.stderr,
    )

    with (
        GLRenderer(scene, settings) as renderer,
        VideoWriter(
            output,
            settings.width,
            settings.height,
            args.fps,
            crf=args.crf,
            x264_preset=args.x264_preset,
        ) as writer,
    ):
        for index in range(total):
            frame = renderer.render(index / total)
            writer.write(frame)
            last_frame = frame

            if check_loop and np is not None:
                sample = np.frombuffer(frame, dtype=np.uint8)[::37].astype(np.float32)
                if first_sample is None:
                    first_sample = sample
                if previous_sample is not None:
                    diffs.append(float(np.abs(sample - previous_sample).mean()))
                previous_sample = sample

            step = max(1, total // 20)
            if index % step == 0 or index == total - 1:
                percent = (index + 1) * 100 // total
                print(
                    f"\r  frame {index + 1}/{total} ({percent:3d}%)",
                    end="",
                    file=sys.stderr,
                )

    print(file=sys.stderr)

    size_mb = output.stat().st_size / (1024 * 1024)
    print(
        f"fondo listo: {output}\n"
        f"  {settings.width}x{settings.height} · {args.fps} fps · "
        f"{total / args.fps:.2f} s · {total} frames · {size_mb:.1f} MB"
    )
    if check_loop and diffs and first_sample is not None and last_frame is not None:
        assert np is not None
        wrap_sample = np.frombuffer(last_frame, dtype=np.uint8)[::37].astype(np.float32)
        wrap = float(np.abs(wrap_sample - first_sample).mean())
        average = sum(diffs) / len(diffs)
        ratio = wrap / average if average > 0 else float("inf")
        status = "ok" if ratio <= 2.0 else "revisar"
        print(
            f"  bucle: salto {wrap:.2f} vs paso promedio {average:.2f} "
            f"(x{ratio:.2f}, {status})"
        )
    print(f"  reproducir: mpv --loop-file=inf --no-audio {output}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m selah_presenter.backgrounds",
        description="Genera fondos animados en bucle para letras y textos.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    list_parser = subparsers.add_parser("list", help="muestra escenas y paletas")
    list_parser.set_defaults(handler=_command_list)

    still_parser = subparsers.add_parser(
        "still", help="renderiza un único frame PNG para previsualizar"
    )
    still_parser.add_argument("scene", nargs="?", default=DEFAULT_SCENE, help="escena")
    still_parser.add_argument("--out", "-o", default=None, help="archivo PNG de salida")
    still_parser.add_argument(
        "--phase", type=_parse_phase, default=0.35, help="momento del bucle (0-1)"
    )
    _add_render_arguments(still_parser)
    still_parser.set_defaults(handler=_command_still)

    generate_parser = subparsers.add_parser("generate", help="genera el video en bucle")
    generate_parser.add_argument(
        "scene", nargs="?", default=DEFAULT_SCENE, help="escena"
    )
    generate_parser.add_argument(
        "--out", "-o", default=None, help="archivo MP4 de salida"
    )
    generate_parser.add_argument(
        "--duration", "-d", type=float, default=DEFAULT_DURATION, help="segundos (12)"
    )
    generate_parser.add_argument(
        "--fps", type=int, default=DEFAULT_FPS, help="frames por segundo (30)"
    )
    generate_parser.add_argument(
        "--crf", type=int, default=18, help="calidad x264 (18)"
    )
    generate_parser.add_argument(
        "--x264-preset", default="medium", help="preset de x264 (medium)"
    )
    generate_parser.add_argument(
        "--no-loop-check",
        action="store_true",
        help="no medir la continuidad del bucle",
    )
    _add_render_arguments(generate_parser)
    generate_parser.set_defaults(handler=_command_generate)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
