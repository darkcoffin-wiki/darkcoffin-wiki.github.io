# -*- coding: utf-8 -*-
"""成品抛光：把漏出来的 markdown 加粗标记转成 <strong>（2026-12-12）。

背景：元数据字段（现实时间「**2 天**」、完整度「**无缺口**」、一句话「**进盟线**」）
是作者用 markdown 写的，但有不少地方走的是 html.escape 而不是 md()，
页面上就露出了字面量星号。

只在「派生页」上做，且跳过：
  · trpg/raw/**（逐字原文，里面的星号可能是玩家真写下的，不能改）
  · <pre> / <script> / <style> / <code> 内部

用法：python tools/polish.py [--dry]
"""
import argparse
import glob
import io
import os
import re
import sys

DOCS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs")

PROTECT = re.compile(r"(?s)<pre\b.*?</pre>|<script\b.*?</script>|<style\b.*?</style>|<code\b.*?</code>")
BOLD = re.compile(r"\*\*([^*<>\n]{1,40}?)\*\*")
SKIP_DIRS = (os.sep + "raw" + os.sep,)


def _strong(m):
    return "<strong>%s</strong>" % m.group(1)


def polish_text(html_text):
    """保护块外的 **x** → <strong>x</strong>。"""
    out, pos = [], 0
    for m in PROTECT.finditer(html_text):
        out.append(BOLD.sub(_strong, html_text[pos:m.start()]))
        out.append(m.group(0))
        pos = m.end()
    out.append(BOLD.sub(_strong, html_text[pos:]))
    return "".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args(argv)

    pages = [p for p in glob.glob(os.path.join(DOCS, "**", "*.html"), recursive=True)
             if not any(s in p for s in SKIP_DIRS)]
    fixed, hits = 0, 0
    for p in pages:
        src = io.open(p, encoding="utf-8").read()
        new = polish_text(src)
        if new == src:
            continue
        n = len(re.findall(r"\*\*[^*<>\n]{1,40}?\*\*", src)) - \
            len(re.findall(r"\*\*[^*<>\n]{1,40}?\*\*", new))
        hits += max(n, 0)
        fixed += 1
        if not args.dry:
            io.open(p, "w", encoding="utf-8", newline="\n").write(new)
    print("抛光：%d 页、%d 处 markdown 加粗%s"
          % (fixed, hits, "（dry-run 未写盘）" if args.dry else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
