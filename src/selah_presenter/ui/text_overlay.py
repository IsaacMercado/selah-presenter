"""Texto sobre video: genera un subtítulo ASS que libass dibuja sobre el fondo.

Así el texto y el video de fondo viven en **una sola ventana** (mpv dibuja
ambos), sin superponer dos frames ni pelear con transparencias de X11.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

ASS_FONT = "DejaVu Sans"
EVENT_END = "9:59:59.99"


def _escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace("{", "(")
        .replace("}", ")")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\n", "\\N")
        .strip()
    )


def build_ass(title: str, body: str, width: int, height: int) -> str:
    title = _escape(title or "")
    body = _escape(body or "")
    if not title and not body:
        raise ValueError("el texto está vacío")

    title_size = max(24, round(height * 0.076))
    body_size = max(18, round(height * 0.054))
    margin_h = max(20, round(width * 0.08))
    margin_v = max(20, round(height * 0.07))
    outline = max(2, round(height * 0.003))
    shadow = max(1, round(height * 0.002))

    lines: list[str] = []
    if title:
        lines.append(rf"{{\b1\fs{title_size}}}{title}")
    if body:
        weight = r"\b0" if title else ""
        lines.append(rf"{{\fs{body_size}{weight}}}{body}")
    text = r"\N\N".join(lines)

    return "\n".join(
        [
            "[Script Info]",
            "ScriptType: v4.00+",
            f"PlayResX: {width}",
            f"PlayResY: {height}",
            "WrapStyle: 0",
            "ScaledBorderAndShadow: yes",
            "",
            "[V4+ Styles]",
            (
                "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
                "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
                "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
                "Alignment, MarginL, MarginR, MarginV, Encoding"
            ),
            (
                f"Style: Letra,{ASS_FONT},{body_size},&H00FFFFFF,&H00FFFFFF,"
                f"&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,{outline},{shadow},"
                f"5,{margin_h},{margin_h},{margin_v},1"
            ),
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
            f"Dialogue: 0,0:00:00.00,{EVENT_END},Letra,,0,0,0,,{text}",
            "",
        ]
    )


def unique_overlay_path(base: Path | str) -> Path:
    """Genera un ASS único por proceso y sesión para evitar carreras."""
    base = Path(base)
    return base.with_name(
        f"{base.stem}-{os.getpid()}-{uuid.uuid4().hex[:8]}{base.suffix}"
    )


def write_ass(
    path: Path | str,
    title: str,
    body: str,
    width: int,
    height: int,
) -> Path:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(build_ass(title, body, width, height), encoding="utf-8")
    return destination
