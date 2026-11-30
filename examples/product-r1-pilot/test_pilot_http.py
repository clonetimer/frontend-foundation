"""Actual subprocess + loopback HTTP + SQLite lifecycle; no identity or API mocks.

Without FF_PILOT_BUILT_EXPORT the static files are an explicit test fixture.
With it, run the same checks against the real independently built Studio export.
"""
from __future__ import annotations
import http.client
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'services' / 'management'))
from db import create_admin, initialize
from pilot_server import PILOT_PAGES, SYSTEM_PAGES, PilotApp
from pilot_maintenance import backup_pilot, restore_pilot, verify_pilot
from prepare_pilot import prepare

DEVICES = '/api/system/pilot/devices'
TASKS = '/api/system/pilot/tasks'
AUTH = '/api/system/auth'


def make_export(root: Path, *, actual: bool = False):
    if actual:
        source = Path(os.environ['FF_PILOT_BUILT_EXPORT']).resolve(strict=True)
        # Never copy a persistent database, credentials, dependencies or previous pilot state.
        for name in ('package.json', 'atlas.studio.json', 'StudioApp.tsx'):
            shutil.copyfile(source / name, root / name)
        for folder in ('pages', 'dist'):
            shutil.copytree(source / folder, root / folder)
        (root / 'management').mkdir()
        for name in ('db.py', 'server.py', 'maintenance.py', 'page-permissions.json'):
            shutil.copyfile(source / 'management' / name, root / 'management' / name)
            if name.endswith('.py'):
                expected = (ROOT / 'services' / 'management' / name).read_bytes().replace(b'\r\n', b'\n')
                assert (root / 'management' / name).read_bytes().replace(b'\r\n', b'\n') == expected, name
        return
    # A structurally valid export fixture, NOT a React build or Studio export.
    (root / 'management').mkdir()
    (root / 'pages').mkdir()
    (root / 'dist' / 'assets').mkdir(parents=True)
    (root / 'package.json').write_text('{}', encoding='utf8')
    (root / 'StudioApp.tsx').write_text('// HTTP fixture, not generated React', encoding='utf8')
    design = json.loads(Path(__file__).with_name('equipment-task.atlas.studio.json').read_text(encoding='utf8'))
    design['blueprint']['pages'].extend({'id': pid} for pid in sorted(SYSTEM_PAGES))
    (root / 'atlas.studio.json').write_text(json.dumps(design), encoding='utf8')
    for pid in PILOT_PAGES | SYSTEM_PAGES:
        (root / 'pages' / (pid + '.tsx')).write_text('// HTTP fixture', encoding='utf8')
    (root / 'management' / 'page-permissions.json').write_text(json.dumps({'pages': [
        {'id': pid, 'title': pid} for pid in sorted(PILOT_PAGES)]}), encoding='utf8')
    for name in ('db.py', 'server.py', 'maintenance.py'):
        shutil.copyfile(ROOT / 'services' / 'management' / name, root / 'management' / name)
    (root / 'dist' / 'index.html').write_text('<!doctype html><html><script src="/assets/http-fixture.js"></script></html>', encoding='utf8')
    (root / 'dist' / 'assets' / 'http-fixture.js').write_text('// HTTP static fixture', encoding='utf8')


class DeploymentTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='ff-pilot-deploy-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        make_export(self.root)

    def test_prepare_idempotent_and_generic_service_unchanged(self):
        original = (self.root / 'management' / 'server.py').read_bytes()
        self.assertEqual(prepare(self.root), 5)
        self.assertEqual(prepare(self.root), 0)
        self.assertEqual((self.root / 'management' / 'server.py').read_bytes(), original)
        self.assertFalse((self.root / 'management' / 'instance').exists())
        result = subprocess.run([sys.executable, 'management/pilot_server.py', '--check-only'], cwd=self.root,
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.root / 'management' / 'instance').exists())
        self.assertIn('database untouched', result.stdout)

    def test_prepare_conflict_and_missing_system_pages(self):
        (self.root / 'start-pilot.sh').write_text('local edit', encoding='utf8')
        with self.assertRaisesRegex(ValueError, 'Refusing to overwrite'):
            prepare(self.root)
        self.assertFalse((self.root / 'management' / 'pilot_server.py').exists())
        (self.root / 'start-pilot.sh').unlink()
        path = self.root / 'atlas.studio.json'
        design = json.loads(path.read_text(encoding='utf8'))
        design['blueprint']['pages'] = [p for p in design['blueprint']['pages'] if p['id'] not in SYSTEM_PAGES]
        path.write_text(json.dumps(design), encoding='utf8')
        with self.assertRaisesRegex(ValueError, 'seven system'):
            prepare(self.root)
        self.assertFalse((self.root / 'management' / 'pilot_server.py').exists())

    def test_preflight_rejects_wrong_endpoint(self):
        prepare(self.root)
        path = self.root / 'atlas.studio.json'
        design = json.loads(path.read_text(encoding='utf8'))
        design['dataSources'][0]['listUrl'] = '/api/system/users'
        path.write_text(json.dumps(design), encoding='utf8')
        result = subprocess.run([sys.executable, 'management/pilot_server.py', '--check-only'], cwd=self.root,
                                capture_output=True, text=True, timeout=15)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('does not match local business API', result.stderr)
        self.assertFalse((self.root / 'management' / 'instance').exists())


class HttpLifecycleTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='ff-pilot-http-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        make_export(self.root, actual=bool(os.environ.get('FF_PILOT_BUILT_EXPORT')))
        prepare(self.root)
        self.db = self.root / 'management' / 'instance' / 'pilot-r1.sqlite3'
        self.db.parent.mkdir()
        # Test-only initial account; production bootstrap remains interactive.
        PilotApp(str(self.db))
        self.password = secrets.token_urlsafe(24)
        create_admin(str(self.db), 'testadmin', self.password)
        self.proc = None
        self.addCleanup(self.stop)
        self.start()
        self.admin_cookie = self.login('testadmin', self.password)

    def start(self):
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            self.port = probe.getsockname()[1]
        self.origin = f'http://127.0.0.1:{self.port}'
        # Use the actual dedicated exported launcher with the same lifetime lock.
        self.proc = subprocess.Popen([sys.executable, 'management/pilot_server.py', '--port', str(self.port)],
                                     cwd=self.root, stdin=subprocess.DEVNULL,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     env={k: v for k, v in os.environ.items() if k not in ('FF_MANAGEMENT_ALLOWED_ORIGIN', 'FF_MANAGEMENT_SECURE_COOKIE')})
        for _ in range(100):
            if self.proc.poll() is not None:
                self.fail('Actual pilot process exited before readiness')
            try:
                status, _, data = self.request('GET', '/healthz', cookie='')
                if status == 200 and data == {'status': 'ok'}:
                    return
            except (OSError, http.client.HTTPException):
                pass
            time.sleep(.05)
        self.fail('Actual pilot process never became ready')

    def stop(self):
        if self.proc is not None:
            if self.proc.poll() is None:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait(timeout=5)
            self.proc = None

    def request(self, method, path, body=None, *, cookie=None, etag=None, origin=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=8)
        headers = {'Origin': self.origin if origin is None else origin}
        token = getattr(self, 'admin_cookie', '') if cookie is None else cookie
        if token:
            headers['Cookie'] = token
        if etag:
            headers['If-Match'] = etag
        if body is not None:
            headers['Content-Type'] = 'application/json'
            body = json.dumps(body, ensure_ascii=False).encode('utf8')
        try:
            conn.request(method, path, body=body, headers=headers)
            res = conn.getresponse()
            raw = res.read()
            data = json.loads(raw) if 'application/json' in res.getheader('Content-Type', '') else raw
            return res.status, dict(res.getheaders()), data
        finally:
            conn.close()

    def expect(self, code, method, path, body=None, **kwargs):
        status, _, data = self.request(method, path, body, **kwargs)
        self.assertEqual(status, code, f'{method} {path}: {status}, expected {code}')
        return data.get('data', data) if isinstance(data, dict) else data

    def login(self, username, password):
        status, headers, data = self.request('POST', AUTH + '/login', {'username': username, 'password': password}, cookie='')
        self.assertEqual(status, 200)
        self.assertNotIn('password_hash', data['data']['user'])
        cookie = headers['Set-Cookie']
        self.assertIn('HttpOnly', cookie)
        self.assertIn('SameSite=Strict', cookie)
        return cookie.split(';', 1)[0]

    def assignment(self, role, relation, body):
        endpoint = '/api/system/roles/' + role + '/' + relation
        tag = self.expect(200, 'GET', endpoint)['etag']
        self.expect(200, 'PUT', endpoint, body, etag=tag)

    def test_full_http_permissions_and_backup_restore(self):
        self.assertIn(b'/assets/', self.expect(200, 'GET', '/', cookie=''))
        self.expect(404, 'GET', '/management/instance/pilot-r1.sqlite3')
        self.expect(401, 'GET', DEVICES, cookie='')
        self.expect(403, 'POST', DEVICES, {'code':'D-1','name':'设备','owner':'Lab'}, origin='http://untrusted.invalid')
        device_id = self.expect(201, 'POST', DEVICES, {'code':'D-1','name':'设备','owner':'Lab'})['id']
        device = DEVICES + '/' + device_id
        task_id = self.expect(201, 'POST', TASKS, {'deviceCode':'D-1','name':'任务','owner':'Lab'})['id']
        task = TASKS + '/' + task_id
        self.expect(428, 'PATCH', device, {'status':'停用'})
        self.expect(200, 'PATCH', device, {'status':'停用'}, etag='"rev-1"')
        self.expect(412, 'PATCH', device, {'status':'启用'}, etag='"rev-1"')
        self.expect(409, 'DELETE', device, etag='"rev-2"')
        self.assertEqual(self.expect(200, 'GET', DEVICES + '?page=1&pageSize=1')['total'], 1)
        # Create the role and grant access using the actual public admin endpoints.
        password = secrets.token_urlsafe(24)
        user = self.expect(201, 'POST', '/api/system/users', {'username':'reader','name':'Reader','password':password})['id']
        role = self.expect(201, 'POST', '/api/system/roles', {'name':'Reader','code':'pilotreader'})['id']
        self.assignment(role, 'users', {'userIds':[user]})
        self.assignment(role, 'permissions', {'menuIds':['page-pilot-devices']})
        reader = self.login('reader', password)
        self.expect(200, 'GET', '/api/system/pages/pilot-devices/authorize', cookie=reader)
        self.expect(200, 'GET', DEVICES, cookie=reader)
        self.expect(403, 'GET', TASKS, cookie=reader)
        self.expect(403, 'PATCH', device, {'status':'启用'}, cookie=reader, etag='"rev-2"')
        self.expect(403, 'POST', DEVICES, {'code':'D-2','name':'No','owner':'Lab'}, cookie=reader)
        self.assignment(role, 'permissions', {'menuIds':[]})
        self.expect(403, 'GET', DEVICES, cookie=reader)
        self.expect(403, 'GET', '/api/system/pages/pilot-devices/authorize', cookie=reader)
        # Disable the actual page. Even root must not bypass the page state via direct API.
        menu = '/api/system/menus/page-pilot-devices'
        tag = self.expect(200, 'GET', menu)['etag']
        self.expect(200, 'PATCH', menu, {'status':'disabled'}, etag=tag)
        self.expect(404, 'GET', '/api/system/pages/pilot-devices/authorize')
        self.expect(404, 'GET', DEVICES)
        self.expect(404, 'PATCH', device, {'status':'启用'}, etag='"rev-2"')
        self.expect(200, 'PATCH', menu, {'status':'enabled'}, etag=self.expect(200, 'GET', menu)['etag'])
        # Live online backup, refusal to overwrite, refusal to restore while process holds lock.
        backup = self.root / 'pilot-backup.sqlite3'
        self.assertEqual(backup_pilot(self.db, backup), backup)
        with self.assertRaises(ValueError):
            backup_pilot(self.db, backup)
        with self.assertRaises(RuntimeError):
            restore_pilot(self.db, backup, confirmed=True)
        self.expect(200, 'DELETE', task, etag='"rev-1"')
        self.expect(200, 'DELETE', device, etag='"rev-2"')
        self.assertEqual(self.expect(200, 'GET', DEVICES)['total'], 0)
        self.stop()
        # Generic backup is valid for the parent service but must never wipe the pilot tables.
        generic = self.root / 'generic.sqlite3'
        initialize(str(generic))
        with self.assertRaisesRegex(ValueError, 'Not a compatible R1 pilot'):
            restore_pilot(self.db, generic, confirmed=True)
        with self.assertRaises(ValueError):
            restore_pilot(self.db, backup)
        checkpoint = restore_pilot(self.db, backup, confirmed=True)
        self.assertTrue(checkpoint.is_file())
        verify_pilot(checkpoint)
        self.start()
        self.expect(401, 'GET', DEVICES)  # pre-restore cookie must not survive
        self.admin_cookie = self.login('testadmin', self.password)
        self.assertEqual(self.expect(200, 'GET', device)['status'], '停用')
        self.assertEqual(self.expect(200, 'GET', task)['deviceCode'], 'D-1')
        logs = self.expect(200, 'GET', '/api/system/logs/operations?pageSize=50')['items']
        pilot_actions = [log['action'] for log in logs if log['action'].startswith('pilot-')]
        self.assertCountEqual(pilot_actions, ['pilot-create', 'pilot-create', 'pilot-status'])
        self.expect(403, 'GET', DEVICES, cookie=self.login('reader', password))
        self.expect(200, 'POST', AUTH + '/logout', {})
        self.expect(401, 'GET', DEVICES)


if __name__ == '__main__':
    unittest.main(verbosity=2)
