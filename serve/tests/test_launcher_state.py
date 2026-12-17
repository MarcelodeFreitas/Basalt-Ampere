"""Launcher state: profiles, discovery, generated configs — the master config is never written."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from serve import launcher  # noqa: E402


def make_root(tmp: Path) -> Path:
    """A fake Basalt tree: a master config, two packs (one nested), a decoy file."""
    (tmp / "models" / "sub").mkdir(parents=True)
    (tmp / "models" / "a.basalt").write_bytes(b"x" * 10)
    (tmp / "models" / "sub" / "b.basalt").write_bytes(b"y" * 20)
    (tmp / "models" / "c.txt").write_text("not a pack")
    (tmp / "extra").mkdir()
    (tmp / "extra" / "d.basalt").write_bytes(b"z" * 5)
    (tmp / "basalt_config.json").write_text(json.dumps({
        "version": 2,
        "models": [{"model": "models/a.basalt", "kv": "int8", "max-context": 400000}],
        "engine": {"resident-experts": True},
        "server": {"port": 8080},
    }))
    return tmp


class StateTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = make_root(Path(self._tmp.name))
        self.master_bytes = (self.root / "basalt_config.json").read_bytes()

    # -- helpers ---------------------------------------------------------
    def test_slug(self):
        self.assertEqual(launcher.slug("Qwen4 200k!"), "qwen4-200k")
        self.assertEqual(launcher.slug("  "), "profile")

    def test_profiles_crud(self):
        p = launcher.save_profile("qwen4 200k", str(self.root / "models" / "a.basalt"),
                                  200000, thinking=False, root=self.root)
        self.assertEqual(p["name"], "qwen4 200k")
        self.assertEqual(p["context"], 200000)
        self.assertFalse(p["thinking"])
        loaded = launcher.load_profiles(root=self.root)
        self.assertEqual(loaded["qwen4 200k"]["model"], str(self.root / "models" / "a.basalt"))
        self.assertTrue(launcher.delete_profile("qwen4 200k", root=self.root))
        self.assertFalse(launcher.delete_profile("qwen4 200k", root=self.root))
        self.assertEqual(launcher.load_profiles(root=self.root), {})

    def test_profile_validation(self):
        with self.assertRaises(ValueError):
            launcher.save_profile("", str(self.root / "models" / "a.basalt"), 200000, root=self.root)
        with self.assertRaises(ValueError):
            launcher.save_profile("x", str(self.root / "models" / "a.basalt"), 10, root=self.root)
        with self.assertRaises(ValueError):
            launcher.save_profile("x", str(self.root / "models" / "a.basalt"), 99_999_999, root=self.root)
        with self.assertRaises(ValueError):
            launcher.save_profile("x", str(self.root / "models" / "a.basalt"), 200000,
                                  effort="wat", root=self.root)

    def test_discovery_default_and_add(self):
        d = launcher.load_discovery(root=self.root)
        self.assertEqual(d["dirs"], [str(self.root / "models")])
        self.assertEqual(d["files"], [])
        launcher.add_discovery("file", str(self.root / "extra" / "d.basalt"), root=self.root)
        packs = {p["name"]: p for p in launcher.discover_packs(root=self.root)}
        self.assertEqual(sorted(packs), ["a", "b", "d"])
        self.assertNotIn("c", packs)
        self.assertEqual(packs["a"]["size_bytes"], 10)
        self.assertEqual(packs["b"]["path"], str(self.root / "models" / "sub" / "b.basalt"))
        # adding the same path twice does not duplicate it
        launcher.add_discovery("file", str(self.root / "extra" / "d.basalt"), root=self.root)
        self.assertEqual(len(launcher.discover_packs(root=self.root)), 3)
        self.assertTrue(launcher.remove_discovery("file", str(self.root / "extra" / "d.basalt"), root=self.root))
        self.assertFalse(launcher.remove_discovery("file", str(self.root / "extra" / "d.basalt"), root=self.root))
        self.assertEqual(len(launcher.discover_packs(root=self.root)), 2)

    def test_generated_config_overrides(self):
        launcher.save_profile("qwen4 200k", str(self.root / "models" / "a.basalt"),
                              200000, thinking=False, root=self.root)
        path, cfg = launcher.generated_config("qwen4 200k", root=self.root)
        self.assertEqual(path, self.root / ".basalt-state" / "config-qwen4-200k.json")
        self.assertTrue(path.exists())
        entry = cfg["models"][0]
        self.assertEqual(entry["max-context"], 200000)
        self.assertEqual(entry["reasoning-effort"], "none")
        self.assertEqual(entry["kv"], "int8")                      # inherited from the master entry
        self.assertEqual(Path(entry["model"]), self.root / "models" / "a.basalt")
        self.assertEqual(cfg["server"]["port"], 8080)
        # the master is untouched, byte for byte
        self.assertEqual((self.root / "basalt_config.json").read_bytes(), self.master_bytes)

    def test_generated_config_thinking_and_new_pack(self):
        launcher.save_profile("big", str(self.root / "models" / "sub" / "b.basalt"),
                              400000, thinking=True, effort="medium", root=self.root)
        _, cfg = launcher.generated_config("big", root=self.root)
        entries = {Path(e["model"]).name: e for e in cfg["models"]}
        self.assertEqual(entries["b.basalt"]["reasoning-effort"], "medium")
        self.assertEqual(entries["b.basalt"]["max-context"], 400000)
        self.assertIn("a.basalt", entries)                          # the master's other entries stay
        self.assertEqual(entries["a.basalt"]["max-context"], 400000)

    def test_generated_config_missing_profile(self):
        with self.assertRaises(KeyError):
            launcher.generated_config("nope", root=self.root)

    def test_active_profile(self):
        self.assertIsNone(launcher.active_profile(root=self.root))
        launcher.set_active("qwen4 200k", root=self.root)
        self.assertEqual(launcher.active_profile(root=self.root), "qwen4 200k")
        launcher.set_active(None, root=self.root)
        self.assertIsNone(launcher.active_profile(root=self.root))

    def test_port_of(self):
        self.assertEqual(launcher.port_of(self.root / "basalt_config.json"), 8080)
        other = self.root / "other.json"
        other.write_text(json.dumps({"version": 2, "models": []}))
        self.assertEqual(launcher.port_of(other), 8080)
        custom = self.root / "custom.json"
        custom.write_text(json.dumps({"version": 2, "models": [], "server": {"port": 9090}}))
        self.assertEqual(launcher.port_of(custom), 9090)


if __name__ == "__main__":
    unittest.main()
