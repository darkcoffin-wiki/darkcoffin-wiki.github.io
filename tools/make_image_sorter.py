#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""生成「石头扔袋子」图片分类器（单文件 H5，离线可用）。

石头 = 画廊图片（缩略图内联，完整原图用相对路径 ./文件名 预览）
袋子 = 人物（来自 app 数据 people；含分组）
* 拖 / 点 / 数字键（可见袋子前 9 个）把图片扔进人物袋子
* Ctrl/Alt + 拖 = 一个图片可同时进多个人物
* 袋子搜索、点袋子里的图拿出来、拖到底部 🗑 全部拿出、改名/新建/删除袋子
* 双击图片弹大图（相对路径 ./文件名，HTML 放在图片文件夹里才能看大图）
* 自动存档、撤销（80 步）、进度、连击、导出/导入 JSON

用法：
    python tools/make_image_sorter.py
产出：
    E:\黑柩\黑柩人物图片\_图片分类器.html
数据源：
    E:\DSHwork\heijiu\gallery_items.json   （画廊 683 张）
    E:\黑柩\黑柩人物图片\                    （本地图，按 s-编号 匹配去重）
    E:\DSHwork\heijiu\app\data\app.json     （人物 + 分组）
"""
import io
import json
import os
import re
import base64

GALLERY = r"E:\DSHwork\heijiu\gallery_items.json"
IMG_DIR = r"E:\黑柩\黑柩人物图片"
APP_JSON = r"E:\DSHwork\heijiu\app\data\app.json"
OUT = os.path.join(IMG_DIR, "_图片分类器.html")


def main():
    from PIL import Image

    gal = json.load(io.open(GALLERY, encoding="utf-8"))
    app = json.load(io.open(APP_JSON, encoding="utf-8"))
    people = app["people"]

    files = os.listdir(IMG_DIR)
    fset = set(files)
    by_sid = {}
    for f in files:
        m = re.search(r"s-(\d{5,})(?:-\d+)?$", os.path.splitext(f)[0])
        if m:
            by_sid[m.group(1)] = f

    stones, thumbs, seen = [], {}, set()
    for x in gal:
        name = x["name"]
        fn = name if name in fset else None
        if not fn:
            m = re.search(r"s-(\d{5,})(?:-\d+)?$", os.path.splitext(name)[0])
            if m and m.group(1) in by_sid:
                fn = by_sid[m.group(1)]
        if not fn or fn in seen:
            continue
        seen.add(fn)
        try:
            im = Image.open(os.path.join(IMG_DIR, fn)).convert("RGB")
            im.thumbnail((140, 140))
            b = io.BytesIO()
            im.save(b, "JPEG", quality=60)
            thumbs[fn] = "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()
        except Exception as e:
            print("skip thumb", fn, e)
            continue
        stones.append({"fn": fn, "g": name})

    bags = []
    for p in people:
        bags.append({"name": p["name"], "source": "人物介绍 · " + (p.get("group") or "")})

    D = {
        "dim": "人物图片",
        "bags": bags,
        "stones": stones,
        "thumbs": thumbs,
    }
    html = TEMPLATE.replace("__DATA__", json.dumps(D, ensure_ascii=False, separators=(",", ":")))
    io.open(OUT, "w", encoding="utf-8", newline="\n").write(html)
    print("written", OUT, len(stones), "images,", len(bags), "bags,", round(len(html) / 1e6, 2), "MB")


TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-Hans">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>石头扔袋子 · 人物图片</title>
<style>
:root{--bg:#f5f4ef;--card:#fff;--fg:#24211c;--muted:#7b7468;--line:#ddd8cd;--accent:#b4552d;--ok:#2f7a3e;--hi:#b4552d}
*{box-sizing:border-box}
body{margin:0;font:14px/1.6 system-ui,-apple-system,"Microsoft YaHei",sans-serif;background:var(--bg);color:var(--fg)}
header{position:sticky;top:0;z-index:20;background:var(--card);border-bottom:1px solid var(--line);
padding:.55rem 1rem;display:flex;gap:.6rem;align-items:center;flex-wrap:wrap}
header h1{font-size:1rem;margin:0;white-space:nowrap}
.bar{flex:0 0 12rem;height:8px;background:var(--bg);border:1px solid var(--line);border-radius:99px;overflow:hidden}
.bar i{display:block;height:100%;width:0;background:var(--ok);transition:width .2s}
.stat{font-size:.8rem;color:var(--muted)}
button{font:inherit;font-size:.82rem;padding:.3rem .6rem;border-radius:8px;border:1px solid var(--line);
background:var(--bg);color:var(--fg);cursor:pointer}
button:hover{border-color:var(--hi)}
button.primary{background:var(--accent);color:#fff;border-color:var(--accent)}
main{display:grid;grid-template-columns:minmax(16rem,28rem) 1fr;gap:.8rem;padding:.8rem;max-width:1500px;margin:0 auto}
@media(max-width:860px){main{grid-template-columns:1fr}}
.pool{position:sticky;top:5.2rem;background:var(--card);border:1px solid var(--line);
border-radius:12px;padding:.7rem;max-height:74vh;overflow:auto}
.pool h2{font-size:.9rem;margin:.2rem 0 .5rem;color:var(--muted);font-weight:600}
#pool{display:flex;flex-wrap:wrap;gap:.4rem}
.stone{position:relative;width:84px;height:84px;border:1px solid var(--line);border-radius:8px;overflow:hidden;
background:#eee;cursor:grab;user-select:none;flex:0 0 auto}
.stone:active{cursor:grabbing}
.stone img{width:100%;height:100%;object-fit:cover;display:block;pointer-events:none}
.stone.sel{outline:3px solid var(--accent);outline-offset:-3px}
.stone .id{position:absolute;left:0;right:0;bottom:0;background:#0009;color:#fff;font-size:9px;
text-align:center;padding:1px 0;font-family:ui-monospace,Consolas,monospace}
.stone .cp{position:absolute;top:2px;right:3px;color:#fff;text-shadow:0 0 3px #000;font-size:13px}
.stone.flash{animation:pop .35s ease}
@keyframes pop{0%{transform:scale(1)}40%{transform:scale(1.12)}100%{transform:scale(1)}}
.bag{background:var(--card);border:1px dashed var(--line);border-radius:12px;padding:.5rem .6rem;min-height:4.6rem}
.bags{display:grid;grid-template-columns:repeat(auto-fill,minmax(15rem,1fr));gap:.7rem;align-content:start}
.bag.hover{border-color:var(--ok);border-style:solid;background:#f3fbf4}
.bag h3{margin:.1rem 0 .3rem;font-size:.9rem;display:flex;gap:.4rem;align-items:baseline}
.bag h3 .num{color:var(--muted);font-weight:400;font-size:.8em}
.bag h3 .nm{cursor:text;border-bottom:1px dotted transparent}
.bag h3 .nm:hover{border-bottom-color:var(--hi)}
.bag h3 .cnt{color:var(--muted);font-weight:400;font-size:.8em;margin-left:auto}
.bag h3 .del{color:var(--muted);font-size:.8em;cursor:pointer;border:0;background:none;padding:0 .2rem}
.bag h3 .del:hover{color:var(--accent)}
.bag .hint{color:var(--muted);font-size:.72rem;margin:.1rem 0 .35rem}
.bag .drop{display:flex;flex-wrap:wrap;gap:.3rem;min-height:1.6rem}
.bag .stone{width:46px;height:46px;cursor:pointer}
.bag .stone .id{display:none}
.newbag{border:2px dashed var(--ok);border-radius:12px;min-height:4.6rem;display:flex;
align-items:center;justify-content:center;color:var(--ok);font-size:.9rem;text-align:center;
padding:.6rem;background:transparent;cursor:pointer}
.newbag.hover{background:var(--card)}
#trash{position:fixed;left:50%;bottom:1.6rem;transform:translateX(-50%);z-index:30;
background:var(--card);border:2px dashed var(--line);border-radius:12px;padding:.6rem 1.2rem;
font-size:.88rem;color:var(--muted);opacity:0;transition:opacity .15s,transform .15s;pointer-events:none}
#trash.show{opacity:1}
#trash.hot{border-color:var(--accent);color:var(--accent);transform:translateX(-50%) scale(1.06)}
.toast{position:fixed;left:50%;bottom:5.6rem;transform:translateX(-50%);z-index:40;
background:var(--card);border:1px solid var(--line);border-radius:99px;padding:.4rem 1rem;
font-size:.85rem;color:var(--muted);opacity:0;transition:opacity .2s;pointer-events:none}
.toast.on{opacity:1}
.help{color:var(--muted);font-size:.78rem;padding:0 1rem;margin:.3rem 0}
.help kbd{background:var(--card);border:1px solid var(--line);border-radius:4px;padding:0 .3rem}
textarea{width:100%;height:9rem;background:var(--bg);color:var(--fg);border:1px solid var(--line);
border-radius:8px;padding:.5rem;font-family:ui-monospace,Consolas,monospace;font-size:.8rem}
details{margin:.6rem 1rem;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:.6rem .8rem}
summary{cursor:pointer;font-size:.9rem}
.foot{color:var(--muted);font-size:.8rem;padding:0 1rem 1.4rem;text-align:center}
dialog{border:1px solid var(--line);border-radius:12px;background:var(--card);color:var(--fg);padding:1rem 1.2rem;max-width:26rem}
dialog::backdrop{background:#0008}
dialog input{width:100%;padding:.4rem .6rem;background:var(--bg);color:var(--fg);border:1px solid var(--line);border-radius:8px;font-size:.95rem;margin:.4rem 0 .8rem}
dialog .row{display:flex;gap:.5rem;justify-content:flex-end}
dialog .tip{color:var(--muted);font-size:.78rem;margin:.1rem 0 .2rem}
#bagsearch{font:inherit;font-size:.82rem;padding:.25rem .5rem;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--fg);width:10rem}
#bigbox{max-width:92vw;max-height:92vh}
#bigbox img{max-width:88vw;max-height:80vh;display:block;margin:0 auto .6rem}
</style>
</head>
<body>
<header>
  <h1>🪨 石头扔袋子 · <span id="dim"></span></h1>
  <div class="bar"><i id="prog"></i></div>
  <span class="stat" id="stat"></span>
  <span class="stat" id="streak"></span>
  <input id="bagsearch" placeholder="搜人物名 / 分组…">
  <button id="btn-new" class="primary">+ 新建袋子</button>
  <button id="btn-undo">撤销 (Ctrl+Z)</button>
  <button id="btn-reset">重置</button>
  <button id="btn-export">导出/复制结果</button>
</header>

<p class="help">
  拖图片进人物袋子（<b>拖到屏幕上下边缘会自动滚屏</b>）｜ 先点图片再点袋子 ｜ 点图片后按 <kbd>1</kbd>…<kbd>9</kbd> 扔进当前可见的前 9 个袋子 ｜
  <b>Ctrl/Alt + 拖 = 复制</b>（一张图可同时进多个人物）｜ 点袋子里的图 = 拿出来 ｜ 拖到底部 <b>🗑</b> = 从所有袋子拿出 ｜ 点袋子名 = 改名 ｜ <b>双击图片看大图</b>
</p>

<main>
  <section class="pool">
    <h2>还没归类的图片 <span id="poolcount"></span></h2>
    <div class="hint" style="color:var(--muted);font-size:.75rem">
      右下角是 s-编号（方便对照）。双击看大图。拖到右侧「新袋子」上可以直接建一个人物袋。
    </div>
    <div id="pool"></div>
  </section>
  <section class="bags" id="bags"></section>
</main>

<details>
  <summary>导出 / 导入（把结果发给我）</summary>
  <p style="color:var(--muted);font-size:.78rem">
    自动存在浏览器本地，关掉再打开会继续。导出内容包含每个人物袋子里的图片文件名、新建的袋子和未归类的图片。
  </p>
  <textarea id="io" spellcheck="false"></textarea>
  <p>
    <button id="btn-copy">复制 JSON</button>
    <button id="btn-download">下载 JSON</button>
    <button id="btn-load">从文本框导入</button>
  </p>
</details>

<div id="trash">🗑 丢这里 = 从所有袋子拿出</div>
<div class="toast" id="toast"></div>
<div class="foot" id="foot"></div>

<dialog id="dlg">
  <form method="dialog">
    <label id="dlg-label" style="font-size:.9rem">名称</label>
    <p class="tip" id="dlg-tip"></p>
    <input id="dlg-input" autocomplete="off">
    <div class="row">
      <button value="cancel">取消</button>
      <button id="dlg-ok" value="ok" class="primary">确定</button>
    </div>
  </form>
</dialog>

<dialog id="bigbox">
  <img id="bigimg" alt="">
  <div id="bigname" style="color:var(--muted);font-size:.78rem;word-break:break-all"></div>
  <div class="row" style="margin-top:.5rem">
    <button id="bigclose">关闭</button>
  </div>
</dialog>

<script>
const D = __DATA__;
const LS = "heijiu-img-sorter-v1-" + D.dim;

let state = {
  bags: D.bags.map(b => ({name: b.name, source: b.source || ""})),
  members: D.bags.map(() => []),
  stones: D.stones.map(s => s.fn)
};
try {
  const raw = localStorage.getItem(LS);
  if (raw) { const j = JSON.parse(raw);
    if (j && j.bags && j.members && j.stones) state = j; }
} catch (e) {}

const el = id => document.getElementById(id);
el("dim").textContent = D.dim;

let history = [], selected = null, streak = 0, lastT = Date.now(), bagFilter = "";

function snapshot(){ return JSON.parse(JSON.stringify(state)); }
function pushHistory(){ history.push(snapshot()); if (history.length > 80) history.shift(); }
function save(){ try { localStorage.setItem(LS, JSON.stringify(state)); } catch(e){} }
function toast(m){ const t = el("toast"); t.textContent = m; t.classList.add("on");
  clearTimeout(t._h); t._h = setTimeout(()=>t.classList.remove("on"), 1600); }
function whereIs(fn){ const r=[]; state.members.forEach((m,i)=>{ if(m.includes(fn)) r.push(i); }); return r; }
function unassigned(){ return state.stones.filter(t => whereIs(t).length === 0); }
function shortId(fn){ const m = fn.match(/s-(\d+)/); return m ? "s-" + m[1].slice(-6) : fn.slice(0, 10); }

/* ---------- 拖拽时自动滚屏 ---------- */
let dragY = null, scrollV = 0, ticking = false;
function step(){
  if (dragY === null) { ticking = false; return; }
  if (scrollV) {
    window.scrollBy(0, scrollV);
    const pool = document.querySelector('.pool');
    if (pool && pool.scrollHeight > pool.clientHeight) pool.scrollBy(0, scrollV);
  }
  requestAnimationFrame(step);
}
document.addEventListener("dragover", e => {
  dragY = e.clientY;
  const zone = 130, h = window.innerHeight;
  if (dragY < zone) scrollV = -Math.ceil((zone - dragY) / 6);
  else if (dragY > h - zone) scrollV = Math.ceil((dragY - (h - zone)) / 6);
  else scrollV = 0;
  if (!ticking) { ticking = true; requestAnimationFrame(step); }
});
document.addEventListener("dragend", () => { dragY = null; scrollV = 0; el("trash").classList.remove("show"); });
document.addEventListener("dragleave", e => { if (!e.relatedTarget) { dragY = null; scrollV = 0; } });

/* ---------- 弹窗 ---------- */
function ask(label, value, tip){
  return new Promise(res => {
    el("dlg-label").textContent = label;
    el("dlg-tip").textContent = tip || "";
    el("dlg-input").value = value || "";
    const dlg = el("dlg");
    const done = () => { dlg.removeEventListener("close", done);
      res(dlg.returnValue === "ok" ? el("dlg-input").value.trim() : null); };
    dlg.addEventListener("close", done);
    dlg.showModal(); el("dlg-input").focus(); el("dlg-input").select();
  });
}
function showBig(fn){
  el("bigimg").src = "./" + encodeURIComponent(fn);
  el("bigname").textContent = fn;
  el("bigbox").showModal();
}
el("bigclose").addEventListener("click", () => el("bigbox").close());

async function renameBag(i){
  const v = await ask("改袋子名（回车确定）", state.bags[i].name);
  if (v === null || v === "" || v === state.bags[i].name) return;
  pushHistory(); state.bags[i].name = v; save(); render(); toast("已改名为 " + v);
}
async function newBag(){
  const v = await ask("新袋子（人物）叫什么？", "");
  if (v === null || v === "") return;
  pushHistory();
  state.bags.push({name: v, source: "（本次新建）"});
  state.members.push([]);
  save(); render(); toast("已新建袋子「" + v + "」，编号 " + state.bags.length);
}
function deleteBag(i){
  if (!confirm("删除袋子「" + state.bags[i].name + "」？里面的图片会回到池子（它们在别的袋子里的归属不受影响）")) return;
  pushHistory(); state.bags.splice(i,1); state.members.splice(i,1); save(); render(); toast("已删除袋子");
}
function dropTrash(fn){
  if (!fn || !state.stones.includes(fn)) return;
  const had = whereIs(fn);
  pushHistory();
  state.members.forEach(m => { const k = m.indexOf(fn); if (k >= 0) m.splice(k,1); });
  save(); render();
  toast(had.length ? ("已从 " + had.length + " 个袋子拿出这张图") : "这张图本来就没归类");
}

/* ---------- 归类 ---------- */
function put(fn, bag, copy){
  if (!fn || bag === undefined || bag === null || bag < 0) return;
  pushHistory();
  if (!copy) state.members.forEach(m => { const k = m.indexOf(fn); if (k >= 0) m.splice(k,1); });
  const m = state.members[bag];
  if (!m.includes(fn)) m.push(fn);
  const now = Date.now();
  streak = (now - lastT < 4000) ? streak + 1 : 1; lastT = now;
  save();
  render();
  selected = null;
  if (copy) toast("已复制到「" + state.bags[bag].name + "」");
  else if (streak === 5) toast("连击 5！手感不错");
  if (unassigned().length === 0) toast("所有图片都归好了，记得导出 🎉");
}

/* ---------- 渲染 ---------- */
function visibleBags(){
  if (!bagFilter) return state.bags.map((b,i) => i);
  const q = bagFilter.toLowerCase();
  return state.bags.map((b,i) => i).filter(i =>
    (state.bags[i].name + " " + (state.bags[i].source||"")).toLowerCase().includes(q));
}
function stoneEl(fn, inBag, bagIndex){
  const d = document.createElement("div");
  d.className = "stone"; d.draggable = true; d.dataset.tag = fn;
  const multi = whereIs(fn).length > 1;
  d.innerHTML = '<img loading="lazy" src="' + (D.thumbs[fn] || "") + '" alt="">'
    + '<span class="id">' + shortId(fn) + '</span>'
    + (inBag && multi ? '<span class="cp" title="属于多个袋子">⧉</span>' : "");
  d.title = fn;
  d.addEventListener("dragstart", e => {
    e.dataTransfer.setData("text/plain", fn);
    e.dataTransfer.setData("application/x-copy", (e.ctrlKey||e.altKey) ? "1" : "0");
    if (inBag) el("trash").classList.add("show");
  });
  d.addEventListener("dblclick", e => { e.preventDefault(); e.stopPropagation(); showBig(fn); });
  if (inBag) {
    d.addEventListener("click", ev => {
      if (ev.ctrlKey || ev.altKey || ev.metaKey) return;
      pushHistory();
      state.members[bagIndex] = state.members[bagIndex].filter(x => x !== fn);
      save(); render(); toast("已拿出来");
    });
  } else {
    d.addEventListener("click", () => {
      selected = fn;
      document.querySelectorAll("#pool .stone").forEach(n => n.classList.remove("sel"));
      d.classList.add("sel");
    });
  }
  return d;
}

function render(){
  const pool = el("pool"); pool.innerHTML = "";
  const rest = unassigned();
  rest.forEach(fn => pool.appendChild(stoneEl(fn, false, -1)));
  el("poolcount").textContent = "(" + rest.length + ")";

  const bags = el("bags"); bags.innerHTML = "";
  const vis = visibleBags();
  vis.forEach((i, k) => {
    const box = document.createElement("div");
    box.className = "bag"; box.dataset.bag = i;
    const h3 = document.createElement("h3");
    h3.innerHTML = '<span class="num">' + (k+1) + '.</span>'
      + '<span class="nm" title="点一下改名">' + state.bags[i].name + '</span>'
      + '<span class="cnt">' + (state.members[i]||[]).length + ' 张</span>'
      + '<button class="del" title="删除这个袋子">✕</button>';
    h3.querySelector(".nm").addEventListener("click", () => renameBag(i));
    h3.querySelector(".del").addEventListener("click", ev => { ev.stopPropagation(); deleteBag(i); });
    box.appendChild(h3);
    if (state.bags[i].source) { const p = document.createElement("div"); p.className = "hint";
      p.textContent = state.bags[i].source; box.appendChild(p); }
    const drop = document.createElement("div"); drop.className = "drop";
    (state.members[i]||[]).forEach(t => drop.appendChild(stoneEl(t, true, i)));
    box.appendChild(drop);
    box.addEventListener("dragover", e => { e.preventDefault(); box.classList.add("hover"); });
    box.addEventListener("dragleave", () => box.classList.remove("hover"));
    box.addEventListener("drop", e => {
      e.preventDefault(); box.classList.remove("hover");
      put(e.dataTransfer.getData("text/plain"), i,
          e.dataTransfer.getData("application/x-copy") === "1");
    });
    box.addEventListener("click", e => {
      if (e.target.closest(".stone") || e.target.closest(".del") || e.target.closest(".nm")) return;
      if (selected) put(selected, i, false); else toast("先点一张图片，再点袋子");
    });
    bags.appendChild(box);
  });

  const nb = document.createElement("div");
  nb.className = "newbag";
  nb.innerHTML = "拖一张图到这里<br>＝新建一个袋子并放进去";
  nb.addEventListener("dragover", e => { e.preventDefault(); nb.classList.add("hover"); });
  nb.addEventListener("dragleave", () => nb.classList.remove("hover"));
  nb.addEventListener("drop", async e => {
    e.preventDefault(); nb.classList.remove("hover");
    const fn = e.dataTransfer.getData("text/plain");
    const v = await ask("新袋子叫什么？（会把图放进去）", "");
    if (v === null || v === "") return;
    pushHistory();
    state.bags.push({name: v, source: "（本次新建）"});
    state.members.push([fn]);
    state.members.slice(0, -1).forEach(m => { const k = m.indexOf(fn); if (k >= 0) m.splice(k,1); });
    save(); render(); toast("已新建袋子「" + v + "」");
  });
  nb.addEventListener("click", newBag);
  bags.appendChild(nb);

  const total = state.stones.length, left = rest.length;
  el("prog").style.width = (total ? ((total-left)/total*100).toFixed(1) : 0) + "%";
  el("stat").textContent = "已归 " + (total-left) + " / " + total;
  el("streak").textContent = streak >= 3 ? ("连续 " + streak + " ✓") : "";
  el("foot").textContent = "图片 " + total + " 张 · 袋子 " + state.bags.length
    + " 个 · 离线可用 · 数据只在你浏览器里";
}

/* ---------- 垃圾桶 ---------- */
const trash = el("trash");
trash.addEventListener("dragover", e => { e.preventDefault(); trash.classList.add("hot"); });
trash.addEventListener("dragleave", () => trash.classList.remove("hot"));
trash.addEventListener("drop", e => {
  e.preventDefault(); trash.classList.remove("hot"); trash.classList.remove("show");
  dropTrash(e.dataTransfer.getData("text/plain"));
});

/* ---------- 按钮 ---------- */
el("btn-new").addEventListener("click", newBag);
el("btn-undo").addEventListener("click", () => {
  if (!history.length) return toast("没有可撤销的了");
  state = history.pop(); save(); render(); toast("撤销一步");
});
el("btn-reset").addEventListener("click", () => {
  if (!confirm("恢复成最初状态？（改名、新建袋子都会没）")) return;
  pushHistory();
  state = {bags: D.bags.map(b => ({name:b.name, source:b.source||""})),
           members: D.bags.map(() => []),
           stones: D.stones.map(s => s.fn)};
  save(); render(); toast("已恢复初始状态");
});
el("btn-export").addEventListener("click", () => {
  el("io").value = JSON.stringify({
    format: "img-sorter-v1",
    dim: D.dim,
    bags: state.bags.map((b,i) => ({name: b.name, source: b.source||"",
                                    images: (state.members[i]||[]).slice()})),
    left: unassigned()
  }, null, 1);
  el("io").parentElement.open = true; el("io").scrollIntoView({behavior:"smooth"});
  toast("结果已生成");
});
el("btn-copy").addEventListener("click", async () => {
  if (!el("io").value) el("btn-export").click();
  try { await navigator.clipboard.writeText(el("io").value); toast("已复制到剪贴板"); }
  catch(e){ el("io").select(); toast("已选中，按 Ctrl+C 复制"); }
});
el("btn-download").addEventListener("click", () => {
  if (!el("io").value) el("btn-export").click();
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([el("io").value], {type:"application/json"}));
  a.download = "人物图片-分类结果.json"; a.click(); toast("已下载");
});
el("btn-load").addEventListener("click", () => {
  try {
    const j = JSON.parse(el("io").value);
    if (!j.bags) throw 0;
    pushHistory();
    state.bags = j.bags.map(b => ({name: b.name, source: b.source||""}));
    state.members = j.bags.map(b => (b.images||[]).slice());
    const all = new Set(j.bags.flatMap(b => b.images||[]));
    state.stones = Array.from(new Set(D.stones.map(s=>s.fn).concat(Array.from(all))));
    save(); render(); toast("已导入");
  } catch(e){ toast("文本不是合法的结果 JSON"); }
});
el("bagsearch").addEventListener("input", e => { bagFilter = e.target.value.trim(); render(); });
document.addEventListener("keydown", e => {
  if (e.target.tagName === "TEXTAREA" || e.target.tagName === "INPUT") return;
  if (e.ctrlKey && e.key.toLowerCase() === "z") { el("btn-undo").click(); e.preventDefault(); return; }
  if (/^[1-9]$/.test(e.key) && selected) {
    const vis = visibleBags();
    const k = parseInt(e.key, 10) - 1;
    if (k < vis.length) { put(selected, vis[k], false); e.preventDefault(); }
  }
});
render();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    main()
