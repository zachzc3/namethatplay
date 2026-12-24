/* Name That Play service worker.
 * Pages and data come from the network first, so a new version shows up on the
 * next normal reload; the cache is only the fallback when there's no signal.
 * Icons and the manifest come from the cache first. Clips always need a connection.
 * Bump CACHE when you change this file's caching rules.
 */
const CACHE = "namethatplay-v7";
const SHELL = ["./", "./index.html", "./plays.json", "./venues.json", "./manifest.webmanifest",
               "./icons/icon-192.png", "./icons/icon-512.png", "./icons/apple-touch-icon.png"];

self.addEventListener("install", (e) => {
  // cache: "reload" skips the browser's HTTP cache, so the old page can't be copied in
  e.waitUntil(
    caches.open(CACHE)
      .then((c) => Promise.all(SHELL.map((u) =>
        fetch(new Request(u, { cache: "reload" }))
          .then((res) => { if (res.ok) return c.put(u, res); })
          .catch(() => {}))))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (e) => {
  let upgraded = false;
  const done = caches.keys()
    .then((keys) => { const old = keys.filter((k) => k !== CACHE); upgraded = old.length > 0;
                      return Promise.all(old.map((k) => caches.delete(k))); })
    .then(() => self.clients.claim());
  e.waitUntil(done);
  // coming from an older version: a tab still showing the old page reloads once onto
  // the new one. This runs after activation, since a page load waits for it to finish.
  done.then(() => {
    if (!upgraded) return;
    setTimeout(() => self.clients.matchAll({ type: "window" })
      .then((tabs) => tabs.forEach((t) => t.navigate(t.url).catch(() => {}))), 100);
  });
});

function networkFirst(req) {
  // a page load's own request can't be copied with new options, so ask by its address
  const fresh = new Request(req.url, { cache: "no-cache", credentials: "same-origin" });
  return fetch(fresh)
    .then((res) => {
      if (res.ok) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(req, copy)); }
      return res;
    })
    .catch(() => caches.match(req).then((hit) => hit || caches.match("./index.html")));
}

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return; // YouTube goes straight to the network

  const page = req.mode === "navigate" || /\.(html|json)$/.test(url.pathname) || url.pathname.endsWith("/");
  if (page) { e.respondWith(networkFirst(req)); return; }
  e.respondWith(caches.match(req).then((hit) => hit || fetch(req)));
});
