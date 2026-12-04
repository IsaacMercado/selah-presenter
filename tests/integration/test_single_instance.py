"""Verificación entre procesos reales del lock de instancia única."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from selah_presenter.instance import ProcessLock

CHILD_SCRIPT = """
import sys
import time
from pathlib import Path
from selah_presenter.instance import ProcessLock

lock = ProcessLock(Path(sys.argv[1]))
if not lock.acquire():
    raise SystemExit(2)
Path(sys.argv[2]).write_text("ready", encoding="utf-8")
time.sleep(5)
lock.release()
"""


class CrossProcessLockTest(unittest.TestCase):
    def test_second_process_cannot_take_lock(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            lock_path = root / "instance.lock"
            marker = root / "ready"
            child = subprocess.Popen(
                [sys.executable, "-c", CHILD_SCRIPT, str(lock_path), str(marker)]
            )
            try:
                deadline = time.monotonic() + 5
                while (
                    not marker.exists()
                    and child.poll() is None
                    and time.monotonic() < deadline
                ):
                    time.sleep(0.02)
                if not marker.exists():
                    _stdout, stderr = child.communicate(timeout=2)
                    self.fail(f"el proceso hijo no tomó el lock: {stderr}")

                contender = ProcessLock(lock_path)
                self.assertFalse(contender.acquire())
                contender.release()
            finally:
                child.terminate()
                try:
                    child.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=3)


if __name__ == "__main__":
    unittest.main()
