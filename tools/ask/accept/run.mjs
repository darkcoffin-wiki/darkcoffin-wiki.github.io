// 问答搜索 golden 验收：真实 Chrome 无头，拦截 DeepSeek API 请求，检查送进模型的检索资料。
// 用法: node tools/ask/accept/run.mjs
import {spawn} from 'node:child_process';
import {mkdirSync, writeFileSync, readFileSync, rmSync} from 'node:fs';
import {resolve, dirname} from 'node:path';
import {fileURLToPath} from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '../../..');
const outDir = resolve(root, 'tools/ask/accept/evidence');
const profile = resolve(outDir, 'chrome-temp');
mkdirSync(outDir, {recursive: true});
const python = process.env.PYTHON || 'C:/Users/fly12138/.dsh/dsh-runtimes/dsh-primary-runtime/dependencies/python/python.exe';
const chrome = process.env.CHROME || 'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe';
const PORT = 8766, DEBUG = 9230;
const base = 'http://127.0.0.1:' + PORT + '/';
const golden = JSON.parse(readFileSync(resolve(root, 'tools/ask/accept/golden.json'), 'utf8'));

const server = spawn(python, ['-m', 'http.server', String(PORT), '--bind', '127.0.0.1', '--directory', resolve(root, 'docs')], {windowsHide: true, stdio: 'ignore'});
const browser = spawn(chrome, ['--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check', '--remote-debugging-port=' + DEBUG, '--user-data-dir=' + profile, 'about:blank'], {windowsHide: true, stdio: 'ignore'});
const delay = ms => new Promise(r => setTimeout(r, ms));
let socket, serial = 0; const pending = new Map(), events = [], exceptions = [];
function call(method, params = {}) { const id = ++serial; return new Promise((res, rej) => { pending.set(id, {resolve: res, reject: rej}); socket.send(JSON.stringify({id, method, params})); }); }
async function evaluate(expression) { const r = await call('Runtime.evaluate', {expression, returnByValue: true, awaitPromise: true}); if (r.exceptionDetails) throw new Error(JSON.stringify(r.exceptionDetails)); return r.result.value; }
async function until(fn, label, timeout = 40000) { const end = Date.now() + timeout; while (Date.now() < end) { const v = await fn(); if (v) return v; await delay(100); } throw new Error('timeout: ' + label); }
async function navigate(path) {
  const start = events.length;
  await call('Page.navigate', {url: base + path});
  await until(() => events.slice(start).some(x => x.method === 'Page.loadEventFired'), 'load ' + path);
  await until(() => evaluate('!!document.querySelector(".ha-q")'), 'ask ui');
  await delay(200);
}
const intercept = `
window.__askPayloads = [];
(function(){
  var realFetch = window.fetch;
  window.fetch = function(u, opts){
    var url = String(u);
    if (url.indexOf('api.deepseek.com') >= 0) {
      try { window.__askPayloads.push({url: url, body: JSON.parse(opts.body)}); } catch(e) {}
      var enc = new TextEncoder();
      var scripted = (window.__askScript && window.__askScript.length) ? window.__askScript.shift() : null;
      var text = scripted || '验收用回答[1]';
      var chunks = [
        'data: ' + JSON.stringify({choices:[{delta:{content:text}}]}) + '\\n\\n',
        'data: {"choices":[{"delta":{}}],"usage":{"prompt_tokens":1000,"completion_tokens":20}}\\n\\n',
        'data: [DONE]\\n\\n'
      ];
      var i = 0;
      var body = new ReadableStream({
        pull: function(c){ if (i < chunks.length) c.enqueue(enc.encode(chunks[i++])); else c.close(); }
      });
      return Promise.resolve(new Response(body, {status: 200, headers: {'Content-Type': 'text/event-stream'}}));
    }
    return realFetch(u, opts);
  };
})();`;

const results = [];
let checks = 0, fails = 0; const failures = [];
function check(ok, label) { checks++; if (!ok) { fails++; failures.push(label); } }
try {
  await until(async () => { try { const r = await fetch(base + 'ask.html'); return r.ok; } catch { return false; } }, 'server');
  let tabs;
  await until(async () => { try { tabs = await (await fetch('http://127.0.0.1:' + DEBUG + '/json')).json(); return tabs.length; } catch { return false; } }, 'chrome');
  socket = new WebSocket(tabs[0].webSocketDebuggerUrl);
  await new Promise(r => socket.addEventListener('open', r, {once: true}));
  socket.addEventListener('message', ev => {
    const msg = JSON.parse(ev.data);
    if (msg.id) { const p = pending.get(msg.id); pending.delete(msg.id); msg.error ? p.reject(msg.error) : p.resolve(msg.result); }
    else { events.push(msg); if (msg.method === 'Runtime.exceptionThrown') exceptions.push(msg.params); }
  });
  await call('Page.enable'); await call('Runtime.enable'); await call('Network.enable');
  const inj = await call('Page.addScriptToEvaluateOnNewDocument', {source: intercept});

  for (const g of golden) {
    const rec = {n: g.n, q: g.q};
    try {
      await navigate('ask.html');
      await evaluate(`sessionStorage.setItem('heijiu_ds_key','sk-acceptance-test');`);
      await evaluate(`(()=>{var q=document.querySelector('.ha-q'); q.value=${JSON.stringify(g.q)}; q.dispatchEvent(new Event('input',{bubbles:true})); var go=document.querySelector('.ha-go'); if(go) go.click();})()`);
      await until(() => evaluate('document.querySelectorAll(".ha-out .ha-hit").length > 0 || (document.querySelector(".ha-out") && !document.querySelector(".ha-out .ha-loading") && document.querySelector(".ha-out").textContent.trim().length > 0)'), 'search results ' + g.n);
      await delay(400);
      await evaluate(`window.__askPayloads = []; document.querySelector('.ha-aibtn').click();`);
      await until(() => evaluate('window.__askPayloads.length > 0'), 'api call ' + g.n, 60000);
      // wait a moment for follow-up (nothing expected)
      await delay(300);
      const payloads = await evaluate('window.__askPayloads');
      const text = payloads.map(p => p.body.messages.map(m => String(m.content)).join('\n')).join('\n');
      rec.model = payloads[0].body.model;
      rec.payloadChars = text.length;
      rec.msgCount = payloads[0].body.messages.length;
      if (!g.skipRetrieval) {
        const titleHit = g.titles.some(t => text.includes(t));
        const kwHits = g.kw.filter(k => text.includes(k));
        rec.titleHit = titleHit;
        rec.kwHits = kwHits;
        rec.titleMissing = g.titles.filter(t => !text.includes(t));
        rec.kwMissing = g.kw.filter(k => !text.includes(k));
        check(titleHit, 'Q' + g.n + ' title in context');
        check(kwHits.length > 0 || g.kw.length === 0, 'Q' + g.n + ' keyword in context');
        rec.pass = titleHit && (kwHits.length > 0 || g.kw.length === 0);
      } else {
        rec.pass = true;
      }
      // close one-shot answer
      await evaluate(`(()=>{var b=document.querySelector('.ha-oneshot-close'); if(b) b.click();})()`);
    } catch (e) { rec.error = String(e); rec.pass = false; check(false, 'Q' + g.n + ' error'); }
    results.push(rec);
  }

  // 模型下拉验收：找 select，切到 deepseek-chat 后请求 model 跟随；刷新后保持。
  await navigate('ask.html');
  const selInfo = await evaluate(`(()=>{var s=document.querySelector('.ha-model'); if(!s) return {found:false, selects:document.querySelectorAll('select').length}; return {found:true, options:[...s.options].map(o=>o.value), value:s.value, cls:s.className};})()`);
  results.push({modelSelect: selInfo});
  check(selInfo.found, 'model select present');
  if (selInfo.found) {
    check(selInfo.options.length >= 3, 'model select has 3 options');
    await evaluate(`sessionStorage.setItem('heijiu_ds_key','sk-acceptance-test'); (()=>{var s=document.querySelector('.ha-model'); s.value='deepseek-chat'; s.dispatchEvent(new Event('change',{bubbles:true}));})()`);
    await evaluate(`(()=>{var q=document.querySelector('.ha-q'); q.value='蚀血教是什么组织？'; q.dispatchEvent(new Event('input',{bubbles:true})); document.querySelector('.ha-go').click();})()`);
    await until(() => evaluate('document.querySelectorAll(".ha-out .ha-hit").length > 0'), 'results for model test');
    await delay(300);
    await evaluate(`window.__askPayloads = []; document.querySelector('.ha-aibtn').click();`);
    await until(() => evaluate('window.__askPayloads.length > 0'), 'api call model test', 60000);
    const usedModel = await evaluate('window.__askPayloads[0].body.model');
    results.push({modelUsed: usedModel});
    check(usedModel === 'deepseek-chat', 'model used from dropdown');
    await navigate('ask.html');
    const persisted = await evaluate(`(()=>{var s=document.querySelector('.ha-model'); return s ? s.value : null;})()`);
    results.push({modelPersisted: persisted});
    check(persisted === 'deepseek-chat', 'model persisted across reload');
  }

  // 第二轮补充检索协议验收：首次模型回 <<FETCH: ...>> 时应再检索一次并带更多资料再发一次。
  await navigate('ask.html');
  await evaluate(`localStorage.removeItem('heijiu_ds_model'); sessionStorage.setItem('heijiu_ds_key','sk-acceptance-test');`);
  await evaluate(`(()=>{var q=document.querySelector('.ha-q'); q.value='蚀血教和教团国是什么关系？'; q.dispatchEvent(new Event('input',{bubbles:true})); document.querySelector('.ha-go').click();})()`);
  await until(() => evaluate('document.querySelectorAll(".ha-out .ha-hit").length > 0'), 'results for round2 test');
  await delay(300);
  await evaluate(`window.__askPayloads = []; window.__askScript = ['<<FETCH: 蚀血教 教团国>>', '补充检索后的回答[1]']; document.querySelector('.ha-aibtn').click();`);
  await until(() => evaluate('window.__askPayloads.length >= 2'), 'second round request', 90000);
  await delay(500);
  const r2 = await evaluate(`(()=>{var ps=window.__askPayloads; return {count:ps.length, firstPrompt:(ps[0].body.messages[0].content||'').slice(-120), secondPrompt:(ps[1].body.messages[0].content||'').slice(-120), firstUserLen:ps[0].body.messages[ps[0].body.messages.length-1].content.length, secondUserLen:ps[1].body.messages[ps[1].body.messages.length-1].content.length, secondUser:(ps[1].body.messages[ps[1].body.messages.length-1].content||'')};})()`);
  results.push({round2: r2.count, firstUserLen: r2.firstUserLen, secondUserLen: r2.secondUserLen, firstPromptTail: r2.firstPrompt, secondPromptTail: r2.secondPrompt});
  check(r2.count === 2, 'round2: exactly two API calls');
  check(/FETCH/.test(r2.firstPrompt), 'round2: first prompt permits FETCH');
  check(/禁止 FETCH/.test(r2.secondPrompt), 'round2: second prompt forbids FETCH');
  check(r2.secondUserLen >= r2.firstUserLen, 'round2: second request contains accumulated sources');

  check(exceptions.length === 0, 'no uncaught JS exceptions');
  writeFileSync(resolve(outDir, 'result.json'), JSON.stringify({checks, fails, failures, results, exceptions}, null, 2));
  console.log(JSON.stringify({checks, fails, failures, passed: results.filter(r => r.pass).length, total: results.filter(r => 'q' in r).length}, null, 2));
  for (const r of results) if ('q' in r) console.log(r.n + ' ' + (r.pass ? 'PASS' : 'FAIL') + ' ' + (r.error || ('title=' + r.titleHit + ' kw=' + (r.kwHits || []).join(',') + ' miss=' + (r.titleMissing || []).join('|'))));
} catch (e) {
  writeFileSync(resolve(outDir, 'result.json'), JSON.stringify({error: String(e), checks, fails, failures, results, exceptions}, null, 2));
  console.error(e); process.exitCode = 1;
} finally {
  if (socket && socket.readyState === 1) { try { await call('Browser.close'); } catch {} socket.close(); }
  browser.kill(); server.kill(); await delay(500);
  try { rmSync(profile, {recursive: true, force: true}); } catch {}
}
