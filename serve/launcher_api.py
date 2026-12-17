"""The `/api/launcher/*` routes: what the web page's Models and Profiles tabs need, and the two
buttons that reach past the page — applying a profile (a restart) and shutting the server down.

Everything here is launcher state (serve/launcher.py) plus the live router; the master config is
never touched. The mutating routes are own-page guarded by the handler (OWN_PAGE_ROUTES), and a
shutdown or a restart is asked of server.py's main loop through `router.stop_requested`, so the
engines close in the Ctrl+C order instead of being cut from a handler thread."""
from __future__ import annotations

import json
import subprocess
import sys
import threading
from pathlib import Path

from serve import agents, launcher
from serve.check_updates import check_updates
from serve.engine.errors import ServerStarting

RESTART_DELAY_S = 0.3   # let the reply reach the client before the server begins to stop


def _normalize(s: str) -> str:
    return "".join(c for c in s.lower() if c.isalnum())


class LauncherApi:
    """`router` is the live server; `root` the repo whose launcher state it is (tests point it at a
    temp dir). `spawn_fn(config_path)` starts the successor and `stop_fn()` asks for the shutdown;
    both are replaceable, and `restart_delay` shortens the reply-first beat in tests."""

    def __init__(self, router, root=None, *, spawn_fn=None, stop_fn=None, engine_bin=None,
                 restart_delay=RESTART_DELAY_S):
        self.router = router
        self.root = root
        self.engine_bin = engine_bin                 # what a restart hands the successor orchestrator
        self._spawn = spawn_fn or self._spawn_successor
        self._stop = stop_fn or self._schedule_stop
        self._restart_delay = restart_delay

    # -- read -------------------------------------------------------------------

    def state(self) -> dict:
        return {"server": self._health(), "models": self.router.models(),
                "packs": launcher.discover_packs(self.root),
                "profiles": launcher.load_profiles(self.root),
                "active": launcher.active_profile(self.root),
                "discovery": launcher.load_discovery(self.root),
                "opencode": self._opencode()}

    def _health(self):
        """The /health payload, built in process: this server serves the page, so a round trip to
        its own port would only add a failure mode."""
        if not self.router.services:
            return None
        try:
            shown = self.router.shown()
        except ServerStarting:
            return None
        load = shown.load_progress()
        return {"status": "ok", "max_context": shown.engine.max_context, "model": shown.model,
                "loaded": shown.loaded(), "loading": shown.loading,
                "percent": load.get("percent") if load else None}

    def updates(self, refresh: bool = False) -> dict:
        """The fork's latest release against this version, from the cache when it is fresh."""
        return check_updates(refresh=refresh, root=self.root)

    def _opencode(self) -> dict:
        path = agents.opencode_config_path()
        present = False
        try:
            cfg = json.loads(path.read_text(encoding="utf-8"))
            container = cfg.get("providers") if isinstance(cfg.get("providers"), dict) else cfg.get("provider")
            present = isinstance((container or {}).get(agents.OPENCODE.provider_key), dict)
        except (OSError, ValueError):
            present = False
        return {"path": str(path), "exists": path.is_file(), "provider_present": present}

    # -- profiles -------------------------------------------------------------------

    def save_profile(self, body: dict) -> dict:
        name, model, context = body.get("name"), body.get("model"), body.get("context")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("a profile needs a name")
        if isinstance(context, bool) or not isinstance(context, int):
            raise ValueError("context must be an integer")
        self._known_model(model)
        return launcher.save_profile(name, model, context, thinking=body.get("thinking", True),
                                     effort=body.get("effort", "high"), root=self.root)

    def _known_model(self, model) -> None:
        """A profile's model is one discovery found or one the master config already runs: the page
        picks from the list, and a path found nowhere would only fail minutes into a reload."""
        if not isinstance(model, str) or not model.strip():
            raise ValueError("a profile needs a model path")
        target = self._resolve(model)
        for pack in launcher.discover_packs(self.root):
            if self._same(Path(pack["path"]), target):
                return
        for entry in self._configured():
            if self._same(self._resolve(str(entry.get("model", ""))), target):
                return
        raise ValueError(f"{model!r} is not a discovered model — add it under Models first")

    def _configured(self) -> list:
        try:
            cfg = json.loads(launcher.master_config(self.root).read_text(encoding="utf-8"))
            return [e for e in cfg.get("models", []) if isinstance(e, dict)]
        except (OSError, ValueError):
            return []

    def _resolve(self, path: str) -> Path:
        p = Path(path)
        return (p if p.is_absolute() else (self.root or launcher.repo_root()) / p).resolve()

    @staticmethod
    def _same(a: Path, b: Path) -> bool:
        x, y = str(a), str(b)
        return x == y or (sys.platform == "win32" and x.lower() == y.lower())

    def delete_profile(self, body: dict) -> dict:
        name = body.get("name")
        if not isinstance(name, str) or not name:
            raise ValueError("a profile needs a name")
        return {"deleted": launcher.delete_profile(name, root=self.root)}

    # -- discovery ------------------------------------------------------------------

    def discovery(self, body: dict) -> dict:
        action, kind, path = body.get("action"), body.get("kind"), body.get("path")
        if action not in ("add", "remove"):
            raise ValueError("action must be 'add' or 'remove'")
        if kind not in ("dir", "file"):
            raise ValueError("kind must be 'dir' or 'file'")
        if not isinstance(path, str) or not path.strip():
            raise ValueError("a path is required")
        if action == "add":
            launcher.add_discovery(kind, path, root=self.root)
        else:
            launcher.remove_discovery(kind, path, root=self.root)
        return {"discovery": launcher.load_discovery(self.root), "packs": launcher.discover_packs(self.root)}

    # -- apply and shutdown ---------------------------------------------------------------

    def apply(self, body: dict) -> dict:
        name = body.get("profile")
        if not isinstance(name, str) or not name:
            raise ValueError("a profile is required")
        profiles = launcher.load_profiles(self.root)
        if name not in profiles:
            raise ValueError(f"no profile named {name!r}")
        profile = profiles[name]
        if self._applied(profile, self._health() or {}):
            return {"restarting": False, "message": "already applied — the server runs this profile"}
        if not body.get("confirm"):
            return {"restarting": False, "needs_restart": True,
                    "message": "the model and context load at start-up: applying needs a restart"}
        path, _ = launcher.generated_config(name, root=self.root)
        launcher.set_active(name, root=self.root)
        self._spawn(path)
        self._stop()
        return {"restarting": True, "message": "restarting — the server will load the profile's model"}

    def _applied(self, profile: dict, health: dict) -> bool:
        """The running server already is this profile: the launcher counts it active, and the
        server's model and context match it."""
        if launcher.active_profile(self.root) != profile["name"]:
            return False
        if health.get("max_context") != profile["context"]:
            return False
        stem, ran = _normalize(Path(profile["model"]).stem), _normalize(str(health.get("model") or ""))
        return bool(ran) and (stem in ran or ran in stem)

    def _spawn_successor(self, config_path: Path) -> None:
        """Hand the restart to a fresh orchestrator process: it waits for this server to let go of
        the port (--restart skips the already-running check), then spawns the new server, tracked."""
        argv = [sys.executable, "-m", "serve.start", "start", "--config", str(config_path),
                "--restart", "--no-wait"]
        if self.engine_bin:
            argv += ["--engine-bin", str(self.engine_bin)]
        log = open(launcher.state_dir(self.root) / "restart.log", "ab")
        kwargs = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = (getattr(subprocess, "DETACHED_PROCESS", 0)
                                       | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        else:
            kwargs["start_new_session"] = True
        try:
            subprocess.Popen(argv, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                             cwd=str(self.root or launcher.repo_root()), **kwargs)
        finally:
            log.close()                      # the child inherited its own handle

    def _schedule_stop(self) -> None:
        """Ask server.py's main loop to stop — the Ctrl+C path, so the engines close in order —
        after a beat that lets this reply reach the client first."""
        timer = threading.Timer(self._restart_delay, self.router.stop_requested.set)
        timer.daemon = True
        timer.start()

    def shutdown(self) -> dict:
        self._stop()
        return {"message": "stopping — the server will be down in a moment; start it again with: basalt start"}