"""Signal deduplication, cross-market linking, intraday alerts, and post-market storyline synthesis."""
from __future__ import annotations

import re
import time
from datetime import datetime, timezone, timedelta
from typing import Any

TZ_CN = timezone(timedelta(hours=8))

CATEGORY_META = {
    "us_stocks": {"label": "美股与大盘", "short": "美股", "anchor": "NQ"},
    "tech_ai": {"label": "重大科技 / AI", "short": "科技/AI", "anchor": "NVDA"},
    "fed_macro": {"label": "金融经济 / 联储", "short": "宏观/联储", "anchor": "US10Y"},
    "geopolitics": {"label": "地缘政治", "short": "地缘", "anchor": "WTI"},
    "us_policy": {"label": "政局与监管", "short": "政局/政策", "anchor": "ES"},
}

HANDLE_ZH = {
    "@WSJTech": "华尔街日报科技首发",
    "@theinformation": "The Information内幕",
    "@BBGTech": "彭博科技专线",
    "@BBGMarkets": "彭博市场专线",
    "@FTTech": "金融时报科技专线",
    "@AIExclusives": "AI巨头财务专线",
    "@berber_jin1": "WSJ记者Berber Jin",
    "@MeghanBobrowsky": "WSJ记者Bobrowsky",
    "@realDonaldTrump": "特朗普Truth原帖",
    "@TechTitans": "科技领袖发声",
    "@FederalReserve": "美联储官方",
    "@FinanceTitans": "金融领袖发声",
    "@PoliticalLeaders": "政要关键表态",
    "@Polymarket": "Polymarket突发",
    "@FinancialJuice": "全球宏观快讯",
    "@Techmeme": "硅谷科技快讯",
    "@sentdefender": "地缘军情雷达",
    "@NickTimiraos": "新美联储通讯社",
    "@unusual_whales": "美股异动巨鲸",
    "@zerohedge": "华尔街零对冲",
    "@verge": "TheVerge科技",
    "@Barchart": "美股图表数据",
    "@WSJ": "华尔街日报",
    "@business": "彭博社",
    "@FT": "英国金融时报",
    "@Reuters": "路透社",
    "@CNBC": "CNBC财经",
    "@DeItaone": "Walter极速电报",
    "@KobeissiLetter": "Kobeissi宏观",
    "@elonmusk": "马斯克",
    "@sama": "奥特曼",
    "@OpenAI": "OpenAI官方",
    "@DarioAmodei": "阿莫迪(Anthropic)",
    "@AnthropicAI": "Anthropic官方",
    "@satyanadella": "纳德拉(微软)",
    "@sundarpichai": "皮查伊(谷歌)",
    "@SemiAnalysis_": "SemiAnalysis",
    "@dylan522p": "Dylan Patel",
    "@jukan05": "Jukan半导体",
    "@trendforce": "TrendForce集邦",
    "@QihongF44102": "AI产业挖掘",
    "@theo": "Theo(AI工程)",
    "@GavinSBaker": "Gavin Baker",
    "@citrini": "Citrini研究",
    "@MapleLeafCap": "Jason Kam",
    "@BillAckman": "阿克曼",
    "@wallstengine": "华尔街引擎",
    "@GlobalMktObserv": "全球市场观察",
    "@biancoresearch": "Jim Bianco",
    "@capn_pirate": "杰克船长宏观策略",
    "@elerianm": "埃里安",
    "@jasonfurman": "Jason Furman",
    "@charliebilello": "Bilello策略",
    "@markgurman": "Gurman(彭博)",
    "@TrumpDailyPosts": "特朗普动态速递",
    "@WhiteHouse": "美国白宫",
    "@politico": "Politico白宫国会专线",
}

VIP_RULES: list[tuple[str, str, re.Pattern[str]]] = [
    ("特朗普", "politics", re.compile(r"\b(donald\s+trump|president\s+trump|trump's|trump\s+signals|trump\s+says|trump\s+warns|trump\s+administration|realdonaldtrump|\btrump\b)\b", re.I)),
    ("马斯克", "tech", re.compile(r"\b(elon\s+musk|musk's|\bmusk\b|elonmusk)\b", re.I)),
    ("黄仁勋", "tech", re.compile(r"\b(jensen\s+huang|ceo\s+huang|nvidia's\s+huang|\bhuang\b)\b", re.I)),
    ("奥特曼", "tech", re.compile(r"\b(sam\s+altman|\baltman\b)\b", re.I)),
    ("阿莫迪(Anthropic)", "tech", re.compile(r"\b(dario\s+amodei|\bamodei\b)\b", re.I)),
    ("扎克伯格", "tech", re.compile(r"\b(mark\s+zuckerberg|\bzuckerberg\b)\b", re.I)),
    ("纳德拉", "tech", re.compile(r"\b(satya\s+nadella|\bnadella\b)\b", re.I)),
    ("皮查伊/谷歌", "tech", re.compile(r"\b(sundar\s+pichai|\bpichai\b|demis\s+hassabis)\b", re.I)),
    ("库克", "tech", re.compile(r"\b(tim\s+cook)\b", re.I)),
    ("苏姿丰", "tech", re.compile(r"\b(lisa\s+su)\b", re.I)),
    ("鲍威尔", "finance", re.compile(r"\b(jerome\s+powell|chair\s+powell|fed's\s+powell|\bpowell\b)\b", re.I)),
    ("美联储官员", "finance", re.compile(r"\b(waller|bowman|goolsbee|miran|bostic|barkin|kashkari|kugler|federal\s+reserve\s+board)\b", re.I)),
    ("财长贝森特", "finance", re.compile(r"\b(scott\s+bessent|\bbessent\b)\b", re.I)),
    ("商务部长卢特尼克", "politics", re.compile(r"\b(howard\s+lutnick|\blutnick\b)\b", re.I)),
    ("戴蒙(摩根大通)", "finance", re.compile(r"\b(jamie\s+dimon|\bdimon\b)\b", re.I)),
    ("芬克(贝莱德)", "finance", re.compile(r"\b(larry\s+fink)\b", re.I)),
    ("巴菲特", "finance", re.compile(r"\b(warren\s+buffett|\bbuffett\b)\b", re.I)),
    ("达利欧", "finance", re.compile(r"\b(ray\s+dalio|\bdalio\b)\b", re.I)),
    ("阿克曼", "finance", re.compile(r"\b(bill\s+ackman|\backman\b)\b", re.I)),
    ("伯里(大空头)", "finance", re.compile(r"\b(michael\s+burry|\bburry\b)\b", re.I)),
    ("拉加德(欧央行)", "finance", re.compile(r"\b(christine\s+lagarde|\blagarde\b|ecb's\s+rehn)\b", re.I)),
    ("万斯", "politics", re.compile(r"\b(jd\s+vance|vice\s+president\s+vance)\b", re.I)),
    ("鲁比奥", "politics", re.compile(r"\b(marco\s+rubio|\brubio\b)\b", re.I)),
    ("普京", "politics", re.compile(r"\b(vladimir\s+putin|\bputin\b|kremlin)\b", re.I)),
    ("泽连斯基", "politics", re.compile(r"\b(zelenskyy|\bzelensky\b)\b", re.I)),
    ("内塔尼亚胡", "politics", re.compile(r"\b(netanyahu)\b", re.I)),
]


DIRECT_VIP_HANDLES: dict[str, tuple[str, str]] = {
    "@realDonaldTrump": ("特朗普", "politics"),
    "@TrumpDailyPosts": ("特朗普", "politics"),
    "@WhiteHouse": ("特朗普", "politics"),
    "@elonmusk": ("马斯克", "tech"),
    "@sama": ("奥特曼", "tech"),
    "@DarioAmodei": ("阿莫迪(Anthropic)", "tech"),
    "@satyanadella": ("纳德拉", "tech"),
    "@sundarpichai": ("皮查伊/谷歌", "tech"),
    "@GavinSBaker": ("Gavin Baker(买方)", "finance"),
    "@BillAckman": ("阿克曼", "finance"),
    "@elerianm": ("埃里安(安联)", "finance"),
    "@FederalReserve": ("美联储官员", "finance"),
}


def detect_vip_speakers(text_en: str, handle: str = "") -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    seen: set[str] = set()
    is_pure_rt = (text_en or "").lstrip().startswith("RT @")
    if handle in DIRECT_VIP_HANDLES and not is_pure_rt:
        v_name, v_grp = DIRECT_VIP_HANDLES[handle]
        found.append({"name": v_name, "group": v_grp})
        seen.add(v_name)
    for name, grp, pat in VIP_RULES:
        if name not in seen and pat.search(text_en or ""):
            seen.add(name)
            found.append({"name": name, "group": grp})
            if len(found) >= 3:
                break
    return found


def zh_src(handle: str) -> str:
    z = HANDLE_ZH.get(handle)
    return f"{z}({handle})" if z else handle

STOPWORDS = {
    "the", "and", "for", "that", "with", "this", "from", "have", "has", "will", "are", "was", "were",
    "into", "over", "after", "before", "about", "amid", "says", "said", "new", "more", "than", "its",
    "his", "her", "their", "they", "you", "who", "what", "when", "where", "why", "how", "can", "may",
    "could", "would", "should", "just", "breaking", "update", "live", "news", "report", "reports",
    "year", "years", "today", "week", "month", "december", "january", "february", "march", "april",
    "june", "july", "august", "september", "october", "november", "2025", "2026", "2027", "2028",
    "end", "out", "hit", "hits", "reach", "reaches", "set", "sets", "first", "next", "last", "now",
    "via", "per", "also", "not", "but", "all", "any", "one", "two", "top", "high", "low", "above",
    "below", "under", "between", "through", "again", "market", "markets", "company", "companies",
    "inc", "corp", "ltd", "llc", "plc", "group", "holdings", "platforms", "shares", "stock", "stocks",
    "price", "prices", "average", "rental", "moving", "day", "days", "rate", "rates", "level", "levels",
    "million", "billion", "trillion", "usd", "dollar", "dollars", "percent", "quarter", "annual",
    "ceo", "chief", "executive", "president", "minister", "prime", "leader", "government", "country",
    "united", "states", "official", "officially", "announce", "announces", "announced", "plan", "plans",
    "deal", "support", "backed", "warn", "warns", "target", "targets", "record", "military", "action",
}

SYNONYM_CANON = {
    "nvda": "nvidia", "huang": "nvidia", "jensen": "nvidia",
    "h100": "gpu_cluster", "h200": "gpu_cluster", "b200": "gpu_cluster", "b300": "gpu_cluster", "blackwell": "gpu_cluster",
    "fomc": "fed", "powell": "fed", "miran": "fed", "waller": "fed", "bowman": "fed", "goolsbee": "fed",
    "gpt": "openai", "chatgpt": "openai", "altman": "openai",
    "claude": "anthropic", "amodei": "anthropic",
    "musk": "elon", "elonmusk": "elon",
    "tsla": "tesla", "cybercab": "tesla", "robotaxi": "tesla",
    "zuckerberg": "meta", "facebook": "meta", "instagram": "meta",
    "googl": "google", "alphabet": "google", "gemini": "google", "deepmind": "google", "pichai": "google",
    "aapl": "apple", "msft": "microsoft", "nadella": "microsoft", "amzn": "amazon",
    "nflx": "netflix",
    "tehran": "iran", "irgc": "iran", "khamenei": "iran",
    "idf": "israel", "israeli": "israel",
    "kremlin": "russia", "russian": "russia", "putin": "russia",
    "kyiv": "ukraine", "ukrainian": "ukraine", "zelensky": "ukraine", "zelenskyy": "ukraine",
    "chinese": "china", "beijing": "china",
    "canadian": "canada", "carney": "canada",
    "btc": "bitcoin", "saylor": "bitcoin",
    "tariffs": "tariff", "senators": "senate", "testifies": "hearing", "testify": "hearing", "testimony": "hearing",
}

# Core Subject Entities: if a Polymarket contract mentions ANY of these specific subjects,
# a candidate news post MUST share at least one of the contract's subject entities to be linked!
SUBJECT_ENTITIES = {
    "openai", "anthropic", "nvidia", "gpu_cluster", "meta", "tesla", "spacex", "elon", "apple",
    "microsoft", "google", "amazon", "netflix", "asml", "tsmc", "amd", "intel", "palantir",
    "cloudflare", "coinbase", "bitcoin", "ethereum", "gold", "wti", "brent", "opec",
    "fed", "ecb", "boj", "iran", "israel", "netanyahu", "russia", "ukraine", "china", "taiwan",
    "canada", "mexico", "venezuela", "serbia", "france", "germany", "japan", "india", "korea",
    "hegseth", "bessent", "lutnick", "vance", "rubio",
}

WORD_RE = re.compile(r"[a-zA-Z0-9]{3,}")


def tokenize(text: str) -> set[str]:
    words = set()
    for w in WORD_RE.findall((text or "").lower()):
        if w in STOPWORDS or w.isdigit():
            continue
        canon = SYNONYM_CANON.get(w, w)
        if canon not in STOPWORDS:
            words.add(canon)
    return words


def subject_relevance_score(mkt_tokens: set[str], post_tokens: set[str], same_cat: bool = False) -> float:
    """Strict entity-grounded relevance score. Returns 0.0 if mandatory subject entity is missing."""
    if not mkt_tokens or not post_tokens:
        return 0.0

    mkt_subjects = mkt_tokens & SUBJECT_ENTITIES
    # Special rule for GPU rental markets (B200/H200/H100): must actually mention GPU/chip/datacenter/compute/B200/H100, not unrelated personal gossip or other stocks
    if "gpu_cluster" in mkt_subjects:
        gpu_context = {"gpu_cluster", "gpu", "gpus", "chip", "chips", "semiconductor", "datacenter", "compute", "cloud", "server", "servers", "export", "smuggled"}
        if not (post_tokens & gpu_context):
            return 0.0
    elif mkt_subjects:
        # Must share at least one core subject entity of the market!
        if not (mkt_subjects & post_tokens):
            return 0.0

    inter = mkt_tokens & post_tokens
    if not inter:
        return 0.0

    # Require >= 2 meaningful token hits, OR (1 specific subject hit + high Jaccard)
    subj_hits = len(mkt_subjects & post_tokens)
    other_hits = len(inter) - subj_hits
    if subj_hits == 0 and len(inter) < 2:
        return 0.0
    if subj_hits >= 1 and other_hits == 0 and len(mkt_tokens) >= 4:
        # Only 1 subject word shared (e.g. "russia" or "trump" alone on a specific sub-topic) -> require tighter topic overlap unless contract is purely 2-3 tokens
        generic_broad_subjects = {"trump", "china", "russia", "israel", "iran", "fed"}
        if (mkt_subjects & post_tokens) <= generic_broad_subjects:
            return 0.0

    score = subj_hits * 2.4 + other_hits * 1.3 + similarity(mkt_tokens, post_tokens) * 4.0
    if same_cat:
        score += 0.3
    return score


def similarity(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    if inter == 0:
        return 0.0
    union = len(a | b)
    return inter / union


def match_market_for_tokens(tokens: set[str], cat: str, markets: list[dict[str, Any]], mkt_tokens: dict[str, set[str]]) -> dict[str, Any] | None:
    best_score = 0.0
    best_m = None
    for m in markets:
        mt = mkt_tokens.get(m["id"], set())
        score = subject_relevance_score(mt, tokens, same_cat=(m.get("category") == cat))
        if score > best_score:
            best_score = score
            best_m = m
    if best_score >= 3.2 and best_m is not None:
        return {
            "id": best_m["id"],
            "question": best_m["question"],
            "questionEn": best_m.get("questionEn", best_m["question"]),
            "prob": best_m["prob"],
            "chg1h": best_m["chg1h"],
            "chg24h": best_m["chg24h"],
            "url": best_m["url"],
        }
    return None


def _mkt_raw_text(m: dict[str, Any]) -> str:
    return f"{m.get('eventTitleEn') or m.get('eventTitle', '')} {m.get('questionEn') or m.get('question', '')}"


CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")
AGGREGATOR_HANDLES = {
    "@wallstengine", "@KobeissiLetter", "@GlobalMktObserv", "@DeItaone",
    "@unusual_whales", "@FinancialJuice", "@zerohedge", "@TrumpDailyPosts",
    "@TechTitans", "@AIExclusives", "@FinanceTitans", "@PoliticalLeaders",
}

ALPHA_BUYSIDE_HANDLES = {
    "@SemiAnalysis_", "@dylan522p", "@jukan05", "@GavinSBaker", "@citrini",
    "@MapleLeafCap", "@QihongF44102", "@capn_pirate", "@NickTimiraos", "@berber_jin1", "@markgurman",
    "@WSJTech", "@theinformation", "@DarioAmodei", "@sama", "@OpenAI", "@AnthropicAI",
    "@satyanadella", "@sundarpichai", "@realDonaldTrump", "@FederalReserve", "@DeItaone",
}

BUYSIDE_KILL_RE = re.compile(
    r"(^\s*RT\s*@|\bDonald Trump:\s*RT\s*@\s*(?!realDonaldTrump\b)\w+|\bopinion\s*\||\bopinion:|op-ed|book review|best books|on books|"
    r"\bpodcast\b|on this episode|in this episode|listen to |tune in |unusual bets|"
    r"hands-on with|product\s*\(red\)|for generations, not quarters|fills new towers|"
    r"new voices|this weekend to explain|side note:\s*our account|comment section|"
    r"how .* changed my life|up wing story|sex dolls?|romantic companion|"
    r"school board|noncitizen parents|fort hood|nidal hasan|firing squad|execution stay|"
    r"dmv\s*[\"']?glitch|ballots came from|ballots cast|ethnicity of the victim|charitable gift|"
    r"fentanyl|dea agent|crossfire hurricane|smart home hell|tried to review apple|"
    r"pollution controls on steel mills|gary, indiana|"
    r"意见\s*\||最佳书籍|性玩偶|浪漫伴侣|播客的这一集中|聆听.*最新|如何改变我的生活|"
    r"跨代投资|迈阿密金融增长|学校董事会|执行死刑|胡德堡|选票来自|评论部分)",
    re.IGNORECASE,
)

CATALYST_RULES: list[tuple[str, int, re.Pattern[str]]] = [
    (
        "🧠 AI与算力链",
        28,
        re.compile(
            r"\b(cowos|hbm|hbm3e|hbm4|dram|nand|wafer|tsmc|asml|b200|b300|gb200|gb300|h100|h200|blackwell|rubin|"
            r"trainium|tpu|gpu|gpus|datacenter|data center|compute|rack|yield|inference|pretraining|post-training|"
            r"token|gpt|o3|o4|claude|anthropic|openai|gemini|deepseek|grok|xai)\b|"
            r"(算力|芯片|半导体|存储|晶圆|光刻|大模型|推理|预训练|服务器|台积电|英伟达|光模块|铜连接|连接器|昇腾|液冷|交换机)",
            re.I,
        ),
    ),
    (
        "📊 业绩与资本动作",
        27,
        re.compile(
            r"\b(revenue|arr|guidance|outlook|earnings|eps|gross margin|capex|backlog|bookings|orders|"
            r"valuation|ipo|merger|acquisition|buyback|stake|funding|raises|falls short|falling behind|misses|beats|"
            r"subpoena|probe|investigat|antitrust|sec filing)\b|"
            r"(营收|业绩|指引|财报|毛利|净利率|毛利率|产能|出货量|回本|资本开支|订单|估值|并购|收购|回购|融资|反垄断|调查|涨价|提价)",
            re.I,
        ),
    ),
    (
        "🏦 联储与宏观定价",
        27,
        re.compile(
            r"\b(cpi|pce|payroll|payrolls|nonfarm|unemployment|jobless|gdp|pmi|ism|retail sales|"
            r"fomc|rate cut|rate hike|bps|basis points|powell|waller|bessent|treasury|yields?|auction|"
            r"inflation|deflation|recession|qe|qt|balance sheet)\b|"
            r"(非农|失业率|通胀|降息|加息|基点|美联储|鲍威尔|贝森特|美债|收益率|缩表)",
            re.I,
        ),
    ),
    (
        "🛃 关税与产业政策",
        25,
        re.compile(
            r"\b(tariff|tariffs|export control|entity list|chip ban|sanction|sanctions|trade deal|trade war|"
            r"executive order|tax cut|reconciliation|debt ceiling|shutdown|subsidy|chips act)\b|"
            r"(关税|出口管制|实体清单|芯片禁令|制裁|贸易协议|贸易战|税改|债务上限|政府停摆)",
            re.I,
        ),
    ),
    (
        "🌍 地缘与能源航运",
        23,
        re.compile(
            r"\b(hormuz|strait|red sea|ceasefire|missile|airstrike|strike|nuclear|uranium|enrichment|"
            r"opec|crude|brent|wti|lng|pipeline|refinery|invasion|mobilization)\b|"
            r"(霍尔木兹|红海|停火|导弹|空袭|核设施|原油|炼油厂|天然气管道|欧佩克)",
            re.I,
        ),
    ),
    (
        "📉 资金与极端仓位",
        22,
        re.compile(
            r"\b(liquidat|oversold|overbought|short squeeze|outperform|underperform|drawdown|"
            r"inflows?|outflows?|positioning|cta|gamma|rsi|all-time high|lowest level since|record high)\b|"
            r"(清算|爆仓|超卖|超买|逼空|资金流入|资金流出|仓位|创纪录|最低水平|历史新高)",
            re.I,
        ),
    ),
]

QUANT_DATA_RE = re.compile(
    r"(\d+(?:\.\d+)?\s*%|\$\s*\d+|\b\d+(?:\.\d+)?\s*(?:bps|bp|billion|million|trillion|bn|mn|t|b|gw|mw)\b|"
    r"\d+(?:\.\d+)?\s*(?:亿|万亿|基点|美元|百分点|倍))",
    re.I,
)


def score_buyside_catalyst(c: dict[str, Any]) -> tuple[int, str, bool]:
    """Return (catalyst_score 0..100, catalyst_tag, is_hard_buyside_signal)."""
    raw = f"{c.get('textEn') or ''} {c.get('text') or ''}"
    if BUYSIDE_KILL_RE.search(raw):
        return 0, "", False

    handle = c.get("handle", "")
    if handle in ALPHA_BUYSIDE_HANDLES:
        score = 28
    elif c.get("tier") == "T0":
        score = 22
    elif c.get("tier") == "T1":
        score = 16
    else:
        score = 10

    best_tag = ""
    best_pts = 0
    matched_cats = 0
    for tag, pts, pat in CATALYST_RULES:
        if pat.search(raw):
            matched_cats += 1
            if pts > best_pts:
                best_pts = pts
                best_tag = tag
    score += best_pts + min(8, max(0, matched_cats - 1) * 4)

    has_quant = bool(QUANT_DATA_RE.search(raw))
    if has_quant:
        score += 11
    if c.get("tickers"):
        score += 8
    if "【深度长文】" in raw or re.search(r"\b(scoop|exclusive)\b", raw, re.I):
        score += 12

    res_n = int(c.get("resonanceCount") or 1)
    if res_n >= 2:
        score += min(26, (res_n - 1) * 12)

    lm = c.get("linkedMarket")
    if lm:
        score += 12
        if abs(float(lm.get("chg1h") or 0)) >= 2.0 or abs(float(lm.get("chg24h") or 0)) >= 5.0:
            score += 14

    # Penalize vague commentary / generic media stories that lack hard catalyst factors, quant data, and market links
    if matched_cats == 0 and not has_quant and not lm:
        score -= 25

    final_score = max(0, min(100, score))
    is_hard = final_score >= 46 and (matched_cats >= 1 or bool(lm) or (handle in ALPHA_BUYSIDE_HANDLES and (has_quant or bool(c.get("tickers")))))
    if not best_tag:
        best_tag = "📌 市场动态"
    return final_score, best_tag, is_hard


def _dedup_fingerprint(raw: str) -> tuple[str, set[str]]:
    """Build normalized fingerprint + rich English/CJK token set for cross-source duplicate elimination."""
    s = re.sub(r"https?://\S+", " ", raw or "")
    s = re.sub(r"（评\s*@[^）]+）", " ", s)
    s = re.sub(r"^(\s*(?:🚨|⚡|🔴|【突发】|【最新】|【快讯】|【独家】|BREAKING NEWS|BREAKING|JUST IN|ALERT|URGENT|SCOOP|NEW|\*+)\s*[:：\-—]?\s*)+", "", s, flags=re.I)
    s = re.sub(r"(\d),(\d{3})\b", r"\1\2", s)
    norm_head = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", s.lower())[:68]

    toks = tokenize(s)
    cjk_chars = "".join(CJK_CHAR_RE.findall(s))
    if len(cjk_chars) >= 6:
        for i in range(len(cjk_chars) - 1):
            toks.add(f"zh_{cjk_chars[i:i+2]}")
    return norm_head, toks


def _is_better_lead(cand: dict[str, Any], cur_lead: dict[str, Any]) -> bool:
    tier_rank = {"T0": 3, "T1": 2, "T2": 1}
    c_rank = tier_rank.get(cand.get("tier", "T1"), 2)
    l_rank = tier_rank.get(cur_lead.get("tier", "T1"), 2)
    # Prefer original / deep-research handle over secondary headline aggregators
    c_orig = 0 if cand.get("handle") in AGGREGATOR_HANDLES else 1
    l_orig = 0 if cur_lead.get("handle") in AGGREGATOR_HANDLES else 1
    if (c_rank, c_orig) != (l_rank, l_orig):
        return (c_rank, c_orig) > (l_rank, l_orig)
    return len(cand.get("text") or "") > len(cur_lead.get("text") or "") + 25


def deduplicate_posts(posts: list[dict[str, Any]], markets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Cluster duplicate & multi-source posts across a 12-hour window using exact prefix, Jaccard, containment & CJK bigrams."""
    mkt_tokens = {m["id"]: tokenize(_mkt_raw_text(m)) for m in markets}
    chron = sorted(posts, key=lambda p: p.get("createdTs", 0))
    clusters: list[dict[str, Any]] = []

    for p in chron:
        raw_en = p.get("textEn") or p.get("text", "")
        if BUYSIDE_KILL_RE.search(f"{raw_en} {p.get('text', '')}"):
            continue
        norm_fp, d_toks = _dedup_fingerprint(raw_en)
        m_toks = tokenize(raw_en)
        if not d_toks and not norm_fp:
            continue

        matched_cluster = None
        for c in reversed(clusters[-160:]):
            dt = abs(p["createdTs"] - c["latestTs"])
            if dt > 12 * 3600:
                continue

            # 1. Exact or near-exact normalized headline/prefix match (e.g. @TrumpDailyPosts vs @realDonaldTrump, wire reposts)
            if len(norm_fp) >= 24 and norm_fp == c["_norm_fp"]:
                matched_cluster = c
                break
            if len(norm_fp) >= 32 and len(c["_norm_fp"]) >= 32 and (norm_fp[:32] == c["_norm_fp"][:32]):
                matched_cluster = c
                break

            # 2. Token Jaccard & Asymmetric Containment (short breaking flash vs detailed scoop)
            inter = d_toks & c["_dtokens"]
            n_inter = len(inter)
            if n_inter >= 2:
                sim = n_inter / max(1, len(d_toks | c["_dtokens"]))
                min_sz = min(len(d_toks), len(c["_dtokens"]))
                containment = n_inter / max(1, min_sz)

                if sim >= 0.29 or (n_inter >= 3 and sim >= 0.18):
                    matched_cluster = c
                    break
                if min_sz >= 4 and n_inter >= 3 and containment >= 0.56 and dt <= 6 * 3600:
                    matched_cluster = c
                    break
                # Tighter merge when same author posts rapid follow-up on exact same topic within 90m
                if p["handle"] in c["_handles"] and dt <= 5400 and n_inter >= 3 and sim >= 0.16:
                    matched_cluster = c
                    break

        if matched_cluster is None:
            clusters.append({
                "id": p["id"],
                "lead": p,
                "firstTs": p["createdTs"],
                "firstIso": p["createdIso"],
                "latestTs": p["createdTs"],
                "latestIso": p["createdIso"],
                "category": p.get("category", "us_stocks"),
                "isBreaking": bool(p.get("isBreaking")),
                "tier": p.get("tier", "T1"),
                "tickers": list(p.get("tickers", [])),
                "sources": [{
                    "handle": p["handle"],
                    "authorName": p["authorName"],
                    "tier": p.get("tier", "T1"),
                    "channel": p.get("channel", "Wire"),
                    "createdIso": p["createdIso"],
                    "createdTs": p["createdTs"],
                    "text": p["text"],
                    "textEn": p.get("textEn", p["text"]),
                    "url": p["url"],
                }],
                "_handles": {p["handle"]},
                "_tokens": set(m_toks),
                "_dtokens": set(d_toks),
                "_norm_fp": norm_fp,
            })
        else:
            if p["createdTs"] >= matched_cluster["latestTs"]:
                matched_cluster["latestTs"] = p["createdTs"]
                matched_cluster["latestIso"] = p["createdIso"]
            matched_cluster["_tokens"] |= m_toks
            # Keep _dtokens anchored to first 28 core tokens so cluster doesn't snowball into unrelated topics
            if len(matched_cluster["_dtokens"]) < 28:
                matched_cluster["_dtokens"] |= d_toks
            if p.get("isBreaking"):
                matched_cluster["isBreaking"] = True
            if _is_better_lead(p, matched_cluster["lead"]):
                matched_cluster["lead"] = p
                matched_cluster["tier"] = p.get("tier", matched_cluster["tier"])
            for tk in p.get("tickers", []):
                if tk not in matched_cluster["tickers"] and len(matched_cluster["tickers"]) < 6:
                    matched_cluster["tickers"].append(tk)
            if p["handle"] not in matched_cluster["_handles"]:
                matched_cluster["_handles"].add(p["handle"])
                matched_cluster["sources"].append({
                    "handle": p["handle"],
                    "authorName": p["authorName"],
                    "tier": p.get("tier", "T1"),
                    "channel": p.get("channel", "Wire"),
                    "createdIso": p["createdIso"],
                    "createdTs": p["createdTs"],
                    "text": p["text"],
                    "textEn": p.get("textEn", p["text"]),
                    "url": p["url"],
                })

    out: list[dict[str, Any]] = []
    for c in clusters:
        linked = match_market_for_tokens(c["_tokens"], c["category"], markets, mkt_tokens)
        lead = c["lead"]
        combined_en = " ".join(s.get("textEn") or s.get("text", "") for s in c["sources"][:3])
        vips = detect_vip_speakers(combined_en, lead["handle"])
        item_obj = {
            "id": c["id"],
            "handle": lead["handle"],
            "authorName": lead["authorName"],
            "tier": c["tier"],
            "channel": lead.get("channel", "Wire"),
            "text": lead["text"],
            "textEn": lead.get("textEn", lead["text"]),
            "url": lead["url"],
            "category": c["category"],
            "categoryLabel": CATEGORY_META.get(c["category"], CATEGORY_META["us_stocks"])["short"],
            "isBreaking": c["isBreaking"],
            "firstTs": c["firstTs"],
            "firstIso": c["firstIso"],
            "latestTs": c["latestTs"],
            "latestIso": c["latestIso"],
            "resonanceCount": len(c["sources"]),
            "sources": c["sources"],
            "tickers": c["tickers"],
            "vips": vips,
            "linkedMarket": linked,
            "_tokens": c["_tokens"],
        }
        cat_score, cat_tag, is_hard = score_buyside_catalyst(item_obj)
        if cat_score < 32:
            continue
        item_obj["catalystScore"] = cat_score
        item_obj["catalystTag"] = cat_tag
        item_obj["isBuySide"] = is_hard
        out.append(item_obj)

    out.sort(key=lambda x: x["latestTs"], reverse=True)
    return out


def build_top_2h_catalysts(clusters: list[dict[str, Any]], max_items: int = 6) -> dict[str, Any]:
    """Select the highest-impact market-moving catalysts from the past 2 hours (with graceful quiet-hours fallback)."""
    now_ts = int(time.time())
    strict_2h: list[tuple[float, dict[str, Any]]] = []
    extended_6h: list[tuple[float, dict[str, Any]]] = []

    for c in clusters:
        if not c.get("isBuySide") or c.get("catalystTag") == "📌 市场动态" or is_self_referential_polymarket(c):
            continue
        age = max(0, now_ts - int(c.get("latestTs") or 0))
        base = float(c.get("catalystScore") or 0)
        if age <= 7200:
            recency_boost = max(0.0, (7200 - age) / 7200.0) * 10.0
            strict_2h.append((base + recency_boost, c))
        elif age <= 6 * 3600 and base >= 52:
            extended_6h.append((base, c))

    strict_2h.sort(key=lambda x: x[0], reverse=True)
    extended_6h.sort(key=lambda x: x[0], reverse=True)

    picked: list[dict[str, Any]] = []
    used_mkts: set[str] = set()
    ticker_counts: dict[str, int] = {}

    def try_take(cand: dict[str, Any], in_2h: bool) -> bool:
        lm_id = (cand.get("linkedMarket") or {}).get("id")
        if lm_id and lm_id in used_mkts:
            return False
        tks = cand.get("tickers") or []
        lead_tk = tks[0] if tks else ""
        if lead_tk and ticker_counts.get(lead_tk, 0) >= 1:
            return False
        if lm_id:
            used_mkts.add(lm_id)
        if lead_tk:
            ticker_counts[lead_tk] = ticker_counts.get(lead_tk, 0) + 1
        entry = {k: v for k, v in cand.items() if k != "_tokens"}
        entry["within2h"] = in_2h
        picked.append(entry)
        return True

    for _, c in strict_2h:
        try_take(c, True)
        if len(picked) >= max_items:
            break

    strict_count = len(picked)
    if len(picked) < 4:
        for _, c in extended_6h:
            try_take(c, False)
            if len(picked) >= min(5, max_items):
                break

    return {
        "strict2hCount": strict_count,
        "windowNote": "过去 2 小时实锤催化剂" if strict_count >= 3 else "过去 2 小时（休市清淡期补充近 6h 高分催化剂）",
        "items": picked,
    }


SELF_PROMO_RE = re.compile(
    r"(new polymarket|新的\s*polymarket|polymarket\.com|poly\.market|\b\d{1,2}%\s*chance\b|odds\s+of|projected\s+to)",
    re.I,
)


def is_self_referential_polymarket(c: dict[str, Any]) -> bool:
    """True when @Polymarket is merely announcing its own market or recapping its own odds without external corroboration."""
    if c.get("handle") != "@Polymarket":
        return False
    if int(c.get("resonanceCount") or 1) >= 2:
        return False
    raw = f"{c.get('textEn') or ''} {c.get('text') or ''}"
    return bool(SELF_PROMO_RE.search(raw))


def attach_implied_baskets(
    markets: list[dict[str, Any]],
    anchors: list[dict[str, Any]],
    basket_quotes: dict[str, dict[str, Any]],
) -> None:
    """Attach 2-3 sensitive tradable assets + Priced-in vs Lagging divergence hint onto each Polymarket contract."""
    quote_pool: dict[str, dict[str, Any]] = {}
    for a in anchors:
        if a.get("id"):
            quote_pool[a["id"]] = a
    for k, q in (basket_quotes or {}).items():
        quote_pool[k] = q

    for m in markets:
        raw = _mkt_raw_text(m).lower()
        fam = m.get("topicFamily", "")
        cat = m.get("category", "us_stocks")
        picks: list[str] = []

        if fam == "gpu_rental_curve" or any(w in raw for w in ("nvidia", "jensen huang", "h100", "h200", "b200", "asml", "tsmc", "chip")):
            picks = ["NVDA", "SMH", "TSM"]
        elif "openai" in raw or "microsoft" in raw:
            picks = ["MSFT", "NVDA", "NQ"]
        elif "anthropic" in raw:
            picks = ["AMZN", "GOOGL", "NQ"]
        elif "tesla" in raw or "spacex" in raw or "elon" in raw:
            picks = ["TSLA", "NQ"]
        elif "meta" in raw:
            picks = ["META", "NQ"]
        elif "google" in raw or "gemini" in raw:
            picks = ["GOOGL", "NQ"]
        elif "bitcoin" in raw or "crypto" in raw or "encryption" in raw or "cloudflare" in raw:
            picks = ["BTC", "COIN", "NQ"]
        elif any(w in raw for w in ("iran", "israel", "hormuz", "opec", "oil", "saudi", "venezuela")):
            picks = ["WTI", "XLE", "GOLD"]
        elif any(w in raw for w in ("russia", "ukraine", "nato")):
            picks = ["WTI", "GOLD", "ES"]
        elif any(w in raw for w in ("fed", "fomc", "rate", "cpi", "inflation", "recession", "treasury")):
            picks = ["US10Y", "TLT", "NQ"]
        elif "tariff" in raw or "china" in raw or "canada" in raw or "mexico" in raw:
            picks = ["DXY", "ES", "US10Y"]
        elif cat == "tech_ai":
            picks = ["NQ", "SMH", "NVDA"]
        elif cat == "fed_macro":
            picks = ["US10Y", "DXY", "ES"]
        elif cat == "geopolitics":
            picks = ["WTI", "GOLD", "VIX"]
        else:
            picks = ["ES", "NQ", "VIX"]

        assets = []
        for sym in picks[:3]:
            q = quote_pool.get(sym)
            if q and q.get("price") is not None:
                assets.append({
                    "id": sym,
                    "name": q.get("name", sym),
                    "price": q["price"],
                    "kind": q.get("kind", "stock"),
                    "changePct": q.get("changePct"),
                    "changeBp": q.get("changeBp"),
                    "url": q.get("url", ""),
                })
        m["impliedAssets"] = assets

        # Compute PM actionable divergence / confirmation tag when odds move meaningfully
        m["signalHint"] = ""
        odds_move = abs(float(m.get("chg24h") or 0)) + abs(float(m.get("chg1h") or 0)) * 1.5
        if odds_move >= 8.0 and assets:
            lead_a = assets[0]
            asset_move = abs(float(lead_a.get("changeBp") or 0)) / 8.0 if lead_a.get("kind") == "yield" else abs(float(lead_a.get("changePct") or 0))
            if asset_move < 0.85:
                m["signalHint"] = f"⚡ 赔率先行异动 · {lead_a['id']} 尚未充分反应"
            elif asset_move >= 1.6:
                m["signalHint"] = f"🔗 与 {lead_a['id']} 盘面同步共振"


def build_near_catalysts(markets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Extract top upcoming catalysts resolving within 35 days, deduplicated by topicFamily."""
    near = [
        m for m in markets
        if m.get("horizonDays") is not None and 0 <= int(m["horizonDays"]) <= 35 and float(m.get("vol24h") or 0) >= 8000
    ]
    near.sort(key=lambda m: (int(m["horizonDays"]), -float(m.get("vol24h") or 0)))
    out = []
    seen_fam: set[str] = set()
    for m in near:
        fam = m.get("topicFamily", m["eventId"])
        if fam in seen_fam:
            continue
        seen_fam.add(fam)
        out.append({
            "id": m["id"],
            "question": m["question"],
            "category": m["category"],
            "categoryLabel": CATEGORY_META.get(m["category"], CATEGORY_META["us_stocks"])["short"],
            "days": int(m["horizonDays"]),
            "horizonTag": m.get("horizonTag", ""),
            "endDate": m.get("endDate", ""),
            "prob": m["prob"],
            "chg24h": m["chg24h"],
            "vol24h": m["vol24h"],
            "url": m["url"],
        })
        if len(out) >= 6:
            break
    return out


def build_flash_alerts(
    markets: list[dict[str, Any]],
    clusters: list[dict[str, Any]],
    cfg: dict[str, Any],
) -> list[dict[str, Any]]:
    alerts: list[dict[str, Any]] = []
    now_ts = int(time.time())
    th_1h = float(cfg.get("alertProb1hPct", 2.5))
    th_24h = float(cfg.get("alertProb24hPct", 6.0))
    mkt_by_id = {m["id"]: m for m in markets}
    family_counts: dict[str, int] = {}

    def can_take_family(fam: str, limit: int = 1) -> bool:
        return family_counts.get(fam, 0) < limit

    def record_family(fam: str) -> None:
        family_counts[fam] = family_counts.get(fam, 0) + 1

    # 1. Cross-verified resonance (independent external X/wire cluster linked to moving Polymarket contract)
    seen_mkt = set()
    for c in clusters:
        if now_ts - c["latestTs"] > 8 * 3600:
            continue
        # Block @Polymarket self-promo tweets from manufacturing circular "resonance"!
        if is_self_referential_polymarket(c):
            continue
        lm = c.get("linkedMarket")
        if lm and (abs(lm.get("chg1h", 0)) >= 1.5 or abs(lm.get("chg24h", 0)) >= 4.0 or c["resonanceCount"] >= 2):
            if lm["id"] in seen_mkt:
                continue
            full_m = mkt_by_id.get(lm["id"], {})
            fam = full_m.get("topicFamily", lm["id"])
            if not can_take_family(fam, limit=1):
                continue
            seen_mkt.add(lm["id"])
            record_family(fam)
            alerts.append({
                "kind": "resonance",
                "badge": "⚡ 推文×赔率共振",
                "severity": "high",
                "category": c["category"],
                "title": f"{lm['question']} → {lm['prob']}% ({lm['chg1h']:+.1f}% 1h / {lm['chg24h']:+.1f}% 24h)",
                "detail": f"{zh_src(c['handle'])}{' 等' + str(c['resonanceCount']) + '源' if c['resonanceCount'] > 1 else ''}：{c['text'][:115]}",
                "timeIso": c["latestIso"],
                "marketId": lm["id"],
                "url": lm["url"],
                "marketUrl": lm["url"],
                "postUrl": c["url"],
            })

    # 2. Pure Polymarket sharp odds moves / intraday whipsaws (capped at 1 per topicFamily!)
    for m in markets:
        if m["id"] in seen_mkt:
            continue
        fam = m.get("topicFamily", m["eventId"])
        if not can_take_family(fam, limit=1):
            continue
        if abs(m["chg1h"]) >= th_1h or abs(m["chg24h"]) >= th_24h or m.get("range24h", 0) >= 8.0:
            seen_mkt.add(m["id"])
            record_family(fam)
            dir_tag = "飙升" if (m["chg1h"] > 0 or m["chg24h"] > 0) else "跳水"
            alerts.append({
                "kind": "odds_spike",
                "badge": f"📊 赔率{dir_tag}",
                "severity": "high" if abs(m["chg1h"]) >= th_1h else "medium",
                "category": m["category"],
                "title": f"{m['question']} 现报 {m['prob']}%",
                "detail": f"1h {m['chg1h']:+.1f}% · 24h {m['chg24h']:+.1f}% · 日内振幅 {m.get('range24h', 0):.1f}% · 24h量 ${m['vol24h']:,.0f}",
                "timeIso": datetime.now(TZ_CN).isoformat(timespec="seconds"),
                "marketId": m["id"],
                "url": m["url"],
                "marketUrl": m["url"],
                "postUrl": "",
            })

    # 3. Multi-source or T0/Breaking X alerts within last 3 hours
    for c in clusters:
        if now_ts - c["latestTs"] > 3 * 3600 or is_self_referential_polymarket(c):
            continue
        if c["resonanceCount"] >= 2 or c["isBreaking"] or c["tier"] == "T0":
            alerts.append({
                "kind": "breaking_x",
                "badge": f"📡 多源突发 ×{c['resonanceCount']}" if c["resonanceCount"] >= 2 else "🚨 突发快讯",
                "severity": "high" if c["resonanceCount"] >= 2 else "medium",
                "category": c["category"],
                "title": f"{zh_src(c['handle'])} · {c['categoryLabel']}",
                "detail": c["text"][:130],
                "timeIso": c["latestIso"],
                "postId": c["id"],
                "url": c["url"],
                "marketUrl": (c.get("linkedMarket") or {}).get("url", ""),
                "postUrl": c["url"],
            })

    # Sort high severity first, cap at 8 crisp items
    sev_rank = {"high": 0, "medium": 1}
    kind_rank = {"resonance": 0, "odds_spike": 1, "breaking_x": 2}
    alerts.sort(key=lambda a: (sev_rank.get(a["severity"], 2), kind_rank.get(a["kind"], 3)))
    return alerts[:8]


def _lookup_prob_impact(history: list[dict[str, float]], event_ts: int) -> dict[str, float | None]:
    if not history:
        return {"probAt": None, "probAfter": None, "deltaAfter": None}
    # Find closest point to event_ts
    closest = min(history, key=lambda pt: abs(pt["t"] - event_ts))
    # Only annotate if event_ts is within curve range (+-3h buffer)
    if event_ts < history[0]["t"] - 3 * 3600 or event_ts > history[-1]["t"] + 3 * 3600:
        return {"probAt": closest["p"], "probAfter": history[-1]["p"], "deltaAfter": round(history[-1]["p"] - closest["p"], 1)}
    target_after = event_ts + 3600
    after_pt = min(history, key=lambda pt: abs(pt["t"] - target_after))
    if after_pt["t"] < closest["t"]:
        after_pt = history[-1]
    return {
        "probAt": round(closest["p"], 1),
        "probAfter": round(after_pt["p"], 1),
        "deltaAfter": round(after_pt["p"] - closest["p"], 1),
        "curveTs": closest["t"],
    }


def build_review_digest(
    markets: list[dict[str, Any]],
    clusters: list[dict[str, Any]],
    anchors: list[dict[str, Any]],
    review_hours: float = 24.0,
) -> dict[str, Any]:
    cutoff = int(time.time() - max(review_hours, 24.0) * 3600)
    recent_clusters = [c for c in clusters if c["latestTs"] >= cutoff] or clusters[:60]
    anchor_by_id = {a["id"]: a for a in anchors}

    # 1. Domain Pulse Cards across all 5 pillars (with full scrollable top markets & key news + URLs)
    domain_cards: list[dict[str, Any]] = []
    for cat_key, meta in CATEGORY_META.items():
        # Include primary category OR cross-tagged markets (e.g. Big Tech market cap / S&P / Tesla also appear in us_stocks)
        cat_mkts = [
            m for m in markets
            if m["category"] == cat_key or (cat_key == "us_stocks" and "us_stocks" in (m.get("categories") or []))
        ]
        cat_mkts_sorted = sorted(
            cat_mkts,
            key=lambda m: (abs(m["chg24h"]) + abs(m["chg1h"]) * 2.2 + m.get("range24h", 0) * 0.3, m["vol24h"]),
            reverse=True,
        )
        cat_posts_all = [c for c in recent_clusters if c["category"] == cat_key]
        cat_posts_bs = [c for c in cat_posts_all if c.get("isBuySide", True)]
        cat_posts = cat_posts_bs if len(cat_posts_bs) >= 3 else cat_posts_all
        # Rank important news by buy-side catalyst score, resonance, linked market, and recency
        cat_posts_ranked = sorted(
            cat_posts,
            key=lambda c: (
                1 if c.get("isBuySide") else 0,
                int(c.get("catalystScore") or 0),
                min(c.get("resonanceCount", 1), 4),
                c.get("latestTs", 0),
            ),
            reverse=True,
        )

        top_mover = cat_mkts_sorted[0] if cat_mkts_sorted else None
        top_post = cat_posts_ranked[0] if cat_posts_ranked else None
        anc = anchor_by_id.get(meta["anchor"])
        max_delta = max((abs(m["chg24h"]) for m in cat_mkts), default=0.0)
        pulse = "剧烈博弈" if max_delta >= 7.0 else ("异动升温" if (max_delta >= 2.5 or len(cat_posts) >= 8) else "平稳跟踪")
        domain_cards.append({
            "category": cat_key,
            "label": meta["label"],
            "short": meta["short"],
            "pulse": pulse,
            "marketCount": len(cat_mkts),
            "postCount": len(cat_posts),
            "topMarket": {
                "id": top_mover["id"],
                "question": top_mover["question"],
                "prob": top_mover["prob"],
                "chg24h": top_mover["chg24h"],
                "chg1h": top_mover["chg1h"],
                "url": top_mover["url"],
            } if top_mover else None,
            "markets": [
                {
                    "id": m["id"],
                    "question": m["question"],
                    "questionEn": m.get("questionEn", m["question"]),
                    "prob": m["prob"],
                    "chg1h": m["chg1h"],
                    "chg24h": m["chg24h"],
                    "vol24h": m["vol24h"],
                    "url": m["url"],
                }
                for m in cat_mkts_sorted[:6]
            ],
            "news": [
                {
                    "id": c["id"],
                    "source": zh_src(c["handle"]),
                    "handle": c["handle"],
                    "tier": c.get("tier", "T1"),
                    "resonanceCount": c.get("resonanceCount", 1),
                    "timeIso": c["latestIso"],
                    "text": c["text"][:135],
                    "textEn": (c.get("textEn") or "")[:160],
                    "url": c["url"],
                }
                for c in cat_posts_ranked[:10]
            ],
            "topHeadline": f"{zh_src(top_post['handle'])}：{top_post['text'][:90]}" if top_post else "暂无近期关键快讯",
            "anchor": {
                "name": anc["name"],
                "price": anc["price"],
                "changePct": anc["changePct"],
                "changeBp": anc["changeBp"],
                "url": anc.get("url", ""),
            } if anc else None,
        })

    # 2. Biggest Movers & Intraday Whipsaws Leaderboard
    def find_attribution(m: dict[str, Any]) -> tuple[str, str]:
        mt = tokenize(_mkt_raw_text(m))
        best_c = None
        best_s = 0.0
        for c in recent_clusters:
            if is_self_referential_polymarket(c):
                continue
            s = subject_relevance_score(mt, c["_tokens"], same_cat=(c["category"] == m["category"]))
            if s > best_s:
                best_s = s
                best_c = c
        if best_c and best_s >= 3.0:
            return f"{zh_src(best_c['handle'])}：{best_c['text'][:95]}", best_c.get("url", "")
        return f"盘口订单簿资金驱动 · 24h成交 ${m['vol24h']:,.0f}", ""

    sorted_up = sorted([m for m in markets if m["chg24h"] > 0.05], key=lambda x: (x["chg24h"], x["vol24h"]), reverse=True)[:5]
    sorted_dn = sorted([m for m in markets if m["chg24h"] < -0.05], key=lambda x: (x["chg24h"], -x["vol24h"]))[:5]
    sorted_whip = sorted([m for m in markets if m.get("range24h", 0) >= 1.5], key=lambda x: (x.get("range24h", 0), x["vol24h"]), reverse=True)[:5]

    def pack_mover(m: dict[str, Any]) -> dict[str, Any]:
        attr_txt, attr_url = find_attribution(m)
        return {
            "id": m["id"],
            "question": m["question"],
            "questionEn": m.get("questionEn", m["question"]),
            "category": m["category"],
            "categoryLabel": CATEGORY_META.get(m["category"], CATEGORY_META["us_stocks"])["short"],
            "prob": m["prob"],
            "chg1h": m["chg1h"],
            "chg24h": m["chg24h"],
            "low24h": m.get("low24h", m["prob"]),
            "high24h": m.get("high24h", m["prob"]),
            "range24h": m.get("range24h", 0.0),
            "vol24h": m["vol24h"],
            "url": m["url"],
            "attribution": attr_txt,
            "attributionUrl": attr_url,
        }

    movers = {
        "risers": [pack_mover(m) for m in sorted_up],
        "fallers": [pack_mover(m) for m in sorted_dn],
        "whipsaws": [pack_mover(m) for m in sorted_whip],
    }

    # 3. Event Storylines (Strict Entity-Grounded Causal Timeline + Topic Family Diversity Cap)
    storylines: list[dict[str, Any]] = []
    used_post_ids: set[str] = set()
    used_families: set[str] = set()

    # Pre-match genuine external related posts for all liquid markets with CLOB curves (strictly NO category padding & NO self-promo!)
    mkt_matches: dict[str, list[tuple[float, dict[str, Any]]]] = {}
    liquid_curve_mkts = [m for m in markets if m.get("history") and float(m.get("vol24h") or 0) >= 5000]
    for m in liquid_curve_mkts:
        mt = tokenize(_mkt_raw_text(m))
        hits: list[tuple[float, dict[str, Any]]] = []
        for c in recent_clusters:
            if is_self_referential_polymarket(c):
                continue
            sc = subject_relevance_score(mt, c["_tokens"], same_cat=(c["category"] == m["category"]))
            if sc >= 3.0:
                hits.append((sc, c))
        hits.sort(key=lambda x: (x[0], x[1]["resonanceCount"]), reverse=True)
        mkt_matches[m["id"]] = hits

    # Guarantee 1 seat per core sector first (capped at 1 per topicFamily so Nvidia/H200 never takes 5 seats!)
    seed_markets: list[dict[str, Any]] = []
    for cat_key in ("fed_macro", "us_stocks", "tech_ai", "geopolitics", "us_policy"):
        # First pass: has matched news; Second pass: highest anomaly in that category even if order-flow driven
        cat_cands = [
            m for m in liquid_curve_mkts
            if (m["category"] == cat_key or (cat_key == "us_stocks" and "us_stocks" in (m.get("categories") or [])))
            and m.get("topicFamily", m["eventId"]) not in used_families
        ]
        chosen = next((m for m in cat_cands if len(mkt_matches.get(m["id"], [])) >= 1), None) or (cat_cands[0] if cat_cands else None)
        if chosen:
            seed_markets.append(chosen)
            used_families.add(chosen.get("topicFamily", chosen["eventId"]))

    # Fill remaining up to 7 storylines with distinct topicFamilies only!
    for m in sorted(liquid_curve_mkts, key=lambda x: (1 if mkt_matches.get(x["id"]) else 0, x["anomalyScore"], x["vol24h"]), reverse=True):
        if len(seed_markets) >= 7:
            break
        fam = m.get("topicFamily", m["eventId"])
        if fam not in used_families:
            seed_markets.append(m)
            used_families.add(fam)

    for idx, pm in enumerate(seed_markets[:7]):
        pm_tokens = tokenize(_mkt_raw_text(pm))
        matched_posts = mkt_matches.get(pm["id"], [])
        # Prefer posts not already shown in an earlier storyline card so cards stay diverse
        ranked_for_card = sorted(
            matched_posts,
            key=lambda x: (0 if x[1]["id"] in used_post_ids else 1, x[0], x[1]["resonanceCount"]),
            reverse=True,
        )
        chosen_posts = [x[1] for x in ranked_for_card[:6]]
        # If all matched posts were already shown on a higher-ranked sibling storyline, keep only top 2 so we don't duplicate a 6-item wall
        if chosen_posts and all(cp["id"] in used_post_ids for cp in chosen_posts):
            chosen_posts = chosen_posts[:2]
        # Sort chronologically (oldest -> newest) for causal reading!
        chosen_posts.sort(key=lambda x: x["firstTs"])
        for cp in chosen_posts:
            used_post_ids.add(cp["id"])

        timeline_nodes = []
        for step_i, cp in enumerate(chosen_posts, start=1):
            impact = _lookup_prob_impact(pm.get("history", []), cp["firstTs"])
            timeline_nodes.append({
                "index": step_i,
                "postId": cp["id"],
                "timeIso": cp["firstIso"],
                "ts": cp["firstTs"],
                "curveTs": impact.get("curveTs") or cp["firstTs"],
                "handle": cp["handle"],
                "authorName": cp["authorName"],
                "tier": cp["tier"],
                "resonanceCount": cp["resonanceCount"],
                "text": cp["text"],
                "textEn": cp.get("textEn", cp["text"]),
                "url": cp["url"],
                "probAt": impact["probAt"],
                "probAfter": impact["probAfter"],
                "deltaAfter": impact["deltaAfter"],
            })

        siblings = [
            {"id": sm["id"], "question": sm["question"], "questionEn": sm.get("questionEn", sm["question"]), "prob": sm["prob"], "chg24h": sm["chg24h"], "url": sm["url"]}
            for sm in markets
            if sm["id"] != pm["id"] and (sm["eventId"] == pm["eventId"] or (sm["category"] == pm["category"] and len(pm_tokens & tokenize(_mkt_raw_text(sm))) >= 2))
        ][:3]

        cat_meta = CATEGORY_META.get(pm["category"], CATEGORY_META["us_stocks"])
        anc = anchor_by_id.get(cat_meta["anchor"])
        anc_str = ""
        if anc and anc.get("price") is not None:
            delta_txt = f"{anc['changeBp']:+.1f}bp" if anc["kind"] == "yield" and anc.get("changeBp") is not None else f"{(anc.get('changePct') or 0):+.2f}%"
            anc_str = f"联动资产 {anc['name']} 现报 {anc['price']} ({delta_txt})。"

        takeaway = (
            f"【{cat_meta['label']}】核心合约「{pm['question']}」当前定价 {pm['prob']}% "
            f"（1h {pm['chg1h']:+.1f}% / 24h {pm['chg24h']:+.1f}%，日内区间 {pm.get('low24h', pm['prob'])}%–{pm.get('high24h', pm['prob'])}%），"
            f"24h 成交额 ${pm['vol24h']:,.0f}。关联 {len(timeline_nodes)} 条关键信源节点。{anc_str}"
        )

        storylines.append({
            "id": f"story_{pm['id']}",
            "rank": idx + 1,
            "title": pm["question"],
            "subtitle": pm["eventTitle"] if pm["eventTitle"] != pm["question"] else "",
            "category": pm["category"],
            "categoryLabel": cat_meta["label"],
            "shortLabel": cat_meta["short"],
            "takeaway": takeaway,
            "primaryMarket": pm,
            "siblingMarkets": siblings,
            "anchor": anc,
            "timeline": timeline_nodes,
        })

    # 4. Also add a Pure Tech/Stock X Hot Topic card if a major multi-source X cluster wasn't attached to a Polymarket curve
    unattached_hot = [
        c for c in recent_clusters
        if c["id"] not in used_post_ids and (c["resonanceCount"] >= 2 or c["category"] == "tech_ai")
    ][:5]

    # 5. Build Markdown Briefing for 1-click export / copy / AI follow-up
    now_str = datetime.now(TZ_CN).strftime("%Y-%m-%d %H:%M")
    md_lines = [
        f"# X & Polymarket 跨市场监控与复盘简报 ({now_str} 北京时间)",
        "",
        "## 一、 五大板块盘面脉搏",
    ]
    for dc in domain_cards:
        tm = dc["topMarket"]
        tm_txt = f"{tm['question']} ({tm['prob']}%, 24h {tm['chg24h']:+.1f}%)" if tm else "暂无活跃合约"
        md_lines.append(f"- **{dc['label']} [{dc['pulse']}]**：焦点盘口 `{tm_txt}` ｜ 最新快讯：{dc['topHeadline']}")
    md_lines.extend(["", "## 二、 事件因果复盘主线"])
    for st in storylines[:5]:
        md_lines.append(f"### {st['rank']}. [{st['shortLabel']}] {st['title']}")
        md_lines.append(f"- **复盘结论**：{st['takeaway']}")
        for nd in st["timeline"][:4]:
            t_hm = nd["timeIso"][11:16] if len(nd["timeIso"]) >= 16 else nd["timeIso"]
            p_tag = f" *(当时赔率 {nd['probAt']}% → 1h后 {nd['deltaAfter']:+.1f}%)*" if nd.get("probAt") is not None and nd.get("deltaAfter") is not None else ""
            md_lines.append(f"  - `{t_hm}` **{nd['handle']}**: {nd['text'][:120]}{p_tag}")
        md_lines.append("")

    return {
        "generatedAt": datetime.now(TZ_CN).isoformat(timespec="seconds"),
        "reviewHours": review_hours,
        "domainCards": domain_cards,
        "movers": movers,
        "storylines": storylines,
        "unattachedHot": [
            {k: v for k, v in c.items() if k != "_tokens"}
            for c in unattached_hot
        ],
        "markdownBrief": "\n".join(md_lines),
    }
