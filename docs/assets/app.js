/* 黑柩花絮 Wiki · 客户端增强（服务端渲染为主，这里只做筛选/搜索） */
(function () {
  var rel = window.SITE_REL || "";
  // 链接 = rel + e.id + (slug ? "-" + slug : "") + ".html"
  //   e.id   = 相对本站根的路径（含目录，如 entry/hx-001、session/di-…），**不含** .html
  //   e.slug = 文件名里 id 之后、连字符之后的部分：花絮站必填（→ hx-001-<slug>.html），
  //            跑团/设定/分析三站的文件名里没有这一段，故留空串
  // 早先写死 rel + list + e.id + "-" + e.slug，各站结构不一 → 跑团/设定/分析三站全是坏链。
  var q = document.getElementById("q");
  var box = document.getElementById("q-results");
  var index = null;
  var generation = 0, timer, ftPromise, shardCache = new Map(), resultCache = new Map();
  var stationRoot = new URL(rel || './', location.href);
  var station = stationRoot.pathname.split('/').filter(Boolean).pop();
  var ftRoot = new URL('../assets/ft/', stationRoot);
  function escapeHTML(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return {'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c];
    });
  }
  function pathOf(e) { return e.path || e.id + (e.slug ? '-' + e.slug : '') + '.html'; }
  function words(s) { return Array.from(new Set(s.trim().toLowerCase().split(/\s+/).filter(Boolean))); }
  function metadata(e) { return (e.title + ' ' + (e.tags || []).join(' ')).toLowerCase(); }
  function includesAll(text, terms) { return terms.every(function(t) { return text.indexOf(t) >= 0; }); }
  function snippet(text, terms) {
    var lower = text.toLowerCase();
    var positions = terms.map(function(t) { return lower.indexOf(t); }).filter(function(p) { return p >= 0; });
    var start = Math.max(0, Math.min.apply(null, positions) - 30);
    if (!Number.isFinite(start)) start = 0;
    var end = Math.min(text.length, start + 100), out = start ? '…' : '', i = start;
    while (i < end) {
      var matched = terms.filter(function(t) { return lower.slice(i, i + t.length) === t; })
        .sort(function(a,b) { return b.length-a.length; })[0];
      if (matched) { out += '<mark>' + escapeHTML(text.slice(i, i+matched.length)) + '</mark>'; i += matched.length; }
      else { out += escapeHTML(text[i]); i++; }
    }
    return out + (end < text.length ? '…' : '');
  }
  function loadFullText() {
    if (!ftPromise) ftPromise = fetch(new URL('index.json', ftRoot)).then(function(r) {
      if (!r.ok) throw new Error('index');
      return r.json();
    }).then(function(manifest) {
      return Promise.all(manifest.shards.filter(function(s) { return s.site === station; }).map(function(s) {
        if (shardCache.has(s.file)) return shardCache.get(s.file);
        var pending = fetch(new URL(s.file, ftRoot)).then(function(r) {
          if (!r.ok) throw new Error('shard');
          return r.arrayBuffer().then(function(buffer) {
            var bytes = new Uint8Array(buffer);
            // Some hosts send Content-Encoding: gzip, which fetch already decodes.
            return bytes[0] === 31 && bytes[1] === 139
              ? new Response(new Blob([buffer]).stream().pipeThrough(new DecompressionStream('gzip'))).json()
              : JSON.parse(new TextDecoder().decode(buffer));
          });
        }).catch(function(error) { shardCache.delete(s.file); throw error; });
        shardCache.set(s.file, pending);
        return pending;
      }));
    }).then(function(shards) {
      return [].concat.apply([], shards).map(function(e) { e.lower = e.text.toLowerCase(); return e; });
    }).catch(function(error) { ftPromise = null; throw error; });
    return ftPromise;
  }

  // 索引路径 = rel + 索引相对 docs/ 的路径。
  //   · 跑团/设定/分析三站：SITE_INDEX = "assets/search.json"（各站自带的索引）
  //   · 花絮站：不输出 SITE_INDEX，走下面的回退分支 —— 它的索引就是共享的
  //     docs/assets/search.json（花絮站自己产出的），所以回退值是正确目标
  // 两条分支都拼 rel，因此任意目录深度的页面都能取到。
  var idxPath = window.SITE_INDEX
    ? (rel + window.SITE_INDEX)
    : (rel + "../assets/search.json");

  function loadIndex() {
    if (!index) index = fetch(idxPath).then(function(r) {
      if (!r.ok) throw new Error('titles');
      return r.json();
    }).catch(function(error) { index = null; throw error; });
    return index;
  }

  function render(list, terms, status) {
    box.innerHTML = '<div class="q-status" role="status">共 ' + list.length + ' 条' +
      (list.length > 30 ? '，显示前 30 条' : '') + (status ? ' · ' + escapeHTML(status) : '') + '</div>' + list.slice(0, 30).map(function (e) {
      // id 与 slug 之间原本有个连字符：hx-001 + "-" + <slug>。
    // slug 为空的站（跑团/设定/分析）就没有这个连字符。
    // frag 是可选的**页内锚点**（跑团站的场次卡会把「地点/在场/剧情摘要小节」也编进索引，
    // 点结果直接跳到对应字段或小节）。
    // 所属行：优先用 e.sub；否则用 e.season + e.n（跑团站的紧凑写法）拼出来
    var belong = e.belong || e.sub || (e.season ? e.season + (e.n ? " 第" + e.n + "场" : "") : "");
    // 标签：优先 e.tags；否则退回 e.season（跑团站的条目只带季名）
    var tg = e.tags && e.tags.length ? e.tags : (e.season ? [e.season] : []);
    return '<a href="' + escapeHTML(rel + pathOf(e) + (e.frag ? '#' + encodeURIComponent(e.frag) : '')) + '">' +
        escapeHTML(e.title) + '<br><span class="muted">' + escapeHTML(e.kind) +
        escapeHTML((belong ? ' · ' + belong : '') + (tg.length ? ' · ' + tg.slice(0,5).join('、') : '')) +
        '</span>' + (e.text ? '<div class="q-snippet">正文匹配 · ' + snippet(e.text, terms) + '</div>' : '') + '</a>';
    }).join("");
    box.style.setProperty('--search-bottom', Math.max(0, q.getBoundingClientRect().bottom + 8) + 'px');
    box.hidden = false;
  }

  if (q) {
    q.addEventListener("input", function () {
      var token = ++generation, terms = words(q.value), light = [], titleFailed = false;
      clearTimeout(timer);
      if (!terms.length) { box.hidden = true; return; }
      var cacheKey = JSON.stringify(terms);
      if (resultCache.has(cacheKey)) { render(resultCache.get(cacheKey), terms, ''); return; }
      var supported = typeof DecompressionStream === 'function';
      var status = supported ? '正在加载正文…' : '浏览器不支持正文解压，仅搜索标题/标签';
      render([], terms, status);
      var ready = loadIndex().then(function(d) {
        light = (d.entries || []).filter(function(e) { return includesAll(metadata(e), terms); });
      }).catch(function() { titleFailed = true; }).then(function() {
        if (token === generation) render(light, terms, titleFailed ? '标题索引加载失败 · ' + status : status);
      });
      if (!supported) return;
      timer = setTimeout(function() {
        Promise.all([ready, loadFullText()]).then(function(values) {
          if (token !== generation) return;
          var hits = values[1].filter(function(e) { return includesAll(metadata(e) + ' ' + e.lower, terms); });
          var matchedPaths = new Set(light.map(pathOf).concat(hits.map(pathOf)));
          hits = hits.filter(function(e) { return !e.session || !matchedPaths.has(e.session); });
          hits.sort(function(a,b) {
            function score(e) {
              return terms.reduce(function(n,t) {
                var p = e.lower.indexOf(t);
                return n + (metadata(e).indexOf(t) >= 0 ? 10000 : 0) + (p >= 0 ? 100 / (1+p) : 0);
              }, 0);
            }
            return score(b)-score(a) || a.path.localeCompare(b.path);
          });
          var byPath = new Map(hits.map(function(e) { return [e.path, e]; }));
          var seen = new Set(light.map(function(e) { return pathOf(e) + '#' + (e.frag || ''); }));
          var combined = light.map(function(e) {
            var full = byPath.get(pathOf(e));
            return full && terms.some(function(t) { return full.lower.indexOf(t) >= 0; }) ? Object.assign({}, full, e) : e;
          });
          var additional = hits.filter(function(e) { return !seen.has(e.path + '#'); });
          // Leave room for body hits when many title/section-anchor matches exist.
          combined = combined.slice(0, 15).concat(additional, combined.slice(15));
          if (!titleFailed) {
            if (resultCache.size >= 20) resultCache.delete(resultCache.keys().next().value);
            resultCache.set(cacheKey, combined);
          }
          render(combined, terms, titleFailed ? '标题索引加载失败，已搜索正文' : '');
        }).catch(function() {
          if (token === generation) render(light, terms, '正文加载失败，可继续搜索标题/标签');
        });
      }, 250);
    });
    document.addEventListener("click", function (ev) {
      if (box && !box.contains(ev.target) && ev.target !== q) box.hidden = true;
    });
  }

  // 回到顶部：滚动超过一屏后淡入（href="#" 由浏览器原生处理）
  var top = document.getElementById("to-top");
  if (top) {
    var onScroll = function () {
      top.classList.toggle("show", window.scrollY > 600);
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    onScroll();
  }

  // 标签页筛选
  var filters = document.querySelectorAll(".filters button");
  Array.prototype.forEach.call(filters, function (btn) {
    btn.addEventListener("click", function () {
      var kind = btn.getAttribute("data-filter");
      var val = btn.getAttribute("data-value");
      Array.prototype.forEach.call(filters, function (b) {
        if (b.getAttribute("data-filter") === kind)
          b.setAttribute("aria-pressed", b === btn ? "true" : "false");
      });
      Array.prototype.forEach.call(document.querySelectorAll(".entry-list li"), function (li) {
        var hit = !val || li.getAttribute("data-" + kind) === val;
        li.classList.toggle("hide", !hit);
      });
    });
  });

  // 首页快速筛选（按叙事层级）
  Array.prototype.forEach.call(document.querySelectorAll("[data-quick]"), function (btn) {
    btn.addEventListener("click", function () {
      var v = btn.getAttribute("data-quick");
      Array.prototype.forEach.call(document.querySelectorAll("#all-entries li"), function (li) {
        li.classList.toggle("hide", !!v && li.getAttribute("data-layer") !== v);
      });
    });
  });
})();
