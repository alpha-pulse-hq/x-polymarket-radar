"""Live concurrent data collectors: Polymarket Gamma/CLOB, X & Tech/Macro Wires, Cross-Market Anchors."""
from __future__ import annotations

import concurrent.futures
import email.utils
import hashlib
import html
import json
import math
import os
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from typing import Any

TZ_CN = timezone(timedelta(hours=8))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

POLYMARKET_TAG_QUERIES = [
    ("economy", "fed_macro", 30),
    ("fed", "fed_macro", 20),
    ("tariffs", "fed_macro", 18),
    ("geopolitics", "geopolitics", 32),
    ("ai", "tech_ai", 25),
    ("tech", "tech_ai", 25),
    ("big-tech", "tech_ai", 25),
    ("science", "tech_ai", 15),
    ("finance", "us_stocks", 30),
    ("stocks", "us_stocks", 25),
    ("ipo", "us_stocks", 20),
    ("business", "us_stocks", 24),
    ("politics", "us_policy", 25),
]

NOISE_TITLE_PATTERNS = re.compile(
    r"\b(dota|counter-strike|valorant|league of legends|nba|nfl|mlb|nhl|premier league|champions league|"
    r"ufc|wwe|oscar|grammy|box office|bachelor|eurovision|gta|minecraft|fortnite|mrbeast|"
    r"# tweets|number of tweets|tweets from|aliens exist|jesus christ|pope|royal family|"
    r"harry potter|theme park|nuns and friars|ultra-processed|sports|soccer|tennis|f1|"
    r"serbia|serbian|romania|romanian|croatia|slovenia|bulgaria|bolivia|peru|ecuador|honduras|kosovo|"
    r"mayor of|gubernatorial|by-election|p vs np|p vs bqp|riemann|collatz|math problems|"
    r"extramarital|affair with|divorce|boyfriend|girlfriend)\b|"
    r"(what will .+ say\b|how many times will .+ say\b|how many .+ stories\b)",
    re.IGNORECASE,
)

MONTH_MAP = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12,
}
TEXT_DATE_RE = re.compile(
    r"\b(January|February|March|April|May|June|July|August|September|October|November|December|"
    r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\s+(\d{1,2})(?:,\s*(\d{4}))?\b",
    re.IGNORECASE,
)


def parse_deadline_days(end_date_iso: str, title_text: str) -> tuple[int | None, bool]:
    """Return (days_until_deadline, is_expired). Detects passed dates in title/groupItemTitle even if UMA dispute keeps market open."""
    today = datetime.now(timezone.utc).date()
    candidates = []

    if end_date_iso and len(end_date_iso) >= 10:
        try:
            ed = datetime.strptime(end_date_iso[:10], "%Y-%m-%d").date()
            candidates.append(ed)
        except ValueError:
            pass

    for m in TEXT_DATE_RE.finditer(title_text or ""):
        mon_str, day_str, yr_str = m.group(1).lower(), m.group(2), m.group(3)
        mon = MONTH_MAP.get(mon_str)
        if not mon:
            continue
        yr = int(yr_str) if yr_str else today.year
        try:
            dt_cand = datetime(yr, mon, int(day_str)).date()
            # If no year specified and month is Jan-Apr while today is Nov-Dec, assume next year
            if not yr_str and today.month >= 11 and mon <= 4:
                dt_cand = datetime(today.year + 1, mon, int(day_str)).date()
            candidates.append(dt_cand)
        except ValueError:
            pass

    if not candidates:
        return None, False

    # If any explicit deadline mentioned in the contract label has already passed by >= 1 day, mark as expired/UMA-dispute!
    earliest = min(candidates)
    if earliest < today:
        return (earliest - today).days, True

    nearest_future = min(c for c in candidates if c >= today)
    return (nearest_future - today).days, False


def format_horizon_tag(days: int | None) -> str:
    if days is None:
        return "🔭 持续定价"
    if days <= 7:
        return f"🔥 {max(days, 1)}日内落地" if days > 0 else "🔥 今日到期"
    if days <= 31:
        return f"📅 {days}日内催化"
    if days <= 95:
        return "⏳ 季度内"
    return "🔭 远期定价"


def infer_topic_family(text: str, event_id: str) -> str:
    s = (text or "").lower()
    if any(k in s for k in ("h100", "h200", "b200", "b300")) and "rental" in s:
        return "gpu_rental_curve"
    if ("jensen huang" in s or "nvidia" in s) and any(k in s for k in ("ceo", "resign", "removed", "board", "out as", "pardon", "arrest", "stake")):
        return "nvidia_governance"
    if "nvidia" in s and ("market cap" in s or "largest company" in s or "4t" in s or "5t" in s):
        return "nvidia_valuation"
    if "anthropic" in s and ("valuation" in s or "ipo" in s or "market cap" in s):
        return "anthropic_valuation"
    if "openai" in s and ("valuation" in s or "ipo" in s or "revenue" in s):
        return "openai_valuation"
    if "spacex" in s and "tesla" in s:
        return "tesla_spacex_merger"
    if "iran" in s and ("ceasefire" in s or "strike" in s or "regime" in s or "military" in s):
        return "us_israel_iran"
    if ("russia" in s or "ukraine" in s) and ("ceasefire" in s or "military" in s or "capture" in s):
        return "russia_ukraine"
    if "fed" in s and ("rate" in s or "decision" in s or "bps" in s or "cut" in s or "hike" in s):
        return "fed_rates_path"
    return f"ev_{event_id}"


def compute_impact_multiplier(text: str, cat: str) -> float:
    s = (text or "").lower()
    if any(k in s for k in (
        "fed ", "fomc", "rate cut", "rate hike", "recession", "cpi", "inflation", "tariff",
        "s&p 500", "nasdaq", "largest company", "market cap", "ipo",
        "openai", "anthropic", "nvidia", "h100", "h200", "b200", "tsmc", "asml", "tesla", "spacex", "apple", "microsoft", "meta", "google",
        "iran", "hormuz", "ukraine", "russia", "taiwan", "china", "oil", "gold", "bitcoin",
    )):
        return 1.35
    if cat in ("fed_macro", "us_stocks", "tech_ai"):
        return 1.1
    return 0.75

CATEGORY_RULES: list[tuple[str, re.Pattern[str]]] = [
    (
        "tech_ai",
        re.compile(
            r"\b(ai|openai|gpt|chatgpt|anthropic|claude|deepmind|gemini|llama|xai|grok|mistral|deepseek|"
            r"nvidia|nvda|h100|h200|b200|blackwell|rubin|tsmc|asml|amd|broadcom|avgo|intel|arm|qualcomm|"
            r"chip|semiconductor|gpu|tpu|compute|datacenter|data center|agi|llm|frontier model|rsa-2048|"
            r"encryption|quantum|robotics|humanoid|optimus|fsd|robotaxi|neuralink|blindsight|spacex|starship|"
            r"starlink|apple intelligence|vision pro|ar glasses|cyberattack|cloudflare|cloud|saas|baseten|"
            r"jensen huang|sam altman|elon musk|zuckerberg|satya nadella|sundar pichai)\b|"
            r"(算力|芯片|半导体|光刻|晶圆|存储|大模型|推理|英伟达|台积电|苹果|微软|谷歌|字节|光模块|铜连接|连接器|昇腾|液冷|交换机)",
            re.IGNORECASE,
        ),
    ),
    (
        "geopolitics",
        re.compile(
            r"\b(iran|israel|gaza|hezbollah|lebanon|syria|yemen|houthi|red sea|hormuz|ukraine|russia|putin|"
            r"zelensky|nato|taiwan|south china sea|beijing|pla|north korea|pyongyang|ceasefire|strike|missile|"
            r"nuclear|regime|invasion|military|troops|sanctions|war|pentagon|kremlin|idf|irgc|venezuela)\b|"
            r"(伊朗|以色列|俄乌|俄罗斯|乌克兰|霍尔木兹|红海|台海|停火|导弹|空袭|制裁)",
            re.IGNORECASE,
        ),
    ),
    (
        "fed_macro",
        re.compile(
            r"\b(fed|fomc|powell|miran|waller|goolsbee|bostic|barkin|ecb|boj|pboc|boe|rate cut|rate hike|"
            r"interest rate|bps|basis points|cpi|pce|ppi|inflation|nonfarm|payroll|unemployment|jobless|gdp|"
            r"recession|treasury|yield|auction|10-year|2-year|bond|dxy|dollar|fx|yen|yuan|gold|oil|wti|brent|"
            r"opec|tariff|trade war|customs|debt|deficit|imf|world bank|qe|qt|liquidity)\b|"
            r"(美联储|鲍威尔|降息|加息|通胀|非农|失业率|美债|收益率|流动性|缩表|日元|日本央行|汇率|美元|黄金|原油|衰退|宏观|关税)",
            re.IGNORECASE,
        ),
    ),
    (
        "us_stocks",
        re.compile(
            r"\b(s&p|sp500|spx|nasdaq|qqq|dow|russell|vix|wall street|stocks|equities|earnings|eps|guidance|"
            r"buyback|ipo|m&a|merger|acquisition|valuation|market cap|largest company|bull|bear|rally|selloff|"
            r"crash|correction|hedge fund|short|burry|buffett|berkshire|citi|goldman|jpmorgan|morgan stanley|"
            r"bank of america|blackrock|tesla|tsla|apple|aapl|microsoft|msft|amazon|amzn|alphabet|googl|meta|"
            r"bitcoin|btc|ethereum|eth|crypto|microstrategy|mstr|saylor|coinbase)\b|"
            r"(美股|标普|纳指|纳斯达克|道指|财报|估值|回购|做空|对冲基金|特斯拉|比特币)",
            re.IGNORECASE,
        ),
    ),
    (
        "us_policy",
        re.compile(
            r"\b(trump|white house|senate|house|congress|hearing|testif|bill|legislation|shutdown|supreme court|"
            r"scotus|doj|sec|ftc|antitrust|regulation|executive order|cabinet|treasury secretary|bessent|"
            r"lutnick|vance|rubio|doge|election|governor|democrat|republican|gop)\b",
            re.IGNORECASE,
        ),
    ),
]

TICKER_MAP = {
    "nvidia": "NVDA", "nvda": "NVDA", "jensen huang": "NVDA", "h100": "NVDA", "b200": "NVDA",
    "apple": "AAPL", "aapl": "AAPL",
    "microsoft": "MSFT", "msft": "MSFT", "openai": "MSFT",
    "alphabet": "GOOGL", "google": "GOOGL", "googl": "GOOGL", "deepmind": "GOOGL", "gemini": "GOOGL",
    "amazon": "AMZN", "amzn": "AMZN", "anthropic": "AMZN",
    "meta": "META", "zuckerberg": "META",
    "tesla": "TSLA", "tsla": "TSLA", "optimus": "TSLA", "robotaxi": "TSLA",
    "tsmc": "TSM", "asml": "ASML", "broadcom": "AVGO", "amd": "AMD", "intel": "INTC",
    "cloudflare": "NET", "palantir": "PLTR", "coinbase": "COIN", "saylor": "MSTR",
    "bitcoin": "BTC", "btc": "BTC",
    "s&p 500": "SPY", "s&p": "SPY", "nasdaq": "QQQ",
    "treasury": "UST10Y", "fed": "FED", "fomc": "FED", "powell": "FED",
    "oil": "WTI", "iran": "WTI", "hormuz": "WTI", "opec": "WTI",
    "gold": "GOLD", "tariff": "DXY",
}

CROSS_MARKET_SPECS = [
    ("ES", "ES=F", "标普500期货", "index", 2),
    ("NQ", "NQ=F", "纳指100期货", "index", 2),
    ("NVDA", "NVDA", "NVDA 英伟达", "stock", 2),
    ("VIX", "^VIX", "VIX 恐慌", "vol", 2),
    ("US10Y", "^TNX", "10Y 美债", "yield", 3),
    ("DXY", "DX-Y.NYB", "美元指数", "fx", 2),
    ("WTI", "CL=F", "WTI 原油", "commodity", 2),
    ("GOLD", "GC=F", "黄金期货", "commodity", 1),
    ("BTC", "BTC-USD", "BTC 比特币", "crypto", 0),
]

SENSITIVE_BASKET_SPECS = [
    ("SMH", "SMH", "SMH 半导体ETF", "stock", 2),
    ("TSM", "TSM", "TSM 台积电", "stock", 2),
    ("AVGO", "AVGO", "AVGO 博通", "stock", 2),
    ("MSFT", "MSFT", "MSFT 微软", "stock", 2),
    ("AMZN", "AMZN", "AMZN 亚马逊", "stock", 2),
    ("GOOGL", "GOOGL", "GOOGL 谷歌", "stock", 2),
    ("META", "META", "META", "stock", 2),
    ("TSLA", "TSLA", "TSLA 特斯拉", "stock", 2),
    ("TLT", "TLT", "TLT 20Y美债ETF", "stock", 2),
    ("XLE", "XLE", "XLE 能源ETF", "stock", 2),
    ("COIN", "COIN", "COIN Coinbase", "stock", 2),
]

BREAKING_RE = re.compile(
    r"(\bBREAKING\b|\bJUST IN\b|\bALERT\b|\bURGENT\b|\bEXCLUSIVE\b|\bFLASH\b|突发|快讯)",
    re.IGNORECASE,
)
CASHTAG_RE = re.compile(r"\$([A-Z]{2,5})\b")


def http_get(url: str, headers: dict[str, str] | None = None, timeout: float = 10.0) -> str:
    h = {"User-Agent": UA, "Accept": "application/json, application/xml, text/xml, */*"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def safe_float(v: Any, default: float | None = None) -> float | None:
    try:
        f = float(v)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def classify_text(text: str, fallback: str = "all") -> tuple[str, list[str]]:
    """Return primary category and list of secondary/matched categories."""
    matched: list[str] = []
    for cat, pat in CATEGORY_RULES:
        if pat.search(text):
            matched.append(cat)
    if matched:
        # If both tech_ai and us_stocks match, prefer tech_ai for hardware/AI product/hearing, us_stocks for broad index
        return matched[0], matched
    return (fallback if fallback != "all" else "us_stocks"), ([fallback] if fallback != "all" else [])


def is_market_relevant(text: str, specialist: bool = False) -> bool:
    if NOISE_TITLE_PATTERNS.search(text):
        return False
    if specialist:
        return True
    for _, pat in CATEGORY_RULES:
        if pat.search(text):
            return True
    return False


def extract_tickers(text: str) -> list[str]:
    found: list[str] = []
    for m in CASHTAG_RE.findall(text):
        if m not in found:
            found.append(m)
    low = text.lower()
    for kw, tk in TICKER_MAP.items():
        if kw in low and tk not in found:
            found.append(tk)
    return found[:5]


def parse_any_timestamp(raw: str | None) -> int:
    if not raw:
        return int(time.time())
    s = raw.strip()
    # ISO 8601
    try:
        iso = s.replace("Z", "+00:00")
        # Trim nanoseconds if >6 fractional digits
        iso = re.sub(r"\.(\d{6})\d+", r".\1", iso)
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    except Exception:
        pass
    # RFC 2822 (RSS pubDate)
    try:
        dt = email.utils.parsedate_to_datetime(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    except Exception:
        pass
    return int(time.time())


def ts_to_cn_iso(ts: int) -> str:
    return datetime.fromtimestamp(ts, TZ_CN).isoformat(timespec="seconds")


def clean_html_text(raw: str) -> str:
    t = re.sub(r"<[^>]+>", " ", raw or "")
    t = html.unescape(t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def smart_clip(raw: str, max_len: int = 780) -> str:
    """Clip long posts cleanly on sentence or word boundaries (never leaving trailing spaces or half-words)."""
    s = re.sub(r"\s+", " ", (raw or "")).strip()
    # Repair legacy 538-540 char mid-sentence slices that lacked terminal punctuation
    if 534 <= len(s) <= 541 and s[-1] not in ".!?。！？…）)\"'":
        pos = max(s.rfind(". "), s.rfind("。"), s.rfind("! "), s.rfind("? "))
        if pos >= 260:
            return s[: pos + 1].strip()
    if len(s) <= max_len:
        return s
    window = s[:max_len]
    min_sent_pos = int(max_len * 0.62)
    best_end = -1
    for sep in (". ", "。", "! ", "? ", "！", "？", "；", "; "):
        pos = window.rfind(sep)
        if pos >= min_sent_pos:
            cand_end = pos + (1 if sep in (". ", "! ", "? ", "; ") else len(sep))
            if cand_end > best_end:
                best_end = cand_end
    if best_end >= min_sent_pos:
        return window[:best_end].strip()
    if " " in window[int(max_len * 0.75):]:
        return window.rsplit(" ", 1)[0].rstrip(" ,;:-—") + "…"
    return window.strip() + "…"


# ---------------------------------------------------------------------------
# 1. Polymarket Collector (Gamma Events + CLOB 15m Price History)
# ---------------------------------------------------------------------------
def _fetch_pm_tag(slug: str, default_cat: str, limit: int) -> list[tuple[dict[str, Any], str]]:
    url = (
        f"https://gamma-api.polymarket.com/events?active=true&closed=false"
        f"&limit={limit}&order=volume24hr&ascending=false&tag_slug={urllib.parse.quote(slug)}"
    )
    raw = json.loads(http_get(url, timeout=11.0))
    if not isinstance(raw, list):
        return []
    return [(ev, default_cat) for ev in raw if isinstance(ev, dict)]


def _fetch_clob_history(token_id: str) -> list[dict[str, float]]:
    if not token_id:
        return []
    url = f"https://clob.polymarket.com/prices-history?market={urllib.parse.quote(token_id)}&interval=1d&fidelity=15"
    raw = json.loads(http_get(url, timeout=8.0))
    hist = raw.get("history", []) if isinstance(raw, dict) else []
    pts = []
    for item in hist:
        t = item.get("t")
        p = safe_float(item.get("p"))
        if t and p is not None:
            pts.append({"t": int(t), "p": round(p * 100.0, 2)})
    return pts


def fetch_polymarket(min_liquidity: float = 25000, min_vol24h: float = 10000) -> dict[str, Any]:
    events_by_id: dict[str, tuple[dict[str, Any], str]] = {}
    errors: list[str] = []

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futs = {pool.submit(_fetch_pm_tag, s, c, lim): s for s, c, lim in POLYMARKET_TAG_QUERIES}
        for fut, slug in futs.items():
            try:
                for ev, def_cat in fut.result():
                    eid = str(ev.get("id", ""))
                    if not eid:
                        continue
                    # Prefer more specific category over us_policy/us_stocks if already seen
                    if eid not in events_by_id or def_cat in ("tech_ai", "fed_macro", "geopolitics"):
                        events_by_id[eid] = (ev, def_cat)
            except Exception as exc:
                errors.append(f"pm:{slug}:{str(exc)[:60]}")

    candidates: list[dict[str, Any]] = []
    for eid, (ev, def_cat) in events_by_id.items():
        ev_title = str(ev.get("title") or "").strip()
        ev_slug = str(ev.get("slug") or "")
        if not ev_title or NOISE_TITLE_PATTERNS.search(ev_title):
            continue

        ev_vol24 = safe_float(ev.get("volume24hr"), 0.0) or 0.0
        ev_liq = safe_float(ev.get("liquidity"), 0.0) or 0.0
        sub_markets = ev.get("markets") if isinstance(ev.get("markets"), list) else []
        if not sub_markets:
            continue

        # Score sub-markets within this event: pick up to 2 most informative/moving outcomes
        scored_subs: list[tuple[float, dict[str, Any]]] = []
        for m in sub_markets:
            if not isinstance(m, dict) or m.get("closed") or not m.get("active", True):
                continue
            # Filter out markets halted or stuck in UMA oracle settlement disputes!
            if m.get("acceptingOrders") is False:
                continue
            uma_st = str(m.get("umaResolutionStatus") or "").lower()
            if uma_st in ("proposed", "disputed", "resolved"):
                continue

            q = str(m.get("question") or m.get("groupItemTitle") or ev_title).strip()
            if NOISE_TITLE_PATTERNS.search(q):
                continue

            group_label = str(m.get("groupItemTitle") or "").strip()
            end_date_iso = str(m.get("endDate") or ev.get("endDate") or "")[:10]
            days_left, is_expired = parse_deadline_days(end_date_iso, f"{ev_title} {group_label} {q}")
            if is_expired:
                continue

            raw_prices = m.get("outcomePrices")
            prices = json.loads(raw_prices) if isinstance(raw_prices, str) else (raw_prices or [])
            yes_p = safe_float(prices[0] if prices else m.get("lastTradePrice"), None)
            if yes_p is None:
                continue
            prob = round(yes_p * 100.0, 1)

            m_liq = safe_float(m.get("liquidityNum") or m.get("liquidity"), ev_liq) or 0.0
            m_vol24 = safe_float(m.get("volume24hr"), 0.0) or 0.0
            eff_liq = m_liq if m_liq > 0 else (ev_liq * 0.25)
            eff_vol24 = m_vol24 if m_vol24 > 0 else 0.0

            # Require real 24h trading volume (>= $2,500) on the sub-market itself so $77 ghost-volume contracts never pollute rankings
            if eff_vol24 < max(2500.0, min_vol24h * 0.25) or (eff_liq < min_liquidity and eff_vol24 < min_vol24h):
                continue

            c1h_raw = safe_float(m.get("oneHourPriceChange"), None)
            c24_raw = safe_float(m.get("oneDayPriceChange"), None)
            c1w_raw = safe_float(m.get("oneWeekPriceChange"), None)
            chg1h = round(c1h_raw * 100.0, 2) if c1h_raw is not None else 0.0
            chg24h = round(c24_raw * 100.0, 2) if c24_raw is not None else 0.0
            chg1w = round(c1w_raw * 100.0, 2) if c1w_raw is not None else 0.0

            # Skip near-zero / near-100 settled sub-outcomes unless they actually moved recently
            if (prob <= 1.2 or prob >= 98.8) and abs(chg24h) < 1.0 and abs(chg1h) < 0.5:
                continue

            raw_tids = m.get("clobTokenIds")
            tids = json.loads(raw_tids) if isinstance(raw_tids, str) else (raw_tids or [])
            yes_token = str(tids[0]) if tids else ""

            combined_text = f"{ev_title} {q}"
            cat, all_cats = classify_text(combined_text, fallback=def_cat)
            tickers = extract_tickers(combined_text)
            impact_mult = compute_impact_multiplier(combined_text, cat)
            topic_family = infer_topic_family(combined_text, eid)

            turnover = eff_vol24 / max(eff_liq, 10000.0)
            vol_weight = max(1.0, math.log10(max(eff_vol24, 1000.0)) - 3.0)
            move_mag = abs(chg1h) * 3.2 + abs(chg24h) * 1.15 + min(turnover * 2.5, 6.0)
            anomaly_score = round(move_mag * vol_weight * impact_mult, 2)

            clean_ev_title = ev_title.replace("__", f"[{group_label}]").replace("...?", f" ({group_label})?") if group_label else ev_title
            if group_label and "__" in ev_title:
                display_title = clean_ev_title
            elif group_label and group_label.lower() not in ev_title.lower() and len(sub_markets) > 1:
                display_title = f"{ev_title} · {group_label}"
            else:
                display_title = q

            item = {
                "id": str(m.get("id") or ""),
                "eventId": eid,
                "topicFamily": topic_family,
                "eventTitle": clean_ev_title,
                "eventSlug": ev_slug,
                "question": display_title,
                "rawQuestion": q,
                "groupItemTitle": group_label,
                "category": cat,
                "categories": all_cats or [cat],
                "prob": prob,
                "chg1h": chg1h,
                "chg24h": chg24h,
                "chg1w": chg1w,
                "vol24h": round(eff_vol24, 0),
                "eventVol24h": round(ev_vol24, 0),
                "liquidity": round(eff_liq, 0),
                "turnoverRatio": round(turnover, 2),
                "impactMultiplier": impact_mult,
                "anomalyScore": anomaly_score,
                "tokenId": yes_token,
                "endDate": end_date_iso,
                "horizonDays": days_left,
                "horizonTag": format_horizon_tag(days_left),
                "url": f"https://polymarket.com/event/{ev_slug}" if ev_slug else "https://polymarket.com",
                "tickers": tickers,
                "termStructure": [],
                "history": [],
                "high24h": prob,
                "low24h": prob,
                "range24h": 0.0,
            }
            sub_rank = anomaly_score + math.log10(max(eff_vol24, 100.0)) * 2.0
            scored_subs.append((sub_rank, item))

        scored_subs.sort(key=lambda x: x[0], reverse=True)
        keep_n = 2 if ev_vol24 >= 800000 else 1
        for _, chosen in scored_subs[:keep_n]:
            candidates.append(chosen)

    # Sort by anomalyScore + volume importance, then fold repetitive multi-month / multi-strike topic families!
    candidates.sort(key=lambda m: (m["anomalyScore"], m["vol24h"]), reverse=True)
    family_leads: dict[str, dict[str, Any]] = {}
    family_counts: dict[str, int] = {}
    deduped_candidates: list[dict[str, Any]] = []

    for m in candidates:
        fam = m["topicFamily"]
        cnt = family_counts.get(fam, 0)
        # Merge multi-month GPU rental curves into 1 lead card with termStructure; cap other broad families at 2 cards max
        cap = 1 if fam == "gpu_rental_curve" else 2
        if cnt < cap:
            family_counts[fam] = cnt + 1
            if cnt == 0:
                family_leads[fam] = m
            deduped_candidates.append(m)
        else:
            lead = family_leads.get(fam)
            if lead is not None and len(lead["termStructure"]) < 4:
                lead["termStructure"].append({
                    "id": m["id"],
                    "question": m["question"],
                    "questionEn": m["question"],
                    "prob": m["prob"],
                    "chg1h": m["chg1h"],
                    "chg24h": m["chg24h"],
                    "vol24h": m["vol24h"],
                    "url": m["url"],
                })

    # Ensure balanced category representation across all 5 pillars so one mega-story never crowds out Fed/Macro or US Stocks
    selected_ids: set[str] = set()
    top_markets: list[dict[str, Any]] = []
    for must_cat in ("fed_macro", "us_stocks", "tech_ai", "geopolitics", "us_policy"):
        cat_pool = [m for m in deduped_candidates if m["category"] == must_cat and m["id"] not in selected_ids]
        for m in cat_pool[:5]:
            top_markets.append(m)
            selected_ids.add(m["id"])
    for m in deduped_candidates:
        if len(top_markets) >= 48:
            break
        if m["id"] not in selected_ids:
            top_markets.append(m)
            selected_ids.add(m["id"])

    top_markets.sort(key=lambda m: (m["anomalyScore"], m["vol24h"]), reverse=True)

    # Fetch 15-min CLOB history for top 22 markets so intraday sparklines & review timelines are rich
    hist_targets = [m for m in top_markets[:22] if m.get("tokenId")]
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        f_map = {pool.submit(_fetch_clob_history, m["tokenId"]): m for m in hist_targets}
        for fut, m in f_map.items():
            try:
                pts = fut.result()
                if pts:
                    m["history"] = pts
                    vals = [p["p"] for p in pts]
                    m["high24h"] = round(max(vals), 1)
                    m["low24h"] = round(min(vals), 1)
                    m["range24h"] = round(max(vals) - min(vals), 1)
                    # Refine chg1h / chg24h from actual CLOB curve if API returned 0.0
                    latest_t = pts[-1]["t"]
                    latest_p = pts[-1]["p"]
                    if abs(m["chg1h"]) < 0.01:
                        p_1h = next((x["p"] for x in reversed(pts) if latest_t - x["t"] >= 3300), pts[0]["p"])
                        m["chg1h"] = round(latest_p - p_1h, 2)
                    if abs(m["chg24h"]) < 0.01 and len(pts) >= 4:
                        m["chg24h"] = round(latest_p - pts[0]["p"], 2)
                    # Recompute anomalyScore with refined deltas
                    vol_w = max(1.0, math.log10(max(m["vol24h"], 1000.0)) - 3.0)
                    m["anomalyScore"] = round(
                        (abs(m["chg1h"]) * 3.2 + abs(m["chg24h"]) * 1.15 + m["range24h"] * 0.4 + min(m["turnoverRatio"] * 2.5, 6.0)) * vol_w,
                        2,
                    )
            except Exception:
                pass

    top_markets.sort(key=lambda m: (m["anomalyScore"], m["vol24h"]), reverse=True)
    return {"markets": top_markets, "errors": errors}


# ---------------------------------------------------------------------------
# 2. X & Real-Time Tech/Macro/Geopolitical Wire Collector
# ---------------------------------------------------------------------------
def _fetch_bsky_source(src: dict[str, Any]) -> list[dict[str, Any]]:
    actor = src["target"]
    url = f"https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed?actor={urllib.parse.quote(actor)}&limit=15&filter=posts_no_replies"
    raw = json.loads(http_get(url, timeout=9.0))
    out: list[dict[str, Any]] = []
    for entry in raw.get("feed", []):
        if entry.get("reason"):  # skip pure reposts of unrelated accounts unless quote
            pass
        post = entry.get("post") or {}
        rec = post.get("record") or {}
        txt = str(rec.get("text") or "").strip()
        # Also include embedded external card title if text is very short
        embed = post.get("embed") or {}
        ext = embed.get("external") if isinstance(embed, dict) else None
        ext_uri = ""
        if isinstance(ext, dict):
            ext_uri = str(ext.get("uri") or "")
            ext_title = str(ext.get("title") or "").strip()
            if ext_title and ext_title.lower() not in txt.lower():
                txt = f"{txt} — {ext_title}" if txt else ext_title

        if not txt or len(txt) < 12:
            continue
        if not is_market_relevant(txt, specialist=bool(src.get("specialist"))):
            continue

        ts = parse_any_timestamp(rec.get("createdAt"))
        uri = str(post.get("uri") or "")
        rkey = uri.rsplit("/", 1)[-1] if "/" in uri else hashlib.md5(txt.encode("utf-8")).hexdigest()[:12]
        author_handle = (post.get("author") or {}).get("handle") or actor
        link = ext_uri if (ext_uri.startswith("http") and "bsky.app" not in ext_uri) else f"https://bsky.app/profile/{author_handle}/post/{rkey}"

        cat, _ = classify_text(txt, fallback=src.get("category", "all"))
        out.append({
            "id": f"bsky_{src['id']}_{rkey}",
            "sourceId": src["id"],
            "handle": src["handle"],
            "authorName": src["name"],
            "tier": src.get("tier", "T1"),
            "channel": "X Mirror" if "extwitter" in actor or src["id"].startswith("x_") else "Wire",
            "createdTs": ts,
            "createdIso": ts_to_cn_iso(ts),
            "text": clean_html_text(txt)[:520],
            "url": link,
            "category": cat,
            "isBreaking": bool(BREAKING_RE.search(txt)) or src.get("tier") == "T0",
            "tickers": extract_tickers(txt),
        })
    return out


def _fetch_trump_truth_rss(src: dict[str, Any]) -> list[dict[str, Any]]:
    xml_text = http_get(src["target"], timeout=10.0)
    root = ET.fromstring(xml_text)
    out: list[dict[str, Any]] = []
    for item in root.findall(".//item")[:25]:
        title = clean_html_text(item.findtext("title") or "")
        if re.match(r"^(Video|Image|Quote)\s+post\s+from\b", title, re.I):
            continue
        desc = clean_html_text(item.findtext("description") or "")
        txt = desc if len(desc) >= len(title) else title
        txt = re.sub(r"^RT:\s*https?://\S+\s*", "", txt).strip()
        # Skip third-party Truth Social retweets; strip self-RT prefix
        if re.match(r"^RT\s*@\s*(?!realDonaldTrump\b)\w+", txt, re.I):
            continue
        txt = re.sub(r"^RT\s*@\s*realDonaldTrump\b\s*:?\s*", "", txt, flags=re.I).strip()
        if not txt or len(txt) < 18 or txt.lower() in ("view video", "view image"):
            continue
        link = (item.findtext("link") or src["target"]).strip()
        pub = item.findtext("pubDate") or ""
        ts = parse_any_timestamp(pub)
        uid = hashlib.md5((link or txt).encode("utf-8")).hexdigest()[:14]
        cat, _ = classify_text(txt, fallback="us_policy")
        out.append({
            "id": f"trump_{uid}",
            "sourceId": src["id"],
            "handle": "@realDonaldTrump",
            "authorName": src["name"],
            "tier": "T0",
            "channel": "Truth Social",
            "createdTs": ts,
            "createdIso": ts_to_cn_iso(ts),
            "text": smart_clip(f"Donald Trump: {txt}", 640),
            "url": link,
            "category": cat,
            "isBreaking": True,
            "tickers": extract_tickers(txt),
        })
    return out


def _fetch_gnews_vip_rss(src: dict[str, Any]) -> list[dict[str, Any]]:
    xml_text = http_get(src["target"], timeout=10.0)
    root = ET.fromstring(xml_text)
    out: list[dict[str, Any]] = []
    for item in root.findall(".//item")[:20]:
        raw_title = clean_html_text(item.findtext("title") or "")
        if not raw_title or NOISE_TITLE_PATTERNS.search(raw_title) or X_FLUFF_PROMO_RE.search(raw_title) or X_OFFTOPIC_NOISE_RE.search(raw_title):
            continue
        # Google News titles end with " - Outlet Name"
        outlet = ""
        title = raw_title
        if " - " in raw_title:
            main_part, tail = raw_title.rsplit(" - ", 1)
            if 2 <= len(tail) <= 36:
                title = main_part.strip()
                outlet = tail.strip()
        link = (item.findtext("link") or src["target"]).strip()
        pub = item.findtext("pubDate") or ""
        ts = parse_any_timestamp(pub)
        uid = hashlib.md5(title.encode("utf-8")).hexdigest()[:14]
        cat, _ = classify_text(title, fallback=src.get("category", "all"))
        full_txt = f"{title} ({outlet})" if outlet else title
        out.append({
            "id": f"vip_{src['id']}_{uid}",
            "sourceId": src["id"],
            "handle": src["handle"],
            "authorName": src["name"],
            "tier": src.get("tier", "T0"),
            "channel": "VIP Wire",
            "createdTs": ts,
            "createdIso": ts_to_cn_iso(ts),
            "text": full_txt[:520],
            "url": link,
            "category": cat,
            "isBreaking": True,
            "tickers": extract_tickers(title),
        })
    return out


def _fetch_rss_source(src: dict[str, Any]) -> list[dict[str, Any]]:
    xml_text = http_get(src["target"], timeout=10.0)
    root = ET.fromstring(xml_text)
    out: list[dict[str, Any]] = []

    # RSS 2.0 <item>
    items = root.findall(".//item")
    if items:
        dc_creator_tag = "{http://purl.org/dc/elements/1.1/}creator"
        for item in items[:20]:
            title = clean_html_text(item.findtext("title") or "")
            desc = clean_html_text(item.findtext("description") or "")
            link = (item.findtext("link") or "").strip()
            pub = item.findtext("pubDate") or item.findtext("{http://purl.org/dc/elements/1.1/}date") or ""
            creators = [clean_html_text(c.text or "") for c in item.findall(dc_creator_tag) if c.text and len(c.text.strip()) < 45]
            byline = f" (By: {', '.join(creators[:2])})" if creators and src["id"].startswith("scoop_") else ""
            full_txt = title
            if desc and len(title) < 110 and src["id"] not in ("wire_techmeme", "wire_fj", "wire_zerohedge"):
                snippet = desc[:200].rsplit(" ", 1)[0]
                n_t = re.sub(r"[^a-z0-9]+", "", title.lower())
                n_s = re.sub(r"[^a-z0-9]+", "", snippet.lower())
                if n_s[:35] not in n_t:
                    full_txt = f"{title} — {snippet}"
            if byline:
                full_txt = f"{full_txt}{byline}"
            if not full_txt or not is_market_relevant(full_txt, specialist=bool(src.get("specialist"))):
                continue
            if X_FLUFF_PROMO_RE.search(full_txt) or X_OFFTOPIC_NOISE_RE.search(full_txt):
                continue
            ts = parse_any_timestamp(pub)
            uid = hashlib.md5((link or title).encode("utf-8")).hexdigest()[:14]
            cat, _ = classify_text(full_txt, fallback=src.get("category", "all"))
            is_scoop = src["id"].startswith("scoop_")
            out.append({
                "id": f"rss_{src['id']}_{uid}",
                "sourceId": src["id"],
                "handle": src["handle"],
                "authorName": src["name"],
                "tier": src.get("tier", "T1"),
                "channel": "Scoop Wire" if is_scoop else "Live Wire",
                "createdTs": ts,
                "createdIso": ts_to_cn_iso(ts),
                "text": full_txt[:520],
                "url": link or src["target"],
                "category": cat,
                "isBreaking": bool(BREAKING_RE.search(full_txt)) or is_scoop or "financialjuice" in src["target"].lower(),
                "tickers": extract_tickers(full_txt),
            })
        return out

    # Atom <entry> (e.g., The Information, The Verge)
    ns = "{http://www.w3.org/2005/Atom}"
    entries = root.findall(f".//{ns}entry")
    for entry in entries[:18]:
        title = clean_html_text(entry.findtext(f"{ns}title") or "")
        pub = entry.findtext(f"{ns}published") or entry.findtext(f"{ns}updated") or ""
        link_el = entry.find(f"{ns}link")
        link = link_el.attrib.get("href", "") if link_el is not None else ""
        author_el = entry.find(f"{ns}author/{ns}name")
        author_name = clean_html_text(author_el.text or "") if author_el is not None and author_el.text else ""
        raw_sum = clean_html_text(entry.findtext(f"{ns}summary") or entry.findtext(f"{ns}content") or "")
        raw_sum = re.sub(r"^Greetings!\s*", "", raw_sum, flags=re.I).strip()
        is_scoop = src["id"].startswith("scoop_")
        full_txt = title
        if is_scoop and raw_sum and raw_sum.lower() not in title.lower():
            snippet = raw_sum[:190].rsplit(" ", 1)[0]
            full_txt = f"{title} — {snippet}"
        if is_scoop and author_name:
            full_txt = f"{full_txt} (By: {author_name})"
        if not title or not is_market_relevant(full_txt, specialist=bool(src.get("specialist"))):
            continue
        ts = parse_any_timestamp(pub)
        uid = hashlib.md5((link or title).encode("utf-8")).hexdigest()[:14]
        cat, _ = classify_text(full_txt, fallback=src.get("category", "tech_ai"))
        out.append({
            "id": f"atom_{src['id']}_{uid}",
            "sourceId": src["id"],
            "handle": src["handle"],
            "authorName": src["name"],
            "tier": src.get("tier", "T2"),
            "channel": "Scoop Wire" if is_scoop else "Tech Wire",
            "createdTs": ts,
            "createdIso": ts_to_cn_iso(ts),
            "text": full_txt[:520],
            "url": link or src["target"],
            "category": cat,
            "isBreaking": bool(BREAKING_RE.search(full_txt)) or is_scoop,
            "tickers": extract_tickers(full_txt),
        })
    return out


X_FLUFF_PROMO_RE = re.compile(
    r"(side note:\s*our account|comment section|follow us for|subscribe to our|link in bio|"
    r"looking forward to joining\s+@|tune in (?:at|today|sunday|monday)|catch me on|listen to |"
    r"on this episode|in this episode|new podcast|new episode|unusual bets|power on podcast|"
    r"on books|best books|book review|\bopinion\s*\||\bopinion:|op-ed|hands-on with|product\s*\(red\)|"
    r"new voices|this weekend to explain|for generations, not quarters|fills new towers|"
    r"check out my (?:video|youtube)|\bgiveaway\b|good morning everyone|happy (?:friday|weekend|thanksgiving|holidays)|"
    r"favorite scene from|wolf of wall street|i regret to inform you|^pod!+$|sex dolls?|romantic companion|"
    r"how .* changed my life|up wing story)",
    re.IGNORECASE,
)

X_OFFTOPIC_NOISE_RE = re.compile(
    r"\b(fort hood|nidal hasan|firing squad|execution stay|death penalty|murder trial|serial killer|"
    r"sex offender|ethnicity of the victim|school board|noncitizen parents|charitable gift|"
    r"dmv\s*[\"']?glitch|voter roll|ballots came from|ballots cast|city council|mayor of|"
    r"oscars|grammys|super bowl|touchdown|\bnba\b|\bnfl\b|\bmlb\b|\bufc\b|rogan|taylor swift|kardashian)\b",
    re.IGNORECASE,
)

THEO_AI_STRICT_RE = re.compile(
    r"\b(ai|openai|gpt|o1|o3|o4|claude|anthropic|gemini|deepseek|qwen|llama|grok|xai|cursor|"
    r"agent|agents|benchmark|nvidia|nvda|gpu|h100|b200|tpu|trainium|inference|token|tokens|"
    r"model|models|llm|apple|google|microsoft|meta|amazon|aws|cloudflare|valuation|funding|ipo)\b",
    re.IGNORECASE,
)

POLICY_MARKET_STRICT_RE = re.compile(
    r"\b(tariff|tariffs|trade|china|iran|russia|ukraine|israel|taiwan|hormuz|sanction|sanctions|"
    r"export control|chip|ai|nvidia|openai|tesla|fed|fomc|powell|bessent|lutnick|rate|rates|"
    r"tax|taxes|budget|debt ceiling|shutdown|treasury|dollar|oil|energy|lng|pipeline|antitrust|sec|doj|ftc|ipo|merger)\b",
    re.IGNORECASE,
)


def _count_cjk(s: str) -> int:
    return len(re.findall(r"[\u4e00-\u9fff]", s or ""))


def get_adaptive_x_ttl_sec() -> int:
    """Market-hours adaptive polling cadence (Beijing Time) to cut off-hours X API spend by ~95%."""
    now_cn = datetime.now(TZ_CN)
    wd = now_cn.weekday()  # 0=Mon ... 5=Sat, 6=Sun
    hm = now_cn.hour + now_cn.minute / 60.0
    # Weekend market closed: Sat 06:00 CST -> Mon 06:00 CST => poll once per 60m
    if (wd == 5 and hm >= 6.0) or (wd == 6) or (wd == 0 and hm < 6.0):
        return 3600
    # US Pre-market + Regular Trading Hours (19:30 -> 05:00 CST) => poll every 15m
    if hm >= 19.5 or hm < 5.0:
        return 900
    # Asian / European daytime => poll every 30m
    return 1800


def _parse_and_filter_x_tweet(t: dict[str, Any], src: dict[str, Any]) -> dict[str, Any] | None:
    username = src.get("xHandle") or src["target"].lstrip("@")
    uname_low = username.lower()

    if t.get("isRetweet"):
        return None
    raw_txt = clean_html_text(str(t.get("text") or ""))
    if not raw_txt or raw_txt.lstrip().startswith("RT @"):
        return None
    if t.get("isReply"):
        reply_to = str(t.get("inReplyToUsername") or "").strip().lower()
        if reply_to and reply_to != uname_low:
            return None

    art = t.get("article") if isinstance(t.get("article"), dict) else None
    art_title = clean_html_text(str(art.get("title") or "")) if art else ""
    art_prev = clean_html_text(str(art.get("preview_text") or "")) if art else ""

    stripped_core = re.sub(r"https?://\S+", "", raw_txt)
    stripped_core = re.sub(r"^(@\w+\s*)+", "", stripped_core).strip()
    cjk_n = _count_cjk(stripped_core)

    if art_title:
        txt = f"【深度长文】{art_title}"
        if art_prev and art_prev.lower() not in art_title.lower():
            txt = f"{txt} — {art_prev[:220]}"
        elif stripped_core and stripped_core.lower() not in art_title.lower():
            txt = f"{txt} — {stripped_core[:180]}"
    else:
        txt = stripped_core or raw_txt
        qt = t.get("quoted_tweet") if isinstance(t.get("quoted_tweet"), dict) else None
        if qt:
            if len(stripped_core) < 28 and cjk_n < 12:
                return None
            qt_author = ((qt.get("author") or {}).get("userName") or "").strip()
            qt_txt = re.sub(r"https?://\S+", "", clean_html_text(str(qt.get("text") or ""))).strip()
            if qt_txt and len(txt) < 360:
                prefix_q = f"@{qt_author}: " if qt_author else ""
                txt = f"{txt} （评 {prefix_q}{qt_txt[:110]}）"
        else:
            if len(stripped_core) < 32 and cjk_n < 14:
                return None

    if X_FLUFF_PROMO_RE.search(txt) or X_OFFTOPIC_NOISE_RE.search(txt):
        return None

    # Domain-specific buy-side guardrails
    if uname_low == "theo":
        if not THEO_AI_STRICT_RE.search(txt):
            return None
    elif uname_low in ("trumpdailyposts", "whitehouse", "sentdefender", "billackman"):
        if not POLICY_MARKET_STRICT_RE.search(txt):
            return None
    elif not src.get("specialist", True) and cjk_n < 10:
        if not is_market_relevant(txt, specialist=False):
            return None

    tid = str(t.get("id") or hashlib.md5(txt.encode("utf-8")).hexdigest()[:12])
    ts = parse_any_timestamp(t.get("createdAt"))
    cat, _ = classify_text(txt, fallback=src.get("category", "all"))
    return {
        "id": f"x_{username}_{tid}",
        "sourceId": src["id"],
        "handle": f"@{username}",
        "authorName": src["name"],
        "tier": src.get("tier", "T1"),
        "channel": "X 原生直连",
        "createdTs": ts,
        "createdIso": ts_to_cn_iso(ts),
        "text": smart_clip(txt, 780),
        "url": t.get("url") or f"https://x.com/{username}/status/{tid}",
        "category": cat,
        "isBreaking": bool(BREAKING_RE.search(txt)) or username in ("DeItaone", "wallstengine") or "scoop" in txt.lower(),
        "tickers": extract_tickers(txt),
    }


CLOUD_LIVE_JSON_URL = "https://raw.githubusercontent.com/alpha-pulse-hq/x-polymarket-radar/refs/heads/live-data/radar-data.json"


def _try_reuse_cloud_live_x_posts(
    x_sources: list[dict[str, Any]],
    now_ts: int,
    max_age_sec: int = 2400,
    store: Any = None,
) -> tuple[list[dict[str, Any]], dict[str, int]] | None:
    """Pull already-fetched X posts from cloud `live-data` feed for 0 API credits on local desktop & static builders."""
    try:
        raw = json.loads(http_get(f"{CLOUD_LIVE_JSON_URL}?t={now_ts}", timeout=4.5))
        snap_ts = parse_any_timestamp(raw.get("fetchedAt"))
        if not raw.get("fetchedAt") or (now_ts - snap_ts) > max_age_sec:
            return None
        src_by_handle = {s["handle"].lower(): s for s in x_sources}
        imported: list[dict[str, Any]] = []
        cnt_by_sid: dict[str, int] = {}
        seen_ids: set[str] = set()
        zh_seed_rows: list[tuple[str, str, str]] = []

        for c in raw.get("clusters", []):
            sub_list = c.get("sources") or [c]
            for sp in sub_list:
                h_low = str(sp.get("handle") or "").lower()
                src = src_by_handle.get(h_low)
                if not src:
                    continue
                txt_en = smart_clip(str(sp.get("textEn") or sp.get("text") or ""), 780)
                if not txt_en:
                    continue
                txt_zh = str(sp.get("text") or "").strip()
                core_zh = re.sub(r"(\(\s*(?:记者|By)\s*[:：][^)]*\)|（\s*(?:记者|By)\s*[:：][^）]*）|【[^】]+】|https?://\S+)", " ", txt_zh)
                cjk_cnt = _count_cjk(core_zh)
                lat_cnt = len(re.findall(r"[A-Za-z]", core_zh))
                if store is not None and txt_zh and txt_zh != txt_en and cjk_cnt >= 4 and cjk_cnt >= lat_cnt * 0.15:
                    zh_seed_rows.append((hashlib.sha1(txt_en.encode("utf-8")).hexdigest(), txt_en, txt_zh))
                url = str(sp.get("url") or c.get("url") or "")
                uid = hashlib.md5((url or txt_en).encode("utf-8")).hexdigest()[:12]
                pid = f"x_{src.get('xHandle') or src['target']}_{uid}"
                if pid in seen_ids:
                    continue
                seen_ids.add(pid)
                c_ts = int(sp.get("createdTs") or c.get("latestTs") or snap_ts)
                cat, _ = classify_text(txt_en, fallback=src.get("category", "all"))
                imported.append({
                    "id": pid,
                    "sourceId": src["id"],
                    "handle": src["handle"],
                    "authorName": src["name"],
                    "tier": src.get("tier", "T1"),
                    "channel": "X 原生直连",
                    "createdTs": c_ts,
                    "createdIso": sp.get("createdIso") or c.get("latestIso") or ts_to_cn_iso(c_ts),
                    "text": txt_en,
                    "url": url,
                    "category": cat,
                    "isBreaking": bool(BREAKING_RE.search(txt_en)) or h_low in ("@deitaone", "@wallstengine"),
                    "tickers": extract_tickers(txt_en),
                })
                cnt_by_sid[src["id"]] = cnt_by_sid.get(src["id"], 0) + 1
        if store is not None and zh_seed_rows:
            try:
                store.save_translations(zh_seed_rows)
            except Exception:
                pass
        if imported:
            return imported, cnt_by_sid
    except Exception:
        pass
    return None


def _fetch_x_batched_incremental(
    x_sources: list[dict[str, Any]],
    twitterapi_io_key: str,
    store: Any = None,
    force_poll: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, tuple[str, int, str | None]]]:
    """Batch 12 handles per single OR query + since_time cursor => cuts API credits by ~95%."""
    out_posts: list[dict[str, Any]] = []
    status_by_id: dict[str, tuple[str, int, str | None]] = {}
    if not x_sources:
        return out_posts, status_by_id

    now_ts = int(time.time())
    adaptive_ttl = 180 if force_poll else get_adaptive_x_ttl_sec()
    skip_env = os.environ.get("SKIP_PAID_X_POLL") == "1"
    is_cloud_patrol = os.environ.get("PUBLISH_LIVE_DATA_BRANCH") == "1"

    total_cached = 0
    cached_by_id: dict[str, int] = {}
    if store is not None:
        for s in x_sources:
            c = store.count_recent_posts_for_source(s["id"], hours=72.0)
            cached_by_id[s["id"]] = c
            total_cached += c

    # Zero-double-spend guard: local desktop app & static builders reuse fresh cloud `live-data` X posts for $0!
    has_custom_local = any(s.get("custom") for s in x_sources)
    if (not is_cloud_patrol) and (skip_env or not has_custom_local):
        reused = _try_reuse_cloud_live_x_posts(x_sources, now_ts, max_age_sec=86400 if skip_env else 2400, store=store)
        if reused is not None:
            imp_posts, imp_cnts = reused
            for s in x_sources:
                sid = s["id"]
                tot = max(cached_by_id.get(sid, 0), imp_cnts.get(sid, 0))
                status_by_id[sid] = ("ok", tot, None)
            return imp_posts, status_by_id

    def _inject_free_failovers() -> None:
        failover_specs: list[tuple[str, str, str, str, str, str]] = [
            ("x_unusual_whales", "@unusual_whales", "Unusual Whales · 期权异动与突发流", "T1", "bsky", "unusualwhales.bsky.social"),
            ("x_nicktimiraos", "@NickTimiraos", "Nick Timiraos · 华尔街日报「新美联储通讯社」", "T0", "bsky", "nicktimiraos.bsky.social"),
            ("x_wsjtech", "@WSJTech", "华尔街日报科技首发 (WSJ Tech)", "T0", "rss", "https://feeds.content.dowjones.io/public/rss/RSSWSJD"),
            ("x_citrini", "@citrini", "Citrini Research · 全球主题与AI宏观多空", "T0", "rss", "https://www.citriniresearch.com/feed"),
            ("wire_reuters_live", "@Reuters", "路透社全球财经与地缘专线 (Reuters)", "T0", "bsky", "reuters.com"),
            ("wire_politico_live", "@politico", "Politico · 白宫国会与关税监管专线", "T1", "bsky", "politico.com"),
            ("wire_cnbc_live", "@CNBC", "CNBC · 美股盘中与华尔街快讯", "T1", "bsky", "cnbc.com"),
        ]
        def _run_failover(spec: tuple[str, str, str, str, str, str]) -> tuple[str, str, str, str, list[dict[str, Any]]]:
            sid, handle, name, tier, fkind, target = spec
            existing = next((x for x in x_sources if x["id"] == sid or x["handle"].lower() == handle.lower()), None)
            cat_fb = existing.get("category", "all") if existing else ("geopolitics" if "reuters" in sid else ("us_policy" if "politico" in sid else "us_stocks"))
            syn_src = {
                "id": existing["id"] if existing else sid,
                "handle": existing["handle"] if existing else handle,
                "name": existing["name"] if existing else name,
                "tier": existing.get("tier", tier) if existing else tier,
                "kind": fkind,
                "target": target,
                "category": cat_fb,
                "specialist": True,
            }
            try:
                res = _fetch_bsky_source(syn_src) if fkind == "bsky" else _fetch_rss_source(syn_src)
                return syn_src["id"], syn_src["handle"], syn_src["name"], syn_src["tier"], res
            except Exception:
                return syn_src["id"], syn_src["handle"], syn_src["name"], syn_src["tier"], []

        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as fpool:
            for f_sid, f_handle, f_name, f_tier, f_items in fpool.map(_run_failover, failover_specs):
                if f_items:
                    out_posts.extend(f_items)
                    status_by_id[f_sid] = ("ok", len(f_items), None)
                    if not any(s["id"] == f_sid for s in x_sources):
                        x_sources.append({"id": f_sid, "handle": f_handle, "name": f_name, "tier": f_tier, "kind": "x_direct"})

    if skip_env or not twitterapi_io_key:
        for s in x_sources:
            c_cnt = cached_by_id.get(s["id"], 0)
            if c_cnt > 0:
                status_by_id[s["id"]] = ("ok", c_cnt, None)
        _inject_free_failovers()
        return out_posts, status_by_id

    src_by_low: dict[str, dict[str, Any]] = {
        (s.get("xHandle") or s["target"].lstrip("@")).lower(): s for s in x_sources
    }
    chunks = [x_sources[i : i + 12] for i in range(0, len(x_sources), 12)]

    def poll_chunk(idx_and_chunk: tuple[int, list[dict[str, Any]]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str | None, bool]:
        idx, chunk = idx_and_chunk
        bkey = f"__x_batch_v2_{idx}__"
        last_ts = store.get_source_last_poll(bkey) if store is not None else 0
        chunk_cached = sum(cached_by_id.get(s["id"], 0) for s in chunk)
        if last_ts > 0 and (now_ts - last_ts) < adaptive_ttl and chunk_cached > 0:
            return chunk, [], None, True

        since_ts = max(last_ts - 45, now_ts - 6 * 3600) if last_ts > 0 else (now_ts - 18 * 3600)
        or_clause = " OR ".join(f"from:{s.get('xHandle') or s['target'].lstrip('@')}" for s in chunk)
        q = f"({or_clause}) since_time:{since_ts} -filter:nativeretweets -filter:replies"
        url = f"https://api.twitterapi.io/twitter/tweet/advanced_search?queryType=Latest&query={urllib.parse.quote(q)}"
        try:
            raw = json.loads(http_get(url, headers={"X-API-Key": twitterapi_io_key}, timeout=12.0))
            tweets = raw.get("tweets") or (raw.get("data") or {}).get("tweets") or []
            parsed: list[dict[str, Any]] = []
            for tw in tweets:
                au = str(((tw.get("author") or {}).get("userName") or "")).strip().lower()
                src = src_by_low.get(au)
                if not src:
                    continue
                item = _parse_and_filter_x_tweet(tw, src)
                if item:
                    parsed.append(item)
            if store is not None:
                store.set_source_last_poll(bkey, now_ts)
            return chunk, parsed, None, False
        except Exception as exc:
            return chunk, [], str(exc)[:80], False

    any_410_discontinued = False
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        for chunk, items, err, from_cache in pool.map(poll_chunk, enumerate(chunks)):
            out_posts.extend(items)
            if err and ("410" in err or "discontinued" in err.lower()):
                any_410_discontinued = True
            new_cnt_by_sid: dict[str, int] = {}
            for it in items:
                new_cnt_by_sid[it["sourceId"]] = new_cnt_by_sid.get(it["sourceId"], 0) + 1
            for s in chunk:
                sid = s["id"]
                tot = cached_by_id.get(sid, 0) + new_cnt_by_sid.get(sid, 0)
                if err:
                    status_by_id[sid] = ("ok" if tot > 0 else "error", tot, None if tot > 0 else err)
                else:
                    status_by_id[sid] = ("ok", tot, None)

    if any_410_discontinued:
        _inject_free_failovers()

    return out_posts, status_by_id

    if x_bearer_token:
        q = urllib.parse.quote(f"from:{username} -is:retweet")
        url = f"https://api.x.com/2/tweets/search/recent?query={q}&max_results=10&tweet.fields=created_at"
        raw = json.loads(http_get(url, headers={"Authorization": f"Bearer {x_bearer_token}"}, timeout=10.0))
        for t in raw.get("data", []):
            txt = clean_html_text(str(t.get("text") or ""))
            tid = str(t.get("id") or "")
            ts = parse_any_timestamp(t.get("created_at"))
            cat, _ = classify_text(txt, fallback=src.get("category", "all"))
            out.append({
                "id": f"x_{username}_{tid}",
                "sourceId": src["id"],
                "handle": f"@{username}",
                "authorName": src["name"],
                "tier": src.get("tier", "T1"),
                "channel": "X API v2",
                "createdTs": ts,
                "createdIso": ts_to_cn_iso(ts),
                "text": txt[:520],
                "url": f"https://x.com/{username}/status/{tid}",
                "category": cat,
                "isBreaking": bool(BREAKING_RE.search(txt)) or src.get("tier") == "T0",
                "tickers": extract_tickers(txt),
            })
    return out


def fetch_x_and_wires(config: dict[str, Any], store: Any = None, force_x_poll: bool = False) -> dict[str, Any]:
    t_key = str(config.get("twitterApiIoKey") or os.environ.get("TWITTERAPI_IO_KEY") or "").strip()
    x_tok = str(config.get("xBearerToken") or os.environ.get("X_BEARER_TOKEN") or "").strip()
    sources = [s for s in config.get("sources", []) if s.get("enabled", True) and s.get("kind") != "bsky"]

    x_sources = [s for s in sources if s.get("kind") == "x_direct"]
    non_x_sources = [s for s in sources if s.get("kind") != "x_direct"]

    posts: list[dict[str, Any]] = []
    status_map: dict[str, dict[str, Any]] = {}

    def run_non_x(src: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]], str | None]:
        kind = src.get("kind", "rss")
        try:
            if kind == "trump_rss":
                res = _fetch_trump_truth_rss(src)
            elif kind == "gnews_rss":
                res = _fetch_gnews_vip_rss(src)
            elif kind == "rss":
                res = _fetch_rss_source(src)
            else:
                res = []
            return src, res, None
        except Exception as exc:
            return src, [], str(exc)[:80]

    # Run free RSS/Atom feeds concurrently alongside 3-chunk batched incremental X query
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        non_x_futs = [pool.submit(run_non_x, s) for s in non_x_sources]
        if x_sources:
            if t_key:
                x_fut = pool.submit(_fetch_x_batched_incremental, x_sources, t_key, store, force_x_poll)
            else:
                x_fut = None
        else:
            x_fut = None

        for fut in non_x_futs:
            src, items, err = fut.result()
            posts.extend(items)
            status_map[src["id"]] = {
                "id": src["id"],
                "handle": src["handle"],
                "name": src["name"],
                "tier": src.get("tier", "T1"),
                "kind": src.get("kind"),
                "count": len(items),
                "status": "error" if err else "ok",
                "error": err,
            }

        if x_sources:
            if x_fut is not None:
                x_items, x_st_map = x_fut.result()
                posts.extend(x_items)
                for s in x_sources:
                    st_code, cnt, err = x_st_map.get(s["id"], ("ok", 0, None))
                    status_map[s["id"]] = {
                        "id": s["id"],
                        "handle": s["handle"],
                        "name": s["name"],
                        "tier": s.get("tier", "T1"),
                        "kind": "x_direct",
                        "count": cnt,
                        "status": st_code,
                        "error": err,
                    }
            elif x_tok:
                for s in x_sources:
                    try:
                        uname = s.get("xHandle") or s["target"].lstrip("@")
                        q = urllib.parse.quote(f"from:{uname} -is:retweet")
                        url = f"https://api.x.com/2/tweets/search/recent?query={q}&max_results=10&tweet.fields=created_at"
                        raw = json.loads(http_get(url, headers={"Authorization": f"Bearer {x_tok}"}, timeout=10.0))
                        items = []
                        for t in raw.get("data", []):
                            txt = clean_html_text(str(t.get("text") or ""))
                            if len(txt) < 28 or X_FLUFF_PROMO_RE.search(txt) or X_OFFTOPIC_NOISE_RE.search(txt):
                                continue
                            tid = str(t.get("id") or "")
                            ts = parse_any_timestamp(t.get("created_at"))
                            cat, _ = classify_text(txt, fallback=s.get("category", "all"))
                            items.append({
                                "id": f"x_{uname}_{tid}",
                                "sourceId": s["id"],
                                "handle": f"@{uname}",
                                "authorName": s["name"],
                                "tier": s.get("tier", "T1"),
                                "channel": "X API v2",
                                "createdTs": ts,
                                "createdIso": ts_to_cn_iso(ts),
                                "text": txt[:520],
                                "url": f"https://x.com/{uname}/status/{tid}",
                                "category": cat,
                                "isBreaking": bool(BREAKING_RE.search(txt)) or s.get("tier") == "T0",
                                "tickers": extract_tickers(txt),
                            })
                        posts.extend(items)
                        status_map[s["id"]] = {"id": s["id"], "handle": s["handle"], "name": s["name"], "tier": s.get("tier", "T1"), "kind": "x_direct", "count": len(items), "status": "ok", "error": None}
                    except Exception as exc:
                        status_map[s["id"]] = {"id": s["id"], "handle": s["handle"], "name": s["name"], "tier": s.get("tier", "T1"), "kind": "x_direct", "count": 0, "status": "error", "error": str(exc)[:80]}
            else:
                for s in x_sources:
                    status_map[s["id"]] = {
                        "id": s["id"],
                        "handle": s["handle"],
                        "name": s["name"],
                        "tier": s.get("tier", "T1"),
                        "kind": "x_direct",
                        "count": 0,
                        "status": "standby",
                        "error": None,
                    }

    source_status = [status_map[s["id"]] for s in sources if s["id"] in status_map]

    # Keep posts within last 72h and sort newest first
    cutoff = int(time.time() - 72 * 3600)
    fresh = [p for p in posts if p["createdTs"] >= cutoff]
    fresh.sort(key=lambda x: x["createdTs"], reverse=True)
    return {"posts": fresh, "sourceStatus": source_status}


# ---------------------------------------------------------------------------
# 3. Cross-Market Reaction Anchors (Yahoo Finance 15m/1d)
# ---------------------------------------------------------------------------
def _fetch_one_anchor(spec: tuple[str, str, str, str, int]) -> dict[str, Any]:
    ident, symbol, name, kind, decimals = spec
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol, safe='')}?interval=15m&range=1d"
    raw = json.loads(http_get(url, timeout=9.0))
    result = (raw.get("chart") or {}).get("result")
    if not result:
        raise ValueError("empty chart")
    data = result[0]
    meta = data.get("meta") or {}
    price = safe_float(meta.get("regularMarketPrice"))
    prev = safe_float(meta.get("previousClose") or meta.get("chartPreviousClose"))
    if price is None:
        raise ValueError("missing price")

    ts_list = data.get("timestamp") or []
    closes = ((data.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    series = []
    for t, v in zip(ts_list, closes):
        fv = safe_float(v)
        if fv is not None:
            series.append({"t": int(t), "v": round(fv, decimals + 1)})

    chg = (price - prev) if prev is not None else None
    chg_pct = ((price / prev - 1.0) * 100.0) if (prev and prev != 0) else None
    chg_bp = (chg * 100.0) if (kind == "yield" and chg is not None) else None

    return {
        "id": ident,
        "symbol": symbol,
        "name": name,
        "kind": kind,
        "decimals": decimals,
        "price": round(price, decimals),
        "change": round(chg, decimals) if chg is not None else None,
        "changePct": round(chg_pct, 2) if chg_pct is not None else None,
        "changeBp": round(chg_bp, 1) if chg_bp is not None else None,
        "series": series[-36:],
        "url": f"https://finance.yahoo.com/quote/{urllib.parse.quote(symbol, safe='')}/",
        "error": None,
    }


def fetch_cross_market() -> list[dict[str, Any]]:
    def safe_one(spec: tuple[str, str, str, str, int]) -> dict[str, Any]:
        try:
            return _fetch_one_anchor(spec)
        except Exception as exc:
            ident, symbol, name, kind, decimals = spec
            return {
                "id": ident,
                "symbol": symbol,
                "name": name,
                "kind": kind,
                "decimals": decimals,
                "price": None,
                "change": None,
                "changePct": None,
                "changeBp": None,
                "series": [],
                "url": f"https://finance.yahoo.com/quote/{urllib.parse.quote(symbol, safe='')}/",
                "error": str(exc)[:60],
            }

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        return list(pool.map(safe_one, CROSS_MARKET_SPECS))


def fetch_sensitive_baskets() -> dict[str, dict[str, Any]]:
    def safe_one(spec: tuple[str, str, str, str, int]) -> tuple[str, dict[str, Any]]:
        ident = spec[0]
        try:
            q = _fetch_one_anchor(spec)
            q.pop("series", None)
            return ident, q
        except Exception as exc:
            return ident, {"id": ident, "symbol": spec[1], "name": spec[2], "price": None, "changePct": None, "error": str(exc)[:40]}

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        return dict(pool.map(safe_one, SENSITIVE_BASKET_SPECS))
