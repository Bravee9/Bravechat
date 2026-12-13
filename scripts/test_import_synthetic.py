"""Real PostgreSQL test: full mode, rollback, resume, Unicode and idempotence."""
import argparse
from contextlib import redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import unittest
from unittest.mock import patch
from urllib.parse import urlparse, urlunparse
import uuid

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('lab_import', ROOT/'scripts/import-synthetic.py')
lab = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lab)
from psycopg import sql


class FullImportIntegration(unittest.TestCase):
    def test_full_import_rollback_resume_and_idempotence(self):
        env, admin_url = lab.configuration()
        database = 'bravechat_lab_test_' + uuid.uuid4().hex[:12]
        url = urlunparse(urlparse(admin_url)._replace(path='/'+database))
        report_dir = ROOT / '.local/import-tests' / database
        report_dir.mkdir(parents=True)
        source_path = report_dir / 'source.sqlite3'
        subprocess.run([sys.executable, str(ROOT/'discord-local/generate.py'), '--db',str(source_path),
            '--servers','20','--accounts','100','--messages','2000'],check=True,capture_output=True)
        source = sqlite3.connect(source_path)
        source.execute("UPDATE messages SET content=?,edited_at_ms=? WHERE message_id=(SELECT MIN(message_id) FROM messages)",
                       ('AI tiếng Việt\nnew line\ttab \\ slash',1760000000123))
        source.commit()
        source.close()
        with lab.psycopg.connect(admin_url,autocommit=True,connect_timeout=5) as admin:
            admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(database)))
            try:
                child_env = {**env,'DATABASE_URL':url,'NODE_ENV':'test'}
                cli = subprocess.run(['node','-p',"require.resolve('prisma/build/index.js')"],cwd=ROOT,
                                     capture_output=True,text=True,check=True).stdout.strip()
                subprocess.run(['node',cli,'migrate','deploy','--schema=packages/database/prisma/schema.prisma'],
                               cwd=ROOT,env=child_env,check=True,capture_output=True)
                args = argparse.Namespace(full=True,per_tier=3,per_channel=10000,batch_size=137,
                                           reserve_gib=4,report_dir=report_dir)
                original = lab.import_batch
                calls = 0
                def interrupted(*values):
                    nonlocal calls
                    calls += 1
                    if calls == 3:
                        raise RuntimeError('simulated interruption')
                    return original(*values)
                with lab.source_db(source_path) as source, lab.psycopg.connect(url,autocommit=True) as conn:
                    with redirect_stdout(io.StringIO()), patch.object(lab,'import_batch',interrupted):
                        with self.assertRaisesRegex(RuntimeError,'simulated interruption'):
                            lab.run_import(conn,source,args,child_env)
                    stored = conn.execute('SELECT COUNT(*) FROM messages').fetchone()[0]
                    checkpoint = conn.execute('SELECT processed_messages FROM lab_import_runs').fetchone()[0]
                    self.assertEqual(stored,checkpoint)
                    with redirect_stdout(io.StringIO()):
                        # New connection normally has fresh TEMP tables; clear these for this test session.
                        conn.execute('DROP TABLE lab_users,lab_messages,lab_members')
                        lab.run_import(conn,source,args,child_env)
                    self.assertEqual(conn.execute('SELECT COUNT(*) FROM users').fetchone()[0],100)
                    self.assertEqual(conn.execute('SELECT COUNT(*) FROM servers').fetchone()[0],20)
                    self.assertEqual(conn.execute('SELECT COUNT(*) FROM messages').fetchone()[0],2000)
                    expected = {str(row['message_id']):row['content'] for row in source.execute('SELECT * FROM messages')}
                    actual = dict(conn.execute('SELECT id,content FROM messages').fetchall())
                    self.assertEqual(actual,expected)
                    self.assertEqual(conn.execute('''SELECT COUNT(*) FROM messages m LEFT JOIN channels c ON c.id=m.channel_id
                        LEFT JOIN server_members sm ON sm.user_id=m.author_id AND sm.server_id=c.server_id
                        WHERE sm.id IS NULL''').fetchone()[0],0)
                    self.assertEqual(conn.execute("SELECT COUNT(*) FROM messages WHERE is_edited=true AND edited_at IS NOT NULL").fetchone()[0],1)
                    with redirect_stdout(io.StringIO()):
                        conn.execute('DROP TABLE lab_users,lab_messages,lab_members')
                        lab.run_import(conn,source,args,child_env)
                    self.assertEqual(conn.execute('SELECT COUNT(*) FROM messages').fetchone()[0],2000)
                (report_dir/'test-result.json').write_text(json.dumps(dict(passed=True,
                    checks=['full import','transaction rollback','checkpoint resume','all accounts and empty servers',
                            'Unicode content','Snowflake mapping','membership integrity','edited timestamp','idempotence'])),encoding='utf-8')
            finally:
                # Only this UUID-named fixture database, created above, is removed.
                admin.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(database)))


if __name__ == '__main__':
    unittest.main()
