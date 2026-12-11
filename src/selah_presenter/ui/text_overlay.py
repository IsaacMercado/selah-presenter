"""Texto sobre video: genera un subtítulo ASS que libass dibuja sobre el fondo.

Así el texto y el video de fondo viven en **una sola ventana** (mpv dibuja
ambos), sin superponer dos frames ni pelear con transparencias de X11.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

from ..text_style import TextStyle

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


def build_ass(
    title: str,
    body: str,
    width: int,
    height: int,
    style: TextStyle | None = None,
) -> str:
    style = style or TextStyle()
    style.validate()
    title = _escape(title or "")
    body = _escape(body or "")
    if not title and not body:
        raise ValueError("el texto está vacío")

    title_size = style.scaled_title_size(height)
    body_size = style.scaled_body_size(height)
    margin_h = max(10, round(width * style.margin_h / 100))
    margin_v = max(10, round(height * style.margin_v / 100))
    outline = style.scaled_outline(height)
    shadow = style.scaled_shadow(height)
    primary = style.ass_color()
    italic = -1 if style.italic else 0

    lines: list[str] = []
    if title:
        bold = 1 if style.title_bold else 0
        lines.append(rf"{{\b{bold}\fs{title_size}}}{title}")
    if body:
        bold = 1 if style.body_bold else 0
        lines.append(rf"{{\b{bold}\fs{body_size}}}{body}")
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
                f"Style: Letra,{style.font_family},{body_size},{primary},{primary},"
                f"&H00000000,&H64000000,0,{italic},0,0,100,100,0,0,1,{outline},"
                f"{shadow},{style.ass_alignment()},{margin_h},{margin_h},"
                f"{margin_v},1"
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
    style: TextStyle | None = None,
) -> Path:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        build_ass(title, body, width, height, style),
        encoding="utf-8",
    )
    return destination
