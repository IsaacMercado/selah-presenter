"""Rutas portables para recursos, datos de usuario, configuración y caché."""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from platformdirs import (
    user_cache_dir,
    user_config_dir,
    user_data_dir,
    user_log_dir,
)

from .storage import StorageConflictError, StorageError, atomic_write_bytes

APP_NAME = "selah-presenter"
PROJECT_ROOT = Path(__file__).resolve().parents[2]

ENV_PREFIX = "SELAH_PRESENTER"
LEGACY_ENV_PREFIX = "HIMNARIO"


def _env(name: str, environ: Mapping[str, str]) -> str | None:
    return environ.get(f"{ENV_PREFIX}_{name}") or environ.get(
        f"{LEGACY_ENV_PREFIX}_{name}"
    )


def _path(value: str | None, default: Path) -> Path:
    return Path(value).expanduser().resolve() if value else default


def _first_existing(*paths: Path) -> Path:
    for path in paths:
        if path.exists():
            return path
    return paths[0]


@dataclass(frozen=True)
class AppPaths:
    project_root: Path
    media_root: Path
    ext_xml_path: Path
    letters_dir: Path
    media_dir: Path
    bible_json_path: Path
    content_seed_path: Path
    legacy_data_dir: Path
    user_data_dir: Path
    content_path: Path
    history_path: Path
    bibles_dir: Path
    backgrounds_dir: Path
    config_dir: Path
    bible_settings_path: Path
    cache_dir: Path
    cache_overlay_path: Path
    thumbnails_dir: Path
    log_dir: Path
    log_path: Path

    @classmethod
    def discover(
        cls,
        *,
        project_root: Path | None = None,
        environ: Mapping[str, str] | None = None,
    ) -> AppPaths:
        """Construye rutas sin crear ni mover archivos."""
        root = (project_root or PROJECT_ROOT).expanduser().resolve()
        env = os.environ if environ is None else environ
        local_data = root / "data"
        sibling = root.parent / "himnario"

        media_override = _env("DATA", env)
        if media_override:
            media_root = Path(media_override).expanduser().resolve()
            ext_xml_path = media_root / "data.xml"
            letters_dir = media_root / "Letra"
            media_dir = media_root / "Musica"
            bible_json_path = media_root / "Biblia" / "rv1960.json"
            content_seed_path = media_root / "Contenido" / "contenido.json"
        else:
            media_root = sibling.resolve()
            ext_xml_path = local_data / "data.xml"
            letters_dir = _first_existing(
                media_root / "Letra",
                local_data / "Letra",
            )
            media_dir = _first_existing(
                media_root / "Musica",
                local_data / "Musica",
            )
            bible_json_path = _first_existing(
                media_root / "Biblia" / "rv1960.json",
                local_data / "bibles" / "rv1960.json",
            )
            content_seed_path = _first_existing(
                media_root / "Contenido" / "contenido.json",
                local_data / "Contenido" / "contenido.json",
            )

        user_data = _path(
            _env("USER_DATA", env),
            Path(user_data_dir(APP_NAME, appauthor=False)),
        )
        config_dir = _path(
            _env("CONFIG", env),
            Path(user_config_dir(APP_NAME, appauthor=False)),
        )
        cache_dir = _path(
            _env("CACHE", env),
            Path(user_cache_dir(APP_NAME, appauthor=False)),
        )
        log_dir = _path(
            _env("LOG_DIR", env),
            Path(user_log_dir(APP_NAME, appauthor=False)),
        )
        bibles_dir = _path(_env("BIBLES", env), user_data / "bibles")
        thumbnails_dir = _path(_env("THUMBNAILS", env), cache_dir / "thumbnails")

        return cls(
            project_root=root,
            media_root=media_root,
            ext_xml_path=ext_xml_path,
            letters_dir=letters_dir,
            media_dir=media_dir,
            bible_json_path=bible_json_path,
            content_seed_path=content_seed_path,
            legacy_data_dir=local_data,
            user_data_dir=user_data,
            content_path=_path(_env("CONTENT", env), user_data / "contenido.json"),
            history_path=_path(_env("HISTORY", env), user_data / "historial.json"),
            bibles_dir=bibles_dir,
            backgrounds_dir=_path(
                _env("BACKGROUNDS", env),
                user_data / "backgrounds",
            ),
            config_dir=config_dir,
            bible_settings_path=config_dir / "bible_settings.json",
            cache_dir=cache_dir,
            cache_overlay_path=cache_dir / "texto.ass",
            thumbnails_dir=thumbnails_dir,
            log_dir=log_dir,
            log_path=log_dir / "selah-presenter.log",
        )

    def prepare(self, logger: logging.Logger | None = None) -> list[str]:
        """Crea las carpetas y migra datos editables desde el árbol antiguo.

        La migración copia solo cuando el destino no existe y nunca modifica el
        archivo original del checkout.
        """
        for directory in (
            self.user_data_dir,
            self.config_dir,
            self.cache_dir,
            self.log_dir,
            self.bibles_dir,
            self.thumbnails_dir,
            self.backgrounds_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)

        messages: list[str] = []
        migrations = (
            ("contenido", self.legacy_data_dir / "contenido.json", self.content_path),
            ("historial", self.legacy_data_dir / "historial.json", self.history_path),
            (
                "configuración bíblica",
                self.legacy_data_dir / "bible_settings.json",
                self.bible_settings_path,
            ),
        )
        for label, source, destination in migrations:
            copied, error = self._copy_if_missing(source, destination)
            if copied:
                messages.append(f"Migrado {label}: {source} -> {destination}")
            elif error:
                messages.append(error)

        for label, source, destination in (
            (
                "Biblias",
                self.legacy_data_dir / "bibles",
                self.bibles_dir,
            ),
            (
                "miniaturas",
                self.legacy_data_dir / "thumbnails",
                self.thumbnails_dir,
            ),
        ):
            if not source.is_dir():
                continue
            copied = 0
            for path in sorted(source.iterdir()):
                if not path.is_file() or path.name.startswith("."):
                    continue
                was_copied, error = self._copy_if_missing(path, destination / path.name)
                if was_copied:
                    copied += 1
                elif error:
                    messages.append(error)
            if copied:
                messages.append(f"Migrados {copied} archivos de {label}")

        if logger is not None:
            for message in messages:
                logger.info(message)
        return messages

    @staticmethod
    def _copy_if_missing(source: Path, destination: Path) -> tuple[bool, str | None]:
        try:
            if not source.is_file() or destination.exists():
                return False, None
            if source.resolve() == destination.resolve():
                return False, None
            atomic_write_bytes(
                destination,
                source.read_bytes(),
                backup=False,
                overwrite=False,
            )
        except StorageConflictError:
            return False, None
        except (OSError, StorageError) as exc:
            return False, f"No se pudo migrar {source} a {destination}: {exc}"
        return True, None
