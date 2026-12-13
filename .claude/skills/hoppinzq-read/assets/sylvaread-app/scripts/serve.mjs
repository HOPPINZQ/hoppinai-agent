#!/usr/bin/env node
/**
 * hoppinzq-read 阅读器一键启动（零依赖，Node 18+）。
 *
 * `npm start` 即：dist 不存在先跑一次 vite build，再起本地静态服务并自动打开浏览器。
 * 为什么不是直接跑 dev：书卷渲染是纯静态产物，构建后用 node 内置 http 服务即可，
 * 常驻 dev server 内存占用更大，而且演示/交付应以构建版为准；要热更新请显式 npm run dev。
 *
 * 用法:
 *   node scripts/serve.mjs [--port 8765] [--no-open] [--build]
 *   npm start -- --port 9000
 */
import { createServer } from 'node:http';
import { existsSync, statSync, createReadStream } from 'node:fs';
import { spawnSync, spawn } from 'node:child_process';
import { extname, join, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(fileURLToPath(import.meta.url), '..', '..');
const DIST = join(ROOT, 'dist');
const HOST = '127.0.0.1';
const DEFAULT_PORT = 8765;

const argv = process.argv.slice(2);
const flagVal = (name, def) => {
  const i = argv.indexOf('--' + name);
  return i >= 0 && argv[i + 1] ? argv[i + 1] : def;
};
let port = Number(flagVal('port', process.env.PORT || DEFAULT_PORT)) || DEFAULT_PORT;
const noOpen = argv.includes('--no-open');
const forceBuild = argv.includes('--build');

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.map': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
  '.gif': 'image/gif',
  '.ico': 'image/x-icon',
  '.woff2': 'font/woff2',
  '.woff': 'font/woff',
  '.ttf': 'font/ttf',
  '.mp3': 'audio/mpeg',
  '.txt': 'text/plain; charset=utf-8',
};

function ensureBuilt() {
  if (!forceBuild && existsSync(join(DIST, 'index.html'))) return;
  if (!existsSync(join(ROOT, 'node_modules'))) {
    console.error('[hoppinzq-read] 还没有依赖与构建产物，请先执行: npm install');
    process.exit(1);
  }
  console.log('[hoppinzq-read] 首次启动（或指定 --build）：先构建 dist ...');
  // npm 在 Windows 下是 .cmd，必须走 shell
  const r = spawnSync('npm', ['run', 'build'], {
    cwd: ROOT,
    stdio: 'inherit',
    shell: process.platform === 'win32',
  });
  if (r.status !== 0) {
    console.error('[hoppinzq-read] 构建失败，未启动服务。');
    process.exit(r.status ?? 1);
  }
}

// 路径 → dist 里的真实文件：目录补 index.html，未命中回落 SPA 入口
function resolveFile(pathname) {
  let p;
  try {
    p = decodeURIComponent(pathname);
  } catch {
    return null;
  }
  const abs = resolve(DIST, '.' + (p === '/' ? '/index.html' : p));
  if (abs !== DIST && !abs.startsWith(DIST + sep)) return null; // 目录穿越
  let st = null;
  try {
    st = statSync(abs);
  } catch {}
  if (st && st.isDirectory()) {
    const idx = join(abs, 'index.html');
    return existsSync(idx) ? idx : null;
  }
  if (st && st.isFile()) return abs;
  const fb = join(DIST, 'index.html');
  return existsSync(fb) ? fb : null;
}

function serve(req, res, file) {
  const headers = {
    'content-type': MIME[extname(file).toLowerCase()] ?? 'application/octet-stream',
    // assets/ 下带 hash 的产物可永久缓存；入口页每次访问都校验，重建后刷新即生效
    'cache-control': file.startsWith(join(DIST, 'assets') + sep)
      ? 'public, max-age=31536000, immutable'
      : 'no-cache',
  };
  const size = statSync(file).size;
  let status = 200;
  let start = 0;
  let end = size - 1;
  const range = req.headers.range && /bytes=(\d*)-(\d*)/.exec(req.headers.range);
  if (range) {
    // 音频拖动进度条依赖 206 分段响应，这里做最小可用的 Range 支持
    const s = range[1] ? parseInt(range[1], 10) : NaN;
    const e = range[2] ? parseInt(range[2], 10) : NaN;
    if (!Number.isNaN(s)) {
      start = s;
      end = Number.isNaN(e) ? size - 1 : Math.min(e, size - 1);
    } else if (!Number.isNaN(e)) {
      start = Math.max(size - e, 0);
      end = size - 1;
    }
    if (start <= end && end < size) {
      status = 206;
      headers['content-range'] = `bytes ${start}-${end}/${size}`;
    } else {
      status = 416;
    }
  }
  headers['accept-ranges'] = 'bytes';
  headers['content-length'] = status === 416 ? 0 : end - start + 1;
  res.writeHead(status, headers);
  if (req.method === 'HEAD' || status === 416) return res.end();
  createReadStream(file, { start, end }).pipe(res);
}

function openBrowser(url) {
  const p = process.platform;
  try {
    if (p === 'win32') spawn('cmd', ['/c', 'start', '""', url], { stdio: 'ignore', windowsHide: true });
    else if (p === 'darwin') spawn('open', [url], { stdio: 'ignore' });
    else spawn('xdg-open', [url], { stdio: 'ignore' });
  } catch {
    /* 无桌面环境：地址已打印在终端，够用 */
  }
}

ensureBuilt();

const server = createServer((req, res) => {
  const file = resolveFile(new URL(req.url, 'http://localhost').pathname);
  if (!file) {
    res.writeHead(404, { 'content-type': 'text/plain; charset=utf-8' });
    return res.end('404 Not Found（dist 缺少对应文件）');
  }
  serve(req, res, file);
});

// 端口被占就顺延（最多试 20 个），避免和别的本地服务互相顶掉后直接崩
server.on('error', (e) => {
  if (e.code === 'EADDRINUSE' && port < DEFAULT_PORT + 20) {
    console.log(`[hoppinzq-read] ${port} 被占用，换 ${port + 1} 重试 ...`);
    port += 1;
    server.listen(port, HOST);
  } else {
    console.error('[hoppinzq-read] 启动失败:', e.message);
    process.exit(1);
  }
});

server.on('listening', () => {
  const url = `http://${HOST}:${port}/`;
  console.log(`[hoppinzq-read] 阅读器已启动: ${url}  (Ctrl+C 停止)`);
  console.log('[hoppinzq-read] 提示: 改热更新开发模式用 npm run dev；换端口 npm start -- --port 9000');
  if (!noOpen) openBrowser(url);
});

server.listen(port, HOST);
