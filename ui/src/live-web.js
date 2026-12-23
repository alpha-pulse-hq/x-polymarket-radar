/**
 * Browser-direct real-time overlay & zero-leak Chinese self-healing engine for Public Web Mode
 * (CORS-enabled: Polymarket Gamma + chunked Google clients5 + independent MyMemory non-Google fallback).
 */

const LIVE_ACTORS = [];

const CAT_SHORT = {
  us_stocks: '美股',
  tech_ai: '科技/AI',
  fed_macro: '宏观/联储',
  geopolitics: '地缘',
  us_policy: '政局/政策',
};

const TRANS_CACHE_KEY = 'xp_web_zh_cache_v2';
const BOILERPLATE_STRIP_RE = /(\(\s*(?:记者|By)\s*[:：][^)]*\)|（\s*(?:记者|By)\s*[:：][^）]*）|【(?:突发|最新|快讯|独家|深度长文)】|https?:\/\/\S+|\$[A-Z]{2,6}\b|@[A-Za-z0-9_]+)/gi;

function loadZhCache() {
  try {
    const raw = JSON.parse(localStorage.getItem(TRANS_CACHE_KEY) || '{}');
    const clean = {};
    for (const [k, v] of Object.entries(raw)) {
      if (isTranslatedZh(v)) clean[k] = v;
    }
    return clean;
  } catch {
    return {};
  }
}

function saveZhCache(obj) {
  try {
    const entries = Object.entries(obj).filter(([, v]) => isTranslatedZh(v)).slice(-320);
    localStorage.setItem(TRANS_CACHE_KEY, JSON.stringify(Object.fromEntries(entries)));
  } catch {}
}

function fetchTimeout(url, ms = 5500, init = {}) {
  const ctrl = new AbortController();
  const id = setTimeout(() => ctrl.abort(), ms);
  return fetch(url, { ...init, signal: ctrl.signal, cache: 'no-store' }).finally(() => clearTimeout(id));
}

function classifyClientText(txt, fallback = 'us_stocks') {
  const s = (txt || '').toLowerCase();
  if (/\b(ai|openai|gpt|anthropic|claude|gemini|nvidia|nvda|h100|b200|chip|semiconductor|gpu|spacex|starship|neuralink|robotics|elon musk|sam altman|huang)\b/.test(s)) return 'tech_ai';
  if (/\b(iran|israel|gaza|ukraine|russia|putin|nato|taiwan|ceasefire|missile|strike|war|sanctions|military|hormuz)\b/.test(s)) return 'geopolitics';
  if (/\b(fed|fomc|powell|rate|bps|cpi|inflation|payroll|gdp|recession|treasury|yield|tariff|dollar|oil|gold|ecb|boj)\b/.test(s)) return 'fed_macro';
  if (/\b(trump|white house|senate|congress|hearing|supreme court|sec|doj|antitrust|bill|shutdown)\b/.test(s)) return 'us_policy';
  if (/\b(s&p|nasdaq|dow|stocks|earnings|valuation|market cap|ipo|tesla|apple|microsoft|amazon|meta|bitcoin|btc)\b/.test(s)) return 'us_stocks';
  return fallback === 'all' ? '' : fallback;
}

/**
 * Strict genuine-Chinese validator: strips '(记者: ...)', '(By: ...)', '【突发】', URLs & cashtags first
 * so mixed English + '(记者: Muyao Shen)' NEVER fools the browser into skipping translation!
 */
export function isTranslatedZh(s) {
  if (!s || typeof s !== 'string') return false;
  const core = s.replace(BOILERPLATE_STRIP_RE, ' ');
  const cjk = (core.match(/[\u4e00-\u9fff]/g) || []).length;
  const latin = (core.match(/[A-Za-z]/g) || []).length;
  if (latin === 0) return true;
  if (latin <= 6) return cjk >= 2;
  return cjk >= 4 && cjk >= latin * 0.15;
}

function cleanPreEn(t) {
  return String(t || '')
    .replace(/[\r\n]+/g, ' ')
    .replace(/^\s*JUST IN\s*[:：]?\s*/i, '【最新】')
    .replace(/^\s*BREAKING\s*[:：]?\s*/i, '【突发】')
    .replace(/\(\s*By:\s*([^)]+)\)/gi, '（记者：$1）')
    .trim();
}

function cleanPostZh(t) {
  return String(t || '')
    .replace(/^上一篇\s*[:：]\s*/, '【最新】')
    .replace(/\(\s*(?:记者|By)\s*[:：]\s*([^)]+)\)/gi, '（记者：$1）')
    .trim();
}

async function translateSingleMyMemory(text) {
  const s = cleanPreEn(text).slice(0, 440);
  if (!s) return '';
  try {
    const res = await fetchTimeout(`https://api.mymemory.translated.net/get?langpair=en|zh-CN&q=${encodeURIComponent(s)}`, 5500);
    if (!res.ok) return '';
    const data = await res.json();
    const out = cleanPostZh(data?.responseData?.translatedText || '');
    if (out && !out.toUpperCase().includes('MYMEMORY WARNING') && isTranslatedZh(out)) return out;
  } catch {}
  return '';
}

async function translateBatchBrowser(texts) {
  const cache = loadZhCache();
  const uniqueMissing = [...new Set(texts.map(t => String(t || '').trim()).filter(t => t && !isTranslatedZh(t) && !isTranslatedZh(cache[t])))];
  if (uniqueMissing.length === 0) return cache;

  // Split into safe chunks <= 1500 URL-encoded bytes (typically 3-4 items) so GET URLs NEVER hit 413/400!
  const chunks = [];
  let curChunk = [];
  let curBytes = 0;
  for (const item of uniqueMissing) {
    const encLen = encodeURIComponent(cleanPreEn(item)).length + 4;
    if (curChunk.length > 0 && (curBytes + encLen > 1500 || curChunk.length >= 4)) {
      chunks.push(curChunk);
      curChunk = [];
      curBytes = 0;
    }
    curChunk.push(item);
    curBytes += encLen;
  }
  if (curChunk.length > 0) chunks.push(curChunk);

  await Promise.allSettled(
    chunks.map(async chunk => {
      try {
        const cleaned = chunk.map(cleanPreEn);
        const qs = cleaned.map(c => `q=${encodeURIComponent(c)}`).join('&');
        const res = await fetchTimeout(`https://clients5.google.com/translate_a/t?client=dict-chrome-ex&sl=en&tl=zh-CN&${qs}`, 5500);
        if (res.ok) {
          const data = await res.json();
          if (Array.isArray(data) && data.length === chunk.length) {
            chunk.forEach((orig, idx) => {
              const rawZh = Array.isArray(data[idx]) ? data[idx][0] : data[idx];
              const cleanZh = cleanPostZh(rawZh);
              if (isTranslatedZh(cleanZh)) cache[orig] = cleanZh;
            });
          }
        }
      } catch {}

      // Per-item fallback via independent non-Google MyMemory API if Google was blocked/429'd
      for (const orig of chunk) {
        if (!isTranslatedZh(cache[orig])) {
          const mm = await translateSingleMyMemory(orig);
          if (isTranslatedZh(mm)) cache[orig] = mm;
        }
      }
    }),
  );

  saveZhCache(cache);
  return cache;
}

function detectClientVips(txt) {
  const s = (txt || '').toLowerCase();
  const out = [];
  const rules = [
    ['特朗普', 'politics', /\b(donald trump|president trump|trump's|\btrump\b)\b/],
    ['马斯克', 'tech', /\b(elon musk|musk's|\bmusk\b)\b/],
    ['黄仁勋', 'tech', /\b(jensen huang|ceo huang|\bhuang\b)\b/],
    ['奥特曼', 'tech', /\b(sam altman|\baltman\b)\b/],
    ['鲍威尔', 'finance', /\b(jerome powell|chair powell|\bpowell\b)\b/],
    ['财长贝森特', 'finance', /\b(scott bessent|\bbessent\b)\b/],
    ['戴蒙(摩根大通)', 'finance', /\b(jamie dimon|\bdimon\b)\b/],
    ['巴菲特', 'finance', /\b(warren buffett|\bbuffett\b)\b/],
    ['阿克曼', 'finance', /\b(bill ackman|\backman\b)\b/],
    ['达利欧', 'finance', /\b(ray dalio|\bdalio\b)\b/],
    ['扎克伯格', 'tech', /\b(zuckerberg)\b/],
    ['纳德拉', 'tech', /\b(nadella)\b/],
    ['普京', 'politics', /\b(putin|kremlin)\b/],
    ['泽连斯基', 'politics', /\b(zelensky)\b/],
    ['内塔尼亚胡', 'politics', /\b(netanyahu)\b/],
  ];
  for (const [name, group, re] of rules) {
    if (re.test(s)) out.push({ name, group });
    if (out.length >= 3) break;
  }
  return out;
}

function nowShanghaiIso() {
  const now = new Date();
  const parts = new Intl.DateTimeFormat('sv-SE', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit',
    hour12: false,
  }).formatToParts(now);
  const g = t => parts.find(p => p.type === t)?.value || '00';
  return `${g('year')}-${g('month')}-${g('day')}T${g('hour')}:${g('minute')}:${g('second')}+08:00`;
}

export async function enrichWithBrowserLive(baseData) {
  if (!baseData || !Array.isArray(baseData.markets)) return { data: baseData, liveUpdated: false };
  let anyLiveHit = false;
  const nowSec = Math.floor(Date.now() / 1000);

  // 1. Live Polymarket Odds Refresh (2 compact batch calls for all 48 markets)
  const mkts = baseData.markets.map(m => ({ ...m, history: Array.isArray(m.history) ? [...m.history] : [] }));
  const chunks = [mkts.slice(0, 24), mkts.slice(24, 48)].filter(c => c.length > 0);

  const pmPromises = chunks.map(async chunk => {
    const qs = chunk.map(m => `id=${encodeURIComponent(m.id)}`).join('&');
    const resp = await fetchTimeout(`https://gamma-api.polymarket.com/markets?${qs}`, 5500);
    if (!resp.ok) throw new Error(`pm ${resp.status}`);
    return resp.json();
  });

  const existingUrls = new Set();
  for (const c of (baseData.clusters || [])) {
    if (c.url) existingUrls.add(c.url);
    for (const s of (c.sources || [])) {
      if (s.url) existingUrls.add(s.url);
    }
  }
  const cloudLatestTs = Math.max(0, ...(baseData.clusters || []).map(c => Number(c.latestTs || 0)));

  const actorPromises = LIVE_ACTORS.map(async src => {
    const resp = await fetchTimeout(
      `https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed?actor=${encodeURIComponent(src.actor)}&limit=5&filter=posts_no_replies`,
      5000,
    );
    if (!resp.ok) throw new Error(`x ${resp.status}`);
    const json = await resp.json();
    const items = [];
    for (const entry of (json.feed || [])) {
      const post = entry.post || {};
      const rec = post.record || {};
      let txt = String(rec.text || '').trim();
      const ext = post.embed?.external;
      if (ext?.title && !txt.toLowerCase().includes(String(ext.title).toLowerCase())) {
        txt = txt ? `${txt} — ${ext.title}` : String(ext.title);
      }
      if (!txt || txt.length < 14) continue;
      const ts = Math.floor(new Date(rec.createdAt || Date.now()).getTime() / 1000);
      if (ts <= cloudLatestTs - 60 || nowSec - ts > 12 * 3600) continue;
      const cat = classifyClientText(txt, src.cat);
      if (!cat) continue;
      const rkey = String(post.uri || '').split('/').pop() || String(ts);
      const url = (ext?.uri && !ext.uri.includes('bsky.app')) ? ext.uri : `https://bsky.app/profile/${src.actor}/post/${rkey}`;
      if (existingUrls.has(url)) continue;

      items.push({
        id: `live_${src.id}_${rkey}`,
        handle: src.handle,
        authorName: src.name,
        tier: src.tier,
        channel: 'Live',
        textEn: txt.slice(0, 480),
        url,
        category: cat,
        categoryLabel: CAT_SHORT[cat] || '美股',
        isBreaking: /\b(BREAKING|JUST IN|ALERT|URGENT)\b/i.test(txt) || src.tier === 'T0',
        firstTs: ts,
        latestTs: ts,
        firstIso: new Date(ts * 1000).toISOString(),
        latestIso: new Date(ts * 1000).toISOString(),
        resonanceCount: 1,
        sources: [],
        tickers: (txt.match(/\$[A-Z]{2,5}\b/g) || []).map(x => x.slice(1)),
      });
    }
    return items;
  });

  const [pmSettled, xSettled] = await Promise.all([
    Promise.allSettled(pmPromises),
    Promise.allSettled(actorPromises),
  ]);

  const liveById = new Map();
  for (const r of pmSettled) {
    if (r.status === 'fulfilled' && Array.isArray(r.value)) {
      for (const item of r.value) {
        if (item?.id) liveById.set(String(item.id), item);
      }
    }
  }
  if (liveById.size > 0) {
    anyLiveHit = true;
    for (const m of mkts) {
      const lv = liveById.get(String(m.id));
      if (!lv) continue;
      let prices = lv.outcomePrices;
      if (typeof prices === 'string') {
        try { prices = JSON.parse(prices); } catch { prices = null; }
      }
      const yesP = Array.isArray(prices) && prices.length ? Number(prices[0]) : Number(lv.lastTradePrice);
      if (Number.isFinite(yesP)) {
        const newProb = Math.round(yesP * 1000) / 10;
        m.prob = newProb;
        if (m.history.length > 0) {
          const lastPt = m.history[m.history.length - 1];
          if (nowSec - lastPt.t >= 180) {
            m.history.push({ t: nowSec, p: newProb });
          } else {
            lastPt.p = newProb;
          }
          const p1h = [...m.history].reverse().find(pt => nowSec - pt.t >= 3300)?.p ?? m.history[0].p;
          m.chg1h = Math.round((newProb - p1h) * 100) / 100;
          m.chg24h = Math.round((newProb - m.history[0].p) * 100) / 100;
          m.high24h = Math.max(m.high24h ?? newProb, newProb);
          m.low24h = Math.min(m.low24h ?? newProb, newProb);
        } else {
          if (lv.oneHourPriceChange != null) m.chg1h = Math.round(Number(lv.oneHourPriceChange) * 10000) / 100;
          if (lv.oneDayPriceChange != null) m.chg24h = Math.round(Number(lv.oneDayPriceChange) * 10000) / 100;
        }
      }
      if (lv.volume24hr != null && Number.isFinite(Number(lv.volume24hr))) {
        m.vol24h = Math.round(Number(lv.volume24hr));
      }
    }
  }

  const freshPosts = [];
  const seenNewUrls = new Set();
  for (const r of xSettled) {
    if (r.status === 'fulfilled' && Array.isArray(r.value)) {
      if (r.value.length >= 0) anyLiveHit = true;
      for (const p of r.value) {
        if (!seenNewUrls.has(p.url)) {
          seenNewUrls.add(p.url);
          freshPosts.push(p);
        }
      }
    }
  }

  let mergedClusters = (baseData.clusters || []).map(c => ({ ...c }));
  let nextTop2h = baseData.top2hCatalysts
    ? { ...baseData.top2hCatalysts, items: (baseData.top2hCatalysts.items || []).map(it => ({ ...it })) }
    : baseData.top2hCatalysts;
  let nextAlerts = (baseData.alerts || []).map(a => ({ ...a }));
  let translatedFreshCount = 0;

  if (freshPosts.length > 0) {
    freshPosts.sort((a, b) => b.latestTs - a.latestTs);
    const topFresh = freshPosts.slice(0, 12);
    const zhMap = await translateBatchBrowser(topFresh.map(p => p.textEn));
    const validZhPosts = [];
    for (const p of topFresh) {
      const zh = zhMap[p.textEn];
      if (zh && isTranslatedZh(zh)) {
        p.text = zh;
        p.vips = detectClientVips(p.textEn);
        validZhPosts.push(p);
      }
    }
    translatedFreshCount = validZhPosts.length;
    mergedClusters = [...validZhPosts, ...mergedClusters];
  }

  // Self-heal ANY untranslated or '(记者: ...)'-poisoned English items across top2h, alerts, clusters & review!
  const stragglerTexts = [];
  for (const it of (nextTop2h?.items || [])) {
    if (it && !isTranslatedZh(it.text) && (it.textEn || it.text)) {
      stragglerTexts.push(String(it.textEn || it.text).trim());
    }
  }
  for (const a of nextAlerts) {
    if (a && a.detail && !isTranslatedZh(a.detail)) {
      stragglerTexts.push(String(a.detail).trim());
    }
  }
  for (const c of mergedClusters.slice(0, 60)) {
    if (c && !isTranslatedZh(c.text) && (c.textEn || c.text)) {
      stragglerTexts.push(String(c.textEn || c.text).trim());
    }
  }

  const mktMap = new Map(mkts.map(m => [String(m.id), m]));
  const nextReview = baseData.review ? { ...baseData.review } : null;
  if (nextReview) {
    if (Array.isArray(nextReview.storylines)) {
      nextReview.storylines = nextReview.storylines.map(st => {
        const updatedPm = st.primaryMarket?.id ? mktMap.get(String(st.primaryMarket.id)) : null;
        return updatedPm ? { ...st, primaryMarket: updatedPm } : st;
      });
    }
    if (Array.isArray(nextReview.domainCards)) {
      nextReview.domainCards = nextReview.domainCards.map(dc => ({
        ...dc,
        markets: (dc.markets || []).map(dm => {
          const u = mktMap.get(String(dm.id));
          return u ? { ...dm, prob: u.prob, chg1h: u.chg1h, chg24h: u.chg24h } : dm;
        }),
        posts: (dc.posts || []).map(dp => {
          if (dp && !isTranslatedZh(dp.text) && (dp.textEn || dp.text)) {
            stragglerTexts.push(String(dp.textEn || dp.text).trim());
          }
          return { ...dp };
        }),
      }));
    }
  }

  if (stragglerTexts.length > 0) {
    const healMap = await translateBatchBrowser([...new Set(stragglerTexts)].slice(0, 28));
    for (const it of (nextTop2h?.items || [])) {
      const key = String(it?.textEn || it?.text || '').trim();
      if (it && !isTranslatedZh(it.text) && isTranslatedZh(healMap[key])) {
        it.text = healMap[key];
      }
    }
    for (const a of nextAlerts) {
      const key = String(a?.detail || '').trim();
      if (a && !isTranslatedZh(a.detail) && isTranslatedZh(healMap[key])) {
        a.detail = healMap[key];
      }
    }
    for (const c of mergedClusters) {
      const key = String(c?.textEn || c?.text || '').trim();
      if (c && !isTranslatedZh(c.text) && isTranslatedZh(healMap[key])) {
        c.text = healMap[key];
      }
    }
    if (nextReview?.domainCards) {
      for (const dc of nextReview.domainCards) {
        for (const dp of (dc.posts || [])) {
          const key = String(dp?.textEn || dp?.text || '').trim();
          if (dp && !isTranslatedZh(dp.text) && isTranslatedZh(healMap[key])) {
            dp.text = healMap[key];
          }
        }
      }
    }
  }

  return {
    liveUpdated: anyLiveHit,
    newPostsCount: translatedFreshCount,
    data: {
      ...baseData,
      fetchedAt: anyLiveHit ? nowShanghaiIso() : baseData.fetchedAt,
      top2hCatalysts: nextTop2h,
      alerts: nextAlerts,
      markets: mkts,
      clusters: mergedClusters,
      review: nextReview,
    },
  };
}
