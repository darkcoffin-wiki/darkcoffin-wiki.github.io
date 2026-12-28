// 问答搜索页：结果片段 + 关键词高亮 + 原始原文（-raw.html）不出现的浏览器验收。
// 用法: node tools/ask/accept/snippet_check.mjs
import {spawn} from 'node:child_process';
import {mkdirSync, writeFileSync, rmSync} from 'node:fs';
import {resolve, dirname} from 'node:path';
import {fileURLToPath} from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '../../..');
const outDir = resolve(root, 'tools/ask/accept/evidence');
const profile = resolve(outDir, 'snippet-chrome-temp');
mkdirSync(outDir, {recursive: true});
const python = process.env.PYTHON || 'C:/Users/fly12138/.dsh/dsh-runtimes/dsh-primary-runtime/dependencies/python/python.exe';
const chrome = process.env.CHROME || 'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe';
const PORT = 8767, DEBUG = 9231;
const base = 'http://127.0.0.1:' + PORT + '/';
const server = spawn(python, ['-m', 'http.server', String(PORT), '--bind', '127.0.0.1', '--directory', resolve(root, 'docs')], {windowsHide: true, stdio: 'ignore'});
const browser = spawn(chrome, ['--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check', '--remote-debugging-port=' + DEBUG, '--user-data-dir=' + profile, 'about:blank'], {windowsHide: true, stdio: 'ignore'});
const delay = ms => new Promise(r => setTimeout(r, ms));
let socket, serial = 0;
const pending = new Map(), events = [], exceptions = [];
function call(method, params = {}) { const id = ++serial; return new Promise((res, rej) => { pending.set(id, {resolve: res, reject: rej}); socket.send(JSON.stringify({id, method, params})); }); }
async function evaluate(expression) { const r = await call('Runtime.evaluate', {expression, returnByValue: true, awaitPromise: true}); if (r.exceptionDetails) throw new Error(JSON.stringify(r.exceptionDetails)); return r.result.value; }
async function until(fn, label, timeout = 40000) { const end = Date.now() + timeout; while (Date.now() < end) { const v = await fn(); if (v) return v; await delay(100); } throw new Error('timeout: ' + label); }
let checks = 0, fails = 0; const failures = [], results = [];
function check(ok, label) { checks++; if (!ok) { fails++; failures.push(label); } }
try {
  await until(async () => { try { const r = await fetch(base + 'ask.html'); return r.ok; } catch { return false; } }, 'server');
  let tabs;
  await until(async () => { try { tabs = await (await fetch('http://127.0.0.1:' + DEBUG + '/json')).json(); return tabs.length; } catch { return false; } }, 'chrome');
  socket = new WebSocket(tabs[0].webSocketDebuggerUrl);
  await new Promise(r => socket.addEventListener('open', r, {once: true}));
  socket.addEventListener('message', ev => { const msg = JSON.parse(ev.data); if (msg.id) { const p = pending.get(msg.id); pending.delete(msg.id); msg.error ? p.reject(msg.error) : p.resolve(msg.result); } else { events.push(msg); if (msg.method === 'Runtime.exceptionThrown') exceptions.push(msg.params); } });
  await call('Page.enable'); await call('Runtime.enable');
  const start = events.length;
  await call('Page.navigate', {url: base + 'ask.html'});
  await until(() => events.slice(start).some(x => x.method === 'Page.loadEventFired'), 'load ask.html');
  await until(() => evaluate('!!document.querySelector(".ha-q")'), 'ask ui');
  await delay(300);

  async function search(term) {
    await evaluate(`(()=>{var q=document.querySelector('.ha-q'); q.value=${JSON.stringify(term)}; q.dispatchEvent(new Event('input',{bubbles:true})); document.querySelector('.ha-go').click();})()`);
    await until(() => evaluate('(document.querySelectorAll(".ha-out .ha-hit").length > 0) || (document.querySelector(".ha-out") && !document.querySelector(".ha-out .ha-loading") && document.querySelector(".ha-out").textContent.trim().length > 0)'), 'results ' + term);
    await delay(200);
    return await evaluate(`(()=>{var hits=[...document.querySelectorAll('.ha-out .ha-hit')]; return {meta:(document.querySelector('.ha-meta')||{}).textContent||'', total:hits.length, hits:hits.map(h=>({title:(h.querySelector('.ha-hit-t')||{}).textContent||'', href:h.getAttribute('href')||'', snip:(h.querySelector('.ha-hit-s')||{}).textContent||'', marks:[...h.querySelectorAll('.ha-hit-s mark')].map(m=>m.textContent)}))};})()`);
  }

  for (const term of ['希联', '竖棺', '高冒']) {
    const r = await search(term);
    results.push({term, ...r});
    check(r.total > 0, 'results present: ' + term);
    check(r.hits.every(h => !/-raw\.html$/.test(h.href)), 'no -raw.html result: ' + term);
    check(r.hits.some(h => h.snip.length > 0), 'snippet shown: ' + term);
    const snips = r.hits.filter(h => h.snip.length > 0);
    check(snips.every(h => h.marks.length > 0), 'every snippet has mark: ' + term);
    check(snips.every(h => h.snip.length <= 140), 'snippet bounded: ' + term);
  }
  // 直接验证全文索引里没有 -raw 文档
  const rawCheck = await evaluate(`(async()=>{var r=await fetch('assets/ft/index.json'); var m=await r.json(); return m.shards.map(s=>s.file+' '+s.docs).join(', ');})()`);
  results.push({ftShards: rawCheck});
  check(/trpg_raw\.json\.gz 153/.test(rawCheck), 'ft trpg_raw shard excludes verbatim pages');
  check(exceptions.length === 0, 'no uncaught JS exceptions');
  writeFileSync(resolve(outDir, 'snippet-result.json'), JSON.stringify({checks, fails, failures, results, exceptions}, null, 2), 'utf8');
  console.log(JSON.stringify({checks, fails, failures, terms: results.filter(r => r.term).map(r => ({term: r.term, total: r.total, withSnip: r.hits.filter(h => h.snip).length, withMark: r.hits.filter(h => h.marks.length).length, sample: r.hits.find(h => h.snip) || null}))}, null, 2));
  if (fails) process.exitCode = 1;
} catch (e) { console.error(e); process.exitCode = 1; }
finally {
  if (socket && socket.readyState === 1) { try { await call('Browser.close'); } catch {} socket.close(); }
  browser.kill(); server.kill(); await delay(500);
  try { rmSync(profile, {recursive: true, force: true}); } catch {}
}
