"""Copy this and pilot_records.py to the *exported* app's management directory.
Use only a fresh isolated pilot DB. The original management server is unchanged.
"""
from __future__ import annotations
import argparse
import getpass
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from wsgiref.simple_server import make_server
from db import create_admin, database
from maintenance import server_lock, sync_pages
from server import ManagementApp, ApiError, safe_json
from pilot_records import ROUTE, PilotError, initialize, operate

class PilotApp(ManagementApp):
    def __init__(self, db_path, static_dir=None):
        super().__init__(db_path, static_dir)
        with database(db_path) as db:
            initialize(db)

    def dispatch(self, db, method, route, environ, user):
        match = ROUTE.fullmatch(route)
        if not match:
            return super().dispatch(db, method, route, environ, user)
        resource, rid = match.groups()
        # ManagementApp already authenticates and enforces Origin on all writes.
        page_id = 'pilot-' + resource
        permission = 'page:' + page_id + ':view'
        # Match the existing page-authorization contract, even for root.
        registered = db.execute("SELECT 1 FROM menus WHERE id=? AND permission=? AND status='enabled'",
                                ('page-' + page_id, permission)).fetchone()
        if registered is None:
            raise ApiError(404, 'Unregistered or disabled pilot page')
        self.require(db, user, permission, write=method in ('POST', 'PATCH', 'DELETE'))
        try:
            return operate(db, resource, rid, method,
                query=environ.get('QUERY_STRING', ''),
                body=safe_json(environ) if method in ('POST','PATCH') else None,
                if_match=environ.get('HTTP_IF_MATCH',''), can_write=self.is_root(db,user),
                audit=lambda action, obj: self.audit(db,user,'pilot-' + action,obj))
        except PilotError as exc:
            raise ApiError(exc.status, str(exc)) from exc



SYSTEM_PAGES = {'system-users', 'system-roles', 'system-menus', 'system-operation-logs',
                'system-login-logs', 'system-dictionaries', 'system-parameters'}
PILOT_PAGES = {'pilot-devices', 'pilot-tasks'}


def check_export(root: Path, *, require_dist: bool = True) -> Path:
    """Refuse a generic, unauthenticated, incomplete or mismatched Studio export."""
    for name in ('package.json', 'atlas.studio.json', 'StudioApp.tsx', 'management/db.py',
                 'management/server.py', 'management/maintenance.py', 'management/page-permissions.json'):
        if not (root / name).is_file():
            raise ValueError('Missing exported file: ' + name)
    design = json.loads((root / 'atlas.studio.json').read_text(encoding='utf8'))
    if design.get('format') != 'pattern-atlas-studio' or design.get('version') != 1:
        raise ValueError('Expected Studio v1 project')
    pages = {p['id'] for p in design['blueprint']['pages']}
    if not PILOT_PAGES | SYSTEM_PAGES <= pages:
        raise ValueError('Import the pilot design and add all seven system management pages before export')
    for pid in PILOT_PAGES | SYSTEM_PAGES:
        if not (root / 'pages' / (pid + '.tsx')).is_file():
            raise ValueError('Missing generated page: ' + pid)
    manifest = root / 'management' / 'page-permissions.json'
    registered = {p['id'] for p in json.loads(manifest.read_text(encoding='utf8'))['pages']}
    if not PILOT_PAGES <= registered:
        raise ValueError('Expected pilot page permissions are missing')
    for source in design.get('dataSources', []):
        if source.get('id') in PILOT_PAGES:
            base = '/api/system/pilot/' + source['id'].removeprefix('pilot-')
            if source.get('listUrl') != base or source.get('createUrl') != base or source.get('detailUrl') != base + '/{id}' or source.get('deleteUrl') != base + '/{id}':
                raise ValueError('Pilot source does not match local business API')
    if {s.get('id') for s in design.get('dataSources', [])} & PILOT_PAGES != PILOT_PAGES:
        raise ValueError('Missing pilot data sources')
    if require_dist and not (root / 'dist' / 'index.html').is_file():
        raise ValueError('Missing build: run npm install and npm run build, or use --build')
    return manifest


def build_export(root: Path) -> None:
    npm = shutil.which('npm.cmd' if os.name == 'nt' else 'npm')
    if not npm:
        raise ValueError('Node.js/npm not found; install the supported Node 22.13+ or 24 release')
    # Fixed npm commands only. Explicit --build may access the package registry.
    prefix = [os.environ.get('ComSpec', 'cmd.exe'), '/d', '/c', 'npm'] if os.name == 'nt' else [npm]
    if not (root / 'node_modules').is_dir():
        subprocess.run(prefix + ['install', '--ignore-scripts', '--no-audit', '--no-fund'], cwd=root, check=True)
    subprocess.run(prefix + ['run', 'build'], cwd=root, check=True)


def main():
    parser = argparse.ArgumentParser(description='R1 isolated device/task pilot (local only)')
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--build', action='store_true', help='Explicitly install missing npm dependencies and build')
    parser.add_argument('--check-only', action='store_true', help='Check export and built files without touching a database')
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error('Port must be in 1024..65535')
    if args.check_only and args.build:
        parser.error('--check-only cannot build or modify files')
    root = Path(__file__).resolve().parent.parent
    try:
        manifest = check_export(root, require_dist=not args.build)
        if args.build:
            build_export(root)
            check_export(root)
        if args.check_only:
            print('Pilot export/build preflight PASS; database untouched')
            return
        dist = root / 'dist'
        db_path = root / 'management' / 'instance' / 'pilot-r1.sqlite3'
        # Hold the same lock as the original maintenance service, for the entire lifetime.
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with server_lock(db_path):
            if db_path.exists():
                from pilot_maintenance import verify_pilot
                verify_pilot(db_path)
            app = PilotApp(str(db_path), str(dist))
            sync_pages(db_path, manifest)
            with database(str(db_path)) as db:
                has_users = db.execute('SELECT 1 FROM users LIMIT 1').fetchone() is not None
            if not has_users:
                if not sys.stdin.isatty():
                    raise ValueError('First launch requires an interactive terminal to initialize the administrator')
                username = input('Administrator username: ').strip()
                password = getpass.getpass('Password (12–200 chars): ')
                if password != getpass.getpass('Confirm password: '):
                    raise ValueError('Passwords differ; run the launcher again')
                create_admin(str(db_path), username, password)
            with make_server('127.0.0.1', args.port, app) as http:
                print(f'R1 pilot: http://127.0.0.1:{args.port}/ (Ctrl+C to stop)', flush=True)
                try: http.serve_forever()
                except KeyboardInterrupt: pass
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f'Pilot startup failed: {exc}\n')


if __name__ == '__main__':
    main()
