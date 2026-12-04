"""Generador de fondos animados en bucle para letras y textos.

Uso típico (requiere el grupo ``dev``, que trae ``moderngl``)::

    ./scripts/uv run python -m selah_presenter.backgrounds list
    ./scripts/uv run python -m selah_presenter.backgrounds still aurora --out frame.png
    ./scripts/uv run python -m selah_presenter.backgrounds generate aurora --out data/backgrounds/aurora.mp4

Los MP4 resultantes se reproducen con mpv (``--loop-file=inf``) y el texto se
dibuja encima como subtítulo ASS.
"""

from __future__ import annotations

__all__ = ["__version__"]

__version__ = "0.1.0"
