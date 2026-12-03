# -*- coding: utf-8 -*-
"""把「出目恢复」项目的结果收进跑团站的数据层。

输入：`E:\\DSHwork\\heijiu\\_xx\\出目恢复\\汇总.json` 与 `出目-全团.csv`
输出：
  trpg-data/dice_recovery.json   团→季映射后的汇总（季/场两级）
  trpg-data/dice-checks.csv      全量 4418 行（原样带 BOM，供站点当下载）

团名（一/二/…/食龙）→ 季名（第一季·星灯之谜/…/短团·食龙则肥）在这里写死，
因为恢复项目用的是一套简写、站用的是另一套正式名。对不上就报错，不做静默猜测。
"""
import csv
import io
import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

W = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = r"E:\DSHwork\heijiu\_xx\出目恢复"
OUT = os.path.join(W, "trpg-data")

# 团 → 季（站上的正式名）
TUAN2SEASON = {
    "一": "第一季·星灯之谜",
    "二": "第二季·星都陨落",
    "三": "第三季·青都疑云",
    "四上": "第四季上·夜都曙光",
    "四下": "第四季下·夜都曙光",
    "五": "第五季·青都大选",
    "六": "第六季·血与火",
    "七": "第七季·太阳照常升起",
    "八": "第八季·人民万岁",
    "九上": "第九季上·阳谋",
    "九下": "第九季下·再聚",
    "幕间二": "幕间季二·狂飙",
    "重置版": "短团·重置版·星都陨落",
    "竖棺": "短团·竖棺",
    "西沙": "短团·西沙",
    "食龙": "短团·食龙则肥",
}

# 判成败的依据（照 README §三 的表）
BASIS = {
    "一": "出目＋目标（推算）", "二": "推算", "三": "推算（部分无目标）",
    "四上": "推算", "四下": "推算", "五": "推算", "六": "推算",
    "七": "原文标签", "八": "混：前段有标签、后段推算",
    "九上": "推算", "九下": "原文标签", "幕间二": "推算", "重置版": "推算",
    "竖棺": "原文标签", "西沙": "原文标签", "食龙": "原文标签",
}

# 净版只收 B/C 形态、漏掉 A 形态的四个团（README §二）
A_FORMAT_VICTIMS = ["九下", "竖棺", "西沙", "食龙"]


def main():
    agg = json.load(io.open(os.path.join(SRC, "汇总.json"), encoding="utf-8"))
    seasons = {s["name"] for s in json.load(
        io.open(os.path.join(W, "trpg-data", "seasons.json"), encoding="utf-8"))}

    missing = [k for k in agg if k not in TUAN2SEASON]
    if missing:
        sys.exit("汇总.json 里有未登记的团：%s" % missing)
    bad = [v for v in TUAN2SEASON.values() if v not in seasons]
    if bad:
        sys.exit("季名对不上（站上没有这些季）：%s" % bad)

    by_season = {}
    tot = {"checks": 0, "tagged": 0, "with_target": 0}
    for tuan, season in TUAN2SEASON.items():
        r = agg[tuan]
        rec = {
            "tuan": tuan,
            "checks": r["检定条数"],
            "tagged": r["带原文成败"],
            "with_target": r["有目标值"],
            "unmatched": r.get("未对上", 0),
            "basis": BASIS[tuan],
            "a_format_victim": tuan in A_FORMAT_VICTIMS,
            "formats": r.get("格式分布") or {},
            "verdicts": r.get("成败") or {},
            "sessions": {str(k): v for k, v in (r.get("按场") or {}).items()},
        }
        by_season[season] = rec
        for k in tot:
            tot[k] += rec[k]

    doc = {
        "note": "由 _xx/出目恢复 的 汇总.json 生成；团名已映射成站上的季名。"
                "checks=原始记录里的检定条数（含 B/C 形态），tagged=机器人原文写了成败的条数，"
                "with_target=带目标值的条数。与季志里「骰点 N 条」（净版口径）不是同一把尺。",
        "source": SRC,
        "total": tot,
        "a_format_victims": A_FORMAT_VICTIMS,
        "by_season": by_season,
    }
    p = os.path.join(OUT, "dice_recovery.json")
    io.open(p, "w", encoding="utf-8", newline="\n").write(
        json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
    print("已写 %s（%d 季 · 合计 %d 条 / 带原文成败 %d）"
          % (p, len(by_season), tot["checks"], tot["tagged"]))

    # 全量 CSV：原样搬（保留 BOM，Excel 打开不乱码）
    raw = open(os.path.join(SRC, "出目-全团.csv"), "rb").read()
    q = os.path.join(OUT, "dice-checks.csv")
    open(q, "wb").write(raw)
    with io.open(q, encoding="utf-8-sig", newline="") as fh:
        rows = sum(1 for _ in csv.DictReader(fh))
    print("已写 %s（%.0f KB · %d 行）" % (q, len(raw) / 1024, rows))
    if rows != tot["checks"]:
        sys.exit("CSV 行数 %d 与汇总 %d 不一致" % (rows, tot["checks"]))


if __name__ == "__main__":
    main()
