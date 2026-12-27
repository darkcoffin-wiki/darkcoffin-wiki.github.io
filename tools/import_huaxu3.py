# -*- coding: utf-8 -*-
"""把 `E:\\黑柩\\黑柩花絮补充` 里的 6 篇发到花絮站。

文件名格式：`分类：名字-期数-发布日期.txt`
  期数在文件名里是 252–257，但 hx-252 已被《楔子：齐藤不死我们都得死》占用，
  按作者 2026-11-29 的裁定**整体顺延 1**：252→253 … 257→258。
发布日期（20261112 / 20261127）作为 date（只到日，时分未知，记 date_note）。

用法：python import_huaxu3.py [--dry]
"""
import hashlib
import io
import json
import os
import re
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

W = r"E:\DSHwork\heijiu\wiki"
SRC = os.path.join(W, "source")
ENT = os.path.join(W, "data", "entries.json")
IDX = os.path.join(SRC, "_INDEX.md")
D = r"E:\黑柩\黑柩花絮补充"
COLLECTION = "未收录补录"
ORIGIN = "群聊"
SHIFT = 0 if "--shift0" in sys.argv else 1
DRY = "--dry" in sys.argv

NAME_RE = re.compile(r"^(?P<kind>[^：:]+)[：:](?P<name>.+)-(?P<no>\d{3})-(?P<date>\d{8})$")
NAME_RE_DASH = re.compile(r"^(?P<kind>[^\-]+)-(?P<name>.+)-(?P<no>\d{3})-(?P<date>\d{8})$")


def slug_file(t):
    return re.sub(r"[^\w\u4e00-\u9fff]+", "-", t).strip("-")


def parse(path):
    base = os.path.splitext(os.path.basename(path))[0]
    m = NAME_RE.match(base) or NAME_RE_DASH.match(base)
    if not m:
        raise SystemExit("文件名不符格式：%s" % base)
    raw = io.open(path, encoding="utf-8-sig").read().replace("\r\n", "\n")
    body = [ln.rstrip() for ln in raw.split("\n")]
    while body and not body[0].strip():
        body.pop(0)
    while body and not body[-1].strip():
        body.pop()
    body = "\n".join(body)
    d = m.group("date")
    return {"kind": m.group("kind").strip(), "name": m.group("name").strip(),
            "no": int(m.group("no")), "id": "hx-%03d" % (int(m.group("no")) + SHIFT),
            "title": "%s：%s" % (m.group("kind").strip(), m.group("name").strip()),
            "date": "%s-%s-%s 00:00:00" % (d[:4], d[4:6], d[6:]),
            "body": body}


ents = json.load(io.open(ENT, encoding="utf-8"))
have = {e["id"] for e in ents["entries"]}
new = []
for fn in sorted(os.listdir(D)):
    if not fn.lower().endswith(".txt"):
        continue
    r = parse(os.path.join(D, fn))
    if r["id"] in have:
        raise SystemExit("id 冲突：%s（%s）" % (r["id"], fn))
    have.add(r["id"])
    r["file"] = "%s-%s.md" % (r["id"], slug_file(r["name"]))
    new.append(r)

new.sort(key=lambda r: r["id"])
for r in new:
    print("%s  ｜ %-24s ｜ %6d 字 ｜ %s" % (r["id"], r["title"], len(r["body"]), r["date"]))

if DRY:
    print("\n--- 预览 %s ---" % new[0]["file"])
    print(new[0]["body"][:260])
    sys.exit(0)

for r in new:
    text = ("---\nid: %s\ntitle: \"%s\"\nkind: %s\ncollection: %s\n"
            "origin: %s\nchars: %d\ndate: %s\ndate_level: A\n---\n\n%s\n"
            % (r["id"], r["title"], r["kind"], COLLECTION, ORIGIN,
               len(r["body"]), r["date"], r["body"]))
    io.open(os.path.join(SRC, r["file"]), "w", encoding="utf-8", newline="\n").write(text)
    ents["entries"].append({
        "id": r["id"], "title": r["title"], "kind": r["kind"],
        "collection": COLLECTION, "origin": ORIGIN, "file": r["file"],
        "chars": len(r["body"]), "date": r["date"], "date_level": "A",
        "date_note": "日期取自作者文件名中的发布日期（未到时分）",
        "source_hash": hashlib.md5(text.encode("utf-8")).hexdigest()[:16]})

ents["entry_count"] = len(ents["entries"])
ents["entries"].sort(key=lambda e: e["id"])
io.open(ENT, "w", encoding="utf-8", newline="\n").write(
    json.dumps(ents, ensure_ascii=False, indent=1) + "\n")

idx = io.open(IDX, encoding="utf-8").read().rstrip("\n").split("\n")
for r in new:
    idx.append("| %s | %s | %s | %s | %d | %s |"
               % (r["id"], r["kind"], COLLECTION, ORIGIN, len(r["body"]), r["title"]))
io.open(IDX, "w", encoding="utf-8", newline="\n").write("\n".join(idx) + "\n")
print("\n已写 %d 篇；entries.json 现 %d 条" % (len(new), ents["entry_count"]))
