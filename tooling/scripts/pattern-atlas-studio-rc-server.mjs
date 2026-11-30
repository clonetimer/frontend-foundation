#!/usr/bin/env node
/** Local-only, dependency-free SPA server for the built Studio RC candidate. */
import { createServer } from 'node:http';
import { spawn } from 'node:child_process';
import { createReadStream, existsSync, statSync } from 'node:fs';
import { extname, resolve, sep } from 'node:path';

const [major, minor] = process.versions.node.split('.').map(Number);
function fail(message) {
  console.error('Studio startup failed: ' + message);
  process.exitCode = 1;
}
if (!(major === 24 || (major === 22 && minor >= 13))) {
  fail('Install Node.js 22.13+ (22.x) or Node.js 24.x, then restart.');
} else {
  start();
}

function start() {
  const root = resolve(import.meta.dirname, 'site');
  const port = Number(process.env.ATLAS_STUDIO_PORT || 5188);
  if (!Number.isInteger(port) || port < 1024 || port > 65535) {
    fail('ATLAS_STUDIO_PORT must be in 1024..65535.');
    return;
  }
  if (!existsSync(resolve(root, 'index.html'))) {
    fail('Missing site/index.html. Extract the entire editor ZIP again.');
    return;
  }
  const origin = 'http://127.0.0.1:' + port;
  const createUrl = origin + '/create';
  const mime = {
    '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
    '.css': 'text/css; charset=utf-8', '.json': 'application/json; charset=utf-8',
    '.svg': 'image/svg+xml', '.png': 'image/png', '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg', '.webp': 'image/webp', '.gif': 'image/gif',
    '.ico': 'image/x-icon', '.woff2': 'font/woff2', '.woff': 'font/woff'
  };
  const server = createServer((req, res) => {
    if (req.method !== 'GET' && req.method !== 'HEAD') { res.writeHead(405); res.end(); return; }
    let name;
    try { name = decodeURIComponent(new URL(req.url || '/', 'http://127.0.0.1').pathname); }
    catch { res.writeHead(400); res.end(); return; }
    if (name.includes(String.fromCharCode(0)) || name.includes(String.fromCharCode(92))) { res.writeHead(400); res.end(); return; }
    const target = resolve(root, '.' + name);
    if (target !== root && !target.startsWith(root + sep)) { res.writeHead(403); res.end(); return; }
    const file = existsSync(target) && statSync(target).isFile()
      ? target : (extname(name) ? null : resolve(root, 'index.html'));
    if (!file || !existsSync(file)) { res.writeHead(404); res.end(); return; }
    res.writeHead(200, {
      'content-type': mime[extname(file)] || 'application/octet-stream',
      'cache-control': 'no-store',
      'x-content-type-options': 'nosniff'
    });
    if (req.method === 'HEAD') res.end();
    else createReadStream(file).pipe(res);
  });
  server.once('error', (error) => {
    if (error.code === 'EADDRINUSE') {
      fail('Port ' + port + ' is occupied. Close the previous server or set ATLAS_STUDIO_PORT to another free port.');
    } else {
      fail(error.message);
    }
  });
  server.listen(port, '127.0.0.1', () => {
    console.log('Pattern Atlas Studio RC');
    console.log('Create or open a project: ' + createUrl);
    console.log('Editor: ' + origin + '/studio');
    console.log('Keep this window open while editing; Ctrl+C stops the local server.');
    console.log('Local trial only; no backend/API server is included.');
    if (process.argv.includes('--open-browser') && !process.env.CI && process.env.ATLAS_STUDIO_NO_OPEN !== '1') {
      openBrowser(createUrl);
    }
  });
}

function openBrowser(url) {
  const platform = process.platform;
  const [command, args] = platform === 'win32'
    ? ['rundll32.exe', ['url.dll,FileProtocolHandler', url]]
    : platform === 'darwin' ? ['open', [url]] : ['xdg-open', [url]];
  const child = spawn(command, args, { stdio: 'ignore', windowsHide: true });
  const fallback = () => console.warn('Open your browser manually: ' + url);
  child.once('error', fallback);
  child.once('exit', (code) => { if (code !== 0) fallback(); });
  child.unref();
}
