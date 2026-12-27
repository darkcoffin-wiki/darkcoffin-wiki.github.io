// Node 22+ and Chrome, no packages. Starts plain Python http.server (raw gzip bytes).
import {spawn} from 'node:child_process';
import {mkdirSync, writeFileSync, readFileSync, rmSync} from 'node:fs';
import {resolve, dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {gunzipSync} from 'node:zlib';
const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const evidence = resolve(root, 'tools/ft-evidence');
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
async function navigate(path, width=390) {
  await call('Emulation.setDeviceMetricsOverride',{width,height:width===390?844:900,deviceScaleFactor:1,mobile:width===390});
  const start=events.length;
  await call('Page.navigate',{url:base+path});
  await until(()=>events.slice(start).some(x=>x.method==='Page.loadEventFired'),'page load');
  await until(()=>evaluate('!!document.getElementById("q")'),'search field');
  await delay(350);
}
async function input(term, complete=true) {
  await evaluate(`(()=>{let q=document.getElementById('q');q.value=${JSON.stringify(term)};q.dispatchEvent(new Event('input',{bubbles:true}));})()`);
  if (complete) await delay(300);
  if(term && complete) await until(()=>evaluate(`!document.getElementById('q-results').textContent.includes('正在加载正文')`),'query '+term);
}
const readPanel = `(()=>{let b=document.getElementById('q-results'),r=b.getBoundingClientRect();return {status:b.querySelector('.q-status')?.textContent,hidden:b.hidden,left:r.left,right:r.right,width:innerWidth,scroll:document.documentElement.scrollWidth,rows:[...b.querySelectorAll('a')].map(a=>({title:a.childNodes[0].textContent,href:a.getAttribute('href'),snippet:a.querySelector('.q-snippet')?.textContent,marks:[...a.querySelectorAll('mark')].map(m=>m.textContent)}))};})()`;
try {
  await until(async()=>{try{const response=await fetch(base+'trpg/index.html');await response.arrayBuffer();return response.ok;}catch{return false;}},'HTTP server startup');
  let tabs;
  await until(async()=>{try{tabs=await (await fetch('http://127.0.0.1:9229/json')).json(); return tabs.length;}catch{return false;}},'Chrome startup');
  socket=new WebSocket(tabs[0].webSocketDebuggerUrl);
  await new Promise(r=>socket.addEventListener('open',r,{once:true}));
  socket.addEventListener('message', event=>{
    const msg=JSON.parse(event.data);
    if(msg.id) { const p=pending.get(msg.id); pending.delete(msg.id); msg.error?p.reject(msg.error):p.resolve(msg.result); }
    else {
      events.push(msg);
      if(msg.method==='Network.requestWillBeSent') requests.push(msg.params.request.url);
      if(msg.method==='Runtime.exceptionThrown') exceptions.push(msg.params);
      if(msg.method==='Log.entryAdded' && msg.params.entry.level==='error') failures.push(msg.params.entry);
    }
  });
  await call('Page.enable');await call('Runtime.enable');await call('Network.enable');await call('Log.enable');
  await call('Network.setCacheDisabled',{cacheDisabled:true});
  for(const width of [390,1280]) {
    for(const [site,terms] of [['trpg',['顺风车','六根','竖棺']],['huaxu',['竖棺']],['lore',['细胞']],['report',['官僚']]]) {
      const start=requests.length;
      await navigate(site+'/index.html',width);
      assert(!requests.slice(start).some(u=>u.includes('/assets/ft/')),`${width} ${site}: no FT before input`);
      assert(await evaluate(`document.getElementById('q-results').hidden && !document.querySelector('.q-snippet')`),`${width} ${site}: no FT rendered before input`);
      for(const term of terms) {
        await input(term);
        const panel=await evaluate(readPanel);
        results.push({width,site,term,...panel});
        assert(panel.rows.length>0,`${width} ${site} ${term}: results`);
        assert(panel.rows.some(x=>x.marks.includes(term)),`${width} ${site} ${term}: context marked`);
        assert(panel.left>=0 && panel.right<=width && panel.scroll<=width,`${width} ${site}: no horizontal overflow`);
        if(site==='trpg' && term==='顺风车') assert(panel.rows.some(x=>x.title==='第一季·星灯之谜 第2场' && x.href.includes('session/di-yi-ji-xing-deng-zhi-mi-02.html')), 'required session result');
        if(site==='trpg' && term==='六根') assert(panel.rows.some(x=>x.href.includes('raw/')), 'raw record result');
        if (site==='trpg') {
          const paths = new Set(panel.rows.map(r=>r.href.split('#')[0]));
          const matches = d => (d.title+' '+d.tags.join(' ')+' '+d.text).includes(term);
          const readingHits = new Set(trpgDocs.filter(d=>!d.session && matches(d)).map(d=>d.path));
          assert(!trpgDocs.some(d=>d.session && readingHits.has(d.session) && paths.has(d.path)),`${width} ${term}: raw/read deduplication`);
          if(term==='六根') assert(trpgDocs.some(d=>d.session && matches(d) && !readingHits.has(d.session) && paths.has(d.path)),`${width}: raw-only content retained`);
        }
      }
      const ftRequests=requests.slice(start).filter(u=>u.endsWith('.json.gz'));
      assert(ftRequests.length===(site==='trpg'?3:1) && ftRequests.every(u=>u.includes('/'+site+'_')),`${width} ${site}: scoped requests and cache`);
      const panel=await evaluate(readPanel);
      const target=panel.rows.find(x=>x.marks.length)?.href;
      assert(target,'clickable marked result');
      await evaluate(`document.querySelector('#q-results a[href='+CSS.escape(${JSON.stringify(target)})+']').click()`);
      await until(()=>evaluate('location.href').then(u=>!u.endsWith('/index.html')),'result navigation');
      await until(()=>evaluate('document.readyState === "complete"'),'result loaded');
      assert(await evaluate(`!!document.querySelector('article, main') && !document.title.includes('Error response')`),`${site}: clicked page exists`);
    }
  }
  // Deep page relative paths, AND and case folding; original title/frag links preserved.
  await navigate('trpg/session/di-yi-ji-xing-deng-zhi-mi-02.html');
  await input('顺风车 星灯');
  assert((await evaluate(readPanel)).rows.some(x=>x.href==='../session/di-yi-ji-xing-deng-zhi-mi-02.html'),'nested path and AND');
  await input('THE HIGHEST');const upper=await evaluate(readPanel);
  await input('the highest');assert((await evaluate(readPanel)).status===upper.status,'case insensitive');
  await input('第一季');assert((await evaluate(readPanel)).rows.some(x=>x.title.includes('第一季')),'original title search');
  await input('');assert((await evaluate(readPanel)).hidden,'empty input hidden');
  for (const term of ['<script>alert(1)</script>', '<>&"\'', '.*[a]']) {
    await input(term);
    assert(await evaluate(`!document.querySelector('#q-results script, #q-results img')`),'special character query stays text: '+term);
  }
  // Synthetic unsafe index strings must remain text, including snippets.
  const injection=await call('Page.addScriptToEvaluateOnNewDocument',{source:`const realFetch=window.fetch;window.fetch=(u,...args)=>String(u).endsWith('search.json')?Promise.resolve(new Response(JSON.stringify({entries:[{id:'entry/safe',title:'<img src=x onerror=alert(1)>',kind:'<b>&',tags:[]}]}))):realFetch(u,...args);`});
  await navigate('huaxu/index.html');await input('<img');
  assert(await evaluate(`document.querySelector('#q-results a').textContent.includes('<img') && !document.querySelector('#q-results img, #q-results b')`),'HTML escaped');
  await call('Page.removeScriptToEvaluateOnNewDocument',{identifier:injection.identifier});
  // Exercise escaped body snippets and the already HTTP-decoded gzip response path.
  const unsafeText = '<img src=x onerror=alert(1)> & <script>alert(1)</script>';
  const decoded=await call('Page.addScriptToEvaluateOnNewDocument',{source:`const nativeFetch=window.fetch;window.fetch=(u,...args)=>String(u).endsWith('huaxu_entry.json.gz')?Promise.resolve(new Response(JSON.stringify([{id:'entry/test',path:'entry/test.html',title:'fixture',kind:'test',site:'huaxu',tags:[],text:${JSON.stringify(unsafeText)}}]))):nativeFetch(u,...args);`});
  await navigate('huaxu/index.html');await input('<img');
  assert(await evaluate(`document.querySelector('.q-snippet').textContent.includes('<img') && document.querySelector('.q-snippet mark').textContent === '<img' && !document.querySelector('#q-results img, #q-results script')`),'HTTP-decoded shard and unsafe body snippet escaped');
  await call('Page.removeScriptToEvaluateOnNewDocument',{identifier:decoded.identifier});
  // Simulated offline shard failure: network errors are expected; uncaught JS errors are not.
  await call('Network.setBlockedURLs',{urls:['*assets/ft/*.json.gz']});
  await navigate('trpg/index.html');await input('第一季');
  let panel=await evaluate(readPanel);
  assert(panel.status.includes('正文加载失败') && panel.rows.length>0,'failed shard preserves title results');
  await call('Network.setBlockedURLs',{urls:[]});
  await input('顺风车');assert(!(await evaluate(readPanel)).status.includes('失败'),'retry after network recovery');
  // Unsupported decompressor fallback.
  const fallback=await call('Page.addScriptToEvaluateOnNewDocument',{source:'window.DecompressionStream=undefined;'});
  await navigate('trpg/index.html');const before=requests.length;await input('第一季');
  panel=await evaluate(readPanel);
  assert(panel.status.includes('不支持') && panel.rows.length>0 && !requests.slice(before).some(u=>u.includes('/ft/')),'unsupported graceful fallback');
  await call('Page.removeScriptToEvaluateOnNewDocument',{identifier:fallback.identifier});
  const broken=await call('Page.addScriptToEvaluateOnNewDocument',{source:`window.DecompressionStream=function(){throw new Error('gzip unavailable');};`});
  await navigate('trpg/index.html');await input('第一季');
  panel=await evaluate(readPanel);
  assert(panel.status.includes('正文加载失败') && panel.rows.length>0,'decompressor failure preserves title search');
  await call('Page.removeScriptToEvaluateOnNewDocument',{identifier:broken.identifier});
  await navigate('trpg/index.html');const debounceStart=requests.length;
  await input('顺',false);await input('顺风',false);await input('',false);await delay(400);
  assert(!requests.slice(debounceStart).some(u=>u.includes('/ft/')),'debounce cancels unused full-text fetch');
  await input('顺风车');const cached=await evaluate(readPanel);const cacheStart=requests.length;
  await input('六根');await input('顺风车',false);
  assert(JSON.stringify((await evaluate(readPanel)).rows)===JSON.stringify(cached.rows) && !(await evaluate(readPanel)).status.includes('加载') && requests.length===cacheStart,'query cache renders synchronously without requests');
  // Delay old query completion across new and empty queries.
  const slow=await call('Page.addScriptToEvaluateOnNewDocument',{source:`const originalFetch=window.fetch;window.fetch=(u,...args)=>String(u).includes('/ft/')?new Promise(r=>setTimeout(r,600)).then(()=>originalFetch(u,...args)):originalFetch(u,...args);`});
  await navigate('trpg/index.html');await input('顺风车',false);await delay(350);await input('六根');
  panel=await evaluate(readPanel);assert(panel.rows.some(x=>x.marks.includes('六根')),'latest query wins');
  await input('顺风车',false);await input('');await delay(1000);assert((await evaluate(readPanel)).hidden,'late query cannot reopen empty panel');
  await call('Page.removeScriptToEvaluateOnNewDocument',{identifier:slow.identifier});
  await input('竖棺');
  const themes=[];
  for(const theme of ['light','dark']) {
    await call('Emulation.setEmulatedMedia',{features:[{name:'prefers-color-scheme',value:theme}]});
    themes.push(await evaluate(`(()=>{let s=getComputedStyle(document.getElementById('q-results'));return {background:s.backgroundColor,color:s.color};})()`));
    const shot=await call('Page.captureScreenshot',{format:'png'});
    writeFileSync(resolve(evidence,'mobile-'+theme+'.png'),Buffer.from(shot.data,'base64'));
  }
  assert(themes[0].background!==themes[1].background,'light and dark theme variables');
  await call('Emulation.setScriptExecutionDisabled',{value:true});
  await navigate('trpg/session/di-yi-ji-xing-deng-zhi-mi-02.html');
  assert(await evaluate(`document.querySelector('main').textContent.includes('顺风车') && document.querySelectorAll('a[href]').length>0 && document.getElementById('q-results').hidden`),'JavaScript disabled: static content and links remain available');
  await call('Emulation.setScriptExecutionDisabled',{value:false});
  assert(exceptions.length===0,'no uncaught JavaScript errors');
  const unexpected=failures.filter(e=>!e.text.includes('ERR_BLOCKED_BY_CLIENT') && !e.url?.includes('favicon.ico'));
  assert(unexpected.length===0,'no unexpected browser console errors');
  writeFileSync(resolve(evidence,'browser.json'),JSON.stringify({status:'PASS',checks,results,themes,requests,exceptions,expectedNetworkErrors:failures},null,2));
  console.log(JSON.stringify({status:'PASS',checks:checks.length,queries:results.map(x=>({width:x.width,site:x.site,term:x.term,status:x.status,snippet:x.rows.find(r=>r.snippet)?.snippet.slice(0,48)}))},null,2));
} catch(error) {
  writeFileSync(resolve(evidence,'browser.json'),JSON.stringify({status:'FAIL',error:String(error),checks,results,requests,exceptions,failures},null,2));
  console.error(error);process.exitCode=1;
} finally {
  if(socket?.readyState===1) {try{await call('Browser.close');}catch{} socket.close();}
  browser.kill();server.kill();
  await delay(700);
  // Only the dedicated temporary test profile beneath wiki/tools is removed.
  try{rmSync(profile,{recursive:true,force:true});}catch{}
}
