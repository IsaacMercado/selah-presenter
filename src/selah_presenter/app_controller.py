"""Casos de uso de la aplicación, independientes de wx.

Coordina historial, reproducción, proyección y apertura de archivos/URLs. La
interfaz inyecta los adaptadores concretos de reproducción y ventanas.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from .errors import AppError
from .library import HymnLibrary
from .models import Hymn
from .playback import MediaKind, ProjectionPort
from .playlist import (
    HistoryStore,
    ItemKind,
    PlaylistError,
    PlaylistItem,
    hymn_item,
)
from .text_style import TextStyle
from .youtube import video_id_from_url

logger = logging.getLogger(__name__)


class TransportPort(Protocol):
    media: MediaKind

    def stop(
        self,
        *,
        message: str = "",
        notify: bool = True,
        error: bool = False,
    ) -> None: ...


class AppController:
    def __init__(
        self,
        *,
        library: HymnLibrary,
        history: HistoryStore,
        transport: TransportPort,
        ensure_projection: Callable[[], ProjectionPort],
        start_hymn: Callable[[Hymn, bool], None],
        start_video: Callable[[str, bool, str], None],
        on_history_changed: Callable[[], None] | None = None,
        on_status: Callable[[str], None] | None = None,
        on_activate: Callable[[], None] | None = None,
        default_style: Callable[[], TextStyle] | None = None,
    ) -> None:
        self.library = library
        self.history = history
        self.transport = transport
        self.ensure_projection = ensure_projection
        self._start_hymn = start_hymn
        self._start_video = start_video
        self._on_history_changed = on_history_changed or (lambda: None)
        self._on_status = on_status or (lambda _text: None)
        self._on_activate = on_activate or (lambda: None)
        self._default_style = default_style

    # ---- Historial ----------------------------------

    def record_item(self, item: PlaylistItem) -> bool:
        try:
            self.history.add(item)
            return True
        except PlaylistError as exc:
            logger.error("No se pudo guardar el historial: %s", exc)
            self._on_status(f"No se pudo guardar el historial: {exc}")
            return False
        finally:
            self._on_history_changed()

    # ---- Reproducción -------------------------------

    def play_hymn(self, hymn: Hymn, *, project: bool = False) -> None:
        self.record_item(hymn_item(hymn))
        self._start_hymn(hymn, project)

    def play_video(
        self,
        target: str,
        *,
        project: bool,
        title: str,
        thumbnail: str = "",
        kind: ItemKind = ItemKind.YOUTUBE,
        duration: str = "",
    ) -> None:
        item = PlaylistItem(
            kind=kind,
            title=title or Path(target).name or target,
            ref=target,
            thumbnail=thumbnail,
            duration=duration,
        )
        self.record_item(item)
        self._start_video(target, project, item.title)

    def show_text(
        self,
        title: str,
        body: str,
        *,
        kind: ItemKind = ItemKind.VERSE,
        subtitle: str = "",
        background: str = "",
        style: TextStyle | None = None,
    ) -> None:
        if style is None and self._default_style is not None:
            style = self._default_style()
        self.record_item(
            PlaylistItem(
                kind=kind,
                title=title,
                body=body,
                subtitle=subtitle,
                background=background,
            )
        )
        self.project_text(title, body, background=background, style=style)

    # ---- Proyección --------------------------------

    def project_slide(self, path: str) -> None:
        if self.transport.media is MediaKind.VIDEO:
            self.transport.stop()
        if not self.ensure_projection().show_slide(path):
            self._on_status(f"No se pudo mostrar la diapositiva: {path}")

    def project_text(
        self,
        title: str,
        body: str,
        *,
        background: str = "",
        style: TextStyle | None = None,
    ) -> None:
        if self.transport.media is not MediaKind.NONE:
            self.transport.stop()
        self.ensure_projection().show_text(
            title,
            body,
            background=background or None,
            style=style,
        )

    # ---- Historial ----------------------------------

    def replay_item(self, item: PlaylistItem, *, project: bool) -> None:
        if item.kind is ItemKind.HYMN:
            hymn = self.library.by_num(item.ref)
            if hymn is None:
                self._on_status(f"No se encontró el himno {item.ref}")
                return
            self.play_hymn(hymn, project=project)
            return

        if item.kind in (ItemKind.VERSE, ItemKind.TEXT):
            self.show_text(
                item.title,
                item.body,
                kind=item.kind,
                subtitle=item.subtitle,
                background=item.background,
            )
            return

        if item.kind is ItemKind.VIDEO:
            path = Path(item.ref).expanduser()
            if not path.exists():
                self._on_status(f"No existe el archivo: {path}")
                return
            self.play_video(
                str(path),
                project=project,
                title=item.title,
                thumbnail=item.thumbnail,
                kind=ItemKind.VIDEO,
                duration=item.duration,
            )
            return

        self.play_video(
            item.ref,
            project=project,
            title=item.title,
            thumbnail=item.thumbnail,
            kind=ItemKind.YOUTUBE,
            duration=item.duration,
        )

    # ---- Apertura externa --------------------------

    def enqueue_targets(self, targets: list[str]) -> int:
        """Agrega archivos, URLs o listas al historial. Devuelve el total."""
        added = 0
        for raw in targets:
            target = raw.strip()
            if not target:
                continue
            if target.startswith(("http://", "https://")):
                identifier = video_id_from_url(target)
                thumbnail = (
                    f"https://i.ytimg.com/vi/{identifier}/mqdefault.jpg"
                    if identifier
                    else ""
                )
                self.record_item(
                    PlaylistItem(
                        kind=ItemKind.YOUTUBE,
                        title=target,
                        ref=target,
                        thumbnail=thumbnail,
                    )
                )
                added += 1
                continue

            path = Path(target).expanduser()
            if not path.exists():
                self._on_status(f"No existe: {path}")
                continue
            if path.suffix.lower() == ".json":
                try:
                    count = self.history.load_from(path)
                except AppError as exc:
                    self._on_status(str(exc))
                    continue
                self._on_history_changed()
                self._on_status(f"Lista cargada: {path.name} ({count} elementos)")
                added += count
                continue

            self.record_item(
                PlaylistItem(
                    kind=ItemKind.VIDEO,
                    title=path.stem,
                    ref=str(path.resolve()),
                    subtitle=str(path.parent),
                )
            )
            added += 1

        if added:
            self._on_status(f"{added} elemento(s) agregados a la lista")
            self._on_activate()
        return added
