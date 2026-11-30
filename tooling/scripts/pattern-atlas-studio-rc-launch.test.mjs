/** Fast launcher/packager contract on an isolated static fixture; NOT a Studio UI test. */
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { execFileSync, spawn, spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { once } from 'node:events';
import { createServer } from 'node:net';
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { delimiter, join } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';

const linux = process.platform === 'linux';
const sourceDir = import.meta.dirname;
async function bind() {
  const server = createServer();
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  return server;
}
async function freePort() {
  const socket = await bind();
  const port = socket.address().port;
  await new Promise(resolve => socket.close(resolve));
  return port;
}
async function until(fn, label) {
  for (let n = 0; n < 100; n++) {
    try { if (await fn()) return; } catch { /* server not ready */ }
    await delay(50);
  }
  assert.fail(label);
}
function launch(directory, port, env, useShell = false) {
  const child = spawn(useShell ? 'bash' : process.execPath,
    useShell ? ['start-studio.sh'] : ['serve.mjs', '--open-browser'], {
      cwd: directory, env: { ...env, ATLAS_STUDIO_PORT: String(port) }, stdio: ['ignore', 'pipe', 'pipe']
    });
  let output = '';
  child.stdout.on('data', chunk => { output += chunk; });
  child.stderr.on('data', chunk => { output += chunk; });
  const exited = once(child, 'exit');
  return { child, output: () => output, stop: async () => {
    if (child.exitCode === null && child.signalCode === null) child.kill();
    await exited;
  } };
}

test('Studio RC product packaging and startup', async (t) => {
  const root = mkdtempSync(join(tmpdir(), 'studio launch fixture '));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const scripts = join(root, 'tooling', 'scripts');
  const dist = join(root, 'apps', 'showcase', 'dist');
  mkdirSync(scripts, { recursive: true });
  mkdirSync(join(dist, 'assets'), { recursive: true });
  for (const name of ['pattern-atlas-studio-rc-package.mjs', 'pattern-atlas-studio-rc-server.mjs']) {
    copyFileSync(join(sourceDir, name), join(scripts, name));
  }
  writeFileSync(join(dist, 'index.html'), '<html><script src="/assets/fixture.js"></script></html>');
  writeFileSync(join(dist, 'assets', 'fixture.js'), 'console.log("fixture");');
  writeFileSync(join(dist, 'runtime-config.json'), '{}');
  execFileSync('git', ['init', '-q'], { cwd: root });
  execFileSync('git', ['-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', '-c', 'commit.gpgsign=false', 'commit', '--allow-empty', '-qm', 'fixture'], { cwd: root });
  const env = { ...process.env };
  delete env.STUDIO_SOURCE_SHA;
  delete env.CI;
  delete env.ATLAS_STUDIO_NO_OPEN;
  execFileSync(process.execPath, [join(scripts, 'pattern-atlas-studio-rc-package.mjs')], { cwd: root, env });
  const directory = join(root, 'artifacts', 'pattern-atlas', 'studio-rc');
  const manifest = JSON.parse(readFileSync(join(directory, 'manifest.json'), 'utf8'));

  await t.test('packaging checksums and user entry points', () => {
    assert.equal(manifest.status, 'candidate-unpromoted');
    for (const { path, size, sha256 } of manifest.files) {
      const bytes = readFileSync(join(directory, path));
      assert.equal(bytes.length, size);
      assert.equal(createHash('sha256').update(bytes).digest('hex'), sha256);
    }
    assert.match(readFileSync(join(directory, 'start-studio.cmd'), 'utf8'), /where node[\s\S]*node serve\.mjs --open-browser/);
    assert.match(readFileSync(join(directory, 'start-studio.sh'), 'utf8'), /command -v node[\s\S]*exec node serve\.mjs --open-browser/);
    assert.match(readFileSync(join(directory, 'README-CANDIDATE.md'), 'utf8'), /5188\/create/);
    assert.equal(manifest.sourceCommit, manifest.checkoutCommit);
  });

  const bin = join(root, 'bin');
  const marker = join(root, 'browser-url.txt');
  mkdirSync(bin);
  if (linux) {
    writeFileSync(join(bin, 'xdg-open'), '#!/bin/sh\nprintf "%s" "$1" > "$STUDIO_TEST_MARKER"\n', { mode: 0o755 });
    env.PATH = bin + delimiter + env.PATH;
    env.STUDIO_TEST_MARKER = marker;
  }
  await t.test('loopback routes and browser launch after binding', async () => {
    const port = await freePort();
    const origin = 'http://127.0.0.1:' + port;
    const runner = launch(directory, port, linux ? env : { ...env, ATLAS_STUDIO_NO_OPEN: '1' }, linux);
    try {
      await until(async () => (await fetch(origin + '/create')).ok, 'launcher did not serve /create');
      for (const path of ['/create', '/studio']) {
        const response = await fetch(origin + path);
        assert.equal(response.status, 200);
        assert.match(await response.text(), /assets\/fixture\.js/);
      }
      assert.equal((await fetch(origin + '/assets/missing.js')).status, 404);
      assert.equal((await fetch(origin + '/create', { method: 'POST' })).status, 405);
      await until(() => runner.output().includes(origin + '/create'), 'startup URL not reported');
      if (linux) {
        await until(() => existsSync(marker), 'browser opener was not invoked');
        assert.equal(readFileSync(marker, 'utf8'), origin + '/create');
      }
    } finally { await runner.stop(); }
  });
  await t.test('busy port fails without opening unrelated service', async () => {
    const socket = await bind();
    if (existsSync(marker)) rmSync(marker);
    try {
      const result = spawnSync(process.execPath, ['serve.mjs', '--open-browser'], {
        cwd: directory, env: { ...env, ATLAS_STUDIO_PORT: String(socket.address().port) }, encoding: 'utf8', timeout: 5000
      });
      assert.equal(result.status, 1, result.stderr);
      assert.match(result.stderr, /occupied/);
      assert.equal(existsSync(marker), false);
    } finally { await new Promise(resolve => socket.close(resolve)); }
  });
  await t.test('invalid port and incomplete extraction fail with action', () => {
    const invalid = spawnSync(process.execPath, ['serve.mjs'], {
      cwd: directory, env: { ...env, ATLAS_STUDIO_PORT: '80' }, encoding: 'utf8', timeout: 5000
    });
    assert.equal(invalid.status, 1);
    assert.match(invalid.stderr, /1024\.\.65535/);
    const broken = join(root, 'incomplete');
    mkdirSync(broken);
    copyFileSync(join(directory, 'serve.mjs'), join(broken, 'serve.mjs'));
    const missing = spawnSync(process.execPath, ['serve.mjs'], {
      cwd: broken, env: { ...env, ATLAS_STUDIO_PORT: '5188' }, encoding: 'utf8', timeout: 5000
    });
    assert.equal(missing.status, 1);
    assert.match(missing.stderr, /Extract the entire editor ZIP again/);
  });
  await t.test('headless/CI mode still serves the editor without opener', async () => {
    const port = await freePort();
    if (existsSync(marker)) rmSync(marker);
    const runner = launch(directory, port, { ...env, CI: 'true' }, linux);
    try {
      await until(async () => (await fetch('http://127.0.0.1:' + port + '/create')).ok, 'headless startup failed');
      await delay(150);
      assert.equal(existsSync(marker), false);
    } finally { await runner.stop(); }
  });
  await t.test('browser opener failure leaves local server usable', { skip: !linux }, async () => {
    writeFileSync(join(bin, 'xdg-open'), '#!/bin/sh\nexit 1\n', { mode: 0o755 });
    const port = await freePort();
    const origin = 'http://127.0.0.1:' + port;
    const runner = launch(directory, port, env, true);
    try {
      await until(() => runner.output().includes('Open your browser manually: ' + origin + '/create'), 'fallback hint missing');
      assert.equal((await fetch(origin + '/create')).status, 200);
    } finally { await runner.stop(); }
  });
  // Native Windows .cmd is exercised by the existing production Chromium smoke;
  // the fixture deliberately never launches a desktop browser on Windows.
});
