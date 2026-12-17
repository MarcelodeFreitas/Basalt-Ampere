"""The agent registry: what `basalt start <agent>` launches, and how the agent's config gets a
Basalt provider entry pointing at this server.

Adding another harness means one `AgentSpec` here and one line in `AGENTS` — see CONTRIBUTING.md.
The config merge is idempotent and schema-preserving: it creates or updates only its own provider
entry and model key, and never rewrites anything it did not put there.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass
class AgentSpec:
    name: str                 # the word after `basalt start`
    command: str              # the executable to launch
    provider_key: str         # the key its config uses for this provider ("basalt")
    provider_name: str        # the provider's display name
    provider_package: str     # the provider package (OpenCode's openai-compatible adapter)

    def provider_body(self, port: int) -> dict:
        """A fresh provider entry: everything under it is ours to own."""
        return {
            "name": self.provider_name,
            "package": self.provider_package,
            "settings": {"baseURL": f"http://127.0.0.1:{port}/v1"},
            "models": {},
        }

    def model_entry(self, model_id: str, context: int, effort: str | None = None) -> dict:
        """One model the agent can pick: its context limit (without it the agent never compacts)
        and, when thinking is on, the reasoning effort to ask for."""
        entry = {
            "modelID": model_id,
            "name": f"Basalt {model_id} {context // 1000}k",
            "capabilities": {"tools": True, "input": ["text", "image"], "output": ["text"]},
            "limit": {"context": context, "output": 16384},
        }
        if effort:
            entry["options"] = {"reasoningEffort": effort}
        return entry

    def launch_args(self, extra: list) -> list:
        """Arguments handed to the agent. OpenCode's interactive TUI takes no --model flag, so
        the model is pinned through the config's top-level "model" key instead."""
        return list(extra)


OPENCODE = AgentSpec(
    name="opencode",
    command="opencode",
    provider_key="basalt",
    provider_name="Basalt local",
    provider_package="@opencode/ai/providers/openai-compatible",
)

AGENTS: dict[str, AgentSpec] = {spec.name: spec for spec in (OPENCODE,)}


def opencode_config_path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    d = base / "opencode"
    for name in ("opencode.json", "opencode.jsonc", "config.json"):
        p = d / name
        if p.exists():
            return p
    return d / "opencode.json"


def provider_container(cfg: dict):
    """The config's provider container: an existing `providers` key (the newer schema) wins over
    `provider` (the older one); None when the file has neither."""
    if isinstance(cfg.get("providers"), dict):
        return cfg["providers"]
    if isinstance(cfg.get("provider"), dict):
        return cfg["provider"]
    return None


def merge_opencode_config(path: Path, spec: AgentSpec, port: int,
                          model_key: str, model_entry: dict) -> dict:
    """Give the agent config a Basalt provider and one model entry, and pin the model.

    The file's own convention decides the container: an existing `providers` key (the newer
    schema) wins over `provider` (the older one); a file with neither gets `providers`. Only the
    spec's provider entry and its one model key are written; everything else — other providers,
    other models, other top-level keys — is preserved byte-for-value. The top-level "model" key
    is set to `<provider>/<model>`: that is what makes `basalt start opencode` come up on the
    right model. Returns what changed."""
    path = Path(path)
    cfg = {}
    if path.exists():
        try:
            cfg = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as e:
            raise ValueError(f"cannot parse {path}: {e}") from e
        if not isinstance(cfg, dict):
            cfg = {}
    container = provider_container(cfg)
    if container is None:
        container = cfg.setdefault("providers", {})
    existing = container.get(spec.provider_key)
    created = not isinstance(existing, dict)
    if created:
        existing = spec.provider_body(port)
        container[spec.provider_key] = existing
    models = existing.get("models")
    if not isinstance(models, dict):
        models = {}
        existing["models"] = models
    before = json.dumps(cfg, sort_keys=True)
    models[model_key] = model_entry
    cfg["model"] = f"{spec.provider_key}/{model_key}"
    if json.dumps(cfg, sort_keys=True) == before:
        return {"changed": False, "created_provider": False, "path": str(path), "model": cfg["model"]}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return {"changed": True, "created_provider": created, "path": str(path), "model": cfg["model"]}


def _shim_target(shim: Path):
    """The real executable behind an npm-style .cmd/.bat shim, when its body names one that
    exists. cmd.exe re-parses `%*` and mangles quoted arguments; launching the target directly
    keeps argv intact."""
    try:
        text = shim.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for m in re.finditer(r'"([^"\n]+\.exe)"|(?<=\s)(\S+\.exe)(?=\s|$)', text, re.IGNORECASE):
        raw = (m.group(1) or m.group(2))
        raw = raw.replace("%dp0%", str(shim.parent)).replace("%~dp0", str(shim.parent))
        p = Path(raw)
        if not p.is_absolute():
            p = shim.parent / p
        try:
            p = p.resolve()
        except OSError:
            continue
        if p.is_file():
            return p
    return None


def resolve_command(command: str):
    """The argv prefix that runs `command`, or None when it is not on PATH. On Windows a .cmd/.bat
    shim is replaced by its real target when the shim names one."""
    found = shutil.which(command)
    if not found:
        return None
    if sys.platform == "win32":
        p = Path(found)
        if p.suffix.lower() in (".cmd", ".bat"):
            target = _shim_target(p)
            if target:
                return [str(target)]
    return [found]


def launch(spec: AgentSpec, extra: list) -> int:
    """Run the agent in the foreground and return its exit code (shells expect 128+signal)."""
    argv = resolve_command(spec.command)
    if argv is None:
        raise FileNotFoundError(f"{spec.command} is not on PATH")
    code = subprocess.run(argv + spec.launch_args(extra)).returncode
    return code if code >= 0 else 128 - code