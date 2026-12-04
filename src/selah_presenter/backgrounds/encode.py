"""Salida a archivo: MP4 por pipe a ffmpeg y capturas PNG."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Self

FRAME_FORMAT = "rgb24"


def _ffmpeg_path() -> str:
    executable = shutil.which("ffmpeg")
    if executable is None:
        raise RuntimeError("No se encontró ffmpeg en PATH")
    return executable


def _raw_input(width: int, height: int, fps: int | None = None) -> list[str]:
    args = [
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        FRAME_FORMAT,
        "-s",
        f"{width}x{height}",
    ]
    if fps is not None:
        args += ["-r", str(fps)]
    args += ["-i", "-"]
    return args


class VideoWriter:
    """Escribe frames RGB crudos a un MP4 H.264 listo para mpv.

    ``faststart`` mueve el índice al principio, así mpv puede empezar a
    reproducir sin leer todo el archivo (importante al cambiar de fondo en vivo).
    """

    def __init__(
        self,
        path: str | Path,
        width: int,
        height: int,
        fps: int,
        *,
        crf: int = 20,
        x264_preset: str = "medium",
        codec: str = "libx264",
        extra_args: list[str] | None = None,
    ) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.width = width
        self.height = height
        self.frame_size = width * height * 3
        self.frames_written = 0

        command = [
            _ffmpeg_path(),
            *_raw_input(width, height, fps),
            "-an",
            "-c:v",
            codec,
            "-preset",
            x264_preset,
            "-crf",
            str(crf),
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
        ]
        if extra_args:
            command += extra_args
        command += [str(self.path)]

        self._command = command
        self._process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )

    def write(self, frame: bytes | bytearray | memoryview) -> None:
        if len(frame) != self.frame_size:
            raise ValueError(
                f"frame de {len(frame)} bytes; se esperaban {self.frame_size}"
            )
        assert self._process.stdin is not None
        try:
            self._process.stdin.write(frame)
        except BrokenPipeError as exc:
            error = self._stderr_text()
            raise RuntimeError(f"ffmpeg cerró el pipe: {error}") from exc
        self.frames_written += 1

    def _stderr_text(self) -> str:
        if self._process.stderr is None:
            return ""
        return self._process.stderr.read().decode("utf-8", "replace").strip()

    def close(self) -> None:
        if self._process.stdin is not None and not self._process.stdin.closed:
            self._process.stdin.close()
        assert self._process.stderr is not None
        error = self._process.stderr.read().decode("utf-8", "replace").strip()
        code = self._process.wait()
        if code != 0:
            raise RuntimeError(f"ffmpeg falló ({code}): {error}")

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        _exc: BaseException | None,
        _tb: object,
    ) -> None:
        if exc_type is not None:
            self._process.kill()
            self._process.wait()
            return
        self.close()


def write_png(path: str | Path, frame: bytes, width: int, height: int) -> Path:
    """Guarda un único frame RGB como PNG (para previsualizar sin renderizar todo)."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    command = [
        _ffmpeg_path(),
        *_raw_input(width, height),
        "-frames:v",
        "1",
        str(destination),
    ]
    result = subprocess.run(command, input=frame, capture_output=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(
            "ffmpeg no pudo escribir el PNG: "
            + result.stderr.decode("utf-8", "replace").strip()
        )
    return destination
