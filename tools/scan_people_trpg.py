# -*- coding: utf-8 -*-
"""跑团出场重扫：以场次志「五、在场」名单为准，解析别名，排除仅被提及者。

产出存档 wiki/data/people_trpg_scan.json（供 build_data.py 与应用人物页使用，
也供以后 wiki 页面更新后重跑对比）。

口径：
- 只认场次志 `<section class="field" id="f-present">` 里的在场名单（主名部分，
  括注里的名字只当说明不算出场）。
- 括注含「未出场/未到场/未直接/仅被提及/提及/提到/前情/回忆/追述/影像/幻觉/
  死亡/尸体/留信/短信/转述/缺席/已故/记忆空间/幼年」等视为非出场；
  「其妹董屋被提及」这种说的是别人，不算本人被提及。
- 电话、无线电、心声、发帖、回复、场末登场、中途加入 等算出场。
- 主名里的别名按最长优先匹配；单字名（渊 墨 等）和通用代号（议员 将军 等）
  只认整名，不做包含匹配。
- 蚀血教 1/2/3/4/5/0 号只认整名「1号」等，不认「德拉曼1号」「深黑军团7528号」。
- 亚顿在第五季是亚顿·斯卡雷特，其余季是亚顿（幼年）。

用法：python tools/scan_people_trpg.py [--app-json <path>] [--out <path>] [--check]
"""
import io, os, re, glob, json, html, sys, hashlib, time, argparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
WIKI = os.path.join(ROOT, "wiki", "docs")
SESSION_DIR = os.path.join(WIKI, "trpg", "session")
APP_JSON = os.path.join(ROOT, "app", "data", "app.json")
OUT = os.path.join(ROOT, "wiki", "data", "people_trpg_scan.json")

# ---- 手工别名（应用人物单页的名字之外的写法）----
MANUAL_ALIASES = {
    "李伊·斯卡雷特": ["李伊"],
    "原星·斯卡雷特": ["原星", "皇帝陛下", "帝国皇帝"],
    "风薰·斯卡雷特": ["风薰", "风熏"],
    "原知·斯卡雷特": ["原知"],
    "亚顿·斯卡雷特": ["亚顿"],          # 仅第五季（见 special_match）
    "亚顿（幼年）": ["亚顿", "亚顿同学"],  # 其余季
    "“铁面”（先总统）": ["铁面", "铁面总统", "先总统"],
    "红缨（或作红樱）": ["红缨", "红樱"],
    "小潘（潘月行）": ["小潘", "潘月行", "潘小姐"],
    "骷髅先生（枯楼）": ["骷髅先生", "枯楼"],
    "缪斯·辛克": ["缪斯"],
    "西娜·陈": ["西娜"],
    "海老名惠子&海老名双叶": ["海老名惠子", "海老名双叶", "海老名姐妹"],
    "大主教（保罗）": ["大主教", "保罗"],
    "金荣培和崔贞玉": ["金荣培", "崔贞玉", "金荣培和崔贞玉"],
    "“1号”（曼陀罗）": ["1号", "曼陀罗", "教母"],
    "“2号”（礼先生）": ["2号", "礼先生"],
    "“3号”（薇薇安）": ["3号", "薇薇安"],
    "“4号”（鲜红超人）": ["4号", "鲜红超人", "鲜血超人"],
    "“5号”（怪物）": ["5号"],
    "“0号”（杜丁）": ["0号", "杜丁"],
    "蛛眼（苏小青）": ["蛛眼", "苏小青"],
    "时崎信子": ["时崎小姐"],
    "月见灯": ["月见小姐"],
    "齐藤优子": ["齐藤", "齐藤小姐", "齐藤女士", "优子"],
    "柳生安安": ["安安", "夏安安"],
    "柳生纯一": ["纯一"],
    "王霜风": ["霜风"],
    "李大禾": ["大禾", "禾总"],
    "唐晖": ["唐总"],
    "文志远": ["志远", "志远哥"],
    "阳戬": ["阳哥"],
    "渡边镰川": ["渡边", "杜边镰川"],
    "原平": ["平原"],
    "伊寓": ["伊寓"],
    "三井伊森": ["伊森"],
    "月见力": ["阿力"],
    "金荣培和崔贞玉": ["金荣培", "崔贞玉"],
}
# 通用词/代号：只认整名，不做包含匹配
EXACT_ONLY = {"议员", "将军", "血兄", "游客", "元首", "信使", "怪物", "大主教", "先总统",
              "1号", "2号", "3号", "4号", "5号", "0号", "一号", "二号", "三号", "四号", "五号", "零号"}
# 单字名：只认整名（含空格分段后的尾段），不做包含匹配
SINGLE_CHAR = set()
# 词里出现这些，不算该人物（说家人/手下/之外等）
NOISE_CTX = re.compile(r"父母|父亲|母亲|家人|家属|手下|之外|阿比|又一个|另一个|其他李伊|"
                       r"其妹|其弟|其妻|其夫|其子|其女|其父|其母|其兄|其姐|之妻|之夫|之子|之女|"
                       r"胡佛|平原地")
# 括注里的非出场信号
NEG_NOTE = re.compile(
    r"未出场|未到场|未登场|未直接|未正面|未赶上|未现身|未在场|不在场|非在场|未具名|未点名|缺席|"
    r"仅被提及|仅提及|被提及|被提到|提及|提到|追述|前情|后日谈|回忆|已亡|已故|已死|死亡|尸体|遗体|"
    r"转述|口中|留信|短信|遗物|幻象|影像|录像|监控|证词|闭路电视|引用|记忆空间|记忆碎片|幼年|存于")
# 主名（括注外）里的非出场信号：整项不算
NEG_MAIN = re.compile(
    r"提及|提到|未在场|不在场|已亡|已故|记忆空间|记忆碎片|幼年|仅列名|未出场|未到场")
# 「其妹董屋被提及」这种括注说的是亲属，不连坐主名
NOTE_REL = re.compile(r"其[妹弟父母子女夫妻子女兄姐].{0,8}(被提及|提到|提及)")

SPLIT_TOP = set("、；。｜|，,")


def read_text(path):
    return io.open(path, encoding="utf-8").read()


def strip_tags(s):
    return html.unescape(re.sub(r"<[^>]+>", "", s))


def fpresent(page):
    m = re.search(r'<section class="field" id="f-present">(.*?)</section>', page, re.S)
    if not m:
        return ""
    s = m.group(1)
    s = re.sub(r'<p class="back">.*?</p>', " ", s, flags=re.S)
    s = re.sub(r"<h2>.*?</h2>", " ", s, flags=re.S)
    s = strip_tags(s)
    s = s.replace("↑ 回到目录", " ").replace("↑回到目录", " ")
    return re.sub(r"\s+", " ", s).strip()


def split_items(t):
    out, cur, dep = [], [], 0
    for ch in t:
        if ch in "（(":
            dep += 1
        elif ch in "）)":
            dep = max(0, dep - 1)
        if dep == 0 and ch in SPLIT_TOP:
            s = "".join(cur).strip()
            if s:
                out.append(s)
            cur = []
        else:
            cur.append(ch)
    s = "".join(cur).strip()
    if s:
        out.append(s)
    return out


def parse_item(raw):
    """拆出主名文本与括注列表。"""
    it = raw.strip()
    it = re.sub(r"^(玩家角色|NPC)\s*", "", it)
    notes, main, cur_p, cur_m, dep = [], [], [], [], 0
    for ch in it:
        if ch in "（(":
            dep += 1
            if dep == 1:
                cur_p = []
            else:
                cur_p.append(ch)
        elif ch in "）)":
            if dep > 0:
                dep -= 1
                if dep == 0:
                    notes.append("".join(cur_p))
                else:
                    cur_p.append(ch)
        elif dep == 0:
            cur_m.append(ch)
        else:
            cur_p.append(ch)
    return "".join(cur_m).strip(), notes, it


def note_negative(note):
    if NOTE_REL.search(note):
        return False
    return bool(NEG_NOTE.search(note))


def build_aliases(names):
    """返回 alias -> [人]；最长优先由调用方排序。"""
    amap = {}

    def add(alias, person):
        alias = alias.strip()
        if not alias:
            return
        amap.setdefault(alias, [])
        if person not in amap[alias]:
            amap[alias].append(person)

    for nm in names:
        core = nm.replace("“", "").replace("”", "").replace('"', "")
        add(core, nm)
        # 带括号的名字：括号外部分单独作为别名（括号内说明性文字不当别名）
        m = re.match(r"^(.+?)（(.+?)）$", core)
        if m:
            add(m.group(1).strip(), nm)
        # 带 · 的西式名：前半也当别名
        if "·" in core:
            head = core.split("·", 1)[0].strip()
            if len(head) >= 2:
                add(head, nm)
        # 联合名 海老名惠子&海老名双叶 / 金荣培和崔贞玉
        if "&" in core:
            for part in core.split("&"):
                if part.strip():
                    add(part.strip(), nm)
        if re.match(r"^.+?和.+$", core):
            for part in re.split(r"和", core):
                if len(part.strip()) >= 2:
                    add(part.strip(), nm)
        for a in MANUAL_ALIASES.get(nm, []):
            add(a, nm)
        if len(core) == 1:
            SINGLE_CHAR.add(core)
    # 去掉别名指向自己的重复；若别名还是另一个人全名的一部分（如「时崎」之于时崎宗望），
    # 则降级为只认整名，避免把一个人的名字算到另一个人头上。
    out = {}
    for a, ppl in amap.items():
        out[a] = ppl
    for a, ppl in out.items():
        an = a.replace(" ", "")
        others = [n for n in names if n not in ppl and an in n.replace(" ", "")]
        if others:
            EXACT_ONLY.add(a)
    return out


def person_names_from_app(path):
    d = json.load(io.open(path, encoding="utf-8"))
    return [p["name"] for p in d["people"]]


def scan(app_names):
    aliases = build_aliases(app_names)
    # 最长优先：长的别名先匹配，用占位覆盖已匹配区间
    alias_list = sorted(aliases.items(), key=lambda kv: (-len(kv[0]), kv[0]))
    files = sorted(glob.glob(os.path.join(SESSION_DIR, "*.html")))
    people = {nm: {"sessions": [], "excluded": []} for nm in app_names}
    session_who = {}
    file_meta = {}
    for f in files:
        page = read_text(f)
        fn = os.path.basename(f)
        stem = fn[:-5]
        h1 = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
        title = strip_tags(h1.group(1)).strip() if h1 else stem
        m_no = re.search(r"-(\d+)$", stem)
        no = int(m_no.group(1)) if m_no else 0
        file_meta[fn] = {"file": fn, "stem": stem, "title": title, "no": no,
                         "sha1": hashlib.sha1(page.encode("utf-8")).hexdigest()[:12]}
        t = fpresent(page)
        found = {}
        if t:
            for raw in split_items(t):
                main, notes, full = parse_item(raw)
                if not main:
                    continue
                # 括注负向（含亲属例外）
                neg_note = next((n for n in notes if note_negative(n)), "")
                neg_main = NEG_MAIN.search(main)
                if neg_note or neg_main:
                    # 记录排除项（只在主名里能命中人物时才记）
                    for alias, ppl in alias_list:
                        for person in ppl:
                            if not person_alias_ok(person, alias, stem):
                                continue
                            if alias_matches(alias, main, stem, alias_list):
                                if person not in found:
                                    _add_excl(people, person, fn, title, no, main,
                                              neg_note or neg_main.group(0), full)
                    continue
                # 匹配主名
                matched = {}
                for alias, ppl in alias_list:
                    for person in ppl:
                        if person in matched:
                            continue
                        if not person_alias_ok(person, alias, stem):
                            continue
                        if alias_matches(alias, main, stem, alias_list):
                            matched[person] = alias
                # 括注里若是完整人名/别名（如「月见（月见灯）」「白部长（白夜瞳）」），
                # 主名对不上时用括注确认身份。
                for note in notes:
                    if not note or note_negative(note):
                        continue
                    nn = note.replace(" ", "").replace("\u3000", "").strip("“”\"'「」")
                    for alias, ppl in alias_list:
                        if alias.replace(" ", "") != nn:
                            continue
                        for person in ppl:
                            if person in matched:
                                continue
                            if not person_alias_ok(person, alias, stem):
                                continue
                            matched[person] = alias
                for person, alias in matched.items():
                    if person not in found:
                        found[person] = {
                            "file": fn, "title": title, "no": no,
                            "matched": alias, "note": " ".join(notes)[:120],
                            "item": main[:80],
                        }
        who = sorted(found.keys())
        session_who[fn] = who
        for person, info in found.items():
            people[person]["sessions"].append(info)
    out_people = {}
    for nm in app_names:
        ss = sorted(people[nm]["sessions"], key=lambda x: (x["file"]))
        out_people[nm] = {
            "count": len(ss),
            "sessions": ss,
            "excluded": people[nm]["excluded"],
        }
    return {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "source": {
            "session_dir": os.path.relpath(SESSION_DIR, ROOT).replace("\\", "/"),
            "sessions": len(files),
            "files": file_meta,
        },
        "rules": {
            "base": "场次志「五、在场」名单（f-present）主名部分",
            "exclude_notes": NEG_NOTE.pattern,
            "exclude_main": NEG_MAIN.pattern,
            "aliases": {k: [a for a in MANUAL_ALIASES.get(k, [])] for k in app_names},
        },
        "aliases_used": {a: p for a, p in sorted(aliases.items())},
        "people": out_people,
        "session_who": session_who,
    }


def person_alias_ok(person, alias, stem):
    """同一别名挂在两个人物上时按季区分（亚顿）。"""
    if alias == "亚顿":
        if person == "亚顿·斯卡雷特":
            return stem.startswith("di-wu-ji-")
        if person == "亚顿（幼年）":
            return not stem.startswith("di-wu-ji-")
    if alias == "亚顿同学" and person == "亚顿（幼年）":
        return not stem.startswith("di-wu-ji-")
    return True


def _add_excl(people, person, fn, title, no, main, reason, full):
    lst = people[person]["excluded"]
    if len(lst) < 60:
        lst.append({"file": fn, "title": title, "no": no, "item": main[:80],
                    "reason": str(reason)[:40], "raw": full[:120]})


def alias_matches(alias, main, stem, alias_list):
    """主名里是否出现该别名（带排除语义）。"""
    if not main:
        return False
    an = alias.replace(" ", "").replace("\u3000", "")
    # 整名候选（按 ／/ 拆，再按 与/及 拆）
    pieces = []
    for tok in re.split(r"[／/]", main):
        tok = tok.strip()
        if tok:
            pieces.append(tok)
            for sub in re.split(r"[与及]", tok):
                sub = sub.strip()
                if sub and sub != tok:
                    pieces.append(sub)
    for piece in pieces:
        p = piece.replace("“", "").replace("”", "").replace('"', "").strip()
        segs = [p]
        if "：" in p:
            segs.append(p.rsplit("：", 1)[-1].strip())
        for seg in segs:
            seg = seg.strip().strip("“”\"'「」")
            if not seg:
                continue
            sn = seg.replace(" ", "").replace("\u3000", "")
            if alias in EXACT_ONLY or alias in SINGLE_CHAR or len(alias) == 1:
                if sn == an:
                    return True
                continue
            if an not in sn:
                continue
            if NOISE_CTX.search(sn):
                continue
            return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app-json", default=APP_JSON)
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--check", action="store_true", help="只打印摘要，不写文件")
    a = ap.parse_args()
    names = person_names_from_app(a.app_json)
    data = scan(names)
    if not a.check:
        os.makedirs(os.path.dirname(a.out), exist_ok=True)
        io.open(a.out, "w", encoding="utf-8", newline="\n").write(
            json.dumps(data, ensure_ascii=False, indent=1))
    top = sorted(data["people"].items(), key=lambda kv: -kv[1]["count"])[:25]
    print("人物 %d，场次 %d" % (len(names), data["source"]["sessions"]))
    for nm, v in top:
        print("%4d  %s" % (v["count"], nm))
    print("--- 别名样本 ---")
    for nm in ["李伊·斯卡雷特", "原星·斯卡雷特", "风薰·斯卡雷特", "亚顿·斯卡雷特", "亚顿（幼年）",
               "“1号”（曼陀罗）", "“5号”（怪物）", "“0号”（杜丁）", "“3号”（薇薇安）",
               "“铁面”（先总统）", "柳生安安", "齐藤优子", "小潘（潘月行）"]:
        v = data["people"].get(nm)
        if v:
            ss = [s["file"].replace(".html", "") for s in v["sessions"]]
            print("%4d  %s  %s" % (v["count"], nm, ss[:8]))
    print("写出：", a.out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
