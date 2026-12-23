# Basalt Launcher Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add `basalt start [agent]` / `basalt stop` / `basalt status` CLI verbs plus a launcher control layer in the web UI (model discovery, profiles with context/thinking, load/eject, harness launch command, shutdown, update check) to the Basalt-Ampere fork.

**Architecture:** A fork of `dunkman/Basalt-Ampere` gains three things: (1) a thin C++ `start`/`stop`/`status` verb that execs a new Python orchestrator (`serve/start.py`), mirroring the existing `serve` verb pattern; (2) a Python launcher core (`serve/launcher.py`, `serve/agents.py`) handling server lifecycle, profiles, discovery, generated configs, and OpenCode config merging; (3) new HTTP routes (`/api/launcher/*`) and two new web-UI tabs (Models, Profiles) served same-origin by the existing server. The master `basalt_config.json` is never edited; profiles generate configs under `.basalt-state/`.

**Tech Stack:** C++17 (CLI verb), Python 3.12 stdlib (orchestrator, routes, state), vanilla JS/HTML/CSS (frontend, existing static files in `serve/web/`), pytest (tests), GitHub REST API (update check, unauthenticated, cached).

**Spec:** Grilling session resolved 2026-12-17 (see `C:\Users\pc\.agents\loops\NOTES.md` — decisions R1–R7 + round-2 answers Q8–Q13).

## Global Constraints

- Repo rules (CONTRIBUTING.md): no shipped run-scripts/wrappers, no shims, no dead code, no env-var knobs; commit style `area: what it does`; every change has tests.
- The user's master `basalt_config.json` and `basalt_config.totals.json` are untracked and must NEVER be committed or modified by tooling.
- State lives in `<repo>/.basalt-state/` (gitignored): profiles.json, discovery.json, server.pid, server.log, config-<profile>.json, active.json, updates.json.
- OpenCode config merge is idempotent and never removes or rewrites entries it did not create; it must handle both the newer `providers` schema and the older `provider` schema present in the user's `~/.config/opencode/opencode.json`.
- Server lifecycle: server survives harness exit; `basalt start` re-attaches to a running server; `basalt stop` kills the tracked server; web UI has a shutdown option.
- Changing `max-context` or the model requires a server restart (load-time settings); the UI gates this behind an explicit confirm ("reloads the model, ~N min").
- Windows-first (user's machine), POSIX-safe where cheap. Python stdlib only — no new dependencies.
- Fork: `gh repo fork dunkman/Basalt-Ampere` as the authenticated account (MarcelodeFreitas); PR base = dunkman/Basalt-Ampere default branch. Local clone: `C:\Users\pc\Documents\GitHub\Basalt-Ampere`, branch `ampere-sm86`; work on new branch `launcher`.

## Review Focus

- **OpenCode schema drift:** user's config uses `providers` (new) while older installs use `provider`; merge must detect per-file and preserve everything else. → pinned by `test_agents.py` (both schemas).
- **Restart race:** the restarted server must not bind while the old one still holds the port; `--wait-port-free` must actually wait. → pinned by `test_start_cli.py`.
- **Windows `.cmd` shims:** `opencode` resolves to a `.cmd` shim; naive `subprocess` argv handling breaks quoting. → pinned by `test_agents.py` argv-builder test on win32.
- **Master config inviolability:** apply/profile flows write only under `.basalt-state/`; the master config's bytes never change. → pinned by `test_launcher_state.py`.
- **Update check offline / rate-limited:** GitHub unreachable must degrade to cached-or-"unavailable", never break the panel. → pinned by `test_updates.py`.
- **CSRF on destructive routes:** `/api/launcher/shutdown` and `apply` are control routes; cross-origin form posts must be rejected (existing `OWN_PAGE_ROUTES` + `_control_body` pattern). → pinned by `test_launcher_api.py`.

---

### Task 0: Fork, branch, and repo hygiene

**Files:**
- Modify: `.gitignore` (add `.basalt-state/`)

- [ ] Check `gh api repos/dunkman/Basalt-Ampere --jq .default_branch` and record it (PR base).
- [ ] `gh repo fork dunkman/Basalt-Ampere --clone=false` (creates `MarcelodeFreitas/Basalt-Ampere`).
- [ ] In the clone: `git remote add fork https://github.com/MarcelodeFreitas/Basalt-Ampere.git`; `git fetch fork`.
- [ ] `git checkout -b launcher` from `ampere-sm86`.
- [ ] Add `.basalt-state/` to `.gitignore` (append, matching existing style).
- [ ] Verify: `git remote -v` shows origin+fork; `git status` clean except untracked user configs; branch `launcher`.
- [ ] Commit: `chore: ignore launcher state directory` (gitignore only).

---

### Task 1: Launcher core — state, profiles, discovery, generated config

**Files:**
- Create: `serve/launcher.py`
- Test: `serve/tests/test_launcher_state.py`

**Interfaces:**
- Produces:
  - `repo_root() -> Path` (`Path(__file__).resolve().parents[1]`)
  - `state_dir() -> Path` (creates `.basalt-state/`)
  - `load_profiles() -> dict[str, Profile]`, `save_profile(name: str, profile: dict) -> None`, `delete_profile(name: str) -> bool`, `Profile = {model: str, context: int, thinking: bool, created: float, updated: float}`
  - `load_discovery() -> dict` (`{"dirs": [...], "files": [...]}`, default `{"dirs": [str(repo_root()/"models")], "files": []}`), `add_discovery(kind: str, path: str) -> None` (kind ∈ {"dir","file"}), `remove_discovery(kind: str, path: str) -> bool`
  - `discover_packs() -> list[dict]` (`{name, path, size_bytes, mtime}`; recursive `*.basalt` under each dir, plus each explicit file; sorted by name; deduped by resolved path)
  - `generated_config(profile_name: str) -> tuple[Path, dict]` — reads master config (`repo_root()/"basalt_config.json"`), overrides: the profile's model entry (path, plus `max-context`, `reasoning-effort` when set), writes `.basalt-state/config-<slug>.json`, returns (path, dict). NEVER writes the master.
  - `set_active(profile_name: str | None) -> None` / `active_profile() -> str | None` (`.basalt-state/active.json`)
  - `slug(name: str) -> str` (lowercase, non-alnum → `-`)

- [ ] Write failing tests in `serve/tests/test_launcher_state.py`: profiles CRUD round-trip in a tmp state dir (monkeypatch `state_dir`), discovery scan finds fake `.basalt` files in tmp dirs and ignores non-`.basalt`, `generated_config` overrides context+model and leaves master bytes untouched (compare master file content before/after), `slug` punctuation cases, active-profile round-trip.
- [ ] Run tests → fail (module missing).
- [ ] Implement `serve/launcher.py` (stdlib only: json, pathlib, time, re).
- [ ] Run tests → pass.
- [ ] Commit: `serve: launcher state, profiles, discovery, generated config`

---

### Task 2: Launcher core — server lifecycle

**Files:**
- Modify: `serve/launcher.py`
- Test: `serve/tests/test_launcher_lifecycle.py`

**Interfaces:**
- Produces (all in `serve/launcher.py`):
  - `health(port: int, timeout: float = 2.0) -> dict | None` — GET `http://127.0.0.1:<port>/health`; None on any error.
  - `port_of(config_path: Path) -> int` — read `server.port` from config JSON, default 8080.
  - `spawn_server(config_path: Path, log_path: Path, exe: Path | None = None) -> int` — detached spawn of `<exe|repo_root()/bin/basalt.exe> serve --config <abs config>`; Windows: `creationflags=DETACHED_PROCESS|CREATE_NEW_PROCESS_GROUP`, stdout/err → log file; POSIX: `start_new_session=True`; writes `.basalt-state/server.pid`; returns pid.
  - `tracked_pid() -> int | None` (read server.pid, validate process alive), `write_pid/remove_pid`
  - `stop_server(pid: int) -> bool` — Windows `taskkill /T /F /PID <pid>`; POSIX `os.killpg`; removes pid file.
  - `wait_ready(port: int, timeout: float, on_progress=None) -> bool` — poll `health()` until `loaded` true (or `status=="ok"`), report `percent` via `on_progress`; False on timeout.
  - `wait_port_free(port: int, timeout: float = 60.0) -> bool` — True once TCP connect to the port fails (old server exited).

- [ ] Write failing tests: spin a stub `http.server` in a thread serving `{"status":"ok","loaded":true}` on an ephemeral port → `health` returns it; closed port → None. `spawn_server` with a stub exe (a tiny python script writing a marker file) → pid file written, marker appears, `stop_server` kills it and removes the pid file. `wait_port_free` returns False while the stub server lives, True after shutdown. `wait_ready` returns True against the stub, False with timeout=0.1 against a closed port.
- [ ] Run → fail. Implement. Run → pass.
- [ ] Commit: `serve: launcher server lifecycle (spawn, track, stop, wait)`

---

### Task 3: Agent registry + OpenCode config merge

**Files:**
- Create: `serve/agents.py`
- Test: `serve/tests/test_agents.py`

**Interfaces:**
- Produces:
  - `AgentSpec` dataclass: `name`, `command`, `config_provider_key() -> str`, `model_entry(model_id, context, effort) -> dict` (OpenCode model entry shape), `launch_args(model_ref, extra) -> list[str]`
  - `AGENTS: dict[str, AgentSpec]` — v1: `{"opencode": OpenCodeSpec()}`
  - `opencode_config_path() -> Path` — `$XDG_CONFIG_HOME/opencode/opencode.json` else `~/.config/opencode/opencode.json` (also accept `.jsonc` if the `.json` is absent)
  - `merge_opencode_config(path: Path, provider_key: str, provider: dict, model_key: str, model_entry: dict) -> dict` — reads JSON (tolerating comments is NOT required: user's file is plain JSON); detects `providers` vs `provider` container by existing keys; creates/updates ONLY `<container>[provider_key]` and the one model key inside it; preserves all other keys and the file's schema; sets top-level `"model": "<provider_key>/<model_key>"`; writes back with 2-space indent; returns `{"changed": bool, "created_provider": bool, "path": str}`. Never touches an existing provider's other fields.
  - `resolve_command(command: str) -> list[str]` — `shutil.which`; on Windows, if the resolved path ends in `.cmd`/`.bat`, return `[resolved, ...]` with the quoting rescue ported from unsloth `start.py::_launch` (read `%TEMP%\opencode\unsloth_start.py` around line 5728 for the exact rescue; if the file is gone, use `cmd /c` wrapping with proper quoting).
- [ ] Write failing tests (tmp config files): fresh create in `providers` schema; fresh create in `provider` schema; idempotent re-merge (no change → `changed: False`); existing provider with other models keeps them and gains the new model key; existing unrelated top-level keys preserved; `resolve_command` on a fake `.cmd` on PATH (win32).
- [ ] Run → fail. Implement. Run → pass.
- [ ] Commit: `serve: agent registry and opencode config merge`

---

### Task 4: Orchestrator CLI — `serve/start.py`

**Files:**
- Create: `serve/start.py`
- Test: `serve/tests/test_start_cli.py`

**Interfaces:**
- Consumes: Task 1–3 interfaces.
- Produces: `main(argv: list[str]) -> int` with subcommands:
  - `start [--config PATH] [--profile NAME] [--python PY] [--wait-port-free] [--no-wait] [AGENT] [AGENT_ARGS...]`
  - `stop` — stop the tracked server (Task 2), report; if untracked but a server answers /health, say so and don't kill.
  - `status` — print health summary (model, loaded/loading %, max_context, URL) + tracked/untracked.
  - `start` flow: probe health → if alive: attach (print URL, skip spawn); else resolve config (profile → `generated_config`, else `--config` or master) → `wait_port_free` if flag → `spawn_server` (log `.basalt-state/server.log`) → `wait_ready` with progress print (unless `--no-wait`) → if AGENT: merge opencode config (Task 3), `subprocess.run(resolve_command(...) + launch_args(model_ref, agent_args))` in foreground; on agent launch failure AND we spawned: stop the spawned server (don't orphan); if we attached: leave it. After agent exit: print `Basalt is still running at http://127.0.0.1:<port>. Stop it with: basalt stop`.
- [ ] Write failing tests: `start` against a stub health server (attach path: no spawn, pid file untouched); `stop` with a fake pid file (stub kill); argument parsing (`--profile` → generated config path used; agent args after AGENT forwarded verbatim); `--wait-port-free` blocks while a stub server holds the port then proceeds (short timeouts).
- [ ] Run → fail. Implement. Run → pass.
- [ ] Commit: `serve: basalt start/stop/status orchestrator`

---

### Task 5: C++ verbs `start` / `stop` / `status`

**Files:**
- Create: `src/program/cli/start.hpp`, `src/program/cli/start.cpp`
- Modify: `src/program/cli/startup.cpp:121` (dispatch), `src/program/cli/help.cpp` (usage block near line 9), `CMakeLists.txt:1264` (add `src/program/cli/start.cpp`)
- Test: `tools/test_serve_launcher.py` (extend — read it first; it stubs python and drives the real exe)

- [ ] Mirror `serve.cpp` exactly: same `absolute()` path handling, `install_root()`, `python_interpreter()`, `set_working_dir()`, `exec_replacing({python, "-m", "serve.start", <verb>, ...})`. One function `launcher_subcommand(int argc, char** argv, const char* verb)`; `--config`/`--model` absolutized; everything after the verb forwarded (agent name + args, `--profile`, etc.). Verb-specific: `start` requires nothing; `stop`/`status` take no agent.
- [ ] `startup.cpp`: after the `serve` line add `if (argc >= 2 && std::strcmp(argv[1], "start") == 0) return launcher_subcommand(argc, argv, "start");` — same for `stop`, `status`.
- [ ] `help.cpp`: usage lines `basalt start [AGENT] [args...] [--config FILE] [--profile NAME]`, `basalt stop`, `basalt status` with one-line descriptions matching the serve block's tone.
- [ ] CMakeLists: add `src/program/cli/start.cpp` to the cli source list (line ~1264 block).
- [ ] Build: `cmake --build build --config Release --target basalt` (incremental; build cache exists). If the target name differs, read `CMakeLists.txt` `add_executable` names.
- [ ] Verify: `bin\basalt.exe status` (no server → clean "not running" message, exit 0); `bin\basalt.exe start --help`-style parse reaches the Python orchestrator (stub python recorder test in `tools/test_serve_launcher.py` if that's the file's pattern; otherwise manual: run and check argv arrives).
- [ ] Commit: `cli: add start/stop/status launcher verbs`

---

### Task 6: Launcher HTTP routes

**Files:**
- Create: `serve/launcher_api.py`
- Modify: `serve/handler.py` (do_GET ~line 591 area, do_POST ~line 688 area, `OWN_PAGE_ROUTES` ~line 76, `POST_ONLY_PATHS` if applicable)
- Test: `serve/tests/test_launcher_api.py` (follow the fixture pattern of `serve/tests/test_answer_now.py` / `conftest.py`)

**Interfaces:**
- Routes (all own-page guarded for POST; `_control_body` for JSON bodies):
  - `GET /api/launcher/state` → `{server: health|None, models: [router.models() rows], packs: discover_packs(), profiles: {...}, active: str|None, discovery: {...}, opencode: {path, exists, provider_present}}`
  - `POST /api/launcher/profiles` body `{name, model, context, thinking}` → upsert (validate: name non-empty/slug-safe, model path exists in discovery or is configured, context int 1024..4_000_000)
  - `POST /api/launcher/profiles/delete` body `{name}`
  - `POST /api/launcher/discovery` body `{action: "add"|"remove", kind: "dir"|"file", path}`
  - `POST /api/launcher/apply` body `{profile, confirm: bool}` → if running server's max_context/model already match the profile → `{restarting: false, message: "already applied"}`; else if `confirm` → write generated config, spawn successor via `python -m serve.start start --config <generated> --wait-port-free --no-wait` detached, schedule self-shutdown (0.3s timer → `router.stop`, `httpd.shutdown`), return `{restarting: true}`; else `{restarting: false, needs_restart: true, message: "confirm required"}`.
  - `POST /api/launcher/shutdown` → respond 200 then graceful shutdown (same closers as server.py:799).
- [ ] Write failing tests (fixture server): state route shape; profiles upsert+delete round-trip; validation rejects bad context/name; apply without confirm returns needs_restart and does NOT write config; apply with confirm (stubbed spawn+shutdown hooks) writes config and schedules restart; shutdown route responds; foreign-Origin POST to shutdown is rejected (CSRF pattern).
- [ ] Run → fail. Implement. Run → pass.
- [ ] Commit: `serve: launcher API routes (state, profiles, discovery, apply, shutdown)`

---### Task 7: Update check

**Files:**
- Modify: `serve/launcher_api.py` (or `serve/launcher.py` for the fetch logic)
- Test: `serve/tests/test_updates.py`

**Interfaces:**
- `check_updates(fetch=None, refresh=False) -> dict` — GET `https://api.github.com/repos/dunkman/Basalt-Ampere/releases/latest` (injectable `fetch` for tests); compare `tag_name`/version against the local version (source: `git -C <repo> describe --tags --always` output, cached with the result); cache result in `.basalt-state/updates.json` for 3600s; `refresh=True` bypasses cache; on any error return cached result plus `"stale": true`, or `{"error": "..."}` if no cache. Response shape: `{local: str, latest: str|None, available: bool, tag: str|None, notes: str|None, url: str, published: str|None, checked_at: float, stale: bool}`.
- Route: `GET /api/launcher/updates?refresh=1`.
- [ ] Write failing tests with a stub fetcher: newer tag → `available: True` + notes passed through; same tag → False; fetch raises → cached fallback; refresh bypasses cache; no cache + error → `error` key (never raises).
- [ ] Run → fail. Implement. Run → pass.
- [ ] Commit: `serve: launcher update check against the fork's releases`

---

### Task 8: Web UI — Models and Profiles tabs, shutdown, update badge

**Files:**
- Modify: `serve/web/index.html` (two new `<section class="pane" id="p-models">`, `id="p-profiles">`; shutdown button near the existing Unload control; update badge in the footer/version area)
- Modify: `serve/web/app.js` (`TABS` line 315 → `["req","slots","hw","models","profiles","logs"]`; label map ~line 338; keyboard handler line 327 → digits 1–5 + L; render functions for the two panes wired into the tab draw dispatch ~line 879; refresh on tab switch and on a 5s timer while visible)
- Modify: `serve/web/app.css` (styles matching existing dark/mono/orange vocabulary)

**Behavior (from the grilling, verbatim requirements):**
- **Models tab:** table of discovered packs (name, size GB, path, configured badge from `/v1/models`, loaded/loading status); per-row **Load** / **Eject** buttons → `POST /v1/load` / `POST /v1/unload` with `{"model": name}` (existing routes, handler.py:700/733); discovery controls: add directory / add file (text inputs + buttons → `POST /api/launcher/discovery`), remove entry; "Refresh" re-fetches state.
- **Profiles tab:** list grouped by model with a search box; **New profile** form: model select (from discovery), context size = slider with preset stops **32k / 64k / 128k / 200k / 256k / 400k** PLUS a free-edit number box (both bound to one value), thinking **on/off** toggle; save / delete; **Apply** → if `needs_restart`, show confirm ("This reloads the model — on a 24 GB card expect a few minutes") → `POST /api/launcher/apply {confirm:true}` → page shows "Restarting… loading N%" by polling `/health` until back.
- **Launch block** (top of Profiles tab): profile select + effort select (`none|low|medium|high|xhigh|max`, default `high`) → once a profile is selected and applied, show the command `basalt start opencode --profile <name>` with a **Copy** button (navigator.clipboard with fallback), plus a line showing the OpenCode model ref `basalt/<key>`.
- **Shutdown button** (header, beside Unload): confirm → `POST /api/launcher/shutdown` → page polls, then shows "Server stopped — restart with `basalt start`".
- **Update badge** (footer): on load, `GET /api/launcher/updates`; if `available`, show a dot/badge "Update available"; click → modal with latest tag, release notes (what's new), link to the repo, and the copyable update commands (`git pull` + rebuild note); "Check now" refreshes (`?refresh=1`).
- [ ] `node --check serve/web/app.js` passes (syntax).
- [ ] Smoke: start the real server with `--lazy` (starts without loading weights) on the user's config, `curl` the new routes, load `/` and confirm the tabs render (fetch HTML, check `p-models`/`p-profiles` present), then stop it. Do NOT load the 35B model.
- [ ] Commit: `web: launcher tabs, shutdown, update badge`

---

### Task 9: Docs — contributing guide for agents

**Files:**
- Modify: `CONTRIBUTING.md` (new short section)

- [ ] Add "Extending the launcher: adding another agent" — the `AgentSpec` pattern in `serve/agents.py` (registry entry, `config_provider_key`, `model_entry`, `launch_args`), how `serve/start.py` dispatches it, and the rule that config merges must be idempotent and schema-preserving. Keep it under ~40 lines, matching the file's existing tone.
- [ ] Commit: `docs: contributing guide for adding launcher agents`

---

### Task 10: Full verification, push, PR

- [ ] Run the full Python suite: `python -m pytest serve/tests -x -q` (plus `tools/test_serve_launcher.py` per its own runner if it has one).
- [ ] Confirm `cmake --build build --config Release --target basalt` is green and `bin\basalt.exe status` works.
- [ ] Verify `git status`: only intended files staged; `basalt_config.json` / `basalt_config.totals.json` remain untracked and unmodified.
- [ ] `git push fork launcher`
- [ ] `gh pr create --repo dunkman/Basalt-Ampere --base <default-branch> --head MarcelodeFreitas:launcher` with a body summarizing: the three verbs, launcher core, UI tabs, update check, tests; note the one-time rebuild requirement for users pulling the branch.
- [ ] Report to the user: what was built, how to use it (`basalt start opencode`, PATH note for `bin\`, rebuild note), and the PR link.

---

## Execution notes

- Execution method pre-approved by the user ("you can make the plan and do everything") → native inline execution in this session.
- Never start the 35B model load during verification; use `--lazy` or stubs.
- The unsloth reference (`%TEMP%\opencode\unsloth_start.py`) may have been cleaned from %TEMP%; the `.cmd` rescue and keep-alive patterns are also described in Task 3/4 above.
- Commits follow `area: what it does`; one commit per task.