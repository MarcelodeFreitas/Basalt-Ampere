"""The /api/launcher/* routes: state, profiles, discovery, apply (restart), shutdown."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from serve import launcher  # noqa: E402
from serve.engine.mock import MockEngine  # noqa: E402
from serve.frontend import ChatTemplate  # noqa: E402
from serve.handler import serve  # noqa: E402
from serve.launcher_api import LauncherApi  # noqa: E402
from serve.service import Service  # noqa: E402
from serve.util.text import ByteTokenizer  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


class LauncherApiTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "models").mkdir()
        self.pack = self.root / "models" / "TestPack-7B.basalt"
        self.pack.write_bytes(b"x" * 16)
        (self.root / "basalt_config.json").write_text(json.dumps({
            "version": 2,
            "models": [{"model": str(self.pack), "max-context": 32768}],
            "server": {"port": 0}}), encoding="utf-8")
        self.tok = ByteTokenizer()
        self.engine = MockEngine(self.tok, "ok", max_context=32768)
        self.svc = Service(self.engine, self.tok,
                           ChatTemplate.from_file(ROOT / "serve/chat_template.jinja"),
                           model_name="TestPack-7B")
        self.httpd = serve(self.svc, port=0, root=self.root)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.router = self.httpd.router

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def request(self, path, body=None, headers=None):
        """-> (status, parsed JSON). A body makes it a POST."""
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data,
                                     headers={"Content-Type": "application/json", **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read().decode() or "{}")
        except urllib.error.HTTPError as e:
            with e:
                raw = e.read().decode()
                return e.code, json.loads(raw) if raw else {}

    def save(self, name="big", context=65536, **extra):
        return launcher.save_profile(name, str(self.pack), context, root=self.root, **extra)

    # -- state ------------------------------------------------------------------

    def test_state_route_shape(self):
        code, body = self.request("/api/launcher/state")
        self.assertEqual(code, 200)
        for key in ("server", "models", "packs", "profiles", "active", "discovery", "opencode"):
            self.assertIn(key, body)
        self.assertEqual([m["id"] for m in body["models"]], ["TestPack-7B"])
        self.assertEqual([p["name"] for p in body["packs"]], ["TestPack-7B"])
        self.assertEqual(body["server"]["model"], "TestPack-7B")
        self.assertEqual(body["server"]["max_context"], 32768)
        self.assertEqual(body["profiles"], {})
        self.assertIsNone(body["active"])
        self.assertTrue(any(Path(d).name == "models" for d in body["discovery"]["dirs"]))
        self.assertEqual(sorted(body["opencode"]), ["exists", "path", "provider_present"])

    # -- profiles -----------------------------------------------------------------

    def test_profile_round_trip(self):
        code, body = self.request("/api/launcher/profiles",
                                  {"name": "big", "model": str(self.pack), "context": 65536})
        self.assertEqual(code, 200)
        self.assertEqual(body["profile"]["context"], 65536)
        _, state = self.request("/api/launcher/state")
        self.assertIn("big", state["profiles"])
        code, body = self.request("/api/launcher/profiles/delete", {"name": "big"})
        self.assertEqual(code, 200)
        self.assertTrue(body["deleted"])
        _, state = self.request("/api/launcher/state")
        self.assertEqual(state["profiles"], {})
        _, body = self.request("/api/launcher/profiles/delete", {"name": "big"})
        self.assertFalse(body["deleted"])                     # deleting twice is not an error

    def test_profile_validation(self):
        bad = ({"name": "", "model": str(self.pack), "context": 65536},
               {"name": "x", "model": str(self.pack), "context": 999},
               {"name": "x", "model": str(self.pack), "context": "lots"},
               {"name": "x", "model": str(self.pack), "context": 65536, "effort": "ultra"},
               {"name": "x", "model": "/no/such/pack.basalt", "context": 65536})
        for body in bad:
            with self.subTest(body=body):
                code, err = self.request("/api/launcher/profiles", body)
                self.assertEqual(code, 400)
                self.assertIn("message", err.get("error", {}))
        _, state = self.request("/api/launcher/state")
        self.assertEqual(state["profiles"], {})               # none of them was saved

    # -- discovery ------------------------------------------------------------------

    def test_discovery_add_and_remove(self):
        other = self.root / "elsewhere"
        other.mkdir()
        (other / "extra.basalt").write_bytes(b"y" * 8)
        code, body = self.request("/api/launcher/discovery",
                                  {"action": "add", "kind": "dir", "path": str(other)})
        self.assertEqual(code, 200)
        self.assertTrue(any(Path(d).name == "elsewhere" for d in body["discovery"]["dirs"]))
        self.assertEqual([p["name"] for p in body["packs"]], ["extra", "TestPack-7B"])   # sorted by name
        code, body = self.request("/api/launcher/discovery",
                                  {"action": "remove", "kind": "dir", "path": str(other)})
        self.assertEqual(code, 200)
        self.assertFalse(any(Path(d).name == "elsewhere" for d in body["discovery"]["dirs"]))
        self.assertEqual([p["name"] for p in body["packs"]], ["TestPack-7B"])
        # a missing directory and a bad action are both refused
        code, _ = self.request("/api/launcher/discovery",
                               {"action": "add", "kind": "dir", "path": str(self.root / "gone")})
        self.assertEqual(code, 400)
        code, _ = self.request("/api/launcher/discovery",
                               {"action": "list", "kind": "dir", "path": str(other)})
        self.assertEqual(code, 400)

    # -- apply ------------------------------------------------------------------------

    def test_apply_without_confirm_asks_first(self):
        self.save("big", 65536)
        code, body = self.request("/api/launcher/apply", {"profile": "big"})
        self.assertEqual(code, 200)
        self.assertFalse(body["restarting"])
        self.assertTrue(body["needs_restart"])
        self.assertFalse((launcher.state_dir(self.root) / "config-big.json").exists())
        code, err = self.request("/api/launcher/apply", {"profile": "ghost"})
        self.assertEqual(code, 400)                            # an unknown profile is refused
        self.assertIn("message", err.get("error", {}))

    def test_apply_confirm_writes_config_spawns_and_stops(self):
        self.save("big", 65536)
        spawned = []
        api = LauncherApi(self.router, self.root, spawn_fn=lambda p: spawned.append(Path(p)),
                          restart_delay=0.05)
        res = api.apply({"profile": "big", "confirm": True})
        self.assertTrue(res["restarting"])
        self.assertEqual([p.name for p in spawned], ["config-big.json"])
        gen = launcher.state_dir(self.root) / "config-big.json"
        self.assertTrue(gen.is_file())
        cfg = json.loads(gen.read_text(encoding="utf-8"))
        self.assertEqual(cfg["models"][0]["max-context"], 65536)
        self.assertEqual(launcher.active_profile(root=self.root), "big")
        # the stop is asked of the router after the reply-first beat, not during the call
        self.assertFalse(self.router.stop_requested.is_set())
        self.assertTrue(self.router.stop_requested.wait(2.0))

    def test_apply_rejects_foreign_origins(self):
        self.save("big", 65536)
        code, _ = self.request("/api/launcher/apply", {"profile": "big", "confirm": True},
                               headers={"Origin": "http://evil.example"})
        self.assertEqual(code, 403)
        self.assertFalse((launcher.state_dir(self.root) / "config-big.json").exists())
        self.assertFalse(self.router.stop_requested.is_set())

    def test_apply_when_already_applied(self):
        self.save("now", 32768)                                # the context the server already runs
        launcher.set_active("now", root=self.root)
        spawned = []
        api = LauncherApi(self.router, self.root, spawn_fn=lambda p: spawned.append(p))
        res = api.apply({"profile": "now", "confirm": True})
        self.assertFalse(res["restarting"])
        self.assertIn("already", res["message"])
        self.assertEqual(spawned, [])
        self.assertFalse(self.router.stop_requested.is_set())

    # -- shutdown ------------------------------------------------------------------------

    def test_shutdown_route_responds_then_asks_for_a_stop(self):
        code, body = self.request("/api/launcher/shutdown", {})
        self.assertEqual(code, 200)
        self.assertIn("basalt start", body["message"])
        self.assertFalse(self.router.stop_requested.is_set())   # the reply goes out first
        self.assertTrue(self.router.stop_requested.wait(2.0))   # then the stop is asked for

    def test_shutdown_rejects_foreign_origins_and_non_json(self):
        code, _ = self.request("/api/launcher/shutdown", {}, headers={"Origin": "http://evil.example"})
        self.assertEqual(code, 403)
        self.assertFalse(self.router.stop_requested.is_set())
        req = urllib.request.Request(self.base + "/api/launcher/shutdown", data=b"{}",
                                     headers={"Content-Type": "text/plain"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                code = r.status
        except urllib.error.HTTPError as e:
            code = e.code
        self.assertEqual(code, 415)
        self.assertFalse(self.router.stop_requested.is_set())

    def test_unknown_launcher_post_is_404(self):
        code, _ = self.request("/api/launcher/nope", {})
        self.assertEqual(code, 404)

    def test_spawn_successor_carries_the_engine_bin(self):
        # the restart orchestrator must spawn the same engine binary the server itself runs
        recorded = {}

        class Fake:
            pid = 0

        def fake_popen(argv, **kwargs):
            recorded["argv"] = argv
            return Fake()

        def spawn_with(engine_bin):
            recorded.clear()
            api = LauncherApi(self.router, self.root, engine_bin=engine_bin)
            orig = subprocess.Popen
            subprocess.Popen = fake_popen
            try:
                api._spawn_successor(self.root / "config-x.json")
            finally:
                subprocess.Popen = orig
            return recorded["argv"]

        argv = spawn_with("some/basalt")
        self.assertEqual(argv[argv.index("--engine-bin") + 1], "some/basalt")
        self.assertIn("--restart", argv)
        self.assertNotIn("--engine-bin", spawn_with(None))      # nothing known: the flag is left out


if __name__ == "__main__":
    unittest.main()