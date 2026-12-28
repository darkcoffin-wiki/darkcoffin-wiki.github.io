import {spawn} from 'node:child_process';
import {mkdirSync, readFileSync, rmSync} from 'node:fs';
import {resolve, dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
const root = resolve(dirname(fileURLToPath(import.meta.url)), '../../..');
const outDir = resolve(root, 'tools/ask/accept/evidence');
const profile = resolve(outDir, 'chrome-debug-temp');
mkdirSync(outDir, {recursive: true});
const python = 'C:/Users/fly12138/.dsh/dsh-runtimes/dsh-primary-runtime/dependencies/python/python.exe';
const chrome = 'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe';
const base = 'http://127.0.0.1:8767/';
const server = spawn(python, ['-m','http.server','8767','--bind','127.0.0.1','--directory',resolve(root,'docs')], {windowsHide:true, stdio:'ignore'});
const browser = spawn(chrome, ['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--remote-debugging-port=9231','--user-data-dir='+profile,'about:blank'], {windowsHide:true, stdio:'ignore'});
const delay = ms => new Promise(r => setTimeout(r, ms));
let socket, serial = 0; const pending = new Map(), events = [];
function call(m,p={}){const id=++serial;return new Promise((res,rej)=>{pending.set(id,{resolve:res,reject:rej});socket.send(JSON.stringify({id,method:m,params:p}));});}
async function ev(e){const r=await call('Runtime.evaluate',{expression:e,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw new Error(JSON.stringify(r.exceptionDetails));return r.result.value;}
async function until(fn,label,timeout=60000){const end=Date.now()+timeout;while(Date.now()<end){const v=await fn();if(v)return v;await delay(100);}throw new Error('timeout '+label);}
const intercept = `window.__askPayloads=[];(function(){var rf=window.fetch;window.fetch=function(u,o){var url=String(u);if(url.indexOf('api.deepseek.com')>=0){try{window.__askPayloads.push(JSON.parse(o.body));}catch(e){}var enc=new TextEncoder();var t=(window.__askScript&&window.__askScript.length)?window.__askScript.shift():'ok[1]';var ch=['data: '+JSON.stringify({choices:[{delta:{content:t}}]})+'\\n\\n','data: {"choices":[{"delta":{}}],"usage":{"prompt_tokens":100,"completion_tokens":10}}\\n\\n','data: [DONE]\\n\\n'];var i=0;var b=new ReadableStream({pull:function(c){if(i<ch.length)c.enqueue(enc.encode(ch[i++]));else c.close();}});return Promise.resolve(new Response(b,{status:200,headers:{'Content-Type':'text/event-stream'}}));}return rf(u,o);};})();`;
const qs = [
  '长歌里，谁提醒原星别直接叫陆柩名字？',
  '高氏政权人物研究讲了哪四个人？',
  '第八季·人民万岁一共跑了多少场？',
  '短团·竖棺第5场里，1号同时拍两人肩膀时说了什么？',
  '短团·竖棺第10场里，蚀血教和猎血者是怎么回事？'
];
try {
  await until(async()=>{try{return (await fetch(base+'ask.html')).ok;}catch{return false;}},'server');
  let tabs; await until(async()=>{try{tabs=await (await fetch('http://127.0.0.1:9231/json')).json();return tabs.length;}catch{return false;}},'chrome');
  socket = new WebSocket(tabs[0].webSocketDebuggerUrl);
  await new Promise(r=>socket.addEventListener('open',r,{once:true}));
  socket.addEventListener('message',e=>{const m=JSON.parse(e.data);if(m.id){const p=pending.get(m.id);pending.delete(m.id);m.error?p.reject(m.error):p.resolve(m.result);}else events.push(m);});
  await call('Page.enable');await call('Runtime.enable');await call('Network.enable');
  await call('Page.addScriptToEvaluateOnNewDocument',{source:intercept});
  for(const q of qs) {
    const start = events.length;
    await call('Page.navigate',{url:base+'ask.html'});
    await until(()=>events.slice(start).some(x=>x.method==='Page.loadEventFired'),'load');
    await until(()=>ev('!!document.querySelector(".ha-q")'),'ui');
    await delay(300);
    await ev(`sessionStorage.setItem('heijiu_ds_key','sk-test'); (()=>{var x=document.querySelector('.ha-q'); x.value=${JSON.stringify(q)}; x.dispatchEvent(new Event('input',{bubbles:true})); document.querySelector('.ha-go').click();})()`);
    await until(()=>ev('(()=>{var o=document.querySelector(".ha-out"); return o && !o.querySelector(".ha-loading") && o.textContent.trim().length>0;})()'),'results');
    const info = await ev(`(()=>{var o=document.querySelector('.ha-out'); return {out:o.textContent.slice(0,400), warn:document.querySelector('.ha-ft-warning').textContent, hits:[...o.querySelectorAll('.ha-hit-t')].map(e=>e.textContent), hasAi:!!document.querySelector('.ha-aibtn')};})()`);
    console.log('Q', q);
    console.log(JSON.stringify(info));
    if (info.hasAi) {
      await ev(`window.__askPayloads=[]; document.querySelector('.ha-aibtn').click();`);
      await until(()=>ev('window.__askPayloads.length>0'),'api',30000);
      await delay(300);
      const p = await ev('window.__askPayloads[0]');
      const txt = p.messages.map(m=>String(m.content)).join('\n');
      console.log('TITLES', JSON.stringify(txt.split('\n').filter(l=>/^\[\d+\] /.test(l))));
    }
  }
} catch(e) { console.error(e); process.exitCode=1; }
finally { if(socket&&socket.readyState===1){try{await call('Browser.close');}catch{}} if(socket)socket.close(); browser.kill(); server.kill(); await delay(400); try{rmSync(profile,{recursive:true,force:true});}catch{} }
