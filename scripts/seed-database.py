"""Generate all 21 Bravechat models into isolated local PostgreSQL (version 2)."""
import argparse
from dataclasses import asdict
from datetime import datetime
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import sys

from synthetic_dataset import Config, Dataset, TABLES, SELECTOR

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('lab_import',ROOT/'scripts/import-synthetic.py')
lab=importlib.util.module_from_spec(spec)
spec.loader.exec_module(lab)
from psycopg import sql
from psycopg.types.json import Jsonb

ROW_BUDGET=dict(users=700,servers=450,roles=350,channel_categories=250,channels=500,
    server_members=350,member_roles=220,channel_role_permissions=180,messages=450,
    attachments=450,message_embeds=600,message_reactions=280,friendships=260,
    direct_messages=450,direct_message_reactions=250,channel_read_states=180,
    server_invites=400,refresh_tokens=450,password_reset_tokens=320,voice_sessions=180,audit_logs=450)


def capacity(conn,dataset,reserve_gib=4):
    directory=Path(conn.execute('SHOW data_directory').fetchone()[0])
    free=shutil.disk_usage(directory).free
    estimated=sum(dataset.counts[t]*ROW_BUDGET[t] for t in TABLES)
    remaining=dict(dataset.counts)
    if conn.execute("SELECT to_regclass('public.lab_seed_runs')").fetchone()[0]:
        progress=conn.execute('SELECT phase_index,row_offset FROM lab_seed_runs WHERE dataset_id=%s',
                              (dataset.dataset_id,)).fetchone()
        if progress:
            for phase,table in enumerate(TABLES):
                remaining[table]=0 if phase<progress[0] else max(0,dataset.counts[table]-progress[1]) if phase==progress[0] else dataset.counts[table]
    remaining_bytes=sum(remaining[t]*ROW_BUDGET[t] for t in TABLES)
    required=int(remaining_bytes*1.35)+int(reserve_gib*1024**3)
    return dict(dataset_id=dataset.dataset_id,config=asdict(dataset.config),rows=dataset.counts,
        total_rows=sum(dataset.counts.values()),remaining_rows=remaining,
        estimated_database_gib=round(estimated/1024**3,2),estimated_remaining_gib=round(remaining_bytes/1024**3,2),
        required_free_gib=round(required/1024**3,2),free_gib=round(free/1024**3,2),fits=free>=required,
        note='Conservative row/index budget plus WAL/temp headroom; actual sizes depend on PostgreSQL.')


def scope(dataset,table):
    column=SELECTOR.get(table,'id')
    clause=sql.SQL('{} LIKE %s').format(sql.Identifier(column))
    params=[dataset.prefix+'%']
    if table=='channel_read_states':
        clause+=sql.SQL(' AND user_id LIKE %s');params.append(dataset.prefix+'%')
    if table=='voice_sessions':
        clause+=sql.SQL(' AND session_id LIKE %s');params.append(dataset.prefix+'%')
    return clause,params


def schema_columns(conn,table):
    return [row[0] for row in conn.execute('''SELECT column_name FROM information_schema.columns
        WHERE table_schema='public' AND table_name=%s ORDER BY ordinal_position''',(table,))]


def canonical(row):
    return json.dumps(list(row),ensure_ascii=False,separators=(',',':'),
        default=lambda value:value.isoformat(timespec='microseconds') if isinstance(value,datetime) else str(value))


def fingerprint(conn,dataset,table):
    clause,params=scope(dataset,table)
    keys=[row[0] for row in conn.execute('''SELECT a.attname FROM pg_index i
        JOIN pg_class c ON c.oid=i.indrelid
        JOIN LATERAL unnest(i.indkey) WITH ORDINALITY k(num,ord) ON true
        JOIN pg_attribute a ON a.attrelid=c.oid AND a.attnum=k.num
        WHERE c.relname=%s AND i.indisprimary ORDER BY k.ord''',(table,))]
    columns=sorted(schema_columns(conn,table))
    query=sql.SQL('SELECT {} FROM public.{} WHERE {} ORDER BY {}').format(
        sql.SQL(',').join(map(sql.Identifier,columns)),sql.Identifier(table),clause,
        sql.SQL(',').join(map(sql.Identifier,keys)))
    h=hashlib.sha256()
    h.update((json.dumps(columns,separators=(',',':'))+'\n').encode())
    # Server cursor avoids loading the entire table into RAM.
    with conn.transaction():
        with conn.cursor(name='seed_fingerprint') as cursor:
            cursor.itersize=2000;cursor.execute(query,params)
            for row in cursor:h.update((canonical(row)+'\n').encode())
    return h.hexdigest()


def verify(conn,dataset,with_fingerprints=False):
    counts={}
    for table in TABLES:
        clause,params=scope(dataset,table)
        count=conn.execute(sql.SQL('SELECT COUNT(*) FROM public.{} WHERE {}').format(sql.Identifier(table),clause),params).fetchone()[0]
        if count!=dataset.counts[table]:
            raise AssertionError(f'{table}: expected {dataset.counts[table]}, actual {count}')
        counts[table]=count
    pattern=dataset.prefix+'%'
    checks={
        'message_author_membership':'''SELECT COUNT(*) FROM messages m JOIN channels c ON c.id=m.channel_id
            LEFT JOIN server_members sm ON sm.server_id=c.server_id AND sm.user_id=m.author_id
            WHERE m.id LIKE %s AND (sm.id IS NULL OR sm.is_banned)''',
        'reply_channel_and_order':'''SELECT COUNT(*) FROM messages m JOIN messages p ON p.id=m.reply_to_id
            WHERE m.id LIKE %s AND (m.channel_id<>p.channel_id OR p.created_at>m.created_at OR p.id=m.id)''',
        'role_server':'''SELECT COUNT(*) FROM member_roles mr JOIN server_members sm ON sm.id=mr.member_id
            JOIN roles r ON r.id=mr.role_id WHERE mr.member_id LIKE %s AND sm.server_id<>r.server_id''',
        'channel_category_server':'''SELECT COUNT(*) FROM channels c JOIN channel_categories g ON g.id=c.category_id
            WHERE c.id LIKE %s AND c.server_id<>g.server_id''',
        'channel_role_server':'''SELECT COUNT(*) FROM channel_role_permissions crp JOIN roles r ON r.id=crp.role_id
            JOIN channels c ON c.id=crp.channel_id WHERE c.id LIKE %s AND c.server_id<>r.server_id''',
        'owner_membership':'''SELECT COUNT(*) FROM servers s LEFT JOIN server_members sm
            ON sm.server_id=s.id AND sm.user_id=s.owner_id WHERE s.id LIKE %s AND (sm.id IS NULL OR NOT sm.is_owner)''',
        'reaction_membership':'''SELECT COUNT(*) FROM message_reactions r JOIN messages m ON m.id=r.message_id
            JOIN channels c ON c.id=m.channel_id LEFT JOIN server_members sm ON sm.server_id=c.server_id AND sm.user_id=r.user_id
            WHERE r.id LIKE %s AND (sm.id IS NULL OR sm.is_banned)''',
        'private_message_and_reaction_access':'''SELECT COUNT(*) FROM (
            SELECT m.id,c.id channel_id,c.server_id,m.author_id user_id FROM messages m JOIN channels c ON c.id=m.channel_id
                WHERE c.is_private AND m.id LIKE %s
            UNION ALL
            SELECT r.id,c.id,c.server_id,r.user_id FROM message_reactions r JOIN messages m ON m.id=r.message_id
                JOIN channels c ON c.id=m.channel_id WHERE c.is_private AND r.id LIKE %s
            ) x JOIN server_members sm ON sm.server_id=x.server_id AND sm.user_id=x.user_id
            WHERE NOT sm.is_owner AND NOT EXISTS (
                SELECT 1 FROM member_roles mr JOIN roles ro ON ro.id=mr.role_id WHERE mr.member_id=sm.id
                AND ((ro.permissions & 16384)<>0 OR EXISTS (SELECT 1 FROM channel_role_permissions p
                    WHERE p.channel_id=x.channel_id AND p.role_id=ro.id AND p.can_view AND p.can_send)))''',
        'dm_participants':'''SELECT COUNT(*) FROM direct_messages WHERE id LIKE %s AND sender_id=receiver_id''',
        'dm_reply_pair':'''SELECT COUNT(*) FROM direct_messages d JOIN direct_messages p ON p.id=d.reply_to_id
            WHERE d.id LIKE %s AND (LEAST(d.sender_id,d.receiver_id)<>LEAST(p.sender_id,p.receiver_id)
                OR GREATEST(d.sender_id,d.receiver_id)<>GREATEST(p.sender_id,p.receiver_id) OR p.created_at>d.created_at)''',
        'dm_accepted_friendship':'''SELECT COUNT(*) FROM direct_messages d WHERE d.id LIKE %s AND NOT EXISTS (
            SELECT 1 FROM friendships f WHERE f.status='ACCEPTED' AND
            ((f.user_id=d.sender_id AND f.friend_id=d.receiver_id) OR (f.friend_id=d.sender_id AND f.user_id=d.receiver_id)))''',
        'dm_reaction_participant':'''SELECT COUNT(*) FROM direct_message_reactions r JOIN direct_messages d ON d.id=r.message_id
            WHERE r.id LIKE %s AND r.user_id NOT IN (d.sender_id,d.receiver_id)''',
        'message_timestamps':'''SELECT COUNT(*) FROM messages WHERE id LIKE %s AND
            (updated_at<created_at OR is_edited<>(edited_at IS NOT NULL) OR is_deleted<>(deleted_at IS NOT NULL)
             OR edited_at<created_at OR deleted_at<created_at)''',
        'read_membership':'''SELECT COUNT(*) FROM channel_read_states cr JOIN channels c ON c.id=cr.channel_id
            LEFT JOIN server_members sm ON sm.server_id=c.server_id AND sm.user_id=cr.user_id
            WHERE cr.user_id LIKE %s AND sm.id IS NULL''',
        'no_active_refresh_tokens':'''SELECT COUNT(*) FROM refresh_tokens WHERE id LIKE %s AND NOT is_revoked''',
        'no_unused_reset_tokens':'''SELECT COUNT(*) FROM password_reset_tokens WHERE id LIKE %s AND used_at IS NULL''',
        'historical_voice_sessions':'''SELECT COUNT(*) FROM voice_sessions v JOIN refresh_tokens t ON t.id=v.session_id
            JOIN channels c ON c.id=v.channel_id WHERE v.session_id LIKE %s AND
            (NOT t.is_revoked OR c.type<>'VOICE' OR v.epoch>=c.voice_epoch)''',
        'invite_creator_and_channel':'''SELECT COUNT(*) FROM server_invites si LEFT JOIN channels c ON c.id=si.channel_id
            LEFT JOIN server_members sm ON sm.server_id=si.server_id AND sm.user_id=si.creator_id
            WHERE si.id LIKE %s AND (c.server_id<>si.server_id OR sm.id IS NULL OR NOT sm.is_owner)''',
        'audit_actor_membership':'''SELECT COUNT(*) FROM audit_logs a LEFT JOIN server_members sm
            ON sm.server_id=a.server_id AND sm.user_id=a.actor_id WHERE a.id LIKE %s AND sm.id IS NULL''',
    }
    for name,query in checks.items():
        params=(pattern,pattern) if name=='private_message_and_reaction_access' else (pattern,)
        count=conn.execute(query,params).fetchone()[0]
        if count:raise AssertionError(f'Invalid relationship: {name}: {count}')
    for role in dataset.roles:
        bad=conn.execute('''SELECT COUNT(*) FROM roles WHERE id LIKE %s AND name=%s
            AND (permissions<>%s OR position<>%s OR is_managed<>%s)''',
            (pattern,role['name'],int(role['permissions']),role['position'],role['isManaged'])).fetchone()[0]
        if bad:raise AssertionError('Default role contract mismatch')
    result=dict(dataset_id=dataset.dataset_id,passed=True,table_counts=counts,
        checks=list(checks)+['default_role_contract','foreign_keys_enforced'],business_tables=21)
    if with_fingerprints:
        result['sha256_by_table']={table:fingerprint(conn,dataset,table) for table in TABLES}
    return result


def create_stage(conn,table,columns):
    conn.execute('DROP TABLE IF EXISTS pg_temp.lab_seed_stage')
    conn.execute(sql.SQL('CREATE TEMP TABLE lab_seed_stage (LIKE public.{} INCLUDING DEFAULTS)').format(sql.Identifier(table)))


def write_batch(conn,dataset,table,columns,start,end):
    conn.execute('TRUNCATE lab_seed_stage')
    query=sql.SQL('COPY lab_seed_stage ({}) FROM STDIN').format(sql.SQL(',').join(map(sql.Identifier,columns)))
    with conn.cursor().copy(query) as copy:
        for row in dataset.rows(table,start,end):
            if set(row)!=set(columns):
                raise ValueError(f'Schema mismatch in {table}: missing={set(columns)-set(row)}, unknown={set(row)-set(columns)}')
            copy.write_row(tuple(row[column] for column in columns))
    # Checkpoints guarantee exactly-once writes. Conflicts are errors, not silent skips.
    conn.execute(sql.SQL('INSERT INTO public.{} ({}) SELECT {} FROM lab_seed_stage').format(
        sql.Identifier(table),sql.SQL(',').join(map(sql.Identifier,columns)),sql.SQL(',').join(map(sql.Identifier,columns))))


def seed(conn,dataset,batch_size,report_dir,reserve_gib=4):
    plan=capacity(conn,dataset,reserve_gib)
    report_dir.mkdir(parents=True,exist_ok=True)
    (report_dir/'plan.json').write_text(json.dumps(plan,indent=2),encoding='utf-8')
    # A completed dataset needs neither more disk nor a rewrite.
    exists=conn.execute("SELECT to_regclass('public.lab_seed_runs')").fetchone()[0]
    progress=None
    if exists:
        progress=conn.execute('SELECT phase_index,row_offset,state FROM lab_seed_runs WHERE dataset_id=%s',
                              (dataset.dataset_id,)).fetchone()
        if progress and progress[2]=='ready':
            print(json.dumps(dict(dataset_id=dataset.dataset_id,state='ready',note='Already generated; existing data preserved.')),flush=True)
            return
    if not plan['fits']:
        raise RuntimeError(f'Insufficient disk budget: need {plan["required_free_gib"]} GiB free, have {plan["free_gib"]} GiB. See {report_dir/"plan.json"}')
    directory=Path(conn.execute('SHOW data_directory').fetchone()[0])
    # Fail before writing if a schema model or column was added/removed.
    columns={table:schema_columns(conn,table) for table in TABLES}
    actual={row[0] for row in conn.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'")}
    technical={'_prisma_migrations','lab_import_runs','lab_seed_runs'}
    if actual-technical!=set(TABLES):raise ValueError('Business model set changed; review complete generator.')
    if conn.execute('SHOW session_replication_role').fetchone()[0]!='origin':
        raise ValueError('Generation requires normal foreign-key enforcement (session_replication_role=origin).')
    disabled=conn.execute('''SELECT COUNT(*) FROM pg_constraint c JOIN pg_namespace n ON n.oid=c.connamespace
        JOIN pg_trigger t ON t.tgconstraint=c.oid WHERE n.nspname='public' AND c.contype='f'
        AND (NOT c.convalidated OR t.tgenabled='D')''').fetchone()[0]
    if disabled:raise ValueError('Foreign keys must be validated and their triggers enabled before seeding.')
    for table in TABLES:
        if set(columns[table])!=set(dataset.row(table,0)):
            raise ValueError(f'Schema contract changed: {table}')
    conn.execute('SELECT pg_advisory_lock(hashtext(%s))',('bravechat-complete-seed',))
    try:
        conn.execute('''CREATE TABLE IF NOT EXISTS lab_seed_runs (
            dataset_id text PRIMARY KEY,config jsonb NOT NULL,phase_index integer NOT NULL DEFAULT 0,
            row_offset bigint NOT NULL DEFAULT 0,state text NOT NULL DEFAULT 'loading',updated_at timestamptz NOT NULL DEFAULT now())''')
        conn.execute('INSERT INTO lab_seed_runs(dataset_id,config) VALUES (%s,%s) ON CONFLICT DO NOTHING',
                     (dataset.dataset_id,Jsonb(dataset.manifest)))
        phase,offset,state=conn.execute('SELECT phase_index,row_offset,state FROM lab_seed_runs WHERE dataset_id=%s',
                                        (dataset.dataset_id,)).fetchone()
        for phase_index in range(phase,len(TABLES)):
            table=TABLES[phase_index];start=offset if phase_index==phase else 0
            create_stage(conn,table,columns[table])
            while start<dataset.counts[table]:
                if shutil.disk_usage(directory).free<reserve_gib*1024**3:
                    raise RuntimeError('Disk reserve reached; progress is saved. Re-run the same command to resume.')
                end=min(start+batch_size,dataset.counts[table])
                with conn.transaction():
                    write_batch(conn,dataset,table,columns[table],start,end)
                    conn.execute('''UPDATE lab_seed_runs SET phase_index=%s,row_offset=%s,updated_at=now()
                        WHERE dataset_id=%s''',(phase_index,end,dataset.dataset_id))
                start=end
                print(json.dumps(dict(table=table,rows=start,target=dataset.counts[table])),flush=True)
            with conn.transaction():
                conn.execute('UPDATE lab_seed_runs SET phase_index=%s,row_offset=0,updated_at=now() WHERE dataset_id=%s',
                             (phase_index+1,dataset.dataset_id))
        # Constraints stayed enabled throughout; verify cross-table business invariants too.
        report=verify(conn,dataset)
        with conn.transaction():
            conn.execute("UPDATE lab_seed_runs SET state='ready',updated_at=now() WHERE dataset_id=%s",(dataset.dataset_id,))
        fixtures=report_dir/'media-fixtures';fixtures.mkdir(exist_ok=True)
        for ext,data in dataset.fixtures.items():(fixtures/f'fixture.{ext}').write_bytes(data)
        report['manifest']=dataset.manifest
        report['media']=dict(fixtures=str(fixtures),object_store_uploaded=False,
            note='Attachment metadata and real shared fixture bytes exist. Unique object keys must be uploaded through the configured storage before downloads work.')
        (report_dir/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
        print(json.dumps(report,indent=2,ensure_ascii=True),flush=True)
    finally:
        conn.execute('SELECT pg_advisory_unlock(hashtext(%s))',('bravechat-complete-seed',))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['generate','plan','verify'])
    p.add_argument('--profile',choices=['preview','full'],default='preview')
    p.add_argument('--accounts',type=int);p.add_argument('--servers',type=int);p.add_argument('--messages',type=int)
    p.add_argument('--seed',type=int,default=20261213)
    p.add_argument('--reactions-per-mille',type=int,default=200)
    p.add_argument('--attachments-per-mille',type=int,default=40)
    p.add_argument('--embeds-per-mille',type=int,default=20)
    p.add_argument('--direct-messages-per-account',type=int,default=5)
    p.add_argument('--batch-size',type=int,default=2000)
    p.add_argument('--reserve-gib',type=float,default=4)
    p.add_argument('--fingerprint',action='store_true')
    p.add_argument('--report-dir',type=Path)
    args=p.parse_args()
    if args.batch_size<1 or args.reserve_gib<4:p.error('batch-size must be positive; reserve must be >=4 GiB.')
    defaults=(1_000_000,1_000_000,100_000_000) if args.profile=='full' else (1000,25,20000)
    config=Config(accounts=args.accounts if args.accounts is not None else defaults[0],
        servers=args.servers if args.servers is not None else defaults[1],messages=args.messages if args.messages is not None else defaults[2],
        seed=args.seed,reactions_per_mille=args.reactions_per_mille,attachments_per_mille=args.attachments_per_mille,
        embeds_per_mille=args.embeds_per_mille,direct_messages_per_account=args.direct_messages_per_account)
    env,url=lab.configuration()
    dataset=Dataset(config,lab.blueprint(env))
    report_dir=args.report_dir or ROOT/'.local/complete-seed'/dataset.dataset_id
    report_dir.mkdir(parents=True,exist_ok=True)
    with lab.psycopg.connect(url,autocommit=True,connect_timeout=5) as conn:
        if args.command=='generate':seed(conn,dataset,args.batch_size,report_dir,args.reserve_gib)
        elif args.command=='plan':
            result=capacity(conn,dataset,args.reserve_gib)
            (report_dir/'plan.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
            print(json.dumps(result,indent=2))
        else:
            result=verify(conn,dataset,args.fingerprint)
            (report_dir/'verification.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
            print(json.dumps(result,indent=2))


if __name__=='__main__':
    main()
