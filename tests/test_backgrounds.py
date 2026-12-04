"""Pruebas del generador de fondos (sin ventana; GL headless si está disponible)."""

from __future__ import annotations

import unittest

from selah_presenter.backgrounds.palettes import PALETTES, hex_to_rgb, resolve_colors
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
        self.assertEqual(len(colors), 4)
        self.assertEqual(colors[0], hex_to_rgb("#102030"))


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


class RenderTest(unittest.TestCase):
    """Renderiza de verdad; se salta si el entorno no tiene OpenGL headless."""

    @classmethod
    def setUpClass(cls) -> None:
        from selah_presenter.backgrounds.renderer import GLRenderer, RenderSettings
        from selah_presenter.backgrounds.scenes import get_scene

        cls.settings = RenderSettings(
            width=64,
            height=36,
            colors=resolve_colors("dusk"),
            detail=3,
        )
        try:
            cls.renderer = GLRenderer(get_scene("aurora"), cls.settings)
        except RuntimeError as exc:
            raise unittest.SkipTest(f"sin contexto OpenGL: {exc}") from exc

    @classmethod
    def tearDownClass(cls) -> None:
        if hasattr(cls, "renderer"):
            cls.renderer.close()

    def test_frame_size(self) -> None:
        frame = self.renderer.render(0.0)
        self.assertEqual(len(frame), self.settings.frame_size)

    def test_motion_between_frames(self) -> None:
        first = self.renderer.render(0.0)
        later = self.renderer.render(0.25)
        self.assertNotEqual(first, later)


if __name__ == "__main__":
    unittest.main()
