"""Pruebas de nombres y validación del flujo de fondos, sin GL."""

from __future__ import annotations

import unittest

from selah_presenter.backgrounds.workflow import BackgroundRequest


class BackgroundWorkflowTest(unittest.TestCase):
    def test_video_name_includes_parameters(self) -> None:
        request = BackgroundRequest(
            scene="aurora",
            palette="ocean",
            seed=1.5,
            width=1280,
            height=720,
            duration=3.5,
            fps=24,
        )
        name = request.output_name(".mp4")
        self.assertEqual(name, "aurora-ocean-s1p5-1280x720-24fps-3p5s.mp4")

    def test_still_name_includes_phase(self) -> None:
        request = BackgroundRequest(scene="gradient", palette="dusk", phase=0.25)
        self.assertTrue(request.output_name(".png").endswith("-p0p25.png"))

    def test_default_request_is_valid(self) -> None:
        BackgroundRequest().validate()

    def test_invalid_values_are_rejected(self) -> None:
        for request in (
            BackgroundRequest(scene="nope"),
            BackgroundRequest(palette="nope"),
            BackgroundRequest(phase=1.5),
            BackgroundRequest(duration=0),
            BackgroundRequest(fps=0),
            BackgroundRequest(width=1279, height=720),
        ):
            with self.subTest(request=request), self.assertRaises(ValueError):
                request.validate()


if __name__ == "__main__":
    unittest.main()
