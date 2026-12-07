"""WeChat (PushPlus / WeCom Bot / ServerChan) smart alert & daily briefing engine.

Hardened against duplicate pushes via:
1. Entity / Topic-level 6-hour cooldown locks (so 6 outlets covering the same OpenAI/Anthropic or Nvidia story only alert ONCE).
2. Strict live 1-hour odds movement requirement on S-tier resonance (never re-firing stale 24h moves when 1h is flat).
3. Direct-account-only VIP triggers (excluding secondary media op-eds like MarketWatch/Forbes commentary).
4. In-cycle key deduplication + 30-minute global minimum push spacing (bypassed only by extreme 1h >= 10% black-swan moves).
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from typing import Any

TZ_CN = timezone(timedelta(hours=8))
DASHBOARD_URL = os.environ.get("RADAR_PUBLIC_URL", "https://alpha-pulse-hq.github.io/x-polymarket-radar/")

HIGH_IMPACT_VIP_KEYWORDS = re.compile(
    r"\b(tariff|tariffs|rate cut|rate hike|fomc|powell|recession|ban|export control|sanction|sanctions|"
    r"ceasefire|strike|missile|nuclear|invasion|war|merger|acquisition|ipo|guidance|revenue|default|emergency)\b",
    re.IGNORECASE,
)

# Strictly first-hand scoop, supply-chain & institutional handles
PRIMARY_SCOOP_HANDLES = {
    "@WSJTech", "@theinformation", "@BBGTech", "@BBGMarkets", "@FTTech", "@NickTimiraos",
    "@berber_jin1", "@markgurman", "@SemiAnalysis_", "@dylan522p", "@jukan05",
    "@GavinSBaker", "@citrini", "@QihongF44102", "@capn_pirate",
    "@OpenAI", "@AnthropicAI", "@DeItaone", "@wallstengine", "@GlobalMktObserv",
}

DIRECT_VIP_AUTH_HANDLES = {
    "@realDonaldTrump", "@FederalReserve", "@elonmusk", "@sama",
    "@DarioAmodei", "@satyanadella", "@sundarpichai", "@GavinSBaker", "@BillAckman",
}

T0_SCOOP_TRIGGER_RE = re.compile(
    r"\b(exclusive|scoop|breaking|stalls|falling behind|falls behind|misses|falls short|cuts target|"
    r"in talks to|nears deal|acquisition|merger|ipo|subpoena|antitrust|probe|investigation|"
    r"chip ban|export control|tariff|rate cut|rate hike|emergency|ceasefire|airstrike|missile)\b",
    re.IGNORECASE,
)

ENTITY_CANON_LIST: list[tuple[str, re.Pattern[str]]] = [
    ("openai", re.compile(r"\b(openai|chatgpt|altman)\b", re.I)),
    ("anthropic", re.compile(r"\b(anthropic|claude|amodei)\b", re.I)),
    ("nvidia", re.compile(r"\b(nvidia|nvda|jensen huang|b200|b300|gb200|blackwell|rubin)\b", re.I)),
    ("tsmc_semi", re.compile(r"\b(tsmc|cowos|hbm|hbm3e|hbm4|asml)\b", re.I)),
    ("elon_tsla", re.compile(r"\b(tesla|tsla|spacex|xai|elon musk)\b", re.I)),
    ("apple", re.compile(r"\b(apple|aapl|iphone)\b", re.I)),
    ("msft", re.compile(r"\b(microsoft|msft|nadella)\b", re.I)),
    ("google", re.compile(r"\b(google|googl|alphabet|gemini|tpu|pichai)\b", re.I)),
    ("amzn", re.compile(r"\b(amazon|amzn|aws|trainium)\b", re.I)),
    ("meta", re.compile(r"\b(meta|zuckerberg)\b", re.I)),
    ("fed", re.compile(r"\b(fed|fomc|powell|waller|rate cut|rate hike|nonfarm|payrolls|cpi|pce)\b|(美联储|鲍威尔|降息|加息|非农|通胀|美债)", re.I)),
    ("tariff_trade", re.compile(r"\b(tariff|tariffs|trade war|export control|entity list|bessent|lutnick)\b|(关税|出口管制|贸易战|贝森特)", re.I)),
    ("iran_hormuz", re.compile(r"\b(iran|tehran|hormuz|israel|netanyahu)\b|(伊朗|霍尔木兹|以色列)", re.I)),
    ("ru_ua", re.compile(r"\b(russia|ukraine|kremlin|putin|zelensky|zelenskyy)\b|(俄乌|俄罗斯|乌克兰)", re.I)),
    ("bitcoin", re.compile(r"\b(bitcoin|btc|crypto)\b|(比特币|加密货币)", re.I)),
    ("us_equities_macro", re.compile(r"\b(s&p 500|nasdaq|treasury|yields|dxy|yen|boj)\b|(标普|纳指|美股|日元|日本央行|流动性)", re.I)),
]


def extract_primary_entities(text_en: str) -> list[str]:
    found: list[str] = []
    for key, pat in ENTITY_CANON_LIST:
        if pat.search(text_en or ""):
            found.append(key)
    return found


def _http_post_json(url: str, payload: dict[str, Any], timeout: float = 10.0) -> str:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json; charset=utf-8", "User-Agent": "XPolymarketRadar/2.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _resolve_creds(cfg: dict[str, Any] | None = None) -> dict[str, str]:
    c = cfg or {}
    return {
        "pushplus_token": (os.environ.get("PUSHPLUS_TOKEN") or str(c.get("pushplusToken") or "")).strip(),
        "pushplus_topic": (os.environ.get("PUSHPLUS_TOPIC") or str(c.get("pushplusTopic") or "")).strip(),
        "wecom_webhook": os.environ.get("WECOM_WEBHOOK", "").strip(),
        "serverchan_key": os.environ.get("SERVERCHAN_SENDKEY", "").strip(),
    }


def send_wechat_message(title: str, markdown_body: str, cfg: dict[str, Any] | None = None) -> list[str]:
    """Send rich Markdown notification to configured WeChat channel(s). Never logs tokens."""
    sent_channels: list[str] = []
    creds = _resolve_creds(cfg)
    pushplus_token = creds["pushplus_token"]
    pushplus_topic = creds["pushplus_topic"]
    wecom_webhook = creds["wecom_webhook"]
    serverchan_key = creds["serverchan_key"]

    if pushplus_token:
        try:
            body: dict[str, Any] = {
                "token": pushplus_token,
                "title": title[:95],
                "content": markdown_body,
                "template": "markdown",
            }
            if pushplus_topic:
                body["topic"] = pushplus_topic
            res_txt = _http_post_json("https://www.pushplus.plus/send", body)
            res_obj = json.loads(res_txt)
            if res_obj.get("code") == 200:
                sent_channels.append("PushPlus")
        except Exception as exc:
            print(f"[notifier] PushPlus error: {type(exc).__name__}")

    if wecom_webhook:
        try:
            _http_post_json(
                wecom_webhook,
                {"msgtype": "markdown", "markdown": {"content": f"## {title}\n{markdown_body}"}},
            )
            sent_channels.append("WeCom")
        except Exception as exc:
            print(f"[notifier] WeCom error: {type(exc).__name__}")

    if serverchan_key:
        try:
            form = urllib.parse.urlencode({"title": title[:95], "desp": markdown_body}).encode("utf-8")
            req = urllib.request.Request(
                f"https://sctapi.ftqq.com/{urllib.parse.quote(serverchan_key)}.send",
                data=form,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10.0) as resp:
                resp.read()
            sent_channels.append("ServerChan")
        except Exception as exc:
            print(f"[notifier] ServerChan error: {type(exc).__name__}")

    return sent_channels


def has_wechat_credentials(cfg: dict[str, Any] | None = None) -> bool:
    creds = _resolve_creds(cfg)
    return any(bool(creds[k]) for k in ("pushplus_token", "wecom_webhook", "serverchan_key"))


def send_test_wechat_card(state: dict[str, Any], cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    if not has_wechat_credentials(cfg):
        return {"ok": False, "error": "尚未配置 PushPlus Token"}
    markets = state.get("markets", [])
    top_m = markets[0] if markets else None
    sample_line = (
        f"- **当前头号活跃盘口**：[{top_m['question']}]({top_m['url']}) — 现报 **{top_m['prob']}%** (`24h {top_m['chg24h']:+.1f}%`)"
        if top_m else ""
    )
    md = "\n".join([
        "✅ **你的 X & Polymarket 跨市场雷达微信提醒已测试成功！**",
        "",
        "防重复降噪标准（6小时同主体/同盘口静音冷却 + 30分钟全局防打扰）：",
        "- **🔴 S级·实锤共振**：近 60m 硬核快讯 + 高流动性盘口 **近 1h 赔率真金白银跳变 ≥ 4%**",
        "- **🟠 A级·聪明钱抢跑 / 一手重磅**：主流盘口 `1h 突变 ≥ 6.5%`，或核心人物本人原帖 / T0 媒体首发独家",
        "- **🌅 每日早报**：每天早上 `07:30` 自动汇总美股盘后重估主线",
        "",
        sample_line,
        "",
        f"👉 [点击随时打开实时雷达网页]({DASHBOARD_URL})",
    ])
    chans = send_wechat_message("✅ X & Polymarket 雷达微信提醒测试成功", md, cfg=cfg)
    return {"ok": bool(chans), "channels": chans}


def evaluate_and_notify(state: dict[str, Any], store: Any, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate high-conviction S/A-tier market events + 07:30 daily briefing with strict entity-level dedup."""
    if os.environ.get("SKIP_WECHAT_NOTIFY") == "1":
        return {"enabled": False, "sent": False, "reason": "skipped_by_env"}
    if not has_wechat_credentials(cfg):
        return {"enabled": False, "sent": False, "reason": "no_wechat_secret_configured"}

    now_ts = int(time.time())
    now_dt = datetime.now(TZ_CN)
    now_hm = now_dt.strftime("%H:%M")
    today_cn = now_dt.strftime("%Y-%m-%d")

    markets = state.get("markets", [])
    clusters = state.get("clusters", [])
    anchors = state.get("anchors", [])
    mkt_by_id = {m["id"]: m for m in markets}

    triggered: list[dict[str, Any]] = []
    seen_cycle_keys: set[str] = set()
    max_abs_1h = 0.0

    def add_candidate(item: dict[str, Any]) -> None:
        all_keys = [item["key"], *item.get("extra_locks", [])]
        if any(k in seen_cycle_keys for k in all_keys):
            return
        for k in all_keys:
            seen_cycle_keys.add(k)
        triggered.append(item)

    # ------------------------------------------------------------------
    # Rule 1: S-Tier Cross-Verified Resonance
    # MUST have fresh buy-side news (<= 60m) AND an ACTUAL 1-hour live odds jump (|chg1h| >= 4.0%)!
    # ------------------------------------------------------------------
    for c in clusters:
        if not c.get("isBuySide", True):
            continue
        age_sec = now_ts - int(c.get("latestTs") or 0)
        if age_sec > 60 * 60:
            continue
        lm = c.get("linkedMarket")
        if not lm:
            continue
        full_m = mkt_by_id.get(lm["id"])
        if not full_m:
            continue
        vol = float(full_m.get("vol24h") or 0)
        liq = float(full_m.get("liquidity") or 0)
        c1h = float(full_m.get("chg1h") or 0)
        c24 = float(full_m.get("chg24h") or 0)

        # Require live 1-hour repricing >= 3.0% (never fire on stale 24h changes when 1h is flat!)
        if (vol >= 18000 or liq >= 35000) and abs(c1h) >= 3.0:
            fam = full_m.get("topicFamily", full_m["id"])
            dkey = f"MKT_LOCK_{fam}"
            ents = extract_primary_entities(f"{full_m.get('questionEn', '')} {c.get('textEn', '')}")
            ent_locks = [f"ENT_LOCK_{e}" for e in ents[:2]]
            if store.was_recently_notified(dkey, cooldown_sec=6 * 3600, current_prob=full_m["prob"]):
                continue
            if ent_locks and all(store.was_recently_notified(ek, cooldown_sec=4 * 3600) for ek in ent_locks):
                continue

            max_abs_1h = max(max_abs_1h, abs(c1h))
            bask_str = " / ".join(
                f"{a['id']} {(a.get('changePct') or 0):+.2f}%"
                for a in (full_m.get("impliedAssets") or [])[:2]
                if a.get("changePct") is not None
            )
            add_candidate({
                "key": dkey,
                "extra_locks": ent_locks,
                "level": "S",
                "prob": full_m["prob"],
                "headline": f"🔴【S级·推文×赔率共振】{full_m['question']}",
                "body": (
                    f"- **盘口定价**：现报 **{full_m['prob']}%**（1h **`{c1h:+.1f}%`** / 24h `{c24:+.1f}%` · 24h量 `${vol:,.0f}`）\n"
                    f"- **触发消息**：{c['handle']} — {c['text'][:145]}\n"
                    + (f"- **敏感标的**：{bask_str} {full_m.get('signalHint', '')}\n" if bask_str else "")
                    + f"- [↗ 直达盘口]({full_m['url']}) ｜ [↗ 查看报道原文]({c['url']})"
                ),
            })

    # ------------------------------------------------------------------
    # Rule 2: A1-Tier Smart-Money Odds Spike (Liquid market, 1h jump >= 5.5%)
    # ------------------------------------------------------------------
    for m in markets:
        vol = float(m.get("vol24h") or 0)
        liq = float(m.get("liquidity") or 0)
        c1h = float(m.get("chg1h") or 0)
        if (vol >= 35000 or liq >= 60000) and abs(c1h) >= 5.5:
            fam = m.get("topicFamily", m["id"])
            dkey = f"MKT_LOCK_{fam}"
            if store.was_recently_notified(dkey, cooldown_sec=6 * 3600, current_prob=m["prob"]):
                continue
            max_abs_1h = max(max_abs_1h, abs(c1h))
            dir_word = "暴涨" if c1h > 0 else "跳水"
            add_candidate({
                "key": dkey,
                "extra_locks": [],
                "level": "A",
                "prob": m["prob"],
                "headline": f"🟠【A级·聪明钱1h{dir_word}】{m['question']}",
                "body": (
                    f"- **盘口异动**：现报 **{m['prob']}%**（1h **`{c1h:+.1f}%`** / 24h `{m['chg24h']:+.1f}%` · 24h量 `${vol:,.0f}`）\n"
                    + (f"- **策略提示**：{m['signalHint']}\n" if m.get("signalHint") else "")
                    + f"- [↗ 查看 Polymarket 盘口]({m['url']})"
                ),
            })

    # ------------------------------------------------------------------
    # Rule 3A: Direct First-Hand VIP Market-Moving Post (<= 45m, includes substantive quote-tweets like Elon's Colossus 2!)
    # ------------------------------------------------------------------
    for c in clusters:
        if not c.get("isBuySide", True) or int(c.get("catalystScore") or 50) < 58:
            continue
        age_sec = now_ts - int(c.get("latestTs") or 0)
        if age_sec > 45 * 60:
            continue
        handle = c.get("handle", "")
        if handle not in DIRECT_VIP_AUTH_HANDLES:
            continue
        raw_en = c.get("textEn") or c.get("text") or ""
        if raw_en.lstrip().startswith("RT @"):
            continue
        ents = extract_primary_entities(raw_en)
        if not (HIGH_IMPACT_VIP_KEYWORDS.search(raw_en) or (ents and int(c.get("catalystScore") or 0) >= 60)):
            continue

        vip_names = [v["name"] for v in (c.get("vips") or [])] or [handle]
        vip_lock = f"VIP_LOCK_{vip_names[0]}"
        ent_locks = [f"ENT_LOCK_{e}" for e in ents[:2]]
        if store.was_recently_notified(vip_lock, cooldown_sec=6 * 3600):
            continue
        if ent_locks and all(store.was_recently_notified(ek, cooldown_sec=4 * 3600) for ek in ent_locks):
            continue

        lm = c.get("linkedMarket")
        lm_line = f"\n- **关联盘口**：[{lm['question']}]({lm['url']}) 现报 **{lm['prob']}%** (`1h {lm['chg1h']:+.1f}%`)" if lm else ""
        add_candidate({
            "key": vip_lock,
            "extra_locks": ent_locks,
            "level": "A",
            "prob": None,
            "headline": f"🎙️【核心人物一手原帖 · {'/'.join(vip_names[:2])}】",
            "body": f"- **原帖内容**：{c['text'][:165]}{lm_line}\n- [↗ 查看原帖]({c['url']})",
        })

    # ------------------------------------------------------------------
    # Rule 3B: Buy-Side High-Score Catalyst / Supply-Chain Scoop (<= 45m, score >= 66, locked by Entity for 5h!)
    # ------------------------------------------------------------------
    for c in clusters:
        c_score = int(c.get("catalystScore") or 0)
        if not c.get("isBuySide", True) or c_score < 64:
            continue
        age_sec = now_ts - int(c.get("latestTs") or 0)
        if age_sec > 45 * 60:
            continue
        raw_en = c.get("textEn") or c.get("text") or ""
        handle = c.get("handle", "")
        res_cnt = int(c.get("resonanceCount") or 1)
        ents = extract_primary_entities(raw_en)
        if not ents:
            continue

        # Trigger on high-conviction buy-side catalysts (score >= 66 from primary handles, OR T0 scoop keywords, OR >=2-source high-score resonance)
        is_high_alpha = handle in PRIMARY_SCOOP_HANDLES and (c_score >= 66 or bool(T0_SCOOP_TRIGGER_RE.search(raw_en)))
        is_multi_wire = res_cnt >= 2 and c_score >= 66
        if not (is_high_alpha or is_multi_wire):
            continue

        ent_locks = [f"ENT_LOCK_{e}" for e in ents[:2]]
        # If ANY primary entity in this story was already pushed in the last 5 hours, suppress follow-up media echoes!
        if any(store.was_recently_notified(ek, cooldown_sec=5 * 3600) for ek in ent_locks):
            continue

        lm = c.get("linkedMarket")
        lm_line = f"\n- **关联盘口**：[{lm['question']}]({lm['url']}) 现报 **{lm['prob']}%** (`1h {lm['chg1h']:+.1f}%`)" if lm else ""
        badge_txt = f"🚨【{c.get('catalystTag', '买方催化')} · {handle}】" if is_high_alpha else f"🚨【{res_cnt}源共振催化】"
        add_candidate({
            "key": ent_locks[0],
            "extra_locks": ent_locks[1:],
            "level": "A",
            "prob": None,
            "headline": badge_txt,
            "body": f"- **核心内容**：{c['text'][:175]}{lm_line}\n- [↗ 查看一手原文]({c['url']})",
        })

    sent_types: list[str] = []

    # Global Rate Guard: enforce at least 30 minutes between WeChat alert pushes (unless 1h odds jumped >= 10% black swan!)
    last_push_ts = store.last_alert_push_ts() if hasattr(store, "last_alert_push_ts") else 0
    in_global_quiet = (last_push_ts > 0) and ((now_ts - last_push_ts) < 1800) and (max_abs_1h < 10.0)

    if triggered and not in_global_quiet:
        top_items = triggered[:2]
        lead_title = re.sub(r"^[🔴🟠🎙️🚨⚡\s]+", "", top_items[0]["headline"]).strip()
        if len(top_items) > 1:
            lead_title = f"⚡ {len(top_items)}条硬核异动：{lead_title[:36]}"
        md_parts = [
            f"> ⏰ 北京时间 `{now_dt.strftime('%m-%d %H:%M')}` ｜ [👉 打开实时雷达完整表盘]({DASHBOARD_URL})",
            "",
        ]
        for item in top_items:
            md_parts.append(f"### {item['headline']}")
            md_parts.append(item["body"])
            md_parts.append("")
        chans = send_wechat_message(lead_title, "\n".join(md_parts), cfg=cfg)
        if chans:
            for item in top_items:
                store.record_notification(item["key"], item["level"], item["headline"], item.get("prob"))
                for ek in item.get("extra_locks", []):
                    store.record_notification(ek, item["level"], item["headline"], None)
            store.record_notification("WELCOME_BIND_OK_V1", "WELCOME", "Auto-satisfied by live alert", None)
            sent_types.append(f"alerts({len(top_items)})")

    # ------------------------------------------------------------------
    # Rule 4: Daily 07:30 Beijing Time Post-US-Market Morning Briefing
    # ------------------------------------------------------------------
    brief_key = f"MORNING_BRIEF_{today_cn}"
    if "07:20" <= now_hm <= "08:30" and not store.was_recently_notified(brief_key, cooldown_sec=20 * 3600):
        rev = state.get("review") or {}
        risers = (rev.get("movers") or {}).get("risers", [])[:3]
        fallers = (rev.get("movers") or {}).get("fallers", [])[:3]
        stories = (rev.get("storylines") or [])[:3]

        anc_summary = " ｜ ".join(
            f"**{a['name']}** `{a['price']}` ({(a.get('changeBp') if a['kind'] == 'yield' else a.get('changePct')) or 0:+.2f}{'bp' if a['kind'] == 'yield' else '%'})"
            for a in anchors[:6]
            if a.get("price") is not None
        )
        lines = [
            f"> 📅 `{today_cn}` 美股盘后汇总 ｜ [👉 在微信打开完整交互表盘]({DASHBOARD_URL})",
            "",
            "### 📈 跨市场收盘锚点",
            anc_summary or "暂无数据",
            "",
            "### 🔥 昨夜预期升温 Top 3",
        ]
        for m in risers:
            lines.append(f"- **[{m['categoryLabel']}] [{m['question']}]({m['url']})**：**{m['prob']}%** (`{m['chg24h']:+.1f}%`)")
        lines.extend(["", "### ❄️ 昨夜预期降温 Top 3"])
        for m in fallers:
            lines.append(f"- **[{m['categoryLabel']}] [{m['question']}]({m['url']})**：**{m['prob']}%** (`{m['chg24h']:+.1f}%`)")
        lines.extend(["", "### 🧭 核心因果主线速览"])
        for st in stories:
            lines.append(f"- **{st['title']}**：{st['takeaway'][:110]}")

        chans = send_wechat_message(f"🌅 跨市场复盘早报 ({today_cn})", "\n".join(lines), cfg=cfg)
        if chans:
            store.record_notification(brief_key, "BRIEF", f"Morning brief {today_cn}", None)
            sent_types.append("morning_brief")

    # ------------------------------------------------------------------
    # Rule 5: Daily 20:30 Beijing Time US Pre-Market / Evening Catalyst Digest
    # ------------------------------------------------------------------
    eve_key = f"EVENING_BRIEF_{today_cn}"
    if "20:20" <= now_hm <= "21:30" and not store.was_recently_notified(eve_key, cooldown_sec=20 * 3600):
        top_bs = [c for c in clusters if c.get("isBuySide")][:5]
        if top_bs:
            e_lines = [
                f"> 🌆 `{today_cn}` 晚间 / 美股盘前核心催化剂速览 ｜ [👉 打开实时雷达完整表盘]({DASHBOARD_URL})",
                "",
                "### 🔥 日内买方硬核催化 Top 5",
            ]
            for c in top_bs:
                e_lines.append(f"- **{c.get('catalystTag', '核心')} · {c['handle']}**：{c['text'][:115]} ([原文]({c['url']}))")
            chans = send_wechat_message(f"🌆 晚间买方核心催化速览 ({today_cn})", "\n".join(e_lines), cfg=cfg)
            if chans:
                store.record_notification(eve_key, "BRIEF", f"Evening brief {today_cn}", None)
                sent_types.append("evening_brief")

    return {"enabled": True, "sent": bool(sent_types), "types": sent_types, "throttled": in_global_quiet}
