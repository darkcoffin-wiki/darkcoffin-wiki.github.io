#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全站自检：花絮站 + 跑团站 + 设定站 + 分析站 + 联合首页。

检查项
------
1. 花絮站：每个条目/标签/分类都有页面（沿用 check_site 的逻辑）
2. 跑团站：16 份季志（12 主季 + 4 短团）、152 场次卡、时间轴、首页都在
3. **跨站链接**：所有站内 href 都能解析到实际文件（四站互链）
3b. 分析站：全部报告页 + 独立作品原著页 + 首页都在，且报告页能跳回原著
3c. 分析站成品无 Markdown 星号残留、无 Word 目录占位
4. 联合首页存在，且指向四站首页
5. 共享资源在位：docs/assets/{style.css,app.js,joint.css}
6. 无未替换占位符、无过短页面
7. 跑团站：分层序号渲染正确（抽样：h2 带 `一、` 等）

用法：python tools/check_all.py      退出码非 0 表示有错误
"""
import glob
import html
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
import common  # noqa: E402

W = common.W
DOCS = os.path.join(W, "docs")
HREF = re.compile(r'href="([^"#]+)"')


def main():
    errs, warns, stats = [], [], {}

    tag_data = json.load(io.open(os.path.join(W, "data", "tags.json"), encoding="utf-8"))
    sess = json.load(io.open(os.path.join(W, "trpg-data", "sessions.json"),
                             encoding="utf-8"))
    seasons = json.load(io.open(os.path.join(W, "trpg-data", "seasons.json"),
                                encoding="utf-8"))
    lore = json.load(io.open(os.path.join(W, "lore-data", "doc.json"),
                             encoding="utf-8"))

    # 1) 花絮站页面存在性
    miss_e = [os.path.basename(p) for e in tag_data["entries"]
              for p in [os.path.join(DOCS, "huaxu", "entry",
                                     "%s-%s.html" % (e["id"], common.slugify(e["title"])))]
              if not os.path.exists(p)]
    miss_t = [m["slug"] for _t, m in tag_data["tags"].items()
              if not os.path.exists(os.path.join(DOCS, "huaxu", "tag", "%s.html" % m["slug"]))]
    if miss_e:
        errs.append("花絮站缺条目页 %d 个：%s" % (len(miss_e), miss_e[:6]))
    if miss_t:
        errs.append("花絮站缺标签页 %d 个：%s" % (len(miss_t), miss_t[:6]))

    # 2) 跑团站页面存在性
    miss_s = [s["season"] + " 第%d场" % s["no"] for s in sess
              if not os.path.exists(os.path.join(
                  DOCS, "trpg", "session",
                  "%s-%02d.html" % (common.slugify(s["season"]), s["no"])))]
    miss_season = [s["name"] for s in seasons
                   if not os.path.exists(os.path.join(
                       DOCS, "trpg", "season", "%s.html" % common.slugify(s["name"])))]
    if miss_s:
        errs.append("跑团站缺场次卡 %d 个：%s" % (len(miss_s), miss_s[:6]))
    if miss_season:
        errs.append("跑团站缺季志页 %d 个：%s" % (len(miss_season), miss_season[:6]))
    for f in ("index.html", "timeline.html"):
        if not os.path.exists(os.path.join(DOCS, "trpg", f)):
            errs.append("跑团站缺 %s" % f)

    # 2b) 设定站页面存在性
    miss_lore, miss_lvol, miss_lsec = [], [], []
    for v in lore["vols"]:
        # 2.0 起书里多了一个只有书名的 H1（「黑柩设定集（2.0）」），它没有节，
        # 不生成卷页；其他卷（含卷首）都要有页。
        if v.get("n_sections", 0) == 0:
            continue
        vp = os.path.join(DOCS, "lore", "vol", "%s.html" % common.slugify(v["title"]))
        if not os.path.exists(vp):
            miss_lvol.append(v["title"])
        for sec in v["sections"]:
            sp = os.path.join(DOCS, "lore", "sec",
                              "%s.html" % common.slugify("%s-%s" % (v["title"], sec["title"])))
            if not os.path.exists(sp):
                miss_lsec.append(sec["title"])
            for e in sec["entries"]:
                ep = os.path.join(DOCS, "lore", "entry", "%s.html" % e["slug"])
                if not os.path.exists(ep):
                    miss_lore.append(e["title"])
    if miss_lore:
        errs.append("设定站缺词条页 %d 个：%s" % (len(miss_lore), miss_lore[:6]))
    if miss_lvol:
        errs.append("设定站缺卷页 %d 个：%s" % (len(miss_lvol), miss_lvol[:6]))
    if miss_lsec:
        errs.append("设定站缺节页 %d 个：%s" % (len(miss_lsec), miss_lsec[:6]))
    for f in ("index.html", "preface.html"):
        if not os.path.exists(os.path.join(DOCS, "lore", f)):
            errs.append("设定站缺 %s" % f)

    # 3) 全部站内链接解析（跨站也在这里检查）
    pages = glob.glob(os.path.join(DOCS, "**", "*.html"), recursive=True)
    bad = {}
    for p in pages:
        txt = io.open(p, encoding="utf-8").read()
        for href in HREF.findall(txt):
            if href.startswith(("http://", "https://", "mailto:", "//", "#")):
                continue
            target = os.path.normpath(os.path.join(
                os.path.dirname(p), href.split("?")[0].split("#")[0]))
            if not os.path.exists(target):
                bad.setdefault(os.path.relpath(p, DOCS), []).append(href)
    if bad:
        sample = [(k, v[:4]) for k, v in list(bad.items())[:4]]
        errs.append("死链：%d 个页面有无法解析的 href，例：%s" % (len(bad), sample))

    # 3.1) 嵌套锚点：<a> 里再放 <a> —— 浏览器会提前闭合外层，
    #      整张卡/整行会被拆开（2026-12-04 季卡就是这么被拆成三块的）。
    A_TAG = re.compile(r"<a\b[^>]*>|</a>")
    nested = []
    for p in pages:
        txt = io.open(p, encoding="utf-8").read()
        depth = 0
        for m in A_TAG.finditer(txt):
            if m.group(0).startswith("</"):
                depth = max(0, depth - 1)
            else:
                depth += 1
                if depth > 1:
                    nested.append(os.path.relpath(p, DOCS))
                    break
    if nested:
        errs.append("嵌套 <a>：%d 个页面（会把卡片拆开）例：%s"
                    % (len(nested), nested[:4]))

    # 3.1.1) 跑团首页改版（2026-12-12）：16 季都有徽章 + 简介，八场精选都指向真页面
    tr_idx = os.path.join(DOCS, "trpg", "index.html")
    if os.path.exists(tr_idx):
        txt = io.open(tr_idx, encoding="utf-8").read()
        cur = os.path.join(os.path.dirname(DOCS), "trpg-data", "home_curation.json")
        if os.path.exists(cur):
            c = json.load(io.open(cur, encoding="utf-8"))
            seanoia = [s.get("name") for s in
                       json.load(io.open(os.path.join(os.path.dirname(DOCS), "trpg-data",
                                                      "seasons.json"), encoding="utf-8"))]
            miss_i = [n for n in seanoia if not (c.get("intros") or {}).get(n)]
            miss_t = [n for n in seanoia if not (c.get("tiers") or {}).get(n)]
            if miss_i:
                errs.append("首页策展：%d 季缺简介（home_curation.json）例：%s"
                            % (len(miss_i), miss_i[:3]))
            if miss_t:
                errs.append("首页策展：%d 季缺徽章档位 例：%s" % (len(miss_t), miss_t[:3]))
            n_badge = txt.count('<p class="sc-tier sc-tier-')   # 只数季卡上的，图例是 <span>
            if n_badge != len(seanoia):
                errs.append("首页：徽章 %d 个，季 %d 个，对不上" % (n_badge, len(seanoia)))
            picks = c.get("picks") or []
            n_pick = txt.count('class="pick-main"')
            if picks and n_pick != len(picks):
                errs.append("首页：精选卡 %d 张，策展里 %d 条" % (n_pick, len(picks)))
            for pk in picks:
                if 'href="session/' not in txt:
                    errs.append("首页：精选没有指向场次卡")
                    break

    # 3.2) 跑团记录互链（2026-12-12：季志 ↔ 记录，两层层层可达）
    tr_idx = os.path.join(DOCS, "trpg", "index.html")
    raw_idx = os.path.join(DOCS, "trpg", "raw", "index.html")
    if os.path.exists(tr_idx) and os.path.exists(raw_idx):
        ti = io.open(tr_idx, encoding="utf-8").read()
        ri = io.open(raw_idx, encoding="utf-8").read()
        cards = ti.count('<div class="season-card')
        # 2026-12-12：季卡右下角是「目录 →」（该团记录目录）+「季志 →」两条。
        # 早先的「记录 →」直指本团第 1 场，与卡片本身重复，第四轮改掉了。
        recs = re.findall(r'<a class="sc-rec" href="(raw/index\.html#[^"]+)"', ti)
        secs = re.findall(r'<a class="sc-sec" href="(season/[^"]+\.html)"', ti)
        if cards != len(seasons):
            errs.append("跑团首页季卡 %d 张，应为 %d 张" % (cards, len(seasons)))
        if len(recs) != len(seasons):
            errs.append("季卡的「目录」入口 %d 个，应为 %d 个"
                        % (len(recs), len(seasons)))
        if len(secs) != len(seasons):
            errs.append("季卡的「季志」入口 %d 个，应为 %d 个"
                        % (len(secs), len(seasons)))
        anchors = set(re.findall(r'\sid="([^"]+)"', ri))
        miss = [a for a in recs if a.split("#", 1)[1] not in anchors]
        if miss:
            errs.append("季卡「目录」锚点在记录索引里不存在 %d 个：%s"
                        % (len(miss), miss[:4]))
        miss2 = [a for a in secs
                 if not os.path.exists(os.path.join(DOCS, "trpg", a))]
        if miss2:
            errs.append("季卡「季志」指向的文件不存在 %d 个：%s"
                        % (len(miss2), miss2[:4]))
        raw_pages = glob.glob(os.path.join(DOCS, "trpg", "raw", "*", "*.html"))
        no_back = [os.path.relpath(x, DOCS) for x in raw_pages
                   if 'class="rec-xlink"' not in io.open(x, encoding="utf-8").read()]
        if no_back:
            errs.append("记录页缺「场次卡/季志」回链 %d 个：%s"
                        % (len(no_back), no_back[:4]))
        sea_rec = sum(io.open(x, encoding="utf-8").read().count('href="../raw/')
                      for x in glob.glob(os.path.join(DOCS, "trpg", "season", "*.html")))
        if sea_rec < len(sess):
            errs.append("季志页的「记录」入口 %d 个，少于场次数 %d"
                        % (sea_rec, len(sess)))
        tlp = os.path.join(DOCS, "trpg", "timeline.html")
        if os.path.exists(tlp):
            n_tl = io.open(tlp, encoding="utf-8").read().count('class="tl-rec"')
            if n_tl != len(sess):
                errs.append("时间线「记录」入口 %d 个，应为 %d 个" % (n_tl, len(sess)))

        # 3.2b) 记录页里的表情图必须真的存在（tools/faces.py 从本机 QQ 资源同步过来的）
        face_ref = {}
        for x in raw_pages:
            txt = io.open(x, encoding="utf-8").read()
            for f in re.findall(r'src="\.\./\.\./assets/face/([^"]+)"', txt):
                face_ref[f] = face_ref.get(f, 0) + 1
        face_dir = os.path.join(DOCS, "trpg", "assets", "face")
        lost = [f for f in face_ref if not os.path.exists(os.path.join(face_dir, f))]
        if lost:
            errs.append("表情图缺失 %d 个（tools/faces.py 同步）例：%s"
                        % (len(lost), lost[:4]))
        if not face_ref:
            warns.append("跑团站记录页没有任何表情图（表情接入可能没跑）")

    # 3.3) markdown 加粗不能在页面上露出字面量星号（trpg/raw/ 是逐字原文，豁免）
    leak = {}
    for p in pages:
        rel = os.path.relpath(p, DOCS)
        if os.sep + "raw" + os.sep in p:
            continue
        txt = io.open(p, encoding="utf-8").read()
        txt = re.sub(r"(?s)<pre\b.*?</pre>|<script\b.*?</script>|<style\b.*?</style>", "", txt)
        hits = re.findall(r"\*\*[^*<>\n]{1,40}?\*\*", txt)
        if hits:
            leak[rel] = hits[:3]
    if leak:
        errs.append("露出 markdown 星号：%d 页（tools/polish.py 可修）例：%s"
                    % (len(leak), list(leak.items())[:3]))

    # 4) 联合首页
    jp = os.path.join(DOCS, "index.html")
    if not os.path.exists(jp):
        errs.append("缺联合首页 docs/index.html")
    else:
        t = io.open(jp, encoding="utf-8").read()
        for need in ("huaxu/index.html", "trpg/index.html", "lore/index.html"):
            if need not in t:
                errs.append("联合首页缺少入口：%s" % need)

    # 5) 共享资源
    for f in ("style.css", "app.js", "joint.css"):
        if not os.path.exists(os.path.join(DOCS, "assets", f)):
            errs.append("缺共享资源 docs/assets/%s" % f)
    if not os.path.exists(os.path.join(DOCS, "CNAME")):
        errs.append("站点根缺 CNAME（自定义域名会失效）")
    if not os.path.exists(os.path.join(DOCS, ".nojekyll")):
        errs.append("站点根缺 .nojekyll")

    # 6) 占位符 / 过短
    for p in pages:
        t = io.open(p, encoding="utf-8").read()
        if re.search(r"\{[a-z_]+\}", t):
            warns.append("疑似未替换占位符：%s" % os.path.relpath(p, DOCS))
        if len(t) < 400:
            warns.append("页面过短：%s" % os.path.relpath(p, DOCS))

    # 7) 跑团站分层序号抽样
    probe = os.path.join(DOCS, "trpg", "session",
                         "%s-%02d.html" % (common.slugify("第二季·星都陨落"), 1))
    if os.path.exists(probe):
        t = io.open(probe, encoding="utf-8").read()
        h2 = re.findall(r"<h2>([^<]+)</h2>", t)
        need = ["一、现实时间", "二、游戏内时间", "六、剧情摘要", "十二、出处"]
        lack = [x for x in need if x not in h2]
        if lack:
            errs.append("跑团站分层序号缺失：%s（实际 %s）" % (lack, h2[:4]))
        if "（一）" not in t:
            warns.append("跑团站第 2 层编号（（一））未见，检查剧情摘要小节")

    # 分析站：报告页 + 原著页 + 首页
    cat_p = os.path.join(W, "report-data", "catalog.json")
    if os.path.exists(cat_p):
        rcat = json.load(io.open(cat_p, encoding="utf-8"))
        miss_rep = [c["slug"] for c in rcat
                    if not os.path.exists(os.path.join(DOCS, "report", "entry",
                                                       c["slug"] + ".html"))]
        if miss_rep:
            errs.append("分析站·缺报告页：%d 个（例：%s）"
                        % (len(miss_rep), "、".join(miss_rep[:3])))
        if not os.path.exists(os.path.join(DOCS, "report", "index.html")):
            errs.append("分析站·缺首页 report/index.html")
        # 重制报告的旧版归档页：每个旧版一份页面，且首页卡片右下角旧版按钮可达。
        old_p = os.path.join(W, "report-data", "catalog_old.json")
        if os.path.exists(old_p) and os.path.exists(os.path.join(DOCS, "report", "index.html")):
            oc = json.load(io.open(old_p, encoding="utf-8"))
            miss_old = [r["old_slug"] for r in oc
                        if not os.path.exists(os.path.join(DOCS, "report", "old",
                                                           r["old_slug"] + ".html"))]
            if miss_old:
                errs.append("分析站·缺旧版归档页：%d 个（例：%s）"
                            % (len(miss_old), "、".join(miss_old[:3])))
            ridx_t = io.open(os.path.join(DOCS, "report", "index.html"), encoding="utf-8").read()
            miss_btn = [r["old_slug"] for r in oc
                        if ('href="old/%s.html"' % r["old_slug"]) not in ridx_t]
            if miss_btn:
                errs.append("分析站首页缺旧版按钮：%d 个（例：%s）"
                            % (len(miss_btn), "、".join(miss_btn[:3])))
    else:
        warns.append("分析站：未找到 report-data/catalog.json（跳过报告页检查）")

    # 分析站·独立作品研究：原著页 + 首页入口
    nv = []
    nv_p = os.path.join(W, "novel-data", "catalog.json")
    if os.path.exists(nv_p):
        nv = json.load(io.open(nv_p, encoding="utf-8"))
        miss_nv = [c["slug"] for c in nv
                   if not os.path.exists(os.path.join(DOCS, "report", "works",
                                                      c["slug"] + ".html"))]
        if miss_nv:
            errs.append("分析站·缺原著页：%d 个（例：%s）"
                        % (len(miss_nv), "、".join(miss_nv[:3])))
        ridx = os.path.join(DOCS, "report", "index.html")
        if os.path.exists(ridx):
            it = io.open(ridx, encoding="utf-8").read()
            if 'id="works"' not in it:
                errs.append("分析站首页缺「独立作品研究」栏目（id=works）")
            for c in nv:
                for href in ('works/%s.html' % c["slug"],
                             'entry/%s.html' % c["slug"]):
                    if href not in it:
                        errs.append("分析站首页缺入口：%s" % href)
            # 报告页必须能跳回原著
            for c in nv:
                ep = os.path.join(DOCS, "report", "entry", c["slug"] + ".html")
                if os.path.exists(ep):
                    et = io.open(ep, encoding="utf-8").read()
                    if ('../works/%s.html' % c["slug"]) not in et:
                        errs.append("报告页缺「原文入口」：%s" % c["slug"])
    else:
        warns.append("分析站：未找到 novel-data/catalog.json（跳过原著页检查）")

    # 8) 分析站成品洁癖（两条都是真实踩过的坑，见 build_report.py 注释）
    #    · Markdown 残留：报告标题整行加粗时导出 `# **标题**`，目录里会露出 `**`
    #    · Word 目录占位：封面没被 strip_cover 认出时，「按 F9 更新域」会漏到页面上
    star_pages, hint_pages = [], []
    for p in glob.glob(os.path.join(DOCS, "report", "**", "*.html"), recursive=True):
        t = io.open(p, encoding="utf-8").read()
        if "*" in t:
            star_pages.append(os.path.relpath(p, DOCS))
        if re.search(r"更新域|按 F9|目录占位", t):
            hint_pages.append(os.path.relpath(p, DOCS))
    if star_pages:
        errs.append("分析站成品含 Markdown 星号：%d 页（例：%s）"
                    % (len(star_pages), "、".join(star_pages[:3])))
    if hint_pages:
        errs.append("分析站成品含 Word 目录占位：%d 页（例：%s）"
                    % (len(hint_pages), "、".join(hint_pages[:3])))


    n_report = len(glob.glob(os.path.join(DOCS, "report", "**", "*.html"),
                            recursive=True))
    stats = {"总页数": len(pages),
             "分析站": n_report,
             "原著": len(nv),
             "花絮站": len(glob.glob(os.path.join(DOCS, "huaxu", "**", "*.html"),
                                    recursive=True)),
             "跑团站": len(glob.glob(os.path.join(DOCS, "trpg", "**", "*.html"),
                                    recursive=True)),
             "设定站": len(glob.glob(os.path.join(DOCS, "lore", "**", "*.html"),
                                    recursive=True)),
             "条目": tag_data["entry_count"], "标签": tag_data["tag_count"],
             "季": len(seasons), "场次": len(sess),
             "设定卷": len(lore["vols"]), "设定词条": lore["counts"]["entries"]}
    print(json.dumps({"stats": stats, "errors": errs, "warnings": warns[:10]},
                     ensure_ascii=False, indent=1))
    if errs:
        sys.exit(1)


if __name__ == "__main__":
    main()
