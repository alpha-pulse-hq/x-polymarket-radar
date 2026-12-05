"""Build sanitized, mobile/WeChat-optimized static site (index.html + radar-data.json) for GitHub Pages / Cloudflare Pages."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys

SERVER_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SERVER_DIR.parent
sys.path.insert(0, str(SERVER_DIR))

from mcp_server import collect_and_build_state, STORE  # noqa: E402
from notifier import evaluate_and_notify  # noqa: E402


PASSCODE_GATE_SNIPPET = """
<script>
(function(){
  var EXPECTED = "__PASSCODE_SHA256__";
  if (!EXPECTED) return;
  var KEY = "xp_radar_pass_ok_" + EXPECTED.slice(0, 10);
  try { if (localStorage.getItem(KEY) === "1") return; } catch(e) {}
  document.documentElement.style.visibility = "hidden";
  async function sha256(str) {
    var buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(str));
    return Array.from(new Uint8Array(buf)).map(function(b){return b.toString(16).padStart(2,"0");}).join("");
  }
  window.addEventListener("DOMContentLoaded", function() {
    document.documentElement.style.visibility = "visible";
    var gate = document.createElement("div");
    gate.style.cssText = "position:fixed;inset:0;z-index:99999;background:#0b101b;color:#e6edf7;display:flex;align-items:center;justify-content:center;padding:20px;font-family:system-ui,sans-serif;";
    gate.innerHTML = '<div style="width:min(340px,100%);background:#121929;border:1px solid rgba(148,163,184,0.22);border-radius:14px;padding:22px 20px;text-align:center;display:flex;flex-direction:column;gap:12px;">'
      + '<div style="font-size:16px;font-weight:800;">🔒 X & Polymarket 实时雷达</div>'
      + '<div style="font-size:12px;color:#8fa1bc;">请输入群友访问口令查看实时盘面与复盘</div>'
      + '<input id="xp-gate-in" type="password" placeholder="输入访问口令..." style="padding:9px 12px;border-radius:8px;border:1px solid rgba(148,163,184,0.3);background:#192338;color:#fff;font-size:14px;text-align:center;" />'
      + '<button id="xp-gate-btn" style="padding:9px 12px;border-radius:8px;border:none;background:#2563eb;color:#fff;font-weight:700;font-size:13.5px;cursor:pointer;">进入表盘</button>'
      + '<div id="xp-gate-err" style="font-size:12px;color:#ef4444;min-height:16px;"></div>'
      + '</div>';
    document.body.appendChild(gate);
    var inp = document.getElementById("xp-gate-in");
    var err = document.getElementById("xp-gate-err");
    async function verify() {
      var h = await sha256((inp.value || "").trim());
      if (h === EXPECTED) {
        try { localStorage.setItem(KEY, "1"); } catch(e) {}
        gate.remove();
      } else {
        err.textContent = "口令不正确，请重试";
      }
    }
    document.getElementById("xp-gate-btn").onclick = verify;
    inp.onkeydown = function(ev){ if (ev.key === "Enter") verify(); };
    inp.focus();
  });
})();
</script>
"""


def build_site(out_dir: Path | None = None, refresh: bool = True) -> Path:
    raw_state = collect_and_build_state(force_refresh=refresh)

    # Evaluate S/A-tier WeChat alerts & 07:30 morning briefing unless handled by dedicated wechat-patrol workflow
    has_creds = bool(os.environ.get("PUSHPLUS_TOKEN", "").strip() or os.environ.get("WECOM_WEBHOOK", "").strip() or os.environ.get("SERVERCHAN_SENDKEY", "").strip())
    notify_res: dict[str, object] = {"enabled": has_creds, "sent": False, "types": [], "mode": "dedicated_patrol"}
    if os.environ.get("SKIP_WECHAT_NOTIFY") != "1":
        try:
            notify_res = evaluate_and_notify(raw_state, STORE)
            if notify_res.get("enabled"):
                print(f"[WeChat Notifier] sent={notify_res.get('sent')} types={notify_res.get('types')}")
        except Exception as exc:
            print(f"[WeChat Notifier] skipped: {type(exc).__name__}")

    # Strip any local-only / personal fields before publishing
    public_data = {
        "fetchedAt": raw_state.get("fetchedAt"),
        "notifierStatus": {
            "configured": bool(notify_res.get("enabled")),
            "lastRunSent": bool(notify_res.get("sent")),
            "lastRunTypes": notify_res.get("types", []),
        },
        "categories": raw_state.get("categories"),
        "nearCatalysts": raw_state.get("nearCatalysts", []),
        "top2hCatalysts": raw_state.get("top2hCatalysts", {"strict2hCount": 0, "windowNote": "过去 2 小时实锤催化剂", "items": []}),
        "alerts": raw_state.get("alerts", []),
        "markets": raw_state.get("markets", []),
        "clusters": raw_state.get("clusters", []),
        "anchors": raw_state.get("anchors", []),
        "review": raw_state.get("review", {}),
        "sourceStatus": [
            {"id": s["id"], "handle": s["handle"], "name": s["name"], "tier": s["tier"], "kind": s["kind"], "count": s["count"], "status": s["status"]}
            for s in raw_state.get("sourceStatus", [])
            if s.get("status") == "ok"
        ],
        "archiveDates": raw_state.get("archiveDates", []),
        "bookmarks": [],
    }

    target_dir = out_dir or (PROJECT_ROOT / "public_site")
    target_dir.mkdir(parents=True, exist_ok=True)

    # 1. Write standalone JSON endpoint for lightweight mobile polling
    json_str = json.dumps(public_data, ensure_ascii=False)
    (target_dir / "radar-data.json").write_text(json_str, encoding="utf-8")

    # 2. Build index.html with WeChat OpenGraph metadata & optional passcode gate
    css = (PROJECT_ROOT / "ui" / "src" / "styles.css").read_text(encoding="utf-8")
    bundle_js = (PROJECT_ROOT / "ui" / "dist" / "bundle.js").read_text(encoding="utf-8")
    safe_inline_json = json_str.replace("</script>", "<\\/script>")

    passcode = os.environ.get("RADAR_PASSCODE", "").strip()
    gate_html = ""
    if passcode:
        pass_hash = hashlib.sha256(passcode.encode("utf-8")).hexdigest()
        gate_html = PASSCODE_GATE_SNIPPET.replace("__PASSCODE_SHA256__", pass_hash)

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, viewport-fit=cover" />
  <title>X &amp; Polymarket 跨市场实时雷达</title>
  <meta name="description" content="实时追踪美股、重大科技/AI、美联储宏观与地缘政治的 X 突发快讯与 Polymarket 真金白银赔率异动及事后复盘时间轴。" />
  <meta property="og:type" content="website" />
  <meta property="og:title" content="X &amp; Polymarket 跨市场实时雷达" />
  <meta property="og:description" content="盘中异动共振监控 + 事后因果时间轴复盘（美股 · 重大科技/AI · 美联储 · 地缘政治）" />
  <meta name="theme-color" content="#0b101b" />
  <style>{css}</style>
  {gate_html}
</head>
<body>
  <div id="app"></div>
  <script>
    window.__PUBLIC_SITE_MODE__ = true;
    window.__INITIAL_RADAR_DATA__ = {safe_inline_json};
  </script>
  <script>{bundle_js}</script>
</body>
</html>"""

    (target_dir / "index.html").write_text(html_doc, encoding="utf-8")
    (target_dir / "404.html").write_text(html_doc, encoding="utf-8")
    (target_dir / ".nojekyll").write_text("", encoding="utf-8")
    (target_dir / "_headers").write_text(
        "/radar-data.json\n  Cache-Control: no-cache, no-store, must-revalidate\n  Access-Control-Allow-Origin: *\n"
        "/index.html\n  Cache-Control: public, max-age=60, must-revalidate\n",
        encoding="utf-8",
    )
    return target_dir


if __name__ == "__main__":
    out = build_site(refresh=True)
    idx_sz = (out / "index.html").stat().st_size
    jsn_sz = (out / "radar-data.json").stat().st_size
    print(f"Built public_site at {out}: index.html={idx_sz:,}B, radar-data.json={jsn_sz:,}B")
