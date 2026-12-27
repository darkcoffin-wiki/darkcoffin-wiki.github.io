# -*- coding: utf-8 -*-
"""wiki 构建后的最后一环：重建 App 数据并自动推送热更新（协议 v3）。

build_all.py 会在离线清单之后调用本脚本；也可以单独运行。
只上传与 OSS 最新版本不同的对象，并把新版本追加到版本链。
"""
import subprocess
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = Path(__file__).resolve().parent
WIKI = HERE.parent
APP = Path(r"E:\DSHwork\heijiu\app")
sys.path.insert(0, str(APP / "tools"))
import hot_publish as HP  # noqa: E402


def main():
    r = subprocess.run([sys.executable, str(APP / "tools" / "build_data.py")],
                       cwd=str(APP), capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print("build_data 失败：" + (r.stderr or r.stdout or "")[-500:])
        return 1
    print((r.stdout or "").strip().splitlines()[-1] if (r.stdout or "").strip() else "build_data ok")
    try:
        ch = HP.publish("wiki")
    except Exception as e:
        print("热更新发布失败：%r" % (e,))
        return 1
    if ch:
        print("热更新已发布 %s · %s" % (ch["latest"], HP.OSS_BASE + "channels.json"))
    else:
        print("内容与 OSS 最新版本一致，无需发布")
    return 0


if __name__ == "__main__":
    sys.exit(main())
