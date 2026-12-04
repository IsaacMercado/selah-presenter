"""Pruebas que requieren un contexto OpenGL headless."""

from __future__ import annotations

import unittest

from selah_presenter.backgrounds.palettes import PALETTES, resolve_colors
from selah_presenter.backgrounds.scenes import SCENES, get_scene


class RenderTest(unittest.TestCase):
    """Renderiza todas las escenas y paletas si hay OpenGL headless."""

    @classmethod
    def setUpClass(cls) -> None:
        from selah_presenter.backgrounds.renderer import GLRenderer, RenderSettings

        settings = RenderSettings(
            width=32,
            height=18,
            colors=resolve_colors("dusk"),
            detail=3,
        )
        try:
            with GLRenderer(get_scene("aurora"), settings):
                pass
        except RuntimeError as exc:
            raise unittest.SkipTest(f"sin contexto OpenGL: {exc}") from exc

    def test_all_scenes_and_palettes(self) -> None:
        from selah_presenter.backgrounds.renderer import GLRenderer, RenderSettings

        for scene in SCENES.values():
            for palette in PALETTES.values():
                with self.subTest(scene=scene.key, palette=palette.key):
                    settings = RenderSettings(
                        width=32,
                        height=18,
                        colors=resolve_colors(palette.key),
                        detail=3,
                    )
                    with GLRenderer(scene, settings) as renderer:
                        first = renderer.render(0.0)
                        deterministic = renderer.render(0.0)
                        later = renderer.render(0.25)

                    self.assertEqual(len(first), settings.frame_size)
                    self.assertEqual(first, deterministic)
                    self.assertNotEqual(first, later)

    def test_phase_one_wraps_to_zero(self) -> None:
        from selah_presenter.backgrounds.renderer import GLRenderer, RenderSettings

        settings = RenderSettings(
            width=32,
            height=18,
            colors=resolve_colors("dusk"),
            detail=3,
        )
        with GLRenderer(get_scene("aurora"), settings) as renderer:
            self.assertEqual(renderer.render(0.0), renderer.render(1.0))


if __name__ == "__main__":
    unittest.main()
