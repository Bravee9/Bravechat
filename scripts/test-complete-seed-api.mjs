import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {readFileSync,writeFileSync} from 'node:fs';
import {randomUUID} from 'node:crypto';
const require=createRequire(new URL('../apps/api/package.json',import.meta.url));
Object.assign(process.env,require('dotenv').parse(readFileSync(new URL('../.env.lab',import.meta.url))));
const url=new URL(process.env.DATABASE_URL);
if(!['localhost','127.0.0.1'].includes(url.hostname)||!url.pathname.startsWith('/bravechat_lab'))throw new Error('Local lab only.');
require('tsx/cjs');
const {PrismaClient}=require('@prisma/client');
const {dmInclude,serializeMessage}=require('./src/services/conversation.ts');
const db=new PrismaClient();
const dataset=process.argv[2];
if(!/^[a-f0-9]{12}$/.test(dataset||''))throw new Error('Pass the complete dataset ID.');
const prefix='g2'+dataset;
const base='http://localhost:4100/api';
const cookies=new Map();
let userId;
async function call(method,path,body){
  const response=await fetch(base+path,{method,headers:{Origin:'http://localhost:3100',
    Cookie:[...cookies].map(([k,v])=>`${k}=${v}`).join('; '),...(body===undefined?{}:{'Content-Type':'application/json'})},
    body:body===undefined?undefined:JSON.stringify(body),signal:AbortSignal.timeout(15000)});
  for(const header of response.headers.getSetCookie()){const [pair]=header.split(';');const at=pair.indexOf('=');cookies.set(pair.slice(0,at),pair.slice(at+1));}
  return {status:response.status,body:await response.json()};
}
try{
  const channel=await db.channel.findFirstOrThrow({where:{id:{startsWith:prefix},isPrivate:false,type:'TEXT',messages:{some:{isDeleted:false,reactions:{some:{}}}}},orderBy:{id:'asc'}});
  const tag=randomUUID().replaceAll('-','').slice(0,12);
  const registration=await call('POST','/auth/register',{email:`seed_${tag}@example.test`,username:`seed_${tag}`,password:'Test-'+randomUUID()});
  assert.equal(registration.status,201,JSON.stringify(registration.body));userId=registration.body.data.user.id;
  const role=await db.role.findFirstOrThrow({where:{serverId:channel.serverId,name:'Member'}});
  const member=await db.serverMember.create({data:{serverId:channel.serverId,userId}});
  await db.memberRole.create({data:{memberId:member.id,roleId:role.id}});
  const result=await call('GET',`/channels/${channel.id}/messages?limit=100`);
  assert.equal(result.status,200,JSON.stringify(result.body));
  const messages=result.body.data.messages;
  assert.ok(messages.some(m=>m.reactions.length>0),'Generated reactions must reach the API DTO');
  assert.ok(messages.some(m=>m.attachments.length>0),'Generated attachment metadata must reach the API DTO');
  assert.ok(messages.some(m=>m.replyTo),'Generated replies must reach the API DTO');
  assert.ok(messages.some(m=>m.isEdited),'Edited records must be represented');
  for(const message of messages){
    assert.ok(message.author.id.startsWith(prefix));
    for(const reaction of message.reactions)assert.equal(reaction.count,reaction.userIds.length);
    for(const attachment of message.attachments)assert.ok(attachment.size>0 && attachment.filename);
  }
  const privateChannel=await db.channel.findFirstOrThrow({where:{serverId:channel.serverId,isPrivate:true}});
  assert.equal((await call('GET',`/channels/${privateChannel.id}/messages`)).status,404);
  assert.equal((await call('DELETE',`/messages/${messages[0].id}`)).status,403);
  const dm=await db.directMessage.findFirstOrThrow({where:{id:{startsWith:prefix},isDeleted:false,replyToId:{not:null},reactions:{some:{}}},include:dmInclude});
  const dto=await serializeMessage({},dm);
  assert.ok(dto.replyTo && dto.reactions.length>0 && dto.senderId!==dto.receiverId);
  assert.equal((await call('GET',`/messages/dm/${dm.senderId}?read=false`)).body.data.messages.length,0);
  const synthetic=await db.user.findFirstOrThrow({where:{id:{startsWith:prefix}}});
  const rejected=await call('POST','/auth/login',{email:synthetic.email,password:'not-a-valid-fixture-password'});
  assert.equal(rejected.status,401);
  const report={passed:true,dataset_id:dataset,checks:['generated reactions, attachments and replies through real API',
    'private channel and moderation denied to Member','generated DM reply/reaction DTO',
    'other users DM history not exposed','synthetic credential cannot authenticate']};
  writeFileSync(new URL('../.local/complete-seed-api-report.json',import.meta.url),JSON.stringify(report,null,2));
  console.log(JSON.stringify(report,null,2));
}finally{
  if(userId){
    await db.messageReaction.deleteMany({where:{userId}});
    await db.message.deleteMany({where:{authorId:userId}});
    await db.user.deleteMany({where:{id:userId}});
  }
  await db.$disconnect();
}
