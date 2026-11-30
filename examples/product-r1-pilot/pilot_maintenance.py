"""Pilot-only database maintenance; never restore a generic management backup."""
from __future__ import annotations
import argparse
import contextlib
import sqlite3
import tempfile
from pathlib import Path
from maintenance import restore, snapshot, verify


def verify_pilot(path: Path) -> None:
    if not path.is_file():
        raise FileNotFoundError('Pilot database or backup does not exist')
    with contextlib.closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        verify(db)
        for table, expected in (
            ('pilot_devices', {'id', 'code', 'name', 'owner', 'status', 'revision'}),
            ('pilot_tasks', {'id', 'deviceCode', 'name', 'owner', 'status', 'revision'}),
        ):
            columns = {row[1] for row in db.execute(f'PRAGMA table_info({table})')}
            if columns != expected:
                raise ValueError('Not a compatible R1 pilot database: ' + table)
        references = {(row[2], row[3], row[4], row[6]) for row in db.execute('PRAGMA foreign_key_list(pilot_tasks)')}
        if ('pilot_devices', 'deviceCode', 'code', 'RESTRICT') not in references:
            raise ValueError('Pilot backup lacks the required device/task relationship')
        if db.execute('PRAGMA foreign_key_check').fetchone() is not None:
            raise ValueError('Pilot database has broken foreign-key relationships')


def backup_pilot(db: Path, destination: Path) -> Path:
    verify_pilot(db)
    result = snapshot(db, destination)
    verify_pilot(result)
    return result


def restore_pilot(db: Path, source: Path, *, confirmed: bool = False) -> Path:
    if not confirmed:
        raise ValueError('Restore requires explicit --yes-restore confirmation')
    if db.resolve() == source.resolve():
        raise ValueError('Source and destination must be different')
    verify_pilot(db)
    # Take a private SQLite snapshot of the source before validating/restoring it.
    # Do not pass the caller-controlled backup directly to the generic restore.
    verify_pilot(source)
    with tempfile.TemporaryDirectory(prefix='ff-pilot-restore-') as directory:
        stable = Path(directory) / 'verified.sqlite3'
        snapshot(source, stable)
        verify_pilot(stable)
        checkpoint = restore(stable, db, confirmed=True)
    return checkpoint


def main():
    parser = argparse.ArgumentParser(description='R1 pilot online backup / offline restore')
    parser.add_argument('action', choices=['backup', 'restore'])
    parser.add_argument('--file', type=Path, required=True)
    parser.add_argument('--yes-restore', action='store_true')
    args = parser.parse_args()
    db = Path(__file__).resolve().parent / 'instance' / 'pilot-r1.sqlite3'
    try:
        if args.action == 'backup':
            print('Backup:', backup_pilot(db, args.file.resolve()))
        else:
            print('Restored. Previous database:', restore_pilot(db, args.file.resolve(), confirmed=args.yes_restore))
            print('Restart and sign in again; previous sessions are invalidated.')
    except (ValueError, OSError, RuntimeError, sqlite3.Error) as exc:
        parser.exit(1, f'Pilot maintenance failed: {exc}\n')


if __name__ == '__main__':
    main()
