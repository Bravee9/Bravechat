"""Query, validate and import AI-generated JSONL into the local database."""
import argparse
import json
from pathlib import Path
import time

from db import (DEFAULT_DB, connect, get_meta, recent, insert_message,
                edit_message, delete_message, bucket_for)


def emit(value):
    print(json.dumps(value, ensure_ascii=True, indent=2))


def summary(conn, exact=False):
    result = dict(config=get_meta(conn, 'config'), state=get_meta(conn, 'state'),
                  generated_messages=get_meta(conn, 'messages_done', 0),
                  accounts=conn.execute('SELECT COUNT(*) FROM accounts').fetchone()[0],
                  servers=conn.execute('SELECT COUNT(*) FROM servers').fetchone()[0],
                  channels=conn.execute('SELECT COUNT(*) FROM channels').fetchone()[0])
    result['server_distribution'] = [dict(row) for row in conn.execute('''
        SELECT activity_tier, COUNT(*) AS servers, SUM(planned_messages) AS planned_messages,
            MIN(planned_messages) AS min_messages, MAX(planned_messages) AS max_messages
        FROM servers GROUP BY activity_tier''')]
    result['account_distribution'] = [dict(row) for row in conn.execute('''
        SELECT activity_tier, COUNT(*) AS accounts FROM accounts GROUP BY activity_tier''')]
    result['author_index'] = bool(conn.execute("SELECT 1 FROM sqlite_master WHERE name='messages_by_author'").fetchone())
    if exact:
        result['actual_messages'] = conn.execute('SELECT COUNT(*) FROM messages').fetchone()[0]
    return result


def verify(conn):
    result = summary(conn, exact=False)
    config = result['config']
    assert result['state'] == 'ready', 'Generation is not complete'
    assert result['accounts'] == config['accounts']
    assert result['servers'] == result['channels'] == config['servers']
    # Stream both ordered result sets: validate ALL channel quotas without
    # keeping 1M rows in RAM or issuing 1M individual SQL queries.
    grouped = iter(conn.execute('''SELECT channel_id,COUNT(*) AS n
        FROM messages GROUP BY channel_id ORDER BY channel_id'''))
    current = next(grouped, None)
    actual_total = 0
    nonempty = 0
    distribution = {}
    for channel in conn.execute('''SELECT c.channel_id,s.activity_tier,s.planned_messages
        FROM channels c JOIN servers s ON s.server_id=c.server_id
        ORDER BY c.channel_id'''):
        count = 0
        if current is not None and current['channel_id'] == channel['channel_id']:
            count = current['n']
            nonempty += 1
            current = next(grouped, None)
        assert count == channel['planned_messages'], f'Channel quota mismatch: {channel["channel_id"]}'
        actual_total += count
        tier = channel['activity_tier']
        distribution[tier] = distribution.get(tier, 0) + count
    assert current is None, 'Unexpected message channel'
    result['actual_messages'] = actual_total
    result['actual_messages_by_server_tier'] = distribution
    result['verified_channel_quotas'] = result['channels']
    result['nonempty_channels'] = nonempty
    assert actual_total == config['messages'], 'Exact count differs (possibly after imports/deletes)'
    samples = conn.execute('''SELECT server_id, planned_messages FROM servers
        ORDER BY server_id LIMIT 30''').fetchall()
    samples += conn.execute('''SELECT server_id, planned_messages FROM servers
        ORDER BY planned_messages DESC LIMIT 5''').fetchall()
    for server in samples:
        count = conn.execute('SELECT COUNT(*) FROM messages WHERE channel_id=?',
                             (server['server_id'],)).fetchone()[0]
        assert count == server['planned_messages'], dict(server)
        rows = recent(conn, server['server_id'], 20)
        assert all(row['bucket'] == bucket_for(row['message_id']) for row in rows)
        assert all(rows[i]['message_id'] > rows[i+1]['message_id'] for i in range(len(rows)-1))
    result['verified_sample_channels'] = len(samples)
    result['channel_query_plan'] = [dict(row) for row in conn.execute('''EXPLAIN QUERY PLAN
        SELECT * FROM messages WHERE channel_id=?
        ORDER BY bucket DESC,message_id DESC LIMIT 50''', (samples[0]['server_id'],))]
    if result['author_index']:
        result['actual_author_distribution'] = [dict(row) for row in conn.execute('''
            WITH counts AS (
                SELECT author_id,COUNT(*) AS n FROM messages GROUP BY author_id
            )
            SELECT a.activity_tier,COUNT(*) AS accounts,
                SUM(COALESCE(c.n,0)) AS messages,
                MIN(COALESCE(c.n,0)) AS min_messages_per_account,
                MAX(COALESCE(c.n,0)) AS max_messages_per_account
            FROM accounts a LEFT JOIN counts c ON c.author_id=a.account_id
            GROUP BY a.activity_tier''')]
        assert sum(row['messages'] for row in result['actual_author_distribution']) == actual_total
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db', type=Path, default=DEFAULT_DB)
    sub = p.add_subparsers(dest='command', required=True)
    s = sub.add_parser('status')
    s.add_argument('--exact', action='store_true')
    sub.add_parser('verify')
    s = sub.add_parser('recent')
    s.add_argument('channel_id', type=int)
    s.add_argument('--limit', type=int, default=50)
    s.add_argument('--before', type=int)
    s = sub.add_parser('author')
    s.add_argument('account_id', type=int)
    s.add_argument('--limit', type=int, default=50)
    s = sub.add_parser('import-jsonl')
    s.add_argument('file', type=Path)
    s.add_argument('--update-content', action='store_true',
                   help='Replace content of existing messages, preserving IDs/authors/counts')
    s = sub.add_parser('edit')
    s.add_argument('channel_id', type=int)
    s.add_argument('message_id', type=int)
    s.add_argument('content')
    s = sub.add_parser('delete')
    s.add_argument('channel_id', type=int)
    s.add_argument('message_id', type=int)
    args = p.parse_args()
    if not args.db.exists():
        p.error('Database does not exist; run generate.py first')
    conn = connect(args.db)
    if args.command == 'status':
        emit(summary(conn, args.exact))
    elif args.command == 'verify':
        emit(verify(conn))
    elif args.command == 'recent':
        emit(recent(conn, args.channel_id, args.limit, args.before))
    elif args.command == 'author':
        if not 1 <= args.limit <= 1000:
            p.error('limit must be between 1 and 1000')
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='messages_by_author'").fetchone():
            p.error('Author index not built. See README for building it.')
        # Index filters by author; sorting the author's result set is still needed.
        emit([dict(row) for row in conn.execute('''SELECT * FROM messages
            WHERE author_id=? ORDER BY message_id DESC LIMIT ?''', (args.account_id, args.limit))])
    elif args.command == 'import-jsonl':
        count = 0
        # File-atomic: an invalid line rolls back this whole import.
        with conn, args.file.open(encoding='utf-8-sig') as source:
            for line_no, line in enumerate(source, 1):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                    if args.update_content:
                        changed = edit_message(conn, int(row['channel_id']), int(row['message_id']),
                                               row['content'], time.time_ns()//1_000_000)
                        if changed != 1:
                            raise ValueError('Message does not exist; no implicit insert')
                    else:
                        insert_message(conn, row['channel_id'], row['message_id'], row['author_id'], row['content'])
                except Exception as exc:
                    raise ValueError(f'Line {line_no}: {exc}') from exc
                count += 1
        emit(dict(updated=count) if args.update_content else dict(imported=count))
    elif args.command == 'edit':
        with conn:
            changed = edit_message(conn, args.channel_id, args.message_id, args.content, time.time_ns()//1_000_000)
        emit(dict(updated=changed))
    elif args.command == 'delete':
        with conn:
            changed = delete_message(conn, args.channel_id, args.message_id)
        emit(dict(deleted=changed))
    conn.close()


if __name__ == '__main__':
    main()
