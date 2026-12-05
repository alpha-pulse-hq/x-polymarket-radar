"""Continuous lightweight cloud patrol daemon for 5-minute WeChat S/A-tier alerts, 07:30 daily briefing,
real-time `live-data` JSON feed publishing, and strongly-consistent `sent-ledger.json` dedup persistence.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone, timedelta
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from typing import Any

SERVER_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SERVER_DIR.parent
sys.path.insert(0, str(SERVER_DIR))

from mcp_server import collect_and_build_state, STORE  # noqa: E402
from notifier import evaluate_and_notify, has_wechat_credentials  # noqa: E402

TZ_CN = timezone(timedelta(hours=8))


def now_cn_str() -> str:
    return datetime.now(TZ_CN).strftime("%Y-%m-%d %H:%M:%S CST")


def restore_sent_ledger_from_git() -> int:
    """Fetch strongly-consistent sent-ledger.json directly from origin/live-data (0s CDN lag) so restarts never re-send."""
    try:
        subprocess.check_call(
            ["git", "fetch", "--depth=1", "origin", "live-data"],
            cwd=str(PROJECT_ROOT),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=15,
        )
        raw = subprocess.check_output(
            ["git", "show", "FETCH_HEAD:sent-ledger.json"],
            cwd=str(PROJECT_ROOT),
            stderr=subprocess.DEVNULL,
            timeout=10,
        ).decode("utf-8", errors="replace")
        ledger_obj = json.loads(raw)
        if isinstance(ledger_obj, dict):
            return STORE.import_sent_notifications(ledger_obj)
    except Exception:
        pass
    return 0


def build_sanitized_public_json(raw_state: dict[str, Any], notify_res: dict[str, Any]) -> str:
    public_data = {
        "fetchedAt": raw_state.get("fetchedAt"),
        "notifierStatus": {
            "configured": bool(notify_res.get("enabled")),
            "lastRunSent": bool(notify_res.get("sent")),
            "lastRunTypes": notify_res.get("types", []),
            "throttled": bool(notify_res.get("throttled")),
        },
        "categories": raw_state.get("categories"),
        "nearCatalysts": raw_state.get("nearCatalysts", []),
        "top2hCatalysts": raw_state.get("top2hCatalysts", {"strict2hCount": 0, "windowNote": "过去 2 小时实锤催化剂", "items": []}),
        "alerts": raw_state.get("alerts", []),
        "markets": raw_state.get("markets", []),
        "clusters": raw_state.get("clusters", []),
        "anchors": raw_state.get("anchors", []),
        "review": raw_state.get("review", {}),
        "sourceStatus": [
            {"id": s["id"], "handle": s["handle"], "name": s["name"], "tier": s["tier"], "kind": s["kind"], "count": s["count"], "status": s["status"]}
            for s in raw_state.get("sourceStatus", [])
            if s.get("status") == "ok"
        ],
        "archiveDates": raw_state.get("archiveDates", []),
        "bookmarks": [],
    }
    return json.dumps(public_data, ensure_ascii=False)


def build_sanitized_ledger_json() -> str:
    raw_map = STORE.export_sent_notifications(max_age_sec=3 * 86400)
    # Strip titles in public git ledger — store only opaque dedup_key, level, prob, and unix timestamp!
    clean_map = {
        k: {"level": v.get("level", "A"), "prob": v.get("prob"), "ts": v.get("ts", 0)}
        for k, v in raw_map.items()
    }
    return json.dumps(clean_map, ensure_ascii=False, indent=2)


def _git_hash_str(content: str) -> str:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json", delete=False) as tf:
        tf.write(content)
        tmp_path = tf.name
    try:
        return subprocess.check_output(
            ["git", "hash-object", "-w", tmp_path],
            cwd=str(PROJECT_ROOT),
            text=True,
        ).strip()
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


def publish_live_data_branch(radar_json_str: str, ledger_json_str: str | None = None) -> bool:
    """Atomically push radar-data.json + sent-ledger.json to orphan `live-data` branch via pure git plumbing."""
    if os.environ.get("PUBLISH_LIVE_DATA_BRANCH") != "1":
        return False
    try:
        radar_sha = _git_hash_str(radar_json_str)
        ledger_sha = _git_hash_str(ledger_json_str or build_sanitized_ledger_json())

        tree_lines = (
            f"100644 blob {radar_sha}\tradar-data.json\n"
            f"100644 blob {ledger_sha}\tsent-ledger.json\n"
        ).encode("utf-8")
        tree_sha = subprocess.check_output(
            ["git", "mktree"],
            input=tree_lines,
            cwd=str(PROJECT_ROOT),
        ).decode("utf-8").strip()

        env = dict(os.environ)
        env["GIT_AUTHOR_NAME"] = "radar-bot"
        env["GIT_AUTHOR_EMAIL"] = "noreply@github.com"
        env["GIT_COMMITTER_NAME"] = "radar-bot"
        env["GIT_COMMITTER_EMAIL"] = "noreply@github.com"

        commit_sha = subprocess.check_output(
            ["git", "commit-tree", tree_sha, "-m", f"data: live snapshot {now_cn_str()}"],
            cwd=str(PROJECT_ROOT),
            env=env,
            text=True,
        ).strip()

        subprocess.check_call(
            ["git", "push", "-f", "origin", f"{commit_sha}:refs/heads/live-data"],
            cwd=str(PROJECT_ROOT),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=20,
        )
        return True
    except Exception as exc:
        print(f"[{now_cn_str()}] live-data push skipped ({type(exc).__name__}): {exc}", flush=True)
        return False


def run_patrol(iterations: int, interval_sec: int) -> int:
    creds_ok = has_wechat_credentials()
    pub_live = os.environ.get("PUBLISH_LIVE_DATA_BRANCH") == "1"
    restored_n = restore_sent_ledger_from_git()
    print(
        f"[{now_cn_str()}] Starting Cloud Radar Patrol: iterations={iterations}, "
        f"interval={interval_sec}s, wechat_secret={creds_ok}, restored_ledger_keys={restored_n}",
        flush=True,
    )

    total = max(1, iterations)
    for idx in range(1, total + 1):
        t0 = time.time()
        try:
            # Refresh ledger right before evaluating in case another job/manual test ran
            restore_sent_ledger_from_git()
            state = collect_and_build_state(force_refresh=True)
            res = evaluate_and_notify(state, STORE) if creds_ok else {"enabled": False, "sent": False, "types": []}
            pushed_json = False
            if pub_live:
                j_str = build_sanitized_public_json(state, res)
                l_str = build_sanitized_ledger_json()
                pushed_json = publish_live_data_branch(j_str, l_str)
            print(
                f"[{now_cn_str()}] Tick {idx}/{total}: "
                f"markets={len(state.get('markets', []))} "
                f"clusters={len(state.get('clusters', []))} "
                f"live_synced={pushed_json} "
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
    parser = argparse.ArgumentParser(description="5-minute continuous WeChat & live-data radar patrol shift")
    parser.add_argument("--iterations", type=int, default=12, help="Number of 5-min ticks per shift (12 = ~55m)")
    parser.add_argument("--interval-sec", type=int, default=300, help="Seconds between patrol ticks (default 300s)")
    args = parser.parse_args()
    sys.exit(run_patrol(args.iterations, args.interval_sec))


if __name__ == "__main__":
    main()
