#!/usr/bin/env python3
"""Record the engine/server log sizes before a benchmark server starts.

    python bench/snapshot_logs.py bench/logs/A-200k
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = Path.home() / ".cache" / "basalt"
SERVER = ROOT / ".basalt-state" / "server.log"


def main() -> int:
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    engine = {str(p): p.stat().st_size for p in CACHE.glob("*/engine.log")} if CACHE.exists() else {}
    data = {"engine": engine, "server": SERVER.stat().st_size if SERVER.exists() else 0}
    (out / "logs-before.json").write_text(json.dumps(data, indent=1))
    print(f"snapshot -> {out / 'logs-before.json'} ({len(engine)} engine logs)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
