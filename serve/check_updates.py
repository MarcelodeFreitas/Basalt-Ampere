"""The launcher's update check: the fork's latest GitHub release against the version this checkout
carries, cached so the page's badge never waits on the network more than once an hour.

It never pulls or builds anything: the check only answers "is there something new", with the
release notes and a link, and leaves the update to the person. Any failure falls back to the last
cached answer (marked stale); with no cache, an `error` key — it never raises."""
from __future__ import annotations

import json
import re
import subprocess
import time
import urllib.request
from pathlib import Path

from serve import launcher

RELEASES_LATEST = "https://api.github.com/repos/dunkman/Basalt-Ampere/releases/latest"
UPDATE_CACHE_S = 3600.0        # how long one answer stands: the page's badge asks at most once an hour
GITHUB_HEADERS = {"User-Agent": "basalt-launcher", "Accept": "application/vnd.github+json"}


def check_updates(fetch=None, refresh=False, root=None, local=None) -> dict:
    """The update state: `{local, latest, available, tag, notes, url, published, checked_at,
    stale}`. `fetch` and `local` are replaceable (tests); `refresh` bypasses the cache."""
    cache = launcher.state_dir(root) / "updates.json"
    cached = _read(cache)
    if not refresh and cached and time.time() - float(cached.get("checked_at") or 0) < UPDATE_CACHE_S:
        return cached
    if local is None:
        local = local_version()
    try:
        release = (fetch or fetch_latest)()
        result = {"local": local, "latest": release.get("tag_name"),
                  "available": newer(release.get("tag_name"), local),
                  "tag": release.get("tag_name"), "notes": release.get("body"),
                  "url": release.get("html_url"), "published": release.get("published_at"),
                  "checked_at": time.time(), "stale": False}
    except Exception as e:
        if cached:
            return {**cached, "stale": True}
        return {"error": f"the update check failed: {e}", "local": local,
                "checked_at": time.time(), "stale": True}
    _write(cache, result)
    return result


def fetch_latest() -> dict:
    """The fork's latest release from GitHub, as its API sends it."""
    req = urllib.request.Request(RELEASES_LATEST, headers=GITHUB_HEADERS)
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))


def local_version():
    """The version this checkout carries: git's description of the nearest tag. A checkout past
    the tag describes as "<tag>-N-g<hash>"; the distance is no part of the version."""
    try:
        r = subprocess.run(["git", "-C", str(launcher.repo_root()), "describe", "--tags", "--always"],
                           capture_output=True, text=True, timeout=5)
        return r.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def newer(latest, local) -> bool:
    """A release tag the local version is not: git describe's "-N-g<hash>" distance suffix is no
    part of the version either. An unknown side compares as equal — no badge on a guess."""
    if not latest or not local:
        return False
    base = re.sub(r"-\d+-g[0-9a-fA-F]+$", "", str(local))
    return base != str(latest)


def _read(path: Path):
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def _write(path: Path, data) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)