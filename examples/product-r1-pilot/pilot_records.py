"""R1 opt-in example domain. Uses SQLite, not browser mocks or Foundation internals."""
from __future__ import annotations
import re
import sqlite3
import uuid
from urllib.parse import parse_qs

SPECS = {
    'devices': ('pilot_devices', ('code', 'name', 'owner'), ('启用', '停用')),
    'tasks': ('pilot_tasks', ('deviceCode', 'name', 'owner'), ('进行中', '已完成')),
}
ROUTE = re.compile(r'^/pilot/(devices|tasks)(?:/([a-f0-9]{32}))?$')

class PilotError(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def initialize(db):
    # Explicit example-only schema in the same disposable application database.
    db.execute('''CREATE TABLE IF NOT EXISTS pilot_devices (
        id TEXT PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
        owner TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('启用','停用')),
        revision INTEGER NOT NULL DEFAULT 1 CHECK(revision > 0))''')
    db.execute('''CREATE TABLE IF NOT EXISTS pilot_tasks (
        id TEXT PRIMARY KEY, deviceCode TEXT NOT NULL REFERENCES pilot_devices(code) ON DELETE RESTRICT,
        name TEXT NOT NULL, owner TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('进行中','已完成')),
        revision INTEGER NOT NULL DEFAULT 1 CHECK(revision > 0))''')


def item(row):
    record = dict(row)
    record['etag'] = '"rev-%d"' % record.pop('revision')
    return record


def validate_new(resource, body):
    _, fields, _ = SPECS[resource]
    if not isinstance(body, dict) or set(body) != set(fields):
        raise PilotError(422, 'Required fields: ' + ', '.join(fields))
    result = {}
    for key in fields:
        val = body[key]
        if not isinstance(val, str) or not val.strip() or len(val) > 100:
            raise PilotError(422, 'Invalid field: ' + key)
        result[key] = val.strip()
    code_field = 'code' if resource == 'devices' else 'deviceCode'
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,40}', result[code_field]):
        raise PilotError(422, '设备编号须为 1–40 位英文、数字、下划线或短横线')
    return result


def query_records(db, resource, query):
    table, fields, statuses = SPECS[resource]
    args = parse_qs(query, keep_blank_values=True)
    def param(key, default=''):
        values = args.get(key, [default])
        if len(values) != 1:
            raise PilotError(400, 'Duplicate query parameter')
        return values[0]
    try:
        page, size = int(param('page', '1')), int(param('pageSize', '10'))
    except ValueError as exc:
        raise PilotError(400, 'Invalid pagination') from exc
    if not 1 <= page <= 1000000 or not 1 <= size <= 50:
        raise PilotError(400, 'Invalid pagination')
    sort, order = param('sort', 'name') or 'name', param('order', 'asc') or 'asc'
    if sort not in (*fields, 'status', 'id') or order not in ('asc', 'desc'):
        raise PilotError(400, 'Invalid sorting')
    clauses, values = [], []
    search = param('search')
    if len(search) > 120:
        raise PilotError(400, 'Search too long')
    if search:
        clauses.append('(' + ' OR '.join('instr(lower(' + field + '), lower(?)) > 0' for field in fields) + ')')
        values.extend([search] * len(fields))
    filter_field, filter_value = param('filterField'), param('filter')
    if filter_field not in ('', 'status') or (filter_value and filter_value not in statuses):
        raise PilotError(400, 'Invalid filter')
    if filter_value:
        clauses.append('status=?'); values.append(filter_value)
    where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
    count = db.execute(f'SELECT COUNT(*) FROM {table}{where}', values).fetchone()[0]
    records = db.execute(f'SELECT * FROM {table}{where} ORDER BY {sort} {order.upper()}, id ASC LIMIT ? OFFSET ?', (*values, size, (page-1)*size))
    return {'data': {'items': [item(row) for row in records], 'total': count}}, 200


def operate(db, resource, rid, method, *, query='', body=None, if_match='', can_write=False, audit=None):
    """Called inside the existing authenticated server transaction. No commits here."""
    table, fields, statuses = SPECS[resource]
    if method == 'GET':
        if rid is None:
            return query_records(db, resource, query)
        row = db.execute(f'SELECT * FROM {table} WHERE id=?', (rid,)).fetchone()
        if not row: raise PilotError(404, 'Record not found')
        data = item(row)
        return {'data': {'item': data, **data}}, 200
    if method not in ('POST', 'PATCH', 'DELETE'):
        raise PilotError(405, 'Method not allowed')
    if not can_write:
        raise PilotError(403, 'Administrator write permission required')
    if audit is None:
        raise PilotError(500, 'Audit sink required')
    if method == 'POST' and rid is None:
        data = validate_new(resource, body)
        rid = uuid.uuid4().hex
        try:
            db.execute(f'INSERT INTO {table}(id,{",".join(fields)},status) VALUES ({",".join("?" for _ in range(len(fields)+2))})', (rid, *(data[f] for f in fields), statuses[0]))
        except sqlite3.IntegrityError as exc:
            raise PilotError(409, 'Duplicate device code or unknown device') from exc
        audit('create', resource + '/' + rid)
        return {'data': {'id': rid}}, 201
    if method == 'POST' or rid is None:
        raise PilotError(405, 'Method not allowed')
    if not if_match:
        raise PilotError(428, 'Strong If-Match required')
    match = re.fullmatch(r'"rev-([1-9][0-9]{0,14})"', if_match)
    if not match:
        raise PilotError(412, 'Invalid version')
    revision = int(match.group(1))
    try:
        if method == 'PATCH':
            if not isinstance(body, dict) or set(body) != {'status'} or body['status'] not in statuses:
                raise PilotError(422, 'Only a supported status change is allowed')
            cur = db.execute(f'UPDATE {table} SET status=?, revision=revision+1 WHERE id=? AND revision=?', (body['status'], rid, revision))
        else:
            cur = db.execute(f'DELETE FROM {table} WHERE id=? AND revision=?', (rid, revision))
    except sqlite3.IntegrityError as exc:
        raise PilotError(409, 'Device is referenced by an existing task') from exc
    if cur.rowcount != 1:
        exists = db.execute(f'SELECT 1 FROM {table} WHERE id=?', (rid,)).fetchone()
        raise PilotError(412 if exists else 404, 'Record changed or missing; refresh')
    audit('status' if method == 'PATCH' else 'delete', resource + '/' + rid)
    return {'data': {'ok': True, 'id': rid}}, 200
