// Ya no se usa: la app instalable es la página principal. Se da de baja sola.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(self.registration.unregister()));
