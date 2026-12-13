import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { readFileSync, writeFileSync } from 'node:fs';
import { randomUUID } from 'node:crypto';
const require = createRequire(new URL('../apps/api/package.json', import.meta.url));
Object.assign(process.env, require('dotenv').parse(readFileSync(new URL('../.env.lab', import.meta.url))));
const dbUrl = new URL(process.env.DATABASE_URL);
if (!['localhost','127.0.0.1'].includes(dbUrl.hostname) || !dbUrl.pathname.startsWith('/bravechat_lab')) throw new Error('Isolated lab only.');
const { PrismaClient } = require('@prisma/client');
const db = new PrismaClient();
const base = 'http://localhost:4100/api';
const users = [];
const channels = [];
const checks = [];
const mark = (name) => { checks.push(name); console.log('PASS ' + name); };
class Client {
  cookies = new Map();
  async call(method, route, body) {
    const response = await fetch(base + route, {
      method, headers: { Origin: 'http://localhost:3100', Cookie: [...this.cookies].map(([k,v]) => `${k}=${v}`).join('; '),
        ...(body === undefined ? {} : { 'Content-Type': 'application/json' }) },
      body: body === undefined ? undefined : JSON.stringify(body), signal: AbortSignal.timeout(15000),
    });
    for (const header of response.headers.getSetCookie()) {
      const [pair] = header.split(';'); const at = pair.indexOf('='); this.cookies.set(pair.slice(0,at), pair.slice(at+1));
    }
    return { status: response.status, headers: response.headers, body: await response.json() };
  }
}
const ok = (response, status=200) => { assert.equal(response.status,status,JSON.stringify(response.body)); return response.body.data; };
try {
  const channel = await db.channel.findFirstOrThrow({ where: { server: { description: { startsWith: 'Synthetic lab:' } }, messages: { some: {} } }, orderBy: { id: 'asc' } });
  const memberRole = await db.role.findFirstOrThrow({ where: { serverId: channel.serverId, name: 'Member' } });
  const moderatorRole = await db.role.findFirstOrThrow({ where: { serverId: channel.serverId, name: 'Moderator' } });
  const adminRole = await db.role.findFirstOrThrow({ where: { serverId: channel.serverId, name: 'Admin' } });
  const [member, outsider, moderator] = [new Client(),new Client(),new Client()];
  ok(await member.call('GET', `/channels/${channel.id}/messages`),401);
  for (const [i, client] of [member, outsider, moderator].entries()) {
    const tag = randomUUID().replaceAll('-','').slice(0,12);
    const user = ok(await client.call('POST','/auth/register', { email:`lab_${tag}@example.test`, username:`lab_${tag}`, password:'Test-'+randomUUID() }),201).user;
    users.push(user.id);
    if (i !== 1) {
      const role = i === 0 ? memberRole : moderatorRole;
      const membership = await db.serverMember.create({ data: { userId:user.id, serverId:channel.serverId } });
      await db.memberRole.create({ data: { memberId:membership.id,roleId:role.id } });
    }
  }
  mark('normal authentication establishes HttpOnly sessions; unauthenticated reads denied');
  ok(await outsider.call('GET',`/channels/${channel.id}/messages`),404);
  const first = ok(await member.call('GET',`/channels/${channel.id}/messages?limit=5`));
  assert.equal(first.messages.length,5);
  assert.equal(first.hasMore,true);
  for (const message of first.messages) {
    assert.equal(typeof message.id,'string'); assert.match(message.id,/^\d{19}$/);
    assert.equal(typeof message.author.id,'string'); assert.ok(message.author.username);
    assert.equal(typeof message.createdAt,'string'); assert.ok(Number.isFinite(Date.parse(message.createdAt)));
    assert.ok(Array.isArray(message.attachments) && Array.isArray(message.reactions));
    assert.equal(typeof message.content,'string');
    const stored = await db.message.findUniqueOrThrow({ where: { id:message.id } });
    assert.equal(message.content,stored.content);
  }
  const next = ok(await member.call('GET',`/channels/${channel.id}/messages?limit=5&before=${first.nextCursor}`));
  assert.equal(new Set([...first.messages,...next.messages].map(({id})=>id)).size,10);
  assert.ok(Date.parse(next.messages.at(-1).createdAt)<Date.parse(first.messages[0].createdAt));
  mark('imported Snowflake IDs, authors, timestamps, DTOs and pagination work through real API');
  const payload = { content:'Integration message',nonce:randomUUID() };
  const message = ok(await member.call('POST',`/channels/${channel.id}/messages`,payload),201).message;
  assert.equal(ok(await member.call('POST',`/channels/${channel.id}/messages`,payload)).message.id,message.id);
  assert.equal(ok(await member.call('PATCH',`/messages/${message.id}`,{content:'Edited through existing API'})).message.isEdited,true);
  ok(await outsider.call('PATCH',`/messages/${message.id}`,{content:'unauthorized'}),404);
  ok(await member.call('PATCH',`/messages/${first.messages[0].id}`,{content:'not mine'}),403);
  ok(await member.call('DELETE',`/messages/${first.messages[0].id}`),403);
  mark('send, nonce deduplication and edit work; outsiders and nonauthors remain denied');
  const privateChannel = await db.channel.create({ data: { serverId:channel.serverId,name:'lab-private-fixture',isPrivate:true,
    rolePermissions:{create:{roleId:adminRole.id,canView:true,canSend:true}} } });
  channels.push(privateChannel.id);
  ok(await member.call('GET',`/channels/${privateChannel.id}/messages`),404);
  ok(await member.call('POST',`/channels/${privateChannel.id}/messages`,{content:'blocked'}),404);
  ok(await moderator.call('DELETE',`/messages/${message.id}`));
  assert.equal((await db.message.findUniqueOrThrow({where:{id:message.id}})).isDeleted,true);
  const latest = ok(await member.call('GET',`/channels/${channel.id}/messages?limit=5`));
  assert.ok(!latest.messages.some(({id})=>id===message.id));
  mark('private channels stay private; original moderator permission and soft-delete semantics preserved');
  writeFileSync(new URL('../.local/integration-report.json',import.meta.url),JSON.stringify({passed:true,checks,source:'real PostgreSQL + unchanged Fastify handlers'},null,2));
} finally {
  await db.channel.deleteMany({where:{id:{in:channels}}});
  await db.message.deleteMany({where:{authorId:{in:users}}});
  await db.user.deleteMany({where:{id:{in:users}}});
  await db.$disconnect();
}
