"""Antigravity MCP App stdio server for X + Polymarket Intraday Radar & Post-Market Review."""
from __future__ import annotations

import concurrent.futures
import json
import os
from pathlib import Path
import sys
import threading
import time
from datetime import datetime, timezone, timedelta
from typing import Any

# Force UTF-8 on Windows stdio pipes
for stream_name in ("stdin", "stdout", "stderr"):
    stream = getattr(sys, stream_name, None)
    if stream and hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")

SERVER_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SERVER_DIR.parent
DATA_DIR = PROJECT_ROOT / "data"
UI_HTML_PATH = Path(os.environ.get("RADAR_APP_HTML", str(PROJECT_ROOT / "ui" / "dist" / "mcp-app.html")))

APP_URI = "ui://x-polymarket-radar/app.html"
MIME_TYPE = "text/html;profile=mcp-app"
TZ_CN = timezone(timedelta(hours=8))

sys.path.insert(0, str(SERVER_DIR))
from storage import RadarStore, now_iso  # noqa: E402
from collectors import fetch_polymarket, fetch_x_and_wires, fetch_cross_market, fetch_sensitive_baskets  # noqa: E402
from intelligence import (  # noqa: E402
    deduplicate_posts,
    build_flash_alerts,
    build_review_digest,
    attach_implied_baskets,
    build_near_catalysts,
    build_top_2h_catalysts,
    CATEGORY_META,
)
from translator import localize_markets_and_posts  # noqa: E402
from notifier import evaluate_and_notify, send_test_wechat_card  # noqa: E402

WRITE_LOCK = threading.Lock()
REFRESH_LOCK = threading.Lock()
STORE = RadarStore(DATA_DIR)
LAST_FETCH_TS = 0.0


def collect_and_build_state(force_refresh: bool = False, review_hours: float | None = None, run_local_notify: bool = False) -> dict[str, Any]:
    global LAST_FETCH_TS
    with REFRESH_LOCK:
        cfg = STORE.load_config()
        r_hours = float(review_hours or cfg.get("reviewHours") or 24.0)
        cached = STORE.load_cache()
        age = time.time() - LAST_FETCH_TS

        if not force_refresh and cached and age < 45 and cached.get("markets"):
            cached["config"] = STORE.public_config(cfg)
            cached["bookmarks"] = STORE.list_bookmarks()
            cached["archiveDates"] = STORE.list_archive_dates()
            return cached

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            f_pm = pool.submit(
                fetch_polymarket,
                float(cfg.get("minLiquidityUsd", 25000)),
                float(cfg.get("minVol24hUsd", 10000)),
            )
            f_xw = pool.submit(fetch_x_and_wires, cfg, STORE)
            f_cm = pool.submit(fetch_cross_market)
            f_bk = pool.submit(fetch_sensitive_baskets)

            try:
                pm_res = f_pm.result()
            except Exception as exc:
                pm_res = {"markets": (cached or {}).get("markets", []), "errors": [str(exc)[:80]]}
            try:
                xw_res = f_xw.result()
            except Exception as exc:
                xw_res = {"posts": [], "sourceStatus": [{"id": "err", "handle": "system", "status": "error", "error": str(exc)[:80]}]}
            try:
                anchors = f_cm.result()
            except Exception:
                anchors = (cached or {}).get("anchors", [])
            try:
                basket_quotes = f_bk.result()
            except Exception:
                basket_quotes = {}

        markets = pm_res.get("markets", [])
        fresh_posts = xw_res.get("posts", [])

        # Persist to SQLite archive and merge with recent stored posts so post-market review has complete 24-48h memory
        STORE.save_posts(fresh_posts)
        STORE.save_polymarket_snapshot(markets)
        merged_posts = STORE.get_recent_posts(hours=max(r_hours, 48.0), limit=420)

        # Translate all market questions (including termStructure) & post texts to Chinese (cached in SQLite)
        localize_markets_and_posts(markets, merged_posts, STORE)
        attach_implied_baskets(markets, anchors, basket_quotes)
        near_catalysts = build_near_catalysts(markets)

        raw_clusters = deduplicate_posts(merged_posts, markets)
        top_2h = build_top_2h_catalysts(raw_clusters, max_items=6)
        alerts = build_flash_alerts(markets, raw_clusters, cfg)
        review = build_review_digest(markets, raw_clusters, anchors, review_hours=r_hours)

        # Strip internal _tokens set before JSON serialization
        clean_clusters = [{k: v for k, v in c.items() if k != "_tokens"} for c in raw_clusters[:260]]

        today_cn = datetime.now(TZ_CN).strftime("%Y-%m-%d")
        STORE.save_daily_digest(today_cn, review)

        payload = {
            "fetchedAt": now_iso(),
            "categories": CATEGORY_META,
            "nearCatalysts": near_catalysts,
            "top2hCatalysts": top_2h,
            "alerts": alerts,
            "markets": markets,
            "clusters": clean_clusters,
            "anchors": anchors,
            "review": review,
            "sourceStatus": xw_res.get("sourceStatus", []),
            "pmErrors": pm_res.get("errors", []),
            "config": STORE.public_config(cfg),
            "bookmarks": STORE.list_bookmarks(),
            "archiveDates": STORE.list_archive_dates(),
        }
        STORE.save_cache(payload)
        LAST_FETCH_TS = time.time()
        if run_local_notify:
            try:
                evaluate_and_notify(payload, STORE, cfg=cfg)
            except Exception:
                pass
        return payload


def summarize_for_model(mode: str, category: str, state: dict[str, Any]) -> str:
    ts = state.get("fetchedAt", "")
    mkts = state.get("markets", [])
    alerts = state.get("alerts", [])
    review = state.get("review") or {}
    lines = [
        f"已打开【X & Polymarket 监控与复盘表盘】（视图: {'事后复盘' if mode == 'review' else '盘中雷达'}，板块: {category}，更新时间: {ts}）。",
        f"- 监控高流动性盘口: {len(mkts)} 个 ｜ 去重后快讯簇: {len(state.get('clusters', []))} 条 ｜ 触发异动警报: {len(alerts)} 条",
    ]
    for a in alerts[:3]:
        lines.append(f"  · [{a['badge']}] {a['title']} — {a['detail'][:80]}")
    for st in (review.get("storylines") or [])[:3]:
        lines.append(f"  · 复盘主线[{st['shortLabel']}]: {st['title']} ({st['primaryMarket']['prob']}%, 24h {st['primaryMarket']['chg24h']:+.1f}%)")
    return "\n".join(lines)


TOOLS = [
    {
        "name": "open_x_polymarket_radar",
        "title": "打开 X & Polymarket 监控表盘",
        "description": "在对话或侧边栏打开 X 与 Polymarket 联合监控表盘，支持「盘中异动雷达」与「事后复盘时间轴」双模式，覆盖美股、重大科技/AI、金融经济/美联储、地缘政治与政局政策。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "mode": {
                    "type": "string",
                    "enum": ["intraday", "vips", "review"],
                    "description": "intraday=盘中异动监控雷达，vips=政商科技重要人物发声，review=事后因果复盘阅读",
                },
                "category": {
                    "type": "string",
                    "enum": ["all", "us_stocks", "tech_ai", "fed_macro", "geopolitics", "us_policy"],
                    "description": "初始筛选板块，默认 all",
                },
                "refresh": {
                    "type": "boolean",
                    "description": "是否立即拉取最新实时数据，默认 true",
                },
            },
        },
        "_meta": {
            "ui": {
                "resourceUri": APP_URI,
                "visibility": ["model", "app"],
            },
            "com.google.antigravity/ui": {
                "entrypoints": [
                    {"type": "aux_pane", "title": "X & Polymarket 雷达"},
                    {"type": "global", "title": "X & Polymarket 雷达"},
                ]
            },
        },
    },
    {
        "name": "app_load_radar",
        "title": "拉取或刷新表盘全量数据",
        "description": "供表盘前端读取缓存或并发刷新 Polymarket、X快讯与跨市场锚点行情。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "refresh": {"type": "boolean"},
                "reviewHours": {"type": "number"},
            },
        },
        "_meta": {
            "ui": {"visibility": ["app"]},
        },
    },
    {
        "name": "app_update_config",
        "title": "更新监控配置与信源清单",
        "description": "供表盘保存流动性阈值、异动阈值、X API Key 或增删监控账号。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "patch": {"type": "object"},
            },
        },
        "_meta": {
            "ui": {"visibility": ["app"]},
        },
    },
    {
        "name": "app_toggle_bookmark",
        "title": "收藏或取消收藏盘口与快讯",
        "description": "将关键盘口、X快讯或复盘主线加入本地 SQLite 复盘收藏夹。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "itemType": {"type": "string"},
                "itemId": {"type": "string"},
                "title": {"type": "string"},
                "note": {"type": "string"},
                "payload": {"type": "object"},
            },
            "required": ["itemType", "itemId", "title"],
        },
        "_meta": {
            "ui": {"visibility": ["app"]},
        },
    },
    {
        "name": "app_load_archive",
        "title": "读取历史日期复盘归档",
        "description": "按日期读取 SQLite 保存的历史每日复盘快照。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "date": {"type": "string"},
            },
            "required": ["date"],
        },
        "_meta": {
            "ui": {"visibility": ["app"]},
        },
    },
    {
        "name": "app_test_wechat",
        "title": "发送个人微信测试提醒卡片",
        "description": "使用已配置的 PushPlus Token 向微信发送一条测试提醒卡片。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "token": {"type": "string"},
                "topic": {"type": "string"},
            },
        },
        "_meta": {
            "ui": {"visibility": ["app"]},
        },
    },
]


def send_json(obj: dict[str, Any]) -> None:
    line = json.dumps(obj, ensure_ascii=False)
    with WRITE_LOCK:
        sys.stdout.write(line + "\n")
        sys.stdout.flush()


def handle_call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name == "open_x_polymarket_radar":
        mode = args.get("mode") if args.get("mode") in ("intraday", "vips", "review") else "intraday"
        cat = args.get("category") if args.get("category") in ("all", "us_stocks", "tech_ai", "fed_macro", "geopolitics", "us_policy") else "all"
        do_refresh = bool(args.get("refresh", True))
        state = collect_and_build_state(force_refresh=do_refresh)
        summary = summarize_for_model(mode, cat, state)
        # Keep initial structuredContent compact (< 200KB) so trajectory cap (1 MiB) is never approached
        return {
            "content": [{"type": "text", "text": summary}],
            "structuredContent": {
                "initialMode": mode,
                "initialCategory": cat,
                "fetchedAt": state.get("fetchedAt"),
            },
        }
    if name == "app_load_radar":
        do_ref = bool(args.get("refresh", False))
        r_hours = args.get("reviewHours")
        state = collect_and_build_state(force_refresh=do_ref, review_hours=r_hours)
        return {
            "content": [{"type": "text", "text": f"radar loaded {state.get('fetchedAt', '')}"}],
            "structuredContent": state,
        }
    if name == "app_update_config":
        patch = args.get("patch") if isinstance(args.get("patch"), dict) else {}
        pub_cfg = STORE.update_config(patch)
        return {
            "content": [{"type": "text", "text": "config updated"}],
            "structuredContent": {"config": pub_cfg},
        }
    if name == "app_toggle_bookmark":
        res = STORE.toggle_bookmark(
            str(args.get("itemType", "post")),
            str(args.get("itemId", "")),
            str(args.get("title", "")),
            str(args.get("note", "")),
            args.get("payload") if isinstance(args.get("payload"), dict) else None,
        )
        return {
            "content": [{"type": "text", "text": f"bookmark {res['action']}"}],
            "structuredContent": res,
        }
    if name == "app_load_archive":
        dt = str(args.get("date", ""))
        arch = STORE.load_archive_date(dt)
        return {
            "content": [{"type": "text", "text": f"archive {dt}"}],
            "structuredContent": {"archive": arch},
        }
    if name == "app_test_wechat":
        tok = str(args.get("token") or "").strip()
        top = str(args.get("topic") or "").strip()
        if tok:
            STORE.update_config({"pushplusToken": tok, "pushplusTopic": top})
        cfg = STORE.load_config()
        state = STORE.load_cache() or collect_and_build_state(force_refresh=False)
        res = send_test_wechat_card(state, cfg=cfg)
        return {
            "content": [{"type": "text", "text": "wechat test"}],
            "structuredContent": {**res, "config": STORE.public_config(cfg)},
        }
    return {
        "isError": True,
        "content": [{"type": "text", "text": f"Unknown tool: {name}"}],
    }


def dispatch(req: dict[str, Any]) -> None:
    req_id = req.get("id")
    method = req.get("method", "")
    params = req.get("params") if isinstance(req.get("params"), dict) else {}

    if req_id is None and "id" not in req:
        return

    try:
        if method == "initialize":
            client_ver = params.get("protocolVersion")
            ver = client_ver if client_ver in ("2024-11-05", "2025-03-26", "2025-06-18") else "2024-11-05"
            send_json({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": ver,
                    "capabilities": {"tools": {}, "resources": {}},
                    "serverInfo": {"name": "x-polymarket-radar", "version": "1.0.0"},
                },
            })
        elif method == "ping":
            send_json({"jsonrpc": "2.0", "id": req_id, "result": {}})
        elif method == "resources/list":
            send_json({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "resources": [
                        {
                            "uri": APP_URI,
                            "name": "X & Polymarket 监控与复盘表盘",
                            "description": "面向美股、重大科技/AI、金融经济、地缘政治与政策的盘中异动雷达与事后因果复盘表盘",
                            "mimeType": MIME_TYPE,
                            "_meta": {"ui": {"prefersBorder": False}},
                        }
                    ]
                },
            })
        elif method == "resources/read":
            uri = params.get("uri")
            if uri != APP_URI:
                send_json({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": f"Unknown resource: {uri}"}})
                return
            html_doc = UI_HTML_PATH.read_text(encoding="utf-8")
            send_json({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "contents": [
                        {
                            "uri": APP_URI,
                            "mimeType": MIME_TYPE,
                            "text": html_doc,
                            "_meta": {"ui": {"prefersBorder": False}},
                        }
                    ]
                },
            })
        elif method == "tools/list":
            send_json({"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}})
        elif method == "tools/call":
            t_name = params.get("name", "")
            t_args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
            res = handle_call_tool(t_name, t_args)
            send_json({"jsonrpc": "2.0", "id": req_id, "result": res})
        else:
            send_json({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}})
    except Exception as exc:
        send_json({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32603, "message": str(exc)}})


def main() -> None:
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=6)
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            continue
        if isinstance(msg, dict):
            pool.submit(dispatch, msg)


if __name__ == "__main__":
    main()
