"""Pruebas que requieren un contexto OpenGL headless."""

from __future__ import annotations

import unittest

from selah_presenter.backgrounds.palettes import resolve_colors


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
