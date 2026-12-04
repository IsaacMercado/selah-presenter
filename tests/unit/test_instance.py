"""Pruebas de la instancia única (socket local, sin GUI)."""

from __future__ import annotations

import hashlib
import socket
import tempfile
import unittest
from pathlib import Path

from selah_presenter.config import DATA_DIR, DATA_ROOT
from selah_presenter.instance import (
    DeliveryResult,
    InstanceServer,
    InstanceServerGroup,
    ProcessLock,
    StartupResult,
    acquire_primary,
    default_address,
    default_lock_path,
    deliver_message,
    legacy_address,
    send_message,
)


class InstanceTest(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.address = Path(self._temp.name) / "prueba.sock"
        self.received: list[dict] = []
        self.server = InstanceServer(self.received.append, address=self.address)
        self.assertTrue(self.server.start())

    def tearDown(self) -> None:
        self.server.close()
        self._temp.cleanup()

    def test_message_arrives(self) -> None:
        self.assertTrue(
            send_message(
                {"action": "enqueue", "targets": ["/tmp/a.mp4"]}, address=self.address
            )
        )
        self.assertEqual(len(self.received), 1)
        self.assertEqual(self.received[0]["action"], "enqueue")
        self.assertEqual(self.received[0]["targets"], ["/tmp/a.mp4"])

    def test_unicode_payload(self) -> None:
        self.assertTrue(
            send_message(
                {"action": "enqueue", "targets": ["/tmp/Canción.mp4"]},
                address=self.address,
            )
        )
        self.assertEqual(self.received[0]["targets"], ["/tmp/Canción.mp4"])

    def test_without_instance(self) -> None:
        missing = Path(self._temp.name) / "no-existe.sock"
        self.assertFalse(send_message({"action": "activate"}, address=missing))

    def test_second_server_refuses(self) -> None:
        other = InstanceServer(lambda _payload: None, address=self.address)
        try:
            self.assertFalse(other.start())
        finally:
            other.close()

    def test_after_close_is_gone(self) -> None:
        self.server.close()
        self.assertFalse(self.address.exists())
        self.assertFalse(send_message({"action": "activate"}, address=self.address))

    def test_restart(self) -> None:
        self.server.close()
        self.server = InstanceServer(self.received.append, address=self.address)
        self.assertTrue(self.server.start())
        self.assertTrue(send_message({"action": "activate"}, address=self.address))
        self.assertEqual(self.received[0]["action"], "activate")

    def test_distinguishes_stale_endpoint(self) -> None:
        stale = Path(self._temp.name) / "stale.sock"
        stale.write_text("no es un socket", encoding="utf-8")
        self.assertEqual(
            deliver_message({"action": "activate"}, address=stale),
            DeliveryResult.ERROR,
        )


class ProcessLockTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "instance.lock"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_lock_is_exclusive_and_reusable(self) -> None:
        first = ProcessLock(self.path)
        second = ProcessLock(self.path)
        self.assertTrue(first.acquire())
        self.assertTrue(first.held)
        self.assertFalse(second.acquire())
        first.release()
        self.assertFalse(first.held)
        self.assertTrue(second.acquire())
        second.release()

    def test_identity_uses_new_socket_name(self) -> None:
        new_token = hashlib.sha1(str(DATA_DIR).encode("utf-8")).hexdigest()[:10]
        old_token = hashlib.sha1(str(DATA_ROOT).encode("utf-8")).hexdigest()[:10]
        self.assertEqual(default_address().name, f"selah-presenter-{new_token}.sock")
        self.assertEqual(legacy_address().name, f"himnario-wx-{old_token}.sock")
        self.assertEqual(default_lock_path().name, f"selah-presenter-{new_token}.lock")


class StartupTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.lock_path = self.root / "instance.lock"
        self.address = self.root / "instance.sock"
        self.received: list[dict] = []

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_acquires_primary_when_free(self) -> None:
        lock = ProcessLock(self.lock_path)
        try:
            result = acquire_primary(lock, {"action": "activate"}, (), timeout=0.1)
            self.assertEqual(result, StartupResult.PRIMARY)
            self.assertTrue(lock.held)
        finally:
            lock.release()

    def test_forwards_while_other_instance_holds_lock(self) -> None:
        holder = ProcessLock(self.lock_path)
        self.assertTrue(holder.acquire())
        server = InstanceServer(self.received.append, address=self.address)
        self.assertTrue(server.start())
        try:
            result = acquire_primary(
                ProcessLock(self.lock_path),
                {"action": "activate"},
                (self.address,),
                timeout=1.0,
            )
        finally:
            server.close()
            holder.release()
        self.assertEqual(result, StartupResult.FORWARDED)
        self.assertEqual(self.received, [{"action": "activate"}])

    def test_does_not_open_without_ipc(self) -> None:
        holder = ProcessLock(self.lock_path)
        self.assertTrue(holder.acquire())
        try:
            result = acquire_primary(
                ProcessLock(self.lock_path),
                {"action": "activate"},
                (self.address,),
                timeout=0.15,
                interval=0.02,
            )
        finally:
            holder.release()
        self.assertEqual(result, StartupResult.UNAVAILABLE)


class ServerGroupTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.primary = self.root / "primary.sock"
        self.legacy = self.root / "legacy.sock"
        self.received: list[dict] = []

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_listens_on_primary_and_legacy_addresses(self) -> None:
        group = InstanceServerGroup(
            self.received.append,
            addresses=(self.primary,),
            legacy_addresses=(self.legacy,),
        )
        self.assertTrue(group.start())
        try:
            self.assertEqual(
                deliver_message({"action": "activate"}, address=self.primary),
                DeliveryResult.SENT,
            )
            self.assertEqual(
                deliver_message({"action": "activate"}, address=self.legacy),
                DeliveryResult.SENT,
            )
        finally:
            group.close()
        self.assertEqual(len(self.received), 2)

    def test_second_group_refuses_shared_address(self) -> None:
        first = InstanceServerGroup(
            self.received.append,
            addresses=(self.primary,),
            legacy_addresses=(self.legacy,),
        )
        self.assertTrue(first.start())
        second = InstanceServerGroup(lambda _payload: None, addresses=(self.primary,))
        try:
            self.assertFalse(second.start())
            self.assertTrue(second.busy)
        finally:
            second.close()
            first.close()


class TCPFallbackTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.address = Path(self.temp.name) / "instance.sock"
        self.received: list[dict] = []
        self.server = InstanceServer(self.received.append, address=self.address)
        self.assertTrue(self.server._start_tcp())

    def tearDown(self) -> None:
        self.server.close()
        self.temp.cleanup()

    def test_new_client_authenticates(self) -> None:
        self.assertEqual(
            deliver_message({"action": "activate"}, address=self.address),
            DeliveryResult.SENT,
        )
        self.assertEqual(self.received, [{"action": "activate"}])

    def test_tokenless_client_is_rejected(self) -> None:
        port = int(self.address.with_suffix(".port").read_text(encoding="utf-8"))
        with socket.create_connection(("127.0.0.1", port), timeout=1.0) as client:
            client.sendall(b'{"action": "activate"}\n')
            self.assertFalse(client.recv(256).strip().startswith(b'{"ok": true'))
        self.assertEqual(self.received, [])

    def test_second_tcp_server_does_not_replace_port(self) -> None:
        port_file = self.address.with_suffix(".port")
        before = port_file.read_text(encoding="utf-8")
        second = InstanceServer(lambda _payload: None, address=self.address)
        try:
            self.assertFalse(second._start_tcp())
            self.assertTrue(second.busy)
            self.assertEqual(port_file.read_text(encoding="utf-8"), before)
        finally:
            second.close()


class LegacyTCPServerTest(unittest.TestCase):
    def test_legacy_listener_accepts_tokenless_client(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            address = Path(directory) / "legacy.sock"
            received: list[dict] = []
            server = InstanceServer(
                received.append,
                address=address,
                require_tcp_token=False,
            )
            self.assertTrue(server._start_tcp())
            try:
                port = int(address.with_suffix(".port").read_text(encoding="utf-8"))
                with socket.create_connection(
                    ("127.0.0.1", port), timeout=1.0
                ) as client:
                    client.sendall(b'{"action": "activate"}\n')
                    self.assertTrue(client.recv(256).strip().startswith(b'{"ok": true'))
            finally:
                server.close()
            self.assertEqual(received, [{"action": "activate"}])


if __name__ == "__main__":
    unittest.main()
