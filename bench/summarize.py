#!/usr/bin/env python3
"""Markdown tables from bench/logs/<run>/results.json + engine.log.

    python bench/summarize.py A-200k B-300k C-350k D-400k [--out bench/tables/phase4.md]
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOGS = ROOT / "bench" / "logs"

RE_PROMPT = re.compile(
    r"basalt serve: prompt (\d+) tokens = (\d+) reused \+ (\d+) read in (\d+) ms "
    r"\(([\d.]+) tok/s\), (\d+) generated in (\d+) ms \(([\d.]+) tok/s\), "
    r"drafts accepted (\d+) of (\d+), (\d+) checkpoints")
RE_HIT = re.compile(r"basalt serve: decode expert cache hit rate: ([\d.]+)% \((\d+) hits / (\d+) lookups\)")
RE_LOAN = re.compile(r"async loan return: restored (\d+) slots")
RE_EKV = re.compile(r"basalt serve: elastic KV: (\d+) cells backed.* in ([\d.]+) ms")
RE_START_EKV = re.compile(r"basalt serve: elastic KV: about (\d+) cells fit.*? reaches the (\d+) slots a prompt chunk needs")
RE_CACHE = re.compile(r"basalt generate: expert cache (\d+) slots, ([\d.]+) GiB of VRAM")
RE_COMP = re.compile(r"allocating ([\d.]+) GiB page-locked cache complement")
RE_VRAMFREE = re.compile(r"basalt serve: (\d+) MiB of VRAM free with everything loaded")
RE_IMAGE = re.compile(r"image encoder staged: (\d+) MiB of weights in pinned memory")
RE_CTX = re.compile(r"basalt serve: elastic KV: about (\d+) cells fit")


def parse_engine(path: Path) -> dict:
    info = {"events": [], "prep_ms": [], "hits": [], "loans": [], "start_ekv": None}
    if not path.exists():
        return info
    for line in path.read_text(errors="replace").splitlines():
        if m := RE_CTX.search(line):
            info.setdefault("ekv_fit", []).append(int(m.group(1)))
        if m := RE_PROMPT.search(line):
            info["events"].append({"prompt": int(m.group(1)), "read_ms": int(m.group(4)),
                                   "read_tps": float(m.group(5)), "gen_n": int(m.group(6)),
                                   "gen_ms": int(m.group(7)), "gen_tps": float(m.group(8)),
                                   "draft_acc": int(m.group(9)), "draft_n": int(m.group(10))})
        elif m := RE_HIT.search(line):
            info["hits"].append({"pct": float(m.group(1)), "hits": int(m.group(2)), "lookups": int(m.group(3))})
        elif m := RE_LOAN.search(line):
            info["loans"].append(int(m.group(1)))
        elif m := RE_EKV.search(line):
            info["prep_ms"].append(float(m.group(2)))
        elif m := RE_START_EKV.search(line):
            info["start_ekv"] = (int(m.group(1)), int(m.group(2)))
        elif m := RE_CACHE.search(line):
            info["cache_slots"], info["cache_gib"] = int(m.group(1)), float(m.group(2))
        elif m := RE_COMP.search(line):
            info["complement_gib"] = float(m.group(1))
        elif m := RE_VRAMFREE.search(line):
            info["vram_free_mib"] = int(m.group(1))
        elif m := RE_IMAGE.search(line):
            info["image_pinned_mib"] = int(m.group(1))
    return info


def load_run(name: str) -> tuple[dict, dict]:
    d = json.loads((LOGS / name / "results.json").read_text())
    return d, parse_engine(LOGS / name / "engine.log")


def ladder_table(name: str) -> tuple[list[str], dict]:
    d, eng = load_run(name)
    ev = eng["events"]
    hits = eng["hits"]
    status = d.get("status_after_load") or {}
    lines = []
    lines.append(f"### {name} (config `{Path(d['config']).name}`, target {d['target']:,})")
    lines.append("")
    lines.append(f"- loaded: `cache_max_tokens={status.get('cache_max_tokens')}`, "
                 f"`context={status.get('context')}`")
    if eng.get("cache_slots"):
        lines.append(f"- startup: expert cache **{eng['cache_slots']:,} slots** ({eng['cache_gib']} GiB VRAM); "
                     f"page-locked complement {eng.get('complement_gib', '?')} GiB; "
                     f"image encoder {eng.get('image_pinned_mib', '?')} MiB pinned RAM; "
                     f"{eng.get('vram_free_mib', '?')} MiB VRAM free after load; "
                     f"elastic KV fits {eng.get('start_ekv', ('?', '?'))[0]} cells "
                     f"(prompt chunk floor {eng.get('start_ekv', ('?', '?'))[1]} slots)")
    lines.append("")
    lines.append("| frac | depth | actual prompt tok | completion tok | prefill tok/s | prefill ms | TTFT s | gen tok/s | gen ms | drafts acc/drafted | decode cache hit | overhead vs prefill ms | GPU0 peak MiB | GPU1 peak MiB | free RAM min MiB |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for i, r in enumerate(d["ladder"]):
        t = r.get("timings") or {}
        e = ev[i] if i < len(ev) else {}
        hit = hits[i]["pct"] if i < len(hits) else None
        used = (r.get("usage") or {})
        overhead = None
        if r.get("ttft_s") is not None and t.get("prompt_ms") is not None:
            overhead = round(r["ttft_s"] * 1000 - t["prompt_ms"])
        lines.append("| {:.1%} | {} | {} | {} | {} | {} | {} | {} | {} | {}/{} | {} | {} | {} | {} | {} |".format(
            r.get("frac", 0), r["depth"], used.get("prompt_tokens"), used.get("completion_tokens"),
            t.get("prompt_per_second"), t.get("prompt_ms"), r.get("ttft_s"), t.get("predicted_per_second"),
            t.get("predicted_ms"), e.get("draft_acc", t.get("draft_n_accepted")), e.get("draft_n", t.get("draft_n")),
            (f"{hit:.1f}%" if hit is not None else "n/a"), overhead,
            r["mem"]["gpu0_peak_mib"], r["mem"]["gpu1_peak_mib"], r["mem"]["ram_avail_min_mib"]))
    lines.append("")
    return lines, {"name": name, "target": d["target"], "eng": eng, "d": d}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    out = []
    for name in args.runs:
        lines, _ = ladder_table(name)
        out.extend(lines)
    text = "\n".join(out)
    print(text)
    if args.out:
        p = ROOT / args.out
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
