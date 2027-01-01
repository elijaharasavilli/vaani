// Keeps the app itself on the device, so the counter opens without internet. No patient data is kept here.
const NAME = 'clinic-shell-13';
const FILES = ['/app', '/static/app.css', ...['app', 'core', 'preact', 'icons', 'words', 'signin', 'desk', 'doctor', 'owner', 'settings', 'slip', 'boxes', 'next', 'design', 'tv', 'say', 'line', 'join', 'rooms', 'report', 'calls', 'practice', 'branches', 'look', 'scan', 'jsqr'].map((x) => `/static/js/${x}.js`),
  ...['instrument-sans-latin-wght-normal', 'instrument-sans-latin-ext-wght-normal', 'noto-sans-tamil-tamil-wdth-normal', 'noto-sans-telugu-telugu-wdth-normal'].map((x) => `/static/fonts/${x}.woff2`), '/static/img/clinic.webp', '/static/img/icon.svg', '/static/img/mark.svg', '/static/img/logo.svg'];
self.addEventListener('install', (e) => e.waitUntil(caches.open(NAME).then((c) => c.addAll(FILES)).then(() => self.skipWaiting())));
self.addEventListener('activate', (e) => e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== NAME).map((k) => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener('fetch', (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin || !(u.pathname === '/app' || u.pathname === '/tv' || u.pathname.startsWith('/static/'))) return;
  const key = u.pathname === '/tv' ? '/app' : u.pathname; // the newest version first, the kept one only when the internet is gone
  e.respondWith(fetch(e.request).then((r) => { if (r.ok) { const c = r.clone(); caches.open(NAME).then((x) => x.put(key, c)); } return r; }).catch(async () => (await caches.match(key)) || Response.error()));
});
