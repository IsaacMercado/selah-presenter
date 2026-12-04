"""Pruebas del generador de fondos (sin ventana; GL headless si está disponible)."""

from __future__ import annotations

import re
import unittest

from selah_presenter.backgrounds.palettes import PALETTES, hex_to_rgb, resolve_colors
from selah_presenter.backgrounds.renderer import RenderSettings
from selah_presenter.backgrounds.scenes import SCENES


class PaletteTest(unittest.TestCase):
    def test_hex_to_rgb(self) -> None:
        self.assertEqual(hex_to_rgb("#ffffff"), (1.0, 1.0, 1.0))
        self.assertEqual(hex_to_rgb("000000"), (0.0, 0.0, 0.0))
        red, green, blue = hex_to_rgb("#ff8000")
        self.assertAlmostEqual(red, 1.0)
        self.assertAlmostEqual(green, 128 / 255)
        self.assertAlmostEqual(blue, 0.0)

    def test_short_hex(self) -> None:
        self.assertEqual(hex_to_rgb("#fff"), (1.0, 1.0, 1.0))
        self.assertEqual(hex_to_rgb("#f00"), (1.0, 0.0, 0.0))

    def test_invalid_hex(self) -> None:
        for value in ("#12", "#gggggg", "azul"):
            with self.assertRaises(ValueError):
                hex_to_rgb(value)

    def test_palette_lookup(self) -> None:
        colors = resolve_colors("dusk")
        self.assertEqual(len(colors), 4)
        self.assertEqual(colors[0], hex_to_rgb(PALETTES["dusk"].colors[0]))

    def test_unknown_palette(self) -> None:
        with self.assertRaises(KeyError):
            resolve_colors("inexistente")

    def test_custom_colors_fill_missing(self) -> None:
        colors = resolve_colors(colors="#102030,#405060")
        first = hex_to_rgb("#102030")
        second = hex_to_rgb("#405060")
        self.assertEqual(len(colors), 4)
        self.assertEqual(colors[0], first)
        self.assertEqual(colors[1], second)
        self.assertEqual(colors[2], tuple(channel * 0.70 for channel in first))
        self.assertEqual(colors[3], tuple(channel * 0.55 for channel in second))

    def test_single_custom_color_gets_variants(self) -> None:
        colors = resolve_colors(colors="#804020")
        self.assertEqual(len(set(colors)), 4)
        self.assertTrue(
            all(0.0 <= channel <= 1.0 for color in colors for channel in color)
        )


class RenderSettingsTest(unittest.TestCase):
    def base(self, **overrides) -> RenderSettings:
        values = {
            "width": 320,
            "height": 180,
            "colors": resolve_colors("dusk"),
        }
        values.update(overrides)
        return RenderSettings(**values)

    def test_accepts_valid_settings(self) -> None:
        self.base().validate()

    def test_rejects_invalid_values(self) -> None:
        for settings in (
            self.base(width=321),
            self.base(width=0),
            self.base(seed=float("nan")),
            self.base(zoom=0.0),
            self.base(detail=7),
            self.base(safe=1.1),
            self.base(grain=-0.1),
            self.base(colors=((0.0, 0.0),)),
        ):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                settings.validate()


class SceneTest(unittest.TestCase):
    def test_scenes_registered(self) -> None:
        self.assertGreaterEqual(len(SCENES), 3)
        for scene in SCENES.values():
            self.assertIn("void main()", scene.fragment)
            self.assertEqual(
                set(scene.defaults), {"detail", "safe", "vignette", "grain"}
            )
            self.assertIn("finish(", scene.fragment)

    def test_all_palettes_have_four_colors(self) -> None:
        for palette in PALETTES.values():
            self.assertEqual(len(palette.colors), 4)

    def test_glsl_avoids_undefined_smoothstep_edges(self) -> None:
        pattern = re.compile(
            r"smoothstep\(\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)"
        )
        for scene in SCENES.values():
            for lower, upper in pattern.findall(scene.fragment):
                self.assertLess(float(lower), float(upper), scene.key)
            self.assertNotIn("smoothstep(topLine, topLine -", scene.fragment)

    def test_glsl_squaring_uses_multiplication(self) -> None:
        for scene in SCENES.values():
            self.assertNotIn("pow((uv", scene.fragment, scene.key)


if __name__ == "__main__":
    unittest.main()
