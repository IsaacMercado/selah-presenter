"""Pruebas de validación y nombres de salida de la CLI de fondos."""

from __future__ import annotations

import argparse
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from selah_presenter.backgrounds import cli


class BackgroundCLITest(unittest.TestCase):
    def parser(self) -> argparse.ArgumentParser:
        return cli.build_parser()

    def test_default_names_include_relevant_parameters(self) -> None:
        args = self.parser().parse_args(
            [
                "generate",
                "aurora",
                "--size",
                "1280x720",
                "--fps",
                "24",
                "--duration",
                "3.5",
            ]
        )
        scene = cli.SCENES["aurora"]
        output = cli._resolve_output(args, scene, ".mp4")
        self.assertIn("aurora", output.name)
        self.assertIn("1280x720", output.name)
        self.assertIn("24fps", output.name)
        self.assertIn("3p5s", output.name)

    def test_custom_colors_have_unique_name(self) -> None:
        args = self.parser().parse_args(
            [
                "still",
                "gradient",
                "--colors",
                "#102030,#405060",
                "--phase",
                "0.25",
            ]
        )
        scene = cli.SCENES["gradient"]
        output = cli._resolve_output(args, scene, ".png")
        self.assertIn("custom-", output.name)
        self.assertIn("p0p25", output.name)

    def test_force_is_required_for_existing_output(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "fondo.mp4"
            output.write_bytes(b"existente")
            with self.assertRaises(SystemExit):
                cli._ensure_output_available(
                    output,
                    SimpleNamespace(force=False),
                )
            cli._ensure_output_available(output, SimpleNamespace(force=True))

    def test_invalid_settings_are_rejected(self) -> None:
        for argv in (
            ["still", "aurora", "--zoom", "0"],
            ["still", "aurora", "--safe", "1.2"],
            ["still", "aurora", "--detail", "7"],
        ):
            with self.subTest(argv=argv):
                args = self.parser().parse_args(argv)
                scene = cli.SCENES[args.scene]
                with self.assertRaises(SystemExit):
                    cli._settings_from_args(args, scene)

    def test_oversized_dimensions_are_rejected(self) -> None:
        with (
            contextlib.redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit),
        ):
            self.parser().parse_args(["still", "aurora", "--size", "10000x1000"])

    def test_invalid_fps_is_rejected_before_rendering(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            args = self.parser().parse_args(
                [
                    "generate",
                    "aurora",
                    "--fps",
                    "0",
                    "--out",
                    str(Path(directory) / "salida.mp4"),
                ]
            )
            with self.assertRaises(SystemExit):
                cli._command_generate(args)

    def test_non_finite_values_are_rejected(self) -> None:
        for value in ("nan", "inf", "-inf"):
            with (
                self.subTest(value=value),
                self.assertRaises(argparse.ArgumentTypeError),
            ):
                cli._finite_float(value)

    def test_invalid_phase_is_rejected(self) -> None:
        for value in ("-0.1", "1.1", "nan"):
            with (
                self.subTest(value=value),
                self.assertRaises(argparse.ArgumentTypeError),
            ):
                cli._parse_phase(value)


if __name__ == "__main__":
    unittest.main()
