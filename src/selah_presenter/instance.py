"""Instancia única: reenvía aperturas a la instancia que ya está corriendo.

En Unix se usa un socket ``AF_UNIX`` en el directorio temporal. En Windows se
usa el mismo mecanismo si el sistema lo soporta (Windows 10+) y, si no, un
socket TCP en ``127.0.0.1`` con un archivo de puerto.

No se usan ``wx.Server``/``wx.Client``: en Linux dependen de propiedades de X11
y en Windows de DDE, están atados a una ventana y no encajan con hilos. Un
socket local es más simple y funciona igual en las dos plataformas.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import socket
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path

from .config import DATA_ROOT

MAX_MESSAGE = 64 * 1024
ACCEPT_TIMEOUT = 0.5
CONNECT_TIMEOUT = 1.0


def _token() -> str:
    return hashlib.sha1(str(DATA_ROOT).encode("utf-8")).hexdigest()[:10]


def default_address() -> Path:
    """Ruta del socket, única por instalación de datos.

    Se conserva el prefijo histórico hasta que el bloqueo de instancia única
    garantice la migración sin riesgo de abrir dos procesos sobre los mismos
    datos.
    """
    return Path(tempfile.gettempdir()) / f"himnario-wx-{_token()}.sock"


def _port_file(address: Path) -> Path:
    return address.with_suffix(".port")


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


def _connect(address: Path) -> socket.socket | None:
    if hasattr(socket, "AF_UNIX") and address.exists():
        try:
            client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            client.settimeout(CONNECT_TIMEOUT)
            client.connect(str(address))
            return client
        except OSError:
            client.close()

    port_file = _port_file(address)
    try:
        port = int(port_file.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None
    try:
        client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        client.settimeout(CONNECT_TIMEOUT)
        client.connect(("127.0.0.1", port))
        return client
    except OSError:
        client.close()
        return None


def send_message(payload: dict, *, address: Path | None = None) -> bool:
    """Envía un mensaje a la instancia en ejecución. ``True`` si la encontró."""
    target = address or default_address()
    client = _connect(target)
    if client is None:
        return False
    data = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
    try:
        client.sendall(data)
        client.settimeout(1.5)
        reply = client.recv(256)
        return reply.strip().startswith(b'{"ok": true')
    except OSError:
        return False
    finally:
        client.close()


class InstanceServer:
    """Escucha mensajes de otras instancias y los entrega al callback."""

    def __init__(
        self,
        on_message: Callable[[dict], None],
        address: Path | None = None,
    ) -> None:
        self._on_message = on_message
        self._address = Path(address) if address is not None else default_address()
        self._server: socket.socket | None = None
        self._kind = ""
        self._thread: threading.Thread | None = None
        self._stopping = threading.Event()
        self._busy = False

    @property
    def address(self) -> Path:
        return self._address

    @property
    def running(self) -> bool:
        return self._server is not None

    def start(self) -> bool:
        if hasattr(socket, "AF_UNIX"):
            if self._start_unix():
                return True
            if self._busy:
                return False  # ya hay otra instancia escuchando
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
        self._kind = ""

    # ---- Arranque -----------------------------------

    def _start_unix(self) -> bool:
        if not hasattr(socket, "AF_UNIX"):
            return False
        address = self._address
        if address.exists():
            if _probe_unix(address):
                self._busy = True
                return False  # ya hay otra instancia viva
            with contextlib.suppress(OSError):
                address.unlink()  # socket huérfano de un cierre abrupto
        try:
            server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            server.bind(str(address))
            with contextlib.suppress(OSError):
                os.chmod(address, 0o600)
            server.listen(4)
            server.settimeout(ACCEPT_TIMEOUT)
        except OSError:
            with contextlib.suppress(OSError):
                server.close()
            return False

        self._server = server
        self._kind = "unix"
        self._launch()
        return True

    def _start_tcp(self) -> bool:
        try:
            server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            server.bind(("127.0.0.1", 0))
            server.listen(4)
            server.settimeout(ACCEPT_TIMEOUT)
            port = server.getsockname()[1]
            _port_file(self._address).write_text(str(port), encoding="utf-8")
        except OSError:
            with contextlib.suppress(OSError):
                server.close()
            return False

        self._server = server
        self._kind = "tcp"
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
            payload = json.loads(data.decode("utf-8", "replace").strip() or "{}")
            if not isinstance(payload, dict):
                raise TypeError("el mensaje no es un objeto")
            self._on_message(payload)
        except (OSError, TypeError, ValueError, json.JSONDecodeError):
            with contextlib.suppress(OSError):
                connection.sendall(b'{"ok": false}\n')
            return

        with contextlib.suppress(OSError):
            connection.sendall(b'{"ok": true}\n')
