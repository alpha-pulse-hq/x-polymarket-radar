# X & Polymarket 跨市场实时雷达（云端自动更新版）

面向 **美股大盘、重大科技/AI、金融经济/美联储、地缘政治与政局政策** 的全中文双模式监控与复盘网页（原生支持手机微信与桌面端）。

## 自动化运行机制
- **GitHub Actions (`.github/workflows/update-radar.yml`)**：云端每 **15 分钟** 自动拉取 Polymarket Gamma/CLOB 数据、X 实时镜像与硅谷/华尔街快讯、跨市场行情锚点，并执行全量金融术语校准中译（利用 Actions Cache 持久化 SQLite 翻译缓存与 48h 历史库），自动发布到 **GitHub Pages**（及可选的 **Cloudflare Pages**）。
- **前端实时轮询**：朋友在手机微信打开网址时，首屏毫秒级加载内置快照，随后自动拉取最新 `/radar-data.json`，无需手动传文件。

## 可选云端配置（GitHub 仓库 Settings -> Secrets and variables -> Actions）
- **访问口令保护（可选）**：在 `Variables` 中新增 `RADAR_PASSCODE`（例如 `8888`），网页将自动开启口令验证弹窗；留空则免密直接打开。
- **同步推送到 Cloudflare Pages（国内微信访问更快，可选）**：在 `Secrets` 中新增 `CLOUDFLARE_API_TOKEN` 与 `CLOUDFLARE_ACCOUNT_ID`。
