// Node 22+ and Chrome, no packages. Starts plain Python http.server (raw gzip bytes).
import {spawn} from 'node:child_process';
import {mkdirSync, writeFileSync, readFileSync, rmSync} from 'node:fs';
import {resolve, dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {gunzipSync} from 'node:zlib';
const root = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const evidence = resolve(root, 'tools/ask/selftest-evidence');
const profile = resolve(evidence, 'chrome-temp');
mkdirSync(evidence, {recursive:true});
const python = process.env.PYTHON || 'C:/Users/fly12138/.dsh/dsh-runtimes/dsh-primary-runtime/dependencies/python/python.exe';
const chrome = process.env.CHROME || 'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe';
const base = 'http://127.0.0.1:8765/';
const trpgDocs = ['session','season','raw'].flatMap(group => JSON.parse(gunzipSync(readFileSync(resolve(root, 'docs/assets/ft/trpg_'+group+'.json.gz')))));
const server = spawn(python, ['-m','http.server','8765','--bind','127.0.0.1','--directory',resolve(root,'docs')], {windowsHide:true, stdio:'ignore'});
const browser = spawn(chrome, ['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--remote-debugging-port=9229', '--user-data-dir='+profile,'about:blank'], {windowsHide:true, stdio:'ignore'});
const delay = ms => new Promise(r=>setTimeout(r,ms));
let socket;
let serial=0, pending=new Map(), events=[], requests=[], exceptions=[], failures=[], checks=[], results=[];
function assert(value, label) { checks.push({label,pass:!!value}); if (!value) throw new Error(label); }
async function until(fn, label, timeout=30000) {
  const end=Date.now()+timeout;
  while(Date.now()<end) { const v=await fn(); if(v) return v; await delay(100); }
  throw new Error('timeout: '+label);
}
function call(method,params={}) {
  const id=++serial;
  return new Promise((resolve,reject)=>{pending.set(id,{resolve,reject});socket.send(JSON.stringify({id,method,params}));});
}
async function evaluate(expression) {
  const r=await call('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});
  if(r.exceptionDetails) throw new Error(JSON.stringify(r.exceptionDetails));
  return r.result.value;
}
const cases = [
  {q:'希联的意识形态是什么', facts:['人道社会主义'], model:'deepseek-flash'},
  {q:'0号杜丁是谁',facts:['克隆人','蚀血教'], model:'deepseek-chat'},
  {q:'季志原文里关于独立自主的段落',facts:['高冒','独立自主'],model:'deepseek-reasoner',middle:true},
  {q:'都有哪些国家组织',facts:['希望联邦','进化者同盟'],enumer:true},
  {q:'希联和进盟的区别',facts:['希望联邦','进化者同盟']},
  {q:'跑团原始记录里的六根清净台词',facts:['六根清净阿弥陀佛'],raw:true},
  {q:'ZXQ987654321星系量子饼干税率',facts:[],empty:true},
  {q:'希联的意识形态是什么，补查相关人物',facts:['克隆人'],second:true},
  {q:'短团竖棺第五场',facts:[],ordinal:true},
  {q:'第八季人民万岁一共跑了多少场',facts:[],season:true,enumer:true}
];
function sourceList(body) {
  const content=body.messages.at(-1).content;
  const block=content.match(/<资料>\n([\s\S]*?)\n<\/资料>/)?.[1]||'';
  const heads=[...block.matchAll(/^\[(\d+)\] ([^\n]+)\nURL: ([^\n]+)\n/gm)];
  return heads.map((m,i)=>({n:+m[1],title:m[2],url:m[3],text:block.slice(m.index+m[0].length,heads[i+1]?.index??block.length).trim()}));
}
try {
  await until(async()=>{try{return (await fetch(base+'ask.html')).ok;}catch{return false;}},'server');
  let tabs;
  await until(async()=>{try{tabs=await (await fetch('http://127.0.0.1:9229/json')).json();return tabs.length;}catch{return false;}},'Chrome');
  socket=new WebSocket(tabs[0].webSocketDebuggerUrl);
  await new Promise(r=>socket.addEventListener('open',r,{once:true}));
  socket.addEventListener('message',event=>{const msg=JSON.parse(event.data);if(msg.id){const p=pending.get(msg.id);pending.delete(msg.id);msg.error?p.reject(msg.error):p.resolve(msg.result);}else{events.push(msg);if(msg.method==='Network.requestWillBeSent')requests.push(msg.params.request.url);if(msg.method==='Runtime.exceptionThrown')exceptions.push(msg.params);}});
  await call('Page.enable');await call('Runtime.enable');await call('Network.enable');
  const injection=await call('Page.addScriptToEvaluateOnNewDocument',{source:`
    window.testBodies=[];window.testSecond=false;window.testEmpty=false;window.testProtocolLeak=false;window.testThinking=false;
    sessionStorage.setItem('heijiu_ds_key',String.fromCharCode(116,101,115,116));
    var nativeFetch=window.fetch;
    window.fetch=function(url,opts){
      if(String(url)!=='https://api.deepseek.com/chat/completions')return nativeFetch.apply(this,arguments);
      var body=JSON.parse(opts.body);window.testBodies.push(body);
      var answer=window.testSecond?'<<FETCH: 杜丁 | 蚀血教>>':window.testEmpty?'wiki 里没有这一条':'依据资料回答 [1]。';
      var chunks=[JSON.stringify({choices:[{delta:{reasoning_content:'private reasoning fixture'}}]}), ...answer.match(/.{1,3}/g).map(t=>JSON.stringify({choices:[{delta:{content:t}}]})), JSON.stringify({usage:{prompt_tokens:1000,completion_tokens:40}}),'[DONE]'];
      return Promise.resolve(new Response(new ReadableStream({start(controller){let i=0;function next(){if(i===chunks.length){controller.close();return;}controller.enqueue(new TextEncoder().encode('data: '+chunks[i++]+'\\n\\n'));setTimeout(next,10);}next();}}),{headers:{'Content-Type':'text/event-stream'}}));
    };
    document.addEventListener('DOMContentLoaded',()=>new MutationObserver(()=>{let t=document.querySelector('#heijiu-ask')?.textContent||'';if(t.includes('<<FETCH')||t.includes('private reasoning fixture'))window.testProtocolLeak=true;if(t.includes('思考中'))window.testThinking=true;}).observe(document.body,{childList:true,subtree:true,characterData:true}));
  `});
  await call('Page.navigate',{url:base+'ask.html'});
  await until(()=>evaluate('!!document.querySelector(".ha-follow")'),'UI');await delay(500);
  assert(requests.some(x=>x.endsWith('/ft/index.json'))&&!requests.some(x=>x.endsWith('.json.gz')),'startup manifest only, no shards');
  for(const c of cases){
    await evaluate(`document.querySelector('.ha-end').click();window.testBodies=[];window.testSecond=${!!c.second};window.testEmpty=${!!c.empty};document.querySelector('.ha-model').value=${JSON.stringify(c.model||'deepseek-flash')};document.querySelector('.ha-model').dispatchEvent(new Event('change'));document.querySelector('.ha-follow').value=${JSON.stringify(c.q)};document.querySelector('.ha-send').click();`);
    await until(()=>evaluate('window.testBodies.length>0&&!document.querySelector(".ha-send").disabled'),'answer '+c.q,60000);
    const bodies=await evaluate('window.testBodies'), last=bodies.at(-1), sources=sourceList(last), text=sources.map(s=>s.text).join('\n');
    const result={question:c.q,requests:bodies.length,model:last.model,sources,bodies,checks:[]};results.push(result);
    const check=(v,label)=>{result.checks.push({label,pass:!!v});checks.push({label:c.q+': '+label,pass:!!v});};
    check(c.facts.every(f=>text.includes(f)),'key facts in API context');
    check(sources.every((s,i)=>s.n===i+1),'continuous numbering');
    check(new Set(sources.map(s=>s.url)).size===sources.length,'unique sources');
    check(last.model===(c.model||'deepseek-flash'),'model selected');
    if(c.model==='deepseek-reasoner')check(!('temperature'in last),'reasoner omits temperature');
    for(const b of bodies){const block=b.messages.at(-1).content.split('\n问题：')[0];check(block.length<=(c.enumer?24000:16000),'shared character budget');check(sourceList(b).length<=(c.enumer?24:14),'source budget');}
    if(c.second){check(bodies.length===2,'exactly one extra request even repeated protocol');const first=sourceList(bodies[0]);check(sources.length>first.length,'new sources appended');check(first.every((s,i)=>sources[i].url===s.url&&sources[i].n===s.n),'original numbering preserved');}
    if(c.ordinal)check(sources.some(s=>s.url.includes('duan-tuan-shu-guan-05.html')),'Chinese ordinal and long entity query');
    if(c.season)check(sources.some(s=>s.title.includes('第八季')&&s.title.includes('季志')),'Chinese season title');
    if(c.empty)check(sources.length===0,'empty retrieval still calls model');
    if(c.raw)check(sources.some(s=>s.url.includes('/raw/')&&s.text.includes('六根清净')),'raw quote and raw link');
    if(c.middle){const d=trpgDocs.find(d=>d.kind==='季志'&&d.text.includes('独立自主'));check(sources.some(s=>s.url.endsWith(d.path)&&s.text.includes('独立自主'))&&d.text.indexOf('独立自主')>2600,'season middle beyond old 2600 cap');}
    const urlResults=[];
    for(const s of sources){const r=await fetch(s.url);const html=await r.text();urlResults.push({url:s.url,ok:r.ok&&html.includes('<main')});}
    result.urlChecks=urlResults;check(urlResults.every(r=>r.ok),'all source URLs open real pages');
    console.log(JSON.stringify({q:c.q,sources:sources.length,pass:result.checks.every(x=>x.pass)}));
  }
  assert(!(await evaluate('window.testProtocolLeak')),'no protocol or reasoning content displayed during streaming');
  assert(await evaluate('window.testThinking'),'thinking status shown');
  assert(requests.filter(x=>x.endsWith('.json.gz')).length===6,'six cached shards across eight questions');
  await evaluate(`document.querySelector('.ha-model').value='deepseek-reasoner';document.querySelector('.ha-model').dispatchEvent(new Event('change'));`);
  await call('Page.reload');await delay(600);assert(await evaluate(`document.querySelector('.ha-model').value==='deepseek-reasoner'`),'model restored on init');
  // Free search and one-shot use the same full-text retrieval and model settings.
  await evaluate(`window.testBodies=[];document.querySelector('.ha-q').value='六根清净';document.querySelector('.ha-go').click();`);
  await until(()=>evaluate(`!!document.querySelector('.ha-aibtn')`),'free search');
  assert(await evaluate(`Array.from(document.querySelectorAll('.ha-hit')).some(a=>a.href.includes('/raw/'))`),'free search includes raw body-only match');
  await evaluate(`document.querySelector('.ha-aibtn').click()`);
  await until(()=>evaluate(`!!document.querySelector('.ha-oneshot .ha-usage')`),'one shot');
  assert(await evaluate(`window.testBodies[0].model==='deepseek-reasoner'&&!('temperature' in window.testBodies[0])`),'one-shot model and temperature');
  assert(sourceList((await evaluate('window.testBodies'))[0]).some(s=>s.text.includes('六根清净')),'one-shot uses passages');
  // Clear while a slow response is streaming: no stale callbacks or resurrected messages.
  await evaluate(`window.testBodies=[];document.querySelector('.ha-follow').value='杜丁是谁';document.querySelector('.ha-send').click();`);
  await until(()=>evaluate('window.testBodies.length>0'),'in-flight call');
  await evaluate(`document.querySelector('.ha-end').click()`);await delay(400);
  assert(await evaluate(`document.querySelectorAll('.ha-chat .ha-msg').length===1&&!document.querySelector('.ha-send').disabled`),'clear invalidates active answer');
  await evaluate('window.testBodies=[]');
  // Optional second round disabled; the protocol must remain invisible.
  await evaluate(`window.testSecond=true;document.querySelector('.ha-second').checked=false;document.querySelector('.ha-follow').value='杜丁';document.querySelector('.ha-send').click();`);
  await until(()=>evaluate('window.testBodies.length>0&&!document.querySelector(".ha-send").disabled'),'disabled second round');
  assert(await evaluate('window.testBodies.length===1&&!window.testProtocolLeak'),'second round toggle honored');
  // Unsupported gzip gracefully falls back to HTML and still answers.
  const unsupported=await call('Page.addScriptToEvaluateOnNewDocument',{source:'window.DecompressionStream=undefined;'});
  await call('Page.reload');await delay(600);
  await evaluate(`document.querySelector('.ha-follow').value='杜丁是谁';document.querySelector('.ha-send').click();`);
  await until(()=>evaluate('window.testBodies.length>0&&!document.querySelector(".ha-send").disabled'),'fallback',60000);
  const fallback=await evaluate('window.testBodies');
  assert(sourceList(fallback[0]).some(s=>s.text.includes('克隆人')),'unsupported decompressor HTML context');
  assert(await evaluate(`document.querySelector('.ha-ft-warning').textContent.includes('回退')`),'fallback warning visible');
  await call('Page.removeScriptToEvaluateOnNewDocument',{identifier:unsupported.identifier});
  // HTTP-decoded shard despite a gzip header, including the old host ID.
  const decoded=await call('Page.addScriptToEvaluateOnNewDocument',{source:`
    var savedFetch=window.fetch;
    window.fetch=function(url,opts){if(String(url).endsWith('/huaxu_entry.json.gz'))return Promise.resolve(new Response(JSON.stringify([{site:'huaxu',path:'entry/test.html',title:'decoded-fixture',kind:'花絮',tags:[],text:'独特探针事实：浏览器自动解压。'}]),{headers:{'Content-Encoding':'gzip'}}));return savedFetch.apply(this,arguments);};
    document.addEventListener('DOMContentLoaded',()=>{let host=document.getElementById('heijiu-ask');if(host)host.id='heijiu-chat';});
  `});
  await call('Page.reload');await delay(600);
  await evaluate(`document.querySelector('.ha-follow').value='独特探针事实';document.querySelector('.ha-send').click();`);
  await until(()=>evaluate('window.testBodies.length>0&&!document.querySelector(".ha-send").disabled'),'decoded shard');
  assert(sourceList((await evaluate('window.testBodies'))[0]).some(s=>s.text.includes('浏览器自动解压')),'HTTP-decoded gzip header handled');
  assert(await evaluate(`!!document.querySelector('#heijiu-chat .ha-follow')`),'legacy host mounts');
  await call('Page.removeScriptToEvaluateOnNewDocument',{identifier:decoded.identifier});
  await call('Network.setBlockedURLs',{urls:['*assets/ft/*.json.gz']});
  await call('Page.reload');await delay(600);
  await evaluate(`document.querySelector('.ha-follow').value='杜丁是谁';document.querySelector('.ha-send').click();`);
  await until(()=>evaluate('window.testBodies.length>0&&!document.querySelector(".ha-send").disabled'),'network fallback');
  assert(sourceList((await evaluate('window.testBodies'))[0]).some(s=>s.text.includes('克隆人')),'failed shards preserve HTML answers');
  await call('Network.setBlockedURLs',{urls:[]});
  for(const width of [390,1280]){
    await call('Emulation.setDeviceMetricsOverride',{width,height:900,deviceScaleFactor:1,mobile:width===390});
    assert(await evaluate('document.documentElement.scrollWidth<=innerWidth'),'layout width '+width);
    const shot=await call('Page.captureScreenshot',{format:'png'});writeFileSync(resolve(evidence,'ask-'+width+'.png'),Buffer.from(shot.data,'base64'));
  }
  assert(exceptions.length===0,'no uncaught JS errors');
  const failed=checks.filter(c=>!c.pass);
  writeFileSync(resolve(evidence,'browser.json'),JSON.stringify({status:failed.length?'FAIL':'PASS',checks,results,requests,exceptions,fallback},null,2));
  console.log(JSON.stringify({status:failed.length?'FAIL':'PASS',checks:checks.length,failed},null,2));
  if(failed.length)process.exitCode=1;
}catch(error){writeFileSync(resolve(evidence,'browser.json'),JSON.stringify({status:'FAIL',error:String(error),checks,results,exceptions},null,2));console.error(error);process.exitCode=1;}
finally{if(socket?.readyState===1){try{await call('Browser.close');}catch{}socket.close();}browser.kill();server.kill();await delay(700);try{rmSync(profile,{recursive:true,force:true});}catch{}}
