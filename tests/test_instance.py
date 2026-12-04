"""Pruebas de la instancia única (socket local, sin GUI)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from selah_presenter.instance import InstanceServer, send_message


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


if __name__ == "__main__":
    unittest.main()
