/* Vivek 5.0 service worker (2026-07-10) — makes the installed PWA feel
   instant and survive offline, without ever serving stale market data
   when the network is up.

   Strategy:
     data/*.json           → network-first (fresh data always wins; the last
                             good copy is the offline fallback)
     /api/*                → not intercepted, never cached
     versioned assets ?v=  → cache-first (immutable: every edit bumps ?v=),
                             and kept only if the file says it is that version
     fonts / icons / vendor→ cache-first
     HTML navigations      → network-first (deploys land immediately),
                             cache fallback offline
   Bump CACHE below to force-refresh every cached asset on a breaking change. */

const CACHE = "vivek5-v16";  // v16 2026-12-25: a ?v= file is kept only when it says it is that version; the copies held until now were never checked
// v15 2026-12-06: the pre-2-Dec iOS dark palette is back and js/theme.js is gone, so no shell paints a TradingView page
// v14 2026-12-03: the TradingView Dark / Light palettes + solid grade badges, so no shell paints the old charcoal
// v13 2026-12-03: Daylight is the default theme and Graphite gets its clean-list rules, so no shell paints the old dark default
// v12 2026-12-03: the Graphite / Daylight palettes + js/theme.js on every page, so no shell paints the old near-black
// v11 2026-12-02: js/util.js (the shared comparator + timed fetch) joins every page, so start clean
// v10 2026-12-02 (audit L3): pages + other unversioned files key by path (the per-query copies v9 piled up are dropped); offline data is marked X-SW-Fallback
// v9 2026-10-14 (REFINE200 #74): data keys drop their query, /data/ is capped, old ?v= copies are evicted — start clean
// v8 2026-09-21: the MY JOURNAL side + MY NAMES page were removed — drop every shell that still cached them

// REFINE200 #74: the cache only ever grew. Every `?t=` cache-busted data read
// was stored under its own URL (one 0.3-2 MB copy per bust, never read
// again), and every ?v= bump left the previous copy of that asset behind
// until the next CACHE rename. Data now caches under its path alone (the
// offline fallback is "the last good copy of this file", whatever query
// fetched it) and at most DATA_MAX of them; a ?v= asset evicts its older
// versions when the new one lands.
const DATA_MAX = 40;

// Is this answer the file that was asked for? Every ?v= file opens with the
// address its pages use, "/* js/nav.js?v=41 */". For half a minute after a deploy
// Pages can answer a new address with the OLD file (it ignores the ?v=), and this
// cache asks once and keeps the answer. So a wrong one is passed on but never
// kept; js/telemetry.js sees it on the page, asks again and puts it right.
const asAsked = async (url, res) => {
  const want = /(?:js|css)\/[\w.-]+\?v=\d+$/.exec(url);
  if (!want) return true;
  try {
    const head = await new Response((await res.clone().blob()).slice(0, 120)).text();
    return head.startsWith(`/* ${want[0]} */`);
  } catch (_) { return false; }
};

// #63: precache the app shell on install — read index.html and pull its
// CURRENT versioned CSS/JS (so the list is always in sync with the deploy,
// never a hardcoded stale ?v=), plus the page itself. Repeat loads then paint
// the shell instantly from cache; a cold offline launch has something to show.
self.addEventListener("install", (e) => {
  e.waitUntil((async () => {
    try {
      const c = await caches.open(CACHE);
      // UX-20 #19: the offline fallback page rides in the shell precache —
      // fully self-contained, so it renders even with nothing else cached.
      try {
        const off = await fetch("offline.html", { cache: "no-cache" });
        if (off && off.ok) await c.put("offline.html", off);
      } catch (_) { /* fills in on a later install */ }
      const html = await fetch("index.html", { cache: "no-cache" });
      if (html && html.ok) {
        await c.put("index.html", html.clone());
        const text = await html.text();
        const urls = [...text.matchAll(/(?:href|src)="([^"]+\.(?:css|js)\?v=\d+)"/g)].map((m) => m[1]);
        await Promise.all([...new Set(urls)].map((u) =>
          fetch(u).then(async (r) => (r && r.ok && await asAsked(u, r) ? c.put(u, r) : null)).catch(() => {})));
      }
    } catch (_) { /* offline at install / quota — fine, runtime caching still fills in */ }
    self.skipWaiting();
  })());
});

self.addEventListener("activate", (e) => {
  e.waitUntil((async () => {
    for (const key of await caches.keys()) {
      if (key !== CACHE) await caches.delete(key);
    }
    await self.clients.claim();
  })());
});

// The cache key for a request: everything by PATH (no query) except a ?v=
// asset, whose query IS its version (REFINE200 #74 did this for /data/).
// Audit L3 (2026-12-02): HTML navigations were keyed by their full URL, so
// every chart.html?m=…&s=SYM… opened left its own copy that nothing trimmed
// until a CACHE rename. The page is the same file whatever the query (the
// query is read by the page's script), so one copy per path is the right
// offline fallback and the count is bounded by the number of pages.
const keyOf = (req) => {
  const u = new URL(req.url);
  return u.search.includes("v=") ? req : u.origin + u.pathname;
};

// Trim after a put: keep the newest DATA_MAX /data/ entries (Cache keys come
// back in insertion order and a put re-inserts, so the oldest write goes
// first), and drop every other copy of a ?v= asset's path.
const trim = async (c, url) => {
  const keys = await c.keys();
  if (url.pathname.startsWith("/data/")) {
    const data = keys.filter((k) => new URL(k.url).pathname.startsWith("/data/"));
    await Promise.all(data.slice(0, Math.max(0, data.length - DATA_MAX)).map((k) => c.delete(k)));
  } else if (url.search.includes("v=")) {
    await Promise.all(keys.filter((k) => {
      const ku = new URL(k.url);
      return ku.pathname === url.pathname && ku.search !== url.search;
    }).map((k) => c.delete(k)));
  }
};

const put = async (req, res) => {
  try {
    const c = await caches.open(CACHE);
    await c.put(keyOf(req), res.clone());
    await trim(c, new URL(req.url));
  } catch (_) { /* quota/opaque — skip */ }
  return res;
};

// Audit B21 (2026-12-02): a /data/ answer served from the cache because the
// network THREW is the last good copy, not a refresh. It goes back with an
// `X-SW-Fallback: 1` header so the deck can say "update failed — showing
// cached" instead of re-stamping it as fresh. Opaque/odd entries go back
// unmarked rather than not at all.
const markFallback = async (hit) => {
  try {
    const h = new Headers(hit.headers);
    h.set("X-SW-Fallback", "1");
    return new Response(await hit.blob(), { status: hit.status, statusText: hit.statusText, headers: h });
  } catch (_) {
    return hit;
  }
};

const networkFirst = async (req, mark) => {
  try {
    const res = await fetch(req);
    return res.ok ? put(req, res) : res;
  } catch (_) {
    const hit = await caches.match(keyOf(req));
    if (hit) return mark ? markFallback(hit) : hit;
    throw _;
  }
};

// "reload" is telemetry.js asking past every cache, this one included.
const cacheFirst = async (req) => {
  const hit = req.cache !== "reload" && await caches.match(keyOf(req));
  if (hit) return hit;
  const res = await fetch(req);
  if (!res.ok) return res;
  if (await asAsked(req.url, res)) return put(req, res);
  // The wrong file. It may be the browser's own year-long copy, so a script or
  // stylesheet a page is loading gets one try past that. Not telemetry.js's look
  // (a fetch has no destination): it asks what this page was given.
  const again = req.destination ? await fetch(req.url, { cache: "reload" }).catch(() => res) : res;
  return again.ok && await asAsked(req.url, again) ? put(req, again) : res;
};

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;   // fonts CDN etc: browser default

  if (url.pathname.startsWith("/api/")) return;      // never cache API calls

  if (url.pathname.startsWith("/data/")) {
    e.respondWith(networkFirst(req, true));
    return;
  }
  if (req.mode === "navigate") {
    // network → cached copy of the SAME page → offline.html (UX-20 #19), so
    // an offline navigation to a never-visited page lands on a branded
    // explanation instead of the browser dinosaur.
    e.respondWith(networkFirst(req).catch(async () => {
      const off = await caches.match("offline.html");
      if (off) return off;
      throw new Error("offline");
    }));
    return;
  }
  if (url.search.includes("v=") ||
      /\/(icons|vendor)\//.test(url.pathname) ||
      /\.(png|svg|woff2?)$/.test(url.pathname)) {
    e.respondWith(cacheFirst(req));
    return;
  }
  // everything else: network-first keeps behaviour predictable
  e.respondWith(networkFirst(req));
});
