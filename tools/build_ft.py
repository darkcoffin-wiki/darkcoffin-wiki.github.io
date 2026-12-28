"""Build deterministic, station-scoped full-text shards from generated HTML only."""
import gzip
import hashlib
import html
import json
import posixpath
import re
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / 'docs'
OUT = DOCS / 'assets/ft'
GROUPS = [('huaxu', 'entry', '花絮'), ('lore', 'entry', '设定'),
          ('report', 'entry', '分析'), ('trpg', 'season', '季志'),
          ('trpg', 'session', '场次'), ('trpg', 'raw', '跑团记录')]
VOID = set('area base br col embed hr img input link meta param source track wbr'.split())
BLOCK = set('p div section article main aside h1 h2 h3 h4 h5 h6 li ul ol dl dt dd blockquote pre table tr summary details figure figcaption br hr'.split())
SKIP = set('script style nav header footer noscript svg template button select textarea'.split())


class TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.out = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get('class', '') + ' ' + attrs.get('id', '')).lower()
        blocked = (bool(self.stack and self.stack[-1][1]) or tag in SKIP or
                   any(c in classes for c in ('ez-toc', 'toc', 'crumbs', 'pn-nav',
                       'sr-only', 'screen-reader-text', 'visually-hidden', 'sess-rec-link')) or
                   'back' in classes.split())
        if not blocked and tag in BLOCK:
            self.out.append('\n')
        if not blocked and tag in ('td', 'th'):
            self.out.append(' ')
        if tag not in VOID:
            self.stack.append((tag, blocked))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                blocked = self.stack[i][1]
                del self.stack[i:]
                if not blocked and tag in BLOCK:
                    self.out.append('\n')
                break

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_data(self, data):
        if not self.stack or not self.stack[-1][1]:
            self.out.append(data)

    def text(self):
        return '\n'.join(s for line in ''.join(self.out).splitlines()
                         if (s := re.sub(r'\s+', ' ', line).strip()))


def extract(source):
    title = re.search(r'<h1\b[^>]*>(.*?)</h1>', source, re.S | re.I)
    if not title:
        title = re.search(r'<title\b[^>]*>(.*?)</title>', source, re.S | re.I)
    title = html.unescape(re.sub('<[^>]+>', '', title[1])) if title else ''
    fragment = re.search(r'<article\b[^>]*>(.*?)</article>', source, re.S | re.I)
    if not fragment:
        fragment = re.search(r'<main\b[^>]*>(.*?)</main>', source, re.S | re.I)
    parser = TextExtractor()
    parser.feed(fragment[1] if fragment else '')
    parser.close()
    return title.strip(), parser.text()


def write_if_changed(path, data):
    if path.exists() and path.read_bytes() == data:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return 1


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def build():
    started = time.perf_counter()
    # Exact links emitted by build_trpg: session -> raw reading page and its -raw twin.
    mapping = {}
    for path in sorted((DOCS / 'trpg/session').glob('*.html')):
        for href in re.findall(r'href="([^"]+)"', path.read_text(encoding='utf-8')):
            target = posixpath.normpath(posixpath.join('session', unquote(urlsplit(href).path)))
            if target.startswith('raw/') and (DOCS / 'trpg' / target).is_file():
                mapping.setdefault(target, set()).add('session/' + path.name)
                mapping.setdefault(target.replace('.html', '-raw.html'), set()).add('session/' + path.name)
    meta, written = [], 0
    for site, group, kind in GROUPS:
        search_path = DOCS / ('assets/search.json' if site == 'huaxu' else site + '/assets/search.json')
        entries = json.loads(search_path.read_text(encoding='utf-8'))['entries']
        lookup = {e['id'] + ('-' + e['slug'] if e.get('slug') else '') + '.html': e
                  for e in entries if not e.get('frag')}
        documents = []
        for path in sorted((DOCS / site / group).rglob('*.html')):
            # 跑团原始原文（逐字记录，带时间戳/原始账号名）不进入全文索引：
            # 页面本身保留可访问，但搜索与问答只用整理版原文（NN.html）。
            if site == 'trpg' and group == 'raw' and path.name.endswith('-raw.html'):
                continue
            relative = path.relative_to(DOCS / site).as_posix()
            title, body = extract(path.read_text(encoding='utf-8'))
            entry = lookup.get(relative, {})
            doc = dict(id=relative[:-5], path=relative, title=entry.get('title') or title,
                       kind=entry.get('kind') or kind, site=site, text=body,
                       tags=entry.get('tags', []),
                       belong=entry.get('sub') or entry.get('season', ''))
            if relative in mapping and len(mapping[relative]) == 1:
                doc['session'] = next(iter(mapping[relative]))
            documents.append(doc)
        compressed = gzip.compress(encode(documents), compresslevel=6, mtime=0)
        name = site + '_' + group + '.json.gz'
        written += write_if_changed(OUT / name, compressed)
        meta.append(dict(file=name, site=site, group=group, docs=len(documents),
                         chars=sum(len(d['text']) for d in documents), bytes=len(compressed),
                         sha256=hashlib.sha256(compressed).hexdigest()))
    index = dict(version=1, docs=sum(s['docs'] for s in meta),
                 chars=sum(s['chars'] for s in meta), shards=meta)
    old = json.loads((OUT / 'index.json').read_text(encoding='utf-8')) if (OUT / 'index.json').exists() else {}
    index['built'] = old.get('built') if all(old.get(k) == v for k, v in index.items()) else datetime.now(timezone.utc).isoformat(timespec='seconds')
    written += write_if_changed(OUT / 'index.json', encode(index))
    for path in OUT.glob('*.json.gz'):
        if path.name not in {s['file'] for s in meta}:
            path.unlink()
    print(json.dumps(dict(**index, written=written, seconds=round(time.perf_counter()-started, 3)), ensure_ascii=False))
    return index


if __name__ == '__main__':
    build()
