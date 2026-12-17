"""The orchestrator behind `basalt start/stop/status`: attach-or-spawn, agent launch, lifecycle."""
from __future__ import annotations

import json
import os
import socket
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from serve import launcher  # noqa: E402
from serve.start import main  # noqa: E402
from serve.tests.test_launcher_lifecycle import StubServer, alive  # noqa: E402


def dead_port() -> int:
    """A port nothing is listening on (bound and released a moment ago)."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class StartTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.out_lines = []
        (self.root / "models").mkdir()
        (self.root / "models" / "qwen.basalt").write_bytes(b"x")
        self.config_on(dead_port())

    def run_main(self, argv, **kwargs):
        kwargs.setdefault("out", self.out_lines.append)
        return main(argv, root=self.root, **kwargs)

    def text(self):
        return "\n".join(self.out_lines)

    def config_on(self, port):
        (self.root / "basalt_config.json").write_text(json.dumps(
            {"version": 2, "models": [{"model": "models/qwen.basalt"}], "server": {"port": port}}))

    def stub_on(self, **health):
        payload = {"status": "ok", "loaded": True, "model": "m", "max_context": 200000}
        payload.update(health)
        stub = StubServer(payload)
        self.addCleanup(stub.shutdown)
        self.config_on(stub.port)
        return stub

    # -- start ------------------------------------------------------------

    def test_attach_to_a_running_server(self):
        self.stub_on()
        self.assertEqual(self.run_main(["start"]), 0)
        self.assertIn("already running", self.text())
        self.assertFalse((launcher.state_dir(self.root) / "server.pid").exists())

    def test_spawn_is_used_when_nothing_runs(self):
        calls = []

        def fake_spawn(cfg, log, exe=None, root=None):
            calls.append((Path(cfg), Path(log), root))
            return 4242

        self.assertEqual(self.run_main(["start", "--no-wait"], spawn_fn=fake_spawn), 0)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], self.root / "basalt_config.json")
        self.assertEqual(calls[0][1].name, "server.log")
        self.assertIn("pid 4242", self.text())

    def test_restart_spawns_without_asking_who_runs(self):
        # --restart skips the health check: a successor spawned while the old server is still up
        # must not attach to it — it waits for the port and spawns (here the port is already free)
        calls = []
        self.assertEqual(
            self.run_main(["start", "--restart", "--no-wait"],
                          spawn_fn=lambda cfg, log, exe=None, root=None: calls.append(Path(cfg)) or 8), 0)
        self.assertEqual(calls, [self.root / "basalt_config.json"])
        self.assertIn("starting the server", self.text())

    def test_restart_ignores_a_server_that_is_still_up(self):
        self.stub_on()                                   # still listening: --restart must not attach to it
        orig = launcher.wait_port_free
        launcher.wait_port_free = lambda *a, **k: True   # the old server lets go of the port meanwhile
        self.addCleanup(setattr, launcher, "wait_port_free", orig)
        calls = []
        self.assertEqual(
            self.run_main(["start", "--restart", "--no-wait"],
                          spawn_fn=lambda cfg, log, exe=None, root=None: calls.append(cfg) or 9), 0)
        self.assertEqual(len(calls), 1)
        self.assertNotIn("already running", self.text())
        self.assertIn("starting the server", self.text())

    def test_wait_gives_up_when_the_server_never_loads(self):
        self.assertEqual(self.run_main(["start"], spawn_fn=lambda cfg, log, exe=None, root=None: 1,
                                       wait_timeout=0.3), 1)
        self.assertIn("did not become ready", self.text())

    def test_unknown_agent_fails_fast(self):
        self.assertEqual(self.run_main(["start", "nope"]), 2)
        self.assertIn("unknown agent", self.text())

    def test_engine_bin_flag_reaches_the_spawn(self):
        # `basalt start` passes the binary it was invoked from as --engine-bin: the spawn gets exactly that
        calls = []
        self.assertEqual(
            self.run_main(["start", "--no-wait", "--engine-bin", "some/basalt"],
                          spawn_fn=lambda cfg, log, exe=None, root=None: calls.append(exe) or 1), 0)
        self.assertEqual(calls, ["some/basalt"])

    def test_profile_selects_the_generated_config(self):
        launcher.save_profile("p200", str(self.root / "models" / "qwen.basalt"), 200000,
                              thinking=True, effort="high", root=self.root)
        seen = []
        self.assertEqual(self.run_main(["start", "--profile", "p200", "--no-wait"],
                                       spawn_fn=lambda cfg, log, exe=None, root=None: seen.append(Path(cfg)) or 7), 0)
        gen = launcher.state_dir(self.root) / "config-p200.json"
        self.assertEqual(seen, [gen])
        self.assertEqual(json.loads(gen.read_text(encoding="utf-8"))["models"][0]["max-context"], 200000)
        self.assertEqual(launcher.active_profile(root=self.root), "p200")

    def test_attach_warns_when_the_profile_wants_more_context(self):
        self.stub_on(max_context=65536)
        launcher.save_profile("p200", str(self.root / "models" / "qwen.basalt"), 200000, root=self.root)
        self.assertEqual(self.run_main(["start", "--profile", "p200"]), 0)
        self.assertIn("wants 200000", self.text())

    def test_agent_merge_and_launch(self):
        self.stub_on(model="Qwen4-35B-A3B UD-Q4_K_XL")
        launcher.save_profile("p200", str(self.root / "models" / "qwen.basalt"), 200000,
                              thinking=True, effort="high", root=self.root)
        oc = self.root / "opencode.json"
        launched = []
        self.assertEqual(
            self.run_main(["start", "--profile", "p200", "opencode"], opencode_config=oc,
                          agent_launch=lambda spec, extra: launched.append((spec.name, extra)) or 0),
            0)
        self.assertEqual(launched, [("opencode", [])])
        cfg = json.loads(oc.read_text(encoding="utf-8"))
        models = cfg["providers"]["basalt"]["models"]
        self.assertEqual(len(models), 1)
        key = next(iter(models))
        self.assertTrue(key.endswith("-200k"))
        self.assertEqual(models[key]["limit"]["context"], 200000)
        self.assertEqual(models[key]["options"]["reasoningEffort"], "high")
        self.assertEqual(cfg["model"], f"basalt/{key}")
        self.assertIn("still running", self.text())

    def test_existing_model_key_with_the_same_context_is_reused(self):
        self.stub_on(model="Q")
        launcher.save_profile("p", str(self.root / "models" / "qwen.basalt"), 200000, root=self.root)
        oc = self.root / "opencode.json"
        oc.write_text(json.dumps({"providers": {"basalt": {
            "models": {"my-handmade-200k": {"limit": {"context": 200000}}}}}}), encoding="utf-8")
        self.assertEqual(self.run_main(["start", "--profile", "p", "opencode"], opencode_config=oc,
                                       agent_launch=lambda spec, extra: 0), 0)
        models = json.loads(oc.read_text(encoding="utf-8"))["providers"]["basalt"]["models"]
        self.assertEqual(list(models), ["my-handmade-200k"])   # the handmade key, not a new one

    def test_missing_agent_binary_tears_down_our_server(self):
        # a server process we "spawned" (its pid is tracked), then the agent binary is missing
        script = "import time\ntime.sleep(60)\n"
        pid = launcher.spawn_server(self.root / "cfg.json", self.root / "server.log",
                                    argv=[sys.executable, "-c", script], root=self.root)
        self.addCleanup(lambda: alive(pid) and launcher.stop_server(pid, root=self.root))
        self.config_on(dead_port())

        def boom(spec, extra):
            raise FileNotFoundError("opencode is not on PATH")

        self.assertEqual(self.run_main(["start", "--no-wait", "opencode"],
                                       spawn_fn=lambda cfg, log, exe=None, root=None: pid,
                                       opencode_config=self.root / "oc.json", agent_launch=boom), 1)
        self.assertIn("not on PATH", self.text())
        deadline = time.time() + 10
        while time.time() < deadline and alive(pid):
            time.sleep(0.1)
        self.assertFalse(alive(pid), "the spawned server survived a failed agent launch")

    # -- stop / status ------------------------------------------------------

    def test_stop_tracked_server(self):
        marker = self.root / "marker.txt"
        script = f"open({str(marker)!r}, 'w').write('up')\nimport time\ntime.sleep(60)\n"
        pid = launcher.spawn_server(self.root / "cfg.json", self.root / "server.log",
                                    argv=[sys.executable, "-c", script], root=self.root)
        self.assertEqual(self.run_main(["stop"]), 0)
        self.assertIn("stopped", self.text())
        self.assertIsNone(launcher.tracked_pid(root=self.root))
        deadline = time.time() + 10
        while time.time() < deadline and alive(pid):
            time.sleep(0.1)
        self.assertFalse(alive(pid))

    def test_stop_and_status_untracked(self):
        self.stub_on()
        self.assertEqual(self.run_main(["stop"]), 1)          # running, but not ours to kill
        self.assertIn("did not start it", self.text())
        self.assertEqual(self.run_main(["status"]), 0)
        self.assertIn("running", self.text())
        self.assertIn("loaded", self.text())

    def test_status_when_nothing_runs(self):
        self.assertEqual(self.run_main(["status"]), 1)
        self.assertIn("not running", self.text())


if __name__ == "__main__":
    unittest.main()