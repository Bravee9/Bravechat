// Browser integration test against our own local application and isolated profile.
import assert from 'node:assert/strict';
import { readFileSync, mkdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import puppeteer from 'puppeteer-core';
const viewer = JSON.parse(readFileSync(new URL('../.local/viewer.json', import.meta.url),'utf8'));
const executablePath = process.env.CHROME_PATH || 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe';
const screenshot = new URL('../.local/screenshots/synthetic-chat.png',import.meta.url);
mkdirSync(new URL('../.local/screenshots',import.meta.url),{recursive:true});
const browser = await puppeteer.launch({ executablePath, headless:true, defaultViewport:{width:1440,height:900},
  args:['--no-first-run','--no-default-browser-check'] });
let page;
try {
  page = await browser.newPage();
  page.on('requestfailed',(request)=>{if(request.url().includes('/api/')) console.log('API request failed:',request.url(),request.failure()?.errorText);});
  await page.goto('http://localhost:3100/login',{waitUntil:'networkidle2',timeout:60000});
  await page.waitForSelector('#login-email',{timeout:30000});
  const essentialCookies = await page.$('#cookie-decline');
  if(essentialCookies) await essentialCookies.click();
  await page.type('#login-email',viewer.email,{delay:20});
  await page.type('#login-password',viewer.password,{delay:20});
  await Promise.all([
    page.waitForNavigation({waitUntil:'domcontentloaded',timeout:60000}),
    page.click('#login-submit'),
  ]);
  assert.ok(page.url().includes('/channels/'),'Login must complete using the existing form and real session');
  const server = viewer.servers[0];
  const channelId=server.channelId || server.id;
  const incoming = page.waitForResponse((response)=>response.url().includes(`/channels/${channelId}/messages`) && response.status()===200,{timeout:60000});
  await page.goto(`http://localhost:3100/channels/${server.id}/${channelId}`,{waitUntil:'domcontentloaded',timeout:60000});
  const response = await incoming;
  const data = (await response.json()).data;
  assert.ok(data.messages.length>0);
  const content = data.messages.at(-1).content;
  await page.waitForFunction((text)=>document.body.innerText.includes(text),{timeout:30000},content);
  await page.screenshot({path:path.normalize(screenshot.pathname.replace(/^\/([A-Za-z]:)/,'$1')),fullPage:false});
  writeFileSync(new URL('../.local/web-integration-report.json',import.meta.url),JSON.stringify({passed:true,
    checks:['normal UI login','real backend session','imported server/channel route','API messages rendered in chat'],
    rendered_messages:data.messages.length,screenshot:'.local/screenshots/synthetic-chat.png'},null,2));
  console.log(`PASS normal login and imported chat rendering (${data.messages.length} messages). Screenshot: .local/screenshots/synthetic-chat.png`);
} catch(error) {
  if(page){
    await page.screenshot({path:new URL('../.local/screenshots/web-failure.png',import.meta.url).pathname.replace(/^\/([A-Za-z]:)/,'$1')});
    console.error('Page:',page.url(),await page.evaluate(()=>document.body.innerText.slice(-1800)));
  }
  throw error;
} finally {
  await browser.close();
}
