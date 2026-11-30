#!/usr/bin/env node
/** Package the built Studio editor, not the independently exported user-app ZIP. */
import assert from 'node:assert/strict';
import { copyFileSync, cpSync, existsSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { join, relative, resolve } from 'node:path';

const root = resolve(import.meta.dirname, '../..');
const dist = join(root, 'apps/showcase/dist');
const output = join(root, 'artifacts/pattern-atlas/studio-rc');
const site = join(output, 'site');
assert(existsSync(join(dist, 'index.html')), 'Run pnpm --filter @foundation/showcase build first');
const compiled = readFileSync(join(dist, 'index.html'), 'utf8');
assert(compiled.includes('assets/') && !compiled.includes('/src/main.tsx'), 'Expected production Vite HTML');
assert(existsSync(join(dist, 'runtime-config.json')), 'Missing production runtime-config.json');
rmSync(output, { recursive: true, force: true });
mkdirSync(output, { recursive: true });
cpSync(dist, site, { recursive: true });
copyFileSync(join(root, 'tooling/scripts/pattern-atlas-studio-rc-server.mjs'), join(output, 'serve.mjs'));
writeFileSync(join(output, 'start-studio.cmd'), [
  '@echo off',
  'cd /d "%~dp0"',
  'where node >nul 2>&1',
  'if errorlevel 1 (',
  '  echo Node.js not found. Install Node.js 22.13+ ^(22.x^) or 24.x, then restart.',
  '  if not defined CI pause',
  '  exit /b 1',
  ')',
  'node serve.mjs --open-browser',
  'set "STUDIO_EXIT=%errorlevel%"',
  'if not "%STUDIO_EXIT%"=="0" if not defined CI pause',
  'exit /b %STUDIO_EXIT%', ''
].join('\r\n'));
writeFileSync(join(output, 'start-studio.sh'), [
  '#!/usr/bin/env bash',
  'cd "$(dirname "$0")" || exit 1',
  'if ! command -v node >/dev/null 2>&1; then',
  '  echo "Node.js not found. Install Node.js 22.13+ (22.x) or 24.x, then restart." >&2',
  '  exit 1',
  'fi',
  'exec node serve.mjs --open-browser', ''
].join('\n'));
writeFileSync(join(output, 'README-CANDIDATE.md'), `# Pattern Atlas Studio · 候选试用包

## 开始使用

1. 安装 Node.js 22.13+（22.x）或 24.x；无需安装 pnpm、Python 或前端源码依赖即可运行本编辑器包。
2. 完整解压 ZIP。Windows 双击 start-studio.cmd；Linux 执行 bash start-studio.sh。
3. 浏览器会尝试自动打开创建页面（默认 http://127.0.0.1:5188/create）。若没有打开，复制启动窗口中的地址；已有项目可从创建页面继续编辑，或进入 /studio。
4. 创建或导入项目 → 编辑页面 → 导出 atlas.studio.json 保存项目 → 按需导出独立 React 应用 ZIP。
5. 编辑时保留启动窗口，退出时按 Ctrl+C 或关闭窗口。浏览器本地缓存不能代替项目备份。

## 常见问题

- 找不到 Node.js：安装受支持的版本并重新打开启动脚本。
- 端口被占用：先停止旧实例；也可以通过环境变量 ATLAS_STUDIO_PORT（1024–65535）选择空闲端口，使用窗口打印的新地址。
- 浏览器没有自动打开：手动访问窗口打印的创建页面；设置 ATLAS_STUDIO_NO_OPEN=1 可禁用自动打开。
- 提示缺少 site/index.html：重新完整解压 ZIP，而不是单独复制启动脚本。

## 产品边界

这是 Studio 编辑器的生产构建试用包（包含原 Showcase 的其他页面），不是正式 Stable，也不是导出的业务应用 ZIP。服务只监听 127.0.0.1，不向公网开放；不包含 Vite 开发模拟 API、鉴权、数据库或服务端业务能力。连接真实接口需要自行提供后端、CORS 与审计。导出的业务应用若包含系统管理模板，应使用其自身的部署向导和文档；其运行依赖与本编辑器不同。

manifest.json 记录源代码提交、每个打包文件的 SHA-256 与状态；candidate-unpromoted 不代表正式发布。
`);
const listed = [];
function visit(dir) {
  for (const entry of readdirSync(dir, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name))) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) visit(path);
    else if (entry.isFile()) {
      const bytes = readFileSync(path);
      listed.push({ path: relative(output, path).replaceAll(String.fromCharCode(92), '/'),
        size: bytes.length, sha256: createHash('sha256').update(bytes).digest('hex') });
    } else throw new Error('Unsupported candidate file: ' + path);
  }
}
visit(output);
const checkoutCommit = execFileSync('git', ['rev-parse', 'HEAD'], { cwd: root, encoding: 'utf8' }).trim();
const sourceCommit = (process.env.STUDIO_SOURCE_SHA || checkoutCommit).trim();
assert.match(sourceCommit, /^[a-f0-9]{40}$/, 'Invalid Studio source commit SHA');
const manifest = { schemaVersion: 1, releaseTrack: 'pattern-atlas-studio',
  status: 'candidate-unpromoted', foundationContract: '0.21.0-frozen',
  sourceCommit, checkoutCommit, node: process.version, platform: process.platform, files: listed };
writeFileSync(join(output, 'manifest.json'), JSON.stringify(manifest, null, 2) + '\n');
console.log(JSON.stringify({ output, sourceCommit, files: listed.length, status: manifest.status }));
