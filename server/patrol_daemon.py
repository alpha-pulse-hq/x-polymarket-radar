"""Continuous lightweight cloud patrol daemon for 5-minute WeChat S/A-tier alerts & 07:30 daily briefing.

Designed to run cleanly inside a dedicated GitHub Actions runner shift (~55 minutes = 12 ticks x 5m)
with zero dependency on Node.js or GitHub Pages deployment, ensuring SQLite cooldown state is always
persisted cleanly at the end of every shift.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone, timedelta
from pathlib import Path
import sys
import time

SERVER_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SERVER_DIR))

from mcp_server import collect_and_build_state, STORE  # noqa: E402
from notifier import evaluate_and_notify, has_wechat_credentials  # noqa: E402

TZ_CN = timezone(timedelta(hours=8))


def now_cn_str() -> str:
    return datetime.now(TZ_CN).strftime("%Y-%m-%d %H:%M:%S CST")


def run_patrol(iterations: int, interval_sec: int) -> int:
    creds_ok = has_wechat_credentials()
    print(
        f"[{now_cn_str()}] Starting WeChat Radar Patrol: iterations={iterations}, "
        f"interval={interval_sec}s, wechat_secret_configured={creds_ok}",
        flush=True,
    )
    if not creds_ok:
        print(f"[{now_cn_str()}] No WeChat credentials configured; exiting patrol cleanly.", flush=True)
        return 0

    total = max(1, iterations)
    for idx in range(1, total + 1):
        t0 = time.time()
        try:
            state = collect_and_build_state(force_refresh=True)
            res = evaluate_and_notify(state, STORE)
            print(
                f"[{now_cn_str()}] Tick {idx}/{total}: "
                f"markets={len(state.get('markets', []))} "
                f"clusters={len(state.get('clusters', []))} "
                f"alerts={len(state.get('alerts', []))} "
                f"notify={res}",
                flush=True,
            )
        except Exception as exc:
            print(f"[{now_cn_str()}] Tick {idx}/{total} transient error ({type(exc).__name__}): {exc}", flush=True)

        if idx < total:
            elapsed = time.time() - t0
            sleep_s = max(15.0, float(interval_sec) - elapsed)
            time.sleep(sleep_s)

    print(f"[{now_cn_str()}] Shift complete ({total} ticks); persisting SQLite cache.", flush=True)
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="5-minute continuous WeChat radar patrol shift")
    parser.add_argument("--iterations", type=int, default=12, help="Number of 5-min ticks per shift (12 = ~55m)")
    parser.add_argument("--interval-sec", type=int, default=300, help="Seconds between patrol ticks (default 300s)")
    args = parser.parse_args()
    sys.exit(run_patrol(args.iterations, args.interval_sec))


if __name__ == "__main__":
    main()
