"""Pure generator tests; no PostgreSQL connection required."""
from dataclasses import replace
import io
import json
from pathlib import Path
import subprocess
import unittest
import wave

from synthetic_dataset import Config, Dataset, TABLES

ROOT=Path(__file__).resolve().parents[1]


class CompleteDatasetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.roles=json.loads(subprocess.run(['node','scripts/export-lab-roles.mjs'],cwd=ROOT,
            capture_output=True,text=True,check=True).stdout)
        cls.dataset=Dataset(Config(accounts=64,servers=25,messages=2000),cls.roles)
        cls.rows={table:list(cls.dataset.rows(table)) for table in TABLES}

    def test_every_model_has_rows_and_composite_keys_are_unique(self):
        self.assertEqual(len(self.rows),21)
        composite={'member_roles':('member_id','role_id'),'channel_role_permissions':('channel_id','role_id'),
                   'channel_read_states':('user_id','channel_id'),'voice_sessions':('channel_id','session_id','epoch')}
        for table,rows in self.rows.items():
            with self.subTest(table=table):
                self.assertGreater(len(rows),0)
                self.assertEqual(len(rows),self.dataset.counts[table])
                keys=composite.get(table,('id',))
                self.assertEqual(len({tuple(row[k] for k in keys) for row in rows}),len(rows))

    def test_reproducible_all_fields_independent_of_batch_boundaries(self):
        other=Dataset(self.dataset.config,self.roles)
        for table in TABLES:
            rows=[]
            for start in range(0,other.counts[table],137):rows.extend(other.rows(table,start,start+137))
            self.assertEqual(self.rows[table],rows,table)
        changed=Dataset(replace(self.dataset.config,seed=20261214),self.roles)
        self.assertNotEqual(self.dataset.dataset_id,changed.dataset_id)
        self.assertNotEqual(self.rows['messages'][0],changed.row('messages',0))

    def test_messages_replies_reactions_and_private_acl_are_consistent(self):
        channels={r['id']:r for r in self.rows['channels']}
        messages={r['id']:r for r in self.rows['messages']}
        memberships={(r['server_id'],r['user_id']):r for r in self.rows['server_members']}
        roles={r['id']:r for r in self.rows['roles']}
        assigned={r['member_id']:roles[r['role_id']]['name'] for r in self.rows['member_roles']}
        for message in messages.values():
            channel=channels[message['channel_id']]
            member=memberships[(channel['server_id'],message['author_id'])]
            if channel['is_private']:self.assertIn(assigned[member['id']],('Owner','Admin','Moderator'))
            if message['reply_to_id']:
                parent=messages[message['reply_to_id']]
                self.assertEqual(parent['channel_id'],message['channel_id'])
                self.assertLessEqual(parent['created_at'],message['created_at'])
            self.assertEqual(message['is_edited'],message['edited_at'] is not None)
            self.assertEqual(message['is_deleted'],message['deleted_at'] is not None)
        triples=set()
        for reaction in self.rows['message_reactions']:
            message=messages[reaction['message_id']];channel=channels[message['channel_id']]
            member=memberships[(channel['server_id'],reaction['user_id'])]
            if channel['is_private']:self.assertIn(assigned[member['id']],('Owner','Admin','Moderator'))
            triple=(reaction['message_id'],reaction['user_id'],reaction['emoji'])
            self.assertNotIn(triple,triples);triples.add(triple)
        self.assertEqual(set(assigned.values()),{'Owner','Admin','Moderator','Member'})

    def test_dm_friendship_reply_and_reactions(self):
        accepted={frozenset((r['user_id'],r['friend_id'])) for r in self.rows['friendships'] if r['status']=='ACCEPTED'}
        messages={r['id']:r for r in self.rows['direct_messages']}
        for message in messages.values():
            pair=frozenset((message['sender_id'],message['receiver_id']))
            self.assertEqual(len(pair),2);self.assertIn(pair,accepted)
            if message['reply_to_id']:
                p=messages[message['reply_to_id']]
                self.assertEqual(pair,frozenset((p['sender_id'],p['receiver_id'])))
        for reaction in self.rows['direct_message_reactions']:
            parent=messages[reaction['message_id']]
            self.assertIn(reaction['user_id'],(parent['sender_id'],parent['receiver_id']))

    def test_real_media_fixture_lengths_and_inert_authentication(self):
        for attachment in self.rows['attachments']:
            ext=attachment['filename'].rsplit('.',1)[1]
            self.assertEqual(attachment['size'],len(self.dataset.fixtures[ext]))
        self.assertTrue(self.dataset.fixtures['png'].startswith(b'\x89PNG'))
        self.assertTrue(self.dataset.fixtures['gif'].startswith(b'GIF89a'))
        with wave.open(io.BytesIO(self.dataset.fixtures['wav'])) as wav:
            self.assertEqual(wav.getnframes()/wav.getframerate(),1)
        self.assertTrue(all(r['is_revoked'] for r in self.rows['refresh_tokens']))
        self.assertTrue(all(r['used_at'] is not None for r in self.rows['password_reset_tokens']))
        self.assertTrue(all(r['password_hash'].startswith('!synthetic-disabled!') for r in self.rows['users']))
        self.assertTrue(all(len(r['code'])<=10 and r['uses']==r['max_uses'] for r in self.rows['server_invites']))

    def test_full_profile_has_requested_scale_without_materializing_messages(self):
        full=Dataset(Config(accounts=1_000_000,servers=1_000_000,messages=100_000_000),self.roles)
        self.assertEqual(full.counts['messages'],100_000_000)
        self.assertEqual(full.counts['message_reactions'],20_000_000)
        self.assertEqual(full.counts['attachments'],4_000_000)
        self.assertEqual(full.counts['channels'],4_000_000)
        self.assertEqual(full.counts['server_members'],9_745_000)
        for i in (0,99_999_999):self.assertIn('author_id',full.row('messages',i))
        # Voice channels never scan the channel's entire message history.
        self.assertIsNone(full.row('channels',3)['last_message_id'])


if __name__=='__main__':unittest.main()
