#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""阿里云 OSS 极简客户端（只用标准库，够本站发版用）。

为什么不用官方 SDK：这机器上没装 oss2，而我们要做的只有
PUT / GET / 列对象 / 配 CORS 四件事，签名本身二十行就够。

凭据不写进仓库：优先读环境变量 OSS_AK / OSS_SK，
否则读 E:/DSHwork/heijiu/_xx/oss.env（每行 KEY=VALUE，# 开头是注释）。
"""
from __future__ import annotations

import base64
import email.utils
import hashlib
import hmac
import io
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ENDPOINT = "oss-cn-shanghai.aliyuncs.com"
BUCKET = "darkcoffin-app"
ENV_FILE = Path(r"E:\DSHwork\heijiu\_xx\oss.env")


def _load_creds() -> tuple[str, str]:
    ak = os.environ.get("OSS_AK", "").strip()
    sk = os.environ.get("OSS_SK", "").strip()
    if ak and sk:
        return ak, sk
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == "OSS_AK":
                ak = v.strip()
            elif k.strip() == "OSS_SK":
                sk = v.strip()
    if not (ak and sk):
        raise SystemExit("缺 OSS 凭据：设 OSS_AK / OSS_SK，或写 %s" % ENV_FILE)
    return ak, sk


AK, SK = _load_creds()


def sign(method: str, key: str = "", *, bucket: str | None = None,
         headers: dict | None = None, subresource: str = "",
         content_type: str = "", content_md5: str = "") -> dict:
    """给一次请求生成 Authorization（V1 签名）。"""
    bucket = bucket or BUCKET
    headers = dict(headers or {})
    date = headers.get("Date") or email.utils.formatdate(usegmt=True)
    headers["Date"] = date
    oss = {k.lower(): v for k, v in headers.items() if k.lower().startswith("x-oss-")}
    canon_oss = "".join("%s:%s\n" % (k, v) for k, v in sorted(oss.items()))
    res = "/" + (bucket + "/" if bucket else "") + key
    if subresource:
        res += "?" + subresource
    sts = "\n".join([method, content_md5, content_type, date, canon_oss + res])
    digest = hmac.new(SK.encode(), sts.encode(), hashlib.sha1).digest()
    headers["Authorization"] = "OSS %s:%s" % (AK, base64.b64encode(digest).decode())
    return headers



def _retry(fn, tries: int = 4, wait: float = 2.0):
    """这个网络环境到 OSS 时不时超时（WinError 10060），一律重试几次。"""
    import time as _t
    last = None
    for i in range(tries):
        try:
            return fn()
        except urllib.error.HTTPError:
            raise
        except Exception as e:  # noqa: BLE001
            last = e
            _t.sleep(wait * (i + 1))
    raise last


def url_for(key: str, bucket: str | None = None) -> str:
    bucket = bucket or BUCKET
    if bucket:
        return "https://%s.%s/%s" % (bucket, ENDPOINT, urllib.parse.quote(key))
    return "https://" + ENDPOINT + "/"


def put_bytes(key: str, data: bytes, content_type: str = "application/octet-stream",
              cache_control: str = "public, max-age=300", extra: dict | None = None) -> str:
    headers = {"Content-Type": content_type, "Cache-Control": cache_control,
               "Content-Length": str(len(data))}
    if extra:
        headers.update(extra)
    headers = sign("PUT", key, headers=headers, content_type=content_type)
    req = urllib.request.Request(url_for(key), data=data, headers=headers, method="PUT")
    def _go():
        with urllib.request.urlopen(req, timeout=180) as r:
            return r.headers.get("ETag", "")
    return _retry(_go)


def put_file(key: str, path: Path, content_type: str = "application/octet-stream",
             cache_control: str = "public, max-age=300") -> dict:
    """大文件走流式：urllib 支持传 file-like，但要自己给 Content-Length。"""
    size = path.stat().st_size
    md5 = hashlib.md5()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1 << 20)
            if not chunk:
                break
            md5.update(chunk)
    headers = {"Content-Type": content_type, "Cache-Control": cache_control,
               "Content-Length": str(size)}
    headers = sign("PUT", key, headers=headers, content_type=content_type)
    def _go():
        # 重试时文件句柄要重开，所以放在函数里
        with path.open("rb") as fh:
            req = urllib.request.Request(url_for(key), data=fh, headers=headers, method="PUT")
            with urllib.request.urlopen(req, timeout=600) as r:
                return {"size": size, "md5": md5.hexdigest(), "etag": r.headers.get("ETag", "")}
    return _retry(_go)


def get_bytes(key: str, bucket: str | None = None) -> bytes:
    bucket = bucket or BUCKET
    headers = sign("GET", key, bucket=bucket)
    req = urllib.request.Request(url_for(key, bucket), headers=headers)

    def _go():
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.read()
    return _retry(_go)


def delete(key: str) -> None:
    headers = sign("DELETE", key)
    req = urllib.request.Request(url_for(key), headers=headers, method="DELETE")
    try:
        urllib.request.urlopen(req, timeout=60)
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise


def list_objects(prefix: str = "") -> list[dict]:
    out, marker = [], ""
    while True:
        q = {"prefix": prefix}
        if marker:
            q["marker"] = marker
        qs = "&".join("%s=%s" % (k, urllib.parse.quote(v)) for k, v in q.items())
        headers = sign("GET", "", subresource=qs)
        req = urllib.request.Request(url_for("") + "?" + qs, headers=headers)
        body = urllib.request.urlopen(req, timeout=60).read()
        root = ET.fromstring(body)
        for c in root.findall("Contents"):
            out.append({"key": c.findtext("Key"), "size": int(c.findtext("Size")),
                        "etag": (c.findtext("ETag") or "").strip('"')})
        nxt = root.findtext("NextMarker")
        if not nxt:
            break
        marker = nxt
    return out


def put_bucket_public() -> None:
    headers = sign("PUT", "", headers={"x-oss-acl": "public-read"})
    req = urllib.request.Request(url_for(""), headers=headers, method="PUT")
    urllib.request.urlopen(req, timeout=60)


def put_cors(origins: str = "*", allow_headers: str = "*") -> None:
    body = """<CORSConfiguration><CORSRule>
<AllowedOrigin>%s</AllowedOrigin>
<AllowedMethod>GET</AllowedMethod>
<AllowedMethod>HEAD</AllowedMethod>
<AllowedHeader>%s</AllowedHeader>
<ExposeHeader>ETag</ExposeHeader>
<MaxAgeSeconds>3600</MaxAgeSeconds>
</CORSRule></CORSConfiguration>""" % (origins, allow_headers)
    ct = "application/xml"
    headers = sign("PUT", "", headers={"Content-Type": ct}, subresource="cors", content_type=ct)
    req = urllib.request.Request(url_for("") + "?cors", data=body.encode(),
                                 headers=headers, method="PUT")
    urllib.request.urlopen(req, timeout=60)


def put_policy(read_prefix: str = "*") -> None:
    """桶策略：允许匿名 GET 指定前缀（比把整个桶设成公有读更收敛）。"""
    import json as _json
    policy = {"Version": "1", "Statement": [{
        "Effect": "Allow", "Principal": ["*"], "Action": ["oss:GetObject"],
        "Resource": ["acs:oss:*:*:%s/%s" % (BUCKET, read_prefix)],
    }]}
    body = _json.dumps(policy).encode()
    ct = "application/json"
    headers = sign("PUT", "", headers={"Content-Type": ct}, subresource="policy", content_type=ct)
    req = urllib.request.Request(url_for("") + "?policy", data=body, headers=headers, method="PUT")
    urllib.request.urlopen(req, timeout=60)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "ls"
    if cmd == "ls":
        objs = list_objects(sys.argv[2] if len(sys.argv) > 2 else "")
        for o in objs:
            print("%10d  %s" % (o["size"], o["key"]))
        print("共 %d 个对象、%.1f MB" % (len(objs), sum(o["size"] for o in objs) / 1048576))
    elif cmd == "mkbucket":
        put_bucket_public()
        put_cors()
        print("桶 %s 已建，公有读 + CORS" % BUCKET)
    elif cmd == "put":
        print(put_file(sys.argv[2], Path(sys.argv[3])))
    elif cmd == "rm":
        for k in sys.argv[2:]:
            delete(k)
            print("deleted", k)
