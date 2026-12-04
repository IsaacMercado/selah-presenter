"""Catálogo y descarga de Biblias desde el registro de módulos de MyBible."""

from __future__ import annotations

import io
import json
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .bible import MyBibleBible

USER_AGENT = "selah-presenter/0.1"
REGISTRY_URLS = (
    "https://mybible.zone/repository/registry/registry.zip",
    "http://myb.1gb.ru/registry.zip",
    "https://mybible.infoo.pro/registry.zip",
    "http://mph4.ru/registry.zip",
)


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


def _download_bytes(url: str, timeout: float) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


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
        if template.startswith(("http://", "https://")):
            resolved.append(template)
            continue
        for alias, host in hosts.items():
            prefix = f"{{{alias}}}"
            if template.startswith(prefix):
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
            payload = _download_bytes(url, timeout)
            with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                names = [
                    name
                    for name in archive.namelist()
                    if name.lower().endswith(".json")
                ]
                if not names:
                    raise ValueError("El registro no contiene un JSON")
                raw = archive.read(names[0])
            data = json.loads(raw.decode("utf-8-sig"))
            return parse_registry(data)
        except Exception as exc:  # noqa: BLE001 - se prueban varios espejos
            errors.append(f"{url}: {exc}")
    raise RuntimeError(
        "No se pudo descargar el catálogo MyBible:\n" + "\n".join(errors)
    )


def download_catalog_bible(
    bible: CatalogBible, destination_dir: Path, timeout: float = 120
) -> Path:
    destination_dir = destination_dir.expanduser().resolve()
    payload = None
    errors: list[str] = []
    for url in bible.urls:
        try:
            payload = _download_bytes(url, timeout)
            break
        except Exception as exc:  # noqa: BLE001 - se prueban varios hosts
            errors.append(f"{url}: {exc}")

    if payload is None:
        raise RuntimeError("No se pudo descargar el módulo:\n" + "\n".join(errors))

    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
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
        module_bytes = archive.read(candidates[0])

    destination_dir.mkdir(parents=True, exist_ok=True)
    safe_name = bible.filename.replace("/", "_").replace("\\", "_")
    destination = (destination_dir / f"{safe_name}.SQLite3").resolve()
    destination.write_bytes(module_bytes)

    try:
        probe = MyBibleBible(destination)
        probe.close()
    except Exception:
        destination.unlink(missing_ok=True)
        raise

    return destination
