import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createServer } from 'node:http';
import { execFileSync, spawn } from 'node:child_process';
import { setTimeout as delay } from 'node:timers/promises';

const dex = execFileSync('unzip',['-p','Personal-Notebook-Plus-1.1.apk','classes.dex']);
const start = dex.indexOf('<!doctype html>'), end = dex.indexOf('</html>',start);
assert(start > 0 && end > start);
const html = dex.subarray(start,end+7);
const server = createServer((_,res)=>{res.setHeader('Content-Type','text/html; charset=utf-8');res.end(html)});
await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
const profile = mkdtempSync(join(tmpdir(),'notebook-browser-'));
const chrome = spawn('google-chrome',['--headless=new','--no-sandbox','--disable-dev-shm-usage','--disable-gpu','--remote-debugging-port=0','--user-data-dir='+profile,'about:blank'],{stdio:'ignore'});
let ws;
try {
  let port;
  for(let i=0;i<150&&!port;i++){
    try { port=Number(readFileSync(join(profile,'DevToolsActivePort'),'utf8').split('\n')[0]); } catch {await delay(100)}
  }
  assert(port,'Chromium should be running');
  const pages=await(await fetch('http://127.0.0.1:'+port+'/json/list')).json();
  ws=new WebSocket(pages.find(p=>p.type==='page').webSocketDebuggerUrl);
  await new Promise((resolve,reject)=>{ws.onopen=resolve;ws.onerror=reject});
  let counter=0;
  const pending=new Map();
  ws.onmessage=e=>{let reply=JSON.parse(e.data);if(pending.has(reply.id)){const [resolve,reject]=pending.get(reply.id);pending.delete(reply.id);if(reply.error)reject(Error(JSON.stringify(reply.error)));else resolve(reply.result)}};
  const cdp=(method,params={})=>new Promise((resolve,reject)=>{let id=++counter;pending.set(id,[resolve,reject]);ws.send(JSON.stringify({id,method,params}))});
  async function run(expression){
    const r=await cdp('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true,userGesture:true});
    if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);
    return r.result.value;
  }
  async function expect(expr,label){
    for(let i=0;i<120;i++){if(await run('!!('+expr+')'))return;await delay(50)}
    throw Error(label+' • '+JSON.stringify(await run('({screen:document.body.innerText.slice(0,120),pin:document.querySelector("[data-a=readerPin]")?.outerHTML.slice(0,190),active:document.activeElement?.id,trace:window.qaTrace?.slice(-12),error:document.getElementById("toast")?.innerText})')));
  }
  async function touchXY(x,y){
    await cdp('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x,y}]});
    await cdp('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
    await delay(120);
  }
  async function tap(sel){
    const p=await run('(()=>{const e=document.querySelector('+JSON.stringify(sel)+');if(!e)return null;e.scrollIntoView({block:"nearest"});const b=e.getBoundingClientRect();return [b.x+b.width/2, Math.min(innerHeight-5,b.y+Math.min(b.height/2,24))]})()');
    assert(p,'Missing '+sel);await touchXY(...p);
  }
  const action=a=>tap('[data-a="'+a+'"]'), card='[data-a^="open:"]';
  const readerOnly='document.querySelector("#readBody") && !document.querySelector(".readScreen input,.readScreen textarea,.readScreen [contenteditable=true]") && !document.activeElement.isContentEditable && !/^(INPUT|TEXTAREA)$/.test(document.activeElement.tagName)';
  await cdp('Emulation.setDeviceMetricsOverride',{width:390,height:740,deviceScaleFactor:1,mobile:true});
  await cdp('Emulation.setTouchEmulationEnabled',{enabled:true});
  await cdp('Page.navigate',{url:'http://127.0.0.1:'+server.address().port+'/'});
  await expect('document.querySelector("[data-a=new]")','Home');
  await run('window.qaTrace=[];for(const evt of ["pointerdown","pointerup","click"]){document.addEventListener(evt,e=>window.qaTrace.push([evt,e.target.closest("[data-a]")?.dataset.a||e.target.id||e.target.tagName]),true)}');
  await action('new');await action('write');
  await expect('document.activeElement.id==="write"','New note opens an editor');
  await run('document.getElementById("title").value="Long test"; const wr=document.getElementById("write"); wr.textContent=Array.from({length:350},(_,i)=>"Paragraph "+i+". Reader scroll.").join("\\n"); wr.dispatchEvent(new InputEvent("input",{bubbles:true}))');
  await action('save');await expect('document.querySelector('+JSON.stringify(card)+')','Saved card');
  await tap(card);await expect(readerOnly,'Read-only on open');
  await tap('.readTitle');await tap('#readBody');await expect(readerOnly,'Tapping title and body leaves focus outside an editor');
  await cdp('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:190,y:600}]});
  for(let y=570;y>200;y-=25){await cdp('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:190,y}]});await delay(18)}
  await cdp('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
  await expect('document.querySelector("#readPad").scrollTop>40','Real touch scroll');
  await expect(readerOnly,'Scrolling leaves the keyboard target disabled');
  // Wait until the native inertial scroll finishes before sending a separate gesture to a toolbar button.
  for(let i=0,last=-1;i<50;i++){let y=await run('document.getElementById("readPad").scrollTop');if(y===last)break;last=y;await delay(100)}
  await action('readerPin');await expect('document.querySelector("[data-a=readerPin].sel")','Pin');
  await expect(readerOnly,'Pin keeps reading mode');
  assert(await run('document.querySelector("[data-a=readerEdit]").previousElementSibling.id==="readPin"'),'Pencil sits next to the pin');
  await action('readerEdit');await expect('document.activeElement.id==="write" && document.activeElement.isContentEditable','Pencil opens the editor');
  await run('const entry=document.getElementById("write");entry.innerText="Edited text";entry.dispatchEvent(new InputEvent("input",{bubbles:true}))');
  await action('save');await expect(readerOnly,'Saving returns to reading mode');
  assert.equal(await run('document.querySelector("#readBody").innerText.trim()'),'Edited text');
  await action('back');await action('search');await expect('document.activeElement.id==="query"','Search keyboard entry');
  await tap(card);await expect(readerOnly,'Search input loses focus on opening a note');
  await action('back');await run('if(search)handle("endSearch")');
  await action('new');await action('todo');
  await run('const taskField=document.getElementById("i0");taskField.value="Task one";taskField.dispatchEvent(new InputEvent("input",{bubbles:true}))');
  await action('save');await expect('document.querySelectorAll('+JSON.stringify(card)+').length>=2','Checklist saved');
  await run('handle("open:"+notes.find(n=>n.type==="task").id)');
  await tap('.readTaskText');await expect(readerOnly,'Checklist text stays read-only');await action('readerEdit');
  await expect('document.activeElement.id==="i0"','Checklist pencil opens task field');
  await action('save');await expect(readerOnly,'Checklist saves to reading mode');
  await action('back');
  await run('(async()=>{let n=notes.find(n=>n.title==="Long test");let salt=base(crypto.getRandomValues(new Uint8Array(16)));let key=await keyFor("demo-pass-test",salt);let locked=await encrypt(n,{key,salt});await put(locked);await handle("open:"+n.id)})()');
  await expect('document.getElementById("pw")','Password dialog');await run('document.getElementById("pw").value="demo-pass-test"');await action('confirm');
  await expect(readerOnly,'Unlocked note opens in reading mode');await action('readerPin');
  await expect('notes.find(n=>n.lock)?.lock && !notes.find(n=>n.lock).text','Pinning retains encrypted content');
  await run('window.appPause()');await expect('!document.querySelector("#readBody")','Private reader closes on background');
  console.log('PASS: create, touch-to-read, real scrolling, pin, adjacent pencil, edit/save/reopen, search focus, checklist and encrypted note background.');
} finally {
  if(ws)ws.close();chrome.kill('SIGKILL');server.close();
  await delay(200);rmSync(profile,{recursive:true,force:true,maxRetries:3,retryDelay:100});
}
