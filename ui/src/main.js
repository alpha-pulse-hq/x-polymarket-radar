import { App, applyDocumentTheme, applyHostStyleVariables } from '@modelcontextprotocol/ext-apps';
import { renderMiniSparkline, renderAnnotatedStoryChart } from './charts.js';
import { enrichWithBrowserLive } from './live-web.js';

const CATEGORIES = [
  { id: 'all', label: '全部板块', icon: '🌐' },
  { id: 'us_stocks', label: '美股与大盘', icon: '📈' },
  { id: 'tech_ai', label: '重大科技 / AI', icon: '🧠' },
  { id: 'fed_macro', label: '金融经济 / 联储', icon: '🏦' },
  { id: 'geopolitics', label: '地缘政治', icon: '🌍' },
  { id: 'us_policy', label: '政局与政策', icon: '🏛️' },
];

const KIND_LABELS = {
  bsky: 'X实时镜像',
  rss: '实时快讯源',
  trump_rss: 'Truth原帖直连',
  gnews_rss: '人物言论专线',
  x_direct: '原生X直连',
};

const BOOKMARK_TYPE_LABELS = {
  market: '盘口合约',
  post: '快讯情报',
  story: '复盘主线',
};

const AUTHOR_ZH_MAP = {
  '@WSJTech': '华尔街日报科技首发',
  '@theinformation': 'The Information硅谷内幕',
  '@BBGTech': '彭博科技专线',
  '@BBGMarkets': '彭博全球市场专线',
  '@FTTech': '英国金融时报科技专线',
  '@AIExclusives': 'AI巨头独家专线',
  '@berber_jin1': 'WSJ首席记者Berber Jin',
  '@MeghanBobrowsky': 'WSJ记者Bobrowsky',
  '@realDonaldTrump': '特朗普Truth原帖',
  '@TechTitans': '科技领袖发声',
  '@FederalReserve': '美联储官方',
  '@FinanceTitans': '金融领袖发声',
  '@PoliticalLeaders': '政要关键表态',
  '@Polymarket': 'Polymarket突发',
  '@FinancialJuice': '全球宏观快讯',
  '@Techmeme': '硅谷科技快讯',
  '@sentdefender': '地缘军情雷达',
  '@NickTimiraos': '新美联储通讯社',
  '@unusual_whales': '美股异动巨鲸',
  '@zerohedge': '华尔街零对冲',
  '@verge': 'The Verge科技',
  '@Barchart': '美股图表数据',
  '@WSJ': '华尔街日报',
  '@business': '彭博社',
  '@FT': '英国金融时报',
  '@Reuters': '路透社',
  '@CNBC': 'CNBC财经',
  '@DeItaone': 'Walter极速电报',
  '@KobeissiLetter': 'Kobeissi宏观',
  '@elonmusk': '马斯克',
  '@sama': '奥特曼(OpenAI)',
  '@OpenAI': 'OpenAI官方',
  '@DarioAmodei': '阿莫迪(Anthropic)',
  '@AnthropicAI': 'Anthropic官方',
  '@satyanadella': '纳德拉(微软)',
  '@sundarpichai': '皮查伊(谷歌)',
  '@SemiAnalysis_': 'SemiAnalysis算力研究',
  '@dylan522p': 'Dylan Patel(芯片)',
  '@jukan05': 'Jukan半导体链',
  '@trendforce': 'TrendForce集邦',
  '@QihongF44102': 'AI产业挖掘',
  '@theo': 'Theo(AI工程)',
  '@GavinSBaker': 'Gavin Baker(Atreides)',
  '@citrini': 'Citrini跨资产研究',
  '@MapleLeafCap': 'Jason Kam(买方研究)',
  '@BillAckman': '阿克曼(潘兴广场)',
  '@wallstengine': '华尔街引擎快讯',
  '@GlobalMktObserv': '全球市场观察',
  '@biancoresearch': 'Jim Bianco(固收宏观)',
  '@capn_pirate': '杰克船长宏观策略',
  '@elerianm': '埃里安(宏观经济)',
  '@jasonfurman': 'Jason Furman(哈佛经济)',
  '@charliebilello': 'Bilello跨资产数据',
  '@markgurman': 'Gurman(彭博硬件内幕)',
  '@TrumpDailyPosts': '特朗普动态速递',
  '@WhiteHouse': '美国白宫',
  '@politico': 'Politico白宫国会专线',
};

function fmtAuthor(handle, fallbackName = '') {
  const zh = AUTHOR_ZH_MAP[handle];
  if (zh) return `${zh} ${handle}`;
  if (fallbackName && fallbackName !== handle) return `${fallbackName} (${handle})`;
  return handle;
}

const IS_PUBLIC_WEB = Boolean(typeof window !== 'undefined' && window.__PUBLIC_SITE_MODE__);
const LOCAL_BK_KEY = 'xp_radar_bookmarks_v1';
const LAST_VISIT_KEY = 'xp_radar_last_visit_v1';
const SOUND_ALERT_KEY = 'xp_radar_sound_v1';

function loadSoundPref() {
  try {
    return localStorage.getItem(SOUND_ALERT_KEY) === '1';
  } catch {
    return false;
  }
}

const seenAlertKeys = new Set();
let baselineAlertsLoaded = false;

function playAlertChime() {
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const now = ctx.currentTime;
    [880, 1174.66].forEach((freq, idx) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(freq, now + idx * 0.13);
      gain.gain.setValueAtTime(0.001, now + idx * 0.13);
      gain.gain.exponentialRampToValueAtTime(0.16, now + idx * 0.13 + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + idx * 0.13 + 0.24);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now + idx * 0.13);
      osc.stop(now + idx * 0.13 + 0.25);
    });
  } catch {}
}

function checkAndTriggerBrowserAlerts(data) {
  const alerts = data?.alerts || [];
  const freshImportant = [];
  for (const a of alerts) {
    const k = `${a.kind}_${a.marketId || a.title}`;
    if (!seenAlertKeys.has(k)) {
      seenAlertKeys.add(k);
      if (baselineAlertsLoaded && (a.kind === 'resonance' || a.kind === 'odds_spike')) {
        freshImportant.push(a);
      }
    }
  }
  baselineAlertsLoaded = true;
  if (!state.soundAlert || !freshImportant.length) return;

  playAlertChime();
  const top = freshImportant[0];
  showToast(`🔔 新异动：${top.title}`);
  try {
    if (typeof Notification !== 'undefined' && Notification.permission === 'granted') {
      const n = new Notification(`⚡ ${top.badge} · X & Polymarket`, {
        body: `${top.title}\n${(top.detail || '').slice(0, 90)}`,
      });
      n.onclick = () => {
        window.focus();
        if (top.marketUrl) openExternal(top.marketUrl);
      };
    }
  } catch {}
}

function loadLastVisit() {
  try {
    const raw = localStorage.getItem(LAST_VISIT_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function saveCurrentAsLastVisit(data) {
  if (!data) return;
  try {
    const probs = {};
    for (const m of (data.markets || [])) {
      probs[m.id] = m.prob;
    }
    const snap = { ts: Math.floor(Date.now() / 1000), probs };
    localStorage.setItem(LAST_VISIT_KEY, JSON.stringify(snap));
    return snap;
  } catch {
    return null;
  }
}

let prevVisit = loadLastVisit();

function loadLocalBookmarks() {
  try {
    const raw = localStorage.getItem(LOCAL_BK_KEY);
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

function saveLocalBookmarks(list) {
  try {
    localStorage.setItem(LOCAL_BK_KEY, JSON.stringify(list));
  } catch {}
}

const state = {
  mode: 'intraday', // 'intraday' | 'vips' | 'review' | 'bookmarks'
  vipFilter: 'all', // 'all' | '特朗普' | '马斯克' | 'tech' | 'finance' | 'politics'
  onlySinceLast: false,
  soundAlert: loadSoundPref(),
  langMode: 'zh', // 'zh' | 'bi'
  category: 'all',
  search: '',
  pmSort: 'anomaly', // 'anomaly' | 'chg1h' | 'chg24h' | 'vol24h'
  xFilter: 'buyside', // 'buyside' | 'all' | 'vips' | 'breaking' | 'resonance' | 'linked'
  selectedMarketId: '',
  expandedClusters: {},
  reviewHours: 24,
  archiveDate: 'live',
  archiveView: null,
  pollSec: 120,
  settingsOpen: false,
  busy: false,
  canMessageHost: false,
  toast: '',
  data: null,
};

let mcpApp = null;
let pollTimer = null;
let toastTimer = null;

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, ch => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[ch]));
}

function fmtUsd(v) {
  const n = Number(v || 0);
  if (n >= 1e6) return `$${(n / 1e6).toFixed(2)}M`;
  if (n >= 1e3) return `$${(n / 1e3).toFixed(0)}K`;
  return `$${n.toFixed(0)}`;
}

function fmtDelta(v, suffix = '%') {
  const n = Number(v || 0);
  const sign = n > 0 ? '+' : '';
  return `${sign}${n.toFixed(1)}${suffix}`;
}

function fmtTime(iso, withDate = false, withSec = false) {
  if (!iso) return '--:--';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso).slice(11, 16);
  const opts = withDate
    ? { timeZone: 'Asia/Shanghai', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', ...(withSec ? { second: '2-digit' } : {}), hour12: false }
    : { timeZone: 'Asia/Shanghai', hour: '2-digit', minute: '2-digit', ...(withSec ? { second: '2-digit' } : {}), hour12: false };
  return d.toLocaleString('zh-CN', opts);
}

function fmtAgo(tsSec) {
  if (!tsSec) return '';
  const diff = Math.max(0, Math.floor(Date.now() / 1000) - Number(tsSec));
  if (diff < 60) return `${diff}秒前`;
  if (diff < 3600) return `${Math.floor(diff / 60)}分钟前`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}小时前`;
  return `${Math.floor(diff / 86400)}天前`;
}

function showToast(msg) {
  state.toast = msg;
  renderToast();
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    state.toast = '';
    renderToast();
  }, 2600);
}

function renderToast() {
  let el = document.getElementById('xp-toast-el');
  if (!state.toast) {
    if (el) el.remove();
    return;
  }
  if (!el) {
    el = document.createElement('div');
    el.id = 'xp-toast-el';
    el.className = 'xp-toast';
    document.body.appendChild(el);
  }
  el.textContent = state.toast;
}

function openExternal(url) {
  if (!url) return;
  if (mcpApp) {
    mcpApp.openLink({ url }).catch(() => window.open(url, '_blank', 'noopener'));
  } else {
    window.open(url, '_blank', 'noopener');
  }
}

function syncTheme(ctx) {
  if (!ctx) return;
  if (ctx.theme) {
    applyDocumentTheme(ctx.theme);
    document.documentElement.setAttribute('data-theme', ctx.theme);
  }
  if (ctx.styles?.variables) {
    applyHostStyleVariables(ctx.styles.variables);
  }
}

function isBookmarked(itemType, itemId) {
  const list = state.data?.bookmarks || [];
  return list.some(b => b.itemType === itemType && b.itemId === itemId);
}

async function toggleBookmark(itemType, itemId, title, payload = {}) {
  if (IS_PUBLIC_WEB || !mcpApp) {
    const cur = state.data?.bookmarks || loadLocalBookmarks();
    const idx = cur.findIndex(b => b.itemType === itemType && b.itemId === itemId);
    let next;
    if (idx >= 0) {
      next = cur.filter((_, i) => i !== idx);
      showToast('已从本机收藏夹移除');
    } else {
      next = [{ itemType, itemId, title, savedAt: new Date().toISOString(), payload }, ...cur];
      showToast('⭐ 已保存在当前设备收藏夹');
    }
    saveLocalBookmarks(next);
    if (state.data) state.data.bookmarks = next;
    renderAll();
    return;
  }
  try {
    const res = await mcpApp.callServerTool({
      name: 'app_toggle_bookmark',
      arguments: { itemType, itemId, title, payload },
    });
    const sc = res?.structuredContent;
    if (sc && state.data) {
      state.data.bookmarks = sc.bookmarks || [];
      showToast(sc.action === 'saved' ? '⭐ 已加入复盘收藏夹' : '已移出收藏夹');
      renderAll();
    }
  } catch (e) {
    showToast(`收藏失败: ${e.message || e}`);
  }
}

async function refreshRadar(force = true, customHours = null) {
  if (state.busy) return;
  if (IS_PUBLIC_WEB) {
    state.busy = true;
    renderTopbarOnly();
    try {
      let base = state.data;
      const tsNow = Date.now();
      const feedUrls = [
        `https://raw.githubusercontent.com/alpha-pulse-hq/x-polymarket-radar/refs/heads/live-data/radar-data.json?t=${tsNow}`,
        `https://raw.githubusercontent.com/alpha-pulse-hq/x-polymarket-radar/live-data/radar-data.json?t=${tsNow}`,
        `./radar-data.json?t=${tsNow}`,
      ];
      const settledFeeds = await Promise.allSettled(
        feedUrls.map(async u => {
          const ctrl = new AbortController();
          const tid = setTimeout(() => ctrl.abort(), 5000);
          try {
            const r = await fetch(u, { cache: 'no-store', signal: ctrl.signal });
            if (!r.ok) throw new Error(String(r.status));
            return await r.json();
          } finally {
            clearTimeout(tid);
          }
        })
      );
      let bestJson = null;
      let bestSnapTs = -1;
      for (const s of settledFeeds) {
        if (s.status === 'fulfilled' && s.value && Array.isArray(s.value.markets)) {
          const snapTs = Date.parse(s.value.fetchedAt || '') || 0;
          if (snapTs > bestSnapTs) {
            bestSnapTs = snapTs;
            bestJson = s.value;
          }
        }
      }
      if (bestJson) base = bestJson;
      const { data: liveMerged, liveUpdated, newPostsCount } = await enrichWithBrowserLive(base);
      if (liveMerged) {
        liveMerged.bookmarks = loadLocalBookmarks();
        state.data = liveMerged;
        state.archiveDate = 'live';
        state.archiveView = null;
        checkAndTriggerBrowserAlerts(liveMerged);
      }
      if (force) {
        showToast(liveUpdated
          ? `⚡ 已实时直连刷新盘口与快讯${newPostsCount ? ` (+${newPostsCount}条新快讯)` : ''}`
          : `✅ 已同步云端最新快照 (${fmtTime(state.data?.fetchedAt)})`);
      }
    } catch (e) {
      if (force) showToast(`同步提示: 当前展示内置最新快照`);
    } finally {
      state.busy = false;
      renderAll();
    }
    return;
  }
  if (!mcpApp) return;
  state.busy = true;
  renderTopbarOnly();
  try {
    const res = await mcpApp.callServerTool({
      name: 'app_load_radar',
      arguments: {
        refresh: Boolean(force),
        reviewHours: Number(customHours || state.reviewHours || 24),
      },
    });
    if (res?.structuredContent) {
      state.data = res.structuredContent;
      state.archiveDate = 'live';
      state.archiveView = null;
      checkAndTriggerBrowserAlerts(state.data);
    }
  } catch (e) {
    showToast(`刷新异常: ${e.message || e}`);
  } finally {
    state.busy = false;
    renderAll();
  }
}

function resetPollTimer() {
  if (pollTimer) clearInterval(pollTimer);
  pollTimer = null;
  if ((mcpApp || IS_PUBLIC_WEB) && state.pollSec > 0) {
    pollTimer = setInterval(() => {
      if (state.mode === 'intraday' && !state.settingsOpen) {
        refreshRadar(false);
      }
    }, state.pollSec * 1000);
  }
}

function renderBiText(zh, en, extraStyle = '') {
  const z = zh || en || '';
  const e = en && en !== z ? en : '';
  if (state.langMode === 'bi' && e) {
    return `<div style="${extraStyle}">${esc(z)}<div style="font-size:11px;color:var(--muted);font-weight:400;margin-top:2px;line-height:1.38;">${esc(e)}</div></div>`;
  }
  return `<span title="${e ? esc(e) : ''}" style="${extraStyle}">${esc(z)}</span>`;
}

function matchesFilter(cat, text, tickers = []) {
  if (state.category !== 'all' && cat !== state.category) return false;
  if (state.search.trim()) {
    const q = state.search.trim().toLowerCase();
    const hay = `${text || ''} ${(tickers || []).join(' ')}`.toLowerCase();
    if (!hay.includes(q)) return false;
  }
  return true;
}

function renderTopbarHtml() {
  const d = state.data;
  const okSources = (d?.sourceStatus || []).filter(s => s.status === 'ok').length;
  const bkCount = (d?.bookmarks || []).length;
  const fetchedStr = d?.fetchedAt ? fmtTime(d.fetchedAt, true, true) : '加载中...';

  return `
    <div class="xp-brand-row">
      <div class="xp-logo-badge">
        <span class="xp-logo-icon">XP</span>
        <span>X &amp; Polymarket 跨市场雷达</span>
      </div>
      <div class="xp-mode-switch">
        <button class="xp-mode-btn ${state.mode === 'intraday' ? 'active' : ''}" data-mode="intraday">⚡ 盘中雷达</button>
        <button class="xp-mode-btn ${state.mode === 'vips' ? 'active' : ''}" data-mode="vips">🎙️ 重要人物 (${(d?.clusters || []).filter(c => c.vips?.length).length})</button>
        <button class="xp-mode-btn ${state.mode === 'review' ? 'active' : ''}" data-mode="review">📖 事后复盘</button>
        <button class="xp-mode-btn ${state.mode === 'bookmarks' ? 'active' : ''}" data-mode="bookmarks">⭐ 收藏 (${bkCount})</button>
      </div>
    </div>
    <div class="xp-actions">
      <span class="xp-status-pill">
        <span class="xp-dot ${state.busy ? 'busy' : ''}"></span>
        <span>${state.busy ? '正在同步盘口、快讯与中文翻译...' : `更新 ${fetchedStr} · 信源 ${okSources} 在线`}</span>
      </span>
      <button id="xp-sound-btn" class="xp-btn" style="${state.soundAlert ? 'border-color:rgba(16,185,129,0.55);color:var(--up);' : ''}" title="开启后，盘中出现新共振或赔率跳变时自动播放提示音并弹出桌面通知">${state.soundAlert ? '🔔 异动音:开' : '🔕 异动音'}</button>
      <button id="xp-lang-btn" class="xp-btn" title="切换纯中文或中英双语对照">${state.langMode === 'bi' ? '译 中英双语' : '译 纯中文'}</button>
      <select id="xp-poll-sel" class="xp-select" title="自动轮询频率">
        <option value="0" ${state.pollSec === 0 ? 'selected' : ''}>手动刷新</option>
        <option value="60" ${state.pollSec === 60 ? 'selected' : ''}>每 1 分钟</option>
        <option value="120" ${state.pollSec === 120 ? 'selected' : ''}>每 2 分钟</option>
        <option value="300" ${state.pollSec === 300 ? 'selected' : ''}>每 5 分钟</option>
      </select>
      <button id="xp-refresh-btn" class="xp-btn primary" ${state.busy ? 'disabled' : ''}><span class="${state.busy ? 'xp-spin' : ''}">⟳</span> ${state.busy ? '同步中...' : (IS_PUBLIC_WEB ? '同步最新' : '立即刷新')}</button>
      ${state.canMessageHost ? `<button id="xp-ask-ai-btn" class="xp-btn">🤖 AI 深度解读</button>` : ''}
      ${IS_PUBLIC_WEB
        ? `<button id="xp-share-btn" class="xp-btn">📤 分享链接</button>`
        : `<button id="xp-settings-btn" class="xp-btn">⚙️ 信源与密钥</button>`}
    </div>
  `;
}

function renderImpliedAssetsHtml(assets = [], signalHint = '') {
  if ((!assets || !assets.length) && !signalHint) return '';
  return `
    <div class="xp-basket-row">
      <span style="font-size:10.8px;color:var(--muted);">敏感标的:</span>
      ${(assets || []).map(a => {
        const isY = a.kind === 'yield';
        const d = isY ? a.changeBp : a.changePct;
        const up = Number(d || 0) >= 0;
        const dTxt = d == null ? '' : (isY ? `${up ? '+' : ''}${Number(d).toFixed(1)}bp` : `${up ? '+' : ''}${Number(d).toFixed(2)}%`);
        return `<span class="xp-asset-pill" data-ext-url="${esc(a.url)}" title="点击查看 ${esc(a.name)} 实时行情"><b>${esc(a.id)}</b> ${a.price} <span class="${up ? 'xp-up' : 'xp-dn'}">${esc(dTxt)}</span></span>`;
      }).join('')}
      ${signalHint ? `<span class="xp-badge ${signalHint.startsWith('⚡') ? 'warn' : 'tech'}">${esc(signalHint)}</span>` : ''}
    </div>
  `;
}

function renderCatalystStripHtml() {
  const cats = state.data?.nearCatalysts || [];
  if (!cats.length) return '';
  return `
    <div class="xp-catalyst-strip">
      <span class="xp-catalyst-label">📅 近端催化剂前瞻</span>
      ${cats.map(c => `
        <div class="xp-catalyst-chip" data-ext-url="${esc(c.url)}" title="截止/决议日: ${esc(c.endDate)} · 点击直达盘口">
          <span class="xp-badge ${c.days <= 7 ? 'dn' : 'warn'}">${esc(c.horizonTag)}</span>
          <span style="font-weight:600;max-width:210px;overflow:hidden;text-overflow:ellipsis;">${esc(c.question)}</span>
          <b>${c.prob}%</b>
          <span class="${c.chg24h >= 0 ? 'xp-up' : 'xp-dn'}">(${fmtDelta(c.chg24h)})</span>
        </div>
      `).join('')}
    </div>
  `;
}

function countNewSinceLast() {
  if (!prevVisit || !state.data) return 0;
  const newPosts = (state.data.clusters || []).filter(c => Number(c.latestTs || 0) > Number(prevVisit.ts || 0)).length;
  const movedMkts = (state.data.markets || []).filter(m => {
    const oldP = prevVisit.probs?.[m.id];
    return oldP != null && Math.abs(Number(m.prob) - Number(oldP)) >= 1.5;
  }).length;
  return newPosts + movedMkts;
}

function renderCatBarHtml() {
  const mkts = state.data?.markets || [];
  const clusters = state.data?.clusters || [];
  const counts = { all: mkts.length + clusters.length };
  for (const c of CATEGORIES) {
    if (c.id === 'all') continue;
    counts[c.id] = mkts.filter(m => m.category === c.id).length + clusters.filter(p => p.category === c.id).length;
  }
  const deltaCount = countNewSinceLast();

  return `
    <div class="xp-catbar">
      <div class="xp-cat-pills">
        ${CATEGORIES.map(c => `
          <button class="xp-cat-pill ${state.category === c.id ? 'active' : ''}" data-cat="${c.id}">
            <span>${c.icon} ${esc(c.label)}</span>
            <span class="xp-cat-count">${counts[c.id] || 0}</span>
          </button>
        `).join('')}
        ${prevVisit ? `
          <button id="xp-since-last-btn" class="xp-cat-pill ${state.onlySinceLast ? 'active' : ''}" title="仅看距离上次标记已读后新增的快讯与赔率变化 ≥1.5% 的盘口">
            <span>✨ 距上次新增</span>
            <span class="xp-cat-count">${deltaCount}</span>
          </button>
          <button id="xp-mark-seen-btn" class="xp-btn ghost" title="将当前盘面记为基准点，方便几小时后回看增量">✓ 记为基准</button>
        ` : ''}
      </div>
      <div class="xp-search-wrap">
        ${state.selectedMarketId ? `<button id="xp-clear-sel" class="xp-btn ghost">✕ 取消盘口联动过滤</button>` : ''}
        <input id="xp-search-input" class="xp-search" type="search" placeholder="搜中英文：英伟达 / 美联储 / 停火 / NVDA..." value="${esc(state.search)}" />
      </div>
    </div>
  `;
}

function renderAnchorsHtml() {
  const anchors = state.data?.anchors || [];
  if (!anchors.length) return '';
  return `
    <div class="xp-anchors">
      ${anchors.map(a => {
        const isYield = a.kind === 'yield';
        const rawDelta = isYield ? a.changeBp : a.changePct;
        const isUp = Number(rawDelta || 0) >= 0;
        const deltaStr = rawDelta == null ? '--' : (isYield ? `${rawDelta >= 0 ? '+' : ''}${rawDelta.toFixed(1)}bp` : `${rawDelta >= 0 ? '+' : ''}${rawDelta.toFixed(2)}%`);
        return `
          <div class="xp-anchor-card" data-ext-url="${esc(a.url)}" title="点击查看 ${esc(a.name)} 详情">
            <div style="min-width:0;">
              <div class="xp-anchor-name">${esc(a.name)}</div>
              <div class="xp-anchor-price">${a.price != null ? esc(a.price) : '--'}</div>
              <div class="xp-anchor-chg ${isUp ? 'xp-up' : 'xp-dn'}">${esc(deltaStr)}</div>
            </div>
            <div>${renderMiniSparkline(a.series || [], isUp, 52, 22, 'v')}</div>
          </div>
        `;
      }).join('')}
    </div>
  `;
}

function renderIntradayHtml() {
  const d = state.data;
  if (!d) {
    return `<div class="xp-panel" style="padding:36px;text-align:center;color:var(--muted);">正在并发拉取 Polymarket 实时盘口、X/科技金融电报流与跨市场行情...</div>`;
  }

  // 0. Top 2-Hour Market-Moving Catalysts (Buy-Side Focus Strip)
  const top2hObj = d.top2hCatalysts || { items: [], windowNote: '过去 2 小时实锤催化剂' };
  const top2hItems = (top2hObj.items || []).filter(c => state.category === 'all' || c.category === state.category);
  const top2hStrip = top2hItems.length ? `
    <section class="xp-top2h-box">
      <div class="xp-top2h-head">
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          <span style="font-weight:800;font-size:13.2px;color:var(--warn);">🔥 过去 2 小时最重要消息 (${top2hItems.length})</span>
          <span class="xp-badge warn">${esc(top2hObj.windowNote || '买方核心催化剂')}</span>
        </div>
        <span style="font-size:11px;color:var(--muted);">按「一手信源 × 定价因子权重 × 多源共振 × 盘口联动」综合筛选真正能动股价/赔率的硬核信息</span>
      </div>
      <div class="xp-top2h-grid">
        ${top2hItems.map(c => {
          const lm = c.linkedMarket;
          return `
            <div class="xp-top2h-card">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;">
                <div style="display:flex;align-items:center;gap:5px;flex-wrap:wrap;">
                  <span class="xp-badge ${c.catalystScore >= 70 ? 'dn' : 'tech'}">${esc(c.catalystTag || '📌 核心催化')}</span>
                  ${c.resonanceCount > 1 ? `<span class="xp-badge warn">×${c.resonanceCount}源共振</span>` : ''}
                  <span style="font-size:11.5px;font-weight:700;">${esc(fmtAuthor(c.handle, c.authorName))}</span>
                </div>
                <span style="font-size:11px;color:${c.within2h ? 'var(--up)' : 'var(--muted)'};font-weight:600;">${fmtAgo(c.latestTs)} (${fmtTime(c.latestIso)})</span>
              </div>
              <div class="xp-inline-link" data-ext-url="${esc(c.url)}" title="点击查看一手推文/报道原文" style="font-size:12.5px;line-height:1.45;font-weight:600;">
                ${renderBiText(c.text, c.textEn)}
              </div>
              <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;margin-top:auto;padding-top:3px;">
                <div style="display:flex;gap:4px;flex-wrap:wrap;align-items:center;">
                  ${(c.tickers || []).slice(0, 4).map(tk => `<span class="xp-badge neutral">$${esc(tk)}</span>`).join('')}
                  ${lm ? `<span class="xp-inline-link" data-ext-url="${esc(lm.url)}" style="font-size:11px;color:var(--muted);">🎯 盘口 ${lm.prob}% <b class="${lm.chg1h >= 0 ? 'xp-up' : 'xp-dn'}">(${fmtDelta(lm.chg1h)} 1h)</b> ↗</span>` : ''}
                </div>
                <div style="display:flex;gap:5px;align-items:center;">
                  ${lm ? `<button class="xp-btn ghost" data-ext-url="${esc(lm.url)}">↗ 盘口</button>` : ''}
                  <button class="xp-btn ghost" data-ext-url="${esc(c.url)}">↗ 原文</button>
                </div>
              </div>
            </div>
          `;
        }).join('')}
      </div>
    </section>
  ` : '';

  // 1. Alerts filtered by category
  const alerts = (d.alerts || []).filter(a => state.category === 'all' || a.category === state.category);
  const alertStrip = alerts.length ? `
    <section class="xp-alert-strip">
      <div class="xp-alert-head">
        <span>🚨 盘中实时异动与多源共振雷达 (${alerts.length})</span>
        <span style="font-weight:500;color:var(--muted);font-size:11px;">优先展示「X突发快讯 × Polymarket真金白银赔率跳动」交叉验证信号</span>
      </div>
      <div class="xp-alert-grid">
        ${alerts.slice(0, 6).map(a => {
          const mUrl = a.marketUrl || (a.kind !== 'breaking_x' ? a.url : '');
          const pUrl = a.postUrl || (a.kind === 'breaking_x' ? a.url : '');
          return `
          <div class="xp-alert-item ${a.kind === 'resonance' ? 'resonance' : ''}">
            <div class="xp-alert-top">
              <span class="xp-badge ${a.kind === 'resonance' ? 'tech' : 'warn'}">${esc(a.badge)}</span>
              <span style="font-size:11px;color:var(--muted);">${fmtTime(a.timeIso)}</span>
            </div>
            <div class="${mUrl ? 'xp-inline-link' : ''}" ${mUrl ? `data-ext-url="${esc(mUrl)}" title="点击直达 Polymarket 原盘口"` : ''} style="font-weight:700;font-size:12.3px;margin-bottom:3px;">${esc(a.title)}</div>
            <div class="${pUrl ? 'xp-inline-link' : ''}" ${pUrl ? `data-ext-url="${esc(pUrl)}" title="点击查看推文/报道原文"` : ''} style="font-size:11.5px;color:var(--muted);line-height:1.4;">${esc(a.detail)}</div>
            <div class="xp-alert-links">
              ${mUrl ? `<button class="xp-btn ghost" data-ext-url="${esc(mUrl)}">↗ 看盘口</button>` : ''}
              ${pUrl ? `<button class="xp-btn ghost" data-ext-url="${esc(pUrl)}">↗ 看推文/报道</button>` : ''}
              ${a.marketId ? `<button class="xp-btn ghost" data-alert-mkt="${esc(a.marketId)}">🔍 页内联动</button>` : ''}
            </div>
          </div>
          `;
        }).join('')}
      </div>
    </section>
  ` : '';

  // 2. Left Column: Polymarket Contracts
  let mkts = (d.markets || []).filter(m => matchesFilter(m.category, `${m.eventTitle} ${m.question} ${m.eventTitleEn || ''} ${m.questionEn || ''}`, m.tickers));
  if (state.onlySinceLast && prevVisit) {
    mkts = mkts.filter(m => {
      const oldP = prevVisit.probs?.[m.id];
      return oldP == null || Math.abs(Number(m.prob) - Number(oldP)) >= 1.5;
    });
  }
  if (state.pmSort === 'chg1h') mkts = [...mkts].sort((a, b) => Math.abs(b.chg1h) - Math.abs(a.chg1h));
  else if (state.pmSort === 'chg24h') mkts = [...mkts].sort((a, b) => Math.abs(b.chg24h) - Math.abs(a.chg24h));
  else if (state.pmSort === 'vol24h') mkts = [...mkts].sort((a, b) => b.vol24h - a.vol24h);
  else mkts = [...mkts].sort((a, b) => b.anomalyScore - a.anomalyScore);

  const catShort = id => (CATEGORIES.find(c => c.id === id)?.label || id);

  // 3. Right Column: Deduplicated X & Tech/Macro Wire Clusters
  let clusters = (d.clusters || []).filter(c => matchesFilter(c.category, `${c.handle} ${c.authorName || ''} ${(c.vips || []).map(v => v.name).join(' ')} ${c.text} ${c.textEn || ''}`, c.tickers));
  if (state.onlySinceLast && prevVisit) {
    clusters = clusters.filter(c => Number(c.latestTs || 0) > Number(prevVisit.ts || 0));
  }
  if (state.xFilter === 'buyside') clusters = clusters.filter(c => c.isBuySide !== false);
  else if (state.xFilter === 'vips') clusters = clusters.filter(c => c.vips && c.vips.length > 0);
  else if (state.xFilter === 'breaking') clusters = clusters.filter(c => c.isBreaking || c.tier === 'T0');
  else if (state.xFilter === 'resonance') clusters = clusters.filter(c => c.resonanceCount >= 2);
  else if (state.xFilter === 'linked') clusters = clusters.filter(c => c.linkedMarket);

  if (state.selectedMarketId) {
    const selMkt = (d.markets || []).find(m => m.id === state.selectedMarketId);
    if (selMkt) {
      // Put linked posts at top and highlight them
      clusters = [...clusters].sort((a, b) => {
        const aHit = a.linkedMarket?.id === selMkt.id || a.category === selMkt.category ? 1 : 0;
        const bHit = b.linkedMarket?.id === selMkt.id || b.category === selMkt.category ? 1 : 0;
        return bHit - aHit || b.latestTs - a.latestTs;
      });
    }
  }

  return `
    ${top2hStrip}
    ${alertStrip}
    <div class="xp-intraday-grid">
      <!-- Left: Polymarket Odds Matrix -->
      <section class="xp-panel">
        <div class="xp-panel-head">
          <div class="xp-panel-title">
            <span>📊 Polymarket 真金白银赔率异动</span>
            <span class="xp-badge neutral">${mkts.length} 个活跃合约</span>
          </div>
          <select id="xp-pm-sort" class="xp-select">
            <option value="anomaly" ${state.pmSort === 'anomaly' ? 'selected' : ''}>按异动综合强度</option>
            <option value="chg1h" ${state.pmSort === 'chg1h' ? 'selected' : ''}>按 1h 概率突变</option>
            <option value="chg24h" ${state.pmSort === 'chg24h' ? 'selected' : ''}>按 24h 概率变化</option>
            <option value="vol24h" ${state.pmSort === 'vol24h' ? 'selected' : ''}>按 24h 成交金额</option>
          </select>
        </div>
        <div class="xp-panel-list">
          ${mkts.length === 0 ? `<div style="padding:28px;text-align:center;color:var(--muted);">当前筛选下暂无匹配盘口</div>` : mkts.map(m => {
            const up1h = m.chg1h >= 0;
            const up24 = m.chg24h >= 0;
            const starred = isBookmarked('market', m.id);
            const isSel = state.selectedMarketId === m.id;
            return `
              <div class="xp-pm-row ${isSel ? 'selected' : ''}" data-select-mkt="${esc(m.id)}">
                <div style="min-width:0;">
                  <div style="display:flex;align-items:center;gap:5px;flex-wrap:wrap;">
                    <span class="xp-badge ${m.category === 'tech_ai' ? 'tech' : 'neutral'}">${esc(catShort(m.category))}</span>
                    ${m.horizonTag ? `<span class="xp-badge ${(m.horizonDays != null && m.horizonDays <= 7) ? 'dn' : 'neutral'}">${esc(m.horizonTag)}</span>` : ''}
                    ${prevVisit?.probs?.[m.id] != null && Math.abs(m.prob - prevVisit.probs[m.id]) >= 1.5 ? `<span class="xp-badge ${m.prob >= prevVisit.probs[m.id] ? 'up' : 'dn'}">较上次 ${fmtDelta(m.prob - prevVisit.probs[m.id])}</span>` : ''}
                    ${m.turnoverRatio >= 1.2 ? `<span class="xp-badge up">放量 ${m.turnoverRatio.toFixed(1)}x</span>` : ''}
                  </div>
                  <div class="xp-pm-q">${renderBiText(m.question, m.questionEn)}</div>
                  ${renderImpliedAssetsHtml(m.impliedAssets, m.signalHint)}
                  ${(m.termStructure && m.termStructure.length) ? `
                    <div class="xp-term-box">
                      <span style="color:var(--muted);font-weight:600;">📊 同系期限/衍生盘口折叠对照 (${m.termStructure.length})：</span>
                      ${m.termStructure.map(ts => `
                        <div style="display:flex;justify-content:space-between;gap:8px;">
                          <span class="xp-inline-link" data-ext-url="${esc(ts.url)}" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">· ${esc(ts.question)} ↗</span>
                          <span style="white-space:nowrap;font-weight:700;">${ts.prob}% <span class="${ts.chg24h >= 0 ? 'xp-up' : 'xp-dn'}">(24h ${fmtDelta(ts.chg24h)})</span></span>
                        </div>
                      `).join('')}
                    </div>
                  ` : ''}
                  <div class="xp-pm-meta" style="margin-top:4px;">
                    <span>24h量 <b>${fmtUsd(m.vol24h)}</b></span>
                    <span>· 池深 ${fmtUsd(m.liquidity)}</span>
                    <span>· 日内区间 ${m.low24h}%–${m.high24h}%</span>
                    <button class="xp-btn ghost" data-star-type="market" data-star-id="${esc(m.id)}" data-star-title="${esc(m.question)}">${starred ? '★ 已藏' : '☆ 收藏'}</button>
                    <button class="xp-btn ghost" data-ext-url="${esc(m.url)}">↗ 原盘口</button>
                  </div>
                </div>
                <div class="xp-pm-right">
                  <div class="xp-prob-big">${m.prob.toFixed(1)}%</div>
                  <div class="xp-prob-bar"><div class="xp-prob-fill" style="width:${Math.min(100, Math.max(2, m.prob))}%"></div></div>
                  <div style="display:flex;gap:4px;align-items:center;">
                    <span class="xp-badge ${up1h ? 'up' : 'dn'}">1h ${fmtDelta(m.chg1h)}</span>
                    <span class="xp-badge ${up24 ? 'up' : 'dn'}">24h ${fmtDelta(m.chg24h)}</span>
                  </div>
                  ${renderMiniSparkline(m.history || [], up24, 92, 22, 'p')}
                </div>
              </div>
            `;
          }).join('')}
        </div>
      </section>

      <!-- Right: X & Tech/Macro Breaking Feed -->
      <section class="xp-panel">
        <div class="xp-panel-head">
          <div class="xp-panel-title">
            <span>📡 X 与硅谷/华尔街降噪情报流</span>
            <span class="xp-badge neutral">${clusters.length} 条事件簇</span>
          </div>
          <select id="xp-x-filter" class="xp-select">
            <option value="buyside" ${state.xFilter === 'buyside' ? 'selected' : ''}>🎯 买方硬核精选 (过滤软文)</option>
            <option value="vips" ${state.xFilter === 'vips' ? 'selected' : ''}>🎙️ 仅看重要人物言论</option>
            <option value="breaking" ${state.xFilter === 'breaking' ? 'selected' : ''}>仅看 T0 / 突发快讯</option>
            <option value="resonance" ${state.xFilter === 'resonance' ? 'selected' : ''}>仅看多源共振 (≥2源)</option>
            <option value="linked" ${state.xFilter === 'linked' ? 'selected' : ''}>仅看已绑定盘口信号</option>
            <option value="all" ${state.xFilter === 'all' ? 'selected' : ''}>全部去重动态</option>
          </select>
        </div>
        <div class="xp-panel-list">
          ${clusters.length === 0 ? `<div style="padding:28px;text-align:center;color:var(--muted);">当前过滤条件下暂无快讯</div>` : clusters.slice(0, 90).map(c => {
            const lm = c.linkedMarket;
            const isHi = state.selectedMarketId && lm && lm.id === state.selectedMarketId;
            const expanded = Boolean(state.expandedClusters[c.id]);
            const starred = isBookmarked('post', c.id);
            return `
              <div class="xp-post-row ${isHi ? 'highlighted' : ''}">
                <div class="xp-post-head">
                  <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                    ${prevVisit && Number(c.latestTs || 0) > Number(prevVisit.ts || 0) ? `<span class="xp-badge up">NEW</span>` : ''}
                    ${c.catalystTag ? `<span class="xp-badge ${c.catalystScore >= 68 ? 'tech' : 'neutral'}">${esc(c.catalystTag)}</span>` : ''}
                    <span class="xp-badge ${c.tier === 'T0' ? 'warn' : 'neutral'}">${esc(c.tier)} · ${esc(c.categoryLabel)}</span>
                    ${(c.vips || []).map(v => `<span class="xp-badge warn">🎙️ ${esc(v.name)}</span>`).join('')}
                    <span class="xp-handle">${esc(fmtAuthor(c.handle, c.authorName))}</span>
                    ${c.isBreaking ? `<span class="xp-badge dn">突发</span>` : ''}
                    ${c.resonanceCount > 1 ? `<button class="xp-badge tech" style="border:none;cursor:pointer;" data-toggle-cluster="${esc(c.id)}">多源共振 ×${c.resonanceCount} ${expanded ? '▲' : '▼'}</button>` : ''}
                  </div>
                  <div style="display:flex;align-items:center;gap:6px;font-size:11px;color:var(--muted);">
                    <span>${fmtAgo(c.latestTs)} (${fmtTime(c.latestIso)})</span>
                    <button class="xp-btn ghost" data-star-type="post" data-star-id="${esc(c.id)}" data-star-title="${esc(fmtAuthor(c.handle) + ': ' + c.text.slice(0, 80))}">${starred ? '★' : '☆'}</button>
                    <button class="xp-btn ghost" data-ext-url="${esc(c.url)}">↗ 原链</button>
                  </div>
                </div>
                <div class="xp-post-text">${renderBiText(c.text, c.textEn)}</div>
                ${(c.tickers && c.tickers.length) ? `
                  <div style="display:flex;gap:5px;flex-wrap:wrap;">
                    ${c.tickers.map(tk => `<span class="xp-badge neutral">$${esc(tk)}</span>`).join('')}
                  </div>
                ` : ''}
                ${lm ? `
                  <div class="xp-linked-pm" data-select-mkt="${esc(lm.id)}">
                    <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">🎯 关联盘口: <b>${esc(lm.question)}</b></span>
                    <span style="white-space:nowrap;font-weight:700;" class="${lm.chg1h >= 0 ? 'xp-up' : 'xp-dn'}">${lm.prob}% (1h ${fmtDelta(lm.chg1h)})</span>
                  </div>
                ` : ''}
                ${expanded && c.sources?.length > 1 ? `
                  <div class="xp-sources-drawer">
                    <div style="font-weight:700;color:var(--muted);">同事件各信源报道时间线（按捕获顺序）：</div>
                    ${c.sources.map(s => `
                      <div style="display:flex;justify-content:space-between;gap:8px;align-items:baseline;">
                        <span><b>${esc(fmtAuthor(s.handle, s.authorName))}</b> (${fmtTime(s.createdIso)}): ${esc(s.text.slice(0, 120))}</span>
                        <button class="xp-btn ghost" data-ext-url="${esc(s.url)}">↗</button>
                      </div>
                    `).join('')}
                  </div>
                ` : ''}
              </div>
            `;
          }).join('')}
        </div>
      </section>
    </div>
  `;
}

function renderReviewHtml() {
  const rev = state.archiveView || state.data?.review;
  if (!rev) {
    return `<div class="xp-panel" style="padding:36px;text-align:center;color:var(--muted);">正在合成事后复盘时间轴...</div>`;
  }

  const archDates = state.data?.archiveDates || [];
  const cards = (rev.domainCards || []).filter(c => state.category === 'all' || c.category === state.category);
  const stories = (rev.storylines || []).filter(s => matchesFilter(s.category, `${s.title} ${s.subtitle} ${s.takeaway}`, s.primaryMarket?.tickers || []));
  const movers = rev.movers || { risers: [], fallers: [], whipsaws: [] };
  const hotWires = (rev.unattachedHot || []).filter(c => matchesFilter(c.category, c.text, c.tickers));

  return `
    <div class="xp-review-stack">
      <!-- Review Control Subbar -->
      <div class="xp-panel" style="padding:10px 14px;flex-direction:row;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px;">
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          <span style="font-weight:700;font-size:13.5px;">📖 跨市场复盘研报视图</span>
          <span style="font-size:12px;color:var(--muted);">将零散 X 快讯聚合成因果主线，并在 Polymarket 分时曲线上回放拐点</span>
        </div>
        <div style="display:flex;align-items:center;gap:7px;flex-wrap:wrap;">
          <select id="xp-review-hours" class="xp-select">
            <option value="12" ${Number(state.reviewHours) === 12 ? 'selected' : ''}>回溯近 12 小时 (昨夜盘中)</option>
            <option value="24" ${Number(state.reviewHours) === 24 ? 'selected' : ''}>回溯近 24 小时 (完整交易日)</option>
            <option value="48" ${Number(state.reviewHours) === 48 ? 'selected' : ''}>回溯近 48 小时 (跨日演变)</option>
          </select>
          <select id="xp-archive-sel" class="xp-select">
            <option value="live" ${state.archiveDate === 'live' ? 'selected' : ''}>实时复盘快照</option>
            ${archDates.map(ad => `<option value="${esc(ad.date)}" ${state.archiveDate === ad.date ? 'selected' : ''}>历史归档 · ${esc(ad.date)}</option>`).join('')}
          </select>
          <button id="xp-copy-md" class="xp-btn">📋 复制 Markdown 日报</button>
        </div>
      </div>

      <!-- Layer 1A: 5-Domain Key Markets Grid (Separated) -->
      <section class="xp-sep-section">
        <div class="xp-sep-header">
          <span style="font-weight:800;font-size:13.2px;">🎯 五大板块 · 重点盘口速览</span>
          <span style="font-size:11.5px;color:var(--muted);">各板块独立滚动 · 点击标题或按钮直达 Polymarket 原盘口</span>
        </div>
        <div class="xp-pulse-grid">
          ${cards.map(dc => {
            const badgeCls = dc.pulse === '剧烈博弈' ? 'dn' : (dc.pulse === '异动升温' ? 'warn' : 'neutral');
            const mList = dc.markets || (dc.topMarket ? [dc.topMarket] : []);
            return `
              <div class="xp-pulse-card xp-pulse-card-mkt">
                <div style="display:flex;justify-content:space-between;align-items:center;flex-shrink:0;">
                  <span style="font-weight:800;font-size:13.2px;">${esc(dc.label)}</span>
                  <div style="display:flex;align-items:center;gap:5px;">
                    <span class="xp-badge neutral">${mList.length} 个盘口</span>
                    <span class="xp-badge ${badgeCls}">${esc(dc.pulse)}</span>
                  </div>
                </div>
                <div class="xp-pulse-scroll">
                  ${mList.length ? mList.map(m => `
                    <div class="xp-pulse-mkt">
                      <div class="xp-inline-link" data-ext-url="${esc(m.url)}" style="font-weight:600;line-height:1.36;">${renderBiText(m.question, m.questionEn)}</div>
                      <div style="display:flex;justify-content:space-between;align-items:center;font-size:11px;">
                        <span>现报 <b>${m.prob}%</b> <span class="${(m.chg24h || 0) >= 0 ? 'xp-up' : 'xp-dn'}">(24h ${fmtDelta(m.chg24h)})</span></span>
                        <button class="xp-btn ghost" data-ext-url="${esc(m.url)}">↗ 盘口</button>
                      </div>
                    </div>
                  `).join('') : `<div style="font-size:11.5px;color:var(--muted);padding:8px 0;">暂无活跃盘口</div>`}
                </div>
              </div>
            `;
          }).join('')}
        </div>
      </section>

      <!-- Layer 1B: 5-Domain Important News & X Posts Grid (Separated) -->
      <section class="xp-sep-section">
        <div class="xp-sep-header">
          <span style="font-weight:800;font-size:13.2px;">📡 五大板块 · 重要新闻与推文</span>
          <span style="font-size:11.5px;color:var(--muted);">与上方五大板块一一对应独立展示 · 点击直达推文或报道原链</span>
        </div>
        <div class="xp-pulse-grid">
          ${cards.map(dc => {
            const nList = dc.news || [];
            return `
              <div class="xp-pulse-card xp-pulse-card-news">
                <div style="display:flex;justify-content:space-between;align-items:center;flex-shrink:0;">
                  <span style="font-weight:800;font-size:13.2px;">${esc(dc.label)}</span>
                  <span class="xp-badge tech">${nList.length} 条精选快讯</span>
                </div>
                <div class="xp-pulse-scroll">
                  ${nList.length ? nList.map(n => `
                    <div class="xp-pulse-news">
                      <div style="display:flex;justify-content:space-between;align-items:center;gap:4px;font-size:10.8px;color:var(--muted);">
                        <span><b>${esc(n.source)}</b> · ${fmtTime(n.timeIso)}${n.resonanceCount > 1 ? ` · ×${n.resonanceCount}源` : ''}</span>
                        <button class="xp-btn ghost" data-ext-url="${esc(n.url)}">↗ 原链</button>
                      </div>
                      <div class="xp-inline-link" data-ext-url="${esc(n.url)}">${renderBiText(n.text, n.textEn)}</div>
                    </div>
                  `).join('') : `<div style="font-size:11.5px;color:var(--muted);padding:8px 0;">${esc(dc.topHeadline || '暂无快讯')}</div>`}
                </div>
              </div>
            `;
          }).join('')}
        </div>
      </section>

      <!-- Layer 2: Overnight Repricing Leaderboard -->
      <div class="xp-movers-grid">
        <div class="xp-panel">
          <div class="xp-panel-head"><div class="xp-panel-title">📈 预期升温榜 Top 5 (24h ΔProb)</div></div>
          <div>
            ${(movers.risers || []).length ? movers.risers.map(m => `
              <div class="xp-mover-item">
                <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;">
                  <span class="xp-inline-link" data-ext-url="${esc(m.url)}" style="font-weight:600;font-size:12.3px;">[${esc(m.categoryLabel)}] ${renderBiText(m.question, m.questionEn)} ↗</span>
                  <span class="xp-badge up">${m.prob}% (${fmtDelta(m.chg24h)})</span>
                </div>
                <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;font-size:11.2px;color:var(--muted);">
                  <span class="${m.attributionUrl ? 'xp-inline-link' : ''}" ${m.attributionUrl ? `data-ext-url="${esc(m.attributionUrl)}"` : ''}>归因线索: ${esc(m.attribution)}</span>
                  <div style="display:flex;gap:4px;flex-shrink:0;">
                    <button class="xp-btn ghost" data-ext-url="${esc(m.url)}">↗ 盘口</button>
                    ${m.attributionUrl ? `<button class="xp-btn ghost" data-ext-url="${esc(m.attributionUrl)}">↗ 新闻</button>` : ''}
                  </div>
                </div>
              </div>
            `).join('') : `<div style="padding:14px;color:var(--muted);">暂无显著上行合约</div>`}
          </div>
        </div>

        <div class="xp-panel">
          <div class="xp-panel-head"><div class="xp-panel-title">📉 预期降温榜 Top 5 (24h ΔProb)</div></div>
          <div>
            ${(movers.fallers || []).length ? movers.fallers.map(m => `
              <div class="xp-mover-item">
                <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;">
                  <span class="xp-inline-link" data-ext-url="${esc(m.url)}" style="font-weight:600;font-size:12.3px;">[${esc(m.categoryLabel)}] ${renderBiText(m.question, m.questionEn)} ↗</span>
                  <span class="xp-badge dn">${m.prob}% (${fmtDelta(m.chg24h)})</span>
                </div>
                <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;font-size:11.2px;color:var(--muted);">
                  <span class="${m.attributionUrl ? 'xp-inline-link' : ''}" ${m.attributionUrl ? `data-ext-url="${esc(m.attributionUrl)}"` : ''}>归因线索: ${esc(m.attribution)}</span>
                  <div style="display:flex;gap:4px;flex-shrink:0;">
                    <button class="xp-btn ghost" data-ext-url="${esc(m.url)}">↗ 盘口</button>
                    ${m.attributionUrl ? `<button class="xp-btn ghost" data-ext-url="${esc(m.attributionUrl)}">↗ 新闻</button>` : ''}
                  </div>
                </div>
              </div>
            `).join('') : `<div style="padding:14px;color:var(--muted);">暂无显著回落合约</div>`}
          </div>
        </div>

        <div class="xp-panel">
          <div class="xp-panel-head"><div class="xp-panel-title">🎢 盘中分歧/插针振幅榜 (防假动作)</div></div>
          <div>
            ${(movers.whipsaws || []).length ? movers.whipsaws.map(m => `
              <div class="xp-mover-item">
                <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;">
                  <span class="xp-inline-link" data-ext-url="${esc(m.url)}" style="font-weight:600;font-size:12.3px;">[${esc(m.categoryLabel)}] ${renderBiText(m.question, m.questionEn)} ↗</span>
                  <span class="xp-badge warn">振幅 ${m.range24h.toFixed(1)}%</span>
                </div>
                <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;font-size:11.2px;color:var(--muted);">
                  <span>区间 ${m.low24h}% ↔ ${m.high24h}% → 现报 <b>${m.prob}%</b> ｜ 量 ${fmtUsd(m.vol24h)}</span>
                  <div style="display:flex;gap:4px;flex-shrink:0;">
                    <button class="xp-btn ghost" data-ext-url="${esc(m.url)}">↗ 盘口</button>
                    ${m.attributionUrl ? `<button class="xp-btn ghost" data-ext-url="${esc(m.attributionUrl)}">↗ 新闻</button>` : ''}
                  </div>
                </div>
                ${m.attribution ? `<div class="${m.attributionUrl ? 'xp-inline-link' : ''}" ${m.attributionUrl ? `data-ext-url="${esc(m.attributionUrl)}"` : ''} style="font-size:11.1px;color:var(--muted);">线索: ${esc(m.attribution)}</div>` : ''}
              </div>
            `).join('') : `<div style="padding:14px;color:var(--muted);">暂无大幅震荡合约</div>`}
          </div>
        </div>
      </div>

      <!-- Layer 3: Event Storylines with Annotated Curve -->
      <div style="display:flex;align-items:center;justify-content:space-between;margin-top:4px;">
        <div style="font-size:15px;font-weight:800;">🧭 核心事件因果时间轴 (${stories.length} 条主线)</div>
        <div style="font-size:11.5px;color:var(--muted);">图中蓝底编号 ① ② ③ 对应右侧 X/快讯发布时间点及随后盘口定价反馈</div>
      </div>

      ${stories.map(st => {
        const pm = st.primaryMarket || {};
        const starred = isBookmarked('story', st.id);
        return `
          <article class="xp-story-card">
            <div class="xp-story-header">
              <div>
                <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                  <span class="xp-badge ${st.category === 'tech_ai' ? 'tech' : 'warn'}">主线 #${st.rank} · ${esc(st.categoryLabel)}</span>
                  ${pm.horizonTag ? `<span class="xp-badge neutral">${esc(pm.horizonTag)}</span>` : ''}
                  <span class="xp-badge neutral">24h量 ${fmtUsd(pm.vol24h)}</span>
                </div>
                <h3 class="xp-story-title">${renderBiText(st.title, pm.questionEn)}</h3>
                ${renderImpliedAssetsHtml(pm.impliedAssets, pm.signalHint)}
                ${st.subtitle && st.subtitle !== st.title ? `<div style="font-size:12.5px;color:var(--muted);">所属主题：${esc(st.subtitle)}</div>` : ''}
              </div>
              <div style="display:flex;align-items:center;gap:8px;">
                <div style="text-align:right;">
                  <div style="font-size:21px;font-weight:800;line-height:1;">${Number(pm.prob || 0).toFixed(1)}%</div>
                  <div style="font-size:11.5px;font-weight:700;" class="${(pm.chg24h || 0) >= 0 ? 'xp-up' : 'xp-dn'}">24h ${fmtDelta(pm.chg24h)} · 1h ${fmtDelta(pm.chg1h)}</div>
                </div>
                <button class="xp-btn ghost" data-star-type="story" data-star-id="${esc(st.id)}" data-star-title="${esc(st.title)}">${starred ? '★ 已藏' : '☆ 收藏'}</button>
                <button class="xp-btn ghost" data-ext-url="${esc(pm.url)}">↗ 原盘口</button>
              </div>
            </div>

            <div class="xp-story-takeaway">${esc(st.takeaway)}</div>

            <div class="xp-story-body">
              <div class="xp-chart-box">
                <div style="display:flex;justify-content:space-between;font-size:11.5px;color:var(--muted);margin-bottom:6px;">
                  <span><b>24h 赔率分时走势 &amp; 快讯打点</b></span>
                  <span>低 ${pm.low24h ?? pm.prob}% / 高 ${pm.high24h ?? pm.prob}%</span>
                </div>
                ${renderAnnotatedStoryChart(pm.history || [], st.timeline || [])}
                ${(st.siblingMarkets && st.siblingMarkets.length) ? `
                  <div style="margin-top:8px;padding-top:8px;border-top:1px solid var(--border);display:flex;flex-direction:column;gap:4px;font-size:11.5px;">
                    <span style="color:var(--muted);font-weight:600;">同事件关联子合约对照：</span>
                    ${st.siblingMarkets.map(sm => `
                      <div style="display:flex;justify-content:space-between;gap:8px;">
                        <span class="xp-inline-link" data-ext-url="${esc(sm.url)}" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">· ${esc(sm.question)} ↗</span>
                        <span style="white-space:nowrap;font-weight:700;">${sm.prob}% <span class="${sm.chg24h >= 0 ? 'xp-up' : 'xp-dn'}">(${fmtDelta(sm.chg24h)})</span></span>
                      </div>
                    `).join('')}
                  </div>
                ` : ''}
              </div>

              <div class="xp-timeline">
                ${(st.timeline || []).length === 0 ? `<div style="padding:16px;color:var(--muted);font-size:12px;">该盘口近期主要受订单簿资金流驱动，暂无直接同关键词推文打点。</div>` : st.timeline.map(nd => `
                  <div class="xp-tl-step">
                    <span class="xp-tl-num">${nd.index}</span>
                    <div style="min-width:0;">
                      <div style="display:flex;justify-content:space-between;gap:6px;flex-wrap:wrap;margin-bottom:2px;">
                        <span>
                          <b>${esc(fmtAuthor(nd.handle, nd.authorName))}</b>
                          <span style="font-size:11px;color:var(--muted);margin-left:4px;">${fmtTime(nd.timeIso, true)}</span>
                          ${nd.resonanceCount > 1 ? `<span class="xp-badge tech" style="margin-left:4px;">×${nd.resonanceCount}源</span>` : ''}
                        </span>
                        <button class="xp-btn ghost" data-ext-url="${esc(nd.url)}">↗</button>
                      </div>
                      <div style="font-size:12.3px;line-height:1.45;">${renderBiText(nd.text, nd.textEn)}</div>
                      ${nd.probAt != null ? `
                        <div style="margin-top:4px;font-size:11px;color:var(--muted);">
                          盘口反馈：发推时赔率 <b>${nd.probAt}%</b>
                          ${nd.deltaAfter != null ? `➔ 随后1h/最新 <b class="${nd.deltaAfter >= 0 ? 'xp-up' : 'xp-dn'}">${fmtDelta(nd.deltaAfter)}</b>` : ''}
                        </div>
                      ` : ''}
                    </div>
                  </div>
                `).join('')}
              </div>
            </div>
          </article>
        `;
      }).join('')}

      ${hotWires.length ? `
        <section class="xp-panel">
          <div class="xp-panel-head">
            <div class="xp-panel-title">🧠 其他未绑定独立盘口的重大科技 / 市场焦点快讯</div>
          </div>
          <div>
            ${hotWires.map(hw => `
              <div class="xp-mover-item" style="flex-direction:row;justify-content:space-between;align-items:center;gap:10px;">
                <div>
                  <span class="xp-badge ${hw.category === 'tech_ai' ? 'tech' : 'neutral'}">${esc(hw.categoryLabel)}</span>
                  <b style="margin:0 5px;">${esc(fmtAuthor(hw.handle, hw.authorName))}</b>
                  <span style="font-size:11px;color:var(--muted);">${fmtTime(hw.latestIso, true)}</span>
                  <div style="margin-top:3px;font-size:12.5px;">${renderBiText(hw.text, hw.textEn)}</div>
                </div>
                <button class="xp-btn ghost" data-ext-url="${esc(hw.url)}">↗ 原链</button>
              </div>
            `).join('')}
          </div>
        </section>
      ` : ''}
    </div>
  `;
}

function renderVipsHtml() {
  const allVipPosts = (state.data?.clusters || []).filter(c =>
    Array.isArray(c.vips) && c.vips.length > 0 &&
    matchesFilter(c.category, `${c.handle} ${c.authorName || ''} ${c.vips.map(v => v.name).join(' ')} ${c.text} ${c.textEn || ''}`, c.tickers)
  );

  const pills = [
    { id: 'all', label: '🌟 全部重要人物' },
    { id: '特朗普', label: '🇺🇸 特朗普 (含Truth原帖)' },
    { id: '马斯克', label: '🚀 马斯克 (Elon Musk)' },
    { id: 'tech', label: '🧠 科技领袖 (黄仁勋 / 奥特曼 / 扎克伯格等)' },
    { id: 'finance', label: '🏦 金融央行 (鲍威尔 / 贝森特 / 戴蒙 / 巴菲特等)' },
    { id: 'politics', label: '🌍 国际政要 (万斯 / 鲁比奥 / 普京 / 内塔尼亚胡等)' },
  ];

  const filtered = allVipPosts.filter(c => {
    if (state.vipFilter === 'all') return true;
    if (state.vipFilter === '特朗普' || state.vipFilter === '马斯克') {
      return c.vips.some(v => v.name === state.vipFilter);
    }
    if (state.vipFilter === 'politics') {
      return c.vips.some(v => v.group === 'politics' && v.name !== '特朗普');
    }
    return c.vips.some(v => v.group === state.vipFilter);
  });

  return `
    <div class="xp-review-stack">
      <div class="xp-panel" style="padding:11px 14px;display:flex;flex-direction:column;gap:9px;">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
          <div style="font-size:14px;font-weight:800;">🎙️ 政商科技核心人物实时发言与动态追踪 (${filtered.length} 条)</div>
          <div style="font-size:11.5px;color:var(--muted);">聚合特朗普 Truth Social 原帖、美联储官方声明及马斯克/硅谷/华尔街领袖实时表态，并自动关联 Polymarket 定价</div>
        </div>
        <div class="xp-cat-pills">
          ${pills.map(p => `
            <button class="xp-cat-pill ${state.vipFilter === p.id ? 'active' : ''}" data-vip-filter="${esc(p.id)}">
              <span>${esc(p.label)}</span>
            </button>
          `).join('')}
        </div>
      </div>

      <section class="xp-panel">
        <div>
          ${filtered.length === 0 ? `<div style="padding:36px;text-align:center;color:var(--muted);">当前人物筛选下暂无最新发言记录</div>` : filtered.map(c => {
            const lm = c.linkedMarket;
            const starred = isBookmarked('post', c.id);
            return `
              <div class="xp-post-row">
                <div class="xp-post-head">
                  <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                    ${c.vips.map(v => `<span class="xp-badge warn" style="font-size:11.5px;padding:2px 8px;">🎙️ ${esc(v.name)}</span>`).join('')}
                    <span class="xp-badge ${c.category === 'tech_ai' ? 'tech' : 'neutral'}">${esc(c.categoryLabel)}</span>
                    <span class="xp-handle">${esc(fmtAuthor(c.handle, c.authorName))}</span>
                    ${c.resonanceCount > 1 ? `<span class="xp-badge tech">多源共振 ×${c.resonanceCount}</span>` : ''}
                  </div>
                  <div style="display:flex;align-items:center;gap:6px;font-size:11.5px;color:var(--muted);">
                    <span>${fmtAgo(c.latestTs)} (${fmtTime(c.latestIso, true)})</span>
                    <button class="xp-btn ghost" data-star-type="post" data-star-id="${esc(c.id)}" data-star-title="${esc(c.vips.map(v => v.name).join('/') + ': ' + c.text.slice(0, 75))}">${starred ? '★ 已藏' : '☆ 收藏'}</button>
                    <button class="xp-btn ghost" data-ext-url="${esc(c.url)}">↗ 原链</button>
                  </div>
                </div>
                <div class="xp-post-text" style="font-size:13.2px;line-height:1.54;">${renderBiText(c.text, c.textEn)}</div>
                ${(c.tickers && c.tickers.length) ? `
                  <div style="display:flex;gap:5px;flex-wrap:wrap;">
                    ${c.tickers.map(tk => `<span class="xp-badge neutral">$${esc(tk)}</span>`).join('')}
                  </div>
                ` : ''}
                ${lm ? `
                  <div class="xp-linked-pm" data-ext-url="${esc(lm.url)}">
                    <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">🎯 对应 Polymarket 定价: <b>${esc(lm.question)}</b></span>
                    <span style="white-space:nowrap;font-weight:700;" class="${lm.chg1h >= 0 ? 'xp-up' : 'xp-dn'}">${lm.prob}% (1h ${fmtDelta(lm.chg1h)} / 24h ${fmtDelta(lm.chg24h)})</span>
                  </div>
                ` : ''}
              </div>
            `;
          }).join('')}
        </div>
      </section>
    </div>
  `;
}

function renderBookmarksHtml() {
  const bks = state.data?.bookmarks || [];
  return `
    <section class="xp-panel">
      <div class="xp-panel-head">
        <div class="xp-panel-title">⭐ 本地 SQLite 复盘收藏夹 (${bks.length})</div>
        <span style="font-size:11.5px;color:var(--muted);">保存在本地 data/radar.db，跨会话持久保留</span>
      </div>
      <div>
        ${bks.length === 0 ? `<div style="padding:36px;text-align:center;color:var(--muted);">暂未收藏条目。在「盘中监控」或「事后复盘」点击 ☆ 即可归档重点盘口、推文或主线。</div>` : bks.map(b => `
          <div class="xp-mover-item" style="flex-direction:row;justify-content:space-between;align-items:center;gap:10px;">
            <div>
              <span class="xp-badge tech">${esc(BOOKMARK_TYPE_LABELS[b.itemType] || b.itemType)}</span>
              <span style="font-size:11px;color:var(--muted);margin-left:6px;">收藏于 ${fmtTime(b.savedAt, true)}</span>
              <div style="font-weight:700;font-size:13px;margin-top:3px;">${esc(b.title)}</div>
            </div>
            <button class="xp-btn ghost" data-star-type="${esc(b.itemType)}" data-star-id="${esc(b.itemId)}" data-star-title="${esc(b.title)}">✕ 移除</button>
          </div>
        `).join('')}
      </div>
    </section>
  `;
}

function renderSettingsModalHtml() {
  if (!state.settingsOpen) return '';
  const cfg = state.data?.config || {};
  const sources = cfg.sources || [];
  const statusMap = {};
  for (const s of (state.data?.sourceStatus || [])) statusMap[s.id] = s;

  return `
    <div class="xp-modal-backdrop" id="xp-modal-bg">
      <div class="xp-modal" onclick="event.stopPropagation()">
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <div style="font-size:15px;font-weight:800;">⚙️ 监控阈值、信源池与原生 X 密钥配置</div>
          <button class="xp-btn ghost" id="xp-close-settings">✕ 关闭</button>
        </div>

        <div class="xp-form-grid">
          <label class="xp-field">
            <span>最低盘口池深过滤 (USD)</span>
            <input id="cfg-min-liq" class="xp-input" type="number" step="5000" value="${Number(cfg.minLiquidityUsd ?? 25000)}" />
          </label>
          <label class="xp-field">
            <span>最低 24h 成交额 (USD)</span>
            <input id="cfg-min-vol" class="xp-input" type="number" step="5000" value="${Number(cfg.minVol24hUsd ?? 10000)}" />
          </label>
          <label class="xp-field">
            <span>1h 赔率突变报警阈值 (%)</span>
            <input id="cfg-al-1h" class="xp-input" type="number" step="0.5" value="${Number(cfg.alertProb1hPct ?? 2.5)}" />
          </label>
          <label class="xp-field">
            <span>24h 赔率大变报警阈值 (%)</span>
            <input id="cfg-al-24h" class="xp-input" type="number" step="1" value="${Number(cfg.alertProb24hPct ?? 6.0)}" />
          </label>
        </div>

        <div style="padding:10px 12px;border-radius:9px;background:var(--elevated);display:flex;flex-direction:column;gap:8px;border:1px solid rgba(16,185,129,0.22);">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
            <div style="font-weight:700;font-size:12.5px;">💬 个人微信异动提醒（PushPlus 免装 App 直推微信）</div>
            <button id="cfg-test-wx-btn" class="xp-btn" style="border-color:rgba(16,185,129,0.45);color:var(--up);">📨 保存并发送微信测试卡片</button>
          </div>
          <div style="font-size:11.5px;color:var(--muted);">微信扫码登录 <b>pushplus.plus</b> 复制 Token 填入下方，触发 S 级实锤共振、1h 聪明钱暴涨 ≥7% 或重磅人物发声时自动推送到微信（4小时同主题防刷屏冷却）。若需关机 24 小时云端推送，同步配入 GitHub Secret <code>PUSHPLUS_TOKEN</code> 即可。</div>
          <div class="xp-form-grid">
            <label class="xp-field">
              <span>PushPlus Token ${cfg.hasPushplusToken ? '✅(已绑定)' : '(未配置)'}</span>
              <input id="cfg-pp-token" class="xp-input" type="password" placeholder="${cfg.hasPushplusToken ? '已保存，留空保持不变' : '粘贴 32 位 PushPlus Token...'}" />
            </label>
            <label class="xp-field">
              <span>一对多群组编码 Topic (可选，供好友扫码订阅)</span>
              <input id="cfg-pp-topic" class="xp-input" type="text" value="${esc(cfg.pushplusTopic || '')}" placeholder="留空仅推自己；填群组号可推群友" />
            </label>
          </div>
        </div>

        <div style="padding:10px 12px;border-radius:9px;background:var(--elevated);display:flex;flex-direction:column;gap:8px;">
          <div style="font-weight:700;font-size:12.5px;">🔑 可选：接入原生 X 直连 API Key（激活 @DeItaone / @elonmusk / @sama 等任意自定义 X 账号）</div>
          <div style="font-size:11.5px;color:var(--muted);">当前已默认启用免 Key 实时 X 镜像与硅谷/华尔街快讯源。若填入 TwitterAPI.io Key 或 X 官方 Bearer Token，将额外直连拉取全部原生 X 账号（仅加密保存在本地 config.json）。</div>
          <div class="xp-form-grid">
            <label class="xp-field">
              <span>TwitterAPI.io Key ${cfg.hasTwitterApiIoKey ? '✅(已配置)' : '(未配置)'}</span>
              <input id="cfg-twapi-key" class="xp-input" type="password" placeholder="${cfg.hasTwitterApiIoKey ? '已保存，留空保持不变' : '粘贴 X-API-Key...'}" />
            </label>
            <label class="xp-field">
              <span>X API v2 Bearer Token ${cfg.hasXBearerToken ? '✅(已配置)' : '(未配置)'}</span>
              <input id="cfg-xbearer-key" class="xp-input" type="password" placeholder="${cfg.hasXBearerToken ? '已保存，留空保持不变' : '粘贴 Bearer Token...'}" />
            </label>
          </div>
        </div>

        <div style="display:flex;justify-content:flex-end;gap:8px;">
          <button id="cfg-save-btn" class="xp-btn primary">💾 保存阈值与密钥并立即生效</button>
        </div>

        <hr style="border:none;border-top:1px solid var(--border);margin:2px 0;" />

        <div style="font-weight:700;font-size:12.5px;">📡 新增自定义监控源（支持 X 账号、Bluesky 镜像域名、或 RSS 链接）</div>
        <div style="display:grid;grid-template-columns:1.1fr 1fr 0.9fr 0.9fr auto;gap:6px;align-items:center;">
          <input id="add-src-target" class="xp-input" placeholder="@账号 / 域名 / https://...rss" />
          <input id="add-src-name" class="xp-input" placeholder="显示名称 (如 SemiAnalysis)" />
          <select id="add-src-kind" class="xp-select">
            <option value="x_direct">原生 X 账号</option>
            <option value="bsky">Bluesky/镜像号</option>
            <option value="rss">RSS/Atom 快讯</option>
          </select>
          <select id="add-src-cat" class="xp-select">
            <option value="all">全部综合</option>
            <option value="tech_ai">重大科技/AI</option>
            <option value="us_stocks">美股大盘</option>
            <option value="fed_macro">宏观/联储</option>
            <option value="geopolitics">地缘政治</option>
            <option value="us_policy">政局政策</option>
          </select>
          <button id="add-src-btn" class="xp-btn">＋ 添加</button>
        </div>

        <div style="max-height:210px;overflow-y:auto;border:1px solid var(--border);border-radius:8px;">
          ${sources.map(s => {
            const st = statusMap[s.id];
            const stText = st ? (st.status === 'ok' ? `在线(${st.count})` : (st.status === 'standby' ? '待配X密钥' : '异常')) : '';
            return `
              <div style="padding:6px 10px;border-bottom:1px solid var(--border);display:flex;justify-content:space-between;align-items:center;font-size:12px;">
                <div>
                  <span class="xp-badge neutral">${esc(s.tier)} · ${esc(KIND_LABELS[s.kind] || s.kind)}</span>
                  <b style="margin-left:6px;">${esc(s.handle)}</b>
                  <span style="color:var(--muted);margin-left:5px;">${esc(s.name)}</span>
                  ${stText ? `<span style="font-size:11px;color:var(--muted);margin-left:6px;">[${esc(stText)}]</span>` : ''}
                </div>
                <div style="display:flex;gap:6px;align-items:center;">
                  <input type="checkbox" data-toggle-src="${esc(s.id)}" ${s.enabled !== false ? 'checked' : ''} />
                  ${s.custom ? `<button class="xp-btn ghost" data-rm-src="${esc(s.id)}">删除</button>` : ''}
                </div>
              </div>
            `;
          }).join('')}
        </div>
      </div>
    </div>
  `;
}

function renderTopbarOnly() {
  const hdr = document.querySelector('.xp-topbar');
  if (hdr) {
    hdr.innerHTML = renderTopbarHtml();
    bindTopbarEvents(hdr);
  }
}

function bindTopbarEvents(root) {
  root.querySelectorAll('[data-mode]').forEach(btn => {
    btn.addEventListener('click', () => {
      state.mode = btn.getAttribute('data-mode');
      renderAll();
    });
  });

  root.querySelector('#xp-sound-btn')?.addEventListener('click', async () => {
    state.soundAlert = !state.soundAlert;
    try { localStorage.setItem(SOUND_ALERT_KEY, state.soundAlert ? '1' : '0'); } catch {}
    if (state.soundAlert) {
      playAlertChime();
      try {
        if (typeof Notification !== 'undefined' && Notification.permission === 'default') {
          await Notification.requestPermission();
        }
      } catch {}
      showToast('🔔 已开启盘中重大异动提示音与桌面通知');
    } else {
      showToast('🔕 已关闭盘中异动提示音');
    }
    renderTopbarOnly();
  });

  root.querySelector('#xp-lang-btn')?.addEventListener('click', () => {
    state.langMode = state.langMode === 'zh' ? 'bi' : 'zh';
    renderAll();
  });

  root.querySelector('#xp-poll-sel')?.addEventListener('change', e => {
    state.pollSec = Number(e.target.value || 0);
    resetPollTimer();
  });

  root.querySelector('#xp-refresh-btn')?.addEventListener('click', () => refreshRadar(true));

  root.querySelector('#xp-settings-btn')?.addEventListener('click', () => {
    state.settingsOpen = true;
    renderAll();
  });

  root.querySelector('#xp-share-btn')?.addEventListener('click', async () => {
    const shareUrl = window.location.href;
    const shareTitle = 'X & Polymarket 跨市场实时雷达（美股 / 重大科技AI / 美联储 / 地缘）';
    if (navigator.share) {
      try {
        await navigator.share({ title: shareTitle, text: shareTitle, url: shareUrl });
        return;
      } catch {}
    }
    try {
      await navigator.clipboard.writeText(`${shareTitle}\n${shareUrl}`);
      showToast('📤 已复制网址链接，可直接粘贴发给微信好友或群聊');
    } catch {
      showToast('请点击右上角「···」转发给朋友');
    }
  });

  root.querySelector('#xp-ask-ai-btn')?.addEventListener('click', () => {
    if (!mcpApp || !state.data) return;
    const catName = CATEGORIES.find(c => c.id === state.category)?.label || '全市场';
    const brief = (state.data.review?.markdownBrief || '').slice(0, 2600);
    const prompt = state.mode === 'review'
      ? `请基于当前 X & Polymarket 复盘简报（重点关注：${catName}），帮我提炼最关键的预期差、真假动作辨析，以及对美股/科技股与宏观资产的交易启示：\n\n${brief}`
      : `请结合当前 X & Polymarket 盘中雷达（板块：${catName}，更新时间 ${state.data.fetchedAt}），分析当前赔率异动与 X 快讯是否存在共振或背离：\n\n${brief}`;
    mcpApp.sendMessage({ role: 'user', content: [{ type: 'text', text: prompt }] })
      .then(() => showToast('已发送至 Antigravity 对话进行深度分析'))
      .catch(() => {});
  });
}

function bindBodyEvents(root) {
  root.querySelectorAll('[data-cat]').forEach(btn => {
    btn.addEventListener('click', () => {
      state.category = btn.getAttribute('data-cat');
      renderAll();
    });
  });

  root.querySelectorAll('[data-vip-filter]').forEach(btn => {
    btn.addEventListener('click', () => {
      state.vipFilter = btn.getAttribute('data-vip-filter') || 'all';
      renderAll();
    });
  });

  const searchEl = root.querySelector('#xp-search-input');
  if (searchEl) {
    searchEl.addEventListener('input', e => {
      state.search = e.target.value;
      const pos = e.target.selectionStart;
      renderAll();
      const nextEl = document.querySelector('#xp-search-input');
      if (nextEl) {
        nextEl.focus();
        try { nextEl.setSelectionRange(pos, pos); } catch {}
      }
    });
  }

  root.querySelector('#xp-since-last-btn')?.addEventListener('click', () => {
    state.onlySinceLast = !state.onlySinceLast;
    renderAll();
  });

  root.querySelector('#xp-mark-seen-btn')?.addEventListener('click', () => {
    const snap = saveCurrentAsLastVisit(state.data);
    if (snap) {
      prevVisit = snap;
      state.onlySinceLast = false;
      showToast('✓ 已将当前盘面记为基准点，下次查看可一键筛增量');
      renderAll();
    }
  });

  root.querySelector('#xp-clear-sel')?.addEventListener('click', () => {
    state.selectedMarketId = '';
    renderAll();
  });

  root.querySelector('#xp-pm-sort')?.addEventListener('change', e => {
    state.pmSort = e.target.value;
    renderAll();
  });

  root.querySelector('#xp-x-filter')?.addEventListener('change', e => {
    state.xFilter = e.target.value;
    renderAll();
  });

  root.querySelectorAll('[data-ext-url]').forEach(el => {
    const url = el.getAttribute('data-ext-url');
    if (!url) return;
    el.addEventListener('click', e => {
      e.stopPropagation();
      openExternal(url);
    });
  });

  root.querySelectorAll('[data-select-mkt]').forEach(el => {
    el.addEventListener('click', () => {
      const mid = el.getAttribute('data-select-mkt');
      state.selectedMarketId = state.selectedMarketId === mid ? '' : mid;
      renderAll();
    });
  });

  root.querySelectorAll('[data-alert-mkt]').forEach(el => {
    const mid = el.getAttribute('data-alert-mkt');
    if (!mid) return;
    el.addEventListener('click', () => {
      state.selectedMarketId = mid;
      renderAll();
    });
  });

  root.querySelectorAll('[data-toggle-cluster]').forEach(el => {
    el.addEventListener('click', e => {
      e.stopPropagation();
      const cid = el.getAttribute('data-toggle-cluster');
      state.expandedClusters[cid] = !state.expandedClusters[cid];
      renderAll();
    });
  });

  root.querySelectorAll('[data-star-id]').forEach(el => {
    el.addEventListener('click', e => {
      e.stopPropagation();
      toggleBookmark(
        el.getAttribute('data-star-type'),
        el.getAttribute('data-star-id'),
        el.getAttribute('data-star-title'),
      );
    });
  });

  root.querySelector('#xp-review-hours')?.addEventListener('change', e => {
    state.reviewHours = Number(e.target.value || 24);
    refreshRadar(false, state.reviewHours);
  });

  root.querySelector('#xp-archive-sel')?.addEventListener('change', async e => {
    const val = e.target.value;
    state.archiveDate = val;
    if (val === 'live') {
      state.archiveView = null;
      renderAll();
      return;
    }
    if (mcpApp) {
      const res = await mcpApp.callServerTool({ name: 'app_load_archive', arguments: { date: val } });
      state.archiveView = res?.structuredContent?.archive || null;
      renderAll();
    }
  });

  root.querySelector('#xp-copy-md')?.addEventListener('click', async () => {
    const rev = state.archiveView || state.data?.review;
    if (!rev?.markdownBrief) return;
    try {
      await navigator.clipboard.writeText(rev.markdownBrief);
      showToast('📋 已复制 Markdown 复盘日报到剪贴板');
    } catch {
      showToast('复制受限，可使用右上角 AI 深度解读导出');
    }
  });

  // Settings Modal handlers
  root.querySelector('#xp-modal-bg')?.addEventListener('click', () => {
    state.settingsOpen = false;
    renderAll();
  });
  root.querySelector('#xp-close-settings')?.addEventListener('click', () => {
    state.settingsOpen = false;
    renderAll();
  });

  root.querySelector('#cfg-save-btn')?.addEventListener('click', async () => {
    if (!mcpApp) return;
    const twVal = root.querySelector('#cfg-twapi-key')?.value?.trim() || '';
    const xbVal = root.querySelector('#cfg-xbearer-key')?.value?.trim() || '';
    const ppVal = root.querySelector('#cfg-pp-token')?.value?.trim() || '';
    const ppTop = root.querySelector('#cfg-pp-topic')?.value?.trim() || '';
    const patch = {
      minLiquidityUsd: Number(root.querySelector('#cfg-min-liq')?.value || 25000),
      minVol24hUsd: Number(root.querySelector('#cfg-min-vol')?.value || 10000),
      alertProb1hPct: Number(root.querySelector('#cfg-al-1h')?.value || 2.5),
      alertProb24hPct: Number(root.querySelector('#cfg-al-24h')?.value || 6.0),
      twitterApiIoKey: twVal ? twVal : '__KEEP__',
      xBearerToken: xbVal ? xbVal : '__KEEP__',
      pushplusToken: ppVal ? ppVal : '__KEEP__',
      pushplusTopic: ppTop,
    };
    await mcpApp.callServerTool({ name: 'app_update_config', arguments: { patch } });
    state.settingsOpen = false;
    showToast('✅ 配置已保存，正在重新同步数据...');
    refreshRadar(true);
  });

  root.querySelector('#cfg-test-wx-btn')?.addEventListener('click', async () => {
    if (!mcpApp) return;
    const ppVal = root.querySelector('#cfg-pp-token')?.value?.trim() || '';
    const ppTop = root.querySelector('#cfg-pp-topic')?.value?.trim() || '';
    showToast('📨 正在向个人微信发送测试卡片...');
    try {
      const res = await mcpApp.callServerTool({
        name: 'app_test_wechat',
        arguments: { token: ppVal, topic: ppTop },
      });
      const sc = res?.structuredContent;
      if (sc?.config && state.data) state.data.config = sc.config;
      if (sc?.ok) {
        showToast('✅ 已推送！请查看微信「pushplus推送加」消息');
        renderAll();
      } else {
        showToast(`⚠️ 推送未成功: ${sc?.error || '请检查 Token 是否正确'}`);
      }
    } catch (e) {
      showToast(`推送失败: ${e.message || e}`);
    }
  });

  root.querySelector('#add-src-btn')?.addEventListener('click', async () => {
    if (!mcpApp) return;
    const target = root.querySelector('#add-src-target')?.value?.trim() || '';
    const name = root.querySelector('#add-src-name')?.value?.trim() || '';
    const kind = root.querySelector('#add-src-kind')?.value || 'x_direct';
    const category = root.querySelector('#add-src-cat')?.value || 'all';
    if (!target) {
      showToast('请输入账号名、域名或 RSS 地址');
      return;
    }
    const res = await mcpApp.callServerTool({
      name: 'app_update_config',
      arguments: { patch: { addSource: { handle: target, target, name: name || target, kind, category, tier: 'T1' } } },
    });
    if (res?.structuredContent?.config && state.data) {
      state.data.config = res.structuredContent.config;
      showToast('已添加监控源');
      renderAll();
    }
  });

  root.querySelectorAll('[data-toggle-src]').forEach(chk => {
    chk.addEventListener('change', async () => {
      if (!mcpApp) return;
      const id = chk.getAttribute('data-toggle-src');
      const res = await mcpApp.callServerTool({
        name: 'app_update_config',
        arguments: { patch: { toggleSource: { id, enabled: chk.checked } } },
      });
      if (res?.structuredContent?.config && state.data) {
        state.data.config = res.structuredContent.config;
      }
    });
  });

  root.querySelectorAll('[data-rm-src]').forEach(btn => {
    btn.addEventListener('click', async () => {
      if (!mcpApp) return;
      const id = btn.getAttribute('data-rm-src');
      const res = await mcpApp.callServerTool({
        name: 'app_update_config',
        arguments: { patch: { removeSourceId: id } },
      });
      if (res?.structuredContent?.config && state.data) {
        state.data.config = res.structuredContent.config;
        renderAll();
      }
    });
  });
}

function renderAll() {
  const root = document.getElementById('app');
  if (!root) return;
  if (!prevVisit && state.data?.markets?.length) {
    prevVisit = saveCurrentAsLastVisit(state.data);
  }

  let mainContent = '';
  if (state.mode === 'vips') mainContent = renderVipsHtml();
  else if (state.mode === 'review') mainContent = renderReviewHtml();
  else if (state.mode === 'bookmarks') mainContent = renderBookmarksHtml();
  else mainContent = renderIntradayHtml();

  root.innerHTML = `
    <div class="xp-shell">
      <header class="xp-topbar">${renderTopbarHtml()}</header>
      ${renderAnchorsHtml()}
      ${state.mode !== 'bookmarks' ? renderCatalystStripHtml() : ''}
      ${state.mode !== 'bookmarks' ? renderCatBarHtml() : ''}
      <main>${mainContent}</main>
      ${renderSettingsModalHtml()}
    </div>
  `;

  bindTopbarEvents(root.querySelector('.xp-topbar'));
  bindBodyEvents(root);
  renderToast();
}

async function boot() {
  if (IS_PUBLIC_WEB) {
    if (window.__INITIAL_RADAR_DATA__) {
      state.data = { ...window.__INITIAL_RADAR_DATA__, bookmarks: loadLocalBookmarks() };
      checkAndTriggerBrowserAlerts(state.data);
    }
    renderAll();
    // Immediately check ./radar-data.json in case cloud cron updated more recently than HTML shell
    refreshRadar(false);
    resetPollTimer();
    return;
  }

  if (window.__INITIAL_RADAR_DATA__) {
    state.data = { ...window.__INITIAL_RADAR_DATA__, bookmarks: loadLocalBookmarks() };
    checkAndTriggerBrowserAlerts(state.data);
    if (window.__INITIAL_RADAR_MODE__) state.mode = window.__INITIAL_RADAR_MODE__;
    renderAll();
    return;
  }

  renderAll();

  try {
    const app = new App({ name: 'XPolymarketRadar', version: '1.0.0' }, {});
    app.ontoolinput = ({ arguments: args }) => {
      if (args?.mode === 'review' || args?.mode === 'intraday') state.mode = args.mode;
      if (args?.category) state.category = args.category;
      renderAll();
    };
    app.ontoolresult = result => {
      const sc = result?.structuredContent;
      if (sc) {
        if (sc.initialMode) state.mode = sc.initialMode;
        if (sc.initialCategory) state.category = sc.initialCategory;
        renderAll();
      }
    };
    app.onhostcontextchanged = ctx => syncTheme(ctx);

    await app.connect();
    mcpApp = app;
    syncTheme(app.getHostContext());
    const caps = app.getHostCapabilities() || {};
    state.canMessageHost = Boolean(caps.message);

    await refreshRadar(false);
    resetPollTimer();
  } catch (err) {
    console.warn('Standalone mode / MCP host not detected:', err);
  }
}

boot();
