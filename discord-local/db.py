"""Standard-library local database access. All IDs fit SQLite signed int64."""
from pathlib import Path
import json
import sqlite3

ROOT = Path(__file__).resolve().parent
DEFAULT_DB = ROOT / 'data' / 'discord.sqlite3'
EPOCH_MS = 1420070400000
BUCKET_MS = 10 * 24 * 60 * 60 * 1000
BASE_MS = 1735689600000  # 2025-01-01 UTC
YEAR_MS = 365 * 24 * 60 * 60 * 1000
ENTITY_BASE = (BASE_MS - EPOCH_MS) << 22


def connect(path=DEFAULT_DB):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=60)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('PRAGMA synchronous=NORMAL')
    conn.execute('PRAGMA cache_size=-131072')  # 128 MiB, not the entire dataset
    conn.execute('PRAGMA wal_autocheckpoint=4096')
    return conn


def initialize(conn):
    conn.executescript((ROOT / 'schema.sql').read_text(encoding='utf-8'))


def timestamp_ms(message_id):
    return (int(message_id) >> 22) + EPOCH_MS


def bucket_for(message_id):
    return (int(message_id) >> 22) // BUCKET_MS


def entity_id(index):
    return ENTITY_BASE + index + 1


def recent(conn, channel_id, limit=50, before=None):
    if not 1 <= limit <= 1000:
        raise ValueError('limit must be between 1 and 1000')
    # PK allows backward index traversal across nonempty buckets, skipping gaps.
    if before is None:
        rows = conn.execute('''SELECT * FROM messages WHERE channel_id=?
            ORDER BY bucket DESC, message_id DESC LIMIT ?''', (channel_id, limit))
    else:
        rows = conn.execute('''SELECT * FROM messages WHERE channel_id=?
            AND (bucket, message_id) < (?, ?)
            ORDER BY bucket DESC, message_id DESC LIMIT ?''',
            (channel_id, bucket_for(before), int(before), limit))
    return [dict(row) for row in rows]


def insert_message(conn, channel_id, message_id, author_id, content):
    if not isinstance(content, str) or not content:
        raise ValueError('content must be a nonempty string')
    if not 0 < int(message_id) < 2**63:
        raise ValueError('message_id must be a positive signed int64')
    conn.execute('''INSERT INTO messages
        (channel_id,bucket,message_id,author_id,content) VALUES (?,?,?,?,?)''',
        (int(channel_id), bucket_for(message_id), int(message_id), int(author_id), content))


def edit_message(conn, channel_id, message_id, content, edited_at_ms):
    if not isinstance(content, str) or not content:
        raise ValueError('content must be a nonempty string')
    return conn.execute('''UPDATE messages SET content=?, edited_at_ms=?
        WHERE channel_id=? AND bucket=? AND message_id=?''',
        (content, edited_at_ms, channel_id, bucket_for(message_id), message_id)).rowcount


def delete_message(conn, channel_id, message_id):
    return conn.execute('''DELETE FROM messages
        WHERE channel_id=? AND bucket=? AND message_id=?''',
        (channel_id, bucket_for(message_id), message_id)).rowcount


def set_meta(conn, key, value):
    conn.execute('INSERT OR REPLACE INTO metadata(key,value) VALUES (?,?)',
                 (key, json.dumps(value, ensure_ascii=False)))


def get_meta(conn, key, default=None):
    row = conn.execute('SELECT value FROM metadata WHERE key=?', (key,)).fetchone()
    return json.loads(row[0]) if row else default
