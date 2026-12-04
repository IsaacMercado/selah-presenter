"""Rutas y configuración global."""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

ENV_PREFIX = "SELAH_PRESENTER"
LEGACY_ENV_PREFIX = "HIMNARIO"


def _env(name: str) -> str | None:
    """Lee la variable nueva y acepta la antigua durante la migración."""
    current = os.environ.get(f"{ENV_PREFIX}_{name}")
    if current is not None:
        return current
    return os.environ.get(f"{LEGACY_ENV_PREFIX}_{name}")


def _first_existing(*paths: Path) -> Path:
    """Devuelve la primera ruta que existe; si no, la primera candidata."""
    for path in paths:
        if path.exists():
            return path
    return paths[0]


# Por defecto se reutiliza el proyecto hermano `../himnario`. Si allí faltan
# las letras o la música, se usan las copias locales de este proyecto.
SIBLING_ROOT = PROJECT_ROOT.parent / "himnario"
LOCAL_DATA_DIR = PROJECT_ROOT / "data"
ENV_DATA_ROOT = _env("DATA")

if ENV_DATA_ROOT:
    DATA_ROOT = Path(ENV_DATA_ROOT).expanduser().resolve()
    EXT_XML_PATH = DATA_ROOT / "data.xml"
    LETTERS_DIR = DATA_ROOT / "Letra"
    MEDIA_DIR = DATA_ROOT / "Musica"
    BIBLE_PATH = DATA_ROOT / "Biblia" / "rv1960.json"
else:
    DATA_ROOT = SIBLING_ROOT.resolve()
    # El extractor escribe en `data/data.xml`.
    EXT_XML_PATH = LOCAL_DATA_DIR / "data.xml"
    LETTERS_DIR = _first_existing(
        DATA_ROOT / "Letra",
        LOCAL_DATA_DIR / "Letra",
    )
    MEDIA_DIR = _first_existing(
        DATA_ROOT / "Musica",
        LOCAL_DATA_DIR / "Musica",
    )
    BIBLE_PATH = _first_existing(
        DATA_ROOT / "Biblia" / "rv1960.json",
        LOCAL_DATA_DIR / "bibles" / "rv1960.json",
    )

# Contenido editable de la app (citas y textos). Se siembra desde el himnario
# la primera vez, pero se guarda aparte para no modificar el otro proyecto.
DATA_DIR = LOCAL_DATA_DIR
CONTENT_PATH = Path(_env("CONTENT") or DATA_DIR / "contenido.json")
BIBLES_DIR = DATA_DIR / "bibles"
BIBLE_SETTINGS_PATH = DATA_DIR / "bible_settings.json"

# Historial de lo mostrado en pantalla, listas guardadas y miniaturas de YouTube.
HISTORY_PATH = Path(_env("HISTORY") or DATA_DIR / "historial.json")
THUMBNAILS_DIR = DATA_DIR / "thumbnails"

# Texto superpuesto a un video de fondo (se genera como subtítulo ASS).
CACHE_DIR = DATA_DIR / "cache"
OVERLAY_PATH = CACHE_DIR / "texto.ass"

# Diagnóstico local. La carpeta completa `data/` está ignorada por Git.
LOG_DIR = DATA_DIR / "logs"
LOG_PATH = LOG_DIR / "selah-presenter.log"
