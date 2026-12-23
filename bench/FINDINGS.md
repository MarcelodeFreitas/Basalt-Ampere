# Qwen4-35B-A3B on dual RTX 3090 (sm_86): context, speed and tuning findings

Status: **in progress** (last updated 2026-12-18; Phase 4, Phase 5 tested set, peer test and
single-GPU1 tests complete including GPU1 fully free with monitors moved to GPU0; split-mode
test pending)
Keep this file up to date so the work can resume after a stop. Raw data lives in `bench/logs/<run>/`
(`results.json`, `engine.log`, `serve.out`, `metrics.txt`, `logs-before.json`).

## Objective

Benchmark `Qwen4-35B-A3B` on this machine at four configured context targets
(A = 200,000, B = 300,000, C = 350,000, D = 400,000), establish which genuinely work with
near-target prompts (not just server accept), record prefill/TTFT/decode/VRAM/RAM/stability per
depth, then optimise (Phase 5) and test dual-GPU (Phase 6), and deliver per-target configs plus a
recommended everyday config and a winner config for 1 GPU and for 2 GPUs.

## Environment (captured in `bench/logs/hardware.txt`)

- Repo: `Basalt-Ampere`, original branch `ampere-sm86` @ `a9e0d930a` (the launcher PR branch
  `launcher` @ `15cb65ff9` is left aside; PR #21 stays open independently).
- Build: Release, `CMAKE_CUDA_ARCHITECTURES=86` (CUDA 13.5), genuine sm_86 Ampere fork.
- GPU: 2× NVIDIA RTX 3090 24 GiB, driver 617.14, CUDA UMD 13.4. GPU0 `0000:04:00.0` reports
  PCIe gen3 x16 max but runs at **gen3 x4** (peer `gpu.csv`; PCIe probe 2.9 GB/s host→device under
  CUDA load), free (used as main for the GPU0 baselines). GPU1 `0000:2B:00.0` is chipset PCIe
  gen4-capable x16 (gen1 x16 idle, **gen4 x16** under load; PCIe probe **26.1 GB/s**), drives the
  desktop (~1.4–1.5 GiB used). Topology PXB, no NVLink. The x16 vs x4 link is the key GPU selection
  difference for this model.
- CPU: AMD Ryzen 9 5950X (16c/32t), **no AVX-512** (engine warns; AVX-2 kernels used).
- RAM: 64 GiB DDR4-3200 (2×32 GiB), Windows 11 Pro 10.0.26300, C: ~2.3 TB free.
- **Pack under test:** `models/Qwen4-35B-A3B-UD-Q4_K_XL.basalt` (Unsloth UD-Q4_K_XL, 38,321,084,122
  bytes). It contains the **dflash2** drafter and **no dmtp or MTP** sections (both were refused at
  start, E2/E2b). This is **not** the Unsloth
  `Q6_K_XL` of the user's other-stack numbers and **not** the NVFP4/MXFP8 packs named in the docs.
  All numbers below are for this Q4_K_XL pack.
- Working config `basalt_config.json` is untouched (400K, int8, dflash2, spec 8, vision dynamic,
  ple-io ram, resident-experts true, all 2 GPUs visible but default gpu 0). Backup:
  `bench/backup/basalt_config.working-400k-2026-12-18.json`.

## How to resume / run a test

The original branch has **no** `basalt status` / `basalt stop` verbs (they fall through to `serve`
and fail with `No module named serve.start`); stop servers by killing the port-8080 owner.
In this harness, detached servers spawned by a shell call die when the call ends, so start the
server in a **persistent background shell** and attach the runner:

1. Snapshot log sizes: `.venv\Scripts\python.exe bench\snapshot_logs.py bench\logs\<name>`
2. Background shell: `cmd /c "bin\basalt.exe serve --config bench\configs\<cfg>.json > bench\logs\<name>\serve.out 2>&1"`
   (with `background: true`).
3. Ladder: `.venv\Scripts\python.exe -u bench/run_bench.py --config bench\configs\<cfg>.json --name <name> --target <N> --fracs 0.25,0.5,0.75,0.9,0.999 --attach`
   The runner waits for `/health` `loaded=true`, checks `cache_max_tokens == target` and
   `elastic_kv_ceiling >= target`, runs the depth ladder, samples `nvidia-smi` + free RAM every 1 s,
   records `/v1/status.last_timings` and usage, then stops the server (`taskkill /T /F` on the port
   owner) and saves the engine-log delta.
4. Check port is free before starting: `Get-NetTCPConnection -LocalPort 8080 -State Listen`.
5. Rebuild tables: `.venv\Scripts\python.exe bench\summarize.py <run> [...]`.
6. Old `A-200k-v1` used 64 output tokens and the old tail prompt — **not comparable** to the runs
   below (kept only for provenance).

### Runner details (`bench/run_bench.py`)

- Prompt: unique random prefix + repeated 243-token prose `FILLER` + neutral `TAIL` sentence +
  `INSTRUCTION` ("Continue this passage with three more sentences describing the harbour in
  winter."); token count built to a budget with `/tokenize`; `max_tokens=128`, `temperature=0`,
  streamed; depth capped at `target - 192` (128 output + 64 safety).
- Records per depth: `usage.prompt_tokens` vs tokenized count (delta), `finish_reason`,
  `/v1/status.last_timings`, client TTFT, wall, GPU0/GPU1 peak used MiB, GPU0 util peak, minimum free
  RAM, optional `context_after`, `vram`.
- Safety stops: refuses a depth if free RAM < 1,536 MiB before it; stops ladder if free RAM <
  1,024 MiB after a request or on truncation/error. No server was killed by the safety stop so far.

## Phase 2 — benchmark configs

`bench/configs/bench-{a-200k,b-300k,c-350k,d-400k}.json` differ only in `max-context` (200000,
300000, 350000, 400000). All pin:

```json
"gpu": "0", "kv": "int8", "drafter": "dflash2", "spec": 8, "max-running": 1,
"vision": "dynamic", "ple-io": "ram"
"engine": { "resident-experts": true }
"server": { "port": 8080, "totals-file": "none" }
```

## Phase 3/4 — single-GPU context ladder results

All four targets load cleanly (`cache_max_tokens == target`, `elastic_kv_ceiling == target`) and
process every depth with **no truncation** (`usage.prompt_tokens == tokenized` at every row;
completion 128/128 tokens in every row of the new series). No memory errors, no OOM; GPU0 peak
stayed ≈23.5 GiB (of 24 GiB) at all depths/targets; free RAM stayed above ~5 GiB in the worst case
(3.5–4 GiB expected cost of the parked conversation cache at the top depths).

Startup per target (single GPU, `auto` expert cache, `resident-experts true`, `ple-io ram`):
- 200K: expert cache 10,154 slots (19.75 GiB), page-locked complement 17.64 GiB, 696 MiB VRAM
  free after load, elastic KV fits 200,000 cells (prompt-chunk floor 328 slots).
- 300K: expert cache 10,153 slots, complement 18.77 GiB, 632 MiB VRAM free, elastic KV 300,000
  cells (floor 341 slots).
- 350K: expert cache 10,151 slots, complement 19.34 GiB, 696 MiB VRAM free, elastic KV 350,000
  cells (floor 347 slots).
- 400K: expert cache 10,151 slots, complement 19.90 GiB, 696 MiB VRAM free, elastic KV 400,000
  cells (floor 354 slots).

Load takes ~40–45 s (model 35.6 GB total: ~33.2 GiB weights, n-gram table 10.73 GiB in large pages,
image encoder 864 MiB pinned RAM, 9 checkpoints 632 MiB pinned).

### Phase 4 tables (generated by `bench/summarize.py`; raw in `bench/tables/phase4.md`)

Note on columns:
- `TTFT s` = client time to first streamed token. `overhead vs prefill ms` = `TTFT*1000 - prompt_ms`;
  for deep requests it is ~2.1–3.6 s (elastic-KV backing + restoring the expert-cache slots the
  prompt chunk borrowed via `async loan return`), while at the first request after start it is
  ~0.2–0.3 s.
- `gen tok/s` / `gen ms` are the engine's `/v1/status.last_timings` numbers.
- `decode cache hit` = engine-log `decode expert cache hit rate` for the 128-token decode.
- `free RAM min MiB` = lowest `ullAvailPhys` sampled during the request (system-wide).

#### A-200k (target 200,000) — PASS at all depths, near-target 199,720 tok (99.86%)

| frac | depth | actual prompt tok | completion tok | prefill tok/s | prefill ms | TTFT s | gen tok/s | gen ms | drafts acc/drafted | decode cache hit | overhead vs prefill ms | GPU0 peak MiB | GPU1 peak MiB | free RAM min MiB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 25.0% | 50000 | 49929 | 128 | 7111.2 | 7021.2 | 7.253 | 134.0 | 955.3 | 112/112 | 79.1% | 232 | 23694 | 1599 | 10675 |
| 50.0% | 100000 | 99921 | 128 | 6033.9 | 16559.9 | 19.992 | 138.5 | 924.0 | 116/116 | 81.9% | 3432 | 23514 | 1622 | 9935 |
| 75.0% | 150000 | 149910 | 128 | 6041.6 | 24813.1 | 27.449 | 129.4 | 988.9 | 112/112 | 80.2% | 2636 | 23514 | 1775 | 9114 |
| 90.0% | 180000 | 179914 | 128 | 5878.4 | 30606.0 | 33.254 | 71.3 | 1795.7 | 106/123 | 70.1% | 2648 | 23482 | 1705 | 8096 |
| 99.9% | 199800 | 199720 | 128 | 5788.3 | 34504.3 | 37.073 | 72.8 | 1757.5 | 112/121 | 59.4% | 2569 | 23514 | 1703 | 7200 |

#### B-300k (target 300,000) — PASS at all depths, near-target 299,618 tok (99.87%)

| frac | depth | actual prompt tok | completion tok | prefill tok/s | prefill ms | TTFT s | gen tok/s | gen ms | drafts acc/drafted | decode cache hit | overhead vs prefill ms | GPU0 peak MiB | GPU1 peak MiB | free RAM min MiB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 25.0% | 75000 | 74916 | 128 | 5380.4 | 13923.9 | 14.151 | 87.7 | 1459.7 | 111/111 | 70.3% | 227 | 23514 | 1552 | 9105 |
| 50.0% | 150000 | 149907 | 128 | 6026.8 | 24873.4 | 28.517 | 127.8 | 1001.5 | 112/112 | 80.0% | 3644 | 23514 | 1598 | 8229 |
| 75.0% | 225000 | 224930 | 128 | 5889.7 | 38190.4 | 40.784 | 83.1 | 1540.1 | 112/119 | 72.7% | 2594 | 23514 | 1829 | 6716 |
| 90.0% | 270000 | 269910 | 128 | 5742.4 | 47003.1 | 49.57 | 75.4 | 1698.2 | 112/112 | 47.3% | 2567 | 23514 | 1778 | 6887 |
| 99.9% | 299700 | 299618 | 128 | 5755.6 | 52056.6 | 55.436 | 73.4 | 1744.7 | 113/119 | 62.5% | 3379 | 23514 | 1711 | 6361 |

#### C-350k (target 350,000) — PASS at all depths, near-target 349,569 tok (99.88%)

| frac | depth | actual prompt tok | completion tok | prefill tok/s | prefill ms | TTFT s | gen tok/s | gen ms | drafts acc/drafted | decode cache hit | overhead vs prefill ms | GPU0 peak MiB | GPU1 peak MiB | free RAM min MiB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 25.0% | 87500 | 87416 | 128 | 6188.7 | 14125.1 | 14.385 | 131.5 | 973.3 | 116/119 | 87.0% | 260 | 23514 | 1684 | 10250 |
| 50.0% | 175000 | 174918 | 128 | 5927.4 | 29510.0 | 31.593 | 103.8 | 1233.7 | 112/112 | 74.3% | 2083 | 23514 | 1742 | 9022 |
| 75.0% | 262500 | 262416 | 128 | 5797.1 | 45266.5 | 48.416 | 77.2 | 1657.1 | 112/112 | 51.6% | 3150 | 23514 | 1775 | 7221 |
| 90.0% | 315000 | 314925 | 128 | 5749.4 | 54775.2 | 57.9 | 77.9 | 1643.4 | 112/112 | 54.5% | 3125 | 23514 | 1750 | 5713 |
| 99.9% | 349650 | 349569 | 128 | 5725.6 | 61053.8 | 63.959 | 69.4 | 1844.4 | 114/126 | 60.0% | 2905 | 23514 | 1716 | 5021 |

#### D-400k (target 400,000) — PASS at all depths, near-target 399,511 tok (99.88%)

| frac | depth | actual prompt tok | completion tok | prefill tok/s | prefill ms | TTFT s | gen tok/s | gen ms | drafts acc/drafted | decode cache hit | overhead vs prefill ms | GPU0 peak MiB | GPU1 peak MiB | free RAM min MiB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 25.0% | 100000 | 99924 | 128 | 6074.7 | 16449.1 | 16.743 | 120.0 | 1067.1 | 109/114 | 85.4% | 294 | 23578 | 1699 | 9836 |
| 50.0% | 200000 | 199922 | 128 | 5839.3 | 34237.2 | 36.63 | 74.6 | 1716.6 | 116/119 | 64.0% | 2393 | 23514 | 1686 | 8182 |
| 75.0% | 300000 | 299914 | 128 | 5812.9 | 51594.5 | 55.057 | 76.8 | 1666.5 | 110/110 | 57.4% | 3462 | 23514 | 1684 | 7062 |
| 90.0% | 360000 | 359925 | 128 | 5720.1 | 62922.7 | 65.35 | 77.5 | 1651.3 | 112/112 | 55.1% | 2427 | 23514 | 1631 | 5877 |
| 99.9% | 399600 | 399511 | 128 | 5677.2 | 70371.6 | 72.992 | 73.3 | 1747.4 | 113/119 | 58.3% | 2620 | 23514 | 1514 | 6666 |

### What the Phase 4 numbers say

1. **All four targets work**, including 400K with a 399,511-token prompt (total 399,639 incl. 128
   generated, under the 400,000 ceiling). No silent truncation, no error, no unsafe memory pressure
   (min free RAM ~5.0 GiB at 350K, ~6.7 GiB at 400K; GPU0 always ~23.5 GiB peak). The 400K config
   covers the 200K/300K/350K cases identically: because elastic KV only takes VRAM as a prompt needs
   it, D-400k at 199,922 tok ≈ A-200k at 199,720 tok (74.6 vs 72.8 tok/s decode; 5,839 vs 5,788
   tok/s prefill).
2. **Prefill** is stable: 7.1K tok/s at 50K, ~6.0–6.1K at 100–150K, ~5.7–5.9K from 180K to 400K
   (slight decline with length). Pure prompt-read time at ~400K is ~70.4 s.
3. **Decode speed falls with context length** roughly in step with the decode expert-cache hit rate:
   130–138 tok/s at 50–150K (hit 79–82%) vs ~69–78 tok/s from ~180K up (hit 47–70%) on single GPU.
   This is an expert-cache capacity effect: elastic KV takes VRAM from the expert cache as the
   session grows (expert cache drops from 10,151 slots at load to ~7,780 at 400K), so fewer experts
   are computed on the GPU and more are read from the RAM tier during decode. The benchmark's 128
   greedy tokens after a repetitive prompt show very high dflash2 draft acceptance (106–116 of
   112–123), so decode here is close to the drafter's best case; real prose acceptance will be
   lower. (User's separate reference: 160–200 tok/s at ~200K single GPU, other stack 100–130 tok/s
   at ~361K Q6_K_XL dual GPU — not directly comparable to this pack/prompt.)
4. **Request overhead**: after a long prompt borrows 5,000–7,400 expert-cache slots as prefill
   buffers, restoring them plus elastic-KV growth takes ~2.1–3.6 s per deep request outside the
   prompt read (shown as `overhead vs prefill ms`; also why TTFT at 100K in A was 20.0 s for a
   16.6 s read). At the first request after start it is only ~0.2 s. This is the main fixed cost
   Phase 5 should attack (e.g. `kv-resident`, KV formats, cache sizing).
5. **RAM**: ~10.7 GiB free during the 50K request, ~5–7 GiB free at the top depths; the parked
   conversation cache grows with context (691 MiB at 50K → 1.26 GiB at 100K → 2.16 GiB at 180K →
   ~4.2 GiB at 360K, engine log `conversation cache: ... went to RAM`). System stayed far from the
   1 GiB stop floor.

## Phase 5 — optimisation experiments (tested set complete)

All experiments ran single-GPU0 at the same 400K target and ladder as Phase 4; configs are
`bench/configs/exp-*.json`, raw tables `bench/tables/phase5.md`.

### E1 — `kv: nvfp4` (`E1-kv-nvfp4`, config `exp-e1-kv-nvfp4.json`)
- Startup: expert cache 10,160 slots (19.76 GiB); elastic KV 2.69 GiB (last 1,377 slots) vs
  4.46 GiB/2,281 slots for int8; KV cell 101,838,336 B log line vs 120,712,704 B int8.
- Results: prefill 5,568–5,868 tok/s (slightly below int8's 5,677–6,124), decode 73–84 tok/s
  (the 100K row was an outlier at 33.4 tok/s), decode hit 49.2–84.2%. The saved KV VRAM did not
  translate into a speed win. Quality for NVFP4 KV is explicitly "not measured on this model"
  in the docs; not recommended as default.

### E2 / E2b — alternate drafters (`E2-dmtp`, `E2b-mtp`)
- `drafter: dmtp` fails at start: `...basalt has no dmtp section`.
- `drafter: mtp` fails at start: `...basalt has no MTP drafter`.
- This pack only has `dflash2`; alternate-drafter comparison is impossible without another pack.

### E3 — `ple-io: direct` vs `ram` (`E3-ple-direct`, config `exp-e3-ple-direct.json`)
- Startup no longer places the 10.73 GiB n-gram table in RAM (only ram 0.4 GiB; experts still
  have the 19.90 GiB page-locked complement because `resident-experts: true`).
- Free RAM minimum improves by ~10.5 GiB across the ladder: 22.7 / 21.1 / 20.2 / 18.7 / 17.2 GiB
  at 100K/200K/300K/360K/400K vs 9.8 / 8.2 / 7.1 / 5.9 / 6.7 GiB for D-400k (`ram`).
- Speed is equal or slightly better than int8+ram at every depth:
  prefill 6,124 / 5,862 / 5,835 / 5,743 / 5,695 tok/s (D-400k: 6,075 / 5,839 / 5,813 / 5,720 / 5,677);
  decode 121.5 / 74.9 / 77.9 / 78.1 / 74.1 tok/s (D-400k: 120.0 / 74.6 / 76.8 / 77.5 / 73.3).
  **`ple-io: direct` is the better default on this SSD machine** (keeps `ram` only for a
  rotational disk per docs).
- Link note: GPU0's PCIe probe was 2.9 GB/s → `pcie_frac` 0.08, adaptive tier capped at 8
  swaps/round and prompt chunks streaming every expert only from 16,384 tokens on. GPU1's link
  probe is 26.1 GB/s → `pcie_frac` 0.55, 50 swaps/round, streaming from 4,096 tokens on; this
  explains most of the GPU1 gains below.

### E4 — `kv: k8v4` (`E4-k8v4`, config `exp-e4-kv-k8v4.json`, still used `ple-io: ram`)
- Startup: expert cache 10,157 slots; elastic KV 3.58 GiB (last 1,829 slots), 816 B/cell.
- Prefill is slower: 4,232 / 4,397 / 4,581 / 4,582 / 4,590 tok/s (~20–25% below int8), and the
  request overhead after prefill is much smaller (~100–260 ms vs 2.4–3.4 s for int8).
- Decode reported 301 / 283 / 291 / 286 / 285 tok/s with 99.4–99.9% decode cache hit.
- **Suspicious result — do not present as a validated win yet.** Even after elastic KV reduces the
  expert cache to 8,288 slots at 400K, the reported hit is 99.5%; the same prompt on int8 at
  7,780 slots reports 58.3%. Lookup counts also differ (39,360 at 100K vs 43,520 interleaved
  int8), and `k8v4` is documented as "accepted ... not measured on this model". The 285 tok/s
  may be real on this prompt, but it needs a quality/cache-accounting check against int8 before
  being recommended.

### Still untested in Phase 5
`kv-resident`, `spec` 4/16 vs 8, `spec: 0`, and expert-cache/vram-reserve knobs. The Phase 6 split
test is still open; these lower-priority knobs can wait until after split and the final deliverable
comparison.

## Phase 6 — dual GPU

### Source/build check (`ampere-sm86`, CUDA 13.5, Release, `CMAKE_CUDA_ARCHITECTURES=86`)
- `PEER_AMPERE`/`PEER_ADA` are OFF; peer sm_86 kernels are still compiled and linked because the
  build's main arch is sm_86 (`cuda_cc_is_ours(8,6)`), and `dec_moe_peer_q0_m0.cu` …
  `q1_m1.cu` / `dm_peer_kernel` symbols are present.
- `basalt --gpu-plan --gpu 0,1 --gpu-mode peer --model ...` accepts the pair: both cards are
  RTX 3090 sm_86, `"mode":"peer"`, `"error":""`.
- Split mode with `dflash2` is refused in `src/models/qwen4exp/load/qfn_run.cpp` (~lines 80–89);
  the pack has no MTP drafter, so split tests need `spec: 0`/no drafter (pending).

### Peer 300K test (`PEER-300k`, config `peer-300k-int8.json`)
- Config: `gpu: "0,1"`, `gpu-mode: "peer"`, `kv: "int8"`, `ple-io: "ram"`, `max-context: 300000`,
  dflash2 spec 8, vision dynamic, resident-experts true. Server loaded
  `cache_max_tokens=300000`, `elastic_kv_ceiling=300000`.
- Startup placement: `gpus: peer; RTX 3090 main share 0.50; RTX 3090 peer share 0.50 (bandwidth)`;
  CUDA0 expert cache 10,153 slots (19.75 GiB), GPU1 `peer GPU 1: 87 experts, 0.17 GiB` (all
  10,240 experts total on the two GPUs); `prompt split: off (CUDA1's weights: no memory)`.
- Results (`bench/tables/peer-300k.md`):
  prefill 3,666 / 4,672 / 4,738 / 4,652 / 4,677 tok/s; TTFT 20.7 / 32.4 / 47.7 / 58.2 / 64.3 s;
  decode 227.3 / 197.1 / 216.9 / 232.6 / 218.0 tok/s; hit 99.9 / 99.9 / 99.8 / 99.7 / 99.7%;
  free RAM min 12.5 / 11.7 / 10.7 / 10.0 / 8.9 GiB. Outputs for the 128 greedy tokens matched the
  single-GPU B-300k runs.
- GPU sampler (`gpu.csv`, 738 samples): GPU0 util median 98%, max 100%, power max 280 W, link
  gen3 x4 (link limited by the slot). GPU1 util median 22% (desktop idle noise), only 6/738
  samples ≥50%, power max 132 W, memory 1,458–2,359 MiB (baseline desktop ~1.48 GiB), link
  gen1/gen2/gen4 x16. **GPU1's ~22 GiB free VRAM was effectively unused.**
- Why: `src/models/qwen4exp/load/cache_size.cpp` + `src/core/expert_tier.cpp` fill CUDA0's cache
  first (`main_homes_` = 10,153 slots); the peer only gets experts `outside_` that don't fit
  CUDA0 (87, 0.17 GiB). `peer_hot_share_order` (only with explicit `gpu-share`) reorders which
  excluded pairs go to the peer, but does not increase the peer's slot count. Prompt-split stages
  borrow slots from the peer tier in `prompt_split.cpp` (`k < pc.slots()/2`); the 87-slot peer
  cache cannot hold a stage weight image, hence `CUDA1's weights: no memory`. Peer tier size is
  tied to expert placement, not free VRAM.
- Interpretation: peer prefill is ~20–27% **slower** than single-GPU B-300k (e.g. 4,677 vs
  5,756 tok/s at 300K) while reported decode is ~2–3× faster (218 vs 73 tok/s) with 99.7% hit vs
  62.5% on one card. The decode/hit difference is suspicious (all 10,240 experts resident across
  two GPUs, and a 99.7% hit where one card at 8,300 slots gets 62%; GPU1 only has 87 experts),
  so treat peer as **not yet a proven speedup** until the cache-hit accounting and real GPU1 work
  are explained. With Qwen4's peer implementation, GPU0 still runs all layers and only ~0.2 GiB
  sits on GPU1, so the second card is mostly idle.

### GPU1-only test (`GPU1-400k-int8`, repeat `GPU1-400k-repeat`)

Config `bench/configs/gpu1-400k-int8-direct.json` (same as E3 but `gpu: "1"`; root-ready copy
`qwen4-gpu1-400k.json` with the `models/...` path). Full 400K ladder plus a fresh two-depth
repeat (200K, 400K at fresh prompt seeds); raw tables `bench/tables/gpu1-400k-int8.md` and
`bench/tables/gpu1-400k-repeat.md`.

- Selection/startup: `gpus: RTX 3090 (nvidia-smi 1)`, server `vision=gpu1`; `auto
  ram-experts=22.2GB`, placed `cuda1 20.5 GiB` + `ram 1.9 GiB`. Expert cache **9,418 slots**
  (18.31 GiB; repeat 9,412), page-locked complement 20.31 GiB, 711 MiB VRAM free after load
  (repeat 765 MiB); elastic KV fits 400,000 cells (prompt-chunk floor 358 slots). Engine-local
  logs still call the single device CUDA0/GPU 0; `serve.out`'s `cuda1` is the real GPU1. GPU0
  stayed idle (0 MiB used).
- The x16 link changes the engine's own tuning automatically: PCIe probe **26.1–26.2 GB/s**
  host→device → `pcie_frac 0.55`, adaptive tier up to **50 swaps/round**, prompt chunks stream
  every expert from **4,096 tokens** on. (GPU0: 2.9 GB/s, `pcie_frac 0.08`, 8 swaps/round,
  streaming from 16,384 tokens.)
- Full ladder (all **PASS**, no truncation, completion 128/128 at every row; near-target
  399,511 prompt + 128 = 399,639 tokens, finish `length`):
  prefill 6,980 / 6,635 / 6,275 / 6,150 / 6,061 tok/s; TTFT 14.5 / 30.3 / 48.0 / 58.7 / 66.1 s;
  decode 111.5 / 152.9 / 170.8 / 159.5 / 160.6 tok/s; decode cache hit 95.6 / 82.6 / 87.0 /
  85.9 / 85.5%; drafts 66/106, 116/119, 110/110, 112/112, 112/112; overhead vs prefill
  224 / 200 / 222 / 172 / 145 ms; free RAM min 22.1 / 20.6 / 19.9 / 18.4 / 17.4 GiB; GPU1 peak
  23,581 / 23,513 / 23,711 / 23,485 / 23,524 MiB.
- Repeat (200K / 400K, new prompt seeds): prefill 6,842 (+3.1%) / 6,125 (+1.1%) tok/s; decode
  138.7 (−9.3%) / 156.6 (−2.5%) tok/s; hit 83.4% / 84.1%; RAM min 22.5 / 20.5 GiB; all PASS.
  Run-to-run spread is ≤3% prefill and ≤9% decode (draft window lengths vary with the greedy
  continuation).
- **Why GPU1 beats GPU0** (E3): prefill +6–18% at every depth; decode at 200K–400K is
  **152.9–170.8 vs 74.9–77.9 tok/s (~2×)**; decode hit is 82.6–87.0% vs 57.4–64.0% despite
  ~730 fewer slots (50 swaps/round adapts the profile cache to the request much faster than
  8/round); deep-request overhead drops from 2.4–3.4 s to ~0.15–0.22 s (elastic-KV backing
  114–149 ms vs 2.3–3.3 s on GPU0). At 100K GPU1 decode was lower (111.5 vs 121.5 tok/s)
  because that prompt's greedy continuation had only 62% draft acceptance (66/106), not a
  cache or memory failure.
- Caveat: GPU1 is the display card (~1.45 GiB desktop VRAM used; only ~0.7 GiB headroom after
  load). Closing hardware-accelerated browsers/overlays is advisable; normal desktop drift was
  harmless across these 7 requests. Greedy continuations can differ between runs/backends on
  this synthetic repetitive prompt (GPU1 100K began with a stray control token, GPU0 100K was
  fluent); 128/128 tokens were still generated cleanly. No real-prose quality regression test
  was run.
- **Recommendation for this machine (single GPU): run on GPU1** with
  `bench/configs/gpu1-400k-int8-direct.json` / root `qwen4-gpu1-400k.json`:
  `gpu: "1"`, `kv: "int8"`, `ple-io: "direct"`, `drafter: "dflash2"`, `spec: 8`,
  `max-context: 400000`, `max-running: 1`, `vision: "dynamic"`, `resident-experts: true`.
  It covers 200K–400K via elastic KV and is the fastest verified single-GPU setup on this box
  purely because GPU1 has the x16 slot (26 GB/s vs 2.9 GB/s). If GPU1's display apps need the
  VRAM, fall back to GPU0 with E3.

### GPU1 with display moved to GPU0 (GPU1 fully free) — `GPU1-400k-free`

After moving monitors to GPU0 and rebooting, GPU1 idle is 0 MiB used (GPU0 carries 1.2–2.0 GiB
display/compositor), and the identical config was rerun as a clean 400K ladder on port 8091
(config `bench/configs/gpu1-400k-int8-direct-8091.json`; raw table
`bench/tables/gpu1-400k-free.md`). Port 8091 is used because the first post-reboot attempt on
8080 was invalidated by concurrent Brave/OpenCode clients sending image/chat requests to the
shared benchmark server (archived in `bench/logs/GPU1-400k-free-contaminated/`); added `--port`
to `bench/run_bench.py` to isolate runs.

- Startup: `auto ram-experts=22.4GB`, placed `cuda1 21.8 GiB` + `ram 0.6 GiB` (was 20.5 + 1.9
  with display on GPU1); expert cache **10,042 slots** (19.53 GiB, +624 slots vs 9,418),
  page-locked complement 20.31 GiB, 693 MiB VRAM free after load; elastic KV fits 400,000
  cells (prompt-chunk floor 355 slots). Experts live 19.5 GiB VRAM (98%, was 92%).
- Ladder (all **PASS**, 128/128 completion at every row, near-target 399,511 prompt + 128 =
  399,639 tokens, finish `length`): prefill **7,388 / 7,026 / 6,681 / 6,524 / 6,413 tok/s**;
  TTFT 13.7 / 28.6 / 45.1 / 55.3 / 62.5 s; decode **222.7 / 175.2 / 173.7 / 163.7 / 163.7
  tok/s**; decode cache hit 95.2 / 84.7 / 82.4 / 83.0 / 84.9%; drafts 109/115, 116/119, 110/110,
  112/112, 113/119; overhead vs prefill 171 / 168 / 196 / 147 / 180 ms; GPU1 peak 23,509 /
  23,509 / 23,497 / 23,463 / 23,507 MiB; GPU0 display peak 1,865–1,976 MiB; free RAM min
  16.7 / 15.2 / 14.4 / 16.2 / 14.9 GiB.
- Gain vs GPU1-with-display run: prefill **+5.8–5.9%** at every depth (7,388 vs 6,980 at 100K;
  6,413 vs 6,061 at 400K), +624 expert slots, less RAM weight placement (0.6 vs 1.9 GiB).
  Decode at 400K 163.7 vs 160.6; at 100K 222.7 vs 111.5 (earlier row's 62% draft acceptance
  artifact). Recommended setup remains GPU1 with `qwen4-gpu1-400k.json`; keep monitors on
  GPU0 when practical so GPU1 stays fully free. Note the benchmark server on 8080 is also what
  the user's Brave/OpenCode clients call — run private benchmarks on an isolated port.

## Deliverables todo

- Per-target config files for 200K/300K/350K/400K (already in `bench/configs/`).
- Winner config files for easy later use: single GPU = `qwen4-gpu1-400k.json` (GPU1 winner);
  2-GPU winner not recommended yet (peer test showed GPU1 mostly idle and slower prefill; split
  mode still untested with `spec: 0`).
- Final comparison table (targets, optimisations, 1-GPU vs 2-GPU) and recommendations: fastest
  stable, largest stable, best balance, everyday config, dual-GPU benefit, bottleneck + next
  experiment.
- Optional remaining tests: split mode (`gpu-mode: split`, `spec: 0`), Phase 5 `kv-resident` /
  `spec` variants, and real-prose quality check of the recommended GPU1 config.
