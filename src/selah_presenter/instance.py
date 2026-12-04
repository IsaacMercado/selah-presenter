"""Instancia única: bloqueo de proceso y reenvío de aperturas.

En Unix se usa un ``AF_UNIX`` en el directorio temporal. En Windows se usa el
mismo mecanismo si el sistema lo soporta (Windows 10+) y, si no, un socket TCP
en ``127.0.0.1`` con archivo de puerto y token local.

El bloqueo de proceso es la garantía principal: se adquiere antes de cargar wx y
se mantiene mientras la aplicación está viva. El socket solo transporta
mensajes entre procesos.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import os
import secrets
import socket
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import BinaryIO

from .config import DATA_DIR, DATA_ROOT
from .storage import StorageError, atomic_write_text

if sys.platform == "win32":  # pragma: no cover - depende de la plataforma
    import msvcrt
else:
    import fcntl

MAX_MESSAGE = 64 * 1024
ACCEPT_TIMEOUT = 0.5
CONNECT_TIMEOUT = 1.0
STARTUP_TIMEOUT = 15.0
STARTUP_INTERVAL = 0.1
_LOCK_BUSY_ERRNOS = {errno.EACCES, errno.EAGAIN, errno.EDEADLK}


class DeliveryResult(StrEnum):
    SENT = "sent"
    NOT_FOUND = "not_found"
    ERROR = "error"


class StartupResult(StrEnum):
    PRIMARY = "primary"
    FORWARDED = "forwarded"
    UNAVAILABLE = "unavailable"


def _token(identity: Path | None = None) -> str:
    """Identidad estable de los datos mutables compartidos."""
    return hashlib.sha1(
        str(Path(identity) if identity is not None else DATA_DIR).encode("utf-8")
    ).hexdigest()[:10]


def _legacy_token(media_root: Path | None = None) -> str:
    """Identidad usada por las versiones anteriores basadas en DATA_ROOT."""
    return hashlib.sha1(
        str(Path(media_root) if media_root is not None else DATA_ROOT).encode("utf-8")
    ).hexdigest()[:10]


def default_address(identity: Path | None = None) -> Path:
    """Socket actual, único por instalación de datos mutables."""
    return Path(tempfile.gettempdir()) / f"selah-presenter-{_token(identity)}.sock"


def legacy_address(media_root: Path | None = None) -> Path:
    """Socket usado por versiones anteriores durante la migración."""
    return Path(tempfile.gettempdir()) / f"himnario-wx-{_legacy_token(media_root)}.sock"


def default_lock_path(identity: Path | None = None) -> Path:
    """Lock de proceso para los datos mutables compartidos."""
    return Path(tempfile.gettempdir()) / f"selah-presenter-{_token(identity)}.lock"


def _port_file(address: Path) -> Path:
    return address.with_suffix(".port")


def _token_file(address: Path) -> Path:
    return address.with_suffix(".token")


class ProcessLock:
    """Lock exclusivo entre procesos, liberado automáticamente al cerrar."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self._file: BinaryIO | None = None
        self._held = False

    @property
    def held(self) -> bool:
        return self._held

    def acquire(self) -> bool:
        if self._held:
            return True
        self.path.parent.mkdir(parents=True, exist_ok=True)
        file = self.path.open("a+b")
        with contextlib.suppress(OSError):
            os.chmod(self.path, 0o600)
        try:
            if sys.platform == "win32":  # pragma: no cover - depende de Windows
                file.seek(0, os.SEEK_END)
                if file.tell() == 0:
                    file.write(b"\0")
                    file.flush()
                    os.fsync(file.fileno())
                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            file.close()
            if exc.errno in _LOCK_BUSY_ERRNOS:
                return False
            raise
        self._file = file
        self._held = True
        return True

    def release(self) -> None:
        if not self._held:
            return
        file = self._file
        self._file = None
        self._held = False
        if file is None:
            return
        if sys.platform == "win32":  # pragma: no cover - depende de Windows
            with contextlib.suppress(OSError):
                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)
        file.close()

    def __enter__(self) -> ProcessLock:
        if not self.acquire():
            raise RuntimeError(f"lock ocupado: {self.path}")
        return self

    def __exit__(self, *_exc: object) -> None:
        self.release()


@dataclass(frozen=True)
class _Connection:
    client: socket.socket
    token: str | None


@dataclass(frozen=True)
class _ConnectResult:
    connection: _Connection | None
    endpoint_seen: bool


def _read_token(address: Path) -> str | None:
    try:
        return _token_file(address).read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def _connect(address: Path) -> _ConnectResult:
    endpoint_seen = False
    if hasattr(socket, "AF_UNIX") and address.exists():
        endpoint_seen = True
        client: socket.socket | None = None
        try:
            client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            client.settimeout(CONNECT_TIMEOUT)
            client.connect(str(address))
            return _ConnectResult(_Connection(client, None), True)
        except OSError:
            if client is not None:
                client.close()

    port_file = _port_file(address)
    if not port_file.exists():
        return _ConnectResult(None, endpoint_seen)
    endpoint_seen = True
    try:
        port = int(port_file.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return _ConnectResult(None, True)
    client = None
    try:
        client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        client.settimeout(CONNECT_TIMEOUT)
        client.connect(("127.0.0.1", port))
        return _ConnectResult(_Connection(client, _read_token(address)), True)
    except OSError:
        if client is not None:
            client.close()
        return _ConnectResult(None, True)


def deliver_message(payload: dict, *, address: Path | None = None) -> DeliveryResult:
    """Envía un mensaje distinguiendo destino ausente, éxito y error."""
    target = address or default_address()
    result = _connect(target)
    if result.connection is None:
        return (
            DeliveryResult.ERROR if result.endpoint_seen else DeliveryResult.NOT_FOUND
        )

    wire_payload = dict(payload)
    if result.connection.token:
        wire_payload["_token"] = result.connection.token
    data = (json.dumps(wire_payload, ensure_ascii=False) + "\n").encode("utf-8")
    try:
        client = result.connection.client
        client.sendall(data)
        client.settimeout(1.5)
        reply = client.recv(256)
        return (
            DeliveryResult.SENT
            if reply.strip().startswith(b'{"ok": true')
            else DeliveryResult.ERROR
        )
    except OSError:
        return DeliveryResult.ERROR
    finally:
        result.connection.client.close()


def send_message(payload: dict, *, address: Path | None = None) -> bool:
    """Compatibilidad booleana para consumidores existentes."""
    return deliver_message(payload, address=address) is DeliveryResult.SENT


def acquire_primary(
    lock: ProcessLock,
    payload: dict,
    addresses: tuple[Path, ...],
    *,
    timeout: float = STARTUP_TIMEOUT,
    interval: float = STARTUP_INTERVAL,
) -> StartupResult:
    """Intenta ser la instancia primaria o reenvía a la existente.

    Si el lock está ocupado pero el socket aún no responde porque la otra
    instancia está arrancando, reintenta hasta ``timeout``. Nunca autoriza abrir
    una segunda interfaz mientras otra posea el lock.
    """
    deadline = time.monotonic() + timeout
    while True:
        if lock.acquire():
            return StartupResult.PRIMARY
        for address in addresses:
            if deliver_message(payload, address=address) is DeliveryResult.SENT:
                return StartupResult.FORWARDED
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return StartupResult.UNAVAILABLE
        time.sleep(min(interval, remaining))


class InstanceServer:
    """Escucha mensajes de otras instancias y los entrega al callback."""

    def __init__(
        self,
        on_message: Callable[[dict], None],
        address: Path | None = None,
        *,
        require_tcp_token: bool = True,
    ) -> None:
        self._on_message = on_message
        self._address = Path(address) if address is not None else default_address()
        self._require_tcp_token = require_tcp_token
        self._server: socket.socket | None = None
        self._kind = ""
        self._thread: threading.Thread | None = None
        self._stopping = threading.Event()
        self._busy = False
        self._tcp_token: str | None = None

    @property
    def address(self) -> Path:
        return self._address

    @property
    def running(self) -> bool:
        return self._server is not None

    @property
    def busy(self) -> bool:
        return self._busy

    def start(self) -> bool:
        if hasattr(socket, "AF_UNIX"):
            if self._start_unix():
                return True
            if self._busy:
                return False
        return self._start_tcp()

    def close(self) -> None:
        self._stopping.set()
        server = self._server
        self._server = None
        if server is not None:
            with contextlib.suppress(OSError):
                server.close()
        if self._thread is not None:
            self._thread.join(timeout=1.5)
            self._thread = None
        if self._kind == "unix":
            with contextlib.suppress(OSError):
                self._address.unlink()
        with contextlib.suppress(OSError):
            _port_file(self._address).unlink()
        with contextlib.suppress(OSError):
            _token_file(self._address).unlink()
        self._kind = ""
        self._busy = False
        self._tcp_token = None

    # ---- Arranque -----------------------------------

    def _start_unix(self) -> bool:
        if not hasattr(socket, "AF_UNIX"):
            return False
        address = self._address
        if address.exists():
            if _probe_unix(address):
                self._busy = True
                return False
            with contextlib.suppress(OSError):
                address.unlink()
        server: socket.socket | None = None
        try:
            server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            server.bind(str(address))
            with contextlib.suppress(OSError):
                os.chmod(address, 0o600)
            server.listen(4)
            server.settimeout(ACCEPT_TIMEOUT)
        except OSError:
            if server is not None:
                with contextlib.suppress(OSError):
                    server.close()
            return False

        self._server = server
        self._kind = "unix"
        self._launch()
        return True

    def _start_tcp(self) -> bool:
        port_file = _port_file(self._address)
        if port_file.exists():
            try:
                existing_port = int(port_file.read_text(encoding="utf-8").strip())
            except (OSError, ValueError):
                existing_port = None
            if existing_port is not None and _tcp_alive(existing_port):
                self._busy = True
                return False
            with contextlib.suppress(OSError):
                port_file.unlink()
            with contextlib.suppress(OSError):
                _token_file(self._address).unlink()

        server: socket.socket | None = None
        token = secrets.token_urlsafe(24)
        try:
            server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            server.bind(("127.0.0.1", 0))
            server.listen(4)
            server.settimeout(ACCEPT_TIMEOUT)
            port = server.getsockname()[1]
            token_file = _token_file(self._address)
            atomic_write_text(token_file, token, backup=False)
            with contextlib.suppress(OSError):
                os.chmod(token_file, 0o600)
            atomic_write_text(port_file, str(port), backup=False)
        except (OSError, StorageError):
            if server is not None:
                with contextlib.suppress(OSError):
                    server.close()
            with contextlib.suppress(OSError):
                port_file.unlink()
            with contextlib.suppress(OSError):
                _token_file(self._address).unlink()
            return False

        self._server = server
        self._kind = "tcp"
        self._tcp_token = token
        self._launch()
        return True

    def _launch(self) -> None:
        self._stopping.clear()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    # ---- Servidor -----------------------------------

    def _serve(self) -> None:
        while not self._stopping.is_set():
            server = self._server
            if server is None:
                return
            try:
                connection, _address = server.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            with connection:
                self._handle(connection)

    def _handle(self, connection: socket.socket) -> None:
        connection.settimeout(2.0)
        data = b""
        try:
            while b"\n" not in data and len(data) < MAX_MESSAGE:
                chunk = connection.recv(4096)
                if not chunk:
                    break
                data += chunk
            if not data.strip():
                return
            payload = json.loads(data.decode("utf-8", "replace").strip())
            if not isinstance(payload, dict):
                raise TypeError("el mensaje no es un objeto")
            provided_token = payload.pop("_token", None)
            if (
                self._kind == "tcp"
                and self._require_tcp_token
                and provided_token != self._tcp_token
            ):
                with contextlib.suppress(OSError):
                    connection.sendall(b'{"ok": false}\n')
                return
            self._on_message(payload)
        except (OSError, TypeError, ValueError, json.JSONDecodeError):
            with contextlib.suppress(OSError):
                connection.sendall(b'{"ok": false}\n')
            return

        with contextlib.suppress(OSError):
            connection.sendall(b'{"ok": true}\n')


class InstanceServerGroup:
    """Conjunto de listeners que representan una única instancia primaria."""

    def __init__(
        self,
        on_message: Callable[[dict], None],
        addresses: tuple[Path, ...],
        *,
        legacy_addresses: tuple[Path, ...] = (),
    ) -> None:
        self._servers = [
            InstanceServer(on_message, address) for address in addresses
        ] + [
            InstanceServer(on_message, address, require_tcp_token=False)
            for address in legacy_addresses
        ]
        self._started: list[InstanceServer] = []
        self._busy = False

    @property
    def running(self) -> bool:
        return bool(self._started)

    @property
    def busy(self) -> bool:
        return self._busy

    def start(self) -> bool:
        if self._started:
            return True
        if not self._servers:
            return False
        started: list[InstanceServer] = []
        for server in self._servers:
            if server.start():
                started.append(server)
                continue
            self._busy = server.busy
            for active in started:
                active.close()
            return False
        self._started = started
        return True

    def close(self) -> None:
        for server in self._started:
            server.close()
        self._started = []


def _probe_unix(address: Path) -> bool:
    if not hasattr(socket, "AF_UNIX"):
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(0.3)
            client.connect(str(address))
        return True
    except OSError:
        return False


def _tcp_alive(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.3):
            return True
    except OSError:
        return False
