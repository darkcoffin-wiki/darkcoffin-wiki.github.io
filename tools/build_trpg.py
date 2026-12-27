#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成跑团站（站点 /trpg/）。

数据来自 tools/parse_trpg.py 的产出（trpg-data/*.json）。
页面：
    index.html            跑团首页：12 季卡片 + 统计 + 时间轴入口
    season/<slug>.html    12 个季志页（十节 + 分层序号 + sticky 目录 + 季摘要折叠）
    session/<slug>.html   113 张场次卡（12 字段 + 分层序号 + 上一场/下一场）
    timeline.html         现实时间轴（按季分组；世界层标注）
    assets/*              样式、脚本、搜索索引

跨站互链：只对「结构化名单字段」（在场/地点/登场人物/场次索引）做链接，
数据来自 trpg-data/link_whitelist.json（作者复核后生成；文件不存在则不链）。
**剧情摘要正文一律不链。**

用法：
    python tools/build_trpg.py
    python tools/build_trpg.py --clean
"""
import argparse
import html
import io
import json
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
import common  # noqa: E402
import faces  # noqa: E402
import numbering as NB  # noqa: E402
import trpg_raw  # noqa: E402

W = common.W
TRPG_SRC = os.path.join(W, "trpg-data")
OUT = os.path.join(W, "docs", "trpg")

SITE = {
    "title": "黑柩跑团Wiki",
    "subtitle": "《黑柩》跑团剧情志 · 主线 12 季 + 短团 4 个 · 152 场",
    "description": "把《黑柩》跑团的场次志与季志整理成可浏览、可跳转的 wiki。",
    "disclaimer": "本网站由 AI 生成，内容准确性无法完全保证。",
}

# 友情链接来自 data/site.json（与花絮站共用一份配置）
try:
    _cfg_path = os.path.join(W, "data", "site.json")
    if os.path.exists(_cfg_path):
        _cfg = json.load(io.open(_cfg_path, encoding="utf-8"))
        if _cfg.get("friend_links"):
            SITE["friend_links"] = _cfg["friend_links"]
except Exception as _e:
    print("  （友情链接配置读取失败：%s）" % _e)

# 「剧情摘要」以外的字段才允许做跨站链接
LINKABLE_KEYS = ("present", "places")

# 作者要求的季顺序（不是字典序，也不是纯数字序：第四季要拆上/下，幕间季二在第八季之后）
SEASON_ORDER = [
    "第一季·星灯之谜", "第二季·星都陨落", "第三季·青都疑云",
    "第四季上·夜都曙光", "第四季下·夜都曙光", "第五季·青都大选",
    "第六季·血与火", "第七季·太阳照常升起", "第八季·人民万岁",
    "幕间季二·狂飙", "第九季上·阳谋", "第九季下·再聚",
]
_ORDER_IDX = {n: i for i, n in enumerate(SEASON_ORDER)}


def season_key(name):
    """按作者指定顺序排序；不在表里的排最后（按名字）。"""
    return (_ORDER_IDX.get(name, 999), name)


# ── 短团（作者 2026-10-14：与主线分开归类，首页与时间轴单列）──
SHORT_PREFIX = "短团·"
SHORT_ORDER = [
    "短团·重置版·星都陨落", "短团·西沙", "短团·食龙则肥", "短团·竖棺",
]
_SHORT_IDX = {n: i for i, n in enumerate(SHORT_ORDER)}


def is_short(name):
    return (name or "").startswith(SHORT_PREFIX)


def short_key(name):
    """短团按现实时间先后排；表里没列到的排最后（按名字）。"""
    return (_SHORT_IDX.get(name, 999), name)


def group_label(name):
    """展示名：短团去掉「短团·」前缀。"""
    return name[len(SHORT_PREFIX):] if is_short(name) else name


def clean_time(rt):
    """时间轴用：只保留时间起止，去掉「时长」与「依据」。

    例：
      '2020-01-12 16:45 ~ 2020-01-13 02:18（时长 9.6 小时）｜依据：[…]'
      → '2020-01-12 16:45 ~ 2020-01-13 02:18'
      '2020-01-14 00:43（仅一条时间戳，无结束时间）'
      → 原样保留（无法标记结束时间的情况要说明）
    """
    if not rt:
        return ""
    t = rt.split("｜依据")[0]
    t = t.split("依据：")[0]
    # ① 整段就是时长括号 → 去掉整段（含全角/半角括号）
    t = re.sub("（[^）]*?时长[^）]*?）", "", t)
    t = re.sub(r"\([^)]*?时长[^)]*?\)", "", t)
    # ② 时长嵌在别的说明括号里 → 只摘掉那一小段
    t = re.sub(
        "[\uff1b\uff0c\u3001,;]?\\s*\u65f6\u957f[\\s\\d.]*?(?:\u5c0f\u65f6|\u5206\u949f|\u79d2|\u4e0d\u53ef\u8ba1)", "", t)
    t = re.sub(
        "[\uff1b\uff0c\u3001,;]\\s*(?=\uff09)", "", t)
    t = re.sub(
        "[\uff1b\uff0c\u3001,;]\\s*(?=\\))", "", t)
    t = t.rstrip()
    # ③ 没有区间（缺结束时间戳）→ 统一标注，避免读者误以为「这场就这么短」
    if t and "~" not in t and t.endswith("\uff09"):
        t = re.sub("\uff08[^\uff09]*\uff09$", "", t).rstrip()
    if t and "~" not in t:
        return t + SHORT_TIME_LABEL
    return t.rstrip("\uff5c").strip()


def parse_dt(text):
    """从 '2020-01-12 16:45 ~ …' 里取起始时间，用于排序（无则空串）。"""
    m = re.search(r"(\d{4}-\d{2}-\d{2})(?:\s+(\d{2}:\d{2}))?", text or "")
    return (m.group(1) + " " + (m.group(2) or "00:00")) if m else ""


# ══════════════════════════════════════════════════════════════
# 极简 markdown → HTML（够用即可：粗体、代码、引用、行内换行）
# ══════════════════════════════════════════════════════════════
BOLD = re.compile(r"\*\*(.+?)\*\*")
CODE = re.compile(r"`([^`]+)`")


def inline(text):
    t = html.escape(text or "")
    t = CODE.sub(lambda m: "<code>%s</code>" % m.group(1), t)
    t = BOLD.sub(lambda m: "<strong>%s</strong>" % m.group(1), t)
    return t


def _md_inline(line, link=False, linkable_keys=()):
    """单行的行内标记（code / 加粗 / 跨站链接）。入参是**未转义**文本。"""
    s = html.escape(line)
    s = CODE.sub(lambda m: "<code>%s</code>" % m.group(1), s)
    s = BOLD.sub(lambda m: "<strong>%s</strong>" % m.group(1), s)
    if link and linkable_keys:
        s = crosslink(s, linkable_keys)
    return s


def md_rich(text, link=False, linkable_keys=()):
    """季志正文用：段落 + 有序/无序列表。

    2026-12-12：跑团方指出「第九节不是空节，有 56 条」——内容其实都在，
    只是 mmd() 把整节塞进一个 <p>、靠 <br> 断行，读起来像一堵墙。
    这里按行切块：连续的 `1. ` 出 <ol class="md-list">，连续的 `- ` 出 <ul>，
    其余按空行分段。
    """
    if not text or not text.strip():
        return ""
    out, buf, mode = [], [], None

    def flush():
        if not buf:
            return
        if mode == "bq":
            out.append("<blockquote>%s</blockquote>" % "<br>".join(buf))
        elif mode == "ol":
            out.append('<ol class="md-list">%s</ol>'
                       % "".join("<li>%s</li>" % x for x in buf))
        elif mode == "ul":
            out.append('<ul class="md-list">%s</ul>'
                       % "".join("<li>%s</li>" % x for x in buf))
        else:
            out.append("<p>%s</p>" % "<br>".join(buf))
        buf.clear()

    for raw in text.split("\n"):
        line = raw.rstrip()
        if not line.strip():
            flush()
            mode = None
            continue
        m_bq = re.match(r"^\s*>\s?(.*)$", line)
        m_ul = re.match(r"^\s*[-*・]\s+(.*)$", line)
        m_ol = re.match(r"^\s*\d+[.)]\s+(.*)$", line)
        if m_bq:
            if mode != "bq":
                flush()
                mode = "bq"
            buf.append(_md_inline(m_bq.group(1), link, linkable_keys))
        elif m_ol:
            if mode != "ol":
                flush()
                mode = "ol"
            buf.append(_md_inline(m_ol.group(1), link, linkable_keys))
        elif m_ul:
            if mode != "ul":
                flush()
                mode = "ul"
            buf.append(_md_inline(m_ul.group(1), link, linkable_keys))
        else:
            if mode in ("ol", "ul", "bq"):
                flush()
            mode = "p"
            buf.append(_md_inline(line, link, linkable_keys))
    flush()
    return "".join(out)


def md(text, link=True, linkable_keys=()):
    """把一段 markdown 转成 HTML。link=False 时不做跨站链接。"""
    if not text or not text.strip():
        return ""
    t = html.escape(text)
    # 引用块
    lines, out, quote = t.split("\n"), [], []
    for line in lines:
        if line.startswith("&gt;"):
            quote.append(line[4:].strip())
            continue
        if quote:
            out.append('<blockquote>%s</blockquote>' % "<br>".join(quote))
            quote = []
        out.append(line)
    if quote:
        out.append('<blockquote>%s</blockquote>' % "<br>".join(quote))
    t = "\n".join(out)
    t = CODE.sub(lambda m: "<code>%s</code>" % m.group(1), t)
    t = BOLD.sub(lambda m: "<strong>%s</strong>" % m.group(1), t)
    if link and linkable_keys:
        t = crosslink(t, linkable_keys)
    t = re.sub(r"\n{2,}", "</p><p>", t)
    t = t.replace("\n", "<br>")
    return "<p>%s</p>" % t


# ══════════════════════════════════════════════════════════════
# 跨站互链（只用于结构化名单字段）
# ══════════════════════════════════════════════════════════════
WHITELIST = None
MATCHERS = None


def load_whitelist():
    """读取作者复核过的白名单；不存在则不做任何链接。"""
    global WHITELIST, MATCHERS
    p = os.path.join(TRPG_SRC, "link_whitelist.json")
    if not os.path.exists(p):
        WHITELIST, MATCHERS = set(), []
        return "（白名单尚未生成 → 本版不做跨站链接）"
    d = json.load(io.open(p, encoding="utf-8"))
    WHITELIST = {t for t, ok in (d.get("approved") or {}).items() if ok}
    # 用花絮站的匹配器（词表 + 别名），只保留白名单里的标签
    try:
        import tag_entries as TE
        labels, matchers, entities, ov, contained = TE.load_vocab()
        MATCHERS = [m for m in matchers if m[0] in WHITELIST]
    except Exception as ex:
        MATCHERS = []
        return "（匹配器加载失败：%s）" % ex
    return "文中的名词会自动链到花絮站的对应标签页"


def crosslink(escaped_html, _keys):
    """在已转义的 HTML 里把白名单名字变成指向花絮站标签页的链接。

    注意：入参是**已转义**的 HTML，所以按转义后的名字匹配。
    """
    if not MATCHERS:
        return escaped_html
    # 按名字长度降序，做最长匹配
    cands = sorted(MATCHERS, key=lambda m: -len(m[0]))
    out, i, n = [], 0, len(escaped_html)
    while i < n:
        hit = None
        for variant, label, dim in cands:
            if escaped_html.startswith(variant, i):
                hit = (variant, label)
                break
        if hit:
            variant, label = hit
            slug = SLUGS.get(label)
            if slug:
                out.append('<a class="xlink" href="%shuaxu/tag/%s.html" '
                           'title="花絮站：%s">%s</a>'
                           % (XLINK_REL, slug, html.escape(label), variant))
            else:
                out.append(variant)
            i += len(variant)
        else:
            out.append(escaped_html[i])
            i += 1
    return "".join(out)


SLUGS = {}
PLAYER_COUNT = 0        # main() 里按 data/players.json 填；首页 hero 用它
DICE = None             # main() 里按 trpg-data/dice_recovery.json 填；骰点复核用

# 首页策展数据（tools/../trpg-data/home_curation.json）：
#   intros＝每季一句 ≤60 字简介（跑团方 2026-12-12 定稿）
#   tiers ＝三档记录完整度徽章（以各季志第十节「完整度与存疑」为准）
#   picks ＝「从这里读起」八场，一季只出一场
_CUR_PATH = (os.path.join(W, "data", "trpg_home_curation.json")
             if os.path.exists(os.path.join(W, "data", "trpg_home_curation.json"))
             else os.path.join(TRPG_SRC, "home_curation.json"))
try:
    _CUR = json.load(io.open(_CUR_PATH, encoding="utf-8"))
except Exception as _e:      # noqa: BLE001
    print("[WARN] 首页策展数据缺失（%s）：季卡只用季志概览" % _e)
    _CUR = {}
INTROS = _CUR.get("intros") or {}
TIERS = _CUR.get("tiers") or {}
PICKS = _CUR.get("picks") or []
TIER_KEY = {"完整": "ok", "基本完整": "part", "残缺": "bad"}
RAW_INFO = None         # main() 里按发布包填；首页与导航用
XLINK_REL = "../../"   # 从 session/ 或 season/ 回到站点根

# 只有起始时间戳、无法标记结束时间的场次，统一加这句标注（改这里即可换措辞）
SHORT_TIME_LABEL = "（单条时间戳）"


# ══════════════════════════════════════════════════════════════
# 页面骨架（与花絮站同一套视觉，多一个跨站菜单）
# ══════════════════════════════════════════════════════════════
def friend_links_html(_cfg=None):
    """页脚友情链接（配置在 data/site.json 的 friend_links）。

    _cfg 缺省时从模块级 SITE / site 里取（各站命名不一，故做兼容）。
    """
    cfg = _cfg
    if not isinstance(cfg, dict):
        for _n in ("SITE", "site"):
            _v = globals().get(_n)
            if isinstance(_v, dict):
                cfg = _v
                break
    out = []
    for f in ((cfg or {}).get("friend_links") or []):
        label = html.escape(f.get("label", ""))
        note = f.get("note", "")
        title = ' title="%s"' % html.escape(note) if note else ""
        out.append('<a href="%s"%s target="_blank" rel="noopener">%s</a>'
                   % (html.escape(f.get("url", "#")), title, label))
    return "".join(out) or "—"


def page(title, body, rel, extra_head="", body_class=""):
    # 记录页（body_class="rec"）在读时就往 localStorage 里记一笔，首页据此给「接着读」
    lastread = LAST_READ_JS if body_class == "rec" else ""
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} · {html.escape(SITE['title'])}</title>
<meta name="description" content="{html.escape(SITE['description'])}">
{extra_head}<link rel="icon" type="image/png" href="{rel}../assets/icon.png">
<link rel="apple-touch-icon" href="{rel}../assets/icon.png">
<link rel="stylesheet" href="{rel}../assets/style.css">
<link rel="stylesheet" href="{rel}assets/trpg.css">
</head>
<body class="{body_class}">
<header class="site-head">
  <a class="brand" href="{rel}index.html">黑柩跑团Wiki</a>
  <nav class="site-nav">
    <a href="{rel}index.html">本站首页</a>
    <a href="{rel}raw/index.html">跑团记录</a>
    <a href="{rel}season/index.html">季志</a>
    <a href="{rel}timeline.html">场次志</a>
    <a href="{rel}players.html">玩家</a>
    <a href="{rel}dice.html">骰点</a>
    <span class="nav-sep"></span>
    <a class="nav-other" href="{rel}../huaxu/index.html" title="切换到花絮站">花絮站 →</a>
    <a class="nav-other" href="{rel}../lore/index.html" title="切换到设定站">设定站 →</a>
    <a class="nav-other" href="{rel}../report/index.html" title="切换到分析站">分析站 →</a>
    <a class="nav-other" href="{rel}../index.html" title="三站入口">联合首页</a>
  </nav>
  <div class="search-wrap">
    <input id="q" type="search" placeholder="搜索标题、标签或正文…" autocomplete="off" aria-label="搜索">
    <div id="q-results" class="q-results" hidden></div>
  </div>
</header>
<main>
{body}
</main>
<footer class="site-foot">
  <p class="disclaimer">{html.escape(SITE['disclaimer'])}</p>
  <p>《黑柩》跑团剧情志的整理与索引，内容版权归原作者所有。</p>
  <p class="muted">静态站 · 由 <code>tools/build_trpg.py</code> 生成 ·
     数据源：<code>E:\\黑柩\\黑柩跑团剧情志</code></p>
<p class="friend-links">友情链接：{friend_links_html(SITE)}</p>
</footer>
<a class="to-top" href="#" id="to-top" title="回到顶部" aria-label="回到顶部">↑ 顶部</a>
<script>window.SITE_REL = {json.dumps(rel)};window.SITE_LIST = "session/";window.SITE_INDEX="assets/search.json";</script>
<script src="{rel}../assets/app.js" defer></script>
{lastread}
</body>
</html>
"""


def write_if_changed(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = content.encode("utf-8")
    if os.path.exists(path):
        try:
            if open(path, "rb").read() == data:
                return 0
        except OSError:
            pass
    with open(path, "wb") as fh:
        fh.write(data)
    return 1


# 记录页把自己的位置写进 localStorage，首页读出来给一个「接着读」
LAST_READ_JS = ('<script>(function(){try{'
                'var m=location.pathname.split("/trpg/")[1]||"";'
                'if(!m||m.indexOf("index.html")>=0)return;'
                'var h=document.querySelector("h1");'
                'localStorage.setItem("heijiu_last_read",JSON.stringify('
                '{href:m,title:(document.title.split(" · ")[0]||(h?h.textContent.trim():""))}));'
                '}catch(e){}})();</script>')

# 首页读 localStorage：把「从第一季第 1 场开始读」换成「刚刚读到这了」，下面补一行上次读到哪
READ_JS_TPL = ('<script>(function(){try{var raw=localStorage.getItem("heijiu_last_read");'
               'if(!raw)return;var r=JSON.parse(raw);if(!r||!r.href)return;'
               'var a=document.querySelector(".hero-rec .biggo");'
               'if(a){a.setAttribute("href",r.href);a.textContent="刚刚读到这了 →";'
               'if(r.title)a.setAttribute("title","上次读到："+r.title);}'
               'var p=document.getElementById("lastread");if(!p)return;'
               'if(r.title){p.hidden=false;'
               'var s=document.createElement("span");s.textContent="上次读到：";'
               'var b=document.createElement("a");b.href=r.href;b.textContent=r.title;'
               'var c=document.createElement("a");c.href=%s;c.textContent="从头读起 →";'
               'p.appendChild(s);p.appendChild(b);'
               'p.appendChild(document.createTextNode(" ｜ "));p.appendChild(c);}'
               '}catch(e){}})();</script>')


# ══════════════════════════════════════════════════════════════
# 页类型
# ══════════════════════════════════════════════════════════════
def session_slug(s):
    return "%s-%02d" % (common.slugify(s["season"]), s["no"])


def season_slug(name):
    return common.slugify(name)


def nav_prev_next(sess, i):
    out = []
    if i > 0:
        p = sess[i - 1]
        out.append('<a class="pn prev" href="%s.html">← 上一场：%s 第%d场</a>'
                   % (session_slug(p), p["season"], p["no"]))
    if i + 1 < len(sess):
        n = sess[i + 1]
        out.append('<a class="pn next" href="%s.html">下一场：%s 第%d场 →</a>'
                   % (session_slug(n), n["season"], n["no"]))
    return '<nav class="pn-nav">%s</nav>' % "".join(out)


def render_season(s, sess_of_season, all_sess):
    # 第 1 层锚到小节，第 2 层锚到对应的折叠块（否则点了没反应）
    toc_parts, beat_i = [], 0
    for i, t in enumerate(s["toc"], 1):
        if t["level"] == 1:
            toc_parts.append('<li class="l1"><a href="#sec-%d">%s</a></li>'
                             % (i, html.escape(t["title"])))
        else:
            beat_i += 1
            toc_parts.append('<li class="l2"><a href="#beat-%d">%s</a></li>'
                             % (beat_i, html.escape(t["title"])))
    toc = "".join(toc_parts)
    parts = []
    for i, sec in enumerate(s["sections_numbered"], 1):
        pure = sec["pure"]
        body = sec["text"]
        # 季摘要：按小节折叠（最大的一节 5.7 万字，必须折叠）
        if pure == "季摘要" and s["summary"]:
            # 2026-12-12：单节超过 1500 字就默认收起（第六季有一节 5.7 万字，
            # 留着展开等于一堵墙）；另给一个「全部展开」，想顺着读时一键铺开。
            blocks = "".join(
                '<details class="sub" id="beat-%d"%s><summary>%s'
                '<span class="muted">（约 %s 字）</span></summary>%s</details>'
                % (j + 1, " open" if len(p["text"]) < 1500 else "",
                   html.escape(p["numbered"]), format(len(p["text"]), ","),
                   md_rich(p["text"]))
                for j, p in enumerate(s["summary"]))
            beat_js = ('<script>(function(){var d=document.querySelectorAll('
                       '"#sec-%d details.sub"),b=document.getElementById("sub-toggle-%d");'
                       'if(!b||!d.length)return;var open=false;b.onclick=function(e){'
                       'e.preventDefault();open=!open;for(var i=0;i<d.length;i++)d[i].open=open;'
                       'b.textContent=open?"全部收起":"全部展开";};})();</script>'
                       % (i, i))
            parts.append(
                '<section class="sec" id="sec-%d"><h2>%s</h2>'
                '<p class="muted">本季摘要共 %d 个小节，点击标题展开；'
                '<a href="#" id="sub-toggle-%d">全部展开</a>。</p>%s%s'
                '<p class="back"><a href="#toc">↑ 回到目录</a></p></section>'
                % (i, html.escape(sec["title"] if "title" in sec else sec["no"] + pure),
                   len(s["summary"]), i, blocks, beat_js))
            continue
        if pure == "场次索引" and s["index"]:
            # 表里每行要能点到「这一场的记录」——场号取自 session 列表，顺序与索引行一致
            rec_no = [x["no"] for x in sess_of_season]
            rows = "".join(
                "<tr><td>%s</td><td class=\"mono\">%s</td><td>%s</td><td>%s</td>"
                "<td><a href=\"../raw/%s/%02d.html\">记录</a></td></tr>"
                % (html.escape(r["id"]), html.escape(r["realtime"]),
                   html.escape(r["place"]), md(r["gist"]).replace("<p>", "").replace("</p>", ""),
                   season_slug(s["name"]), rec_no[s["index"].index(r)])
                for r in s["index"])
            table = ('<div class="tw"><table class="idx"><thead><tr>'
                     '<th>场</th><th>现实时间</th><th>地点</th><th>一句话</th><th>记录</th>'
                     '</tr></thead><tbody>%s</tbody></table></div>' % rows)
            cards = ('<div class="sess-grid">%s</div>' % "".join(
                '<div class="sess-card"><a class="sess-main" href="../session/%s.html">'
                '<b>第 %d 场</b>'
                '<span class="mono">%s</span><span class="muted">%d 字 · 决策 %d · 骰点 %d</span></a>'
                '<a class="sess-rec" href="../raw/%s/%02d.html" title="这一场当时的原样记录">记录</a></div>'
                % (session_slug(x), x["no"], html.escape(
                    (x["fields"].get("realtime") or "")[:38]),
                   x["hanzi"], x["n_decisions"], x["n_dice"],
                   season_slug(s["name"]), x["no"])
                for x in sess_of_season))
            parts.append('<section class="sec" id="sec-%d"><h2>%s</h2>%s%s'
                         '<p class="back"><a href="#toc">↑ 回到目录</a></p></section>'
                         % (i, html.escape(sec["no"] + pure), table, cards))
            continue
        parts.append('<section class="sec" id="sec-%d"><h2>%s</h2>%s'
                     '<p class="back"><a href="#toc">↑ 回到目录</a></p></section>'
                     % (i, html.escape(sec["no"] + pure), md_rich(body)))

    ov = s.get("overview") or {}
    meta_rows = "".join('<tr><th>%s</th><td>%s</td></tr>'
                        % (html.escape(k), md(v).replace("<p>", "").replace("</p>", ""))
                        for k, v in ov.items())
    # 短团用「团」的措辞（作者 2026-10-14：短团与主线分开归类）
    _short = is_short(s["name"])
    _sh = group_label(s["name"]) if _short else s["name"]
    _zhi = "团志" if _short else "季志"
    _anchor = "shorts" if _short else "seasons"
    _ov = "本团概览" if _short else "本季概览"
    _rec = (DICE or {}).get("by_season", {}).get(s["name"])
    _rec_html = ""
    if _rec:
        _victim = ("<br>季志里的骰点栏<b>只收了 KP 发出的指令、没抄骰子回的那行结果</b>，"
                   "所以条数明显偏少。<b>季志正文若写着「本场骰点记录未记」，"
                   "按原始记录并不成立。</b>"
                   ) if _rec["a_format_victim"] else ""
        _rec_html = (
            '<section class="card dice-rec"><h2 class="plain">骰点（原始记录复核）</h2>'
            '<p class="muted">原始记录里本季共 <b>%d</b> 条检定；其中 <b>%d</b> 条带机器人原文的成败、'
            '<b>%d</b> 条带目标值。判成败的依据：%s。%s</p>'
            '<p class="muted">逐场条数与口径说明见 <a href="../dice.html">骰点复核</a>。</p></section>'
            % (_rec["checks"], _rec["tagged"], _rec["with_target"],
               html.escape(_rec["basis"]), _victim))

    body = f"""<article class="season-page">
<nav class="crumbs"><a href="../index.html">跑团首页</a> · <a href="../index.html#{_anchor}">{_zhi}</a> · {html.escape(_sh)}</nav>
<h1>{html.escape(_sh)} <span class="muted">{_zhi}</span></h1>
<p class="muted">{len(sess_of_season)} 场 · {sum(x['hanzi'] for x in sess_of_season):,} 汉字 ·
   本页 {sum(len(x['text']) for x in s['sections_numbered']):,} 字符</p>
{_rec_html}
<section class="card"><h2 class="plain">{_ov}</h2><div class="tw"><table class="kv">{meta_rows}</table></div></section>
<nav class="toc" id="toc"><h2 class="plain">目录</h2><ol>{toc}</ol></nav>
{''.join(parts)}
{nav_season_all(all_sess, s['name'])}
</article>"""
    return body


def nav_season_all(all_sess, cur):
    """季导航：主线与短团分两组列出（短团展示名不带前缀）。"""
    def link(n):
        return ('<a class="%s" href="%s.html">%s</a>'
                % ("cur" if n == cur else "", season_slug(n),
                   html.escape(group_label(n))))

    mains = [x["name"] for x in sorted(all_sess, key=lambda x: season_key(x["name"]))
             if not is_short(x["name"])]
    shorts = [x["name"] for x in sorted(all_sess, key=lambda x: short_key(x["name"]))
              if is_short(x["name"])]
    html_ = '<nav class="season-nav"><h3>主线</h3>%s' % "".join(link(n) for n in mains)
    if shorts:
        html_ += '<h3>短团</h3>%s' % "".join(link(n) for n in shorts)
    return html_ + "</nav>"


def render_session(s, i, sess, seasons_by_name):
    fields = []
    for f in s["fields_numbered"]:
        key, title, text = f["key"], f["title"], f["text"]
        if not text.strip():
            continue
        if key == "summary" and s["summary_parts"]:
            # 第 1 节默认展开（作者要求）
            blocks = "".join(
                '<details class="sub" id="beat-%d"%s><summary>%s</summary>%s</details>'
                % (j + 1, " open" if j == 0 else "",
                   html.escape(p["numbered"]), md(p["text"]))
                for j, p in enumerate(s["summary_parts"]))
            inner = blocks
        elif key == "decisions" and s["decisions"]:
            inner = "<ol class=\"dec\">%s</ol>" % "".join(
                "<li>%s</li>" % md(d).replace("<p>", "").replace("</p>", "")
                for d in s["decisions"])
        elif key == "dice" and s["dice"]:
            rows = ""
            for d in s["dice"]:
                cells = d["parts"]
                verdict = next((c for c in cells if "成功" in c or "失败" in c), "")
                cls = "ok" if "成功" in verdict else ("bad" if "失败" in verdict else "")
                rows += "<tr class=\"%s\">%s</tr>" % (
                    cls, "".join("<td>%s</td>" % html.escape(c) for c in cells))
            inner = ('<div class="tw"><table class="dice"><tbody>%s</tbody></table></div>'
                     '<p class="muted">共 %d 条骰点；其中可判定成败的已标注颜色。</p>'
                     % (rows, len(s["dice"])))
        elif key == "hooks" and s["hooks"]:
            inner = "<ul class=\"hooks\">%s</ul>" % "".join(
                "<li>%s</li>" % md(h).replace("<p>", "").replace("</p>", "")
                for h in s["hooks"])
        else:
            # 只有「在场」「地点」这类结构化名单才做跨站链接
            inner = md_rich(text, link=(key in LINKABLE_KEYS),
                            linkable_keys=(key,))
        fields.append('<section class="field" id="f-%s"><h2>%s</h2>%s'
                      '<p class="back"><a href="#toc">↑ 回到目录</a></p></section>'
                      % (key, html.escape(title), inner))

    _l1 = [t for t in s["toc"] if t["level"] == 1]
    _tp, _beat = [], 0
    for _k, _t in enumerate(_l1):
        _tp.append('<li class="l1"><a href="#f-%s">%s</a></li>'
                   % (s["fields_numbered"][_k]["key"], html.escape(_t["title"])))
    for _t in [t for t in s["toc"] if t["level"] == 2]:
        _beat += 1
        _tp.append('<li class="l2"><a href="#beat-%d">%s</a></li>'
                   % (_beat, html.escape(_t["title"])))
    toc = "".join(_tp)
    extra = ""
    if s.get("extra"):
        extra = ('<section class="sec"><h2>附加条目</h2>%s</section>'
                 % "".join('<h3>%s</h3>%s' % (html.escape(k), md(v))
                           for k, v in s["extra"].items()))
    season = seasons_by_name.get(s["season"], {})
    ov = (season.get("overview") or {})
    badge = ("本季完整度：" + ov.get("完整度", "—")[:60]) if ov else ""
    _season_rec = (DICE or {}).get("by_season", {}).get(s["season"]) or {}
    _n_rec = (_season_rec.get("sessions") or {}).get(str(s["no"]))
    _rec_html = ""
    if _n_rec is not None:
        _rec_html = (
            '<p class="dice-rec-line">原始记录里本场有 <b>%d</b> 条检定%s'
            '　<a href="../dice.html">骰点复核</a></p>'
            % (_n_rec,
               ("（季志标了「未记」，但原始记录里确实有这些检定——季志只抄了 KP 发出的指令）"
                if s["n_dice"] == 0 else
                "（季志的骰点栏只收了指令，可能少列）") if s["n_dice"] < _n_rec else ""))
    elif _season_rec:
        # 复核表里没有这一场的桶：中点切分没把检定归到这里
        _rec_html = (
            '<p class="dice-rec-line muted">原始记录里没有归到本场的检定%s'
            '　<a href="../dice.html">骰点复核</a></p>'
            % ("（季志的骰点栏为空，与复核结果一致）" if s["n_dice"] == 0 else
               "（季志列了 %d 条，复核时没在这段记录里找到对应条目）" % s["n_dice"]))
    raw_btn = ('<p class="sess-rec-link"><a class="sess-rec-btn" href="../raw/%s/%02d.html">查看本场跑团记录</a></p>'
               % (common.slugify(s['season']), s['no']))
    return f"""<article class="sess-page">
<nav class="crumbs"><a href="../index.html">跑团首页</a> ·
  <a href="../season/{season_slug(s['season'])}.html">{html.escape(group_label(s['season']))}</a> ·
  第 {s['no']} 场</nav>
<h1>{html.escape(group_label(s['season']))} · 第 {s['no']} 场</h1>
<p class="muted">{s['hanzi']:,} 汉字 · 决策点 {s['n_decisions']} 条 · 骰点 {s['n_dice']} 条
   {('· ' + html.escape(badge)) if badge else ''}</p>
{_rec_html}
<nav class="toc" id="toc"><h2 class="plain">目录</h2><ol>{toc}</ol></nav>
{raw_btn}
{''.join(fields)}
{extra}
{nav_prev_next(sess, i)}
</article>"""


def render_timeline(sess, seasons):
    """按季分组列出现实时间；世界层用标记显示。

    作者 2026-10-14：分「主线」与「短团」两组，短团单列在时间轴末尾。
    """
    by_season = {}
    for s in sorted(sess, key=lambda x: (season_key(x["season"]), x["no"])):
        by_season.setdefault(s["season"], []).append(s)

    def build_group(sel, keyf):
        out = []
        for s in sorted([x for x in seasons if sel(x["name"])],
                        key=lambda x: keyf(x["name"])):
            items = by_season.get(s["name"], [])
            if not items:
                continue
            rows = ""
            for x in items:
                rt = clean_time(x["fields"].get("realtime", ""))
                wl = x["fields"].get("world_layer", "")
                tier = ("主世界" if wl.startswith("主世界") else
                        ("未明" if wl.startswith("未明") else "多层/其他"))
                key = ("main" if tier == "主世界"
                       else ("unk" if tier == "未明" else "multi"))
                rows += ('<li class="tl-item" data-wl="%s">'
                         '<a href="session/%s.html">第 %d 场</a>'
                         '<span class="tl-time mono">%s</span>'
                         '<span class="wl wl-%s">%s</span>'
                         '<a class="tl-rec" href="raw/%s/%02d.html"'
                         ' title="这一场当时的原样记录">记录</a></li>'
                         % (key, session_slug(x), x["no"], html.escape(rt),
                            key, tier, season_slug(x["season"]), x["no"]))
            out.append('<section class="tl-season"><h2>%s '
                       '<span class="muted">%d 场</span> '
                       '<span class="muted mono">%s</span></h2>'
                       '<ul class="timeline">%s</ul></section>'
                       % (html.escape(group_label(s["name"])), len(items),
                          html.escape((s.get("overview") or {}).get("现实时间", "")[:44]),
                          rows))
        return out

    blocks = []
    main_blocks = build_group(lambda n: not is_short(n), season_key)
    if main_blocks:
        blocks.append('<section class="tl-group"><h2 class="group-h">主线</h2>%s</section>'
                      % "".join(main_blocks))
    short_blocks = build_group(is_short, short_key)
    if short_blocks:
        blocks.append('<section class="tl-group tl-short"><h2 class="group-h">短团</h2>'
                      '<p class="muted">与主线分开的短团，现实时间靠后、与主季不重叠。</p>'
                      '%s</section>' % "".join(short_blocks))
    return """<article class="timeline-page">
<nav class="crumbs"><a href="index.html">跑团首页</a> · 场次志</nav>
<h1>场次志</h1>
<p class="muted">按<strong>现实时间</strong>（跑团实际发生的时刻）排列，来自记录时间戳。
游戏内时间在原作里有意模糊，故此处不作为主轴。短团另列一组，见页面末尾。</p>
<div class="filters">
  <button data-filter="wl" data-value="">全部</button>
  <button data-filter="wl" data-value="main">主世界</button>
  <button data-filter="wl" data-value="multi">多层/其他</button>
  <button data-filter="wl" data-value="unk">未明</button>
  <button data-filter="" data-value="">清除</button>
</div>
%s
</article>""" % "".join(blocks)


def render_players(doc):
    """玩家名册页（作者 2026-11-09 指定）。

    数据全部来自 `data/players.json`（由 tools/parse_players.py 从「玩家活跃表」
    与「玩家名册」生成），这一页只做排版，不做任何推断——
    尤其**不猜「谁演了哪个角色」**：跑团站的「在场」只记玩家角色名，没有玩家→角色的映射。
    """
    ps = doc["players"]
    seasons = doc["seasons"]

    def nm(name):
        """名字若在花絮站也是一个标签，就链过去（同一个名字，两边都能查）。"""
        slug = SLUGS.get(name)
        if slug:
            return ('<a href="../huaxu/tag/%s.html" title="花絮站里也有这个名字">%s</a>'
                    % (html.escape(slug), html.escape(name)))
        return html.escape(name)

    rows = []
    for p in ps:
        rows.append(
            '<tr id="p-%d"><td class="num mono">%d</td><td>%s</td>'
            '<td class="num mono">%s</td>'
            '<td class="num mono">%d</td><td class="mono">%s</td>'
            '<td class="mono">%s</td><td class="ali">%s</td></tr>'
            % (p["no"], p["no"], nm(p["name"]),
               format(p["total"], ","), p["scenes"],
               html.escape(p["first"] or "—"), html.escape(p["last"] or "—"),
               "／".join(html.escape(a) for a in p["aliases"]) or "—"))

    thead = "".join('<th class="num">%s</th>' % html.escape(s) for s in seasons)
    srows = []
    for p in ps:
        tds = "".join(
            '<td class="num mono">%s</td>'
            % (format(p["seasons"][s], ",") if p["seasons"].get(s) else "")
            for s in seasons)
        srows.append('<tr><td class="mono">%s</td>%s</tr>'
                     % (html.escape(p["name"]), tds))

    return f"""<article class="players-page">
<nav class="crumbs"><a href="index.html">跑团首页</a> · 玩家名册</nav>
<h1>玩家名册</h1>
<p class="lede">共 <strong>{len(ps)}</strong> 人。一人一行；同一玩家的多个角色／别名已合并。
活跃数＝该玩家在记录里的发言条数（不含表情、系统提示和场景指令）。</p>
<p class="muted">第二、三季记录不全，那两季的数字只能当参考。名字能在花絮站查到的，会链到对应标签页。</p>
<div class="tw"><table class="idx">
<thead><tr><th class="num">#</th><th>玩家</th><th class="num">总计</th>
<th class="num">实场</th><th>首次</th><th>末次</th><th>主要用名</th></tr></thead>
<tbody>{''.join(rows)}</tbody>
</table></div>

<h2>逐季发言</h2>
<p class="muted">左列是玩家，列是季与短团，格子是发言条数（空白＝该季没参加）。</p>
<div class="tw"><table class="idx">
<thead><tr><th>玩家</th>{thead}</tr></thead>
<tbody>{''.join(srows)}</tbody>
</table></div>
</article>"""


def render_dice(dice):
    """骰点复核页：结论、根因、全团表、按场、口径与下载。"""
    by = dice["by_season"]
    order = ["第一季·星灯之谜", "第二季·星都陨落", "第三季·青都疑云",
             "第四季上·夜都曙光", "第四季下·夜都曙光", "第五季·青都大选",
             "第六季·血与火", "第七季·太阳照常升起", "第八季·人民万岁",
             "第九季上·阳谋", "第九季下·再聚", "幕间季二·狂飙",
             "短团·重置版·星都陨落", "短团·竖棺", "短团·西沙", "短团·食龙则肥"]
    order = [x for x in order if x in by] + [x for x in by if x not in order]
    tot = dice["total"]

    rows = []
    for name in order:
        r = by[name]
        cls = ' class="hot"' if r["a_format_victim"] else ""
        rows.append(
            '<tr%s><td><a href="season/%s.html">%s</a></td><td class="mono">%d</td>'
            '<td class="mono">%d</td><td class="mono">%d</td><td>%s</td></tr>'
            % (cls, season_slug(name), html.escape(group_label(name)),
               r["checks"], r["tagged"], r["with_target"], html.escape(r["basis"])))
    table = ('<div class="tw"><table class="dice-sum"><thead><tr>'
             '<th>团 / 季</th><th>检定条数</th><th>带原文成败</th><th>带目标值</th>'
             '<th>判成败依据</th></tr></thead><tbody>%s</tbody>'
             '<tfoot><tr><th>合计</th><th class="mono">%d</th><th class="mono">%d</th>'
             '<th class="mono">%d</th><th></th></tr></tfoot></table></div>'
             % ("".join(rows), tot["checks"], tot["tagged"], tot["with_target"]))

    # 按场明细（每季一张折叠表）
    sess_blocks = []
    for name in order:
        r = by[name]
        ss = sorted(((int(k), v) for k, v in (r.get("sessions") or {}).items()))
        if not ss:
            continue
        # 第七季有一个「0」桶：归位时落在第 1 场起点之前，站上没有「第 0 场」这张卡
        def _row(no, n):
            if no < 1:
                return ('<tr><td>场前（没分到场）</td><td class="mono">%d</td>'
                        '<td class="muted">落在第 1 场开始之前</td></tr>' % n)
            return ('<tr><td>第 %d 场</td><td class="mono">%d</td>'
                    '<td><a href="session/%s.html">看场次卡</a></td></tr>'
                    % (no, n, session_slug({"season": name, "no": no})))
        cells = "".join(_row(no, n) for no, n in ss)
        sess_blocks.append(
            '<details class="sub"><summary>%s　<span class="muted">%d 条 · %d 场</span></summary>'
            '<div class="tw"><table class="dice-sum"><thead><tr><th>场</th><th>检定</th><th></th>'
            '</tr></thead><tbody>%s</tbody></table></div></details>'
            % (html.escape(group_label(name)), r["checks"], len(ss), cells))

    victims = "、".join(html.escape(x) for x in dice["a_format_victims"])
    return f"""<article class="dice-page">
<nav class="crumbs"><a href="index.html">跑团首页</a> · 骰点复核</nav>
<h1>骰点复核</h1>
<p class="lede">每一场里掷过的骰子都在这儿：全 16 团 <b>{format(tot['checks'], ',')}</b> 条检定，
其中 <b>{format(tot['tagged'], ',')}</b> 条带机器人原文的成败、<b>{format(tot['with_target'], ',')}</b> 条带目标值。
点团名可去对应季志。</p>

<section>
  <h2>全团表</h2>
  {table}
  <p class="muted">本表的 <b>{format(tot['checks'], ',')}</b> 条，是逐条扫<strong>原始记录</strong>得到的行数。
     第五季第 1～4 天只存在于准正式补录里（原始记录缺这一段），那一段的 58 条骰不在本表口径内，
     所以<strong>跑团记录页面上的骰点合计是 4,482</strong>——两者不是一回事，别直接对减。</p>
  <p class="muted">「带原文成败」＝机器人自己在回执里写了成功／失败／大成功／大失败；
     「推算」＝只有出目与目标值，按 COC7 反推（≤目标 常规、≤目标/2 困难、≤目标/5 极难、1 大成功、100 大失败），
     <b>只能当参考，不要当原文引用</b>。</p>
</section>

<section>
  <h2>按场明细</h2>
  <p class="muted">每一场按时间归到最近的一场（从本场开始到下一场开始之间都算本场），不是原文标注的起止；
     只有单条时间戳或写「次日」的场次，最多可能差半小时。</p>
  {"".join(sess_blocks)}
</section>

<section class="card">
  <h2 class="plain">已知局限（照这个口径读）</h2>
  <ul class="gaps">
    <li>五、六、八（第 7 场起）、九上、幕间二、重置版、二、三：机器人不给成败标签，只能用出目与目标值推算。</li>
    <li>第三季 35/81 条无目标值（原文写「由于80」「由于困难聆听 30」这类），无法判成败。</li>
    <li>技能名带人名：<code>侦查</code>／<code>鸣侦查</code>／<code>小智侦查</code> 混用，按技能统计前要先剥人名前缀。</li>
    <li>准正式记录合集是另一层材料，没有并进来，避免与原始记录重复计数。</li>
    <li>「季志」里的骰点条数是按季志正文列出的行数算的（只收了 KP 发出的指令），与本页的「检定条数」不是同一把尺，不可直接加减。</li>
  </ul>
</section>

<section>
  <h2>全量表</h2>
  <p>4,418 行的逐条明细（时间、掷骰名、技能、目标、出目、原文成败、推算成败、格式）：
     <a href="assets/dice-checks.csv" download>下载 dice-checks.csv</a>（约 380 KB，带 BOM，Excel 直接打开）</p>
</section>
</article>"""


def _count_page_dice(books):
    """跑团记录页面上的骰点行数（【检定】＋【骰】），含准正式补录。"""
    n = 0
    for b in books:
        for e in b["场"]:
            try:
                for line in io.open(e["view"], encoding="utf-8"):
                    if line.startswith("【检定】") or line.startswith("【骰】"):
                        n += 1
            except OSError:
                pass
    return n


def render_index(sess, seasons, whitelist_note):
    """首页 = 跑团记录的书封 + 十六团目录。

    2026-12-12 作者定的次序：**记录才是面向初读者的主干**，季志与场次志降到
    「要查的时候才用」。所以第一屏给一个不用想的起点（第一季第 1 场），
    第二屏就是十六个团；季卡（完整度、伏笔、骰点）搬去 season/index.html。
    """
    rinfo = RAW_INFO or {}
    by_season = rinfo.get("by_season") or {}

    def book_card(s):
        x = [y for y in sess if y["season"] == s["name"]]
        slug = season_slug(s["name"])
        tier = TIERS.get(s["name"], "")
        info = by_season.get(s["name"]) or {}
        n = info.get("场") or len(x)
        zi = info.get("字") or sum(y["hanzi"] for y in x)
        first = "raw/%s/%02d.html" % (slug, (x[0]["no"] if x else 1))
        return ('<div class="season-card%s">'
                '<a class="sc-main" href="%s">'
                '<p class="sc-tier sc-tier-%s" title="这一季的记录完整度，详见该季季志第十节">%s</p>'
                '<h3>%s</h3>'
                '<p class="sc-intro">%s</p>'
                '<p class="muted sc-num">%d 场 · %s 字</p>'
                '</a>'
                '<p class="sc-links">'
                '<a class="sc-rec" href="raw/index.html#%s" title="这一团全部场次的记录目录">目录 →</a>'
                '<a class="sc-sec" href="season/%s.html" title="这一团的季志">季志 →</a>'
                '</p></div>'
                % (" warn" if tier == "残缺" else "",
                   first, TIER_KEY.get(tier, "unknown"), html.escape(tier),
                   html.escape(group_label(s["name"])),
                   html.escape(INTROS.get(s["name"], "")),
                   n, format(zi, ","), slug, slug))

    def pick(p, idx):
        x = next((y for y in sess
                  if y["season"] == p["season"] and y["no"] == p["no"]), None)
        if x is None:
            return ""
        sslug = season_slug(p["season"])
        return ('<div class="pick-card"><a class="pick-main" href="session/%s.html">'
                '<p class="pick-no">精选 %02d</p>'
                '<h3>%s <span class="muted">第 %d 场</span></h3>'
                '<p class="pick-why">%s</p>'
                '<p class="mono">%s</p>'
                '</a>'
                '<a class="pick-rec" href="raw/%s/%02d.html"'
                ' title="这一场当时的原样记录">记录 →</a></div>'
                % (session_slug(x), idx,
                   html.escape(group_label(p["season"])), int(x["no"]),
                   html.escape(p["why"]),
                   html.escape(re.split(r"[（｜|]", x["fields"].get("realtime") or "")[0].strip()),
                   sslug, int(x["no"])))

    main_ss = sorted([x for x in seasons if not is_short(x["name"])],
                     key=lambda x: season_key(x["name"]))
    short_ss = sorted([x for x in seasons if is_short(x["name"])],
                      key=lambda x: short_key(x["name"]))
    main_cards = "".join(book_card(s) for s in main_ss)
    short_cards = "".join(book_card(s) for s in short_ss)
    tot_h = sum(x["hanzi"] for x in sess)

    ordered = sorted(sess, key=lambda x: (season_key(x["season"]), x["no"]))
    start_href = ("raw/%s/%02d.html" % (season_slug(ordered[0]["season"]), ordered[0]["no"])
                  if ordered else "raw/index.html")

    picks_html = "".join(pick(p, i + 1) for i, p in enumerate(PICKS))
    picks_block = ""
    if picks_html:
        picks_block = (
            '<section id="picks"><h2>场次精选</h2>'
            '<p class="muted">这八场都能单独看懂：进去就是完整的一场，不需要前情。'
            '想看整理稿点卡片；想看他们当时怎么说话，点右下角的<b>记录 →</b>。</p>'
            '<div class="pick-grid">%s</div></section>' % picks_html)

    n_checks = format(DICE["total"]["checks"], ",") if DICE else "4,418"
    tools_block = (
        '<section id="tools"><h2>资料导航</h2>'
        '<p class="muted">季志和场次志能够帮助你在不读原文的情况下快速了解相应内容，另附玩家名册和骰点复核。</p>'
        '<div class="door-grid">'
        '<a class="door" href="season/index.html"><p class="door-tag">考证</p>'
        '<h3>季志 %d 份</h3>'
        '<p>每季一页：本季概览、场次索引、季摘要、登场人物、势力与组织动态、骰点统计、'
        '未收伏笔、完整度与存疑。想核对「这一季讲了什么、哪些没记全」，来这里。</p>'
        '<p class="mono">%d 份 · %d 张场次卡 · %s 汉字</p>'
        '<span class="door-go">进季志总览 →</span></a>'
        '<a class="door" href="timeline.html"><p class="door-tag">索引</p>'
        '<h3>场次志</h3>'
        '<p>%d 场按现实时间排成一行一场，标了世界层；想按时间顺序扫一遍，用这个。</p>'
        '<p class="mono">%d 场 · 按现实时间</p>'
        '<span class="door-go">看时间线 →</span></a>'
        '<a class="door" href="players.html"><p class="door-tag">索引</p>'
        '<h3>玩家名册</h3>'
        '<p>谁在这几个团里说过话、用过哪些名字、各说了多少条。</p>'
        '<p class="mono">%s 人</p><span class="door-go">看名册 →</span></a>'
        '<a class="door" href="dice.html"><p class="door-tag">考证</p>'
        '<h3>骰点复核</h3>'
        '<p>%s 条检定的出目、目标值与成败，标出哪些是原文标签、哪些是反推。'
        '季志里的「骰点 N 条」只算了指令，两者不能直接加减。</p>'
        '<p class="mono">%s 条</p><span class="door-go">看骰点 →</span></a>'
        '</div></section>'
        % (len(seasons), len(seasons), len(sess), format(tot_h, ","), len(sess), len(sess),
           PLAYER_COUNT or "—", n_checks, n_checks))

    short_block = ""
    if short_cards:
        short_block = (
            '<h2>短团记录</h2>'
            '<p class="muted">与主线不接续，读完就能放下。'
            '西沙、食龙则肥、竖棺三团都发生在<b>战后 5 年 5 月</b>——原始记录里没写纪年，这是作者的设定口径。</p>'
            '<div class="season-grid short-grid">%s</div>' % short_cards)

    disc = html.escape(SITE["disclaimer"])
    n_sess = len(sess)
    big_zi = format(rinfo.get("hanzi") or tot_h, ",")
    big_tiao = format(rinfo.get("tiao") or 0, ",")
    pool = ["raw/%s/%02d.html" % (season_slug(x["season"]), int(x["no"]))
            for x in ordered]
    read_js = READ_JS_TPL % json.dumps(start_href)
    random_js = ('<script>(function(){var P=%s,a=document.getElementById("randgo");'
                 'if(!a)return;a.addEventListener("click",function(e){'
                 'e.preventDefault();location.href=P[Math.floor(Math.random()*P.length)];});'
                 '})();</script>' % json.dumps(pool, ensure_ascii=False))
    return f"""<article class="trpg-home">
<header class="hero hero-rec">
  <h1>黑柩跑团记录</h1>
  <p class="sub">十六个团、一百五十二场，全部按场整理成文；删时间戳、折叠桌外闲聊，每一场另附逐字原文。</p>
  <p class="hero-go"><a class="biggo" href="{start_href}">从第一季第 1 场开始读 →</a><a class="altgo" id="randgo" href="#picks" title="从 152 场里随机挑一场">随便挑一场</a></p>
  <p class="stats muted">{n_sess} 场 · {big_zi} 字 · {big_tiao} 条消息 · {len(seasons)} 个团 · {PLAYER_COUNT or '—'} 位玩家</p>
  <p class="lastread" id="lastread" hidden></p>
</header>

<section class="disc">
  <p>{disc}　另：本站整理自跑团记录，<strong>未经作者逐条核对</strong>；原作设定冲突（作者自称「吃书」）一律照录，不代为圆说。</p>
</section>

{tools_block}

<h2>主线记录</h2>
<p class="muted">按时间顺序排；每一团都能单独读，不必从第一季开始。徽章是这一季的<b>记录完整度</b>：
<span class="sc-tier sc-tier-ok">完整</span>场次齐、骰点恢复、伏笔成表
<span class="sc-tier sc-tier-part">基本完整</span>场次齐，但有时段性信息缺口
<span class="sc-tier sc-tier-bad">残缺</span>场次或骰点断档
——档位以该季季志第十节「完整度与存疑」为准。</p>
<div class="season-grid">{main_cards}</div>
{short_block}
{picks_block}
<section><h2>已知缺口</h2>
<p class="muted">以下缺口来自原始记录本身，本站如实保留、不做补写：</p>
<ul class="gaps"><li>第二季：仅存开局 3 天，中段缺失</li>
<li>第三季：缺开局</li>
<li>第四季上：结局为 KP 口述、从未实跑；<b>其内容在第五季开头补足</b>，所以仍记完整</li>
<li>第五季：开团期跨年（01-01～01-02），跨年段群内活动与实场混排，已按场切分</li>
<li>第六季：已按上游考证裁掉 2021-07-24 之前的他团内容</li>
<li>第八季：08-05～10-18 <b>休团</b>（开学／实习／国庆约不齐人，10-18 以「重新起航」重启）；11-05～11-19 <b>群静默</b>——两段都不是记录丢失</li>
<li>短团·西沙：设定上是战后 5 年 5 月，实场一律未标纪年；04-24／25／04-30／05-04 无实场（招募、改期、花絮），不是缺档</li>
<li>九上／九下：相隔两年，不是连续接续</li>
<li>第七季起：部分季志只抄了 KP 发出的指令、没抄骰子回的那行结果，所以季志里的「骰点」条数偏少——<b>不是没有出目</b>。已按原始记录逐条复核，全 16 团共 <a href="dice.html">{n_checks} 条检定</a>，其中 2,184 条带机器人原文的成败。</li></ul>
</section>
{read_js}
{random_js}
</article>"""


def render_season_overview(seasons, sess):
    """季志总览：原首页那十六张季卡搬到这里（完整度／伏笔／骰点）。"""

    def card(s):
        items = [x for x in sess if x["season"] == s["name"]]
        ov = s.get("overview") or {}
        slug = season_slug(s["name"])
        tier = TIERS.get(s["name"], "")
        rec = (DICE or {}).get("by_season", {}).get(s["name"])
        if rec:
            dice_line = ("骰点 %s 条%s"
                         % (format(rec["checks"], ","),
                            "（旧稿曾漏收）" if rec["a_format_victim"] else ""))
        else:
            dice_line = "骰点 %s 条" % format(sum(x["n_dice"] for x in items), ",")
        return ('<div class="season-card%s">'
                '<a class="sc-main" href="%s.html">'
                '<p class="sc-tier sc-tier-%s" title="以季志第十节「完整度与存疑」为准">%s</p>'
                '<h3>%s</h3>'
                '<p class="mono">%s</p>'
                '<p class="sc-intro">%s</p>'
                '<p class="muted sc-num">%d 场 · %s 汉字 · 伏笔 %d 条 · %s</p>'
                '</a>'
                '<a class="sc-rec" href="../raw/index.html#%s"'
                ' title="这一季全部场次的记录目录">目录 →</a></div>'
                % (" warn" if tier == "残缺" else "",
                   slug, TIER_KEY.get(tier, "unknown"), html.escape(tier),
                   html.escape(group_label(s["name"])),
                   html.escape(ov.get("现实时间", "—")[:46]),
                   html.escape(INTROS.get(s["name"], "")),
                   len(items), format(sum(x["hanzi"] for x in items), ","),
                   sum(len(x["hooks"]) for x in items), dice_line,
                   slug))

    main_ss = sorted([x for x in seasons if not is_short(x["name"])],
                     key=lambda x: season_key(x["name"]))
    short_ss = sorted([x for x in seasons if is_short(x["name"])],
                      key=lambda x: short_key(x["name"]))
    tot_h = sum(x["hanzi"] for x in sess)
    n_checks = format(DICE["total"]["checks"], ",") if DICE else "4,418"
    return f"""<article class="trpg-seasons">
<nav class="crumbs"><a href="../index.html">跑团首页</a> · 季志</nav>
<h1>季志总览</h1>
<p class="muted">{len(seasons)} 份季志：主线 {len(main_ss)} 季、短团 {len(short_ss)} 个；每季一页，
含本季概览、场次索引、季摘要、登场人物、势力与组织动态、骰点统计、未收伏笔、完整度与存疑。
共 {len(sess)} 张场次卡 · {format(tot_h, ',')} 汉字。</p>
<div class="rec-legend">
  <span class="sc-tier sc-tier-ok">完整</span>场次齐、骰点恢复、伏笔成表　
  <span class="sc-tier sc-tier-part">基本完整</span>场次齐，但有时段性信息缺口　
  <span class="sc-tier sc-tier-bad">残缺</span>场次或骰点断档
</div>
<h2>主线</h2>
<div class="season-grid">{''.join(card(s) for s in main_ss)}</div>
<h2>短团</h2>
<p class="muted">与主线不接续，各自独立。</p>
<div class="season-grid short-grid">{''.join(card(s) for s in short_ss)}</div>
<section><h2>怎么读</h2>
<ol class="howto">
  <li>先看本季<strong>概览</strong>与<strong>场次索引</strong>——一场一行，知道发生了什么。</li>
  <li>再读<strong>季摘要</strong>——除大段材料外都在这；单节太长时会默认收起，点标题展开。</li>
  <li>需要细节再翻同季的<strong>场次卡</strong>——一场一张，12 个字段。</li>
  <li>想知道<strong>他们当时是怎么说的</strong>，每场页脚都能跳到<a href="../raw/index.html">跑团记录</a>的同一场。</li>
  <li>骰点想核原始记录 → <a href="../dice.html">骰点复核</a>（共 {n_checks} 条检定）；
      名词（人物／组织／地名）会自动链到<a href="../../huaxu/index.html">花絮站</a>的对应标签页。</li>
</ol></section>
</article>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clean", action="store_true")
    args = ap.parse_args()

    sess = json.load(io.open(os.path.join(TRPG_SRC, "sessions.json"), encoding="utf-8"))
    seasons = json.load(io.open(os.path.join(TRPG_SRC, "seasons.json"), encoding="utf-8"))

    # 按作者指定顺序排列（季卡片、季导航、「各季」列表、时间轴共用）
    seasons.sort(key=lambda x: season_key(x["name"]))
    sess.sort(key=lambda x: (season_key(x["season"]), x["no"]))

    global SLUGS
    try:
        huaxu_tags = json.load(io.open(os.path.join(W, "data", "tags.json"),
                                       encoding="utf-8"))
        SLUGS = {t: m["slug"] for t, m in huaxu_tags["tags"].items()}
    except Exception:
        SLUGS = {}

    if args.clean and os.path.isdir(OUT):
        shutil.rmtree(OUT)

    note = load_whitelist()
    by_name = {s["name"]: s for s in seasons}
    n = 0

    # 骰点复核（由 tools/import_dice.py 生成；缺文件就不出这一页，不阻断构建）
    global DICE
    try:
        DICE = json.load(io.open(os.path.join(TRPG_SRC, "dice_recovery.json"),
                                 encoding="utf-8"))
    except Exception as e:      # noqa: BLE001
        print("[WARN] 骰点复核数据跳过：%s" % e)
        DICE = None

    # 各页
    for s in seasons:
        mine = [x for x in sess if x["season"] == s["name"]]
        n += write_if_changed(os.path.join(OUT, "season", "%s.html" % season_slug(s["name"])),
                              page(s["name"] + " · 季志",
                                   render_season(s, mine, seasons), rel="../"))
    for i, s in enumerate(sess):
        n += write_if_changed(os.path.join(OUT, "session", "%s.html" % session_slug(s)),
                              page("%s 第%d场" % (s["season"], s["no"]),
                                   render_session(s, i, sess, by_name), rel="../",
                                   body_class="session"))
    n += write_if_changed(os.path.join(OUT, "timeline.html"),
                          page("场次志", render_timeline(sess, seasons), rel=""))
    # 玩家名册（数据由 tools/parse_players.py 生成；缺文件就跳过，不阻断构建）
    global PLAYER_COUNT
    try:
        pdoc = json.load(io.open(os.path.join(W, "data", "players.json"),
                                 encoding="utf-8"))
        PLAYER_COUNT = pdoc["count"]
        n += write_if_changed(os.path.join(OUT, "players.html"),
                              page("玩家名册", render_players(pdoc), rel=""))
    except Exception as e:      # noqa: BLE001
        print("[WARN] 玩家名册跳过：%s" % e)
        pdoc = None
    # ── 跑团记录（原文页树） ──
    global RAW_INFO
    if trpg_raw.available():
        books, _by = trpg_raw.load()
        # 按「玩家逐季活跃表」的顺序（作者 2026-12-07 指定；与季志卡片的季节顺序不同）
        RAW_ORDER = ["第一季·星灯之谜", "第二季·星都陨落", "第三季·青都疑云",
                     "第四季上·夜都曙光", "第四季下·夜都曙光", "第五季·青都大选",
                     "第六季·血与火", "第七季·太阳照常升起", "第八季·人民万岁",
                     "幕间季二·狂飙", "短团·重置版·星都陨落", "第九季上·阳谋",
                     "第九季下·再聚", "短团·西沙", "短团·食龙则肥", "短团·竖棺"]
        _pos = {n: i for i, n in enumerate(RAW_ORDER)}
        books.sort(key=lambda b: (_pos.get(b["season"], 99), b["season"]))
        season_meta = {}
        for s in sess:
            season_meta.setdefault(s["season"], {})[s["no"]] = {
                "realtime": (s.get("fields") or {}).get("realtime", "")}
        RAW_INFO = {
            "by_season": {b["season"]: {"场": len(b["场"]),
                                        "字": sum(e["hanzi"] for e in b["场"]),
                                        "条": sum(e["tiao"] for e in b["场"])}
                          for b in books},
            "books": len(books),
            "pages": sum(len(b["场"]) for b in books),
            "hanzi": sum(e["hanzi"] for b in books for e in b["场"]),
            "tiao": sum(e["tiao"] for b in books for e in b["场"]),
            "dice": (DICE or {}).get("total", {}).get("checks", 0),
            "page_dice": _count_page_dice(books),
            "dice_tagged": (DICE or {}).get("total", {}).get("tagged", 0),
        }
        # 跨团连读：按 books 顺序（RAW_ORDER）把 16 团拉成一条链，
        # 一团的最后一场接下一团的第一场，读者能一路「下一场」读到底。
        flat = [(bi, ei) for bi, b in enumerate(books) for ei in range(len(b["场"]))]

        def _xlink_at(k):
            bi, ei = flat[k]
            b2 = books[bi]
            return {"season": b2["season"],
                    "slug": common.slugify(b2["season"]),
                    "no": b2["场"][ei]["no"]}
        for bi, b in enumerate(books):
            slug = common.slugify(b["season"])
            chs = b["场"]
            for i, e in enumerate(chs):
                prev = chs[i - 1] if i else None
                nxt = chs[i + 1] if i + 1 < len(chs) else None
                k = flat.index((bi, i))
                xprev = _xlink_at(k - 1) if (prev is None and k > 0) else None
                xnext = (_xlink_at(k + 1) if (nxt is None and k + 1 < len(flat)) else None)
                rec = next((x for x in sess
                            if x["season"] == b["season"] and x["no"] == e["no"]), None)
                n += write_if_changed(
                    os.path.join(OUT, "raw", slug, "%02d.html" % e["no"]),
                    page("%s 第%d场 · 跑团记录" % (b["season"], e["no"]),
                         trpg_raw.render_page(b, e, rec, prev, nxt, b["season"],
                                              xprev=xprev, xnext=xnext),
                         rel="../../", body_class="rec"))
                n += write_if_changed(
                    os.path.join(OUT, "raw", slug, "%02d-raw.html" % e["no"]),
                    page("%s 第%d场 · 原文" % (b["season"], e["no"]),
                         trpg_raw.render_raw_page(b, e, rec, prev, nxt, b["season"],
                                                  xprev=xprev, xnext=xnext),
                         rel="../../", body_class="rec"))
        n += write_if_changed(os.path.join(OUT, "raw", "index.html"),
                              page("跑团记录", trpg_raw.render_index(books, season_meta),
                                   rel="../", body_class="rec"))
        if not os.environ.get("WIKI_READONLY_DATA"):
            n += write_if_changed(os.path.join(TRPG_SRC, "raw_stats.json"),
                                  json.dumps(RAW_INFO, ensure_ascii=False, indent=1) + "\n")


    if DICE:
        n += write_if_changed(os.path.join(OUT, "dice.html"),
                              page("骰点复核", render_dice(DICE), rel=""))
        src_csv = os.path.join(TRPG_SRC, "dice-checks.csv")
        if os.path.exists(src_csv):
            raw = open(src_csv, "rb").read()
            dst = os.path.join(OUT, "assets", "dice-checks.csv")
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if (not os.path.exists(dst)) or open(dst, "rb").read() != raw:
                open(dst, "wb").write(raw)
                print("  骰点 CSV 已写出（%.0f KB）" % (len(raw) / 1024))
    n += write_if_changed(os.path.join(OUT, "season", "index.html"),
                          page("季志总览", render_season_overview(seasons, sess), rel="../"))
    n += write_if_changed(os.path.join(OUT, "index.html"),
                          page("跑团首页", render_index(sess, seasons, note), rel=""))

    # ── 搜索索引 ──
    # 字段名（中）→ 页面锚点 id（渲染时是 f-<key>，见 render_session）
    # 只索引**能一眼命名**的字段；整段型字段（收场状态/伏笔/世界层等）不单独建条目，
    # 它们的内容仍会被「场次」条目带到（点进页面即可见），避免索引膨胀。
    FIELD_LABEL = {"places": "地点", "present": "在场"}
    # title 的长度上限：搜索结果里只显示一行，长了没意义还占体积
    T_MAX = 48
    SPLIT_RE = re.compile(r"[、,，;；]")

    entries = []
    for s in sess:
        base_id = "session/" + session_slug(s)
        sess_title = "%s 第%d场" % (s["season"], s["no"])
        # 紧凑：用 season + n 代替冗长的 tags/sub，客户端自己拼「所属行」
        base = {"id": base_id, "season": s["season"], "n": s["no"]}
        # ① 场次本身
        entries.append(dict(base, slug="", title=sess_title, kind="场次"))
        f = s.get("fields") or {}
        # ② 各字段的**值**也编进索引，点结果直接跳到该字段
        for key, label in FIELD_LABEL.items():
            v = (f.get(key) or "").strip()
            if not v:
                continue
            entries.append(dict(base, slug="", frag="f-" + key,
                                title=v[:T_MAX], kind=label))
        # ③ 地点与在场：**逐条拆开**，这样搜某个地名/人名能精确命中
        for key, label in (("places", "地点"), ("present", "在场")):
            v = (f.get(key) or "").strip()
            if not v:
                continue
            for piece in SPLIT_RE.split(re.sub(r"玩家角色|NPC", "、", v)):
                piece = piece.strip(" 　·→|")
                if 2 <= len(piece) <= T_MAX:
                    entries.append(dict(base, slug="", frag="f-" + key,
                                        title=piece, kind=label))
        # ④ 剧情摘要的每个小节
        for j, part in enumerate(s.get("summary_parts") or [], 1):
            t = (part.get("title") or "").strip()
            if not t:
                continue
            entries.append(dict(base, slug="", frag="beat-%d" % j,
                                title=re.sub(r"^[（(][^）)]*[）)]\s*", "", t)[:T_MAX],
                                kind="剧情"))
        # ⑤ 关键决策点逐条
        for d in (s.get("decisions") or []):
            t = re.sub(r"\*\*", "", (d or "").strip())
            if 6 <= len(t):
                entries.append(dict(base, slug="", frag="f-decisions",
                                    title=t[:T_MAX], kind="决策"))

    for s in seasons:
        entries.append({"id": "season/" + season_slug(s["name"]), "slug": "",
                        "title": s["name"] + " · " + ("团志" if s["name"].startswith("短团·") else "季志"),
                        "kind": "季志", "tags": []})

    # 玩家名册也进索引：搜「智波」这类名字时，能直接落到名册那一行
    if pdoc:
        entries.append({"id": "players", "slug": "", "title": "玩家名册",
                        "kind": "名册", "tags": []})
        for p in pdoc["players"]:
            entries.append({"id": "players", "slug": "", "title": p["name"],
                            "kind": "玩家", "tags": [], "frag": "p-%d" % p["no"]})

    # 缩短键名以压体积（客户端在 app.js 里按同样约定读）
    search = {"entries": entries}
    n += write_if_changed(os.path.join(OUT, "assets", "search.json"),
                          json.dumps(search, ensure_ascii=False))

    # 跑团特有的样式（共享 style.css 由 build_site 写在 docs/assets/）
    n += write_if_changed(os.path.join(OUT, "assets", "trpg.css"), TRPG_CSS + REC_CSS)

    # 表情图（记录正文里的〔表情：X〕→ 真图）；只补缺，删站不删图
    n_face = faces.sync_assets(os.path.join(OUT, "assets", "face"))

    print(json.dumps({"station": "trpg", "written": n, "seasons": len(seasons),
                      "sessions": len(sess), "crosslink": note,
                      "face_new": n_face, "face": dict(faces.stats)},
                     ensure_ascii=False))


REC_CSS = """

/* ── 首页「最近主打」 ── */
.tr-feature{margin:1.4rem 0 .6rem}
.tr-feature-card{display:block;padding:1.1rem 1.2rem;border-radius:14px;
 border:1px solid var(--accent);background:var(--card);box-shadow:0 2px 14px rgba(0,0,0,.06)}
.tr-feature-card:hover{text-decoration:none;border-color:var(--accent2)}
.tr-feature-tag{display:inline-block;margin:0 0 .5rem;padding:.12rem .6rem;border-radius:99px;
 background:var(--accent);color:#fff;font-size:.78rem;font-weight:700;letter-spacing:.06em}
.tr-feature-card h2{font-size:1.28rem;margin:.15rem 0 .3rem;line-height:1.35;color:var(--fg)}
.tr-feature-card .tr-sub{margin:.1rem 0 .35rem}
.tr-feature-card .mono{font-size:.82rem;color:var(--muted)}
.tr-feature-note{margin:.5rem 0 0;font-size:.84rem;color:var(--accent2)}

/* ── 跑团记录（原文页） ── */
.rec-meta{font-size:.86rem;margin:.2rem 0 .8rem}
.rec-toc{display:flex;flex-wrap:wrap;gap:.4rem;align-items:center;
 font-size:.85rem;margin:.8rem 0 1.2rem;padding:.5rem .7rem;
 background:var(--card);border:1px solid var(--line);border-radius:10px}
.rec-toc-h{color:var(--muted);margin-right:.3rem}
.rec-toc a{padding:.05rem .4rem;border-radius:6px;background:rgba(127,127,127,.12)}
.rec-sec{margin:1.6rem 0 .6rem;padding-bottom:.25rem;border-bottom:1px solid var(--line);
 font-size:1rem;color:var(--muted);font-weight:600}
.rec-fold{border:1px dashed var(--line);border-radius:10px;padding:.35rem .7rem;
 margin:.7rem 0;background:rgba(127,127,127,.05)}
.rec-fold>summary{cursor:pointer;color:var(--muted);font-size:.85rem;padding:.15rem 0}
.rec-fold[open]>summary{margin-bottom:.3rem}
.rl{margin:.3rem 0;line-height:1.75;word-break:break-word}
.rl-tag{display:inline-block;font-size:.7rem;padding:.05rem .3rem;margin-right:.35rem;
 border-radius:4px;background:rgba(127,127,127,.18);color:var(--muted);vertical-align:.1em}
.rl-ooc{color:var(--muted);font-size:.92rem}
.rl-check{font-size:.92rem}
.rl-dice{color:var(--muted);font-size:.85rem;font-family:ui-monospace,Consolas,monospace}
.rl-pn{color:#3f6fd1;font-weight:600}
.rl-rep{color:var(--muted);font-size:.9rem;margin:.1rem 0 .5rem;line-height:1.65}
/* 正文里的表情：〔表情：X〕换成行内小图，整行的 【表情：X】 换成大图（tools/faces.py） */
.rl img.rec-f{width:1.35em;height:1.35em;vertical-align:-.3em;margin:0 .06em;
 object-fit:contain}
.rl.rec-f-row{line-height:1.15;margin:.18rem 0}
.rl img.rec-f-big{width:1.7em;height:1.7em;vertical-align:-.4em;margin:.08em 0;
 object-fit:contain}
.rec-nav .pn.switch{background:rgba(127,127,127,.12)}
.rec-rawbox{margin:1rem 0}
.rec-rawbox>summary{cursor:pointer;color:var(--muted)}
.rawtext{white-space:pre-wrap;word-break:break-word;font-size:.84rem;line-height:1.6;
 font-family:ui-monospace,Consolas,monospace;background:rgba(127,127,127,.06);
 border:1px solid var(--line);border-radius:10px;padding:.8rem;overflow-x:auto}
.rec-legend{font-size:.85rem;color:var(--muted);margin:.6rem 0 1.4rem;line-height:2}
.rec-list{list-style:none;padding:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(17.5rem,1fr));gap:.45rem}
.rec-list li a{display:block;padding:.45rem .65rem;
 border:1px solid var(--line);border-radius:8px;background:var(--card)}
.rec-h{display:flex;gap:.45rem;align-items:baseline}
.rec-h b{white-space:nowrap}
.rec-sec-n{font-size:.72rem;color:var(--muted);padding:.02rem .3rem;
 border-radius:4px;background:rgba(127,127,127,.14);white-space:nowrap}
.rec-rt{display:block;font-size:.76rem;color:var(--muted);margin-top:.1rem;
 line-height:1.45;word-break:break-word}
.rec-sub{display:block;font-size:.78rem;margin-top:.1rem}
.rec-list li a:hover{border-color:var(--accent2)}
.rec-book{margin:1.6rem 0}
.rec-enter a{font-size:1.05rem}
.rec-xlink{margin:.45rem 0 .3rem;font-size:.86rem}
.rec-xlink .sep{color:var(--muted);margin:0 .35rem}
.rec-book-h{display:flex;flex-wrap:wrap;gap:.5rem;align-items:baseline}
.rec-note{font-size:.85rem}
/* 场次志开头的「查看本场跑团记录」按钮 */
.sess-page .sess-rec-link{margin:1rem 0 .9rem}
.sess-page .sess-rec-btn{display:inline-block;padding:.5rem .95rem;border-radius:999px;background:var(--accent);
 color:#fff;font-weight:600;font-size:.9rem;text-decoration:none;border-bottom:0}
.sess-page .sess-rec-btn:hover{text-decoration:none;opacity:.9}
"""

TRPG_CSS = """/* 黑柩跑团 Wiki · 专有样式（共享样式见 ../assets/style.css） */
.site-nav{flex-wrap:wrap;row-gap:.25rem}
.nav-sep{width:1px;height:1.1em;background:var(--line);display:inline-block}
.nav-other{color:var(--accent)}
.hero{padding:1.6rem 0 .8rem}
.hero h1{font-size:1.7rem;margin:0 0 .3rem}
.hero .sub{color:var(--muted);margin:0 0 .6rem}
.hero .stats{margin:0 0 .3rem}
.disc{background:var(--card);border:1px solid var(--line);border-left:3px solid var(--accent);
border-radius:0 10px 10px 0;padding:.7rem .9rem;margin:1rem 0;font-size:.92rem}
.season-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(17rem,1fr));gap:.8rem}
.season-card{position:relative;display:block;background:var(--card);border:1px solid var(--line); border-radius:12px;padding:.8rem .9rem 1.95rem;color:var(--fg)}
/* 整卡可点，但卡内还有一个「记录」次级链：主链用伪元素铺满，次级链压在上层 */
.season-card .sc-main{display:block;color:inherit}
.season-card .sc-main:hover{text-decoration:none}
.season-card .sc-main::after{content:"";position:absolute;inset:0;border-radius:12px}
.season-card .sc-main:focus-visible::after{outline:2px solid var(--accent2);outline-offset:2px}
.season-card .sc-rec{position:absolute;right:.85rem;bottom:.5rem;z-index:2;font-size:.78rem;line-height:1.5;white-space:nowrap;color:var(--accent);background:none;border:0;padding:0;text-decoration:none}
/* 2026-12-12：季卡右下角同时给「记录 →」和「季志 →」（作者要求两条导航都在） */
.season-card .sc-links{position:absolute;right:.85rem;bottom:.5rem;z-index:2;margin:0;
 display:flex;gap:.85rem;font-size:.78rem;line-height:1.5}
/* 里面的 <a> 要清掉 .sc-rec/.sc-sec 原有的绝对定位，否则两条会叠在一起 */
.season-card .sc-links a{position:static;right:auto;bottom:auto;display:inline;
 background:none;border:0;padding:0;color:var(--accent);text-decoration:none;white-space:nowrap}
.season-card .sc-links a:hover{text-decoration:underline}
.season-card:hover{border-color:var(--accent2);text-decoration:none}
.season-card.warn{border-left:3px solid #d98b2b}
.season-card h3{margin:0 0 .35rem;font-size:1.02rem}
.season-card p{margin:.15rem 0}
.season-card .comp{color:var(--muted);font-size:.82rem;
display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.season-card .mono{font-size:.82rem;color:var(--muted)}
.howto,.gaps{padding-left:1.2rem}
.howto li,.gaps li{margin:.25rem 0}
.toc{background:var(--card);border:1px solid var(--line);border-radius:12px;
padding:.7rem 1rem;margin:1rem 0}
.toc h2{margin:.1rem 0 .4rem;font-size:.95rem}
.toc ol{list-style:none;padding-left:0;margin:0;columns:2;column-gap:1.6rem}
@media(max-width:700px){.toc ol{columns:1}}
.toc li{margin:.1rem 0;font-size:.88rem}
.toc li.l2{padding-left:1.1rem;color:var(--muted)}
.sec,.field{margin:1.4rem 0;scroll-margin-top:3.8rem}
.sec h2,.field h2{font-size:1.1rem;border-bottom:1px solid var(--line);
padding-bottom:.25rem;margin-bottom:.5rem}
h2.plain{border:0;font-size:1rem}
.back{font-size:.8rem;margin:.4rem 0 0}
.back a{color:var(--muted)}
details.sub{background:var(--card);border:1px solid var(--line);border-radius:10px;
padding:.45rem .7rem;margin:.4rem 0}
details.sub>summary{cursor:pointer;font-weight:600;font-size:.94rem}
details.sub[open]>summary{margin-bottom:.4rem}
.tw{overflow-x:auto}
/* 2026-12-12：10 场以上的索引表，滚动时表头粘住，别让人忘了列名 */
table.idx thead th{position:sticky;top:0;z-index:2;background:var(--bg);box-shadow:inset 0 -1px 0 var(--line)}
table{border-collapse:collapse;width:100%;font-size:.9rem}
table th,table td{border:1px solid var(--line);padding:.35rem .5rem;text-align:left;
vertical-align:top}
table.kv th{width:8.5rem;color:var(--muted);font-weight:600;background:var(--bg)}
table.idx th{background:var(--bg);color:var(--muted)}
/* 2026-12-12 加了「记录」列：场次号与记录列不许折行，否则「第 1 场」和「记录」都会断成两行 */
table.idx td:first-child,table.idx th:first-child{white-space:nowrap}
table.idx td:last-child,table.idx th:last-child{white-space:nowrap;text-align:center}
table.dice td:first-child{color:var(--muted)}
table.dice tr.ok td:last-child{color:#4f9d69}
table.dice tr.bad td:last-child{color:#c8553d}
.sess-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(13rem,1fr));
gap:.5rem;margin-top:.6rem}
.sess-card{position:relative;display:flex;flex-direction:column;gap:.15rem;background:var(--card); border:1px solid var(--line);border-radius:10px;padding:.5rem .6rem 1.7rem;color:var(--fg); font-size:.88rem}
.sess-card .sess-main{display:flex;flex-direction:column;gap:.15rem;color:inherit}
.sess-card .sess-main:hover{text-decoration:none}
.sess-card .sess-main::after{content:"";position:absolute;inset:0;border-radius:10px}
.sess-card .sess-rec{position:absolute;right:.55rem;bottom:.3rem;z-index:2;font-size:.74rem;line-height:1.5;white-space:nowrap;color:var(--accent);background:none;border:0;padding:0;text-decoration:none}
.sess-card .sess-rec:hover{text-decoration:underline}
.sess-card:hover{border-color:var(--accent2);text-decoration:none}
.sess-card .mono{font-size:.78rem;color:var(--muted)}
.sess-card .muted{font-size:.76rem}
ol.dec,ul.hooks{padding-left:1.3rem}
ul.md-list,ol.md-list{margin:.5rem 0 .75rem;padding-left:1.4rem}
ul.md-list li,ol.md-list li{margin:.3rem 0;line-height:1.75}
ol.dec li,ul.hooks li{margin:.25rem 0}
.pn-nav{display:flex;justify-content:space-between;gap:.6rem;margin:1.6rem 0;
flex-wrap:wrap}
.pn{background:var(--card);border:1px solid var(--line);border-radius:10px;
padding:.5rem .8rem;font-size:.9rem}
.pn:hover{border-color:var(--accent2);text-decoration:none}
.season-grid.short-grid .season-card{border-left:3px solid var(--accent2)}
/* ── 首页改版（2026-12-12）：八场精选 / 两道门 / 季卡徽章 ── */
.tr-onesent{margin:1rem 0 0;font-size:.95rem;line-height:1.75}
#picks{margin-top:1.7rem}
.pick-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(20rem,1fr));gap:.7rem}
.pick-card{position:relative;display:block;background:var(--card);border:1px solid var(--line);
 border-radius:12px;padding:.8rem .9rem 1.9rem}
.pick-card:hover{border-color:var(--accent2)}
.pick-card .pick-main{display:block;color:inherit}
.pick-card .pick-main:hover{text-decoration:none}
.pick-card .pick-main::after{content:"";position:absolute;inset:0;border-radius:12px}
.pick-card .pick-no{margin:0;font-size:.72rem;letter-spacing:.08em;color:var(--accent)}
.pick-card h3{margin:.2rem 0 .3rem;font-size:1rem}
.pick-card .pick-why{margin:.1rem 0 .35rem;font-size:.86rem;line-height:1.6}
.pick-card .mono{margin:0;font-size:.78rem;color:var(--muted)}
.pick-card .pick-go{display:inline-block;margin-top:.35rem;font-size:.82rem;color:var(--accent)}
/* 2026-12-12 作者要求：卡角上的「记录」一律是文字链接，不再用圆角药丸 */
.pick-card .pick-rec{position:absolute;right:.9rem;bottom:.55rem;z-index:2;font-size:.8rem;
 white-space:nowrap;color:var(--accent);background:none;border:0;padding:0;text-decoration:none}
.pick-card .pick-rec:hover{text-decoration:underline}
/* 首页书封：不用想的起点按钮 */
.hero-rec .hero-go{margin:.9rem 0 .5rem}
.hero-rec .biggo{display:inline-block;background:var(--accent);color:#fff;padding:.62rem 1.25rem;
 border-radius:10px;font-weight:600;text-decoration:none}
.hero-rec .biggo:hover{background:#8f2f1d;color:#fff;text-decoration:none}
.hero-rec .altgo{display:inline-block;margin-left:1rem;color:var(--accent);font-weight:600;
 text-decoration:none;font-size:.92rem}
.hero-rec .altgo:hover{text-decoration:underline}
.hero-rec .lastread{margin:.45rem 0 0;font-size:.85rem;color:var(--muted)}
.hero-rec .lastread a{color:var(--accent)}
#tools{margin-top:1.7rem}
#doors{margin-top:1.6rem}
.door-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(18rem,1fr));gap:.8rem}
.door{display:block;background:var(--card);border:1px solid var(--line);
 border-left:3px solid var(--accent2);border-radius:12px;padding:.85rem .95rem;color:inherit}
.door:hover{border-color:var(--accent2);text-decoration:none}
.door-tag{margin:0 0 .2rem;font-size:.72rem;letter-spacing:.08em;color:var(--accent)}
.door h3{margin:.1rem 0 .35rem;font-size:1.02rem}
.door p{margin:.15rem 0;font-size:.86rem;line-height:1.65}
.door .mono{font-size:.78rem;color:var(--muted)}
.door .door-go{display:inline-block;margin-top:.4rem;font-size:.82rem;color:var(--accent)}
.sc-tier{display:inline-block;margin:0 0 .3rem;font-size:.7rem;line-height:1.55;
 padding:0 .45rem;border-radius:999px;border:1px solid var(--line)}
.sc-tier-ok{color:#2c6e49;border-color:#a8d0ba;background:#eff7f2}
.sc-tier-part{color:#856000;border-color:#e2c88b;background:#fdf6e6}
.sc-tier-bad{color:#a33;border-color:#e6abab;background:#fdeeee}
.sc-intro{margin:.4rem 0 .3rem;font-size:.86rem;line-height:1.65}
.sc-num{font-size:.78rem}
.pick-card .sc-tier{margin-bottom:.15rem}
.tl-group{margin:1.4rem 0}
.tl-group .group-h{font-size:1.15rem;margin:.2rem 0 .6rem;padding-bottom:.3rem;
border-bottom:2px solid var(--line)}
.tl-group.tl-short .group-h{border-bottom-color:var(--accent2)}
.tl-group.tl-short{margin-top:2.2rem;padding-top:1rem;border-top:2px dashed var(--line)}
.season-nav{margin:2rem 0;padding-top:.8rem;border-top:1px solid var(--line)}
.season-nav h3{font-size:.95rem;color:var(--muted);margin:.2rem 0 .5rem}
.season-nav a{display:inline-block;margin:.15rem .3rem .15rem 0;padding:.2rem .6rem;
border:1px solid var(--line);border-radius:99px;font-size:.85rem}
.season-nav a.cur{border-color:var(--accent);color:var(--accent)}
.tl-season{margin:1.4rem 0}
.tl-season h2{font-size:1.05rem}
ul.timeline{list-style:none;padding:0;margin:.4rem 0}
li.tl-item{display:flex;gap:.7rem;align-items:baseline;padding:.3rem 0;
border-bottom:1px dashed var(--line);flex-wrap:wrap}
li.tl-item a{min-width:5.5rem}
.tl-item a.tl-rec{min-width:0;font-size:.76rem;color:var(--accent);margin-left:.2rem}
.tl-time{flex:1;min-width:14rem}
.wl{font-size:.75rem;padding:.05rem .45rem;border-radius:99px;border:1px solid var(--line);
color:var(--muted)}
.wl-main{border-color:#4f9d69;color:#4f9d69}
.wl-multi{border-color:#7ea8c4;color:#7ea8c4}
.wl-unk{border-color:#d98b2b;color:#d98b2b}
.filters{display:flex;gap:.4rem;flex-wrap:wrap;margin:.6rem 0 1rem}
.filters button{cursor:pointer;background:var(--card);color:var(--fg);
border:1px solid var(--line);border-radius:99px;padding:.25rem .7rem;font-size:.85rem}
.filters button:hover{border-color:var(--accent2)}
a.xlink{border-bottom:1px dotted var(--accent2)}
/* 回到顶部：随滚动淡入（浏览器原生支持 href="#" 回顶，无需 JS） */
.to-top{position:fixed;right:1.1rem;bottom:1.1rem;z-index:30;
background:var(--card);border:1px solid var(--line);border-radius:99px;
padding:.45rem .9rem;font-size:.85rem;color:var(--fg);
opacity:0;pointer-events:none;transition:opacity .2s,transform .15s;
box-shadow:0 4px 18px #0003}
.to-top.show{opacity:.96;pointer-events:auto}
.to-top:hover{border-color:var(--accent2);text-decoration:none;transform:translateY(-2px)}
li.tl-item.hide{display:none}

/* 玩家名册 */
.players-page h1{margin:.3rem 0 .4rem}
.players-page .lede{color:var(--fg);margin:.2rem 0 .4rem}
.players-page h2{font-size:1.05rem;margin:1.8rem 0 .5rem}
.players-page .num{text-align:right;white-space:nowrap}
.players-page td.mono{white-space:nowrap}   /* 日期/QQ 不许折行，否则 2019-10-02 会断成两截 */
.players-page .ali{color:var(--muted);font-size:.86em}
.players-page table td{border-color:var(--line)}
"""


if __name__ == "__main__":
    main()
