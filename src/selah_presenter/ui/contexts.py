"""Interfaces reducidas que reciben las pestañas y paneles."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ..app_controller import AppController
from ..backgrounds.settings import BackgroundSettings
from ..library import HymnLibrary
from ..models import Hymn
from ..paths import AppPaths
from ..playback import PlaybackController
from ..playlist import HistoryStore, PlaylistItem
from ..service_plan import ServicePlan
from ..tasks import TaskManager
from ..text_style import TextStyleStore
from .thumbnails import ThumbnailCache


@dataclass(frozen=True)
class HymnsContext:
    library: HymnLibrary
    controller: PlaybackController
    app: AppController
    show_status: Callable[[str], None]
    set_title: Callable[[str], None]
    is_showing_slides: Callable[[], bool]
    default_background: Callable[[], str] = lambda: ""

    def play_hymn(self, hymn: Hymn, *, project: bool = False) -> None:
        self.app.play_hymn(hymn, project=project)

    def record_item(self, item: PlaylistItem) -> None:
        self.app.record_item(item)

    def project_slide(self, path: str) -> None:
        self.app.project_slide(path)


@dataclass(frozen=True)
class QuotesContext:
    paths: AppPaths
    tasks: TaskManager
    app: AppController
    show_status: Callable[[str], None]
    default_background: Callable[[], str] = lambda: ""

    def show_text(self, *args, **kwargs) -> None:
        self.app.show_text(*args, **kwargs)


@dataclass(frozen=True)
class LyricsContext:
    backgrounds_dir: Path
    legacy_backgrounds_dir: Path
    cache_dir: Path
    background_settings: BackgroundSettings
    text_style_store: TextStyleStore
    app: AppController
    tasks: TaskManager
    show_status: Callable[[str], None]


@dataclass(frozen=True)
class VideosContext:
    controller: PlaybackController
    tasks: TaskManager
    thumbnails: ThumbnailCache
    app: AppController
    show_status: Callable[[str], None]

    def play_video(self, *args, **kwargs) -> None:
        self.app.play_video(*args, **kwargs)


@dataclass(frozen=True)
class HistoryContext:
    history: HistoryStore
    controller: PlaybackController
    thumbnails: ThumbnailCache
    app: AppController
    show_status: Callable[[str], None]
    user_data_dir: Path
    add_to_service: Callable[[PlaylistItem], None] | None = None

    def replay_item(self, item: PlaylistItem, *, project: bool) -> None:
        self.app.replay_item(item, project=project)


@dataclass(frozen=True)
class ServiceContext:
    plan: ServicePlan
    app: AppController
    show_status: Callable[[str], None]
    user_data_dir: Path

    def replay_item(self, item: PlaylistItem, *, project: bool) -> None:
        self.app.replay_item(item, project=project)
