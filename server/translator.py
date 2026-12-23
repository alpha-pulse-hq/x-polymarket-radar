"""Zero-leak English-to-Chinese translator:
- Strict CJK ratio validator (prevents '(记者: ...)' or '【突发】' tags from poisoning SQLite cache with English text)
- Tier 1: Google clients5 multi-q HTTP POST (zero URL-length limit)
- Tier 2: Google translate_a/single gtx HTTP POST
- Tier 3: Independent non-Google MyMemory Cloud API fallback (survives Azure/GitHub Actions Google IP 429s)
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import html
import json
import re
import time
import urllib.parse
import urllib.request
from typing import Any

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
BOILERPLATE_STRIP_RE = re.compile(
    r"(\(\s*(?:记者|By)\s*[:：][^)]*\)|（\s*(?:记者|By)\s*[:：][^）]*）|"
    r"【(?:突发|最新|快讯|独家|深度长文)】|https?://\S+|\$[A-Z]{2,6}\b|@[A-Za-z0-9_]+)",
    re.I,
)
EN_WORDS_RE = re.compile(r"[A-Za-z]{3,}")

PRE_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^\s*FinancialJuice\s*[:：\-—]\s*", re.I), ""),
    (re.compile(r"^\s*(?:BREAKING NEWS|BREAKING)\s*[:：\-—]?\s*", re.I), "【突发】"),
    (re.compile(r"^\s*JUST IN\s*[:：\-—]?\s*", re.I), "【最新】"),
    (re.compile(r"^\s*(?:ALERT|URGENT|FLASH)\s*[:：\-—]?\s*", re.I), "【快讯】"),
    (re.compile(r"^\s*EXCLUSIVE\s*[:：\-—]?\s*", re.I), "【独家】"),
    (re.compile(r"\(\s*By:\s*([^)]+)\)", re.I), r"（记者：\1）"),
    (re.compile(r"\b(\d+)\+?\s*bps\s+decrease\b", re.I), r"降息\1个基点"),
    (re.compile(r"\b(\d+)\+?\s*bps\s+increase\b", re.I), r"加息\1个基点"),
    (re.compile(r"\bNo change\b", re.I), "维持不变"),
    (re.compile(r"\bFed Decision\b", re.I), "美联储利率决议"),
    (re.compile(r"\bUS\s+x\s+Iran\b", re.I), "美伊"),
    (re.compile(r"\bIsrael\s+x\s+Iran\b", re.I), "以伊"),
    (re.compile(r"\bRussia\s+x\s+Ukraine\b", re.I), "俄乌"),
    (re.compile(r"\bUS\s+x\s+China\b", re.I), "中美"),
    (re.compile(r"\bchip controls\b", re.I), "芯片出口管制"),
    (re.compile(r"\bMarket Cap\b", re.I), "市值"),
    (re.compile(r"\bLargest Company\b", re.I), "全球市值第一公司"),
    (re.compile(r"\baverage rental price\b", re.I), "平均租赁价格"),
    (re.compile(r"\bEffective Ceasefire\b", re.I), "实质停火"),
    (re.compile(r"\bout as ([A-Za-z0-9\s]+?) CEO(?: again)? by\s*\.\.\.\?", re.I), r"卸任 \1 CEO 截止于"),
    (re.compile(r"\bout as ([A-Za-z0-9\s]+?) CEO(?: again)? by\b", re.I), r"卸任 \1 CEO 截止于"),
    (re.compile(r"\bout by\s*\.\.\.\?", re.I), "会在截止日前下台/离任吗？"),
    (re.compile(r"\bout by\s*\(([^)]+)\)\?", re.I), r"会在 \1 前下台/离任吗？"),
    (re.compile(r"\bformed by\s*\.\.\.\?", re.I), "会在截止日前组建完成吗？"),
    (re.compile(r"\bformed by\s*\(([^)]+)\)\?", re.I), r"会在 \1 前组建完成吗？"),
    (re.compile(r"\bbegins by\s*\.\.\.\?", re.I), "会在截止日前开始吗？"),
    (re.compile(r"\bbegins by\s*\(([^)]+)\)\?", re.I), r"会在 \1 前开始吗？"),
    (re.compile(r"\bcontinues through\s*\(([^)]+)\)\?", re.I), r"会持续至 \1 吗？"),
    (re.compile(r"\bApplied Digital\b", re.I), "Applied Digital(算力商)"),
    (re.compile(r"\bAnthropic,?\s+PBC\b", re.I), "Anthropic"),
]

POST_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^上一篇\s*[:：]\s*"), "【最新】"),
    (re.compile(r"\(\s*(?:记者|By)\s*[:：]\s*([^)]+)\)", re.I), r"（记者：\1）"),
    (re.compile(r"\s*\([A-Za-z\s\.\-']{3,28}\)$"), ""),
    (re.compile(r"美联储\s*(\d+)\s*月决定"), r"美联储\1月利率决议"),
    (re.compile(r"盲视植入物"), "「盲视」(Blindsight) 视觉芯片植入物"),
    (re.compile(r"\[\s*突发\s*\]"), "【突发】"),
    (re.compile(r"\[\s*最新\s*\]"), "【最新】"),
    (re.compile(r"\[\s*快讯\s*\]"), "【快讯】"),
    (re.compile(r"\[\s*独家\s*\]"), "【独家】"),
]


def text_hash(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()


def needs_translation(s: str) -> bool:
    """False for pure numbers, dates, tickers, or strings already translated into Chinese."""
    if not s:
        return False
    core = BOILERPLATE_STRIP_RE.sub(" ", s)
    en_words = EN_WORDS_RE.findall(core)
    if len(en_words) < 2:
        # Single short English label like "Yes", "No", "June 30" still needs translation if no Chinese
        cjk = len(CJK_RE.findall(core))
        latin = len(re.findall(r"[A-Za-z]", core))
        return cjk == 0 and latin >= 3
    return not is_genuinely_chinese(s)


def is_genuinely_chinese(s: str) -> bool:
    """Strict CJK validator that strips '(记者: ...)', '【突发】', URLs, and tickers so mixed boilerplate never fools cache!"""
    if not s:
        return False
    core = BOILERPLATE_STRIP_RE.sub(" ", s)
    cjk = len(CJK_RE.findall(core))
    latin = len(re.findall(r"[A-Za-z]", core))
    if latin == 0:
        return True
    if latin <= 6:
        return cjk >= 2
    return cjk >= 4 and cjk >= latin * 0.15


def has_chinese(s: str) -> bool:
    """Backwards-compatible alias upgraded to strict genuine-Chinese check (or no-English check)."""
    if not s:
        return False
    if not needs_translation(s):
        return True
    return is_genuinely_chinese(s)


def is_mostly_chinese(s: str) -> bool:
    if not s:
        return True
    core = BOILERPLATE_STRIP_RE.sub(" ", s)
    cjk = len(CJK_RE.findall(core))
    ascii_alpha = len(re.findall(r"[A-Za-z]", core))
    if ascii_alpha == 0:
        return True
    return cjk >= 4 and cjk >= ascii_alpha * 0.42


def preprocess_en(text: str) -> str:
    t = re.sub(r"\s+", " ", (text or "").strip())
    for pat, rep in PRE_RULES:
        t = pat.sub(rep, t)
    return t.strip()


def postprocess_zh(text: str) -> str:
    t = html.unescape((text or "").strip())
    for pat, rep in POST_RULES:
        t = pat.sub(rep, t)
    t = re.sub(r"\s+([，。！？；：])", r"\1", t)
    return t.strip()


def _translate_mymemory_chunk(chunk_en: str) -> str:
    """Independent non-Google cloud fallback (Translated.net / MyMemory, max ~480 bytes per query)."""
    s = chunk_en.strip()
    if not s:
        return ""
    try:
        q = urllib.parse.quote(s)
        url = f"https://api.mymemory.translated.net/get?langpair=en|zh-CN&q={q}"
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=6.5) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        out = str((data.get("responseData") or {}).get("translatedText") or "").strip()
        if out and "MYMEMORY WARNING" not in out.upper() and "QUERY LENGTH LIMIT" not in out.upper():
            return postprocess_zh(out)
    except Exception:
        pass
    return ""


def _translate_mymemory_full(text: str) -> str:
    """Translate arbitrary-length string via MyMemory by splitting cleanly at sentence boundary <= 430 chars."""
    s = re.sub(r"[\r\n]+", " ", text).strip()
    if not s:
        return ""
    if len(s.encode("utf-8")) <= 450:
        return _translate_mymemory_chunk(s)
    # Split into <=420-char segments on sentence or space boundaries
    parts: list[str] = []
    rem = s
    while rem:
        if len(rem.encode("utf-8")) <= 430:
            parts.append(rem)
            break
        win = rem[:380]
        cut = max(win.rfind(". "), win.rfind(" — "), win.rfind("; "), win.rfind(", "))
        if cut < 140:
            cut = win.rfind(" ")
        if cut < 80:
            cut = 360
        else:
            cut += 1
        parts.append(rem[:cut].strip())
        rem = rem[cut:].strip()
    zh_parts = [_translate_mymemory_chunk(p) for p in parts if p]
    if zh_parts and all(zh_parts):
        return postprocess_zh(" ".join(zh_parts))
    return ""


def _translate_single_fallback(text: str) -> str:
    """Multi-provider single-string fallback: clients5 POST -> gtx POST -> independent MyMemory API."""
    clean = re.sub(r"[\r\n]+", " ", text).strip()
    if not clean:
        return ""

    # 1. clients5 POST
    try:
        body = urllib.parse.urlencode([("q", clean)]).encode("utf-8")
        req_c5 = urllib.request.Request(
            "https://clients5.google.com/translate_a/t?client=dict-chrome-ex&sl=en&tl=zh-CN",
            data=body,
            headers={"User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"},
            method="POST",
        )
        with urllib.request.urlopen(req_c5, timeout=5.0) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        if isinstance(data, list) and data:
            elem = data[0]
            raw_zh = elem[0] if isinstance(elem, list) and elem else (elem if isinstance(elem, str) else "")
            cand = postprocess_zh(str(raw_zh or ""))
            if is_genuinely_chinese(cand):
                return cand
    except Exception:
        pass

    # 2. translate.googleapis.com gtx POST
    try:
        body_gtx = urllib.parse.urlencode([("q", clean)]).encode("utf-8")
        req_gtx = urllib.request.Request(
            "https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=zh-CN&dt=t",
            data=body_gtx,
            headers={"User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"},
            method="POST",
        )
        with urllib.request.urlopen(req_gtx, timeout=5.0) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        segs = data[0] if isinstance(data, list) and data else []
        out = postprocess_zh("".join(seg[0] for seg in segs if isinstance(seg, list) and seg and seg[0]))
        if is_genuinely_chinese(out):
            return out
    except Exception:
        pass

    # 3. Independent non-Google MyMemory Cloud fallback (immune to Google datacenter IP 429s)
    mm_zh = _translate_mymemory_full(clean)
    if is_genuinely_chinese(mm_zh):
        return mm_zh

    return ""


def _translate_multi_q_post(items: list[str]) -> list[str]:
    """Use Google clients5 multi-q JSON array via HTTP POST + per-item multi-provider fallback."""
    if not items:
        return []
    cleaned = [re.sub(r"[\r\n]+", " ", preprocess_en(x)) for x in items]
    body_bytes = urllib.parse.urlencode([("q", c) for c in cleaned]).encode("utf-8")

    for attempt in range(2):
        try:
            req = urllib.request.Request(
                "https://clients5.google.com/translate_a/t?client=dict-chrome-ex&sl=en&tl=zh-CN",
                data=body_bytes,
                headers={"User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=8.5) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            if isinstance(data, list) and len(data) == len(items):
                out: list[str] = []
                for elem in data:
                    if isinstance(elem, str):
                        out.append(postprocess_zh(elem))
                    elif isinstance(elem, list) and elem:
                        out.append(postprocess_zh(str(elem[0])))
                    else:
                        out.append("")
                if all(out):
                    time.sleep(0.12)
                    return out
        except Exception:
            time.sleep(0.45 * (attempt + 1))

    # Multi-provider individual fallback (clients5 -> gtx -> MyMemory)
    results: list[str] = []
    for raw, cl in zip(items, cleaned):
        zh = _translate_single_fallback(cl)
        results.append(zh if zh else raw)
    return results


def translate_strings_cached(texts: list[str], store: Any) -> dict[str, str]:
    """Return {original_text: zh_text}. Automatically purges poisoned cache rows and never stores English leaks."""
    unique: list[str] = []
    seen: set[str] = set()
    result: dict[str, str] = {}

    for t in texts:
        if not t or not isinstance(t, str):
            continue
        s = t.strip()
        if not s or s in seen:
            continue
        seen.add(s)
        if not needs_translation(s) or is_mostly_chinese(s):
            result[s] = s
        else:
            unique.append(s)

    if not unique:
        return result

    hash_map = {s: text_hash(s) for s in unique}
    cached = store.get_translations(list(hash_map.values()))

    missing: list[str] = []
    for s in unique:
        h = hash_map[s]
        c_val = (cached.get(h) or "").strip()
        # Strictly verify cached entry is GENUINELY Chinese (auto-purges legacy '(记者: ...)' poisoned rows!)
        if c_val and is_genuinely_chinese(c_val):
            result[s] = c_val
        else:
            missing.append(s)

    if not missing:
        return result

    # Batches of 6 with max_workers=2 prevents burst 429s on long-running 5.5h cloud patrol runners
    batches = [missing[i : i + 6] for i in range(0, len(missing), 6)]
    new_rows: list[tuple[str, str, str]] = []

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        for batch, zh_list in zip(batches, pool.map(_translate_multi_q_post, batches)):
            for orig, zh in zip(batch, zh_list):
                if needs_translation(orig) and not is_genuinely_chinese(zh):
                    retry_zh = _translate_single_fallback(preprocess_en(orig))
                    if is_genuinely_chinese(retry_zh):
                        zh = retry_zh
                final_zh = zh if zh else orig
                result[orig] = final_zh
                if is_genuinely_chinese(final_zh):
                    new_rows.append((hash_map[orig], orig, final_zh))

    if new_rows:
        store.save_translations(new_rows)

    return result


def localize_markets_and_posts(
    markets: list[dict[str, Any]],
    posts: list[dict[str, Any]],
    store: Any,
) -> None:
    """In-place attach Chinese primary fields while preserving *En original fields."""
    pool_texts: list[str] = []
    for m in markets:
        q_en = (m.get("questionEn") or m.get("question") or "").strip()
        et_en = (m.get("eventTitleEn") or m.get("eventTitle") or "").strip()
        m["questionEn"] = q_en
        m["eventTitleEn"] = et_en
        pool_texts.append(q_en)
        pool_texts.append(et_en)
        for ts_item in m.get("termStructure", []):
            tq_en = (ts_item.get("questionEn") or ts_item.get("question") or "").strip()
            ts_item["questionEn"] = tq_en
            pool_texts.append(tq_en)

    for p in posts:
        t_en = (p.get("textEn") or p.get("text") or "").strip()
        t_en = re.sub(r"^(Donald Trump:\s*)RT\s*@\s*realDonaldTrump\b\s*:?\s*", r"\1", t_en, flags=re.I).strip()
        p["textEn"] = t_en
        pool_texts.append(t_en)

    zh_map = translate_strings_cached(pool_texts, store)

    for m in markets:
        m["question"] = zh_map.get(m["questionEn"], m["questionEn"])
        m["eventTitle"] = zh_map.get(m["eventTitleEn"], m["eventTitleEn"])
        for ts_item in m.get("termStructure", []):
            ts_item["question"] = zh_map.get(ts_item["questionEn"], ts_item["questionEn"])

    for p in posts:
        p["text"] = zh_map.get(p["textEn"], p["textEn"])
