"""Launcher state: profiles, model discovery, and the generated server configs.

Shared by the `basalt start/stop/status` orchestrator (serve/start.py) and the `/api/launcher/*`
routes. Everything the launcher writes lives under `<repo>/.basalt-state/`; the master
`basalt_config.json` is only ever read.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
STATE_DIR_NAME = ".basalt-state"
EFFORTS = ("none", "low", "medium", "high", "xhigh", "max")
CONTEXT_MIN, CONTEXT_MAX = 1024, 4_000_000
DEFAULT_PORT = 8080


def repo_root() -> Path:
    return REPO_ROOT


def state_dir(root: Path | None = None) -> Path:
    d = (root or repo_root()) / STATE_DIR_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "profile"


def _read_json(path: Path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, data) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


# ---------------------------------------------------------------- profiles

def _profiles_path(root: Path | None = None) -> Path:
    return state_dir(root) / "profiles.json"


def load_profiles(root: Path | None = None) -> dict:
    return _read_json(_profiles_path(root), {})


def save_profile(name: str, model: str, context: int, thinking: bool = True,
                 effort: str = "high", root: Path | None = None) -> dict:
    name = (name or "").strip()
    if not name:
        raise ValueError("a profile needs a name")
    if not isinstance(model, str) or not model.strip():
        raise ValueError("a profile needs a model path")
    if not isinstance(context, int) or not CONTEXT_MIN <= context <= CONTEXT_MAX:
        raise ValueError(f"context must be an integer between {CONTEXT_MIN} and {CONTEXT_MAX}")
    if effort not in EFFORTS:
        raise ValueError(f"effort must be one of {', '.join(EFFORTS)}")
    thinking = bool(thinking)
    profiles = load_profiles(root)
    now = time.time()
    profile = profiles.get(name) or {"name": name, "created": now}
    profile.update({"name": name, "model": str(model), "context": context,
                    "thinking": thinking, "effort": effort, "updated": now})
    profiles[name] = profile
    _write_json(_profiles_path(root), profiles)
    return profile


def delete_profile(name: str, root: Path | None = None) -> bool:
    profiles = load_profiles(root)
    if name not in profiles:
        return False
    del profiles[name]
    _write_json(_profiles_path(root), profiles)
    return True


# ---------------------------------------------------------------- discovery

def _discovery_path(root: Path | None = None) -> Path:
    return state_dir(root) / "discovery.json"


def load_discovery(root: Path | None = None) -> dict:
    root = root or repo_root()
    d = _read_json(_discovery_path(root), None)
    if d is None:
        return {"dirs": [str(root / "models")], "files": []}
    return {"dirs": list(d.get("dirs", [])), "files": list(d.get("files", []))}


def add_discovery(kind: str, path: str, root: Path | None = None) -> None:
    if kind not in ("dir", "file"):
        raise ValueError("kind must be 'dir' or 'file'")
    p = Path(path)
    if not p.is_absolute():
        p = (root or repo_root()) / p
    p = p.resolve()
    if kind == "dir" and not p.is_dir():
        raise ValueError(f"{p} is not a directory")
    if kind == "file" and not p.is_file():
        raise ValueError(f"{p} is not a file")
    d = load_discovery(root)
    entry = str(p)
    bucket = "dirs" if kind == "dir" else "files"
    if entry not in d[bucket]:
        d[bucket].append(entry)
    _write_json(_discovery_path(root), d)


def remove_discovery(kind: str, path: str, root: Path | None = None) -> bool:
    p = Path(path)
    if not p.is_absolute():
        p = (root or repo_root()) / p
    entry = str(p.resolve())
    d = load_discovery(root)
    bucket = "dirs" if kind == "dir" else "files"
    if entry not in d[bucket]:
        return False
    d[bucket].remove(entry)
    _write_json(_discovery_path(root), d)
    return True


def discover_packs(root: Path | None = None) -> list:
    """Every *.basalt under the discovered directories (recursively, hidden folders skipped),
    plus each explicitly added file. Deduped by resolved path, sorted by name."""
    root = root or repo_root()
    d = load_discovery(root)
    seen: dict[str, Path] = {}
    for dir_s in d["dirs"]:
        dir_p = Path(dir_s)
        if not dir_p.is_dir():
            continue
        for p in sorted(dir_p.rglob("*.basalt")):
            if any(part.startswith(".") for part in p.relative_to(dir_p).parts):
                continue
            seen[str(p.resolve())] = p
    for file_s in d["files"]:
        p = Path(file_s)
        if p.is_file():
            seen[str(p.resolve())] = p
    packs = []
    for resolved, p in seen.items():
        st = p.stat()
        packs.append({"name": p.stem, "path": resolved, "size_bytes": st.st_size, "mtime": st.st_mtime})
    packs.sort(key=lambda x: x["name"].lower())
    return packs


# ---------------------------------------------------------------- generated configs

def master_config(root: Path | None = None) -> Path:
    return (root or repo_root()) / "basalt_config.json"


def port_of(config_path: Path) -> int:
    try:
        cfg = json.loads(Path(config_path).read_text(encoding="utf-8"))
        return int(cfg.get("server", {}).get("port", DEFAULT_PORT))
    except (OSError, ValueError, TypeError):
        return DEFAULT_PORT


def _entry_path(root: Path, entry: dict) -> Path:
    model = entry.get("model", "")
    p = Path(model)
    return (p if p.is_absolute() else root / p).resolve()


def generated_config(profile_name: str, root: Path | None = None) -> tuple[Path, dict]:
    """The master config with the profile's model entry overridden (or appended): context size and
    reasoning effort replaced, everything else inherited. Written under .basalt-state/; the master
    is never touched."""
    root = root or repo_root()
    profiles = load_profiles(root)
    if profile_name not in profiles:
        raise KeyError(f"no profile named {profile_name!r}")
    profile = profiles[profile_name]
    cfg = _read_json(master_config(root), None)
    if cfg is None:
        raise FileNotFoundError(f"no master config at {master_config(root)}")
    target = Path(profile["model"]).resolve()
    models = [dict(e) for e in cfg.get("models", [])]
    for entry in models:
        if _entry_path(root, entry) == target:
            break
    else:
        entry = {}
        models.append(entry)
    entry["model"] = str(target)          # absolute: a pack may live outside the repo tree
    entry["max-context"] = profile["context"]
    entry["reasoning-effort"] = "none" if not profile["thinking"] else profile["effort"]
    out = dict(cfg)
    out["models"] = models
    path = state_dir(root) / f"config-{slug(profile_name)}.json"
    _write_json(path, out)
    return path, out


# ---------------------------------------------------------------- active profile

def _active_path(root: Path | None = None) -> Path:
    return state_dir(root) / "active.json"


def set_active(profile_name: str | None, root: Path | None = None) -> None:
    _write_json(_active_path(root), {"profile": profile_name})


def active_profile(root: Path | None = None) -> str | None:
    return _read_json(_active_path(root), {}).get("profile")