"""SQLite local archive & configuration store for X + Polymarket Radar."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

TZ_CN = timezone(timedelta(hours=8))
DB_LOCK = threading.Lock()

DEFAULT_SOURCES = [
    # Tier-0 First-Hand Scoop Wires (0-second publisher feeds: WSJ Tech, The Information, Bloomberg, FT)
    {
        "id": "scoop_wsj_tech",
        "handle": "@WSJTech",
        "name": "华尔街日报科技一手独家 (Berber Jin等)",
        "tier": "T0",
        "kind": "rss",
        "target": "https://feeds.content.dowjones.io/public/rss/RSSWSJD",
        "xHandle": "WSJTech",
        "category": "tech_ai",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "scoop_theinformation",
        "handle": "@theinformation",
        "name": "The Information · 硅谷内幕首发",
        "tier": "T0",
        "kind": "rss",
        "target": "https://www.theinformation.com/feed",
        "xHandle": "theinformation",
        "category": "tech_ai",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "scoop_bloomberg_tech",
        "handle": "@BBGTech",
        "name": "彭博科技一手专线 (Bloomberg Tech)",
        "tier": "T0",
        "kind": "rss",
        "target": "https://feeds.bloomberg.com/technology/news.rss",
        "xHandle": "technology",
        "category": "tech_ai",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "scoop_bloomberg_mkts",
        "handle": "@BBGMarkets",
        "name": "彭博全球市场一手专线",
        "tier": "T0",
        "kind": "rss",
        "target": "https://feeds.bloomberg.com/markets/news.rss",
        "xHandle": "markets",
        "category": "us_stocks",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "scoop_ft_tech",
        "handle": "@FTTech",
        "name": "英国金融时报科技一手专线",
        "tier": "T0",
        "kind": "rss",
        "target": "https://www.ft.com/technology?format=rss",
        "xHandle": "FT",
        "category": "tech_ai",
        "specialist": True,
        "enabled": True,
    },
    # VIP Leader Direct & Speech Streams (T0 Top Priority)
    {
        "id": "vip_trump_truth",
        "handle": "@realDonaldTrump",
        "name": "特朗普 Truth Social 实时原帖",
        "tier": "T0",
        "kind": "trump_rss",
        "target": "https://trumpstruth.org/feed",
        "xHandle": "realDonaldTrump",
        "category": "us_policy",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "vip_musk_tech",
        "handle": "@TechTitans",
        "name": "黄仁勋/库克/苏姿丰公开发言专线",
        "tier": "T0",
        "kind": "gnews_rss",
        "target": "https://news.google.com/rss/search?q=when:24h+(%22Jensen+Huang%22+OR+%22Lisa+Su%22+OR+%22Tim+Cook%22+OR+%22Mark+Zuckerberg%22)+AND+(says+OR+warns+OR+testimony+OR+chip+OR+GPU+OR+AI+OR+China+OR+demand+OR+guidance)&hl=en-US&gl=US&ceid=US:en",
        "xHandle": "TechTitans",
        "category": "tech_ai",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "vip_fed_speeches",
        "handle": "@FederalReserve",
        "name": "美联储官员讲话与官方声明",
        "tier": "T0",
        "kind": "rss",
        "target": "https://www.federalreserve.gov/feeds/press_all.xml",
        "xHandle": "federalreserve",
        "category": "fed_macro",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "vip_wallstreet",
        "handle": "@FinanceTitans",
        "name": "鲍威尔/财长贝森特/戴蒙重磅表态专线",
        "tier": "T0",
        "kind": "gnews_rss",
        "target": "https://news.google.com/rss/search?q=when:24h+(%22Jerome+Powell%22+OR+%22Scott+Bessent%22+OR+%22Howard+Lutnick%22+OR+%22Jamie+Dimon%22)+AND+(rate+OR+Fed+OR+inflation+OR+tariff+OR+treasury+OR+dollar+OR+recession+OR+economy+OR+yields)&hl=en-US&gl=US&ceid=US:en",
        "xHandle": "FinanceTitans",
        "category": "fed_macro",
        "specialist": True,
        "enabled": True,
    },
    # Specialist Official Breaking Wires (RSS/Atom, zero X mirrors)
    {
        "id": "wire_fj",
        "handle": "@FinancialJuice",
        "name": "FinancialJuice · 全球宏观交易台快讯",
        "tier": "T1",
        "kind": "rss",
        "target": "https://www.financialjuice.com/feed.ashx?xy=rss",
        "xHandle": "FinancialJuice",
        "category": "fed_macro",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "wire_techmeme",
        "handle": "@Techmeme",
        "name": "Techmeme · 硅谷重大科技快讯",
        "tier": "T1",
        "kind": "rss",
        "target": "https://www.techmeme.com/feed.xml",
        "xHandle": "Techmeme",
        "category": "tech_ai",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "wire_zerohedge",
        "handle": "@zerohedge",
        "name": "ZeroHedge · 华尔街与地缘快讯",
        "tier": "T1",
        "kind": "rss",
        "target": "https://cms.zerohedge.com/fullrss2.xml",
        "xHandle": "zerohedge",
        "category": "all",
        "specialist": True,
        "enabled": True,
    },
    # =========================================================================
    # User-Specified & Curated Elite Native X Matrix (Zero Mirrors, Original Signal)
    # =========================================================================
    # --- 1. AI, Semiconductor & Tech Supply Chain Research ---
    {
        "id": "x_semianalysis",
        "handle": "@SemiAnalysis_",
        "name": "SemiAnalysis · AI算力与半导体权威研究",
        "tier": "T0",
        "kind": "x_direct",
        "target": "SemiAnalysis_",
        "xHandle": "SemiAnalysis_",
        "category": "tech_ai",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "x_dylan522p",
        "handle": "@dylan522p",
        "name": "Dylan Patel · SemiAnalysis首席分析师",
        "tier": "T0",
        "kind": "x_direct",
        "target": "dylan522p",
        "xHandle": "dylan522p",
        "category": "tech_ai",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "x_jukan05",
        "handle": "@jukan05",
        "name": "Jukan · 亚洲半导体与HBM供应链一线情报",
        "tier": "T0",
        "kind": "x_direct",
        "target": "jukan05",
        "xHandle": "jukan05",
        "category": "tech_ai",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "x_trendforce",
        "handle": "@trendforce",
        "name": "TrendForce集邦 · 存储与AI服务器产研",
        "tier": "T1",
        "kind": "x_direct",
        "target": "trendforce",
        "xHandle": "trendforce",
        "category": "tech_ai",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "x_qihong",
        "handle": "@QihongF44102",
        "name": "AI产业挖掘 · AI算力与北美产业链跟踪",
        "tier": "T1",
        "kind": "x_direct",
        "target": "QihongF44102",
        "xHandle": "QihongF44102",
        "category": "tech_ai",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "x_theo",
        "handle": "@theo",
        "name": "Theo (t3.gg) · AI模型工程实测风向标",
        "tier": "T2",
        "kind": "x_direct",
        "target": "theo",
        "xHandle": "theo",
        "category": "tech_ai",
        "specialist": False,
        "enabled": True,
    },
    # --- 2. Tech & AI Frontier Leaders & Scoop Reporters ---
    {
        "id": "x_elonmusk",
        "handle": "@elonmusk",
        "name": "Elon Musk · 马斯克 (Tesla/SpaceX/xAI)",
        "tier": "T0",
        "kind": "x_direct",
        "target": "elonmusk",
        "xHandle": "elonmusk",
        "category": "tech_ai",
        "specialist": False,
        "enabled": True,
    },
    {
        "id": "x_sama",
        "handle": "@sama",
        "name": "Sam Altman · OpenAI CEO",
        "tier": "T0",
        "kind": "x_direct",
        "target": "sama",
        "xHandle": "sama",
        "category": "tech_ai",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "x_openai",
        "handle": "@OpenAI",
        "name": "OpenAI 官方发布",
        "tier": "T0",
        "kind": "x_direct",
        "target": "OpenAI",
        "xHandle": "OpenAI",
        "category": "tech_ai",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "x_darioamodei",
        "handle": "@DarioAmodei",
        "name": "Dario Amodei · Anthropic CEO",
        "tier": "T0",
        "kind": "x_direct",
        "target": "DarioAmodei",
        "xHandle": "DarioAmodei",
        "category": "tech_ai",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "x_anthropic",
        "handle": "@AnthropicAI",
        "name": "Anthropic 官方发布",
        "tier": "T0",
        "kind": "x_direct",
        "target": "AnthropicAI",
        "xHandle": "AnthropicAI",
        "category": "tech_ai",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "x_satyanadella",
        "handle": "@satyanadella",
        "name": "Satya Nadella · 微软 CEO",
        "tier": "T0",
        "kind": "x_direct",
        "target": "satyanadella",
        "xHandle": "satyanadella",
        "category": "tech_ai",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "x_sundarpichai",
        "handle": "@sundarpichai",
        "name": "Sundar Pichai · Google CEO",
        "tier": "T0",
        "kind": "x_direct",
        "target": "sundarpichai",
        "xHandle": "sundarpichai",
        "category": "tech_ai",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "x_berberjin",
        "handle": "@berber_jin1",
        "name": "Berber Jin · WSJ AI独角兽首席记者",
        "tier": "T0",
        "kind": "x_direct",
        "target": "berber_jin1",
        "xHandle": "berber_jin1",
        "category": "tech_ai",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "x_markgurman",
        "handle": "@markgurman",
        "name": "Mark Gurman · 彭博苹果与终端硬件首席记者",
        "tier": "T0",
        "kind": "x_direct",
        "target": "markgurman",
        "xHandle": "markgurman",
        "category": "tech_ai",
        "specialist": False,
        "enabled": True,
    },
    {
        "id": "x_meghanbobrowsky",
        "handle": "@MeghanBobrowsky",
        "name": "Meghan Bobrowsky · WSJ AI与芯片记者",
        "tier": "T1",
        "kind": "x_direct",
        "target": "MeghanBobrowsky",
        "xHandle": "MeghanBobrowsky",
        "category": "tech_ai",
        "specialist": False,
        "enabled": True,
    },
    # --- 3. Elite Buy-Side Investors & Thematic Research ---
    {
        "id": "x_gavinsbaker",
        "handle": "@GavinSBaker",
        "name": "Gavin Baker · Atreides CIO (顶级科技/AI买方)",
        "tier": "T0",
        "kind": "x_direct",
        "target": "GavinSBaker",
        "xHandle": "GavinSBaker",
        "category": "tech_ai",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "x_citrini",
        "handle": "@citrini",
        "name": "Citrini · 主题跨资产与对冲研究",
        "tier": "T0",
        "kind": "x_direct",
        "target": "citrini",
        "xHandle": "citrini",
        "category": "us_stocks",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "x_mapleleafcap",
        "handle": "@MapleLeafCap",
        "name": "Jason Kam · MapleLeafCap 买方深度研究",
        "tier": "T1",
        "kind": "x_direct",
        "target": "MapleLeafCap",
        "xHandle": "MapleLeafCap",
        "category": "us_stocks",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "x_billackman",
        "handle": "@BillAckman",
        "name": "Bill Ackman · 潘兴广场资本创始人",
        "tier": "T1",
        "kind": "x_direct",
        "target": "BillAckman",
        "xHandle": "BillAckman",
        "category": "us_stocks",
        "specialist": False,
        "enabled": True,
    },
    # --- 4. Macro Economists, Fed Watchers & Real-Time Wall St Wires ---
    {
        "id": "x_nicktimiraos",
        "handle": "@NickTimiraos",
        "name": "Nick Timiraos · WSJ「新美联储通讯社」",
        "tier": "T0",
        "kind": "x_direct",
        "target": "NickTimiraos",
        "xHandle": "NickTimiraos",
        "category": "fed_macro",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "x_deitaone",
        "handle": "@DeItaone",
        "name": "Walter Bloomberg · 华尔街最快终端电报",
        "tier": "T0",
        "kind": "x_direct",
        "target": "DeItaone",
        "xHandle": "DeItaone",
        "category": "all",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "x_business",
        "handle": "@business",
        "name": "Bloomberg · 彭博社全球财经主号",
        "tier": "T0",
        "kind": "x_direct",
        "target": "business",
        "xHandle": "business",
        "category": "all",
        "specialist": False,
        "enabled": True,
    },
    {
        "id": "x_wallstengine",
        "handle": "@wallstengine",
        "name": "Wall St Engine · 华尔街卖方研报与快讯",
        "tier": "T1",
        "kind": "x_direct",
        "target": "wallstengine",
        "xHandle": "wallstengine",
        "category": "us_stocks",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "x_kobeissi",
        "handle": "@KobeissiLetter",
        "name": "The Kobeissi Letter · 全球宏观与跨资产异动",
        "tier": "T1",
        "kind": "x_direct",
        "target": "KobeissiLetter",
        "xHandle": "KobeissiLetter",
        "category": "fed_macro",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "x_globalmktobserv",
        "handle": "@GlobalMktObserv",
        "name": "Global Markets Investor · 宏观与美股数据洞察",
        "tier": "T1",
        "kind": "x_direct",
        "target": "GlobalMktObserv",
        "xHandle": "GlobalMktObserv",
        "category": "fed_macro",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "x_biancoresearch",
        "handle": "@biancoresearch",
        "name": "Jim Bianco · 华尔街固收美债与宏观研究",
        "tier": "T1",
        "kind": "x_direct",
        "target": "biancoresearch",
        "xHandle": "biancoresearch",
        "category": "fed_macro",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "x_capn_pirate",
        "handle": "@capn_pirate",
        "name": "杰克船长宏观策略 · 全球宏观与跨资产策略",
        "tier": "T0",
        "kind": "x_direct",
        "target": "capn_pirate",
        "xHandle": "capn_pirate",
        "category": "fed_macro",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "x_elerianm",
        "handle": "@elerianm",
        "name": "Mohamed El-Erian · 安联首席经济顾问",
        "tier": "T1",
        "kind": "x_direct",
        "target": "elerianm",
        "xHandle": "elerianm",
        "category": "fed_macro",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "x_jasonfurman",
        "handle": "@jasonfurman",
        "name": "Jason Furman · 哈佛经济学家/前白宫CEA主席",
        "tier": "T1",
        "kind": "x_direct",
        "target": "jasonfurman",
        "xHandle": "jasonfurman",
        "category": "fed_macro",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "x_charliebilello",
        "handle": "@charliebilello",
        "name": "Charlie Bilello · 跨资产数据与估值策略",
        "tier": "T1",
        "kind": "x_direct",
        "target": "charliebilello",
        "xHandle": "charliebilello",
        "category": "us_stocks",
        "specialist": True,
        "enabled": True,
    },
    {
        "id": "x_unusualwhales",
        "handle": "@unusual_whales",
        "name": "Unusual Whales · 美股大单与国会异动",
        "tier": "T1",
        "kind": "x_direct",
        "target": "unusual_whales",
        "xHandle": "unusual_whales",
        "category": "us_stocks",
        "specialist": False,
        "enabled": True,
    },
    # --- 5. Policy, White House & Geopolitics ---
    {
        "id": "x_trumpdailyposts",
        "handle": "@TrumpDailyPosts",
        "name": "Trump Daily Posts · 特朗普动态速递",
        "tier": "T1",
        "kind": "x_direct",
        "target": "TrumpDailyPosts",
        "xHandle": "TrumpDailyPosts",
        "category": "us_policy",
        "specialist": False,
        "enabled": True,
    },
    {
        "id": "x_whitehouse",
        "handle": "@WhiteHouse",
        "name": "美国白宫官方",
        "tier": "T0",
        "kind": "x_direct",
        "target": "WhiteHouse",
        "xHandle": "WhiteHouse",
        "category": "us_policy",
        "specialist": False,
        "enabled": True,
    },
    {
        "id": "x_sentdefender",
        "handle": "@sentdefender",
        "name": "OSINTdefender · 全球地缘军情雷达",
        "tier": "T1",
        "kind": "x_direct",
        "target": "sentdefender",
        "xHandle": "sentdefender",
        "category": "geopolitics",
        "specialist": False,
        "enabled": True,
    },
]

DEFAULT_CONFIG: dict[str, Any] = {
    "minLiquidityUsd": 25000,
    "minVol24hUsd": 10000,
    "alertProb1hPct": 2.5,
    "alertProb24hPct": 6.0,
    "reviewHours": 24,
    "twitterApiIoKey": "",
    "xBearerToken": "",
    "pushplusToken": "",
    "pushplusTopic": "",
    "customKeywords": ["Fed", "NVDA", "OpenAI", "Anthropic", "tariff", "Iran", "ceasefire", "B200", "Treasury"],
    "sources": DEFAULT_SOURCES,
}


def now_iso() -> str:
    return datetime.now(TZ_CN).isoformat(timespec="seconds")


class RadarStore:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "radar.db"
        self.config_path = self.data_dir / "config.json"
        self.cache_path = self.data_dir / "latest_snapshot.json"
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with DB_LOCK, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS polymarket_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts INTEGER NOT NULL,
                    date_cn TEXT NOT NULL,
                    market_id TEXT NOT NULL,
                    event_slug TEXT NOT NULL,
                    question TEXT NOT NULL,
                    category TEXT NOT NULL,
                    prob REAL NOT NULL,
                    chg_1h REAL,
                    chg_24h REAL,
                    vol_24h REAL,
                    liquidity REAL
                );
                CREATE INDEX IF NOT EXISTS idx_pm_snap_ts ON polymarket_snapshots(ts);
                CREATE INDEX IF NOT EXISTS idx_pm_snap_mkt ON polymarket_snapshots(market_id, ts);

                CREATE TABLE IF NOT EXISTS posts (
                    id TEXT PRIMARY KEY,
                    source_id TEXT NOT NULL,
                    handle TEXT NOT NULL,
                    author_name TEXT NOT NULL,
                    tier TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    created_ts INTEGER NOT NULL,
                    created_iso TEXT NOT NULL,
                    text TEXT NOT NULL,
                    url TEXT NOT NULL,
                    category TEXT NOT NULL,
                    is_breaking INTEGER NOT NULL DEFAULT 0,
                    tickers_json TEXT NOT NULL DEFAULT '[]'
                );
                CREATE INDEX IF NOT EXISTS idx_posts_ts ON posts(created_ts DESC);

                CREATE TABLE IF NOT EXISTS bookmarks (
                    item_type TEXT NOT NULL,
                    item_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    note TEXT NOT NULL DEFAULT '',
                    saved_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    PRIMARY KEY (item_type, item_id)
                );

                CREATE TABLE IF NOT EXISTS daily_digests (
                    date_cn TEXT PRIMARY KEY,
                    updated_at TEXT NOT NULL,
                    summary_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS translations (
                    src_hash TEXT PRIMARY KEY,
                    src_text TEXT NOT NULL,
                    zh_text TEXT NOT NULL,
                    updated_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sent_notifications (
                    dedup_key TEXT PRIMARY KEY,
                    level TEXT NOT NULL,
                    title TEXT NOT NULL,
                    last_prob REAL,
                    sent_ts INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS source_poll_state (
                    source_id TEXT PRIMARY KEY,
                    last_poll_ts INTEGER NOT NULL
                );
                """
            )

    def load_config(self) -> dict[str, Any]:
        cfg = json.loads(json.dumps(DEFAULT_CONFIG))
        if self.config_path.is_file():
            try:
                saved = json.loads(self.config_path.read_text(encoding="utf-8"))
                for k, v in saved.items():
                    if k != "sources":
                        cfg[k] = v
                if isinstance(saved.get("sources"), list) and saved["sources"]:
                    by_id = {s["id"]: s for s in DEFAULT_SOURCES}
                    saved_enabled = {
                        s["id"]: bool(s.get("enabled", True))
                        for s in saved["sources"]
                        if isinstance(s, dict) and s.get("id")
                    }
                    merged = []
                    # 1. Always use latest built-in DEFAULT_SOURCES (0 bsky mirrors), keeping user's enabled toggle
                    for s in DEFAULT_SOURCES:
                        item = dict(s)
                        if s["id"] in saved_enabled:
                            item["enabled"] = saved_enabled[s["id"]]
                        merged.append(item)
                    # 2. Preserve user-added custom sources (excluding retired bsky mirrors)
                    for s in saved["sources"]:
                        sid = s.get("id")
                        if sid and sid not in by_id and s.get("custom") and s.get("kind") != "bsky":
                            merged.append(s)
                    cfg["sources"] = merged
            except Exception:
                pass
        return cfg

    def public_config(self, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
        c = cfg or self.load_config()
        return {
            "minLiquidityUsd": c.get("minLiquidityUsd", 25000),
            "minVol24hUsd": c.get("minVol24hUsd", 10000),
            "alertProb1hPct": c.get("alertProb1hPct", 2.5),
            "alertProb24hPct": c.get("alertProb24hPct", 6.0),
            "reviewHours": c.get("reviewHours", 24),
            "hasTwitterApiIoKey": bool(str(c.get("twitterApiIoKey", "")).strip()),
            "hasXBearerToken": bool(str(c.get("xBearerToken", "")).strip()),
            "hasPushplusToken": bool(str(c.get("pushplusToken", "")).strip()),
            "pushplusTopic": str(c.get("pushplusTopic", "")).strip(),
            "customKeywords": c.get("customKeywords", []),
            "sources": c.get("sources", []),
        }

    def update_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        cfg = self.load_config()
        for num_key in ("minLiquidityUsd", "minVol24hUsd", "alertProb1hPct", "alertProb24hPct", "reviewHours"):
            if num_key in patch and patch[num_key] is not None:
                try:
                    cfg[num_key] = float(patch[num_key])
                except (TypeError, ValueError):
                    pass
        if "twitterApiIoKey" in patch and patch["twitterApiIoKey"] is not None:
            val = str(patch["twitterApiIoKey"]).strip()
            if val != "__KEEP__":
                cfg["twitterApiIoKey"] = val
        if "xBearerToken" in patch and patch["xBearerToken"] is not None:
            val = str(patch["xBearerToken"]).strip()
            if val != "__KEEP__":
                cfg["xBearerToken"] = val
        if "pushplusToken" in patch and patch["pushplusToken"] is not None:
            val = str(patch["pushplusToken"]).strip()
            if val != "__KEEP__":
                cfg["pushplusToken"] = val
        if "pushplusTopic" in patch and patch["pushplusTopic"] is not None:
            cfg["pushplusTopic"] = str(patch["pushplusTopic"]).strip()
        if isinstance(patch.get("customKeywords"), list):
            cfg["customKeywords"] = [str(x).strip() for x in patch["customKeywords"] if str(x).strip()]
        if isinstance(patch.get("sources"), list):
            cfg["sources"] = patch["sources"]
        if isinstance(patch.get("addSource"), dict):
            ns = patch["addSource"]
            handle = str(ns.get("handle", "")).strip()
            if handle:
                clean = handle.lstrip("@")
                kind = ns.get("kind") or ("rss" if handle.startswith("http") else "x_direct")
                target = str(ns.get("target") or (handle if handle.startswith("http") else clean)).strip()
                sid = f"custom_{int(time.time() * 1000)}"
                cfg["sources"].append({
                    "id": sid,
                    "handle": f"@{clean}" if not handle.startswith("http") else (ns.get("name") or "RSS"),
                    "name": str(ns.get("name") or clean),
                    "tier": ns.get("tier") if ns.get("tier") in ("T0", "T1", "T2") else "T1",
                    "kind": kind,
                    "target": target,
                    "xHandle": clean,
                    "category": ns.get("category") or "all",
                    "specialist": True,
                    "enabled": True,
                    "custom": True,
                })
        if patch.get("removeSourceId"):
            rid = str(patch["removeSourceId"])
            cfg["sources"] = [s for s in cfg["sources"] if s.get("id") != rid]
        if isinstance(patch.get("toggleSource"), dict):
            tid = patch["toggleSource"].get("id")
            en = bool(patch["toggleSource"].get("enabled"))
            for s in cfg["sources"]:
                if s.get("id") == tid:
                    s["enabled"] = en
        with DB_LOCK:
            self.config_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        return self.public_config(cfg)

    def save_posts(self, posts: list[dict[str, Any]]) -> None:
        if not posts:
            return
        with DB_LOCK, self._connect() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO posts
                (id, source_id, handle, author_name, tier, channel, created_ts, created_iso, text, url, category, is_breaking, tickers_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        p["id"],
                        p.get("sourceId", ""),
                        p.get("handle", ""),
                        p.get("authorName", ""),
                        p.get("tier", "T1"),
                        p.get("channel", "wire"),
                        int(p.get("createdTs", 0)),
                        p.get("createdIso", ""),
                        p.get("text", ""),
                        p.get("url", ""),
                        p.get("category", "all"),
                        1 if p.get("isBreaking") else 0,
                        json.dumps(p.get("tickers", []), ensure_ascii=False),
                    )
                    for p in posts
                ],
            )

    def get_recent_posts(self, hours: float = 48.0, limit: int = 520) -> list[dict[str, Any]]:
        cutoff = int(time.time() - hours * 3600)
        active_ids = [s["id"] for s in self.load_config().get("sources", []) if s.get("enabled", True) and s.get("kind") != "bsky"]
        if not active_ids:
            return []
        qmarks = ",".join("?" for _ in active_ids)
        with DB_LOCK, self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM (
                    SELECT *, ROW_NUMBER() OVER (PARTITION BY source_id ORDER BY created_ts DESC) AS rn
                    FROM posts WHERE created_ts >= ? AND source_id IN ({qmarks})
                )
                WHERE rn <= 16
                ORDER BY created_ts DESC LIMIT ?
                """,
                [cutoff, *active_ids, limit],
            ).fetchall()
        out = []
        for r in rows:
            out.append({
                "id": r["id"],
                "sourceId": r["source_id"],
                "handle": r["handle"],
                "authorName": r["author_name"],
                "tier": r["tier"],
                "channel": r["channel"],
                "createdTs": r["created_ts"],
                "createdIso": r["created_iso"],
                "text": r["text"],
                "url": r["url"],
                "category": r["category"],
                "isBreaking": bool(r["is_breaking"]),
                "tickers": json.loads(r["tickers_json"] or "[]"),
            })
        return out

    def save_polymarket_snapshot(self, markets: list[dict[str, Any]]) -> None:
        if not markets:
            return
        ts = int(time.time())
        date_cn = datetime.fromtimestamp(ts, TZ_CN).strftime("%Y-%m-%d")
        with DB_LOCK, self._connect() as conn:
            last = conn.execute("SELECT MAX(ts) AS m FROM polymarket_snapshots").fetchone()
            if last and last["m"] and (ts - int(last["m"]) < 90):
                return
            conn.executemany(
                """
                INSERT INTO polymarket_snapshots
                (ts, date_cn, market_id, event_slug, question, category, prob, chg_1h, chg_24h, vol_24h, liquidity)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        ts,
                        date_cn,
                        m["id"],
                        m.get("eventSlug", ""),
                        m.get("question", ""),
                        m.get("category", "fed_macro"),
                        float(m.get("prob", 0.0)),
                        m.get("chg1h"),
                        m.get("chg24h"),
                        m.get("vol24h"),
                        m.get("liquidity"),
                    )
                    for m in markets[:80]
                ],
            )

    def save_daily_digest(self, date_cn: str, summary: dict[str, Any]) -> None:
        with DB_LOCK, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO daily_digests (date_cn, updated_at, summary_json) VALUES (?, ?, ?)",
                (date_cn, now_iso(), json.dumps(summary, ensure_ascii=False)),
            )

    def list_archive_dates(self) -> list[dict[str, Any]]:
        with DB_LOCK, self._connect() as conn:
            d_rows = conn.execute(
                "SELECT date_cn, updated_at FROM daily_digests ORDER BY date_cn DESC LIMIT 30"
            ).fetchall()
            p_counts = {
                r["d"]: r["c"]
                for r in conn.execute(
                    """
                    SELECT substr(created_iso, 1, 10) AS d, COUNT(*) AS c
                    FROM posts GROUP BY substr(created_iso, 1, 10)
                    """
                ).fetchall()
            }
        return [
            {
                "date": r["date_cn"],
                "updatedAt": r["updated_at"],
                "postCount": p_counts.get(r["date_cn"], 0),
            }
            for r in d_rows
        ]

    def load_archive_date(self, date_cn: str) -> dict[str, Any] | None:
        with DB_LOCK, self._connect() as conn:
            row = conn.execute(
                "SELECT summary_json, updated_at FROM daily_digests WHERE date_cn = ?",
                (date_cn,),
            ).fetchone()
        if not row:
            return None
        data = json.loads(row["summary_json"])
        data["archiveDate"] = date_cn
        data["archiveUpdatedAt"] = row["updated_at"]
        return data

    def toggle_bookmark(self, item_type: str, item_id: str, title: str, note: str = "", payload: dict[str, Any] | None = None) -> dict[str, Any]:
        with DB_LOCK, self._connect() as conn:
            existing = conn.execute(
                "SELECT 1 FROM bookmarks WHERE item_type = ? AND item_id = ?",
                (item_type, item_id),
            ).fetchone()
            if existing and not note:
                conn.execute("DELETE FROM bookmarks WHERE item_type = ? AND item_id = ?", (item_type, item_id))
                action = "removed"
            else:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO bookmarks (item_type, item_id, title, note, saved_at, payload_json)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (item_type, item_id, title, note, now_iso(), json.dumps(payload or {}, ensure_ascii=False)),
                )
                action = "saved"
        return {"action": action, "bookmarks": self.list_bookmarks()}

    def list_bookmarks(self) -> list[dict[str, Any]]:
        with DB_LOCK, self._connect() as conn:
            rows = conn.execute("SELECT * FROM bookmarks ORDER BY saved_at DESC LIMIT 100").fetchall()
        return [
            {
                "itemType": r["item_type"],
                "itemId": r["item_id"],
                "title": r["title"],
                "note": r["note"],
                "savedAt": r["saved_at"],
                "payload": json.loads(r["payload_json"] or "{}"),
            }
            for r in rows
        ]

    def save_cache(self, payload: dict[str, Any]) -> None:
        with DB_LOCK:
            self.cache_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    def get_translations(self, hashes: list[str]) -> dict[str, str]:
        if not hashes:
            return {}
        out: dict[str, str] = {}
        with DB_LOCK, self._connect() as conn:
            for i in range(0, len(hashes), 200):
                chunk = hashes[i : i + 200]
                qmarks = ",".join("?" for _ in chunk)
                rows = conn.execute(
                    f"SELECT src_hash, zh_text FROM translations WHERE src_hash IN ({qmarks})",
                    chunk,
                ).fetchall()
                for r in rows:
                    out[r["src_hash"]] = r["zh_text"]
        return out

    def save_translations(self, items: list[tuple[str, str, str]]) -> None:
        if not items:
            return
        now_ts = int(time.time())
        with DB_LOCK, self._connect() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO translations (src_hash, src_text, zh_text, updated_at) VALUES (?, ?, ?, ?)",
                [(h, src, zh, now_ts) for h, src, zh in items],
            )

    def was_recently_notified(
        self,
        dedup_key: str,
        cooldown_sec: int = 14400,
        current_prob: float | None = None,
    ) -> bool:
        now_ts = int(time.time())
        with DB_LOCK, self._connect() as conn:
            row = conn.execute(
                "SELECT last_prob, sent_ts FROM sent_notifications WHERE dedup_key = ?",
                (dedup_key,),
            ).fetchone()
        if not row:
            return False
        age = now_ts - int(row["sent_ts"])
        if age >= cooldown_sec:
            return False
        # Allow re-alert inside cooldown ONLY if odds moved another >= 10% since last alert!
        if current_prob is not None and row["last_prob"] is not None:
            if abs(float(current_prob) - float(row["last_prob"])) >= 10.0:
                return False
        return True

    def record_notification(self, dedup_key: str, level: str, title: str, prob: float | None = None, sent_ts: int | None = None) -> None:
        with DB_LOCK, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO sent_notifications (dedup_key, level, title, last_prob, sent_ts) VALUES (?, ?, ?, ?, ?)",
                (dedup_key, level, title[:180], prob, int(sent_ts or time.time())),
            )

    def export_sent_notifications(self, max_age_sec: int = 7 * 86400) -> dict[str, dict[str, Any]]:
        cutoff = int(time.time()) - max_age_sec
        with DB_LOCK, self._connect() as conn:
            rows = conn.execute(
                "SELECT dedup_key, level, title, last_prob, sent_ts FROM sent_notifications WHERE sent_ts >= ?",
                (cutoff,),
            ).fetchall()
        return {
            r["dedup_key"]: {
                "level": r["level"],
                "title": r["title"],
                "prob": r["last_prob"],
                "ts": int(r["sent_ts"]),
            }
            for r in rows
        }

    def import_sent_notifications(self, mapping: dict[str, dict[str, Any]]) -> int:
        if not mapping or not isinstance(mapping, dict):
            return 0
        count = 0
        with DB_LOCK, self._connect() as conn:
            for dkey, val in mapping.items():
                if not isinstance(val, dict) or not val.get("ts"):
                    continue
                cur = conn.execute("SELECT sent_ts FROM sent_notifications WHERE dedup_key = ?", (dkey,)).fetchone()
                in_ts = int(val["ts"])
                if not cur or in_ts > int(cur["sent_ts"]):
                    conn.execute(
                        "INSERT OR REPLACE INTO sent_notifications (dedup_key, level, title, last_prob, sent_ts) VALUES (?, ?, ?, ?, ?)",
                        (str(dkey), str(val.get("level") or "A"), str(val.get("title") or "")[:180], val.get("prob"), in_ts),
                    )
                    count += 1
        return count

    def last_alert_push_ts(self) -> int:
        with DB_LOCK, self._connect() as conn:
            row = conn.execute(
                "SELECT MAX(sent_ts) AS m FROM sent_notifications WHERE level IN ('S', 'A')"
            ).fetchone()
        return int(row["m"]) if row and row["m"] else 0

    def get_source_last_poll(self, source_id: str) -> int:
        with DB_LOCK, self._connect() as conn:
            row = conn.execute(
                "SELECT last_poll_ts FROM source_poll_state WHERE source_id = ?",
                (source_id,),
            ).fetchone()
        return int(row["last_poll_ts"]) if row else 0

    def set_source_last_poll(self, source_id: str, ts: int | None = None) -> None:
        with DB_LOCK, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO source_poll_state (source_id, last_poll_ts) VALUES (?, ?)",
                (source_id, int(ts or time.time())),
            )

    def count_recent_posts_for_source(self, source_id: str, hours: float = 72.0) -> int:
        cutoff = int(time.time() - hours * 3600)
        with DB_LOCK, self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS c FROM posts WHERE source_id = ? AND created_ts >= ?",
                (source_id, cutoff),
            ).fetchone()
        return int(row["c"]) if row else 0

    def load_cache(self) -> dict[str, Any] | None:
        if not self.cache_path.is_file():
            return None
        try:
            return json.loads(self.cache_path.read_text(encoding="utf-8"))
        except Exception:
            return None
