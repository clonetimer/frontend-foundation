"""Install the opt-in pilot files into a *fresh extracted Studio export* only."""
from __future__ import annotations
import argparse
import json
from pathlib import Path

SYSTEM_PAGES = {'system-users', 'system-roles', 'system-menus', 'system-operation-logs',
                'system-login-logs', 'system-dictionaries', 'system-parameters'}
PILOT_PAGES = {'pilot-devices', 'pilot-tasks'}


def prepare(root: Path) -> int:
    root = root.resolve(strict=True)
    for name in ('package.json', 'atlas.studio.json', 'StudioApp.tsx', 'management/db.py',
                 'management/server.py', 'management/maintenance.py', 'management/page-permissions.json'):
        if not (root / name).is_file():
            raise ValueError('Missing exported file: ' + name)
    doc = json.loads((root / 'atlas.studio.json').read_text(encoding='utf8'))
    if doc.get('format') != 'pattern-atlas-studio' or doc.get('version') != 1:
        raise ValueError('Expected Studio v1 project')
    pages = {p['id'] for p in doc['blueprint']['pages']}
    if not PILOT_PAGES | SYSTEM_PAGES <= pages:
        raise ValueError('Add the seven system management pages in Studio and export again')
    for pid in PILOT_PAGES | SYSTEM_PAGES:
        if not (root / 'pages' / (pid + '.tsx')).is_file():
            raise ValueError('Missing generated page: ' + pid)
    source = Path(__file__).resolve().parent
    targets = {root / 'management' / name: (source / name).read_bytes()
               for name in ('pilot_server.py', 'pilot_records.py', 'pilot_maintenance.py')}
    targets[root / 'start-pilot.bat'] = (b'@echo off\r\ncd /d "%~dp0"\r\nwhere python >nul 2>nul\r\n'
        b'if errorlevel 1 (\r\n  echo Python 3.11+ is required.\r\n  pause\r\n  exit /b 1\r\n)\r\n'
        b'if exist dist\\index.html (\r\n  python management\\pilot_server.py\r\n) else (\r\n  python management\\pilot_server.py --build\r\n)\r\nset RC=%ERRORLEVEL%\r\nif not %RC%==0 pause\r\nexit /b %RC%\r\n')
    targets[root / 'start-pilot.sh'] = b'#!/usr/bin/env sh\nset -eu\ncd "$(dirname "$0")"\nif [ -f dist/index.html ]; then\n  exec python3 management/pilot_server.py\nfi\nexec python3 management/pilot_server.py --build\n'
    # Preflight all conflicts before writing. Never overwrite generic export code or a local edit.
    for path, content in targets.items():
        if not path.parent.resolve().is_relative_to(root) or path.is_symlink():
            raise ValueError('Unsafe target: ' + str(path))
        if path.exists() and (not path.is_file() or path.read_bytes() != content):
            raise ValueError('Refusing to overwrite existing file: ' + str(path))
    count = 0
    for path, content in targets.items():
        if not path.exists():
            with path.open('xb') as handle:
                handle.write(content)
            count += 1
    return count


def main():
    parser = argparse.ArgumentParser(description='Prepare the R1 pilot on a newly extracted Studio project')
    parser.add_argument('export_directory', type=Path)
    args = parser.parse_args()
    try:
        count = prepare(args.export_directory)
        print(f'Pilot prepared: {count} new files. Use start-pilot.bat / sh start-pilot.sh, not the generic GUI launcher.')
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.exit(1, f'Pilot preparation failed: {exc}\n')


if __name__ == '__main__':
    main()
