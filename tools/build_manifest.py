# -*- coding: utf-8 -*-
"""给静态站生成 blackcoffin-content@1 清单，供「黑柩」App / PWA 增量同步。

    python tools/build_manifest.py --root docs --site wiki \
        --base https://darkcoffin-wiki.hubingsf.cn/ --out docs/manifest.json \
        --exclude app sw.js manifest.json

version 由「所有文件内容哈希」算出来，内容没变就不会变 —— 客户端据此判断有没有更新，
所以这个脚本可以每次构建都跑，不会制造假更新。
"""
import argparse
import hashlib
import io
import json
import os
import time

DEFAULT_EXCLUDE_DIRS = {".git", "__pycache__"}
DEFAULT_EXCLUDE_FILES = {"manifest.json", ".DS_Store", "Thumbs.db"}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def walk(root, exclude_dirs, exclude_files):
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in exclude_dirs)
        for name in sorted(filenames):
            if name in exclude_files:
                continue
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            out.append((rel, full))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--site", required=True)
    ap.add_argument("--base", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--exclude", nargs="*", default=[])
    ap.add_argument("--index", default="")
    args = ap.parse_args()

    ex_dirs = set(DEFAULT_EXCLUDE_DIRS)
    ex_files = set(DEFAULT_EXCLUDE_FILES)
    for e in args.exclude:
        (ex_dirs if os.path.isdir(os.path.join(args.root, e)) else ex_files).add(e)

    files = []
    for rel, full in walk(args.root, ex_dirs, ex_files):
        files.append({"path": rel, "size": os.path.getsize(full), "sha256": sha256_file(full)})

    digest = hashlib.sha256()
    for f in files:
        digest.update(f["path"].encode("utf-8"))
        digest.update(f["sha256"].encode("ascii"))
    version = digest.hexdigest()[:16]

    old_deleted = []
    if os.path.exists(args.out):
        try:
            with io.open(args.out, encoding="utf-8") as f:
                old = json.load(f)
            old_paths = {x["path"] for x in old.get("files", [])}
            new_paths = {x["path"] for x in files}
            old_deleted = sorted(old_paths - new_paths)
        except Exception:
            old_deleted = []

    man = {
        "schema": 1,
        "site": args.site,
        "version": version,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "base": args.base,
        "total_size": sum(x["size"] for x in files),
        "count": len(files),
        "files": files,
        "deleted": old_deleted,
    }
    if args.index:
        man["index"] = args.index

    with io.open(args.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f, ensure_ascii=False, separators=(",", ":"))
    print(json.dumps({"site": args.site, "version": version, "count": len(files),
                      "total_mb": round(man["total_size"] / 1048576, 1),
                      "deleted": len(old_deleted)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
