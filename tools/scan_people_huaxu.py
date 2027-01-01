# -*- coding: utf-8 -*-
"""花絮人物出场重扫（别名 / 发言人位编号 / 噪声规则）。

输出存档 wiki/data/people_huaxu_scan.json：
- wiki.entries[eid][tag] = {"w": 出现次数, "sp": 发言人位次数}（标签主键，供 tag_entries.py 同步花絮站）
- app.entries[eid][显示名] = {"w": .., "sp": ..}（App 人物页主键，供 build_data.py）

规则：
- 正文匹配：别名最长优先、不重叠；带噪声规则（铁面/曼陀罗/高领/和头/叠字/语境）。
- 编号（1号…）、通称（议员/将军/血兄/大主教…）、单字名、与别人全名冲突的简称：只认「行首发言人位」。
- 亚顿：App 两卡（成年/幼年）按提到的上下文消歧；wiki 只有一个「亚顿」标签不拆。
- 存档含来源 hash 与规则快照，wiki 页面更新后可重跑比对。
"""
import io, os, re, json, sys, hashlib, collections, argparse, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import common
import scan_people_trpg as trpg

ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
WIKI_DATA = os.path.join(ROOT, "wiki", "data")
APP_JSON = os.path.join(ROOT, "app", "data", "app.json")
OUT = os.path.join(WIKI_DATA, "people_huaxu_scan.json")
VOCAB_PEOPLE = os.path.join(WIKI_DATA, "vocab_people.json")
OVERRIDES = os.path.join(WIKI_DATA, "taxonomy_overrides.json")
NPC_MD = os.path.join(ROOT, "wiki", "docs", "records", "npc.md")

NOISE_CTX = re.compile(r"平原地|平原上|平原中|平原里|平原地区")
NOISE_CTX_ALIASES = {"平原"}
NOISE_SUFFIX = {
    "铁面": "具魔女女无",
    "曼陀罗": "花草纹毒香色图案",
    "高领": "子衫毛衣口衣上衣",
    "和头": "发顶颅部上疼痛",
}
GENERIC_TITLES = {"议员", "将军", "游客", "元首", "信使", "怪物", "大主教", "血兄"}
EXTRA_SPEAKER_ONLY = {"大禾", "时崎", "安安"}
NUMBER_RE = re.compile(r"^(?:[0-9零一二三四五六七八九十]+号)$")
SPEAKER_LINE = re.compile(
    r"(?:^|\n)[ \t>]*(?:\*\*)?([^\s：:*]{1,16})(?:\*\*)?"
    r"(?:[（(][^）)\n]{0,24}[）)])?[ \t]*[：:]"
)

YATUN_ADULT = "亚顿·斯卡雷特"
YATUN_CHILD = "亚顿（幼年）"
YATUN_CHILD_CUES = [
    "小亚顿", "克隆", "童言", "熟睡", "长大", "姐姐抱", "亚顿同学", "寂风",
    "领养", "收养", "成长", "小姑娘", "小女孩", "上学", "作业", "玩具", "孩子气",
]
YATUN_ADULT_CUES = [
    "死", "姐", "李伊", "花园", "秋千", "爱人", "村民", "贫民", "报仇", "回忆",
    "记忆", "怀念", "英雄", "痛苦", "绝望", "陷害", "企划", "创作", "角色", "伴侣",
    "大公", "朋友", "她们", "他们", "牺牲", "结局", "当年", "过去", "墓", "悼", "天使",
]


def rj(path):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def wj(path, obj):
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write("\n")


def norm_name(s):
    return re.sub(r"\s+", "", s or "")


def clean_label(s):
    s = (s or "").strip().strip("“”\"'「」『』")
    s = re.sub(r"[（(].*?[）)]", "", s)
    return s.strip().strip("“”\"'「」『』")


def build_aliases(names, manual=None, suppress=None, keep_canonical=False):
    """本地版 build_aliases，不污染 trpg 模块的全局集合。返回 (amap, conflicts, singles)。"""
    manual = manual or {}
    suppress = suppress or set()
    names_set = set(names)
    amap = {}

    def add(alias, owner, force=False):
        alias = (alias or "").strip()
        if not alias:
            return
        if alias in suppress and not force and alias not in names_set:
            return
        amap.setdefault(alias, [])
        if owner not in amap[alias]:
            amap[alias].append(owner)

    singles = set()
    for nm in names:
        core = nm.replace("“", "").replace("”", "").replace('"', "")
        add(core, nm, True)
        m = re.match(r"^(.+?)（(.+?)）$", core)
        if m:
            add(m.group(1).strip(), nm, True)
        if "·" in core:
            head = core.split("·", 1)[0].strip()
            if len(head) >= 2:
                add(head, nm, True)
        if "&" in core:
            for part in core.split("&"):
                if part.strip():
                    add(part.strip(), nm, True)
        if re.match(r"^.+?和.+$", core):
            for part in re.split(r"和", core):
                if len(part.strip()) >= 2:
                    add(part.strip(), nm, True)
        for a in manual.get(nm, []) or []:
            add(a, nm, True)
        if len(core) == 1:
            singles.add(core)

    conflicts = set()
    norm_names = {nm: norm_name(nm) for nm in names}
    for a, owners in amap.items():
        an = norm_name(a)
        if any(nm not in owners and an in norm_names[nm] for nm in names):
            conflicts.add(a)
    return amap, conflicts, singles


def add_alias(amap, alias, owner):
    alias = (alias or "").strip()
    if not alias or not re.search(r"[\u4e00-\u9fffA-Za-z0-9]", alias):
        return
    amap.setdefault(alias, [])
    if owner not in amap[alias]:
        amap[alias].append(owner)


def alias_noise(alias, body, s, e):
    suf = NOISE_SUFFIX.get(alias)
    if suf and e < len(body) and body[e] in suf:
        return "suffix:" + body[e]
    if alias == "洗尘" and body[max(0, s - 2):s] == "接风":
        return "ctx:接风洗尘"
    if len(alias) == 2 and alias[0] == alias[1]:
        if (s > 0 and body[s - 1] == alias[0]) or (e < len(body) and body[e] == alias[1]):
            return "dup"
    if alias in NOISE_CTX_ALIASES:
        m = NOISE_CTX.search(body[max(0, s - 8): min(len(body), e + 8)])
        if m:
            return "ctx:" + m.group(0)
    return None


def parse_npc_aliases():
    if not os.path.exists(NPC_MD):
        return {}
    out = {}
    for line in io.open(NPC_MD, encoding="utf-8").read().splitlines():
        line = line.strip()
        if not line.startswith("|") or set(line) <= set("|-: "):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 3 or not cells[0].isdigit():
            continue
        name = cells[1].strip()
        cell = cells[2].strip()
        al = []
        if cell and cell != "未明":
            for part in re.split(r"[、，,;；/／]", cell):
                part = part.strip().strip("「」“”\"'")
                if part and part != name:
                    al.append(part)
        if name and al:
            out[name] = al
    return out


def is_spk_only(alias, conflict, singles):
    if alias in conflict or alias in singles or len(alias) == 1:
        return True
    if NUMBER_RE.match(alias) or alias in GENERIC_TITLES or alias in EXTRA_SPEAKER_ONLY:
        return True
    return False


def map_app_to_wiki(app_name, wiki_amap, tagset, ov_person):
    core = app_name.replace("“", "").replace("”", "").replace('"', "")
    cands = [core]
    m = re.match(r"^(.+?)（(.+?)）$", core)
    if m:
        cands.append(m.group(1).strip())
        cands.append(m.group(2).strip())
    if "·" in core:
        cands.append(core.split("·", 1)[0].strip())
    if "&" in core:
        cands.extend(p.strip() for p in core.split("&"))
    if re.match(r"^.+?和.+$", core):
        cands.extend(p.strip() for p in re.split(r"和", core) if len(p.strip()) >= 2)
    tags = []
    for c in cands:
        if not c:
            continue
        t = None
        if c in tagset:
            t = c
        elif c in ov_person and ov_person[c] in tagset:
            t = ov_person[c]
        elif c in wiki_amap:
            t = wiki_amap[c][0]
        if t and t not in tags:
            tags.append(t)
    return tags


def yatun_context_line(body, s, e):
    ls = body.rfind("\n", 0, s) + 1
    le = body.find("\n", e)
    line = body[ls: le if le != -1 else len(body)]
    line = re.sub(r"^\s*>?\s*(?:\*\*)?[^：:\n]{1,12}(?:\*\*)?\s*[：:]\s*", "", line)
    return line


def classify_yatun(body, s, e):
    line = yatun_context_line(body, s, e)
    if any(c in line for c in YATUN_CHILD_CUES if c != "长大"):
        return YATUN_CHILD
    if "长大" in line and "亚顿姐" not in line:
        return YATUN_CHILD
    child = sum(1 for c in YATUN_CHILD_CUES if c in line)
    adult = sum(1 for c in YATUN_ADULT_CUES if c in line)
    if child > adult:
        return YATUN_CHILD
    if adult > child:
        return YATUN_ADULT
    if "长大" in line:
        return YATUN_CHILD
    if any(x in body for x in ("小亚顿", "克隆亚顿", "亚顿同学", "亚顿童言", "亚顿熟睡", "亚顿在房间里熟睡")):
        return YATUN_CHILD
    return YATUN_ADULT


def resolve_label(label, amap):
    label = clean_label(label)
    if not label:
        return []
    if label in amap:
        return list(amap[label])
    if "&" in label:
        out = []
        for p in label.split("&"):
            for o in amap.get(p.strip(), []):
                if o not in out:
                    out.append(o)
        return out
    return []


def scan_model(entries, owners, spk_sets, wiki_amap=None, model="wiki"):
    """返回 {eid: {owner: {"w": int, "sp": int}}}，以及噪声采样。"""
    hits = {}
    noise_samples = collections.defaultdict(list)
    noise_counts = collections.Counter()

    # 正文候选：排除 speaker-only
    by_first = collections.defaultdict(list)
    for a, ppl in owners.items():
        if a in spk_sets:
            continue
        by_first[a[0]].append((a, ppl))
    for k in by_first:
        by_first[k].sort(key=lambda x: -len(x[0]))

    for rec in entries:
        eid = rec["id"]
        body = rec.get("body", "")
        eh = {}

        def hit(owner, w=0, sp=0):
            h = eh.setdefault(owner, {"w": 0, "sp": 0})
            h["w"] += w
            h["sp"] += sp

        i, n = 0, len(body)
        while i < n:
            cands = by_first.get(body[i])
            if not cands:
                i += 1
                continue
            matched = [(a, ppl) for a, ppl in cands if body.startswith(a, i)]
            if not matched:
                i += 1
                continue
            best_len = max(len(a) for a, _ in matched)
            for a, ppl in matched:
                if len(a) != best_len:
                    continue
                why = alias_noise(a, body, i, i + len(a))
                if why:
                    noise_counts[why.split(":")[0]] += 1
                    if len(noise_samples[a]) < 5:
                        noise_samples[a].append(body[max(0, i - 10): i + len(a) + 10])
                    continue
                if model == "app" and a == "亚顿" and len(ppl) > 1:
                    owner = classify_yatun(body, i, i + len(a))
                    hit(owner, 1, 0)
                else:
                    for owner in ppl:
                        hit(owner, 1, 0)
            i += best_len

        # 发言人位
        for m in SPEAKER_LINE.finditer(body):
            label = m.group(1)
            ppl = resolve_label(label, owners)
            if not ppl:
                continue
            is_spk = label in spk_sets or clean_label(label) in spk_sets
            for owner in ppl:
                if model == "app" and label == "亚顿" and len(ppl) > 1:
                    owner = YATUN_CHILD if any(
                        x in body for x in ("小亚顿", "克隆亚顿", "亚顿同学", "亚顿童言", "亚顿熟睡", "亚顿在房间里熟睡")
                    ) else YATUN_ADULT
                    hit(owner, 1 if is_spk else 0, 1)
                else:
                    hit(owner, 1 if is_spk else 0, 1)

        if eh:
            hits[eid] = eh

    return hits, noise_counts, noise_samples


def summarize(hits, owners, names):
    per_owner = {}
    for owner in names:
        ents = []
        tw = tsp = 0
        for eid, eh in hits.items():
            h = eh.get(owner)
            if h and (h["w"] or h["sp"]):
                ents.append(eid)
                tw += h["w"]
                tsp += h["sp"]
        per_owner[owner] = {
            "entries": len(ents),
            "w": tw,
            "sp": tsp,
            "aliases": sorted(a for a, ppl in owners.items() if owner in ppl),
        }
    return per_owner


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--app-json", default=APP_JSON)
    args = ap.parse_args()

    entries = common.load_entries()
    app = rj(args.app_json)
    app_people = [p["name"] for p in app.get("people", [])]
    vp = rj(VOCAB_PEOPLE)
    ov = rj(OVERRIDES)
    ov_person = ov.get("人物同义（variant → 受控人名）", {}) or {}
    suppress = set()
    sup = ov.get("需要抑制的泛称（不做标签）", []) or []
    if isinstance(sup, dict):
        sup = list(sup.keys())
    suppress |= set(sup)
    noise = ov.get("人名噪声（从词表剔除，不产出标签）", {}) or {}
    if isinstance(noise, dict):
        suppress |= {k for k in noise if not k.startswith("_")}
    else:
        suppress |= set(noise)
    people_vocab = vp.get("people", [])
    wiki_tags = [p["tag"] for p in people_vocab if p["tag"] not in suppress]
    tagset = set(wiki_tags)
    vmap = {p["tag"]: (p.get("variants") or []) for p in people_vocab if p["tag"] in tagset}

    # ---- wiki 别名 ----
    wmap, wconf, wsingle = build_aliases(wiki_tags, manual={}, suppress=suppress)
    for tag, vs in vmap.items():
        for v in vs:
            v = (v or "").strip()
            if not v or v in suppress:
                continue
            tgt = ov_person.get(v, tag)
            if tgt not in tagset:
                tgt = tag
            add_alias(wmap, v, tgt)
    for v, tgt in ov_person.items():
        v = (v or "").strip()
        if not v or v in suppress or tgt not in tagset:
            continue
        if v in tagset and v != tgt:
            continue
        add_alias(wmap, v, tgt)
    # NPC 别名（wiki）
    npc = parse_npc_aliases()
    for nm, als in npc.items():
        owners = wmap.get(nm)
        if not owners:
            continue
        for a in als:
            if not a or a in suppress:
                continue
            if a in wmap and any(o not in owners for o in wmap[a]):
                continue
            for o in owners:
                add_alias(wmap, a, o)
    # 重新算冲突
    wconf = set()
    norm_tags = {t: norm_name(t) for t in wiki_tags}
    for a, ppl in wmap.items():
        an = norm_name(a)
        if any(t not in ppl and an in norm_tags[t] for t in wiki_tags):
            wconf.add(a)
    wspk = set(a for a in wmap if is_spk_only(a, wconf, wsingle))

    # ---- app 别名 ----
    amap, aconf, asingle = build_aliases(app_people, manual=trpg.MANUAL_ALIASES)
    app_to_wiki = {nm: map_app_to_wiki(nm, wmap, tagset, ov_person) for nm in app_people}
    wiki_tag_to_apps = collections.defaultdict(list)
    for nm, tags in app_to_wiki.items():
        for t in tags:
            if nm not in wiki_tag_to_apps[t]:
                wiki_tag_to_apps[t].append(nm)

    def app_base(nm):
        core = nm.replace("“", "").replace("”", "").replace('"', "")
        m = re.match(r"^(.+?)（(.+?)）$", core)
        return m.group(1).strip() if m else core

    for a, wowners in wmap.items():
        if a in amap:
            continue
        cands = []
        for t in wowners:
            for nm in wiki_tag_to_apps.get(t, []):
                if nm not in cands:
                    cands.append(nm)
        if len(cands) == 1:
            add_alias(amap, a, cands[0])
        elif len(cands) > 1:
            picked = None
            for t in wowners:
                for nm in cands:
                    if app_base(nm) == t or nm == t:
                        picked = nm
                        break
                if picked:
                    break
            if picked:
                add_alias(amap, a, picked)

    # NPC 别名（app）
    for nm, als in npc.items():
        owners = list(amap.get(nm, []))
        if not owners and nm in wmap:
            for t in wmap[nm]:
                for x in wiki_tag_to_apps.get(t, []):
                    if x not in owners:
                        owners.append(x)
        if not owners:
            continue
        for a in als:
            if not a:
                continue
            if a in amap and any(o not in owners for o in amap[a]):
                continue
            for o in owners:
                add_alias(amap, a, o)
    aconf = set()
    norm_app = {nm: norm_name(nm) for nm in app_people}
    for a, ppl in amap.items():
        an = norm_name(a)
        if any(nm not in ppl and an in norm_app[nm] for nm in app_people):
            aconf.add(a)
    aspk = set(a for a in amap if is_spk_only(a, aconf, asingle))

    # ---- 扫描 ----
    whits, wnoise, wsamples = scan_model(entries, wmap, wspk, wiki_amap=wmap, model="wiki")
    ahits, anoise, asamples = scan_model(entries, amap, aspk, wiki_amap=wmap, model="app")

    wsums = summarize(whits, wmap, wiki_tags)
    asums = summarize(ahits, amap, app_people)
    wzero = [t for t, s in wsums.items() if s["entries"] == 0]
    azero = [n for n, s in asums.items() if s["entries"] == 0]
    unmapped = [nm for nm in app_people if not app_to_wiki.get(nm)]

    src_hash = hashlib.sha1()
    src_files = []
    for rec in sorted(entries, key=lambda r: r["id"]):
        h = rec.get("source_hash") or ""
        src_hash.update((rec["id"] + ":" + h).encode("utf-8"))
        src_files.append({"id": rec["id"], "source_hash": h})

    archive = {
        "generated": datetime.datetime.now().isoformat(timespec="seconds"),
        "note": "花絮人物出场重扫存档：编号/通称/单字名只认发言人位；正文别名最长匹配；含噪声规则。",
        "source": {
            "entries": len(entries),
            "hash": src_hash.hexdigest(),
            "vocab_people": len(wiki_tags),
            "app_people": len(app_people),
            "npc_aliases": len(npc),
            "entry_hashes": src_files,
        },
        "rules": {
            "speaker_line": SPEAKER_LINE.pattern,
            "number_re": NUMBER_RE.pattern,
            "generic_titles": sorted(GENERIC_TITLES),
            "extra_speaker_only": sorted(EXTRA_SPEAKER_ONLY),
            "noise_suffix": NOISE_SUFFIX,
            "noise_ctx": NOISE_CTX.pattern,
            "yatun": {"adult": YATUN_ADULT, "child": YATUN_CHILD,
                      "child_cues": YATUN_CHILD_CUES, "adult_cues": YATUN_ADULT_CUES},
            "wiki_speaker_only": sorted(wspk),
            "app_speaker_only": sorted(aspk),
            "wiki_conflicts": sorted(wconf),
            "app_conflicts": sorted(aconf),
        },
        "mapping": {
            "app_to_wiki": app_to_wiki,
            "unmapped": unmapped,
        },
        "wiki": {
            "entries": whits,
            "people": wsums,
            "zero": wzero,
        },
        "app": {
            "entries": ahits,
            "people": asums,
            "zero": azero,
        },
        "noise": {
            "wiki_counts": dict(wnoise),
            "app_counts": dict(anoise),
            "wiki_samples": {k: v[:5] for k, v in wsamples.items()},
            "app_samples": {k: v[:5] for k, v in asamples.items()},
        },
    }
    wj(args.out, archive)
    print("entries:", len(entries))
    print("wiki people:", len(wiki_tags), "zero:", len(wzero), wzero[:20])
    print("app people:", len(app_people), "zero:", len(azero), azero[:20])
    print("app mapped tags:", sum(1 for x in app_to_wiki.values() if x), "unmapped:", len(unmapped), unmapped[:20])
    print("wiki speaker-only:", len(wspk), "app speaker-only:", len(aspk))
    print("wiki top:", sorted(((s["entries"], s["w"], s["sp"], t) for t, s in wsums.items()), reverse=True)[:15])
    print("app top:", sorted(((s["entries"], s["w"], s["sp"], t) for t, s in asums.items()), reverse=True)[:15])
    print("wrote", args.out)


if __name__ == "__main__":
    main()
