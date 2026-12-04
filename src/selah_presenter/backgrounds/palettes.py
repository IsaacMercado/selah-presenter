"""Paletas de color para los fondos.

Cada paleta tiene cuatro colores en orden de "fondo a luz". Los shaders los usan
como ``u_c0``..``u_c3``, así que cambiar de paleta cambia el ambiente sin tocar
la escena.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Palette:
    key: str
    title: str
    colors: tuple[str, str, str, str]


PALETTES: dict[str, Palette] = {
    palette.key: palette
    for palette in (
        Palette(
            "dusk",
            "Azul profundo con violeta",
            ("#070b1a", "#16224d", "#3f5f9e", "#a9c6ef"),
        ),
        Palette(
            "night",
            "Noche neutra con azul frío",
            ("#04060a", "#0c1624", "#1d3856", "#5e93c4"),
        ),
        Palette(
            "ocean",
            "Verde azulado con cian",
            ("#04141a", "#0b3b4a", "#1d7a8c", "#8fdedd"),
        ),
        Palette(
            "violet",
            "Violeta con lila",
            ("#0e0917", "#2b1746", "#6b3fa5", "#d0b0f0"),
        ),
        Palette(
            "ember",
            "Ámbar cálido con brasa",
            ("#140a06", "#421a0a", "#a94c1c", "#f2bd72"),
        ),
        Palette(
            "dawn",
            "Amanecer rosado",
            ("#1a0f18", "#5a2340", "#b8576a", "#ffd0b5"),
        ),
        Palette(
            "sand",
            "Claro y cálido (para texto oscuro)",
            ("#f6efe4", "#ead9c0", "#c9a87a", "#8a6a4a"),
        ),
        Palette(
            "mist",
            "Gris claro neutro (para texto oscuro)",
            ("#f2f2f0", "#dcdcd8", "#b4b8bb", "#7d8388"),
        ),
    )
}

DEFAULT_PALETTE = "dusk"


def hex_to_rgb(value: str) -> tuple[float, float, float]:
    """Convierte ``#rrggbb`` (o ``rrggbb``) a tres floats en 0..1."""
    text = value.strip().lstrip("#")
    if len(text) == 3:
        text = "".join(char * 2 for char in text)
    if len(text) != 6:
        raise ValueError(f"color inválido: {value!r}")
    try:
        channels = [int(text[index : index + 2], 16) for index in (0, 2, 4)]
    except ValueError as exc:
        raise ValueError(f"color inválido: {value!r}") from exc
    return tuple(channel / 255.0 for channel in channels)  # type: ignore[return-value]


def resolve_colors(
    palette: str = DEFAULT_PALETTE,
    colors: str | None = None,
) -> tuple[tuple[float, float, float], ...]:
    """Devuelve los cuatro colores de la paleta, o los de ``colors`` si se pasan.

    ``colors`` es una lista separada por comas de 1 a 4 colores. Los faltantes
    alternan los colores dados y se oscurecen progresivamente.
    """
    if colors:
        parsed = [hex_to_rgb(part) for part in colors.split(",") if part.strip()]
        if not parsed:
            raise ValueError("--colors no contiene colores válidos")
        provided = tuple(parsed)
        factors = (0.70, 0.55, 0.40)
        missing = 0
        while len(parsed) < 4:
            base = provided[missing % len(provided)]
            factor = factors[missing]
            parsed.append(tuple(channel * factor for channel in base))
            missing += 1
        return tuple(parsed[:4])  # type: ignore[return-value]

    try:
        chosen = PALETTES[palette]
    except KeyError as exc:
        valid = ", ".join(sorted(PALETTES))
        raise KeyError(f"paleta desconocida {palette!r}; disponibles: {valid}") from exc
    return tuple(hex_to_rgb(color) for color in chosen.colors)  # type: ignore[return-value]
