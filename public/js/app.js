/* js/app.js?v=180 */
/* =========================================================================
   Vivek 5.0 — frontend logic
   Renders the deck (filter pills, the bot strip) and the
   dense results table from data/<market>_vivek.json. Handles the market
   toggle, grade sub-tabs, filters and sorting.
   ========================================================================= */
(() => {
  "use strict";

  // Every data fetch goes through fetchT (2026-07-29, Phase B): a hung
  // connection becomes a rejection and takes the same retry path as any
  // failure, instead of stranding the deck on the skeleton.
  // 2026-12-02 audit pass: the deck's own helper now, not PM.fetchTimeout —
  // that one had no fallback where AbortSignal.timeout is missing (older
  // Safari: no timeout at all) and dropped a caller's own `signal` (the
  // market-switch abort below needs both). AbortSignal.timeout when there is
  // no caller signal; otherwise one AbortController aborted by EITHER the
  // timer or the caller. The timeout bounds the whole request, body included.
  const FETCH_TIMEOUT_MS = 15000;
  const fetchT = (url, opts, ms) => fetch(url, VivekUtil.timedInit(opts, ms || FETCH_TIMEOUT_MS));

  // ---- constants -----------------------------------------------------------
  const CACHE_PREFIX   = "gbs:cache:";
  const CACHE_TTL_MS   = 5 * 60 * 1000;   // 5 min localStorage cache
  const PREFS_KEY      = "gbs:prefs";
  const AUTO_REFRESH_S = 5 * 60;           // auto-refresh interval in seconds
  const DEBUG_KEY      = "gbs:debug";

  const COLOR = { green: "#2fd07f", blue: "#4d9fff", red: "#ff5b5b" };
  const EMA_COLOR = {
    8: "#ff5c8a", 13: "#ff9f43", 21: "#ffd23f", 34: "#2fd07f",
    55: "#2fd0c4", 89: "#4d9fff", 144: "#a78bfa",
  };
  const SMA_COLOR = { 9: "#e5e9f0", 26: "#ffd23f", 43: "#a78bfa", 200: "#ff5b5b" };
  const GRADE_VAR = { "A+": "var(--grade-aplus)", "A": "var(--grade-a)", "B+": "var(--grade-b)", "B": "var(--grade-b)", "WATCH": "var(--grade-c)", "C": "var(--grade-c)" };
  const GRADE_RANK = { "A+": 0, "A": 1, "B+": 2, "B": 2, "WATCH": 3, "C": 3 };

  // ---- evidence that this browser has used the app before -----------------
  // The first-visit tour used to be gated on ONE key, `gbs:onboarded`, which is
  // the most fragile state on the page: a failed setItem (quota, private mode)
  // is swallowed by design, and any browser that clears script storage takes it
  // with everything else. Lose it and a person who has plainly used this app for
  // weeks gets walled by a welcome tour on every single visit.
  //
  // So the gate now also asks a second question — has this browser done anything
  // only a user can do? Every key below requires a deliberate act (save a view,
  // change a control, use the size calculator, turn on alerts). `gbs:visit:<market>` is
  // DELIBERATELY ABSENT and must stay absent: it is written from the FIRST
  // payload of the FIRST session, so counting it would suppress the tour for
  // exactly the people it exists for.
  //
  // READ ONCE, HERE, AT BOOT — and the position in the file is the whole safety
  // argument, not tidiness. This runs before loadPrefs(), before
  // consumeViewApply(), before the `?m=` deep link calls savePrefs(), and long
  // before any payload can land, so nothing THIS session writes can be mistaken
  // for evidence of a previous one.
  const PRIOR_USE_KEYS = [
    "gbs:prefs",            // changed market / tab / sort
    "gbs:presets",          // saved a view
    "gbs:density",          // toggled row density
    "gbs:mysize-acct",      // used the size calculator
    "gbs:notify",           // turned on alerts
    "gbs:alerts-seen",      // read the alerts page
    "gbs:a2hs",             // answered the add-to-home prompt
    "gbs:reco:notes",       // wrote a note on a recommendation
  ];
  const USED_BEFORE = (() => {
    try { return PRIOR_USE_KEYS.some((k) => localStorage.getItem(k) != null); }
    catch (_) { return false; }
  })();

  // ---- persistent preferences (survive page refresh) ----------------------
  function loadPrefs() {
    try {
      const p = JSON.parse(localStorage.getItem(PREFS_KEY) || "{}") || {};
      // Audit B16 (2026-12-02): every saved value is checked against the set
      // the app itself writes — a corrupt "us" market fetched a 404 file and a
      // junk tab/sort rendered an empty deck. Junk falls back to the default.
      if (isMarket(p.market)) state.market = p.market;
      // Deliberately DO NOT restore p.mode: VIVEK 5.0 is the only scanner now,
      // and a stale mode persisted from an older build (e.g. "pullback") would
      // silently disable every VIVEK filter (all gated on mode === "vivek") —
      // the bug where Longs/Shorts + High conviction toggled but didn't filter.
      state.mode = "vivek";
      if (isTab(p.tab))       state.tab     = p.tab;
      if (isSort(p.sort))     state.sort    = p.sort;
      if (isSortDir(p.sortDir)) state.sortDir = p.sortDir;
      state.dimFunds = p.dimFunds !== false;   // v2 #47: dim FUND/REIT rows, default ON
      // UI100 #27 (2026-10-20): no saved side = LONGS (the book is long-only);
      // a saved choice wins, "all" being both sides. Display default only.
      state.vkDir = p.dir === "all" ? null : normDir(p.dir) || "LONG";
    } catch (_) {}
  }
  function savePrefs() {
    try {
      localStorage.setItem(PREFS_KEY, JSON.stringify({
        market: state.market, mode: state.mode,
        tab: state.tab, sort: state.sort, sortDir: state.sortDir,
        dimFunds: state.dimFunds !== false, dir: state.vkDir || "all",
      }));
    } catch (_) {}
  }

  // ---- localStorage scan cache with TTL -----------------------------------
  // #97: the SWR scan cache now lives in js/cache.js (window.GBSCache) so it can
  // be unit-tested with a mocked localStorage + clock (test/cache.test.js).
  // Thin aliases keep every call site unchanged; the behaviour is identical
  // (5-min TTL full cache, expired-payload stale paint, slim head cache under
  // the 500KB per-entry cap that keeps a scan payload from crowding out the
  // origin's other localStorage keys). The fallback keeps the dashboard working
  // (just uncached) if cache.js somehow fails to load.
  const _cache = (typeof window !== "undefined" && window.GBSCache) || {
    set() {}, get() { return null; }, getStale() { return null; },
    setHead() {}, getHead() { return null; }, ageMs() { return Infinity; },
  };
  const cacheSet      = (k, d) => _cache.set(k, d);
  const cacheGet      = (k)    => _cache.get(k);
  const cacheGetStale = (k)    => _cache.getStale(k);
  const cacheSetHead  = (k, d) => _cache.setHead(k, d);
  const cacheGetHead  = (k)    => _cache.getHead(k);
  const cacheAgeMs    = (k)    => (_cache.ageMs ? _cache.ageMs(k) : Infinity);

  // The two staleness rules this file used to spell out inline, written as
  // values so they can be evaluated and tested for real (test/staleview.test.js)
  // rather than pinned by grepping the source for a comparison.
  //
  // #78 — is a cached payload still current? `at` is when it was FETCHED, and a
  // missing `at` means "no idea", which must read as stale, never as fresh.
  const cacheIsFresh = (at, now, ttl) => at != null && isFinite(at) && (now - at) < ttl;
  // #79 — may a background poller paint and announce? Only the newest poller,
  // and only while the market/mode it was launched against is still on screen.
  const pollMayApply = (token, current, key, liveKey) => token === current && key === liveKey;

  // WEEKEND-AWARE STALENESS (Lane A, 2026-08-16). The old rule was pure wall
  // clock: the freshness box warned at ">= 2 days" and every row chip reddened
  // at ">24h". On an equity market that fires EVERY Saturday and Sunday over a
  // perfectly good Friday close — the alarm was wrong two days in seven, which
  // is how an alarm stops being read. Staleness is measured in MARKET WEEKDAYS
  // now: a Friday scan read on Sunday is 0 weekdays old and reads fresh, and
  // the box says "market closed (weekend)" so the freshness is EXPLAINED
  // rather than merely asserted.
  //
  // Crypto deliberately keeps the pure wall clock. It trades 24/7, so counting
  // its staleness in weekdays would hide a real two-day outage behind a
  // weekend — the exact failure this must not introduce. A market with no
  // entry in WEEKEND_TZ gets the wall clock, so a market added without a
  // calendar is treated as always-open (noisier, never quieter).
  const WEEKEND_TZ = { asx: "Australia/Sydney", nasdaq: "America/New_York" };
  const isWeekendIn = (when, tz) => {
    try {
      const w = new Intl.DateTimeFormat("en-US", { timeZone: tz, weekday: "short" })
        .format(new Date(when));
      return w === "Sat" || w === "Sun";
    } catch (_) { return false; }          // unusable zone: never claim a weekend
  };
  // Whole market weekdays that OPENED between two instants, in the market's own
  // calendar. Fri 16:00 -> Sun 09:00 = 0. Fri -> Mon = 1. Fri -> Tue = 2.
  const weekdaysBetween = (from, to, tz) => {
    const dayKey = (d) => {
      try {
        return new Intl.DateTimeFormat("en-CA", { timeZone: tz, year: "numeric",
          month: "2-digit", day: "2-digit" }).format(new Date(d));
      } catch (_) { return null; }
    };
    const a = new Date(from).getTime(), b = new Date(to).getTime();
    if (!isFinite(a) || !isFinite(b) || b <= a) return 0;
    const end = dayKey(b);
    if (end == null) return 0;
    let n = 0;
    // Capped at 400 iterations so a wild clock cannot spin the render thread.
    for (let i = 1; i <= 400; i++) {
      const probe = a + i * 86400000;
      const k = dayKey(probe);
      if (k == null || k > end) break;
      if (!isWeekendIn(probe, tz)) n++;
      if (k === end) break;
    }
    return n;
  };
  // The single staleness verdict both the freshness box and the row chips read,
  // so the two surfaces can never disagree about the same scan. Callers pick
  // their own threshold off `weekdays` (chips at 1, the box at 2).
  const scanStaleness = (generatedAt, market, now) => {
    const t = new Date(generatedAt).getTime();
    const nowMs = now == null ? Date.now() : now;
    if (!generatedAt || !isFinite(t)) {
      return { hours: null, weekdays: 99, weekendNote: false };   // unknown reads as stale
    }
    const hours = Math.max(0, (nowMs - t) / 3600000);
    const tz = WEEKEND_TZ[market];
    if (!tz) return { hours, weekdays: Math.floor(hours / 24), weekendNote: false };
    return { hours, weekdays: weekdaysBetween(t, nowMs, tz),
             weekendNote: isWeekendIn(nowMs, tz) && weekdaysBetween(t, nowMs, tz) === 0 };
  };

  // SESSION + 2h (2026-09-23). The weekday rule above answers "has a whole
  // trading day gone by?" -- it cannot see a scan that stopped at 11:00 on a
  // Wednesday, because nothing reads stale until Thursday. This is the
  // intraday half: once a session has been open 2h there should be a scan
  // from inside it, and once it has been closed 2h there should be one from
  // after the close. Normal operation clears both with an hour to spare
  // (first scan ~1h07 after the open, last one ~7-30 min after the close).
  // Mirrors scanner/config.py VIVEK_JOURNAL_SESSION + VIVEK_DECK_SESSION_GRACE_H,
  // held in step by tests/test_deck_session_stale.py; the zones are WEEKEND_TZ.
  // Crypto has no session and keeps the wall-clock rule. Exchange holidays are
  // not modelled: on one, "no scan since the open" is still literally true.
  const SESSION_STALE = {"grace_h": 2, "asx": [10, 0, 16, 0], "nasdaq": [9, 30, 16, 0]};
  // The instant a market-local wall time falls on. Two passes absorb a DST
  // change between the guess and the answer; null on an unusable zone.
  const zonedInstant = (y, mo, d, h, mi, tz) => {
    try {
      const fmt = new Intl.DateTimeFormat("en-US", { timeZone: tz, hourCycle: "h23",
        year: "numeric", month: "2-digit", day: "2-digit",
        hour: "2-digit", minute: "2-digit", second: "2-digit" });
      const offsetAt = (ms) => {
        const p = {};
        for (const part of fmt.formatToParts(new Date(ms))) p[part.type] = part.value;
        return Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour, +p.minute, +p.second) - ms;
      };
      const guess = Date.UTC(y, mo - 1, d, h, mi);
      return guess - offsetAt(guess - offsetAt(guess));
    } catch (_) { return null; }
  };
  // { stale, ref, edge }: `ref` is the open or close the payload should be at
  // or after, `edge` says which. An unreadable generated_at is stale.
  const sessionStaleness = (generatedAt, market, now) => {
    const none = { stale: false, ref: null, edge: null };
    const sess = SESSION_STALE[market], tz = WEEKEND_TZ[market];
    if (!Array.isArray(sess) || !tz) return none;
    const nowMs = now == null ? Date.now() : now;
    let ymd;
    try {
      ymd = new Intl.DateTimeFormat("en-CA", { timeZone: tz, year: "numeric",
        month: "2-digit", day: "2-digit" }).format(new Date(nowMs)).split("-").map(Number);
    } catch (_) { return none; }
    const t = new Date(generatedAt).getTime();
    const grace = SESSION_STALE.grace_h * 3600000;
    for (let back = 0; back < 8; back++) {
      const day = new Date(Date.UTC(ymd[0], ymd[1] - 1, ymd[2] - back));
      if (day.getUTCDay() === 0 || day.getUTCDay() === 6) continue;
      const [Y, M, D] = [day.getUTCFullYear(), day.getUTCMonth() + 1, day.getUTCDate()];
      const close = zonedInstant(Y, M, D, sess[2], sess[3], tz);
      const open = zonedInstant(Y, M, D, sess[0], sess[1], tz);
      if (close == null || open == null) return none;
      // Newest deadline first: this close, this open, then the day before.
      for (const [ref, edge] of [[close, "close"], [open, "open"]]) {
        if (ref + grace <= nowMs) return { stale: !isFinite(t) || t < ref, ref, edge };
      }
    }
    return none;
  };
  // The row chips' one verdict: a whole weekday missed, or the session rule.
  const rowScanStale = (generatedAt, market, now) =>
    scanStaleness(generatedAt, market, now).weekdays >= 1 ||
    sessionStaleness(generatedAt, market, now).stale;

  // ---- debug mode ---------------------------------------------------------
  // Audit B10 (2026-12-02): with site data blocked, merely READING
  // window.localStorage throws SecurityError — unguarded here it killed the
  // whole IIFE at boot and stranded the deck on the skeleton.
  const isDebug = () => {
    if (new URLSearchParams(location.search).has("debug")) return true;
    try { return localStorage.getItem(DEBUG_KEY) === "1"; } catch (_) { return false; }
  };
  function toggleDebug() {
    const next = isDebug() ? null : "1";
    try { if (next) localStorage.setItem(DEBUG_KEY, "1"); else localStorage.removeItem(DEBUG_KEY); } catch (_) {}
    document.body.classList.toggle("debug-mode", Boolean(next));
    if (state.data) renderRows();
  }
  if (isDebug()) document.body.classList.add("debug-mode");

  // ---- measurement mode (?lite=1) -----------------------------------------
  // Lighthouse / perf-budget tooling loads the page with ?lite=1 so the trace
  // measures a DETERMINISTIC initial load: the idle cross-market prefetch, the
  // auto-refresh timer and the background polls are all deferred work
  // that otherwise land inside the trace at random and swing total-byte-weight
  // (~1.6MB when the prefetch fires) and CLS (the old countdown's text
  // reflow) run-to-run. Suppressing them makes the budget a stable tripwire, not a dice roll.
  // Real users never pass ?lite — this only gates what the measurement sees,
  // and an egregious regression (huge bundle, runaway payload) still shows up
  // in the initial load regardless.
  const MEASURE = new URLSearchParams(location.search).has("lite");

  // ---- auto-refresh -------------------------------------------------------
  // UI100 #5 (2026-10-20): the "4:59" countdown left the header, and with it
  // the 1 Hz tick that only existed to paint it. The re-read still runs every
  // AUTO_REFRESH_S; the clock tooltip names the next one (_refreshAt).
  let _refreshTimer = null;
  let _refreshAt = 0;
  // Audit L1 (2026-12-02): a HIDDEN tab no longer re-reads the scan every
  // five minutes (the other three intervals already skipped); the missed tick
  // runs the moment the tab is shown again (the visibilitychange listener
  // below). The storage eviction is guarded: with site data blocked
  // removeItem threw BEFORE load(true), so the deck never auto-refreshed.
  function refreshTick() {
    _refreshAt = Date.now() + AUTO_REFRESH_S * 1000;
    globalThis.VivekRefreshAt = _refreshAt;   // js/clocks.js names it in the clock tooltip
    const key = `${state.market}:${state.mode}`;
    delete state.cache[key];
    delete state.cacheAt[key];
    try { localStorage.removeItem(CACHE_PREFIX + key); } catch (_) {}
    load(true);
  }
  function startAutoRefresh() {
    if (_refreshTimer) clearInterval(_refreshTimer);
    _refreshAt = Date.now() + AUTO_REFRESH_S * 1000;
    globalThis.VivekRefreshAt = _refreshAt;   // js/clocks.js names it in the clock tooltip
    _refreshTimer = setInterval(() => {
      // Hidden: caught up on return (below). Early: a catch-up already ran
      // this cycle, so this tick would be a second full read seconds later.
      if (document.hidden || Date.now() < _refreshAt - 1000) return;
      refreshTick();
    }, AUTO_REFRESH_S * 1000);
  }
  // The catch-up restarts the timer, so the interval's phase (and the clock
  // tooltip's "next re-read") line up with the read it just ran.
  function catchUpRefresh() {
    if (!document.hidden && _refreshTimer && Date.now() >= _refreshAt) { refreshTick(); startAutoRefresh(); }
  }
  document.addEventListener("visibilitychange", catchUpRefresh);

  const state = {
    market: "asx",
    mode: "vivek",      // VIVEK (5.0) is the only scanner now
    tab: "aplus",       // aplus | a | watch — the CHOSEN tab (saved); tabNow() is the one shown
    tabExplicit: false, // the tab was picked in this visit to the market (a tap, ?tab=, a saved view)
    sort: "score",      // score | odds | price | rr | mcap | az | sector
    sortDir: null,      // "asc" | "desc"; null = the sort's natural default
    data: null,
    dataKey: null,      // "<market>:<mode>" the on-screen data belongs to
    detail: { gen: "", rows: null, promise: null }, // v5 split: lazy heavy rows
                        // keyed by "<market>|<generated_at>" — a new payload
                        // or a market switch invalidates by key mismatch
    staleView: false,   // true = SWR paint awaiting fresh · "failed" = refresh failed
    cache: {},
    cacheAt: {},        // "<market>:<mode>" -> ms the payload was FETCHED (#78)
    cur: "$",
    caps: {},           // "<market>:<symbol>" -> raw market cap (float) — sidecar fallback
    capTs: {},          // "<market>:<symbol>" -> the sidecar cap's ts (age tooltip)
    vkEntry: new Set(), // VIVEK entry-type filter; empty = All
    vkRecent: false,    // VIVEK "triggered recently" filter toggle
    vkHighConv: false,  // VIVEK "high conviction" filter (A/A+ in a backtest-edge cell — see convictionCells)
    vkDir: "LONG",      // direction filter: null = both · "LONG" (default, UI100 #27) · "SHORT"
    vkConfl: false,     // deck pill (Wave 3): only rows with 2+ lens alignment
    vkAtLevel: false,   // deck pill (Wave 3): only rows sitting ON a 200-SMA now
    vkSector: null,     // sector asked for ("GOLD"), null = every one. Read it through sectorOn(). Not saved in gbs:prefs
    cellRec: null,      // {tag, cells} the live cycle's rules record per cell (owner item 10)
  };

  // The "<market>:<mode>" the deck is SHOWING (its buttons), which the
  // on-screen payload must match before anything paints from it (R7).
  const viewKey = () => `${state.market}:${state.mode}`;
  // A list row's chart. `src=deck` says the chart was opened from THIS list, so
  // its < and > step it; a search result or a chip opens the same chart without
  // it (js/util.js keptList).
  const deckHref = (sym) => `chart.html?m=${state.market}&s=${encodeURIComponent(sym)}&mode=${state.mode}&src=deck`;

  // Sort direction. Each sort has a natural default (numeric -> descending,
  // alphabetical -> ascending). The #sort-cycle label moves to the next sort
  // (resetting to its default); the separate #sort-dir arrow flips the
  // direction and shows it.
  const SORT_DEFAULT_DIR = { score: "desc", odds: "desc", price: "desc", rr: "desc", mcap: "desc", az: "asc", sector: "asc" };
  const defaultDir = (sort) => SORT_DEFAULT_DIR[sort] || "desc";
  const sortDirOf  = () => state.sortDir || defaultDir(state.sort);
  // Compact cycling sort (backlog #2): one control instead of five buttons.
  // The label advances through the cycle; the arrow flips direction.
  const SORT_CYCLE = ["score", "odds", "price", "rr", "mcap", "az", "sector"];
  // B16: the values the app itself writes — anything else read back from
  // storage or a link is junk and falls back to the default.
  const VALID_MARKETS = ["asx", "nasdaq", "crypto"];
  const VALID_TABS = ["aplus", "a", "watch"];
  const VALID_ENTRY = ["reclaim", "retest", "break"];
  const isMarket = (m) => typeof m === "string" && VALID_MARKETS.includes(m);
  const isTab = (t) => typeof t === "string" && VALID_TABS.includes(t);
  const isSort = (s) => typeof s === "string" && SORT_CYCLE.includes(s);
  const isSortDir = (d) => d === "asc" || d === "desc";
  // null = both sides ("all", absent or junk); "LONG" / "SHORT" otherwise.
  const normDir = (d) => {
    const u = typeof d === "string" ? d.trim().toUpperCase() : "";
    return u === "LONG" || u === "SHORT" ? u : null;
  };
  // The grade tabs, best first, and the grades each one lists: ONE table for
  // the list (buildList) and the empty-tab fallback (tabView).
  const TAB_GRADES = { aplus: ["A+"], a: ["A"], watch: ["B", "C", "B+", "WATCH"] };
  const TAB_NAME = { aplus: "A+", a: "A", watch: "WATCH" };
  // Which grade tab the deck SHOWS (finding #92, 2026-12-22). The saved tab
  // (A+ unless another was chosen) can hold no row for the side on screen: on
  // a quiet crypto scan the deck opened on "No setups match these filters"
  // with two longs sitting one tab along. A tab that was not picked in this
  // visit and has no row for the side gives way to the first tab that has
  // one, best grade first — for the payload on screen only. `chosen` (the
  // saved preference) is never written: savePrefs() still stores state.tab.
  // A tab that WAS picked here (`explicit`: a tap, ?tab=, a saved view) is
  // shown even when empty, so a tab can always be looked at.
  // Pure: rows + side in, {shown, auto, skipped, counts, side, total} out.
  // `counts` are the rows the list would hold (funds included — they are
  // listed, dimmed), not the tradeable-only numbers on the tab buttons.
  // `only`: the sector on screen, as a test of a row; the counts are its rows.
  const tabView = (chosen, explicit, rows, dir, only) => {
    const all = (Array.isArray(rows) ? rows : []).filter(Boolean);
    const side = dir ? all.filter((r) => r.dir === dir) : all;
    const order = Object.keys(TAB_GRADES), asked = only ? side.filter(only) : side;
    const counts = {};
    for (const t of order) counts[t] = asked.filter((r) => TAB_GRADES[t].includes(r.grade)).length;
    const first = order.find((t) => counts[t] > 0);
    const auto = !explicit && order.includes(chosen) && !counts[chosen] && !!first;
    const shown = auto ? first : chosen;
    // the empty tabs passed over: the chosen one, then any better grade
    const skipped = auto ? [chosen].concat(order.slice(0, order.indexOf(shown)).filter((t) => t !== chosen)) : [];
    return { shown, auto, skipped, counts, side: side.length, total: all.length };
  };
  // The one muted line that says a different tab is showing, and why.
  const tabNote = (tv, dir, sector) => {
    if (!tv || !tv.auto) return "";
    const what = (dir === "LONG" ? "longs" : dir === "SHORT" ? "shorts" : "setups") + (sector ? ` in ${sector}` : "");
    return `No ${tv.skipped.map((t) => TAB_NAME[t]).join(" or ")} ${what} on this scan, so this is the ${TAB_NAME[tv.shown]} tab.`;
  };
  // tabView for what is on screen. A head-cache paint that holds only the
  // FIRST rows of the last payload is too little to call a tab empty
  // (`partial`): it lists the chosen tab, as it always did, until the full
  // payload lands. A head that holds every row is the whole payload.
  function tabNow() {
    const d = state.data;
    const partial = !!d && !!d._head && !(Array.isArray(d.results) && d._full_count <= d.results.length);
    const sec = state.vkSector && sectorOn();
    const tv = tabView(state._stay || state.tab, state.tabExplicit || !!state._stay || !d || partial, d && d.results, state.vkDir, sec ? (r) => sectorWord(r) === sec : null);
    tv.partial = partial;
    return tv;
  }
  // The highlighted grade tab is the one whose rows are LISTED.
  function paintTabs(tab) {
    document.querySelectorAll("#tabs .seg-btn").forEach((b) => {
      const on = b.dataset.tab === tab;
      b.classList.toggle("is-active", on);
      b.setAttribute("aria-pressed", on ? "true" : "false");
    });
  }
  const SORT_LABEL = { score: "SCORE", odds: "ODDS", price: "PRICE", rr: "R:R", mcap: "M.C", az: "A-Z", sector: "SECTOR" };
  function updateSortButtons() {
    const label = document.getElementById("sort-cycle");
    const dir = document.getElementById("sort-dir");
    if (label) label.textContent = SORT_LABEL[state.sort] || String(state.sort).toUpperCase();
    if (dir) dir.textContent = sortDirOf() === "asc" ? "\u2191" : "\u2193";
  }
  // (syncWatchToggle removed 2026-09-21 with the stars.)
  // FUNDS DIMMED chip (v2 #47, relabelled 2026-07-29): active = FUND/REIT rows dimmed.
  function syncFundDim() {
    const b = document.getElementById("fund-dim");
    if (!b) return;
    // Lane A 2026-08-16: the deck's ⊘ products chip is this control now, so the
    // duplicate toolbar chip retires. HIDDEN here as well as removed from
    // index.html in the same train, so a cached older page still finds the node
    // its listener is bound to instead of throwing.
    b.hidden = true;
    const on = state.dimFunds !== false;
    b.classList.toggle("is-active", on);
    b.setAttribute("aria-pressed", on ? "true" : "false");
  }

  loadPrefs();
  consumeViewApply();   // UX-20 #2: one-shot preset/URL view application
  // Deep link (backlog #16): ?m=asx|nasdaq|crypto opens the dashboard already
  // switched to that market (e.g. a shared link). Overrides
  // the saved pref and persists, so a refresh keeps you where the link put you.
  try {
    const qm = new URLSearchParams(location.search).get("m");
    if (qm && ["asx", "nasdaq", "crypto"].includes(qm.toLowerCase())) {
      state.market = qm.toLowerCase();
      savePrefs();
    }
  } catch (_) {}
  // Back from a chart (js/util.js keepPlace): the list as it was left -- its
  // market, tab, sort and filters (most are saved nowhere else, and another
  // browser tab may have saved its own since) -- and the scroll with it.
  // Ignition's own rows are the panel's; every other link steps the deck's list.
  {
    const panel = () => document.getElementById("ignition-panel");
    const back = VivekUtil.keepPlace({
      list: "#results, #ignition-panel",
      links: (el) => (el.closest("#ignition-panel") ? undefined : (state._rows || []).map((r) => deckHref(r.symbol))),
      view: () => ({ ...captureView(), tab: state.tab, stay: state._stay || null, picked: !!state.tabExplicit, all: !!state._showAll,
        ign: panel() && !panel().hidden ? panel().offsetHeight : 0 }),
    });
    if (back && isTab(back.tab)) {
      consumeViewApply(back);
      if (isMarket(back.market)) state.market = back.market;
      state.tabExplicit = back.picked === true;
      state._stay = isTab(back.stay) ? back.stay : null;
      state.dimFunds = back.funds !== false;
      state._showAll = back.all === true;
    }
    // "← Ignition" comes back to the open panel, this once: a reload or a
    // later visit finds it shut, as every first visit does.
    const from = VivekUtil.fromChart();
    const ign = !!from && from.get("src") === "ignition";
    if (ign && isMarket(from.get("m"))) state.market = from.get("m");
    if (window.Ignition && (ign || (back && back.ign > 0))) window.Ignition.toggle(state.market, back && back.ign);
  }
  // Sync UI controls to restored preferences
  (function syncPrefsUI() {
    document.querySelectorAll(".market-btn").forEach((b) => {
      b.classList.toggle("is-active", b.dataset.market === state.market);
      b.setAttribute("aria-selected", b.dataset.market === state.market ? "true" : "false");
    });
    paintTabs(state.tab);
    updateSortButtons();
    syncFundDim();
  })();

  // Sticky toolbar (backlog #1+3): pin the merged filter line right under the
  // topbar (whose height varies by breakpoint — measure it into a CSS var)
  // and condense to a slim variant once the deck has scrolled away.
  (function stickyToolbar() {
    const bar = document.getElementById("toolbar");
    if (!bar) return;
    const top = document.querySelector(".topbar");
    const setH = () =>
      document.documentElement.style.setProperty("--topbar-h", `${top ? top.offsetHeight : 0}px`);
    // --toolbar-h (UI review 2026-10-13): the sticky grade-group headers sit
    // under the toolbar, whose height changes with its slim state and with
    // how many lines its chips wrap to — a fixed 46px guess slid them under
    // it. A ResizeObserver also catches the header growing once nav.js has
    // injected its pills (no resize event fires for that).
    const setTB = () =>
      document.documentElement.style.setProperty("--toolbar-h", `${bar.offsetHeight}px`);
    setH(); setTB();
    window.addEventListener("resize", setH, { passive: true });
    if (typeof ResizeObserver === "function") {
      const ro = new ResizeObserver(() => { setH(); setTB(); });
      ro.observe(bar, { box: "border-box" });            // .is-slim only changes padding
      if (top) ro.observe(top, { box: "border-box" });
    }
    let raf = 0;
    window.addEventListener("scroll", () => {
      if (raf) return;
      raf = requestAnimationFrame(() => {
        bar.classList.toggle("is-slim", window.scrollY > 120);
        raf = 0;
      });
    }, { passive: true });
  })();

  const SMALLCAP = 750e6;   // sub-750M = small/spec bucket
  const HOTCAP   = 500e6;   // sub-500M = micro-cap spec sweet spot (the red mcap badge)

  const $ = (s) => document.querySelector(s);

  // Escape data-derived strings before injecting into innerHTML (incl. quotes
  // so values are safe inside quoted attributes too).
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  // A NUMBER destined for an attribute that is read back with `+`. `esc` is the
  // wrong tool here: it would render a missing value as `""`, and `+""` is 0 —
  // a silent, plausible zero in a position-size calculation. This emits digits
  // (so it needs no escaping by construction) or empty, and `numAttrOf` below
  // turns empty back into NaN so "absent" stays absent instead of becoming 0.
  const numAttr = (v) => (v == null || !isFinite(+v)) ? "" : String(+v);
  const numAttrOf = (s) => (s == null || s === "") ? NaN : +s;

  // ── First-visit onboarding (UX top-10 #3, 2026-07-26) ─────────────────────
  // A new visitor lands on hundreds of setups and ~20 controls with no guide.
  // Three tiny cards, shown ONCE ever (gbs:onboarded), skippable at any step,
  // built lazily after first paint so it never costs the load. Returning users
  // and the CI harnesses (which pre-seed the flag) never see it.
  function maybeOnboard() {
    try {
      if (localStorage.getItem("gbs:onboarded")) return;
      // A returning browser is never walled (2026-08-13). If the flag is gone
      // but the evidence of prior use is not, treat the tour as taken and
      // BACK-FILL the flag so the cheap check answers on every later load —
      // self-healing rather than re-deciding this every visit.
      // This branch can only ever SHOW THE TOUR LESS. It adds no path on which
      // someone who would not have seen it now does.
      if (USED_BEFORE) {
        try { localStorage.setItem("gbs:onboarded", "1"); } catch (_) {}
        return;
      }
    } catch (_) { return; }
    const done = () => {
      try { localStorage.setItem("gbs:onboarded", "1"); } catch (_) {}
      document.removeEventListener("keydown", onKey);
      scrim.remove();
    };
    // Escape closes it. A modal over the whole app with no keyboard exit is the
    // shape of "blocking every session" even when it is only shown once.
    const onKey = (e) => { if (e.key === "Escape") done(); };
    const STEPS = [
      ["🧭", "Three markets, one scanner", "ASX, NASDAQ and Crypto — switch up top. Every name is graded on how price is REACTING at its 200-SMA."],
      ["🎯", "A+ is the shortlist", "The A+ / A / WATCH tabs filter by setup grade. A+ means every gate passed — that's the tab worth checking daily. Pills under the title filter further (at-level, multi-lens…)."],
      ["📋", "Tap a row for the plan", "Every row expands into the full trade plan — entry, stop, targets with R:R — plus a chart."],
    ];
    let i = 0;
    const scrim = document.createElement("div");
    scrim.className = "ob-scrim";
    scrim.setAttribute("role", "dialog");
    scrim.setAttribute("aria-label", "Welcome tour");
    const paint = () => {
      const [ico, title, body] = STEPS[i];
      scrim.innerHTML =
        `<div class="ob-card">` +
        `<div class="ob-ico" aria-hidden="true">${ico}</div>` +
        `<h3 class="ob-title">${title}</h3>` +
        `<p class="ob-body">${body}</p>` +
        `<div class="ob-dots">${STEPS.map((_, d) => `<span class="ob-dot${d === i ? " on" : ""}"></span>`).join("")}</div>` +
        `<div class="ob-actions">` +
        `<button type="button" class="ob-skip">Skip</button>` +
        `<button type="button" class="ob-next">${i < STEPS.length - 1 ? "Next" : "Let's go"}</button>` +
        `</div></div>`;
      scrim.querySelector(".ob-skip").addEventListener("click", done);
      scrim.querySelector(".ob-next").addEventListener("click", () => { if (++i < STEPS.length) paint(); else done(); });
    };
    scrim.addEventListener("click", (e) => { if (e.target === scrim) done(); });
    document.addEventListener("keydown", onKey);
    paint();
    document.body.appendChild(scrim);
    scrim.querySelector(".ob-next").focus();
  }

  // Long-press quick actions (#45): a scrimmed sheet with Chart / Journal for
  // one ticker. Built lazily, reused across presses. (The ★ action went with
  // the watchlists, 2026-09-21.)
  function openQuickActions(sym) {
    if (!sym) return;
    const r = (state.data && state.data.results || []).find((x) => x.symbol === sym) || {};
    let scrim = document.getElementById("qa-scrim");
    if (!scrim) {
      scrim = document.createElement("div");
      scrim.id = "qa-scrim";
      scrim.className = "qa-scrim";
      document.body.appendChild(scrim);
      scrim.addEventListener("click", (e) => { if (e.target === scrim) closeQuickActions(); });
    }
    const chartHref = deckHref(sym);
    scrim.innerHTML =
      `<div class="qa-sheet" role="dialog" aria-modal="true" aria-label="Actions for ${esc(sym)}">` +
        `<div class="more-sheet-grip" aria-hidden="true"></div>` +
        `<div class="qa-hd"><b>${esc(sym)}</b>${r.name ? `<span>${esc(r.name)}</span>` : ""}</div>` +
        `<a class="qa-act" href="${chartHref}"><span class="qa-ico">📈</span> View chart</a>` +
        `<a class="qa-act" href="journal.html"><span class="qa-ico">📒</span> Open journal</a>` +
        `<button class="qa-act qa-cancel" type="button">Cancel</button>` +
      `</div>`;
    scrim.hidden = false;
    requestAnimationFrame(() => scrim.classList.add("is-open"));
    scrim.querySelector(".qa-cancel").addEventListener("click", closeQuickActions);
    document.addEventListener("keydown", _qaEsc);
  }
  function _qaEsc(e) { if (e.key === "Escape") closeQuickActions(); }
  function closeQuickActions() {
    const scrim = document.getElementById("qa-scrim");
    if (!scrim) return;
    scrim.classList.remove("is-open");
    document.removeEventListener("keydown", _qaEsc);
    setTimeout(() => { scrim.hidden = true; }, 200);
  }

  // ----------------------------------------------------------- formatting
  function decimals(v) {
    const a = Math.abs(v);
    return a >= 100 ? 2 : a >= 1 ? 3 : a >= 0.1 ? 4 : a >= 0.01 ? 5 : a >= 0.001 ? 6 : 8;
  }
  function fmtPrice(v) {
    if (v == null || isNaN(v)) return "—";
    const dp = decimals(v);
    // One formatter per decimal count, built once: toLocaleString made a new
    // one for every price on the deck (profiled 2026-12-16). Same text out.
    const f = fmtPrice._f || (fmtPrice._f = {});
    return state.cur + (f[dp] || (f[dp] = new Intl.NumberFormat(undefined, { minimumFractionDigits: dp, maximumFractionDigits: dp }))).format(v);
  }
  // Audit F1 (2026-12-02): a change that ROUNDS to zero prints an unsigned
  // "0.00%" in the neutral class — a -0.04% day used to print a red "-0.0%"
  // (and "+0.0%" for +0.04%). The sign follows the ROUNDED value, so the
  // label and its colour can never disagree. `minus` picks the glyph.
  const signedPct = (v, dp, minus) => {
    if (v == null || !isFinite(v)) return "";
    const r = +(+v).toFixed(dp);
    if (r === 0) return (0).toFixed(dp) + "%";
    return (r > 0 ? "+" : (minus || "-")) + Math.abs(r).toFixed(dp) + "%";
  };
  // "up" / "down" / "flat" off the same rounding as signedPct.
  const pctTone = (v, dp) => {
    if (v == null || !isFinite(v)) return "flat";
    const r = +(+v).toFixed(dp);
    return r > 0 ? "up" : r < 0 ? "down" : "flat";
  };
  function fmtPct(v) {
    if (v == null || isNaN(v)) return "";
    return signedPct(v, 2);
  }
  const pctCls = (v) => "pct-" + pctTone(v, 2);

  function num(v) {
    if (v == null || isNaN(v)) return "—";
    const dp = decimals(v);
    return v.toLocaleString(undefined, { minimumFractionDigits: dp, maximumFractionDigits: dp });
  }
  function fmtK(v) {
    if (v == null) return "—";
    if (v >= 1e9) return (v / 1e9).toFixed(1) + "B";
    if (v >= 1e6) return (v / 1e6).toFixed(1) + "M";
    if (v >= 1e3) return Math.round(v / 1e3) + "K";
    return String(v);
  }
  function fmtMcap(v) {
    if (!v || v <= 0) return "";
    if (v >= 1e12) return (v / 1e12).toFixed(1) + "T";
    if (v >= 1e9)  return (v / 1e9).toFixed(1) + "B";
    if (v >= 1e6)  return Math.round(v / 1e6) + "M";
    return Math.round(v / 1e3) + "K";
  }
  // REFINE200 #73/#157: the scan stamps `mcap` / `mcap_asof` (and the display
  // `sector`) onto each row, so the row wins; the market_caps.json /
  // sector_map.json sidecars are only fetched for a payload published before
  // that (ensureSidecars). A cap older than CAP_STALE_DAYS says so in its
  // tooltip and wears a dotted underline: a small-cap that raised since is in
  // the wrong size bucket, and nothing else on the row would tell you.
  const capKey = (sym) => `${state.market}:${sym}`;
  const rowCap = (r) => (r && +r.mcap > 0 ? +r.mcap : 0);
  const mcapOf = (r) => rowCap(r) || (r && state.caps[capKey(r.symbol)]) || 0;
  const capAsOf = (r) => (rowCap(r) ? r.mcap_asof : r && state.capTs[capKey(r.symbol)]) || "";
  const CAP_STALE_DAYS = 30;
  function capAge(r, now) {
    const at = String(capAsOf(r));
    const t = Date.parse(at);
    if (!at || !isFinite(t)) return null;
    const days = Math.floor(((now == null ? Date.now() : now) - t) / 86400000);
    return days > CAP_STALE_DAYS ? { days, date: at.slice(0, 10) } : null;
  }

  // tz_label is only a KEY to the market's zone, never the text shown: the
  // abbreviation is read off the zone AT THE INSTANT, so Sydney says AEDT in
  // summer and AEST in winter, New York EDT/EST (until 2026-10-05 the ASX
  // label was a literal "AEST" all year). Old payloads carry AEST/ET; new
  // ones carry the abbreviation itself.
  const TZ_MAP = { AEST: "Australia/Sydney", AEDT: "Australia/Sydney",
                   ET: "America/New_York", EST: "America/New_York", EDT: "America/New_York",
                   UTC: "UTC" };
  // Only en-AU names Sydney's zones (en-US prints "GMT+11") and only en-US
  // names New York's (en-AU prints "GMT-4").
  const TZ_ABBR_LOCALE = { "Australia/Sydney": "en-AU" };
  function tzAbbr(d, zone) {
    try {
      const part = new Intl.DateTimeFormat(TZ_ABBR_LOCALE[zone] || "en-US",
        { timeZone: zone, timeZoneName: "short" }).formatToParts(d)
        .find((p) => p.type === "timeZoneName");
      return part ? part.value : "";
    } catch (_) { return ""; }
  }
  function fmtTime(iso, tz) {
    try {
      const d = new Date(iso);
      const zone = TZ_MAP[tz];
      const opts = {
        weekday: "short", day: "numeric", month: "short",
        hour: "numeric", minute: "2-digit",
        ...(zone ? { timeZone: zone } : {}),
      };
      // The label names the zone the digits were computed in: the market's
      // when the key is known, the browser's own otherwise.
      return `${d.toLocaleString(undefined, opts)} ${tzAbbr(d, zone)}`.trim();
    } catch (_) { return iso; }
  }

  // ----------------------------------------------------------- sparkline
  function spark(vals, w, h, color, cls) {
    if (!vals || vals.length < 2) return "";
    const min = Math.min(...vals), max = Math.max(...vals), rng = (max - min) || 1;
    const step = w / (vals.length - 1);
    const x = (i) => (i * step);
    const y = (v) => (h - ((v - min) / rng) * h);
    const pts = vals.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
    // #54: min/max markers — a hollow dot at the low and high of the window,
    // each carrying an SVG <title> so a hover/tap reveals the exact value.
    const iMax = vals.indexOf(max), iMin = vals.indexOf(min);
    const dot = (i, v, c) => `<circle cx="${x(i).toFixed(1)}" cy="${y(v).toFixed(1)}" r="1.8" fill="${c}" stroke="var(--bg)" stroke-width="0.8"><title>${v}</title></circle>`;
    const markers = `${dot(iMax, max, "var(--green)")}${dot(iMin, min, "var(--red)")}`;
    return `<svg class="${cls || ""}" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none">
      <polyline points="${pts}" fill="none" stroke="${color}" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"/>${markers}</svg>`;
  }

  // PULSE fully removed (2026-07-20, hygiene): the UI section went 2026-07-03,
  // the scanner stopped publishing data 2026-07-09, but ~75 lines of render +
  // a 90-second /api/quote polling interval were still shipped and ARMED
  // whenever old cached data carried a non-empty pulse array.

  // Offline visibility (2026-07-20): the service worker serves cached /data
  // when the network is gone — fine for reading, but it must never READ as
  // live on a trading dashboard. Persistent amber banner while offline.
  let _offline = navigator.onLine === false;
  // #78: a fresh scan needs the network — offline, the SCAN button is disabled
  // and says why, so a tap doesn't silently no-op. Never fights the mid-scan
  // spinner: it only re-enables when the button isn't already busy.
  function _syncScanBtn() {
    const b = document.getElementById("reload-btn");
    if (!b) return;
    if (_offline) {
      b.disabled = true;
      b.classList.add("is-offline");
      b.title = "You're offline — reconnect to run a fresh scan";
    } else if (!b.classList.contains("spinning")) {
      b.disabled = false;
      b.classList.remove("is-offline");
      b.title = "Run a fresh cloud scan";
    }
  }
  function _netBanner(off) {
    _offline = off;
    _syncScanBtn();
    let el = document.getElementById("gbs-offline-banner");
    if (!off) { if (el) el.remove(); return; }
    if (!el) {
      el = document.createElement("div");
      el.id = "gbs-offline-banner";
      el.style.cssText = "position:fixed;bottom:14px;left:50%;transform:translateX(-50%);"
        + "z-index:9999;background:#ff9500;color:#000;padding:8px 16px;border-radius:10px;"
        + "font-weight:600;font-size:12.5px;box-shadow:0 6px 24px rgba(0,0,0,.4)";
      el.textContent = "OFFLINE — showing the last cached scan, not live data.";
      document.body.appendChild(el);
    }
  }
  window.addEventListener("offline", () => _netBanner(true));
  window.addEventListener("online", () => _netBanner(false));
  if (navigator.onLine === false) _netBanner(true);

  // (UI100 #25, 2026-10-20: the SMA 10/20/43/200 colour legend left the deck —
  //  the row sparklines draw no SMAs; the chart page keeps its own legend.)

  // ------------------------------------------------- deck pills (Wave 3)
  // Replaces the 4 stat cards + at-level strip + confluence banner.
  // Multi-lens and At-level are FILTER TOGGLES (the old banners' content, one
  // click away); Ignition opens its panel.
  // UI100 #18/#19 (2026-10-20): the A+ / A pills and the ★ top-pick link left
  // the card — the toolbar's grade tabs carry the same counts and the top pick
  // is row 1 of the list. Funds/REITs stay out of the grade-tab and At-level
  // counts (deckCounts), and the tab counts follow the Longs/Shorts choice
  // (#26), so a grade tab, its section header and the list state ONE number.
  function renderDeckPills(d) {
    const box = $("#deck-pills");
    if (!box) return;
    const all = (d && d.results) || [];
    const res = all.filter((r) => !state.vkDir || (r && r.dir === state.vkDir));
    const c = deckCounts(res, isFundReit);
    // With a sector on, the grade tabs count that sector (as they count the side),
    // so the tab, the section bar and the list still state one number. Its funds
    // too: he asked for it by name, and PROPERTY and FUND are nearly all funds
    // (three tabs saying 0 over a list with rows).
    const only = state.vkSector && sectorOn(), product = only ? () => false : isFundReit;
    const t = only ? deckCounts(res.filter((r) => sectorWord(r) === only), product) : c;
    const nAplus = t.aplus, nA = t.a;
    // The two filter pills count what they leave, like the buttons under them
    // (rowsLeft). At level leaves the funds out of its number, as the tabs do.
    const nAt = rowsLeft(all, { atLevel: true }, (l) => deckCounts(l, product).atLevel);
    const nConf = rowsLeft(all, { confl: true });
    const lost = lensLost();
    // #93: every filter pill carries aria-pressed so its on/off state is exposed
    // to assistive tech, not just conveyed by the is-active colour.
    // `extra` is finished markup appended after the count (Ignition's "+p").
    const pill = (attrs, cls, label, n, title, active, extra) =>
      `<button class="fpill ${cls}${active ? " is-active" : ""}" ${attrs} aria-pressed="${active ? "true" : "false"}" title="${esc(title)}">` +
      `${label}${n == null ? "" : ` <b>${n}</b>`}${extra || ""}</button>`;
    // ⚡ IGNITION (2026-09-28): the report-only coil → ignition lens. Every rule
    // (which markets, the count, when it shows, staleness, the panel) lives in
    // js/ignition.js; the deck only places the pill FIRST (UI100 #18: the A+ / A
    // pills it used to follow are gone), so a 390px phone sees it without
    // swiping the strip. While that market's
    // file is first loading a placeholder pill holds the slot (no reflow when
    // it lands); an absent file simply never produces a pill.
    // A lens fault must never abort this function (Multi-lens and the counts
    // all render from it): it is re-raised asynchronously, so it still
    // reaches window.onerror, and the deck renders without the pill.
    const ignCall = (fn) => {
      try { return fn(); } catch (e) { setTimeout(() => { throw e; }, 0); return null; }
    };
    const ign = window.Ignition
      ? ignCall(() => window.Ignition.pill(state.market, (m) => { if (m === state.market) renderDeckPills(state.data); }))
      : null;
    const ignPillHTML = !ign ? ""
      : ign.loading
        ? pill(`data-ignition-wait="1" aria-busy="true" aria-disabled="true"`, "ig is-loading", "⚡ Ignition", ign.n, ign.title, false, "")
        : ign.failed
        // the read failed with no earlier copy: a tap retries (ignition.js retry)
        ? pill(`data-ignition-retry="1"`, "ig is-failed", "⚡ Ignition", ign.n, ign.title, false, "")
        : pill(`data-ignition="1" aria-controls="ignition-panel" aria-expanded="${ign.open ? "true" : "false"}"`,
            "ig", "⚡ Ignition", ign.n, ign.title, ign.open, ign.mark);
    box.innerHTML =
      ignPillHTML +
      pill(`data-pill="confl"`, "o", "⨂ Multi-lens", nConf,
        (lost ? `Couldn't load ${lost}, so names may be missing. ` : "") +
        "Names with 2+ lenses aligned right now — click to filter the list to them. " +
        ((window.PM && PM.CONFLUENCE_UNPROVEN) || ""), state.vkConfl) +
      pill(`data-pill="atlevel"`, "t", "◎ At level", nAt,
        "Sitting ON a 200-SMA right now — the moment before the reaction. Click to filter." + (only ? "" : " Funds and listed products stay in the list but not in this number."), state.vkAtLevel) +
      // The counterweight to the products-free counts: say out loud how many
      // rows were set aside, so "96 A+" becoming "52 A+" reads as an
      // explanation rather than as names going missing. Not a filter — the
      // rows stay in the list (dimmed by default; this toggle shows them).
      // UI100 #20: a quiet text toggle, not a pill.
      (c.products
        ? `<button class="deck-products" type="button" data-funddim aria-pressed="${state.dimFunds === false ? "false" : "true"}" title="${esc(c.products + " ETF / fund / REIT / LIC row(s) on this scan"
            + (c.aplusProducts ? ", " + c.aplusProducts + " of them graded A+" : "")
            + ". They hug the 200-SMA so they over-produce reactions, the bot does not trade them, and most CFD brokers do not list them — so the A+ / A / WATCH tab counts leave them out, and they queue below real names of the same grade. Tap to dim or show them in the list.")}">⊘ ${c.products} products · ${state.dimFunds === false ? "shown" : "dimmed"}</button>`
        : "");
    // The ⊘ chip IS the fund-dim control now — it names the count it dims,
    // which the bare toolbar chip never did. Wired per repaint because this
    // strip is re-rendered on every scan/market change; the label and
    // aria-pressed are updated in place so the toggle needs no full re-render.
    const dimChip = box.querySelector("[data-funddim]");
    if (dimChip) dimChip.addEventListener("click", () => {
      state.dimFunds = state.dimFunds === false;
      savePrefs();
      syncFundDim();
      const on = state.dimFunds !== false;
      dimChip.setAttribute("aria-pressed", on ? "true" : "false");
      dimChip.textContent = dimChip.textContent.replace(/·\s*(dimmed|shown)$/, "· " + (on ? "dimmed" : "shown"));
      renderRows();
    });
    box.querySelectorAll("[data-pill]").forEach((b) => b.addEventListener("click", () => {
      if (b.dataset.pill === "confl") state.vkConfl = !state.vkConfl;
      if (b.dataset.pill === "atlevel") state.vkAtLevel = !state.vkAtLevel;
      renderDeckPills(state.data);
      if (state.data) renderEntryFilters(state.data);   // their numbers follow these pills
      renderRows();
    }));
    // Not a filter: it opens/closes the Ignition panel and leaves the list alone.
    // The strip is re-rendered under the pointer, so focus goes back to the
    // (new) Ignition pill — a keyboard user is not dropped to <body>.
    const ignPill = box.querySelector("[data-ignition]");
    if (ignPill) ignPill.addEventListener("click", () => {
      ignCall(() => window.Ignition.toggle(state.market));
      renderDeckPills(state.data);
      const again = box.querySelector("[data-ignition]");
      if (again) again.focus({ preventScroll: true });
    });
    const ignRetry = box.querySelector("[data-ignition-retry]");
    if (ignRetry) ignRetry.addEventListener("click", () => {
      if (ignCall(() => window.Ignition.retry(state.market))) renderDeckPills(state.data);
    });
    if (window.Ignition) ignCall(() => window.Ignition.sync(state.market));
    // The grade-tab counts live in the toolbar's #tabs.
    $("#count-aplus").textContent = nAplus;
    $("#count-a").textContent = nA;
    $("#count-watch").textContent = t.watch;
    if (!d) blankCounts();
  }
  // No payload for the market on the buttons (it is loading, or its load
  // failed): the grade tabs, the pills and the filter buttons say "–", not 0
  // and not the last market's number. Here rather than at the callers, because
  // the Ignition file lands on its own clock and repaints the strip meanwhile.
  function blankCounts() {
    document.querySelectorAll("#tabs .seg-count, #vk-filters .vkf-chip b, #deck-pills [data-pill] b")
      .forEach((el) => { el.textContent = "–"; });
  }

  // ----------------------------------------------------------- a row
  // ── VIVEK screening helpers ────────────────────────────────────────────────
  const RECENT_DAYS = 3;                       // trigger within this many days = "recent"
  const TRIG_LABEL = { reclaim: "Reclaim", retest: "Retest", break: "Break" };

  // REIT / ETF / LIC / managed fund detector — mirrors scanner/broker/vivek_bot.py
  // (_is_fund_or_reit). These hug the 200 SMA, so they over-produce "reactions"
  // without being real trades; the bot already skips them, and most CFD brokers
  // (e.g. CMC) don't list them — so the dashboard flags them as a heads-up.
  const FUND_NAME_KEYWORDS = ["REIT", "TRUST", "FUND", "ETF", "SPDR", "ISHARES",
    "VANGUARD", "BETASHARES", "VANECK", "GLOBAL X"];
  const FUND_SECTOR_HINTS = ["reit", "real estate investment trust"];
  const NON_OPERATING_SECTORS = new Set(["not applicable", "not applic", "n/a"]);
  // WORD-BOUNDARY matching, aligned with PM.isFundReit (2026-08-13). This copy
  // was still on the old `includes()` that phasemap-shared.js fixed on
  // 2026-08-01, so the two disagreed on live data: `includes("ETF")` matches
  // INSIDE "Netflix, Inc. - Common Stock" ("N-ETF-LIX"), so the DECK dimmed
  // NFLX and excluded it from `tradeable` while PM's fixed copy (read by the
  // deck's confluence strip at the time) called it an operating company. The
  // keyword LIST is unchanged; only how it is matched. Measured on the
  // committed scans: NFLX is the only row the two versions disagreed about.
  const FUND_KW_RE = new RegExp("\\b(" + FUND_NAME_KEYWORDS
    .map((kw) => kw.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|") + ")\\b");
  function isFundReit(r) {
    // Published flag first (2026-08-19) — same contract as PM.isFundReit: the
    // scanner's `is_product` wins in either direction when present; the
    // keyword heuristic below only decides for payloads that predate it.
    if (r && r.is_product === true) return true;
    if (r && r.is_product === false) return false;
    const sector = String((r && r.sector) || "").trim().toLowerCase();
    if (FUND_SECTOR_HINTS.some((h) => sector.includes(h))) return true;
    if (NON_OPERATING_SECTORS.has(sector)) return true;
    const name = String((r && r.name) || "").toUpperCase();
    return FUND_KW_RE.test(name);
  }

  // ── what the deck COUNTS as opportunity (2026-08-13, owner-ordered) ────────
  // Pure, and separated out precisely so it can be tested: renderDeckPills
  // reads the DOM and `state`, so the arithmetic that decides what the cockpit
  // claims was previously unreachable by any test.
  //
  // THE DEFECT THIS FIXES. `renderDeckPills` computed `tradeable` and `top`
  // over products-excluded rows but `nAplus` / `nA` / the toolbar tab counts
  // over EVERY row — so on the committed ASX scan the A+ pill read 96 while
  // 44 of those (46%) were cash/bond/ETF products the bot cannot and does not
  // trade (1GOV, AAA, FLOT, BILL, …). Two numbers, one screen, different
  // universes, and the bigger one was the headline.
  //
  // The counts now answer the question the number is actually read as: how
  // much TRADEABLE opportunity is on the tape. Nothing is hidden — the
  // products total is returned beside it and rendered as its own chip, so the
  // difference is visible rather than silently absorbed.
  //
  // DISPLAY ONLY. `scanner/broker/vivek_bot.py::_is_fund_or_reit` already
  // excludes these from what the bot takes; this changes what the deck SAYS,
  // never what the bot does.
  const deckCounts = (rows, isProduct) => {
    const res = Array.isArray(rows) ? rows : [];
    const real = res.filter((r) => !isProduct(r));
    const products = res.length - real.length;
    const byGrade = (list, g) => list.filter((r) => r && r.grade === g).length;
    return {
      total: res.length,
      real,
      products,
      // Grade counts are TRADEABLE-only — see above.
      aplus: byGrade(real, "A+"),
      a: byGrade(real, "A"),
      // …and so is the count of products sitting at an A+ grade, which is the
      // one number that says how big the correction actually was.
      aplusProducts: byGrade(res, "A+") - byGrade(real, "A+"),
      watch: real.filter((r) => r && ["B", "C", "B+", "WATCH"].includes(r.grade)).length,
      atLevel: real.filter((r) => r && r.at_level).length,
      tradeable: real.filter((r) => r && (r.grade === "A+" || r.grade === "A")).length,
    };
  };

  function scanDateMs() {
    const t = state.data && state.data.generated_at ? Date.parse(state.data.generated_at) : NaN;
    return isFinite(t) ? t : Date.now();
  }
  // ── a trigger on a bar that is still FORMING (finding #58, 2026-12-22) ────
  // `trigger_bar` is the plan bar's LABEL, and the label means a different day
  // per timeframe: a weekly (W-FRI) bar is labelled by the Friday it ENDS on —
  // a FUTURE date all week — a 3-day bar by the day it STARTS (it ends two
  // days later), a daily bar is its own day. "scan date minus label" therefore
  // gave a forming week a NEGATIVE age: it read "recent" only because a
  // negative number is under the limit. The rule is now said outright: a
  // trigger on a bar that had not closed when the scan ran is CURRENT.
  //
  // The last calendar day a bar covers, as days after its label. Mirror of
  // scanner/broker/vivek_run.py _BAR_END_OFFSET_DAYS (the book's
  // trigger_bar_forming stamp), held in step by
  // tests/test_trigger_bar_forming_mirror.py.
  const BAR_END_OFFSET_DAYS = {"1D": 0, "3D": 2, "1W": 0};
  // The instant a bar stops forming: its last day's daily bar is final at the
  // session close on that day in the market's own zone (SESSION_STALE and
  // WEEKEND_TZ, the config mirrors above), at the end of that UTC day for
  // crypto. null = cannot tell (an unknown timeframe or market, an unreadable
  // date). A scan has a handful of trigger bars, so the answers are kept.
  const _barFinal = new Map();
  const barFinalMs = (tf, bar, market) => {
    const key = `${market}|${tf}|${bar}`;
    if (_barFinal.has(key)) return _barFinal.get(key);
    let out = null;
    const off = Object.prototype.hasOwnProperty.call(BAR_END_OFFSET_DAYS, tf) ? BAR_END_OFFSET_DAYS[tf] : null;
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(bar || ""));
    const lab = m ? new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])) : null;
    if (off != null && lab && lab.getUTCMonth() === +m[2] - 1 && lab.getUTCDate() === +m[3]) {
      const last = new Date(lab.getTime() + off * 86400000);
      const [Y, M, D] = [last.getUTCFullYear(), last.getUTCMonth() + 1, last.getUTCDate()];
      const sess = SESSION_STALE[market], tz = WEEKEND_TZ[market];
      if (market === "crypto") out = Date.UTC(Y, M - 1, D + 1);
      // a session with no zone is never guessed on the viewer's clock
      else if (Array.isArray(sess) && typeof tz === "string") out = zonedInstant(Y, M, D, sess[2], sess[3], tz);
    }
    if (_barFinal.size > 500) _barFinal.clear();
    _barFinal.set(key, out);
    return out;
  };
  // Was the bar labelled `bar` on timeframe `tf` still forming at `atMs`?
  // true / false, or null when it cannot be told. The engine's rule
  // (vivek_run._trigger_bar_forming); both run
  // tests/fixtures/trigger_bar_forming_cases.json.
  const triggerBarForming = (tf, bar, atMs, market) => {
    const fin = barFinalMs(tf, bar, market);
    return fin == null || !isFinite(atMs) ? null : atMs < fin;
  };
  // { recent, forming, age } for a row's trigger. A trigger on a bar still
  // forming at the scan is current: age 0, never a negative number. A
  // COMPLETED bar is aged from its label exactly as before (within
  // RECENT_DAYS + half a day of the scan = "recent"); so is a row whose
  // timeframe the deck cannot place.
  function triggerState(r) {
    const none = { recent: false, forming: false, age: null };
    if (!r || !r.trigger_bar) return none;
    const tb = Date.parse(`${r.trigger_bar}T00:00:00`);
    if (!isFinite(tb)) return none;
    const at = scanDateMs();
    const market = (state.data && state.data.market) || state.market;
    if (triggerBarForming(r.headline_tf, r.trigger_bar, at, market) === true) {
      return { recent: true, forming: true, age: 0 };
    }
    // The label is read on the viewer's clock (as it always was), so a bar
    // just closed in a market to the east can still come out a few hours
    // "ahead": that is age 0, not a negative age.
    const age = Math.max(0, (at - tb) / 86400000);
    return { recent: age <= RECENT_DAYS + 0.5, forming: false, age };
  }
  // A setup's trigger fired on (or within a few days of) the latest scanned bar —
  // i.e. it has just moved, vs an older trigger still sitting in play.
  function triggeredRecently(r) { return triggerState(r).recent; }
  // "Fri 25 Dec" for a "YYYY-MM-DD" label plus `add` days; "" when unreadable.
  // By hand (as nextSlots): ICU builds disagree on the comma.
  function barDay(ymd, add) {
    const t = Date.parse(`${String(ymd || "").slice(0, 10)}T12:00:00Z`);
    if (!isFinite(t)) return "";
    const d = new Date(t + (add || 0) * 86400000);
    return `${"Sun Mon Tue Wed Thu Fri Sat".split(" ")[d.getUTCDay()]} ${d.getUTCDate()} ` +
      `${"Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ")[d.getUTCMonth()]}`;
  }
  // The ⚡ chip's tooltip. A forming bar is named, because its trigger is not
  // final: a reclaim on a week that has not closed can still be taken back.
  function triggerTip(r) {
    if (!triggerState(r).forming) return "Triggered recently: the trigger fired on/near the latest bar";
    const tf = r.headline_tf, off = BAR_END_OFFSET_DAYS[tf] || 0;
    const what = tf === "1W" ? `weekly bar still forming (week ending ${barDay(r.trigger_bar, off)})`
      : tf === "3D" ? `3-day bar still forming (${barDay(r.trigger_bar, 0)} to ${barDay(r.trigger_bar, off)})`
      : `daily bar still forming (${barDay(r.trigger_bar, 0)})`;
    return `Triggered on the ${what}. It can change until that bar closes.`;
  }

  // HIGH CONVICTION (owner ruling 2026-09-20, off the 600-name long-only
  // replay): the four backtest cells that carried a real edge — 1W reclaim
  // (+0.30R), 1W break (+0.16R), 3D reclaim (+0.20R), 1D break (+0.09R) — on
  // a row whose displayed grade is A/A+. The old "weekly reclaim, A/A+ or
  // strong structure" rule was ONE of those cells plus a structure branch that
  // measured NEGATIVE (-0.07R) and was dropped. A row can fire on up to three
  // cells (one per timeframe); the badge shows one 🎯 per cell.
  // PARITY: the HC_CELLS literal below is parsed out of this file by
  // tests/test_conviction.py and must equal scanner/conviction.py HC_CELLS —
  // the digest, roster baseline, backtest cohort and chart chip all read it.
  function convictionCells(r) {
    const HC_CELLS = { "1W": ["reclaim", "break"], "1D": ["break"] };
    if (!r || !r.plans || (r.grade !== "A+" && r.grade !== "A")) return [];
    const out = [];
    for (const tf of Object.keys(HC_CELLS)) {
      const p = r.plans[tf];
      if (p && p.armed && HC_CELLS[tf].includes(p.entry_trigger)) out.push(tf + " " + p.entry_trigger);
    }
    return out;
  }
  function isHighConviction(r) {
    return convictionCells(r).length > 0;
  }
  function hiconvBadge(r) {
    const cells = convictionCells(r);
    if (!cells.length) return "";
    // The LIVE record rides the title (owner item 10): the badge says "the
    // backtest's best cells", and the line after it says how those cells
    // have actually done in the bot's current cycle -- so a grade is never
    // read in isolation. A plain fact, like the multi-lens pill's note.
    const live = cells.map((cell) => cellRecordNote(cell)).filter(Boolean);
    // PR-6 (owner, 2026-11-02): demoted from the gold "🎯 High conviction"
    // badge to a plain tag. Its 27 Oct read had these names 4.1 points WORSE
    // than the other A+ longs over 20 sessions, so the label promised what the
    // evidence did not show. Same rows, same place; it now says what it is --
    // a setup in one of the bot's entry cells -- and keeps the live record.
    // WHY NOT TAKEN (the owner's "20 more" #14, 2 Nov): the bot's own reason
    // for this row at its market's last in-session run (bot_rules.json
    // `skips`, recorded by vivek_run). Part of the tag, not a new chip, so a
    // phone row keeps its two whole chips. A held name says nothing here.
    const nt = notTaken(r);
    return `<span class="rbadge hiconv${nt ? " hiconv-nt" : ""}" title="Bot cell: ${esc(cells.join(" + "))} — ` +
      `armed A/A+ in one of the bot's three entry cells (1W reclaim/break, 1D break)` +
      `${live.length ? esc(". Trades the bot has closed: " + live.join("; ")) : ""}` +
      `${nt ? esc(`. Not taken at the last ${String(state.market || "").toUpperCase()} run (${nt.at}): ${nt.long}.`) : ""}">` +
      `Bot cell${cells.length > 1 ? ` ×${cells.length}` : ""}${nt ? ` · ${esc(nt.short)}` : ""}</span>`;
  }
  // decide()'s skip codes (and vivek_run's fill-time ones) in a few words.
  const NOT_TAKEN = {
    book_full: ["full", "it had no free place"],
    global_cap: ["full", "it had no free place across the markets"],
    global_cap_unknown: ["full?", "a sibling market's book was unreadable, so the cap could not be counted"],
    notional_cap: ["$ cap", "the book's notional cap was reached"],
    long_cap: ["long cap", "the long cap was reached"],
    sector_cap: ["sector full", "its GICS sector already holds the per-market cap"],
    dup_company: ["same co.", "the book already holds another listed line of this company"],
    dup_symbol: ["held", "already held"],
    cooldown: ["cooldown", "stopped out recently: the re-entry cooldown is running"],
    loss_guard: ["guard", "a loss guard had halted new entries"],
    earnings: ["earnings", "it reports within the earnings buffer"],
    stale_cache: ["no price", "only a cached price was available, so no fill"],
    no_price: ["no price", "no live price this run"],
    refused_at_fill: ["fill refused", "refused at the fill (chased past TP1, a stop too wide, or the R:R gone)"],
    post_bell: ["next open", "the signal came after the bell, so the bot buys at the next session's open if its rules still hold there"],
    open_refused: ["open refused", "the next session's open was outside its rules (at or under the stop, at or past the first target, or too little reward left)"],
    intent_lapsed: ["lapsed", "its buy at the next session's open was not filled in that session"],
    no_own_bar: ["no bar today", "the share has no price bar of its own for the day yet"],
    level_gate: ["H4 level", "it is reacting at its H4 / daily level, and the bot takes weekly and 3-day levels only"],
    grade_excluded: ["grade held", "the grade shown is held over from an earlier scan; this one scored it lower than the bot buys"],
    wide_stop: ["wide stop", "its stop is wider than the bot allows"],
    stop_too_tight: ["tight stop", "its stop is closer than the bot allows"],
    low_rr: ["low R:R", "its R:R is under the bot's minimum"],
    illiquid: ["thin", "its daily trading is under the bot's minimum"],
    size_vs_adv: ["thin", "a full-size position would be too big a share of its daily trading"],
    min_price: ["low price", "its price is under the bot's minimum"],
    stale_data: ["old data", "its prices were too old to trade on"],
    bad_level_order: ["bad levels", "its entry, stop and targets are out of order"],
    fund_reit: ["fund", "the bot skips funds and REITs"],
    listed_product: ["product", "the bot skips preferred shares, notes, warrants, listed investment companies and business development companies"],
    shorts_disabled: ["long only", "the bot takes longs only"],
  };
  function notTaken(r) {
    const sym = String((r && r.symbol) || "").toUpperCase();
    const held = state.heldSyms && state.heldSyms[state.market];
    if (!sym || (held && held.has(sym))) return null;
    const rec = state.skips && state.skips[state.market];
    const code = rec && rec.reasons ? rec.reasons[sym] : null;
    if (!code) return null;
    const [short, long] = NOT_TAKEN[code] || ["not taken", String(code)];
    const at = typeof PM !== "undefined" && PM.fmtMelb && rec.at ? PM.fmtMelb(rec.at) : String(rec.at || "");
    return { short, long, at };
  }
  // ── THE LIVE CYCLE'S RECORD PER CELL (owner item 10, 2026-11-02) ─────────
  // What each of the bot's entry cells has made in the CURRENT cycle
  // (bot_rules.json cycle_tag), counted the way the journal's cycle board
  // counts it (journal.js cycleCells): rows stamped with the tag, closed by
  // the RULES (a hand close measures timing, not the cell), keyed by
  // timeframe x entry type. Dependency-free on purpose: the board and this
  // are held to one answer by test/journal_checkpoints.test.js. Display
  // only: nothing the bot reads. `rules` (optional) supplies the rules exits
  // (bot_rules.json rules_exits = config VIVEK_BOT_RULES_EXITS, NEXT100 #9);
  // the literal is the fallback, pinned to config by test_js_config_mirrors.
  const cellRecord = (b, tag, rules) => {
    const MECHANICAL_EXITS = ["stop", "time", "trail", "target"];
    const pub = rules && rules.rules_exits;
    const exits = Array.isArray(pub) && pub.length && pub.every((x) => typeof x === "string" && x.trim())
      ? pub.map((x) => x.trim().toLowerCase()) : MECHANICAL_EXITS;
    const out = {};
    for (const r of (b && Array.isArray(b.closed)) ? b.closed : []) {
      if (!r || r.cycle !== tag) continue;
      if (!exits.includes(String(r.exit_reason || "").toLowerCase())) continue;
      const k = `${String(r.timeframe || "").toUpperCase()} ${String(r.entry_type || "").toLowerCase()}`;
      const c = out[k] = out[k] || { n: 0, r: 0 };
      c.n += 1;
      c.r += typeof r.realized_r === "number" ? r.realized_r : 0;
    }
    return out;
  };
  // "1W reclaim · -0.36R avg over 30 trades under the 2 Nov rules", or null
  // before the book and the rules have loaded. A cell with no closed trade yet
  // says so. The rules are named as the journal names them (js/util.js
  // rulesName): the code they are filed under ("hc4-4") told the owner nothing
  // (25 Dec 2026). `short` is the expanded panel's chip: "1W reclaim · 2 Nov
  // rules -0.36R · 30 trades".
  function cellRecordNote(cell, short) {
    const rec = state.cellRec;
    if (!rec || !rec.tag) return null;
    const c = rec.cells[cell], under = VivekUtil.rulesName(rec.tag);
    if (!c || !c.n) return `${cell} · none closed yet under ${under}`;
    const avg = c.r / c.n;
    const r = `${avg >= 0 ? "+" : ""}${avg.toFixed(2)}R`, n = `${c.n} trade${c.n === 1 ? "" : "s"}`;
    return short ? `${cell} · ${VivekUtil.rulesDay(rec.tag)} rules ${r} · ${n}`
      : `${cell} · ${r} avg over ${n} under ${under}`;
  }
  // Compact, scannable badges for the VIVEK list — what moved + why it
  // matters. Returns an ARRAY; rowChips caps the row (3 on PC, ≤2 on a phone)
  // and folds the rest into a "+N" chip. A `.rb-long` tail is the part of a
  // label a phone drops (UI100 #32): "⚡ Triggered recently" reads
  // "⚡ Triggered" there, the title still says it all.
  const RB_LONG = (s) => `<span class="rb-long">${s}</span>`;
  // `shown` is proxyPlans(r): every plan the row shows that stands on a short
  // history (finding #55, 2026-12-22). The HEADLINE plan's own flag keeps the
  // chip it always had ("SMA proxy · 69 bars": the level on the row), with any
  // other short plan named in its tooltip; a row whose headline is a true 200
  // but whose weekly or 3-day plan is not says which ("SMA proxy · W"). Without
  // `shown` only the headline pair is read, as before.
  function smaProxyChip(r, shown) {
    if (!r) return "";
    const head = r.sma_proxy === true;
    const headTf = r.headline_tf || "1D";
    const rest = (Array.isArray(shown) ? shown : []).filter((p) => p && !(head && p.tf === headTf));
    if (!head && !rest.length) return "";
    const named = rest.map((p) => (p.bars ? `${p.l} ${p.bars} bars` : p.l)).join(", ");
    if (head) {
      const w = +r.sma_window;
      const bars = w > 0 ? ` · ${Math.round(w)} bars` : "";
      return `<span class="rbadge proxywarn" title="Not enough history for a true 200-bar SMA: the level was measured on ${w > 0 ? Math.round(w) : "fewer than 200"} bars${rest.length ? esc(`. Also short on history: ${named}`) : ""}">SMA proxy${bars}</span>`;
    }
    return `<span class="rbadge proxywarn" title="${esc(`Not enough history for a true 200-bar SMA on another plan this row shows: ${named}. ` +
      `The entry, stop and targets on the row are the ${headTf} plan's${r.sma_proxy === false ? ", which stands on a full 200" : ""}.`)}">SMA proxy · ${esc(rest.map((p) => p.l).join("+"))}</span>`;
  }
  function vkBadges(r) {
    const out = [];
    // Multi-lens confluence (dog-balls mode): another lens has an ACTIVE
    // aligned setup on this exact name right now. Its " · +PHASEMAP" tail is
    // the phone's to drop; the title keeps the lenses and the unproven note.
    const ci = window.PM && state.confl ? state.confl.of(r.symbol) : null;
    if (ci && ci.side === (String(r.dir || "LONG").toUpperCase() === "SHORT" ? "short" : "long"))
      out.push(PM.confluenceChipHTML(ci, "VIVEK").replace(/( · \+[^<]*)<\/span>$/, (_, t) => RB_LONG(t) + "</span>"));
    if (isFundReit(r))
      out.push(`<span class="rbadge fundwarn" title="Fund, REIT, LIC, preferred share or listed debt, not an ordinary company share. The bot takes no new position in funds, REITs, LICs, preferred shares, notes or warrants, matched by name or sector. Most CFD brokers (e.g. CMC) don't list them.">⚠ FUND / REIT</span>`);
    const hcb = hiconvBadge(r);
    if (hcb) out.push(hcb);
    if (triggeredRecently(r))
      out.push(`<span class="rbadge fresh" title="${esc(triggerTip(r))}">⚡ Triggered${RB_LONG(" recently")}</span>`);
    const trig = r.entry_trigger || (r.armed && (r.entry_types || [])[0]) || null;
    if (trig) out.push(`<span class="rbadge trig" title="Entry trigger">${esc(TRIG_LABEL[trig] || trig)}</span>`);
    // REFINE200 #51 (TOP100 #72's display half): the headline "200-SMA" was
    // measured on fewer bars than 200 because the name lacks the history.
    // Finding #55: so was ANY plan the row shows (its W / 3D / D dots).
    // Display-only; the scan publishes the flags, nothing here filters on them.
    const proxy = smaProxyChip(r, proxyPlans(r));
    if (proxy) out.push(proxy);
    if (r.level_tf === "weekly")
      out.push(`<span class="rbadge wk" title="Reaction at the Weekly 200 SMA (higher timeframe)">Weekly 200</span>`);
    else if ((r.chips || []).includes("STRONG STRUCTURE"))
      out.push(`<span class="rbadge struct" title="Recent swings stacking in the trade's favour">Strong structure</span>`);
    return out;
  }

  // Row chip strip capped + "+N" (UI Wave 1): warnings (FUND/REIT, LOW R:R,
  // WIDE STOP, SMA proxy) always outrank decorative badges so the cap can
  // never hide a risk flag. Badges past the cap are counted in the "+N" chip,
  // whose title names them.
  // UI100 #32 (2026-10-20): a phone row shows at most 2 chips and never cuts
  // one mid-word ("High co…", "R…"): when the top two would not fit WHOLE
  // beside a "+N" on a 360px row, it shows one. PHONE_CHIP_CHARS is that
  // width in label characters (11px type ≈ 6.3px a character, an emoji ≈ 2).
  // Each cap renders its own "+N" (.cm-pc / .cm-phone); CSS shows the one for
  // the width, and .rc-pc marks the chips only a PC row has room for.
  const CHIP_CAP = 3, CHIP_CAP_PHONE = 2, PHONE_CHIP_CHARS = 34;
  const chipLabel = (h, phone) =>
    (phone ? h.replace(/<span class="rb-long">[^<]*<\/span>/g, "") : h)
      .replace(/<[^>]*>/g, "").replace(/&[#\w]+;/g, "x").trim();
  const chipLen = (h) => [...chipLabel(h, true)]
    .reduce((n, ch) => n + (ch.codePointAt(0) > 0x2000 ? 2 : 1), 0);
  // Day change % (backlog #7). Prefer a scan-provided field; fall back to the
  // spark's last two closes (≈ daily cadence) flagged as an estimate.
  function dayPct(r) {
    const v = (typeof r.current_pct === "number") ? r.current_pct
            : (typeof r.day_pct === "number") ? r.day_pct : null;
    if (v != null && isFinite(v)) return { v, est: false };
    const sp = r.spark;
    if (Array.isArray(sp) && sp.length >= 2) {
      const a = +sp[sp.length - 2], b = +sp[sp.length - 1];
      if (a > 0 && isFinite(b)) return { v: ((b - a) / a) * 100, est: true };
    }
    return null;
  }

  function rowChips(r, extras) {
    const all = [...vkBadges(r), ...extras].filter(Boolean);
    const isWarn = (h) => /fundwarn|proxywarn|chip warn/.test(h);
    const ordered = [...all.filter(isWarn), ...all.filter((h) => !isWarn(h))];
    // The sector word leads a phone's chip line and is never the one dropped: it
    // takes its letters and a pill's padding (5) out of the line's budget, one
    // more beside the wider multi-lens chip and two beside a warning's capitals.
    const word = sectorWord(r), lead = word ? word.length + 5 + (isWarn(ordered[0] || "") ? 2 : /pm-conf/.test(ordered[0] || "") ? 1 : 0) : 0;
    // A letter more for every 7px of screen past 352: PHONE_CHIP_CHARS is what the narrow ones
    // hold. Read off the phone's narrow side: the row is not drawn again when it is turned.
    const room = PHONE_CHIP_CHARS + Math.max(0, Math.floor((Math.min(window.innerWidth || 0, window.innerHeight || 0, 680) - 352) / 7));
    const phoneN = ordered.length < 2 ? ordered.length
      : lead + chipLen(ordered[0]) + chipLen(ordered[1]) <= room ? CHIP_CAP_PHONE : 1;
    const more = (from, cls) => from >= ordered.length ? "" :
      `<span class="rbadge chip-more ${cls}" title="${esc("Also: " + ordered.slice(from).map((h) => chipLabel(h)).join(" · "))}">+${ordered.length - from}</span>`;
    return ordered.slice(0, CHIP_CAP)
      .map((h, i) => (i < phoneN ? h : h.replace('class="', 'class="rc-pc ')))
      .join("") + more(CHIP_CAP, "cm-pc") + more(phoneN, "cm-phone");
  }

  // ── UX-20 #1: "what changed since I last looked" ──────────────────────────
  // A per-market snapshot of {symbol → grade rank} is written once per VISIT
  // (first full payload of the session); rows are then marked NEW / ↑ / ↓
  // against the PREVIOUS visit's snapshot. Auto-refreshes keep comparing to
  // the same baseline, so markers stay stable while the tab is open. The very
  // first visit records silently (no marker flood).
  const _visitBase = {};
  function updateVisitDiff(d) {
    if (!d || d._head || !Array.isArray(d.results)) return;
    const m = state.market;
    if (_visitBase[m]) return;
    let prev = null;
    try { prev = JSON.parse(localStorage.getItem("gbs:visit:" + m) || "null"); } catch (_) {}
    _visitBase[m] = prev || { _empty: true };
    const snap = {};
    for (const r of d.results) snap[r.symbol] = GRADE_RANK[r.grade] ?? 9;
    try { localStorage.setItem("gbs:visit:" + m, JSON.stringify(snap)); } catch (_) {}
  }
  function changeMark(r) {
    const base = _visitBase[state.market];
    if (!base || base._empty) return "";
    const prev = base[r.symbol];
    const cur = GRADE_RANK[r.grade] ?? 9;
    if (prev == null) return `<span class="chg chg-new" title="New since your last visit">NEW</span>`;
    if (cur < prev) return `<span class="chg chg-up" title="Grade upgraded since your last visit">↑</span>`;
    if (cur > prev) return `<span class="chg chg-down" title="Grade downgraded since your last visit">↓</span>`;
    return "";
  }

  // ── UX-20 #6: per-row W / 3D / D state dots ──────────────────────────────
  // Three tiny dots read cross-timeframe state without expanding the row:
  // filled green = that TF's plan is ARMED, amber ring = plan exists
  // (watching), dim = no plan on that TF.
  const TF_DOTS = [["1W", "W"], ["3D", "3D"], ["1D", "D"]];
  // The dots' words ("W armed · 3D watching · D quiet"). Shared by the row's
  // tooltip and the expanded panel's header chip, which is where a phone
  // (no hover) reads it — hover-2, 2026-10-13.
  // ── short-history SMA ("proxy") plans (finding #55, 2026-12-22) ───────────
  // Which of the plans a row SHOWS (its W / 3D / D dots) stand on fewer bars
  // than a true 200-SMA: [{ tf, l, bars }] in the dots' order; `bars` is null
  // when no usable window came with the flag. Two sources, one answer:
  //   - a FULL plan says so itself, plans[tf].sma_proxy === true with its
  //     sma_window: the expanded row, whose plans come from the detail sidecar;
  //   - a SUMMARY row's plans are pruned to the five drift-pin fields
  //     (config.VIVEK_SUMMARY_PLAN_FIELDS), so it says it in a sparse
  //     row-level map, sma_proxy_plans {"1W": 102}: only the short plans,
  //     timeframe -> bars, absent when every plan is a true 200.
  // The row-level sma_proxy / sma_window pair is the HEADLINE plan's (scan.py
  // takes it from the plan the row shows) and is folded in at headline_tf.
  // The 4H plan is left out: the row shows no 4H plan. Display only.
  const proxyPlans = (r) => {
    if (!r) return [];
    const bars = (w) => (typeof w === "number" && isFinite(w) && w > 0 ? Math.round(w) : null);
    const sparse = r.sma_proxy_plans || {};      // junk has none of the dots' keys of its own
    const head = r.sma_proxy === true ? (r.headline_tf || "1D") : null;
    const out = [];
    for (const [tf, l] of TF_DOTS) {
      const p = r.plans && r.plans[tf];
      const own = !!p && p.sma_proxy === true;
      const listed = Object.prototype.hasOwnProperty.call(sparse, tf);
      if (!own && !listed && head !== tf) continue;
      out.push({ tf, l, bars: (own ? bars(p.sma_window) : null) ?? (listed ? bars(sparse[tf]) : null)
        ?? (head === tf ? bars(r.sma_window) : null) });
    }
    return out;
  };
  // The expanded row's form of the chip: each short plan by timeframe with its
  // bars ("SMA proxy · W 102 bars · 3D 151 bars"). The panel has the full
  // plans, so it says this for every row, whatever the collapsed row knew.
  function proxyDetailChip(r) {
    const shown = proxyPlans(r);
    if (!shown.length) return "";
    return `<span class="rbadge proxywarn" title="Not enough history for a true 200-bar SMA on ${shown.length > 1 ? "these plans" : "this plan"}: ` +
      `the level is the average of the bars there are.">SMA proxy · ` +
      `${esc(shown.map((p) => (p.bars ? `${p.l} ${p.bars} bars` : p.l)).join(" · "))}</span>`;
  }
  function tfDotsText(r) {
    if (!r.plans) return "";
    return TF_DOTS.map(([k, l]) => {
      const p = r.plans[k];
      return `${l} ${p ? (p.armed ? "armed" : "watching") : "quiet"}`;
    }).join(" · ");
  }
  function tfDots(r) {
    if (!r.plans) return "";
    const TFS = TF_DOTS;
    const txt = tfDotsText(r);
    return `<span class="tfdots" title="${esc(txt)}">` +
      TFS.map(([k]) => {
        const p = r.plans[k];
        return `<i class="tfd ${p ? (p.armed ? "on" : "near") : "off"}"></i>`;
      }).join("") + `</span>`;
  }

  // ── UX-20 #2: saved view presets + shareable view URLs ───────────────────
  // Save the current filter+sort combination under a name; apply in one tap.
  // Applying (and boot) goes through gbs:prefs + a one-shot gbs:view-apply so
  // the EXISTING boot path rebuilds every control consistently. The URL gets
  // the view encoded (?tab=&sort=…) so a copied link reproduces the view.
  function captureView() {
    // the tab ON SCREEN: a view saved while a fuller tab stood in is that view
    return { market: state.market, tab: tabNow().shown, sort: state.sort, sortDir: state.sortDir,
      dir: state.vkDir, entry: [...state.vkEntry], recent: state.vkRecent,
      hc: state.vkHighConv, confl: state.vkConfl, atLevel: state.vkAtLevel, sector: state.vkSector && sectorOn(),
      funds: state.dimFunds !== false };
  }
  function applyViewPreset(v) {
    try {
      const p = JSON.parse(localStorage.getItem(PREFS_KEY) || "{}");
      p.market = v.market || p.market; p.tab = v.tab; p.sort = v.sort; p.sortDir = v.sortDir;
      p.dimFunds = v.funds !== false;
      localStorage.setItem(PREFS_KEY, JSON.stringify(p));
      localStorage.setItem("gbs:view-apply", JSON.stringify(v));
    } catch (_) {}
    const q = new URLSearchParams({ m: v.market || state.market, tab: v.tab || "aplus", sort: v.sort || "score" });
    if (v.sortDir) q.set("sd", v.sortDir);
    if (v.confl) q.set("cf", "1"); if (v.atLevel) q.set("al", "1");
    if (v.hc) q.set("hc", "1"); if (v.dir) q.set("dirf", v.dir);
    if (v.sector) q.set("sec", v.sector);
    location.href = `index.html?${q.toString()}`;
  }
  // one-shot consumer — runs at boot, after prefs load
  // (`back`: the view the reader left for a chart, put back the same way)
  function consumeViewApply(back) {
    let v = back || null;
    if (!v) try {
      v = JSON.parse(localStorage.getItem("gbs:view-apply") || "null");
      localStorage.removeItem("gbs:view-apply");
    } catch (_) {}
    // URL params work standalone too (shared links)
    const q = new URLSearchParams(location.search);
    if (!v && (q.has("tab") || q.has("cf") || q.has("al") || q.has("hc") || q.has("dirf") || q.has("sec"))) {
      v = { tab: q.get("tab"), sort: q.get("sort"), sortDir: q.get("sd"),
        confl: q.get("cf") === "1", atLevel: q.get("al") === "1",
        hc: q.get("hc") === "1", dir: q.get("dirf") || null, sector: q.get("sec") };
    }
    if (!v || typeof v !== "object") return;
    // A tab named by a link or a saved view was ASKED for: it is shown even
    // when it is empty (tabView), never swapped for a fuller one.
    if (isTab(v.tab)) { state.tab = v.tab; state.tabExplicit = true; }
    if (isSort(v.sort)) state.sort = v.sort;
    state.sortDir = isSortDir(v.sortDir) ? v.sortDir : null;
    // B16: "all" (CLAUDE.md: both sides) and any junk read as BOTH sides —
    // never a filter no row can pass ("?dirf=all" used to show "Shorts only").
    state.vkDir = normDir(v.dir);
    state.vkEntry = new Set((Array.isArray(v.entry) ? v.entry : []).filter((t) => VALID_ENTRY.includes(t)));
    state.vkRecent = !!v.recent; state.vkHighConv = !!v.hc;
    state.vkConfl = !!v.confl; state.vkAtLevel = !!v.atLevel;
    state.vkSector = typeof v.sector === "string" ? v.sector : null;   // sectorOn() says whether it is one
  }
  // ── UX-20 #17: row density — COMFORTABLE (default) / COMPACT ─────────────
  // One body class, persisted; compact tightens the whole list (~40% more
  // rows per screen) for scan-the-tape sessions. Lives in the ☰ views menu
  // and the ⌘K palette.
  const densityCompact = () => { try { return localStorage.getItem("gbs:density") === "compact"; } catch (_) { return false; } };
  function applyDensity() { document.body.classList.toggle("density-compact", densityCompact()); }
  function toggleDensity() {
    try { localStorage.setItem("gbs:density", densityCompact() ? "" : "compact"); } catch (_) {}
    applyDensity();
  }
  applyDensity();

  // UX-20 #16: dashboard commands for the global ⌘K palette (nav.js). nav.js
  // loads deferred, after this script — register on DOMContentLoaded if the
  // palette isn't up yet.
  {
    const reg = () => window.GBSPalette && window.GBSPalette.register([
      { label: "Toggle · compact rows", hint: "☰", run: toggleDensity },
      // the deck's ⊘ products toggle (the old #fund-dim chip is gone from the page)
      { label: "Toggle · FUND / REIT dimming", hint: "⚠", run: () => { const b = document.querySelector("#deck-pills [data-funddim]"); if (b) b.click(); } },
      { label: "Run · fresh cloud scan", hint: "📡", run: () => { const b = document.getElementById("reload-btn"); if (b) b.click(); } },
    ]);
    if (window.GBSPalette) reg();
    else document.addEventListener("DOMContentLoaded", reg, { once: true });
  }

  function wireViewsMenu() {
    const btn = document.getElementById("views-btn");
    if (!btn) return;
    let menu = null;
    const close = () => { if (menu) { menu.remove(); menu = null; btn.setAttribute("aria-expanded", "false"); } };
    // a11y-3: Escape closes the menu and hands focus back to ☰ (the menu is
    // appended to <body>, so without this a keyboard user was stranded).
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && menu) { close(); btn.focus(); }
    });
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      if (menu) { close(); return; }
      let presets = [];
      try { presets = JSON.parse(localStorage.getItem("gbs:presets") || "[]"); } catch (_) {}
      menu = document.createElement("div");
      menu.className = "views-menu";
      menu.innerHTML =
        (presets.length ? presets.map((p, i) =>
          `<div class="vm-row"><button type="button" class="vm-apply" data-i="${i}">${esc(p.name)}</button>` +
          `<button type="button" class="vm-del" data-i="${i}" title="Delete preset" aria-label="Delete ${esc(p.name)}">✕</button></div>`).join("")
          : `<div class="vm-empty">No saved views yet.</div>`) +
        `<button type="button" class="vm-save">＋ Save current view…</button>` +
        `<button type="button" class="vm-density" title="Compact fits ~40% more rows per screen">` +
          `☰ Rows: ${densityCompact() ? "COMPACT · tap for comfortable" : "COMFORTABLE · tap for compact"}</button>`;
      const r = btn.getBoundingClientRect();
      menu.style.top = `${Math.round(r.bottom + 6 + window.scrollY)}px`;
      menu.style.left = `${Math.round(r.left)}px`;
      document.body.appendChild(menu);
      btn.setAttribute("aria-expanded", "true");
      // a11y-3: a keyboard-opened menu takes focus (a mouse click on ☰ is a
      // keyboard-less event with detail > 0, and is left where it is).
      if (e.detail === 0) { const first = menu.querySelector("button"); if (first) first.focus(); }
      menu.addEventListener("click", (ev) => {
        const t = ev.target;
        if (t.classList.contains("vm-save")) {
          const name = (prompt("Name this view (current market, tab, filters and sort):") || "").trim();
          if (name) {
            presets = presets.filter((p) => p.name !== name);
            presets.push({ name, ...captureView() });
            try { localStorage.setItem("gbs:presets", JSON.stringify(presets.slice(-12))); } catch (_) {}
          }
          close();
        } else if (t.classList.contains("vm-apply")) {
          const p = presets[+t.dataset.i]; close(); if (p) applyViewPreset(p);
        } else if (t.classList.contains("vm-del")) {
          presets.splice(+t.dataset.i, 1);
          try { localStorage.setItem("gbs:presets", JSON.stringify(presets)); } catch (_) {}
          close(); btn.click();
        } else if (t.classList.contains("vm-density")) {
          toggleDensity(); close();                       // UX-20 #17
        }
      });
      setTimeout(() => document.addEventListener("click", function c(ev) {
        if (menu && !menu.contains(ev.target)) { close(); document.removeEventListener("click", c); }
      }), 0);
    });
  }


  // The bot already holds this name in the CURRENT market. Chip, not filter:
  // a held A+ is still information (the setup re-confirmed), it is just not an
  // available slot — which is exactly what the hunt needs to know at a glance.
  function heldChip(r) {
    const set = state.heldSyms && state.heldSyms[state.market];
    if (!set || !set.has(String(r.symbol).toUpperCase())) return "";
    return `<span class="row-held" title="The bot already holds this one, so it is not a new trade for it">HELD</span>`;
  }

  // SECTOR-CAP marking (2026-08-20, Task 10). bot_rules publishes
  // max_per_sector (6 since 2026-09-27, was 3) and decide() blocks entries
  // once a market's open book holds that many of a sector — likely the single
  // most common reason a specific A+ cannot be taken today, with nothing on
  // the hunt screen saying so. sectorKeyOf mirrors vivek_bot._sector_key
  // EXACTLY (lower-cased sector; crypto gets synthetic major/alt buckets off
  // the published crypto_majors list; sector-less rows are EXEMPT from the cap
  // and therefore never marked) so the display cannot disagree with what
  // actually blocks the trade.
  // Display-only, same posture as HELD: it marks rows, filters nothing, and
  // the bot never sees it. A held row is skipped — it IS one of the counted
  // positions, and HELD already says everything.
  // hc4-2 (#13 / #143): `gics` is bot_rules.json's sector_gics table, the one
  // _sector_key reads, so an ASX "Banks" and a NASDAQ "Financial Services"
  // both bucket as "financials" here too. No table (an older rules file) =
  // the raw lower-cased label, which is what the bot did before hc4-2.
  const sectorKeyOf = (symbol, sector, market, majors, gics) => {
    let s = String(sector || "").trim().toLowerCase();
    if (gics && Object.prototype.hasOwnProperty.call(gics, s)) s = String(gics[s] || "");
    if (s) return s;
    if (market === "crypto") {
      return majors && majors.has(String(symbol || "").toUpperCase())
        ? "crypto-major" : "crypto-alt";
    }
    return "";
  };
  // It names the group the bot counts. It said SECTOR 6/6, and beside a row's own word that read
  // as the wrong thing: GOLD's group is materials, KSPI says FINANCIALS and technology was full.
  // A phone has no room for the long ones and says SECTOR still (.sf-any in styles.css).
  const CAP_GROUP = { "information technology": "tech", "health care": "health", "consumer discretionary": "consumer",
    "consumer staples": "staples", "communication services": "comms", "real estate": "property",
    "crypto-major": "majors", "crypto-alt": "alts" };
  function sectorCapChip(r) {
    const cap = state.sectorCap;
    const load = state.sectorLoad && state.sectorLoad[state.market];
    if (!cap || !load) return "";
    const held = state.heldSyms && state.heldSyms[state.market];
    if (held && held.has(String(r.symbol).toUpperCase())) return "";
    const k = sectorKeyOf(r.symbol, r.sector, state.market, state.cryptoMajors, state.sectorGics);
    const n = k ? (load[k] || 0) : 0;
    if (!k || n < cap) return "";
    return `<span class="row-secfull" title="The paper book already holds ${n} of ${cap} allowed positions in this sector (${esc(k)}) for ${state.market.toUpperCase()} — the bot would skip this entry with 'sector_cap' until one closes. It counts the exchange's wide groups, so it can differ from the word on the row"><span class="sf-name">${esc((CAP_GROUP[k] || k).toUpperCase())}</span><span class="sf-any">SECTOR</span> ${n}/${cap}</span>`;
  }
  const sectorCapped = (r) => sectorCapChip(r) !== "";

  // ── THE SECTOR WORD (owner, 2027-01-01: "We need each ticker to state which
  // SECTOR it belongs to i.e GOLD i.e COPPER i.e FINANCIALS"). For his eyes
  // only, out of data/sector_labels.json through js/sector-label.js. It is NOT
  // r.sector: that stays the exchange's own label, which the chip above, the
  // bot's cap and isFundReit read, and nothing here may write to it.
  // "" on crypto, and until the file is in.
  const sectorWord = (r) => (r && window.VivekSector ? window.VivekSector.word(state.market, r.symbol) : "");
  // The sector the list is held to, or null. A word nobody uses (an old link), a
  // market without words and a file that has not come filter nothing.
  const sectorOn = () => (state.vkSector && state.market !== "crypto" && window.VivekSector
    && window.VivekSector.known(state.vkSector) ? state.vkSector : null);
  // One quiet grey pill, the market-cap pill's twin. Two copies, as "+N" has:
  // beside the ticker on a PC (.sec-pc), leading the chip line on a phone
  // (.sec-phone), where the name's line has no room. A button, so nav.js's tap
  // tip leaves it alone; off the Tab order (the toolbar's menu is the keyboard's way).
  function sectorPill(r, where) {
    const w = sectorWord(r);
    if (!w) return "";
    const on = sectorOn() === w, also = window.VivekSector.more(state.market, r.symbol);
    return `<button type="button" tabindex="-1" class="badge sector ${where}" data-sector="${esc(w)}" aria-pressed="${on}" ` +
      `title="${esc((also ? also + ". " : "") + (on ? `Only ${w} is showing. Press for every sector` : `Press to show only ${w}`))}">${esc(w)}</button>`;
  }

  // Desktop plan column (UI refresh 2026-10-14): the row's own entry / stop /
  // TP1 in the otherwise-empty middle of a wide card, so the plan reads
  // without an expand. CSS shows it at >=1133px only. aria-hidden because the
  // expanded ladder is the accessible copy of the same three numbers. A row
  // without a plan renders nothing (the grid's extra track is auto).
  function planCol(r) {
    if (r.entry == null || r.stop == null) return "";
    return `<div class="row-plan" aria-hidden="true">` +
      `<span class="rp-k">IN</span><span class="rp-v rp-in">${fmtPrice(r.entry)}</span>` +
      `<span class="rp-k">SL</span><span class="rp-v rp-sl">${fmtPrice(r.stop)}</span>` +
      `<span class="rp-k">TP1</span><span class="rp-v rp-tp">${r.tp1 != null ? fmtPrice(r.tp1) : "\u2014"}</span>` +
      `</div>`;
  }

  // UI100 #37 (2026-10-20): the entrance cascade plays on the list's FIRST
  // paint only. Rows of that render carry .row-in (CSS animates nothing
  // else); every later render — filter, sort, market switch, refresh, the
  // lens / book marks landing — swaps instantly.
  let _rowsPainted = false;
  function rowHtml(r, i) {
    // Stagger index drives the entrance animation delay (capped so long lists
    // don't trail off into a slow cascade).
    // None when he is being put back on a row: he has seen this list.
    const enter = _rowsPainted || VivekUtil.heldRow() ? "" : " row-in";
    const stagger = Math.min(i || 0, 12);
    // Row chips: the critical warnings below plus vkBadges, capped by
    // rowChips(). UI100 #40: a dimmed fund/REIT row shows none — the dim says it.
    const lowrr = r.low_rr ? `<span class="chip warn">LOW R:R (${esc(r.rr_text)})</span>` : "";
    const widestop = (r.stop_pct != null && r.stop_pct > 20)
      ? `<span class="chip warn">WIDE STOP (${r.stop_pct}%)</span>` : "";
    const t2r = r.target_2r
      ? `<span class="chip info">${(r.setup_type === "reversal" || r.setup_type === "spec") ? "MEASURED TARGET" : "TARGET = 2R FALLBACK"}</span>`
      : "";
    const rawMcap = mcapOf(r);
    const mcapTxt = fmtMcap(rawMcap);
    const mcapCls = rawMcap <= 0 ? "" : rawMcap < HOTCAP ? "mcap-hot"
      : rawMcap < SMALLCAP ? "mcap-small" : "mcap";
    const capOld = mcapTxt ? capAge(r) : null;
    // Show the market-cap pill for EVERY ticker that has cap data (not just the
    // hot/small-cap buckets) — it rides on the same line as the ticker + name.
    // UI100 #34: no 🔥 on a micro-cap; its colour class still says it.
    const mcapBadge = mcapTxt
      ? `<span class="badge ${mcapCls || "mcap"}${capOld ? " mcap-old" : ""}" title="Market cap${capOld ? ` · cap as of ${esc(capOld.date)} (${capOld.days} days old)` : ""}">${mcapTxt}</span>`
      : "";
    const rrStar = r.target_2r ? "*" : "";
    const rrCls = r.low_rr ? "low" : "";
    // Rounded DOWN: a 1.49 the grade failed must not print as the 1.5 it needed.
    const rrTxt = r.rr == null ? "—" : (Math.floor(r.rr * 10) / 10).toFixed(1) + "R" + rrStar;

    // Day change (backlog #7): the price block shows today's % beneath the
    // price. Scan-provided fields win when the publisher ships them; until
    // then it is derived from the spark's last two closes (.est + its title;
    // UI100 #33 dropped the "~" prefix).
    const dp = dayPct(r);
    const isShort = r.dir === "SHORT";
    const dayHTML = dp == null ? "" :
      `<span class="rday ${pctTone(dp.v, 1)}${dp.est ? " est" : ""}" ` +
      `title="${dp.est ? "≈ change vs the previous spark close (day-change isn't in the scan data yet)" : "Day change"}">` +
      `${signedPct(dp.v, 1)}</span>`;
    // UI100 #30: no ▲/▼ while the list shows one side only (the row's
    // aria-label still names it).
    const dirMark = state.vkDir ? "" :
      `<span class="rdir ${isShort ? "short" : "long"}" title="${isShort ? "SHORT" : "LONG"} setup" aria-label="${isShort ? "SHORT" : "LONG"}">${isShort ? "▼" : "▲"}</span>`;
    const dimmed = state.dimFunds !== false && isFundReit(r);

    const chartHref = deckHref(r.symbol);
    // v2 #47: FUND/REIT rows dim (default on) — not ordinary company shares, and
    // they crowd the A+ list. Toggled by the deck's ⊘ products chip; hover/open restores.
    const dimCls = dimmed ? " row-dim" : "";
    // Sector-at-cap rows dim GENTLY (their own class, not the funds toggle —
    // a capped A+ is still a real setup, just not an available slot today).
    const capCls = sectorCapped(r) ? " row-capdim" : "";
    // The ° hysteresis mark rides the grade block; on a phone that block is a
    // thin edge (UI100 #31), so the score carries the mark there (.rk-held).
    // UI100 review (2026-10-20): the edge is colour ALONE, and the WATCH tab
    // mixes B+ / WATCH (and B / C) — interleaved by any sort but SCORE, with
    // no group headers. So a phone row also PRINTS its grade, small, over the
    // score (.rk-grade; hidden on a PC, where the grade block says it).
    const heldGrade = r.grade_raw && r.grade !== r.grade_raw;
    // HOW OFTEN A PLAN LIKE THIS WINS (owner, 2026-12-25: "really highlight
    // statistically which trades pay best or have the best probability"). The
    // scan puts it on the published row (scanner/plan_odds.py): `w` / `t` / `s` =
    // how many in 100 plans of this shape make money, reach target 1 or hit the
    // stop first, bought at the last close. DISPLAY ONLY: the bot never sees it.
    // A plain number, never coloured or made to stand out: a high chance means
    // TP1 is already close, which won more often in the test, made no more money,
    // and on the ASX won no more often once a broker's minimum fee was paid. What
    // it means stands over the list (index.html, #odds-key).
    const win = near5((r.odds || {}).w);
    const oddsNote = state.market === "crypto" ? "0.3% in fees. On coins it has run about 4 too high."
      : state.market === "asx" && win && r.odds.t == null ? "0.1% in fees. With a stop this far away on the ASX it has run about 6 too high."
        : "0.1% in fees. A broker's minimum fee lowers it.";
    const oddsHTML = win ? `<span class="rodds" title="Bought at the last close, about ${win} in 100 trades shaped like this one make money inside 28 days, after about ${oddsNote} A high chance is not a better trade: open the row.">${win}% win</span>` : "";
    const chipLine = dimmed ? "" : rowChips(r, [lowrr, widestop, t2r]);   // "": the phone's word goes beside the ticker
    return `<div class="row-wrap${dimCls}${capCls}${enter}" data-sym="${esc(r.symbol)}" tabindex="0" role="button" aria-expanded="false" aria-label="${esc(r.symbol)} ${esc(r.grade)} ${isShort ? "short" : "long"}${win ? `, about ${win} in 100 make money` : ""} — Enter for details" style="--grade-color:${GRADE_VAR[r.grade] || "var(--grade-c)"}${enter ? `;--row-i:${stagger}` : ""}">
     <div class="row">
      <div class="row-grade">${esc(r.grade)}${r.grade_raw && r.grade !== r.grade_raw ? `<span class="rg-held" title="Displayed grade is HELD by hysteresis (smoothing) — the grade this scan actually earned is ${esc(r.grade_raw)}, and the bot buys grade_raw, not the badge.">°</span>` : ""}</div>
      <div class="row-main">
        <div class="row-line1">
          <a class="tkr" href="${chartHref}" title="Open chart">${esc(r.symbol)}</a>
          ${dirMark}
          ${tfDots(r)}${changeMark(r)}${heldChip(r)}${sectorCapChip(r)}${alertSyms.has(r.symbol) ? `<span class="row-alert" title="You have a price-alert line armed on this chart — manage it on the ALERTS page">⏰</span>` : ""}
          ${chipLine ? "" : sectorPill(r, "sec-phone")}<span class="rname">${mcapBadge}${sectorPill(r, "sec-pc")}<span class="cname">${esc(r.name || "")}</span></span>
        </div>
        <div class="row-chips">${chipLine && sectorPill(r, "sec-phone") + chipLine}</div>
      </div>
      ${planCol(r)}
      <div class="row-price">
        <span class="rprice">${fmtPrice(r.price)}</span>
        ${dayHTML}${oddsHTML}
      </div>
      <div class="row-right">
        <a class="row-spark" href="${chartHref}" title="Open chart">
          ${spark(r.spark, 64, 28, COLOR[r.trend] || COLOR.blue)}
        </a>
        <div class="row-kpis">
          <span class="rk-grade">${esc(r.grade)}</span>
          <span class="rk-score">${r.score}<span class="rk-max">/${r.score_max}</span>${heldGrade ? `<span class="rk-held" title="Grade held by hysteresis — this scan earned ${esc(r.grade_raw)}">°</span>` : ""}</span>
          <span class="rk-rr ${rrCls}">${rrTxt}</span>
        </div>
        <button class="row-expand" title="Details" aria-label="Toggle details">
          <svg width="18" height="18" aria-hidden="true"><use href="#ic-chevron"/></svg>
        </button>
      </div>
     </div>
     <div class="detail-anim">
       <div class="detail-inner"></div>
     </div>
    </div>`;
  }

  // #53: re-stamp every open panel's "scanned Xm ago" chip so a long-open row
  // can't silently age into reading as fresh. Same maths as scanAge() in
  // detailHtmlVivek below.
  function refreshScanAgeChips() {
    const g = state.data && state.data.generated_at;
    if (!g) return;
    const mins = Math.max(0, Math.round((Date.now() - new Date(g).getTime()) / 60000));
    const txt = mins < 60 ? `${mins}m ago` : mins < 1440 ? `${Math.round(mins / 60)}h ago` : `${Math.round(mins / 1440)}d ago`;
    document.querySelectorAll(".detail-inner .vk-fresh").forEach((el) => {
      el.textContent = `⟳ scanned ${txt}`;
      // Same weekday-aware rule as scanAge() — the re-stamp must not disagree
      // with the chip it is re-stamping (Lane A, 2026-08-16).
      el.classList.toggle("stale", rowScanStale(g, state.market));
    });
  }

  // #52: warm the chart candle file for a symbol on hover so tapping through
  // to the chart paints instantly. Once per symbol per session; silent.
  // REMOVED 2026-08-15: it prefetched data/charts/<market>/<SYM>.json, a
  // directory that has never existed in the repo — one guaranteed 404 per
  // hovered row, warming nothing. The chart page renders from live bars.

  // v5 payload split (owner-ruled payload diet, 2026-07-31): the four heavy
  // row groups (plans-full / detail / analysis / markers) live in
  // data/<m>_vivek_detail.json, keyed by symbol. Both helpers are PURE —
  // test/staleview.test.js slices them by name.
  //
  // needsDetail: only a v5+ summary needs the sidecar; a pre-split payload
  // carries the heavy fields inline and must NEVER trigger a detail fetch
  // (old deploys have no sidecar to fetch — a chip that can never succeed).
  const needsDetail = (d) => !!d && +d.schema_version >= 5;
  // mergeDetail(row, detailRows, isSplit): the row itself pre-split; null
  // while the sidecar is still needed but not loaded; the merged row once it
  // is. A symbol absent from the sidecar merges to itself — it simply has no
  // heavy content this scan.
  const mergeDetail = (r, drows, isSplit) => {
    if (!r) return null;
    if (!isSplit) return r;
    if (!drows) return null;
    const extra = drows[r.symbol];
    return extra ? Object.assign({}, r, extra) : r;
  };
  const detailKey = () =>
    `${state.market}|${(state.data && state.data.generated_at) || ""}`;
  // One in-flight fetch per payload generation; a failed fetch clears the
  // promise so Retry actually retries instead of replaying the rejection.
  //
  // Audit R2 (2026-12-02): the promise and its rows are keyed by the
  // generation (market|generated_at) they were STARTED for. A reply that
  // lands after a market switch (or a newer payload) resolves its own caller
  // but never writes `rows`, and a failure only clears the promise that is
  // still its own — a stale failure used to null the new market's in-flight
  // fetch (a duplicate request) and a stale success left every new-market
  // panel without its plans.
  function ensureDetail() {
    if (!needsDetail(state.data)) return Promise.resolve(null);
    const key = detailKey();
    const market = state.market;
    if (state.detail.rows && state.detail.gen === key) return Promise.resolve(state.detail.rows);
    if (state.detail.promise && state.detail.gen === key) return state.detail.promise;
    state.detail.gen = key;
    state.detail.rows = null;
    const p = fetchT(`data/${market}_vivek_detail.json`, { cache: "no-cache" })
      .then((res) => { if (!res.ok) throw new Error("HTTP " + res.status); return res.json(); })
      .then((j) => {
        // A 200 with no rows map is a FAILED read (the panel's Retry chip),
        // not "no heavy content": every panel used to open half-built, with
        // "undefined% spread" and "undefined× Normal" in it.
        if (!j || !j.rows || typeof j.rows !== "object" || Array.isArray(j.rows)) throw new Error("bad detail");
        const rows = j.rows;
        if (state.detail.promise === p && state.detail.gen === key) state.detail.rows = rows;
        return rows;
      })
      .catch((e) => { if (state.detail.promise === p) state.detail.promise = null; throw e; });
    state.detail.promise = p;
    return p;
  }

  // Lazy detail (Wave 2, 2026-07-22): the expanded panel used to be rendered
  // for EVERY row up-front — the bulk of the list's HTML for content almost
  // never opened. Now it's built on first expand (and gets a fresher scan-age
  // stamp as a bonus). dataset.filled makes repeat opens free.
  //
  // v5 adds the second lazy layer: on a split payload the heavy fields come
  // from the detail sidecar, fetched while the page is idle (warmDetail) or
  // here, on the first expand, when it is not in yet. Failure shows a
  // retry chip inside this panel only — the LIST never degrades.
  function fillDetail(wrap) {
    const inner = wrap.querySelector(".detail-inner");
    if (!inner || inner.dataset.filled) return;
    const raw = ((state.data && state.data.results) || [])
      .find((x) => x.symbol === wrap.dataset.sym);
    if (!raw) return;
    const isSplit = needsDetail(state.data);
    const r = mergeDetail(raw, state.detail.gen === detailKey() ? state.detail.rows : null, isSplit);
    if (!r) {
      if (inner.dataset.loading) return;
      inner.dataset.loading = "1";
      inner.innerHTML = `<div class="dp-loading">Loading full setup…</div>`;
      ensureDetail()
        .then(() => {
          delete inner.dataset.loading;
          // R2: a panel the list has since replaced (market switch, refresh)
          // is not refilled from whatever payload is on screen now.
          if (!wrap.isConnected) return;
          fillDetail(wrap);
        })
        .catch(() => {
          delete inner.dataset.loading;
          if (!wrap.isConnected) return;
          inner.innerHTML =
            `<div class="dp-retry">Couldn't load the full setup — the list above is unaffected. ` +
            `<button type="button" class="dp-retry-btn">Retry</button></div>`;
          const b = inner.querySelector(".dp-retry-btn");
          if (b) b.addEventListener("click", () => { inner.innerHTML = ""; fillDetail(wrap); }, { once: true });
        });
      return;
    }
    // #51: copy-debug lives in the expanded panel (off the row). UI100 #52
    // (2026-10-20): it and the DEBUG field list render in debug mode only
    // (?debug, or Ctrl+Shift+D, whose re-render refills open panels).
    const copyBtn = `<button class="dp-copy row-copy-debug" data-sym="${esc(r.symbol)}" title="Copy this setup's raw data">` +
      `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg> Copy raw data</button>`;
    inner.innerHTML = detailHtml(r) +
      (isDebug() ? debugDetailHtml(r) + `<div class="dp-tools">${copyBtn}</div>` : "");
    inner.dataset.filled = "1";
    // UI100 #45: the narrative clamps to 3 lines; "more" shows only when the
    // clamp actually cut something (measured once laid out).
    requestAnimationFrame(() => fitWhyMore(inner));
  }

  // UI100 review (2026-10-20): "more" is measured on EVERY open and on every
  // layout change, not once at fill. Measured once, a panel filled at 1400px
  // and read at 390px (or a 1024→768 rotation) kept its 3-line clamp with no
  // "more", and closing + reopening could not fix it (dataset.filled skips the
  // refill). An opened narrative ("less") keeps its button whatever it measures.
  function fitWhyMore(inner) {
    const why = inner && inner.querySelector(".vk-why");
    const more = inner && inner.querySelector(".vk-more");
    if (!why || !more) return;
    more.hidden = !(why.scrollHeight > why.clientHeight + 1) && !why.classList.contains("is-open");
  }
  // Every OPEN panel, re-measured once per frame at most: wired ONCE at init
  // (window resize — which a rotation fires too — and late web-font loads),
  // never per render, so nothing accumulates (test/leaks.test.js).
  let _fitWhyQueued = false;
  function refitOpenWhy() {
    if (_fitWhyQueued) return;
    _fitWhyQueued = true;
    requestAnimationFrame(() => {
      _fitWhyQueued = false;
      document.querySelectorAll("#results .row-wrap.open > .detail-anim > .detail-inner").forEach(fitWhyMore);
    });
  }

  function priceStrip(r) {
    const openPct  = r.open_pct    != null ? ` <span class="pcell-pct ${pctCls(r.open_pct)}">${fmtPct(r.open_pct)}</span>`    : "";
    const currPct  = r.current_pct != null ? ` <span class="pcell-pct ${pctCls(r.current_pct)}">${fmtPct(r.current_pct)}</span>` : "";
    return `<div class="detail-prices">
      <div class="dp-cell"><span class="dp-lbl">Y Close</span><span class="dp-val">${fmtPrice(r.y_close)}</span></div>
      <div class="dp-cell"><span class="dp-lbl">Open</span><span class="dp-val">${fmtPrice(r.open)}${openPct}</span></div>
      <div class="dp-cell" title="Close of the last COMPLETED bar when the scan ran — not a live quote (the chart carries the live mark)"><span class="dp-lbl">Last close</span><span class="dp-val">${fmtPrice(r.price)}${currPct}</span></div>
      <div class="dp-cell"><span class="dp-lbl">Day</span><span class="dp-val ${pctCls(r.day_pct)}">${fmtPct(r.day_pct)}</span></div>
    </div>`;
  }

  // Hero trade card — full-color grade badge (left) + 4 key metrics (right).
  // Grade letter + score live in the badge; Entry / Stop / Target / R:R get
  // their own metric cells with colour-coded backgrounds for instant scanning.
  function heroStrip(r, cur, entry, stop, target, stopPct, targetPct) {
    const rrTxt  = r.rr == null ? "—" : r.rr.toFixed(1);
    const rrCls  = r.low_rr ? "low" : "";
    const rrUnit = r.rr == null ? "" : `<span class="dh-unit">:1</span>`;
    const sp = stopPct   != null && stopPct   !== "" ? Math.abs(+stopPct).toFixed(1)   : null;
    const tp = targetPct != null && targetPct !== "" ? Math.abs(+targetPct).toFixed(1) : null;
    const gColor    = GRADE_VAR[r.grade] || "var(--grade-c)";
    const scoreTxt  = r.score != null ? r.score : "—";
    const scoreMax  = r.score_max ? `/${r.score_max}` : "";
    return `<div class="detail-hero">
      <div class="dh-grade-block" style="--gc:${gColor};background:${gColor}">
        <span class="dh-grade-lbl">GRADE</span>
        <span class="dh-grade-val">${esc(r.grade)}</span>
        <span class="dh-score-val">${scoreTxt}${scoreMax}</span>
      </div>
      <div class="dh-metrics">
        <div class="dh-metric">
          <span class="dh-lbl">Entry</span>
          <span class="dh-val">${cur}${num(entry)}</span>
        </div>
        <div class="dh-metric dh-stop">
          <span class="dh-lbl">Stop</span>
          <span class="dh-val">${cur}${num(stop)}</span>
          ${sp ? `<span class="dh-sub neg">−${sp}%</span>` : ""}
        </div>
        <div class="dh-metric dh-target">
          <span class="dh-lbl">Target</span>
          <span class="dh-val">${cur}${num(target)}</span>
          ${tp ? `<span class="dh-sub pos">+${tp}%</span>` : ""}
        </div>
        <div class="dh-metric dh-rr">
          <span class="dh-lbl">R:R</span>
          <span class="dh-val ${rrCls}">${rrTxt}${rrUnit}</span>
        </div>
      </div>
    </div>`;
  }

  // Quiet metadata row shown below the hero in the detail panel.
  // Sector, market cap, sector-count — kept out of the row card for cleanliness.
  function metaBar(r) {
    const parts = [];
    if (r.sector) parts.push(`<span class="meta-item">${esc(r.sector)}</span>`);
    const rawMcap = mcapOf(r);
    const mcapTxt = fmtMcap(rawMcap);
    const capOld = mcapTxt ? capAge(r) : null;
    if (mcapTxt) parts.push(`<span class="meta-item">${mcapTxt} mkt cap${capOld ? ` <span class="meta-dim">(as of ${esc(capOld.date)})</span>` : ""}</span>`);
    if (r.sector_count > 1) parts.push(`<span class="meta-item accent-orange">${r.sector_count} setups in sector</span>`);
    return parts.length ? `<div class="detail-meta">${parts.join("")}</div>` : "";
  }

  // Render the scanner's r.chips for the legacy (non-VIVEK) detail panels. The
  // row card never shows these; its chips are vkBadges + warnings (rowChips).
  // Returns empty string if no chips.
  function chipsBar(r) {
    const all = r.chips || [];
    if (!all.length) return "";
    return `<div class="detail-chips">${all.map((c) =>
      `<span class="chip${c.startsWith("WEEKLY") ? " weekly" : ""}">${esc(c)}</span>`
    ).join("")}</div>`;
  }

  function debugDetailHtml(r) {
    const d = r.detail || {};
    const fields = [
      ["Score", `${r.score} / ${r.score_max}`],
      ["Grade", r.grade],
      ["R:R", r.rr],
      ["ATR", r.atr],
      ["ADX", r.adx],
      ["Regime", r.market_regime],
      ["Entry", r.entry],
      ["Stop", r.stop],
      ["Target", r.target],
      ["Momentum", d.mom_val],
      ["Squeeze", d.sq_state],
      ["BB Mid", d.bb_mid],
      ["Volume ratio", d.volume_ratio],
      ["Chips", (r.chips || []).join(", ")],
    ].filter(([, v]) => v != null && v !== "");
    const rows = fields.map(([k, v]) =>
      `<div class="dbg-row"><span class="dbg-k">${esc(k)}</span><span class="dbg-v">${esc(String(v))}</span></div>`
    ).join("");
    return `<div class="debug-panel"><div class="dbg-title">DEBUG</div>${rows}</div>`;
  }

  // Audit H1 (2026-12-02): plan constants the bot publishes in
  // bot_rules.json (scanner/run.py: min_rr = VIVEK_BOT_MIN_RR, tp_scale =
  // VIVEK_TP_SCALE_*) are READ, not retyped (CLAUDE.md rule 3). The literals
  // below are the offline fallback only, used until/unless the rules load.
  const MIN_RR_FALLBACK = 1.5;
  function applyPublishedRules(rules) {
    if (!rules || typeof rules !== "object") return;
    const mr = +rules.min_rr;
    if (rules.min_rr != null && isFinite(mr) && mr > 0) state.pubMinRR = mr;
    const ts = rules.tp_scale;
    const okScale = (a) => Array.isArray(a) && a.length === 3 && a.every((x) => typeof x === "number" && isFinite(x) && x >= 0);
    if (ts && typeof ts === "object") {
      state.pubScale = { long: okScale(ts.long) ? ts.long.slice() : null,
                         short: okScale(ts.short) ? ts.short.slice() : null };
    }
  }
  const pubMinRR = () => (state.pubMinRR > 0 ? state.pubMinRR : MIN_RR_FALLBACK);
  const pubScale = (isLong) => (state.pubScale && state.pubScale[isLong ? "long" : "short"]) || null;

  // ── VIVEK (5.0 style) detail — Entry / SL / TP1 / TP2 / TP3 front & centre ──
  function detailHtmlVivek(r) {
    const cur = state.cur;
    const d = r.detail || {};
    const isLong = r.dir !== "SHORT";
    // Audit H1: the ladder's fallback scale is bot_rules.json's published
    // tp_scale (VIVEK_TP_SCALE_*) when the deck has read it; the literal is
    // only the offline fallback (equal to config today; its 10% runner is by
    // design).
    const pub = { scale: pubScale(isLong) };
    const scale = (r.scale || d.scale || pub.scale || [0.25, 0.50, 0.15]).map((x) => Math.round(x * 100));
    const tfTxt = r.level_tf === "weekly" ? "Weekly 200 SMA" : r.level_tf === "3d" ? "3-Day 200 SMA" : "H4 200 SMA";
    const pctFrom = (v) => (r.entry ? ((v - r.entry) / r.entry) * 100 : 0);
    const sgn = (v) => signedPct(v, 1, "−");
    const chartHref = deckHref(r.symbol);
    // "Silver, also lead and zinc": only for a name that digs more than one thing
    // (the pill on the row above already says the main one).
    const also = window.VivekSector ? window.VivekSector.more(state.market, r.symbol) : "";

    // How long ago was this scan? (helps judge whether the price is actionable)
    const scanAge = () => {
      const g = state.data && state.data.generated_at;
      if (!g) return "";
      const mins = Math.max(0, Math.round((Date.now() - new Date(g).getTime()) / 60000));
      const txt = mins < 60 ? `${mins}m ago` : mins < 1440 ? `${Math.round(mins / 60)}h ago` : `${Math.round(mins / 1440)}d ago`;
      // Weekday-aware (Lane A): >24h is a weekend on Sat/Sun, not a fault.
      const stale = rowScanStale(g, state.market);
      return `<span class="vk-fresh${stale ? " stale" : ""}" title="When this setup was last scanned">⟳ scanned ${txt}</span>`;
    };

    // 5.0 trade checklist — the mechanical criteria, pass/fail at a glance.
    const reactClean = r.reaction === "bounce" || r.reaction === "reject";
    const struct = d.structure != null ? d.structure : 0;
    const nStruct = d.structural_tps != null ? d.structural_tps : 0;
    const minRR = pubMinRR();
    const rrOk = (r.rr || 0) >= minRR;
    // Backlog #6: pass/fail as compact inline chips — the note rides in the
    // tooltip instead of a third column, so six criteria read in one glance.
    const chk = (ok, label, note) =>
      `<span class="vk-chk ${ok ? "ok" : "no"}" title="${esc(note)}">` +
      `<b>${ok ? "✓" : "✕"}</b> ${label}</span>`;
    const checklist = [
      chk(true, "200 SMA level", r.level_tf === "weekly" ? "Weekly (strongest)" : r.level_tf === "3d" ? "3-Day" : "H4 / daily proxy"),
      chk(!!r.at_level, "At the level", r.at_level ? "price on the SMA" : "still approaching"),
      chk(reactClean, "Clean reaction", r.reaction === "bounce" ? "bounced" : r.reaction === "reject" ? "rejected" : "no clear turn yet"),
      chk(struct >= 0.5, "Structure", struct >= 0.8 ? "clean" : struct >= 0.5 ? "workable" : "thin"),
      chk(rrOk, `R:R ≥ ${minRR}`, `${(r.rr || 0).toFixed(2)} to TP2`),
      chk(nStruct > 0, "Real targets", nStruct > 0 ? `${nStruct}/3 at structure` : "R-multiples only"),
    ].join("");

    // Backlog #5: HORIZONTAL trade ladder — Stop → Entry → TP1 → TP2 → TP3
    // as cells reading left to right in trade order (both directions), each
    // with its %-from-entry and the scale-out note.
    const cell = (key, label, val, cls, sub) => `
      <div class="vk-cell vk-${cls}" title="${esc(label)}">
        <span class="vk-cell-key">${key}</span>
        <span class="vk-cell-price num">${cur}${num(val)}</span>
        <span class="vk-cell-sub">${sub}</span>
      </div>`;
    const ladder = [
      cell("SL",  "Stop loss",     r.stop,  "sl",    `${sgn(pctFrom(r.stop))} · risk ${cur}${num(r.risk)}`),
      cell("IN",  "Entry",         r.entry, "entry", `${tfTxt} reaction`),
      cell("TP1", "Take profit 1", r.tp1,   "tp",    `${sgn(pctFrom(r.tp1))} · book ${scale[0]}% · SL → BE`),
      cell("TP2", "Take profit 2", r.tp2,   "tp",    `${sgn(pctFrom(r.tp2))} · book ${scale[1]}% · SL → TP1`),
      cell("TP3", "Take profit 3", r.tp3,   "tp",    `${sgn(pctFrom(r.tp3))} · book ${scale[2]}%`),
    ];

    // UX top-10 #4: the plan at a glance — a PROPORTIONAL price axis. The cell
    // ladder below reads in trade order but its cells are equidistant; this bar
    // places SL / Entry / TPs at their TRUE relative prices with a "last close"
    // marker, so one glance answers "how far is the entry, and what's the
    // shape of the trade?" Pure CSS positioning — no canvas, no lib.
    // (UI100 #46, 2026-10-20: the mini R:R bar + "1 : 3.0 · entry +0.0% from
    // here" line under it went — the hero's R:R and this axis say both.)
    const axisHTML = (() => {
      const lv = [r.stop, r.entry, r.tp1, r.tp2, r.tp3].filter((x) => x != null && isFinite(x));
      if (lv.length < 3 || r.entry == null || r.stop == null) return "";
      const now = (r.price != null && isFinite(r.price)) ? r.price : null;
      const lo = Math.min(...lv, now != null ? now : Infinity);
      const hi = Math.max(...lv, now != null ? now : -Infinity);
      const span = hi - lo || 1;
      const X = (p) => Math.max(0, Math.min(100, ((p - lo) / span) * 100));
      const seg = (a, b, cls) => {
        const l = Math.min(X(a), X(b)), w = Math.abs(X(b) - X(a));
        return `<span class="vk-axis-seg ${cls}" style="left:${l.toFixed(1)}%;width:${w.toFixed(1)}%"></span>`;
      };
      // Labels that land within 7% of one already placed overprinted each
      // other ("TP2" over "TP3"). Place them by priority — IN, SL, then the
      // TPs in order — and draw a later one's tick without its label; the
      // tick keeps its title, and the cell ladder below names every level.
      const placed = [], quiet = new Set();
      [[r.entry, "IN"], [r.stop, "SL"], [r.tp1, "TP1"], [r.tp2, "TP2"], [r.tp3, "TP3"]].forEach(([p, lbl]) => {
        if (p == null || !isFinite(p)) return;
        const x = X(p);
        if (placed.every((q) => Math.abs(q - x) >= 7)) placed.push(x);
        else quiet.add(lbl);
      });
      const tick = (p, lbl, cls) => p == null ? "" :
        `<span class="vk-axis-tick ${cls}" style="left:${X(p).toFixed(1)}%" title="${esc(lbl)} ${esc(cur)}${num(p)}"><i></i>${quiet.has(lbl) ? "" : esc(lbl)}</span>`;
      return `<div class="vk-axis" aria-label="Plan levels relative to the last completed close at scan time">
        <div class="vk-axis-track">
          ${seg(r.stop, r.entry, "risk")}${seg(r.entry, r.tp3 != null ? r.tp3 : (r.tp2 != null ? r.tp2 : r.tp1), "reward")}
          ${tick(r.stop, "SL", "sl")}${tick(r.entry, "IN", "in")}${tick(r.tp1, "TP1", "tp")}${tick(r.tp2, "TP2", "tp")}${tick(r.tp3, "TP3", "tp")}
          ${now != null ? `<span class="vk-axis-now" style="left:${X(now).toFixed(1)}%" title="Last close (completed bar at scan time) ${cur}${num(now)}"></span>` : ""}
        </div>
      </div>`;
    })();

    // UX-20 #12: YOUR size for this exact setup — same gbs:mysize-* store the
    // chart page's My-size box saves, so it's set once and appears on every
    // expanded row. Unset → a one-time inline mini-form (saved on input, the
    // delegated listener below computes live); set → units/notional/1R line.
    // UI100 #48: one compact line under the ladder, no dashed box.
    const sizeHTML = (() => {
      if (r.entry == null || r.stop == null || !(Math.abs(r.entry - r.stop) > 0)) return "";
      // B10: guarded — a blocked storage must cost the size line, not the panel.
      let acct = 0, riskP = 1;
      try {
        acct = +(localStorage.getItem("gbs:mysize-acct") || 0);
        riskP = +(localStorage.getItem("gbs:mysize-risk") || 1);
      } catch (_) { acct = 0; riskP = 1; }
      const set = acct > 0 && riskP > 0;
      // S5 (owner ruling 2026-12-02): the account figure is A$ (the chart's
      // My-size box stores the same number, labelled A$ there too); a US$ row
      // converts it at the published AUD/USD with a caption (sizeCalcText).
      const inner = set
        ? `<span class="vk-size-out">${sizeCalcText(acct, riskP, Math.abs(r.entry - r.stop), r.entry, cur)}</span>`
        : `<span class="vk-size-hint">Your size:</span>` +
          `<label>acct A$<input class="vk-size-in" data-k="acct" type="number" inputmode="decimal" min="0" step="100" placeholder="10000"></label>` +
          `<label>risk <input class="vk-size-in" data-k="risk" type="number" inputmode="decimal" min="0.1" max="5" step="0.1" value="1">%</label>` +
          `<span class="vk-size-out"></span>`;
      return `<div class="vk-size" data-entry="${numAttr(r.entry)}" data-stop="${numAttr(r.stop)}" title="${set
        ? "Sized from the account + risk saved in the chart page's My-size box (gears the whole site) — edit it on any chart."
        : "Size every setup — set once. Saved on this device only; the chart page's My-size box shares the same values."}">💰 ${inner}</div>`;
    })();

    // The chances of this plan's shape (2026-12-25), and what a high one means.
    // One that failed its test on a market is not in the file (config.ODDS_SHOWN),
    // so a coin with a near stop says nothing of TP1 and an ASX plan with a far one
    // only its win. The two places it ran high say so. system.html section 8 has
    // the tests behind them.
    const oddsHTML = (() => {
      const o = r.odds || {};
      const said = [[o.w, "make money"], [o.t, "reach TP1"], [o.s, "hit the stop first"]].filter(([v]) => near5(v) != null)
        .map(([v, what]) => `<b>${near5(v) || "under 3"}</b> ${what}`);
      if (!said.length) return "";
      return `<p class="vk-odds">Of 100 trades like this, bought at the last close, about ${said.join(", ").replace(/, (?=[^,]*$)/, " and ")} inside 28 days. ` +
        `<span class="vk-odds-note">A high win chance means TP1 is already close: more wins, but smaller ones, and no more money in the test. ` +
        `${state.market === "crypto" ? (o.t == null ? "On coins with a stop this close the win number has run about 4 too high and the stop number about 5 too low. " : "On coins the win number has run about 4 too high. ")
          : state.market !== "asx" ? "" : o.t == null ? "With a stop this far away on the ASX it has run about 6 too high. " : "A broker's minimum fee can eat them. "}` +
        `<a href="system.html#backtest">How it was tested</a></span></p>`;
    })();

    // UI100 (2026-10-20): #43 the duplicate grade box left (the row right above
    // shows grade + score), #44 the bottom tag row (it repeated the checklist)
    // and #47 the boilerplate risk note went; #45 the narrative clamps to three
    // lines with "more"; #49 View chart / Copy plan are one .vk-actions pair
    // (full width on a phone).
    return `<div class="row-detail vk-detail">
      <div class="vk-hero">
        <div class="vk-hero-top">
          <span class="vk-dir ${isLong ? "dir-long" : "dir-short"}">${isLong ? "LONG" : "SHORT"}</span>
          ${also ? `<span class="vk-tf-chip vk-also">${esc(also)}</span>` : ""}
          <span class="vk-tf-chip">${tfTxt}${r.confluence ? " · W+H4 confluence" : ""}</span>
          ${r.headline_tf && r.headline_tf !== "1D"
            ? `<span class="vk-tf-chip" title="Entry/SL/TP and R:R shown are the ${esc(r.headline_tf)} plan — the timeframe the trigger armed on (and the one the bot trades)">${esc(r.headline_tf)} PLAN</span>` : ""}
          ${tfDotsText(r) ? `<span class="vk-tf-chip vk-tf-states" title="Plan state on each timeframe (the row's three dots)">${esc(tfDotsText(r))}</span>` : ""}
          ${proxyDetailChip(r)}
          ${convictionCells(r).map((cell) => {
            // Owner item 10 (2026-11-02): each bot cell this row fires, with
            // the cell's own live record -- where a phone (no hover) reads it.
            const note = cellRecordNote(cell, true);
            return note ? `<span class="vk-tf-chip vk-cellrec" title="How the trades of this kind the bot has closed went, under the rules it is on now. Trades closed by hand are left out">${esc(note)}</span>` : "";
          }).join("")}
          <span class="vk-rr">${r.rr_text || (r.rr + ":1")} <span class="vk-rr-sub">to TP2</span></span>
          ${scanAge()}
          <div class="vk-actions">
            <a class="vk-chart-btn" href="${chartHref}">View chart →</a>
            <button class="vk-chart-btn vk-copy-btn" type="button" data-copyplan="${esc(r.symbol)}"
              title="Copy this plan as one line of text — entry, SL, TPs, R:R">⧉ Copy plan</button>
          </div>
        </div>
        ${r.analysis ? `<p class="vk-why">${esc(r.analysis)}</p>` +
          `<button class="vk-more" type="button" aria-expanded="false" hidden>more</button>` : ""}
      </div>

      ${axisHTML}
      <div class="vk-ladder vk-ladder-h">${ladder.join("")}</div>
      ${oddsHTML}
      ${sizeHTML}

      <div class="vk-checklist-wrap">
        <div class="vk-section-lbl">5.0 checklist</div>
        <div class="vk-checks">${checklist}</div>
      </div>
    </div>`;
  }

  function detailHtml(r) {
    const stype = (r.detail || {}).setup_type;
    if (stype === "vivek") return detailHtmlVivek(r);
    if (stype === "reversal" || stype === "spec") return detailHtmlReversal(r);
    if (stype === "googy") return detailHtmlGoogy(r);
    const d = r.detail || {};
    const cur = state.cur;
    const lvl = (label, val, pct, cls) =>
      `<div class="dl-row"><span class="dl-label ${cls || ""}">${label}</span>
        <span class="dl-val">${cur}${num(val)}</span>
        <span class="dl-pct ${pct >= 0 ? "pct-up" : "pct-down"}">${fmtPct(pct)}</span></div>`;
    const ladder = (state.data.ema_periods || []).map((p, i, a) =>
      `<span class="el-ema" style="color:${EMA_COLOR[p]}">${p}</span>${i < a.length - 1 ? '<span class="el-gt">›</span>' : ""}`).join("");
    const fast = (d.fast_levels || []).map((f) =>
      `<div class="fl-row"><span class="fl-label">${f.label} <span class="fl-ema" style="color:${EMA_COLOR[f.ema]}">· EMA ${f.ema}</span></span>
        <span class="fl-val">${cur}${num(f.value)}</span><span class="fl-pct ${f.pct >= 0 ? "pct-up" : "pct-down"}">${fmtPct(f.pct)}</span></div>`).join("");
    const st = d.structure || {};
    const trend = st.trend || "";
    const trendCls = trend.includes("Up") ? "green" : trend.includes("Down") ? "pct-down" : "muted";
    const series = (arr) => (arr || []).map((v) => `${cur}${num(v)}`).join(" → ");

    return `<div class="row-detail">
      ${heroStrip(r, cur, r.entry, r.stop, r.target, r.stop_pct, r.p2_pct)}
      ${chipsBar(r)}
      ${metaBar(r)}
      <div class="rd-analysis"><p>${esc(r.analysis || "")}</p></div>
      ${priceStrip(r)}

      <div class="rd-group">
        <div class="rd-section">Key levels</div>
        <div class="rd-levels">
          ${lvl("Swing low", d.swing_low, d.swing_low_pct, "red")}
          ${lvl("EMA 55", d.ema55, d.ema55_pct)}
          ${lvl("EMA 89", d.ema89, d.ema89_pct)}
          ${lvl("Swing high", d.swing_high, d.swing_high_pct, "green")}
        </div>
        <div class="rd-trail">
          <span class="rd-trail-label">Trailing stop</span>
          <span class="rd-trail-val">${cur}${num(d.trailing_stop)}</span>
          <span class="rd-trail-note">${d.trailing_label || ""}</span>
          <span class="dl-pct ${d.trailing_pct >= 0 ? "pct-up" : "pct-down"}">${fmtPct(d.trailing_pct)}</span>
        </div>
      </div>

      <div class="rd-group">
        <div class="rd-section">Trend &amp; structure
          <span class="rd-section-note ${d.ema_aligned ? "green" : "muted"}">${d.ema_aligned ? "Aligned ✓" : "Not aligned"}</span>
          ${d.ema_spread_pct == null ? "" : `<span class="rd-section-note">${d.ema_spread_pct}% spread</span>`}</div>
        <div class="rd-ladder">${ladder}</div>
        <div class="rd-fast">${fast}</div>
        <div class="rd-volume rd-volume-bare">
          <span class="rd-k">Volume</span>
          <span class="rd-vol ${d.volume_expanding ? "green" : ""}">${d.volume_ratio == null ? "\u2014" : `${d.volume_ratio}× ${d.volume_expanding ? "Expanding" : "Normal"}`}</span>
          <span class="rd-vol-note">${fmtK(d.volume_today)} today vs ${fmtK(d.volume_avg)} avg</span>
        </div>
        <div class="rd-structure">
          <span class="rd-k">Structure</span> <span class="${trendCls}">${trend}</span>
          <div class="rd-swings"><span class="muted">Swing highs:</span> ${series(st.swing_highs)}
            <span class="muted" style="margin-left:18px">Swing lows:</span> ${series(st.swing_lows)}</div>
        </div>
      </div>
    </div>`;
  }

  function detailHtmlReversal(r) {
    const d = r.detail || {};
    const cur = state.cur;
    const sma = (p, val, pct) =>
      `<div class="dl-row"><span class="dl-label" style="color:${SMA_COLOR[p]}">SMA ${p}</span>
        <span class="dl-val">${cur}${num(val)}</span>
        <span class="dl-pct ${pct >= 0 ? "pct-up" : "pct-down"}">${fmtPct(pct)}</span></div>`;
    const st = d.structure || {};
    const trend = st.trend || "";
    const trendCls = trend.includes("Up") ? "green" : trend.includes("Down") ? "pct-down" : "muted";
    const series = (arr) => (arr || []).map((v) => `${cur}${num(v)}`).join(" → ");

    return `<div class="row-detail">
      ${heroStrip(r, cur, r.entry, r.stop, r.target, r.stop_pct, r.p2_pct)}
      ${chipsBar(r)}
      ${metaBar(r)}
      <div class="rd-analysis"><p>${esc(r.analysis || "")}</p></div>
      ${priceStrip(r)}

      <div class="rd-group">
        <div class="rd-section">Moving averages</div>
        <div class="rd-levels">
          ${sma(9, d.sma9, d.sma9_pct)}${sma(26, d.sma26, d.sma26_pct)}
          ${sma(43, d.sma43, d.sma43_pct)}${sma(200, d.sma200, d.sma200_pct)}
        </div>
      </div>

      <div class="rd-group">
        <div class="rd-section">Momentum &amp; volume</div>
        <div class="rd-volume rd-volume-bare">
          <span class="rd-k">RSI 14</span>
          <span class="rd-vol ${d.rsi_up ? "green" : ""}">${d.rsi} ${d.rsi_up ? "↑ rising" : "flat"}</span>
          <span class="rd-vol-note">signal MA ${d.rsi_ma}</span>
        </div>
        <div class="rd-volume rd-volume-bare">
          <span class="rd-k">Volume</span>
          <span class="rd-vol ${d.volume_surge ? "green" : ""}">${d.volume_ratio}× ${d.volume_surge ? "Surge" : "Normal"}</span>
          <span class="rd-vol-note">${fmtK(d.volume_today)} today vs ${fmtK(d.volume_avg)} avg</span>
        </div>
        <div class="rd-volume rd-volume-bare">
          <span class="rd-k">Base</span>
          <span class="rd-vol">${d.off_high_pct}% off 1-year high</span>
          <span class="rd-vol-note">base high ${cur}${num(d.base_high)}${d.broken ? " · broken ✓" : ""}</span>
        </div>
        <div class="rd-trail">
          <span class="rd-trail-label">Trailing stop</span>
          <span class="rd-trail-val">${cur}${num(d.trailing_stop)}</span>
          <span class="rd-trail-note">${d.trailing_label || ""}</span>
          <span class="dl-pct ${d.trailing_pct >= 0 ? "pct-up" : "pct-down"}">${fmtPct(d.trailing_pct)}</span>
        </div>
        <div class="rd-structure">
          <span class="rd-k">Structure</span> <span class="${trendCls}">${trend}</span>
          <div class="rd-swings"><span class="muted">Swing highs:</span> ${series(st.swing_highs)}
            <span class="muted" style="margin-left:18px">Swing lows:</span> ${series(st.swing_lows)}</div>
        </div>
      </div>
    </div>`;
  }

  function detailHtmlGoogy(r) {
    const d = r.detail || {};
    const cur = state.cur;
    const smRow = (p, val, pct, color) =>
      val != null
        ? `<div class="dl-row"><span class="dl-label" style="color:${color}">SMA ${p}</span>
            <span class="dl-val">${cur}${num(val)}</span>
            <span class="dl-pct ${pct >= 0 ? "pct-up" : "pct-down"}">${fmtPct(pct)}</span></div>`
        : "";
    const volCls = d.volume_ratio >= 2.5 ? "green" : d.volume_ratio >= 1.5 ? "accent-orange" : "";
    const boPct = d.bo_pct != null ? `+${d.bo_pct.toFixed(1)}%` : "—";
    const boLabel = d.bo_pct >= 7 ? "Surge" : d.bo_pct >= 3 ? "Strong" : "Clean";
    const rsiNum = d.rsi != null ? d.rsi.toFixed(1) : "—";
    const rsiCls = d.rsi >= 60 ? "green" : d.rsi >= 50 ? "accent-orange" : "";
    const rsiNote = d.rsi >= 60 ? "Strong momentum" : "Positive momentum";
    const freshBars = d.bars_since_high != null ? d.bars_since_high : "—";
    const freshNote = d.bars_since_high <= 2 ? "Very fresh" : d.bars_since_high <= 5 ? "Recent" : "Older";
    const freshCls = d.bars_since_high <= 2 ? "green" : d.bars_since_high <= 5 ? "accent-orange" : "";
    const comprNote = d.compression ? `ATR ${d.atr_before_rel}% → ${d.atr_now_rel}% · coiling` : `ATR ${d.atr_now_rel || "—"}% · no contraction`;
    const comprCls = d.compression ? "green" : "muted";
    const adxVal = d.adx != null ? d.adx.toFixed(1) : "—";
    const adxCls = d.adx_strong && d.adx_rising ? "green" : d.adx_strong ? "accent-orange" : "";
    const adxNote = d.adx_strong && d.adx_rising ? "Strong + rising" : d.adx_strong ? "Strong (flat)" : "Below threshold";

    return `<div class="row-detail">
      ${heroStrip(r, cur, r.entry, r.stop, r.target, r.stop_pct, r.p2_pct)}
      ${chipsBar(r)}
      ${metaBar(r)}
      <div class="rd-analysis"><p>${esc(r.analysis || "")}</p></div>
      ${priceStrip(r)}

      <div class="rd-group">
        <div class="rd-section">Breakout quality</div>
        <div class="rd-levels">
          <div class="dl-row"><span class="dl-label green">Range high (breakout level)</span>
            <span class="dl-val">${cur}${num(d.range_high)}</span>
            <span class="dl-pct pct-up">${boPct} above · ${boLabel}</span></div>
          <div class="dl-row"><span class="dl-label red">Range low / stop zone</span>
            <span class="dl-val">${cur}${num(d.range_low)}</span>
            <span class="dl-pct muted">${d.consol_bars || "—"} bar base · ${d.range_span_pct || "—"}% range</span></div>
          <div class="dl-row"><span class="dl-label ${freshCls}">Freshness</span>
            <span class="dl-val">${freshBars} bar${freshBars === 1 ? "" : "s"} ago</span>
            <span class="dl-pct ${freshCls}">${freshNote}</span></div>
          <div class="dl-row"><span class="dl-label ${comprCls}">Volatility compression</span>
            <span class="dl-val">${d.compression ? "Yes" : "No"}</span>
            <span class="dl-pct muted">${comprNote}</span></div>
        </div>
        <div class="rd-trail">
          <span class="rd-trail-label">Trailing stop</span>
          <span class="rd-trail-val">${cur}${num(d.trailing_stop)}</span>
          <span class="rd-trail-note">${d.trailing_label || ""}</span>
          <span class="dl-pct ${d.trailing_pct >= 0 ? "pct-up" : "pct-down"}">${fmtPct(d.trailing_pct)}</span>
        </div>
      </div>

      <div class="rd-group">
        <div class="rd-section">Moving averages</div>
        <div class="rd-levels">
          ${smRow(20, d.sma20, d.sma20_pct, "#4d9fff")}
          ${smRow(50, d.sma50, d.sma50_pct, "#a78bfa")}
        </div>
      </div>

      <div class="rd-group">
        <div class="rd-section">Momentum &amp; volume</div>
        <div class="rd-volume rd-volume-bare">
          <span class="rd-k">RSI 14</span>
          <span class="rd-vol ${rsiCls}">${rsiNum}</span>
          <span class="rd-vol-note">${rsiNote}</span>
        </div>
        <div class="rd-volume rd-volume-bare">
          <span class="rd-k">Volume</span>
          <span class="rd-vol ${volCls}">${d.volume_ratio != null ? d.volume_ratio.toFixed(1) : "—"}×</span>
          <span class="rd-vol-note">${fmtK(d.volume_today)} today vs ${fmtK(d.volume_avg)} avg</span>
        </div>
        <div class="rd-volume rd-volume-bare">
          <span class="rd-k">ADX 14</span>
          <span class="rd-vol ${adxCls}">${adxVal}</span>
          <span class="rd-vol-note">${adxNote}</span>
        </div>
      </div>
    </div>`;
  }

  // ----------------------------------------------------------- list build
  // `tab` = the grade tab to list (renderRows passes the one tabNow() shows).
  function buildList(tab, over) {
    const all = (state.data && state.data.results) || [];
    // Watch tab: B/C for the daily scanners; B+/WATCH for VIVEK.
    const grades = TAB_GRADES[tab || state.tab] || TAB_GRADES.watch;
    const list = filterRows(all.filter((r) => grades.includes(r.grade)), over);
    return sortRows(list.slice(), state.sort, sortDirOf());
  }
  // ONE filter for the list and for the numbers on the buttons (2026-12-22).
  // The numbers used to be counts of their own, over longs AND shorts, above a
  // list that opens on Longs ("Retest 133" left 52 rows). A button's number is
  // now the rows this function keeps with that button on and the others as they
  // stand, over the three grade tabs: `over` names the one taken as pressed.
  function filterRows(rows, over) {
    const v = Object.assign({ entry: state.vkEntry, recent: state.vkRecent, high: state.vkHighConv,
      dir: state.vkDir, confl: state.vkConfl, atLevel: state.vkAtLevel, sector: state.vkSector && sectorOn() }, over);
    let list = (rows || []).filter(Boolean);
    // One sector, by the word on the row. First: the cheapest test, and the
    // toolbar's menu asks for a count per word.
    if (v.sector) {
      list = list.filter((r) => sectorWord(r) === v.sector);
    }
    // The scan is always VIVEK now, so these apply purely on their toggle state
    // (no `mode` gate — a stale persisted mode must never disable them).
    // Entry-type filter (200 SMA interaction) — union of selected types.
    if (v.entry && v.entry.size) {
      list = list.filter((r) => (r.entry_types || []).some((t) => v.entry.has(t)));
    }
    // Direction — Longs / Shorts (null = both). Combines (AND) with the rest.
    if (v.dir) {
      list = list.filter((r) => r.dir === v.dir);
    }
    // "Bot cells" — armed A/A+ in one of the bot's entry cells.
    if (v.high) {
      list = list.filter(isHighConviction);
    }
    // Deck pills (Wave 3): multi-lens alignment / at-the-level. View filters
    // only — no signal logic; same data the retired banner strips showed.
    if (v.confl) {
      list = list.filter((r) => {
        const ci = state.confl && state.confl.of(r.symbol);
        return ci && ci.side === (String(r.dir || "LONG").toUpperCase() === "SHORT" ? "short" : "long");
      });
    }
    if (v.atLevel) {
      list = list.filter((r) => r.at_level);
    }
    // "Triggered recently" — only setups that just moved. Last, because it is
    // the dearest test per row (date maths) and every button number runs it.
    if (v.recent) {
      list = list.filter(triggeredRecently);
    }
    return list;
  }
  // The lenses Multi-lens could not read this time, in words ("PhaseMap and
  // Specs"); "" when it read them all, or is still reading.
  function lensLost() {
    return ((state.confl && state.confl.missing) || []).join(", ").replace(/, (?=[^,]*$)/, " and ");
  }
  // The number on a button: the rows it leaves (`count` = another way to count
  // them). Where Multi-lens is part of it the lens files decide how much is
  // known: "…" until they are here; with one that could not be read, the rows
  // found are a floor ("5+") and none found is "–", never 0. A number that file
  // cannot change (no row left to ask it about) stays a plain number.
  function rowsLeft(rows, over, count = (l) => l.length) {
    const n = (more) => count(filterRows(rows, Object.assign({}, over, more)));
    if (!state.vkConfl && !(over && over.confl)) return n();
    if (!state.confl) return "…";
    const found = n();
    return !lensLost() || found === n({ confl: false }) ? found : found ? `${found}+` : "–";
  }

  // CANONICAL NULL-LAST SORT (audit B17, 2026-12-02). The old comparators
  // folded null/NaN into 0 and flipped direction with a whole-list
  // reverse(), so with M.C / PRICE / R:R ascending every unknown sat ABOVE the
  // real values, and the SECTOR sort's "~" sentinel collated BEFORE letters,
  // putting sector-less rows first. Missing values now sort LAST in BOTH
  // directions; the direction is an argument, never a reverse().
  const { cmpNullLast } = VivekUtil;   // the one null-last comparator (js/util.js)
  // A chance in 100, as printed: to the nearest 5. It moves a point or two
  // overnight, so a finer figure would claim more than it knows (2026-12-25).
  const near5 = (v) => (v == null || !isFinite(+v) ? null : Math.round(+v / 5) * 5);
  // A numeric column value, or null when there is none (null / "" / junk).
  const numKey = (v) => (v == null || v === "" || !isFinite(+v) ? null : +v);
  // The SECTOR sort/group key: a blank, an unmapped sector or a placeholder
  // ("~", "—", "-") is NO sector (null), so it sorts last and groups as OTHER.
  const sectorSortKey = (r) => {
    const t = sectorWord(r) || (r && r.sector != null ? String(r.sector).trim() : "");
    return !t || t === "~" || t === "—" || t === "-" || t === "–" ? null : t;
  };
  // Pure: sorts `list` in place by one column and returns it. `dirName` is
  // "asc" | "desc". Grade bucket and product tier stay the deliberate
  // primary keys of the SCORE sort (deckOrder) and the sector sort's
  // in-group order stays best-grade/score first whatever the direction.
  function sortRows(list, s, dirName) {
    const dir = dirName === "asc" ? 1 : -1;
    if (s === "price") list.sort((a, b) => cmpNullLast(numKey(a.price), numKey(b.price), dir));
    else if (s === "rr") list.sort((a, b) => cmpNullLast(numKey(a.rr), numKey(b.rr), dir));
    // An unknown cap reads 0 from mcapOf — missing, not the smallest cap.
    else if (s === "mcap") list.sort((a, b) => cmpNullLast(mcapOf(a) > 0 ? mcapOf(a) : null, mcapOf(b) > 0 ? mcapOf(b) : null, dir));
    // ODDS (2026-12-25): the chance of making money, as the row prints it.
    // Equal chances keep the SCORE order; a row with no odds sorts last.
    else if (s === "odds") list.sort((a, b) =>
      cmpNullLast(near5((a.odds || {}).w), near5((b.odds || {}).w), dir) || deckOrder(numKey)(a, b));
    else if (s === "az") list.sort((a, b) => cmpNullLast(a.symbol == null ? null : String(a.symbol), b.symbol == null ? null : String(b.symbol), dir));
    // UX-20 #18: sector view — group the tape by sector (best grade/score first
    // inside each), so rotation reads at a glance; renderRows adds the headers.
    else if (s === "sector") list.sort((a, b) =>
      cmpNullLast(sectorSortKey(a), sectorSortKey(b), dir) ||
      (GRADE_RANK[a.grade] - GRADE_RANK[b.grade]) || cmpNullLast(numKey(a.score), numKey(b.score), -1));
    else list.sort(deckOrder(numKey, dir));
    return list;
  }

  // DECK ORDER (Lane A, 2026-08-16). Grade first, then REAL NAMES ABOVE
  // PRODUCTS inside that grade, then score. Measured at head the day this
  // shipped: 55 of 107 ASX A+ rows were ETFs/funds/REITs, and SEVEN OF THE TOP
  // EIGHT by score were products (SNAS, USD, MQDB, IUSG, 1GOV, UTIP) — so the
  // first screenful of the hunt surface was almost entirely instruments the
  // bot cannot trade and most CFD brokers do not list.
  //
  // DISPLAY ONLY, and the list of what does NOT move is the point: no grade,
  // no score, no count, no pill, no filter, no dimming rule and nothing the
  // bot reads changes. Products keep their grade and stay in the list; they
  // queue below real names of the SAME grade. It reuses `isFundReit` — the
  // predicate the counts already use — rather than adding a second heuristic
  // that could drift away from it.
  //
  // B17 (2026-12-02): the direction flips the SCORE / R:R comparison only —
  // grade bucket and product tier stay first whatever the arrow says — and a
  // missing score or R:R sorts last both ways (cmpNullLast). `dir` -1 = the
  // natural best-first order (the default).
  const deckOrder = (n, dir = -1) => (a, b) =>
    (GRADE_RANK[a.grade] - GRADE_RANK[b.grade]) ||
    ((isFundReit(a) ? 1 : 0) - (isFundReit(b) ? 1 : 0)) ||
    cmpNullLast(n(a.score), n(b.score), dir) || cmpNullLast(n(a.rr), n(b.rr), dir);

  // VIVEK entry-type filter chips (200 SMA interaction). Shows live counts so
  // the user can read market behaviour: how many setups are reclaiming /
  // retesting / breaking structure at the level. Multi-select; "All" clears.
  // Labels are compact so the merged toolbar keeps its single line (backlog
  // #1) — the full wording lives in each chip's tooltip.
  const VK_ENTRY = [
    ["reclaim", "Reclaim", "Reclaim after rejection — close back above 200 SMA after rejection"],
    ["retest",  "Retest",  "Retest + confirmation"],
    ["break",   "Break",   "Break of small structure near 200 SMA"],
  ];
  // (The green / amber / red dots on these three went on 25 Dec 2026: they came
  // from a smaller replay without the 28-day clock and changed colour with nearly
  // every monthly run, and the study of that day found no kind of setup that
  // pays best.)
  // UI100 #100 (2026-10-20): the book and the rules come through nav.js's
  // shared loader (window.VivekBook, REFINE200 #68), so a deck load reads each
  // file ONCE (it read the book twice and the rules three times). nav.js is
  // deferred, so it runs after this script: the first read waits for it. A
  // page without the loader falls back to a plain timed fetch. `opts` is the
  // loader's own ({fresh: true} = the strip's 3-minute re-read). Rejects on
  // failure, like the loader.
  const vbReady = new Promise((res) => {
    if (window.VivekBook || document.readyState !== "loading") res(window.VivekBook || null);
    else document.addEventListener("DOMContentLoaded", () => res(window.VivekBook || null), { once: true });
  });
  const readShared = (kind, opts) => vbReady.then((VB) => (VB
    ? (kind === "book" ? VB.get(opts) : VB.rules(opts))
    : fetchT(kind === "book" ? "data/vivek_bot_book.json" : "data/bot_rules.json", { cache: "no-cache" })
        .then((r) => { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })));
  // Data freshness + version badge. Surfaces scan age, coverage and schema so a
  // stale/old-build dataset is visible at a glance instead of silently dropping
  // features. Turns amber when coverage is low, the scan is old, or the committed
  // data was produced by an older build than the frontend expects.
  // ── System-status pill (UX top-10 #2, 2026-07-26) ─────────────────────────
  // One glance instead of an email: reads /api/health in its default mode — the
  // same answer the external uptime monitor gets (scan.yml's backstop uses the
  // per-market ?market= mode instead) — i.e. the published bot book's age off the live
  // site — scanner, commit and deploy all had to work for it to be fresh) and
  // shows ● Systems go / ● Running late in the deck. Click for the detail
  // popover. Hides silently where the endpoint doesn't exist (local dev, CI
  // harnesses) and never runs in ?lite measurement mode.
  let _sysPopover = null;
  // The pill, unseen until there is an answer. Made before the first rows are
  // drawn: on a phone it takes a second line, and coming late it pushed the
  // whole list down 25px.
  function sysPill() {
    const sub = document.querySelector(".deck-sub");
    let pill = document.getElementById("sys-pill");
    if (pill || !sub) return pill;
    pill = document.createElement("button");
    pill.id = "sys-pill"; pill.type = "button";
    pill.className = "sys-pill";
    pill.textContent = "● Systems go";
    pill.style.visibility = "hidden";
    pill.setAttribute("aria-haspopup", "true");
    pill.setAttribute("aria-expanded", "false");
    sub.appendChild(pill);
    pill.addEventListener("click", (e) => { e.stopPropagation(); toggleSysPopover(pill); });
    return pill;
  }
  async function renderSystemStatus() {
    if (MEASURE) return;
    const pill = sysPill();
    if (!pill) return;
    let health = null;
    try {
      // H1: the health answer's own default line (max_h 4 =
      // WATCHDOG_BOOK_MAX_AGE_H, owned by health.js) — not a retyped ?max_h=4;
      // the threshold in the tooltip is read back from the answer.
      // The lamp in the header asks for the same answer: take its newest one,
      // and paint again at each it asks for later (status.js VivekHealth). A
      // page without the lamp asks here.
      await vbReady;
      const lamp = window.VivekHealth && window.VivekHealth(renderSystemStatus);
      const r = lamp ? await lamp : await fetchT("/api/health", { cache: "no-store" });
      if (r && (r.ok || r.status === 503)) health = lamp ? r.json : await r.json();
    } catch (_) {}
    if (!health || typeof health.ok !== "boolean") { pill.hidden = true; return; }
    pill.hidden = false;
    pill.style.visibility = "";
    pill._health = health;
    const ok = health.ok === true;
    pill.className = "sys-pill " + (ok ? "ok" : "warn");
    pill.textContent = ok ? "● Systems go" : "● Running late";
    const ageTxt = health.age_h != null ? `${health.age_h}h` : "?";
    pill.title = ok
      ? `Pipeline healthy — data ${ageTxt} old. Tap for detail.`
      : `Data is ${ageTxt} old${health.max_h != null ? ` (threshold ${health.max_h}h)` : ""} — the backstop/watchdog are on it. Tap for detail.`;
  }
  // Audit L2 (2026-12-02): the outside-click listener is held here and
  // removed by EVERY close path — closing via the pill used to leave it
  // armed, one more per open/close, and a stale one flipped aria-expanded
  // to "false" while a newer popover was open.
  let _sysPopClose = null;
  function closeSysPopover(pill) {
    if (_sysPopClose) { document.removeEventListener("click", _sysPopClose); _sysPopClose = null; }
    if (_sysPopover) { _sysPopover.remove(); _sysPopover = null; }
    if (pill) pill.setAttribute("aria-expanded", "false");
  }
  function toggleSysPopover(pill) {
    if (_sysPopover) { closeSysPopover(pill); return; }
    const h = pill._health || {};
    const ok = h.ok === true;
    const pop = document.createElement("div");
    pop.className = "sys-popover";
    pop.setAttribute("role", "dialog");
    pop.innerHTML =
      `<div class="sysp-row"><span class="sysp-k">Pipeline</span><b class="${ok ? "r-ok" : "r-warn"}">${ok ? "Healthy" : "Running late"}</b></div>` +
      `<div class="sysp-row"><span class="sysp-k">Data age</span><b>${h.age_h != null ? esc(h.age_h) + "h" : "—"}${h.max_h != null ? ` <span class="sysp-sub">(alerts past ${esc(h.max_h)}h)</span>` : ""}</b></div>` +
      `<div class="sysp-row"><span class="sysp-k">Bot positions</span><b>${h.open != null ? h.open + " open" : "—"}</b></div>` +
      `<div class="sysp-note">Scans run hourly in-session with a self-healing backstop; the watchdog emails if data truly stales.${ok ? "" : " If this stays late, tap SCAN to force a fresh run."}</div>` +
      `<a class="sysp-link" href="system.html">Full system page →</a>`;
    const r = pill.getBoundingClientRect();
    pop.style.top = `${Math.round(r.bottom + 8 + window.scrollY)}px`;
    pop.style.left = `${Math.round(Math.max(8, Math.min(r.left, window.innerWidth - 280)))}px`;
    document.body.appendChild(pop);
    _sysPopover = pop;
    pill.setAttribute("aria-expanded", "true");
    const close = (e) => {
      if (pop.contains(e.target)) return;
      if (_sysPopover === pop) closeSysPopover(pill);
      else document.removeEventListener("click", close);
    };
    _sysPopClose = close;
    setTimeout(() => { if (_sysPopClose === close) document.addEventListener("click", close); }, 0);
  }

  // Which coverage figure the deck shows and judges (owner, 24 Dec 2026, his
  // number 10). The ASX directory lists about 208 debt lines no feed prices, so
  // coverage over every line reads 90 on a perfect download. For a market named
  // in COVERAGE_PRICEABLE_AMBER_PCT the deck reads the scan's own
  // `coverage_priceable_pct` (coverage over the lines a feed can price) and
  // goes amber under that market's floor. Any other market, and a file from
  // before those keys, keeps the old reading: `coverage_pct` under
  // COVERAGE_LOW_PCT. The three numbers mirror scanner/config.py
  // (SCAN_COVERAGE_PRICEABLE_AMBER_PCT, SCAN_COVERAGE_LOW_PCT,
  // SCAN_COVERAGE_MIN_UNIVERSE; tests/test_js_config_mirrors.py). PURE: no DOM,
  // no state (test/deck_truth.test.js runs it by name).
  const COVERAGE_PRICEABLE_AMBER_PCT = { asx: 95 };
  const COVERAGE_LOW_PCT = 80;
  const COVERAGE_MIN_UNIVERSE = 50;
  function scanCoverage(d, market) {
    if (!d) return null;
    const num = (v) => typeof v === "number" && isFinite(v);
    const big = (d.universe_size || 0) > COVERAGE_MIN_UNIVERSE;
    const cache = d.from_cache > 0 ? ` (${d.fresh ?? "?"} fresh · ${d.from_cache} cached)` : "";
    const n = (v) => (+v).toLocaleString("en-US");
    const floor = Object.prototype.hasOwnProperty.call(COVERAGE_PRICEABLE_AMBER_PCT, market)
      ? COVERAGE_PRICEABLE_AMBER_PCT[market] : null;
    if (floor != null && num(d.coverage_priceable_pct) && num(d.priceable) && d.priceable > 0 && num(d.not_priceable)) {
      const out = d.not_priceable;
      return {
        priceable: true, pct: d.coverage_priceable_pct, floor, low: d.coverage_priceable_pct < floor && big,
        short: `${d.coverage_priceable_pct}% coverage of what can be priced${cache}`,
        long: `${d.coverage_priceable_pct}% coverage of the ${n(d.priceable)} lines that can be priced${cache}`,
        note: out > 0 ? `${n(out)} ${out === 1 ? "line has" : "lines have"} no price feed and ${out === 1 ? "is" : "are"} left out` : "",
      };
    }
    if (!num(d.coverage_pct)) return null;
    return {
      priceable: false, pct: d.coverage_pct, floor: COVERAGE_LOW_PCT, low: d.coverage_pct < COVERAGE_LOW_PCT && big,
      short: `${d.coverage_pct}% coverage${cache}`,
      long: `${d.coverage_pct}% coverage` + (d.universe_size ? ` of the ${n(d.universe_size)} listed` : "") + cache,
      note: "",
    };
  }

  function renderFreshness(d) {
    const box = $("#scan-fresh");
    if (!box) return;
    if (!d || d.setup_type !== "vivek") { box.hidden = true; box.innerHTML = ""; return; }
    const age = timeAgo(d.generated_at);
    const cov = scanCoverage(d, state.market);
    const ver = d.schema_version;
    const behind = ver != null && ver < EXPECTED_SCHEMA;
    // Weekday-aware (Lane A): a Friday scan is not stale on Sunday.
    const fresh = scanStaleness(d.generated_at, state.market);
    const tooOld = fresh.weekdays >= 2;
    const lowCov = !!(cov && cov.low);
    // Session + 2h: no scan from inside a session open 2h, or since a close 2h
    // gone. Said in words with the Melbourne time of the open/close it missed.
    const sess = sessionStaleness(d.generated_at, state.market);
    const warn = behind || tooOld || lowCov || sess.stale;
    const bits = [];
    if (age) bits.push(`⟳ ${age}`);
    if (sess.stale) {
      const when = new Date(sess.ref).toISOString();
      bits.push(`no scan since the ${sess.edge} (${window.PM ? PM.fmtMelb(when) : fmtTime(when, d.tz_label)})`);
    }
    // Coverage, with how much of it is fresh vs reused from the last-good cache.
    if (cov) bits.push(cov.short);
    if (ver != null) bits.push(`schema v${ver}`);
    // Said out loud rather than left as an unexplained silence: on a weekend an
    // ASX/NASDAQ scan is SUPPOSED to be a day or two old.
    if (fresh.weekendNote) bits.push("market closed (weekend)");
    if (behind) bits.push("rescan to enable latest features");
    // UI100 #15 (2026-10-20): the pill shows only when something is wrong
    // (low coverage, an old or session-missed scan, an old build), amber. A
    // healthy scan says its age in the title and its coverage in the
    // subline's tooltip (applyPayload).
    box.hidden = !warn;
    box.className = `scan-fresh${warn ? " warn" : ""}`;
    box.textContent = bits.join("  ·  ");
    // Relative age on screen → exact Melbourne time in the tooltip (UI Wave 1)
    const melb = window.PM ? PM.fmtMelb(d.generated_at) : fmtTime(d.generated_at, d.tz_label);
    box.title = `Generated ${melb}` + (cov && cov.priceable ? ` · ${cov.long}` : "") +
      (cov && cov.note ? ` · ${cov.note}` : "") + (d.code_sha ? ` · built from ${d.code_sha}` : "");
  }

  // Pipeline funnel disclosure (2026-07-29): the scan publishes WHERE names
  // dropped out (funnel key, additive since schema stays put) — this renders it
  // as one tappable line so "why isn't X showing?" has an answer on the page.
  // The expanded body names the floor's kills where volume is ARRIVING
  // (illiquid_sample: today's volume as a multiple of the name's own 20-day
  // average) — the rows the owner is worried the liquidity floor is killing.
  // REPORT-ONLY on both sides: the scan still drops them; this just says so.
  // Funnel-history helpers (owner-ruled Task 2) — PURE on purpose:
  // test/staleview.test.js slices both by name and runs them against fixture
  // payloads, so keep them free of DOM, state and fetch.
  //
  // funnelSeries buckets the columnar committed history to ONE row per day
  // (the day's LAST scan wins — intraday funnel wiggle is noise at trend
  // scale, and days are what the eye reads), newest `maxDays` days, for one
  // market. Returns null unless every column zips with `t` — a malformed
  // file must render as nothing, never as rows whose timestamp belongs to a
  // different scan's counts.
  const funnelSeries = (h, market, maxDays) => {
    const blk = h && h.markets && h.markets[market];
    if (!blk || !Array.isArray(blk.t) || !blk.t.length) return null;
    const cols = ["scanned", "with_data", "published", "floor_killed", "arriving"];
    if (cols.some((c) => !Array.isArray(blk[c]) || blk[c].length !== blk.t.length)) return null;
    const byDay = new Map();
    for (let i = 0; i < blk.t.length; i++) byDay.set(String(blk.t[i]).slice(0, 10), i);
    const days = [...byDay.keys()].sort().slice(-(maxDays || 60));
    const series = {};
    for (const c of cols) series[c] = days.map((d) => +blk[c][byDay.get(d)] || 0);
    return { days, series };
  };
  // A dependency-free polyline sparkline. `currentColor` so the CSS token on
  // .sf-spark owns the colour; empty/flat-1-point input renders nothing.
  const sparkline = (vals, w = 96, hgt = 20) => {
    const v = (vals || []).map(Number).filter((x) => isFinite(x));
    if (v.length < 2) return "";
    const lo = Math.min(...v), hi = Math.max(...v), span = (hi - lo) || 1;
    const pts = v.map((x, i) =>
      `${((i / (v.length - 1)) * (w - 2) + 1).toFixed(1)},${(hgt - 1 - ((x - lo) / span) * (hgt - 2)).toFixed(1)}`).join(" ");
    return `<svg class="sf-spark" viewBox="0 0 ${w} ${hgt}" width="${w}" height="${hgt}" aria-hidden="true">` +
      `<polyline points="${pts}" fill="none" stroke="currentColor" stroke-width="1.5" ` +
      `stroke-linejoin="round" stroke-linecap="round"/></svg>`;
  };

  function renderFunnel(d) {
    const box = $("#scan-funnel");
    if (!box) return;
    const f = d && d.setup_type === "vivek" ? d.funnel : null;
    if (!f || typeof f.universe !== "number") { box.hidden = true; box.innerHTML = ""; return; }
    const n = (x) => (typeof x === "number" ? x : 0);
    // UI100 #16 (2026-10-20): the disclosure reads "Pipeline ▸"; this
    // counts line opens as the first line of its body. `universe` is the
    // length of the name list; the names with data are the ones scanned.
    const summary =
      `${n(f.universe)} listed → ${n(f.with_data)} scanned → ` +
      `${n(f.setups)} setups (${n(f.no_setup)} no setup · ${n(f.illiquid_setup)} illiquid` +
      `${n(f.below_score) + n(f.no_plan) ? ` · ${n(f.below_score) + n(f.no_plan)} below bar` : ""}` +
      `${n(f.errors) ? ` · ${n(f.errors)} errored` : ""})` +
      `${n(f.arriving) ? ` · ${n(f.arriving)} liquidity arriving` : ""}`;
    // Absent sample (payload predates the field) is NOT the same claim as an
    // empty one — only a present-and-empty array may say "none show volume".
    const hasSample = Array.isArray(f.illiquid_sample);
    const sample = hasSample ? f.illiquid_sample : [];
    const chips = sample.filter((r) => r && r.symbol && (r.rvol || 0) >= 2).map((r) =>
      `<a class="sf-chip" href="chart.html?m=${esc(state.market)}&s=${encodeURIComponent(r.symbol)}&mode=vivek">` +
      `${esc(r.symbol)} <span class="sf-rvol">${esc(String(r.rvol))}×</span></a>`).join("");
    const volNote = !hasSample ? ""
      : chips ? ` Volume is arriving in these today (multiple of their own 20-day average):` +
                `<div class="sf-chips">${chips}</div>` +
                (n(f.arriving) ? "" : ` None cleared the stricter two-leg “arriving” gate — today's dollars alone over the floor on ≥3× average volume.`)
      : ` None of them show unusual volume today.`;
    box.innerHTML =
      `<summary>Pipeline</summary>` +
      `<div class="sf-body"><div class="sf-line">${esc(summary)}</div>${
        n(f.illiquid_setup)
          ? `${n(f.illiquid_setup)} name(s) had a setup but sit under the liquidity floor.${volNote}`
          : `Nothing was dropped for liquidity this scan.`
      }${n(f.arriving) ? `<div class="sf-arriving" data-market="${esc(state.market)}"></div>` : ""}<div class="sf-hist" data-market="${esc(state.market)}"></div></div>`;
    box.hidden = false;
    // Two lazy fills on first open, so the deck pays nothing until asked:
    // the "liquidity arriving" rows (FENCED report file, owner-ruled) and the
    // funnel-history trend (Task 2 — the counts of the summary line, drawn
    // across the committed history; report-only, nothing reads it back).
    const hist = box.querySelector(".sf-hist");
    const fillHist = () => {
      if (!hist || hist.dataset.loaded) return;
      hist.dataset.loaded = "1";
      fetchT("data/funnel_history.json", { cache: "no-cache" })
        .then((r) => (r.ok ? r.json() : null))
        .then((h) => {
          const s = funnelSeries(h, hist.dataset.market, 60);
          if (!s || s.days.length < 2) { hist.textContent = ""; return; }
          // (with_data is the same count as scanned, so it has no line.)
          const label = { scanned: "scanned", published: "published",
                          floor_killed: "floor-killed", arriving: "arriving" };
          hist.innerHTML =
            `<div class="sf-hist-head">Funnel trend · ${s.days.length} days · ` +
            `${esc(s.days[0])} → ${esc(s.days[s.days.length - 1])} (last scan of each day)</div>` +
            Object.keys(label).map((c) => {
              const v = s.series[c];
              return `<div class="sf-hist-row"><span class="sf-hist-label">${label[c]}</span>` +
                sparkline(v) +
                `<span class="sf-hist-vals">${esc(String(v[0]))} → ${esc(String(v[v.length - 1]))}</span></div>`;
            }).join("");
        })
        .catch(() => { hist.textContent = ""; });
    };
    const slot = box.querySelector(".sf-arriving");
    if (slot || hist) {
      const fill = () => {
        fillHist();
        if (!slot || slot.dataset.loaded) return;
        slot.dataset.loaded = "1";
        fetchT(`data/${slot.dataset.market}_arriving.json`, { cache: "no-cache" })
          .then((r) => (r.ok ? r.json() : null))
          .then((a) => {
            const rows = (a && Array.isArray(a.results)) ? a.results : [];
            if (!rows.length) { slot.textContent = ""; return; }
            slot.innerHTML =
              `Cleared the floor on TODAY'S turnover alone (report-only — still not traded):` +
              `<div class="sf-chips">` +
              rows.map((r) => (r && r.symbol)
                ? `<a class="sf-chip" href="chart.html?m=${esc(slot.dataset.market)}&s=${encodeURIComponent(r.symbol)}&mode=vivek">` +
                  `${esc(r.symbol)}${r.fund ? " ⚠FUND" : ""} <span class="sf-rvol">${esc(String(r.rvol))}×</span></a>`
                : "").join("") +
              `</div>`;
          })
          .catch(() => { slot.textContent = ""; });
      };
      if (box.open) fill(); else box.addEventListener("toggle", () => { if (box.open) fill(); }, { once: true });
    }
  }

  function renderEntryFilters(d) {
    const box = $("#vk-filters");
    if (!box) return;
    if (!d || d.setup_type !== "vivek") { box.hidden = true; box.innerHTML = ""; return; }
    const all = d.results || [];
    // If the scan hasn't categorised setups (data from an older build), don't
    // silently vanish — tell the user a rescan unlocks the filters.
    if (!all.some((r) => Array.isArray(r.entry_types) && r.entry_types.length)) {
      if (all.length) {
        box.hidden = false;
        box.innerHTML = `<span class="vkf-label">200 SMA interaction</span>` +
          `<span class="vkf-note">Entry-type filters unlock after the next scan</span>`;
      } else {
        box.hidden = true; box.innerHTML = "";
      }
      return;
    }
    box.hidden = false;
    // Each number = the rows that button leaves (rowsLeft). An entry type
    // counts its own rows: with two pressed the list shows both. Multi-lens on
    // with a lens file still coming, or not read: "…" or "–" as its pill says,
    // never a 0 (which also switched the Shorts button off).
    const left = (over) => rowsLeft(all, over);
    const sel = state.vkEntry;
    const chip = (code, label, full, n) => {
      const active = code === "all" ? sel.size === 0 : sel.has(code);
      return `<button class="vkf-chip${active ? " is-active" : ""}" data-type="${esc(code)}" title="${esc(full)}">${esc(label)} <b>${n}</b></button>`;
    };
    // Direction chip. If a direction has 0 matches in the CURRENT view (common
    // once High conviction narrows things), render it disabled + dimmed so it
    // reads as "nothing here" instead of a button that empties the list. The
    // active direction is never disabled, so you can always toggle it back off.
    const dirChipHTML = (dir, label, n) => {
      const active = state.vkDir === dir;
      const off = n === 0 && !active;
      const cls = dir === "LONG" ? "vkf-long" : "vkf-short";
      const title = off ? `No ${dir.toLowerCase()} setups in this view` : `Show only ${dir.toLowerCase()} setups`;
      return `<button class="vkf-chip ${cls}${active ? " is-active" : ""}${off ? " vkf-off" : ""}" ` +
        `data-dir="${esc(dir)}"${off ? " disabled" : ""} title="${esc(title)}">${esc(label)} <b>${esc(n)}</b></button>`;
    };
    // "Bot cells" follows the side like the rest: Longs, the default, is the
    // side the bot trades, and a short or a fund it counts is one the list shows.
    const nHigh = left({ high: true });
    box.innerHTML =
      `<span class="vkf-label">200 SMA interaction</span>` +
      chip("all", "All", "Every entry type", left({ entry: null })) +
      VK_ENTRY.map(([c, l, f]) => chip(c, l, f, left({ entry: new Set([c]) }))).join("") +
      `<span class="vkf-sep"></span>` +
      `<button class="vkf-chip vkf-highconv${state.vkHighConv ? " is-active" : ""}" data-high="1" ` +
        `title="Armed A/A+ rows in one of the bot's three entry cells (1W reclaim/break, 1D break; the 3D reclaim went on 2026-12-22), on the side shown. Funds and listed products are counted too; the bot takes none of them, and no shorts.">Bot cells <b>${nHigh}</b></button>` +
      `<button class="vkf-chip vkf-recent${state.vkRecent ? " is-active" : ""}" data-recent="1" ` +
        `title="Triggered recently — setups whose trigger fired on or near the latest scanned bar">⚡ Triggered <b>${left({ recent: true })}</b></button>` +
      `<span class="vkf-sep"></span>` +
      dirChipHTML("LONG", "▲ Longs", left({ dir: "LONG" })) +
      dirChipHTML("SHORT", "▼ Shorts", left({ dir: "SHORT" }));
    box.querySelectorAll(".vkf-chip").forEach((b) => b.addEventListener("click", () => {
      if (b.dataset.dir) {
        state.vkDir = state.vkDir === b.dataset.dir ? null : b.dataset.dir;   // toggle; click again = both
        savePrefs();                  // UI100 #27: the side is remembered
      } else if (b.dataset.recent) {
        state.vkRecent = !state.vkRecent;
      } else if (b.dataset.high) {
        state.vkHighConv = !state.vkHighConv;
      } else {
        const t = b.dataset.type;
        if (t === "all") sel.clear();
        else if (sel.has(t)) sel.delete(t);
        else sel.add(t);
      }
      const at = [...box.querySelectorAll(".vkf-chip")].indexOf(b);   // the strip is written again: the same place in it
      _justPressed = () => document.querySelectorAll("#vk-filters .vkf-chip")[at];
      renderEntryFilters(d);   // refresh active states + counts
      renderDeckPills(state.data);   // its pills follow these filters, the tab counts the side (#26); while a
                                     // market loads it blanks every number (`d` here is the one being left)
      renderRows();            // re-filter the list
      ensureActiveVisible();   // #41: keep the just-activated pill on screen
    }));
    ensureActiveVisible();     // #41: reveal a restored/active filter on (re)render
  }

  // ── THE SECTOR FILTER (owner, 2027-01-01) ─────────────────────────────────
  // A tap on a row's word, or this menu. The button sits outside #vk-filters on
  // purpose: that strip's markup is rewritten on every press, every refresh and
  // when the lens files land, which would shut an open menu and drop the focus.
  let refillSectorMenu = null;   // the open menu's words and numbers, written again when the rows behind it change
  function paintSectorBtn() {
    const b = document.getElementById("sector-btn");
    if (!b) return;
    const on = sectorOn(), rows = (state.data && state.data.results) || [];
    if (state.data) b.hidden = !rows.some(sectorWord);   // crypto, or no words: no button. Left as it is while a market loads
    b.classList.toggle("is-active", !!on);
    b.firstElementChild.textContent = on || "Sector";
    if (refillSectorMenu) refillSectorMenu();
  }
  // A link or a saved view names its word in the address. Once another is picked or the
  // market is switched it goes from there too, or the next reload would bring it back.
  function forgetLinkedSector() {
    try {
      const u = new URL(location.href);
      if (!u.searchParams.has("sec")) return;
      u.searchParams.delete("sec");
      history.replaceState(history.state, "", u);
    } catch (_) { /* the list changed all the same */ }
  }
  // Draw the list again by `draw`, with one row left where it stood on the screen.
  // Put back at once, and then frame by frame until it has stood still for a few: the
  // rows above it only get their true height once they are near the screen
  // (content-visibility), and a busy phone takes its time over that. His own touch,
  // wheel or key ends it, and so does the next row to be kept.
  let _stillToken = 0;
  function keepRowStill(row, draw) {
    const sym = row && row.dataset.sym, was = row && row.getBoundingClientRect().top;
    state._keep = sym || null;               // firstBatch draws at least that far
    draw();
    state._keep = null;
    const find = () => [...document.querySelectorAll("#results .row-wrap")].find((x) => x.dataset.sym === sym);
    if (!sym || !find()) return;
    const mine = ++_stillToken, hands = ["touchstart", "wheel", "keydown"], stop = () => { if (_stillToken === mine) _stillToken++; };
    hands.forEach((h) => window.addEventListener(h, stop, { passive: true }));
    let calm = 0, left = 60;
    const put = () => {
      const again = _stillToken === mine ? find() : null, off = again ? again.getBoundingClientRect().top - was : 0;
      if (Math.abs(off) >= 1) { window.scrollBy(0, off); calm = 0; } else calm++;
      if (again && calm < 8 && --left > 0) { requestAnimationFrame(put); return; }
      hands.forEach((h) => window.removeEventListener(h, stop));
    };
    put();
  }
  const repaintForSector = () => {
    paintSectorBtn();
    if (state.data) renderEntryFilters(state.data);
    renderDeckPills(state.data);
    renderRows();
  };
  // `row`: the row whose word was tapped. It stays under the finger both ways, where the
  // page that is left is long enough to hold it there.
  function pickSector(w, row) {
    // Pressed off on a tab the menu had opened: that tab stays, or the row would go with it
    // (`_stay`: for this list only, the saved tab is not touched).
    const tv = row && !w ? tabNow() : null;
    if (tv && tv.auto) state._stay = tv.shown;
    if (!row) state._stay = null;
    state.vkSector = w || null;
    if (w && !row) state.tabExplicit = false;   // from the menu: a grade tab with none of it gives way to one that has (tabView)
    forgetLinkedSector();
    _justPressed = () => document.getElementById("sector-btn");
    keepRowStill(row, repaintForSector);
    ensureActiveVisible();
  }
  function wireSectorMenu() {
    const btn = document.getElementById("sector-btn");
    if (!btn) return;
    const bar = btn.closest(".toolbar");
    let menu = null, y0 = 0;
    const close = (refocus) => {
      if (!menu) return;
      menu.remove(); menu = refillSectorMenu = null;
      btn.setAttribute("aria-expanded", "false");
      document.removeEventListener("click", outside, true);
      window.removeEventListener("scroll", scrolled);
      if (refocus) btn.focus({ preventScroll: true });
    };
    const outside = (e) => { if (menu && !menu.contains(e.target) && !btn.contains(e.target)) close(); };
    const scrolled = () => { if (Math.abs(window.scrollY - y0) > 24) close(); };
    // in the capture phase: the page's own Escape shuts every open row
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && menu) { e.stopPropagation(); close(true); } }, true);
    // Its lines, from the rows as they are now: on opening, and again while it is open
    // (the 5-minute re-read, the lens files landing), with the place and the focus kept.
    const fill = () => {
      const all = (state.data && state.data.results) || [], on = sectorOn();
      const item = (w, n) => `<button type="button" class="sm-item" data-w="${esc(w)}" aria-pressed="${(w || null) === on}"><span>${esc(w || "All sectors")}</span><b>${esc(n)}</b></button>`;
      const words = [...new Set(all.map(sectorWord).filter(Boolean))].sort();
      if (on && !words.includes(on)) words.push(on);
      const had = menu.contains(document.activeElement) ? document.activeElement.dataset.w : null, at = menu.scrollTop;
      menu.innerHTML = item("", rowsLeft(all, { sector: null })) +
        words.map((w) => [w, rowsLeft(all, { sector: w })]).filter(([w, n]) => n !== 0 || w === on).map(([w, n]) => item(w, n)).join("");
      menu.scrollTop = at;
      if (had != null) ([...menu.children].find((x) => x.dataset.w === had) || menu.firstElementChild).focus({ preventScroll: true });
    };
    btn.addEventListener("click", (e) => {
      if (menu) { close(); return; }
      if (!(state.data && state.data.results || []).length) return;
      menu = document.createElement("div");
      menu.className = "views-menu sector-menu";
      menu.setAttribute("role", "group");
      menu.setAttribute("aria-label", "Show one sector");
      fill();
      // Room down to the phone's tab bar, or the screen's edge. On a short screen the page
      // is moved up first, until the toolbar pins under the header and no further: past that
      // the menu gains nothing. Nor for more room than it must have: the button has to stay
      // under the finger, or a double tap picks the line that took its place.
      const tabs = document.querySelector(".site-tabs"), foot = tabs && tabs.offsetHeight ? tabs.getBoundingClientRect().top : window.innerHeight;
      const gap = bar.getBoundingClientRect().top - document.querySelector(".topbar").getBoundingClientRect().bottom;
      const lift = Math.min(260 - (foot - btn.getBoundingClientRect().bottom), gap);
      if (lift > 1) window.scrollBy(0, lift);
      const r = btn.getBoundingClientRect(), top = Math.round(r.bottom + 6), room = Math.max(120, Math.round(foot - top - 8));
      menu.style.top = `${top}px`;
      document.body.appendChild(menu);
      // A list longer than its room is cut through the middle of a line: an iPhone shows
      // no scrollbar, and ending on a whole line it read as the end of the list (GOLD below it).
      const line = menu.lastElementChild.offsetHeight + 2, pad = 10;
      menu.style.maxHeight = `${menu.offsetHeight <= room ? room : Math.round(pad + (Math.floor((room - pad) / line - 0.5) + 0.5) * line)}px`;
      menu.style.left = `${Math.round(Math.max(8, Math.min(r.left, window.innerWidth - menu.offsetWidth - 8)))}px`;
      btn.setAttribute("aria-expanded", "true");
      y0 = window.scrollY;
      refillSectorMenu = fill;
      // on every opening, or the page's own arrow keys work the list behind it. A press does
      // not scroll it to the word that is on: "All sectors", the way out, stays in sight.
      (menu.querySelector('[aria-pressed="true"]') || menu.firstElementChild).focus({ preventScroll: e.detail !== 0 });
      const born = Date.now();
      menu.addEventListener("click", (ev) => {
        const it = ev.target.closest(".sm-item");
        // the page has just moved under his finger: the second half of a double tap is no choice
        if (!it || (lift > 1 && ev.detail && Date.now() - born < 400)) return;
        close(ev.detail === 0);              // by the keyboard: the next Tab goes on from the button
        pickSector(it.dataset.w || null);
        // From its first line: picked from far down the page, a short list showed only its foot.
        const over = bar.getBoundingClientRect().bottom - $("#results").getBoundingClientRect().top;
        if (over > 0) window.scrollBy(0, -over);
      });
      // the page's own arrow keys jump to a row (up, down) and change the grade tab (left, right)
      menu.addEventListener("keydown", (ev) => {
        ev.stopPropagation();
        const step = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[ev.key];
        if (!step) return;
        ev.preventDefault();
        const items = [...menu.children];
        items[(items.indexOf(document.activeElement) + step + items.length) % items.length].focus();
      });
      // in the capture phase: the bar's other menus stop a press before it gets here
      setTimeout(() => { if (menu) { document.addEventListener("click", outside, true); window.addEventListener("scroll", scrolled, { passive: true }); } }, 0);
    });
  }

  // #41: nudge the active filter chip into view WITHIN the mobile toolbar strip
  // (horizontal-only — never scrolls the page vertically). No-op when the strip
  // isn't overflowing (desktop / few chips).
  // TOP100 #86 — DEFERRED, and the deferral is the fix rather than a tidy-up.
  // `_scrollActiveIntoStrip` reads four layout properties (`scrollWidth`,
  // `clientWidth`, two `getBoundingClientRect`s). It was called at the tail of
  // `renderEntryFilters`, i.e. immediately after that function had rewritten
  // `#vk-filters`'s innerHTML — and reading geometry straight after a DOM write
  // forces the browser to lay the page out synchronously, right there, on the
  // interaction path. On a filter click it happened TWICE: once from
  // `renderEntryFilters`'s own tail, then again from the click handler after
  // `renderRows()` had rebuilt the entire results list, which is the most
  // expensive layout the page ever does.
  //
  // A frame's delay costs nothing here — the strip is already on screen and the
  // scroll it triggers is `behavior: "smooth"` anyway — while the read now
  // happens AFTER the layout the browser was going to perform regardless.
  // Coalescing is the other half: both calls in a click land in one frame, so
  // the pair costs one read, and the state read is the FINAL one rather than an
  // intermediate that was about to be overwritten.
  //
  // A hidden tab never runs rAF, so the callback simply waits for the tab to
  // come back — correct on its own terms, since a smooth scroll nobody can see
  // is not worth forcing a layout for.
  let _visRaf = 0;
  let _justPressed = null;   // finds the control he has just pressed, for the next scroll of the strip only
  function ensureActiveVisible() {
    if (_visRaf) return;
    _visRaf = requestAnimationFrame(() => { _visRaf = 0; _scrollActiveIntoStrip(); });
  }
  function _scrollActiveIntoStrip() {
    const used = _justPressed && _justPressed();
    _justPressed = null;
    const line = document.querySelector("#toolbar .tb-line");
    if (!line || line.scrollWidth <= line.clientWidth) return;
    // The default "All" chip is not a choice the user made: chasing it on
    // load scrolled the ☰ views button off the left edge of every phone.
    // Only a real filter (or the grade tab) is brought into view — and the
    // default ▲ Longs (UI100 #27) is no more a choice than "All" is.
    // Before any of them, the control he has just pressed: whatever else is on, that one stays on the
    // screen. (The strip used to slide from Triggered off to GOLD, and from the sector's off to Retest.)
    const el = (used && !used.hidden ? used : null)
            || document.querySelector('#vk-filters .vkf-chip.is-active:not([data-type="all"]):not([data-dir="LONG"])')
            || document.querySelector("#sector-btn.is-active")
            || document.querySelector("#tabs .seg-btn.is-active");
    if (!el) return;
    const lr = line.getBoundingClientRect(), er = el.getBoundingClientRect();
    // On phones the sort control is pinned over the strip's right edge, so the
    // visible window ends at its left side, not at the strip's.
    const sort = line.querySelector(".tb-sort");
    const pinned = sort && getComputedStyle(sort).position === "sticky" ? sort.getBoundingClientRect().width : 0;
    if (er.left < lr.left + 8) line.scrollBy({ left: er.left - lr.left - 8, behavior: "smooth" });
    else if (er.right > lr.right - pinned - 28) line.scrollBy({ left: er.right - lr.right + pinned + 28, behavior: "smooth" });   // clear of its ~24px fade
  }

  let _rowsToken = 0;   // invalidates in-flight rAF batches when a newer render starts
  // How many rows the first, synchronous batch draws: 40, or enough to reach
  // past the row the reader is being put back on (js/util.js heldRow) and, on
  // a repaint, past the screen he is on. Fewer would shorten the page for a
  // frame, and the browser then throws him up the list.
  const ROW_MIN_PX = 40;   // shorter than any row, so the count errs long
  const firstBatch = (list) => {
    const held = VivekUtil.heldRow();
    const at = held ? list.findIndex((r) => deckHref(r.symbol) === held)
      : state._keep ? list.findIndex((r) => r.symbol === state._keep) : -1;   // pickSector
    const seen = _rowsToken > 1 ? Math.ceil((window.scrollY + window.innerHeight) / ROW_MIN_PX) : 0;
    return Math.max(40, at + 20, seen);
  };
  // A row he has open stays open when the list is drawn again: the 5-minute
  // re-read, a filter, a sort. Until 22 Dec 2026 each of them shut it, and the
  // rows below jumped up under whoever was reading. Only within one market: the
  // same ticker on another exchange is another share.
  let _rowsKey = "";   // the market whose rows are on screen
  function openedRows(wrap) {
    const open = _rowsKey === viewKey() ? wrap.querySelectorAll(".row-wrap.open") : [];
    _rowsKey = viewKey();
    return new Set([...open].map((w) => w.dataset.sym));
  }
  function reopenRows(wrap, open) {
    if (!open.size) return;
    for (const w of wrap.querySelectorAll(".row-wrap:not(.open)")) if (open.delete(w.dataset.sym)) toggleRowOpen(w);
  }
  function renderRows() {
    // R7: no payload for the market on the buttons yet (a cold switch in
    // flight, or its load failed) — leave #results to load(): its skeleton or
    // its error panel stays, and the previous market's rows never repaint.
    if (!state.data || state.dataKey !== viewKey()) return;
    refreshAlertSyms();                // Fix-10 #6: ⏰ chips read the live store
    const wrap = $("#results");
    // The tab to list (finding #92): the chosen one, or — when it holds no
    // row for the side on screen and was not picked in this visit — the first
    // that does. The highlight follows the list; one muted line says why.
    const tv = tabNow();
    paintTabs(tv.shown);
    const note = tabNote(tv, state.vkDir, state.vkSector && sectorOn());
    const noteHtml = note
      ? `<div class="tab-note" title="${esc(`Your saved tab is still ${TAB_NAME[state.tab]}: it opens again when it has a row. Tap a tab to choose one yourself.`)}">${esc(note)}</div>`
      : "";
    const list = state._rows = buildList(tv.shown);   // _rows: what a chart opened from here steps
    _rowsToken++;
    if (!list.length) {
      // Are active toggle-filters the reason it's empty? Point that out so an
      // empty list reads as "these filters have no match" rather than "broken".
      const activeFilters = [
        state.vkConfl && "⨂ Multi-lens",
        state.vkAtLevel && "◎ At level",
        state.vkHighConv && "Bot cells",
        state.vkRecent && "Triggered recently",
        state.vkDir && (state.vkDir === "LONG" ? "Longs only" : "Shorts only"),
        state.vkSector && esc(sectorOn() || ""),
        state.vkEntry && state.vkEntry.size ? [...state.vkEntry].join("/") : null,
      ].filter(Boolean);
      // No tab can help (finding #92): the scan has no setups at all, or none
      // on the side showing. Say THAT, not "these filters". Read off a whole
      // payload only — a partial head-cache paint holds too few rows to say
      // "none".
      const full = !tv.partial;
      const isLong = state.vkDir === "LONG";
      // Only Multi-lens empties this list, and a lens file is still coming or
      // could not be read: that is not "no match" (2026-12-22).
      const lost = lensLost();
      const unsure = (!state.confl || lost) && buildList(tv.shown, { confl: false }).length;
      // The other tabs that do hold rows for these filters, best grade first
      // (22 Dec 2026): Break pressed over an empty A+ list, all 19 rows on
      // WATCH, and "switch market/tab" named no tab. Asked of the list itself;
      // the first rows of a cached payload cannot say. No number in the words:
      // the tab's own header leaves the funds out: "19" would open a list
      // headed "11".
      const elsewhere = full ? Object.keys(TAB_GRADES).filter((t) => t !== tv.shown && buildList(t).length) : [];
      const msg = full && !tv.total
          ? { h: "No setups on this scan", p: "The gates are strict — a quiet tape can pass nothing, and that is the honest reading. Check back after the next scan (ASX and NASDAQ scan only while their market trades; crypto scans around the clock)." }
          : full && state.vkDir && !tv.side
          ? { h: `${tv.total} setup${tv.total === 1 ? "" : "s"}, none ${isLong ? "long" : "short"}`, p: `Tap ${isLong ? "▼ Shorts" : "▲ Longs"} to see ${tv.total === 1 ? "it" : "them"}, or tap ${isLong ? "▲ Longs" : "▼ Shorts"} again to list both sides.` }
          : unsure && !lost
          ? { h: "Loading the lens files…", p: "Multi-lens can't tell which setups line up until they are in." }
          : unsure
          ? { h: `Couldn't load ${lost}`, p: "So Multi-lens can't tell if any setup here lines up. It tries again at the next refresh, or tap ⨂ Multi-lens to see the setups without it." }
          : activeFilters.length
          ? { h: "No setups match these filters", p: `${activeFilters.join(" + ")} has no matches in ${state.market ? state.market.toUpperCase() : "this market"} on this tab` + (elsewhere.length
              ? `. They are on the ${elsewhere.map((t) => `<button class="row-cap-all" style="margin:4px 0" type="button" data-go-tab="${t}">${TAB_NAME[t]} tab</button>`).join(" and the ")}`
              : " — tap a pill or filter to widen, or switch market/tab.") }
          : { h: "No setups in this tab", p: "The gates are strict — a quiet tape can pass nothing, and that is the honest reading. Try another grade tab or market, or check back after the next scan (ASX and NASDAQ scan only while their market trades; crypto scans around the clock)." };
      wrap.innerHTML = `${noteHtml}<div class="placeholder"><h3>${msg.h}</h3><p>${msg.p}</p></div>`;
      // A tap on one IS a tap on that tab: it saves what the tab saves, no more.
      wrap.querySelectorAll("[data-go-tab]").forEach((b) => b.addEventListener("click", () => {
        const tab = document.querySelector(`#tabs .seg-btn[data-tab="${b.dataset.goTab}"]`);
        if (tab) tab.click();
      }));
      return;
    }
    // Sticky grade-group headers (#48): shown when the list is in grade order
    // (the default SCORE sort). Most useful on the multi-grade WATCH tab
    // (B+/WATCH), but a single labelled section header on a single-grade tab
    // reads fine too.
    // UX-20 #18: the same header machinery now serves TWO groupings — grade
    // sections on the default SCORE sort, sector sections on the SECTOR sort.
    const groupKeyOf = state.sort === "score" ? (r) => r.grade
                     : state.sort === "sector" ? (r) => String(sectorSortKey(r) || "OTHER").toUpperCase()
                     : null;
    const showGroups = !!groupKeyOf;
    const groupAt = {};
    if (showGroups) {
      let prev = null;
      list.forEach((r, idx) => { const k = groupKeyOf(r); if (k !== prev) { groupAt[idx] = k; prev = k; } });
    }
    const GROUP_NAME = { "A+": "A+ SETUPS", "A": "A SETUPS", "B+": "B+ SETUPS", "B": "B SETUPS", "WATCH": "WATCH", "C": "C SETUPS" };
    const groupHdr = (k) => {
      if (state.sort === "sector") {
        const inG = list.filter((r) => groupKeyOf(r) === k);
        const ap = inG.filter((r) => r.grade === "A+").length;
        return `<div class="row-group row-group-sector" style="--grade-color:var(--blue)"><span>${esc(String(k).toUpperCase())}</span><span class="row-group-n">${inG.length}${ap ? ` · ${ap} A+` : ""}</span></div>`;
      }
      const count = list.reduce((n, r) => n + (r.grade === k ? 1 : 0), 0);
      // Products are IN the list (dimmed) but are not opportunity.
      // UI100 #26 (2026-10-20): the header states ONE number — the tradeable
      // rows, as the grade tab counts them ("75 · 50 tradeable" → "50"); the
      // set-aside products ride the title.
      // With a sector on, every row of it: the grade tab above says the same.
      const one = state.vkSector && sectorOn();
      const realN = one ? count : list.reduce((n, r) => n + ((r.grade === k && !isFundReit(r)) ? 1 : 0), 0);
      // Still ONE number, except when it is 0 over rows that are all
      // set-aside products: "0" above a listed row read as a miscount.
      const zeroNote = (!realN && count) ? ` \u00b7 ${count} product${count === 1 ? "" : "s"}, dimmed` : "";
      const tip = (one ? `${realN} in this group, funds included` : `${realN} tradeable`) + (realN !== count ? ` · ${count - realN} fund/REIT/ETF row(s) below them not counted` : "");
      return `<div class="row-group" data-grade="${esc(k)}" style="--grade-color:${GRADE_VAR[k] || "var(--grade-c)"}"><span>${esc(GROUP_NAME[k] || k)}</span><span class="row-group-n" title="${esc(tip)}">${realN}${zeroNote}</span></div>`;
    };
    const rowOrGroup = (r, idx) => (groupAt[idx] ? groupHdr(groupAt[idx]) : "") + rowHtml(r, idx);

    // #68: windowing safeguard — content-visibility (#58) keeps off-screen
    // rows cheap to lay out, but 700+ ASX WATCH-tab nodes still bloat the DOM.
    // Cap the rendered set and tell the user exactly what was held back (never
    // a silent truncation), with a one-tap "show all" escape hatch.
    const WINDOW_CAP = 300;
    const capped = list.length > WINDOW_CAP && !state._showAll;
    const renderList = capped ? list.slice(0, WINDOW_CAP) : list;
    const heldBack = list.length - renderList.length;

    // Incremental render (UI Wave 1): the first chunk paints synchronously so
    // the list is instantly usable; the tail streams in rAF batches so a
    // 400-row NASDAQ list can't block the first paint. Delegated row handlers
    // keep working on appended rows; the token kills a superseded stream.
    const FIRST = firstBatch(renderList), BATCH = 60;
    const capNotice = () => heldBack > 0
      ? `<div class="row-cap"><span>Showing the top ${WINDOW_CAP} of ${list.length} — refine filters to narrow, or</span> <button class="row-cap-all" type="button">show all ${list.length}</button></div>`
      : "";
    const open = openedRows(wrap);
    wrap.innerHTML = noteHtml + renderList.slice(0, FIRST).map((r, idx) => rowOrGroup(r, idx)).join("");
    reopenRows(wrap, open);
    // Entrance cascade on the FIRST paint only (UI100 #37, see rowHtml) —
    // later renders (filters, sorts, pills) swap instantly.
    _rowsPainted = true;
    // (#55's other-lens strip went with the watch view, 2026-09-21; only the
    // #68 row-window notice — "Showing the top 300 of N … show all" — is
    // appended here now.)
    if (renderList.length <= FIRST) { if (capNotice()) wrap.insertAdjacentHTML("beforeend", capNotice()); wireCapAll(wrap); return; }
    const token = _rowsToken;
    let i = FIRST;
    const step = () => {
      if (token !== _rowsToken || !wrap.isConnected) return;
      // .olw was the other-lens strip (gone 2026-09-21); nothing creates it,
      // so olw is always null and rows append at the end
      const olw = wrap.querySelector(".olw");
      const html = renderList.slice(i, i + BATCH).map((r, j) => rowOrGroup(r, i + j)).join("");
      if (olw) olw.insertAdjacentHTML("beforebegin", html);
      else wrap.insertAdjacentHTML("beforeend", html);
      reopenRows(wrap, open);
      i += BATCH;
      if (i < renderList.length) requestAnimationFrame(step);
      else if (capNotice()) { wrap.insertAdjacentHTML("beforeend", capNotice()); wireCapAll(wrap); }
    };
    requestAnimationFrame(step);
  }
  // #68: the "show all N" escape hatch below a windowed list.
  function wireCapAll(wrap) {
    const btn = wrap.querySelector(".row-cap-all");
    if (btn) btn.addEventListener("click", () => { state._showAll = true; renderRows(); }, { once: true });
  }


  // AT-LEVEL banner strip retired (Wave 3, 2026-07-22): the deck's ◎ At-level
  // pill filters the real rows instead — same data, one click, no extra band.

  // ----------------------------------------------------------- apply
  // Relative "Last scanned" (UI Wave 1): "4m ago" on screen; the exact
  // Melbourne time (the ONE display convention) + market-local ride the
  // tooltip. A stale-while-revalidate paint is flagged "updating…" so a
  // cached copy can never read as live on a trading dashboard.
  function updateScanTitle(d) {
    const el = $("#scan-title");
    if (!el || !d) return;
    const t = Date.parse(d.generated_at);
    const melb = window.PM ? PM.fmtMelb(d.generated_at) : fmtTime(d.generated_at, d.tz_label);
    const rel = isFinite(t) ? (Date.now() - t < 60000 ? "just now" : agoText(t)) : melb;
    const suffix = state.staleView === "failed" ? "  ·  update failed — showing cached"
                 : state.staleView ? "  ·  updating…" : "";
    el.textContent = `Last scanned: ${rel}${suffix}`;
    el.title = `Melbourne: ${melb}  ·  Market-local: ${fmtTime(d.generated_at, d.tz_label)}`;
    // Deck freshness dot (Wave 3): green = live · pulsing = updating a stale
    // paint · amber = last refresh failed (matches the title suffix).
    // Amber too when the payload misses the session + 2h rule (renderFreshness
    // says which open/close it missed).
    const dot = document.getElementById("deck-dot");
    const late = sessionStaleness(d.generated_at, state.market).stale;
    if (dot) dot.className = "deck-dot" +
      (state.staleView === "failed" || late ? " warn" : state.staleView ? " sync" : "");
  }

  function applyPayload(d, stale = false) {
    // Another market's alignments must not count (or chip) this one's rows
    // until its own lens files land; a refresh of the same market keeps them.
    // Without the loader (phasemap-shared.js never arrived) nobody asks for
    // those files: that is "not loaded", not "loading" for good.
    if (!(window.PM && PM.loadConfluence)) state.confl = { missing: ["the lens files"], of: () => null, all: () => [] };
    else if (state.dataKey !== viewKey()) state.confl = null;
    state.data = d;
    state.dataKey = `${state.market}:${state.mode}`;
    state.staleView = stale;
    updateVisitDiff(d);   // UX-20 #1: fix this visit's change-baseline
    ensureSidecars(d);    // #73: cap/sector sidecars only for an unstamped payload
    applySectorMap(d);    // Fix-10 #10: backfill sectors from the sidecar
    state.cur = d.currency_symbol || "$";
    updateScanTitle(d);
    // UI100 #17 (2026-10-20): the subline is two numbers — "207 setups · 1,848
    // scanned" (the market is on the switch; the refresh cadence is the status
    // lamp's). Coverage and the build ride its tooltip, since the pill now
    // shows only when coverage is degraded (#15); a weekend says so here.
    // "Scanned" is the file's own count, the names that came back with prices,
    // as on the status sheet. It used to be the length of the name list (2,064
    // on the ASX, some 200 of them never priced), which the tooltip now names.
    const nSetups = d._head && d._full_count != null ? d._full_count : d.results.length;
    const scanN = +(d.scanned ?? d.universe_size ?? 0);
    const sub = $("#scan-sub");
    sub.textContent = `${(+nSetups).toLocaleString("en-US")} setups · ${scanN.toLocaleString("en-US")} scanned` +
      (scanStaleness(d.generated_at, state.market).weekendNote ? " · market closed (weekend)" : "");
    const cover = scanCoverage(d, state.market);
    sub.title = [
      cover ? cover.long : "",
      cover ? cover.note : "",
      d.schema_version != null ? `schema v${d.schema_version}` : "",
      d.code_sha ? `built from ${d.code_sha}` : "",
    ].filter(Boolean).join(" · ");
    renderFreshness(d);
    renderFunnel(d);
    // Degraded-universe tripwire (2026-07-26): a flaky ticker-directory fetch
    // once dropped a Saturday ASX scan to the 94-name bundled CSV — results
    // looked normal but covered ~5% of the market. If this payload's universe
    // reads far below the market's typical size, say so right on the deck.
    {
      const floor = { asx: 800, nasdaq: 600, crypto: 50 }[state.market] || 0;
      const uni = +(d.universe_size ?? d.scanned ?? 0);
      const bad = floor && uni > 0 && uni < floor;
      const host = document.querySelector(".deck-sub");
      let el = document.getElementById("scan-degraded");
      if (bad && !el && host) {
        el = document.createElement("span");
        el.id = "scan-degraded"; el.className = "scan-degraded";
        host.appendChild(el);
      }
      if (el) {
        el.hidden = !bad;
        if (bad) {
          el.textContent = `⚠ partial scan — only ${uni} names covered`;
          el.title = "The ticker-directory fetch failed on this run, so the scanner fell back to a small bundled list. These results are real but cover a fraction of the market. The scanner now snapshots the full universe after every good run and self-heals from it, so the next scan should be full-size again.";
        }
      }
    }
    paintSectorBtn();
    renderEntryFilters(d);
    renderDeckPills(d);
    renderRows();
    // Multi-lens confluence: fetch the other lenses' latest files, then
    // re-render rows with chips + refresh the deck's Multi-lens pill count.
    if (window.PM && PM.loadConfluence) {
      state.confl = null;
      // Pass the payload we just rendered so the vivek file isn't fetched
      // twice (Wave 2). A head-cache paint is truncated — let it fetch full.
      const read = state.conflRead = PM.loadConfluence(state.market, d._head ? null : d);
      read.then((c) => {
        // The view moved on while the lenses loaded, or a newer read of the
        // same payload is out (away and back within five minutes): an old read
        // that failed late must not replace that one's answer.
        if (state.data !== d || state.conflRead !== read) return;
        state.confl = c;
        renderRows();
        renderDeckPills(d);
        if (state.vkConfl) { renderEntryFilters(d); paintSectorBtn(); }   // Multi-lens is on: the buttons and the sector menu count with it
        notifyTriples(c.all());
        checkPriceAlerts(d.results || []);  // UX-20 #4: chart-set price alert lines
      });
    }
  }

  // Confluence banner strip retired (Wave 3, 2026-07-22): the deck's
  // ⨂ Multi-lens pill filters the rows to aligned names instead — the rows
  // themselves carry the confluence chip, so nothing is lost, one band is.
  // (The WHAT NEEDS MY EYES strip that put them back on the deck face on
  // 2026-08-01 was removed 2026-10-09 by owner ruling: "Its annoying".)

  function skeleton() {
    // 8 shimmer placeholders sized like real row cards (see .skeleton CSS)
    $("#results").innerHTML = Array.from({ length: 8 }, () => `<div class="skeleton"></div>`).join("");
  }

  // The deck's own table is VIVEK-only (always <market>_vivek.json); the retired
  // pullback/reversal/short/googy feeds are gone. <market>_spec.json is the
  // Specs lens now, read here only by search and confluence.
  const dataFile = (market /* , mode */) => `data/${market}_vivek.json`;

  // Schema the frontend expects. When committed data stamps an older version (a
  // scan ran on an older build), we tell the user to rescan rather than silently
  // dropping features that depend on newer fields.
  const EXPECTED_SCHEMA = 3;

  // "2h ago" / "just now" / "3d ago" from an ISO timestamp, for the freshness badge.
  function timeAgo(iso) {
    const t = Date.parse(iso);
    if (!isFinite(t)) return "";
    const s = Math.max(0, (Date.now() - t) / 1000);
    if (s < 90) return "just now";
    if (s < 3600) return `${Math.round(s / 60)}m ago`;
    if (s < 86400) return `${Math.round(s / 3600)}h ago`;
    return `${Math.round(s / 86400)}d ago`;
  }

  // Track record RETIRED (owner 2026-07-09): the firehose journal that fed
  // this strip logged every A+/A on every timeframe uncapped — the bot book
  // on journal.html is the only track record now.
  // ── bot activity strip — what Claude did while you weren't looking ────────
  function agoText(ms) {
    if (!isFinite(ms)) return "";
    const m = Math.max(0, Math.round((Date.now() - ms) / 60000));
    if (m < 60) return `${m}m ago`;
    if (m < 48 * 60) return `${Math.round(m / 60)}h ago`;
    return `${Math.round(m / 1440)}d ago`;
  }
  // Pure: book JSON → the deck strip's facts (owner-ordered 2026-07-30: "make
  // the open paper book + stall status impossible to miss"). Dependency-free
  // on purpose — test/staleview.test.js extracts THIS expression and drives it
  // with synthetic books. `stalled` comes from the probe's own `stale_pinged`
  // stamps in the committed book, so the deck re-types NO thresholds: it shows
  // exactly what the stall probe flagged, or nothing.
  // `rules` is OPTIONAL and a degrade, never a dependency (2026-08-13): without
  // bot_rules.json the strip still reports open/stalled/record exactly as
  // before, it simply cannot name the cap. Same posture stalled.js takes.
  const bookFacts = (b, rules) => {
    const open = (b && Array.isArray(b.open)) ? b.open : [];
    const closed = (b && Array.isArray(b.closed)) ? b.closed : [];
    const mkts = { asx: 0, nasdaq: 0, crypto: 0 };
    let ur = 0, urN = 0;
    const stalled = [];
    for (const p of open) {
      if (p && mkts[p.market] != null) mkts[p.market]++;
      if (p && typeof p.unreal_r === "number" && isFinite(p.unreal_r)) { ur += p.unreal_r; urN++; }
      if (p && p.stale_pinged) stalled.push(String(p.symbol || "?"));
    }
    let wins = 0, losses = 0, realized = 0;
    // WHO CLOSED IT (Session B, 2026-08-19). The blended record was one number
    // covering two systems. Measured at head: 19 exits the RULES took, 5W-14L
    // at -6.97R; 26 the OWNER took by hand, 11W-15L at +0.09R. Pooled, that
    // reads 16W-29L -6.88R and attributes the rules' losses to a book the
    // owner was half-driving — on the deck, which is where the next trade gets
    // picked. Two tallies, same loop, no new source of truth.
    //
    // MECHANICAL_EXITS mirrors journal.js and status.js; the three copies are
    // held together by a parity test (test/staleview.test.js) rather than by
    // hope, because a list that drifts here silently re-blends the split.
    // NEXT100 #9: the PUBLISHED rules.rules_exits wins (cellRecord's test);
    // the literal is the fallback, pinned to config by test_js_config_mirrors.
    const MECHANICAL_EXITS = ["stop", "time", "trail", "target"];
    const ex = rules && rules.rules_exits;
    const exits = Array.isArray(ex) && ex.length && ex.every((x) => typeof x === "string" && x.trim())
      ? ex.map((x) => x.trim().toLowerCase()) : MECHANICAL_EXITS;
    // NB: the parameter above is already named `rules` (the published rulebook)
    // — these are exit-side tallies, hence the by* names.
    const zero = () => ({ n: 0, wins: 0, losses: 0, r: 0 });
    const byRules = zero(), byOwner = zero();
    for (const p of closed) {
      const r = +((p && p.realized_r) ?? NaN);
      // An ABSENT exit_reason is a human act, same rule journal.js applies: a
      // row with no recorded mechanism was not closed by one.
      const side = exits.includes(String((p && p.exit_reason) || "").toLowerCase())
        ? byRules : byOwner;
      side.n++;
      if (isFinite(r)) {
        realized += r; if (r > 0) wins++; else losses++;
        side.r += r; if (r > 0) side.wins++; else side.losses++;
      }
    }
    // ── capacity (owner-ordered 2026-08-13) ────────────────────────────────
    // The number that decides whether hunting is even useful, and until now it
    // lived only on the Journal page. The cap is GLOBAL across markets, so a
    // full book declines every new A+ before any quality check runs — meaning
    // a deck full of fresh A+ names can be entirely un-actionable and nothing
    // on the deck said so. Read-only: derived from the published book and the
    // published rules, writes nothing, and no stall logic is re-implemented
    // (the `stalled` list above is the engine's own stale_pinged stamps).
    //
    // Same derivation as stalled.js's `summarize`, deliberately, so the two
    // surfaces cannot print different free-slot counts. (That one additionally
    // filters `status === "open"`; the book's `open` array is by construction
    // open-only — a close MOVES the row to `closed` — so they agree, and this
    // copy stays permissive so status-less legacy rows still count.)
    const fin = (v) => (typeof v === "number" && isFinite(v)) ? v : null;
    const maxOpen = fin(rules && rules.max_open_total) || fin(rules && rules.max_positions);
    const free = maxOpen != null ? Math.max(0, maxOpen - open.length) : null;
    return { open: open.length, mkts, unreal: urN ? ur : null,
             wins, losses, realized: (wins + losses) ? realized : null, stalled,
             rules: byRules, owner: byOwner,
             maxOpen, free, atCap: maxOpen != null && open.length >= maxOpen };
  };

  // Pure: book JSON → the fold's newest events, newest first (finding #86,
  // 2026-12-22). The published book's `closed` list is the per-market books
  // joined end to end (ASX, then NASDAQ, then crypto), each in the order its
  // rows closed. `closed.slice(-12)` read that as one timeline, so the twelve
  // rows it took were crypto's — months old — and no close ever reached the
  // chips: the fold only ever said "Opened". Every close is now considered and
  // ordered by WHEN it closed:
  //   • `closed_at` (the close writer's UTC stamp, opened_at's format) is a
  //     real instant: it orders the row and the chip reads "3h ago";
  //   • a row without it carries a market DATE only (`exit_date`). It is
  //     ordered at that date's 00:00 UTC — the instant this strip always
  //     gave it, and a LOWER bound: no scheduled scan closes a row earlier
  //     on its market date (the ASX's first, 11:00 Sydney, is 00:00 UTC in
  //     summer; the session itself opens an hour before that). So a
  //     STAMPED event of the same UTC day ranks above it, even when the
  //     close really came later. The chip prints the DATE: an age worked
  //     out from a time nobody recorded would be invented (the journal's
  //     rule, REFINE200 #187).
  // Date-only closes of one day tie; the row appended to the book last goes
  // first. Dependency-free and clock-free on purpose: test/deck_truth.test.js
  // extracts THIS expression and drives it with a market-ordered book.
  const bookEvents = (b, limit) => {
    const open = (b && Array.isArray(b.open)) ? b.open : [];
    const closed = (b && Array.isArray(b.closed)) ? b.closed : [];
    const MON = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");
    const evts = [];
    for (const p of open) {
      const t = Date.parse((p && p.opened_at) || "");
      if (!isFinite(t)) continue;
      evts.push({ t, timed: true, seq: 0, kind: "open", sym: p.symbol,
        txt: `Opened ${p.symbol}`, sub: `${p.timeframe || ""} ${p.entry_type || ""}`.trim() });
    }
    closed.forEach((p, i) => {
      if (!p) return;
      const at = Date.parse(p.closed_at || "");
      const timed = isFinite(at);
      const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(p.exit_date || ""));
      const t = timed ? at : (m ? Date.parse(`${m[0]}T00:00:00Z`) : NaN);
      if (!isFinite(t)) return;
      const day = timed ? "" : `${+m[3]} ${MON[+m[2] - 1]}`;
      const r = (typeof p.realized_r === "number" && isFinite(p.realized_r)) ? p.realized_r : null;
      const why = p.exit_reason ? VivekUtil.exitWord(p.exit_reason) : "";
      evts.push({ t, timed, day, seq: i + 1, kind: "close", sym: p.symbol, r,
        txt: `Closed ${p.symbol} ${r != null ? `${r >= 0 ? "+" : ""}${r.toFixed(2)}R` : ""}`.trim(),
        sub: timed ? why
          : `${why}${why ? " · " : ""}closed ${day}, the market's date (the row records no time)` });
    });
    evts.sort((x, y) => (y.t - x.t) || (y.seq - x.seq));
    return evts.slice(0, limit > 0 ? limit : 4);
  };

  // "Wed 11 Nov (2)": the first day time stops fall due, from bot_rules.json
  // capacity.time_stops_due; "" without it (never a guessed day).
  function nextSlots(rules) {
    const due = rules && rules.capacity && Array.isArray(rules.capacity.time_stops_due)
      ? rules.capacity.time_stops_due : [];
    const first = due.find((d) => Array.isArray(d) && typeof d[0] === "string" && +d[1] > 0);
    if (!first) return "";
    const t = Date.parse(`${first[0]}T12:00:00Z`);
    if (!isFinite(t)) return "";
    // By hand (as journal.js fmtDue): ICU builds disagree on the comma.
    const d = new Date(t);
    const day = `${"Sun Mon Tue Wed Thu Fri Sat".split(" ")[d.getUTCDay()]} ${d.getUTCDate()} ` +
      `${"Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ")[d.getUTCMonth()]}`;
    return `${day} (${first[1]})`;
  }

  // `fresh` = the 3-minute re-read: it asks the shared loader for a new copy
  // (UI100 #100); the boot call shares the page's one read.
  async function loadBotActivity(fresh) {
    const box = $("#bot-activity");
    if (!box) return;
    const opts = fresh ? { fresh: true } : undefined;
    try {
      const b = await readShared("book", opts);
      if (!b) return;
      // HELD marking (2026-08-15). The deck's job is picking the NEXT trade,
      // and with the book near its cap most A+ rows are names the bot already
      // holds — nothing on the row said so, and finding out cost a trip to the
      // journal per symbol. The book is already in hand right here, every 3
      // minutes; keep a market->symbols map and let the row template read it.
      // Display-only: it marks rows, it filters nothing, the bot never sees it.
      try {
        const held = {};
        for (const p of (b.open || [])) {
          if (!p || !p.symbol) continue;
          (held[p.market] = held[p.market] || new Set()).add(String(p.symbol).toUpperCase());
        }
        // Audit B18 (2026-12-02): compare the held SETS, not their sizes — one
        // close and one fill in the same run left the count (and the stale
        // HELD chips) unchanged. Every market's set: a market switch repaints
        // anyway, but the comparison must not depend on which one is showing.
        const heldSig = (h) => (h ? Object.keys(h).sort().map((m) => m + ":" + [...h[m]].sort().join(",")).join("|") : null);
        const before = heldSig(state.heldSyms);
        state.heldSyms = held;
        const after = heldSig(held);
        // Rows may have painted before the book arrived (first load) — repaint
        // once if the held sets actually changed.
        if (before !== after && state.data) renderRows();
      } catch (_) { /* marking is best-effort; the strip below must not pay for it */ }
      // The cap lives in bot_rules.json, not in the book. Read SECOND and
      // separately so it can fail without costing the strip: a missing or
      // unreadable rules file degrades capacity to "not shown", never to a
      // wrong free-slot count and never to a blank scoreboard.
      const rules = await readShared("rules", opts).catch(() => null);
      applyPublishedRules(rules);   // H1: min_rr / tp_scale for the detail panel
      // SECTOR-CAP load (2026-08-20): per-market {bucket: open count} from the
      // SAME book, bucketed the way decide() buckets (sectorKeyOf mirrors
      // _sector_key; crypto majors come from the published rules). Missing
      // rules degrade to "no marking", never to a wrong cap — the bookFacts
      // posture. Repaints once if the load actually changed shape.
      try {
        const majors = new Set(((rules && rules.crypto_majors) || []).map((s) => String(s).toUpperCase()));
        const cap = rules ? (+rules.max_per_sector || 0) : 0;
        const gics = rules && rules.sector_gics && typeof rules.sector_gics === "object" ? rules.sector_gics : null;
        const load = {};
        for (const p of (b.open || [])) {
          if (!p || !p.market) continue;
          const k = sectorKeyOf(p.symbol, p.sector, p.market, majors, gics);
          if (!k) continue;
          (load[p.market] = load[p.market] || {})[k] = (load[p.market][k] || 0) + 1;
        }
        const changed = cap !== state.sectorCap
          || JSON.stringify(load) !== JSON.stringify(state.sectorLoad || {})
          || JSON.stringify(gics) !== JSON.stringify(state.sectorGics || null);
        state.cryptoMajors = majors;
        state.sectorCap = cap;
        state.sectorLoad = load;
        state.sectorGics = gics;
        // The live cycle's record per cell (owner item 10): the same book,
        // the cycle named by the rules. No rules file = no note, never a
        // guessed cycle.
        const tag = rules && typeof rules.cycle_tag === "string" ? rules.cycle_tag.trim() : "";
        const rec = tag ? { tag, cells: cellRecord(b, tag, rules) } : null;
        const recChanged = JSON.stringify(rec) !== JSON.stringify(state.cellRec || null);
        state.cellRec = rec;
        const skips = rules && rules.skips && typeof rules.skips === "object" ? rules.skips : null;
        const skipsChanged = JSON.stringify(skips) !== JSON.stringify(state.skips || null);
        state.skips = skips;
        if ((changed || recChanged || skipsChanged) && state.data) renderRows();
      } catch (_) { /* marking is best-effort, same as HELD above */ }
      // The newest four events, closes included (finding #86): bookEvents.
      const recent = bookEvents(b, 4);
      // UI100 review (2026-10-20): the fold is the DECK's child, after the
      // book line — not inside it. Inside, opening it (a 100%-wide line) made
      // the short .deck-bot too wide to sit beside the pills, so the whole
      // line re-flowed to the left of a new row: the toggle jumped out from
      // under the pointer ((1016,149) → (98,220) at 1440). As a sibling the
      // book line keeps its size and place; the fold opens a full-width line
      // under it. (Created here for a cached index.html without the slot.)
      let fold = document.getElementById("ba-fold");
      if (!fold) {
        fold = document.createElement("div");
        fold.id = "ba-fold"; fold.className = "ba-events"; fold.hidden = true;
        box.after(fold);
      }
      if (!recent.length) { box.hidden = true; fold.hidden = true; return; }
      // UI100 #21/#22/#24 (2026-10-20): ONE short line — "Book 60/60 · 23
      // quiet · +1.6R open ▾" — with Journal → inline beside it. The fold
      // holds the rest: the Journal's wording for its places, the market split, the
      // record split by WHO closed it, then the recent events (each with its
      // age). The amber stalled strip left the deck: its count is in the line,
      // its list on the Journal (no hand closes since 2026-10-14). The 3-min
      // re-render keeps an open fold open.
      const wasOpen = !fold.hidden;
      const facts = bookFacts(b, rules);
      const fmtR = (r) => (r == null ? "—" : `${r >= 0 ? "+" : ""}${r.toFixed(1)}R`);
      // CAPACITY FIRST (owner-ordered 2026-08-13). The cap is global, so a full
      // book declines every new A+ before quality is even considered — "96 A+"
      // and "0 free" is a different morning to "96 A+" and "8 free". The line
      // says "60/60"; the fold reuses the Journal's own words ("places",
      // "quiet", "by hand") so the two surfaces read as one system. They were
      // "book slots", "stalled" and "you" until 25 Dec 2026.
      // hc4-2 start (the owner's "20 more" #13): a full book frees its slots
      // as the time stops fall due -- bot_rules.json capacity, the engine's
      // own day (vivek_journal.time_stop_due).
      const nextFree = facts.atCap ? nextSlots(rules) : "";
      const capTxt = facts.maxOpen == null
        ? `${facts.open} open`
        : `${facts.open} of ${facts.maxOpen} places · ` +
          (facts.atCap ? `FULL${nextFree ? ` · next free ${nextFree}` : ""}` : `${facts.free} free`);
      // THE RECORD, UNBLENDED (Session B, 2026-08-19, owner-ordered). This
      // used to print one `record 16W-29L -6.9R`, which is two different
      // systems' results added together and labelled as the bot's. The rules
      // and the owner have wildly different records in the same book, and the
      // deck is the worst place to hide that: it is where the next trade gets
      // chosen, so a rules record flattered by hand-taken exits (or a good
      // ruleset buried under them) changes what gets hunted.
      //
      // Rules first, because "the bot's record" IS the rules' record. When
      // only one side has closed anything the blend is not a blend, so it
      // names that side rather than printing a hollow `0W-0L` beside it.
      const rec = (st) => `${st.wins}W–${st.losses}L ${fmtR(st.r)}`;
      const recTxt = !(facts.wins + facts.losses) ? "record —"
        : (facts.rules.n && facts.owner.n)
          ? `bot ${rec(facts.rules)} · by hand ${rec(facts.owner)}`
          : facts.rules.n ? `bot ${rec(facts.rules)}` : `by hand ${rec(facts.owner)}`;
      const lineTxt = `Book ${facts.maxOpen == null ? facts.open : `${facts.open}/${facts.maxOpen}`}` +
        (facts.stalled.length ? ` · ${facts.stalled.length} quiet` : "") +
        (facts.unreal != null ? ` · ${fmtR(facts.unreal)} open` : "");
      const foldTxt = `${capTxt} · ${facts.mkts.asx} ASX · ${facts.mkts.nasdaq} NAS · ` +
        `${facts.mkts.crypto} CRY · ${recTxt}`;
      box.hidden = false;
      box.innerHTML =
        `<button class="ba-sum" type="button" aria-expanded="${wasOpen}" aria-controls="ba-fold" ` +
          `title="The bot's pretend-money trades: how many are open, of the most it may hold · how many are quiet (open for two weeks or more, up or down by less than half an R on what is still held; a note only, it never closes anything, and the list is on the Journal) · how far the open ones are up or down, on what is still held. Tap for the record and the latest trades. Trades the bot closed by its own rules and trades closed by hand are counted apart, because pooling them hides both.">${esc(lineTxt)}` +
          `<span class="ba-chev" aria-hidden="true">▾</span></button>` +
        `<a class="ba-more" href="journal.html">Journal →</a>`;
      fold.innerHTML =
        `<div class="ba-facts">${esc(foldTxt)}</div>` +
        // A stamped event says how long ago; a date-only close says its date.
        recent.map((e) =>
          `<a class="ba-item" href="journal.html" title="${esc(e.sub)}">` +
          `<span class="ba-kind-${e.kind}${e.kind === "close" && e.r != null ? (e.r >= 0 ? " pos" : " neg") : ""}">${esc(e.txt)}</span>` +
          `<span class="ba-ago">${e.timed ? agoText(e.t) : esc(e.day)}</span></a>`).join("");
      fold.hidden = !wasOpen;
      box.classList.toggle("ba-open", wasOpen);
      const sumBtn = box.querySelector(".ba-sum");
      if (sumBtn) sumBtn.addEventListener("click", () => {
        const open = !fold.hidden;
        fold.hidden = open;
        sumBtn.setAttribute("aria-expanded", String(!open));
        box.classList.toggle("ba-open", !open);
      });
    } catch (_) { /* the strip is optional — never block the dashboard */ }
  }

  // #67: session cache for slow-changing artifacts (market caps, backtest
  // stats). They refresh at most daily, so a soft reload within the same tab
  // session serves them from sessionStorage instead of re-fetching. A fresh
  // session (new tab) still pulls the latest.
  async function sessFetch(url) {
    const key = "gbs:sess:" + url;
    try { const c = sessionStorage.getItem(key); if (c) return JSON.parse(c); } catch (_) {}
    try {
      const res = await fetchT(url, { cache: "no-cache" });
      if (!res.ok) return null;
      const j = await res.json();
      try { sessionStorage.setItem(key, JSON.stringify(j)); } catch (_) {}
      return j;
    } catch (_) { return null; }
  }

  // Fix-10 #10: merge the published sector sidecar (scanner/sectorcache.py —
  // fills NASDAQ's blank sectors incrementally) into scan rows that lack one.
  // Display-only: powers the SECTOR sort/groups and the sector badges.
  function applySectorMap(d) {
    if (!d || !state.sectors) return;
    const pre = `${state.market}:`;
    (d.results || []).forEach((r) => {
      if (r.sector) return;
      const e = state.sectors[pre + r.symbol];
      if (e && e.sector) r.sector = e.sector;
    });
  }
  async function loadSectors() {
    try {
      const raw = await sessFetch("data/sector_map.json");
      if (!raw || typeof raw !== "object") return;
      state.sectors = raw;
      if (state.data) { applySectorMap(state.data); renderRows(); }
    } catch (_) { /* sector sidecar is optional */ }
  }

  async function loadCaps() {
    try {
      const raw = await sessFetch("data/market_caps.json");
      if (!raw) return;
      // Cache stores {"asx:BHP": {"mcap": 1.2e9, "ts": "..."}}; flatten to
      // floats, keeping each ts for the age tooltip (#157).
      const flat = {}, ts = {};
      for (const k in raw) {
        const v = raw[k];
        const mc = v && typeof v === "object" ? v.mcap : v;
        if (mc) flat[k] = +mc;
        if (mc && v && typeof v === "object" && v.ts) ts[k] = String(v.ts);
      }
      state.caps = flat;
      state.capTs = ts;
      if (state.data) renderRows();   // re-render if rows are already on screen
    } catch (_) { /* caps are optional */ }
  }
  // A payload the scan stamped carries the `mcap` / `mcap_asof` key on its rows
  // (null where no cap is known: the sidecar has nothing more for those).
  // Only an unstamped payload — published before the stamp, or a cached copy
  // of one — pays for the two sidecars, and then only once per page.
  const rowsStamped = (d) => ((d && d.results) || []).some((r) =>
    r && typeof r === "object" && ("mcap" in r || "mcap_asof" in r));
  let _sidecarsAsked = false;
  function ensureSidecars(d) {
    if (_sidecarsAsked || !d || rowsStamped(d)) return false;
    _sidecarsAsked = true;
    loadCaps();
    loadSectors();   // Fix-10 #10
    return true;
  }

  // Request generations (audit R1/R7, 2026-12-02). Every load() takes a
  // generation and its own AbortController; a newer load aborts the older
  // request and an older generation can never paint, mark the view failed or
  // write the error panel — whatever order the replies land in.
  let _loadGen = 0;
  let _loadCtrl = null;
  // B21: a /data/ reply the service worker served from its cache because the
  // network THREW (sw.js marks it X-SW-Fallback) is the last good copy, not a
  // refresh — it must never re-stamp the caches or read as live.
  const isSwFallback = (res) => !!(res && res.headers && typeof res.headers.get === "function" &&
    res.headers.get("X-SW-Fallback") === "1");

  async function load(silent = false) {
    const { market, mode } = state;
    const key = `${market}:${mode}`;
    const gen = ++_loadGen;
    if (_loadCtrl) { try { _loadCtrl.abort(); } catch (_) {} }
    const ctrl = typeof AbortController === "function" ? new AbortController() : null;
    _loadCtrl = ctrl;
    const current = () => gen === _loadGen && key === viewKey();
    // Check localStorage cache first (5-min TTL)
    if (!state.cache[key]) {
      const lsCached = cacheGet(key);
      if (lsCached) {
        state.cache[key] = lsCached;
        // Inherit the STORED fetch time, not "now". A payload written four
        // minutes ago is four minutes old the moment it is read back;
        // stamping it fresh would hand it another full TTL.
        const a = cacheAgeMs(key);
        state.cacheAt[key] = Date.now() - (isFinite(a) ? a : 0);
      }
    }
    // TOP100 #78. `state.cache` is an in-MEMORY copy that lives as long as the
    // tab does, and the ONLY thing that ever evicted it was the auto-refresh
    // tick — which only evicts the market you are currently LOOKING AT. So:
    // open on ASX, switch to NASDAQ, leave the tab up for the afternoon (the
    // refresh clock faithfully keeping NASDAQ current), switch back to ASX —
    // and the morning's payload repainted as live. Same title, same "updated"
    // stamp, no "updating…" chip, and no fetch, because this line returned
    // before the fetch could run. It is the front-end twin of #24: the
    // dashboard's own memory was the one cache with no age on it. The memory
    // copy now gets the same five-minute life its localStorage twin has, and
    // anything older falls through to the stale-paint-then-revalidate path
    // below instead of being presented as the current scan.
    if (state.cache[key] && cacheIsFresh(state.cacheAt[key], Date.now(), CACHE_TTL_MS)) {
      applyPayload(state.cache[key]); return;
    }
    // Stale-while-revalidate (UI Wave 1): if this market/mode isn't already on
    // screen, paint the best cached copy NOW — expired full payload first,
    // else the slim head cache — marked "updating…", then fetch fresh and swap.
    // If it IS already on screen (auto-refresh / reload), keep the current
    // view rather than degrading to a stale/head repaint while we fetch.
    const alreadyShowing = state.data && state.dataKey === key;
    let painted = alreadyShowing;
    if (!alreadyShowing) {
      // The aged in-memory copy first: it is the FULL payload, so it beats both
      // the expired localStorage copy (same data, one JSON.parse away) and the
      // 60-row head. It is only reached when it is past TTL, and it paints
      // marked stale, so age is disclosed rather than hidden.
      const stale = state.cache[key] || cacheGetStale(key) || cacheGetHead(key);
      if (stale) { applyPayload(stale, true); painted = true; }
      else {
        // R7: a COLD switch drops the previous market's payload, so a tab,
        // filter or sort tap (and the 30s title tick) cannot repaint the old
        // market's rows under the new button while this one loads.
        if (state.data && state.dataKey !== key) clearViewForSwitch();
        if (!silent) {
          $("#scan-title").textContent = "Loading latest scan…";
          skeleton();
        }
      }
    }
    try {
      // The head of index.html starts this fetch before any script loads;
      // consume it (once) instead of fetching the same payload twice.
      let d = null;
      const pre = window.__scanPreload;
      if (pre && pre.market === market && mode === "vivek") {
        window.__scanPreload = null;
        d = await pre.promise.catch(() => null);
      }
      if (!d) {
        const res = await fetchT(dataFile(market, mode), ctrl ? { cache: "no-cache", signal: ctrl.signal } : { cache: "no-cache" });
        if (!res.ok) throw new Error(res.status);
        if (isSwFallback(res)) {
          // B21: offline — the SW handed back its last good copy. Show it if
          // nothing is on screen, but flagged "update failed — showing
          // cached"; never stamp it fresh into either cache.
          const sd = await res.json();
          if (!current()) return;
          if (painted && state.data && state.dataKey === key) {
            state.staleView = "failed";
            updateScanTitle(state.data);
          } else {
            applyPayload(sd, "failed");
          }
          return;
        }
        d = await res.json();
      }
      if (gen !== _loadGen && key === viewKey()) return;   // a newer load owns this view
      // A 200 that is not a scan (a truncated or placeholder body: no results
      // list) is a FAILED load. It used to be cached and half-applied: the
      // title said "Couldn't load the scan" over "No setups match these
      // filters", and the junk sat in both caches for its TTL.
      if (!d || typeof d !== "object" || !Array.isArray(d.results)) throw new Error("bad payload");
      state.cache[key] = d;
      state.cacheAt[key] = Date.now();
      cacheSet(key, d);
      cacheSetHead(key, d);
      // If the user switched market while this fetch was in flight, keep the
      // result cached but don't stomp the view they're now looking at.
      if (current()) applyPayload(d);
    } catch (e) {
      if (!current()) return;   // view moved on, or a newer load superseded this one
      if (painted && state.data && state.dataKey === key) {
        // Keep the stale view but say the refresh failed — never fake liveness.
        state.staleView = "failed";
        updateScanTitle(state.data);
      } else if (!silent) {
        // Cold cache and nothing painted: say WHICH failure this is
        // (2026-07-29). A 404 means the artefact is genuinely absent; anything
        // else is a connection/CDN problem where the data exists and "run the
        // scanner" would be wrong twice over — that case gets a retry button
        // (and the auto-refresh interval keeps retrying regardless).
        const kind = (window.PM && PM.loadFailKind) ? PM.loadFailKind(e) : "unreachable";
        if (kind === "missing") {
          $("#scan-title").textContent = "No scan data yet";
          $("#results").innerHTML = `<div class="placeholder"><h3>No ${mode} data for ${market.toUpperCase()}</h3>
            <p>Run the scanner to generate the data, then refresh.</p></div>`;
        } else {
          $("#scan-title").textContent = "Couldn't load the scan";
          $("#results").innerHTML = `<div class="placeholder"><h3>Couldn't reach the ${market.toUpperCase()} data</h3>
            <p>Connection problem — the scan is there, this device just couldn't fetch it.
            It retries automatically, or:</p>
            ${(window.PM && PM.retryHTML) ? PM.retryHTML("retry-load")
              : '<button type="button" class="market-btn pm-retry" id="retry-load">Tap to retry</button>'}</div>`;
          const b = document.getElementById("retry-load");
          if (b) b.addEventListener("click", () => { b.disabled = true; load(); });
        }
      }
    } finally {
      if (_loadCtrl === ctrl) _loadCtrl = null;
    }
  }
  // R7: forget the on-screen payload of the market being LEFT, before the new
  // one has anything to paint. renderRows() leaves #results alone with no
  // current payload (the skeleton / error panel load() wrote stays), and no
  // number of the old market stays under the new market's button: not on the
  // tabs, pills and filter buttons, in the line under the title or in the
  // Pipeline fold (its own line stays, so nothing jumps), and not in the two
  // amber notes about the old scan.
  function clearViewForSwitch() {
    state.data = null;
    state.dataKey = null;
    state.staleView = false;
    state.confl = null;
    renderDeckPills(null);
    paintSectorBtn();
    const sub = $("#scan-sub"), fold = $("#scan-funnel .sf-body");
    if (sub) { sub.textContent = "–"; sub.title = ""; }
    if (fold) fold.textContent = "–";
    ["#scan-fresh", "#scan-degraded"].forEach((sel) => { const el = $(sel); if (el) el.hidden = true; });
  }

  // ----------------------------------------------------------- search overlay
  // Recent tickers (#32): the last handful of names opened from search, so a
  // phone user can re-open them in a tap instead of retyping. Client-side only.
  const RECENT_KEY = "gbs:recent";
  function getRecent() {
    try { const a = JSON.parse(localStorage.getItem(RECENT_KEY) || "[]"); return Array.isArray(a) ? a.slice(0, 10) : []; }
    catch (_) { return []; }
  }
  function recordRecent(sym, market) {
    if (!sym) return;
    try {
      const a = getRecent().filter((x) => !(x.s === sym && x.m === market));
      a.unshift({ s: sym, m: market || state.market });
      localStorage.setItem(RECENT_KEY, JSON.stringify(a.slice(0, 10)));
    } catch (_) {}
  }
  function renderRecent() {
    const res = document.getElementById("search-results");
    if (!res) return;
    const recent = getRecent();
    if (!recent.length) { res.innerHTML = `<div class="sr-hint">Type a ticker or name — searches VIVEK, PhaseMap and Specs.</div>`; return; }
    res.innerHTML =
      `<div class="sr-recent"><div class="sr-recent-hd">Recent</div><div class="sr-recent-row">` +
      recent.map((x) =>
        `<a class="sr-recent-chip" href="chart.html?m=${esc(x.m)}&s=${encodeURIComponent(x.s)}&mode=vivek" data-sym="${esc(x.s)}" data-mkt="${esc(x.m)}">` +
        `${esc(x.s)} <span class="sr-recent-mkt">${esc(String(x.m).toUpperCase())}</span></a>`).join("") +
      `</div></div>`;
    res.querySelectorAll(".sr-recent-chip").forEach((a) =>
      a.addEventListener("click", () => { recordRecent(a.dataset.sym, a.dataset.mkt); closeSearch(); }));
  }

  function openSearch() {
    const overlay = document.getElementById("search-overlay");
    const input   = document.getElementById("search-input");
    if (!overlay) return;
    overlay.removeAttribute("hidden");
    document.body.classList.add("search-open");
    if (input) { input.value = ""; input.focus(); }
    renderRecent();   // #32: surface recent tickers the moment it opens
  }
  function closeSearch() {
    const overlay = document.getElementById("search-overlay");
    if (!overlay) return;
    overlay.setAttribute("hidden", "");
    document.body.classList.remove("search-open");
    const input = document.getElementById("search-input");
    if (input) input.value = "";
    const res = document.getElementById("search-results");
    if (res) res.innerHTML = "";
    // a11y-9: focus returns to the control that opened the overlay.
    const trig = document.getElementById("search-trigger");
    if (trig && trig.offsetParent !== null) trig.focus({ preventScroll: true });
  }

  // ----------------------------------------------------------- keyboard
  function initKeyboard() {
    document.addEventListener("keydown", (e) => {
      const overlay = document.getElementById("search-overlay");
      const isSearchOpen = overlay && !overlay.hasAttribute("hidden");
      const inInput = ["INPUT", "TEXTAREA"].includes(document.activeElement.tagName);

      if (e.key === "/" && !isSearchOpen && !inInput) {
        e.preventDefault(); openSearch(); return;
      }
      if (e.key === "Escape") {
        if (isSearchOpen) { closeSearch(); return; }
        document.querySelectorAll(".row-wrap.open").forEach((w) => { w.classList.remove("open"); w.setAttribute("aria-expanded", "false"); });
        return;
      }
      if (e.key === "D" && e.ctrlKey && e.shiftKey) {
        e.preventDefault(); toggleDebug(); return;
      }
      if ((e.key === "j" || e.key === "ArrowDown") && !isSearchOpen && !inInput) {
        e.preventDefault();
        const rows = [...document.querySelectorAll(".row-wrap")];
        const cur = document.querySelector(".row-wrap:focus");
        const idx = cur ? rows.indexOf(cur) : -1;
        const next = rows[idx + 1];
        if (next) { next.setAttribute("tabindex", "0"); next.focus(); }
        return;
      }
      if ((e.key === "k" || e.key === "ArrowUp") && !isSearchOpen && !inInput) {
        e.preventDefault();
        const rows = [...document.querySelectorAll(".row-wrap")];
        const cur = document.querySelector(".row-wrap:focus");
        const idx = cur ? rows.indexOf(cur) : rows.length;
        const prev = rows[idx - 1];
        if (prev) { prev.setAttribute("tabindex", "0"); prev.focus(); }
        return;
      }
    });
  }

  // ----------------------------------------------------------- events
  function bind() {
    function setMarketButtonsBusy(on) {
      document.querySelectorAll(".market-switch .market-btn").forEach((x) => {
        x.disabled = !!on;
        if (on) x.setAttribute("aria-busy", "true"); else x.removeAttribute("aria-busy");
      });
    }

    document.querySelectorAll(".market-btn").forEach((b) => b.addEventListener("click", () => {
      if (b.classList.contains("is-active") || b.disabled) return;
      if (!isMarket(b.dataset.market)) return;
      document.querySelectorAll(".market-btn").forEach((x) => {
        x.classList.toggle("is-active", x === b);
        x.setAttribute("aria-selected", x === b ? "true" : "false");
      });
      state.market = b.dataset.market; state._showAll = false; state.vkSector = state._stay = null;
      // The tab was picked for the market being left; here it is only the
      // saved preference again, so an empty one may give way (tabView).
      state.tabExplicit = false;
      paintTabs(state.tab);
      savePrefs();
      VivekUtil.nameMarket(state.market);
      forgetLinkedSector();
      load().then(() => { if (!MEASURE) whenIdle(warmDetail); });
    }));

    // Poll for a new generated_at after triggering a cloud scan.
    // Checks every 30s for up to 5 minutes, then gives up quietly.
    //
    // TOP100 #79. Two defects, and both ended in a FALSE "Scan complete".
    //
    //   * The target moved but the baseline did not. Each tick re-read
    //     `state.market`, while `oldGenAt` was captured from the market you
    //     STARTED on. Switch ASX -> NASDAQ mid-poll and it fetched NASDAQ,
    //     compared NASDAQ's generated_at against the ASX one, found them
    //     different — they always are — and announced that your scan had
    //     finished: repainting, restarting the refresh clock and flashing
    //     success for a scan that never ran on the market you were looking at.
    //   * Nothing cancelled it. Two taps on reload left two pollers alive for
    //     five minutes, racing to apply payloads and flash over each other.
    //
    // The target is now pinned at poll start and a token retires the previous
    // poller, so a superseded or navigated-away poll can still WARM the cache
    // — the fetch was worth keeping — but it cannot paint or speak.
    let _pollToken = 0;
    // REFINE200 #169: a dispatched scan is SERVED ~10–20 min after the tap
    // (the run, its commit, then the Pages deploy — heartbeat.js measured
    // 13–18 min). The old 10 x 30 s window gave up at 5 min, before almost
    // any scan landed, so "Scan complete" never showed. Now: wait 5 min, then
    // probe every minute up to 25 min. Each probe reads the slim
    // <market>_prices.json (the same run writes the same generated_at at ~1/8
    // the bytes); the full payload is fetched only once the stamp has moved.
    const SCAN_POLL = { firstMs: 5 * 60000, everyMs: 60000, maxMs: 25 * 60000 };
    const scanPollDelays = (p = SCAN_POLL) => {
      const out = [p.firstMs];
      for (let t = p.firstMs; t + p.everyMs <= p.maxMs; t += p.everyMs) out.push(p.everyMs);
      return out;
    };
    // R1 (2026-12-02): the target AND its baseline arrive as arguments,
    // captured by the reload handler BEFORE its first await. Read here (after
    // /api/scan and load() had awaited) a market switch in between pinned the
    // NEW market against the OLD market's generated_at — every probe looked
    // "new" and "Scan complete" flashed for a market never scanned.
    async function pollForFreshScan(oldGenAt, market, mode) {
      const token = ++_pollToken;
      const key = `${market}:${mode}`;
      // No baseline known (nothing of that market was loaded): the first probe
      // becomes it, so an unknown baseline can never read as "a new scan".
      let base = oldGenAt || null;
      for (const wait of scanPollDelays()) {
        await new Promise(r => setTimeout(r, wait));
        if (token !== _pollToken) return;            // a newer poll took over
        try {
          const probe = await fetchT(`data/${market}_prices.json`, { cache: "no-cache" })
            .then((x) => (x.ok && !isSwFallback(x) ? x.json() : null)).catch(() => null);
          if (token !== _pollToken) return;
          if (!base) { if (probe && probe.generated_at) base = probe.generated_at; continue; }
          if (probe && probe.generated_at && probe.generated_at === base) continue;
          const r = await fetchT(dataFile(market, mode), { cache: "no-cache" });
          if (!r.ok || isSwFallback(r)) continue;   // B21: an offline copy is no new scan
          const d = await r.json();
          if (token !== _pollToken) return;
          if (!d || !d.generated_at || d.generated_at === base) continue;
          state.cache[key] = d;
          state.cacheAt[key] = Date.now();
          cacheSet(key, d);
          cacheSetHead(key, d);
          if (pollMayApply(token, _pollToken, key, `${state.market}:${state.mode}`)) {
            applyPayload(d);
            startAutoRefresh();
            flashScan(`Scan complete — updated to ${window.PM ? PM.fmtMelb(d.generated_at) : fmtTime(d.generated_at, d.tz_label)}.`, "ok");
          }
          return;
        } catch (_) {}
      }
      if (token === _pollToken && state.market === market)
        flashScan("No new scan after 25 min — the status lamp shows the pipeline's state.", "info");
    }

    $("#reload-btn").addEventListener("click", async () => {
      const btn = $("#reload-btn");
      if (btn.disabled) return;
      btn.classList.add("spinning");
      btn.disabled = true;
      // R1: capture the WHOLE target before the first await — the market,
      // the mode and that market's own generated_at (only when the payload on
      // screen IS that market's) — and hand them to the poller. Nothing below
      // re-reads state.market for the scan it asked for.
      const market = state.market, mode = state.mode;
      const scanKey = `${market}:${mode}`;
      const oldGenAt = (state.data && state.dataKey === scanKey && state.data.generated_at) ||
        (state.cache[scanKey] && state.cache[scanKey].generated_at) || null;
      // Scan only the market currently being viewed — fast, targeted refresh.
      const mkt = market || "all";
      flashScan(`Requesting a fresh ${mkt.toUpperCase()} scan…`, "info");
      // Kick off a fresh cloud scan. Falls back gracefully if not configured.
      const ctrl = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), 12000);
      let scanTriggered = false;
      // R1: the market buttons hold while the dispatch is in flight (≤12s),
      // so the scan asked for is the market on screen when it answers.
      setMarketButtonsBusy(true);
      try {
        const res = await fetchT("/api/scan", {
          method: "POST", signal: ctrl.signal,
          headers: { "Content-Type": "application/json", ...VivekUtil.loginHeader },
          body: JSON.stringify({ market: mkt }),
          redirect: "manual",   // this and the header: so a login's answer is not a dead line (util.js)
        });
        const data = (await res.json().catch(() => null)) || {};
        const kind = res.ok ? "ok" : (res.status === 503 || data.configured === false) ? "info" : "warn";
        if (!res.ok && VivekUtil.loginAnswered("/api/scan", res, data)) {
          flashScan("SCAN needs you to log in first, so no scan was started. Log in, come back here and tap SCAN again.",
            "warn", VivekUtil.loginLink("/api/scan"));
        } else {
          flashScan(data.message || (res.ok ? "Scan started — results will update in ~10–20 min." : "Couldn't start a scan — reloaded latest data."), kind);
        }
        scanTriggered = res.ok;
      } catch (err) {
        flashScan(err && err.name === "AbortError"
          ? "Scan service timed out — reloaded latest data instead."
          : "Couldn't reach the scan service — reloaded latest data.", "warn");
      } finally {
        clearTimeout(timer);
        setMarketButtonsBusy(false);
      }
      // Show current data immediately; then poll for the fresh data in the background
      delete state.cache[scanKey];
      delete state.cacheAt[scanKey];
      await load();
      setTimeout(() => {
        btn.classList.remove("spinning");
        btn.disabled = _offline;   // stay disabled if we went offline mid-scan (#78)
      }, 800);
      if (scanTriggered) pollForFreshScan(oldGenAt, market, mode);
    });

    // `link` (the login's, and nothing else's) makes this the one toast that
    // takes a tap: it stays up long enough to read and hit (.has-login).
    function flashScan(msg, kind, link) {
      let el = document.getElementById("scan-toast");
      if (!el) {
        el = document.createElement("div");
        el.id = "scan-toast";
        el.className = "scan-toast";
        document.body.appendChild(el);
      }
      el.textContent = msg;
      if (link) el.insertAdjacentHTML("beforeend", link);
      el.classList.toggle("has-login", !!link);
      el.classList.toggle("warn", kind === "warn");
      el.classList.toggle("info", kind === "info");
      el.classList.add("show");
      clearTimeout(el._t);
      el._t = setTimeout(() => el.classList.remove("show"), link ? 30000 : 6000);
    }

    // (Audit D1, 2026-12-02: the .scan-btn mode switch handler went — no
    // such control exists and state.mode is pinned to "vivek".)

    // FUNDS DIMMED toggle (v2 #47) — active chip = funds dimmed (the default).
    const fundDim = document.getElementById("fund-dim");
    if (fundDim) fundDim.addEventListener("click", () => {
      state.dimFunds = state.dimFunds === false;
      savePrefs();
      syncFundDim();
      renderRows();
    });

    document.querySelectorAll("#tabs .seg-btn").forEach((b) => b.addEventListener("click", () => {
      // A tapped tab is a choice: saved, and shown even when it is empty.
      state._stay = null;
      state.tab = b.dataset.tab; state.tabExplicit = true; state._showAll = false;
      savePrefs();
      paintTabs(state.tab);
      renderRows();
    }));

    const sortCycleBtn = document.getElementById("sort-cycle");
    if (sortCycleBtn) sortCycleBtn.addEventListener("click", () => {
      const i = SORT_CYCLE.indexOf(state.sort);
      state.sort = SORT_CYCLE[(i + 1) % SORT_CYCLE.length];   // unknown sort → SCORE
      state.sortDir = defaultDir(state.sort);
      savePrefs();
      updateSortButtons();
      renderRows();
    });
    const sortDirBtn = document.getElementById("sort-dir");
    if (sortDirBtn) sortDirBtn.addEventListener("click", () => {
      state.sortDir = (sortDirOf() === "asc" ? "desc" : "asc");
      savePrefs();
      updateSortButtons();
      renderRows();
    });

    // Search overlay wiring
    const searchTrigger = document.getElementById("search-trigger");
    const searchInput   = document.getElementById("search-input");
    const searchResults = document.getElementById("search-results");
    const searchOverlay = document.getElementById("search-overlay");
    if (searchTrigger) searchTrigger.addEventListener("click", openSearch);
    if (searchOverlay) searchOverlay.addEventListener("click", (e) => {
      if (e.target === searchOverlay) closeSearch();
    });
    const searchCancel = document.getElementById("search-cancel");   // #32
    if (searchCancel) searchCancel.addEventListener("click", closeSearch);
    // ── cross-lens search (2026-07-03): "/" searches VIVEK + PhaseMap +
    // Specs for the current market, each hit badged by lens and linking to
    // the right chart view. Lens files are fetched when the box gets the
    // focus and re-fetched when the market changes.
    // Audit R8 (2026-12-02): the index is tagged with the market it FETCHED
    // (captured before the await), kept per market, and re-read once it is
    // LENS_IDX_TTL_MS old or when a lens file failed to load — it used to be
    // tagged with whatever market was current when the files LANDED (ASX
    // rows filed as NASDAQ) and was never refreshed for the life of the tab.
    const LENS_IDX_TTL_MS = 10 * 60 * 1000;
    const lensIdx = {};        // market -> { market, phasemap, specs, at, ok }
    const lensIdxP = {};       // market -> in-flight promise
    function loadLensIndex(market) {
      const m = market || state.market;
      const have = lensIdx[m];
      if (have && have.ok && Date.now() - have.at < LENS_IDX_TTL_MS) return Promise.resolve(have);
      if (lensIdxP[m]) return lensIdxP[m];
      const grab = (url) => fetchT(url, { cache: "no-cache" })
        .then((r) => (r.ok && !isSwFallback(r) ? r.json() : null)).catch(() => null);
      const p = Promise.all([
        grab(`data/phasemap/${m}/latest.json`),
        // No crypto Specs file exists (the lens never ran there) — the (since
        // removed) mynames.js guarded this identical fetch; this call and
        // phasemap-shared's were firing a live 404 on every CRYPTO visit.
        m !== "crypto" ? grab(`data/${m}_spec.json`) : Promise.resolve({ results: [] }),
      ]).then(([pm, sp]) => {
        const idx = { market: m,
                      phasemap: (pm && pm.results) || [],
                      specs: (sp && sp.results) || [],
                      at: Date.now(), ok: !!pm && !!sp };
        // A failed read never replaces a good older index of the same market.
        if (idx.ok || !lensIdx[m]) lensIdx[m] = idx;
        return lensIdx[m];
      }).finally(() => { if (lensIdxP[m] === p) delete lensIdxP[m]; });
      lensIdxP[m] = p;
      return p;
    }
    const srSector = (m, s) => (window.VivekSector ? window.VivekSector.pill(m, s) : "");
    const runSearch = async () => {
      const q = searchInput.value.trim().toLowerCase();
      if (!q) { renderRecent(); return; }   // #32: empty query → recent tickers
      const market = state.market;
      const idx = await loadLensIndex(market);
      if (searchInput.value.trim().toLowerCase() !== q) return;   // stale keystroke
      if (market !== state.market || idx.market !== market) return;   // R8: the market moved on
      const match = (sym, name) =>
        String(sym).toLowerCase().includes(q) || String(name || "").toLowerCase().includes(q);

      const vHits = ((state.data && state.data.results) || [])
        .filter((r) => match(r.symbol, r.name)).slice(0, 8);
      const pHits = idx.phasemap.filter((r) => match(r.ticker, r.name)).slice(0, 6);
      const sHits = idx.specs.filter((r) => match(r.symbol, r.name)).slice(0, 6);
      if (!vHits.length && !pHits.length && !sHits.length) {
        // "in any lens" only when every lens file was read
        searchResults.innerHTML = `<div class="sr-empty">No results for "${esc(searchInput.value)}" ${
          idx.ok ? "in any lens" : "on this scan. Not every other lens file loaded, so try again in a moment"}</div>`;
        return;
      }
      const rows = [];
      vHits.forEach((r) => {
        const href = `chart.html?m=${state.market}&s=${encodeURIComponent(r.symbol)}&mode=${state.mode}`;
        rows.push(`<a class="sr-row" href="${href}">
          <span class="sr-grade" style="color:${GRADE_VAR[r.grade] || "var(--grade-c)"}">${esc(r.grade)}</span>
          <span class="sr-sym">${esc(r.symbol)}${srSector(market, r.symbol)}</span>
          <span class="sr-name">${esc(r.name || "")}</span>
          <span class="sr-price">${fmtPrice(r.price)}</span>
        </a>`);
      });
      pHits.forEach((r) => {
        const dir = r.direction === "bearish" ? "bearish" : "bullish";
        const href = `chart.html?m=${state.market}&s=${encodeURIComponent(r.ticker)}&dir=${dir}&src=phasemap`;
        rows.push(`<a class="sr-row" href="${href}">
          <span class="sr-grade" style="color:var(--teal)">PM</span>
          <span class="sr-sym">${esc(r.ticker)}${srSector(market, r.ticker)}</span>
          <span class="sr-name">${esc(r.name || "")} · ${esc(r.state)} ${esc(r.tier || "")} ${dir === "bearish" ? "▼" : "▲"}</span>
          <span class="sr-price">${r.metrics && r.metrics.close != null ? fmtPrice(r.metrics.close) : ""}</span>
        </a>`);
      });
      sHits.forEach((r) => {
        const href = `chart.html?m=${state.market}&s=${encodeURIComponent(r.symbol)}&mode=spec&src=specs`;
        rows.push(`<a class="sr-row" href="${href}">
          <span class="sr-grade" style="color:var(--orange)">⚡</span>
          <span class="sr-sym">${esc(r.symbol)}${srSector(market, r.symbol)}</span>
          <span class="sr-name">${esc(r.name || "")} · SPEC ${esc(r.grade)} · ${r.spike_ratio}× vol</span>
          <span class="sr-price">${fmtPrice(r.price)}</span>
        </a>`);
      });
      searchResults.innerHTML = rows.join("");
      // Record the ticker into Recent, then close, when a result is picked (#32).
      searchResults.querySelectorAll(".sr-row").forEach((a) => a.addEventListener("click", () => {
        try { const u = new URL(a.href, location.href); recordRecent(u.searchParams.get("s"), u.searchParams.get("m")); } catch (_) {}
        closeSearch();
      }));
    };
    // Debounced ~150ms (UI Wave 1): one search per typing pause, not one per
    // keystroke — the stale-keystroke guard above still drops late responses.
    // The lens files are asked for the moment the box has the focus, not at
    // the first pause in the typing.
    if (searchInput) searchInput.addEventListener("focus", () => { if (!saveData()) loadLensIndex(state.market); });
    let _searchT = null;
    if (searchInput) searchInput.addEventListener("input", () => {
      clearTimeout(_searchT);
      _searchT = setTimeout(runSearch, 150);
    });

    // Touch-slop guard (v2 #34): a scroll that starts on a row must never
    // expand it. Track finger travel and swallow the click that follows a drag.
    // Also hosts long-press detection (#45): hold ~480ms on a row without
    // moving → a Chart/Journal quick-action sheet, and the click that
    // follows the release is swallowed so the row doesn't also expand.
    const rowsHost = $("#results");
    let _slop = 0, _sx = 0, _sy = 0, _lpT = null, _lpFired = false;
    const cancelLongPress = () => { if (_lpT) { clearTimeout(_lpT); _lpT = null; } };
    rowsHost.addEventListener("touchstart", (e) => {
      const t = e.touches[0]; _slop = 0; _sx = t.clientX; _sy = t.clientY; _lpFired = false;
      const wrap = e.target.closest(".row-wrap");
      if (!wrap || e.target.closest(".row-expand, .row-copy-debug, a")) return;
      cancelLongPress();
      _lpT = setTimeout(() => {
        _lpFired = true;
        if (navigator.vibrate) { try { navigator.vibrate(15); } catch (_) {} }
        openQuickActions(wrap.dataset.sym);
      }, 480);
    }, { passive: true });
    rowsHost.addEventListener("touchmove", (e) => {
      const t = e.touches[0];
      _slop = Math.max(_slop, Math.hypot(t.clientX - _sx, t.clientY - _sy));
      if (_slop > 10) cancelLongPress();
    }, { passive: true });
    rowsHost.addEventListener("touchend", cancelLongPress, { passive: true });
    rowsHost.addEventListener("touchcancel", cancelLongPress, { passive: true });

    // UI100 review (2026-10-20): an open panel's "more" follows the layout —
    // a resize / rotation re-wraps the narrative, and so can a late font.
    window.addEventListener("resize", refitOpenWhy, { passive: true });
    try { if (document.fonts) document.fonts.addEventListener("loadingdone", refitOpenWhy); } catch (_) {}

    // Row interactions (delegated): copy-debug, chart link, expand details.
    $("#results").addEventListener("click", (e) => {
      if (_slop > 12) { _slop = 0; return; }   // drag, not a tap (v2 #34)
      if (_lpFired) { _lpFired = false; return; }   // long-press opened the sheet (#45)
      const copyBtn = e.target.closest(".row-copy-debug");
      if (copyBtn) {
        const sym = copyBtn.dataset.sym;
        const raw = (state.data && state.data.results || []).find((x) => x.symbol === sym);
        // v5 split: copy the MERGED row when the sidecar is in (the button
        // lives inside an expanded panel, so it normally is); fall back to
        // the summary row rather than copying nothing.
        const r = mergeDetail(raw, state.detail.gen === detailKey() ? state.detail.rows : null,
                              needsDetail(state.data)) || raw;
        if (r && navigator.clipboard) {
          navigator.clipboard.writeText(JSON.stringify(r, null, 2)).then(() => {
            copyBtn.style.color = "var(--green)";
            setTimeout(() => { copyBtn.style.color = ""; }, 1400);
          }).catch(() => {});
        }
        e.stopPropagation();
        return;
      }
      if (e.target.closest("a.tkr") || e.target.closest("a.row-spark")) return;  // -> chart page
      // the sector word: only its names, and every name again on the next press
      const sec = e.target.closest("[data-sector]");
      if (sec) { pickSector(sec.dataset.sector === sectorOn() ? null : sec.dataset.sector, sec.closest(".row-wrap")); return; }
      // UI100 #45: "more" un-clamps the narrative (and "less" clamps it back).
      const more = e.target.closest(".vk-more");
      if (more) {
        const why = more.previousElementSibling;
        const expanded = !!(why && why.classList.toggle("is-open"));
        more.textContent = expanded ? "less" : "more";
        more.setAttribute("aria-expanded", String(expanded));
        // "less" at a width where the text now fits: no "more" to offer.
        if (!expanded) fitWhyMore(more.closest(".detail-inner"));
        return;
      }
      // A click INSIDE the open panel never collapses the row — only its
      // header does (2026-10-20: tapping the size inputs, the narrative or a
      // tip used to fold the panel shut under the finger; on touch a titled
      // element there only reads its tip, nav.js tipPop).
      if (e.target.closest(".detail-anim")) return;
      // #49: the "+N" overflow chip expands the row directly (explicit — it
      // also fell through before, but now it's an obvious affordance).
      const wrap = e.target.closest(".row-wrap");
      if (wrap) toggleRowOpen(wrap);
    });

    // #50: keyboard — Enter/Space expands the focused row; ←/→ switch grade
    // tabs (skipped while typing in the search field).
    $("#results").addEventListener("keydown", (e) => {
      const wrap = e.target.closest && e.target.closest(".row-wrap");
      if (!wrap) return;
      // Keys inside the open panel are the panel's own (Copy plan, "more",
      // the size inputs) — same rule as the click handler above.
      if (e.target.closest(".detail-anim")) return;
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggleRowOpen(wrap); }
    });
    document.addEventListener("keydown", (e) => {
      if (["INPUT", "TEXTAREA"].includes((document.activeElement || {}).tagName)) return;
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      const order = ["aplus", "a", "watch"];
      const i = order.indexOf(tabNow().shown);   // from the tab on screen
      if (i < 0) return;
      const next = order[(i + (e.key === "ArrowRight" ? 1 : order.length - 1)) % order.length];
      const btn = document.querySelector(`#tabs .seg-btn[data-tab="${next}"]`);
      if (btn) { e.preventDefault(); btn.click(); }
    });
  }

  // Shared row expand/collapse (#49/#50): fills the lazy panel on first open
  // and keeps aria-expanded honest for a11y.
  function toggleRowOpen(wrap) {
    if (!wrap.classList.contains("open")) fillDetail(wrap);
    const open = wrap.classList.toggle("open");
    wrap.setAttribute("aria-expanded", open ? "true" : "false");
    // UI100 review: re-measure "more" once .open applies — the width may have
    // changed since the panel was filled (see fitWhyMore).
    if (open) requestAnimationFrame(() => fitWhyMore(wrap.querySelector(".detail-inner")));
  }

  // ---- live clocks ----------------------------------------------------------
  // (UI100 #11, 2026-10-20: the hourly trader quote left the deck footer, and
  //  its 40-quote table with it.)
  // The header's city clocks live in js/clocks.js (every page carries them,
  // owner 2026-12-16); this page only tells it when the next re-read is due.

  // The browser asked for less data (a phone on Data Saver): nothing is
  // downloaded ahead of being wanted.
  const saveData = () => !!(navigator.connection && navigator.connection.saveData);

  // The full plans behind a row (ensureDetail), fetched while the page is idle
  // so the first row opened does not wait for them. A failure stays quiet
  // here: opening a row asks again, and that panel carries the Retry.
  function warmDetail() {
    if (!saveData()) ensureDetail().catch(() => {});
  }

  // Warm the other markets in the background after first paint so the
  // ASX / NASDAQ / CRYPTO toggle renders instantly from cache.
  function prefetchMarkets() {
    if (saveData()) return;
    for (const m of ["asx", "nasdaq", "crypto"]) {
      const key = `${m}:${state.mode}`;
      if (m === state.market || state.cache[key]) continue;
      fetchT(dataFile(m, state.mode), { cache: "no-cache" })
        .then((r) => (r.ok && !isSwFallback(r) ? r.json() : null))   // B21: an offline copy is not a fresh warm
        .then((d) => {
          if (d && !state.cache[key]) {
            state.cache[key] = d; state.cacheAt[key] = Date.now();
            cacheSet(key, d); cacheSetHead(key, d);
          }
        })
        .catch(() => {});
    }
  }


  // ── Per-setup position sizing (UX-20 #12) ────────────────────────────────
  // Shared with the row-detail builder AND the delegated input handler: turn
  // (account, risk %, stop distance, entry) into a units/notional/1R line.
  //
  // S5 (owner ruling 2026-12-02): the saved account is A$ (the owner's). On an
  // A$ row it is used as is; on a US$ row (NASDAQ, crypto) it is converted at
  // the published AUD/USD (public/js/fx.js) and the line captions the rate and
  // its date. Every figure is labelled with the ROW's currency. FX never
  // blocks: the rate is known synchronously (published, last-known-good or the
  // config fallback, each captioned for what it is).
  function sizeCalcText(acct, riskP, dist, entry, cur, fxApi) {
    const FX = fxApi || window.VivekFx;
    const rowIsAud = cur === "A$";
    const ccy = FX ? FX.curLabel(cur) : (cur || "$");
    const fx = FX ? FX.current() : null;
    const conv = FX ? FX.audIn(acct, rowIsAud, fx) : { amount: acct, converted: false };
    const acctRow = conv.amount;
    const riskD = acctRow * riskP / 100;
    const sh = riskD / dist;
    const units = sh >= 100 ? Math.floor(sh) : +sh.toFixed(4);
    const notional = sh * entry;
    const lev = notional > acctRow ? ` · ×${(notional / acctRow).toFixed(1)} lev` : "";
    const src = conv.converted
      ? `(${riskP}% of A$${Math.round(acct).toLocaleString()} acct = ${esc(ccy)}${Math.round(acctRow).toLocaleString()} at ${esc(FX.fxCaption(fx))})`
      : `(${riskP}% of A$${Math.round(acct).toLocaleString()} acct)`;
    const tip = conv.converted
      ? `Your saved account is A$; this row trades in ${ccy}, so it is converted at the scan's published AUD/USD (data/fx.json)`
      : "Your saved account is A$, the same currency as this row";
    return `<b>${units.toLocaleString()}</b> units ≈ ${esc(ccy)}${Math.round(notional).toLocaleString()} notional · ` +
      `1R = ${esc(ccy)}${riskD.toFixed(0)} <span class="vk-size-src" title="${esc(tip)}">${src}</span>${lev}`;
  }
  // Repaint every SET size line once the published rate lands (a row expanded
  // before fx.json answered was sized at the last-known-good/fallback rate).
  function repaintSizeLines() {
    let acct = 0, riskP = 1;
    try {
      acct = +(localStorage.getItem("gbs:mysize-acct") || 0);
      riskP = +(localStorage.getItem("gbs:mysize-risk") || 1);
    } catch (_) { return; }
    if (!(acct > 0 && riskP > 0)) return;
    document.querySelectorAll(".vk-size").forEach((wrap) => {
      const out = wrap.querySelector(".vk-size-out");
      const entry = numAttrOf(wrap.dataset.entry), stop = numAttrOf(wrap.dataset.stop);
      const dist = Math.abs(entry - stop);
      if (out && out.innerHTML && dist > 0) out.innerHTML = sizeCalcText(acct, riskP, dist, entry, state.cur);
    });
  }
  if (window.VivekFx) window.VivekFx.load().then(repaintSizeLines, () => {});
  // One listener for every expanded row's mini-form (rows render lazily).
  document.addEventListener("input", (e) => {
    const inp = e.target && e.target.closest && e.target.closest(".vk-size-in");
    if (!inp) return;
    const wrap = inp.closest(".vk-size");
    if (!wrap) return;
    const acct = +((wrap.querySelector('[data-k="acct"]') || {}).value || 0);
    const riskP = +((wrap.querySelector('[data-k="risk"]') || {}).value || 0);
    try {
      localStorage.setItem("gbs:mysize-acct", String(acct));
      localStorage.setItem("gbs:mysize-risk", String(riskP));
    } catch (_) {}
    const out = wrap.querySelector(".vk-size-out");
    const entry = numAttrOf(wrap.dataset.entry), stop = numAttrOf(wrap.dataset.stop);
    const dist = Math.abs(entry - stop);
    if (out) out.innerHTML = (acct > 0 && riskP > 0 && dist > 0)
      ? sizeCalcText(acct, riskP, dist, entry, state.cur) : "";
  });

  // ── Fix-10 #4: copy-plan — one tap turns a row's plan into pasteable text.
  document.addEventListener("click", async (e) => {
    const b = e.target.closest && e.target.closest("[data-copyplan]");
    if (!b) return;
    const sym = b.getAttribute("data-copyplan");
    const r = ((state.data || {}).results || []).find((x) => x.symbol === sym);
    if (!r) return;
    const cur = state.cur || "$";
    const p = (v) => (v == null || !isFinite(v)) ? "—" : cur + num(v);
    const txt = `${r.symbol} ${r.dir || "LONG"} — entry ${p(r.entry)} · SL ${p(r.stop)} · ` +
      `TP1 ${p(r.tp1)} / TP2 ${p(r.tp2)} / TP3 ${p(r.tp3)} · R:R ${(r.rr || 0).toFixed(2)} ` +
      `(${r.headline_tf || "1D"} plan · ${r.grade || ""} · Vivek 5.0)`;   // no "not advice" tail: owner, 2026-09-28
    const done = (ok) => {
      b.textContent = ok ? "✓ Copied" : "✗ Copy blocked";
      setTimeout(() => { b.textContent = "⧉ Copy plan"; }, 1600);
    };
    try { await navigator.clipboard.writeText(txt); done(true); } catch (_) { done(false); }
  });

  // ── Fix-10 #6: ⏰ chip on rows that have an armed price-alert line ────────
  let alertSyms = new Set();
  function refreshAlertSyms() {
    alertSyms = new Set();
    try {
      const pre = `gbs:palerts:${state.market}:`;
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i);
        if (!k || k.indexOf(pre) !== 0) continue;
        const list = JSON.parse(localStorage.getItem(k) || "[]");
        if (Array.isArray(list) && list.length) alertSyms.add(k.slice(pre.length));
      }
    } catch (_) {}
  }

  // ── Price-alert lines set on the chart page (UX-20 #4) ───────────────────
  // The chart's 🔔 tool stores one-shot alerts in gbs:palerts:<market>:<SYM>
  // with the price at creation (ref). Every scan load re-checks them against
  // the fresh prices, so an alert fires even when the chart tab is long
  // closed. Crossed = price moved to the other side of the line since it was
  // set. Fired alerts are deleted (one-shot). Setting the alert WAS the
  // opt-in, so this needs only browser permission — not the 🔔 bell flag.
  function checkPriceAlerts(results) {
    if (!("Notification" in window) || Notification.permission !== "granted") return;
    const pre = `gbs:palerts:${state.market}:`;
    const keys = [];
    try {
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i);
        if (k && k.indexOf(pre) === 0) keys.push(k);
      }
    } catch (_) { return; }
    const pf = (x) => x >= 100 ? (+x).toFixed(2) : x >= 1 ? (+x).toFixed(3) : (+x).toFixed(4);
    keys.forEach((k) => {
      const sym = k.slice(pre.length);
      const row = (results || []).find((r) => String(r.symbol).toUpperCase() === sym);
      if (!row || row.price == null) return;
      let list = [];
      try { list = JSON.parse(localStorage.getItem(k) || "[]") || []; } catch (_) { return; }
      if (!list.length) return;
      const keep = list.filter((a) => {
        const crossed = a && a.p != null && a.ref != null &&
          ((a.ref < a.p && row.price >= a.p) || (a.ref > a.p && row.price <= a.p));
        if (!crossed) return true;
        try {
          new Notification(`⏰ ${sym} crossed ${pf(a.p)}`, {
            body: `Last scanned close ${pf(row.price)} · ${state.market.toUpperCase()} — the alert line you set on the chart`,
            icon: "icons/icon-192.png", tag: `pa:${state.market}:${sym}:${a.p}`,
          });
        } catch (_) {}
        return false;
      });
      try {
        if (keep.length) localStorage.setItem(k, JSON.stringify(keep));
        else localStorage.removeItem(k);
      } catch (_) {}
    });
  }

  // Triple-lens browser notification (the star-arm variant, notifyWatchArms,
  // went with the stars 2026-09-21). Same 🔔 permission + once-per-day dedupe.
  function notifyEnabled() {
    try { return localStorage.getItem("gbs:notify") === "1" &&
      "Notification" in window && Notification.permission === "granted"; }
    catch (_) { return false; }
  }
  function notifyTriples(rows) {
    if (!notifyEnabled()) return;
    let seen = {};
    try { seen = JSON.parse(localStorage.getItem("gbs:notified") || "{}"); } catch (_) {}
    const day = new Date().toISOString().slice(0, 10);
    (rows || []).filter((x) => x.count >= 3).forEach((x) => {
      const k = `${day}:${state.market}:${x.ticker}:${x.side}`;
      if (seen[k]) return;
      seen[k] = 1;
      try {
        new Notification("\uD83C\uDFAF Triple-lens alignment", {
          body: `${x.ticker} ${x.side.toUpperCase()} \u00b7 ${state.market.toUpperCase()} \u2014 ${x.lenses.join(" + ")}`,
          icon: "icons/icon-192.png", tag: k,
        });
      } catch (_) {}
    });
    try {
      const pruned = Object.fromEntries(Object.entries(seen).filter(([k]) => k.startsWith(day)));
      localStorage.setItem("gbs:notified", JSON.stringify(pruned));
    } catch (_) {}
  }

  function wireNotifyBell() {
    const btn = document.getElementById("notify-btn");
    if (!btn || !("Notification" in window)) { if (btn) btn.hidden = true; return; }
    const paint = () => {
      const on = notifyEnabled();
      btn.style.opacity = on ? "1" : "0.45";
      btn.title = on ? "Browser alerts ON for triple-lens alignments — click to turn off"
                     : "Click to get a browser alert when a TRIPLE-lens alignment appears";
    };
    btn.addEventListener("click", async () => {
      try {
        if (notifyEnabled()) { localStorage.setItem("gbs:notify", "0"); paint(); return; }
        const perm = await Notification.requestPermission();
        if (perm === "granted") localStorage.setItem("gbs:notify", "1");
      } catch (_) {}
      paint();
    });
    paint();
  }
  wireNotifyBell();
  wireViewsMenu();   // UX-20 #2
  wireSectorMenu();
  // The words came after the first rows (a first visit), or moved: the chip line's
  // budget, the sort, the tabs and the menu all read them, so paint the lot again.
  // Somebody already down the list keeps the row in the middle of the screen: on a
  // phone a row with no chips grows by a line when its word comes.
  if (window.VivekSector) window.VivekSector.load().then((moved) => {
    if (!moved || !state.data) return;
    const mid = window.scrollY > 80 ? document.elementFromPoint(window.innerWidth / 2, window.innerHeight / 2) : null;
    keepRowStill(mid && mid.closest("#results .row-wrap"), repaintForSector);
  });

  initKeyboard();
  bind();
  loadBotActivity();
  if (!MEASURE) setInterval(() => { if (!document.hidden) loadBotActivity(true); }, 180000);
  // Keep the relative "Last scanned" + freshness badge honest while the tab
  // sits open — a "4m ago" that silently ages to 40m would read as live.
  if (!MEASURE) setInterval(() => {
    if (document.hidden || !state.data || state.dataKey !== viewKey()) return;   // R7: never over "Loading…"
    updateScanTitle(state.data);
    renderFreshness(state.data);
    refreshScanAgeChips();   // #53: keep open panels' "scanned Xm ago" honest
  }, 30000);
  // UX #2: refresh the system-status pill every 5 min while the tab is open.
  if (!MEASURE) sysPill();
  if (!MEASURE) setInterval(() => { if (!document.hidden) renderSystemStatus(); }, 300000);
  // #61: idle-time prefetch of the other markets (requestIdleCallback with a
  // timer fallback) — was a fixed 300ms that could contend with first paint.
  const whenIdle = (fn) => (window.requestIdleCallback
    ? requestIdleCallback(fn, { timeout: 2000 }) : setTimeout(fn, 400));
  load().then(() => {
    // ?lite=1 (perf measurement): skip the auto-refresh timer + idle cross-market
    // prefetch so the trace sees a stable payload, not a random ~1.6MB extra.
    if (!MEASURE) startAutoRefresh();
    if (!MEASURE) whenIdle(warmDetail);
    if (!MEASURE) whenIdle(prefetchMarkets);
    if (!MEASURE) whenIdle(renderSystemStatus);   // UX #2: status pill after first paint
    if (!MEASURE) whenIdle(maybeOnboard);         // UX #3: first-visit intro (once, ever)
    // `whenIdle` is a const: calling it above its own declaration is a
    // temporal-dead-zone ReferenceError at boot, which `node --check` passes.
    // #69: first-paint→interactive timing beacon (console only) — before/after
    // evidence for the perf program, zero UI cost.
    try {
      const nav = performance.getEntriesByType("navigation")[0];
      const fp = (performance.getEntriesByName("first-contentful-paint")[0] || {}).startTime;
      requestAnimationFrame(() => console.info(
        `[perf] rows painted @ ${Math.round(performance.now())}ms` +
        (fp ? ` · FCP ${Math.round(fp)}ms` : "") +
        (nav ? ` · DOMContentLoaded ${Math.round(nav.domContentLoadedEventEnd)}ms` : "")));
    } catch (_) {}
  });

  // #60: one-time purge of legacy localStorage keys left by retired features —
  // reclaims quota for the keys still in use. v2 (2026-10-09) adds the removed
  // Eyes strip's dismissal marks and walk order; removeItem is idempotent, so
  // the v1 list simply runs once more, and the v1 marker goes with it.
  (function purgeLegacyKeys() {
    try {
      if (localStorage.getItem("gbs:purged:v2")) return;
      const DEAD = ["gbs:pulse", "gbs:cache:pullback", "gbs:cache:reversal", "gbs:cache:short",
        "gbs:scalp", "gbs:track", "gbs:mode", "gbs:debug:pulse",
        "gbs:eyes_seen", "gbs:eyes_chain", "gbs:purged:v1"];
      DEAD.forEach((k) => localStorage.removeItem(k));
      // Old per-mode scan caches (gbs:cache:<market>:pullback etc.) — only the
      // vivek ones are live now.
      for (let i = localStorage.length - 1; i >= 0; i--) {
        const k = localStorage.key(i);
        if (k && /^gbs:cache:.*:(pullback|reversal|short|scalp)$/.test(k)) localStorage.removeItem(k);
      }
      localStorage.setItem("gbs:purged:v2", "1");
    } catch (_) {}
  })();
})();
