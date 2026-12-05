"""WeChat (PushPlus / WeCom Bot / ServerChan) smart alert & daily briefing engine with SQLite cooldown deduplication."""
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

T0_SCOOP_HANDLES = {
    "@WSJTech", "@theinformation", "@BBGTech", "@BBGMarkets", "@FTTech", "@NickTimiraos",
    "@DeItaone", "@berber_jin1", "@markgurman", "@SemiAnalysis_", "@dylan522p", "@jukan05",
    "@GavinSBaker", "@citrini", "@business", "@wallstengine", "@KobeissiLetter",
}
T0_SCOOP_TRIGGER_RE = re.compile(
    r"\b(exclusive|scoop|breaking|stalls|falling behind|falls behind|misses|falls short|cuts target|"
    r"raises|in talks|nears deal|acquisition|merger|ipo|subpoena|antitrust|probe|investigation|"
    r"ban|export|tariff|rate cut|rate hike|emergency|prepared for a new war|ceasefire|strike|missile)\b",
    re.IGNORECASE,
)
CORE_MARKET_ENTITIES_RE = re.compile(
    r"\b(openai|anthropic|spacex|xai|nvidia|nvda|tsmc|apple|microsoft|meta|google|alphabet|amazon|tesla|"
    r"broadcom|amd|fed|fomc|powell|treasury|iran|hormuz|israel|ukraine|russia|china|taiwan)\b",
    re.IGNORECASE,
)


def _http_post_json(url: str, payload: dict[str, Any], timeout: float = 10.0) -> str:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json; charset=utf-8", "User-Agent": "XPolymarketRadar/1.0"},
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

    # 1. PushPlus (Personal WeChat Official Account push, supports Markdown & group topic)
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

    # 2. WeCom (Enterprise WeChat Group Webhook Bot)
    if wecom_webhook:
        try:
            _http_post_json(
                wecom_webhook,
                {
                    "msgtype": "markdown",
                    "markdown": {"content": f"## {title}\n{markdown_body}"},
                },
            )
            sent_channels.append("WeCom")
        except Exception as exc:
            print(f"[notifier] WeCom error: {type(exc).__name__}")

    # 3. ServerChan (Turbo / SCT Personal WeChat push)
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
    return any(
        bool(creds[k])
        for k in ("pushplus_token", "wecom_webhook", "serverchan_key")
    )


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
        "触发标准（带 4 小时同主题防刷屏冷却）：",
        "- **🔴 S级·实锤共振**：T0 一手源突发报道 + 高流动性盘口赔率同步异动 (`1h ≥ 4%`)",
        "- **🟠 A级·聪明钱抢跑 / 重磅发声**：主流盘口 `1h 突变 ≥ 7%`，或特朗普/马斯克/鲍威尔/黄仁勋重磅表态",
        "- **🌅 每日早报**：每天早上 `07:30` 自动汇总美股盘后重估主线",
        "",
        sample_line,
        "",
        f"👉 [点击随时打开实时雷达网页]({DASHBOARD_URL})",
    ])
    chans = send_wechat_message("✅ X & Polymarket 雷达微信提醒测试成功", md, cfg=cfg)
    return {"ok": bool(chans), "channels": chans}


def evaluate_and_notify(state: dict[str, Any], store: Any, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate S/A-tier market events + 07:30 daily briefing, enforce 4h cooldown, and push to WeChat."""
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

    # ------------------------------------------------------------------
    # Rule 1: S-Tier Cross-Verified Resonance (Fresh news <= 90m + liquid odds jump)
    # ------------------------------------------------------------------
    for c in clusters:
        age_sec = now_ts - int(c.get("latestTs") or 0)
        if age_sec > 90 * 60:
            continue
        if c.get("handle") == "@Polymarket" and int(c.get("resonanceCount") or 1) < 2:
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

        if (vol >= 15000 or liq >= 35000) and (abs(c1h) >= 3.5 or abs(c24) >= 9.5):
            fam = full_m.get("topicFamily", full_m["id"])
            dkey = f"S_RES_{fam}"
            if not store.was_recently_notified(dkey, cooldown_sec=4 * 3600, current_prob=full_m["prob"]):
                bask_str = " / ".join(
                    f"{a['id']} {(a.get('changePct') or 0):+.2f}%"
                    for a in (full_m.get("impliedAssets") or [])[:2]
                    if a.get("changePct") is not None
                )
                triggered.append({
                    "key": dkey,
                    "level": "S",
                    "prob": full_m["prob"],
                    "headline": f"🔴【S级·推文×赔率共振】{full_m['question']}",
                    "body": (
                        f"- **盘口定价**：现报 **{full_m['prob']}%**（1h `{c1h:+.1f}%` / 24h `{c24:+.1f}%` · 24h量 `${vol:,.0f}`）\n"
                        f"- **触发消息**：{c['handle']} — {c['text'][:140]}\n"
                        + (f"- **敏感标的**：{bask_str} {full_m.get('signalHint', '')}\n" if bask_str else "")
                        + f"- [↗ 直达盘口]({full_m['url']}) ｜ [↗ 查看报道原文]({c['url']})"
                    ),
                })

    # ------------------------------------------------------------------
    # Rule 2: A1-Tier Smart-Money Odds Spike (Liquid market, 1h jump >= 6%)
    # ------------------------------------------------------------------
    for m in markets:
        vol = float(m.get("vol24h") or 0)
        liq = float(m.get("liquidity") or 0)
        c1h = float(m.get("chg1h") or 0)
        if (vol >= 35000 or liq >= 60000) and abs(c1h) >= 6.0:
            fam = m.get("topicFamily", m["id"])
            dkey = f"A_SPIKE_{fam}"
            if any(t["key"].endswith(fam) for t in triggered):
                continue
            if not store.was_recently_notified(dkey, cooldown_sec=4 * 3600, current_prob=m["prob"]):
                dir_word = "暴涨" if c1h > 0 else "跳水"
                triggered.append({
                    "key": dkey,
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
    # Rule 3: A2-Tier Heavyweight VIP Market-Moving Statement (<= 35m)
    # ------------------------------------------------------------------
    top_vips = {"特朗普", "马斯克", "鲍威尔", "美联储官员", "财长贝森特", "黄仁勋", "奥特曼", "阿莫迪(Anthropic)", "纳德拉", "皮查伊/谷歌", "Gavin Baker(买方)", "阿克曼"}
    for c in clusters:
        age_sec = now_ts - int(c.get("latestTs") or 0)
        if age_sec > 35 * 60:
            continue
        vip_names = [v["name"] for v in (c.get("vips") or []) if v.get("name") in top_vips]
        if not vip_names:
            continue
        raw_en = c.get("textEn") or c.get("text") or ""
        if raw_en.lstrip().startswith("RT @"):
            continue
        is_direct_vip_post = c.get("handle") in ("@realDonaldTrump", "@FederalReserve") or (
            c.get("handle") in ("@elonmusk", "@sama", "@DarioAmodei", "@satyanadella", "@sundarpichai", "@GavinSBaker", "@BillAckman", "@WhiteHouse")
            and (HIGH_IMPACT_VIP_KEYWORDS.search(raw_en) or CORE_MARKET_ENTITIES_RE.search(raw_en))
        )
        if is_direct_vip_post or HIGH_IMPACT_VIP_KEYWORDS.search(raw_en) or int(c.get("resonanceCount") or 1) >= 2:
            dkey = f"A_VIP_{c['id']}"
            if not store.was_recently_notified(dkey, cooldown_sec=6 * 3600):
                lm = c.get("linkedMarket")
                lm_line = f"\n- **关联盘口**：[{lm['question']}]({lm['url']}) 现报 **{lm['prob']}%** (`1h {lm['chg1h']:+.1f}%`)" if lm else ""
                triggered.append({
                    "key": dkey,
                    "level": "A",
                    "prob": None,
                    "headline": f"🎙️【重磅人物发声 · {'/'.join(vip_names)}】",
                    "body": f"- **快讯内容**：{c['text'][:165]}{lm_line}\n- [↗ 查看原文链接]({c['url']})",
                })

    # ------------------------------------------------------------------
    # Rule 3B: A3-Tier T0 First-Hand Exclusive Scoop / Multi-Wire Flash (<= 35m)
    # ------------------------------------------------------------------
    for c in clusters:
        age_sec = now_ts - int(c.get("latestTs") or 0)
        if age_sec > 35 * 60:
            continue
        dkey = f"A_SCOOP_{c['id']}"
        if any(t["key"].endswith(c["id"]) for t in triggered):
            continue
        raw_en = c.get("textEn") or c.get("text") or ""
        handle = c.get("handle", "")
        res_cnt = int(c.get("resonanceCount") or 1)
        is_t0_scoop = (handle in T0_SCOOP_HANDLES and T0_SCOOP_TRIGGER_RE.search(raw_en) and CORE_MARKET_ENTITIES_RE.search(raw_en))
        is_multi_wire = (res_cnt >= 3 and CORE_MARKET_ENTITIES_RE.search(raw_en) and (c.get("isBreaking") or T0_SCOOP_TRIGGER_RE.search(raw_en)))
        if is_t0_scoop or is_multi_wire:
            if not store.was_recently_notified(dkey, cooldown_sec=6 * 3600):
                lm = c.get("linkedMarket")
                lm_line = f"\n- **关联盘口**：[{lm['question']}]({lm['url']}) 现报 **{lm['prob']}%** (`1h {lm['chg1h']:+.1f}%`)" if lm else ""
                badge_txt = f"🚨【T0一手独家 · {handle}】" if is_t0_scoop else f"🚨【{res_cnt}源突发刷屏共振】"
                triggered.append({
                    "key": dkey,
                    "level": "A",
                    "prob": None,
                    "headline": badge_txt,
                    "body": f"- **核心内容**：{c['text'][:175]}{lm_line}\n- [↗ 查看一手原文]({c['url']})",
                })

    sent_types: list[str] = []

    # Consolidate up to 3 S/A alerts into ONE single WeChat push to avoid buzzing multiple times
    if triggered:
        top_items = triggered[:3]
        lead_title = top_items[0]["headline"].replace("🔴", "").replace("🟠", "").replace("🎙️", "").strip()
        if len(top_items) > 1:
            lead_title = f"⚡ {len(top_items)}条跨市场重大异动：{lead_title[:36]}"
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
            # Mark welcome card as already satisfied once a live alert succeeds so user isn't sent a redundant welcome card 5m later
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
    # Rule 5: One-Time Welcome Test Card on First Secret Binding!
    # ------------------------------------------------------------------
    welcome_key = "WELCOME_BIND_OK_V1"
    if not sent_types and not store.was_recently_notified(welcome_key, cooldown_sec=365 * 86400):
        top_m = markets[0] if markets else None
        sample_line = (
            f"- **当前头号活跃盘口**：[{top_m['question']}]({top_m['url']}) — 现报 **{top_m['prob']}%** (`24h {top_m['chg24h']:+.1f}%`)"
            if top_m else ""
        )
        welcome_md = "\n".join([
            "✅ **你的 X & Polymarket 跨市场雷达微信提醒已成功激活！**",
            "",
            "后续系统将在云端 24 小时自动值守（电脑关机照常运行），仅在以下高价值时刻推送，绝不刷屏：",
            "1. **🔴 S级·实锤共振**：T0 一手源突发报道 + 高流动性盘口赔率同步异动 (`1h ≥ 4%`)",
            "2. **🟠 A级·聪明钱抢跑 / 核心人物发声**：主流盘口 `1h 突变 ≥ 7%`，或特朗普/马斯克/鲍威尔/黄仁勋重磅表态",
            "3. **🌅 每日早报**：每天早上 `07:30` 左右自动发送美股盘后定价重估早报",
            "",
            sample_line,
            "",
            f"👉 [点击随时打开你的实时雷达网页]({DASHBOARD_URL})",
        ])
        chans = send_wechat_message("✅ X & Polymarket 雷达微信提醒已接通", welcome_md, cfg=cfg)
        if chans:
            store.record_notification(welcome_key, "WELCOME", "Welcome test", None)
            sent_types.append("welcome_test")

    return {"enabled": True, "sent": bool(sent_types), "types": sent_types}
