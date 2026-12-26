/* js/util.js?v=6 */
/* =========================================================================
   Shared frontend helpers (2026-12-02): ONE null-last comparator, ONE timed
   fetch, and (2026-12-22) ONE way of keeping the reader's place between a
   list and a chart. They used to be copied into each page script (seven
   comparators, eleven timed fetches with three behaviours); a page now loads
   this file first and takes what it needs from the global VivekUtil.

   Also (2026-12-22) the one place that knows a login page answered a POST to
   /api/scan or /api/close instead of the endpoint, and the link to it.

   No network (each page calls its own fetch), and nothing here touches the
   page until it is called. AbortSignal and AbortController are read at CALL
   time, so a browser without one of them degrades instead of throwing at
   load.
   ========================================================================= */
window.VivekUtil = (() => {
  "use strict";

  // CANONICAL NULL-LAST SORT (audit B17, 2026-12-02). A missing value (null,
  // undefined, NaN, "") sorts LAST in both directions; the direction is an
  // argument (1 ascending, -1 descending), never sort-then-reverse.
  const isMissingSortVal = (v) => v == null || v === "" || (typeof v === "number" && !Number.isFinite(v));
  function cmpNullLast(a, b, dir) {
    const ma = isMissingSortVal(a), mb = isMissingSortVal(b);
    if (ma || mb) return ma === mb ? 0 : ma ? 1 : -1;
    if (typeof a === "number" && typeof b === "number") return dir * (a - b);
    return dir * String(a).localeCompare(String(b), undefined, { numeric: true, sensitivity: "base" });
  }

  // The deadline a request gets when its caller names none.
  const DEFAULT_TIMEOUT_MS = 15000;

  /* A signal that aborts after `ms`, AND when the caller's own `outer` signal
   * aborts (a market switch cancelling the previous market's request). The
   * caller's signal never replaces the deadline and the deadline never
   * replaces the caller's signal: both always apply.
   *   AbortSignal.timeout alone        when there is no outer signal;
   *   AbortSignal.any([outer, timed])  where the browser has it;
   *   an AbortController + timer       everywhere else (older Safari).
   * Aborting a settled request is a no-op, so the fallback timer needs no
   * clearing. Returns undefined only where nothing can abort a fetch at all. */
  function deadlineSignal(ms, outer) {
    const t = ms > 0 ? ms : DEFAULT_TIMEOUT_MS;
    const o = outer || null;
    let timed = null;
    if (typeof AbortSignal !== "undefined" && typeof AbortSignal.timeout === "function") {
      try { timed = AbortSignal.timeout(t); } catch (_) { timed = null; }
    }
    if (timed && !o) return timed;
    if (timed && o && typeof AbortSignal.any === "function") {
      try { return AbortSignal.any([o, timed]); } catch (_) { /* fall through to the controller */ }
    }
    if (typeof AbortController !== "function") return o || undefined;
    const c = new AbortController();
    const timer = setTimeout(() => {
      let why;
      try { why = new DOMException("signal timed out", "TimeoutError"); } catch (_) { why = undefined; }
      try { c.abort(why); } catch (_) { /* already settled */ }
    }, t);
    if (timer && typeof timer.unref === "function") timer.unref();   // never holds a test runner open
    if (o) {
      if (o.aborted) c.abort(o.reason);
      else if (typeof o.addEventListener === "function") {
        o.addEventListener("abort", () => c.abort(o.reason), { once: true });
      }
    }
    return c.signal;
  }

  // A plain deadline, for a request this file does not make (a POST a page
  // builds itself).
  const timeoutSignal = (ms) => deadlineSignal(ms, null);

  // The fetch options for a request with a deadline: the caller's `opts`,
  // copied, with `signal` set to the deadline composed with any signal the
  // caller passed. A page calls its own fetch with them --
  //   fetch(url, VivekUtil.timedInit(opts, ms))
  // -- so the deadline bounds the whole request, body included, and a hung
  // connection becomes a rejection (TimeoutError / AbortError) that every
  // caller treats as any other failed load.
  function timedInit(opts, ms) {
    const o = Object.assign({}, opts || {});
    const sig = deadlineSignal(ms, o.signal);
    if (sig) o.signal = sig;
    return o;
  }

  // The same cap on a promise the caller does not own (nav.js's shared book
  // read): it rejects with a `timeout` error.
  function withTimeout(p, ms) {
    const t = ms > 0 ? ms : DEFAULT_TIMEOUT_MS;
    let id;
    const cap = new Promise((_, rej) => {
      id = setTimeout(() => { const e = new Error("timed out"); e.timeout = true; rej(e); }, t);
    });
    return Promise.race([p, cap]).finally(() => clearTimeout(id));
  }

  /* THE LOGIN ON SCAN AND THE EMERGENCY CLOSE (2026-12-22). The owner can put
   * a login (Cloudflare Access) in front of these two addresses: OPERATIONS.md,
   * "Owner steps", step 2. A POST without the login is then answered by the
   * login page, never by our endpoint, in one of two ways:
   *   - a redirect to the login's own host. A fetch that follows it is blocked
   *     by the browser and reads as "couldn't reach the service", so the three
   *     callers ask with `redirect: "manual"` and get an answer whose type is
   *     "opaqueredirect" (our endpoints never redirect);
   *   - a 401, for a request that says it is a script's, which is what
   *     `loginHeader` says (our endpoints never answer 401 either, and every
   *     answer of theirs is JSON with an `ok` of true or false, so one of
   *     those is never taken for the login).
   * The three callers ask for both. The header is Cloudflare's own advice for a
   * page like this, and a 401 reads the same in every browser; another project
   * suspected its iPhone home-screen app of calling the redirect a network
   * failure. Our endpoints do not read the header.
   * Everything else, a real network failure included, is not the login's and
   * keeps its own words. `body` is the parsed JSON answer, or {} (or null)
   * when there was none. */
  const LOGIN_PATHS = ["/api/scan", "/api/close"];
  const loginHeader = { "X-Requested-With": "XMLHttpRequest" };
  function loginAnswered(path, res, body) {
    if (!res || !LOGIN_PATHS.includes(path)) return false;
    if (res.type === "opaqueredirect") return true;
    return res.status === 401 && !(body && typeof body.ok === "boolean");
  }

  // The way to the login: the same address, OPENED. Access shows its login to
  // a browser that opens the address and then lands it on that address, which
  // answers a GET with a small page and a link back (functions/api/
  // _login_page.js). Same window on purpose: a new tab of an installed app can
  // be a different browser, with its own logins.
  const loginLink = (path) => (LOGIN_PATHS.includes(path) ? `<a class="login-link" href="${path}">Log in</a>` : "");

  /* ── from a list to a chart and back (2026-12-22) ──────────────────────────
   * Two small records in THIS TAB's sessionStorage, so a second tab keeps its
   * own:
   *   gbs:list   the rows that were on screen when a chart was opened, in
   *              their order: the chart's < and > step that list;
   *   gbs:place  where the page was left: the scroll, the row it is best
   *              remembered by, and the choices the page saves nowhere else.
   * Storage that is full or refused keeps neither, and every page then behaves
   * as it does on a first visit. A page calls keepPlace() once, before its
   * first paint; the chart calls keptList(). */
  const LIST_KEY = "gbs:list", PLACE_KEY = "gbs:place";
  const CHART_LINK = '[href^="chart.html?"], [data-href^="chart.html?"]';
  const hrefOf = (el) => el.getAttribute("href") || el.getAttribute("data-href") || "";
  const readKept = (k) => { try { return JSON.parse(sessionStorage.getItem(k) || "null"); } catch (_) { return null; } };
  function writeKept(k, v) {
    try { if (v) { sessionStorage.setItem(k, JSON.stringify(v)); return; } } catch (_) { /* full or refused */ }
    // never leave the LAST record behind: an old list would steer a new chart
    try { sessionStorage.removeItem(k); } catch (_) { /* refused */ }
  }
  // A page's name without its ending: the live host answers /chart.html with a
  // redirect to /chart, a local server keeps the .html. "" is the deck.
  const pageName = (path) => String(path || "").split("/").pop().replace(/\.html$/i, "").toLowerCase() || "index";
  const navType = () => {
    try { return (performance.getEntriesByType("navigation")[0] || {}).type || "navigate"; } catch (_) { return "navigate"; }
  };
  // The parameters of the chart whose back arrow led here, else null. A reload
  // still names that chart as the last page, so it does not count.
  function fromChart() {
    try {
      const u = new URL(document.referrer);
      return navType() === "navigate" && u.origin === location.origin && pageName(u.pathname) === "chart"
        ? u.searchParams : null;
    } catch (_) { return null; }
  }

  // The part of a chart link that names its row. What follows `src` can change
  // while the row stays (a held stop that trailed, a sort carried in `flt`).
  const stemOf = (href) => String(href).replace(/(&src=[a-z]+).*$/, "$1");
  const rowsOf = (stem, sel) => {
    const q = String(stem).replace(/["\\]/g, "\\$&");
    return [...document.querySelectorAll(`[href^="${q}"], [data-href^="${q}"]`)].filter((el) => el.closest(sel));
  };
  const shown = (el) => (typeof el.checkVisibility === "function" ? el.checkVisibility() : el.offsetParent !== null);
  // The chart links on screen in `box`, in order: one per row (a row's second
  // link to the same chart is the same row), none that a fold is hiding.
  function linksIn(box, tapped) {
    const links = [];
    let at = -1;
    for (const el of box ? box.querySelectorAll(CHART_LINK) : []) {
      if (!shown(el)) continue;
      if (hrefOf(el) !== links[links.length - 1]) links.push(hrefOf(el));
      if (el === tapped) at = links.length - 1;
    }
    return { links, at };
  }

  // How far down the page an element sits, a row's entrance slide left out
  // (getBoundingClientRect counts it, and the row then settles a few px off).
  const pageTop = (el) => { let y = 0; for (let n = el; n; n = n.offsetParent) y += n.offsetTop; return y; };

  // Can he see it: on the screen, and not under the header that stays put.
  const inSight = (el) => {
    const r = el.getBoundingClientRect();
    const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    return !!hit && el.contains(hit);
  };

  // Where the page is now: its scroll, and one row with its height on the
  // screen -- the row that was tapped, else the one in the middle. An opened
  // row is shut on the way back and its "View chart" button gone, so the row
  // goes by its first link, the name, while he can see that.
  function placeNow(tapped, sel) {
    const p = { y: Math.round(window.scrollY) };
    try {
      const top = (el) => pageTop(el) - p.y;
      let row = tapped && tapped.isConnected && top(tapped) > 0 && top(tapped) < window.innerHeight ? tapped : null;
      let n = row ? null : document.elementFromPoint(window.innerWidth / 2, window.innerHeight / 2);
      for (; n && !row && n.closest(sel) && !n.matches(sel); n = n.parentElement) {
        row = n.matches(CHART_LINK) ? n : n.querySelector(CHART_LINK);
      }
      if (row) {
        const stem = stemOf(hrefOf(row)), links = rowsOf(stem, sel);
        row = links.find(inSight) || row;
        Object.assign(p, { row: stem, nth: links.indexOf(row), top: top(row) });
      }
    } catch (_) { /* the scroll alone will do */ }
    return p;
  }

  // A long list lets the browser skip the rows off the screen
  // (content-visibility) and only guess their heights. Have it draw the ones
  // around `row` now, or the row lands a few px off, over blank neighbours,
  // and slides into place a frame later.
  function drawAround(row, sel) {
    let n = row;
    while (!n.matches(sel) && getComputedStyle(n).contentVisibility !== "auto") n = n.parentElement;
    if (n.matches(sel)) return;
    for (const next of ["previousElementSibling", "nextElementSibling"]) {
      for (let el = n, i = 0; el && i < 25; el = el[next], i++) el.style.contentVisibility = "visible";
    }
  }

  /* Put the page back at `p` and keep it there while it is still filling in.
   * A ResizeObserver runs after layout and before paint, so rows appear
   * already in place, and a strip that lands late above them moves nothing on
   * screen (Safari has no scroll anchoring of its own). The first touch, wheel,
   * key or scroll of his own hands the page over to the reader. */
  const HOLD_MAX_MS = 20000, HOLD_MS = 5000;
  const HOLD_ENDS = ["pointerdown", "touchstart", "wheel", "keydown", "pagehide"];
  let held = "";
  function holdPlace(p, sel) {
    if (typeof ResizeObserver !== "function") return;
    const root = document.documentElement;
    let row = null, landed = false, over = false, timer = 0, at = null;
    const watch = () => { if (!over) ro.observe(document.body); };
    const put = () => {
      if (p.row && !(row && row.isConnected)) {
        const rows = rowsOf(p.row, sel);
        // A button in a row that is shut now (Specs hides it, it keeps its
        // size) is no mark to go by: the name stands where the button was.
        const seen = (el) => !!el && getComputedStyle(el).visibility !== "hidden";
        row = [rows[p.nth], ...rows].find(seen) || rows[p.nth] || rows[0] || null;
        if (row) {
          // These two change the page's height, which an observer must not do
          // to what it watches (the browser reports an error): look away
          // until the next frame.
          ro.disconnect();
          requestAnimationFrame(watch);
          const fold = row.closest("details:not([open])");
          if (fold) fold.open = true;
          drawAround(row, sel);
        }
      }
      const onRow = !!row && row.offsetHeight > 0;
      // no such row (yet): the same scroll, once the page is long enough for it
      if (!onRow && root.scrollHeight - window.innerHeight < p.y) return;
      const want = onRow ? pageTop(row) - p.top : p.y;
      // Near the end of the page what belongs under the row (more rows, the
      // bottom bar) may still be missing, and no browser scrolls past the end:
      // lend the page that room until it is there.
      if (onRow && want + window.innerHeight > root.scrollHeight) root.style.minHeight = want + window.innerHeight + "px";
      if (Math.abs(want - window.scrollY) >= 1) window.scrollTo(0, want);
      at = window.scrollY;
      if (onRow && !landed) { landed = true; clearTimeout(timer); timer = setTimeout(stop, HOLD_MS); }
    };
    // A scroll of his with no touch or key in it: the scrollbar, a tap on the
    // phone's status bar. Not the browser's own nudge, which keeps him on the
    // row, nor a list that is just being redrawn.
    const moved = () => {
      if (at === null || Math.abs(window.scrollY - at) <= 40) return;
      if (row && (!row.isConnected || Math.abs(pageTop(row) - p.top - window.scrollY) <= 40)) return;
      stop();
    };
    // The room goes back only when that moves nothing: at once if the page has
    // filled in, else (a list that got shorter) when he has scrolled off it.
    const unlend = () => {
      if (window.scrollY + window.innerHeight > document.body.offsetTop + document.body.offsetHeight + 1) return;
      window.removeEventListener("scroll", unlend);
      root.style.minHeight = "";
    };
    const ro = new ResizeObserver(put);
    const own = (mode) => { try { history.scrollRestoration = mode; } catch (_) { /* old browser */ } };
    function stop() {
      held = "";
      over = true;
      ro.disconnect();
      clearTimeout(timer);
      HOLD_ENDS.forEach((n) => window.removeEventListener(n, stop, true));
      window.removeEventListener("scroll", moved);
      own("auto");
      if (root.style.minHeight) { window.addEventListener("scroll", unlend, { passive: true }); unlend(); }
    }
    held = p.row || "";
    own("manual");      // or the browser's own late guess would fight this one
    HOLD_ENDS.forEach((n) => window.addEventListener(n, stop, { capture: true, passive: true }));
    window.addEventListener("scroll", moved, { passive: true });
    timer = setTimeout(stop, HOLD_MAX_MS);
    watch();
  }

  /* One call per list page.
   *   list   selector of the box (or boxes) whose chart links are the list
   *   links  optional: that list read from the page's own data, as hrefs
   *          (undefined = read the box; null = the chart keeps its own way of
   *          stepping this page's list)
   *   view   optional: what the page wants back with the scroll
   * Returns the saved view when this load is the way back: from a chart by its
   * arrow, or by the browser's own back button; null on any other visit, which
   * opens at the top. Never throws: a page must load without it. */
  function keepPlace(o) {
    try { return startKeeping(o); } catch (_) { return null; }
  }
  function startKeeping({ list, links, view }) {
    const page = pageName(location.pathname);
    const was = readKept(PLACE_KEY);
    const back = was && was.page === page && (navType() === "back_forward" || fromChart()) ? was : null;
    let tapped = null;
    document.addEventListener("click", (e) => {
      const el = e.target && e.target.closest ? e.target.closest(CHART_LINK) : null;
      if (!el) return;
      const own = links ? links(el) : undefined;
      const got = own === undefined ? linksIn(el.closest(list), el)
        : { links: own || [], at: (own || []).indexOf(hrefOf(el)) };
      writeKept(LIST_KEY, got.at >= 0 ? got : null);
      tapped = el.closest(list) ? el : rowsOf(stemOf(hrefOf(el)), list)[0] || null;
    }, true);
    window.addEventListener("pagehide", () =>
      writeKept(PLACE_KEY, { page, ...placeNow(tapped, list), view: view ? view() : null }));
    if (back) holdPlace(back, list);
    return back ? back.view || {} : null;
  }

  /* The list this chart was opened from: {links, at}, or null when the address
   * is not on one (typed, shared, opened from a search or another strip). The
   * links carry the page they came from (`src`), so an old list cannot steer a
   * chart that was opened elsewhere. */
  const sameChart = (href) =>
    new URLSearchParams(href.slice(href.indexOf("?"))).toString() === new URLSearchParams(location.search).toString();
  function keptList() {
    const k = readKept(LIST_KEY) || {};
    const links = Array.isArray(k.links) ? k.links.filter((h) => /^chart\.html\?/.test(h)) : [];
    let at = links[k.at] && sameChart(links[k.at]) ? k.at : -1;
    // the browser's back or forward between two steps: the match nearest to
    // the last one (a name can be on the list twice)
    if (at < 0) links.forEach((h, i) => {
      if (sameChart(h) && (at < 0 || Math.abs(i - k.at) < Math.abs(at - k.at))) at = i;
    });
    return at < 0 ? null : { links, at };
  }
  // The address of row `at`, which the chart is stepping to.
  function stepList(kept, at) {
    writeKept(LIST_KEY, { links: kept.links, at });
    return kept.links[at];
  }

  // The chart on the screen is row `href` of the list he came from (`above`: the
  // rows before it, for a name that is there twice). After a few steps the way
  // back opens on THAT row, at the height he left the first one, as a phone's
  // photo list does: he goes on from the last chart he looked at.
  const LIST_PAGE = { deck: "index", ignition: "index", bestbuys: "best-buys" };   // any other `src` is its own page's name
  function chartSeen(href, above) {
    const p = readKept(PLACE_KEY), src = new URLSearchParams(location.search).get("src");
    const row = stemOf(href);
    if (!p || !p.row || p.row === row || p.page !== (LIST_PAGE[src] || src)) return;
    writeKept(PLACE_KEY, { ...p, row, nth: (above || []).filter((h) => stemOf(h) === row).length });
  }

  /* THE BOT'S RULES, SET BY SET (owner, 2026-12-25: "These terms don't make
   * sense to me. What is Hc4"). Every trade in the book carries the code of the
   * rules it was bought under ("hc4-4"). The codes belong to the files, the docs
   * and the tests; a reader gets the day those rules started, "the 24 Dec
   * rules", which needs no explaining. (Not a number: hc4-3 would be the fourth
   * set and hc4-4 the fifth.) One row a set: its code, its first day, and what
   * changed with it. This is the ONE browser copy of config VIVEK_BOT_CYCLES, in
   * its order: held to it by tests/test_js_config_mirrors.py, which also fails
   * when the live code is not the last row, so new rules cannot ship without
   * their line here. */
  const RULE_SETS = [
    ["w3-1", "2026-08-02", "It buys only when the price is close to its long-term average."],
    ["hc4-1", "2026-09-21", "It makes only the four kinds of buy that had done best on past prices."],
    ["hc4-2", "2026-11-02", "One trade per company at a time, and a few smaller checks."],
    ["hc4-3", "2026-12-22", "It dropped one of the four kinds of buy, which had failed its test."],
    ["hc4-4", "2026-12-24", "It buys a share only on a price from that same day, and never after the closing bell."]
  ];
  const MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");
  // "25 Nov" out of "2026-11-25 ...", "" out of anything that is not a day.
  const dayMonth = (iso) => {
    const m = /^\d{4}-(\d{2})-(\d{2})/.exec(String(iso || ""));
    return m && MONTHS[+m[1] - 1] ? `${+m[2]} ${MONTHS[+m[1] - 1]}` : "";
  };
  const ruleSet = (tag) => RULE_SETS.find(([t]) => t === String(tag == null ? "" : tag).trim()) || null;
  // Its first day: "2026-12-24", and as it is printed, "24 Dec". A code this
  // table does not know can only reach a tab that was open before the next
  // rules' pages were published: it has no day, and is named by itself.
  const rulesFrom = (tag) => { const s = ruleSet(tag); return s ? s[1] : null; };
  const rulesDay = (tag) => dayMonth(rulesFrom(tag)) || String(tag);
  const rulesName = (tag) => `the ${rulesDay(tag)} rules`;
  const rulesWhat = (tag) => { const s = ruleSet(tag); return s ? s[2] : ""; };

  /* Why a trade was closed, in a reader's words (25 Dec 2026): the book's own
   * exit_reason says "time" and "trail". No reason on file is a hand close; one
   * this table does not know is printed as it stands, never dropped. */
  const EXIT_WORD = { stop: "stop hit", time: "time limit", trail: "raised stop hit", target: "all targets hit", manual: "by hand" };
  const exitKey = (r) => String(r || "manual").trim().toLowerCase();
  const exitWord = (r) => EXIT_WORD[exitKey(r)] || exitKey(r);

  // An address that names a market (?m=asx) follows a switch made on the page,
  // so a reload or the way back does not undo it.
  function nameMarket(m) {
    try {
      const u = new URL(location.href);
      if (!u.searchParams.has("m")) return;
      u.searchParams.set("m", m);
      history.replaceState(history.state, "", u);
    } catch (_) { /* the page still switched */ }
  }

  return { isMissingSortVal, cmpNullLast, DEFAULT_TIMEOUT_MS, deadlineSignal, timeoutSignal, timedInit, withTimeout,
    loginHeader, loginAnswered, loginLink, keepPlace, fromChart, keptList, stepList, chartSeen, heldRow: () => held, nameMarket,
    MONTHS, dayMonth, rulesFrom, rulesDay, rulesName, rulesWhat, exitKey, exitWord };
})();
