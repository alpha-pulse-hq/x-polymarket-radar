/**
 * Browser-direct real-time overlay for Public Web Mode (CORS-enabled: Polymarket Gamma + Bluesky X Mirrors + GTranslate).
 * Gracefully degrades to cloud radar-data.json if any upstream is unreachable on restricted mobile networks.
 */

const LIVE_ACTORS = [
  { id: 'x_polymarket', handle: '@Polymarket', name: 'Polymarket 实时突发', tier: 'T1', actor: 'polymarket.extwitter.link', cat: 'all' },
  { id: 'x_sentdefender', handle: '@sentdefender', name: '地缘军情雷达', tier: 'T1', actor: 'sentdefenderx.bsky.social', cat: 'geopolitics' },
  { id: 'x_unusualwhales', handle: '@unusual_whales', name: '美股异动巨鲸', tier: 'T1', actor: 'unusualwhales.bsky.social', cat: 'us_stocks' },
  { id: 'x_nicktimiraos', handle: '@NickTimiraos', name: '新美联储通讯社', tier: 'T0', actor: 'nicktimiraos.bsky.social', cat: 'fed_macro' },
  { id: 'x_wsj', handle: '@WSJ', name: '华尔街日报', tier: 'T1', actor: 'wsj.com', cat: 'all' },
  { id: 'x_bloomberg', handle: '@business', name: '彭博社', tier: 'T1', actor: 'bloomberg.com', cat: 'all' },
  { id: 'x_ft', handle: '@FT', name: '英国金融时报', tier: 'T1', actor: 'financialtimes.com', cat: 'all' },
  { id: 'x_reuters', handle: '@Reuters', name: '路透社', tier: 'T1', actor: 'reuters.com', cat: 'geopolitics' },
];

const CAT_SHORT = {
  us_stocks: '美股',
  tech_ai: '科技/AI',
  fed_macro: '宏观/联储',
  geopolitics: '地缘',
  us_policy: '政局/政策',
};

const TRANS_CACHE_KEY = 'xp_web_zh_cache_v1';

function loadZhCache() {
  try { return JSON.parse(localStorage.getItem(TRANS_CACHE_KEY) || '{}'); } catch { return {}; }
}

function saveZhCache(obj) {
  try {
    const entries = Object.entries(obj).slice(-300);
    localStorage.setItem(TRANS_CACHE_KEY, JSON.stringify(Object.fromEntries(entries)));
  } catch {}
}

function fetchTimeout(url, ms = 5500) {
  const ctrl = new AbortController();
  const id = setTimeout(() => ctrl.abort(), ms);
  return fetch(url, { signal: ctrl.signal, cache: 'no-store' }).finally(() => clearTimeout(id));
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

async function translateBatchBrowser(texts) {
  const cache = loadZhCache();
  const missing = texts.filter(t => t && !cache[t]);
  if (missing.length > 0) {
    try {
      const cleaned = missing.map(t => t.replace(/[\r\n]+/g, ' ').replace(/^\s*JUST IN\s*[:：]?\s*/i, '【最新】').replace(/^\s*BREAKING\s*[:：]?\s*/i, '【突发】'));
      const q = encodeURIComponent(cleaned.join('\n'));
      const res = await fetchTimeout(`https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=zh-CN&dt=t&q=${q}`, 4500);
      if (res.ok) {
        const data = await res.json();
        const merged = (data?.[0] || []).map(seg => seg?.[0] || '').join('');
        const lines = merged.split('\n');
        if (lines.length === missing.length) {
          missing.forEach((orig, idx) => {
            cache[orig] = (lines[idx] || orig).replace(/^上一篇\s*[:：]\s*/, '【最新】').trim();
          });
          saveZhCache(cache);
        }
      }
    } catch {}
  }
  return cache;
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

  // 2. Live X-Mirror / Breaking Wire Refresh for posts newer than cloud snapshot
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

  // Apply live Polymarket prices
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

  // Apply live new X posts + translate to Chinese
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

  let mergedClusters = baseData.clusters || [];
  if (freshPosts.length > 0) {
    freshPosts.sort((a, b) => b.latestTs - a.latestTs);
    const topFresh = freshPosts.slice(0, 15);
    const zhMap = await translateBatchBrowser(topFresh.map(p => p.textEn));
    for (const p of topFresh) {
      p.text = zhMap[p.textEn] || p.textEn;
    }
    mergedClusters = [...topFresh, ...mergedClusters];
  }

  // Sync primaryMarket prob inside review storylines too
  const mktMap = new Map(mkts.map(m => [String(m.id), m]));
  const nextReview = baseData.review ? { ...baseData.review } : null;
  if (nextReview && Array.isArray(nextReview.storylines)) {
    nextReview.storylines = nextReview.storylines.map(st => {
      const updatedPm = st.primaryMarket?.id ? mktMap.get(String(st.primaryMarket.id)) : null;
      return updatedPm ? { ...st, primaryMarket: updatedPm } : st;
    });
  }

  return {
    liveUpdated: anyLiveHit,
    newPostsCount: freshPosts.length,
    data: {
      ...baseData,
      fetchedAt: anyLiveHit ? nowShanghaiIso() : baseData.fetchedAt,
      markets: mkts,
      clusters: mergedClusters,
      review: nextReview,
    },
  };
}
