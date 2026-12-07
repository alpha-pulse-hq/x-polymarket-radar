"""Zero-leak English-to-Chinese translator using multi-q JSON array endpoint + retry + strict CJK cache validation."""
from __future__ import annotations

import concurrent.futures
import hashlib
import json
import re
import time
import urllib.parse
import urllib.request
from typing import Any

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
CJK_RE = re.compile(r"[\u4e00-\u9fff]")

PRE_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^\s*FinancialJuice\s*[:：\-—]\s*", re.I), ""),
    (re.compile(r"^\s*(?:BREAKING NEWS|BREAKING)\s*[:：\-—]?\s*", re.I), "【突发】"),
    (re.compile(r"^\s*JUST IN\s*[:：\-—]?\s*", re.I), "【最新】"),
    (re.compile(r"^\s*(?:ALERT|URGENT|FLASH)\s*[:：\-—]?\s*", re.I), "【快讯】"),
    (re.compile(r"^\s*EXCLUSIVE\s*[:：\-—]?\s*", re.I), "【独家】"),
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
    (re.compile(r"\s*\([A-Za-z\s\.\-']{3,28}\)"), ""),
    (re.compile(r"美联储\s*(\d+)\s*月决定"), r"美联储\1月利率决议"),
    (re.compile(r"盲视植入物"), "「盲视」(Blindsight) 视觉芯片植入物"),
    (re.compile(r"\[\s*突发\s*\]"), "【突发】"),
    (re.compile(r"\[\s*最新\s*\]"), "【最新】"),
    (re.compile(r"\[\s*快讯\s*\]"), "【快讯】"),
    (re.compile(r"\[\s*独家\s*\]"), "【独家】"),
]


def text_hash(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()


def has_chinese(s: str) -> bool:
    return len(CJK_RE.findall(s or "")) >= 2


def is_mostly_chinese(s: str) -> bool:
    if not s:
        return True
    cjk = len(CJK_RE.findall(s))
    ascii_alpha = len(re.findall(r"[A-Za-z]", s))
    return cjk >= 4 and cjk >= ascii_alpha * 0.45


def preprocess_en(text: str) -> str:
    t = re.sub(r"\s+", " ", (text or "").strip())
    for pat, rep in PRE_RULES:
        t = pat.sub(rep, t)
    return t.strip()


def postprocess_zh(text: str) -> str:
    t = (text or "").strip()
    for pat, rep in POST_RULES:
        t = pat.sub(rep, t)
    t = re.sub(r"\s+([，。！？；：])", r"\1", t)
    return t.strip()


def _translate_single_gtx(text: str) -> str:
    q = urllib.parse.quote(re.sub(r"[\r\n]+", " ", text).strip())
    if not q:
        return ""
    # Primary fast single-string endpoint (works reliably across both cloud & restricted domestic networks)
    try:
        url_c5 = f"https://clients5.google.com/translate_a/t?client=dict-chrome-ex&sl=en&tl=zh-CN&q={q}"
        req_c5 = urllib.request.Request(url_c5, headers={"User-Agent": UA})
        with urllib.request.urlopen(req_c5, timeout=4.5) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        if isinstance(data, list) and data:
            elem = data[0]
            raw_zh = elem[0] if isinstance(elem, list) and elem else (elem if isinstance(elem, str) else "")
            if raw_zh and has_chinese(str(raw_zh)):
                return postprocess_zh(str(raw_zh))
    except Exception:
        pass

    # Secondary fallback via translate.googleapis.com
    try:
        url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=zh-CN&dt=t&q={q}"
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=4.5) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        segs = data[0] if isinstance(data, list) and data else []
        out = "".join(seg[0] for seg in segs if isinstance(seg, list) and seg and seg[0])
        if out:
            return postprocess_zh(out)
    except Exception:
        pass
    return ""


def _translate_multi_q_json(items: list[str]) -> list[str]:
    """Use Google clients5 multi-q JSON array endpoint: zero newline splitting bugs."""
    if not items:
        return []
    cleaned = [re.sub(r"[\r\n]+", " ", preprocess_en(x)) for x in items]
    qs = "&".join("q=" + urllib.parse.quote(c) for c in cleaned)
    if len(qs) > 3200 and len(items) > 1:
        mid = len(items) // 2
        return _translate_multi_q_json(items[:mid]) + _translate_multi_q_json(items[mid:])

    for attempt in range(3):
        try:
            url = f"https://clients5.google.com/translate_a/t?client=dict-chrome-ex&sl=en&tl=zh-CN&{qs}"
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=9.5) as resp:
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
                    return out
        except Exception:
            time.sleep(0.4 * (attempt + 1))

    # Individual gtx fallback for every item in this small batch
    results: list[str] = []
    for raw, cl in zip(items, cleaned):
        zh = _translate_single_gtx(cl)
        results.append(zh if zh else raw)
    return results


def translate_strings_cached(texts: list[str], store: Any) -> dict[str, str]:
    """Return {original_text: zh_text}. Never caches untranslated English leaks."""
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
        if is_mostly_chinese(s):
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
        c_val = cached.get(h, "")
        # Only trust cached entry if it genuinely contains Chinese characters!
        if c_val and has_chinese(c_val):
            result[s] = c_val
        else:
            missing.append(s)

    if not missing:
        return result

    # Batches of 6 with max_workers=3 keeps GET URL well under 2KB and avoids 429 rate-limiting
    batches = [missing[i : i + 6] for i in range(0, len(missing), 6)]
    new_rows: list[tuple[str, str, str]] = []

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        for batch, zh_list in zip(batches, pool.map(_translate_multi_q_json, batches)):
            for orig, zh in zip(batch, zh_list):
                if not has_chinese(zh):
                    # Extra single retry if batch item still had no CJK
                    retry_zh = _translate_single_gtx(preprocess_en(orig))
                    if has_chinese(retry_zh):
                        zh = retry_zh
                final_zh = zh if zh else orig
                result[orig] = final_zh
                # Strictly NEVER cache untranslated English into SQLite!
                if has_chinese(final_zh):
                    new_rows.append((hash_map[orig], orig, final_zh))

    if new_rows:
        store.save_translations(new_rows)

    return result


def localize_markets_and_posts(
    markets: list[dict[str, Any]],
    posts: list[dict[str, Any]],
    store: Any,
) -> None:
    """In-place attach Chinese primary fields while preserving *En original fields (strictly .strip()-normalized so trailing spaces never miss zh_map)."""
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
        # Clean ugly self-RT prefix if already stored in DB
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
