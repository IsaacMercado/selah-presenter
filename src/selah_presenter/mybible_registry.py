"""Catálogo y descarga de Biblias desde el registro de módulos de MyBible."""

from __future__ import annotations

import io
import json
import os
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .bible import BibleFileConflictError, MyBibleBible
from .storage import StorageConflictError, StorageError, atomic_write_bytes

USER_AGENT = "selah-presenter/0.1"
REGISTRY_URLS = (
    "https://mybible.zone/repository/registry/registry.zip",
    "https://mybible.infoo.pro/registry.zip",
)
MAX_REGISTRY_BYTES = 8 * 1024 * 1024
MAX_MODULE_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True)
class CatalogBible:
    abbreviation: str
    description: str
    language: str
    size: str
    filename: str
    urls: tuple[str, ...]
    updated: str
    details: str
    hidden: bool

    @property
    def label(self) -> str:
        suffix = f" ({self.size})" if self.size else ""
        mark = " [oculta]" if self.hidden else ""
        return f"{self.abbreviation} — {self.description}{suffix}{mark}"


@dataclass(frozen=True)
class Registry:
    hosts: dict[str, str]
    bibles: list[CatalogBible]


def _download_bytes(url: str, timeout: float, max_bytes: int) -> bytes:
    if not url.lower().startswith("https://"):
        raise ValueError(f"URL no segura: {url}")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if not response.geturl().lower().startswith("https://"):
            raise ValueError("la descarga terminó en una URL no segura")
        declared = response.headers.get("Content-Length")
        if declared is not None and int(declared) > max_bytes:
            raise ValueError(f"la descarga excede {max_bytes} bytes")
        chunks: list[bytes] = []
        total = 0
        while chunk := response.read(64 * 1024):
            total += len(chunk)
            if total > max_bytes:
                raise ValueError(f"la descarga excede {max_bytes} bytes")
            chunks.append(chunk)
    return b"".join(chunks)


def _languages(module: dict) -> set[str]:
    languages: set[str] = set()
    for key in ("lng", "aln"):
        value = module.get(key)
        if value:
            languages.add(str(value).split("-")[0].lower())
    for entry in module.get("lds") or []:
        value = entry.get("lng")
        if value:
            languages.add(str(value).split("-")[0].lower())
    return languages


def _description(module: dict) -> str:
    for entry in module.get("lds") or []:
        if str(entry.get("lng", "")).split("-")[0].lower() == "es" and entry.get("des"):
            return str(entry["des"])
    return str(module.get("des") or "")


def _resolve_urls(module: dict, hosts: dict[str, str]) -> tuple[str, ...]:
    resolved: list[str] = []
    for template in module.get("url") or []:
        if template.startswith("https://"):
            resolved.append(template)
            continue
        for alias, host in hosts.items():
            prefix = f"{{{alias}}}"
            if template.startswith(prefix) and host.startswith("https://"):
                filename = template[len(prefix) :]
                resolved.append(host.replace("%s", filename))
                break
    return tuple(dict.fromkeys(resolved))


def parse_registry(data: dict) -> Registry:
    hosts = {host["alias"]: host["path"] for host in data.get("hosts", [])}
    bibles: list[CatalogBible] = []

    for module in data.get("downloads", []):
        if "es" not in _languages(module):
            continue

        filename = str(module.get("fil") or "")
        books = str(module.get("bkq") or "")
        # Los módulos de Biblia tienen un nombre sin extensión y un número
        # de libros (66, 73, 27…). Diccionarios/comentarios usan .dictionary etc.
        if not filename or "." in filename or not books.isdigit():
            continue

        urls = _resolve_urls(module, hosts)
        if not urls:
            continue

        bibles.append(
            CatalogBible(
                abbreviation=str(module.get("abr") or filename),
                description=_description(module) or filename,
                language="es",
                size=str(module.get("siz") or ""),
                filename=filename,
                urls=urls,
                updated=str(module.get("upd") or ""),
                details=str(module.get("inf") or ""),
                hidden=bool(module.get("hid")),
            )
        )

    bibles.sort(key=lambda bible: (bible.hidden, bible.description.casefold()))
    return Registry(hosts=hosts, bibles=bibles)


def fetch_registry(timeout: float = 60) -> Registry:
    errors: list[str] = []
    for url in REGISTRY_URLS:
        try:
            payload = _download_bytes(url, timeout, MAX_REGISTRY_BYTES)
            with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                names = [
                    name
                    for name in archive.namelist()
                    if name.lower().endswith(".json")
                ]
                if not names:
                    raise ValueError("El registro no contiene un JSON")
                entry = archive.getinfo(names[0])
                if entry.file_size > MAX_REGISTRY_BYTES:
                    raise ValueError("El JSON del registro excede el tamaño permitido")
                raw = archive.read(entry)
            data = json.loads(raw.decode("utf-8-sig"))
            return parse_registry(data)
        except Exception as exc:  # noqa: BLE001 - se prueban varios espejos
            errors.append(f"{url}: {exc}")
    raise RuntimeError(
        "No se pudo descargar el catálogo MyBible:\n" + "\n".join(errors)
    )


def catalog_bible_path(bible: CatalogBible, destination_dir: Path) -> Path:
    """Calcula el destino del módulo sin permitir rutas fuera del directorio."""
    directory = destination_dir.expanduser().resolve()
    safe_name = bible.filename
    if (
        not safe_name
        or safe_name in {".", ".."}
        or "." in safe_name
        or "/" in safe_name
        or "\\" in safe_name
    ):
        raise ValueError(f"nombre de módulo inválido: {bible.filename!r}")
    return (directory / f"{safe_name}.SQLite3").resolve()


def _module_payload(payload: bytes, bible: CatalogBible) -> bytes:
    try:
        archive = zipfile.ZipFile(io.BytesIO(payload))
    except zipfile.BadZipFile as exc:
        raise ValueError("el paquete descargado no es un ZIP válido") from exc

    with archive:
        names = archive.namelist()
        preferred = f"{bible.filename}.SQLite3".casefold()
        candidates = [name for name in names if name.casefold() == preferred]
        if not candidates:
            candidates = [
                name
                for name in names
                if name.casefold().endswith(".sqlite3")
                and ".commentaries." not in name.casefold()
            ]
        if not candidates:
            raise ValueError(
                f"El paquete de {bible.abbreviation} no contiene un módulo .SQLite3"
            )
        entry = archive.getinfo(candidates[0])
        if entry.file_size > MAX_MODULE_BYTES:
            raise ValueError(
                f"El módulo de {bible.abbreviation} excede el tamaño permitido"
            )
        return archive.read(entry)


def download_catalog_bible(
    bible: CatalogBible,
    destination_dir: Path,
    timeout: float = 120,
    *,
    overwrite: bool = False,
) -> Path:
    destination = catalog_bible_path(bible, destination_dir)
    if destination.exists() and not overwrite:
        raise BibleFileConflictError(f"ya existe un módulo llamado {destination.name}")

    urls = tuple(url for url in bible.urls if url.lower().startswith("https://"))
    if not urls:
        raise ValueError("el catálogo no ofrece una URL HTTPS para este módulo")

    payload = None
    errors: list[str] = []
    for url in urls:
        try:
            payload = _download_bytes(url, timeout, MAX_MODULE_BYTES)
            break
        except Exception as exc:  # noqa: BLE001 - se prueban varios hosts
            errors.append(f"{url}: {exc}")

    if payload is None:
        raise RuntimeError("No se pudo descargar el módulo:\n" + "\n".join(errors))

    module_bytes = _module_payload(payload, bible)
    destination.parent.mkdir(parents=True, exist_ok=True)

    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=destination.parent,
            prefix=f".{destination.stem}-",
            suffix=".tmp",
            delete=False,
        ) as file:
            file.write(module_bytes)
            file.flush()
            os.fsync(file.fileno())
            temporary = Path(file.name)

        probe = MyBibleBible(temporary)
        probe.close()
        try:
            atomic_write_bytes(
                destination,
                module_bytes,
                backup=overwrite,
                overwrite=overwrite,
            )
        except StorageConflictError as exc:
            raise BibleFileConflictError(str(exc)) from exc
        except StorageError as exc:
            raise RuntimeError(f"No se pudo publicar el módulo: {exc}") from exc
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)

    return destination
