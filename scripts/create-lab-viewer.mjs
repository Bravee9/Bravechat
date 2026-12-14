import { createRequire } from 'node:module';
import { readFileSync, existsSync, writeFileSync } from 'node:fs';
import { randomBytes } from 'node:crypto';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const root = fileURLToPath(new URL('../', import.meta.url));
const require = createRequire(new URL('../apps/api/package.json', import.meta.url));
Object.assign(process.env, require('dotenv').parse(readFileSync(path.join(root, '.env.lab'))));
const url = new URL(process.env.DATABASE_URL);
if (process.env.NODE_ENV !== 'development' || !['localhost', '127.0.0.1'].includes(url.hostname) || !url.pathname.startsWith('/bravechat_lab')) {
  throw new Error('Viewer setup is restricted to the isolated local lab.');
}
const { PrismaClient } = require('@prisma/client');
const bcrypt = require('bcryptjs');
const db = new PrismaClient();
try {
  const file = path.join(root, '.local/viewer.json');
  const credentials = existsSync(file) ? JSON.parse(readFileSync(file, 'utf8')) : {
    email: 'viewer@bravechat.test', username: 'lab_viewer', password: randomBytes(24).toString('base64url'),
  };
  let user = await db.user.findUnique({ where: { email: credentials.email } });
  if (!user) {
    user = await db.user.create({ data: {
      email: credentials.email, username: credentials.username, displayName: 'Lab Viewer',
      passwordHash: await bcrypt.hash(credentials.password, 12),
    } });
  }
  const datasetAt=process.argv.indexOf('--dataset');
  const dataset=datasetAt>=0?process.argv[datasetAt+1]:null;
  if(datasetAt>=0 && !/^[a-f0-9]{12}$/.test(dataset || '')) throw new Error('Expected a 12-character dataset ID.');
  const limitAt=process.argv.indexOf('--limit');
  const limit=limitAt>=0?Number(process.argv[limitAt+1]):15;
  if(!Number.isInteger(limit) || limit<1 || limit>100) throw new Error('Viewer limit must be between 1 and 100.');
  const description=dataset?`Synthetic full v2: ${dataset};`:'Synthetic lab:';
  const servers = await db.server.findMany({ where: { description: { startsWith: description } }, take: limit, orderBy: { id: 'asc' },
    include:{channels:{where:{isPrivate:false,type:'TEXT'},orderBy:{position:'asc'},take:1,select:{id:true}}} });
  for (const server of servers) {
    const role = await db.role.findFirstOrThrow({ where: { serverId: server.id, name: 'Member', isManaged: true } });
    const member = await db.serverMember.upsert({
      where: { userId_serverId: { userId: user.id, serverId: server.id } },
      create: { userId: user.id, serverId: server.id }, update: {},
    });
    await db.memberRole.upsert({ where: { memberId_roleId: { memberId: member.id, roleId: role.id } },
      create: { memberId: member.id, roleId: role.id }, update: {} });
  }
  // Private local file, deliberately excluded from Git. Never print the password.
  writeFileSync(file, JSON.stringify({ ...credentials, servers: servers.map(({ id, name, channels }) => ({ id, name, channelId:channels[0]?.id })) }, null, 2), { mode: 0o600 });
  console.log(`Viewer ready with the existing Member role in ${servers.length} servers. Credentials: .local/viewer.json`);
} finally {
  await db.$disconnect();
}
