"""Version 2: deterministic, complete Bravechat business data (no DB side effects).

Identifiers, timestamps, relationships and sampling use integer arithmetic and
hashlib, not Python's version-dependent random.shuffle implementation.
"""
from array import array
from bisect import bisect_right
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
import base64
import hashlib
import io
import json
import math
import struct
import uuid
import wave
import zlib

BASE = datetime(2025, 1, 1)
YEAR_MS = 365 * 24 * 60 * 60 * 1000
EMOJIS = ('👍','❤️','😂','😮','😢','🎉')
TEXTS = ('Hello everyone!', 'Cập nhật tiến độ hôm nay.', 'Thanks, that works.',
         'Can someone help with this?', 'Hẹn gặp trong buổi thảo luận.', 'The test completed successfully.')
TABLES = ('users','servers','roles','channel_categories','channels','server_members','member_roles',
          'channel_role_permissions','messages','attachments','message_embeds','message_reactions',
          'friendships','direct_messages','direct_message_reactions','channel_read_states',
          'server_invites','refresh_tokens','password_reset_tokens','voice_sessions','audit_logs')
SELECTOR = {'member_roles':'member_id','channel_role_permissions':'channel_id',
            'channel_read_states':'channel_id','voice_sessions':'channel_id'}


@dataclass(frozen=True)
class Config:
    accounts: int = 1000
    servers: int = 25
    messages: int = 20_000
    seed: int = 20261213
    reactions_per_mille: int = 200
    attachments_per_mille: int = 40
    embeds_per_mille: int = 20
    direct_messages_per_account: int = 5
    version: int = 2

    def validate(self):
        if self.accounts < 8 or self.servers < 2 or self.messages < 100:
            raise ValueError('Complete fixtures require >=8 accounts, >=2 servers and >=100 messages.')
        if min(self.seed,self.direct_messages_per_account) < 0 or self.direct_messages_per_account < 2:
            raise ValueError('Seed must be nonnegative and direct_messages_per_account >=2.')
        if max(self.accounts,self.servers,self.messages) >= 2**48 or self.servers>=2**22:
            raise ValueError('Counts must fit the generator ID allocation (<2^48).')
        for value in (self.reactions_per_mille,self.attachments_per_mille,self.embeds_per_mille):
            if not 1 <= value <= 1000:
                raise ValueError('Complete fixtures require rates between 1 and 1000 per mille.')


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def base36(value):
    chars='0123456789abcdefghijklmnopqrstuvwxyz';result=''
    while value:
        value,remainder=divmod(value,36);result=chars[remainder]+result
    return result or '0'


def media_fixtures():
    def chunk(kind,data):
        return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data))
    scanlines=(b'\x00'+bytes((8,124,250))*32)*32
    png=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',32,32,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(scanlines,9))+chunk(b'IEND',b'')
    audio=io.BytesIO()
    with wave.open(audio,'wb') as wav:
        wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(8000);wav.writeframes(b'\x00\x00'*8000)
    return {'png':png,'txt':'Bravechat synthetic attachment.\nDữ liệu thử nghiệm.\n'.encode(),
            'wav':audio.getvalue(),'gif':base64.b64decode('R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7')}


def activity_groups(servers, messages):
    fractions = (10,990,99_000,800_000)
    sizes=[];remaining=servers
    for fraction in fractions:
        size=min(remaining,max(1,servers*fraction//1_000_000))
        sizes.append(size);remaining-=size
    sizes.append(remaining)
    shares=(10,30,45,15,0)
    amounts=[messages*share//100 if size else 0 for size,share in zip(sizes,shares)]
    amounts[next(i for i,size in enumerate(sizes) if size)]+=messages-sum(amounts)
    groups=[];start=0
    for name,size,amount,pool in zip(('mega','large','medium','small','inactive'),sizes,amounts,(10000,500,50,5,2)):
        if size:
            groups.append((start,start+size,name,amount//size,amount%size,pool))
        start+=size
    return groups


class Dataset:
    def __init__(self, config, roles):
        config.validate()
        self.config=config
        self.roles=sorted(roles,key=lambda r:r['position'],reverse=True)
        if [r['name'] for r in self.roles] != ['Owner','Admin','Moderator','Member']:
            raise ValueError('Default role contract changed; review generator before seeding.')
        self.role_contract=[{k:r[k] for k in ('name','position','color','permissions','isManaged')} for r in self.roles]
        self.manifest=dict(config=asdict(config),role_contract=self.role_contract,base=BASE.isoformat())
        self.dataset_id=digest(json.dumps(self.manifest,sort_keys=True,ensure_ascii=False))[:12]
        self.prefix='g2'+self.dataset_id
        self.fixtures=media_fixtures()
        self.groups=activity_groups(config.servers,config.messages)
        self.message_starts=array('Q',[0]);self.member_starts=array('Q',[0])
        for server in range(config.servers):
            group=self.group(server)
            count=group[3]+int(server-group[0]<group[4])
            self.message_starts.append(self.message_starts[-1]+count)
            self.member_starts.append(self.member_starts[-1]+min(config.accounts,group[5]))
        assert self.message_starts[-1]==config.messages
        self.user_step=37
        while math.gcd(self.user_step,config.accounts)!=1:self.user_step+=2
        self.message_step=1009
        while math.gcd(self.message_step,config.messages)!=1:self.message_step+=2
        members=self.member_starts[-1]
        friends=min(config.accounts*2,config.accounts*(config.accounts-1)//2)
        dm=config.accounts*config.direct_messages_per_account
        self.accepted_pairs=(friends+2)//3
        self.counts=dict(users=config.accounts,servers=config.servers,roles=4*config.servers,
            channel_categories=2*config.servers,channels=4*config.servers,server_members=members,
            member_roles=members,channel_role_permissions=2*config.servers,messages=config.messages,
            attachments=max(1,config.messages*config.attachments_per_mille//1000),
            message_embeds=max(1,config.messages*config.embeds_per_mille//1000),
            message_reactions=max(1,config.messages*config.reactions_per_mille//1000),
            friendships=friends,direct_messages=dm,direct_message_reactions=max(1,dm//3),
            channel_read_states=members,server_invites=config.servers,refresh_tokens=config.accounts,
            password_reset_tokens=config.accounts,voice_sessions=config.servers,audit_logs=2*config.servers)

    def id(self, kind, index):
        return f'{self.prefix}{kind}{int(index):012x}'

    def random(self,label,index):
        return int.from_bytes(hashlib.blake2b(f'{self.config.seed}:{label}:{index}'.encode(),digest_size=8).digest(),'big')

    def group(self,server):
        return next(group for group in self.groups if group[0]<=server<group[1])

    def pool_size(self,server):
        return int(self.member_starts[server+1]-self.member_starts[server])

    def user_index(self,server,offset=0):
        return (server*self.user_step+self.config.seed+offset*self.user_step)%self.config.accounts

    def channel_slot(self,local):
        return 2 if local%20==19 else 1 if local%5==4 else 0

    def message_location(self,index):
        server=bisect_right(self.message_starts,index)-1
        return server,int(index-self.message_starts[server])

    def message_time(self,index):
        server,local=self.message_location(index)
        count=int(self.message_starts[server+1]-self.message_starts[server])
        return BASE+timedelta(milliseconds=(local+1)*YEAR_MS//(count+1))

    def message_target(self,index):
        return (index*self.message_step+self.config.seed)%self.config.messages

    def member_location(self,index):
        server=bisect_right(self.member_starts,index)-1
        return server,int(index-self.member_starts[server])

    def member_role(self,server,offset):
        if offset==0:return 0
        if self.pool_size(server)>=3:
            return 1 if offset==1 else 2 if offset==2 else 3
        return 2 if offset==1 else 3

    def friend_pair(self,index):
        n=self.config.accounts;lo=0;hi=n-1
        while lo+1<hi:
            mid=(lo+hi)//2
            if mid*(2*n-mid-1)//2<=index:lo=mid
            else:hi=mid
        a=lo;b=a+1+index-a*(2*n-a-1)//2
        # A bijection hides the lexicographic pair order while preserving uniqueness.
        return ((a*self.user_step+self.config.seed)%n,(b*self.user_step+self.config.seed)%n)

    def dm_pair(self,index):
        conversation=index%self.accepted_pairs
        a,b=self.friend_pair(conversation*3)
        return (a,b) if (index//self.accepted_pairs)%2==0 else (b,a)

    def rows(self,table,start=0,end=None):
        if table not in TABLES:raise ValueError(table)
        end=self.counts[table] if end is None else min(end,self.counts[table])
        for index in range(start,end):
            yield self.row(table,index)

    def row(self,table,i):
        c=self.config
        if table=='users':
            status=('ONLINE','IDLE','DO_NOT_DISTURB','INVISIBLE','OFFLINE')[i%5]
            return dict(id=self.id('u',i),username=f'sim2_{self.dataset_id}_{i:x}',discriminator=f'{i%10000:04d}',
                email=f'{self.id("u",i)}@example.invalid',password_hash='!synthetic-disabled!'+digest(self.id('u',i)),
                avatar_key=None,banner_key=None,display_name=f'Synthetic User {i}',bio=f'Deterministic fixture {self.dataset_id}',
                status=status,custom_status=('Working on a project' if i%3==0 else None),is_email_verified=i%2==0,
                is_bot=i%10==0,is_banned=False,ban_reason=None,created_at=BASE-timedelta(days=30),
                updated_at=BASE,last_seen_at=BASE if i%2==0 else None)
        if table=='servers':
            group=self.group(i)
            return dict(id=self.id('s',i),name=f'Synthetic v2 {group[2]} {i}',
                description=f'Synthetic full v2: {self.dataset_id}; tier={group[2]}',icon_key=None,banner_key=None,
                splash_key=None,badge_color=('#087CFA' if i%2==0 else '#21D789'),is_public=i%3==0,
                verification_level=('NONE','LOW','MEDIUM','HIGH','VERY_HIGH')[i%5],
                owner_id=self.id('u',self.user_index(i)),created_at=BASE-timedelta(days=7),updated_at=BASE)
        if table=='roles':
            server,offset=divmod(i,4);r=self.roles[offset]
            return dict(id=self.id('r',i),server_id=self.id('s',server),name=r['name'],color=r['color'],
                position=r['position'],permissions=int(r['permissions']),is_hoisted=offset<3,
                is_mentionable=offset==2,is_managed=r['isManaged'],created_at=BASE-timedelta(days=7))
        if table=='channel_categories':
            server,offset=divmod(i,2)
            return dict(id=self.id('g',i),server_id=self.id('s',server),name=('KÊNH CHAT','VOICE')[offset],
                        position=offset,created_at=BASE-timedelta(days=7))
        if table=='channels':
            server,offset=divmod(i,4);voice=offset==3
            # Latest message in this channel, computed without scanning history.
            local=-1 if voice else int(self.message_starts[server+1]-self.message_starts[server])-1
            while local>=0 and (self.channel_slot(local)!=offset or (local>0 and local%97==0)):local-=1
            last=self.id('m',self.message_starts[server]+local) if local>=0 and not voice else None
            return dict(id=self.id('c',i),server_id=self.id('s',server),category_id=self.id('g',server*2+int(voice)),
                name=('general','random','staff','voice')[offset],type='VOICE' if voice else 'TEXT',
                topic=f'Synthetic {self.dataset_id} channel',position=offset,is_private=offset==2,is_nsfw=False,
                slow_mode_delay=0,bitrate=64000 if voice else None,user_limit=25 if voice else None,
                voice_epoch=1 if voice else 0,last_message_id=last,created_at=BASE-timedelta(days=7),updated_at=BASE)
        if table in ('server_members','member_roles','channel_read_states'):
            server,offset=self.member_location(i);user=self.user_index(server,offset)
            if table=='member_roles':
                return dict(member_id=self.id('b',i),role_id=self.id('r',server*4+self.member_role(server,offset)))
            if table=='channel_read_states':
                return dict(user_id=self.id('u',user),channel_id=self.id('c',server*4),
                            last_read_at=BASE+timedelta(days=self.random('read',i)%360))
            return dict(id=self.id('b',i),user_id=self.id('u',user),server_id=self.id('s',server),
                nickname=f'Member {offset}' if offset%4==0 else None,joined_at=BASE-timedelta(days=6),
                is_owner=offset==0,is_muted=offset>1 and offset%17==0,is_deafened=offset>1 and offset%19==0,
                is_banned=False,ban_reason=None)
        if table=='channel_role_permissions':
            server,offset=divmod(i,2)
            return dict(channel_id=self.id('c',server*4+2),role_id=self.id('r',server*4+1+offset),
                        can_view=True,can_send=True)
        if table=='messages':
            server,local=self.message_location(i);slot=self.channel_slot(local);pool=self.pool_size(server)
            roll=self.random('author',i)
            offset=roll%min(3,pool) if slot==2 else 0 if roll%10<5 else roll%pool
            created=self.message_time(i);deleted=local>0 and local%97==0
            edited=local>0 and local%13==0 and not deleted
            parent=None
            if local%4==1:
                for back in range(local-1,max(-1,local-21),-1):
                    if self.channel_slot(back)==slot and not (back>0 and back%97==0):
                        parent=self.id('m',self.message_starts[server]+back);break
            kind='REPLY' if parent else ('JOIN','LEAVE','BOOST','SYSTEM')[local//101%4] if local>0 and local%101==0 else 'DEFAULT'
            return dict(id=self.id('m',i),channel_id=self.id('c',server*4+slot),author_id=self.id('u',self.user_index(server,offset)),
                content=f'{TEXTS[self.random("text",i)%len(TEXTS)]} [#{i}]',type=kind,is_pinned=not deleted and local%89==0,
                is_edited=edited,is_deleted=deleted,reply_to_id=parent,
                nonce=str(uuid.uuid5(uuid.NAMESPACE_URL,self.id('m',i))),created_at=created,
                updated_at=created+timedelta(minutes=10) if deleted else created+timedelta(minutes=1) if edited else created,
                edited_at=created+timedelta(minutes=1) if edited else None,deleted_at=created+timedelta(minutes=10) if deleted else None)
        if table in ('attachments','message_embeds','message_reactions'):
            target=self.message_target(i//3 if table=='message_reactions' else i)
            server,local=self.message_location(target);created=self.message_time(target)+timedelta(seconds=1)
            if table=='message_reactions':
                pool=self.pool_size(server);slot=self.channel_slot(local)
                offset=(self.random('reactor',i)%min(3,pool)) if slot==2 else self.random('reactor',i)%pool
                return dict(id=self.id('q',i),message_id=self.id('m',target),user_id=self.id('u',self.user_index(server,offset)),
                            emoji=EMOJIS[i%3],created_at=created)
            if table=='message_embeds':
                return dict(id=self.id('e',i),message_id=self.id('m',target),title=f'Project update {i}',
                    description='Synthetic link preview for database testing.',url=f'https://example.invalid/posts/{i}',
                    color=0x087CFA,image_url=None,thumbnail_url=None,author_name='Synthetic publisher',
                    author_url='https://example.invalid',footer='Generated fixture',created_at=created)
            ext,mime,kind,width,height,duration=(
                ('png','image/png','IMAGE',32,32,None),('txt','text/plain','FILE',None,None,None),
                ('wav','audio/wav','AUDIO',None,None,1.0),('gif','image/gif','GIF',1,1,None))[i%4]
            channel=self.id('c',server*4+self.channel_slot(local))
            return dict(id=self.id('a',i),message_id=self.id('m',target),filename=f'fixture-{i}.{ext}',content_type=mime,size=len(self.fixtures[ext]),
                r2_key=f'attachments/{channel}/{self.id("a",i)}.{ext}',width=width,height=height,duration=duration,type=kind,created_at=created)
        if table=='friendships':
            a,b=self.friend_pair(i)
            return dict(id=self.id('f',i),user_id=self.id('u',a),friend_id=self.id('u',b),
                status=('ACCEPTED','PENDING','BLOCKED')[i%3],created_at=BASE-timedelta(days=3),updated_at=BASE-timedelta(days=2))
        if table=='direct_messages':
            a,b=self.dm_pair(i);created=BASE+timedelta(milliseconds=(i+1)*YEAR_MS//(self.counts[table]+1))
            deleted=i>0 and i%97==0;edited=i>0 and i%11==0 and not deleted
            parent=i-self.accepted_pairs if i>=self.accepted_pairs and i%3==0 else None
            return dict(id=self.id('d',i),sender_id=self.id('u',a),receiver_id=self.id('u',b),
                content=f'Direct message {i}: {TEXTS[i%len(TEXTS)]}',is_read=i%3!=0,is_deleted=deleted,
                nonce=str(uuid.uuid5(uuid.NAMESPACE_URL,self.id('d',i))),reply_to_id=self.id('d',parent) if parent is not None else None,
                is_edited=edited,edited_at=created+timedelta(seconds=30) if edited else None,r2_key=None,
                created_at=created,updated_at=created+timedelta(seconds=30) if edited else created)
        if table=='direct_message_reactions':
            target=i*3;a,b=self.dm_pair(target)
            return dict(id=self.id('j',i),message_id=self.id('d',target),user_id=self.id('u',a if i%2 else b),
                        emoji=EMOJIS[i%len(EMOJIS)])
        if table=='server_invites':
            # All invites are historical/expired, not publicly usable access codes.
            code=base36((int(self.dataset_id[:7],16)<<22)|i).rjust(10,'0')
            return dict(id=self.id('i',i),code=code,server_id=self.id('s',i),channel_id=self.id('c',i*4),
                creator_id=self.id('u',self.user_index(i)),max_uses=5,uses=5,expires_at=BASE+timedelta(days=2),
                is_temporary=i%2==0,created_at=BASE+timedelta(days=1))
        if table=='refresh_tokens':
            return dict(id=self.id('t',i),user_id=self.id('u',i),token=digest(self.id('t',i)),
                expires_at=BASE+timedelta(days=30),is_revoked=True,user_agent='Synthetic historical session',
                ip_address='127.0.0.1',created_at=BASE)
        if table=='password_reset_tokens':
            return dict(id=self.id('z',i),user_id=self.id('u',i),token_hash=digest(self.id('z',i)),
                expires_at=BASE+timedelta(hours=2),used_at=BASE+timedelta(hours=1),created_at=BASE)
        if table=='voice_sessions':
            return dict(channel_id=self.id('c',i*4+3),session_id=self.id('t',self.user_index(i)),epoch=0)
        if table=='audit_logs':
            server,offset=divmod(i,2)
            return dict(id=self.id('l',i),server_id=self.id('s',server),actor_id=self.id('u',self.user_index(server)),
                action=('SERVER_CREATE','CHANNEL_CREATE')[offset],target_type=('SERVER','CHANNEL')[offset],
                target_id=self.id('s',server) if offset==0 else self.id('c',server*4),
                detail='Synthetic fixture event (not a real security event)',created_at=BASE-timedelta(days=7)+timedelta(seconds=offset))
        raise ValueError(table)
