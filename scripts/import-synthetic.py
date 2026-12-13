"""Import the Discord SQLite lab into Bravechat's unchanged PostgreSQL contracts.

Only isolated localhost bravechat_lab* databases are accepted. All constraints
remain enabled. Checkpoints and imported batches share a transaction.
"""
import argparse
from datetime import datetime, timedelta
import hashlib
import json
import math
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import subprocess
import sys
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '.local/python-deps'))
try:
    import psycopg
    from psycopg.types.json import Jsonb
except ImportError:
    raise SystemExit('Install: python -m pip install --target .local/python-deps -r scripts/requirements-lab.txt')

SOURCE = ROOT / 'discord-local/data/discord.sqlite3'
# Existing desktop workspace keeps the already-generated 10 GiB file next to
# this checkout. Fresh clones generate their data inside discord-local/.
LEGACY_SOURCE = ROOT.parent / 'discord-local/data/discord.sqlite3'
if not SOURCE.exists() and LEGACY_SOURCE.exists():
    SOURCE = LEGACY_SOURCE
EPOCH = datetime(2015, 1, 1)
TABLES = ['users', 'servers', 'channels', 'channel_categories', 'roles',
          'messages', 'server_members', 'member_roles']


def configuration():
    values = {}
    config = ROOT / '.env.lab'
    if config.exists():
        for line in config.read_text(encoding='utf-8').splitlines():
            if line.strip() and not line.lstrip().startswith('#') and '=' in line:
                key, value = line.split('=', 1)
                values[key] = value.strip().strip('"').strip("'")
    values.update(os.environ)
    url = values.get('DATABASE_URL', '')
    parsed = urlparse(url)
    if (values.get('NODE_ENV') == 'production' or parsed.hostname not in ('localhost', '127.0.0.1')
            or not parsed.path.startswith('/bravechat_lab')):
        raise ValueError('Refusing target: use an isolated localhost bravechat_lab* database.')
    return values, url


def source_db(path):
    source = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)
    source.row_factory = sqlite3.Row
    state = source.execute("SELECT value FROM metadata WHERE key='state'").fetchone()
    if not state or json.loads(state[0]) != 'ready':
        raise ValueError('Source SQLite generation must be complete.')
    return source


def dt(message_id):
    return EPOCH + timedelta(milliseconds=int(message_id) >> 22)


def member_id(server_id, user_id):
    return 'lb' + hashlib.blake2b(f'{server_id}:{user_id}'.encode(), digest_size=12).hexdigest()


def role_id(server_id, role):
    return f'lr{server_id}_{role["position"]}'


def blueprint(env):
    result = subprocess.run(['node', 'scripts/export-lab-roles.mjs'], cwd=ROOT,
                            env=env, capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def initialize(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS lab_import_runs (
        id text PRIMARY KEY, config jsonb NOT NULL, last_server bigint NOT NULL DEFAULT 0,
        last_bucket integer NOT NULL DEFAULT -1, last_message bigint NOT NULL DEFAULT 0,
        channel_processed integer NOT NULL DEFAULT 0, processed_messages bigint NOT NULL DEFAULT 0,
        completed_servers bigint NOT NULL DEFAULT 0, state text NOT NULL DEFAULT 'loading',
        updated_at timestamptz NOT NULL DEFAULT now())''')
    conn.execute('''CREATE TEMP TABLE lab_users (
        id text, username text, email text, password_hash text, display_name text)''')
    conn.execute('''CREATE TEMP TABLE lab_messages (
        id text,channel_id text,author_id text,content text,created_at timestamp(3),edited_at timestamp(3))''')
    conn.execute('''CREATE TEMP TABLE lab_members (id text,user_id text,server_id text,role_id text)''')


def copy_rows(conn, table, columns, rows):
    # Identifiers come exclusively from constants in this file.
    with conn.cursor().copy(f'COPY {table} ({columns}) FROM STDIN') as copy:
        for row in rows:
            copy.write_row(row)


def ensure_users(conn, source, ids, password_hash):
    unique = sorted({int(value) for value in ids})
    rows = []
    for offset in range(0, len(unique), 1000):
        group = unique[offset:offset+1000]
        placeholders = ','.join('?' for _ in group)
        for row in source.execute(f'SELECT account_id,username FROM accounts WHERE account_id IN ({placeholders})', group):
            user_id = str(row['account_id'])
            username = 'sim_' + row['username']
            rows.append((user_id, username, f'sim_{user_id}@example.invalid', password_hash, username))
    if len(rows) != len(unique):
        raise ValueError('A message references an account missing from source.')
    conn.execute('TRUNCATE lab_users')
    copy_rows(conn, 'lab_users', 'id,username,email,password_hash,display_name', rows)
    conn.execute('''INSERT INTO users (id,username,email,password_hash,display_name,is_bot,updated_at)
        SELECT id,username,email,password_hash,display_name,true,now() FROM lab_users
        ON CONFLICT (id) DO NOTHING''')


def prepare_server(conn, source, row, roles, password_hash):
    sid = str(row['server_id'])
    channel = source.execute('SELECT * FROM channels WHERE server_id=? ORDER BY channel_id LIMIT 1',
                             (row['server_id'],)).fetchone()
    if channel is None:
        raise ValueError('Source server has no channel')
    author = source.execute('SELECT author_id FROM messages WHERE channel_id=? LIMIT 1',
                            (channel['channel_id'],)).fetchone()
    owner = author[0] if author else source.execute('SELECT account_id FROM accounts LIMIT 1').fetchone()[0]
    ensure_users(conn, source, [owner], password_hash)
    conn.execute('''INSERT INTO servers (id,name,description,owner_id,updated_at)
        VALUES (%s,%s,%s,%s,now()) ON CONFLICT (id) DO NOTHING''',
        (sid, row['name'], 'Synthetic lab: ' + row['activity_tier'], str(owner)))
    category = 'lc' + sid
    conn.execute('''INSERT INTO channel_categories (id,server_id,name) VALUES (%s,%s,'KÊNH CHAT')
        ON CONFLICT (id) DO NOTHING''', (category, sid))
    conn.execute('''INSERT INTO channels (id,server_id,category_id,name,updated_at)
        VALUES (%s,%s,%s,%s,now()) ON CONFLICT (id) DO NOTHING''',
        (str(channel['channel_id']), sid, category, channel['name']))
    for role in roles:
        conn.execute('''INSERT INTO roles (id,server_id,name,color,position,permissions,is_managed)
            VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING''',
            (role_id(sid, role), sid, role['name'], role['color'], role['position'],
             int(role['permissions']), role['isManaged']))
    mid = member_id(sid, owner)
    conn.execute('''INSERT INTO server_members (id,user_id,server_id,is_owner)
        VALUES (%s,%s,%s,true) ON CONFLICT (user_id,server_id) DO NOTHING''', (mid, str(owner), sid))
    owner_role = next(role for role in roles if role['name'] == 'Owner')
    conn.execute('''INSERT INTO member_roles (member_id,role_id) VALUES (%s,%s)
        ON CONFLICT DO NOTHING''', (mid, role_id(sid, owner_role)))
    return channel


def import_batch(conn, source, sid, rows, roles, password_hash):
    ensure_users(conn, source, [row['author_id'] for row in rows], password_hash)
    conn.execute('TRUNCATE lab_messages,lab_members')
    member_role = next(role for role in roles if role['name'] == 'Member')
    authors = sorted({row['author_id'] for row in rows})
    copy_rows(conn, 'lab_members', 'id,user_id,server_id,role_id',
              ((member_id(sid, author), str(author), sid, role_id(sid, member_role)) for author in authors))
    conn.execute('''INSERT INTO server_members (id,user_id,server_id)
        SELECT id,user_id,server_id FROM lab_members ON CONFLICT (user_id,server_id) DO NOTHING''')
    # Owners keep the Owner role; all other authors get the existing Member template.
    conn.execute('''INSERT INTO member_roles (member_id,role_id)
        SELECT m.id,m.role_id FROM lab_members m JOIN server_members sm ON sm.id=m.id
        WHERE sm.is_owner=false ON CONFLICT DO NOTHING''')
    copy_rows(conn, 'lab_messages', 'id,channel_id,author_id,content,created_at,edited_at',
              ((str(row['message_id']), str(row['channel_id']), str(row['author_id']), row['content'],
                dt(row['message_id']), datetime(1970, 1, 1) + timedelta(milliseconds=row['edited_at_ms'])
                if row['edited_at_ms'] is not None else None) for row in rows))
    conn.execute('''INSERT INTO messages (id,channel_id,author_id,content,created_at,updated_at,is_edited,edited_at)
        SELECT id,channel_id,author_id,content,created_at,COALESCE(edited_at,created_at),edited_at IS NOT NULL,edited_at
        FROM lab_messages ON CONFLICT (id) DO NOTHING''')
    conn.execute('''UPDATE channels SET last_message_id=(SELECT id FROM messages
        WHERE channel_id=%s ORDER BY created_at DESC,id DESC LIMIT 1) WHERE id=%s''',
        (str(rows[-1]['channel_id']), str(rows[-1]['channel_id'])))


def selected_servers(source, full, per_tier):
    if full:
        yield from source.execute('SELECT * FROM servers ORDER BY server_id')
    else:
        selected = []
        for tier in ('mega', 'large', 'medium', 'small', 'inactive'):
            selected.extend(source.execute('SELECT * FROM servers WHERE activity_tier=? ORDER BY server_id LIMIT ?',
                                            (tier, per_tier)).fetchall())
        yield from sorted(selected, key=lambda row: row['server_id'])


def expected_members(source, config):
    n = config['accounts']
    heavy = max(1, n // 100)
    regular = max(0, min(n, max(heavy+1, n//10))-heavy)
    light = n-heavy-regular
    cohorts = [(heavy, .5), (regular, .3), (light, .2)]
    expected = 0
    for messages, servers in source.execute('SELECT planned_messages,COUNT(*) FROM servers GROUP BY planned_messages'):
        unique = sum(size * (-math.expm1(messages * math.log1p(-prob/size)))
                     for size, prob in cohorts if size)
        expected += max(1, unique) * servers
    return math.ceil(expected)


def statistics(conn):
    result = {}
    for table in TABLES:
        count = conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
        size = conn.execute('SELECT pg_total_relation_size(%s)', (table,)).fetchone()[0]
        result[table] = dict(rows=count, bytes=size, bytes_per_row=round(size/max(1,count), 2))
    return result


def plan(conn, source):
    config = json.loads(source.execute("SELECT value FROM metadata WHERE key='config'").fetchone()[0])
    stats = statistics(conn)
    members = expected_members(source, config)
    counts = dict(users=config['accounts'], servers=config['servers'], channels=config['servers'],
                  channel_categories=config['servers'], roles=4*config['servers'], messages=config['messages'],
                  server_members=members, member_roles=members)
    # Actual sample sizes when available; conservative defaults before a sample exists.
    defaults = dict(users=600,servers=400,channels=500,channel_categories=240,roles=300,
                    messages=350,server_members=400,member_roles=200)
    per_row = {table: stats[table]['bytes_per_row'] if stats[table]['rows'] >= 100
               else defaults[table] for table in TABLES}
    projected = sum(counts[table]*per_row[table] for table in TABLES)
    required = projected*1.25 + 4*1024**3
    directory = Path(conn.execute('SHOW data_directory').fetchone()[0])
    free = shutil.disk_usage(directory).free
    return dict(source_config=config, expected_distinct_memberships=members,
        measured_sample=stats, projected_final_gib=round(projected/1024**3,2),
        required_free_gib_with_headroom=round(required/1024**3,2), free_gib=round(free/1024**3,2),
        full_import_fits=free>=required,
        note='Estimate from source author probabilities and measured PostgreSQL row/index sizes; not a capacity proof.')


def run_import(conn, source, args, env):
    if args.full:
        capacity = plan(conn, source)
        (args.report_dir / 'full-import-plan.json').write_text(json.dumps(capacity, indent=2), encoding='utf-8')
        if not capacity['full_import_fits']:
            print(json.dumps(capacity, indent=2), flush=True)
            raise RuntimeError('Insufficient free disk budget for full import. Original SQLite is unchanged.')
    roles = blueprint(env)
    source_config = json.loads(source.execute("SELECT value FROM metadata WHERE key='config'").fetchone()[0])
    config = dict(source_config=source_config, profile='full' if args.full else 'preview',
                  per_tier=args.per_tier, per_channel=None if args.full else args.per_channel)
    run_id = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()[:24]
    conn.execute('SELECT pg_advisory_lock(hashtext(%s))', ('bravechat-lab-import',))
    initialize(conn)
    existing = conn.execute('SELECT DISTINCT config->\'source_config\' FROM lab_import_runs').fetchall()
    if any(row[0] != source_config for row in existing):
        raise ValueError('Target contains another source configuration. Use a separate lab database.')
    conn.execute('INSERT INTO lab_import_runs(id,config) VALUES (%s,%s) ON CONFLICT DO NOTHING',
                 (run_id, Jsonb(config)))
    progress = conn.execute('''SELECT last_server,last_bucket,last_message,channel_processed,
        processed_messages,state FROM lab_import_runs WHERE id=%s''', (run_id,)).fetchone()
    if progress[5] == 'ready':
        print(json.dumps(dict(run_id=run_id,state='ready',processed_messages=progress[4])), flush=True)
        return
    # Unknown, discarded secret: imported bot accounts have no shared login password.
    hash_process = subprocess.run(['node', '-e',
        "const r=require('node:module').createRequire(process.cwd()+'/apps/api/package.json');"
        "r('bcryptjs').hash(require('node:crypto').randomBytes(48).toString('hex'),12).then(console.log)"],
        cwd=ROOT, capture_output=True, text=True, check=True)
    password_hash = hash_process.stdout.strip()
    processed = progress[4]
    # Full mode also includes accounts that never authored a message.
    if args.full:
        cursor = source.execute('SELECT account_id FROM accounts ORDER BY account_id')
        while group := cursor.fetchmany(args.batch_size):
            with conn.transaction():
                ensure_users(conn, source, [row[0] for row in group], password_hash)
    for server in selected_servers(source, args.full, args.per_tier):
        sid_int = server['server_id']
        if sid_int < progress[0]:
            continue
        if sid_int == progress[0] and progress[1] == -2:
            continue
        with conn.transaction():
            channel = prepare_server(conn, source, server, roles, password_hash)
        bucket, last_id, in_channel = (-1, 0, 0)
        if sid_int == progress[0]:
            bucket, last_id, in_channel = progress[1:4]
        while True:
            if shutil.disk_usage(ROOT / '.local').free < args.reserve_gib*1024**3:
                raise RuntimeError('Disk reserve reached. Re-run the same command to resume.')
            size = args.batch_size if args.full else min(args.batch_size, args.per_channel-in_channel)
            if size <= 0:
                break
            rows = source.execute('''SELECT * FROM messages WHERE channel_id=?
                AND (bucket,message_id)>(?,?) ORDER BY bucket,message_id LIMIT ?''',
                (channel['channel_id'], bucket, last_id, size)).fetchall()
            if not rows:
                break
            with conn.transaction():
                import_batch(conn, source, str(sid_int), rows, roles, password_hash)
                bucket, last_id = rows[-1]['bucket'], rows[-1]['message_id']
                processed += len(rows)
                in_channel += len(rows)
                conn.execute('''UPDATE lab_import_runs SET last_server=%s,last_bucket=%s,last_message=%s,
                    channel_processed=%s,processed_messages=%s,updated_at=now() WHERE id=%s''',
                    (sid_int,bucket,last_id,in_channel,processed,run_id))
            print(json.dumps(dict(run_id=run_id,processed_messages=processed,server_id=str(sid_int))), flush=True)
        with conn.transaction():
            conn.execute('''UPDATE lab_import_runs SET last_server=%s,last_bucket=-2,last_message=0,
                channel_processed=0,completed_servers=completed_servers+1,updated_at=now() WHERE id=%s''',
                (sid_int,run_id))
    with conn.transaction():
        conn.execute("UPDATE lab_import_runs SET state='ready',updated_at=now() WHERE id=%s", (run_id,))
    # Planner statistics only; never disable constraints or triggers.
    for table in TABLES:
        conn.execute(f'ANALYZE {table}')
    report = dict(run_id=run_id,config=config,state='ready',processed_messages=processed,statistics=statistics(conn))
    (args.report_dir / 'import-report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['plan','import','status'])
    parser.add_argument('--source', type=Path, default=SOURCE)
    parser.add_argument('--full', action='store_true')
    parser.add_argument('--per-tier', type=int, default=3)
    parser.add_argument('--per-channel', type=int, default=10_000)
    parser.add_argument('--batch-size', type=int, default=10_000)
    parser.add_argument('--reserve-gib', type=float, default=4)
    parser.add_argument('--report-dir', type=Path, default=ROOT / '.local')
    args = parser.parse_args()
    if min(args.per_tier,args.per_channel,args.batch_size) < 1 or args.reserve_gib < 4:
        parser.error('Counts must be positive and reserve must be at least 4 GiB.')
    env, url = configuration()
    args.report_dir.mkdir(parents=True, exist_ok=True)
    print('Opening source and PostgreSQL connection...', flush=True)
    with source_db(args.source) as source, psycopg.connect(url, autocommit=True, connect_timeout=5) as conn:
        if args.command == 'plan':
            report = plan(conn, source)
            (args.report_dir / 'full-import-plan.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
            print(json.dumps(report, indent=2))
        elif args.command == 'status':
            print(json.dumps(statistics(conn), indent=2))
        else:
            run_import(conn, source, args, env)


if __name__ == '__main__':
    main()
