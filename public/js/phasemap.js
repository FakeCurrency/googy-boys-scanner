/* js/phasemap.js?v=31 */
/* PHASEMAP tab — renders public/data/phasemap/<market>/latest.json.
   Read-only view of the nightly scan snapshot; no live queries.
   Cards click through to chart.html (src=phasemap) with every zone on the chart. */
(() => {
  "use strict";

  const VIEWS = {
    setups:   ["RUNNING", "DISPLACED"],
    watch:    ["TRAP_SET", "SWEPT"],
    rotation: ["STALLED"],
    ended:    ["COMPLETE", "DEAD"],
    all:      ["TRAP_SET", "SWEPT", "DISPLACED", "RUNNING", "STALLED", "COMPLETE", "DEAD"],
  };
  const PAGE = 60;
  const MARKETS = ["asx", "nasdaq", "crypto"];

  // Filter state persists across reloads (like pm-market always has) so the
  // tab reopens exactly how it was left. q stays ephemeral on purpose.
  const lsGet = (k, fallback, ok) => {
    try {
      const v = localStorage.getItem(k);
      return v != null && (!ok || ok(v)) ? v : fallback;
    } catch (_) { return fallback; }
  };
  const lsSet = (k, v) => { try { localStorage.setItem(k, v); } catch (_) {} };

  // The phone breakpoint the page's CSS folds at (nav pills, filter drawer).
  const isPhone = () => {
    try { return !!(window.matchMedia && window.matchMedia("(max-width: 680px)").matches); }
    catch (_) { return false; }
  };
  // On a phone the multi-lens strip is one line: this many names, then "+N more".
  const CONF_CAP_PHONE = 3;

  const state = {
    data: null, q: "", shown: PAGE,
    // Audit 2026-12-02 (R5): true from a market switch (or retry) until that
    // market's answer lands. While it is set nothing paints a card: the old
    // market's rows are gone the moment the switch is tapped, so a filter,
    // tab or search tap during the load cannot redraw them with links to the
    // NEW market's chart.
    loading: true,
    gen: 0,         // load generation: a reply from an older load is dropped
    ctrl: null,     // that load's AbortController (aborted by the next load)
    view: lsGet("pm-view", "setups", (v) => v in VIEWS),
    tier: lsGet("pm-tier", "all"),
    dir:  lsGet("pm-dir", "all"),
    sort: lsGet("pm-sort", "default"),
    // UI100 #67 (2026-10-20): a phone with no saved density opens COMPACT
    // (one line per name, and a small one for its sector's word since
    // 2027-01-01); a saved pick always wins.
    density: lsGet("pm-density", isPhone() ? "compact" : "full",
      (v) => ["full", "cozy", "compact"].includes(v)),
    focusIdx: -1,   // keyboard-focused card
    market: (() => {
      // A market named in the link (?m=nasdaq) wins over the saved one.
      try {
        const q = (new URLSearchParams(location.search).get("m") || "").toLowerCase();
        if (MARKETS.includes(q)) return q;
      } catch (_) {}
      try {
        const m = localStorage.getItem("pm-market");
        return MARKETS.includes(m) ? m : "asx";
      } catch (_) { return "asx"; }
    })(),
    // User-controlled view filter only — the ILLIQUID tag itself can never be
    // disabled (spec guardrail 7). Defaults to showing everything.
    hideIlliquid: (() => {
      try { return localStorage.getItem("pm-hide-illiquid") === "1"; }
      catch (_) { return false; }
    })(),
  };

  const SKELETON = `<div class="pm-card pm-skel">
    <div class="pm-skel-line w40"></div><div class="pm-skel-line w70"></div>
    <div class="pm-skel-line"></div><div class="pm-skel-line w55"></div>
  </div>`;

  const $ = (sel, el = document) => el.querySelector(sel);
  const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];

  // Zone-native R:R — distance to the first live target vs distance to the
  // hard invalidation edge. The zone system's answer to the dashboard's R:R.
  function zoneRR(rec) {
    const c = rec.metrics && rec.metrics.close;
    if (c == null) return null;
    const hard = rec.zones.find((z) => z.id === "inv_hard");
    const tgt = rec.zones.find((z) => z.type === "TARGET" && z.status !== "CONSUMED" &&
      (rec.direction === "bearish" ? (z.low + z.high) / 2 < c : (z.low + z.high) / 2 > c));
    if (!hard || !tgt) return null;
    const bull = rec.direction !== "bearish";
    const reward = bull ? (tgt.low + tgt.high) / 2 - c : c - (tgt.low + tgt.high) / 2;
    const risk = bull ? c - hard.low : hard.high - c;
    if (risk <= 0 || reward <= 0) return null;
    return reward / risk;
  }

  function eventDate(rec) {   // most recent evidence bar — the FLASH sort key
    const m = rec.metrics || {};
    return m.displacement_date > (m.sweep_date || "") ? m.displacement_date
         : (m.sweep_date || "");
  }

  // CANONICAL NULL-LAST SORT (owner spec, audit 2026-12-02): a missing value
  // (null, undefined, NaN, "") sorts LAST in both directions; the direction
  // is an argument, never sort-then-reverse.
  const { cmpNullLast } = VivekUtil;   // the one null-last comparator (js/util.js)

  function applySort(rows) {
    const tick = (a, b) => String(a.ticker || "").localeCompare(String(b.ticker || ""));
    const desc = (fn) => (a, b) => cmpNullLast(fn(a), fn(b), -1) || tick(a, b);
    if (state.sort === "fresh") return [...rows].sort(desc(eventDate));
    if (state.sort === "turnover")
      return [...rows].sort(desc((r) => r.metrics && r.metrics.avg_turnover_20d));
    if (state.sort === "zrr") return [...rows].sort(desc(zoneRR));
    return rows;   // default: tier/state order from the scan file
  }

  function chartURL(rec) {
    // The ORIGINAL chart page — full VIVEK-grade charting (multi-timeframe,
    // SMAs, drawing tools, live price, TradingView link) + the zones overlaid.
    // src=phasemap lets the chart's prev/next arrows step through THIS list —
    // flt carries the tab's filters + sort so stepping matches what you see.
    const flt = encodeURIComponent([state.view, state.tier, state.dir,
      state.hideIlliquid ? 1 : 0, state.sort].join("~"));
    return `chart.html?m=${state.market}&s=${encodeURIComponent(rec.ticker)}&dir=${rec.direction}&src=phasemap&flt=${flt}`;
  }

  // "Since you last checked" — a per-market snapshot of what the last visit
  // saw ("TICKER|direction" → state). Purely presentational: it only powers
  // the NEW / state-change badges and the catch-up banner.
  function seenKey() { return `pm-seen:${state.market}`; }
  function loadSeen() {
    try { return JSON.parse(localStorage.getItem(seenKey()) || "null"); }
    catch (_) { return null; }
  }
  function diffSinceLastVisit() {
    const prev = loadSeen();
    const cur = { run_date: state.data.run_date, as_of: state.data.as_of, states: {} };
    state.data.results.forEach((r) => { cur.states[`${r.ticker}|${r.direction}`] = r.state; });
    // same scan as last visit → nothing is "since you last checked". One
    // Melbourne day can carry two scans (the nightly's, then the one after the
    // close, 22 Dec 2026): the bar each read to tells them apart. A memory saved
    // before then has no as_of.
    const fresh = prev && (prev.run_date !== cur.run_date || (prev.as_of && prev.as_of !== cur.as_of));
    state.sinceInfo = fresh ? { seen: prev.as_of ? `bars to ${PM.fmtDay(prev.as_of)}`
      : `scan ${PM.fmtDay(prev.run_date)}`, added: 0, changed: 0 } : null;
    state.newKeys = new Set();
    state.changedFrom = {};
    if (fresh) {
      for (const [k, st] of Object.entries(cur.states)) {
        if (!(k in prev.states)) { state.newKeys.add(k); state.sinceInfo.added++; }
        else if (prev.states[k] !== st) { state.changedFrom[k] = prev.states[k]; state.sinceInfo.changed++; }
      }
    }
    lsSet(seenKey(), JSON.stringify(cur));
  }

  // UI100 #68/#72 (2026-10-20): one head line for every density, in the
  // order the eye wants it: ticker · side · state · grade · warnings, then
  // the extras (multi-lens, FLASHED, NEW), then CHART →. COMPACT renders that
  // line ALONE (the old compact hid ~105 nodes a card with CSS; it now never
  // builds them), and its extras group is one line high so a chip that does
  // not fit drops out of sight instead of wrapping the row. COZY skips the
  // stats line it never showed.
  // The sector word in COMPACT: a column of its own on a PC, a second small line on a
  // phone (phasemap.css), so the chips still line up and no warning chip loses its room.
  const sectorCell = (rec) => {
    const pill = typeof PM.sectorPillHTML === "function" ? PM.sectorPillHTML(state.market, rec.ticker) : "";
    return pill ? `<span class="pm-head-sec">${pill}</span>` : "";
  };
  function cardHTML(rec, idx) {
    const compact = state.density === "compact";
    // FLASH cue: the event printed on the market's newest completed bar —
    // review the chart now. Keyed off as_of (the BAR date), not run_date:
    // the nightly lands after Melbourne midnight, so run_date is a day past
    // the bar and this never fired in 21 snapshots (REFINE200 #196). An old
    // payload without as_of keeps the run_date reading.
    const m = rec.metrics || {};
    const asOf = state.data && (state.data.as_of || state.data.run_date);
    const flashed = asOf && (m.displacement_date === asOf || m.sweep_date === asOf);
    const confl = conflNow();
    const ci = confl ? confl.of(rec.ticker) : null;
    const aligned = ci && ci.side === (rec.direction === "bearish" ? "short" : "long");
    const key = `${rec.ticker}|${rec.direction}`;
    const isNew = state.newKeys && state.newKeys.has(key);
    const was = state.changedFrom && state.changedFrom[key];
    const extra = [
      aligned ? (compact ? PM.confluenceMarkHTML(ci, "PHASEMAP") : PM.confluenceChipHTML(ci, "PHASEMAP")) : "",
      flashed ? `<span class="pm-tag sp-spike" title="The sweep or displacement printed on the newest completed session — fresh evidence, review the chart">${compact ? "⚡" : "⚡ FLASHED"}</span>` : "",
      isNew ? '<span class="pm-tag pm-tag-new" title="Appeared since your last visit">NEW</span>' : "",
      was ? `<span class="pm-tag pm-tag-new" title="State changed since your last visit">${PM.esc(was.replace("_", " "))} → ${PM.esc(rec.state.replace("_", " "))}</span>` : "",
      rec._stale ? `<span class="pm-tag pm-tag-stale" title="Starred while a setup was live — it has since left the scan, shown from its last snapshot so you can keep monitoring">NO ACTIVE SETUP · last seen ${PM.esc(rec._staleDate || "")}</span>` : "",
    ].join("");
    // The warnings sit with side · state · grade, OUTSIDE the extras box
    // that may drop a chip: the ILLIQUID tag can never be disabled (spec).
    // UI100 review (2026-10-20): in COMPACT the CHART → cue is the extras
    // box's LAST item, so it is the first thing a tight line drops — at
    // 320px it pushed ILLIQUID past the card edge. The head line wraps
    // rather than clip a warning (phasemap.css).
    const cue = `<span class="pm-chart-cue" aria-hidden="true"><span class="pm-cue-word">CHART </span>→</span>`;
    const head = `<article class="pm-card pm-card-link${aligned && ci.count >= 3 ? " pm-card-triple" : ""}" data-idx="${idx}" data-href="${PM.esc(chartURL(rec))}" title="Open chart" tabindex="0">
      <div class="pm-card-head">
        <span class="pm-ticker">${PM.esc(rec.ticker)}</span>
        ${compact ? sectorCell(rec) : ""}${PM.headBadgesHTML(rec)}${PM.warnTagsHTML(rec)}
        ${compact ? `<span class="pm-head-extra">${extra}${cue}</span>`
          : `${extra ? `<span class="pm-head-extra">${extra}</span>` : ""}${cue}`}
      </div>`;
    if (compact) return head + "</article>";
    // UI100 #71: the engine's closing "not financial advice" sentence is
    // dropped on screen (and from read-aloud). #70: the narration clamps
    // (COZY 2 lines, FULL 3) and "more" opens it; the button stays hidden
    // until watchClamps() sees the clamp actually cut something.
    const narr = PM.stripDisclaimer(rec.narration);
    const speak = window.speechSynthesis
      ? `<button type="button" class="pm-speak" data-speak="${idx}" title="Read aloud" aria-label="Read analysis aloud">▶ READ</button>`
      : "";
    return `${head}
      ${PM.identityHTML(rec, state.market)}
      ${PM.stepperHTML(rec)}
      <div class="pm-ladder">${PM.ladderHTML(rec)}</div>
      ${rec.next ? `<div class="pm-next"><span class="pm-next-label">WANTED NEXT</span> ${PM.esc(rec.next)}</div>` : ""}
      ${PM.whyHTML(rec, true)}
      ${narr ? `<div class="pm-narr"><p class="pm-narration" id="pm-narr-${idx}">${PM.esc(narr)}</p>
        <div class="pm-narr-acts"><button type="button" class="pm-narr-more" data-more="${idx}" aria-expanded="false" aria-controls="pm-narr-${idx}" hidden>more ▾</button>${speak}</div></div>` : ""}
      ${state.density === "full" ? `<div class="pm-metrics">${PM.metricsHTML(rec)}</div>` : ""}
    </article>`;
  }

  // UI100 #70: "more" shows only on a narration the clamp cut. Measured as
  // each card nears the viewport, never all 60 at once (reading every
  // card's height would force the layout #74 lets the browser skip).
  let clampIO = null;
  function watchClamps(list) {
    if (clampIO) { clampIO.disconnect(); clampIO = null; }
    const cards = $$(".pm-card-link", list).filter((c) => $(".pm-narr", c));
    const measure = (card) => {
      const box = $(".pm-narr", card);
      const p = $(".pm-narration", box), btn = $(".pm-narr-more", box);
      if (p && btn && !box.classList.contains("is-open")) btn.hidden = p.scrollHeight <= p.clientHeight + 1;
    };
    if (typeof window.IntersectionObserver !== "function") {
      cards.forEach((c) => { const b = $(".pm-narr-more", c); if (b) b.hidden = false; });
      return;
    }
    clampIO = new window.IntersectionObserver((entries) => entries.forEach((en) => {
      if (!en.isIntersecting) return;
      clampIO.unobserve(en.target);
      measure(en.target);
    }), { rootMargin: "400px 0px" });
    cards.forEach((c) => clampIO.observe(c));
  }

  // Fuzzy ticker search: the query's characters must appear in the ticker in
  // order (subsequence), spaces ignored — "CB A" finds CBA, "wtc" finds WTC,
  // "bhp" B-H-P (B24, audit 2026-12-02: a query with a space in it matched
  // nothing). Names match on substring only (subsequence over long names =
  // noise). searchRank() orders the hits: an exact ticker, then a ticker
  // prefix, then a ticker substring, then everything else.
  const tickerQ = (q) => String(q || "").replace(/\s+/g, "");
  function fuzzyHit(q, s) {
    s = String(s || "").toUpperCase();
    q = tickerQ(q);
    if (!q) return false;
    if (s.includes(q)) return true;
    let i = 0;
    for (const ch of s) { if (ch === q[i]) { i++; if (i === q.length) return true; } }
    return false;
  }
  const matchRec = (rec, q) => !q || fuzzyHit(q, rec.ticker) ||
    String(rec.name || "").toUpperCase().includes(q);
  function searchRank(rec, q) {
    const t = String(rec.ticker || "").toUpperCase(), k = tickerQ(q);
    if (!k) return 3;
    return t === k ? 0 : t.startsWith(k) ? 1 : t.includes(k) ? 2 : 3;
  }

  // Every filter except the view tab. The tab counts (B23) and the list
  // both read it, so a tab's badge always counts what that tab would show.
  // (D3: the "watchlist" no-op branch iterated a hard-coded empty object;
  // it went with the watchlist on 2026-09-21 and an unknown saved view now
  // reads as SETUPS.)
  const viewStates = (v) => (Object.prototype.hasOwnProperty.call(VIEWS, v) ? VIEWS[v] : VIEWS.setups);
  function passesFilters(r, q) {
    return (state.tier === "all" || r.tier === state.tier) &&
      (state.dir === "all" || r.direction === state.dir) &&
      (!state.hideIlliquid || !(r.tags || []).includes("ILLIQUID")) &&
      matchRec(r, q);
  }

  function filtered() {
    const q = state.q.trim().toUpperCase();
    const states = viewStates(state.view);
    const rows = applySort(state.data.results.filter((r) =>
      states.includes(r.state) && passesFilters(r, q)));
    // a search puts its best ticker matches first (stable: the sort above
    // still orders each rank)
    return q ? rows.map((r, i) => [searchRank(r, q), i, r])
      .sort((a, b) => a[0] - b[0] || a[1] - b[1]).map((x) => x[2]) : rows;
  }

  function render() {
    const list = $("#pm-list");
    list.className = `pm-list pm-density-${state.density}`;
    renderActiveChips();
    renderSinceBanner();
    renderCounts();
    // R14: the cards are rebuilt (or swapped for the skeleton on a market
    // switch / retry), so a reading in progress loses the only button that
    // could stop it -- stop it now, BEFORE the no-data early return.
    if (typeof PM.stopSpeak === "function") PM.stopSpeak();
    // No market loaded: while a load runs the skeleton stays up (R5: never
    // the previous market's cards); after a failure load() painted the
    // reason and its retry button, which a filter tap must not wipe.
    if (!state.data) {
      if (state.loading) list.innerHTML = SKELETON.repeat(4);
      $("#pm-more").hidden = true;
      return;
    }
    if (state.spareStrip) renderConfBanner();   // nothing aligned: its empty line goes with this redraw
    const rows = filtered();
    const shown = rows.slice(0, state.shown);
    list.innerHTML = shown.length
      ? shown.map(cardHTML).join("")
      : `<div class="pm-empty">Nothing matches this view right now.</div>`;
    $("#pm-more").hidden = rows.length <= state.shown;
    state.focusIdx = -1;

    $$(".pm-card-link", list).forEach((card) => {
      card.addEventListener("click", (e) => {
        if (e.target.closest(".pm-speak") || e.target.closest(".pm-narr-more")
          || e.target.closest(".pm-why") || e.target.closest(".pm-term")) return;
        const rec = shown[+card.dataset.idx];
        if (rec) window.location.href = chartURL(rec);
      });
      // Enter opens the focused card (full keyboard path through the list).
      // Only the card itself: Enter on a button inside it (READ, more, a
      // glossary term) bubbled here and left for the chart as well.
      card.addEventListener("keydown", (e) => {
        if (e.key !== "Enter" || e.target !== card) return;
        const rec = shown[+card.dataset.idx];
        if (rec) window.location.href = chartURL(rec);
      });
    });
    // "Why flagged" builds its list on the first open (UI100 #74); its
    // glossary terms are caught by the one #pm-list listener in wire()
    $$(".pm-why", list).forEach((d) => d.addEventListener("toggle", () => {
      if (!d.open || $("ul", d)) return;
      const rec = shown[+d.closest(".pm-card-link").dataset.idx];
      if (rec) d.insertAdjacentHTML("beforeend", PM.whyListHTML(rec));
    }));
    $$(".pm-speak", list).forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const rec = shown[+btn.dataset.speak];
        if (rec) PM.toggleSpeak(btn, PM.stripDisclaimer(rec.narration));
      });
    });
    $$(".pm-narr-more", list).forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const box = btn.closest(".pm-narr");
        const open = box.classList.toggle("is-open");
        btn.setAttribute("aria-expanded", String(open));
        btn.textContent = open ? "less ▴" : "more ▾";
      });
    });
    watchClamps(list);
  }

  // UI100 review (2026-10-20): the multi-lens read a card or the strip may
  // use is the CURRENT market's only. state.confl used to outlive a failed
  // market switch, so "+N more" or a rotate after ASX -> NASDAQ (NASDAQ's
  // file failing) drew 39 ASX names linking to chart.html?m=nasdaq. A fetch
  // result applies only to the market it was started for.
  const conflNow = () => (state.confl && state.conflMarket === state.market ? state.confl : null);

  function renderConfBanner() {
    let el = document.getElementById("conf-banner");
    const confl = conflNow();
    const rows = confl ? confl.all() : [];
    // Not answered yet: an unseen one-name strip keeps its line, so the cards
    // under it do not slide down when the real one lands (2026-12-22).
    const waiting = !confl && (state.loading || !!state.data);
    state.spareStrip = false;
    if (!rows.length && !waiting) { if (el) el.remove(); return; }
    if (!el) {
      el = document.createElement("section");
      el.id = "conf-banner";
      el.className = "conf-banner";
      const anchor = document.querySelector("#pm-tabs");
      if (anchor && anchor.parentNode) anchor.parentNode.insertBefore(el, anchor);
      else return;
    }
    el.style.visibility = waiting ? "hidden" : "";
    if (waiting) {
      el.innerHTML = PM.confluenceBannerHTML([{ ticker: "–", lenses: [], count: 2 }], state.market, 1);
      return;
    }
    // UI100 #75 (2026-10-20): one line on a phone (CONF_CAP_PHONE names);
    // "+N more" opens the whole list, on a PC too, until the market changes.
    const cap = state.confOpen ? rows.length : isPhone() ? CONF_CAP_PHONE : 10;
    el.classList.toggle("is-open", !!state.confOpen);
    el.innerHTML = PM.confluenceBannerHTML(rows, state.market, cap);
    // UI100 review (2026-10-20): the one-line phone strip drops WHOLE names
    // until every item fits, so "+N more" is always on screen (at 320px it
    // sat past the clip and NASDAQ's 75 other names were unreachable; a
    // triple's "🎯 X ▲ ×3" pushed it off at 390-430px too).
    if (!state.confOpen && isPhone()) {
      const cut = () => el.scrollWidth > el.clientWidth + 1 ||
        Array.from(el.children || []).some((c) => c.scrollWidth > c.clientWidth + 1);
      for (let n = Math.min(cap, rows.length); n > 0 && cut();) {
        n--;
        el.innerHTML = PM.confluenceBannerHTML(rows, state.market, n);
      }
    }
    const more = el.querySelector("[data-conf-more]");
    if (more) more.addEventListener("click", () => { state.confOpen = true; renderConfBanner(); });
  }

  function renderCounts() {
    const counts = {};
    const q = state.q.trim().toUpperCase();
    const rows = state.data ? state.data.results.filter((r) => passesFilters(r, q)) : [];
    for (const [view, states] of Object.entries(VIEWS)) {
      counts[view] = rows.filter((r) => states.includes(r.state)).length;
    }
    // No scan in hand (loading, or the load failed): a dash, as on the deck's
    // grade tabs. "SETUPS 0" beside "Couldn't load" read as a real, empty scan.
    $$("[data-count]").forEach((el) => {
      el.textContent = state.data ? (counts[el.dataset.count] ?? 0) : "–";
    });
  }

  /* ── active-filter chips: everything non-default, each removable ───────── */
  const FILTER_DEFAULTS = { view: "setups", tier: "all", dir: "all", sort: "default" };
  function renderActiveChips() {
    const host = $("#pm-active");
    if (!host) return;
    const chips = [];
    const add = (label, reset) => chips.push({ label, reset });
    if (state.view !== FILTER_DEFAULTS.view) add(`view: ${state.view}`, () => setFilter("view", FILTER_DEFAULTS.view));
    if (state.tier !== "all") add(`tier: ${state.tier}`, () => setFilter("tier", "all"));
    if (state.dir !== "all") add(state.dir === "bullish" ? "longs only" : "shorts only", () => setFilter("dir", "all"));
    if (state.sort !== "default") add(`sort: ${state.sort}`, () => setFilter("sort", "default"));
    if (state.hideIlliquid) add("illiquid hidden", () => { state.hideIlliquid = false; lsSet("pm-hide-illiquid", "0"); syncFilterButtons(); state.shown = PAGE; render(); });
    if (state.q.trim()) add(`“${state.q.trim()}”`, () => { state.q = ""; $("#pm-search").value = ""; state.shown = PAGE; render(); });
    host.innerHTML = chips.length
      ? chips.map((c, i) => `<button class="pm-active-chip" data-i="${i}" title="Remove this filter">${PM.esc(c.label)} ✕</button>`).join("")
        + `<button class="pm-active-clear" title="Reset every filter">CLEAR ALL</button>`
      : "";
    host.hidden = !chips.length;
    $$(".pm-active-chip", host).forEach((b) => b.addEventListener("click", () => chips[+b.dataset.i].reset()));
    const clear = $(".pm-active-clear", host);
    if (clear) clear.addEventListener("click", () => {
      Object.assign(state, { ...FILTER_DEFAULTS, hideIlliquid: false, q: "" });
      ["view", "tier", "dir", "sort"].forEach((k) => lsSet(`pm-${k}`, FILTER_DEFAULTS[k]));
      lsSet("pm-hide-illiquid", "0");
      $("#pm-search").value = "";
      syncFilterButtons(); state.shown = PAGE; render();
    });
  }

  function setFilter(key, value) {
    state[key] = value;
    lsSet(`pm-${key}`, value);
    syncFilterButtons();
    state.shown = PAGE;
    render();
  }

  /* ── presets: one-click filter combos; customs saved in localStorage ───── */
  const BUILTIN_PRESETS = [
    { name: "⚡ FRESH", view: "setups", tier: "all", dir: "all", sort: "fresh", hideIlliquid: false },
    { name: "A+ LONGS", view: "all", tier: "A+", dir: "bullish", sort: "default", hideIlliquid: false },
    { name: "LIQUID SETUPS", view: "setups", tier: "all", dir: "all", sort: "turnover", hideIlliquid: true },
  ];
  function customPresets() {
    try { return JSON.parse(localStorage.getItem("pm-presets") || "[]"); }
    catch (_) { return []; }
  }
  // D3: a saved preset is untrusted input (hand-edited or from an older
  // build); each field falls back to its default rather than leaving
  // VIEWS[state.view] undefined.
  const PRESET_OK = {
    view: (v) => Object.prototype.hasOwnProperty.call(VIEWS, v),
    tier: (v) => typeof v === "string" && v.length > 0 && v.length < 12,
    dir: (v) => ["all", "bullish", "bearish"].includes(v),
    sort: (v) => ["default", "fresh", "turnover", "zrr"].includes(v),
  };
  function applyPreset(p) {
    if (!p || typeof p !== "object") return;
    const pick = (k) => (PRESET_OK[k](p[k]) ? p[k] : FILTER_DEFAULTS[k]);
    Object.assign(state, { view: pick("view"), tier: pick("tier"), dir: pick("dir"), sort: pick("sort"),
      hideIlliquid: !!p.hideIlliquid });
    ["view", "tier", "dir", "sort"].forEach((k) => lsSet(`pm-${k}`, state[k]));
    lsSet("pm-hide-illiquid", state.hideIlliquid ? "1" : "0");
    syncFilterButtons(); state.shown = PAGE; render();
  }
  function renderPresets() {
    const host = $("#pm-presets");
    if (!host) return;
    const customs = customPresets();
    host.innerHTML =
      [...BUILTIN_PRESETS.map((p, i) => `<button class="pm-chip pm-preset" data-b="${i}">${PM.esc(p.name)}</button>`),
       ...customs.map((p, i) => `<button class="pm-chip pm-preset" data-c="${i}">★ ${PM.esc(p.name)}<span class="pm-preset-x" data-x="${i}" title="Delete preset">✕</span></button>`),
       `<button class="pm-chip pm-preset-save" id="pm-preset-save" title="Save the current view/tier/direction/sort/liquidity combo as a preset">+ SAVE</button>`].join("");
    $$(".pm-preset[data-b]", host).forEach((b) => b.addEventListener("click", () => applyPreset(BUILTIN_PRESETS[+b.dataset.b])));
    $$(".pm-preset[data-c]", host).forEach((b) => b.addEventListener("click", (e) => {
      if (e.target.closest(".pm-preset-x")) return;
      applyPreset(customPresets()[+b.dataset.c]);
    }));
    $$(".pm-preset-x", host).forEach((x) => x.addEventListener("click", (e) => {
      e.stopPropagation();
      const cs = customPresets(); cs.splice(+x.dataset.x, 1);
      lsSet("pm-presets", JSON.stringify(cs)); renderPresets();
    }));
    $("#pm-preset-save").addEventListener("click", () => {
      const name = (prompt("Name this preset:") || "").trim().slice(0, 24);
      if (!name) return;
      const cs = customPresets().filter((p) => p.name !== name);
      cs.push({ name, view: state.view, tier: state.tier, dir: state.dir,
        sort: state.sort, hideIlliquid: state.hideIlliquid });
      lsSet("pm-presets", JSON.stringify(cs)); renderPresets();
    });
    // Freshly (re)built chips carry no active state — sync immediately so a
    // matching preset is highlighted from first paint (and after deletes).
    syncFilterButtons();
  }

  /* ── "since you last checked" banner ───────────────────────────────────── */
  function renderSinceBanner() {
    let el = $("#pm-since");
    const info = state.sinceInfo;
    if (!info || (!info.added && !info.changed) || state.sinceDismissed) { if (el) el.remove(); return; }
    if (!el) {
      el = document.createElement("div");
      el.id = "pm-since"; el.className = "pm-since";
      const list = $("#pm-list");
      list.parentNode.insertBefore(el, list);
    }
    const bits = [];
    if (info.added) bits.push(`<b>${info.added}</b> new name${info.added === 1 ? "" : "s"}`);
    if (info.changed) bits.push(`<b>${info.changed}</b> state change${info.changed === 1 ? "" : "s"}`);
    el.innerHTML = `<span>SINCE YOU LAST CHECKED (${PM.esc(info.seen)}): ${bits.join(" · ")} — look for the NEW / → badges.</span>` +
      `<button class="pm-since-x" title="Dismiss" aria-label="Dismiss">✕</button>`;
    $(".pm-since-x", el).addEventListener("click", () => { state.sinceDismissed = true; el.remove(); });
  }

  /* ── glossary drawer ───────────────────────────────────────────────────── */
  function openGlossary(term) {
    const drawer = $("#pm-gloss");
    if (!drawer) return;
    $("#pm-gloss-body").innerHTML = PM.glossaryHTML();
    drawer.hidden = false;
    document.body.classList.add("pm-gloss-open");
    if (term) {
      const target = $(`#gloss-${CSS.escape(term)}`, drawer);
      if (target) { target.scrollIntoView({ block: "start" }); target.classList.add("is-hit"); }
    }
  }
  function closeGlossary() {
    const drawer = $("#pm-gloss");
    if (drawer) drawer.hidden = true;
    document.body.classList.remove("pm-gloss-open");
  }

  /* ── keyboard: "/" search · arrows move · Enter open · Esc out ─────────── */
  function wireKeyboard() {
    document.addEventListener("keydown", (e) => {
      const inField = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || "");
      if (e.key === "Escape") {
        closeGlossary();
        if (inField) document.activeElement.blur();
        return;
      }
      if (e.key === "/" && !inField) {
        e.preventDefault(); $("#pm-search").focus(); $("#pm-search").select();
        return;
      }
      if ((e.key === "ArrowDown" || e.key === "ArrowUp") && !inField) {
        const cards = $$("#pm-list .pm-card-link");
        if (!cards.length) return;
        e.preventDefault();
        state.focusIdx = Math.min(cards.length - 1,
          Math.max(0, state.focusIdx + (e.key === "ArrowDown" ? 1 : -1)));
        cards[state.focusIdx].focus();
        cards[state.focusIdx].scrollIntoView({ block: "nearest" });
      }
    });
  }

  function wire() {
    $$("#pm-market .market-btn").forEach((btn) => btn.addEventListener("click", () => {
      if (btn.dataset.market === state.market) return;
      state.market = btn.dataset.market;
      try { localStorage.setItem("pm-market", state.market); } catch (_) {}
      VivekUtil.nameMarket(state.market);
      syncMarketButtons();
      state.shown = PAGE;
      load();
    }));
    $$("#pm-tabs .pm-tab").forEach((tab) => tab.addEventListener("click", () => {
      state.view = tab.dataset.view;
      lsSet("pm-view", state.view);
      syncFilterButtons();
      state.shown = PAGE;
      render();
    }));
    const chipGroup = (rootSel, key, dataKey) =>
      $$(rootSel + " .pm-chip").forEach((chip) => chip.addEventListener("click", () => {
        state[key] = chip.dataset[dataKey];
        lsSet(`pm-${key}`, state[key]);
        // One sync path for every chip class (2026-07-23): the old per-group
        // toggle here left PRESET chips stale — drifting off "A+ LONGS" via a
        // manual filter kept the preset lit. syncFilterButtons owns all of it.
        syncFilterButtons();
        state.shown = PAGE;
        render();
      }));
    chipGroup("#pm-tier-filter", "tier", "tier");
    chipGroup("#pm-dir-filter", "dir", "dir");
    chipGroup("#pm-sort-filter", "sort", "sort");
    chipGroup("#pm-density-filter", "density", "density");
    const liqBtn = $("#pm-liq-filter .pm-chip");
    if (liqBtn) {
      liqBtn.classList.toggle("is-active", state.hideIlliquid);
      liqBtn.addEventListener("click", () => {
        state.hideIlliquid = !state.hideIlliquid;
        try { localStorage.setItem("pm-hide-illiquid", state.hideIlliquid ? "1" : "0"); } catch (_) {}
        syncFilterButtons();   // covers this chip + preset match state
        state.shown = PAGE;
        render();
      });
    }
    $("#pm-search").addEventListener("input", (e) => {
      state.q = e.target.value;
      state.shown = PAGE;
      render();
    });
    $("#pm-more").addEventListener("click", () => { state.shown += PAGE; render(); });
    $("#pm-list").addEventListener("click", (e) => {
      const term = e.target.closest && e.target.closest(".pm-term");
      if (term) openGlossary(term.dataset.term);
    });
    // UI100 #69: the phone filter drawer (on a PC the button is hidden and
    // the rows always show)
    const fbtn = $("#pm-fbtn");
    if (fbtn) fbtn.addEventListener("click", () => {
      const open = $("#pm-filters").classList.toggle("is-open");
      fbtn.setAttribute("aria-expanded", String(!!open));
    });
    // A rotate or resize moves the narration clamp and the strip's cap.
    // Width only: a phone's URL bar showing/hiding fires resize too.
    if (typeof window.addEventListener === "function") {
      let lastW = window.innerWidth, t = 0;
      window.addEventListener("resize", () => {
        clearTimeout(t);
        t = setTimeout(() => {
          if (window.innerWidth === lastW) return;
          lastW = window.innerWidth;
          renderConfBanner();
          watchClamps($("#pm-list"));
        }, 200);
      });
    }
    const glossBtn = $("#pm-gloss-btn");
    if (glossBtn) glossBtn.addEventListener("click", () => openGlossary());
    const glossX = $("#pm-gloss-x");
    if (glossX) glossX.addEventListener("click", closeGlossary);
    const glossDrawer = $("#pm-gloss");
    if (glossDrawer) glossDrawer.addEventListener("click", (e) => {
      if (e.target === glossDrawer) closeGlossary();   // backdrop click
    });
  }

  function syncMarketButtons() {
    $$("#pm-market .market-btn").forEach((b) => {
      const on = b.dataset.market === state.market;
      b.classList.toggle("is-active", on);
      b.setAttribute("aria-selected", String(on));
    });
  }

  const SORT_LABEL = { fresh: "FRESH", turnover: "TURNOVER", zrr: "Z-R:R" };

  // Reflect restored/preset state into every control — the HTML's hardcoded
  // is-active defaults only match a first-ever visit.
  function syncFilterButtons() {
    $$("#pm-tabs .pm-tab").forEach((t) => {
      const on = t.dataset.view === state.view;
      t.classList.toggle("is-active", on);
      t.setAttribute("aria-selected", String(on));
    });
    const syncGroup = (rootSel, dataKey, value) =>
      $$(rootSel + " .pm-chip").forEach((c) => c.classList.toggle("is-active", c.dataset[dataKey] === value));
    syncGroup("#pm-tier-filter", "tier", state.tier);
    syncGroup("#pm-dir-filter", "dir", state.dir);
    syncGroup("#pm-sort-filter", "sort", state.sort);
    syncGroup("#pm-density-filter", "density", state.density);
    const liq = $("#pm-liq-filter .pm-chip");
    if (liq) liq.classList.toggle("is-active", state.hideIlliquid);
    // Preset chips light up while the CURRENT combo exactly matches what
    // they'd apply (owner 2026-07-23: "when i click on A+ longs i want it
    // to be highlighted so i know i'm on A+ longs") — and dim again the
    // moment any single filter drifts off that combo.
    const presetMatches = (p) => !!p && p.view === state.view && p.tier === state.tier &&
      p.dir === state.dir && p.sort === state.sort && !!p.hideIlliquid === !!state.hideIlliquid;
    $$("#pm-presets .pm-preset").forEach((b) => {
      const p = b.dataset.b != null ? BUILTIN_PRESETS[+b.dataset.b] : customPresets()[+b.dataset.c];
      b.classList.toggle("is-active", presetMatches(p));
    });
    // UI100 #69: the folded drawer's button names what is filtering
    const fsum = $("#pm-fsum");
    if (fsum) {
      const bits = [];
      if (state.tier !== "all") bits.push(state.tier === "Watch" ? "WATCH" : state.tier);
      if (state.dir !== "all") bits.push(state.dir === "bullish" ? "LONG" : "SHORT");
      if (state.hideIlliquid) bits.push("NO ILLIQUID");
      if (state.sort !== "default") bits.push(SORT_LABEL[state.sort] || state.sort);
      fsum.textContent = bits.join(" · ");
    }
  }

  // The header line: what ran (scan = the Melbourne date it published),
  // what it read (bars to = the newest completed bar, REFINE200 #196), and
  // how much of the universe Yahoo actually returned (#197).
  function subLine(d) {
    const n = (v) => Number(v).toLocaleString("en-AU");
    const bars = d.as_of
      ? ` · bars to ${PM.fmtDay(d.as_of)}` + (d.carried_from ? ` (no new bar since the ${PM.fmtDay(d.carried_from)} scan)` : "")
      : "";
    const universe = typeof d.fetched === "number"
      ? `${n(d.fetched)} of ${n(d.universe_size)} tickers fetched`
      : `${d.universe_size} tickers scanned`;
    return `${state.market.toUpperCase()} · scan ${PM.fmtDay(d.run_date)}${bars} · ruleset v${d.ruleset_version} · ` +
      `${universe} · ${d.results.length} results`;
  }

  async function load() {
    // MARKET-SWITCH RACE (REFINE200, folded #127): every await below can
    // resolve after the user has tapped another market — the 1 MB ASX file
    // routinely lands after the 150 KB crypto one — and whichever resolved
    // last used to win state.data, so crypto's tab showed ASX cards and
    // wrote them into pm-seen:crypto. Each resume checks it is still wanted.
    //
    // Audit 2026-12-02 (R5): each load has a GENERATION and an
    // AbortController. A new load aborts the old one's fetches and bumps the
    // generation, so a late reply (even for the SAME market, after a retry)
    // is dropped; and state.data is cleared at once, so nothing can redraw
    // the previous market's cards while this one loads.
    const market = state.market;
    const gen = ++state.gen;
    if (state.ctrl) { try { state.ctrl.abort(); } catch (_) { /* already done */ } }
    const ctrl = typeof AbortController === "function" ? new AbortController() : null;
    state.ctrl = ctrl;
    const sig = ctrl ? { signal: ctrl.signal } : {};
    const stale = () => gen !== state.gen || market !== state.market;
    state.data = null;
    state.loading = true;
    state.sinceInfo = null;
    state.confl = null;
    state.confOpen = false;
    setDot("sync", "Loading the latest scan");
    renderConfBanner();   // another market's names go now (conflNow), not on success
    $("#pm-sub").textContent = "Loading latest scan…";
    render();             // the skeleton, the cleared counts and chips: shimmer, not a blank page
    // narrations ship in a sidecar file (latest.json is ~25% lighter);
    // fetched in parallel and merged back. Old full payloads still work.
    const scan = Promise.all([
      PM.fetchTimeout(`data/phasemap/${market}/latest.json`, { cache: "no-cache", ...sig }),
      PM.fetchTimeout(`data/phasemap/${market}/narrations.json`, { cache: "no-cache", ...sig }).catch(() => null),
    ]);
    // multi-lens confluence badges + strip: asked for beside the scan and
    // behind it in the queue, not after it (2026-12-22), so they are usually
    // in when the cards are drawn
    PM.loadConfluence(market).then((c) => {
      if (stale() || !(state.loading || state.data)) return;   // superseded, or the scan failed
      state.confl = c;
      state.conflMarket = market;
      // Nothing aligned, and the cards are already up: taking the empty line
      // away would slide them, so it goes with the next redraw he asks for.
      if (state.data && !c.all().length) { state.spareStrip = true; return; }
      if (state.data) render();
      renderConfBanner();
    });
    try {
      const [res, narrRes] = await scan;
      if (stale()) return;
      if (!res.ok) throw new Error("HTTP " + res.status);
      const data = await res.json();
      if (stale()) return;
      try {
        let nj = narrRes && narrRes.ok ? await narrRes.json() : null;
        // The pair ships together but is fetched in parallel — a deploy landing
        // between the two requests can leave the sidecar on the PREVIOUS scan
        // (review H5). run_date-match the pair and refetch the sidecar once,
        // cache-busted by the wanted run_date (shared, CDN-friendly buster).
        if (nj && nj.run_date && data.run_date && nj.run_date !== data.run_date) {
          try {
            const r2 = await PM.fetchTimeout(
              `data/phasemap/${market}/narrations.json?rd=${encodeURIComponent(data.run_date)}`,
              { cache: "reload", ...sig });
            if (r2.ok) nj = await r2.json();
          } catch (_) { /* keep the mismatched sidecar — better than nothing */ }
        }
        const nm = (nj && nj.narrations) || {};
        data.results.forEach((r) => {
          if (r.narration == null) r.narration = nm[`${r.ticker}|${r.direction}`] || "";
        });
      } catch (_) {
        data.results.forEach((r) => { if (r.narration == null) r.narration = ""; });
      }
      if (stale()) return;
      state.data = data;
      state.loading = false;
      const staleBadge = PM.staleBadgeHTML(data.run_date);
      $("#pm-sub").innerHTML = PM.esc(subLine(data)) + staleBadge;
      setDot(staleBadge ? "is-stale warn" : "is-fresh",
        staleBadge ? "The last scan is older than expected" : "Scan is current");
      state.sinceDismissed = false;
      diffSinceLastVisit();
    } catch (err) {
      if (stale()) return;
      state.data = null;
      state.loading = false;
      state.confl = null;
      renderConfBanner();   // no scan: no strip, and no line kept for one
      setDot("warn", "The scan could not be loaded");
      // 404 = the artefact is genuinely missing; anything else is a
      // connection/CDN failure where the scan EXISTS and deserves a retry
      // button, not a "run the scanner" shrug (2026-07-29).
      if (PM.loadFailKind(err) === "missing") {
        $("#pm-sub").textContent =
          `No ${state.market.toUpperCase()} PhaseMap scan yet (${err.message})`;
        $("#pm-list").innerHTML = `<div class="pm-empty">Run: python -m phasemap.run --market ${PM.esc(state.market)}</div>`;
      } else {
        $("#pm-sub").textContent =
          `Couldn't load the ${state.market.toUpperCase()} PhaseMap scan — connection problem.`;
        $("#pm-list").innerHTML =
          `<div class="pm-empty">The scan is there; this device couldn't fetch it. ${PM.retryHTML("pm-retry-load")}</div>`;
        const b = document.getElementById("pm-retry-load");
        if (b) b.addEventListener("click", () => { b.disabled = true; load(); });
      }
      renderCounts();
      renderActiveChips();
      $("#pm-more").hidden = true;
      return;
    }
    render();
  }

  // D4's twin (audit 2026-12-02): the status dot says loading / current /
  // stale / failed instead of a permanent green.
  function setDot(cls, title) {
    const dot = $(".deck-status .deck-dot") || $(".deck-dot");
    if (!dot) return;
    dot.className = "deck-dot " + cls;
    dot.title = title || "";
  }

  // Back from a chart (js/util.js): the list as it was left -- its filters, its
  // search, how far "show more" had gone -- and the place on it. The chart
  // steps this list from the filters in its own address (chartURL's flt), so
  // no list is kept for it.
  const KEPT = ["market", "view", "tier", "dir", "sort", "hideIlliquid", "q", "shown"];
  const back = VivekUtil.keepPlace({ list: "#pm-list", links: () => null,
    view: () => Object.fromEntries(KEPT.map((k) => [k, state[k]])) });
  if (back) {
    KEPT.forEach((k) => { if (typeof back[k] === typeof state[k]) state[k] = back[k]; });
    $("#pm-search").value = state.q;
  }

  syncMarketButtons();
  syncFilterButtons();
  wire();
  renderPresets();
  wireKeyboard();
  load();
})();
