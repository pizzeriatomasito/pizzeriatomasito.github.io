// Club Tomasito: permite instalar la página como app. Siempre busca la versión nueva;
// si no hay internet, muestra la última que guardó.
const CACHE = "club-v1";
self.addEventListener("install", e => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", e => {
  if (e.request.mode !== "navigate") return;
  e.respondWith(fetch(e.request).then(r => {
    const c = r.clone(); caches.open(CACHE).then(k => k.put(e.request, c)); return r;
  }).catch(() => caches.match(e.request).then(r => r || caches.match("./"))));
});
