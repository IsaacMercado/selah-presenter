"""Estilo visual del texto proyectado (tipografía, color, sombra y márgenes)."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from .errors import AppError
from .font_utils import is_text_font
from .storage import StorageError, atomic_write_json

logger = logging.getLogger(__name__)

_HEX_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")
_ALIGNMENTS = {"left", "center", "right"}

BASE_HEIGHT = 1080


class TextStyleError(AppError):
    """Error al leer o guardar el estilo del texto."""


@dataclass(frozen=True)
class TextStyle:
    font_family: str = "DejaVu Sans"
    title_size: int = 82
    body_size: int = 58
    color: str = "#FFFFFF"
    title_bold: bool = True
    body_bold: bool = False
    italic: bool = False
    alignment: str = "center"
    outline: int = 3
    shadow: int = 2
    margin_h: int = 8
    margin_v: int = 7

    def validate(self) -> None:
        if not self.font_family.strip():
            raise ValueError("la fuente no puede estar vacía")
        if not is_text_font(self.font_family):
            raise ValueError("la fuente no es apta para texto")
        for name, value in (
            ("título", self.title_size),
            ("cuerpo", self.body_size),
            ("contorno", self.outline),
            ("sombra", self.shadow),
            ("margen horizontal", self.margin_h),
            ("margen vertical", self.margin_v),
        ):
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError(f"{name} debe ser entero")
        if not 12 <= self.title_size <= 300:
            raise ValueError("el tamaño del título debe estar entre 12 y 300")
        if not 12 <= self.body_size <= 300:
            raise ValueError("el tamaño del cuerpo debe estar entre 12 y 300")
        if not 0 <= self.outline <= 20:
            raise ValueError("el contorno debe estar entre 0 y 20")
        if not 0 <= self.shadow <= 20:
            raise ValueError("la sombra debe estar entre 0 y 20")
        if not 0 <= self.margin_h <= 40:
            raise ValueError("el margen horizontal debe estar entre 0 y 40")
        if not 0 <= self.margin_v <= 40:
            raise ValueError("el margen vertical debe estar entre 0 y 40")
        if self.alignment not in _ALIGNMENTS:
            raise ValueError("la alineación debe ser left, center o right")
        self.normalized_color()

    def normalized_color(self) -> str:
        match = _HEX_RE.match(self.color.strip())
        if match is None:
            raise ValueError(f"color inválido: {self.color!r}")
        return f"#{match.group(1).upper()}"

    def cache_key(self) -> tuple[Any, ...]:
        return (
            self.font_family,
            self.title_size,
            self.body_size,
            self.color,
            self.title_bold,
            self.body_bold,
            self.italic,
            self.alignment,
            self.outline,
            self.shadow,
            self.margin_h,
            self.margin_v,
        )

    def with_updates(self, **changes: Any) -> TextStyle:
        return replace(self, **changes)

    def scaled_title_size(self, height: int) -> int:
        return max(10, round(self.title_size * height / BASE_HEIGHT))

    def scaled_body_size(self, height: int) -> int:
        return max(10, round(self.body_size * height / BASE_HEIGHT))

    def scaled_outline(self, height: int) -> int:
        return max(0, round(self.outline * height / BASE_HEIGHT))

    def scaled_shadow(self, height: int) -> int:
        return max(0, round(self.shadow * height / BASE_HEIGHT))

    def ass_alignment(self) -> int:
        return {"left": 4, "center": 5, "right": 6}[self.alignment]

    def ass_color(self) -> str:
        color = self.normalized_color()
        red = int(color[1:3], 16)
        green = int(color[3:5], 16)
        blue = int(color[5:7], 16)
        return f"&H00{blue:02X}{green:02X}{red:02X}"


class TextStyleStore:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.current = TextStyle()

    def load(self) -> TextStyle:
        if not self.path.exists():
            self.current = TextStyle()
            return self.current
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise TextStyleError(f"no se pudo leer {self.path.name}: {exc}") from exc
        if not isinstance(raw, dict):
            raise TextStyleError("el estilo no es un objeto")
        style = TextStyle(
            font_family=_string(raw, "font_family", TextStyle.font_family),
            title_size=_integer(raw, "title_size", TextStyle.title_size),
            body_size=_integer(raw, "body_size", TextStyle.body_size),
            color=_string(raw, "color", TextStyle.color),
            title_bold=_boolean(raw, "title_bold", TextStyle.title_bold),
            body_bold=_boolean(raw, "body_bold", TextStyle.body_bold),
            italic=_boolean(raw, "italic", TextStyle.italic),
            alignment=_string(raw, "alignment", TextStyle.alignment),
            outline=_integer(raw, "outline", TextStyle.outline),
            shadow=_integer(raw, "shadow", TextStyle.shadow),
            margin_h=_integer(raw, "margin_h", TextStyle.margin_h),
            margin_v=_integer(raw, "margin_v", TextStyle.margin_v),
        )
        if not is_text_font(style.font_family):
            logger.warning(
                "Fuente no apta para texto en %s: %s; se usa %s",
                self.path.name,
                style.font_family,
                TextStyle.font_family,
            )
            style = style.with_updates(font_family=TextStyle.font_family)
        try:
            style.validate()
        except ValueError as exc:
            raise TextStyleError(f"estilo inválido: {exc}") from exc
        self.current = style
        return style

    def save(self, style: TextStyle | None = None) -> None:
        style = style or self.current
        try:
            style.validate()
        except ValueError as exc:
            raise TextStyleError(f"estilo inválido: {exc}") from exc
        payload = {
            "font_family": style.font_family,
            "title_size": style.title_size,
            "body_size": style.body_size,
            "color": style.normalized_color(),
            "title_bold": style.title_bold,
            "body_bold": style.body_bold,
            "italic": style.italic,
            "alignment": style.alignment,
            "outline": style.outline,
            "shadow": style.shadow,
            "margin_h": style.margin_h,
            "margin_v": style.margin_v,
        }
        try:
            atomic_write_json(self.path, payload)
        except StorageError as exc:
            raise TextStyleError(f"no se pudo guardar {self.path.name}: {exc}") from exc
        self.current = style.with_updates(color=style.normalized_color())


def _string(raw: dict[str, Any], key: str, default: str) -> str:
    value = raw.get(key, default)
    if not isinstance(value, str):
        raise TextStyleError(f"{key} debe ser texto")
    return value


def _integer(raw: dict[str, Any], key: str, default: int) -> int:
    value = raw.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise TextStyleError(f"{key} debe ser entero")
    return value


def _boolean(raw: dict[str, Any], key: str, default: bool) -> bool:
    value = raw.get(key, default)
    if not isinstance(value, bool):
        raise TextStyleError(f"{key} debe ser booleano")
    return value
