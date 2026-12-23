#!/usr/bin/env python3
"""Sample both GPUs (util, VRAM, power, PCIe gen/width) while a benchmark runs.

    python bench/gpu_sample.py bench/logs/<run>/gpu.csv 420
"""
from __future__ import annotations

import datetime
import subprocess
import sys
import time

FIELDS = "index,utilization.gpu,memory.used,power.draw,pcie.link.gen.current,pcie.link.width.current"


def main() -> int:
    out = sys.argv[1]
    duration = float(sys.argv[2]) if len(sys.argv) > 2 else 300.0
    end = time.time() + duration
    with open(out, "w", encoding="utf-8") as f:
        f.write("time," + FIELDS + "\n")
        while time.time() < end:
            ts = datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
            try:
                r = subprocess.run(
                    ["nvidia-smi", f"--query-gpu={FIELDS}", "--format=csv,noheader,nounits"],
                    capture_output=True, text=True, timeout=20)
                for line in r.stdout.strip().splitlines():
                    f.write(f"{ts},{line}\n")
            except Exception as e:  # keep sampling even if one nvidia-smi call hiccups
                f.write(f"{ts},error,{e}\n")
            f.flush()
            time.sleep(0.5)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
