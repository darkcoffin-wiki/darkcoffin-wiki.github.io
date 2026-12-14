# -*- coding: utf-8 -*-
"""基于 E:\黑柩\打标.html 另做一版「画廊人物打标」：
   ITEMS 换成画廊页的 683 张图（本地文件在 E:\黑柩\黑柩人物图片），
   CHARS 换成 App 的 180 位人物，存储键另起一套（不和原打标混）。
输出：E:\黑柩\画廊人物打标.html
"""
import io, json, os, re, sys, pathlib

SRC_HTML = r"E:\黑柩\打标.html"
GAL_JSON = r"E:\DSHwork\heijiu\gallery_items.json"
APP_JSON = r"E:\DSHwork\heijiu\app\data\app.json"
IMG_DIR = r"E:\黑柩\黑柩人物图片"
OUT = r"E:\黑柩\画廊人物打标.html"

def sid(s):
    m = re.search(r"s-(\d{5,})(?:-\d+)?$", os.path.splitext(s)[0])
    return m.group(1) if m else None

def prompt_of(name):
    stem = os.path.splitext(name)[0]
    return re.sub(r"\s*s-\d{5,}(?:-\d+)?$", "", stem).strip()

def norm_prompt(p):
    tags = [t.strip().lower() for t in re.sub(r"[()]", "", p).split(",")]
    tags = [t for t in tags if t]
    return ", ".join(sorted(tags))

def main():
    gal = json.load(io.open(GAL_JSON, encoding="utf-8"))
    files = os.listdir(IMG_DIR); fset = set(files)
    by_sid = {}
    for f in files:
        k = sid(f)
        if k: by_sid.setdefault(k, f)
    names = []
    for x in gal:
        n = x["name"]; fn = n if n in fset else None
        if not fn:
            k = sid(n)
            if k and k in by_sid: fn = by_sid[k]
        if fn: names.append(fn)
        else: print("缺图:", n, file=sys.stderr)
    # dedupe keep order
    seen = set(); names = [n for n in names if not (n in seen or seen.add(n))]
    prompt_g = {}; norm_g = {}
    prompts = {n: prompt_of(n) for n in names}
    for n in names: prompt_g.setdefault(prompts[n], []).append(n)
    for n in names: norm_g.setdefault(norm_prompt(prompts[n]), []).append(n)
    pg_idx = {k: i for i, (k, v) in enumerate(prompt_g.items()) if len(v) > 1}
    ng_idx = {k: i for i, (k, v) in enumerate(norm_g.items()) if len(v) > 1}
    items = []
    for i, n in enumerate(names):
        p = prompts[n]
        g = prompt_g[p]; pg = pg_idx.get(p, -1)
        h = norm_g[norm_prompt(p)]; hg = ng_idx.get(norm_prompt(p), -1)
        items.append({"n": n, "t": i, "new": 0, "p": p,
                      "d": -1, "dn": 0,
                      "g": pg, "gn": len(g) if pg >= 0 else 0,
                      "h": hg, "hn": len(h) if hg >= 0 else 0})
    app = json.load(io.open(APP_JSON, encoding="utf-8"))
    people = [x["name"] for x in app["people"]]
    ch_src = json.dumps(items, ensure_ascii=False, separators=(",", ":"))
    ch_chars = json.dumps(people, ensure_ascii=False, separators=(",", ":"))
    h = io.open(SRC_HTML, encoding="utf-8").read()
    i = h.find("const ITEMS = "); j = h.find(";", i)
    assert i > 0 and j > i
    h = h[:i] + "const ITEMS = " + ch_src + h[j:]
    i = h.find("const CHARS = "); j = h.find(";", i)
    assert i > 0 and j > i
    h = h[:i] + "const CHARS = " + ch_chars + h[j:]
    h = h.replace("const KEY = 'heijiu_labels_v1';", "const KEY = 'heijiu_gallery_labels_v1';")
    h = h.replace("const CKEY = 'heijiu_custom_chars_v1';", "const CKEY = 'heijiu_gallery_custom_chars_v1';")
    h = h.replace("let filterNew = true, filterUntag = false;", "let filterNew = false, filterUntag = false;")
    h = h.replace("<title>黑柩 · 角色打标</title>", "<title>黑柩 · 画廊人物打标</title>")
    # 头像兜底：缺头像时显示名字首字（替换第一个 im.onerror）
    old = "    im.onerror = () => { im.style.visibility = 'hidden'; };"
    new = "    im.onerror = () => { const ph = document.createElement('div'); ph.className = 'ph'; ph.textContent = label.slice(0, 1); im.replaceWith(ph); };"
    assert old in h
    h = h.replace(old, new, 1)
    # ---- 多人图标注 ----
    def rep(a, b, cnt=1):
        nonlocal h
        assert a in h, a[:60]
        h = h.replace(a, b, cnt)
    rep("let labels = load(KEY, {}) || {};", "const MKEY = 'heijiu_gallery_multi_v1';\nlet multi = load(MKEY, {}) || {};\nlet multiMode = false;\nlet filterMulti = false;\nlet filterMultiGuess = false;\nlet labels = load(KEY, {}) || {};")
    rep("function save() { localStorage.setItem(KEY, JSON.stringify(labels)); markDirty(true); }", "function save() { localStorage.setItem(KEY, JSON.stringify(labels)); localStorage.setItem(MKEY, JSON.stringify(multi)); markDirty(true); }")
    rep('<button id="fUntag">只看未标记</button>', '<button id="fUntag">只看未标记</button>\n      <button id="fMultiMode">多人标注：关</button>\n      <button id="fMulti">只看已多人标</button>\n      <button id="fMultiGuess">疑多人图</button>')
    rep("    if (filterUntag && labels[it.n]) return false;\n    return true;", "    if (filterUntag && labels[it.n]) return false;\n    if (filterMulti && !(multi[it.n] || []).length) return false;\n    if (filterMultiGuess && !isMultiPrompt(it)) return false;\n    return true;")
    rep("function buildGrid() {", "function isMultiPrompt(it) { return /(^|[^a-z0-9])(2|3|4|5)\\s*(girls|boys)|multiple\\s+(girls|boys|people|others)|1girl[^,]*1boy|1boy[^,]*1girl/i.test(it.p || ''); }\n\nfunction toggleMulti(charName) {\n  if (!sel.size || charName === SKIP) return;\n  const t = targetsOf([...sel]);\n  const items = [];\n  for (const n of t) items.push([n, multi[n] ? multi[n].slice() : undefined]);\n  undoStack.push({ kind: 'multi', items });\n  for (const n of t) {\n    const arr = (multi[n] || []).slice();\n    const i = arr.indexOf(charName);\n    if (i >= 0) arr.splice(i, 1); else arr.push(charName);\n    if (arr.length) multi[n] = arr; else delete multi[n];\n  }\n  save(); afterChange([...t]); refreshSelection();\n}\n\nfunction clearMulti() {\n  if (!sel.size) return;\n  const items = [], touched = [];\n  for (const n of sel) { items.push([n, multi[n] ? multi[n].slice() : undefined]); delete multi[n]; touched.push(n); }\n  undoStack.push({ kind: 'multi', items });\n  save(); afterChange(touched); refreshSelection();\n}\n\nfunction buildGrid() {")
    rep("  for (const n of t) { undo.push([n, labels[n]]); labels[n] = charName; }\n  undoStack.push(undo);", "  for (const n of t) { undo.push([n, labels[n]]); labels[n] = charName; }\n  undoStack.push({ kind: 'labels', items: undo });")
    rep("  for (const n of sel) { undo.push([n, labels[n]]); delete labels[n]; touched.push(n); }\n  undoStack.push(undo);", "  for (const n of sel) { undo.push([n, labels[n]]); delete labels[n]; touched.push(n); }\n  undoStack.push({ kind: 'labels', items: undo });")
    rep("function undo() {\n  const last = undoStack.pop();\n  if (!last) return;\n  const touched = [];\n  for (const [n, prev] of last) {\n    if (prev === undefined) delete labels[n]; else labels[n] = prev;\n    touched.push(n);\n  }\n  save(); afterChange(touched);\n}", "function undo() {\n  const last = undoStack.pop();\n  if (!last) return;\n  const entries = Array.isArray(last) ? last : last.items;\n  const kind = Array.isArray(last) ? 'labels' : last.kind;\n  const touched = [];\n  for (const [n, prev] of entries) {\n    if (kind === 'multi') { if (prev === undefined) delete multi[n]; else multi[n] = prev; }\n    else { if (prev === undefined) delete labels[n]; else labels[n] = prev; }\n    touched.push(n);\n  }\n  save(); afterChange(touched);\n}")
    rep("    if (sel.size) assign(label);", "    if (sel.size) { if (multiMode) toggleMulti(label); else assign(label); }")
    rep("    const tag = document.createElement('div');\n    tag.className = 'tag';\n    tag.textContent = lab;\n    cell.appendChild(tag);", "    const tag = document.createElement('div');\n    tag.className = 'tag';\n    tag.textContent = lab;\n    cell.appendChild(tag);\n    const mtag = document.createElement('div');\n    mtag.className = 'mtag';\n    const mc = (multi[it.n] || []).length;\n    mtag.textContent = mc ? '＋' + mc : '';\n    mtag.style.display = mc ? 'block' : 'none';\n    cell.appendChild(mtag);")
    rep("  const tag = c.querySelector('.tag');\n  if (tag) tag.textContent = lab;", "  const tag = c.querySelector('.tag');\n  if (tag) tag.textContent = lab;\n  const mt = c.querySelector('.mtag');\n  if (mt) { const mc = (multi[n] || []).length; mt.textContent = mc ? '＋' + mc : ''; mt.style.display = mc ? 'block' : 'none'; }")
    rep("  if (labels[n]) bits.push('已标：' + labels[n]);", "  if (labels[n]) bits.push('已标：' + labels[n]);\n  if (multi[n] && multi[n].length) bits.push('多人：' + multi[n].join('、'));")
    rep("  if (e.key === 'Backspace') { e.preventDefault(); clearLabels(); return; }", "  if (e.key === 'Backspace') { e.preventDefault(); if (multiMode) clearMulti(); else clearLabels(); return; }")
    rep("  if (e.key === 'Enter') { e.preventDefault(); if (activeChar && sel.size) assign(activeChar); return; }", "  if (e.key === 'Enter') { e.preventDefault(); if (activeChar && sel.size) { if (multiMode) toggleMulti(activeChar); else assign(activeChar); } return; }")
    rep("  if (e.key === '0') { e.preventDefault(); activeChar = SKIP; renderChars(); assign(SKIP); return; }", "  if (e.key === '0') { e.preventDefault(); activeChar = SKIP; renderChars(); if (!multiMode) assign(SKIP); return; }")
    rep("    if (visibleChars[i]) { activeChar = visibleChars[i]; renderChars(); assign(visibleChars[i]); }", "    if (visibleChars[i]) { activeChar = visibleChars[i]; renderChars(); if (multiMode) toggleMulti(visibleChars[i]); else assign(visibleChars[i]); }")
    rep("$('fUntag').onclick = e => { filterUntag = !filterUntag; e.target.classList.toggle('on', filterUntag); buildGrid(); };", "$('fUntag').onclick = e => { filterUntag = !filterUntag; e.target.classList.toggle('on', filterUntag); buildGrid(); };\n$('fMultiMode').onclick = e => { multiMode = !multiMode; e.target.classList.toggle('on', multiMode); e.target.textContent = '多人标注：' + (multiMode ? '开' : '关'); };\n$('fMulti').onclick = e => { filterMulti = !filterMulti; e.target.classList.toggle('on', filterMulti); buildGrid(); };\n$('fMultiGuess').onclick = e => { filterMultiGuess = !filterMultiGuess; e.target.classList.toggle('on', filterMultiGuess); buildGrid(); };")
    rep("  const out = { exportedAt: new Date().toISOString(), labels: labels, customChars: customChars };", "  const out = { exportedAt: new Date().toISOString(), labels: labels, multi: multi, customChars: customChars };")
    rep("    let inc = null, chars = [];\n    if (obj && typeof obj === 'object' && obj.labels && typeof obj.labels === 'object') {\n      inc = obj.labels; chars = Array.isArray(obj.customChars) ? obj.customChars : [];\n    }", "    let inc = null, chars = [], incMulti = null;\n    if (obj && typeof obj === 'object' && obj.labels && typeof obj.labels === 'object') {\n      inc = obj.labels; chars = Array.isArray(obj.customChars) ? obj.customChars : []; incMulti = (obj.multi && typeof obj.multi === 'object') ? obj.multi : null;\n    }")
    rep("    for (const c of chars) if (c && !CHARS.includes(c) && !customChars.includes(c)) customChars.push(c);", "    for (const c of chars) if (c && !CHARS.includes(c) && !customChars.includes(c)) customChars.push(c);\n    if (incMulti) { for (const k of Object.keys(incMulti)) { if (byName.has(k) && Array.isArray(incMulti[k])) { const arr = incMulti[k].filter(x => x && x !== SKIP); if (arr.length) multi[k] = arr; else delete multi[k]; } } }")
    rep("条标记，自建角色 ' + customChars.length + ' 个。", "条标记，多人标注 ' + Object.keys(multi).length + ' 张，自建角色 ' + customChars.length + ' 个。")
    rep("</style>", ".mtag{position:absolute;left:3px;top:3px;background:#2f6fed;color:#fff;font-size:10px;line-height:1;padding:2px 4px;border-radius:4px;z-index:3;display:none}\n</style>")
    rep("<b>Backspace</b> 清除 · <b>Ctrl+Z</b> 撤销</div>", "<b>Backspace</b> 清除 · <b>Ctrl+Z</b> 撤销<br>\n      <b>多人标注</b>：打开后点人物 / 数字键 / Enter = 给选中图追加或移除该人物（可给一张图标多人）；只看已多人标 = 只看已追加了多人的人物图；疑多人图 = 按提示词 2girls/2boys/1girl…1boy 粗筛（仅 16 张）</div>")
    io.open(OUT, "w", encoding="utf-8", newline="\n").write(h)
    print("written", OUT, len(items), "images,", len(people), "people,", len(prompt_g), "prompt groups,", sum(1 for v in prompt_g.values() if len(v)>1), "multi groups,", sum(1 for v in norm_g.values() if len(v)>1), "near groups")

if __name__ == "__main__":
    main()
