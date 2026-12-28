# -*- coding: utf-8 -*-
"""Acceptance prep: probe ft shards for golden questions."""
import gzip, json, os, sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
ROOT = r'E:\DSHwork\heijiu\wiki\docs\assets\ft'
SHARDS = ['lore_entry.json.gz', 'huaxu_entry.json.gz', 'report_entry.json.gz',
          'trpg_season.json.gz', 'trpg_session.json.gz', 'trpg_raw.json.gz']
docs = []
for s in SHARDS:
    docs += json.load(gzip.open(os.path.join(ROOT, s), 'rt', encoding='utf-8'))

def search(q, terms=None, top=6):
    terms = terms or q.split()
    out = []
    for d in docs:
        text = d['text']
        low = text.lower()
        meta = (d.get('title') or '').lower() + ' ' + ' '.join(d.get('tags') or [])
        meta = meta.lower()
        score = 0
        hits = []
        for t in terms:
            t2 = t.lower()
            if not t2:
                continue
            if t2 in meta:
                score += 10000
            idx = low.find(t2)
            if idx >= 0:
                score += 100.0 / (1 + idx)
                hits.append(idx)
            elif t2 not in meta:
                score = -1
                break
        if score > 0:
            out.append((score, d, hits, text[max(0, (min(hits) if hits else 0) - 60):(min(hits) if hits else 0) + 160]))
    out.sort(key=lambda x: -x[0])
    return out[:top]

def show(q, terms=None, top=4):
    print('\n### Q:', q)
    r = search(q, terms, top)
    if not r:
        print('  (no hits)')
    for score, d, hits, snip in r:
        print('  %.0f | %s | %s | %s | pos=%s' % (score, d['site'], d['kind'], d['title'], hits[:3]))
        print('       ', snip.replace('\n', ' / ')[:200])

if __name__ == '__main__':
    mode = sys.argv[1] if len(sys.argv) > 1 else 'list'
    if mode == 'list':
        # list candidate docs per site
        from collections import Counter
        print(Counter((d['site'], d['kind']) for d in docs))
        for site in ('huaxu', 'report', 'trpg'):
            print('\n==', site)
            for d in [x for x in docs if x['site'] == site][:12]:
                print(' ', d['id'], '|', d['kind'], '|', d['title'], '|', len(d['text']))
    else:
        for q in sys.argv[2:]:
            show(q)
