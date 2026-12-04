/**
 * Pure SVG sparklines and annotated 24h Polymarket probability charts (zero external deps, CSP-safe).
 */

export function renderMiniSparkline(points, isUp = true, width = 76, height = 24, valueKey = 'p') {
  if (!Array.isArray(points) || points.length < 2) {
    return `<svg width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" aria-hidden="true"><line x1="2" y1="${height / 2}" x2="${width - 2}" y2="${height / 2}" stroke="currentColor" stroke-opacity="0.25" stroke-dasharray="2,2"/></svg>`;
  }
  const vals = points.map(pt => Number(pt[valueKey])).filter(v => Number.isFinite(v));
  if (vals.length < 2) return '';
  let minV = Math.min(...vals);
  let maxV = Math.max(...vals);
  if (maxV - minV < 0.2) {
    minV -= 0.5;
    maxV += 0.5;
  }
  const pad = 2;
  const w = width - pad * 2;
  const h = height - pad * 2;
  const coords = vals.map((v, idx) => {
    const x = pad + (idx / (vals.length - 1)) * w;
    const y = pad + (1 - (v - minV) / (maxV - minV)) * h;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });
  const stroke = isUp ? 'var(--up)' : 'var(--dn)';
  return `<svg width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" aria-hidden="true">
    <polyline fill="none" stroke="${stroke}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" points="${coords.join(' ')}" />
  </svg>`;
}

export function renderAnnotatedStoryChart(history, timeline = []) {
  const width = 480;
  const height = 188;
  if (!Array.isArray(history) || history.length < 2) {
    return `<div style="height:${height}px;display:flex;align-items:center;justify-content:center;color:var(--muted);font-size:12px;">暂无该合约分钟级曲线数据</div>`;
  }

  const minT = history[0].t;
  const maxT = history[history.length - 1].t;
  const spanT = Math.max(maxT - minT, 60);

  const vals = history.map(d => d.p);
  let minP = Math.min(...vals);
  let maxP = Math.max(...vals);
  const spread = Math.max(maxP - minP, 4.0);
  minP = Math.max(0, minP - spread * 0.18);
  maxP = Math.min(100, maxP + spread * 0.22);
  const spanP = Math.max(maxP - minP, 1);

  const padL = 38;
  const padR = 14;
  const padT = 16;
  const padB = 26;
  const cw = width - padL - padR;
  const ch = height - padT - padB;

  const xOf = t => padL + Math.min(1, Math.max(0, (t - minT) / spanT)) * cw;
  const yOf = p => padT + (1 - (p - minP) / spanP) * ch;

  const pts = history.map(d => `${xOf(d.t).toFixed(1)},${yOf(d.p).toFixed(1)}`);
  const areaPts = `${padL},${padT + ch} ${pts.join(' ')} ${padL + cw},${padT + ch}`;
  const isUp = history[history.length - 1].p >= history[0].p;
  const lineCol = isUp ? '#10b981' : '#ef4444';
  const gradId = `grad_${minT}_${Math.round(history[0].p * 10)}`;

  // Horizontal grid lines (top, mid, bottom)
  const gridLevels = [maxP, (maxP + minP) / 2, minP];
  const gridSvg = gridLevels.map(lv => {
    const y = yOf(lv).toFixed(1);
    return `<line x1="${padL}" y1="${y}" x2="${padL + cw}" y2="${y}" stroke="currentColor" stroke-opacity="0.11" stroke-dasharray="3,3"/>
            <text x="${padL - 5}" y="${Number(y) + 3.5}" text-anchor="end" font-size="10" fill="currentColor" opacity="0.62">${lv.toFixed(1)}%</text>`;
  }).join('');

  // Time axis labels (start, mid, end in Beijing Time)
  const fmtHm = ts => new Date(ts * 1000).toLocaleTimeString('zh-CN', { timeZone: 'Asia/Shanghai', hour: '2-digit', minute: '2-digit', hour12: false });
  const midT = Math.round((minT + maxT) / 2);
  const timeSvg = `
    <text x="${padL}" y="${height - 6}" text-anchor="start" font-size="10" fill="currentColor" opacity="0.6">${fmtHm(minT)}</text>
    <text x="${padL + cw / 2}" y="${height - 6}" text-anchor="middle" font-size="10" fill="currentColor" opacity="0.6">${fmtHm(midT)}</text>
    <text x="${padL + cw}" y="${height - 6}" text-anchor="end" font-size="10" fill="currentColor" opacity="0.6">${fmtHm(maxT)} (北京时间)</text>
  `;

  // Event Pinpoints (① ② ③ ...) mapped onto closest curve timestamp
  const pinSvg = (timeline || []).map(node => {
    const targetT = node.curveTs || node.ts;
    let closest = history[0];
    let bestDiff = Math.abs(history[0].t - targetT);
    for (const pt of history) {
      const df = Math.abs(pt.t - targetT);
      if (df < bestDiff) {
        bestDiff = df;
        closest = pt;
      }
    }
    const cx = xOf(closest.t).toFixed(1);
    const cy = yOf(closest.p).toFixed(1);
    const tip = `#${node.index} ${node.handle}: ${(node.text || '').slice(0, 60).replace(/"/g, '&quot;')}`;
    return `<g class="xp-pin-group">
      <title>${tip}</title>
      <line x1="${cx}" y1="${cy}" x2="${cx}" y2="${padT + ch}" stroke="#3b82f6" stroke-opacity="0.35" stroke-dasharray="2,2"/>
      <circle cx="${cx}" cy="${cy}" r="8.5" fill="#2563eb" stroke="#ffffff" stroke-width="1.5"/>
      <text x="${cx}" y="${Number(cy) + 3.5}" text-anchor="middle" font-size="9.5" font-weight="800" fill="#ffffff">${node.index}</text>
    </g>`;
  }).join('');

  return `<svg width="100%" viewBox="0 0 ${width} ${height}" style="display:block;overflow:visible;">
    <defs>
      <linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="${lineCol}" stop-opacity="0.26"/>
        <stop offset="100%" stop-color="${lineCol}" stop-opacity="0.01"/>
      </linearGradient>
    </defs>
    ${gridSvg}
    <polygon points="${areaPts}" fill="url(#${gradId})" />
    <polyline fill="none" stroke="${lineCol}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" points="${pts.join(' ')}" />
    ${pinSvg}
    ${timeSvg}
  </svg>`;
}
