"""Rutas y configuración global.

Este módulo conserva los nombres históricos para consumidores internos y
pruebas. La aplicación construye e inyecta su propio :class:`AppPaths`.
"""

from __future__ import annotations

from .paths import ENV_PREFIX, LEGACY_ENV_PREFIX, AppPaths

DEFAULT_PATHS = AppPaths.discover()
PROJECT_ROOT = DEFAULT_PATHS.project_root

SIBLING_ROOT = PROJECT_ROOT.parent / "himnario"
LOCAL_DATA_DIR = DEFAULT_PATHS.legacy_data_dir
ENV_DATA_ROOT = None  # Conservado por compatibilidad; usar DEFAULT_PATHS.media_root.

DATA_ROOT = DEFAULT_PATHS.media_root
EXT_XML_PATH = DEFAULT_PATHS.ext_xml_path
LETTERS_DIR = DEFAULT_PATHS.letters_dir
MEDIA_DIR = DEFAULT_PATHS.media_dir
BIBLE_PATH = DEFAULT_PATHS.bible_json_path

DATA_DIR = DEFAULT_PATHS.user_data_dir
CONTENT_PATH = DEFAULT_PATHS.content_path
BIBLES_DIR = DEFAULT_PATHS.bibles_dir
BIBLE_SETTINGS_PATH = DEFAULT_PATHS.bible_settings_path

HISTORY_PATH = DEFAULT_PATHS.history_path
THUMBNAILS_DIR = DEFAULT_PATHS.thumbnails_dir

CACHE_DIR = DEFAULT_PATHS.cache_dir
OVERLAY_PATH = DEFAULT_PATHS.cache_overlay_path

LOG_DIR = DEFAULT_PATHS.log_dir
LOG_PATH = DEFAULT_PATHS.log_path

__all__ = [
    "BIBLE_PATH",
    "BIBLE_SETTINGS_PATH",
    "BIBLES_DIR",
    "CACHE_DIR",
    "CONTENT_PATH",
    "DATA_DIR",
    "DATA_ROOT",
    "ENV_DATA_ROOT",
    "ENV_PREFIX",
    "EXT_XML_PATH",
    "HISTORY_PATH",
    "LEGACY_ENV_PREFIX",
    "LETTERS_DIR",
    "LOCAL_DATA_DIR",
    "LOG_DIR",
    "LOG_PATH",
    "MEDIA_DIR",
    "OVERLAY_PATH",
    "PROJECT_ROOT",
    "SIBLING_ROOT",
    "THUMBNAILS_DIR",
]
