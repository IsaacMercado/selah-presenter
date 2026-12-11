"""Vista previa en imagen de un fondo de video, con caché en disco."""

from __future__ import annotations

import hashlib
import logging
import os
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)

PREVIEW_SECONDS = 0.5
PREVIEW_WIDTH = 640
PREVIEW_TIMEOUT = 15.0


class PreviewError(RuntimeError):
    """No se pudo extraer un frame del video."""


def preview_path(video: Path, cache_dir: Path) -> Path:
    digest = hashlib.sha1(str(video.resolve()).encode("utf-8")).hexdigest()[:16]
    return Path(cache_dir) / "background-previews" / f"{digest}.png"


def _is_fresh(preview: Path, video: Path) -> bool:
    try:
        return preview.stat().st_mtime >= video.stat().st_mtime
    except OSError:
        return False


def extract_preview(
    video: Path,
    cache_dir: Path,
    *,
    ffmpeg: str = "ffmpeg",
    timeout: float = PREVIEW_TIMEOUT,
) -> Path:
    """Extrae un frame del video y lo publica como PNG de forma atómica."""
    video = Path(video)
    destination = preview_path(video, cache_dir)
    if _is_fresh(destination, video):
        return destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.{os.getpid()}.tmp.png")
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-ss",
        f"{PREVIEW_SECONDS:g}",
        "-i",
        str(video),
        "-frames:v",
        "1",
        "-vf",
        f"scale={PREVIEW_WIDTH}:-2",
        str(temporary),
    ]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if completed.returncode != 0 or not temporary.exists():
            detail = (completed.stderr or "").strip().splitlines()
            raise PreviewError(detail[-1] if detail else "ffmpeg no generó la vista")
        os.replace(temporary, destination)
        return destination
    except subprocess.TimeoutExpired as exc:
        raise PreviewError("la vista previa tardó demasiado") from exc
    except OSError as exc:
        raise PreviewError(f"no se pudo ejecutar ffmpeg: {exc}") from exc
    finally:
        if temporary.exists():
            try:
                temporary.unlink()
            except OSError:
                logger.debug("No se pudo borrar el temporal %s", temporary)
