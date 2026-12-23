#!/usr/bin/env python3
"""Context-ladder benchmark for one Qwen4 pack on Basalt.

Starts the server with a named config (bench/configs/*.json), checks the loaded
context, sends one fresh prompt at each requested token depth through
/v1/completions (streamed), records the engine's timings from /v1/status, the
client-side TTFT, GPU and system RAM samples, and saves the run's engine log.
Stops the server it started. Never touches basalt_config.json.

    python bench/run_bench.py --config bench/configs/bench-a-200k.json \
        --name A-200k --target 200000 --fracs 0.25,0.5,0.75,0.9,0.995
"""
from __future__ import annotations

import argparse
import ctypes
import json
import random
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "bin" / "basalt.exe"
CACHE = Path.home() / ".cache" / "basalt"
STATE = ROOT / ".basalt-state"
PORT = 8080
BASE = f"http://127.0.0.1:{PORT}"
MAX_NEW = 128                # generated tokens per ladder request
PROMPT_SLACK = 64            # safety margin beyond max_new below the context limit
NEAR_TARGET = MAX_NEW + PROMPT_SLACK   # keep prompt <= target - this
RAM_FLOOR_MIB = 1536         # do not start a depth below this much free RAM
RAM_STOP_MIB = 1024          # stop the ladder if free RAM falls below this after a request

FILLER = """Measurement is the art of comparing one thing with another under conditions that are stated plainly. A clock, a ruler and a scale are useful only when the observer writes down what was done, in what order, and what changed between one trial and the next. When the conditions drift, the numbers drift with them, and a careful record is the only way to tell a real difference from an accident of the moment.

The northern shore of the bay is rocky and open to the wind. Fishing boats leave before dawn and return with the tide, and the harbour wall holds a light that turns through the night. In summer the water is grey and calm; in winter it throws spray over the wall and the gulls come inland to shelter. The road follows the coast for several miles before it turns toward the hills.

A workshop is a place where materials are cut, joined and finished in a fixed order. The bench is cleared before each job, the tools are returned to their places, and the measurements are taken twice when the fit matters. Dust is kept away from the assembly, the glue is left to cure for the stated time, and the finished piece is checked against the drawing before it leaves the room.
"""

TAIL = "The light on the harbour wall turned slowly through the dark, and the boats waited for the morning tide."
INSTRUCTION = "\n\nContinue this passage with three more sentences describing the harbour in winter."


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


def mem_status() -> dict:
    m = MEMORYSTATUSEX()
    m.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
        return {}
    return {"total_mib": m.ullTotalPhys // (1 << 20), "avail_mib": m.ullAvailPhys // (1 << 20),
            "load_pct": m.dwMemoryLoad}


def gpu_stats() -> dict:
    out = subprocess.run(
        ["nvidia-smi", "--query-gpu=index,memory.used,utilization.gpu", "--format=csv,noheader,nounits"],
        capture_output=True, text=True, timeout=20).stdout
    rows = {}
    for line in out.strip().splitlines():
        idx, used, util = [x.strip() for x in line.split(",")]
        rows[int(idx)] = {"used_mib": int(used), "util_pct": int(util)}
    return rows


def http_json(method: str, path: str, body=None, timeout: float = 60):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def token_count(text: str) -> int:
    return len(http_json("POST", "/tokenize", {"content": text})["tokens"])


def wait_ready(timeout: float = 1200.0) -> dict:
    deadline = time.time() + timeout
    last = None
    ever_open = False
    closed_since = None
    while time.time() < deadline:
        if not port_open():
            closed_since = closed_since or time.time()
            limit = 60 if ever_open else 180
            if time.time() - closed_since > limit:
                raise RuntimeError(f"server port closed for {limit}s - the server is not running")
        else:
            ever_open = True
            closed_since = None
            try:
                h = http_json("GET", "/health", timeout=5)
                last = h
                if h.get("loaded") is True and h.get("loading") is not True:
                    return h
            except Exception:
                pass
        time.sleep(2)
    raise TimeoutError(f"server not ready after {timeout}s (last /health: {last})")


def port_open(port: int | None = None) -> bool:
    port = PORT if port is None else port
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def port_owner(port: int | None = None):
    port = PORT if port is None else port
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             f"(Get-NetTCPConnection -LocalPort {port} -State Listen -ErrorAction SilentlyContinue "
             f"| Select-Object -First 1).OwningProcess"],
            capture_output=True, text=True, timeout=30).stdout.strip()
        return int(out) if out.isdigit() else None
    except Exception:
        return None


def stop_server() -> str:
    """Stop the running server: the launcher verb when this tree has it, else kill the port owner's tree."""
    if (ROOT / "serve" / "start.py").exists():
        try:
            subprocess.run([str(BIN), "stop"], cwd=ROOT, capture_output=True, text=True, timeout=180)
        except Exception:
            pass
        for _ in range(15):
            if not port_open():
                return "launcher stop"
            time.sleep(1)
    for _ in range(3):
        pid = port_owner()
        if not pid:
            break
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                       capture_output=True, text=True, timeout=60)
        for _ in range(15):
            if not port_open():
                return f"taskkill /PID {pid} /T /F"
            time.sleep(1)
    return "stopped" if not port_open() else "STILL RUNNING"


def engine_logs() -> dict:
    return {str(p): p.stat().st_size for p in CACHE.glob("*/engine.log")} if CACHE.exists() else {}


def log_delta(paths_before: dict, glob: Path) -> bytes:
    parts = []
    for p in glob:
        old = paths_before.get(str(p))
        size = p.stat().st_size
        if old is None:
            parts.append(f"===== {p} (new, {size} bytes) =====\n".encode())
            parts.append(p.read_bytes())
        elif size > old:
            with open(p, "rb") as f:
                f.seek(old)
                parts.append(f"===== {p} (grew {old} -> {size}) =====\n".encode())
                parts.append(f.read())
    return b"".join(parts) or b"(no new lines)\n"


class Sampler(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self._halt = threading.Event()
        self.samples: list[dict] = []

    def run(self):
        while not self._halt.is_set():
            try:
                gpu, ram = gpu_stats(), mem_status()
            except Exception:
                gpu, ram = {}, {}
            self.samples.append({"t": time.time(), "gpu": gpu, "ram": ram})
            self._halt.wait(1.0)

    def stop(self):
        self._halt.set()
        self.join(timeout=5)


def stream_completion(prompt: str, max_tokens: int, timeout: float) -> dict:
    body = {"prompt": prompt, "max_tokens": max_tokens, "temperature": 0, "stream": True}
    req = urllib.request.Request(BASE + "/v1/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    t0 = time.time()
    first = None
    usage = None
    finish = None
    text = []
    with urllib.request.urlopen(req, timeout=timeout) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data: "):
                continue
            payload = line[6:]
            if payload == "[DONE]":
                break
            obj = json.loads(payload)
            choice = (obj.get("choices") or [{}])[0]
            piece = choice.get("text") or ""
            if piece and first is None:
                first = time.time() - t0
            if piece:
                text.append(piece)
            if choice.get("finish_reason"):
                finish = choice["finish_reason"]
            if obj.get("usage"):
                usage = obj["usage"]
    return {"ttft_s": round(first, 3) if first is not None else None,
            "wall_s": round(time.time() - t0, 3), "usage": usage,
            "finish_reason": finish, "text": "".join(text)}


def build_prompt(depth: int, seed: int, log) -> tuple[str, int]:
    rnd = random.Random(seed)
    prefix = (f"Context ladder run {seed:08x}{rnd.getrandbits(32):08x}. "
              f"Unique marker {rnd.getrandbits(64):016x}. ")
    budget = depth - PROMPT_SLACK
    ti = token_count(INSTRUCTION)
    budget_body = budget - ti
    tp = token_count(prefix)
    tb = token_count(FILLER)
    k = max(0, (budget_body - tp) // tb)
    text = prefix + FILLER * k
    c = token_count(text)
    log(f"    prompt build: depth={depth} budget={budget} instruction={ti} prefix={tp} "
        f"block={tb} blocks={k} -> {c}")
    while c > budget_body and k > 0:
        k -= 1
        text = prefix + FILLER * k
        c = token_count(text)
        log(f"    prompt build: over budget, blocks={k} -> {c}")
    short = budget_body - c
    if short > 0:
        ts = token_count(TAIL + " ")
        m = short // ts
        if m > 0:
            cand = text + (TAIL + " ") * m
            c2 = token_count(cand)
            if c2 <= budget_body:
                text, c = cand, c2
                log(f"    prompt build: tail x{m} ({ts} tok each) -> {c}")
    text += INSTRUCTION
    c = token_count(text)
    log(f"    prompt build: with instruction -> {c} (budget {budget})")
    return text, c


def run(args) -> int:
    cfg = Path(args.config).resolve()
    name = args.name or cfg.stem
    out = ROOT / "bench" / "logs" / name
    out.mkdir(parents=True, exist_ok=True)
    target = args.target
    fracs = [float(x) for x in args.fracs.split(",") if x.strip()]
    depths = []
    for f in fracs:
        d = int(round(target * f))
        if d > target - NEAR_TARGET:
            d = target - NEAR_TARGET
        depths.append(d)

    if args.attach:
        snap_path = out / "logs-before.json"
        if snap_path.exists():
            snap = json.loads(snap_path.read_text())
            before_engine = snap.get("engine") or {}
            before_server = snap.get("server") or 0
        else:
            before_engine = engine_logs()
            before_server = (STATE / "server.log").stat().st_size if (STATE / "server.log").exists() else 0
            print(f"[{name}] no logs-before.json; log delta starts at attach")
        started = True
    else:
        if port_open():
            print(f"port {PORT} is already in use - refusing to start (stop the running server first)")
            return 2
        before_engine = engine_logs()
        before_server = (STATE / "server.log").stat().st_size if (STATE / "server.log").exists() else 0
        started = False
    results = {"config": str(cfg), "target": target, "depths": depths, "started_at": time.time(),
               "attach": bool(args.attach),
               "engine_logs_before": before_engine, "ladder": [], "status_after_load": None,
               "stopped": False}
    rpath = out / "results.json"

    def save():
        rpath.write_text(json.dumps(results, indent=1))

    try:
        if args.attach:
            print(f"[{name}] waiting for the attached server (target {target})")
            wait_ready()
            results["start_s"] = None
            results["start_rc"] = 0
        else:
            print(f"[{name}] starting {cfg.name} (target {target})")
            t0 = time.time()
            p = subprocess.run([str(BIN), "start", "--config", str(cfg)], cwd=ROOT,
                               capture_output=True, text=True, timeout=1800)
            started = True
            (out / "launcher-start.txt").write_text(p.stdout + p.stderr, encoding="utf-8", errors="replace")
            results["start_s"] = round(time.time() - t0, 1)
            results["start_rc"] = p.returncode
            save()
            if p.returncode != 0:
                print(p.stdout, p.stderr)
                print("start failed; see launcher-start.txt")
                return 1

        status = http_json("GET", "/v1/status")
        results["status_after_load"] = status
        ctx = status.get("cache_max_tokens")
        ceiling = (status.get("context") or {}).get("elastic_kv_ceiling")
        print(f"[{name}] loaded={status.get('loaded')} cache_max_tokens={ctx} elastic_ceiling={ceiling}")
        if status.get("loaded") is not True:
            print("server reports not loaded; stopping")
            return 1
        if ctx != target:
            print(f"server context {ctx} != requested {target}; stopping")
            return 1
        if ceiling is not None and ceiling < target:
            print(f"elastic KV ceiling {ceiling} < requested {target}; stopping")
            return 1

        for i, depth in enumerate(depths):
            mem = mem_status()
            results["ladder"].append({"depth": depth, "frac": fracs[i],
                                      "ram_before": mem, "ok": False})
            save()
            if mem.get("avail_mib", 0) < RAM_FLOOR_MIB:
                results["ladder"][-1]["error"] = f"free RAM {mem.get('avail_mib')} MiB below floor"
                print(f"[{name}] {depth}: {results['ladder'][-1]['error']}; stopping ladder")
                break
            print(f"[{name}] depth {depth} ({fracs[i]:.1%})")
            try:
                prompt, tokenized = build_prompt(depth, 0xC0FFEE + i * 7919 + target, print)
                row = results["ladder"][-1]
                row["tokenized"] = tokenized
                sampler = Sampler()
                sampler.start()
                try:
                    resp = stream_completion(prompt, MAX_NEW, timeout=args.timeout)
                finally:
                    sampler.stop()
                samples = sampler.samples
                g0 = [s["gpu"].get(0, {}).get("used_mib") for s in samples if s["gpu"].get(0)]
                g1 = [s["gpu"].get(1, {}).get("used_mib") for s in samples if s["gpu"].get(1)]
                u0 = [s["gpu"].get(0, {}).get("util_pct") for s in samples if s["gpu"].get(0)]
                ram = [s["ram"].get("avail_mib") for s in samples if s["ram"]]
                row.update({
                    "usage": resp["usage"], "finish_reason": resp["finish_reason"],
                    "ttft_s": resp["ttft_s"], "wall_s": resp["wall_s"],
                    "text_sample": resp["text"][:200],
                    "mem": {"gpu0_peak_mib": max(g0) if g0 else None,
                            "gpu1_peak_mib": max(g1) if g1 else None,
                            "gpu0_util_peak_pct": max(u0) if u0 else None,
                            "ram_avail_min_mib": min(ram) if ram else None,
                            "samples": len(samples)},
                })
                st = http_json("GET", "/v1/status")
                row["timings"] = st.get("last_timings")
                row["context_after"] = st.get("context")
                row["vram"] = st.get("vram")
                used = (resp["usage"] or {}).get("prompt_tokens")
                row["delta_vs_tokenized"] = (used - tokenized) if isinstance(used, int) else None
                t = row.get("timings") or {}
                if t:
                    row["effective_prefill_tps"] = t.get("prompt_per_second")
                    row["decode_tps"] = t.get("predicted_per_second")
                row["ok"] = bool(resp["usage"] and resp["usage"].get("completion_tokens"))
                if used is not None and used < tokenized - 8:
                    row["ok"] = False
                    row["error"] = f"processed {used} < tokenized {tokenized}: truncation"
                print(f"[{name}] {depth}: prompt={used} (tok {tokenized}) "
                      f"pp={row.get('effective_prefill_tps')} t/s ttft={resp['ttft_s']}s "
                      f"tg={row.get('decode_tps')} t/s gpu0={row['mem']['gpu0_peak_mib']} MiB "
                      f"ram_min={row['mem']['ram_avail_min_mib']} MiB")
                save()
                if not row["ok"]:
                    break
                if row["mem"]["ram_avail_min_mib"] is not None and row["mem"]["ram_avail_min_mib"] < RAM_STOP_MIB:
                    row["error"] = f"free RAM {row['mem']['ram_avail_min_mib']} MiB below stop floor"
                    print(f"[{name}] {row['error']}; stopping ladder")
                    break
            except Exception as e:
                results["ladder"][-1]["error"] = f"{type(e).__name__}: {e}"
                print(f"[{name}] depth {depth} failed: {results['ladder'][-1]['error']}")
                save()
                break

        try:
            with urllib.request.urlopen(BASE + "/metrics", timeout=30) as r:
                (out / "metrics.txt").write_bytes(r.read())
        except Exception as e:
            print(f"metrics fetch failed: {e}")
        return 0
    finally:
        if started:
            print(f"[{name}] stopping server")
            results["stop_method"] = stop_server()
            results["stopped"] = not port_open()
        time.sleep(1)
        (out / "engine.log").write_bytes(log_delta(before_engine, CACHE.glob("*/engine.log")))
        srv = STATE / "server.log"
        if srv.exists() and srv.stat().st_size > before_server:
            with open(srv, "rb") as f:
                f.seek(before_server)
                (out / "server.log").write_bytes(f.read())
        save()
        print(f"[{name}] artifacts in {out}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--name", default=None)
    ap.add_argument("--target", type=int, required=True)
    ap.add_argument("--fracs", default="0.25,0.5,0.75,0.9,0.999")
    ap.add_argument("--port", type=int, default=8080,
                    help="server port (use another port to isolate the ladder from other clients)")
    ap.add_argument("--timeout", type=float, default=1800.0)
    ap.add_argument("--attach", action="store_true",
                    help="the server is already running (started for this run); do not start it, stop it at the end")
    args = ap.parse_args()
    global PORT, BASE
    PORT = args.port
    BASE = f"http://127.0.0.1:{PORT}"
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
