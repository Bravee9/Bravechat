"""Deterministic, bounded-memory, resumable generation; no external packages."""
import argparse
import json
import math
from pathlib import Path
import random
import shutil
import time

from db import (DEFAULT_DB, BASE_MS, EPOCH_MS, YEAR_MS, BUCKET_MS, connect,
                initialize, entity_id, get_meta, set_meta)

TEMPLATES = (
    'Hello everyone!', 'Can someone help with this?', 'Thanks, that works.',
    'New update available today.', 'Let us discuss the next release.',
    'Meeting starts in ten minutes.', 'I have a question about the project.',
    'The test completed successfully.', 'Sharing my progress for today.',
    'Good morning, team!', 'Please check the latest changes.',
    'That is an interesting idea.',
)


def tiers(n, fractions):
    bounds = [0]
    for fraction in fractions[:-1]:
        bounds.append(min(n, bounds[-1] + max(1, int(n * fraction))))
    bounds.append(n)
    return [bounds[i + 1] - bounds[i] for i in range(len(fractions))]


def activity_plan(servers, messages):
    sizes = tiers(servers, [.00001, .00099, .099, .8, .1])
    shares = [.10, .30, .45, .15, 0]
    allocated = [int(messages * share) if size else 0 for size, share in zip(sizes, shares)]
    allocated[next(i for i, size in enumerate(sizes) if size)] += messages - sum(allocated)
    result = []
    start = 0
    for name, size, quota in zip(('mega','large','medium','small','inactive'), sizes, allocated):
        if size:
            result.append((start, start + size, name, quota // size, quota % size))
        start += size
    return result


def server_plan(index, servers, plan, seed):
    # Bijection spreads activity tiers over physical server IDs.
    multiplier = 37
    while math.gcd(multiplier, servers) != 1:
        multiplier += 2
    rank = (index * multiplier + seed) % servers
    for lo, hi, name, base, remainder in plan:
        if lo <= rank < hi:
            return name, base + int(rank - lo < remainder)
    raise AssertionError(rank)


def check_disk(path, reserve_gb):
    free = shutil.disk_usage(Path(path).resolve().parent).free
    if free < reserve_gb * 1024**3:
        raise RuntimeError(f'Disk reserve reached: {free / 1024**3:.2f} GiB free. '
                           'Progress is saved. Free space and run the same command to resume.')


def generate(args):
    if min(args.servers, args.accounts, args.messages) < 1:
        raise ValueError('All counts must be positive')
    if args.servers >= 2**22 or args.messages > 1_000_000_000:
        raise ValueError('This offline ID allocation supports <2^22 servers and <=1B messages')
    conn = connect(args.db)
    initialize(conn)
    config = dict(version=1, servers=args.servers, accounts=args.accounts,
                  messages=args.messages, seed=args.seed)
    existing = get_meta(conn, 'config')
    if existing and existing != config:
        raise ValueError('Existing database uses a different config. Choose a new --db path.')
    author_index_exists = bool(conn.execute(
        "SELECT 1 FROM sqlite_master WHERE name='messages_by_author' AND type='index'").fetchone())
    if get_meta(conn, 'state') == 'ready' and (args.skip_author_index or author_index_exists):
        print(json.dumps(dict(state='ready', messages=get_meta(conn, 'messages_done'),
                              note='Already generated; no changes made.')), flush=True)
        conn.close()
        return
    if not existing:
        with conn:
            set_meta(conn, 'config', config)
            set_meta(conn, 'state', 'loading_entities')
    plan = activity_plan(args.servers, args.messages)
    batch = args.batch_size
    start = time.monotonic()

    done = get_meta(conn, 'accounts_done', 0)
    while done < args.accounts:
        check_disk(args.db, args.reserve_gb)
        end = min(done + batch, args.accounts)
        rows = []
        for i in range(done, end):
            rank = (i * 37 + args.seed) % args.accounts
            tier = 'heavy' if rank < max(1, args.accounts // 100) else (
                'regular' if rank < max(2, args.accounts // 10) else 'light')
            rows.append((entity_id(i), f'user_{i+1}', tier))
        with conn:
            conn.executemany('INSERT INTO accounts VALUES (?,?,?)', rows)
            set_meta(conn, 'accounts_done', end)
        done = end

    done = get_meta(conn, 'servers_done', 0)
    while done < args.servers:
        check_disk(args.db, args.reserve_gb)
        end = min(done + batch, args.servers)
        rows = []
        channels = []
        for i in range(done, end):
            tier, count = server_plan(i, args.servers, plan, args.seed)
            rows.append((entity_id(i), f'server_{i+1}', tier, count))
            channels.append((entity_id(i), entity_id(i), 'general'))
        with conn:
            conn.executemany('INSERT INTO servers VALUES (?,?,?,?)', rows)
            conn.executemany('INSERT INTO channels VALUES (?,?,?)', channels)
            set_meta(conn, 'servers_done', end)
        done = end

    # Author tiers: 1% accounts get ~50% messages, 9% get ~30%, 90% get ~20%.
    # A shuffled array makes the selected author tier independent of physical ID.
    from array import array
    account_order = array('I', range(args.accounts))
    random.Random(args.seed).shuffle(account_order)
    heavy_end = max(1, args.accounts // 100)
    regular_end = min(args.accounts, max(heavy_end + 1, args.accounts // 10))
    author_ranges = [(0, heavy_end), (heavy_end, regular_end), (regular_end, args.accounts)]
    author_ranges = [(lo, hi) if hi > lo else (0, args.accounts) for lo, hi in author_ranges]
    # Align account metadata with exactly the same shuffled author cohorts.
    if not get_meta(conn, 'author_tiers_aligned', False):
        with conn:
            conn.execute("UPDATE accounts SET activity_tier='light'")
            for name, lo, hi in [('heavy', 0, heavy_end), ('regular', heavy_end, regular_end)]:
                conn.executemany('UPDATE accounts SET activity_tier=? WHERE account_id=?',
                                 ((name, entity_id(account_order[k])) for k in range(lo, hi)))
            set_meta(conn, 'author_tiers_aligned', True)

    server_index = get_meta(conn, 'message_server', 0)
    offset = get_meta(conn, 'message_offset', 0)
    total = get_meta(conn, 'messages_done', 0)
    initial_total = total
    last_report = time.monotonic()
    pending = []
    with conn:
        set_meta(conn, 'state', 'loading_messages')
    while server_index < args.servers:
        tier, count = server_plan(server_index, args.servers, plan, args.seed)
        rng = random.Random(args.seed + server_index * 1_000_003)
        # Replaying RNG only matters when resuming inside a server.
        for _ in range(offset):
            roll = rng.randrange(10)
            lo, hi = author_ranges[0 if roll < 5 else 1 if roll < 8 else 2]
            rng.randrange(lo, hi)
            rng.randrange(len(TEMPLATES))
        channel = entity_id(server_index)
        while offset < count:
            elapsed = BASE_MS - EPOCH_MS + ((offset + 1) * YEAR_MS // (count + 1))
            # Unique offline Snowflake-shaped ID: per-channel distinct ms,
            # lower 22 bits identify channel. Not a live distributed ID service.
            message_id = (elapsed << 22) | (server_index + 1)
            roll = rng.randrange(10)
            lo, hi = author_ranges[0 if roll < 5 else 1 if roll < 8 else 2]
            author = entity_id(account_order[rng.randrange(lo, hi)])
            content = TEMPLATES[rng.randrange(len(TEMPLATES))]
            pending.append((channel, elapsed // BUCKET_MS, message_id, author, content))
            offset += 1
            if len(pending) >= batch:
                check_disk(args.db, args.reserve_gb)
                with conn:
                    conn.executemany('''INSERT INTO messages
                        (channel_id,bucket,message_id,author_id,content) VALUES (?,?,?,?,?)''', pending)
                    total += len(pending)
                    set_meta(conn, 'messages_done', total)
                    set_meta(conn, 'message_server', server_index)
                    set_meta(conn, 'message_offset', offset)
                pending.clear()
                now = time.monotonic()
                if now - last_report >= 10:
                    print(json.dumps(dict(messages=total, target=args.messages,
                        rows_per_second=round((total-initial_total)/max(1, now-start)),
                        db_gib=round(Path(args.db).stat().st_size/1024**3, 3))), flush=True)
                    last_report = now
        server_index += 1
        offset = 0

    with conn:
        if pending:
            conn.executemany('''INSERT INTO messages
                (channel_id,bucket,message_id,author_id,content) VALUES (?,?,?,?,?)''', pending)
            total += len(pending)
        set_meta(conn, 'messages_done', total)
        set_meta(conn, 'message_server', server_index)
        set_meta(conn, 'message_offset', 0)
        set_meta(conn, 'state', 'building_author_index' if not args.skip_author_index else 'ready')
    conn.execute('PRAGMA wal_checkpoint(TRUNCATE)')
    if not args.skip_author_index:
        # SQLite's temp index sort can need substantial additional disk space.
        if not author_index_exists:
            check_disk(args.db, args.reserve_gb + args.messages * 90 / 1024**3)
        print('Building author index...', flush=True)
        conn.execute('PRAGMA temp_store=FILE')
        conn.execute('CREATE INDEX IF NOT EXISTS messages_by_author '
                     'ON messages(author_id, channel_id, bucket, message_id)')
        conn.execute('PRAGMA optimize')
        with conn:
            set_meta(conn, 'state', 'ready')
    conn.execute('PRAGMA wal_checkpoint(TRUNCATE)')
    print(json.dumps(dict(state=get_meta(conn, 'state'), messages=total,
                         elapsed_seconds=round(time.monotonic()-start, 2))), flush=True)
    conn.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db', type=Path, default=DEFAULT_DB)
    p.add_argument('--servers', type=int, default=1_000_000)
    p.add_argument('--accounts', type=int, default=1_000_000)
    p.add_argument('--messages', type=int, default=100_000_000)
    p.add_argument('--seed', type=int, default=20261213)
    p.add_argument('--batch-size', type=int, default=20_000)
    p.add_argument('--reserve-gb', type=float, default=4)
    p.add_argument('--skip-author-index', action='store_true')
    args = p.parse_args()
    if args.batch_size < 1 or args.reserve_gb < 0:
        p.error('batch-size must be positive and reserve-gb nonnegative')
    generate(args)


if __name__ == '__main__':
    main()
