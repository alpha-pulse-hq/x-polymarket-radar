"""Export standalone self-contained HTML snapshot for offline post-market review."""
from __future__ import annotations

import json
from pathlib import Path
import sys

SERVER_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SERVER_DIR.parent
sys.path.insert(0, str(SERVER_DIR))

from mcp_server import collect_and_build_state  # noqa: E402


def export_html(out_path: Path | None = None, refresh: bool = True) -> Path:
    state = collect_and_build_state(force_refresh=refresh)
    css = (PROJECT_ROOT / "ui" / "src" / "styles.css").read_text(encoding="utf-8")
    bundle_js = (PROJECT_ROOT / "ui" / "dist" / "bundle.js").read_text(encoding="utf-8")
    data_json = json.dumps(state, ensure_ascii=False).replace("</script>", "<\\/script>")

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>X & Polymarket 监控与复盘表盘 (离线快照)</title>
  <style>{css}</style>
</head>
<body>
  <div id="app"></div>
  <script>window.__INITIAL_RADAR_DATA__ = {data_json};</script>
  <script>{bundle_js}</script>
</body>
</html>"""

    target = out_path or (PROJECT_ROOT / "dist" / "x-polymarket-radar-standalone.html")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(html_doc, encoding="utf-8")
    return target


if __name__ == "__main__":
    p = export_html(refresh=True)
    print(f"Exported standalone HTML to: {p} ({p.stat().st_size:,} bytes)")
