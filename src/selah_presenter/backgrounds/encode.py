"""Salida atómica a MP4 y PNG mediante ffmpeg."""

from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
import tempfile
import threading
import uuid
from pathlib import Path
from typing import BinaryIO, Self

FRAME_FORMAT = "rgb24"
DEFAULT_ENCODE_TIMEOUT = 600.0
PNG_TIMEOUT = 30.0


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


def _temporary_path(destination: Path) -> Path:
    return destination.with_name(
        f".{destination.stem}.{os.getpid()}.{uuid.uuid4().hex[:8]}"
        f".tmp{destination.suffix}"
    )


def _publish(temporary: Path, destination: Path) -> None:
    try:
        with temporary.open("rb+") as file:
            os.fsync(file.fileno())
        os.replace(temporary, destination)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise


class VideoWriter:
    """Escribe frames RGB crudos a un MP4 H.264 listo para mpv.

    La salida se escribe en un temporal y solo reemplaza el destino cuando
    ffmpeg termina correctamente. stderr se guarda en un archivo temporal para
    no bloquear el pipe. Un timeout o una excepción cancelan el proceso y
    conservan el archivo anterior.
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
        timeout: float = DEFAULT_ENCODE_TIMEOUT,
    ) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.width = width
        self.height = height
        self.frame_size = width * height * 3
        self.frames_written = 0
        self._temporary = _temporary_path(self.path)
        # Vive durante todo el proceso ffmpeg y se cierra explícitamente.
        self._stderr: BinaryIO = tempfile.TemporaryFile(mode="w+b")  # noqa: SIM115
        self._closed = False
        self._timed_out = threading.Event()
        self._timer: threading.Timer | None = None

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
        command += [str(self._temporary)]

        self._command = command
        try:
            self._process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=self._stderr,
            )
        except OSError:
            self._stderr.close()
            self._temporary.unlink(missing_ok=True)
            raise

        if timeout > 0:
            self._timer = threading.Timer(timeout, self._on_timeout)
            self._timer.daemon = True
            self._timer.start()

    def _on_timeout(self) -> None:
        self._timed_out.set()
        with contextlib.suppress(OSError):
            self._process.kill()

    def write(self, frame: bytes | bytearray | memoryview) -> None:
        if len(frame) != self.frame_size:
            raise ValueError(
                f"frame de {len(frame)} bytes; se esperaban {self.frame_size}"
            )
        if self._timed_out.is_set():
            raise RuntimeError("ffmpeg excedió el tiempo máximo de codificación")
        assert self._process.stdin is not None
        try:
            self._process.stdin.write(frame)
        except (BrokenPipeError, OSError) as exc:
            error = self._stderr_text()
            raise RuntimeError(f"ffmpeg cerró el pipe: {error}") from exc
        self.frames_written += 1

    def _stderr_text(self) -> str:
        self._stderr.flush()
        self._stderr.seek(0)
        return self._stderr.read().decode("utf-8", "replace").strip()

    def close(self, *, timeout: float = 30.0) -> None:
        if self._closed:
            return
        self._closed = True
        if self._timer is not None:
            self._timer.cancel()
        if self._process.stdin is not None and not self._process.stdin.closed:
            with contextlib.suppress(BrokenPipeError, OSError):
                self._process.stdin.close()
        try:
            code = self._process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self._process.kill()
            code = self._process.wait()
        error = self._stderr_text()
        self._stderr.close()

        if self._timed_out.is_set():
            self._temporary.unlink(missing_ok=True)
            raise RuntimeError("ffmpeg excedió el tiempo máximo de codificación")
        if code != 0:
            self._temporary.unlink(missing_ok=True)
            raise RuntimeError(f"ffmpeg falló ({code}): {error}")
        try:
            _publish(self._temporary, self.path)
        except OSError as exc:
            raise RuntimeError(f"no se pudo publicar {self.path}: {exc}") from exc

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        _exc: BaseException | None,
        _tb: object,
    ) -> None:
        if exc_type is not None:
            if self._timer is not None:
                self._timer.cancel()
            with contextlib.suppress(OSError):
                self._process.kill()
            with contextlib.suppress(OSError):
                self._process.wait(timeout=5)
            if self._process.stdin is not None and not self._process.stdin.closed:
                with contextlib.suppress(BrokenPipeError, OSError):
                    self._process.stdin.close()
            with contextlib.suppress(OSError):
                self._stderr.close()
            self._temporary.unlink(missing_ok=True)
            self._closed = True
            return
        self.close()


def write_png(
    path: str | Path,
    frame: bytes,
    width: int,
    height: int,
    *,
    timeout: float = PNG_TIMEOUT,
) -> Path:
    """Guarda un único frame RGB como PNG de forma atómica."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = _temporary_path(destination)
    command = [
        _ffmpeg_path(),
        *_raw_input(width, height),
        "-frames:v",
        "1",
        str(temporary),
    ]
    try:
        result = subprocess.run(
            command,
            input=frame,
            capture_output=True,
            check=False,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        temporary.unlink(missing_ok=True)
        raise RuntimeError(
            "ffmpeg excedió el tiempo máximo para generar el PNG"
        ) from exc
    if result.returncode != 0:
        temporary.unlink(missing_ok=True)
        raise RuntimeError(
            "ffmpeg no pudo escribir el PNG: "
            + result.stderr.decode("utf-8", "replace").strip()
        )
    try:
        _publish(temporary, destination)
    except OSError as exc:
        raise RuntimeError(f"no se pudo publicar {destination}: {exc}") from exc
    return destination
