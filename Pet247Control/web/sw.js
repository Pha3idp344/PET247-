// Installs the local app shell. API answers and HTML navigations always stay fresh.
const CACHE = 'pet247-shell-2026-12-29-v2';
const SHELL = ['/web/app.css', '/web/app.js', '/web/connect.js', '/web/work.js', '/web/pwa.js',
  '/web/fonts/fonts.css', '/web/fonts/Figtree.ttf', '/web/fonts/PlusJakartaSans.ttf',
  '/web/vendor/leaflet.css', '/web/vendor/leaflet.js', '/web/img/icon.png', '/web/img/logo.png'];
self.addEventListener('install', e => e.waitUntil((async () => { await (await caches.open(CACHE)).addAll(SHELL); await self.skipWaiting(); })()));
self.addEventListener('activate', e => e.waitUntil((async () => { for (const k of await caches.keys()) if (k !== CACHE) await caches.delete(k); await self.clients.claim(); })()));
self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin || url.pathname.startsWith('/api/') || e.request.mode === 'navigate' || !SHELL.includes(url.pathname)) return;     // photos and data are never stored
  e.respondWith((async () => {
    try { const r = await fetch(e.request); if (r.ok) (await caches.open(CACHE)).put(e.request, r.clone()); return r; }
    catch { return (await caches.match(e.request)) || Response.error(); }
  })());
});
