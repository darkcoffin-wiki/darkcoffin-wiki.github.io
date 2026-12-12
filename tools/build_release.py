#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 wiki 站 + 游戏站打成 APP 用的「版本包」，发到阿里云 OSS。

设计（对应用户要的三件事）：
  1. 首装快：两个站打成一个大 full zip，一条流下来，不再让 App 打几千个请求；
  2. 增量：从上一版到这一版只装变了的文件，pack/<from>__<to>.zip；
  3. 覆盖为准：App 侧从本地版本出发，按 packs 链依次套上，最后以最新 manifest 的
     sha256 逐文件校验 —— 中间版本谁覆盖谁都不重要，最终结果等于最新版。
  4. OSS 挂了兜底：channels.json 里写明 fallback（两个站的线上地址），App 各自逐文件取。

包里两站的位置：
  /             wiki 站（docs/ 的根）
  /game/        游戏站（E:\黑柩\黑柩游戏 的根，站内相对链接因此照常工作）

产物目录（本地镜像，同时上传）：
  manifest.json           ← 两站合并后的清单（App 拿它逐文件校验）
  full/<version>.zip
  pack/<from>__<to>.zip  +  pack/<from>__<to>.json
  channels.json          ← App 只认这一个入口，最后才上传

用法：
  python tools/build_release.py            # 打包 + 上传
  python tools/build_release.py --local    # 只打本地，不传
  python tools/build_release.py --prune    # 顺手清理过老的历史版本
  python tools/build_release.py --wiki-only  # 只打 wiki（不带游戏站）
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import oss  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
OUT = Path(r"E:\DSHwork\heijiu\_xx\app_release")
HISTORY = OUT / "history.json"
KEEP_VERSIONS = 8          # 历史里保留多少版（够 App 从 8 版以内链式更新）
OSS_PREFIX = "wiki-app/"
MANIFEST_NAME = "manifest.json"

GAME_DIR = Path(r"E:\黑柩\黑柩游戏")
GAME_PREFIX = "game/"

# ⚠️ 本账号禁止把桶设成公有读（Put public bucket acl/policy is not allowed），
# 所以借用主站那个已经公有读的桶 darkcoffin-static，用 wiki-app/ 前缀隔离。
oss.BUCKET = os.environ.get("OSS_BUCKET", "darkcoffin-static")

# 这些不进包（App 用不上，还占体积）
EXCLUDE = {".nojekyll", "CNAME", "README.md", "manifest.json"}
# 游戏站里同样有仓库杂物
GAME_EXCLUDE = {".gitignore", ".gitattributes", ".nojekyll", "CNAME", "README.md",
                "push-with-token.ps1", "serve.py", "manifest.json"}

# 兜底渠道：App 连不上 OSS 时按前缀分别回这两个站逐文件取
FALLBACK = {"base": "https://darkcoffin-wiki.hubingsf.cn/",
            "manifest": "manifest.json",
            "game_base": "https://darkcoffin-game.hubingsf.cn/",
            "game_prefix": GAME_PREFIX}


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_json(p: Path, default):
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def save_json(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def collect(wiki_manifest: dict, with_game: bool) -> dict[str, dict]:
    """把两站摊平成 {包里路径: 源文件}。wiki 的 sha 直接信 docs/manifest.json。"""
    out: dict[str, dict] = {}
    for f in wiki_manifest["files"]:
        rel = f["path"]
        if rel in EXCLUDE or any(part.startswith(".") for part in rel.split("/")):
            continue
        out[rel] = {"src": DOCS / rel, "sha256": f["sha256"],
                    "bytes": f.get("bytes", f.get("size", 0)), "site": "wiki"}
    if with_game:
        if not GAME_DIR.is_dir():
            raise SystemExit("缺游戏站目录：%s" % GAME_DIR)
        for p in sorted(GAME_DIR.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(GAME_DIR).as_posix()
            # 游戏站是平铺的：所有页面都在根目录。子目录一概不扫
            # （曾经把一份陈旧的 黑柩游戏/ 副本当成页面打进去，那 7 个文件校验永远对不上）
            if "/" in rel:
                continue
            if p.name in GAME_EXCLUDE:
                continue
            if any(part.startswith(".") for part in rel.split("/")):
                continue
            out[GAME_PREFIX + rel] = {"src": p, "sha256": sha256_file(p),
                                      "bytes": p.stat().st_size, "site": "game"}
    return out


def bundle_manifest(entries: dict[str, dict]) -> dict:
    """两站合并后的清单。version 由内容定，同样内容永远同样版本号。"""
    files = [{"path": k, "sha256": v["sha256"], "bytes": v["bytes"], "size": v["bytes"],
              "site": v["site"]}
             for k, v in sorted(entries.items())]
    digest = hashlib.sha256("".join("%s %s\n" % (f["path"], f["sha256"]) for f in files)
                            .encode()).hexdigest()[:16]
    return {
        "schema": 1,
        "site": "bundle",
        "version": digest,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "files": files,
        "count": len(files),
        "total_size": sum(f["bytes"] for f in files),
        "sites": {s: sum(1 for f in files if f["site"] == s) for s in ("wiki", "game")},
    }


def make_zip(parts: list[tuple[str, Path]], out: Path, extra: dict[str, bytes] | None = None) -> dict:
    """parts 是 (包内路径, 源文件) 列表；extra 是额外塞进去的小文件（如删除清单）。"""
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".part")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as z:
        for arcname, src in parts:
            z.write(src, arcname=arcname)
        for name, data in (extra or {}).items():
            z.writestr(name, data)
    tmp.replace(out)
    return {"file": out.name, "bytes": out.stat().st_size, "sha256": sha256_file(out)}


def build_zips(entries: dict[str, dict], manifest: dict, version: str, history: dict, args) -> dict:
    n_files = len(entries)
    print("包内文件 %d 个（wiki %d + game %d），%.1f MB"
          % (n_files, manifest["sites"]["wiki"], manifest["sites"]["game"],
             manifest["total_size"] / 1048576))

    # —— full ——
    full_path = OUT / "full" / ("%s.zip" % version)
    if full_path.exists() and not args.force:
        print("full 已存在，跳过：%s" % full_path.name)
        full = {"file": "full/%s.zip" % version, "bytes": full_path.stat().st_size,
                "sha256": sha256_file(full_path), "files": n_files}
    else:
        info = make_zip([(k, v["src"]) for k, v in entries.items()], full_path)
        print("full 打完：%s  %.1f MB（压缩前 %.1f MB）"
              % (info["file"], info["bytes"] / 1048576, manifest["total_size"] / 1048576))
        full = {"file": "full/" + info["file"], "bytes": info["bytes"],
                "sha256": info["sha256"], "files": n_files}

    # —— packs：对历史里每一个版本各打一个 ——
    cur = {k: v["sha256"] for k, v in entries.items()}
    packs = []
    for old_ver, old in sorted(history.items(), key=lambda kv: kv[1].get("at", 0)):
        if old_ver == version:
            continue
        old_files = old["files"]
        changed = [p for p, h in cur.items() if old_files.get(p) != h]
        deletes = [p for p in old_files if p not in cur]
        if not changed and not deletes:
            continue
        name = "pack/%s__%s.zip" % (old_ver, version)
        path = OUT / name
        meta = {"from": old_ver, "to": version, "deletes": deletes, "files": changed}
        if path.exists() and not args.force:
            info = {"bytes": path.stat().st_size, "sha256": sha256_file(path)}
            print("pack 已存在，跳过：%s（%d 改 / %d 删）" % (name, len(changed), len(deletes)))
        else:
            info = make_zip([(p, entries[p]["src"]) for p in changed], path,
                            extra={"__pack__.json": json.dumps(meta, ensure_ascii=False).encode()})
            print("pack 打完：%s  %d 改 / %d 删  %.0f KB"
                  % (name, len(changed), len(deletes), info["bytes"] / 1024))
        save_json(OUT / (name[:-4] + ".json"), meta)
        packs.append({"from": old_ver, "to": version, "file": name,
                      "bytes": info["bytes"], "sha256": info["sha256"],
                      "deletes": len(deletes), "changes": len(changed)})
    return {"full": full, "packs": packs}


def write_channels(manifest: dict, version: str, built: dict) -> dict:
    # 本地镜像也要有一份合并清单，App 拿它逐文件校验
    out_man = OUT / MANIFEST_NAME
    out_man.parent.mkdir(parents=True, exist_ok=True)
    out_man.write_text(json.dumps(manifest, ensure_ascii=False, separators=(",", ":")),
                       encoding="utf-8")
    ch = {
        "schema": 1,
        "site": "bundle",
        "latest": version,
        "manifest": {"file": MANIFEST_NAME, "bytes": out_man.stat().st_size,
                     "sha256": sha256_file(out_man)},
        "full": built["full"],
        "packs": built["packs"],
        "fallback": FALLBACK,
        "oss_base": "https://darkcoffin-static.oss-cn-shanghai.aliyuncs.com/" + OSS_PREFIX,
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "files": manifest["count"],
        "total_size": manifest["total_size"],
        "sites": manifest["sites"],
    }
    save_json(OUT / "channels.json", ch)
    return ch


def upload(built: dict, ch: dict) -> None:
    todo = [(built["full"]["file"], OUT / built["full"]["file"])]
    for p in built["packs"]:
        todo.append((p["file"], OUT / p["file"]))
        todo.append((p["file"][:-4] + ".json", OUT / (p["file"][:-4] + ".json")))
    todo.append((MANIFEST_NAME, OUT / MANIFEST_NAME))

    for key, path in todo:
        if not path.exists():
            continue
        ct = "application/zip" if key.endswith(".zip") else "application/json"
        cache = "public, max-age=31536000, immutable" if key.startswith(("full/", "pack/")) \
            else "public, max-age=60"
        info = oss.put_file(OSS_PREFIX + key, path, content_type=ct, cache_control=cache)
        print("  上传 %-42s %8.1f MB" % (OSS_PREFIX + key, info["size"] / 1048576))

    # channels.json 最后传：它一出现，App 就能看到新版本
    data = json.dumps(ch, ensure_ascii=False).encode()
    oss.put_bytes(OSS_PREFIX + "channels.json", data, content_type="application/json",
                  cache_control="public, max-age=60")
    print("  上传 %-42s %8.1f KB" % (OSS_PREFIX + "channels.json", len(data) / 1024))


def prune(history: dict) -> None:
    """只清理 OSS 上的 full/pack 老对象，history 本地保留最近 KEEP_VERSIONS 版。"""
    objs = oss.list_objects(OSS_PREFIX)
    order = [v for _, v in sorted({history[v]["at"]: v for v in history}.items(), reverse=True)]
    keep = set(order[:KEEP_VERSIONS])
    print("保留版本：", ", ".join(sorted(keep)))
    for o in objs:
        key = o["key"][len(OSS_PREFIX):]
        if key.startswith("full/"):
            if key[5:-4] not in keep:
                oss.delete(o["key"])
                print("  清理", o["key"])
        elif key.startswith("pack/") and key.endswith(".zip"):
            _, to = key[5:-4].split("__", 1)
            if to not in keep:
                oss.delete(o["key"])
                print("  清理", o["key"])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--local", action="store_true", help="只打本地，不上传")
    ap.add_argument("--prune", action="store_true", help="清理过老的历史版本")
    ap.add_argument("--force", action="store_true", help="重打已有 zip")
    ap.add_argument("--wiki-only", action="store_true", help="只打 wiki，不带游戏站")
    args = ap.parse_args()

    man_path = DOCS / MANIFEST_NAME
    if not man_path.exists():
        raise SystemExit("缺 %s：先跑 tools/build_all.py" % man_path)
    wiki_manifest = load_json(man_path, {})
    entries = collect(wiki_manifest, with_game=not args.wiki_only)
    manifest = bundle_manifest(entries)
    version = manifest["version"]
    print("== 发布 %s（%d 文件，%.1f MB）" % (version, manifest["count"],
                                              manifest["total_size"] / 1048576))

    history = load_json(HISTORY, {})
    if history.get(version, {}).get("files") and not args.force:
        print("这个版本已经发过（history 里有），只补 channels.json")
    built = build_zips(entries, manifest, version, history, args)
    ch = write_channels(manifest, version, built)

    if not args.local:
        upload(built, ch)
        if args.prune:
            prune(history)

    history[version] = {"at": int(time.time()),
                        "files": {f["path"]: f["sha256"] for f in manifest["files"]}}
    if len(history) > KEEP_VERSIONS * 2:
        for v in sorted(history, key=lambda k: history[k]["at"])[:-KEEP_VERSIONS * 2]:
            history.pop(v, None)
    save_json(HISTORY, history)

    print("\n== 完成 ==")
    print("  channels.json  latest=%s  packs=%d" % (version, len(built["packs"])))
    print("  本地镜像：%s" % OUT)
    if not args.local:
        print("  线上入口：%s" % (ch["oss_base"] + "channels.json"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
