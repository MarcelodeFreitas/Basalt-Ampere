"""Agent registry: OpenCode config merge (both schemas, idempotent) and Windows shim resolution."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from serve import agents  # noqa: E402


class MergeTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "opencode.json"

    def merge(self, cfg, model_key="basalt-qwen4-200k", effort="high"):
        self.path.write_text(json.dumps(cfg), encoding="utf-8")
        entry = agents.OPENCODE.model_entry("Qwen4 X", 200000, effort)
        return agents.merge_opencode_config(self.path, agents.OPENCODE, 8080, model_key, entry)

    def test_fresh_create_providers_schema(self):
        res = self.merge({"providers": {"other": {"name": "x"}}, "theme": "dark"})
        cfg = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertTrue(res["created_provider"])
        self.assertTrue(res["changed"])
        self.assertIn("basalt", cfg["providers"])
        self.assertEqual(cfg["providers"]["basalt"]["settings"]["baseURL"], "http://127.0.0.1:8080/v1")
        self.assertIn("basalt-qwen4-200k", cfg["providers"]["basalt"]["models"])
        self.assertEqual(cfg["model"], "basalt/basalt-qwen4-200k")
        self.assertEqual(cfg["providers"]["other"], {"name": "x"})     # untouched
        self.assertEqual(cfg["theme"], "dark")                          # untouched

    def test_fresh_create_old_schema_when_that_is_the_convention(self):
        self.merge({"provider": {"headroom": {"name": "h"}}, "theme": "dark"})
        cfg = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertIn("basalt", cfg["provider"])                        # file's convention wins
        self.assertNotIn("basalt", cfg.get("providers", {}))

    def test_missing_file_defaults_to_new_schema(self):
        entry = agents.OPENCODE.model_entry("Qwen4 X", 200000, "high")
        res = agents.merge_opencode_config(self.path, agents.OPENCODE, 9090, "k", entry)
        cfg = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertTrue(res["created_provider"])
        self.assertIn("basalt", cfg["providers"])
        self.assertEqual(cfg["providers"]["basalt"]["settings"]["baseURL"], "http://127.0.0.1:9090/v1")

    def test_idempotent(self):
        self.merge({"providers": {}})
        res = self.merge(json.loads(self.path.read_text(encoding="utf-8")))
        self.assertFalse(res["changed"])
        self.assertFalse(res["created_provider"])

    def test_existing_provider_keeps_its_own(self):
        cfg = {"providers": {"basalt": {
            "name": "My Basalt",
            "settings": {"baseURL": "http://127.0.0.1:8080/v1"},
            "models": {"basalt-qwen4-64k": {"modelID": "old"}},
        }}}
        res = self.merge(cfg)
        after = json.loads(self.path.read_text(encoding="utf-8"))["providers"]["basalt"]
        self.assertFalse(res["created_provider"])
        self.assertEqual(after["name"], "My Basalt")                    # existing fields kept
        self.assertIn("basalt-qwen4-64k", after["models"])              # existing models kept
        self.assertIn("basalt-qwen4-200k", after["models"])             # new model added

    def test_unparsable_file_raises(self):
        self.path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(ValueError):
            agents.merge_opencode_config(self.path, agents.OPENCODE, 8080, "k", {})

    def test_model_entry_shapes(self):
        e = agents.OPENCODE.model_entry("Qwen4 X", 200000, "high")
        self.assertEqual(e["modelID"], "Qwen4 X")
        self.assertEqual(e["limit"]["context"], 200000)
        self.assertEqual(e["options"]["reasoningEffort"], "high")
        self.assertTrue(e["capabilities"]["tools"])
        off = agents.OPENCODE.model_entry("Qwen4 X", 65536, None)       # thinking off: no effort option
        self.assertNotIn("options", off)


@unittest.skipIf(sys.platform != "win32", "shim resolution is Windows-specific")
class ShimTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self._old_path = os.environ.get("PATH", "")
        self.addCleanup(lambda: os.environ.__setitem__("PATH", self._old_path))
        os.environ["PATH"] = str(self.dir)

    def test_shim_resolves_to_its_target_exe(self):
        target = self.dir / "real.exe"
        target.write_bytes(b"MZ")
        shim = self.dir / "fakeagent.CMD"
        shim.write_text('@ECHO off\r\nGOTO start\r\n:start\r\n"%dp0%\\real.exe"   %*\r\n', encoding="utf-8")
        self.assertEqual(agents.resolve_command("fakeagent"), [str(target.resolve())])

    def test_unparseable_shim_falls_back_to_the_shim(self):
        shim = self.dir / "bare.CMD"
        shim.write_text("@echo off\r\necho nothing to resolve\r\n", encoding="utf-8")
        self.assertEqual(agents.resolve_command("bare"), [str(shim)])

    def test_missing_command_is_none(self):
        self.assertIsNone(agents.resolve_command("definitely-not-here"))


class LaunchTest(unittest.TestCase):
    def test_exit_code_and_missing_command(self):
        spec = agents.AgentSpec(name="t", command=sys.executable, provider_key="t",
                                provider_name="t", provider_package="t")
        self.assertEqual(agents.launch(spec, ["-c", "import sys; sys.exit(3)"]), 3)
        spec.command = "definitely-not-here"
        with self.assertRaises(FileNotFoundError):
            agents.launch(spec, [])


class ConfigPathTest(unittest.TestCase):
    def test_xdg_and_existing_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = os.environ.get("XDG_CONFIG_HOME")
            os.environ["XDG_CONFIG_HOME"] = tmp
            try:
                self.assertEqual(agents.opencode_config_path(), Path(tmp) / "opencode" / "opencode.json")
                d = Path(tmp) / "opencode"
                d.mkdir()
                (d / "config.json").write_text("{}")
                self.assertEqual(agents.opencode_config_path(), d / "config.json")
                (d / "opencode.json").write_text("{}")
                self.assertEqual(agents.opencode_config_path(), d / "opencode.json")
            finally:
                if old is None:
                    os.environ.pop("XDG_CONFIG_HOME", None)
                else:
                    os.environ["XDG_CONFIG_HOME"] = old


if __name__ == "__main__":
    unittest.main()