# Basalt launcher

Optional Windows helper around `bin\basalt.exe` and the JSON configs in `<repo>\configs`.
It derives the repo root from its own location, so no personal path is baked into the repo.

It is kept out of the Basalt repository because Basalt's CONTRIBUTING.md ships no run
scripts; this repo is its storage home. `INSTALL.md` covers installing it into a
checkout. MIT licensed, see `LICENSE`.

## Model pack

The pack this setup serves, Qwen4-35B-A3B UD-Q4_K_XL for Basalt (Apache-2.0, runs on
Ampere and newer), is hosted at
<https://huggingface.co/marcelo25/Qwen4-35B-A3B-Basalt-Ampere>.

## Setup

Either call it from the repo:

```powershell
tools\basalt\basalt.cmd list
```

or add `<repo>\tools\basalt` to `PATH` so `basalt` works from any directory
(PowerShell uses `basalt.ps1`, cmd uses `basalt.cmd`). A personal shim outside
the repo only needs to forward to `<repo>\tools\basalt\basalt.ps1`.

## Commands

```text
basalt <model...> <context> [args...]   run serve in the foreground with the matching config
basalt start [<model...> <context>]     start the server detached (saved default if omitted)
basalt stop                             stop the server started by basalt start
basalt status                           show the started server and its health
basalt default [<model...> <context> | <file>.json | --clear]
                                        show or set the default config for start
basalt list                             list configs and pick one to run (Esc cancels)
basalt help                             show help
basalt <engine args...>                 pass through to bin\basalt.exe (serve, generate, --version, ...)
```

Examples:

```powershell
basalt default muse qwen4 400k
basalt start --port 8091
basalt start qwen4 muse 400k
basalt status
basalt stop
basalt muse qwen4 400k --port 8091
```

## Config selection

- Configs are read from `<repo>\configs\*.json`; each file is one profile.
- A model is matched case-insensitively by the part of the model filename before
  the first `-` (for example `Qwen4` for `Qwen4-35B-A3B-UD-Q4_K_XL.basalt`) or by
  the full filename stem. The pack is the last `-`-segment (`NVFP4`, `UD-Q4_K_XL`,
  `MXFP4`); listing and help show it, e.g. `qwen4 nvfp4 gpu1 400k`.
- Models are given in file order, which is the gpu order: `basalt start muse qwen4 400k`
  is the dual with Muse on gpu 0 and Qwen4 on gpu 1, while `basalt start qwen4 muse 400k`
  is the dual with Qwen4 on gpu 0 and Muse on gpu 1. `basalt list` shows each
  profile once, with its gpus, so no two profiles share a name.
- Context comes from each model entry's `max-context` (all entries of a profile
  must share one) and accepts values like `400k`, `400000`, `390625`, `256ki`,
  `0.4m`, or `1mi`.
- A model may have two profiles, one per gpu or one per pack. Pin the gpu with
  `@0` or `@gpu0` and/or the pack with a `-pack` suffix:
  `basalt start qwen4-nvfp4@1 400k` vs `basalt start qwen4-q4kxl@1 400k`.
  Unpinned, `basalt start qwen4@1 400k` is ambiguous and lists both.
- `basalt default <file>.json` sets the default by file name, as a fallback.
- Unmatched models, invalid contexts and ambiguous matches print the available
  configs and exit with code 2.

## start / stop details

- `basalt start` uses the saved default (`basalt default <model> <context>`),
  or an explicit `<model> <context>` pair. Remaining arguments go to `serve`, so
  `basalt start --port 8091` reuses the default config on another port.
- The port is taken from `--port` (or `--port=N`), else the config's
  `server.port`, else 8080.
- `start` spawns `bin\basalt.exe serve --config ...` detached through a hidden
  `cmd.exe` wrapper, redirects output to `.basalt-state\server.log`, writes
  `.basalt-state\launcher-server.json`, and waits up to 300 s for `/health` to
  report `loaded: true`.
- Only one launcher-started server is tracked; `start` reports an already
  running instance instead of spawning a second one. `stop` kills that process
  tree, removes the state file and reports if nothing was running.
- `status` prints pid, URL, config, health and log paths; it exits 1 when no
  server is running.
- Everything the launcher writes lives under `<repo>\.basalt-state\`, which is
  gitignored. Configs in `<repo>\configs\` are never modified.
