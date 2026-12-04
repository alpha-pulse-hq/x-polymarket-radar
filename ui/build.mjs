import * as esbuild from 'esbuild';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const css = fs.readFileSync(path.join(__dirname, 'src/styles.css'), 'utf8');
const webOnly = process.argv.includes('--web-only');

let mcpJs = '';
if (!webOnly) {
  // 1. Full MCP App bundle (includes @modelcontextprotocol/ext-apps)
  const mcpResult = await esbuild.build({
    entryPoints: [path.join(__dirname, 'src/main.js')],
    bundle: true,
    minify: true,
    format: 'iife',
    write: false,
    target: ['es2022'],
    nodePaths: [
      path.join(__dirname, 'node_modules'),
    ],
  });
  mcpJs = mcpResult.outputFiles[0].text;
}

// 2. Ultra-light standalone / mobile web bundle (~20KB, stubs out 700KB ext-apps/zod when not inside MCP host)
const webStubPlugin = {
  name: 'stub-ext-apps',
  setup(build) {
    build.onResolve({ filter: /^@modelcontextprotocol\/ext-apps$/ }, () => ({
      path: 'ext-apps-stub',
      namespace: 'stub',
    }));
    build.onLoad({ filter: /.*/, namespace: 'stub' }, () => ({
      contents: `
        export class App { async connect() { throw new Error('web'); } }
        export function applyDocumentTheme() {}
        export function applyHostStyleVariables() {}
      `,
      loader: 'js',
    }));
  },
};

const webResult = await esbuild.build({
  entryPoints: [path.join(__dirname, 'src/main.js')],
  bundle: true,
  minify: true,
  format: 'iife',
  write: false,
  target: ['es2022'],
  plugins: [webStubPlugin],
});
const webJs = webResult.outputFiles[0].text;

const mcpHtml = `<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>X & Polymarket 跨市场监控与复盘表盘</title>
  <style>${css}</style>
</head>
<body>
  <div id="app"></div>
  <script>${mcpJs}</script>
</body>
</html>`;

fs.mkdirSync(path.join(__dirname, 'dist'), { recursive: true });
if (!webOnly) {
  fs.writeFileSync(path.join(__dirname, 'dist/mcp-app.html'), mcpHtml, 'utf8');
}
fs.writeFileSync(path.join(__dirname, 'dist/bundle.js'), webJs, 'utf8');
console.log('Built bundle-web.js:', Buffer.byteLength(webJs), 'bytes');
