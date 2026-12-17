"""The launcher's update check: the fork's latest release against the local version, cached."""
from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from serve import launcher  # noqa: E402
from serve.check_updates import UPDATE_CACHE_S, check_updates  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def release(tag, body="what's new", url="https://github.com/dunkman/Basalt-Ampere/releases/v9"):
    return {"tag_name": tag, "body": body, "html_url": url, "published_at": "2026-12-01T00:00:00Z"}


class CheckUpdatesTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def cache_path(self):
        return launcher.state_dir(self.root) / "updates.json"

    def test_newer_tag_is_available_with_notes(self):
        res = check_updates(fetch=lambda: release("v0.8.0"), refresh=True, root=self.root, local="v0.7.2")
        self.assertTrue(res["available"])
        self.assertEqual(res["latest"], "v0.8.0")
        self.assertEqual(res["notes"], "what's new")
        self.assertEqual(res["url"], "https://github.com/dunkman/Basalt-Ampere/releases/v9")
        self.assertEqual(res["published"], "2026-12-01T00:00:00Z")
        self.assertEqual(res["local"], "v0.7.2")
        self.assertFalse(res["stale"])
        self.assertTrue(self.cache_path().is_file())          # the result is cached

    def test_same_tag_is_not_available(self):
        res = check_updates(fetch=lambda: release("v0.7.2"), refresh=True, root=self.root, local="v0.7.2")
        self.assertFalse(res["available"])

    def test_describe_suffix_is_stripped_before_comparing(self):
        # git describe of a checkout past the tag: "v0.7.2-23-gabc1234" is the tagged version
        res = check_updates(fetch=lambda: release("v0.7.2"), refresh=True, root=self.root,
                            local="v0.7.2-23-gabc1234")
        self.assertFalse(res["available"])
        res = check_updates(fetch=lambda: release("v0.8.0"), refresh=True, root=self.root,
                            local="v0.7.2-23-gabc1234")
        self.assertTrue(res["available"])

    def test_a_local_ahead_of_the_release_is_not_an_update(self):
        res = check_updates(fetch=lambda: release("v0.7.2"), refresh=True, root=self.root, local="v0.9.0")
        self.assertFalse(res["available"])

    def test_tag_suffixes_compare_by_their_numbers(self):
        # the fork's tags carry suffixes ("v0.7.2-ada.6"): the leading numbers decide, the suffix does not
        res = check_updates(fetch=lambda: release("v0.7.3-ada.1"), refresh=True, root=self.root,
                            local="v0.7.2-ada.6")
        self.assertTrue(res["available"])
        res = check_updates(fetch=lambda: release("v0.7.2-ada.6"), refresh=True, root=self.root,
                            local="v0.7.2-ada.6")
        self.assertFalse(res["available"])
        res = check_updates(fetch=lambda: release("v0.7.2-ada.6"), refresh=True, root=self.root,
                            local="v0.7.2-ada.6-3-gdeadbee")
        self.assertFalse(res["available"])

    def test_a_versionless_side_never_shows_a_badge(self):
        res = check_updates(fetch=lambda: release("v0.8.0"), refresh=True, root=self.root, local="deadbee")
        self.assertFalse(res["available"])
        res = check_updates(fetch=lambda: release("nonsense"), refresh=True, root=self.root, local="v0.7.2")
        self.assertFalse(res["available"])

    def test_a_failing_fetch_falls_back_to_the_cache(self):
        check_updates(fetch=lambda: release("v0.7.2"), refresh=True, root=self.root, local="v0.7.2")

        def boom():
            raise OSError("network down")

        # refresh forces the network; its failure falls back to the cached answer, marked stale
        res = check_updates(fetch=boom, refresh=True, root=self.root, local="v0.7.2")
        self.assertTrue(res["stale"])
        self.assertFalse(res["available"])
        self.assertEqual(res["latest"], "v0.7.2")

    def test_refresh_bypasses_the_cache(self):
        check_updates(fetch=lambda: release("v0.7.1"), refresh=True, root=self.root, local="v0.7.1")
        res = check_updates(fetch=lambda: release("v0.9.0"), refresh=True, root=self.root, local="v0.7.1")
        self.assertTrue(res["available"])
        self.assertEqual(res["latest"], "v0.9.0")             # the fresh fetch, not the cached v0.7.1

    def test_a_fresh_cache_is_used_without_fetching(self):
        calls = []
        check_updates(fetch=lambda: release("v0.7.1"), refresh=True, root=self.root, local="v0.7.1")
        calls.append(1)
        res = check_updates(fetch=lambda: calls.append(1) or release("v0.9.0"), root=self.root, local="v0.7.1")
        self.assertEqual(len(calls), 1)                       # the cached answer stands
        self.assertFalse(res["available"])

    def test_an_expired_cache_is_refetched(self):
        check_updates(fetch=lambda: release("v0.7.1"), refresh=True, root=self.root, local="v0.7.1")
        stale = json.loads(self.cache_path().read_text(encoding="utf-8"))
        stale["checked_at"] = time.time() - UPDATE_CACHE_S - 1
        self.cache_path().write_text(json.dumps(stale), encoding="utf-8")
        res = check_updates(fetch=lambda: release("v0.9.0"), root=self.root, local="v0.7.1")
        self.assertTrue(res["available"])                     # the cache expired: a fresh fetch ran

    def test_no_cache_and_a_failing_fetch_never_raise(self):
        def boom():
            raise OSError("network down")

        res = check_updates(fetch=boom, root=self.root, local="v0.7.2")
        self.assertIn("error", res)
        self.assertEqual(res["local"], "v0.7.2")


class UpdatesRouteTest(unittest.TestCase):
    """GET /api/launcher/updates answers the check's shape; ?refresh=1 bypasses the cache."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "basalt_config.json").write_text(json.dumps({
            "version": 2, "models": [], "server": {"port": 0}}), encoding="utf-8")
        from serve.engine.mock import MockEngine
        from serve.frontend import ChatTemplate
        from serve.handler import serve
        from serve.launcher_api import LauncherApi
        from serve.service import Service
        from serve.util.text import ByteTokenizer
        tok = ByteTokenizer()
        svc = Service(MockEngine(tok, "ok"), tok,
                      ChatTemplate.from_file(ROOT / "serve/chat_template.jinja"))
        self.api = LauncherApi(None, root=self.root)          # the updates route only needs the root
        self.httpd = serve(svc, port=0, root=self.root, launcher_api=self.api)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=10) as r:
            return r.status, json.loads(r.read().decode())

    def test_updates_route_shape(self):
        # the real network may be absent in a sandbox: whatever comes back, the route answers
        # the check's shape and never raises
        code, body = self.get("/api/launcher/updates")
        self.assertEqual(code, 200)
        self.assertTrue("error" in body or {"local", "latest", "available"} <= set(body))


if __name__ == "__main__":
    unittest.main()