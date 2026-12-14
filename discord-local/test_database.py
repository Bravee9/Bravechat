import argparse
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import generate
from db import (connect, recent, insert_message, edit_message, delete_message,
                bucket_for, entity_id)
from manage import verify


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'test.sqlite3'

    def args(self, path=None):
        return argparse.Namespace(db=path or self.path, servers=100, accounts=200,
            messages=10_000, seed=20261213, batch_size=311, reserve_gb=0,
            skip_author_index=False)

    def run_generator(self, args):
        with redirect_stdout(io.StringIO()):
            generate.generate(args)

    def test_counts_relations_pagination_crud(self):
        self.run_generator(self.args())
        conn = connect(self.path)
        self.addCleanup(conn.close)
        report = verify(conn)
        self.assertEqual(report['actual_messages'], 10000)
        self.assertEqual(conn.execute('SELECT COUNT(DISTINCT message_id) FROM messages').fetchone()[0], 10000)
        self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])
        self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        channel = conn.execute('SELECT channel_id FROM messages GROUP BY channel_id ORDER BY COUNT(*) DESC LIMIT 1').fetchone()[0]
        all_rows = recent(conn, channel, 1000)
        page = recent(conn, channel, 10)
        page2 = recent(conn, channel, 10, page[-1]['message_id'])
        self.assertEqual(page + page2, all_rows[:20])
        row = page[0]
        with conn:
            self.assertEqual(edit_message(conn, channel, row['message_id'], 'AI generated content', 123), 1)
        self.assertEqual(recent(conn, channel, 1)[0]['content'], 'AI generated content')
        with conn:
            self.assertEqual(delete_message(conn, channel, row['message_id']), 1)
            self.assertEqual(edit_message(conn, channel, row['message_id'], 'no resurrection', 124), 0)
            insert_message(conn, channel, row['message_id'], row['author_id'], 'restored explicitly')
        self.assertEqual(bucket_for(row['message_id']), row['bucket'])
        with self.assertRaises(sqlite3.IntegrityError), conn:
            insert_message(conn, 1, row['message_id'] + 1, entity_id(0), 'invalid channel')

    def test_same_seed_reproduces_all_tables_across_batch_sizes(self):
        self.run_generator(self.args())
        second = Path(self.temp.name) / 'second.sqlite3'
        args = self.args(second)
        args.batch_size = 997
        self.run_generator(args)
        a, b = connect(self.path), connect(second)
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        for table in ['metadata','accounts','servers','channels','messages']:
            with self.subTest(table=table):
                columns = a.execute('PRAGMA table_info('+table+')').fetchall()
                keys = [row[1] for row in sorted(columns,key=lambda row:row[5]) if row[5]]
                query = 'SELECT * FROM '+table+' ORDER BY '+','.join(keys)
                self.assertEqual([tuple(row) for row in a.execute(query)],
                                 [tuple(row) for row in b.execute(query)])
        query = "SELECT type,name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name"
        self.assertEqual([tuple(row) for row in a.execute(query)],
                         [tuple(row) for row in b.execute(query)])

    def test_resume_after_interruption_is_identical(self):
        calls = 0
        original_connect = generate.connect
        opened = []
        def track_connect(path):
            conn = original_connect(path)
            opened.append(conn)
            return conn
        def fail_after_commits(path, reserve):
            nonlocal calls
            calls += 1
            if calls == 7:
                raise RuntimeError('simulated interruption')
        with patch.object(generate, 'check_disk', fail_after_commits), patch.object(generate, 'connect', track_connect):
            with self.assertRaisesRegex(RuntimeError, 'simulated interruption'):
                self.run_generator(self.args())
        for conn in opened:
            conn.close()
        self.run_generator(self.args())
        reference = Path(self.temp.name) / 'reference.sqlite3'
        self.run_generator(self.args(reference))
        a, b = connect(self.path), connect(reference)
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        self.assertEqual([tuple(row) for row in a.execute('SELECT * FROM messages ORDER BY channel_id,bucket,message_id')],
                         [tuple(row) for row in b.execute('SELECT * FROM messages ORDER BY channel_id,bucket,message_id')])
        self.run_generator(self.args())  # Re-running completed job must not duplicate rows.
        self.assertEqual(a.execute('SELECT COUNT(*) FROM messages').fetchone()[0], 10000)

    def test_jsonl_string_ids_and_atomic_rollback(self):
        self.run_generator(self.args())
        conn = connect(self.path)
        channel = conn.execute('SELECT channel_id FROM channels LIMIT 1').fetchone()[0]
        message_id = (200000000000 << 22) + 123
        row = dict(channel_id=str(channel), message_id=str(message_id),
                   author_id=str(entity_id(0)), content='AI content: Vietnamese tiếng Việt')
        source = Path(self.temp.name) / 'ai.jsonl'
        source.write_text(json.dumps(row, ensure_ascii=False)+'\n', encoding='utf-8')
        cli = Path(__file__).parent / 'manage.py'
        command = [sys.executable, str(cli), '--db', str(self.path), 'import-jsonl', str(source)]
        imported = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(imported.returncode, 0, imported.stderr)
        self.assertEqual(conn.execute('SELECT content FROM messages WHERE channel_id=? AND message_id=?',
                                     (channel, message_id)).fetchone()[0], row['content'])
        row['content'] = 'AI replaces placeholder content'
        source.write_text(json.dumps(row)+'\n', encoding='utf-8')
        updated = subprocess.run(command + ['--update-content'], capture_output=True, text=True)
        self.assertEqual(updated.returncode, 0, updated.stderr)
        self.assertEqual(conn.execute('SELECT COUNT(*) FROM messages').fetchone()[0], 10001)
        self.assertEqual(conn.execute('SELECT content FROM messages WHERE channel_id=? AND message_id=?',
                                     (channel, message_id)).fetchone()[0], row['content'])
        row['message_id'] = str(message_id + 1)
        bad_row = dict(row, channel_id='999', message_id=str(message_id+2))
        source.write_text(json.dumps(row)+'\n'+json.dumps(bad_row)+'\n', encoding='utf-8')
        failed = subprocess.run(command, capture_output=True, text=True)
        self.assertNotEqual(failed.returncode, 0)
        self.assertEqual(conn.execute('SELECT COUNT(*) FROM messages WHERE message_id=?',
                                     (message_id+1,)).fetchone()[0], 0)
        conn.close()


if __name__ == '__main__':
    unittest.main()
