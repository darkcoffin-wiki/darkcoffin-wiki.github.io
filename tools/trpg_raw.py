# -*- coding: utf-8 -*-
"""跑团记录（原文）页的渲染层。

数据源：`E:\\DSHwork\\heijiu\\_xx\\发布包\\<团>\\NN.view.md` / `NN.raw.md` / `index.json`
（由整理方生成，本模块**只读不改**）。

产物（由 build_trpg.py 调用）：
  docs/trpg/raw/index.html            按团分组的目录
  docs/trpg/raw/<slug>/<NN>.html      读者版（view.md）
  docs/trpg/raw/<slug>/<NN>-raw.html  原文版（raw.md）
"""
import html
import io
import json
import os
import re

import faces

PKG = r"E:\DSHwork\heijiu\_xx\发布包"
W = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # wiki 根

# 发布包目录名 → 站上的季名（其余同名）
NAME_MAP = {
    "短团·勇者小队与炮灰小队": "短团·西沙",
    "重置版·星都陨落": "短团·重置版·星都陨落",
    "第四季·夜都曙光(上)": "第四季上·夜都曙光",
    "第四季·夜都曙光(下)": "第四季下·夜都曙光",
}

SEC_RE = re.compile(r"^##\s+第\s*(\d+)\s*节\s*$")
CH_RE = re.compile(r"^##\s+第\s*(\d+)\s*场\s*$")
TAG_RE = re.compile(r"^【(场外|检定|骰)】(.*)$")
SPEAK_RE = re.compile(r"^([^\s：:]{1,12})[：:]")


_PN = None


def player_names():
    """玩家名集合（规范名＋别名，去掉括注；另加 KP）。

    用于把「玩家」和「角色／NPC」区分开：名前缀命中这里就标蓝。
    数据来自 data/players.json（37 人，与玩家名册同一份）。
    """
    global _PN
    if _PN is not None:
        return _PN
    # 2026-12-07 跑团方明确：执行官、林登万都是真人玩家（不是 NPC）
    names = {"KP", "执行官"}
    try:
        doc = json.load(io.open(os.path.join(W, "data", "players.json"), encoding="utf-8"))
        for p in doc["players"]:
            for n in [p["name"]] + list(p.get("aliases") or []):
                n = re.sub(r"（.*?）", "", n).strip()
                for part in re.split(r"[／/]", n):
                    part = part.strip()
                    if part:
                        names.add(part)
    except Exception:
        pass
    _PN = names
    return _PN
TAG_CLASS = {"场外": "rl-ooc", "检定": "rl-check", "骰": "rl-dice"}


def clean_rt(realtime):
    """`2026-08-21 20:06 ~ 08-22 02:23（时长 6.3 小时）｜依据：…` → 只留时间部分。"""
    if not realtime:
        return ""
    return re.split(r"[（｜|]", realtime)[0].strip()


def available():
    return os.path.isdir(PKG)


def load():
    """返回 (books, by_season)。

    books: [{"dir": 包内目录名, "season": 站上季名, "场": [ {...} ]}]
    每个场: {"no", "hanzi", "tiao", "secs", "view", "raw"}
    """
    books = []
    for d in sorted(os.listdir(PKG)):
        p = os.path.join(PKG, d)
        if not os.path.isdir(p):
            continue
        idx = os.path.join(p, "index.json")
        if not os.path.exists(idx):
            continue
        meta = json.load(io.open(idx, encoding="utf-8"))
        season = NAME_MAP.get(d, d)
        chs = []
        for f in sorted(os.listdir(p)):
            m = re.match(r"^(\d{2})\.view\.md$", f)
            if not m:
                continue
            no = int(m.group(1))
            rec = next((x for x in meta.get("场", []) if x.get("场") == no), {})
            chs.append({
                "no": no,
                "hanzi": rec.get("汉字", 0),
                "tiao": rec.get("条数", 0),
                "secs": len(rec.get("节") or []),
                "view": os.path.join(p, f),
                "raw": os.path.join(p, "%02d.raw.md" % no),
            })
        books.append({"dir": d, "season": season, "场": chs})
    by_season = {b["season"]: b for b in books}
    return books, by_season


def _is_player(name):
    """名字（含「泡泡／泡影」这种合并写法、带括注的写法）算不算玩家。"""
    names = player_names()
    cand = re.sub(r"（.*?）", "", name).strip()
    if cand in names:
        return True
    return any(p.strip() in names for p in re.split(r"[／/]", cand) if p.strip())


def _speaker(text):
    """「名：内容」→ 玩家名标蓝；NPC／角色保持原样。表情标记顺手换成图。"""
    m = SPEAK_RE.match(text)
    if not m:
        return faces.inline(html.escape(text))
    name, rest = m.group(1), text[m.end():]
    if _is_player(name):
        return '<span class="rl-pn">%s</span>：%s' % (
            html.escape(name), faces.inline(html.escape(rest)))
    return faces.inline(html.escape(text))


def _para(text):
    """一行正文 → <p>，【场外】/【检定】/【骰】 加降权 class，玩家名标蓝，表情换图。"""
    if text.startswith("↪ "):
        return '<p class="rl rl-rep">%s</p>' % faces.inline(html.escape(text))
    img = faces.line_img(text)
    if img:
        return '<p class="rl rec-f-row">%s</p>' % img
    m = TAG_RE.match(text)
    if m:
        cls = TAG_CLASS[m.group(1)]
        return '<p class="rl %s"><span class="rl-tag">%s</span>%s</p>' % (
            cls, m.group(1), _speaker(m.group(2)))
    return '<p class="rl">%s</p>' % _speaker(text)


def render_view(md):
    """把 view.md 渲染成正文 HTML（跳过页头 `## 第 N 场`）。"""
    out = []
    in_det = False
    seen_head = False
    for line in md.split("\n"):
        s = line.rstrip()
        if not s.strip():
            continue
        if s.startswith("<a id="):
            out.append(s)
            continue
        if s.startswith("<details"):
            out.append(s.replace("<details>", '<details class="rec-fold">', 1))
            in_det = True
            continue
        if s.startswith("</details>"):
            out.append("</details>")
            in_det = False
            continue
        m = SEC_RE.match(s)
        if m:
            out.append('<h2 class="rec-sec" id="sec-%s">第 %s 节</h2>' % (m.group(1), m.group(1)))
            continue
        if CH_RE.match(s) and not seen_head:
            seen_head = True          # 页头，已有 h1，跳过
            continue
        seen_head = True
        out.append(_para(s))
    return "\n".join(out)



_MARK = ('<script>(function(){try{var h=document.querySelector("h1");'
         'localStorage.setItem("heijiu_last_read",JSON.stringify('
         '{href:location.pathname.replace(/^.*?\\/trpg\\//,""),'
         'title:h?h.textContent.trim():""}));}catch(e){}})();</script>')


def _mark():
    """把「读到哪了」记进 localStorage，首页读出来提示接着读。"""
    return _MARK

def _chapter_nav(book, entry, prev, nxt, *, raw=False, xprev=None, xnext=None):
    """上一场 / 回到目录 / 下一场 / 切换原文。

    2026-12-12：团内走完接着走下一团——一团最后一场之后直接给「下一团：X 第 1 场」，
    这样从第一季第 1 场能一路「下一场」读到最后一个短团。
    """
    base = "%02d" % entry["no"]
    items = []
    if prev:
        items.append('<a class="pn prev" href="%02d%s.html">← 第 %d 场</a>'
                     % (prev["no"], "-raw" if raw else "", prev["no"]))
    elif xprev:
        items.append('<a class="pn prev cross" href="../%s/%02d%s.html">← 上一团：%s 第 %d 场</a>'
                     % (xprev["slug"], xprev["no"], "-raw" if raw else "",
                        xprev["season"], xprev["no"]))
    items.append('<a class="pn" href="../index.html">本团目录</a>')
    if nxt:
        items.append('<a class="pn next" href="%02d%s.html">第 %d 场 →</a>'
                     % (nxt["no"], "-raw" if raw else "", nxt["no"]))
    elif xnext:
        items.append('<a class="pn next cross" href="../%s/%02d%s.html">下一团：%s 第 %d 场 →</a>'
                     % (xnext["slug"], xnext["no"], "-raw" if raw else "",
                        xnext["season"], xnext["no"]))
    if raw:
        items.append('<a class="pn switch" href="%s.html">← 回到阅读版</a>' % base)
    else:
        items.append('<a class="pn switch" href="%s-raw.html">查看原文 →</a>' % base)
    return '<nav class="pn-nav rec-nav">%s</nav>' % "".join(items)


def render_page(book, entry, sess, prev, nxt, season_label, *, xprev=None, xnext=None):
    """读者版页面 body。sess = sessions.json 里对应的场次（补现实时间）。"""
    md = io.open(entry["view"], encoding="utf-8").read()
    body = render_view(md)
    realtime = (sess or {}).get("fields", {}).get("realtime", "")
    rt = clean_rt(realtime)
    meta = "第 %d 场" % entry["no"]
    bits = ["%s 字" % format(entry["hanzi"], ","),
            "%s 条" % format(entry["tiao"], ",")]
    if entry["secs"]:
        bits.append("%d 节" % entry["secs"])
    return """<article class="rec-page">
<nav class="crumbs"><a href="../../index.html">跑团首页</a> ·
  <a href="../index.html">跑团记录</a> · %s</nav>
<h1>%s · 第 %d 场</h1>
%s
<p class="muted rec-meta">%s%s%s</p>
<div class="rec-toc">%s</div>
%s
%s
</article>""" % (
        html.escape(season_label), html.escape(season_label), entry["no"],
        _xlink(book, entry),
        ("%s ｜ " % html.escape(rt)) if rt else "",
        " · ".join(bits) + ' · <span class="rl-pn">蓝字</span>为玩家', "" if entry["secs"] else "",
        _toc(body), body, _chapter_nav(book, entry, prev, nxt, xprev=xprev, xnext=xnext) + _mark())


def _xlink(book, entry):
    """记录页 → 场次卡 / 季志 的反向链（2026-12-12：两层层层可达）。"""
    slug = _slug(book["season"])
    return ('<p class="rec-xlink">'
            '<a href="../../session/%s-%02d.html">← 本场场次卡</a>'
            '<span class="sep">·</span>'
            '<a href="../../season/%s.html">本季季志 →</a></p>'
            % (slug, entry["no"], slug))


def _toc(body):
    """从渲染结果里抽节标题，做页内目录。"""
    secs = re.findall(r'<h2 class="rec-sec" id="(sec-\d+)">([^<]+)</h2>', body)
    if len(secs) < 2:
        return ""
    links = "".join('<a href="#%s">%s</a>' % (i, html.escape(t)) for i, t in secs)
    return '<span class="rec-toc-h">本场节次</span>%s' % links


def render_raw_page(book, entry, sess, prev, nxt, season_label, *, xprev=None, xnext=None):
    """原文版页面 body：raw.md 原样进 <pre>。"""
    txt = io.open(entry["raw"], encoding="utf-8").read() if os.path.exists(entry["raw"]) else "（无原文）"
    realtime = (sess or {}).get("fields", {}).get("realtime", "")
    rt = clean_rt(realtime)
    return """<article class="rec-page rec-raw">
<nav class="crumbs"><a href="../../index.html">跑团首页</a> ·
  <a href="../index.html">跑团记录</a> · %s</nav>
<h1>%s · 第 %d 场 <span class="muted">原文</span></h1>
%s
<p class="muted rec-meta">%s原始记录逐字（带时间戳与原始账号名，未做改写）</p>
<details class="rec-rawbox" open><summary>原文（%s 字符）· 点标题可收起</summary>
<pre class="rawtext">%s</pre></details>
%s
</article>""" % (
        html.escape(season_label), html.escape(season_label), entry["no"],
        _xlink(book, entry),
        ("%s ｜ " % html.escape(rt)) if rt else "",
        format(len(txt), ","), html.escape(txt),
        _chapter_nav(book, entry, prev, nxt, raw=True, xprev=xprev, xnext=xnext))


def render_index(books, season_meta):
    """目录页：按季分组，列出每场（章）。"""
    total_h = sum(e["hanzi"] for b in books for e in b["场"])
    total_c = sum(e["tiao"] for b in books for e in b["场"])
    total_p = sum(len(b["场"]) for b in books)
    blocks = []
    for b in books:
        slug = _slug(b["season"])
        rows = []
        for e in b["场"]:
            meta = season_meta.get(b["season"], {}).get(e["no"], {})
            rt = clean_rt(meta.get("realtime") or "")
            rows.append(
                '<li><a href="%s/%02d.html">'
                '<span class="rec-h"><b>第 %d 场</b>%s</span>'
                '<span class="rec-rt">%s</span>'
                '<span class="muted rec-sub">%s 字 · %s 条</span></a></li>'
                % (slug, e["no"], e["no"],
                   ('<span class="rec-sec-n">%d 节</span>' % e["secs"]) if e["secs"] > 1 else "",
                   html.escape(rt) if rt else "（时间未明）",
                   format(e["hanzi"], ","), format(e["tiao"], ",")))
        blocks.append(
            '<section class="rec-book" id="%s"><h2>%s</h2>'
            '<p class="muted rec-book-h">%d 场 · %s 字'
            '<a href="../season/%s.html">季志 →</a></p><ol class="rec-list">%s</ol></section>'
            % (slug, html.escape(b["season"]), len(b["场"]),
               format(sum(e["hanzi"] for e in b["场"]), ","), slug, "".join(rows)))
    return """<article class="rec-home">
<nav class="crumbs"><a href="../index.html">跑团首页</a> · 跑团记录</nav>
<h1>跑团记录</h1>
<p class="muted">原始记录按场整理成文：%d 团 · %d 场 · %s 字 · %s 条。
　「阅读版」删去时间戳、把桌外闲聊收起来；「查看原文」给逐字原样。</p>
<div class="rec-legend">
  <span class="rl-tag">场外</span>桌外发言　
  <span class="rl-tag">检定</span>技能检定（技能 → 成败，括号内为出目/目标）　
  <span class="rl-tag">骰</span>没有技能名的掷骰（伤害、随机数）　
  <span class="rl-pn">蓝色名字</span>是玩家（含 KP），黑字是角色／NPC
</div>
%s
</article>""" % (len(books), total_p, format(total_h, ","), format(total_c, ","), "".join(blocks))


_SLUG_CACHE = {}


def _slug(name):
    """与 build_trpg.common.slugify 保持一致（运行时注入，避免循环依赖）。"""
    fn = _SLUG_CACHE.get("fn")
    if fn is None:
        import common  # noqa: WPS433 — 与 build_trpg 同目录，运行时可导入
        fn = common.slugify
        _SLUG_CACHE["fn"] = fn
    return fn(name)
