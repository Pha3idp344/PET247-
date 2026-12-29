// Fresh HTML and cloud data; cached static shell for a reliable installed app.
const CACHE = 'pet247-online-shell-2026-12-29-v2';
const SHELL = ['/app.css', '/fonts/fonts.css', '/fonts/Figtree.ttf', '/fonts/PlusJakartaSans.ttf',
  '/base.js', '/pwa.js', '/charts.js', '/app.js', '/breeds.js', '/phone.js', '/text.js', '/wired-core.js', '/wired.js', '/start.js',
  '/vendor/leaflet.css', '/vendor/leaflet.js', '/vendor/supabase.js', '/vendor/qrcode.js', '/img/icon.png', '/img/logo.png', '/manifest.webmanifest'];
self.addEventListener('install', e => e.waitUntil((async () => { await (await caches.open(CACHE)).addAll(SHELL); await self.skipWaiting(); })()));
self.addEventListener('activate', e => e.waitUntil((async () => { for (const k of await caches.keys()) if (k !== CACHE) await caches.delete(k); await self.clients.claim(); })()));
self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin || e.request.mode === 'navigate' || !SHELL.includes(url.pathname)) return;     // photos and data are never stored
  e.respondWith((async () => {
    try { const r = await fetch(e.request); if (r.ok) (await caches.open(CACHE)).put(e.request, r.clone()); return r; }
    catch { return (await caches.match(e.request)) || Response.error(); }
  })());
});
