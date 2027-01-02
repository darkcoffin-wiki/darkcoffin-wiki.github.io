#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""《黑柩报告》11 份 docx → report-data/*.md（**可审阅的中间产物**）。

保真的东西：标题层级（Heading1-4）、表格（w:tbl）、粗体/斜体（run 级 rPr）、
列表（List Bullet / List Number）。报告里**没有**图片、高亮、底色、彩色字、
脚注、批注、超链接——所以不需要处理它们。

用法：
    python tools/parse_report.py [--src "E:\\黑柩\\黑柩报告"] [--out report-data]
"""
import argparse
import io
import json
import os
import re
import sys
import zipfile

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

W = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_SRC = r"E:\黑柩\黑柩报告"
DEFAULT_OLD_SRC = r"E:\黑柩\_报告备份\旧版报告"
DEFAULT_OUT = "report-data"

RE_HANZI = re.compile(r"[\u4e00-\u9fff]")
# 换源归档：`黑柩报告-XXX-v1-旧版.docx`。它们不是新报告，是备份。
BACKUP_RE = re.compile(r"-v\d+-旧版\.docx$", re.I)
# 当前源文件里的版本副本：`黑柩报告-XXX-v2.docx`（旧版原件与 v2 并存时取最高版本）。
CURRENT_VER_RE = re.compile(r"^(.*?)-v(\d+)$", re.I)
# 旧版备份：`黑柩报告-XXX-v1-旧版.docx`。
OLD_RE = re.compile(r"^黑柩报告-(.+)-v(\d+)-旧版\.docx$", re.I)


# ══════════════════════════════════════════════════════════════
# 1) 读 docx 的样式表：styleId → (名字, 层级)
# ══════════════════════════════════════════════════════════════
def style_map(z):
    smap, defb, defi = {}, False, False
    if "word/styles.xml" not in z.namelist():
        return smap, defb, defi
    sx = z.read("word/styles.xml").decode("utf-8", "replace")
    for m in re.finditer(r'<w:style [^>]*w:styleId="([^"]+)"[^>]*>(.*?)</w:style>',
                         sx, re.S):
        sid, body = m.group(1), m.group(2)
        nm = re.search(r'<w:name w:val="([^"]+)"', body)
        ol = re.search(r"<w:outlineLvl w:val=\"(\d+)\"", body)
        smap[sid] = (nm.group(1) if nm else sid,
                     int(ol.group(1)) + 1 if ol else None)
    d = re.search(r"<w:docDefaults>.*?</w:docDefaults>", sx, re.S)
    if d:
        defb = bool(re.search(r"<w:b\s*/>", d.group(0)))
        defi = bool(re.search(r"<w:i\s*/>", d.group(0)))
    return smap, defb, defi


# ══════════════════════════════════════════════════════════════
# 2) run 级富文本：把 <w:r> 序列转成带 **粗** / *斜* 的文本
# ══════════════════════════════════════════════════════════════
def runs_to_md(frag, defb=False, defi=False):
    """frag：一段 XML（一个 w:p 或一个 w:tc 的内容）。"""
    out = []
    for rm in re.finditer(r"<w:r[ >](.*?)</w:r>", frag, re.S):
        r = rm.group(1)
        parts = re.findall(r"<w:t[^>]*>([^<]*)</w:t>", r)
        if not parts:
            # 制表符/换行
            if "<w:tab/>" in r:
                out.append(("\t", False, False))
            if "<w:br/>" in r:
                out.append(("\n", False, False))
            continue
        txt = "".join(parts)
        rpr = re.search(r"<w:rPr>(.*?)</w:rPr>", r, re.S)
        pr = rpr.group(1) if rpr else ""
        mb = re.search(r'<w:b(?:\s+w:val="([^"]*)")?\s*/>', pr)
        mi = re.search(r'<w:i(?:\s+w:val="([^"]*)")?\s*/>', pr)
        isb = (mb.group(1) not in ("0", "false")) if mb else defb
        isi = (mi.group(1) not in ("0", "false")) if mi else defi
        out.append((txt, isb, isi))

    # 相邻同格式 run 合并，再包裹标记
    merged = []
    for txt, b, i in out:
        if merged and merged[-1][1] == b and merged[-1][2] == i:
            merged[-1][0] += txt
        else:
            merged.append([txt, b, i])

    res = []
    for txt, b, i in merged:
        if not txt:
            continue
        if txt == "\n":
            res.append("\n")
            continue
        seg = txt
        # 标记符号本身要转义，避免破坏结构
        seg = seg.replace("\\", "\\\\").replace("*", "\\*")
        if b:
            seg = "**%s**" % seg
        if i:
            seg = "*%s*" % seg
        res.append(seg)
    return "".join(res)


# 少数报告（如《齐藤优子传》）没有用 Word 标题样式，层级靠「粗体 + 编号」表达。
# 规则从严，只认两种形态，避免把行内强调误判成标题：
BOLD_H2 = re.compile(r"^\*\*([一二三四五六七八九十]+、[^*]{1,40})\*\*$")
BOLD_H3 = re.compile(r"^\*\*((?:\d{1,2})\.\s?[^*]{1,40})\*\*$")


def bold_heading_level(txt):
    """整行加粗且形如「一、xx」/「1. xx」→ 判为标题，返回层级；否则 None。"""
    if len(txt) > 64:
        return None
    if BOLD_H2.match(txt):
        return 2
    if BOLD_H3.match(txt):
        return 3
    return None


def para_style(p, smap):
    st = re.search(r'<w:pStyle w:val="([^"]+)"', p)
    sid = st.group(1) if st else ""
    nm, lv = smap.get(sid, ("", None))
    isnum = "<w:numPr>" in p
    return sid, nm, lv, isnum


# ══════════════════════════════════════════════════════════════
# 3) 表格 → Markdown 表格
# ══════════════════════════════════════════════════════════════
def cell_text(tc, defb, defi):
    """单元格：把内部各段用 <br> 连接。"""
    paras = re.findall(r"<w:p[ >].*?</w:p>", tc, re.S)
    lines = []
    for p in paras:
        t = runs_to_md(p, defb, defi).strip()
        t = t.replace("|", "\\|")
        if t:
            lines.append(t)
    return "<br>".join(lines)


def table_to_md(tbl, defb, defi):
    rows = []
    for tr in re.findall(r"<w:tr[ >].*?</w:tr>", tbl, re.S):
        cells = [cell_text(tc, defb, defi)
                 for tc in re.findall(r"<w:tc>.*?</w:tc>", tr, re.S)]
        rows.append(cells)
    if not rows:
        return [], 0
    ncol = max(len(r) for r in rows)
    # 补齐列数不齐的行（合并单元格会造成不齐）
    for r in rows:
        while len(r) < ncol:
            r.append("")
    out = ["| " + " | ".join(rows[0]) + " |",
           "|" + "|".join([" --- "] * ncol) + "|"]
    for r in rows[1:]:
        out.append("| " + " | ".join(r) + " |")
    ragged = sum(1 for r in rows if len(r) != ncol)
    return out, ragged


# ══════════════════════════════════════════════════════════════
# 4) 主解析
# ══════════════════════════════════════════════════════════════
def parse_docx(path):
    z = zipfile.ZipFile(path)
    smap, defb, defi = style_map(z)
    xml = z.read("word/document.xml").decode("utf-8", "replace")

    body = re.search(r"<w:body>(.*)</w:body>", xml, re.S)
    body = body.group(1) if body else xml

    md, issues = [], []
    inferred = [0]        # 用粗体推断出的标题数
    levels = {}
    n_table = n_ragged = n_bold = n_italic = n_list = 0
    in_code = False

    # 逐个顶层块（段落或表格）
    for m in re.finditer(r"<w:p[ >].*?</w:p>|<w:tbl>.*?</w:tbl>", body, re.S):
        blk = m.group(0)
        if blk.startswith("<w:tbl>"):
            rows, ragged = table_to_md(blk, defb, defi)
            if rows:
                md += ["", *rows, ""]
                n_table += 1
                n_ragged += ragged
            continue

        sid, nm, lv, isnum = para_style(blk, smap)
        raw = "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", blk))
        txt = runs_to_md(blk, defb, defi).strip()
        if not txt:
            md.append("")
            continue

        n_bold += txt.count("**") // 2
        n_italic += max(0, txt.count("*") - txt.count("**") * 2) // 2

        if not lv:
            # 没有标题样式时，用「整行加粗 + 编号」推断层级
            gl = bold_heading_level(txt)
            if gl:
                lv = gl
                txt = re.sub(r"^\*\*|\*\*$", "", txt)
                inferred[0] += 1
        if lv:
            levels[lv] = levels.get(lv, 0) + 1
            md += ["", "#" * min(lv, 6) + " " + txt, ""]
            continue
        if isnum or "List" in sid:
            n_list += 1
            md.append(("- " if "Number" not in sid else "1. ") + txt)
            continue
        md += ["", txt, ""]

    # 压掉连续空行
    out, blank = [], 0
    for line in md:
        if line.strip() == "":
            blank += 1
            if blank > 1:
                continue
        else:
            blank = 0
        out.append(line)

    text = "\n".join(out)
    return {
        "md": text,
        "hanzi": len(RE_HANZI.findall(text)),
        "levels": levels,
        "tables": n_table,
        "ragged_rows": n_ragged,
        "bold": n_bold,
        "italic": n_italic,
        "list_items": n_list,
        "inferred_headings": inferred[0],
        "issues": issues,
        # 供建站用的元信息
        "headings": re.findall(r"^(#{1,6}) (.+)$", text, re.M),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=DEFAULT_SRC)
    ap.add_argument("--old-src", default=DEFAULT_OLD_SRC)
    ap.add_argument("--out", default=DEFAULT_OUT)
    args = ap.parse_args()

    if not os.path.isdir(args.src):
        sys.exit("找不到源目录：%s" % args.src)
    out_dir = args.out if os.path.isabs(args.out) else os.path.join(W, args.out)
    os.makedirs(out_dir, exist_ok=True)

    # 中间产物与页面都用 ASCII slug（配置在 data/report_site.json 的 slugs）
    slugs, excludes, source_keys = {}, set(), {}
    _cfg = os.path.join(W, "data", "report_site.json")
    if os.path.exists(_cfg):
        _c = json.load(io.open(_cfg, encoding="utf-8"))
        slugs = _c.get("slugs") or {}
        excludes = set(_c.get("exclude") or [])
        source_keys = _c.get("source_keys") or {}

    # `~$` 是 Word 打开文档时留下的锁文件；`_` 开头是构建/临时产物
    # （2026-11-08 实测：报告目录里出现过一个 225 KB 的 `_build_tmp.docx`，
    #  内容是《竖棺》的半成品副本。不跳掉的话它会变成第 22 份「报告」。）
    # `-vN-旧版.docx` 是换源时的归档备份（2026-11-11 起用这个命名），
    # 同理不能让它们各变成一份新报告。
    # **只认 `黑柩报告-` 前缀与配置里登记的长报告名**：这个文件夹按约定只放报告，
    # 但 2026-11-11 作者把设定集（`黑柩设定集-2.0.docx`）也存了进来，不卡白名单
    # 它会变成两份「报告」。
    # 2027-01 起，作者会把重制版另存为 `黑柩报告-XXX-v2.docx` 与旧版原件并存：
    # 按去掉 `-vN` 后的 key 分组，取版本号最高者作为当前版。
    candidates = {}
    for f in sorted(os.listdir(args.src)):
        if not f.lower().endswith(".docx") or f.startswith(("~$", "_")) or BACKUP_RE.search(f):
            continue
        stem = f[:-5]
        if f.startswith("黑柩报告-"):
            raw = stem[len("黑柩报告-"):]
            m = CURRENT_VER_RE.match(raw)
            key, ver = (m.group(1), int(m.group(2))) if m else (raw, 0)
        elif stem in source_keys:
            key, ver = source_keys[stem], 0
        else:
            continue
        candidates.setdefault(key, []).append((ver, f))
    chosen = {}
    for key, rows in candidates.items():
        ver, fn = max(rows, key=lambda x: (x[0], x[1]))
        chosen[key] = fn

    catalog, issues = [], []
    print("解析 %d 份报告 → %s" % (len(chosen), out_dir))
    for key in sorted(chosen):
        fn = chosen[key]
        if key in excludes:
            # 「隔离」：docx 还在本地，但不进 catalog → 不生成页面、不进首页、不进搜索。
            # 待润色重编号的那两篇（叶心 / 三大恨与李天下）走这条路。
            print("  %-40s 已隔离，跳过" % key[:40])
            continue
        p = os.path.join(args.src, fn)
        r = parse_docx(p)
        slug = slugs.get(key) or key          # 没配 slug 时退回原名
        rec = {"file": fn, "key": key, "slug": slug,
               **{k: v for k, v in r.items() if k != "md"}}
        catalog.append(rec)
        io.open(os.path.join(out_dir, slug + ".md"), "w",
                encoding="utf-8", newline="\n").write(r["md"] + "\n")
        print("  %-40s %7s 字 ｜ 表 %2d ｜ 标题 %s"
              % (slug[:40], format(r["hanzi"], ","), r["tables"],
                 "／".join("H%d×%d" % (k, v) for k, v in sorted(r["levels"].items())) or "无"))

    io.open(os.path.join(out_dir, "catalog.json"), "w", encoding="utf-8",
            newline="\n").write(json.dumps(catalog, ensure_ascii=False, indent=1) + "\n")
    tot_h = sum(c["hanzi"] for c in catalog)
    print()
    print("合计：%d 份 ｜ %s 汉字 ｜ 表格 %d（列数不齐的行 %d）｜ 列表项 %d"
          % (len(catalog), format(tot_h, ","), sum(c["tables"] for c in catalog),
             sum(c["ragged_rows"] for c in catalog),
             sum(c["list_items"] for c in catalog)))
    print("已写出 catalog.json")

    # ── 重制报告的旧版归档 ──────────────────────────────────────────
    # 旧版备份放在 `_报告备份/旧版报告`（只读归档，不覆盖原件），
    # 与当前报告分开解析到 `report-data/old/<slug>-vN.md`，不混进 catalog.json
    # （因此旧版不会进首页卡片、搜索索引，也不会取代当前版）。
    old_catalog = []
    old_dir = os.path.join(out_dir, "old")
    os.makedirs(old_dir, exist_ok=True)
    for oldf in os.listdir(old_dir):
        if oldf.endswith(".md"):
            os.remove(os.path.join(old_dir, oldf))
    _c = json.load(io.open(_cfg, encoding="utf-8")) if os.path.exists(_cfg) else {}
    old_dates = _c.get("old_versions") or {}
    old_skip = {k: set(v or []) for k, v in (_c.get("old_skip") or {}).items()}
    current = {r["key"]: r["slug"] for r in catalog}
    if os.path.isdir(args.old_src):
        print("解析旧版归档 %s → %s" % (args.old_src, old_dir))
        old_candidates = {}
        for f in sorted(os.listdir(args.old_src)):
            m = OLD_RE.match(f)
            if not m:
                continue
            key, num = m.group(1), int(m.group(2))
            if key not in current:
                continue
            old_candidates.setdefault(key, {})[num] = f
        for key in sorted(old_candidates):
            dates = old_dates.get(key) or []
            skip = old_skip.get(key) or set()
            slug = current[key]
            for num, fn in sorted(old_candidates[key].items()):
                if ("v%d" % num) in skip:
                    print("  跳过过渡版 %-24s v%d（不公开旧版页）" % (key[:24], num))
                    continue
                p = os.path.join(args.old_src, fn)
                r = parse_docx(p)
                date = dates[num - 1] if len(dates) >= num and dates[num - 1] else ""
                if not date:
                    import datetime
                    date = datetime.date.fromtimestamp(os.path.getmtime(p)).isoformat()
                rec = {"file": fn, "key": key, "slug": slug,
                       "version": "v%d" % num, "version_num": num,
                       "date": date, "old_slug": "%s-v%d" % (slug, num),
                       **{k: v for k, v in r.items() if k != "md"}}
                old_catalog.append(rec)
                io.open(os.path.join(old_dir, rec["old_slug"] + ".md"), "w",
                        encoding="utf-8", newline="\n").write(r["md"] + "\n")
                print("  旧版 %-30s %-3s %s  %7s 字 | 表 %2d"
                      % (slug[:30], "v%d" % num, date, format(r["hanzi"], ","), r["tables"]))
    io.open(os.path.join(out_dir, "catalog_old.json"), "w", encoding="utf-8",
            newline="\n").write(json.dumps(old_catalog, ensure_ascii=False, indent=1) + "\n")
    print("已写出 catalog_old.json（%d 份旧版）" % len(old_catalog))


if __name__ == "__main__":
    main()
