"""Real PostgreSQL validation for complete generation, rollback and reproducibility."""
from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch
from urllib.parse import urlparse,urlunparse
import uuid

from synthetic_dataset import Config, Dataset, TABLES

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('complete_seed',ROOT/'scripts/seed-database.py')
seed=importlib.util.module_from_spec(spec);spec.loader.exec_module(seed)


class CompleteSeedIntegration(unittest.TestCase):
    def test_full_schema_rollback_resume_and_all_table_fingerprints(self):
        env,url=seed.lab.configuration()
        roles=seed.lab.blueprint(env)
        dataset=Dataset(Config(accounts=32,servers=8,messages=1200),roles)
        names=['bravechat_lab_seed_test_'+uuid.uuid4().hex[:12] for _ in range(2)]
        cli=subprocess.run(['node','-p',"require.resolve('prisma/build/index.js')"],cwd=ROOT,
                            capture_output=True,text=True,check=True).stdout.strip()
        fingerprints=[]
        with seed.lab.psycopg.connect(url,autocommit=True,connect_timeout=5) as admin:
            created=[]
            try:
                for iteration,name in enumerate(names):
                    admin.execute(seed.sql.SQL('CREATE DATABASE {}').format(seed.sql.Identifier(name)));created.append(name)
                    target=urlunparse(urlparse(url)._replace(path='/'+name))
                    child_env={**env,'DATABASE_URL':target}
                    subprocess.run(['node',cli,'migrate','deploy','--schema=packages/database/prisma/schema.prisma'],
                                   cwd=ROOT,env=child_env,capture_output=True,check=True)
                    folder=ROOT/'.local/complete-seed-tests'/name
                    with seed.lab.psycopg.connect(target,autocommit=True,connect_timeout=5) as conn:
                        if iteration==0:
                            with patch.object(seed,'capacity',return_value=dict(fits=False,required_free_gib=999,free_gib=1)):
                                with self.assertRaisesRegex(RuntimeError,'Insufficient disk'):
                                    seed.seed(conn,dataset,137,folder)
                            self.assertIsNone(conn.execute("SELECT to_regclass('public.lab_seed_runs')").fetchone()[0])
                            self.assertEqual(conn.execute('SELECT COUNT(*) FROM users').fetchone()[0],0)
                            original=seed.write_batch;calls=0
                            def interrupted(*args):
                                nonlocal calls
                                if args[2]=='messages':
                                    calls+=1
                                    if calls==2:raise RuntimeError('injected message failure')
                                return original(*args)
                            with patch.object(seed,'write_batch',interrupted),redirect_stdout(io.StringIO()):
                                with self.assertRaisesRegex(RuntimeError,'injected message failure'):
                                    seed.seed(conn,dataset,137,folder)
                            count=conn.execute('SELECT COUNT(*) FROM messages').fetchone()[0]
                            phase,offset=conn.execute('SELECT phase_index,row_offset FROM lab_seed_runs').fetchone()
                            self.assertEqual(TABLES[phase],'messages');self.assertEqual(count,offset)
                        with redirect_stdout(io.StringIO()):
                            seed.seed(conn,dataset,137 if iteration==0 else 211,folder)
                        report=seed.verify(conn,dataset,with_fingerprints=True)
                        self.assertEqual(report['business_tables'],21)
                        self.assertTrue(all(count>0 for count in report['table_counts'].values()))
                        fingerprints.append(report['sha256_by_table'])
                        with redirect_stdout(io.StringIO()):seed.seed(conn,dataset,73,folder)
                        self.assertEqual(seed.verify(conn,dataset)['table_counts'],dataset.counts)
                self.assertEqual(fingerprints[0],fingerprints[1])
                (ROOT/'.local/complete-seed-tests/verification.json').write_text(json.dumps(
                    dict(passed=True,tables=21,reproducible_all_columns=True,rollback_resume=True),indent=2))
            finally:
                for name in created:
                    admin.execute(seed.sql.SQL('DROP DATABASE {} WITH (FORCE)').format(seed.sql.Identifier(name)))


if __name__=='__main__':unittest.main()
