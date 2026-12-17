"""Launcher server lifecycle: health probes, detached spawn with pid/log tracking, stop, waits."""
from __future__ import annotations

import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from serve import launcher  # noqa: E402


def alive(pid: int) -> bool:
    if sys.platform == "win32":
        r = subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True)
        return str(pid) in r.stdout
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


class StubServer:
    """A throwaway HTTP server answering /health with a fixed payload."""

    def __init__(self, payload: dict, status: int = 200):
        self.payload, self.status = payload, status
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = json.dumps(outer.payload).encode()
                self.send_response(outer.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.httpd = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def shutdown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)


class LifecycleTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.stub = None

    def tearDown(self):
        if self.stub:
            self.stub.shutdown()

    def test_health(self):
        self.stub = StubServer({"status": "ok", "loaded": True, "model": "x"})
        h = launcher.health(self.stub.port)
        self.assertIsNotNone(h)
        self.assertTrue(h["loaded"])
        # a 503 "loading" body is still a health payload, not an error
        self.stub.shutdown()
        self.stub = StubServer({"status": "loading", "loaded": False, "percent": 12}, status=503)
        h = launcher.health(self.stub.port)
        self.assertIsNotNone(h)
        self.assertEqual(h["status"], "loading")
        # nothing listening -> None
        self.stub.shutdown()
        self.stub = None
        self.assertIsNone(launcher.health(1, timeout=0.5))

    def test_wait_ready(self):
        self.stub = StubServer({"status": "ok", "loaded": True})
        self.assertTrue(launcher.wait_ready(self.stub.port, timeout=2, poll=0.1))
        # never loads -> False, and progress is reported while it loads
        self.stub.shutdown()
        seen = []
        self.stub = StubServer({"status": "loading", "loaded": False, "percent": 33})
        self.assertFalse(launcher.wait_ready(self.stub.port, timeout=0.5, poll=0.1,
                                             on_progress=seen.append))
        self.assertIn(33, seen)

    def test_wait_port_free(self):
        self.stub = StubServer({"status": "ok"})
        port = self.stub.port
        self.assertFalse(launcher.wait_port_free(port, timeout=0.6, poll=0.1))
        self.stub.shutdown()
        self.stub = None
        self.assertTrue(launcher.wait_port_free(port, timeout=5, poll=0.1))

    def test_spawn_stop(self):
        marker = self.root / "marker.txt"
        log = self.root / "server.log"
        cfg = self.root / "cfg.json"
        cfg.write_text("{}")
        script = ("import sys, time\n"
                  f"open({str(marker)!r}, 'w').write('up')\n"
                  "print('hello-log', flush=True)\n"
                  "time.sleep(60)\n")
        argv = [sys.executable, "-c", script]
        pid = launcher.spawn_server(cfg, log, argv=argv, root=self.root)
        self.assertTrue(alive(pid))
        self.assertEqual(launcher.tracked_pid(root=self.root), pid)
        deadline = time.time() + 10
        while time.time() < deadline and not marker.exists():
            time.sleep(0.1)
        self.assertTrue(marker.exists(), "stub process never wrote its marker")
        deadline = time.time() + 10
        while time.time() < deadline and "hello-log" not in log.read_text():
            time.sleep(0.1)
        self.assertIn("hello-log", log.read_text())
        self.assertTrue(launcher.stop_server(pid, root=self.root))
        deadline = time.time() + 10
        while time.time() < deadline and alive(pid):
            time.sleep(0.1)
        self.assertFalse(alive(pid), "stub survived stop_server")
        self.assertIsNone(launcher.tracked_pid(root=self.root))


if __name__ == "__main__":
    unittest.main()