"""`basalt start` / `basalt stop` / `basalt status` — the orchestrator behind the C++ verbs.

`start` brings the server up (attaching to one that already runs), waits for a model to load, and
optionally merges a Basalt provider into an agent's config and launches the agent in the
foreground. The server outlives the agent: it was spawned detached, and re-running `basalt start`
attaches instead of starting a second one. `stop` ends the tracked server; `status` reports what
is running.

Argument rule: Basalt's own flags (--config, --profile, --wait-port-free, --no-wait) come before
the agent name; everything after it goes to the agent verbatim.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

from serve import agents, launcher

DEFAULT_WAIT_TIMEOUT_S = 600.0          # a cold model load can take minutes
OUR_VALUE_FLAGS = ("--config", "--profile", "--engine-bin")
OUR_SWITCHES = ("--wait-port-free", "--no-wait", "--restart")


def _split(rest: list) -> tuple[list, list]:
    """(our argv, agent argv): our flags and switches anywhere before the first bare word; the
    bare word is the agent and everything after it belongs to the agent."""
    ours: list[str] = []
    agent_part: list[str] = []
    i = 0
    while i < len(rest):
        a = rest[i]
        if agent_part:
            agent_part.append(a)
            i += 1
            continue
        matched = False
        for f in OUR_VALUE_FLAGS:
            if a == f and i + 1 < len(rest):
                ours += [a, rest[i + 1]]
                i += 2
                matched = True
                break
            if a.startswith(f + "="):
                ours.append(a)
                i += 1
                matched = True
                break
        if matched:
            continue
        if a in OUR_SWITCHES or a.startswith("-"):
            ours.append(a)
            i += 1
            continue
        agent_part.append(a)
        i += 1
    return ours, agent_part


def _current_config(root: Path | None):
    """The config the launcher considers current: the active profile's generated one, else the master."""
    active = launcher.active_profile(root=root)
    if active:
        try:
            path, _ = launcher.generated_config(active, root=root)
            return path
        except (KeyError, FileNotFoundError):
            pass
    return launcher.master_config(root=root)


def _resolve_config(args, root: Path | None) -> Path:
    if args.profile:
        path, _ = launcher.generated_config(args.profile, root=root)
        launcher.set_active(args.profile, root=root)
        return path
    if args.config:
        return Path(args.config)
    return launcher.master_config(root=root)


def _normalize(s: str) -> str:
    return "".join(c for c in s.lower() if c.isalnum())


def _fetch_models(port: int) -> list:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/models", timeout=3) as r:
        return json.loads(r.read().decode("utf-8")).get("data", [])


def _model_info(profile, health: dict, port: int) -> tuple:
    """(model id, context, effort) for the agent's model entry: the profile's choices when there
    is one, the running server's otherwise. The id prefers the server's own model list so the
    agent's modelID matches what /v1/models answers."""
    if profile:
        context = profile["context"]
        effort = profile["effort"] if profile["thinking"] else None
    else:
        context = health.get("max_context") or 200000
        effort = None
    model_id = health.get("model")
    if profile:
        stem = _normalize(Path(profile["model"]).stem)
        try:
            for row in _fetch_models(port):
                rid = _normalize(str(row.get("id", "")))
                if rid and (stem in rid or rid in stem):
                    model_id = row["id"]
                    break
        except Exception:                       # no list, no match: the health name or stem stands
            pass
    if not model_id:
        model_id = Path(profile["model"]).stem if profile else "basalt"
    return model_id, context, effort


def _model_key(provider_key: str, context: int, model_id: str, oc_path) -> str:
    """Reuse a model key the agent config already has at this context (a hand-made entry keeps
    working instead of gaining a duplicate), else build one from the model name."""
    default = f"{launcher.slug(model_id or 'basalt')}-{context // 1000}k"
    try:
        cfg = json.loads(Path(oc_path).read_text(encoding="utf-8"))
        container = cfg.get("providers") if isinstance(cfg.get("providers"), dict) else cfg.get("provider")
        models = (container or {}).get(provider_key, {}).get("models", {})
        for k, v in models.items():
            if isinstance(v, dict) and (v.get("limit") or {}).get("context") == context:
                return k
    except (OSError, ValueError):
        pass
    return default


def _start(args, root, *, spawn_fn=None, agent_launch=None, opencode_config=None,
           wait_timeout=None, out=print) -> int:
    if args.agent and args.agent not in agents.AGENTS:
        out(f"error: unknown agent {args.agent!r}; known agents: {', '.join(sorted(agents.AGENTS))}")
        return 2
    try:
        cfg_path = _resolve_config(args, root)
    except (KeyError, FileNotFoundError) as e:
        out(f"error: {e}")
        return 2
    port = launcher.port_of(cfg_path)
    url = f"http://127.0.0.1:{port}"
    spawned = False
    h = None if args.restart else launcher.health(port)   # --restart: the old server may still answer; do not attach to it
    if h:
        out(f"Basalt is already running at {url}")
        profile = launcher.load_profiles(root=root).get(args.profile) if args.profile else None
        if profile and h.get("max_context") not in (None, profile["context"]):
            out(f"note: the running server has context {h.get('max_context')} but profile "
                f"{args.profile!r} wants {profile['context']} — `basalt stop`, then "
                f"`basalt start --profile {args.profile}` to reload")
    else:
        if (args.restart or args.wait_port_free) and not launcher.wait_port_free(port):
            out(f"error: port {port} is still busy after 60s; is another server running?")
            return 1
        log = launcher.state_dir(root) / "server.log"
        pid = (spawn_fn or launcher.spawn_server)(cfg_path, log, exe=args.engine_bin, root=root)
        spawned = True
        out(f"starting the server (pid {pid}, log: {log})")
        if not args.no_wait:
            timeout = wait_timeout if wait_timeout is not None else DEFAULT_WAIT_TIMEOUT_S
            shown: dict = {}

            def progress(pct):
                if pct != shown.get("v"):
                    shown["v"] = pct
                    out(f"  loading... {pct}%")

            if not launcher.wait_ready(port, timeout=timeout, on_progress=progress):
                out("error: the server did not become ready in time — see server.log")
                return 1
        out(f"Basalt is ready at {url}")

    if not args.agent:
        out(f"Basalt is running at {url} (the web panel is there too). Stop it with: basalt stop")
        return 0

    spec = agents.AGENTS[args.agent]
    profile = launcher.load_profiles(root=root).get(args.profile) if args.profile else None
    model_id, context, effort = _model_info(profile, h or launcher.health(port) or {}, port)
    oc_path = opencode_config or agents.opencode_config_path()
    key = _model_key(spec.provider_key, context, model_id, oc_path)
    res = agents.merge_opencode_config(oc_path, spec, port, key, spec.model_entry(model_id, context, effort))
    kind = "created provider" if res["created_provider"] else "kept existing provider"
    out(f"{spec.name} config: {res['path']} ({kind}; model pinned to {res['model']})")

    launch = agent_launch or agents.launch
    failed_to_launch = False
    try:
        code = launch(spec, args.agent_args)
    except FileNotFoundError as e:
        out(f"error: {e}")
        code, failed_to_launch = 1, True
    except KeyboardInterrupt:
        code = 130
    if failed_to_launch and spawned:
        pid = launcher.tracked_pid(root=root)      # the agent never came up: do not orphan our server
        if pid:
            launcher.stop_server(pid, root=root)
        return code
    out(f"Basalt is still running at {url}. Stop it with: basalt stop")
    return code


def _stop(args, root, out=print) -> int:
    pid = launcher.tracked_pid(root=root)
    if pid is None:
        port = launcher.port_of(_current_config(root))
        if launcher.health(port):
            out(f"a server answers at http://127.0.0.1:{port} but this launcher did not start it; "
                f"stop it where it was started")
            return 1
        out("Basalt is not running")
        return 0
    ok = launcher.stop_server(pid, root=root)
    out("stopped the server" if ok else f"no process with pid {pid}; cleaned the stale pid file")
    return 0


def _status(args, root, out=print) -> int:
    port = launcher.port_of(_current_config(root))
    h = launcher.health(port)
    if not h:
        out(f"Basalt is not running (expected port {port})")
        return 1
    pid = launcher.tracked_pid(root=root)
    state = "loaded" if h.get("loaded") else ("loading" if h.get("loading") else "idle")
    line = f"  model: {h.get('model') or '?'}   context: {h.get('max_context') or '?'}   state: {state}"
    if state == "loading" and h.get("percent") is not None:
        line += f" ({h['percent']}%)"
    out(f"Basalt is running at http://127.0.0.1:{port}")
    out(line)
    tracked = f"tracked (pid {pid})" if pid else "not started by this launcher"
    active = launcher.active_profile(root=root)
    out(f"  server: {tracked}" + (f"   active profile: {active}" if active else ""))
    return 0


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="basalt", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="verb", required=True)
    st = sub.add_parser("start", help="bring the server up and optionally launch an agent against it")
    st.add_argument("--config", help="server config to run (default: the master basalt_config.json)")
    st.add_argument("--profile", help="run a saved launcher profile (generates a config from it)")
    st.add_argument("--engine-bin", help=argparse.SUPPRESS)      # the engine binary `basalt start` was invoked from
    st.add_argument("--wait-port-free", action="store_true",
                    help="wait for the port to be free before spawning (used when restarting)")
    st.add_argument("--restart", action="store_true",
                    help="restart: skip the already-running check, wait for the port to free, and spawn "
                         "(used when the running server was asked to reload a profile)")
    st.add_argument("--no-wait", action="store_true", help="do not wait for the model to load")
    sub.add_parser("stop", help="stop the server this launcher started")
    sub.add_parser("status", help="report what is running")
    return ap


def main(argv=None, root=None, *, spawn_fn=None, agent_launch=None, opencode_config=None,
         wait_timeout=None, out=print) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in ("start", "stop", "status"):
        out("usage: basalt start [AGENT] [agent args...] | basalt stop | basalt status")
        return 2
    verb, rest = argv[0], argv[1:]
    ours, agent_part = _split(rest) if verb == "start" else (rest, [])
    try:
        args, extras = _parser().parse_known_args([verb] + ours)
    except SystemExit as e:                       # argparse's usage errors exit the process
        return int(e.code or 0)
    if verb == "start":
        args.agent = agent_part[0] if agent_part else None
        args.agent_args = agent_part[1:] + extras
        return _start(args, root, spawn_fn=spawn_fn, agent_launch=agent_launch,
                      opencode_config=opencode_config, wait_timeout=wait_timeout, out=out)
    if verb == "stop":
        return _stop(args, root, out=out)
    return _status(args, root, out=out)


if __name__ == "__main__":
    sys.exit(main())