"""Reproducible stdlib index checks; does not edit source data or publish."""
import contextlib
import gzip
import hashlib
import io
import json
from pathlib import Path
import build_ft as ft


def main():
    # Includes nested skipped blocks, entities, void elements and paragraph boundaries.
    title, body = ft.extract('<h1>A &amp; B</h1><main>fallback</main><article>'
        '<header>HEADER</header><nav><div>TOC<br>bad</div></nav>'
        '<div class="ez-toc">CONTENTS</div><script>BAD</script>'
        '<p>&lt;safe&gt; &amp; text</p><p>next<br>line</p>'
        '<p class="back">back</p><footer>FOOTER</footer></article>')
    assert title == 'A & B'
    assert body == '<safe> & text\nnext\nline', body
    before = {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in ft.OUT.iterdir()}
    with contextlib.redirect_stdout(io.StringIO()) as log:
        index = ft.build()
    assert before == {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in ft.OUT.iterdir()}, 'non-idempotent'
    counts = []
    documents = {}
    for shard in index['shards']:
        rows = json.loads(gzip.decompress((ft.OUT / shard['file']).read_bytes()))
        assert len(rows) == shard['docs']
        assert sum(len(row['text']) for row in rows) == shard['chars']
        assert (ft.OUT / shard['file']).stat().st_size == shard['bytes']
        assert hashlib.sha256((ft.OUT / shard['file']).read_bytes()).hexdigest() == shard['sha256']
        documents[shard['file']] = rows
        expected = [p for p in (ft.DOCS / shard['site'] / shard['group']).rglob('*.html')
                    if not (shard['site'] == 'trpg' and shard['group'] == 'raw' and p.name.endswith('-raw.html'))]
        assert len(rows) == len(expected)
        assert not any(row['path'].endswith('-raw.html') for row in rows), 'raw verbatim pages leaked into index'
        assert all((ft.DOCS / row['site'] / row['path']).is_file() for row in rows)
        assert all(row['path'].startswith(shard['group'] + '/') for row in rows)
        for row in rows:
            if 'session' in row:
                assert (ft.DOCS / 'trpg' / row['session']).is_file()
        counts.append((shard['file'], len(rows)))
    sessions = {d['path']: d for d in documents['trpg_session.json.gz']}
    target = sessions['session/di-yi-ji-xing-deng-zhi-mi-02.html']
    assert '顺风车' in target['text']
    raw = documents['trpg_raw.json.gz']
    assert all('session' in d for d in raw if d['path'] != 'raw/index.html')
    assert any('六根' in d['text'] and '六根' not in sessions[d['session']]['text']
               for d in raw if 'session' in d)
    assert sum(s['docs'] for s in index['shards']) == index['docs']
    assert sum(s['chars'] for s in index['shards']) == index['chars']
    for asset in ['app.js', 'style.css']:
        assert (ft.DOCS / 'assets' / asset).read_bytes() == (ft.DOCS / 'report/assets' / asset).read_bytes()
    result = dict(status='PASS', checks=['extractor', 'idempotent bytes and mtimes',
        'complete scoped inventory', 'all links exist', 'raw mapping', 'report asset copies',
        'shard sizes and hashes', 'required session text', 'raw-only content', 'total counts'],
        shards=counts, rebuild=json.loads(log.getvalue()))
    target = Path(__file__).parent / 'ft-evidence/index-checks.json'
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
