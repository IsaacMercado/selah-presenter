"""Mediciones reproducibles de los flujos señalados por la fase 9.

Uso:

    xvfb-run -a ./scripts/uv run python scripts/benchmark.py
    xvfb-run -a ./scripts/uv run python scripts/benchmark.py --json /tmp/perf.json

Las cifras dependen de la máquina. El objetivo es comparar el mismo entorno
antes y después de cada cambio, no publicar un número absoluto.
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import gc
import json
import os
import statistics
import sys
import tempfile
import time
import tracemalloc
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from selah_presenter.bible import BibleManager  # noqa: E402
from selah_presenter.library import HymnLibrary  # noqa: E402
from selah_presenter.paths import AppPaths  # noqa: E402
from selah_presenter.playlist import HistoryStore, ItemKind, PlaylistItem  # noqa: E402
from selah_presenter.ui.text_overlay import build_ass, write_ass  # noqa: E402

ITERATIONS_DEFAULT = 5
HISTORY_SIZE = 200


def measure(
    function: Callable[[], object],
    *,
    iterations: int,
    warmup: int = 1,
) -> dict[str, float]:
    for _ in range(warmup):
        function()
    samples: list[float] = []
    for _ in range(iterations):
        gc.collect()
        start = time.perf_counter()
        function()
        samples.append((time.perf_counter() - start) * 1000)
    return {
        "mean_ms": round(statistics.fmean(samples), 3),
        "median_ms": round(statistics.median(samples), 3),
        "min_ms": round(min(samples), 3),
        "max_ms": round(max(samples), 3),
    }


def _hymn_text(index: int) -> str:
    return (
        f"Himno {index}: Cantad alegres al Señor, proclamad su amor y su "
        "misericordia cada día; su fidelidad permanece para siempre."
    )


def _history_items(count: int) -> list[PlaylistItem]:
    return [
        PlaylistItem(
            kind=ItemKind.TEXT,
            title=f"Texto {index}",
            body=f"Contenido del elemento {index} para el historial.",
        )
        for index in range(count)
    ]


def _discover_paths() -> AppPaths:
    """Rutas reales del proyecto; si faltan datos usa los fixtures de prueba."""
    paths = AppPaths.discover(project_root=ROOT)
    if not paths.ext_xml_path.exists():
        from tests.fixtures import write_hymn_fixture

        fixture_root = Path(tempfile.mkdtemp(prefix="selah-bench-hymns-"))
        fixture = write_hymn_fixture(fixture_root)
        paths = dataclasses.replace(
            paths,
            ext_xml_path=fixture.xml_path,
            letters_dir=fixture.letters_dir,
            media_dir=fixture.media_dir,
        )
    return paths


def _temporary_runtime_paths(paths: AppPaths, root: Path) -> AppPaths:
    runtime = dataclasses.replace(
        paths,
        user_data_dir=root / "user",
        content_path=root / "user" / "contenido.json",
        history_path=root / "user" / "historial.json",
        bibles_dir=root / "user" / "bibles",
        config_dir=root / "config",
        bible_settings_path=root / "config" / "bible_settings.json",
        cache_dir=root / "cache",
        cache_overlay_path=root / "cache" / "overlay.ass",
        thumbnails_dir=root / "cache" / "thumbs",
        log_dir=root / "log",
        log_path=root / "log" / "app.log",
    )
    runtime.prepare()
    return runtime


def _run_headless(paths: AppPaths, iterations: int) -> dict[str, Any]:
    results: dict[str, Any] = {}
    with tempfile.TemporaryDirectory(prefix="selah-bench-headless-") as temporary:
        root = Path(temporary)
        bible_root = root / "bibles"
        settings = root / "bible-settings.json"
        ass_path = root / "benchmark.ass"

        def load_library() -> HymnLibrary:
            return HymnLibrary(paths.ext_xml_path, paths.letters_dir, paths.media_dir)

        results["library_load"] = measure(load_library, iterations=iterations)

        bible_json = paths.bible_json_path
        if bible_json.exists():
            manager = BibleManager(bible_root, bible_json, settings)
            results["bible_refresh"] = measure(
                manager.refresh,
                iterations=max(2, iterations),
            )
            manager.close()
        else:
            results["bible_refresh"] = {"skipped": True, "reason": "sin Biblia local"}

        body = "\n".join(_hymn_text(index) for index in range(8))

        def build_only() -> str:
            return build_ass("Medición de rendimiento", body, 1920, 1080)

        def write_only() -> Path:
            return write_ass(ass_path, "Medición de rendimiento", body, 1920, 1080)

        results["projection_ass_build"] = measure(build_only, iterations=iterations)
        results["projection_ass_write"] = measure(write_only, iterations=iterations)

    store = HistoryStore(limit=HISTORY_SIZE)
    for item in reversed(_history_items(HISTORY_SIZE)):
        store.add(item)
    results["_history_setup_items"] = len(store)

    return results


def _run_ui(
    paths: AppPaths,
    iterations: int,
) -> dict[str, Any]:
    try:
        import wx
    except Exception as exc:  # noqa: BLE001 - sin backend gráfico
        return {"skipped": True, "reason": f"wx no disponible: {exc}"}

    results: dict[str, Any] = {}
    _ = wx.App(False)
    temp = tempfile.TemporaryDirectory(prefix="selah-bench-ui-")
    runtime = _temporary_runtime_paths(paths, Path(temp.name))

    from selah_presenter.ui.history_panel import HistoryPanel
    from selah_presenter.ui.contexts import HistoryContext
    from selah_presenter.ui.main_frame import MainFrame
    from selah_presenter.ui.slide_panel import SlidePanel
    from selah_presenter.ui.text_panel import TextPanel

    def cleanup_frame(frame: wx.Frame) -> None:
        with contextlib.suppress(Exception):
            frame._instance_timer.Stop()
        frame.controller.close()
        frame.quotes_tab.close()
        frame.Destroy()
        wx.Yield()

    def startup_once() -> MainFrame:
        frame = MainFrame(paths=runtime)
        frame.Hide()
        cleanup_frame(frame)
        return frame

    results["startup"] = measure(startup_once, iterations=iterations, warmup=1)

    frame = MainFrame(paths=runtime)
    frame.Hide()

    def switch_tabs() -> None:
        for page in (1, 2, 0):
            frame.notebook.SetSelection(page)
            frame.notebook.Layout()
            frame.Layout()
            wx.Yield()

    results["tab_switch_cycle"] = measure(
        switch_tabs,
        iterations=iterations,
        warmup=1,
    )

    def reload_versions() -> None:
        frame.quotes_tab._load_versions()

    results["quotes_versions_reload"] = measure(
        reload_versions,
        iterations=iterations,
    )

    class FakeController:
        def add_listener(self, _listener: object) -> None:
            return None

        def navigate_previous(self) -> None:
            return None

        def navigate_next(self) -> None:
            return None

        def toggle_pause(self) -> None:
            return None

        def stop(self, **_kwargs: object) -> None:
            return None

    class FakeThumbnails:
        def request(self, _source: str, _callback: object) -> None:
            return None

    store = HistoryStore(limit=HISTORY_SIZE)
    for item in reversed(_history_items(HISTORY_SIZE)):
        store.add(item)

    history_frame = wx.Frame(None, size=(420, 800))
    panel = HistoryPanel(
        history_frame,
        HistoryContext(
            history=store,
            controller=FakeController(),  # type: ignore[arg-type]
            thumbnails=FakeThumbnails(),  # type: ignore[arg-type]
            app=None,  # type: ignore[arg-type]
            show_status=lambda _text: None,
            user_data_dir=runtime.user_data_dir,
        ),
    )
    history_frame.Show()
    wx.Yield()
    apply_change = getattr(panel, "sync", panel.refresh)
    addition_counter = 0

    def add_history_item() -> None:
        nonlocal addition_counter
        addition_counter += 1
        store.add(
            PlaylistItem(
                kind=ItemKind.TEXT,
                title=f"Nuevo {addition_counter}",
                body=f"Cuerpo nuevo {addition_counter}",
            )
        )
        apply_change()

    results["history_add"] = measure(add_history_item, iterations=iterations)
    results["history_apply_method"] = apply_change.__name__
    results["history_rows"] = len(panel._rows)

    def full_refresh() -> None:
        panel.refresh()

    results["history_full_refresh"] = measure(
        full_refresh,
        iterations=iterations,
    )

    text_frame = wx.Frame(None, size=(1280, 720))
    text_panel = TextPanel(text_frame)
    text_panel.set_text(
        "Medición de texto",
        "\n".join(_hymn_text(index) for index in range(16)),
    )
    text_frame.Show()
    text_frame.Layout()
    wx.Yield()
    memory = wx.MemoryDC(wx.Bitmap(1280, 720))
    compute = getattr(text_panel, "_compute_layout", None)
    ensure = getattr(text_panel, "_ensure_layout", None)
    if compute is not None:
        results["text_layout_uncached"] = measure(
            lambda: compute(memory, 1280, 720),
            iterations=iterations,
        )
    if ensure is not None:
        ensure(memory, 1280, 720)
        results["text_layout_cached"] = measure(
            lambda: ensure(memory, 1280, 720),
            iterations=iterations,
        )
    memory.SelectObject(wx.NullBitmap)

    slide_frame = wx.Frame(None, size=(1280, 720))
    slide_panel = SlidePanel(slide_frame)
    image = wx.Image(3840, 2160)
    image.SetRGB(wx.Rect(0, 0, 3840, 2160), 20, 20, 20)
    slide_panel.set_image(image)
    slide_frame.Show()
    wx.Yield()

    def rescale(quality: int) -> wx.Image:
        return image.Scale(1280, 720, quality)

    results["image_scale_high"] = measure(
        lambda: rescale(wx.IMAGE_QUALITY_HIGH),
        iterations=iterations,
    )
    results["image_scale_normal"] = measure(
        lambda: rescale(wx.IMAGE_QUALITY_NORMAL),
        iterations=iterations,
    )
    results["image_scale_nearest"] = measure(
        lambda: rescale(wx.IMAGE_QUALITY_NEAREST),
        iterations=iterations,
    )

    from selah_presenter.ui.thumbnails import ThumbnailCache

    class FakeTasks:
        def submit(self, *_args: object, **_kwargs: object) -> None:
            return None

    thumb_dir = runtime.thumbnails_dir
    thumb_dir.mkdir(parents=True, exist_ok=True)
    files: list[Path] = []
    for index in range(300):
        path = thumb_dir / f"local-{index}.jpg"
        path.write_bytes(b"thumb")
        files.append(path)
    cache = ThumbnailCache(
        thumb_dir,
        tasks=FakeTasks(),  # type: ignore[arg-type]
        loader=lambda path, _size: path.read_bytes(),
        max_memory_items=64,
    )
    for path in files:
        cache.request(str(path), lambda _bitmap: None)
    results["thumbnail_memory_items"] = len(cache._memory)
    results["thumbnail_memory_limit"] = cache._max_memory_items

    slide_frame.Destroy()
    text_frame.Destroy()
    history_frame.Destroy()
    frame.Destroy()
    wx.Yield()

    with tempfile.TemporaryDirectory(prefix="selah-bench-memory-") as memory_dir:
        memory_paths = _temporary_runtime_paths(paths, Path(memory_dir))
        tracemalloc.start()
        tracemalloc_frame = MainFrame(paths=memory_paths)
        tracemalloc_frame.Hide()
        current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        results["startup_memory_current_mb"] = round(current / (1024 * 1024), 3)
        results["startup_memory_peak_mb"] = round(peak / (1024 * 1024), 3)
        cleanup_frame(tracemalloc_frame)

    temp.cleanup()

    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=ITERATIONS_DEFAULT)
    parser.add_argument("--json", type=Path, default=None)
    parser.add_argument(
        "--headless-only",
        action="store_true",
        help="Omite las mediciones que necesitan wx y una pantalla.",
    )
    args = parser.parse_args()

    paths = _discover_paths()
    results: dict[str, Any] = {
        "environment": {
            "python": sys.version.split()[0],
            "iterations": args.iterations,
            "history_size": HISTORY_SIZE,
            "display": os.environ.get("DISPLAY", ""),
        }
    }
    results.update(_run_headless(paths, args.iterations))
    if not args.headless_only:
        results.update(_run_ui(paths, args.iterations))

    payload = json.dumps(results, indent=2, ensure_ascii=False)
    print(payload)
    if args.json is not None:
        args.json.write_text(payload + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
