#!/usr/bin/env python3
"""Extrae los cambios de diapositiva de los videos de himnos.

Flujo de trabajo
----------------
1. ``extract`` recorre ``data/Video/*.mp4``, detecta cuándo cambia la imagen y
   guarda un JSON por himno en ``data/timings/``.
2. ``build`` vuelca esos JSON a ``data/data.xml``, que es el XML que consume la
   aplicación. El viejo ``scripts/data-ext.xml`` ya se eliminó.
3. ``all`` hace las dos cosas.

Los tiempos finales quedan en la línea de tiempo del **MP3** que reproduce la
app, no en la del video. Para eso se mide una sola vez el desfase de audio entre
ambos con correlación cruzada. Esto es importante porque el MP3 y el video no
siempre empiezan en el mismo instante: en este himnario el video suele estar
entre 0,5 s y 1 s retrasado respecto al MP3.

Uso
---
    python scripts/extract_data.py all
    python scripts/extract_data.py extract --only 1,100,570 --force --jobs 4
    python scripts/extract_data.py build
    python scripts/extract_data.py inspect 1

Requisitos: OpenCV, NumPy y ``ffmpeg`` en el PATH (solo para medir el desfase
de audio).
"""

from __future__ import annotations

import argparse
import copy
import difflib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = ROOT_DIR / "data"
DEFAULT_SOURCE_XML = ROOT_DIR / "scripts" / "data.xml"
DEFAULT_OUTPUT_XML = DEFAULT_DATA_DIR / "data.xml"

CACHE_VERSION = 4
MATCH_SIZE = (96, 72)  # ancho, alto; suficiente para distinguir diapositivas
CLASSIFY_INTERVAL_S = 0.10  # se compara contra las diapositivas 10 veces/s
DEFAULT_DIFF_THRESHOLD = 0.10  # pico mínimo para afinar el inicio de una transición
DEFAULT_SETTLE_SECONDS = 0.30  # tiempo que una diapositiva debe mantenerse
DEFAULT_MAX_DISTANCE = 40.0
DEFAULT_AUDIO_WINDOW = 20.0
DEFAULT_AUDIO_MAX_LAG = 5.0
MIN_AUDIO_CORRELATION = 0.50

# Ventana para localizar el comienzo real del fundido a partir del pico de
# diferencia entre fotogramas. El fundido puede durar hasta ~1 s.
REFINE_BEFORE_S = 0.80
REFINE_AFTER_S = 0.30
REFINE_CUTOFF_RATIO = 0.10


# ---------------------------------------------------------------------------
# Modelos
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class HymnMeta:
    number: int
    title: str


@dataclass(frozen=True)
class Slide:
    name: str
    gray: np.ndarray


@dataclass
class Segment:
    name: str
    start_video_ms: int
    start_ms: int
    distance: float


@dataclass(frozen=True)
class ExtractionConfig:
    data_dir: Path
    source_xml: Path
    output_xml: Path
    letters_dir: Path
    video_dir: Path
    media_dir: Path
    cache_dir: Path
    threshold: float = DEFAULT_DIFF_THRESHOLD
    settle_s: float = DEFAULT_SETTLE_SECONDS
    max_distance: float = DEFAULT_MAX_DISTANCE
    audio_mode: str = "auto"  # auto | none | segundos
    audio_window: float = DEFAULT_AUDIO_WINDOW
    audio_max_lag: float = DEFAULT_AUDIO_MAX_LAG

    def params(self) -> dict:
        """Parámetros que invalidan la caché si cambian."""
        return {
            "version": CACHE_VERSION,
            "threshold": self.threshold,
            "settle_s": self.settle_s,
            "max_distance": self.max_distance,
            "audio_mode": self.audio_mode,
            "audio_window": self.audio_window,
            "audio_max_lag": self.audio_max_lag,
            "match_size": list(MATCH_SIZE),
        }


# ---------------------------------------------------------------------------
# Utilidades generales
# ---------------------------------------------------------------------------


def natural_key(value: str) -> list[object]:
    """Ordena ``01.jpg``, ``02.jpg``, ..., ``10.jpg`` como un humano."""
    return [
        int(part) if part.isdigit() else part.casefold()
        for part in re.split(r"(\d+)", value)
    ]


def parse_number_list(value: str | None) -> set[int] | None:
    """Convierte ``1,3,10-12`` en ``{1, 3, 10, 11, 12}``."""
    if not value:
        return None
    numbers: set[int] = set()
    for part in value.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start, end = part.split("-", 1)
            numbers.update(range(int(start), int(end) + 1))
        else:
            numbers.add(int(part))
    return numbers


def parse_audio_mode(value: str) -> str:
    value = value.strip().lower()
    if value in {"auto", "none"}:
        return value
    float(value)  # valida que sea un número
    return value


def load_metadata(xml_path: Path) -> list[HymnMeta]:
    root = ET.parse(xml_path).getroot()
    hymns: list[HymnMeta] = []
    for element in root:
        if element.tag not in {"h", "hymn"}:
            continue
        number = element.attrib.get("n")
        title = element.attrib.get("t")
        if not number or not title:
            continue
        try:
            hymns.append(HymnMeta(number=int(number), title=title))
        except ValueError:
            continue
    hymns.sort(key=lambda hymn: hymn.number)
    return hymns


def find_letters_folder(letters_dir: Path, number: int) -> Path | None:
    prefix = f"{number:03d}"
    candidates = [
        path
        for path in letters_dir.iterdir()
        if path.is_dir() and path.name.startswith(prefix)
    ]
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]
    return min(candidates, key=lambda path: natural_key(path.name))


def load_slides(folder: Path) -> list[Slide]:
    paths = [
        path
        for path in folder.iterdir()
        if path.is_file() and path.suffix.lower() in {".jpg", ".jpeg", ".png"}
    ]
    paths.sort(key=lambda path: natural_key(path.name))

    slides: list[Slide] = []
    for path in paths:
        image = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if image is None:
            print(f"  aviso: no se pudo leer {path}", file=sys.stderr)
            continue
        gray = cv2.resize(image, MATCH_SIZE, interpolation=cv2.INTER_AREA).astype(
            np.float32
        )
        slides.append(Slide(name=path.name, gray=gray))
    return slides


def classify(
    thumb: np.ndarray, stack: np.ndarray, names: list[str]
) -> tuple[str, float]:
    """Devuelve la diapositiva más parecida y su distancia media.

    ``stack`` es un array ``(n_diapositivas, alto, ancho)``. Comparar contra el
    stack completo de una sola vez es mucho más rápido que recorrer las
    diapositivas en un bucle.
    """
    distances = np.abs(stack - thumb).mean(axis=(1, 2))
    index = int(np.argmin(distances))
    return names[index], float(distances[index])


def initial_fade_end(
    diffs: np.ndarray, fps: float, threshold: float, max_seconds: float = 2.0
) -> int:
    """Devuelve el último fotograma del fundido inicial desde negro.

    Al principio del video la imagen todavía se está aclarando y el clasificador
    puede confundir la diapositiva. Se espera a que termine ese fundido antes de
    aceptar la primera diapositiva; su tiempo de inicio sigue siendo 0.
    """
    limit = min(len(diffs), max(1, int(max_seconds * fps)))
    indices = np.nonzero(diffs[:limit] > threshold)[0]
    if len(indices) == 0:
        return 0
    # Si el cambio no empieza al principio, no es un fundido de entrada.
    if indices[0] > int(0.25 * fps):
        return 0
    return int(indices[-1]) + 1


def refine_transition(
    diffs: np.ndarray, coarse_frame: int, fps: float, min_peak: float
) -> int:
    """Ajusta el inicio de una transición usando la diferencia entre fotogramas.

    La clasificación por diapositiva detecta el cambio cerca del punto medio del
    fundido. El pico de diferencia entre fotogramas ocurre en ese mismo punto
    medio, así que se retrocede desde el pico hasta donde empezó a subir. Para
    fundidos entre imágenes casi iguales no hay pico claro y se conserva el
    fotograma detectado por clasificación.
    """
    before = max(1, round(REFINE_BEFORE_S * fps))
    after = max(1, round(REFINE_AFTER_S * fps))
    lower = max(0, coarse_frame - before)
    upper = min(len(diffs), coarse_frame + after + 1)
    if upper <= lower:
        return coarse_frame

    window = diffs[lower:upper]
    peak_offset = int(np.argmax(window))
    peak = lower + peak_offset
    max_diff = float(window[peak_offset])
    if max_diff < min_peak:
        return coarse_frame

    cutoff = max_diff * REFINE_CUTOFF_RATIO
    start = peak
    while start > lower and diffs[start - 1] > cutoff:
        start -= 1
    return start


# ---------------------------------------------------------------------------
# Detección de cambios de pantalla
# ---------------------------------------------------------------------------


def detect_segments(
    video_path: Path,
    slides: list[Slide],
    threshold: float,
    settle_s: float,
    max_distance: float,
) -> tuple[list[Segment], float, int]:
    """Detecta los segmentos estables del video en una sola pasada.

    En vez de comparar cada fotograma contra todas las diapositivas (lo que
    hacía lento el script anterior), se clasifica una vez cada 100 ms y se exige
    que el resultado se mantenga durante ``settle_s``. Como la clasificación
    detecta también cambios entre imágenes casi idénticas, después se afina el
    inicio con la diferencia entre fotogramas consecutivos.
    """
    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        raise RuntimeError(f"no se pudo abrir el video: {video_path}")

    fps = float(capture.get(cv2.CAP_PROP_FPS))
    if not math.isfinite(fps) or fps <= 0:
        fps = 30.0

    names = [slide.name for slide in slides]
    stack = np.stack([slide.gray for slide in slides])

    sample_interval = max(1, round(CLASSIFY_INTERVAL_S * fps))
    stable_needed = max(2, round(settle_s / CLASSIFY_INTERVAL_S))

    diffs: list[float] = []
    samples: list[tuple[int, str, float]] = []
    previous: np.ndarray | None = None
    frame_index = 0

    while True:
        ok, frame = capture.read()
        if not ok:
            break

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        thumb = cv2.resize(gray, MATCH_SIZE, interpolation=cv2.INTER_AREA).astype(
            np.float32
        )

        if previous is None:
            diff = 0.0
        else:
            diff = float(np.abs(thumb - previous).mean())
        diffs.append(diff)

        if frame_index % sample_interval == 0:
            name, distance = classify(thumb, stack, names)
            samples.append((frame_index, name, distance))

        previous = thumb
        frame_index += 1

    capture.release()
    diff_array = np.asarray(diffs, dtype=np.float32)
    first_allowed_frame = initial_fade_end(diff_array, fps, threshold) + round(
        settle_s * fps
    )

    segments: list[Segment] = []
    current_slide: str | None = None
    run_name: str | None = None
    run_start = 0
    run_count = 0

    for frame_idx, name, distance in samples:
        if name == run_name:
            run_count += 1
        else:
            run_name = name
            run_start = frame_idx
            run_count = 1

        if current_slide is None and frame_idx < first_allowed_frame:
            continue
        if run_count < stable_needed or name == current_slide:
            continue
        if distance > max_distance:
            continue

        if current_slide is None:
            start_frame = 0
        else:
            start_frame = refine_transition(diff_array, run_start, fps, threshold)
            if segments:
                previous_start = round(segments[-1].start_video_ms * fps / 1000)
                start_frame = max(start_frame, previous_start + 1)
            start_frame = max(0, start_frame)

        start_video_ms = round(start_frame / fps * 1000)
        segments.append(
            Segment(
                name=name,
                start_video_ms=start_video_ms,
                start_ms=start_video_ms,
                distance=distance,
            )
        )
        current_slide = name

    # Caso raro: video de un solo fotograma o sin un tramo estable suficiente.
    if not segments and previous is not None and slides:
        name, distance = classify(previous, stack, names)
        if distance <= max_distance:
            segments.append(
                Segment(name=name, start_video_ms=0, start_ms=0, distance=distance)
            )

    return segments, fps, frame_index


# ---------------------------------------------------------------------------
# Desfase de audio video <-> mp3
# ---------------------------------------------------------------------------


def probe_duration(path: Path) -> float | None:
    """Duración en segundos según ffprobe, o ``None`` si no se puede leer."""
    if shutil.which("ffprobe") is None:
        return None
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "csv=p=0",
                str(path),
            ],
            capture_output=True,
            check=False,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    try:
        return float(result.stdout.strip())
    except ValueError:
        return None


def _ffmpeg_pcm(
    path: Path, seconds: float, sample_rate: int = 8000
) -> np.ndarray | None:
    command = [
        "ffmpeg",
        "-v",
        "error",
        "-nostdin",
        "-i",
        str(path),
        "-t",
        str(seconds),
        "-f",
        "s16le",
        "-ac",
        "1",
        "-ar",
        str(sample_rate),
        "-",
    ]
    try:
        result = subprocess.run(command, capture_output=True, check=False, timeout=90)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0 or not result.stdout:
        return None
    return np.frombuffer(result.stdout, dtype=np.int16).astype(np.float64)


def measure_audio_offset(
    video_path: Path,
    audio_path: Path,
    window_s: float,
    max_lag_s: float,
    sample_rate: int = 8000,
) -> tuple[float, float | None]:
    """Mide cuánto está retrasado el audio del video respecto al MP3.

    Un resultado positivo significa que el evento del video ocurre ``offset``
    segundos *después* que el mismo evento en el MP3. Por eso, para pasar un
    tiempo del video a la línea de tiempo del MP3 hay que restarle el offset.
    """
    if not audio_path.exists() or shutil.which("ffmpeg") is None:
        return 0.0, None

    video = _ffmpeg_pcm(video_path, window_s, sample_rate)
    audio = _ffmpeg_pcm(audio_path, window_s, sample_rate)
    if video is None or audio is None:
        return 0.0, None

    length = min(len(video), len(audio))
    if length < sample_rate:
        return 0.0, None

    video = video[:length] - video[:length].mean()
    audio = audio[:length] - audio[:length].mean()

    fft_size = 1
    while fft_size < 2 * length:
        fft_size <<= 1

    spectrum = np.fft.rfft(video, fft_size) * np.conj(np.fft.rfft(audio, fft_size))
    correlation = np.fft.irfft(spectrum, fft_size)

    max_lag = int(max_lag_s * sample_rate)
    lags = np.arange(-max_lag, max_lag + 1)
    values = correlation[lags % fft_size] / np.maximum(length - np.abs(lags), 1)
    best_lag = int(lags[int(np.argmax(values))])

    if best_lag >= 0:
        left = audio[: length - best_lag]
        right = video[best_lag:length]
    else:
        left = audio[-best_lag:length]
        right = video[: length + best_lag]

    norm = float(np.linalg.norm(left) * np.linalg.norm(right))
    coefficient = float(np.dot(left, right) / norm) if norm else 0.0
    return best_lag / sample_rate, coefficient


# ---------------------------------------------------------------------------
# Extracción de un himno
# ---------------------------------------------------------------------------


def apply_audio_offset(segments: list[Segment], offset_ms: int) -> list[Segment]:
    adjusted: list[Segment] = []
    last_start = -1
    for index, segment in enumerate(segments):
        # La primera diapositiva siempre empieza en 0; el desfase de audio solo
        # se aplica a los cambios posteriores.
        start = 0 if index == 0 else max(0, segment.start_video_ms - offset_ms)
        if start <= last_start:
            start = last_start + 1
        adjusted.append(
            Segment(
                name=segment.name,
                start_video_ms=segment.start_video_ms,
                start_ms=start,
                distance=segment.distance,
            )
        )
        last_start = start
    return adjusted


def extract_hymn(meta: HymnMeta, config: ExtractionConfig) -> dict:
    video_path = config.video_dir / f"{meta.number:03d}.mp4"
    if not video_path.exists():
        raise FileNotFoundError(f"video no encontrado: {video_path}")

    folder = find_letters_folder(config.letters_dir, meta.number)
    if folder is None:
        raise FileNotFoundError(
            f"carpeta de letra no encontrada para {meta.number:03d}"
        )

    slides = load_slides(folder)
    if not slides:
        raise RuntimeError(f"la carpeta no tiene imágenes: {folder}")

    segments, fps, frame_count = detect_segments(
        video_path,
        slides,
        threshold=config.threshold,
        settle_s=config.settle_s,
        max_distance=config.max_distance,
    )
    if not segments:
        raise RuntimeError(f"no se detectaron diapositivas en {video_path}")

    audio_path = config.media_dir / "Cantado" / f"{folder.name}.mp3"
    if config.audio_mode == "none":
        offset_s, coefficient = 0.0, None
    elif config.audio_mode == "auto":
        if not audio_path.exists():
            print(
                f"  aviso: no hay MP3 para {folder.name}; "
                "los tiempos quedan en la línea del video",
                file=sys.stderr,
            )
        offset_s, coefficient = measure_audio_offset(
            video_path,
            audio_path,
            window_s=config.audio_window,
            max_lag_s=config.audio_max_lag,
        )
        if coefficient is not None and coefficient < MIN_AUDIO_CORRELATION:
            print(
                f"  aviso: correlación de audio baja ({coefficient:.2f}) en "
                f"{audio_path.name}; no se aplica desfase",
                file=sys.stderr,
            )
            offset_s = 0.0
    else:
        offset_s, coefficient = float(config.audio_mode), None

    offset_ms = round(offset_s * 1000)
    segments = apply_audio_offset(segments, offset_ms)

    return {
        "number": meta.number,
        "title": meta.title,
        "video": str(video_path),
        "video_mtime_ns": video_path.stat().st_mtime_ns,
        "audio": str(audio_path) if audio_path.exists() else None,
        "audio_mtime_ns": audio_path.stat().st_mtime_ns
        if audio_path.exists()
        else None,
        "folder": folder.name,
        "fps": fps,
        "duration_ms": round(frame_count / fps * 1000),
        "audio_offset_ms": offset_ms,
        "audio_corr": coefficient,
        "segments": [
            {
                "name": segment.name,
                "start_video_ms": segment.start_video_ms,
                "start_ms": segment.start_ms,
                "distance": round(segment.distance, 3),
            }
            for segment in segments
        ],
        "params": config.params(),
        "version": CACHE_VERSION,
    }


# ---------------------------------------------------------------------------
# Caché
# ---------------------------------------------------------------------------


def cache_path(cache_dir: Path, number: int) -> Path:
    return cache_dir / f"{number:03d}.json"


def cache_is_valid(path: Path, config: ExtractionConfig) -> bool:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False

    if data.get("version") != CACHE_VERSION:
        return False
    if data.get("params") != config.params():
        return False

    video = config.video_dir / f"{data.get('number', 0):03d}.mp4"
    if not video.exists() or data.get("video_mtime_ns") != video.stat().st_mtime_ns:
        return False

    audio_name = data.get("audio")
    if audio_name:
        audio = Path(audio_name)
        if not audio.exists() or data.get("audio_mtime_ns") != audio.stat().st_mtime_ns:
            return False
    return True


def write_cache(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def load_manual_overrides(
    cache_dir: Path, only: set[int] | None = None
) -> dict[int, dict]:
    """Carga los tiempos corregidos a mano desde ``<cache>/manual/*.json``."""
    manual_dir = cache_dir / "manual"
    overrides: dict[int, dict] = {}
    if not manual_dir.exists():
        return overrides

    for path in sorted(manual_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            number = int(data["number"])
        except (OSError, json.JSONDecodeError, KeyError, ValueError):
            print(f"  aviso: override inválido: {path}", file=sys.stderr)
            continue
        if only is not None and number not in only:
            continue
        if not data.get("segments"):
            print(f"  aviso: override sin segmentos: {path}", file=sys.stderr)
            continue
        overrides[number] = data
    return overrides


# ---------------------------------------------------------------------------
# Construcción del XML
# ---------------------------------------------------------------------------


def _hymns_by_number(root: ET.Element) -> dict[int, ET.Element]:
    hymns: dict[int, ET.Element] = {}
    for element in root:
        if element.tag not in {"h", "hymn"}:
            continue
        try:
            hymns[int(element.attrib["n"])] = element
        except (KeyError, ValueError):
            continue
    return hymns


def build_xml(
    source_xml: Path,
    output_xml: Path,
    cache_dir: Path,
    only: set[int] | None = None,
) -> int:
    """Reconstruye el XML desde los metadatos y la caché.

    Siempre se parte de ``source_xml`` (los metadatos buenos). Si el XML de
    salida ya existía, se conservan sus ``<lyrics>`` para los himnos que no
    estén en la caché. Así no se arrastran esquemas viejos ni himnos duplicados
    de una salida anterior.
    """
    tree = ET.parse(source_xml)
    by_number = _hymns_by_number(tree.getroot())

    previous_lyrics: dict[int, ET.Element] = {}
    for number, element in by_number.items():
        lyrics = element.find("lyrics")
        if lyrics is not None:
            previous_lyrics[number] = copy.deepcopy(lyrics)

    if output_xml.exists():
        try:
            previous_root = ET.parse(output_xml).getroot()
            for number, element in _hymns_by_number(previous_root).items():
                lyrics = element.find("lyrics")
                if lyrics is not None:
                    previous_lyrics[number] = copy.deepcopy(lyrics)
        except ET.ParseError:
            print(
                f"  aviso: no se pudo leer {output_xml}; se reconstruye desde cero",
                file=sys.stderr,
            )

    cached: dict[int, dict] = {}
    for path in sorted(cache_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            number = int(data["number"])
        except (OSError, json.JSONDecodeError, KeyError, ValueError):
            print(f"  aviso: caché inválida: {path}", file=sys.stderr)
            continue
        if data.get("version") != CACHE_VERSION:
            print(
                f"  aviso: caché antigua, se omite {path.name}; "
                "vuelve a ejecutar extract",
                file=sys.stderr,
            )
            continue
        if only is not None and number not in only:
            continue
        cached[number] = data

    # Los overrides manuales (por ejemplo, himnos corregidos con whisper)
    # tienen prioridad sobre la caché automática.
    cached.update(load_manual_overrides(cache_dir, only))

    updated = 0
    for number, hymn in by_number.items():
        for old in hymn.findall("lyrics"):
            hymn.remove(old)

        data = cached.get(number)
        if data is not None:
            lyrics = ET.SubElement(hymn, "lyrics", {"folder": data["folder"]})
            for segment in data["segments"]:
                ET.SubElement(
                    lyrics,
                    "lyric",
                    {"name": segment["name"], "start": str(segment["start_ms"])},
                )
            updated += 1
        elif number in previous_lyrics:
            hymn.append(previous_lyrics[number])

    for number in cached:
        if number not in by_number:
            print(
                f"  aviso: {number:03d} está en la caché pero no en el XML",
                file=sys.stderr,
            )

    ET.indent(tree, space="\t")
    output_xml.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_xml.with_suffix(output_xml.suffix + ".tmp")
    tree.write(temporary, encoding="utf-8", xml_declaration=True)
    temporary.replace(output_xml)
    return updated


# ---------------------------------------------------------------------------
# Comandos
# ---------------------------------------------------------------------------


def config_from_args(args: argparse.Namespace) -> ExtractionConfig:
    data_dir = Path(args.data_dir).expanduser().resolve()
    cache_dir = (
        Path(args.cache_dir).expanduser().resolve()
        if args.cache_dir
        else data_dir / "timings"
    )
    return ExtractionConfig(
        data_dir=data_dir,
        source_xml=Path(args.source_xml).expanduser().resolve(),
        output_xml=Path(args.output_xml).expanduser().resolve(),
        letters_dir=data_dir / "Letra",
        video_dir=data_dir / "Video",
        media_dir=data_dir / "Musica",
        cache_dir=cache_dir,
        threshold=args.threshold,
        settle_s=args.settle,
        max_distance=args.max_distance,
        audio_mode=parse_audio_mode(args.audio_offset),
        audio_window=args.audio_window,
        audio_max_lag=args.audio_max_lag,
    )


def selected_hymns(
    args: argparse.Namespace, config: ExtractionConfig
) -> list[HymnMeta]:
    hymns = load_metadata(config.source_xml)
    only = parse_number_list(args.only)
    if only is not None:
        hymns = [hymn for hymn in hymns if hymn.number in only]
    if args.limit:
        hymns = hymns[: args.limit]
    return hymns


def has_sources(meta: HymnMeta, config: ExtractionConfig) -> bool:
    video = config.video_dir / f"{meta.number:03d}.mp4"
    return (
        video.exists()
        and find_letters_folder(config.letters_dir, meta.number) is not None
    )


def command_extract(args: argparse.Namespace, config: ExtractionConfig) -> int:
    selected = selected_hymns(args, config)
    hymns = [hymn for hymn in selected if has_sources(hymn, config)]
    skipped = [hymn for hymn in selected if hymn not in hymns]
    if skipped:
        numbers = ", ".join(f"{hymn.number:03d}" for hymn in skipped)
        print(f"Omitidos {len(skipped)} himno(s) sin video o carpeta: {numbers}")
    if not hymns:
        print("No hay himnos que procesar.")
        return 0

    if config.audio_mode == "auto" and shutil.which("ffmpeg") is None:
        print(
            "aviso: ffmpeg no está en el PATH; no se puede medir el desfase "
            "de audio y los tiempos quedarán en la línea del video",
            file=sys.stderr,
        )

    config.cache_dir.mkdir(parents=True, exist_ok=True)
    pending = [
        hymn
        for hymn in hymns
        if args.force
        or not cache_is_valid(cache_path(config.cache_dir, hymn.number), config)
    ]

    if not pending:
        print(f"Caché al día: {len(hymns)} himno(s).")
        return 0

    print(
        f"Procesando {len(pending)} de {len(hymns)} himno(s) "
        f"con {args.jobs} proceso(s)…"
    )

    errors: list[tuple[HymnMeta, str]] = []
    completed = 0

    def report(
        index: int, hymn: HymnMeta, data: dict | None, error: str | None
    ) -> None:
        nonlocal completed
        completed += 1
        if error:
            print(
                f"[{index}/{len(pending)}] {hymn.number:03d}: error: {error}",
                file=sys.stderr,
            )
            errors.append((hymn, error))
            return
        assert data is not None
        offset = data["audio_offset_ms"]
        print(
            f"[{index}/{len(pending)}] {hymn.number:03d}: "
            f"{len(data['segments'])} diapositivas, "
            f"desfase audio {offset:+d} ms"
        )

    if args.jobs <= 1:
        for index, hymn in enumerate(pending, 1):
            try:
                data = extract_hymn(hymn, config)
                write_cache(cache_path(config.cache_dir, hymn.number), data)
                report(index, hymn, data, None)
            except Exception as error:  # noqa: BLE001
                report(index, hymn, None, str(error))
    else:
        with ProcessPoolExecutor(max_workers=args.jobs) as executor:
            futures = {
                executor.submit(extract_hymn, hymn, config): hymn for hymn in pending
            }
            for index, future in enumerate(as_completed(futures), 1):
                hymn = futures[future]
                try:
                    data = future.result()
                    write_cache(cache_path(config.cache_dir, hymn.number), data)
                    report(index, hymn, data, None)
                except Exception as error:  # noqa: BLE001
                    report(index, hymn, None, str(error))

    if errors:
        print(f"\n{len(errors)} himno(s) con error:", file=sys.stderr)
        for hymn, error in errors:
            print(f"  {hymn.number:03d}: {error}", file=sys.stderr)
        return 1
    return 0


def command_build(args: argparse.Namespace, config: ExtractionConfig) -> int:
    only = parse_number_list(args.only)
    updated = build_xml(
        config.source_xml,
        config.output_xml,
        config.cache_dir,
        only=only,
    )
    print(f"Actualizados {updated} himno(s) en {config.output_xml}")
    return 0


def command_inspect(args: argparse.Namespace, config: ExtractionConfig) -> int:
    number = args.number
    meta = next(
        (hymn for hymn in load_metadata(config.source_xml) if hymn.number == number),
        None,
    )
    if meta is None:
        print(f"No existe el himno {number}", file=sys.stderr)
        return 2

    path = cache_path(config.cache_dir, number)
    manual_path = config.cache_dir / "manual" / f"{number:03d}.json"
    if manual_path.exists() and not args.force:
        data = json.loads(manual_path.read_text(encoding="utf-8"))
    elif not args.force and cache_is_valid(path, config):
        data = json.loads(path.read_text(encoding="utf-8"))
    else:
        data = extract_hymn(meta, config)

    print(f"{data['number']:03d} · {data['title']}")
    if data.get("manual"):
        print("  origen: manual (whisper/OCR)")
    print(f"  video: {data['video']}")
    print(f"  carpeta: {data['folder']}")
    print(f"  fps: {data['fps']:.3f}  duración: {data['duration_ms'] / 1000:.2f} s")
    print(
        f"  desfase audio: {data['audio_offset_ms']:+d} ms "
        f"(correlación {data['audio_corr'] if data['audio_corr'] is not None else 'n/d'})"
    )
    print("  diapositiva   video(ms)   mp3(ms)   distancia")
    for segment in data["segments"]:
        print(
            f"  {segment['name']:<12} "
            f"{segment['start_video_ms']:>9} "
            f"{segment['start_ms']:>9} "
            f"{segment['distance']:>10.2f}"
        )
    return 0


def command_verify(args: argparse.Namespace, config: ExtractionConfig) -> int:
    if not config.output_xml.exists():
        print(f"No existe {config.output_xml}; ejecuta build primero.", file=sys.stderr)
        return 2

    only = parse_number_list(args.only)
    root = ET.parse(config.output_xml).getroot()
    by_number = _hymns_by_number(root)

    cached: dict[int, dict] = {}
    for path in config.cache_dir.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            cached[int(data["number"])] = data
        except (OSError, json.JSONDecodeError, KeyError, ValueError):
            continue

    manual = load_manual_overrides(config.cache_dir, only)

    errors: list[str] = []
    warnings: list[str] = []
    checked = 0

    for number, hymn in sorted(by_number.items()):
        if only is not None and number not in only:
            continue
        lyrics = hymn.find("lyrics")
        if lyrics is None:
            continue
        checked += 1
        folder = lyrics.attrib.get("folder", "")
        folder_path = config.letters_dir / folder
        starts: list[int] = []
        names: list[str] = []
        last = -1
        for lyric in lyrics.findall("lyric"):
            name = lyric.attrib.get("name", "")
            start = int(lyric.attrib.get("start", 0))
            starts.append(start)
            names.append(name)
            if not (folder_path / name).is_file():
                errors.append(f"{number:03d}: falta la imagen {folder}/{name}")
            if start <= last:
                errors.append(f"{number:03d}: tiempos no crecientes en {name}")
            last = start
        if starts and starts[0] != 0:
            errors.append(f"{number:03d}: el primer tiempo es {starts[0]}, no 0")

        data = cached.get(number)
        audio = (
            Path(data["audio"])
            if data and data.get("audio")
            else config.media_dir / "Cantado" / f"{folder}.mp3"
        )
        if starts and audio.exists():
            audio_duration = probe_duration(audio)
            last_is_outro = len(names) >= 2 and names[-1] == names[0]
            if (
                audio_duration is not None
                and starts[-1] > audio_duration * 1000 + 100
                and not last_is_outro
            ):
                warnings.append(
                    f"{number:03d}: la última diapositiva empieza en "
                    f"{starts[-1] / 1000:.1f}s pero el MP3 dura {audio_duration:.1f}s"
                )

        if (
            number not in manual
            and data
            and data.get("audio_corr") is not None
            and data["audio_corr"] < MIN_AUDIO_CORRELATION
        ):
            warnings.append(
                f"{number:03d}: correlación de audio baja "
                f"({data['audio_corr']:.2f}); revisa el MP3 o ajusta a mano"
            )

    print(f"Revisados {checked} himno(s) de {config.output_xml}")
    if manual:
        print(f"Overrides manuales: {len(manual)}")
    if errors:
        print(f"\n{len(errors)} error(es):", file=sys.stderr)
        for message in errors:
            print(f"  {message}", file=sys.stderr)
    if warnings:
        print(f"\n{len(warnings)} aviso(s):", file=sys.stderr)
        for message in warnings:
            print(f"  {message}", file=sys.stderr)
    if not errors and not warnings:
        print("Todo correcto.")
    return 1 if errors else 0


def normalize_words(text: str) -> list[str]:
    """Minúsculas, sin acentos ni puntuación, para comparar OCR y whisper."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(char for char in text if not unicodedata.combining(char))
    return re.findall(r"[a-z0-9]+", text.casefold())


def clean_ocr_lines(text: str) -> list[str]:
    lines: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if len(line) < 3:
            continue
        if sum(char.isalpha() for char in line) < 3:
            continue
        lines.append(line)
    return lines


def find_whisper_model(value: str | None) -> Path:
    if value:
        path = Path(value).expanduser()
        if path.is_file():
            return path
        raise FileNotFoundError(f"no existe el modelo de whisper: {path}")

    candidates: list[Path] = []
    env_model = os.environ.get("WHISPER_MODEL")
    if env_model:
        candidates.append(Path(env_model).expanduser())
    candidates.extend(
        [
            Path.home() / ".cache" / "whisper.cpp" / "ggml-base.bin",
            Path("/tmp/whisper-models/ggml-base.bin"),
            Path("/tmp/opencode/ggml-base.bin"),
            ROOT_DIR / "models" / "ggml-base.bin",
        ]
    )
    for path in candidates:
        if path.is_file():
            return path
    raise FileNotFoundError(
        "no se encontró un modelo ggml de whisper. Pasa --model o define "
        "WHISPER_MODEL. Por ejemplo:\n"
        "  curl -L -o ~/.cache/whisper.cpp/ggml-base.bin "
        "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.bin"
    )


def run_tesseract(binary: str, image: Path, language: str) -> str:
    result = subprocess.run(
        [binary, str(image), "stdout", "-l", language, "--psm", "6"],
        capture_output=True,
        check=False,
        text=True,
        timeout=60,
    )
    if result.returncode != 0:
        return ""
    return result.stdout


def transcribe_segments(
    whisper_bin: str,
    model: Path,
    wav: Path,
    prompt: str,
    language: str,
    threads: int,
    output_base: Path,
) -> list[dict]:
    command = [
        whisper_bin,
        "-m",
        str(model),
        "-l",
        language,
        "-t",
        str(threads),
        "-oj",
        "-np",
        "-of",
        str(output_base),
        "-f",
        str(wav),
    ]
    if prompt:
        command.extend(["--prompt", prompt[:2000]])

    result = subprocess.run(
        command,
        capture_output=True,
        check=False,
        text=True,
        timeout=3600,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip().splitlines()[-5:]
        raise RuntimeError("whisper falló:\n" + "\n".join(detail))

    output = Path(str(output_base) + ".json")
    if not output.exists():
        raise RuntimeError(f"whisper no generó {output}")
    data = json.loads(output.read_text(encoding="utf-8"))

    segments: list[dict] = []
    for segment in data.get("transcription", []):
        text = segment.get("text", "").strip()
        if not text or text.startswith("["):
            continue
        segments.append(
            {
                "text": text,
                "from_ms": int(segment["offsets"]["from"]),
                "to_ms": int(segment["offsets"]["to"]),
            }
        )
    return segments


def match_segment(
    query: str,
    segments: list[dict],
    start_index: int,
    min_score: float,
) -> dict | None:
    """Busca la primera línea OCR dentro de los segmentos de whisper."""
    query_words = normalize_words(query)
    if len(query_words) < 2:
        return None

    query_text = " ".join(query_words)
    best: dict | None = None
    span = len(query_words) + 2

    for index in range(start_index, len(segments)):
        segment_words = normalize_words(segments[index]["text"])
        if not segment_words:
            continue

        max_score = 0.0
        last_offset = max(1, len(segment_words) - len(query_words) + 1)
        for offset in range(last_offset):
            window = segment_words[offset : offset + span]
            score = difflib.SequenceMatcher(None, query_text, " ".join(window)).ratio()
            max_score = max(max_score, score)
            if max_score >= 0.95:
                break

        if best is None or max_score > best["score"]:
            best = {
                "score": max_score,
                "index": index,
                "start_ms": segments[index]["from_ms"],
                "text": segments[index]["text"],
            }

    if best is None or best["score"] < min_score:
        return None
    return best


def command_manual(args: argparse.Namespace, config: ExtractionConfig) -> int:
    number = args.number
    base_path = cache_path(config.cache_dir, number)
    if not base_path.exists():
        print(
            f"No existe la caché de {number:03d}. Ejecuta primero:\n"
            f"  extract --only {number}",
            file=sys.stderr,
        )
        return 2

    manual_path = config.cache_dir / "manual" / f"{number:03d}.json"
    if manual_path.exists() and not args.force and not args.dry_run:
        print(
            f"Ya existe {manual_path}. Usa --force para reemplazarlo.",
            file=sys.stderr,
        )
        return 2

    for binary in (args.whisper_bin, args.tesseract_bin):
        if shutil.which(binary) is None:
            print(f"No se encontró el ejecutable: {binary}", file=sys.stderr)
            return 2
    if shutil.which("ffmpeg") is None:
        print("No se encontró ffmpeg.", file=sys.stderr)
        return 2

    try:
        model = find_whisper_model(args.model)
    except FileNotFoundError as error:
        print(error, file=sys.stderr)
        return 2

    base = json.loads(base_path.read_text(encoding="utf-8"))
    folder = base["folder"]
    folder_path = config.letters_dir / folder
    if not folder_path.is_dir():
        print(f"No existe la carpeta de letra: {folder_path}", file=sys.stderr)
        return 2

    unique_names: list[str] = []
    for segment in base["segments"]:
        if segment["name"] not in unique_names:
            unique_names.append(segment["name"])

    ocr: dict[str, list[str]] = {}
    print(f"OCR de {len(unique_names)} diapositiva(s)…")
    for name in unique_names:
        text = run_tesseract(
            args.tesseract_bin,
            folder_path / name,
            args.ocr_lang,
        )
        ocr[name] = clean_ocr_lines(text)

    first_name = base["segments"][0]["name"]

    prompt = ""
    if args.prompt:
        prompt_lines: list[str] = []
        for name in unique_names:
            if name == first_name:
                continue
            for line in ocr[name]:
                if len(normalize_words(line)) >= 2:
                    prompt_lines.append(line)
        prompt = " ".join(prompt_lines)

    audio_path = (
        Path(base["audio"])
        if base.get("audio")
        else config.media_dir / "Cantado" / f"{folder}.mp3"
    )
    if args.source == "video":
        audio_path = Path(base["video"])
    if not audio_path.exists():
        print(f"No existe el audio: {audio_path}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="hymn-manual-") as temporary:
        temporary_path = Path(temporary)
        wav = temporary_path / "audio.wav"
        print(f"Decodificando audio: {audio_path.name}")
        decoded = subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-i",
                str(audio_path),
                "-ac",
                "1",
                "-ar",
                "16000",
                str(wav),
            ],
            capture_output=True,
            check=False,
            text=True,
        )
        if decoded.returncode != 0:
            print("ffmpeg no pudo decodificar el audio.", file=sys.stderr)
            return 2

        print(f"Transcribiendo con whisper ({model.name})…")
        segments = transcribe_segments(
            args.whisper_bin,
            model,
            wav,
            prompt,
            args.whisper_lang,
            args.threads,
            temporary_path / "whisper",
        )
        audio_duration = probe_duration(wav)

    if not segments:
        print("whisper no devolvió segmentos.", file=sys.stderr)
        return 2

    last_segment_end = segments[-1]["to_ms"]
    search_index = 0
    result_segments: list[dict] = []

    print(
        "\n  diapositiva  OCR (primera línea)                    whisper                         tiempo   score"
    )
    for index, segment in enumerate(base["segments"]):
        name = segment["name"]
        lines = ocr.get(name, [])
        ocr_query = lines[0] if lines else ""
        start_ms = segment["start_ms"]
        score = 0.0
        matched = ""

        if index == 0:
            start_ms = 0
            matched = "(inicio)"
            score = 1.0
        elif index == len(base["segments"]) - 1 and name == first_name:
            start_ms = last_segment_end
            matched = "(portada de salida)"
            score = 1.0
        else:
            # Solo la primera línea: si usamos varias, el match puede caer en
            # una línea posterior y devolver un tiempo demasiado tardío.
            queries = []
            if lines:
                if len(normalize_words(lines[0])) >= 2:
                    queries.append(lines[0])
                elif len(lines) >= 2:
                    queries.append(" ".join(lines[:2]))

            best_match: dict | None = None
            for query in queries:
                match = match_segment(query, segments, search_index, args.min_score)
                if match and (
                    best_match is None or match["score"] > best_match["score"]
                ):
                    best_match = match
            if best_match:
                start_ms = best_match["start_ms"]
                score = best_match["score"]
                matched = best_match["text"]
                search_index = best_match["index"] + 1
            else:
                print(
                    f"  aviso: poca coincidencia en {name}; se conserva el tiempo anterior",
                    file=sys.stderr,
                )

        if result_segments and start_ms <= result_segments[-1]["start_ms"]:
            start_ms = result_segments[-1]["start_ms"] + 100

        result_segments.append(
            {
                "name": name,
                "start_video_ms": segment["start_video_ms"],
                "start_ms": start_ms,
                "distance": segment["distance"],
                "match_score": round(score, 3),
                "match_text": matched,
            }
        )
        print(
            f"  {name:<12} {ocr_query[:45]:<45} {matched[:30]:<30} "
            f"{start_ms:>8} {score:>6.2f}"
        )

    if args.dry_run:
        print("\nDry-run: no se escribió ningún archivo.")
        return 0

    data = copy.deepcopy(base)
    data["segments"] = result_segments
    data["manual"] = True
    data["source"] = "whisper.cpp + Tesseract OCR"
    data["manual_note"] = (
        "Tiempos tomados del MP3 con whisper.cpp y OCR de las diapositivas. "
        "Ajusta a mano si alguna coincidencia tiene score bajo."
    )
    data["model"] = str(model)
    data["ocr_lang"] = args.ocr_lang
    data["audio_source"] = args.source
    data["video_duration_ms"] = base.get("duration_ms")
    if audio_duration is not None:
        data["duration_ms"] = round(audio_duration * 1000)
    data["audio_offset_ms"] = 0

    write_cache(manual_path, data)
    print(f"\nOverride escrito en {manual_path}")
    print("Ahora ejecuta: build")
    return 0


def command_all(args: argparse.Namespace, config: ExtractionConfig) -> int:
    code = command_extract(args, config)
    if code:
        return code
    return command_build(args, config)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def add_common_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--data-dir",
        default=str(DEFAULT_DATA_DIR),
        help="carpeta con Video/, Letra/ y Musica/ (por defecto: data/)",
    )
    parser.add_argument(
        "--cache-dir",
        default=None,
        help="carpeta de caché JSON (por defecto: <data-dir>/timings)",
    )
    parser.add_argument(
        "--source-xml",
        default=str(DEFAULT_SOURCE_XML),
        help="XML con los metadatos de los himnos (por defecto: scripts/data.xml)",
    )
    parser.add_argument(
        "--output-xml",
        default=str(DEFAULT_OUTPUT_XML),
        help="XML de salida que consume la app (por defecto: data/data.xml)",
    )
    parser.add_argument(
        "--only",
        default=None,
        help="números separados por coma o rango, por ejemplo 1,3,10-12",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="ignora la caché y vuelve a procesar",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=DEFAULT_DIFF_THRESHOLD,
        help=f"pico mínimo de diferencia para afinar el inicio de una transición (por defecto: {DEFAULT_DIFF_THRESHOLD})",
    )
    parser.add_argument(
        "--settle",
        type=float,
        default=DEFAULT_SETTLE_SECONDS,
        help=f"segundos que una diapositiva debe mantenerse para confirmarse (por defecto: {DEFAULT_SETTLE_SECONDS})",
    )
    parser.add_argument(
        "--max-distance",
        type=float,
        default=DEFAULT_MAX_DISTANCE,
        help=f"distancia máxima aceptada al identificar una diapositiva (por defecto: {DEFAULT_MAX_DISTANCE})",
    )
    parser.add_argument(
        "--audio-offset",
        default="auto",
        help="auto, none o un número de segundos a restar a todos los videos (por defecto: auto)",
    )
    parser.add_argument(
        "--audio-window",
        type=float,
        default=DEFAULT_AUDIO_WINDOW,
        help=f"segundos de audio para medir el desfase (por defecto: {DEFAULT_AUDIO_WINDOW})",
    )
    parser.add_argument(
        "--audio-max-lag",
        type=float,
        default=DEFAULT_AUDIO_MAX_LAG,
        help=f"desfase máximo buscado en segundos (por defecto: {DEFAULT_AUDIO_MAX_LAG})",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Extrae los tiempos de cambio de diapositiva de los videos y actualiza data/data.xml."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    extract = subparsers.add_parser(
        "extract", help="procesa videos y escribe la caché JSON"
    )
    add_common_arguments(extract)
    extract.add_argument(
        "--jobs",
        type=int,
        default=max(1, min(4, os.cpu_count() or 1)),
        help="procesos en paralelo (por defecto: hasta 4)",
    )
    extract.add_argument(
        "--limit",
        type=int,
        default=None,
        help="procesa solo los primeros N himnos (útil para probar)",
    )
    extract.set_defaults(func=command_extract)

    build = subparsers.add_parser("build", help="actualiza el XML desde la caché")
    add_common_arguments(build)
    build.set_defaults(func=command_build)

    all_command = subparsers.add_parser("all", help="extrae y luego construye el XML")
    add_common_arguments(all_command)
    all_command.add_argument(
        "--jobs",
        type=int,
        default=max(1, min(4, os.cpu_count() or 1)),
        help="procesos en paralelo (por defecto: hasta 4)",
    )
    all_command.add_argument(
        "--limit",
        type=int,
        default=None,
        help="procesa solo los primeros N himnos (útil para probar)",
    )
    all_command.set_defaults(func=command_all)

    inspect = subparsers.add_parser(
        "inspect", help="muestra los tiempos detectados de un himno"
    )
    add_common_arguments(inspect)
    inspect.add_argument("number", type=int, help="número del himno, por ejemplo 1")
    inspect.set_defaults(func=command_inspect)

    verify = subparsers.add_parser(
        "verify", help="revisa el XML y avisa de imágenes o audios problemáticos"
    )
    add_common_arguments(verify)
    verify.set_defaults(func=command_verify)

    manual = subparsers.add_parser(
        "manual",
        help="genera un override de tiempos con whisper.cpp + Tesseract",
    )
    add_common_arguments(manual)
    manual.add_argument("number", type=int, help="número del himno, por ejemplo 330")
    manual.add_argument(
        "--model",
        default=None,
        help="modelo ggml de whisper (por defecto: ~/.cache/whisper.cpp/ggml-base.bin)",
    )
    manual.add_argument(
        "--whisper-bin",
        default="whisper-cli",
        help="ejecutable de whisper.cpp (por defecto: whisper-cli)",
    )
    manual.add_argument(
        "--tesseract-bin",
        default="tesseract",
        help="ejecutable de Tesseract (por defecto: tesseract)",
    )
    manual.add_argument(
        "--ocr-lang",
        default="spa",
        help="idioma de Tesseract (por defecto: spa)",
    )
    manual.add_argument(
        "--whisper-lang",
        default="es",
        help="idioma para whisper (por defecto: es)",
    )
    manual.add_argument(
        "--source",
        choices=("mp3", "video"),
        default="mp3",
        help="audio a transcribir: mp3 (el que reproduce la app) o video",
    )
    manual.add_argument(
        "--threads",
        type=int,
        default=max(1, min(4, os.cpu_count() or 1)),
        help="hilos para whisper (por defecto: hasta 4)",
    )
    manual.add_argument(
        "--prompt",
        action="store_true",
        help="usar la letra del OCR como prompt de whisper (puede empeorar con OCR ruidoso)",
    )
    manual.add_argument(
        "--min-score",
        type=float,
        default=0.30,
        help="coincidencia mínima OCR/whisper para aceptar una frase (por defecto: 0.30)",
    )
    manual.add_argument(
        "--dry-run",
        action="store_true",
        help="muestra la alineación sin escribir el override",
    )
    manual.set_defaults(func=command_manual)

    return parser


def main(argv: Iterable[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    config = config_from_args(args)
    return args.func(args, config)


if __name__ == "__main__":
    raise SystemExit(main())
