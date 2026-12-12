# -*- coding: utf-8 -*-
"""记录正文里的表情标记 → 真图。

标记有两种（见 `E:\\DSHwork\\heijiu\\_xx\\表情\\表情接入说明.md`）：
  〔表情：/汪汪〕  行内，混在句子中间 → 1.35em 的小图
  【表情：/汪汪】  独占一行（生成器把它当独立旁白）→ 1.7em 的图

图名与「名 → id」对照表来自本机 QQ 的表情资源（305 个官方 id + 9 个 CDN 补图）。
解析不出来的一律原样留着，尤其是 3,054 处 `【表情（名已丢）】`——那是记录里连名字都没留下，
不是这里能救的；`【表情：[思考】` 这类是群友手打的文字表情码，渲染成图反而失真，也留原样。
"""
import html
import io
import json
import os
import re
import shutil

FACE_SRC = r"E:\DSHwork\heijiu\_xx\表情"
FACE_DIR = os.path.join(FACE_SRC, "face")
MAP_JSON = os.path.join(FACE_SRC, "face-map.json")

# 记录页在 docs/trpg/raw/<团>/NN.html，图在 docs/trpg/assets/face/
REL = "../../assets/face/"

_cache = {}

LINE_RE = re.compile(r"^【表情[:：]?\s*([^】]*)】$")
MARK_RE = re.compile(r"〔表情[:：]?\s*([^〕]*)〕|【表情[:：]?\s*([^】]*)】")

stats = {"行内": 0, "独占行": 0, "留原样": 0}
used = set()          # 真正被页面引用到的图名；同步时据此清掉没用的


def _meta():
    if not _cache:
        try:
            m = json.load(io.open(MAP_JSON, encoding="utf-8"))
        except (IOError, OSError, ValueError):
            m = {"name2id": {}, "id2name": {}}
        _cache["name2id"] = m.get("name2id", {})
        _cache["id2name"] = m.get("id2name", {})
        _cache["files"] = set(os.listdir(FACE_DIR)) if os.path.isdir(FACE_DIR) else set()
    return _cache


def file_of(i):
    c = _meta()
    for ext in ("png", "gif"):
        n = "%s.%s" % (i, ext)
        if n in c["files"]:
            return n
    return None


def resolve(tag):
    """〔表情：/汪汪〕 / 〔表情：id336〕 → (id, 显示名)；解析不出返回 (None, None)。"""
    c = _meta()
    t = (tag or "").strip()
    m = re.fullmatch(r"id(\d+)", t, re.I)
    if m:
        i = m.group(1)
        if file_of(i):
            return i, c["id2name"].get(i) or ("id" + i)
        return None, None
    core = t.strip("[]").lstrip("/").strip()
    for cand in (t, core, "/" + core, "[" + core):
        if cand in c["name2id"]:
            return str(c["name2id"][cand]), core or t
    return None, None


def _img(tag, big):
    i, label = resolve(tag)
    if not i:
        return None
    fn = file_of(i)
    if not fn:
        return None
    used.add(fn)
    lab = html.escape(label or "", quote=True)
    cls = "rec-f-big" if big else "rec-f"
    return ('<img class="%s" src="%s%s" alt="%s" title="%s" loading="lazy">'
            % (cls, REL, fn, lab, lab))


def line_img(text):
    """整行就是一个表情 → 大图；不是这种行、或解析不出 → None。"""
    m = LINE_RE.match((text or "").strip())
    if not m:
        return None
    img = _img(m.group(1), True)
    if img:
        stats["独占行"] += 1
    return img


def inline(escaped):
    """已转义的 HTML 文本里，把表情标记换成 <img>。"""
    if isinstance(escaped, str) and "表情" not in escaped:
        return escaped

    def rep(m):
        tag = m.group(1) if m.group(1) is not None else m.group(2)
        img = _img(tag, False)
        if not img:
            stats["留原样"] += 1
            return m.group(0)
        stats["行内"] += 1
        return img

    return MARK_RE.sub(rep, escaped)


def sync_assets(dest_dir):
    """只把用到的表情图复制进站点，并删掉站上已经没人引用的（记录是重建的，页面集合每次都全）。"""
    if not os.path.isdir(FACE_DIR):
        return 0
    os.makedirs(dest_dir, exist_ok=True)
    have = set(os.listdir(dest_dir))
    n = 0
    for f in sorted(used):
        if f in have:
            continue
        src = os.path.join(FACE_DIR, f)
        if os.path.isfile(src):
            shutil.copyfile(src, os.path.join(dest_dir, f))
            n += 1
    dropped = 0
    for f in sorted(have - used):
        p = os.path.join(dest_dir, f)
        if os.path.isfile(p) and f.lower().endswith((".png", ".gif")):
            os.remove(p)
            dropped += 1
    if dropped:
        stats["清掉未引用"] = dropped
    stats["引用图种"] = len(used)
    return n
