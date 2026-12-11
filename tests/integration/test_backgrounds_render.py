"""Pruebas que requieren un contexto OpenGL headless."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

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

    def test_workflow_generates_still_and_video(self) -> None:
        from selah_presenter.backgrounds.workflow import (
            BackgroundRequest,
            render_still,
            render_video,
        )

        request = BackgroundRequest(
            scene="gradient",
            palette="dusk",
            width=64,
            height=36,
            duration=0.2,
            fps=10,
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            still = render_still(request, root / request.output_name(".png"))
            video = render_video(request, root / request.output_name(".mp4"))
            self.assertTrue(still.exists())
            self.assertGreater(still.stat().st_size, 0)
            self.assertTrue(video.exists())
            self.assertGreater(video.stat().st_size, 0)


if __name__ == "__main__":
    unittest.main()
