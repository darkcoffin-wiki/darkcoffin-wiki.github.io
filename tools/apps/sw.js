/* 黑柩 wiki 离线 Service Worker（v0.1）
 * 设计要点：默认「零干预」—— 不碰任何请求，直到用户在 /app/ 里点过「启用离线」。
 * 这样线上访客看到的还是原样，不会因为我们加了个 SW 就吃到旧缓存。
 */
const CONTROL = 'bc-control';
const CONTENT = 'bc-content';
const ACTIVE = '/__bc_active';

async function isActive() {
  try {
    const c = await caches.open(CONTROL);
    return !!(await c.match(ACTIVE));
  } catch (e) { return false; }
}

self.addEventListener('install', () => self.skipWaiting());

self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));

self.addEventListener('message', (e) => {
  const d = e.data || {};
  if (d.type === 'bc:enable') {
    e.waitUntil((async () => {
      const c = await caches.open(CONTROL);
      await c.put(ACTIVE, new Response('1'));
    })());
  } else if (d.type === 'bc:disable') {
    e.waitUntil((async () => {
      const c = await caches.open(CONTROL);
      await c.delete(ACTIVE);
    })());
  }
});

async function lookup(cache, pathname) {
  let hit = await cache.match(pathname, { ignoreSearch: true });
  if (hit) return hit;
  if (pathname.endsWith('/')) {
    hit = await cache.match(pathname + 'index.html', { ignoreSearch: true });
    if (hit) return hit;
  }
  // /trpg → /trpg/index.html
  hit = await cache.match(pathname + '/index.html', { ignoreSearch: true });
  return hit || null;
}

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname === '/sw.js') return;
  // 管理页在下载新文件时会带 ?bcraw=，必须绕过缓存，否则会把自己的旧副本当成新内容
  if (url.searchParams.has('bcraw')) return;

  e.respondWith((async () => {
    if (!(await isActive())) return fetch(req);
    let cache;
    try { cache = await caches.open(CONTENT); } catch (err) { return fetch(req); }
    const hit = await lookup(cache, url.pathname);
    if (hit) return hit;
    try {
      return await fetch(req);
    } catch (err) {
      const fb = await cache.match('/app/offline.html');
      return fb || new Response('离线，而且这份内容没有下载过。', {
        status: 503, headers: { 'content-type': 'text/plain; charset=utf-8' }
      });
    }
  })());
});
