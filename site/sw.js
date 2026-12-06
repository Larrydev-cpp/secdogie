/**
 * SecDogie Offline PWA Service Worker (iOS Safari + Desktop Chromium/Firefox).
 *
 * Caches static editorial shell + local Web Worker brain so an installed iPhone
 * Home Screen web app boots and saves 30B anchors completely offline.
 * Strictly bypasses /api/* and loopback 127.0.0.1 / localhost requests (zero stale signaling).
 */
const CACHE_NAME = "secdogie-coral-v2.3.1-sdmem";
const PRECACHE_URLS = [
  "./",
  "./index.html",
  "./styles.css",
  "./app.js",
  "./liquid_glass_gl.js",
  "./sdmem-v2.js",
  "./worker-brain.js",
  "./coral-engine.js",
  "./ed25519.js",
  "./i18n.js",
  "./manifest.json",
  "./assets/genesis-manifest.json",
  "./assets/genesis-core.sdmem",
  "./assets/coral-icon.svg",
  "./assets/apple-touch-icon.png",
  "./assets/portal-cave-dark.webp",
  "./assets/portal-frame-dark.webp",
  "./assets/portal-cave-light.webp",
  "./assets/portal-frame-light.webp",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE_NAME)
      .then((cache) => cache.addAll(PRECACHE_URLS).catch(() => undefined))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))),
      )
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);

  // Never intercept /api/* signaling endpoints, loopback daemons, or cross-origin API keys/models
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/")) return;

  // Network-first for HTML, JS, and CSS so new deploys render immediately on reload while working offline
  const isCodeAsset =
    req.mode === "navigate" ||
    req.destination === "document" ||
    req.destination === "script" ||
    req.destination === "style" ||
    /\.(?:html|js|mjs|css)$/i.test(url.pathname);

  if (isCodeAsset) {
    event.respondWith(
      fetch(req)
        .then((resp) => {
          if (resp && resp.ok) {
            const copy = resp.clone();
            const key = req.mode === "navigate" || req.destination === "document" ? "./index.html" : req;
            caches.open(CACHE_NAME).then((c) => c.put(key, copy)).catch(() => {});
          }
          return resp;
        })
        .catch(() =>
          caches.match(req).then((hit) => hit || (req.mode === "navigate" ? caches.match("./index.html") : undefined)),
        ),
    );
    return;
  }

  // Stale-while-revalidate for static artwork & icons
  event.respondWith(
    caches.match(req).then((cached) => {
      const net = fetch(req)
        .then((resp) => {
          if (resp && resp.ok) {
            const copy = resp.clone();
            caches.open(CACHE_NAME).then((c) => c.put(req, copy)).catch(() => {});
          }
          return resp;
        })
        .catch(() => cached);
      return cached || net;
    }),
  );
});
