/* js/chart.js?v=161 */
/* =========================================================================
   Chart page — candlestick chart (lightweight-charts) with each lens's own
   overlays (moving averages + entry/stop/target levels) on every timeframe.
   Timeframe buttons (4H / D / 3D / W; 15M / 30M / 1H for live crypto) switch
   the data client-side.
   ========================================================================= */
(() => {
  "use strict";

  // Pure indicator maths, split out to js/chart-indicators.js (REFINE200 #96,
  // the file had reached 4,922 lines). chart.html loads it first.
  const {
    emaArr, smaArr, computeScalp,
    TV_PLAN, rsiPine, momentumMAs, momentumPlan, momentumDivs, momentumCrosses, momentumPanes,
  } = window.ChartIndicators;

  // ── every fetch on this page has a deadline (audit R10) ────────────────────
  // A history, quote, compare or picker request that HANGS (rather than
  // refusing) used to leave the skeleton up, or a poll stacked behind it, for
  // as long as the browser cared to wait. `fetch` is shadowed for the whole
  // IIFE, so every call site below -- and any added later -- is bounded
  // without remembering to be: a timed-out request rejects with an AbortError,
  // which each caller already treats as any other failure (its error state,
  // its Retry, or keeping the last good value). AbortSignal.timeout covers the
  // body read too; browsers without it get an AbortController + setTimeout.
  // A caller that passes its own `signal` keeps it AND still gets the deadline
  // (both compose in js/util.js fetchTimed; the signal used to switch the
  // deadline off).
  const FETCH_TIMEOUT_MS = 15000;
  // /api/price has its OWN request budget (functions/api/price.js
  // PRICE_BUDGET_MS, 20 s, partial deep-history replies included), so its
  // calls wait past it: a browser deadline under the server's would abort a
  // reply the server was still allowed to send. Pinned above the budget by
  // test/chart_fixes.test.js, which reads both constants.
  const PRICE_FETCH_TIMEOUT_MS = 25000;
  const isPriceApi = (url) => /^\/api\/price\?/.test(String(url || ""));
  const fetch = (url, opts, ms) => globalThis.fetch(url, VivekUtil.timedInit(
    opts, ms || (isPriceApi(url) ? PRICE_FETCH_TIMEOUT_MS : FETCH_TIMEOUT_MS)));

  // ── chart theme (CSS custom properties, read at render time) ───────────────
  // Every colour handed to lightweight-charts -- the chart frame, the candles,
  // the volume strip, the indicator lines -- is read from a token on :root
  // (styles.css), with the fallback below when the token is not defined.
  // chartTheme() reads them all at once; C(key) is the cached read the
  // builders use. A 'vivek:theme' event on document re-reads the tokens and
  // re-applies them to every live chart (the price chart AND the Momentum
  // sub-panes), see reapplyChartTheme in render(). Every fallback equals its
  // token's value in styles.css (pinned by test/chart_tokens.test.js).
  const CHART_TOKENS = {
    bg: ["--chart-bg", "transparent"],
    text: ["--chart-text", "#aab4c5"],
    grid: ["--chart-grid", "rgba(110,125,150,0.10)"],
    crosshair: ["--chart-crosshair", "#758696"],
    border: ["--chart-border", "rgba(110,125,150,0.22)"],
    up: ["--chart-up", "#2fd07f"],
    down: ["--chart-down", "#ff5b5b"],
    volUp: ["--chart-vol-up", "rgba(47,208,127,0.5)"],
    volDown: ["--chart-vol-down", "rgba(255,91,91,0.42)"],
    volSpike: ["--chart-vol-spike", "rgba(0,210,255,0.9)"],
    accent: ["--chart-accent", "#3b82f6"],
    warn: ["--chart-warn", "#ffb020"],
    // indicator lines (one token each)
    sma10: ["--chart-ind-sma10", "#e5e9f0"],
    sma20: ["--chart-ind-sma20", "#ffd23f"],
    sma43: ["--chart-ind-sma43", "#a78bfa"],
    sma200: ["--chart-ind-sma200", "#ffb020"],
    ema34: ["--chart-ind-ema34", "#2fd07f"],
    ema55: ["--chart-ind-ema55", "#4d9fff"],
    ema89: ["--chart-ind-ema89", "#a78bfa"],
    bbBand: ["--chart-ind-bb", "#4477cc"],
    bbMid: ["--chart-ind-bb-mid", "#888888"],
    kcBand: ["--chart-ind-kc", "#cc7700"],
    ema9: ["--chart-ind-ema9", "#ffd23f"],
    ema21: ["--chart-ind-ema21", "#2fd07f"],
    momFast: ["--chart-ind-mom-fast", "#2196f3"],
    momMid: ["--chart-ind-mom-mid", "#ff9800"],
    momSlow: ["--chart-ind-mom-slow", "#26a69a"],
    macdLine: ["--chart-ind-macd", "#2196f3"],
    macdSignal: ["--chart-ind-macd-signal", "#ff9800"],
    macdUp: ["--chart-ind-macd-up", "rgba(47,208,127,0.7)"],
    macdDown: ["--chart-ind-macd-down", "rgba(255,91,91,0.7)"],
    rsi: ["--chart-ind-rsi", "#dbe4ff"],
    rsiSignal: ["--chart-ind-rsi-signal", "#f59e0b"],
    compare: ["--chart-ind-compare", "#ff6ad5"],
    // overlays: plan lines, markers, zones, drawings (2026-12-02 sweep). Every
    // fallback in this table equals its token in styles.css :root
    // (test/chart_tokens.test.js).
    bullInk: ["--chart-bull-ink", "#2fd07f"],
    bearInk: ["--chart-bear-ink", "#ff5b5b"],
    warnInk: ["--chart-warn-ink", "#ffb224"],
    entry: ["--chart-entry", "#e5e9f0"],
    trail: ["--chart-trail", "#ff9f43"],
    zone: ["--chart-zone", "#37d0c4"],
    neutral: ["--chart-neutral", "#6d7889"],
    marker: ["--chart-marker", "#a78bfa"],
    draw: ["--chart-draw", "#4d9fff"],
    alert: ["--chart-alert", "#00d2ff"],
    bullFill: ["--chart-bull-fill", "rgba(47,208,127,0.14)"],
    bearFill: ["--chart-bear-fill", "rgba(255,91,91,0.14)"],
    warnFill: ["--chart-warn-fill", "rgba(255,178,36,0.16)"],
    zoneFill: ["--chart-zone-fill", "rgba(55,208,196,0.12)"],
    neutralFill: ["--chart-neutral-fill", "rgba(109,120,137,0.10)"],
    accentFill: ["--chart-accent-fill", "rgba(77,163,255,0.10)"],
    shade: ["--chart-shade", "rgba(120,140,190,0.10)"],
    shadeAlt: ["--chart-shade-alt", "rgba(110,125,150,0.05)"],
    rsiHigh: ["--chart-rsi-high", "rgba(59,130,246,0.55)"],
    rsiMid: ["--chart-rsi-mid", "rgba(140,155,180,0.30)"],
    rsiLow: ["--chart-rsi-low", "rgba(239,68,68,0.55)"],
  };
  function chartTheme() {
    let cs = null;
    try { cs = getComputedStyle(document.documentElement); } catch (_) { /* no DOM: fallbacks */ }
    const t = {};
    for (const k of Object.keys(CHART_TOKENS)) {
      const [name, fb] = CHART_TOKENS[k];
      let v = "";
      try { v = cs ? String(cs.getPropertyValue(name) || "").trim() : ""; } catch (_) { v = ""; }
      t[k] = v || fb;
    }
    return t;
  }
  let THEME = null;
  const C = (k) => (THEME || (THEME = chartTheme()))[k];
  // The lightweight-charts options a theme owns, for createChart AND for the
  // re-apply on a theme change (one shape, so the two cannot drift).
  const chartFrameOpts = (t) => ({
    layout: { background: { type: "solid", color: t.bg }, textColor: t.text },
    grid: { vertLines: { color: t.grid }, horzLines: { color: t.grid } },
    rightPriceScale: { borderColor: t.border },
    timeScale: { borderColor: t.border },
    crosshair: { vertLine: { color: t.crosshair, labelBackgroundColor: t.crosshair },
                 horzLine: { color: t.crosshair, labelBackgroundColor: t.crosshair } },
  });
  const candleColorOpts = (t) => ({ upColor: t.up, downColor: t.down, wickUpColor: t.up, wickDownColor: t.down });
  // Swap every colour a previous theme baked into built series data (volume
  // bars, indicator lines, MACD histogram) for the same token's new value.
  // Keyed by TOKEN, not by the old colour: several tokens share a fallback
  // (momFast/macdLine, sma20/ema9, sma43/ema89 ...), so a colour-keyed swap
  // map would hand one token's new value to the other when a theme splits
  // them. Every builder stamps `tok` beside the colour it bakes (tc below);
  // an object without one (a static scan JSON line) keeps its own colour.
  const tc = (k) => ({ color: C(k), tok: k });
  function retintColors(tfs, prev, next) {
    void prev;
    const fix = (o) => {
      if (o && o.tok && next[o.tok] && o.color !== next[o.tok]) o.color = next[o.tok];
    };
    for (const tf of Object.values(tfs || {})) {
      if (!tf) continue;
      (tf.volume || []).forEach(fix);
      (tf.lines || []).forEach(fix);
      if (tf.panes && tf.panes.macdHist) tf.panes.macdHist.forEach(fix);
    }
  }

  /* DAILY CHART DEPTH (owner, 2026-09-19). Was "5y" on every symbol, which is
   * why every chart on the site started in Sept 2021 regardless of ticker or
   * market, and why the WEEKLY 200-SMA -- the level this whole lens exists to
   * read -- had only ~52 of 251 weekly bars to stand on. A 200-period average
   * needs 200 finished bars before it produces its first value, so at 5 years
   * roughly four fifths of the weekly chart carried no 200 line at all and no
   * prior reaction at that level was visible.
   *
   * "25y" is served by /api/price's stitched date-window path (see
   * functions/api/_prices.js): asking Yahoo for range=max does NOT work, it
   * silently returns coarser candles (measured: 14 of 14 symbols, BHP came back
   * with 156 bars to cover 38.7 years). Five 5-year windows joined by date come
   * back at true 1d granularity -- measured 6345 bars over 25 years, 0 chunks
   * degraded, median spacing exactly 1.0 day.
   *
   * TO REVERSE WITHOUT A DEPLOY: set CHART_MAX_YEARS=5 in the Cloudflare Pages
   * env vars. price.js clamps every request to that cap, so the old behaviour
   * comes back on the next request for everyone. Changing this constant back to
   * "5y" is the permanent version of the same thing.
   *
   * CRYPTO IS DELIBERATELY LEFT AT 5y: its history is shallower anyway and it
   * is fetched as a separate Yahoo <base>-USD series (vivekCryptoBars,
   * src=yahoo), so deepening it would be a separate change with its own
   * measurements. */
  const DAILY_RANGE = "25y";

  // Which venue the VIVEK crypto chart draws (2026-09-28, owner: "make the
  // VIVEK crypto scan and paper bot go to the binance or bybit ... so it's
  // all in SYNC"). The scan row names the venue its bars came from
  // (`data_source`); the chart asks for the SAME one, so candles, levels and
  // the header price are one series. Only Binance and Yahoo are served by the
  // price proxy, so a Coinbase- or Yahoo-sourced row draws Yahoo, as before.
  let VIVEK_CRYPTO_SRC = "yahoo";
  const cryptoSrcFor = (row) =>
    /^binance/.test(String((row && row.data_source) || "")) ? "binance" : "yahoo";
  // WHEN THE CHART'S SERIES IS NOT THE SCAN'S (finding #62). The limit above
  // is deliberate, but it was silent. A coin the scan read on Bybit or
  // Coinbase is drawn from Yahoo; so is a Binance coin when this browser
  // cannot reach Binance (the proxy answers with Yahoo's series), when it is
  // drawn from PhaseMap's saved candles, and when it is opened from the
  // journal (that route draws Yahoo). Close, but not the same prints, so the
  // scan's levels can sit slightly off the bars. One muted header line says
  // so: "scan read: Coinbase; chart: Yahoo". Nothing when the two agree, or
  // when either side is unknown (an older row carries no data_source).
  // "cache" is the scan's own word for a coin its fetch missed this run and
  // its last-good saved frame covered (run.tag_sources).
  const VENUE_LABEL = { binance: "Binance", yahoo: "Yahoo", bybit: "Bybit", coinbase: "Coinbase",
                        eodhd: "EODHD", cache: "saved bars" };
  // "binance_vision" and "binance" are one venue; so are "yahoo-deep" and "yahoo".
  const venueFamily = (v) => String(v || "").toLowerCase().replace(/[^a-z0-9].*$/, "");
  function venueNoteText(scanVenue, chartSource) {
    const a = venueFamily(scanVenue), b = venueFamily(chartSource);
    if (!a || !b || a === b) return "";
    const nm = (f) => VENUE_LABEL[f] || f;
    return `scan read: ${nm(a)}; chart: ${nm(b)}`;
  }

  const GRADE_VAR = { "A+": "var(--grade-aplus)", "A": "var(--grade-a)", "B+": "var(--grade-b)", "B": "var(--grade-b)", "WATCH": "var(--grade-c)", "C": "var(--grade-c)" };
  const TF_LABEL = { "1H": "1H", "4H": "4H", "1D": "D", "3D": "3D", "1W": "W", "1M": "M", "3M": "3M" };
  // Per-timeframe tooltips — the honest limits of a view. "Trade levels are
  // the Daily plan" is added only where it is TRUE, i.e. on a timeframe that
  // borrowed the Daily plan (`approx`): since 2026-09-19 nearly every row
  // carries a real 4H and 3-Day plan, and the old fixed text told the reader
  // the opposite of what the chart was drawing (REFINE200 #101).
  const TF_TITLE = {
    "4H": "≈2y max history (yfinance hourly)",
    "3D": "3-day candles",
  };
  function tfTitle(key, tf, momentum) {
    const base = key === "3D" && momentum ? "3-session candles (TradingView's count)" : TF_TITLE[key];
    const ref = tf && tf.approx ? "trade levels are the Daily plan" : "";
    return [base, ref].filter(Boolean).join(" · ");
  }
  // The 200-SMA tag for a timeframe: ONE rule for the on-chart line and the
  // footer metric. A timeframe with its own plan names itself (W / 3D / 4H /
  // D); one that borrowed the Daily plan says so ("D·ref"). The line used to
  // read "D" on a real 3-Day plan and "D (ref)" on a real 4H plan, beside a
  // footer that named the right timeframe.
  const SMA_TF_CODE = { "1W": "W", "3D": "3D", "4H": "4H", "1D": "D" };
  const smaTfCode = (key, isRef) => (isRef ? "D·ref" : (SMA_TF_CODE[key] || "D"));
  // THE LEVEL'S OWN NAME (finding #55, 2026-12-22). The engine measures a plan
  // against the SMA of min(200, the bars it has) (vivek.build_tf_plan), so a
  // young listing's Weekly "200 SMA" is the average of the 54-107 weekly bars
  // it has traded. The chart called that level the 200 SMA and drew no line
  // under it (the SMA 200 line needs 200 bars). The plan says so itself:
  // `sma_proxy`, with the window it used in `sma_window`. ONE rule for every
  // place that names the level -- the on-chart line, the footer metric, the
  // reaction marker, the legend key, the timeframe buttons, the write-up and
  // the note under the footer. A plan without the two fields (an older
  // payload) is the 200 SMA, as before. The engine's verdict is read, never
  // re-derived here against a second copy of the 200.
  const smaProxyWin = (lv) => (lv && lv.sma_proxy === true && lv.sma_window > 0 ? +lv.sma_window : 0);
  const smaLevelName = (lv) => (smaProxyWin(lv) ? `SMA ${smaProxyWin(lv)}` : "200 SMA");
  // The first bar the engine builds a plan on, so the first bar a proxy level
  // could have existed at (barsToVivekTF's proxy line starts there).
  // PARITY: scanner/config.py VIVEK_MIN_TF_BARS (test/chart_honesty.test.js).
  const VIVEK_MIN_TF_BARS = 30;
  const TF_ORDER = ["1H", "4H", "1D", "3D", "1W", "1M", "3M"];

  // ── per-render teardown (TOP100 #80/#81) ──────────────────────────────────
  // render() is RE-ENTRANT — every data-fallback load calls it (six call
  // sites; the timeframe buttons go through applyTF, not render). Everything
  // it wired was wired unconditionally and never removed: a 30s live-box refresh, a 20s stock quote poll, a window resize
  // handler, and two or three onLiveTick subscribers. Each render built a BRAND
  // NEW box element (document.createElement) and appended it, so after a
  // session of re-renders the page held one orphaned interval, one orphaned
  // resize listener and three orphaned tick subscribers PER RENDER,
  // every one of them still doing full work — a lookup, a large HTML build, an
  // innerHTML write — against a node render() had already detached. Not a
  // slow leak of bytes; a growing pile of live work with no visible output.
  //
  // The `beforeunload → clearInterval` teardowns that were there did nothing
  // about this, and could not: they fire when the page is being DESTROYED, at
  // which point every interval dies anyway. They were cargo cult, and worse
  // than inert — a beforeunload listener is a bfcache hazard, so the "fix" was
  // costing back-navigation performance to solve nothing. They are replaced
  // here, not supplemented.
  //
  // This is `sectors.js`'s clearInterval-before-re-set pattern generalised:
  // whatever the previous render wired, the next render unwires first.
  const _renderTeardown = [];
  const onRenderTeardown = (fn) => { _renderTeardown.push(fn); };
  function tearDownPreviousRender() {
    // LIFO and pop-as-you-go: a teardown that throws must not strand the ones
    // behind it, and must not be run twice by a later render.
    while (_renderTeardown.length) { try { _renderTeardown.pop()(); } catch (_) {} }
  }

  const params = new URLSearchParams(location.search);
  const VALID_MARKETS = new Set(["asx", "nasdaq", "crypto", "scalp"]);
  const marketRaw = (params.get("m") || "asx").toLowerCase();
  const market = VALID_MARKETS.has(marketRaw) ? marketRaw : "asx";
  // Already decoded by URLSearchParams. It used to be decoded a SECOND time at
  // every reader (audit B13): `?s=ABC%25` threw a URIError during script start
  // (nothing on the page ran) and `?s=%2541` silently became "A". Every link
  // on the site encodes the symbol exactly once.
  const symbol = params.get("s") || "";
  // Non-scalp charts are VIVEK charts by default — stale modes in old URLs are
  // ignored. Exception (2026-07-02, Specs re-enabled): an explicit mode=spec is
  // honoured so SPECS cards get the generic EMA chart with the spec row's
  // entry/stop/target lines (fetchResultMeta reads <market>_spec.json off it).
  const urlMode = (params.get("mode") || "").toLowerCase();
  const srcParam = (params.get("src") || "").toLowerCase();
  // MOMENTUM (2026-09-22): the fourth lens screens a DIFFERENT stack (20/50/200
  // Pine-seeded EMAs + an RSI divergence) from 5.0's 200-SMA reaction, so a row
  // opened from that page must not be dressed in 5.0's 10/20/43 and its trade
  // ladder. Entered by `src=momentum` (what momentum.js links) OR an explicit
  // `mode=momentum`; a bare `?s=&m=` link is untouched and still reads VIVEK.
  const wantsMomentum = urlMode === "momentum" || srcParam === "momentum";
  const mode = market === "scalp" ? (urlMode || "scalp")
    : urlMode === "spec" ? "spec"
    : wantsMomentum ? "momentum" : "vivek";
  // `tf` in the address names the timeframe to open on (a weekly Best buys row
  // sends tf=1W, 29 Dec 2026); "" for none, or for one this page does not have.
  // render() honours it when the chart in hand has that timeframe, else opens
  // on the chart's own default, as before. The Share link and the < > step
  // carry it on, or a weekly chart would be handed over as a daily one.
  const askedTF = TF_ORDER.find((k) => k === String(params.get("tf") || "").toUpperCase()) || "";
  // What such a chart opens on, for the timeframe that was asked: the newest
  // candles at a size that reads, with room at the right for the level labels;
  // the older ones are a drag away. The card it came from shows 90, and 25
  // years of weeks fitted on the screen left those a sliver at the edge. null
  // = everything fitted, which is what every chart nobody asked a timeframe of
  // opens on (the deck's: the deep history is there to be seen).
  const ASKED_VIEW_BARS = 130, ASKED_VIEW_MARGIN = 14;
  function askedView(key, n) {
    return askedTF && key === askedTF && n > ASKED_VIEW_BARS
      ? { from: n - ASKED_VIEW_BARS, to: n - 1 + ASKED_VIEW_MARGIN } : null;
  }
  let shownTF = "";                 // the timeframe on screen now (applyTF): what Share hands over
  // Module-scope so fail() and emptyState() read the SAME table: both REPLACE
  // the whole body and rebuild the header, and a rebuilt link that forgets
  // `src` strands the reader on Dashboard, losing the lens they came from.
  const SRC_BACK_MAP = {
    journal:  ["journal.html",  "← Journal"],
    phasemap: ["phasemap.html", "← Phase Map"],
    specs:    ["specs.html",    "← Specs"],
    alerts:   ["alerts.html",   "← Alerts"],
    sectors:  ["sectors.html",  "← News"],
    momentum: ["momentum.html", "← Momentum"],
    bestbuys: ["best-buys.html", "← Best buys"],
    ignition: ["index.html",    "← Ignition"],
  };
  // Back-link context: return to wherever the user actually came from
  // (journal / phasemap / specs / alerts pass src=...) instead of
  // always dumping them on the dashboard. src already drives prev/next
  // lists. (The TURTLE back-link went with the lens, 2026-09-17.)
  {
    const back = SRC_BACK_MAP[srcParam];
    const el = document.querySelector(".back-link");
    if (back && el) { el.href = back[0]; el.textContent = back[1]; }
  }
  const isVivek = mode === "vivek";
  const isMomentum = mode === "momentum";
  // Opened from PhaseMap or Ignition: about 1 name in 5 there has a VIVEK plan.
  // Most of the rest draw PhaseMap's own saved daily candles, so the daily
  // prices wait until the chart knows it needs them (startStockPrices).
  const fewPlans = srcParam === "phasemap" || srcParam === "ignition" || params.get("pm") === "1";
  // Stated in one place because it is a CLAIM ABOUT THE EVIDENCE, not a label.
  // The box a Momentum chart draws is the Pine template's Auto plan
  // (Final_Top_Script.pine, #22), recomputed on each timeframe's own bars --
  // NOT a vivek.py plan. Saying so is the whole job of this line: five lines
  // labelled ENTRY/SL/TP look exactly like a 5.0 ladder and are a different
  // system. See momentumFallback.
  const MOM_CAPTION = "Auto plan from the Pine template \u2014 not a 5.0 plan.";
  // Where the timeframe bar lives on a Momentum chart. The #72 phone rule in
  // chart.css moves #tf-toggle below .chart-main with `order` so it sits under
  // the canvas in thumb reach -- which on this mode is also under the MACD and
  // RSI panes: 986px down an 844px screen (measured on ELS at 390x844), below
  // three charts that take every drag, so nothing on screen said it existed.
  // On phones it goes directly under the PRICE pane instead; anywhere else it
  // stays in its home slot. Pure DOM moves, no measuring, so a media-query
  // listener can drive it and a test can run it without a browser.
  const PHONE_MQ = "(max-width: 560px)";   // the #72 breakpoint in chart.css
  // Below this CANVAS width the on-chart text goes terse: level tags drop
  // their "% vs live" / "· nR" suffix and Momentum labels drop their words.
  // Read off the canvas, not the viewport, so a narrow desktop window counts.
  const NARROW_CHART_PX = 560;
  // ...and a marker drops its word: the newest ones sit on the last candles,
  // where the right edge cut it ("rete", "DISPLAC"). The arrow or dot stays.
  const bareMarks = (el, marks) => (el.clientWidth > 0 && el.clientWidth < NARROW_CHART_PX
    ? marks.map((m) => Object.assign({}, m, { text: "" })) : marks);
  function placeMomTfBar(bar, beforePane, home, phone) {
    if (!bar || !home || !home.parent) return;
    if (phone) {
      if (beforePane && beforePane.parentNode && bar.nextSibling !== beforePane) {
        beforePane.parentNode.insertBefore(bar, beforePane);
      }
    } else if (bar.parentNode !== home.parent) {
      home.parent.insertBefore(bar, home.next && home.next.parentNode === home.parent ? home.next : null);
    }
  }
  // P1: the first paint is the LIVE MOVE, not the whole listing. ELS spent
  // 2021-2024 as a 40c penny and fitContent squeezed the part anyone is
  // trading into the right-hand fifth of the canvas. Left edge is the LATER of
  // (a) twelve months back and (b) the first bar where close exceeds 1.5x the
  // 5th-percentile close -- the point the dead regime ends. Panning left still
  // reaches every loaded bar; this is a view, never a fetch cap.
  const MOM_VIEW_MONTHS = 12;
  const MOM_REGIME_MULT = 1.5;
  const MOM_VIEW_MIN_BARS = 60;
  function momentumViewStart(bars) {
    const n = bars.length;
    if (n < MOM_VIEW_MIN_BARS) return 0;
    const lastT = bars[n - 1].time;
    let byTime = 0;
    for (let i = n - 1; i >= 0; i--) {
      if (lastT - bars[i].time > MOM_VIEW_MONTHS * 30.44 * 86400) { byTime = i + 1; break; }
    }
    const sorted = bars.map((b) => b.close).filter(isFinite).sort((a, b) => a - b);
    let byRegime = 0;
    if (sorted.length) {
      const floor = sorted[Math.floor(sorted.length * 0.05)] * MOM_REGIME_MULT;
      for (let i = 0; i < n; i++) {
        if (isFinite(bars[i].close) && bars[i].close > floor) { byRegime = i; break; }
      }
    }
    // The LATER of the two, so a name that woke recently is not padded with its
    // dead years and one that has run all year is not cut back to the wake.
    let start = Math.max(byTime, byRegime);
    if (n - start < MOM_VIEW_MIN_BARS) start = Math.max(0, n - MOM_VIEW_MIN_BARS);
    return start;
  }
  // `data/charts/<market>[<mode>]/<SYM>.json` — the per-ticker pre-rendered
  // chart files — were REMOVED 2026-08-15. The directory has never existed in
  // this repo (git ls-files: zero entries), so every fetch of it was a
  // guaranteed 404 paid BEFORE the live fallback: a serial round-trip added to
  // every scalp/spec chart open, plus one per hovered deck row (the prefetch,
  // also removed). The fallbacks the 404 eventually reached are now called
  // directly. If per-ticker chart JSON ever gets a producer, reintroduce the
  // path THERE first.

  // scalp/crypto charts label themselves CRYPTO. (This used to pick the lens
  // whose ★ watchlist the header star wrote to; the stars went with the manual
  // journal on 2026-09-21 and only the market label survives.)
  const chartMarket = market === "scalp" ? "crypto" : market;
  const MARKET_LABEL = { asx: "ASX", nasdaq: "NASDAQ", crypto: "CRYPTO", scalp: "CRYPTO" };

  // ── PhaseMap overlay — draws the scanned zone bands + sweep/displacement
  // markers ON TOP of the normal chart. The record is ALWAYS fetched
  // (2026-07-02; ?pm=1 kept in old links but no longer required) so zones
  // ride along wherever a setup exists and the chart never dead-ends on a
  // ticker with no live VIVEK plan (e.g. journal names whose setup ended).
  const pmDirWanted = (params.get("dir") || "").toLowerCase();
  let pmRec = null;
  function fetchPhaseMapRec() {
    if (market === "scalp") return Promise.resolve(null);
    // MOMENTUM: the zones are a DIFFERENT lens's read on the same tape, and on
    // a chart that now carries its own box, ladder and two panes they are
    // clutter rather than context. Opt in with ?pm=1, which is the flag the
    // zones used to require anyway.
    if (isMomentum && params.get("pm") !== "1") return Promise.resolve(null);
    const want = (symbol || "").toUpperCase();
    // ONE RECORD, ONE SMALL FILE (REFINE200 #71). This used to download the
    // market's whole latest.json (~1 MB) plus narrations.json (~234 KB) to
    // read one record. The nightly now also writes each ticker's record(s)
    // and narration into its per-ticker chart file -- the file pmChartBars
    // reads for candles, so with fetchJsonOnce it is a single request. That
    // file exists exactly when the ticker has a record (phasemap/run.py
    // writes it for every ticker with results and prunes the rest), so a 404
    // means "no PhaseMap setup" and costs nothing more. A file from before
    // the record keys existed falls through to the old two-file read.
    return fetchJsonOnce(pmTickerUrl(want))
      .then((tj) => {
        if (!tj) return null;
        const rec = pmRecFromTickerFile(tj, want, pmDirWanted);
        return rec !== undefined ? rec : pmRecFromLatest(want);
      })
      .catch(() => null);
  }
  const pmTickerUrl = (sym) => `data/phasemap/charts/${market}/${encodeURIComponent(sym)}.json`;
  // The record (with its narration) out of a per-ticker file, null when the
  // file says this ticker has none, or UNDEFINED when the file predates the
  // record keys (the caller then reads latest.json). Tolerant of both shapes
  // the writer may use: `record` (one, or a list) or `records`, with the
  // narration on the record, as `narration` (a string for the one record, or
  // an object keyed by direction / "TICKER|direction"), or as `narrations`.
  function pmRecFromTickerFile(tj, want, dirWanted) {
    if (!tj || typeof tj !== "object") return undefined;
    const has = (k) => Object.prototype.hasOwnProperty.call(tj, k);
    if (!has("record") && !has("records")) return undefined;
    const raw = has("records") ? tj.records : tj.record;
    // phasemap/run.py writes `records` as [{record, narration}] (one per
    // direction): unwrap each into the record with its narration on it. A
    // wrapper read as a record has no state, and pmOnlyFallback threw on
    // rec.state.replace, leaving the chart on "Loading chart..." for good.
    const recs = (Array.isArray(raw) ? raw : raw ? [raw] : [])
      .map((r) => (r && typeof r === "object" && r.record && typeof r.record === "object"
        ? Object.assign({}, r.record, r.narration != null && r.record.narration == null
          ? { narration: r.narration } : {})
        : r))
      .filter((r) => r && typeof r === "object")
      .filter((r) => !r.ticker || String(r.ticker).toUpperCase() === want);
    if (!recs.length) return null;
    const pick = recs.find((r) => r.direction === dirWanted) || recs[0];
    const rec = Object.assign({}, pick);
    if (rec.narration == null) {
      const n = has("narrations") ? tj.narrations : tj.narration;
      rec.narration = typeof n === "string" ? (recs.length === 1 ? n : "")
        : (n && typeof n === "object")
          ? (n[`${rec.ticker || want}|${rec.direction}`] ?? n[rec.direction] ?? "")
          : "";
    }
    return rec;
  }
  // The pre-#71 path: the whole market file plus the narrations sidecar.
  function pmRecFromLatest(want) {
    // narrations live in a sidecar file since 2026-07-05 (slimmer latest.json)
    return Promise.all([
      fetch(`data/phasemap/${market}/latest.json`, { cache: "no-cache" })
        .then((r) => (r.ok ? r.json() : null)),
      fetch(`data/phasemap/${market}/narrations.json`, { cache: "no-cache" })
        .then((r) => (r.ok ? r.json() : null)).catch(() => null),
    ])
      .then(async ([j, nj]) => {
        const rows = ((j && j.results) || []).filter((r) => String(r.ticker).toUpperCase() === want);
        const rec = rows.find((r) => r.direction === pmDirWanted) || rows[0] || null;
        if (rec && rec.narration == null) {
          // pair-mismatch guard (review H5): a deploy between the two parallel
          // fetches can leave the sidecar on the previous scan — refetch once,
          // cache-busted by the run_date we actually want.
          if (nj && j && nj.run_date && j.run_date && nj.run_date !== j.run_date) {
            try {
              const r2 = await fetch(
                `data/phasemap/${market}/narrations.json?rd=${encodeURIComponent(j.run_date)}`,
                { cache: "reload" });
              if (r2.ok) nj = await r2.json();
            } catch (_) { /* keep what we have */ }
          }
          rec.narration = (((nj && nj.narrations) || {})[`${rec.ticker}|${rec.direction}`]) || "";
        }
        return rec;
      })
      .catch(() => null);
  }

  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  // ONE request per data file per page load (REFINE200 #116). Opening one
  // VIVEK chart fetched <market>_vivek.json THREE times -- the result meta,
  // the prev/next list and the bot banner each asked for it and parsed it on
  // their own (NASDAQ: 554 KB, x3) -- and a PhaseMap name read its per-ticker
  // file twice (zones record + candles). Every reader now shares the first
  // request's parsed JSON. Resolves null on any failure, never rejects, so a
  // shared failure cannot turn into an unhandled rejection in a second
  // reader. Readers must treat the object as READ-ONLY apart from the
  // harmless display stamp fetchResultMeta adds to its own row.
  const _jsonOnce = new Map();
  function fetchJsonOnce(url) {
    if (!_jsonOnce.has(url)) {
      const p = fetch(url, { cache: "no-cache" })
        .then((r) => (r.ok ? r.json() : null))
        .catch(() => null)
        // A FAILED read is shared with the readers already waiting on it, but
        // not remembered: the next reader (a Retry, a market switch back in
        // the picker) asks again instead of inheriting a timeout for good.
        .then((j) => { if (j == null && _jsonOnce.get(url) === p) _jsonOnce.delete(url); return j; });
      _jsonOnce.set(url, p);
    }
    return _jsonOnce.get(url);
  }

  // ── live crypto data (Binance public API — keyless, CORS-ok, 24/7) ──────────
  // Every crypto-scalp coin trades as <SYMBOL>USDT on Binance, so we derive the
  // pair generically instead of hardcoding a list that
  // silently drifts out of date. BINANCE_MAP is only for the rare symbol whose
  // Binance pair differs from <SYMBOL>USDT.
  const BINANCE_MAP = {};
  const cryptoPair = (sym) =>
    BINANCE_MAP[String(sym || "").toUpperCase()] ||
    (String(sym || "").toUpperCase() + "USDT");
  // Intraday live timeframes for crypto (Binance kline intervals).
  const BINANCE_IV    = { "15M": "15m", "30M": "30m", "1H": "1h" };
  const LIVE_TF_ORDER = ["15M", "30M", "1H"];

  // The live price, shared with its subscribers (initAlerts' price-alert lines)
  // so they react on each tick. The Simulate buttons that also read it went
  // 2026-09-21, and the floating live box (makeLiveBoxDraggable) with them.
  const liveState = { price: null, listeners: [] };
  // Every subscriber is registered from inside render() (today only
  // initAlerts; startStockLive publishes, it does not subscribe), so each one
  // is scoped to the render that added it — otherwise
  // a price tick fans out to N copies of the same handler writing into N-1
  // detached boxes. Unsubscribing here rather than at the three call sites is
  // deliberate: a fourth caller added later inherits the teardown for free.
  const onLiveTick = (fn) => {
    liveState.listeners.push(fn);
    onRenderTeardown(() => {
      const i = liveState.listeners.indexOf(fn);
      if (i >= 0) liveState.listeners.splice(i, 1);
    });
  };


  // Held-plan passthrough (2026-08-20): he/hs/hd(+ht1/ht2/ht3) carry a real
  // journal position's own entry/stop/direction/targets, set by journal.js's
  // symCell links. When present they override whatever the live
  // scan or PhaseMap would otherwise guess for this ticker — see
  // heldPlanFallback() below. Entry+stop are the minimum bar for "usable".
  const heldPlan = (() => {
    const n = (v) => { const x = parseFloat(v); return isFinite(x) ? x : null; };
    const he = n(params.get("he")), hs = n(params.get("hs"));
    if (he == null || hs == null) return null;
    return {
      entry: he, stop: hs,
      tp1: n(params.get("ht1")), tp2: n(params.get("ht2")), tp3: n(params.get("ht3")),
      dir: (params.get("hd") || "long").toLowerCase() === "short" ? "SHORT" : "LONG",
    };
  })();

  // Yahoo Finance tickers for scalp index/commodity instruments — the scanner's
  // internal symbol (NAS100, GOLD…) isn't what Yahoo uses, so live (~15-min
  // delayed) quotes resolve to the right Yahoo ticker.
  const YF_TICKER = {
    NAS100: "^NDX", US30: "^DJI", SPX500: "^GSPC", GER40: "^GDAXI", UK100: "^FTSE", JP225: "^N225",
    GOLD: "GC=F", SILVER: "SI=F", COPPER: "HG=F", PLATINUM: "PL=F", PALLADIUM: "PA=F",
    OIL: "CL=F", WTI: "CL=F", BRENT: "BZ=F", NATGAS: "NG=F", WHEAT: "ZW=F", COFFEE: "KC=F",
  };
  // Resolve the Yahoo ticker for a non-crypto instrument given its asset_type.
  function yfTickerFor(sym, assetType) {
    const up = String(sym || "").toUpperCase();
    if (YF_TICKER[up]) return YF_TICKER[up];
    // Crypto MUST be "<base>-USD" — a bare base (e.g. BDX) is a same-named stock
    // on Yahoo (Becton Dickinson), giving a wildly wrong price + off-scale levels.
    if (assetType === "crypto" || market === "crypto") return up.replace(/-USD$/, "") + "-USD";
    if (assetType === "asx" || market === "asx") return up.includes(".") ? up : up + ".AX";
    return up;   // nasdaq / index symbols Yahoo already knows
  }
  const isCryptoMarket = (assetType) => assetType === "crypto" || market === "crypto";

  // Exchange-prefixed symbol so "Open in TradingView" lands on the RIGHT
  // instrument (a bare "BHP" is ambiguous — TradingView would not pick ASX).
  function tvSymbolFor(sym, assetType) {
    const up = String(sym || "").toUpperCase();
    if (isCryptoMarket(assetType)) return `CRYPTO:${up}USD`;
    if (assetType === "asx" || market === "asx") return `ASX:${up}`;
    return up;   // US — TradingView resolves the bare symbol fine
  }

  // The scalp overlay maths (BB / KC / EMA / TTM momentum) live in
  // js/chart-indicators.js (REFINE200 #96), loaded before this file.

  // Pull raw klines from Binance and shape them into bar objects.
  function binanceKlines(pair, interval, limit) {
    const url = `https://api.binance.com/api/v3/klines?symbol=${pair}&interval=${interval}&limit=${limit}`;
    return fetch(url, { cache: "no-store" })
      .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
      // QUOTE (USD) volume, k[7] -- the unit binanceDirectBars, the proxy and
      // the scan all use; k[5] is the coin count (audit B14).
      .then((rows) => rows.map((k) => ({ time: Math.floor(k[0] / 1000), open: +k[1],
        high: +k[2], low: +k[3], close: +k[4], volume: +k[7] || 0 })));
  }

  // Crypto history WITH a fallback: try Binance directly (fast, real-time), and
  // if that's blocked (region/CORS/outage) drop through to the resilient
  // /api/price proxy — which itself tries Binance server-side, then Yahoo. Keeps
  // a crypto chart working even when the browser can't reach Binance.
  function cryptoBars(sym, interval, limit) {
    return binanceKlines(cryptoPair(sym), interval, limit)
      .then((bars) => { if (!bars.length) throw new Error("empty"); return bars; })
      .catch(() =>
        fetch(`/api/price?symbol=${encodeURIComponent(sym)}&type=crypto&range=6mo&interval=${interval}`,
          { cache: "no-store" })
          .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
          .then((j) => (j && j.ok && Array.isArray(j.candles)) ? j.candles : []));
  }

  // Build a chart-page "timeframe" object (candles + volume + 7 overlays + mom)
  // straight from live bars — lets a position chart render with no static JSON.
  function barsToTF(bars) {
    const n = Math.min(120, bars.length), slice = bars.slice(-n);
    const candles = slice.map((b) => ({ time: b.time, open: b.open, high: b.high, low: b.low, close: b.close }));
    const volume  = slice.map((b) => Object.assign({ time: b.time, value: Math.round(b.volume) },
      tc(b.close >= b.open ? "volUp" : "volDown")));
    const c = computeScalp(bars, 120);
    const meta = [["BB Upper", "bbBand"], ["BB Mid", "bbMid"], ["BB Lower", "bbBand"],
                  ["KC Upper", "kcBand"], ["KC Lower", "kcBand"], ["EMA 9", "ema9"], ["EMA 21", "ema21"]];
    const lines = c.lineData.map((data, i) => Object.assign({ name: meta[i][0] }, tc(meta[i][1]), { data }));
    return { candles, volume, histogram: c.hist, squeeze_dots: [], lines };
  }

  // ── graceful live fallback (no saved scan chart) ───────────────────────────
  // Pull OHLCV history from the Yahoo proxy for a non-crypto instrument. Used to
  // draw a real chart when the per-ticker scan JSON is missing or empty, instead
  // of dead-ending on "Chart unavailable".
  // DATA HONESTY metadata from the DAILY pull (basis / flat padding / interval
  // degradation) — captured only when the caller asks (capture=true on the
  // series that drives the chart), rendered by renderDataHonesty() below.
  // Daily-and-above stock bars leave here stamped 00:00Z on their EXCHANGE
  // date (toExchangeDates, below); intraday bars are passed through as served.
  let DATA_META = null;
  const DAILY_UP_INTERVAL = /^\d+(d|wk|mo)$/;     // 1d / 5d / 1wk / 1mo -- not 1h, 15m, 60m
  // `early` is boot()'s head start: ask now and keep the reply for the FIRST
  // reader of the same address, once. A second read asks again, and a reply
  // nobody read is let go after 20s, the edge cache's own age limit.
  function yahooBars(yfTicker, range, interval, capture, early) {
    const url = `/api/price?symbol=${encodeURIComponent(yfTicker)}&range=${range}&interval=${interval}`;
    const kept = yahooBars.kept || (yahooBars.kept = new Map());
    const reply = kept.get(url) || fetch(url, { cache: "no-store" })
      .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); });
    kept.delete(url);
    if (early) {
      kept.set(url, reply);
      setTimeout(() => kept.delete(url), 20000);
      return reply.catch(() => null);   // a failure is the reader's to report
    }
    return reply
      .then((j) => {
        if (capture && j && j.ok) {
          DATA_META = { bars: j.bars || 0, flat: j.flat || 0,
                        basis: j.basis || null, degraded: !!j.degraded,
                        // A deep-history window that failed even after the
                        // proxy's retry: the series is real but shorter than
                        // asked. DATA, not an error (renderPartialHistory).
                        partial: !!j.partial, missing_windows: +j.missing_windows || 0,
                        // The daily response already carries the latest
                        // ex-dividend (price.js sets recent_div on every daily
                        // path), so the DIV-ADJ chip reads it here instead of
                        // a second Yahoo pull per chart open (REFINE200 #117).
                        // `undefined` = this response did not say; null = no
                        // recent dividend.
                        yf: yfTicker,
                        recent_div: Object.prototype.hasOwnProperty.call(j, "recent_div") ? j.recent_div : undefined,
                        // When these bars were read (the reply is edge-cached
                        // for 20s at most): the "bars as of" stamp, #61.
                        at: Date.now() };
        }
        const bars = (j && j.ok && Array.isArray(j.candles)) ? j.candles : [];
        const sess = DAILY_UP_INTERVAL.test(interval) ? tickerSession(yfTicker) : null;
        return sess ? toExchangeDates(bars, sess) : bars;
      });
  }

  // Build a daily timeframe block (candles + volume + EMA 34/55/89) from plain
  // OHLCV bars — the user's same EMA system, on whatever history we can fetch.
  function barsToStockTF(bars) {
    const candles = bars.map((b) => ({ time: b.time, open: b.open, high: b.high, low: b.low, close: b.close }));
    const volume  = bars.map((b) => Object.assign({ time: b.time, value: Math.round(b.volume || 0) },
      tc(b.close >= b.open ? "volUp" : "volDown")));
    const cl = bars.map((b) => b.close);
    const mkLine = (span, name, tok) => {
      const e = emaArr(cl, span);
      // Drop the warm-up region so the EMA doesn't render as a misleading flat
      // line before it has enough data behind it.
      const data = [];
      for (let i = span - 1; i < bars.length; i++) data.push({ time: bars[i].time, value: e[i] });
      return Object.assign({ name }, tc(tok), { data });
    };
    const lines = bars.length >= 35
      ? [mkLine(34, "EMA 34", "ema34"), mkLine(55, "EMA 55", "ema55"), mkLine(89, "EMA 89", "ema89")]
      : [];
    return { candles, volume, lines };
  }

  // Aggregate bars into fixed-width buckets (e.g. 4h from 1h) for DISPLAY only —
  // candles + volume, not trade-plan logic. OHLC = first open / max high / min
  // low / last close; volume summed.
  function bucketBars(bars, widthSec) {
    const out = []; let cur = null, curKey = null;
    for (const b of bars) {
      const key = Math.floor(b.time / widthSec);
      if (key !== curKey) {
        if (cur) out.push(cur);
        cur = { time: key * widthSec, open: b.open, high: b.high, low: b.low, close: b.close, volume: b.volume || 0 };
        curKey = key;
      } else {
        cur.high = Math.max(cur.high, b.high);
        cur.low = Math.min(cur.low, b.low);
        cur.close = b.close;
        cur.volume += b.volume || 0;
      }
    }
    if (cur) out.push(cur);
    return out;
  }

  // Daily → weekly OHLCV, bucketed Saturday→Friday and stamped with the LAST
  // bar's own time — the same weeks the ENGINE grades (vivek.py resamples
  // W-FRI, i.e. weeks that END Friday). For Mon–Fri equities the membership is
  // identical to the old Monday bucketing; for 7-day crypto the old Mon–Sun
  // weeks genuinely disagreed with the engine's Sat–Fri ones, so the weekly
  // candles (and the SMAs on them) were built from different weeks than the
  // scan graded. Stamping the last bar also puts a completed week's candle on
  // its Friday, matching the engine's W-FRI labels (2026-08-15).
  function resampleWeekly(bars) {
    const out = []; let cur = null, curKey = null;
    for (const b of bars) {
      const dow = new Date(b.time * 1000).getUTCDay();      // 0=Sun … 6=Sat
      const sat = b.time - ((dow + 1) % 7) * 86400;         // the Saturday opening this Sat→Fri week
      if (sat !== curKey) {
        if (cur) out.push(cur);
        cur = { time: b.time, open: b.open, high: b.high, low: b.low, close: b.close, volume: b.volume || 0 };
        curKey = sat;
      } else {
        cur.time = b.time;                                  // stamp = last bar in the week (Friday when complete)
        cur.high = Math.max(cur.high, b.high);
        cur.low = Math.min(cur.low, b.low);
        cur.close = b.close;
        cur.volume += b.volume || 0;
      }
    }
    if (cur) out.push(cur);
    return out;
  }

  // ── EXCHANGE-SESSION BARS (Momentum only, 2026-09-23) ─────────────────────
  // bucketBars / resampleWeekly group on UTC arithmetic, which is right for the
  // 5.0 chart (it must agree with the engine, and its daily bars carry their
  // exchange date at 00:00Z -- see toExchangeDates) and for 24/7 crypto, but it is not
  // how TradingView builds an exchange's bars, and the Momentum chart is
  // checked against TradingView. Measured on ELS (reviews/2026-09-23-tf-align.md):
  //   * 4H: UTC 00/04/08 buckets only coincide with the 10:00 / 14:00 Sydney
  //     session while Sydney is UTC+10. Under daylight saving they drift an hour
  //     (192 of 1086 ELS 4H bars opened at 07:00 Sydney).
  //   * Yahoo's hourly ASX feed ends each day with a 16:00 bar that is the
  //     closing auction alone (open = high = low = close). TradingView's intraday
  //     ASX session stops at 16:00 and leaves it out -- inferred, not documented:
  //     dropping it reproduces TV's ELS 4H entry to the cent. Its DAILY bar still
  //     closes on the auction, which is why Daily already matched. With the
  //     session open anchored and that bar dropped, the ELS 4H Auto box reads
  //     6.4600 / 7.3838 against TradingView's 6.46 / 7.39 (was 6.5100 / 7.3858).
  //   * 3D: three CALENDAR days leaves a third of the "3-day" bars holding a
  //     single session. TradingView counts trading sessions.
  //   * Daily bars arrive stamped at the session open in UTC, so an AEDT Monday
  //     carries a SUNDAY UTC date. Anything grouping by date must use the
  //     exchange's own calendar date -- which yahooBars now hands every chart
  //     (toExchangeDates, 2026-10-05).
  const MOM_SESSION = {
    asx:    { tz: "Australia/Sydney", open: 10 * 60,      close: 16 * 60 },
    nasdaq: { tz: "America/New_York", open: 9 * 60 + 30,  close: 16 * 60 },
  };
  const _sessFmt = {};
  // The exchange's own calendar date and minute-of-day for a UTC timestamp.
  function sessionClock(t, tz) {
    const f = _sessFmt[tz] || (_sessFmt[tz] = new Intl.DateTimeFormat("en-CA", {
      timeZone: tz, year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", hourCycle: "h23" }));
    const p = {};
    for (const x of f.formatToParts(new Date(t * 1000))) p[x.type] = x.value;
    return { day: `${p.year}-${p.month}-${p.day}`, min: +p.hour * 60 + +p.minute };
  }

  // ── DAILY STOCK BARS ON THE EXCHANGE'S CALENDAR (2026-10-05) ──────────────
  // Yahoo stamps a daily stock bar at its session OPEN in UTC: 10:00 Sydney is
  // 00:00Z under AEST but 23:00Z the PREVIOUS day under AEDT; 09:30 New York is
  // 13:30Z / 14:30Z. Everything daily on this chart reads the UTC date --
  // barAtDate against the engine's exchange-date markers, the 3D buckets, the
  // weekly resample, the weekend tint, Lightweight Charts' UTC axis -- so under
  // AEDT an ASX Monday read as Sunday: markers one session late, Mondays tinted
  // as weekend, 3D candles built from other sessions than the engine's plan.
  // yahooBars re-stamps daily-and-above bars ONCE, at 00:00Z on the exchange
  // date (what the saved scan files and the EODHD path already serve), so
  // every one of those readers gets the exchange date. Intraday is untouched.
  //
  // A stamp at exactly 00:00Z is ALREADY a calendar date and is read as UTC:
  // re-reading it on New York's clock would move it back a day (00:00Z is
  // 20:00 the evening before there). That keeps the re-stamp idempotent.
  //
  // The rest: an exchange is only ever on one of two UTC offsets (standard or
  // daylight time), so where both land on the same day that IS the date, and
  // the browser's calendar is asked only in the hour a day they differ. Asking
  // it for every bar took several times as long on a chart of 6,000 daily bars.
  function exchangeDay(t, tz) {
    const iso = (d) => new Date(d * 86400000).toISOString().slice(0, 10);
    if (t % 86400 === 0) return iso(t / 86400);
    const [std, dst] = tz === "Australia/Sydney" ? [36000, 39600]
      : tz === "America/New_York" ? [-18000, -14400] : [0, 86400];   // any other zone: ask
    const day = Math.floor((t + std) / 86400);
    return day === Math.floor((t + dst) / 86400) ? iso(day) : sessionClock(t, tz).day;
  }
  // The exchange a Yahoo ticker's daily bars are dated on, read off the ticker
  // so a compare overlay (SPY on an ASX chart) is dated on ITS exchange: ".AX"
  // and the ASX indices (^AXJO) are Sydney, a bare symbol is a US listing.
  // Crypto ("-USD", already UTC days), futures ("=F"), other exchanges'
  // indices and suffixes are left as served.
  function tickerSession(yf) {
    const t = String(yf || "").toUpperCase();
    if (t.endsWith(".AX") || t.startsWith("^AX")) return MOM_SESSION.asx;
    if (/^[A-Z][A-Z0-9-]*$/.test(t) && !t.endsWith("-USD")) return MOM_SESSION.nasdaq;
    return null;
  }
  // Daily-and-above bars -> stamped 00:00Z on the exchange date. A second bar
  // on the same date (a repeated live session) replaces the first, so the
  // series stays strictly ascending, as Lightweight Charts requires.
  function toExchangeDates(bars, sess) {
    const out = [];
    for (const b of bars) {
      const bar = Object.assign({}, b,
        { time: Date.parse(exchangeDay(b.time, sess.tz) + "T00:00:00Z") / 1000 });
      if (out.length && out[out.length - 1].time === bar.time) out[out.length - 1] = bar;
      else out.push(bar);
    }
    return out;
  }
  // Intraday bars -> `widthMin` bars anchored on the session OPEN in the
  // exchange's clock, ending at the session CLOSE. Each bar is stamped at its
  // slot's nominal open, as TradingView stamps it, even when the feed is
  // missing that slot's first hour.
  function sessionBars(bars, sess, widthMin) {
    const out = []; let cur = null, curKey = null;
    for (const b of bars) {
      const L = sessionClock(b.time, sess.tz);
      if (L.min >= sess.close) continue;               // post-close auction print
      const slot = Math.max(0, Math.floor((L.min - sess.open) / widthMin));
      const key = L.day + "#" + slot;
      if (key !== curKey) {
        if (cur) out.push(cur);
        const t0 = b.time - (L.min - (sess.open + slot * widthMin)) * 60;
        cur = { time: t0, open: b.open, high: b.high, low: b.low, close: b.close, volume: b.volume || 0 };
        curKey = key;
      } else {
        cur.high = Math.max(cur.high, b.high);
        cur.low = Math.min(cur.low, b.low);
        cur.close = b.close;
        cur.volume += b.volume || 0;
      }
    }
    if (cur) out.push(cur);
    return out;
  }
  // Daily bars -> one bar per `n` TRADING SESSIONS (no weekend padding),
  // stamped at the group's first session.
  //
  // COUNTED FROM A FIXED ANCHOR (REFINE200 #114), not from the first loaded
  // bar. The daily pull is a sliding 25-year window, so for any name listed
  // longer than that the first bar moves forward one session every session,
  // and counting from it regrouped EVERY 3D candle -- and the 3D Auto plan
  // built on them -- every day with no new information (measured: the last
  // three 3D bars started 1/6/9 Oct on one load, 2/7/12 Oct the next).
  // Groups are now multiples of `n` sessions either side of the first bar
  // on/after `anchorDay`, which every 25y window contains; a series that
  // starts after the anchor (a younger listing) counts from its own first
  // bar, a listing date that does not move. No anchor = the old count.
  // Daily bars carry their exchange date at 00:00Z (toExchangeDates), so the
  // UTC date below is the session's date.
  const MOM_3D_ANCHOR = "2020-01-06";      // a Monday
  function sessionGroups(bars, n, anchorDay) {
    const out = [];
    let a = 0;
    if (anchorDay) {
      const i = bars.findIndex((b) => new Date(b.time * 1000).toISOString().slice(0, 10) >= anchorDay);
      a = i < 0 ? bars.length : i;
    }
    let cur = null, curKey = null;
    for (let i = 0; i < bars.length; i++) {
      const b = bars[i];
      const key = Math.floor((i - a) / n);
      if (key !== curKey) {
        if (cur) out.push(cur);
        cur = { time: b.time, open: b.open, high: b.high, low: b.low, close: b.close, volume: b.volume || 0 };
        curKey = key;
      } else {
        cur.high = Math.max(cur.high, b.high);
        cur.low = Math.min(cur.low, b.low);
        cur.close = b.close;
        cur.volume += b.volume || 0;
      }
    }
    if (cur) out.push(cur);
    return out;
  }
  // Daily bars -> Monday-start weeks on the EXCHANGE's calendar date, stamped at
  // the week's first session (TradingView's week-start convention). For a
  // Mon-Fri equity this is the same membership resampleWeekly produces; only
  // the stamp moves from the week's last session to its first.
  function sessionWeeks(bars, sess) {
    const out = []; let cur = null, curKey = null;
    for (const b of bars) {
      const d = new Date(exchangeDay(b.time, sess.tz) + "T00:00:00Z");
      const key = d.getTime() / 1000 - ((d.getUTCDay() + 6) % 7) * 86400;   // that week's Monday
      if (key !== curKey) {
        if (cur) out.push(cur);
        cur = { time: b.time, open: b.open, high: b.high, low: b.low, close: b.close, volume: b.volume || 0 };
        curKey = key;
      } else {
        cur.high = Math.max(cur.high, b.high);
        cur.low = Math.min(cur.low, b.low);
        cur.close = b.close;
        cur.volume += b.volume || 0;
      }
    }
    if (cur) out.push(cur);
    return out;
  }

  // ── VIVEK plans come from Python (the single source of truth) ───────────────
  // The scanner emits a per-timeframe plan (entry/SL/TP1-3 + the 200 SMA level +
  // trigger state) and a small marker set in each row. The chart no longer
  // recomputes any of that — it normalises the Python plan into the shape the
  // renderer expects and snaps the Python markers onto the drawn bars by date.
  function normalizePlan(p) {
    if (!p) return null;
    return {
      level: p.level, entry: p.entry, stop: p.stop,
      tp1: p.tp1, tp2: p.tp2, tp3: p.tp3, rr: p.rr ?? 0,
      risk: p.risk, scale: p.scale,
      swingHigh: p.swing_high ?? null, swingLow: p.swing_low ?? null,
      structural_tps: p.structural_tps ?? 0,
      armed: !!p.armed, entry_trigger: p.entry_trigger || null,
      // What the level was measured on (finding #55): the SMA window the
      // engine used, and its own verdict that it is under 200 (smaLevelName).
      sma_window: p.sma_window ?? null, sma_proxy: p.sma_proxy === true,
    };
  }

  // Find the drawn bar matching a Python marker's ISO date. Exact match for daily;
  // for weekly we snap to the bar on/just before the date. The marker dates are
  // the engine's exchange dates, and daily bars carry theirs at 00:00Z
  // (toExchangeDates), so the bar's UTC date IS its session date.
  function barAtDate(bars, dateStr) {
    let best = null;
    for (const b of bars) {
      const d = new Date(b.time * 1000).toISOString().slice(0, 10);
      if (d === dateStr) return b;
      if (d < dateStr) best = b;
    }
    return best;
  }

  // An intraday marker carries the engine bar's start (`ts`, epoch seconds):
  // the bar that starts there, else the last bar at or before it. A date
  // alone snapped every 4H reaction/trigger -- its flash band and REPLAY's
  // start with it -- to the FIRST 4H bar of that day (REFINE200 #106).
  function barAtTime(bars, ts) {
    let best = null;
    for (const b of bars) {
      if (b.time === ts) return b;
      if (b.time < ts) best = b; else break;
    }
    return best;
  }

  // Turn the Python marker list into chart markers (≤2: the 200 SMA reaction and
  // the entry trigger). Deliberately minimal — no swing-pivot thicket.
  // `levelName`: what the reaction dot is called -- the plan's own level name
  // (smaLevelName: "SMA 86" on a short-history proxy), "200 SMA" when omitted.
  function adaptMarkers(pyMarkers, bars, direction, levelName) {
    const isLong = direction !== "short";
    const out = [];
    for (const mk of (pyMarkers || [])) {
      const b = Number.isFinite(mk.ts) ? barAtTime(bars, mk.ts) : barAtDate(bars, mk.date);
      if (!b) continue;
      if (mk.kind === "reaction") {
        out.push({ time: b.time, position: isLong ? "belowBar" : "aboveBar",
                   color: C("sma200"), shape: "circle", text: levelName || "200 SMA" });
      } else if (mk.kind === "trigger") {
        out.push({ time: b.time, position: isLong ? "belowBar" : "aboveBar",
                   color: isLong ? C("bullInk") : C("bearInk"),
                   shape: isLong ? "arrowUp" : "arrowDown", text: mk.label || "entry" });
      }
    }
    out.sort((a, b) => a.time - b.time);
    return out;
  }

  // Build a VIVEK timeframe DISPLAY block: candles + volume + the moving averages
  // the chart draws (10/20/43/200). Display only — the trade plan/levels/markers
  // come from Python, not from here.
  // `proxyWin` (optional): the plan on this timeframe was measured on fewer
  // than 200 bars, and this is the window it used -- see PROXY LEVEL LINE below.
  function barsToVivekTF(bars, proxyWin) {
    const candles = bars.map((b) => ({ time: b.time, open: b.open, high: b.high, low: b.low, close: b.close }));
    const cl = bars.map((b) => b.close);
    const vols = bars.map((b) => b.volume || 0);
    const volSma = smaArr(vols, 20);                          // recent average volume
    // Volume colouring carries two reads at a glance: a 1.5× spike is a bright
    // cyan bar; otherwise a green tint when volume is rising vs the prior bar,
    // red tint when it's falling. Clean, no extra markers/lines.
    const volume = bars.map((b, i) => {
      const v = vols[i];
      const avg = isFinite(volSma[i]) ? volSma[i] : v;
      const rising = i > 0 ? v >= vols[i - 1] : true;
      const tok = (avg > 0 && v >= 1.5 * avg) ? "volSpike"
                : rising ? "volUp" : "volDown";
      return Object.assign({ time: b.time, value: Math.round(v) }, tc(tok));
    });
    const mkSma = (span, name, tok) => {
      const s = smaArr(cl, span);
      const data = [];
      for (let i = span - 1; i < bars.length; i++) if (isFinite(s[i])) data.push({ time: bars[i].time, value: s[i] });
      return Object.assign({ name }, tc(tok), { data });
    };
    const lines = [];
    if (bars.length >= 10)  lines.push(mkSma(10,  "SMA 10",  "sma10"));   // white
    if (bars.length >= 20)  lines.push(mkSma(20,  "SMA 20",  "sma20"));   // yellow
    if (bars.length >= 43)  lines.push(mkSma(43,  "SMA 43",  "sma43"));   // purple (trend structure)
    if (bars.length >= 200) lines.push(mkSma(200, "SMA 200", "sma200"));  // amber — the level
    // PROXY LEVEL LINE (finding #55). A plan measured on fewer than 200 bars
    // keys off the average of the bars the scan HAD (window = min(200, bars)),
    // and with under 200 bars there is no SMA 200 to draw under its dotted
    // level. This is that average, bar by bar: the mean of the last
    // min(window, bars so far) closes, from the first bar the engine would
    // build a plan on. Where the chart holds the bars the scan did, its last
    // point IS the plan's level. Named by the window it ends on, flagged
    // `proxy` (drawn dashed, in the level's colour; the legend says what it is).
    if (proxyWin > 0) {
      const data = [];
      // Each point sums its own window (no running total): the series is
      // short by nature, and one unpriced bar then costs only the windows
      // that hold it, not every bar after it.
      for (let i = VIVEK_MIN_TF_BARS - 1; i < bars.length; i++) {
        const n = Math.min(proxyWin, i + 1);
        let sum = 0;
        for (let j = i - n + 1; j <= i; j++) sum += cl[j];
        if (isFinite(sum)) data.push({ time: bars[i].time, value: sum / n });
      }
      // one point is not a line (lightweight-charts draws nothing for it)
      if (data.length >= 2) {
        lines.push(Object.assign({ name: `SMA ${Math.min(proxyWin, bars.length)} (proxy)`, proxy: true },
          tc("sma200"), { data }));
      }
    }
    return { candles, volume, lines };
  }

  // The MOMENTUM lens's Pine-seeded stack (20/50/200 EMAs, RSI, MACD, ATR),
  // its divergence/cross scoring and the Final_Top_Script.pine Auto plan live
  // in js/chart-indicators.js (REFINE200 #96); taken from it at the top.

  // Candles + volume + the Momentum stack. Same volume colouring as the VIVEK
  // block so the two charts read identically where they mean the same thing.
  const MOM_MA_KEYS = ["momFast", "momMid", "momSlow"];
  // The MACD histogram's up/down colours, from chart-indicators.js (pure, no
  // DOM), onto the theme tokens. Their fallbacks are those same colours.
  function tintPanes(p) {
    if (!p || !p.macdHist) return p;
    p.macdHist.forEach((h) => {
      if (h.value == null) return;
      const k = h.value >= 0 ? "macdUp" : "macdDown";
      h.color = C(k); h.tok = k;
    });
    return p;
  }
  function barsToMomentumTF(bars, mp) {
    const base = barsToVivekTF(bars);
    const cl = bars.map((b) => b.close);
    base.lines = momentumMAs(cl, mp)
      .map((L, idx) => ({ L, idx }))
      .filter(({ L }) => isFinite(L.span) && L.span >= 1 && bars.length >= L.span)
      .map(({ L, idx }) => {
        const data = [];
        for (let i = 0; i < bars.length; i++) {
          if (isFinite(L.vals[i])) data.push({ time: bars[i].time, value: L.vals[i] });
        }
        // chart-indicators.js is pure (no DOM), so its TV palette is routed
        // through the theme tokens here: fast / mid / slow by position.
        const k = MOM_MA_KEYS[idx];
        return C(k) ? { name: L.name, color: C(k), tok: k, data } : { name: L.name, color: L.color, data };
      });
    return base;
  }

  // ── Session / weekend shading (UX-20 #9) ───────────────────────────────────
  // Per-bar background tints, drawn with the same full-height hidden-scale
  // histogram trick as the FLASH bands: intraday timeframes get alternating
  // UTC-day banding (day boundaries read at a glance) with weekend bars a
  // shade heavier (crypto's weekend chop stands out); daily/3D charts tint
  // weekend bars only (stocks have none — crypto does). Weekly+ stays clean.
  const INTRADAY_TF = { "15M": 1, "30M": 1, "1H": 1, "4H": 1 };
  // A bar's date for an on-chart label (replay position, ruler, forecast).
  // Daily-and-above bars carry their exchange date (crypto: UTC date) at
  // 00:00Z -- toExchangeDates -- so they are formatted in UTC: the label then
  // names the same session as Lightweight Charts' UTC axis, in any reader's
  // timezone. INTRADAY stock bars are formatted on the EXCHANGE's clock
  // (REFINE200 #105): an AEDT ASX session opens at 23:00Z the previous UTC
  // day, so the reader's clock (or UTC) put a Monday's first 4H bar on
  // Sunday. The axis and crosshair use the same zone (intradayFormatters).
  // Crypto intraday keeps the reader's clock, as before.
  function barDateStr(sec, tfKey, opts) {
    const tz = INTRADAY_TF[tfKey] ? (MOM_SESSION[market] || {}).tz : "UTC";
    return new Date(sec * 1000).toLocaleDateString(undefined,
      tz ? Object.assign({ timeZone: tz }, opts) : opts);
  }
  // The intraday time-of-day beside it, on the same clock.
  function barTimeStr(sec) {
    const tz = (MOM_SESSION[market] || {}).tz;
    return new Date(sec * 1000).toLocaleTimeString(undefined,
      Object.assign({ hour: "2-digit", minute: "2-digit" }, tz ? { timeZone: tz } : {}));
  }
  // `tz` (stock intraday): tint and band by the EXCHANGE's calendar date
  // (REFINE200 #105). By UTC day an AEDT ASX Monday's opening 4H bar (stamped
  // Sunday 20:00Z) was tinted as weekend, and every session's first bar was
  // banded with the previous day. Daily bars are already exchange-dated.
  function shadeRows(candles, key, tz) {
    const out = [];
    const intraday = !!INTRADAY_TF[key];
    const daily = key === "1D" || key === "3D";
    if (!intraday && !daily) return out;
    for (const c of candles || []) {
      let dow, dayNo;
      if (intraday && tz) {
        const day = Date.parse(sessionClock(c.time, tz).day + "T00:00:00Z") / 1000;
        dow = new Date(day * 1000).getUTCDay();
        dayNo = Math.floor(day / 86400);
      } else {
        dow = new Date(c.time * 1000).getUTCDay();
        dayNo = Math.floor(c.time / 86400);
      }
      const wk = dow === 0 || dow === 6;
      if (intraday) {
        if (wk) out.push({ time: c.time, value: 1, color: C("shade") });
        else if (dayNo % 2) out.push({ time: c.time, value: 1, color: C("shadeAlt") });
      } else if (wk) {
        out.push({ time: c.time, value: 1, color: C("shade") });
      }
    }
    return out;
  }
  // Lightweight Charts' axis and crosshair default to UTC. For an INTRADAY
  // stock timeframe they now read the exchange's clock, so the axis, the
  // crosshair and the chart's own labels name the same day (REFINE200 #105);
  // every other timeframe keeps the default (null tick = LWC's own; the
  // crosshair prints the UTC date, which is the bar's exchange date).
  function intradayFormatters(getTF) {
    const tz = (MOM_SESSION[market] || {}).tz;
    if (!tz) return null;                                   // crypto: unchanged
    // Month names as Lightweight Charts prints them ("Sep", not Intl's "Sept").
    const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    const fmtr = (zone) => new Intl.DateTimeFormat("en-GB", { timeZone: zone, year: "numeric",
      month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
    const fx = fmtr(tz), fu = fmtr("UTC");
    const parts = (f, t) => {
      const p = {};
      for (const x of f.formatToParts(new Date(t * 1000))) p[x.type] = x.value;
      return { y: p.year, yy: String(p.year).slice(-2), mon: MON[+p.month - 1], d: p.day, hm: `${p.hour}:${p.minute}` };
    };
    const isIntra = () => !!INTRADAY_TF[getTF()];
    return {
      timeFormatter: (t) => {
        if (typeof t !== "number") return "";
        const p = parts(isIntra() ? fx : fu, t);
        return `${p.d} ${p.mon} '${p.yy}` + (isIntra() ? ` ${p.hm}` : "");
      },
      tickMarkFormatter: (t, type) => {
        if (!isIntra() || typeof t !== "number") return null;
        const p = parts(fx, t);
        return type === 0 ? p.y : type === 1 ? p.mon : type === 2 ? String(+p.d) : p.hm;
      },
    };
  }

  // Render a chart purely from live history when no static JSON exists. `meta`
  // (optional) is the scan-results row, which still carries grade / entry / stop
  // / target even when the per-ticker chart file is missing.
  function liveFallback(SYM, meta) {
    const assetType = (meta && meta.asset_type) || (market === "crypto" ? "crypto" : null);
    const dir = (meta && meta.dir) || "LONG";
    const cur = (meta && meta.currency_symbol) || (market === "asx" || assetType === "asx" ? "A$" : "$");
    const d = {
      symbol: SYM, name: (meta && meta.name) || SYM,
      asset_type: assetType,
      price: (meta && meta.price) ?? null,
      grade: (meta && meta.grade) || "", score: (meta && meta.score) || 0,
      score_max: (meta && meta.score_max) || 0, chips: (meta && meta.chips) || [],
      sector: (meta && meta.sector) || "", currency_symbol: cur,
      is_product: meta ? meta.is_product : undefined, dir,
      rr: (meta && meta.rr) || 0, low_rr: (meta && meta.low_rr) || false,
      rr_text: (meta && meta.rr_text) || "", risk_pct: (meta && meta.risk_pct) ?? null,
      entry: meta && meta.entry, stop: meta && meta.stop, target: meta && meta.target,
      analysis: (meta && meta.analysis)
        || "Live fallback chart — no saved scan data for this ticker, showing recent history.",
      default_tf: "1D", level_lines: [], timeframes: {}, _fallback: true,
    };
    if (d.stop   != null) d.level_lines.push({ price: d.stop,   color: C("bearInk"), title: "STOP" });
    if (d.entry  != null) d.level_lines.push({ price: d.entry,  color: C("entry"), title: "ENTRY" });
    if (d.target != null) d.level_lines.push({ price: d.target, color: C("bullInk"), title: "TARGET" });

    if (isCryptoMarket(assetType)) {
      cryptoBars(SYM, "1h", 1000)
        .then((bars) => { if (!bars.length) throw new Error("no bars"); d.timeframes["1H"] = barsToTF(bars); d.default_tf = "1H"; render(d); })
        .catch(() => fail(`Couldn't load live data for ${SYM} right now.`));
    } else {
      // Specs ship their own saved daily candles (deterministic, works even
      // when the live proxy is unavailable) — live history is the fallback.
      const specStatic = mode === "spec"
        ? fetch(`data/spec_charts/${market}/${encodeURIComponent(SYM)}.json`,
                { cache: "no-cache" })
            .then((r) => (r.ok ? r.json() : null)).catch(() => null)
        : Promise.resolve(null);
      specStatic.then((js) => {
        const staticBars = ((js && js.candles) || []).map((c) => ({
          time: Math.floor(Date.parse(c.t + "T00:00:00Z") / 1000),
          open: c.o, high: c.h, low: c.l, close: c.c, volume: c.v || 0,
        }));
        const barsP = staticBars.length >= 6
          ? Promise.resolve(staticBars)
          : yahooBars(yfTickerFor(SYM, assetType), "2y", "1d");
        barsP
          .then((bars) => {
            if (bars.length < 6) throw new Error("thin");
            d.timeframes["1D"] = barsToStockTF(bars);
            if (d.price == null) d.price = bars[bars.length - 1].close;
            render(d);
          })
          .catch(() => fail(`No chart data for ${SYM.toUpperCase()} yet, and live history is unavailable right now.`));
      });
    }
  }

  // ── VIVEK (5.0-style) chart — the 200 SMA reaction, not the scalp overlays ──
  // VIVEK has no per-ticker static chart files; it always renders live from daily
  // history, drawing the 10 / 20 / 43 SMAs, the 200 SMA (the level) and the
  // full Entry / SL / TP1 / TP2 / TP3 ladder as price lines.
  function vivekFallback(SYM, meta) {
    const m = meta || {};
    // The VIVEK levels (grade/200-SMA/entry/SL/TP1-3) MUST come from the saved
    // scan row. If the _vivek.json row is missing or has no levels, say so
    // plainly rather than drawing a level-less "live fallback" that looks broken.
    if (!meta || m.entry == null || m.stop == null || m.tp1 == null) {
      console.warn(`[vivek] no scan row for ${SYM} — not rendering a generic fallback`);
      fail(`No VIVEK setup saved for ${String(SYM).toUpperCase()}. ` +
           `The VIVEK scan may not have run yet, or this ticker isn't a current 200-SMA setup. ` +
           `Open the VIVEK tab and run a scan, then try again.`);
      return;
    }
    const assetType = m.asset_type || (market === "crypto" ? "crypto" : null);
    VIVEK_CRYPTO_SRC = cryptoSrcFor(m);
    VIVEK_CRYPTO_REF = isCryptoMarket(assetType) && +m.price > 0 ? +m.price : null;   // #115
    const dir = m.dir || "LONG";
    const cur = m.currency_symbol || (market === "asx" || assetType === "asx" ? "A$" : "$");
    const d = {
      symbol: SYM, name: m.name || SYM, asset_type: assetType,
      price: m.price ?? null,
      grade: m.grade || "", score: m.score || 0, score_max: m.score_max || 0,
      chips: m.chips || [], sector: m.sector || "", currency_symbol: cur,
      plans: m.plans || null,                                // raw per-TF plans (for high-conviction)
      is_product: m.is_product, dir,
      rr: m.rr || 0, low_rr: m.low_rr || false, rr_text: m.rr_text || "",
      entry: m.entry, stop: m.stop, target: m.tp2,            // headline target = TP2
      tp1: m.tp1, tp2: m.tp2, tp3: m.tp3, scale: m.scale, risk: m.risk,
      level: m.level, level_tf: m.level_tf, confluence: m.confluence,
      analysis: m.analysis ||
        "200 SMA reaction setup (5.0 style). Move SL to break-even at TP1, then to TP1 at TP2.",
      // Whose plan the engine's paragraph describes (scan.py: the timeframe
      // the trigger armed on, else 1D). The chart opens on Daily, so the
      // write-up has to know when the two differ -- see vivekWriteup.
      headline_tf: m.headline_tf || null, analysis_scan: !!m.analysis,
      default_tf: "1D", level_lines: [], timeframes: {}, _fallback: true, _vivek: true,
    };
    // No `level_lines` here: a VIVEK chart draws its ladder PER TIMEFRAME
    // (applyVivekLevels), and render() skips the static lines for `_vivek`.

    // Build the Daily + Weekly + best-effort 4H views, then render once. The DEEP
    // daily pull drives the Daily candles and a resampled Weekly view; a ~2y
    // hourly pull bucketed to 4H drives the 4H view. Each TF draws its own
    // 10/20/43/200 SMA for DISPLAY, but the trade PLAN (Entry/SL/TP1-3, the level,
    // the trigger) and the markers come straight from the scan row (Python) — the
    // chart never recomputes them. Daily and Weekly EACH carry their OWN Python
    // plan, so the levels genuinely change when you switch between them.
    //
    // 4H uses the scan's own 4H plan when the row has one; on older payloads
    // with no 4H plan it shows the Daily plan's levels as a clearly labelled
    // reference (approx=true → no mismatched markers, plus an on-chart notice).
    // NOTE: /api/price whitelists ranges 1d/5d/1mo/3mo/6mo/1y/2y/5y/10y/15y/
    // 20y/25y/max and intervals incl. 1h/1d — keep fetches on whitelisted values.
    const direction = String(dir).toUpperCase() === "SHORT" ? "short" : "long";
    const plans = m.plans || {};
    const pyMarkers = m.markers || {};
    // Back-compat: data from before per-TF plans (schema < 3) still has a flat
    // headline plan on the row — use it as the 1D plan so old rows still render.
    const headlinePlan = plans["1D"] ? null : {
      level: m.level, entry: m.entry, stop: m.stop, tp1: m.tp1, tp2: m.tp2, tp3: m.tp3,
      rr: m.rr || 0, risk: m.risk, scale: m.scale,
      swing_high: null, swing_low: null,
      structural_tps: (m.detail || {}).structural_tps || 0,
      armed: m.armed, entry_trigger: m.entry_trigger,
    };
    const dailyPlan = plans["1D"] || headlinePlan;
    // approx=true → this TF has no Python plan of its own; it borrows the Daily
    // plan as reference (flagged on the TF block) and shows no mismatched markers.
    const makeTF = (bars, tfKey, planRaw, approx) => {
      const lv = normalizePlan(planRaw);              // the plan (from Python)
      // candles + volume + SMAs (display). A timeframe whose OWN plan was
      // measured on a short history also draws that plan's average (#55); a
      // borrowed Daily plan's window says nothing about these bars.
      const tf = barsToVivekTF(bars, approx ? 0 : smaProxyWin(lv));
      tf.levels = lv;
      tf.markers = approx ? [] : adaptMarkers(pyMarkers[tfKey], bars, direction, smaLevelName(lv));
      tf.approx = !!approx;                           // true when this TF borrows the Daily plan
      return tf;
    };
    const isCrypto = isCryptoMarket(assetType);
    // Crypto: ask the proxy for the SAME venue the scan read (the row's
    // `data_source`: Binance, else Yahoo "<base>-USD"), so the chart matches the
    // SCAN's instrument/price exactly. Never a GUESSED Binance pair: the scan
    // only reports "binance" after its identity check confirmed the pair is the
    // coin (a same-ticker token otherwise throws the price scale off).
    const dailyP = isCrypto ? vivekCryptoBars(SYM, "5y", "1d", true)
                            : yahooBars(yfTickerFor(SYM, assetType), DAILY_RANGE, "1d", true);
    const intradayP = (isCrypto ? vivekCryptoBars(SYM, "2y", "1h")
                                : yahooBars(yfTickerFor(SYM, assetType), "2y", "1h")).catch(() => []);

    dailyP.then((daily) => {
      if (!daily || daily.length < 6) throw new Error("thin");
      d.timeframes["1D"] = makeTF(daily, "1D", dailyPlan);
      // 3-Day (3D) view: epoch-anchored 3-calendar-day candles (bucketBars), which
      // line up with the engine's "72h" 3-Day resample because the daily bars
      // carry their exchange date (toExchangeDates). If the scan emitted a real
      // 3-Day plan it gets its OWN levels (a first-class timeframe like Daily /
      // Weekly); on older data with no 3-Day plan it falls back to the Daily plan
      // as a labelled reference (approx=true), like the 4H view.
      const d3 = bucketBars(daily, 3 * 86400);
      if (d3.length >= 6) {
        const p3 = plans["3D"];
        d.timeframes["3D"] = makeTF(d3, "3D", p3 || dailyPlan, !p3);
      }
      if (plans["1W"]) {
        const wk = resampleWeekly(daily);
        if (wk.length >= 6) d.timeframes["1W"] = makeTF(wk, "1W", plans["1W"]);
      }
      if (d.price == null) d.price = daily[daily.length - 1].close;
      d.default_tf = "1D";
      return intradayP.then((intraday) => {
        if (intraday && intraday.length >= 24) {
          const h4 = bucketBars(intraday, 4 * 3600);
          // 4H now works exactly like 3D: if the scan emitted a real 4H plan
          // (built from 4H bars, 2026-09-19) the toggle gets its OWN levels and
          // markers; on older payloads with no 4H plan it still falls back to
          // the Daily plan as a labelled reference (approx=true), which is what
          // every 4H view did before. Same bucketing as the engine's resampler
          // (epoch-anchored 4h), so the candles and the plan agree.
          const p4 = plans["4H"];
          if (h4.length >= 6) d.timeframes["4H"] = makeTF(h4, "4H", p4 || dailyPlan, !p4);
        }
        console.info(`[vivek] ${SYM} chart TFs: [${Object.keys(d.timeframes).join(", ")}] ` +
                     `(daily=${daily.length}, intraday=${(intraday || []).length}); ` +
                     `plans=[${Object.keys(plans).join(", ")}]`);
        renderPartialHistory(); renderDataHonesty();
        // #62: the scan's venue against the series each timeframe came from
        d._venues = { scan: isCrypto ? m.data_source : "", daily: DATA_META && DATA_META.source,
                      hourly: intraday && intraday.venue };
        render(d);
      });
    }).catch((e) => fail(chartFailMsg(e, SYM)));
  }

  // BROWSER-DIRECT BINANCE (2026-09-28). Measured on the LIVE proxy from a
  // runner: from Cloudflare's servers Binance never answers. BNB and QNT asked
  // with src=binance came back `source: "yahoo"`, and TAO -- which has no Yahoo
  // series under "TAO-USD" -- came back 502, so the chart dead-ended. Every
  // Binance-sourced chart had been Yahoo's copy of the coin all along. The
  // reader's browser CAN reach Binance (this page's live stream already does),
  // so a Binance-sourced coin fetches its klines here first -- the market-data
  // mirror, then the main API, paged backward like _prices.js -- and the proxy
  // stays the fallback. A browser that cannot reach Binance falls through to
  // exactly what it got before.
  const BINANCE_DIRECT_HOSTS = ["https://data-api.binance.vision", "https://api.binance.com"];
  const BINANCE_DIRECT_PAGES = 4;               // the proxy's own bound: 4 x 1000 bars
  const binanceUsdtPair = (sym) =>
    String(sym || "").toUpperCase().replace(/-USDT?$/, "").replace(/USDT$/, "") + "USDT";
  // Resolves { bars, partial, missing } (finding #59). `partial`: a LATER page
  // failed after earlier ones had arrived, so the series is real but starts
  // later than asked -- one page is 1,000 daily bars, about 143 weeks, under
  // the 200 the weekly SMA 200 needs. It used to come back as a plain array
  // and the chart drew it with no note; the proxy path has flagged the same
  // case since 2 Dec. `missing` = the pages still owed when it stopped (an
  // upper bound: the listing date may have come first). A short FIRST page or
  // an empty later one is the listing date -- complete, not partial.
  function binanceDirectBars(sym, interval, want) {
    const pair = binanceUsdtPair(sym);
    const iv = interval === "1h" || interval === "60m" ? "1h" : "1d";
    const cap = Math.min(want, 1000 * BINANCE_DIRECT_PAGES);
    const toBars = (rows) => {
      const seen = new Set();
      return rows
        .filter((k) => (seen.has(k[0]) ? false : (seen.add(k[0]), true)))
        .sort((a, b) => a[0] - b[0])
        // Volume is the QUOTE (USD) volume, k[7], as the proxy (_prices.js)
        // and the scan read it -- not the coin count in k[5], so the volume
        // strip and its spikes match the series the scan measured.
        .map((k) => ({ time: Math.floor(k[0] / 1000), open: +k[1], high: +k[2],
                       low: +k[3], close: +k[4], volume: +k[7] || 0 }));
    };
    const done = (got, partial) => ({ bars: toBars(got), partial,
      missing: partial ? Math.max(1, Math.ceil((cap - got.length) / 1000)) : 0 });
    const fromHost = (i) => {
      if (i >= BINANCE_DIRECT_HOSTS.length) return Promise.resolve({ bars: [], partial: false, missing: 0 });
      const got = [];
      const page = (endTime, n, left) =>
        fetch(`${BINANCE_DIRECT_HOSTS[i]}/api/v3/klines?symbol=${pair}&interval=${iv}&limit=${n}` +
              (endTime == null ? "" : `&endTime=${endTime}`), { cache: "no-store" })
          .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
          .then((rows) => {
            // An answer that is not a kline list is a failed page, not the
            // listing date (an EMPTY list is: nothing older exists).
            if (!Array.isArray(rows)) throw new Error("not klines");
            if (!rows.length) return;
            got.unshift(...rows);
            if (rows.length < n || got.length >= cap || left <= 1) return;   // listing date / enough
            return page(rows[0][0] - 1, Math.min(1000, cap - got.length), left - 1);
          });
      return page(null, Math.min(1000, cap), BINANCE_DIRECT_PAGES)
        .then(() => (got.length ? done(got, false) : fromHost(i + 1)))
        // a later page failing keeps the pages already fetched -- and says so
        .catch(() => (got.length ? done(got, true) : fromHost(i + 1)));
    };
    return fromHost(0);
  }
  function binanceDirectPrice(sym) {
    const pair = binanceUsdtPair(sym);
    const fromHost = (i) => (i >= BINANCE_DIRECT_HOSTS.length ? Promise.resolve(null)
      : fetch(`${BINANCE_DIRECT_HOSTS[i]}/api/v3/ticker/price?symbol=${pair}`, { cache: "no-store" })
          .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
          .then((j) => (j && j.price != null && isFinite(+j.price) ? +j.price : fromHost(i + 1)))
          .catch(() => fromHost(i + 1)));
    return fromHost(0);
  }

  // CRYPTO IDENTITY ON THE CHART (REFINE200 #115). The scan only reports a
  // coin's venue after checking that the venue's latest close sits within
  // CRYPTO_IDENTITY_TOL of CoinGecko's price for THAT coin -- a ticker is not
  // an identity (Yahoo's "JUP-USD" is a different token ~1000x cheaper than
  // Binance's JUP). The chart had no such check on its FALLBACK: a
  // Binance-sourced coin whose browser cannot reach Binance went to the proxy,
  // which from Cloudflare answers with Yahoo's "<SYM>-USD", and drew a
  // stranger's candles under the scan's levels (and the header quote did the
  // same). A proxy series or quote is now accepted only inside the scan's own
  // band around the row's scan price; outside it the chart says the price
  // source is unavailable. No reference price (no row) = no check, as before.
  // PARITY: scanner/config.py CRYPTO_IDENTITY_TOL (test/chart_refine.test.js),
  // and the band is exchange_data.identity_ok's, [1/(1+tol), 1+tol].
  const CRYPTO_IDENTITY_TOL = 0.40;
  let VIVEK_CRYPTO_REF = null;
  function cryptoIdentityOk(last, ref) {
    if (!(ref > 0)) return true;                 // nothing to check against
    if (!(last > 0)) return false;
    const r = last / ref;
    return r >= 1 / (1 + CRYPTO_IDENTITY_TOL) && r <= 1 + CRYPTO_IDENTITY_TOL;
  }
  // THE SAME BAND ON THE BROWSER-DIRECT BARS (finding #59), asked of the right
  // thing. On that path the pair is the scan's own (<SYM>USDT, exactly as
  // scanner/exchange_data.py builds it) and the row's price is a close that
  // very series printed. So the LAST close leaving the band there cannot mean
  // a stranger: it means the coin has moved since the scan read it, and that
  // chart must still draw (an Ignition name up 60% on the day is the chart
  // most worth opening). What a stranger cannot have done is TRADE at the
  // scan's price. The check: the scan's price sits inside the band around the
  // range the series printed over the last CRYPTO_REF_LOOKBACK_DAYS -- which
  // contains the last close, so every series the plain check accepts passes.
  // Fails only for another instrument, or a row over a week stale on a coin
  // that has since left its whole week's range by more than the band.
  const CRYPTO_REF_LOOKBACK_DAYS = 7;
  function cryptoSeriesIdentityOk(bars, ref) {
    if (!(ref > 0)) return true;                 // nothing to check against
    if (!bars || !bars.length) return false;
    const from = bars[bars.length - 1].time - CRYPTO_REF_LOOKBACK_DAYS * 86400;
    let lo = Infinity, hi = -Infinity;
    for (let i = bars.length - 1; i >= 0 && bars[i].time >= from; i--) {
      const b = bars[i];
      for (const v of [+b.low, +b.high, +b.close]) {
        // A missing field is skipped. NaN-safe, and a feed's 0 for "no
        // print" must not count: a 0 low would open the band to any price.
        if (!(v > 0)) continue;
        if (v < lo) lo = v;
        if (v > hi) hi = v;
      }
    }
    if (!(hi > 0)) return false;                 // nothing priced in the window
    return ref >= lo / (1 + CRYPTO_IDENTITY_TOL) && ref <= hi * (1 + CRYPTO_IDENTITY_TOL);
  }
  // `days` comes only from the browser-direct check above (how far back it
  // looked): the words differ there, because the browser DID reach Binance
  // (chartFailMsg). Handed in rather than read here, so this one constant
  // still stands alone where it is sliced out by name.
  const venueRefused = (got, days) => Object.assign(new Error("venue refused"),
    { venueRefused: true, got, ref: VIVEK_CRYPTO_REF, venue: VIVEK_CRYPTO_SRC, direct: days > 0, days: days || 0 });

  // VIVEK crypto history from the venue the SCAN read (VIVEK_CRYPTO_SRC, set
  // from the row's data_source) — Binance when the scan confirmed the pair,
  // else the Yahoo <base>-USD series. Never a guessed pair, and never a
  // proxy series that prices a different instrument (above).
  function vivekCryptoBars(sym, range, interval, capture) {
    const usd = String(sym || "").toUpperCase().replace(/-USD$/, "") + "-USD";
    const viaProxy = () => fetch(`/api/price?symbol=${encodeURIComponent(usd)}&type=crypto&range=${range}&interval=${interval}&src=${VIVEK_CRYPTO_SRC}`,
      { cache: "no-store" })
      .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then((j) => {
        const bars = (j && j.ok && Array.isArray(j.candles)) ? j.candles : [];
        const last = bars.length ? +bars[bars.length - 1].close : null;
        if (last != null && !cryptoIdentityOk(last, VIVEK_CRYPTO_REF)) throw venueRefused(last);
        if (capture && j && j.ok) {
          DATA_META = { bars: j.bars || 0, flat: j.flat || 0,
                        basis: j.basis || null, degraded: !!j.degraded,
                        partial: !!j.partial, missing_windows: +j.missing_windows || 0,
                        // whose series this is (the proxy answers a Binance
                        // ask with Yahoo's from Cloudflare) -- the venue note
                        // (#62) -- and when it was read (#61)
                        source: j.source || null, at: Date.now() };
        }
        return from(bars, j && j.source);
      });
    // The hourly pull is not captured, and it can come from the other venue
    // than the daily one, so each list says whose it is (not enumerable: the
    // bars stay a plain list). renderTfVenue reads it for the 4H view.
    const from = (bars, venue) =>
      Object.defineProperty(bars, "venue", { value: venue || null, configurable: true });
    if (VIVEK_CRYPTO_SRC !== "binance") return viaProxy();
    // Depth matches the proxy's targetBars: 5y daily = 1900, 2y hourly = 3300
    // (capped at 4 pages, as the proxy is).
    const want = interval === "1h" || interval === "60m" ? 3300 : 1900;
    return binanceDirectBars(sym, interval, want).then((res) => {
      const bars = res && res.bars;
      if (!bars || bars.length < 6) return viaProxy();
      if (!cryptoSeriesIdentityOk(bars, VIVEK_CRYPTO_REF)) {
        throw venueRefused(+bars[bars.length - 1].close, CRYPTO_REF_LOOKBACK_DAYS);
      }
      // A page that failed part-way is the "partial history" note's case too
      // (renderPartialHistory), in the proxy path's own fields.
      if (capture) DATA_META = { bars: bars.length, flat: 0, basis: "adj", degraded: false,
                                 partial: !!res.partial, missing_windows: res.missing || 0,
                                 source: "binance", at: Date.now() };
      return from(bars, "binance");
    });
  }

  // ── PhaseMap-only chart: the ticker has no live VIVEK plan but IS in the
  // PhaseMap scan. Same candle/SMA display + D/3D/W timeframes as a VIVEK
  // chart; the level ladder comes from the PhaseMap zones (drawn in render).
  // Candles prefer the scan's saved daily file (deterministic, works offline),
  // falling back to live history.
  function pmChartBars(SYM) {
    return fetchJsonOnce(pmTickerUrl(String(SYM).toUpperCase()))
      .then((j) => ((j && j.candles) || []).map((c) => ({
        time: Math.floor(Date.parse(c.t + "T00:00:00Z") / 1000),
        open: c.o, high: c.h, low: c.l, close: c.c, volume: c.v || 0,
      })))
      .catch(() => []);
  }

  // The PhaseMap engine ends every narration with "Analysis only — not
  // financial advice." (spec Section 6). This site is personal use with no
  // disclaimers anywhere (owner ruling 2026-09-28), so the sentence is cut at
  // DISPLAY, as the PhaseMap page does (UI100 #85, 2026-10-20); the engine
  // and its published files are untouched (the source is the owner's spec call).
  function noDisclaimer(s) {
    return String(s == null ? "" : s)
      .replace(/\s*Analysis only\s*[\u2014\u2013-]+\s*not financial advice\.?\s*$/i, "");
  }

  function pmOnlyFallback(SYM, meta, rec) {
    // rec may be NULL — tier-3 fallback: no VIVEK plan, no PhaseMap setup.
    // The chart still renders (candles + SMAs, D/3D/W) so a ticker link
    // never dead-ends — journal names whose setup ended stay clickable.
    const m = meta || {};
    const assetType = m.asset_type || (market === "crypto" ? "crypto" : null);
    // Same rule as vivekFallback: draw the venue the row's bars came from. An
    // Ignition-only coin arrives here with the lens row as `meta` (boot()), so
    // a Binance-sourced TAO no longer asks Yahoo for a "TAO-USD" that is not
    // Bittensor and dead-ends. No row -> Yahoo <base>-USD, as before.
    VIVEK_CRYPTO_SRC = cryptoSrcFor(m);
    VIVEK_CRYPTO_REF = isCryptoMarket(assetType) && +m.price > 0 ? +m.price : null;   // #115
    const bull = rec ? rec.direction === "bullish" : true;
    const d = {
      symbol: String(SYM).toUpperCase(), name: m.name || (rec && rec.name) || SYM,
      asset_type: assetType,
      price: (rec && rec.metrics && rec.metrics.close) != null ? rec.metrics.close
           : (m.price != null ? m.price : null),
      grade: rec ? (String(rec.tier || "").toUpperCase() === "WATCH" ? "WATCH" : (rec.tier || "")) : "",
      score: 0, score_max: 0,
      // String(...) so a record with no state cannot throw here (audit B12).
      chips: rec ? [String(rec.state || "").replace("_", " "), rec.regime].filter(Boolean)
        .concat(rec.tags || []) : [],
      sector: m.sector || (rec && rec.sector) || "",
      currency_symbol: m.currency_symbol || (market === "asx" ? "A$" : "$"),
      is_product: m.is_product, dir: rec ? (bull ? "LONG" : "SHORT") : "",
      analysis: (rec && noDisclaimer(rec.narration)) ||
        "No live VIVEK or PhaseMap setup on this name right now — showing the raw chart (candles + SMAs) so every ticker always opens.",
      default_tf: "1D", level_lines: [], timeframes: {},
      _fallback: true, _vivek: false, _pm: true,
    };
    // Zone-native plan (2026-07-03): entry at the current price, stop at the
    // hard invalidation's outer edge, target at the first live target zone's
    // mid — shown as the chart's entry / stop / target. (The Simulate buttons
    // that paper-traded it went 2026-09-21.)
    if (rec && rec.zones && rec.zones.length && d.price != null) {
      const c = d.price;
      const hard = rec.zones.find((z) => z.id === "inv_hard");
      // first live target whose MID is beyond price in the trade direction —
      // a wide merged band can straddle price (AGR), which would hand a short
      // a target above its entry and auto-close it instantly
      const tgt = rec.zones.find((z) => z.type === "TARGET" && z.status !== "CONSUMED" &&
        (bull ? (z.low + z.high) / 2 > c : (z.low + z.high) / 2 < c));
      if (hard && tgt) {
        const stop = bull ? hard.low : hard.high;
        const target = (tgt.low + tgt.high) / 2;
        const risk = bull ? c - stop : stop - c;
        const rew = bull ? target - c : c - target;
        if (risk > 0 && rew > 0) {   // only publish a plan that makes sense
          d.entry = c;
          d.stop = stop;
          d.target = target;
          d.tp1 = target;
          d.rr = Math.round((rew / risk) * 100) / 100;
        }
      }
    }
    const liveDaily = () => (isCryptoMarket(assetType)
      ? vivekCryptoBars(SYM, "5y", "1d", true)
      : yahooBars(yfTickerFor(SYM, assetType), DAILY_RANGE, "1d", true));
    const intradayP = (isCryptoMarket(assetType)
      ? vivekCryptoBars(SYM, "2y", "1h")
      : yahooBars(yfTickerFor(SYM, assetType), "2y", "1h")).catch(() => []);
    // true once the SAVED PhaseMap candles are the ones drawn (Yahoo's, for a
    // coin): the venue note below needs to know whose series this is (#62).
    let savedDaily = false;
    const savedOr = (otherwise) => pmChartBars(d.symbol)
      // PhaseMap's committed crypto candles are Yahoo's <SYM>-USD; with a
      // row price to check against, a stranger series is passed over (#115).
      .then((bars) => (bars.length >= 6 &&
        (!isCryptoMarket(assetType) || cryptoIdentityOk(+bars[bars.length - 1].close, VIVEK_CRYPTO_REF))
        ? ((savedDaily = true), bars) : otherwise()));
    // Asked to open on weeks: the saved file is 220 days, some 46 weekly
    // candles, half of what the Best buys row's own small chart shows and too
    // few for the averages. So the live history first, and the saved candles
    // when it does not come. The feed is asked ONCE: with no saved candles
    // either, its own answer is what the page reports.
    let miss = null;
    (askedTF !== "1W" ? savedOr(liveDaily)
      : liveDaily().catch((e) => { miss = e; return []; }).then((live) => (live && live.length >= 6 ? live
        : savedOr(() => { if (miss) throw miss; return live; }))))
      .then((daily) => {
        if (!daily || daily.length < 6) throw new Error("thin");
        d.timeframes["1D"] = barsToVivekTF(daily);
        const d3 = bucketBars(daily, 3 * 86400);
        if (d3.length >= 6) d.timeframes["3D"] = barsToVivekTF(d3);
        const wk = resampleWeekly(daily);
        if (wk.length >= 6) d.timeframes["1W"] = barsToVivekTF(wk);
        if (d.price == null) d.price = daily[daily.length - 1].close;
        // 4H parity with VIVEK charts (2026-07-03) — real 4H candles/SMAs
        // bucketed from live hourly history; silently absent when the live
        // feed can't serve hourly data.
        return intradayP.then((intraday) => {
          if (intraday && intraday.length >= 24) {
            const h4 = bucketBars(intraday, 4 * 3600);
            if (h4.length >= 6) d.timeframes["4H"] = barsToVivekTF(h4);
          }
          renderPartialHistory(); renderDataHonesty();
          d._venues = { scan: isCryptoMarket(assetType) ? m.data_source : "",
                        daily: savedDaily ? "yahoo" : (DATA_META && DATA_META.source),
                        hourly: intraday && intraday.venue };
          render(d);
        });
      })
      .catch((e) => fail(chartFailMsg(e, SYM)));
  }

  // ── MOMENTUM chart (2026-09-22) ────────────────────────────────────────────
  // Candles + the lens's own 20/50/200 + the Rule A divergence marked where it
  // was SEEN and where it became KNOWABLE. PhaseMap zones are OPT-IN here: only
  // ?pm=1 fetches the record (fetchPhaseMapRec), and render() then draws them
  // from pmRec as it does for any mode.
  //
  // THE LEVELS ARE THE PINE TEMPLATE'S AUTO PLAN, NOT A 5.0 LADDER (#22).
  // The spec calls the scored cross and the divergence screen *attention
  // filters*, not entry systems (VIVEK_5.0_SCANNER_SPEC.md 1.2), and the
  // published row still carries no entry/stop/target field. So the chart
  // draws the box the owner's TradingView template draws: momentumPlan, run on
  // each timeframe's own bars -- the last scored 20/50 cross within 60 bars,
  // a 5-bar swing stop padded by 0.25 ATR and capped at 15%, TP1-3 at 1/2/3R
  // (ELS Daily 5.88 / 6.76 / 5.00 / 4.12 / 3.23, test-pinned). The caption
  // says whose plan it is on every chart.
  function momentumRow(SYM) {
    const want = String(SYM || "").toUpperCase();
    return fetchJsonOnce(`data/momentum/${market}.json`)
      .then((j) => {
        if (!j) return null;
        const row = ((j.results) || []).find(
          (r) => String(r.symbol || "").toUpperCase() === want);
        // The params travel even when the symbol is not a hit, so the MA stack
        // is still the one the scanner ran rather than the hardcoded fallback.
        return { row: row || null, params: j.params || null, generated_at: j.generated_at || null };
      })
      .catch(() => null);
  }

  // Rule A on the DAILY pane. Two marks, deliberately unequal in weight:
  //   * the PIVOT bar -- where the divergence is drawn, the older of the two.
  //   * the CONFIRMATION bar -- where it could first be KNOWN, piv_right bars
  //     later. Quieter, because it is the bookkeeping half.
  // The gap between them is the lens's whole honesty claim (a divergence is
  // only knowable after its right-hand pivot closes), so drawing one without
  // the other would misstate when a reader could have acted.
  function momentumMarkers(row, bars) {
    if (!row || !row.rule_a || !bars || !bars.length) return [];
    const bull = String(row.rule_a_direction || row.direction || "bull") === "bull";
    // "N bars ago" is counted back from the SCAN's last bar (row.last_bar), not
    // the chart's. The pivot below already preferred its date for exactly this
    // reason, but the confirmation still counted from the chart's newest bar,
    // so with a live feed one session ahead of the committed scan "confirmed"
    // sat on a session the scan never evaluated (REFINE200 #111: EOS, scan
    // through 13 Oct, mark on 14 Oct). No last_bar -> the chart's last bar.
    const lastDate = String(row.last_bar || "").slice(0, 10);
    const anchor = lastDate ? barAtDate(bars, lastDate) : null;
    const last = anchor ? bars.indexOf(anchor) : bars.length - 1;
    const byAgo = (n) => (Number.isFinite(+n) && +n >= 0 && last - +n >= 0 ? bars[last - +n] : null);
    // Prefer the explicit pivot DATE -- it survives a chart whose last bar is
    // not the scan's last bar (a live feed one session ahead of the committed
    // scan), where counting back N bars silently lands on the wrong candle.
    const pivotDate = String(row.rule_a_pivot_bar || "").slice(0, 10);
    const pivotBar = (pivotDate && barAtDate(bars, pivotDate)) ||
                     byAgo(row.rule_a_pivot_bars_ago);
    const confBar = byAgo(row.rule_a_bars_ago);
    const out = [];
    if (pivotBar) out.push({
      time: pivotBar.time, position: bull ? "belowBar" : "aboveBar",
      color: bull ? C("bullInk") : C("bearInk"),
      shape: bull ? "arrowUp" : "arrowDown",
      text: bull ? "BULL DIV" : "BEAR DIV",
    });
    // Skip the confirmation mark when it lands on the pivot itself (piv_right
    // = 0 would do it): two markers on one bar read as two events.
    if (confBar && (!pivotBar || confBar.time !== pivotBar.time)) out.push({
      time: confBar.time, position: bull ? "belowBar" : "aboveBar",
      color: C("neutral"), shape: "circle", text: "confirmed",
    });
    out.sort((a, b) => a.time - b.time);
    return out;
  }

  function momentumFallback(SYM, mom) {
    const row = (mom && mom.row) || null;
    const mp = (mom && mom.params) || null;
    const assetType = market === "crypto" ? "crypto" : null;
    const bull = String((row && (row.rule_a_direction || row.direction)) || "bull") === "bull";
    // P12: the header carries the PLAN SIDE (its own badge) and the RULES that
    // fired -- nothing else. "trend up" beside a SHORT box reads as a
    // contradiction rather than as two different rules, and a divergence
    // restates what "Rule A" already says. Both live in the row payload and on
    // the momentum page; the chart header is not where they earn their space.
    // `is_product` and a short-history warning stay: each changes how much the
    // row is worth, which is the bar for a chip here.
    const chips = [];
    if (row) {
      if (row.rule_a) chips.push(bull ? "Rule A bull" : "Rule A bear");
      if (row.rule_b && row.rule_b_score != null) chips.push(`Rule B ${row.rule_b_score}/3`);
      if (row.is_product) chips.push("PRODUCT");
      if (row.history_warning) chips.push(row.history_warning);
    }
    const d = {
      symbol: String(SYM).toUpperCase(),
      name: (row && row.name) || SYM,
      asset_type: assetType,
      price: row && row.close != null ? row.close : null,
      grade: "", score: 0, score_max: 0,
      chips,
      sector: (row && row.sector) || "",
      currency_symbol: market === "asx" ? "A$" : "$",
      is_product: row ? row.is_product : undefined,
      dir: row && row.rule_a ? (bull ? "LONG" : "SHORT") : "",
      analysis: row
        ? `${MOM_CAPTION} ${bull ? "Bullish" : "Bearish"} RSI divergence` +
          (row.rule_a_pivot_bars_ago != null
            ? ` labelled ${row.rule_a_pivot_bars_ago} bars back, knowable ${row.rule_a_bars_ago} bars ago.`
            : ".") +
          ` The 20/50/200 drawn here are the averages the screen itself reads.`
        : `${MOM_CAPTION} ${String(SYM).toUpperCase()} is not on the latest ` +
          `${MARKET_LABEL[market] || market} momentum scan — showing the raw chart with the lens's own moving averages.`,
      default_tf: "1D", level_lines: [], timeframes: {},
      _fallback: true, _vivek: false, _momentum: true,
    };
    const liveDaily = () => (isCryptoMarket(assetType)
      ? vivekCryptoBars(SYM, "5y", "1d", true)
      : yahooBars(yfTickerFor(SYM, assetType), DAILY_RANGE, "1d", true));
    // 4H is where the owner actually trades this template, so it is a first
    // class timeframe here rather than a bonus: hourly history grouped into 4H
    // on the EXCHANGE SESSION (sessionBars; UTC buckets for crypto), then run
    // through the SAME builder. Started in parallel with the daily pull and
    // allowed to fail — a market with no hourly feed simply has no 4H tab.
    const intradayP = (isCryptoMarket(assetType)
      ? vivekCryptoBars(SYM, "2y", "1h")
      : yahooBars(yfTickerFor(SYM, assetType), "2y", "1h")).catch(() => []);
    liveDaily()
      .then((daily) => {
        if (!daily || daily.length < 6) throw new Error("thin");
        // The Momentum stack on every timeframe the page offers, but the Rule A
        // marks ONLY on 1D: the scan is a DAILY screen (`timeframe: "1d"`), so a
        // pivot index means nothing on a weekly or 3-day candle and snapping it
        // to one would invent a weekly divergence the lens never found.
        // EVERY timeframe recomputes the whole template on ITS OWN bars --
        // plan, panes, cross labels, divergences, ATH. Gluing the Daily box
        // onto a 3D chart would show a plan whose entry, stop and R are
        // measured in a different bar size from the candles under it, which is
        // exactly what the owner's 4H screenshot disproves: that pane carries
        // its own Entry 6.46 / SL 7.39, not the Daily's 5.88 / 6.76.
        const build = (bars) => {
          const tf = barsToMomentumTF(bars, mp);
          tf.panes = tintPanes(momentumPanes(bars, mp));
          tf.plan = momentumPlan(bars, mp);
          tf.crosses = momentumCrosses(bars, mp);
          tf.divs = momentumDivs(bars, rsiPine(bars.map((b) => b.close), TV_PLAN.rsiLen), mp);
          tf.ath = bars.reduce((m, b) => (b.high > m ? b.high : m), -Infinity);
          tf.mp = mp;                      // REPLAY recomputes the plan with the same params
          return tf;
        };
        d.timeframes["1D"] = build(daily);
        // The scan row's OWN Rule A marks stay on the Daily pane: they are what
        // the published scan found, and they must not be silently replaced by
        // the chart's recomputation of the same rule.
        d.timeframes["1D"].markers = momentumMarkers(row, daily);
        const pl = d.timeframes["1D"].plan;
        if (pl) {
          d.dir = pl.dir === 1 ? "LONG" : "SHORT";
          d.entry = pl.entry; d.stop = pl.stop;
          d.tp1 = pl.tp1; d.tp2 = pl.tp2; d.tp3 = pl.tp3; d.target = pl.tp1;
          d.rr = 3;
        }
        // Exchange-session bars for a listed market (see MOM_SESSION); crypto
        // trades 24/7 and keeps the UTC buckets. Daily is never regrouped.
        const sess = MOM_SESSION[market] || null;
        const d3 = sess ? sessionGroups(daily, 3, MOM_3D_ANCHOR) : bucketBars(daily, 3 * 86400);
        if (d3.length >= 6) d.timeframes["3D"] = build(d3);
        const wk = sess ? sessionWeeks(daily, sess) : resampleWeekly(daily);
        if (wk.length >= 6) d.timeframes["1W"] = build(wk);
        if (d.price == null) d.price = daily[daily.length - 1].close;
        return intradayP.then((intraday) => {
          if (intraday && intraday.length >= 24) {
            const h4 = sess ? sessionBars(intraday, sess, 240) : bucketBars(intraday, 4 * 3600);
            // build(), not a Daily borrow: the 4H pane gets its own cross, its
            // own swing stop and therefore its own entry/SL. The owner's 4H
            // screenshot reads Entry 6.46 / SL 7.39 against the Daily's
            // 5.88 / 6.76, which is precisely why it must not be glued on.
            if (h4.length >= 6) d.timeframes["4H"] = build(h4);
          }
          renderPartialHistory(); renderDataHonesty(true);   // no THIN TAPE chip on this mode
          render(d);
        });
      })
      .catch(() => fail(`No chart data for ${String(SYM).toUpperCase()} yet, and live history is unavailable right now.`));
  }

  // ── Held-plan chart: a REAL book position, not a live scan guess ──────────
  // Reached when the link carries he=/hs= (see `heldPlan` above, set by
  // journal.js's chart links). Same real D/3D/W/4H history build as
  // pmOnlyFallback, but the levels are the TRADE's own entry/stop/targets —
  // never the live scan's current read on the ticker, which can be a
  // different setup entirely (different entry, different direction, weeks
  // apart) from the position actually sitting in the book.
  //
  // CLAUDE'S POSITION, AS TAKEN (REFINE200 #108). journal.html is the bot
  // book only since 2026-09-21, so these links are Claude's positions -- yet
  // the chart called each one "your position, as taken" and drew `hs=`, the
  // book row's CURRENT stop, as the stop. A trailed stop is not the stop the
  // trade was taken with: EVT drew STOP = ENTRY and "R:R 0.00", INTR drew a
  // long's stop ABOVE its entry and an R ladder measured off it. The book
  // row's `risk` is the per-unit risk at the fill, so entry -/+ risk is the
  // stop AS TAKEN: the R ladder and R:R are measured from it, and the current
  // stop is drawn as its own TRAIL SL line when it has moved.
  function bookRowFor(book, sym, plan) {
    if (!book || !plan) return null;
    const want = String(sym || "").toUpperCase();
    const dir = plan.dir === "SHORT" ? "short" : "long";
    const same = (x, y) => isFinite(+x) && isFinite(+y) && Math.abs(+x - +y) <= 1e-6 * Math.max(1, Math.abs(+y));
    const rows = [].concat(book.open || [], book.closed || []);
    return rows.find((p) => p && String(p.symbol || "").toUpperCase() === want &&
      (p.market || market) === market &&
      String(p.direction || "long").toLowerCase() === dir &&
      same(p.entry, plan.entry)) || null;
  }
  function heldPlanChart(SYM, plan, row) {
    const assetType = market === "crypto" ? "crypto" : null;
    const isLong = plan.dir !== "SHORT";
    const r1 = row && +row.risk > 0 ? +row.risk : null;
    const asTaken = r1 != null ? (isLong ? plan.entry - r1 : plan.entry + r1) : plan.stop;
    const trailed = r1 != null && plan.stop != null &&
      Math.abs(plan.stop - asTaken) > 1e-9 * Math.max(1, Math.abs(asTaken));
    // Headline single target for the footer's "Target" metric — TP2 when a
    // ladder exists (same convention the live VIVEK chart uses), else
    // whichever TP is actually on the trade.
    const target = plan.tp1 != null || plan.tp2 != null || plan.tp3 != null
      ? (plan.tp2 ?? plan.tp1 ?? plan.tp3) : null;
    const risk = Math.abs(plan.entry - asTaken);
    const rr = (risk > 0 && target != null)
      ? Math.round((Math.abs(target - plan.entry) / risk) * 100) / 100 : 0;
    const hit = new Set(((row && row.exits) || []).map((x) => String((x && x.reason) || "").toLowerCase()));
    const d = {
      symbol: String(SYM).toUpperCase(), name: SYM, asset_type: assetType,
      price: null, grade: (row && row.grade) || "", score: 0, score_max: 0, chips: [], sector: "",
      currency_symbol: market === "asx" ? "A$" : "$",
      dir: isLong ? "LONG" : "SHORT",
      entry: plan.entry, stop: asTaken, trail_stop: trailed ? plan.stop : null, target,
      stop_label: r1 != null ? "SL (as taken)" : "Stop",
      tp1: plan.tp1, tp2: plan.tp2, tp3: plan.tp3,
      rr, low_rr: rr > 0 && rr < 1.5, rr_text: rr > 0 ? rr.toFixed(2) + ":1" : "",   // the scan's own form (scan.py)
      analysis: row
        ? "Claude's position (bot book): entry, the stop as taken (entry " + (isLong ? "−" : "+") +
          " 1R at the fill) and the targets, from the journal — not a live scan read." +
          (trailed ? " The stop has since moved; it is drawn as TRAIL SL." : "")
        : "Claude's position (bot book), as linked from the journal: entry/stop/target(s), not a live scan read." +
          " Its row was not found in the published book, so the stop shown may already have been trailed.",
      default_tf: "1D", level_lines: [], timeframes: {},
      _fallback: true, _vivek: false, _pm: false, _heldPlan: true,
    };
    // Level lines: SL red, ENTRY white, TPs green — same palette as the live
    // VIVEK ladder. A single-target trade (no tp2/tp3) labels its one TP line
    // "TARGET" rather than "TP1" so it doesn't imply a ladder that isn't there.
    // A target the position has already banked says so.
    const tpTag = (k, name) => name + (hit.has(k) ? " ✓" : "");
    if (d.stop  != null) d.level_lines.push({ price: d.stop, color: C("bearInk"), title: r1 != null ? "SL (as taken)" : "STOP" });
    if (d.trail_stop != null) d.level_lines.push({ price: d.trail_stop, color: C("trail"), title: "TRAIL SL" });
    if (d.entry != null) d.level_lines.push({ price: d.entry, color: C("entry"), title: "ENTRY" });
    if (d.tp1   != null) d.level_lines.push({ price: d.tp1, color: C("bullInk"), title: tpTag("tp1", (d.tp2 != null || d.tp3 != null) ? "TP1" : "TARGET") });
    if (d.tp2   != null) d.level_lines.push({ price: d.tp2, color: C("bullInk"), title: tpTag("tp2", "TP2") });
    if (d.tp3   != null) d.level_lines.push({ price: d.tp3, color: C("bullInk"), title: tpTag("tp3", "TP3") });
    return d;
  }
  function heldPlanFallback(SYM, plan) {
    const assetType = market === "crypto" ? "crypto" : null;
    const liveDaily = () => (isCryptoMarket(assetType)
      ? vivekCryptoBars(SYM, "5y", "1d", true)
      : yahooBars(yfTickerFor(SYM, assetType), DAILY_RANGE, "1d", true));
    const intradayP = (isCryptoMarket(assetType)
      ? vivekCryptoBars(SYM, "2y", "1h")
      : yahooBars(yfTickerFor(SYM, assetType), "2y", "1h")).catch(() => []);
    Promise.all([liveDaily(), fetchJsonOnce("data/vivek_bot_book.json")])
      .then(([daily, book]) => {
        if (!daily || daily.length < 6) throw new Error("thin");
        const row = bookRowFor(book, SYM, plan);
        const d = heldPlanChart(SYM, plan, row);
        // The book row this link was matched to (null: none). render() draws
        // the live position over the link's numbers only when the two are the
        // same trade -- a closed trade's link keeps its own lines.
        d._heldRow = row;
        d.timeframes["1D"] = barsToVivekTF(daily);
        const d3 = bucketBars(daily, 3 * 86400);
        if (d3.length >= 6) d.timeframes["3D"] = barsToVivekTF(d3);
        const wk = resampleWeekly(daily);
        if (wk.length >= 6) d.timeframes["1W"] = barsToVivekTF(wk);
        if (d.price == null) d.price = daily[daily.length - 1].close;
        return intradayP.then((intraday) => {
          if (intraday && intraday.length >= 24) {
            const h4 = bucketBars(intraday, 4 * 3600);
            if (h4.length >= 6) d.timeframes["4H"] = barsToVivekTF(h4);
          }
          renderPartialHistory(); renderDataHonesty();
          // #62: the row names the venue the bot's marks came from; this route
          // draws Yahoo for every coin.
          d._venues = { scan: isCryptoMarket(assetType) && row ? row.data_source : "",
                        daily: DATA_META && DATA_META.source, hourly: intraday && intraday.venue };
          render(d);
        });
      })
      .catch(() => fail(`No chart data for ${String(SYM).toUpperCase()} yet, and live history is unavailable right now.`));
  }

  // ── CLAUDE'S OPEN POSITION, DRAWN ON EVERY ENTRY ROUTE (2026-12-22) ────────
  // A held name's chart drew the wrong plan (findings #41 / #87). Only a
  // journal link carries he=/hs=; the deck, the stalled strip, alerts, the
  // palette and every bare ?s=&m= link drew the SCAN's plan for the ticker,
  // and the scan re-plans a name the bot already holds. IPH opened on its
  // Daily retest plan with a stop drawn at 3.267 while the bot's stop sat at
  // 2.767 -- under a setup line that said "SL 2.77" in words. On the 22 Dec
  // book the scan still listed 39 of the 60 held names, and on 34 of them the
  // stop the chart opened on sat more than 2% from the book's.
  //
  // The position is now read off the book row itself (the row the banner
  // reads) and drawn by render() on every route: the bot's entry, its LIVE
  // stop and the targets it has not banked. Each line is named "BOT ..." (as
  // PhaseMap's are named "PM ...") and is solid where a plan's is dashed.
  // They are the default; the lens's own plan stays one tap away on the
  // setup line and is never drawn at the same time, so no chart shows two
  // ladders. ONE definition for every route (positionPlan / positionLines),
  // the journal's included once its link is found open in the book.
  function openBotPosition(book, sym, mkt) {
    if (!book) return null;
    const want = String(sym || "").toUpperCase();
    return (book.open || []).find((p) => p &&
      String(p.symbol || "").toUpperCase() === want &&
      (p.market || mkt) === mkt && p.status !== "closed") || null;
  }
  // The open row for THIS page's symbol (null: not held, or no book to read).
  // It rides the banner's request for the book, so asking costs nothing.
  // A book that did not load is not "not held": the lens's lines are up either
  // way, so the setup line says which it is, as the journal and the status
  // lamp do. Said HERE, by the read that draws the BOT lines, and re-said on
  // every render: a failed read is asked again (fetchJsonOnce), and a word
  // left over from the first try would contradict the lines the second drew.
  function botPositionHere() {
    return fetchJsonOnce("data/vivek_bot_book.json").then((book) => {
      const read = !!(book && Array.isArray(book.open));
      setLinePart("csl-book", "", read ? "" :
        `<span title="The bot's book file didn't load, so the lines on this chart may not be the bot's own. Reload to try again.">` +
        `\u26a0 Bot book didn't load: can't tell if ${esc(String(symbol).toUpperCase())} is held</span>`, true);
      return openBotPosition(book, symbol, market);
    });
  }
  // The view the reader tapped on THIS page load (null: none yet). Memory
  // only, never stored: a held name's chart always opens on the position, and
  // a re-entrant render() keeps a choice made since.
  let planViewPick = null;
  // The position chart `d` draws for the open row `row` (null: none). Every
  // route draws it, with one exception: a journal link is its own subject (it
  // may be a CLOSED trade's, or an earlier fill of a name held again), so the
  // live row replaces the link's numbers only when it IS that trade.
  function positionFor(d, row) {
    if (!row) return null;
    const linked = d._heldRow;
    if (d._heldPlan && !(linked && (linked === row || (linked.id != null && linked.id === row.id)))) return null;
    return positionPlan(row);
  }
  // The position's own numbers. `stop` is where the stop sits NOW; `taken` is
  // the stop the trade was filled with (entry -/+ the row's 1R, REFINE200
  // #108) and is what R is measured from, so a trailed stop never bends the
  // R ladder. A row with no usable entry or stop draws nothing.
  function positionPlan(pos) {
    const n = (v) => (typeof v === "number" && isFinite(v) ? v : null);
    if (!pos) return null;
    const entry = n(pos.entry), stop = n(pos.stop);
    if (entry == null || stop == null || !(entry > 0)) return null;
    const isLong = String(pos.direction || "long").toLowerCase() !== "short";
    const r1 = +pos.risk > 0 ? +pos.risk : null;
    const taken = r1 != null ? (isLong ? entry - r1 : entry + r1) : stop;
    const trailed = r1 != null && Math.abs(stop - taken) > 1e-9 * Math.max(1, Math.abs(taken));
    const hit = new Set((pos.exits || []).map((x) => String((x && x.reason) || "").toLowerCase()));
    const tps = ["tp1", "tp2", "tp3"]
      .map((k, i) => ({ key: k, name: k.toUpperCase(), i, price: n(pos[k]),
                        banked: hit.has(k) || pos[k + "_hit"] === true }))
      .filter((t) => t.price != null);
    const risk = Math.abs(entry - taken);
    const tgt = n(pos.tp2) ?? n(pos.tp1) ?? n(pos.tp3);
    const rr = risk > 0 && tgt != null ? Math.round((Math.abs(tgt - entry) / risk) * 100) / 100 : 0;
    return { dir: isLong ? "LONG" : "SHORT", entry, stop, taken, trailed, risk, rr, tps,
             tf: String(pos.timeframe || ""), trigger: String(pos.entry_type || ""),
             grade: String(pos.grade || ""), date: String(pos.entry_date || ""),
             scale: Array.isArray(pos.scale) ? pos.scale : null };
  }
  // The lines, in ladder order: the live stop, the entry, the targets LEFT. A
  // banked target is not drawn (the footer ticks it); a stop that has moved
  // is named a trail and takes the trail colour. `token` is a CHART_TOKENS
  // key, read through C() where the line is drawn.
  function positionLines(pp) {
    if (!pp) return [];
    const out = [
      { key: "stop", price: pp.stop, token: pp.trailed ? "trail" : "bearInk",
        title: pp.trailed ? "BOT TRAIL SL" : "BOT SL", weight: 2 },
      { key: "entry", price: pp.entry, token: "entry", title: "BOT ENTRY", weight: 1 },
    ];
    pp.tps.filter((t) => !t.banked).forEach((t) =>
      out.push({ key: t.key, price: t.price, token: "bullInk", title: "BOT " + t.name, weight: 1 }));
    return out;
  }
  // A line's tag: its distance from the position's entry and its R multiple
  // off the stop AS TAKEN. A narrow chart prints the bare name (UI100 #82).
  function positionLineTitle(L, pp, bare) {
    if (bare || L.key === "entry") return L.title;
    if (L.price === pp.entry) return L.title + " · at entry";
    const pct = (L.price - pp.entry) / pp.entry * 100;
    let t = `${L.title} ${pct >= 0 ? "+" : ""}${pct.toFixed(2)}%`;
    if (pp.risk > 0) t += ` · ${(Math.abs(L.price - pp.entry) / pp.risk).toFixed(1)}R`;
    return t;
  }
  // "2026-12-15" -> "15 Dec" (a book date is a market-local calendar day).
  function bookDay(iso) {
    return /^\d{4}-\d{2}-\d{2}$/.test(String(iso || ""))
      ? new Date(iso + "T00:00:00Z").toLocaleDateString("en-AU", { day: "numeric", month: "short", timeZone: "UTC" })
      : String(iso || "");
  }
  // The position in words. `lens` (optional, { name, what }) is the route's
  // own plan, one tap away on the setup line.
  function positionWriteup(d, pp, lens) {
    const f = (v) => fmt(v, d.currency_symbol || "");
    const how = [VK_TF_NAME[pp.tf] || pp.tf, pp.trigger].filter(Boolean).join(" ");
    const left = pp.tps.filter((t) => !t.banked), banked = pp.tps.filter((t) => t.banked);
    let s = `Claude's position (bot book): ${pp.dir}` + (pp.date ? ` taken ${bookDay(pp.date)}` : "") +
      ` at ${f(pp.entry)}` + (how ? ` as a ${how}` : "") + (pp.grade ? `, grade ${pp.grade} at entry` : "") + ". ";
    s += pp.trailed
      ? `The stop is now ${f(pp.stop)}, trailed from ${f(pp.taken)} as taken. `
      : `The stop is ${f(pp.stop)}, as taken (entry ${pp.dir === "SHORT" ? "+" : "−"} 1R). `;
    if (banked.length) s += `Banked: ${banked.map((t) => t.name).join(", ")}. `;
    s += left.length
      ? `Target${left.length > 1 ? "s" : ""} left: ${left.map((t) => `${t.name} ${f(t.price)}`).join(", ")}` +
        (pp.rr && left.some((t) => t.key === "tp2") ? `; ${pp.rr.toFixed(2)}R to TP2 from the fill. ` : ". ")
      : "Every target is banked; the trail manages what is left. ";
    return s + "The BOT lines are the position's own numbers from the book, not a live scan read." +
      (lens ? ` Tap "${lens.name}" above the chart for ${lens.what}.` : "");
  }
  // The footer strip for the position: the same nine cells as the VIVEK
  // strip, so a phone lays it out on the same 3-column grid.
  function renderPositionFooter(d, pp, lens) {
    const cur = d.currency_symbol || "";
    const metric = (label, val, cls) =>
      `<div class="cf-metric"><span class="cfm-label">${label}</span><span class="cfm-val ${cls || ""}">${val}</span></div>`;
    const sc = (pp.scale || [0.25, 0.50, 0.15]).map((x) => Math.round(x * 100));
    const el = $("#cf-metrics");
    el.classList.add("cf-metrics-vk");
    el.innerHTML = [
      metric("Bot position", pp.dir, pp.dir === "SHORT" ? "red" : "green"),
      metric("Taken", esc(bookDay(pp.date)) || "—"),
      metric("Entry", fmt(pp.entry, cur)),
      pp.trailed ? metric("Trail SL", fmt(pp.stop, cur), "amber") : metric("SL", fmt(pp.stop, cur), "red"),
      ...pp.tps.map((t) => metric(`${t.name} · ${sc[t.i]}%${t.banked ? " ✓" : ""}`, fmt(t.price, cur), "green")),
      metric("R:R → TP2", pp.rr.toFixed(2), pp.rr && pp.rr < 1.5 ? "red" : "green"),
      pp.trailed ? metric("SL as taken", fmt(pp.taken, cur), "red")
                 : metric("Setup", esc([pp.tf, pp.trigger].filter(Boolean).join(" ")) || "—"),
    ].join("");
    $("#cf-analysis").textContent = positionWriteup(d, pp, lens);
    // The LOW R:R chip is the scan plan's; the lens footer puts it back.
    const low = $("#cf-lowrr");
    if (low) low.innerHTML = "";
  }

  // A purple "ENTRY" marker, snapped to the bar the fill falls inside so it lines
  // up on whatever interval is showing (15m/30m/1h).
  function buildEntryMarker(epoch, intervalSec, dir) {
    if (!epoch || !intervalSec) return null;
    const t = Math.floor(epoch / intervalSec) * intervalSec;
    return { time: t, position: dir === "long" ? "belowBar" : "aboveBar",
      color: C("marker"), shape: dir === "long" ? "arrowUp" : "arrowDown", text: "ENTRY" };
  }

  // THE price formatter for every chart readout (audit F2): header, OHLC
  // readout, levels, legend, measure tool and the candle axis (via fmtDp).
  // `ref` picks the digits from another magnitude -- the measure tool prints a
  // move at its START price's precision. Below 0.001 the digits grow with the
  // magnitude (3 significant, 8..12 places), so a sub-cent coin never loses
  // its digits or prints as "0". One fixed locale, so a de-DE browser does
  // not turn 1,234.56 into 1.234,56 on this page alone.
  function fmt(v, cur, ref) {
    if (v == null || isNaN(v)) return "—";
    const a = Math.abs(ref != null && isFinite(ref) ? ref : v);
    const dp = a >= 100 ? 2 : a >= 1 ? 3 : a >= 0.1 ? 4 : a >= 0.01 ? 5 : a >= 0.001 ? 6
      : a > 0 ? Math.min(12, Math.max(8, Math.floor(-Math.log10(a)) + 3)) : 2;
    return (cur || "") + (+v).toLocaleString("en-AU", { minimumFractionDigits: dp, maximumFractionDigits: dp });
  }
  // The number of decimals fmt prints for a magnitude -- derived FROM fmt, so
  // the candle axis and the readouts cannot disagree.
  function fmtDp(a) {
    const s = fmt(Math.abs(+a || 0));
    const i = s.indexOf(".");
    return i < 0 ? 0 : s.length - i - 1;
  }

  // A signed percentage, rounded FIRST: anything that prints as 0.00 is
  // "0.00%" with no sign, never "-0.00%" (audit F3).
  function fmtSignedPct(x, dp) {
    const n = dp == null ? 2 : dp;
    if (x == null || !isFinite(x)) return "—";
    const r = +(+x).toFixed(n);              // -0.001 -> -0, which prints "0.00"
    return (r > 0 ? "+" : "") + r.toFixed(n) + "%";
  }

  // The OHLC readout's change for the bar at `time`: vs the PRIOR close, or,
  // on the first bar of the series (no prior close), vs its own open --
  // labelled as such. Binary search: the candles are time-ascending.
  // Returns { text, cls, title } or null when nothing honest can be said.
  function ohlcChange(cs, time, bar) {
    let lo = 0, hi = (cs || []).length - 1, at = -1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1, t = cs[mid].time;
      if (t === time) { at = mid; break; }
      if (t < time) lo = mid + 1; else hi = mid - 1;
    }
    const prev = at > 0 ? cs[at - 1].close : null;
    const vsOpen = !(prev != null && prev > 0);
    const base = vsOpen ? bar.open : prev;
    if (!(base > 0) || bar.close == null || !isFinite(bar.close)) return null;
    const pct = (bar.close - base) / base * 100;
    const txt = fmtSignedPct(pct);
    const r = +pct.toFixed(2);
    const cls = r > 0 ? "up" : r < 0 ? "down" : "flat";
    const arrow = r > 0 ? "▲ " : r < 0 ? "▼ " : "";
    return vsOpen
      ? { text: `${arrow}${txt} vs open`, cls,
          title: "First bar of this timeframe: no prior close, so the change is close vs this bar's open." }
      : { text: `${arrow}${txt}`, cls, title: "" };
  }

  // #77: drop the loading skeleton once anything real (a header, a paint, or an
  // error) is on screen. Idempotent — every render path calls header(), which
  // calls this; fail() calls it too.
  function hideSkeleton() {
    const sk = document.getElementById("chart-skeleton");
    if (sk) sk.remove();
  }

  // The words for a chart that could not draw. A refused venue (#115) is its
  // own state: the data exists, it just is not this coin's.
  function chartFailMsg(e, SYM) {
    const sym = String(SYM).toUpperCase();
    // Refused on Binance's own bars (cryptoSeriesIdentityOk): the browser DID
    // reach Binance, so the words below ("could not reach Binance") would be
    // false. Either cause is possible and the reader is told both.
    if (e && e.venueRefused && e.direct) {
      return `Price source unavailable for ${sym}. Binance's ${sym} pair (last ${fmt(e.got)}) has not traded near ` +
        `the price the scan read (${fmt(e.ref)}) in the last ${e.days} days: a different instrument, or a scan ` +
        "price that is out of date. Nothing is drawn rather than, possibly, another coin's candles.";
    }
    if (e && e.venueRefused) {
      return `Price source unavailable for ${sym}. ` +
        (e.venue === "binance"
          ? "The scan priced it on Binance and this browser could not reach Binance; the fallback feed's "
          : "The chart's feed for ") +
        `${sym} (last ${fmt(e.got)}) is a different instrument from the one the scan priced (${fmt(e.ref)}), ` +
        "so nothing is drawn rather than another coin's candles.";
    }
    return `No chart data for ${sym} yet, and live history is unavailable right now.`;
  }

  function fail(msg) {
    hideSkeleton();
    const offline = typeof navigator !== "undefined" && navigator.onLine === false;
    // Name the symbol in the tab: several failed chart tabs all read "Chart".
    try { if (symbol) document.title = `${String(symbol).toUpperCase()} — ${offline ? "offline" : "chart unavailable"} — Vivek 5.0`; } catch (_) {}
    const h = document.createElement("header");
    h.className = "chart-top";
    const bk = SRC_BACK_MAP[srcParam] || ["index.html", "← Dashboard"];
    h.innerHTML = `<a class="back-link" href="${esc(bk[0])}">${esc(bk[1])}</a>`;
    const d = document.createElement("div");
    d.className = "chart-error" + (offline ? " is-offline" : "");
    const tvSym = symbol ? encodeURIComponent(tvSymbolFor(symbol, null)) : "";
    // #78: an offline failure is a distinct, non-alarming state — say so plainly
    // rather than implying the chart is broken.
    const head = offline ? "You're offline" : "Chart unavailable";
    const body = offline
      ? "This chart isn't in the offline cache yet. Reconnect and it'll load."
      : esc(msg);
    d.innerHTML = `<h2>${head}</h2><p>${body}</p>` +
      `<p><button class="tv-btn" id="chart-retry" type="button">↻ Retry</button></p>` +
      (symbol && !offline ? `<p><a class="tv-link" href="https://www.tradingview.com/chart/?symbol=${tvSym}" target="_blank" rel="noopener">View ${esc(symbol.toUpperCase())} on TradingView →</a></p>` : "");
    document.body.replaceChildren(h, d);
    // A hiccuping live proxy shouldn't require a manual URL re-entry.
    const btn = document.getElementById("chart-retry");
    if (btn) btn.addEventListener("click", () => location.reload());
  }

  // Empty state (2026-08-20, Task 11). chart.html with no s= used to dead-end
  // on fail("No ticker specified.") — a Retry button that reloads into the
  // same dead end. A missing symbol is not an ERROR, it is an empty state:
  // give it a symbol search scoped to a market, fed by the SAME published
  // scan file the deck reads (symbols + names into a datalist). Degrades to a
  // plain input when the fetch fails — typing an exact ticker still
  // navigates. Options are built via DOM nodes, never innerHTML, so scan-fed
  // names cannot inject markup.
  function emptyState() {
    hideSkeleton();
    const h = document.createElement("header");
    h.className = "chart-top";
    const bk = SRC_BACK_MAP[srcParam] || ["index.html", "← Dashboard"];
    h.innerHTML = `<a class="back-link" href="${esc(bk[0])}">${esc(bk[1])}</a>`;
    const d = document.createElement("div");
    d.className = "chart-error chart-empty";
    d.innerHTML = `<h2>Pick a ticker</h2>
      <p>This page charts one symbol. Search one here, or open any row from the dashboard.</p>
      <form id="ce-form" autocomplete="off">
        <select id="ce-mkt" aria-label="Market">
          <option value="asx">ASX</option>
          <option value="nasdaq">NASDAQ</option>
          <option value="crypto">CRYPTO</option>
        </select>
        <input id="ce-sym" list="ce-list" placeholder="Symbol — e.g. BHP"
               aria-label="Ticker symbol" maxlength="15" spellcheck="false" />
        <datalist id="ce-list"></datalist>
        <button class="tv-btn" type="submit">Open chart →</button>
      </form>
      <p class="ce-hint" id="ce-hint"></p>`;
    document.body.replaceChildren(h, d);
    const mktSel = document.getElementById("ce-mkt");
    const inp = document.getElementById("ce-sym");
    const list = document.getElementById("ce-list");
    const hint = document.getElementById("ce-hint");
    mktSel.value = ["asx", "nasdaq", "crypto"].includes(market) ? market : "asx";
    // fillGen: only the newest market's answer fills the list (audit R12). A
    // market change while the first fill (NASDAQ ~554 KB) was in flight left
    // both markets' names in the datalist and the wrong count in the hint.
    let fillGen = 0;
    const fill = async () => {
      const gen = ++fillGen;
      const mkt = mktSel.value;
      list.replaceChildren();
      hint.textContent = "Loading names…";
      try {
        const j = await fetchJsonOnce(`data/${mkt}_vivek.json`);
        if (gen !== fillGen) return;               // the market changed meanwhile
        if (!j) { hint.textContent = `Couldn't load the ${mkt.toUpperCase()} list — type an exact ticker.`; return; }
        const rows = j.results || [];
        list.replaceChildren();
        for (const row of rows.slice(0, 400)) {
          const o = document.createElement("option");
          o.value = String(row.symbol || "").toUpperCase();
          if (row.name) o.label = String(row.name);
          list.append(o);
        }
        hint.textContent = rows.length
          ? `${rows.length} names on the latest ${mkt.toUpperCase()} scan — start typing to match.` : "";
      } catch (_) {
        if (gen === fillGen) hint.textContent = "";   // plain input still navigates
      }
    };
    mktSel.addEventListener("change", fill);
    fill();
    document.getElementById("ce-form").addEventListener("submit", (ev) => {
      ev.preventDefault();
      const s = inp.value.trim().toUpperCase();
      if (!/^[A-Z0-9.\-]{1,15}$/.test(s)) { inp.focus(); return; }
      // src=momentum selects the LENS, not just the back-link: dropping it here
      // sent a name picked from the Momentum page's empty chart to the 5.0 chart.
      const keep = srcParam === "momentum" ? "&src=momentum" : "";
      location.href = `chart.html?m=${encodeURIComponent(mktSel.value)}&s=${encodeURIComponent(s)}${keep}`;
    });
    inp.focus();
  }

  // #78: offline banner — reflects connectivity live. The chart still shows the
  // last loaded data (SW-cached); this just tells the user why live prices and
  // the "next setup" arrows may be quiet.
  function initOffline() {
    const banner = document.getElementById("offline-banner");
    if (!banner) return;
    const sync = () => { banner.hidden = navigator.onLine !== false; };
    window.addEventListener("online", sync);
    window.addEventListener("offline", sync);
    sync();
  }

  // #76: a CANONICAL shareable link — just the identity params (market, symbol,
  // lens context), dropping the transient filter/sort state (flt=…) that only
  // makes sense to the tab you came from. Copies to the clipboard.
  function canonicalURL() {
    const q = new URLSearchParams();
    q.set("m", market);
    if (symbol) q.set("s", symbol);
    if (mode === "spec") q.set("mode", "spec");
    const dir = params.get("dir"); if (dir) q.set("dir", dir);
    const src = params.get("src"); if (src) q.set("src", src);
    if (askedTF) q.set("tf", shownTF || askedTF);  // after src: a list knows its row by the link up to there
    return `${location.origin}${location.pathname}?${q.toString()}`;
  }
  function wireShare() {
    const btn = document.getElementById("cf-share");
    if (!btn || btn._wired) return;
    btn._wired = true;
    btn.addEventListener("click", async () => {
      const url = canonicalURL();
      const done = (ok) => {
        const old = btn.textContent;
        btn.textContent = ok ? "✓ Link copied" : "⤴ " + url;
        setTimeout(() => { btn.textContent = old; }, ok ? 1600 : 3500);
      };
      try {
        if (navigator.share && /Mobi|Android|iPhone|iPad/.test(navigator.userAgent)) {
          await navigator.share({ title: `${symbol} — Vivek 5.0`, url });
          return;
        }
        await navigator.clipboard.writeText(url); done(true);
      } catch (_) { done(false); }
    });
  }

  // #76: PNG export — lightweight-charts' takeScreenshot() gives the rendered
  // canvas; we download it as <SYM>_<tf>.png. Wired from render() so it has the
  // live chart handle.
  function wirePng(chart, d, getTF) {
    const btn = document.getElementById("cf-png");
    if (!btn || !chart || typeof chart.takeScreenshot !== "function") { if (btn) btn.hidden = true; return; }
    if (btn._wired) return;
    btn._wired = true;
    btn.addEventListener("click", () => {
      try {
        const cnv = chart.takeScreenshot();
        const name = `${(d.symbol || symbol).toUpperCase()}_${(getTF && getTF()) || ""}.png`.replace(/_\.png$/, ".png");
        const dl = (href) => { const a = document.createElement("a"); a.href = href; a.download = name; a.click(); };
        if (cnv.toBlob) cnv.toBlob((b) => { const u = URL.createObjectURL(b); dl(u); setTimeout(() => URL.revokeObjectURL(u), 4000); });
        else dl(cnv.toDataURL("image/png"));
      } catch (_) {}
    });
  }

  // HIGH CONVICTION (matches the dashboard, owner ruling 2026-09-20): an A/A+
  // row with an ARMED plan in one of the bot's entry cells, the table below
  // (hc4-3 took the 3D reclaim out). The BOT CELL chip counts them.
  // PARITY: the HC_CELLS literal is parsed out of this file by
  // tests/test_conviction.py and must equal scanner/conviction.py HC_CELLS.
  function convictionCells(d) {
    const HC_CELLS = { "1W": ["reclaim", "break"], "1D": ["break"] };
    if (!d || (d.grade !== "A+" && d.grade !== "A")) return [];
    const out = [];
    for (const tf of Object.keys(HC_CELLS)) {
      // Prefer the raw scan plan (always present in the JSON); fall back to the
      // built timeframe when it is a genuine (non-approx) one.
      const built = d.timeframes && d.timeframes[tf];
      const p = (d.plans && d.plans[tf]) || (built && !built.approx && built.levels) || null;
      if (p && p.armed && HC_CELLS[tf].includes(p.entry_trigger)) out.push(tf + " " + p.entry_trigger);
    }
    return out;
  }
  function isHighConviction(d) {
    return convictionCells(d).length > 0;
  }

  // REIT / ETF / LIC / managed fund / preferred line — the bot skips funds and
  // REITs by name; most CFD brokers (e.g. CMC) list none. ONE rule for the
  // site: PM.isFundReit (phasemap-shared.js, loaded on chart.html before this
  // file). The scanner's published `is_product` wins in EITHER direction, and
  // only a record without it (PhaseMap, a held position, an old payload) falls
  // back to WORD-BOUNDARY keywords. This page used to keep its own substring
  // copy that never read the flag: TRMK (Trustmark, a bank, is_product false)
  // wore "⚠ FUND / REIT" off the "TRUST" inside its name, while five A+
  // preferred/LIC lines (STRK, HBANP, UMBFO, PAX, NGI) wore nothing
  // (REFINE200 #107). Every fallback copies `is_product` from its row onto `d`.
  function isFundReit(d) {
    if (!d) return false;
    const rec = { name: d.name || "", ticker: d.symbol || "", sector: d.sector || "",
                  is_product: d.is_product };
    const pm = typeof window !== "undefined" ? window.PM : null;
    if (pm && typeof pm.isFundReit === "function") return !!pm.isFundReit(rec);
    // The shared helpers failed to load: trust the scanner's verdict alone
    // rather than guessing from a name.
    return d.is_product === true;
  }

  // DATA HONESTY chip (2026-08-15): label what this series cannot support
  // instead of drawing it with full confidence. Thin ASX names arrive with up
  // to HALF their sessions as flat no-trade padding (measured the day this
  // shipped: RML 49% of its "5y" window), and Yahoo silently degrades deep
  // ranges to coarser bars (max/1d observed returning monthly candles).
  // Structure TA over either is fiction; one chip says so at the moment of
  // reading. Severity order: degraded interval beats thin tape beats raw
  // basis — one message, the worst one, never a chip pile-up.
  const THIN_TAPE_MIN_SHARE = 0.10;   // >=10% flat sessions ⇒ the tape is unreliable
  // `suppress` is a PARAMETER, not a read of the module-scope `isMomentum`,
  // and that is deliberate: staleview.test.js slices this function out and
  // executes it in its own sandbox, where a free variable is a ReferenceError.
  // A shipped function that only runs inside this file's closure is a function
  // its own test cannot drive.
  function renderDataHonesty(suppress) {
    // Off on a momentum chart. The chip is a 5.0 surface whose whole job is to
    // caveat the tape a 5.0 PLAN was measured on; this mode already tells the
    // reader what it is in one caption, and a second amber warning beside it
    // is the "5.0 with things glued on" look the owner objected to.
    if (suppress) { const w = $("#ct-datawarn"); if (w) w.hidden = true; return; }
    const el = $("#ct-datawarn");
    if (!el || !DATA_META) return;
    const m = DATA_META;
    if (m.degraded) {
      el.textContent = "⚠ COARSE BARS";
      el.title = "The data source returned coarser candles than requested at this depth — each bar " +
        "spans more time than the timeframe label claims, so SMA/structure readings are not comparable. " +
        "Use a shorter range.";
      el.hidden = false;
      return;
    }
    const share = m.bars ? m.flat / m.bars : 0;
    if (share >= THIN_TAPE_MIN_SHARE) {
      el.textContent = `⚠ THIN TAPE ${Math.round(share * 100)}%`;
      el.title = `${m.flat} of ${m.bars} sessions in this window printed no trade (flat, padded bars). ` +
        "Bases, SMAs and reactions on a tape this thin are unreliable — treat structure TA here " +
        "with suspicion and check the order book before believing a level.";
      el.hidden = false;
      return;
    }
    if (m.basis === "raw") {
      el.textContent = "RAW BASIS";
      el.title = "Adjusted history was unavailable for this series, so bars are raw while scan levels are " +
        "dividend/split-adjusted — levels can sit visibly off these bars.";
      el.hidden = false;
    }
  }

  // PARTIAL HISTORY: /api/price stitches deep daily history from date
  // windows, and when one still fails after its retry the reply carries
  // `partial: true` + `missing_windows` (served no-store, so the next load
  // asks again). The bars that DID arrive are drawn as normal -- this is a
  // fact about the series, not an error -- and one small muted note in the
  // header says the left edge is shorter than usual. Separate from the
  // DATA HONESTY chip, whose one slot belongs to the worst caveat.
  function renderPartialHistory() {
    const el = $("#ct-partial");
    if (!el) return;
    const m = DATA_META;
    if (!m || !m.partial) { el.hidden = true; return; }
    const n = m.missing_windows | 0;
    el.textContent = "partial history";
    el.title = `${n > 0 ? `${n} older history window${n === 1 ? "" : "s"}` : "Part of the older history"} ` +
      "could not be fetched just now, so the chart starts later than usual. Everything drawn is real; " +
      "long averages (the weekly 200 SMA) may have fewer bars behind them. Reload later for the full depth.";
    el.hidden = false;
  }

  // The venue note's one element (venueNoteText, top of file): made here, not
  // in chart.html, and only when there is something to say. `scanVenue` is the
  // row's data_source ("" off a crypto chart), `chartSource` whose series was
  // drawn. Muted like "partial history": a fact about the bars, not a warning.
  function renderVenueNote(scanVenue, chartSource) {
    let el = $("#ct-venue");
    const text = venueNoteText(scanVenue, chartSource);
    if (!text) { if (el) el.hidden = true; return; }
    if (!el) {
      const extra = $("#ct-extra");
      if (!extra) return;
      el = document.createElement("span");
      el.id = "ct-venue";
      el.className = "ct-delayed ct-venue";
      extra.appendChild(el);
    }
    const nm = (v) => VENUE_LABEL[venueFamily(v)] || venueFamily(v);
    el.textContent = text;
    el.title = `The scan read ${nm(scanVenue)} for this coin; the candles and moving averages drawn here are ` +
      `${nm(chartSource)}'s series. Close, but not the same prints, so the scan's levels can sit slightly off ` +
      "these bars. This chart can draw Binance (straight from the browser) or Yahoo, nothing else.";
    el.hidden = false;
  }
  // The note for the timeframe on screen: 4H is bucketed from the hourly pull,
  // the rest from the daily one, and the two can be different venues (an
  // Ignition coin with saved PhaseMap candles: Yahoo's days, Binance's hours).
  function renderTfVenue(d, key) {
    const v = d._venues || {};
    renderVenueNote(v.scan, key === "4H" ? v.hourly : v.daily);
  }

  // BARS AS OF (finding #61, 2026-12-22). A chart left open keeps ticking its
  // header price (startStockLive, every 20s) while the candles, the volume
  // strip and the SMA end-points stay exactly as they were loaded: nothing
  // updates them, and nothing said how old they were. One small stamp beside
  // the price says when the bars were read, in Melbourne time: "bars as of
  // 14:32", with the day once that is no longer this Melbourne day ("bars as
  // of Mon 21 Dec 14:32") -- the tab left open overnight is the case this is
  // for. No refetch on tab focus: it would mean a second render(), which
  // resets the timeframe, the zoom and any replay or drawing in progress.
  // Pure: `at` and `now` are epoch ms, so no test reads the clock.
  const MELB_TZ = "Australia/Melbourne";
  function barsAsOfText(at, now) {
    if (!(at > 0)) return null;
    const parts = (ms, opts) => {
      const o = {};
      new Intl.DateTimeFormat("en-AU", Object.assign({ timeZone: MELB_TZ }, opts))
        .formatToParts(new Date(ms)).forEach((p) => { o[p.type] = p.value; });
      return o;
    };
    const t = parts(at, { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZoneName: "short" });
    const hm = `${t.hour}:${t.minute}`;
    const day = (ms) => { const p = parts(ms, { year: "numeric", month: "2-digit", day: "2-digit" }); return `${p.year}-${p.month}-${p.day}`; };
    const d = parts(at, { weekday: "short", day: "numeric", month: "short" });
    const dayTxt = `${d.weekday} ${d.day} ${d.month}`;
    const same = now > 0 && day(at) === day(now);
    return {
      text: same ? `bars as of ${hm}` : `bars as of ${dayTxt} ${hm}`,
      title: `Candles, volume and moving averages were loaded ${dayTxt} at ${hm} ${t.timeZoneName || "Melbourne time"} ` +
        "(Melbourne) and stay as loaded while this page is open. Only the header price keeps refreshing. " +
        "Reload the page for fresh bars.",
    };
  }
  // `show` false = this chart's candles ARE live (the 15M / 30M / 1H crypto
  // stream) or were not read by a captured pull: no stamp.
  function renderBarsAsOf(show, now) {
    let el = $("#ct-barsat");
    const t = show ? barsAsOfText(DATA_META && DATA_META.at, now == null ? Date.now() : now) : null;
    if (!t) { if (el) el.hidden = true; return; }
    if (!el) {
      const extra = $("#ct-extra");
      if (!extra) return;
      el = document.createElement("span");
      el.id = "ct-barsat";
      el.className = "ct-delayed ct-barsat";
      // Beside "~15m delayed" in the ⋯ group a phone opens; a PC pulls it up
      // beside the price (chart.css `order`: the header is one flex row there).
      const delayed = $("#ct-delayed");
      if (delayed && delayed.parentNode === extra) delayed.after(el); else extra.appendChild(el);
    }
    if (el.textContent !== t.text) el.textContent = t.text;
    if (el.title !== t.title) el.title = t.title;
    el.hidden = false;
  }

  // Dividend honesty: scan levels come from a dividend-ADJUSTED series, so a
  // recent ex-div means every level differs from the raw prices your broker
  // shows. Best-effort, stocks only (the proxy edge-caches this request).
  // The ex-date is named on the EXCHANGE's calendar, as the broker shows it:
  // Yahoo stamps it at the session open, which under AEDT is the NEXT day in
  // Melbourne for every NASDAQ name.
  function checkRecentDividend(d) {
    const el = $("#ct-divadj");
    if (!el || d.asset_type === "crypto" || !d.symbol) return;
    const yf = yfTickerFor(String(d.symbol).toUpperCase(), d.asset_type);
    // The chart's own daily pull already answered for this ticker: no request.
    const known = DATA_META && DATA_META.yf === yf && DATA_META.recent_div !== undefined;
    (known ? Promise.resolve({ recent_div: DATA_META.recent_div })
           : fetch(`/api/price?symbol=${encodeURIComponent(yf)}&range=1mo&interval=1d`)
               .then((r) => (r.ok ? r.json() : null)))
      .then((j) => {
        const div = j && j.recent_div;
        if (!div || !div.date) return;
        const sess = tickerSession(yf);
        const day = sess ? exchangeDay(div.date, sess.tz)
                         : new Date(div.date * 1000).toISOString().slice(0, 10);
        const when = new Date(day + "T00:00:00Z").toLocaleDateString("en-AU",
          { day: "numeric", month: "short", timeZone: "UTC" });
        el.textContent = `Ⓓ DIV-ADJ ${when}`;
        el.title = `Went ex-dividend ${when} (${div.amount ? "$" + div.amount : "amount n/a"}). ` +
          `Chart prices and levels are dividend-adjusted — your broker's raw prices ` +
          `(e.g. CMC) will sit slightly higher than these levels.`;
        el.hidden = false;
      })
      .catch(() => {});
  }


  // THE SECTOR'S WORD (owner, 1 Jan 2027: "We need each ticker to state which
  // SECTOR it belongs to"): js/sector-label.js's word for this market and
  // ticker. `d.sector` stays the exchange's own group, because the FUND / REIT
  // chip reads it (isFundReit); it is never printed.
  function paintSector(d, asked) {
    const el = $("#ct-sector"), also = $("#ct-also");
    const api = typeof window !== "undefined" ? window.VivekSector : null;
    if (!el || !api) return;                 // fail() and emptyState() replace the page
    const w = api.of(market, d.symbol);
    el.textContent = w ? w.word : "";
    el.title = w ? w.title : "";
    el.hidden = !w;
    if (also) { also.textContent = w ? w.title : ""; also.hidden = !(w && w.title); }   // a phone has no hover: behind ⋯
    // Once more when the file is in: until then it is the copy kept on the device, or nothing.
    if (!asked) api.load().then((moved) => { if (moved || !w) paintSector(d, true); });
  }

  function header(d) {
    const cur = d.currency_symbol || "";
    hideSkeleton();
    $("#ct-sym").textContent = d.symbol;
    document.title = `${d.symbol} — Vivek 5.0`;
    const mk = $("#ct-market");
    if (mk) {
      const lbl = MARKET_LABEL[market] || market.toUpperCase();
      mk.textContent = lbl; mk.dataset.mk = chartMarket; mk.hidden = false;
    }
    paintSector(d);
    const fw = $("#ct-fundwarn");
    if (fw) fw.hidden = !isFundReit(d);
    checkRecentDividend(d);
    $("#ct-price").textContent = fmt(d.price, cur);
    // A name only PhaseMap lists: the grade and side are its reading, not the
    // scanner's, and wear search's "PM" (22 Dec 2026: a held long opened under
    // "WATCH SHORT"). Over the grade, not beside it: a phone's one line has no
    // room left for it, and the ticker is what gives.
    const pm = d._pm && d.dir;
    const g = $("#ct-grade"); g.style.color = GRADE_VAR[d.grade] || "var(--grade-c)";
    g.innerHTML = (pm ? `<span style="display:block;margin-bottom:1px;font-size:10px;color:var(--teal)">PM</span>` : "") + esc(d.grade);
    g.title = pm ? "PhaseMap's reading of this name, not the scanner's" : "";
    const dirEl = $("#ct-dir");
    if (d.dir) {
      const isShort = d.dir.toUpperCase() === "SHORT";
      // UI100 #79 (2026-10-20): the word on a PC, the arrow alone on a phone
      // (chart.css), where the header is one line.
      dirEl.innerHTML = `<span class="ct-dir-g" aria-hidden="true">${isShort ? "▼" : "▲"}</span>` +
        `<span class="ct-dir-w">${esc(d.dir)}</span>`;
      dirEl.title = d.dir + (pm ? " on PhaseMap, not the scanner" : "");
      dirEl.classList.toggle("short", isShort);
      dirEl.classList.toggle("long", !isShort);   // explicit colour both ways (LONG green / SHORT red)
    }
    // plain-fallback charts (no setup anywhere) have no direction — hide the chip
    dirEl.hidden = !d.dir;
    const hc = $("#ct-hiconv");
    if (hc) {
      const cells = convictionCells(d);
      hc.hidden = !cells.length;
      if (cells.length) {
        // PR-6 (owner, 2026-11-02): a plain tag, no longer a gold badge -- see
        // app.js hiconvBadge for the read that demoted it.
        hc.textContent = `BOT CELL${cells.length > 1 ? ` ×${cells.length}` : ""}`;
        hc.title = `Bot cell: ${cells.join(" + ")} — armed A/A+ in one of the bot's three entry cells`;
      }
    }
    $("#ct-chips").innerHTML = (d.chips || [])
      .map((c) => `<span class="chip${String(c).startsWith("WEEKLY") ? " weekly" : ""}">${esc(c)}</span>`).join("");
  }

  // THE WRITE-UP BELONGS TO THE PLAN ON SCREEN (2026-12-22, findings #41/#87).
  // `d.analysis` is the engine's paragraph for the row's HEADLINE plan: the
  // timeframe the trigger armed on (`headline_tf`, scan.py), which on half
  // the deck is not Daily -- and the chart opens on Daily. The paragraph was
  // printed under every timeframe and closed with "Entry is the RETEST
  // trigger price on the Daily timeframe", so IPH read "enter A$3.650, stop
  // A$2.776" (its 3-Day plan) as the Daily plan, whose lines sat at 3.551 /
  // 3.267 directly above it.
  //
  // On the headline plan's own timeframe the engine's paragraph stands as it
  // was. On any other, the paragraph is built from the numbers of the plan
  // that is DRAWN, and the engine's follows under its own name ("The scan's
  // headline plan is the 3-Day one, not these lines: ..."). A row with no
  // `headline_tf` (an older payload) reads exactly as before. `isRef`: this
  // timeframe borrows the Daily plan, so the Daily plan is the one drawn.
  const VK_TF_NAME = { "1W": "Weekly", "3D": "3-Day", "1D": "Daily", "4H": "4H" };
  function vivekWriteup(d, lv, tfKey, isRef) {
    const tfName = VK_TF_NAME[tfKey] || "Daily";
    const planTf = isRef ? "1D" : (VK_TF_NAME[tfKey] ? tfKey : "1D");
    const planName = VK_TF_NAME[planTf];
    const trig = lv.entry_trigger ? lv.entry_trigger.toUpperCase() : null;
    const refTxt = isRef
      ? `${tfName} view: its candles/SMAs are real ${tfName}, but the trade levels shown are the Daily plan (no separate ${tfKey} plan). `
      : "";
    const hl = d.headline_tf || null;
    if (!hl || hl === planTf) {
      // The level by its own name (smaLevelName): on a short history the
      // price is near an 86-bar average, not near a 200 SMA.
      const lvName = smaProxyWin(lv) ? `${smaLevelName(lv)} proxy level` : "200 SMA";
      const trigTxt = lv.armed
        ? `Entry is the ${trig ? trig + " " : ""}trigger price on the ${planName} timeframe — a fired setup. `
        : `WATCHING: price is near the ${lvName} but no trigger has fired yet; entry shown is indicative. `;
      return (d.analysis ? d.analysis + "  " : "") + refTxt + trigTxt;
    }
    const f = (v) => fmt(v, d.currency_symbol || "");
    const rr = +lv.rr || 0;
    const own = `${planName} plan, the lines on this chart: ` +
      (lv.armed ? `${trig ? trig + " trigger" : "trigger"} fired`
                : "WATCHING, no trigger has fired yet and the entry is indicative") +
      ` — entry ${f(lv.entry)}, stop ${f(lv.stop)}, targets TP1 ${f(lv.tp1)} / TP2 ${f(lv.tp2)} / TP3 ${f(lv.tp3)}` +
      (rr ? `, ${rr.toFixed(2)}R to TP2` : "") + ". ";
    // Only the ENGINE's paragraph quotes another plan's numbers; the stock
    // sentence a row without one gets (vivekFallback) names no plan.
    const other = !d.analysis ? ""
      : d.analysis_scan === false ? d.analysis
      : `The scan's headline plan is the ${VK_TF_NAME[hl] || hl} one, not these lines: ${d.analysis}`;
    return own + refTxt + other;
  }

  // VIVEK footer — the 5.0 metric set for a GIVEN set of levels (so it can be
  // re-rendered when the user switches timeframe). `tfKey` labels the 200 SMA.
  function renderVivekFooter(d, lv, tfKey) {
    const cur = d.currency_symbol || "";
    const metric = (label, val, cls) =>
      `<div class="cf-metric"><span class="cfm-label">${label}</span><span class="cfm-val ${cls || ""}">${val}</span></div>`;
    const sc = (d.scale || [0.25, 0.50, 0.15]).map((x) => Math.round(x * 100));
    // A "reference" TF borrows the Daily plan (no plan of its own) — 4H or 3D
    // only on a row whose scan carries no real 4H / 3-Day plan. Flagged via
    // the TF block's `approx`, set when the chart built it.
    const isRef = !!((d.timeframes && d.timeframes[tfKey]) || {}).approx;
    // Named for what the level is: "SMA 86 (W, proxy)" on a short history.
    const tfTxt = `${smaLevelName(lv)} (${smaTfCode(tfKey, isRef)}${smaProxyWin(lv) ? ", proxy" : ""})`;
    const rr = lv.rr || 0;
    // Trigger state — ARMED (a trigger fired) vs WATCHING (near the level only).
    const trig = lv.entry_trigger ? lv.entry_trigger.toUpperCase() : null;
    const setupVal = lv.armed ? `ARMED · ${trig || "trigger"}` : "WATCHING";
    // UI100 review (2026-10-20): this nine-cell strip is the one a phone lays
    // out as a 3-column grid (chart.css .cf-metrics-vk); every other footer
    // drops the class and wraps.
    $("#cf-metrics").classList.add("cf-metrics-vk");
    $("#cf-metrics").innerHTML = [
      metric("Setup", setupVal, lv.armed ? "green" : "amber"),
      metric(tfTxt, fmt(lv.level, cur), "amber"),
      metric("Entry", fmt(lv.entry, cur)),
      metric("SL", fmt(lv.stop, cur), "red"),
      metric(`TP1 · ${sc[0]}%`, fmt(lv.tp1, cur), "green"),
      metric(`TP2 · ${sc[1]}%`, fmt(lv.tp2, cur), "green"),
      metric(`TP3 · ${sc[2]}%`, fmt(lv.tp3, cur), "green"),
      metric("R:R → TP2", rr.toFixed(2), rr && rr < 1.5 ? "red" : "green"),
      metric("Grade", `${d.grade} · ${d.score}/${d.score_max}`),
    ].join("");
    // The paragraph is the plan on screen's, never another timeframe's read
    // as this one (vivekWriteup).
    $("#cf-analysis").textContent = vivekWriteup(d, lv, tfKey, isRef);
    if (d.low_rr) $("#cf-lowrr").innerHTML = `<span class="chip warn">LOW R:R (${d.rr_text})</span>`;
    // The TradingView cross-check note under the footer is per timeframe now
    // (renderTfNotes, written on every timeframe paint).
  }

  // THE NOTES UNDER THE FOOTER, PER TIMEFRAME (2026-12-22, findings #55/#60).
  // One fixed line used to sit here on every timeframe: "Levels use
  // dividend-adjusted prices. On TradingView, enable Adjust data for
  // dividends + set SMA to 43 for best alignment." It promised a match the
  // reader cannot get on two of the four timeframes, and "set SMA to 43"
  // named the purple trend line, not the level. What is true, per timeframe:
  //   Daily, Weekly  the engine and this chart read dividend-adjusted closes,
  //                  so TradingView's SMA 200 matches once its own dividend
  //                  adjustment is on;
  //   3-Day          the engine's 3-Day bars are calendar 72-hour bins from
  //                  the epoch (vivek._resample_3day_ohlc; bucketBars here),
  //                  weekends included, so its SMA 200 is not the one a
  //                  session-counted 3D chart draws (measured on the 12
  //                  fixtures: a median 6.4% apart);
  //   4H             UTC 4-hour bins, display only -- no entry cell is a 4H
  //                  plan -- where a session-cut 4H chart opens its bars with
  //                  the exchange (reviews/2026-09-23-tf-align.md);
  //   a timeframe with no plan of its own (`approx`) shows the DAILY plan's
  //                  level, so Daily is the chart to compare it on.
  // Crypto trades every day in UTC and pays no dividend: nothing to turn on.
  // What differs there is the exchange and, on Weekly, the week: these run
  // Saturday to Friday (W-FRI, resampleWeekly), TradingView's Monday to Sunday.
  // The words say "this chart's" average, not "this level": in the position
  // view the scan's level line is not drawn, and the average still is.
  // A SHORT-HISTORY level (smaProxyWin) gets its own line first: how many bars
  // the scan had, and that the dashed line is their average. Pure: the lines
  // for one timeframe block ({ levels, approx, lines }, as applyTF paints
  // it), nothing read from the page. `raw`: the feed had no adjusted history,
  // so the daily candles are raw prices (the header's RAW BASIS chip) and
  // "these prices are dividend-adjusted" would contradict it.
  const TV_ADJ = "\u201cAdjust data for dividends\u201d";
  function tfNoteLines(tfKey, tf, isCrypto, raw) {
    const lv = (tf && tf.levels) || null;
    const isRef = !!(tf && tf.approx);
    const name = VK_TF_NAME[tfKey] || "Daily";
    const out = [];
    const w = smaProxyWin(lv);
    if (w) {
      // A borrowed plan is the Daily one: its bar count is in Daily bars.
      const planName = isRef ? VK_TF_NAME["1D"] : name;
      const drawn = ((tf && tf.lines) || []).some((l) => l.proxy);
      // "What it calls the ... 200 SMA": the scan's own paragraph and chips
      // still use that name for the level (scan.py's words, printed above).
      out.push(`Short history: the scan had ${w} ${planName} bars for this name, not the 200 a 200 SMA needs. ` +
        `What it calls the ${planName} 200 SMA is the average of those ${w} (SMA ${w}), a proxy.` +
        (drawn && !raw ? " The dashed amber line is that average." : ""));
    }
    // Which average to put beside this chart's over there.
    const which = w ? `an SMA of length ${w}` : "its SMA 200";
    let tv;
    if (isRef) {
      tv = "this timeframe has no plan of its own and borrows the Daily plan's level. Compare that on " +
        "TradingView's Daily chart" + (isCrypto ? "." : `, with ${TV_ADJ} on.`);
    } else if (tfKey === "3D") {
      tv = isCrypto
        ? "these 3-Day bars are 3 UTC days each on a fixed grid. TradingView's 3D bars can start on other days, " +
          `so ${which} there can differ from this chart's.`
        : "its 3D chart will not match this one. These bars are 3 calendar days each on a fixed grid, " +
          "weekends included, so many hold only one or two sessions. TradingView builds 3D bars from " +
          `trading sessions, so ${which} there sits elsewhere.`;
    } else if (tfKey === "4H") {
      tv = isCrypto
        ? "these are UTC 4-hour bars, display only (the bot takes no 4H plan). Prices differ slightly from one " +
          `exchange to the next, so ${which} there should sit close to this chart's, not always on it.`
        : "its 4H chart will not match this one. These are 4-hour bars cut on the UTC clock, display only " +
          "(the bot takes no 4H plan); TradingView cuts its 4H bars from the exchange's session.";
    } else if (isCrypto && tfKey === "1W") {
      tv = "these weekly bars run Saturday to Friday (UTC) and TradingView's run Monday to Sunday, " +
        `so ${which} there should sit close to this chart's, not on it.`;
    } else if (isCrypto) {
      tv = "no dividend adjustment applies to crypto. Prices differ slightly from one exchange to the next, " +
        `so ${which} there should sit close to this chart's, not always on it.`;
    } else if (raw) {
      tv = `adjusted history was unavailable, so these candles are raw prices. Leave ${TV_ADJ} off there and ` +
        (w ? `set the SMA length to ${w} to compare.` : "its SMA 200 should match this chart's.") +
        " The scan's levels are dividend-adjusted and can sit off these bars.";
    } else if (w) {
      tv = `these prices are dividend-adjusted, and it draws no SMA 200 on ${w} bars. Turn on ${TV_ADJ} there ` +
        `and set the SMA length to ${w} to compare.`;
    } else {
      tv = `these prices are dividend-adjusted. Turn on ${TV_ADJ} there and its SMA 200 should match this chart's.`;
    }
    out.push(`TradingView check (${name}): ${tv}`);
    return out;
  }
  function renderTfNotes(d, tfKey, tf) {
    const note = $("#cf-tvnote");
    if (!note) return;
    const lines = tfNoteLines(tfKey, tf, isCryptoMarket(d.asset_type), !!(DATA_META && DATA_META.basis === "raw"));
    note.textContent = lines.join("\n");      // one per line (chart.css: pre-line)
    note.hidden = !lines.length;
  }

  // The Auto box as a metric strip: direction, the five levels, the fixed
  // 3.00 R:R, the timeframe, and how old the signal is. `age` is the honest half -- the box is
  // drawn from a cross that may be 50 bars back, and a reader who cannot see
  // that will read a stale plan as a live one.
  // `plan` (optional): the box as of a REPLAY scrub point; null = none then.
  function renderMomentumFooter(d, tfKey, plan) {
    const cur = d.currency_symbol || "";
    const metric = (label, val, cls) =>
      `<div class="cf-metric"><span class="cfm-label">${label}</span>` +
      `<span class="cfm-val ${cls || ""}">${val}</span></div>`;
    const tf = (d.timeframes || {})[tfKey] || {};
    const pl = plan !== undefined ? plan : tf.plan;
    const el = $("#cf-metrics");
    if (!el) return;
    el.classList.remove("cf-metrics-vk");   // UI100 review: the grid is VIVEK's
    if (!pl) {
      el.innerHTML = metric("Plan", "—", "amber") +
        metric("", `No Auto box on this TF — no scored cross in ${TV_PLAN.autoMaxAge} bars.`, "") +
        metric("TF", tfKey, "");
      const an = $("#cf-analysis");
      if (an) an.textContent = d.analysis || "";
      return;
    }
    const isLong = pl.dir === 1;
    // PLAN · SHORT|LONG · ENTRY · SL · TP1-3 · R:R · TF, in that order. No
    // SCORE x/8 and no "TRAIL after entry" -- both are 5.0 fields this lens
    // does not publish, and printing them blank is what made the strip read
    // as a broken 5.0 footer rather than a different system's.
    el.innerHTML = [
      metric("Plan", isLong ? "LONG" : "SHORT", isLong ? "green" : "red"),
      metric("Entry", fmt(pl.entry, cur)),
      metric("SL", fmt(pl.stop, cur), "red"),
      metric("TP1", fmt(pl.tp1, cur), "green"),
      metric("TP2", fmt(pl.tp2, cur), "green"),
      metric("TP3", fmt(pl.tp3, cur), "green"),
      metric("R:R", "3.00", "green"),
      metric("TF", tfKey, ""),
      metric("Signal", `${pl.age}b ago · score ${pl.score}` +
        (pl.capped ? ` · stop cut to ${TV_PLAN.maxStopPct}%` : ""), ""),
    ].join("");
    const an = $("#cf-analysis");
    if (an) an.textContent = d.analysis || "";
  }

  function footer(d) {
    const cur = d.currency_symbol || "";
    const metric = (label, val, cls) =>
      `<div class="cf-metric"><span class="cfm-label">${label}</span><span class="cfm-val ${cls || ""}">${val}</span></div>`;
    // ONE TradingView link for every mode, set before any branch returns
    // (REFINE200 #109). The Momentum branch returned without setting it -- a
    // dead <a> on the one lens checked against TradingView -- and the generic
    // branch linked `d.tv_symbol || d.symbol`, where no payload carries
    // tv_symbol, so a PhaseMap-only BHP opened the NYSE ADR, not ASX:BHP.
    const tv = $("#cf-tv");
    if (tv) tv.href = `https://www.tradingview.com/chart/?symbol=${encodeURIComponent(tvSymbolFor(d.symbol, d.asset_type))}`;

    // VIVEK: the row's HEADLINE plan now, under the timeframe it belongs to
    // (it was labelled Daily whatever it was); applyTF re-renders per
    // timeframe before the page paints.
    if (d._vivek) {
      renderVivekFooter(d, d, d.headline_tf || d.default_tf || "1D");
      return;
    }
    // MOMENTUM: the Auto box, not the 5.0 strip. The generic footer below
    // prints SCORE 0/0 and RISK — because this lens publishes neither, and a
    // row of blanks reads as a broken page rather than as a different system.
    if (d._momentum) {
      renderMomentumFooter(d, d.default_tf || "1D");
      return;
    }

    // Only the fields this chart HAS (REFINE200 #108): a held position or a
    // PhaseMap plan carries no 5.0 score and no risk %, and "Score 0/0 ·
    // Risk —" read as a broken page rather than as fields that do not apply.
    $("#cf-metrics").classList.remove("cf-metrics-vk");   // UI100 review: the grid is VIVEK's
    $("#cf-metrics").innerHTML = [
      metric("Entry", fmt(d.entry, cur)),
      metric(d.stop_label || "Stop", fmt(d.stop, cur), "red"),
      d._heldPlan
        ? metric("Trail SL", d.trail_stop != null ? fmt(d.trail_stop, cur) : "not moved", "amber")
        : metric("Trail", "after entry", "amber"),
      metric("Target", fmt(d.target, cur), "green"),
      d.score_max ? metric("Score", `${d.score}/${d.score_max}`) : "",
      d.risk_pct != null ? metric("Risk", `${d.risk_pct}%`, "red") : "",
      metric("R:R", (d.rr || 0).toFixed(2), d.low_rr ? "red" : "green"),
    ].join("");
    $("#cf-analysis").textContent = d.analysis || "";
    if (d.low_rr) $("#cf-lowrr").innerHTML = `<span class="chip warn">LOW R:R (${d.rr_text})</span>`;
  }

  // Real-money position sizer: your account + risk% against THIS setup's
  // entry/stop → exact share count for the broker order. Persisted locally.
  //
  // TOP100 #39 (REFINEMENTS #1, verified still live). This used to read
  // `d.entry` / `d.stop` — the DEFAULT timeframe's plan — inside a closure that
  // nothing re-invoked, so switching W→D redrew every level line, relabelled
  // the whole R ladder, rewrote the footer, and left the share count sitting
  // there computed off the weekly stop. The failure is silent and it is
  // one-directional: a weekly stop is the widest in the ladder, so the stale
  // number is always TOO SMALL against a daily plan — a size that looks
  // conservative, reads as deliberate, and belongs to a trade you are no longer
  // looking at. Nothing on screen said which timeframe it meant, so there was
  // no way to catch it by eye either.
  //
  // The fix is `_activeLevels`, plus a recompute hook applyVivekLevels calls
  // after it swaps the plan.
  // DELIBERATELY not a re-invocation of wireSizeCalc: that rebuilds host
  // innerHTML, which would blow away focus and caret position mid-keystroke on
  // every switch. Only the output line is recomputed.
  // The A$ account in a chart's currency (audit S5 ruling, 2026-12-02):
  // { amount, ccy, caption }. An A$ chart uses it as is (no caption); a US$
  // chart converts at VivekFx's rate and captions "A$10,000 = US$6,637 at
  // AUDUSD 0.6637 (3 Dec)". Without fx.js loaded nothing is converted and the
  // caption says so -- never a silent mix.
  function sizeAcctIn(acct, cur, fxApi) {
    const FX = fxApi || (typeof window !== "undefined" ? window.VivekFx : null);
    const rowIsAud = cur === "A$";
    if (!FX) return { amount: acct, ccy: cur || "$", caption: rowIsAud ? "" : "(A$ acct, no FX rate loaded)" };
    const ccy = FX.curLabel(cur);
    const fx = FX.current();
    const c = FX.audIn(acct, rowIsAud, fx);
    return { amount: c.amount, ccy, caption: c.converted
      ? `(A$${Math.round(acct).toLocaleString()} acct = ${ccy}${Math.round(c.amount).toLocaleString()} at ${FX.fxCaption(fx)})`
      : "" };
  }

  function wireSizeCalc(d) {
    const host = $("#cf-mysize");
    if (!host) return;
    // A chart with no plan of its own still sizes Claude's position once the
    // book supplies one (render's applyPlanView wires this a second time).
    const active = d._activeLevels;
    if ((d.entry == null || d.stop == null) && !(active && active.entry != null && active.stop != null)) {
      host.hidden = true; return;
    }
    const cur = d.currency_symbol || "$";
    const LS_ACCT = "gbs:mysize-acct", LS_RISK = "gbs:mysize-risk";
    // Wrapped like every other storage read on this page (audit B11): a
    // storage-blocked browser threw here, before the chart was created, and
    // the render's catch then claimed "live history is unavailable".
    let acct = 0, risk = 1;
    try {
      acct = +(localStorage.getItem(LS_ACCT) || 0) || 0;
      risk = +(localStorage.getItem(LS_RISK) || 1) || 1;
    } catch (_) { /* blocked storage: the calculator starts empty */ }
    host.hidden = false;
    host.innerHTML =
      `<span class="ms-label">💰 My size:</span>` +
      `<label>acct A$<input id="ms-acct" type="number" min="0" step="100" value="${acct || ""}" placeholder="10000"></label>` +
      `<label>risk <input id="ms-risk" type="number" min="0.1" max="5" step="0.1" value="${risk}">%</label>` +
      `<span class="ms-out" id="ms-out"></span>`;
    const out = $("#ms-out");
    // The plan actually on screen. Falls back to the top-level plan for the
    // non-VIVEK charts that have no per-timeframe levels, and for the first
    // paint — render() wires this before the chart has drawn once, so
    // `_activeLevels` does not exist yet and `d` is the correct answer.
    const planNow = () => {
      const lv = d._activeLevels;
      return (lv && lv.entry != null && lv.stop != null) ? lv : d;
    };
    const calc = () => {
      acct = +($("#ms-acct").value || 0);
      risk = +($("#ms-risk").value || 0);
      try { localStorage.setItem(LS_ACCT, String(acct)); localStorage.setItem(LS_RISK, String(risk)); } catch (_) {}
      // A timeframe with no plan of its own (a Momentum TF with no Auto box)
      // sizes NOTHING rather than quietly sizing the Daily plan under its name.
      if (d._activeTf && d._activeLevels === null) {
        out.textContent = `No plan on ${d._activeTf} — nothing to size.`;
        return;
      }
      const plan = planNow();
      const dist = Math.abs(plan.entry - plan.stop);
      if (!(acct > 0) || !(risk > 0) || !(dist > 0)) { out.textContent = ""; return; }
      // S5 (owner ruling 2026-12-02): the saved account is A$; a US$ chart
      // converts it at the published AUD/USD (public/js/fx.js) and says so,
      // with the rate and its date. Figures carry the chart's own currency.
      const acctRow = sizeAcctIn(acct, cur);
      const riskD = acctRow.amount * risk / 100;
      const shares = riskD / dist;
      const units = shares >= 100 ? Math.floor(shares) : +shares.toFixed(4);
      const notional = shares * plan.entry;
      // NAME the timeframe. The number is only meaningful against one plan, and
      // the whole defect above was that it silently belonged to a different one.
      // A plan that names itself (`tag`: Claude's position) is named by that.
      const tf = plan.tag ? ` <span class="ms-tf">${esc(plan.tag)}</span>`
        : d._activeTf ? ` <span class="ms-tf">${esc(d._activeTf)} plan</span>` : "";
      out.innerHTML = `→ <strong>${units.toLocaleString()}</strong> units ` +
        `≈ ${esc(acctRow.ccy)}${Math.round(notional).toLocaleString()} notional · ` +
        `1R = ${esc(acctRow.ccy)}${riskD.toFixed(0)}${notional > acctRow.amount ? ` · ×${(notional / acctRow.amount).toFixed(1)} leverage` : ""}${tf}` +
        (acctRow.caption ? ` <span class="ms-fx">${esc(acctRow.caption)}</span>` : "");
    };
    // Re-size once the published rate lands (first paint used last-known-good).
    const fxLoader = typeof window !== "undefined" ? window.VivekFx : null;
    if (fxLoader) fxLoader.load().then(() => calc(), () => {});
    $("#ms-acct").addEventListener("input", calc);
    $("#ms-risk").addEventListener("input", calc);
    // Hung off `d` rather than a module-scoped variable because applyVivekLevels
    // lives in another function and `d` is already the channel between them.
    // A stale handle is impossible: a new render() overwrites it before the new
    // chart can call it.
    d._recalcMySize = calc;
    calc();
  }



  // Poll a delayed live quote for a non-crypto instrument and push it into the
  // header price + liveState (so the price-alert lines react to a moving price
  // instead of the static scan close). Crypto VIVEK charts poll Yahoo
  // <base>-USD through the same function. Shows a "~15m delayed"
  // badge since Yahoo isn't real-time for stocks / futures.
  function startStockLive(d, SYM) {
    const cur      = d.currency_symbol || "";
    const yf       = yfTickerFor(SYM, d.asset_type);
    // VIVEK crypto: the header price comes from the same venue as the chart
    // (Binance when the scan read Binance -- the quote proxy's default for
    // crypto -- else forced Yahoo <base>-USD), so it can never be a different/
    // colliding token from the candles under it.
    const isCryptoQuote = (d.asset_type === "crypto" || market === "crypto");
    const srcParam = isCryptoQuote && VIVEK_CRYPTO_SRC !== "binance" ? "&src=yahoo" : "";
    const priceEl  = $("#ct-price");
    const delayEl  = $("#ct-delayed");
    let lastPx = null;
    // ONE quote in flight at a time (audit R10): on a stalled network the 20s
    // polls stacked up behind each other and landed out of order, stepping the
    // header price (and every price-alert listener) backwards. Each request
    // also has the page-wide fetch deadline, so a hung one frees the slot.
    // `dead` stops a quote that lands after this render was torn down.
    let inFlight = false, dead = false;
    const tick = async () => {
      if (document.hidden) return;   // backgrounded tab: don't burn the quote relay
      if (inFlight || dead) return;
      inFlight = true;
      try {
        // A Binance-sourced coin reads Binance from the BROWSER first: the
        // quote proxy cannot reach Binance from Cloudflare (measured
        // 2026-09-28; see binanceDirectBars), so it would hand back Yahoo's
        // price -- or, for TAO, nothing.
        let px = isCryptoQuote && VIVEK_CRYPTO_SRC === "binance" ? await binanceDirectPrice(SYM) : null;
        if (px == null) {
          const r = await fetch(`/api/quote?sym=${encodeURIComponent(yf)}${srcParam}`, { cache: "no-store" });
          if (!r.ok) return;
          const j = await r.json();
          if (j == null || j.price == null) return;
          px = +j.price;
          // The proxy's crypto quote is Yahoo's <SYM>-USD from Cloudflare: a
          // quote for a different instrument is not this coin's price (#115).
          if (isCryptoQuote && !cryptoIdentityOk(px, VIVEK_CRYPTO_REF)) return;
        }
        if (dead) return;
        liveState.price = px;
        // The "~15m delayed" chip is an EQUITIES exchange-licensing fact
        // (Yahoo delays ASX/NASDAQ quotes ~15-20m). Crypto quotes are
        // real-time on Yahoo's 24/7 feed — the API layer says the same
        // (livePrice: delayed = !crypto) — so unhiding the chip on a crypto
        // chart was a FALSE label (owner-reported 2026-08-15). The header
        // price still refreshes every 20s for both.
        if (delayEl && !isCryptoQuote) delayEl.hidden = false;
        if (priceEl) {
          if (lastPx != null && px !== lastPx) {
            priceEl.classList.remove("tick-up", "tick-down");
            void priceEl.offsetWidth;
            priceEl.classList.add(px > lastPx ? "tick-up" : "tick-down");
          }
          priceEl.textContent = fmt(px, cur);
          lastPx = px;
        }
        liveState.listeners.forEach((fn) => { try { fn(px); } catch (_) {} });
      } catch (_) { /* keep the last good price */ }
      finally { inFlight = false; }
    };
    tick();
    const iv = setInterval(tick, 20000);
    onRenderTeardown(() => { dead = true; });
    // Was a beforeunload clearInterval, which is a no-op (page teardown clears
    // intervals anyway) AND a bfcache hazard. This poll writes into the price
    // element of the render that started it; the next render owns that element.
    onRenderTeardown(() => clearInterval(iv));
  }

  // ── The setup line (UI100 #80, 2026-10-20) ─────────────────────────────────
  // ONE slim line above the chart for what were two boxed banners stacked
  // there: Claude's open position on this name (wireBotPosBanner) and the
  // multi-timeframe read (renderTFSetups). Each writes its own part; the line
  // exists only while a part has something to say. It sits OUTSIDE .chart-main,
  // for the reason the banner did: .chart-main is the box the SMA legend is
  // pinned to, so a first child there is overprinted.
  function setLinePart(part, cls, html, first) {
    const main = document.querySelector(".chart-main");
    let line = document.getElementById("ct-setline");
    if (!line && (!html || !main)) return;
    if (!line) {
      line = document.createElement("div");
      line.id = "ct-setline";
      line.className = "ct-setline";
      main.parentNode.insertBefore(line, main);
    }
    let el = line.querySelector("." + part);
    if (!html) {
      if (el) el.remove();
      if (!line.children.length) line.remove();
      return;
    }
    if (!el) {
      el = document.createElement("span");
      if (first) line.prepend(el); else line.append(el);
    }
    el.className = `${part} ${cls || ""}`.trim();
    el.innerHTML = html;
  }

  // ── VIVEK "setups across timeframes" ────────────────────────────────────────
  // A read-only decision aid: for THIS ticker it surfaces which timeframes have a
  // live setup (armed / entry type / R:R) and flags multi-timeframe confluence —
  // so the chart actively suggests where the edge is, not just draws it. Reads the
  // same per-TF plans the chart already holds.
  // UI100 #80 (2026-10-20): the strip's boxes are gone. Its read is the "mtf"
  // part of the setup line, and each chip's state rides on its own timeframe
  // button ("3D rec 3.0R") -- the chips were a second row of D / 3D / W buttons
  // directly under the first, doing the same job.
  const TFS_MIN_RR = 1.5;
  const TFS_NEAR_PCT = 1.5;   // price within 1.5% of the 200-SMA line = "approaching"
  function renderTFSetups(tfs, toggle) {
    const order = ["4H", "1D", "3D", "1W"];
    const items = order.filter((k) => tfs[k] && tfs[k].levels).map((k) => {
      const lv = tfs[k].levels;
      // How far this timeframe's latest close sits from its own 200-SMA reaction
      // line (the core event). Lets the strip ANTICIPATE setups, not just report
      // ones that have already armed.
      const candles = tfs[k].candles || [];
      const px = candles.length ? +candles[candles.length - 1].close : null;
      const lvl = +lv.level || null;
      const nearPct = (px && lvl) ? Math.abs(px - lvl) / lvl * 100 : null;
      return { k, approx: !!tfs[k].approx, armed: !!lv.armed, rr: +lv.rr || 0,
               trig: lv.entry_trigger, nearPct,
               // what this timeframe's level is called (#55): a short-history
               // plan is not a 200-SMA plan
               proxy: smaProxyWin(lv) > 0,
               lvName: smaProxyWin(lv) ? `${smaLevelName(lv)} (proxy)` : "200-SMA" };
    });
    // A re-render starts clean: no read from the previous pass survives it.
    onRenderTeardown(() => setLinePart("csl-mtf", "", ""));
    if (!items.length) return;
    const fmtPct = (p) => (p < 0.1 ? "<0.1%" : p.toFixed(1) + "%");
    // Real-plan timeframes only (a 4H / old-3D reference borrows the Daily plan —
    // don't let it double-count toward confluence).
    const realArmed = items.filter((i) => i.armed && !i.approx);
    // "Approaching": a real-plan TF that hasn't triggered but whose price is
    // hugging the 200-SMA line — a setup that may be about to fire.
    const realNear = items
      .filter((i) => !i.armed && !i.approx && i.nearPct != null && i.nearPct <= TFS_NEAR_PCT)
      .sort((a, b) => a.nearPct - b.nearPct);
    const isNear = (i) => realNear.includes(i);
    // `read` is the PC line; `short` the phone's, where it shares one line
    // with Claude's position (the timeframe buttons carry the per-TF detail).
    let cls, read, short;
    const tfs2 = (list) => list.map((i) => TF_LABEL[i.k]).join(" + ");
    if (realArmed.length >= 2) {
      cls = "strong";
      read = `⚡ Multi-timeframe setup · armed on ${tfs2(realArmed)}`;
      short = `⚡ ${tfs2(realArmed)} armed`;
    } else if (realArmed.length === 1) {
      const a = realArmed[0];
      cls = a.rr >= TFS_MIN_RR ? "armed" : "weak";
      read = `Armed on ${TF_LABEL[a.k]} · ${a.trig || "trigger"} · R:R ${a.rr.toFixed(2)}`;
      short = `${TF_LABEL[a.k]} armed · R:R ${a.rr.toFixed(2)}`;
      // An armed TF with another TF also hugging the line = stacking confluence.
      if (realNear.length) {
        read += ` · ${TF_LABEL[realNear[0].k]} approaching (${fmtPct(realNear[0].nearPct)})`;
        short += ` · ${TF_LABEL[realNear[0].k]} near`;
      }
    } else if (realNear.length >= 2) {
      cls = "near";
      read = `⚡ ${realNear.some((i) => i.proxy) ? "Level" : "200-SMA"} cluster forming · ${tfs2(realNear)} ` +
             `within ${fmtPct(realNear[realNear.length - 1].nearPct)} of the line`;
      short = `⚡ ${tfs2(realNear)} near the line`;
    } else if (realNear.length === 1) {
      const a = realNear[0];
      cls = "near";
      read = `⏳ Approaching a ${TF_LABEL[a.k]} setup · ${fmtPct(a.nearPct)} from the ${a.lvName}`;
      short = `⏳ ${TF_LABEL[a.k]} ${fmtPct(a.nearPct)} from the line`;
    } else {
      cls = "watch";
      // Name the nearest real-plan TF so the line still points somewhere useful.
      const nearest = items
        .filter((i) => !i.approx && i.nearPct != null)
        .sort((x, y) => x.nearPct - y.nearPct)[0];
      read = nearest
        ? `Watching · nearest is ${TF_LABEL[nearest.k]}, ${fmtPct(nearest.nearPct)} from the line`
        : "Watching · no timeframe has triggered yet";
      short = nearest ? `Watching · ${TF_LABEL[nearest.k]} ${fmtPct(nearest.nearPct)} away` : "Watching";
    }
    setLinePart("csl-mtf", "s-" + cls, `<span class="csl-full">${esc(read)}</span>` +
      `<span class="csl-short" title="${esc(read)}">${esc(short)}</span>`);
    // Each timeframe button carries its own state: a coloured sub-label (the
    // trigger and R:R when armed, the distance from the line when not) and the
    // chip's tooltip after the button's own.
    // UI100 review (2026-10-20): the trigger word is a span of its own, which
    // a phone hides (chart.css), so 4H + D + 3D + W + ✏ hold ONE line at 360px
    // ("3D 3.0R"); the whole read -- "3D 200-SMA plan · ARMED · retest · R:R
    // 3.00" -- is on the title. A timeframe that BORROWS the Daily plan
    // (`approx`) gets no state and no sub-label: the Daily plan's green
    // "ret 3.0R" on a 4H button read as a 4H setup of its own (the old strip
    // dimmed that chip as `.ref`). Its title says it is a reference view.
    items.forEach((i) => {
      const btn = toggle && toggle.querySelector(`.tf-btn[data-tf="${i.k}"]`);
      if (!btn) return;
      if (i.approx) {
        btn.title = [btn.title, `${TF_LABEL[i.k]} — reference view (uses the Daily plan)`]
          .filter(Boolean).join(" · ");
        return;
      }
      const near = isNear(i);
      const state = i.armed ? (i.rr >= TFS_MIN_RR ? "armed" : "weak") : (near ? "near" : "watch");
      // One decimal, rounded DOWN: a 1.49 must not print as the 1.5 minimum.
      const sub = i.armed
        ? `<span class="tf-trig">${esc((i.trig || "arm").slice(0, 3))} </span>${(Math.floor(i.rr * 10) / 10).toFixed(1)}R`
        : (i.nearPct != null ? esc(fmtPct(i.nearPct)) : "");
      const title = `${TF_LABEL[i.k]} ${i.lvName} plan` +
        (i.armed ? ` · ARMED · ${i.trig || "trigger"} · R:R ${i.rr.toFixed(2)}`
                 : (near ? " · approaching" : " · watching")) +
        (i.nearPct != null ? ` · ${fmtPct(i.nearPct)} from the line` : "");
      btn.classList.add("s-" + state);
      btn.title = [btn.title, title].filter(Boolean).join(" · ");
      if (sub) btn.insertAdjacentHTML("beforeend", `<span class="tf-sub">${sub}</span>`);
    });
  }

  // A note about where this chart's numbers came from ("live fallback",
  // "Claude's position"): first in the header's ⋯ group (UI100 #79,
  // 2026-10-20), so a phone's one header line does not grow a chip.
  function headerNote(note) {
    const extra = $("#ct-extra");
    if (extra) extra.prepend(note);
  }

  function render(d) {
    // FIRST line, before anything is wired: whatever the previous render left
    // running is stopped here. render() is re-entrant (each data-fallback load
    // calls it), so this is the only place the previous pass's intervals,
    // listeners and tick subscribers can be reached — by the time the new box
    // node exists, the old one has already been orphaned.
    tearDownPreviousRender();
    header(d); footer(d); wireSizeCalc(d);
    const tfs = d.timeframes || {};
    const available = TF_ORDER.filter((k) => tfs[k]);
    if (!available.length) {
      // No usable timeframes. Every caller today is a live fallback (_fallback),
      // so this fails; fallbackFromLive() is the guard for a non-fallback payload,
      // which nothing builds since the static chart files went (2026-08-15).
      if (d._fallback) { fail("No chart data for this ticker yet."); }
      else { fallbackFromLive(); }
      return;
    }
    // Surface that this is a live-built chart rather than the saved scan view.
    // (VIVEK is always rendered live by design, so it doesn't get the badge.)
    // A held position gets its own badge below instead — "no saved scan chart"
    // would be misleading here, since the reason has nothing to do with a
    // missing scan.
    // `_momentum` excluded: EVERY momentum chart is live-built, so the badge
    // fires on all of them and distinguishes nothing.
    if (d._fallback && !d._vivek && !d._pm && !d._heldPlan && !d._momentum) {
      const note = document.createElement("span");
      note.className = "ct-fallback-note";
      note.textContent = "live fallback";
      note.title = "No saved scan chart for this ticker — showing recent history pulled live.";
      headerNote(note);
    }
    if (d._heldPlan) {
      const note = document.createElement("span");
      note.className = "ct-fallback-note";
      note.textContent = "Claude's position";
      note.title = "Entry, the stop as taken and the target(s) are this trade's own numbers from Claude's " +
        "paper book (the journal), not a live scan read.";
      headerNote(note);
    }
    // The timeframe the address asked for, when this chart has it (askedTF).
    // Every redraw asks again, so a chart that fills in late still opens there.
    let curTF = available.includes(askedTF) ? askedTF : tfs[d.default_tf] ? d.default_tf : available[0];
    let drawClear = () => {};         // set by initDrawing; clears temp drawings on TF switch
    let drawRedraw = () => {};        // set by initDrawing; re-anchors drawings on pan/zoom/resize
    let drawRestore = () => {};       // set by initDrawing; reloads saved drawings for the current TF
    let rsApply = () => {};           // set by initCompare; re-maps the RS overlay per TF
    let rsTrim = () => {};            // set by initCompare; clips the overlay during replay
    const replayCtl = { active: false, abort() {} };   // set by initReplay

    const el = $("#chart");
    const LC = window.LightweightCharts;
    // Stock intraday reads the exchange's clock (#105); null for crypto.
    const intradayTz = (MOM_SESSION[market] || {}).tz || null;
    const tzFmt = intradayFormatters(() => curTF);
    // Colours from the theme tokens, read NOW (chartTheme, top of file).
    THEME = chartTheme();
    const frame = chartFrameOpts(THEME);
    const chart = LC.createChart(el, Object.assign({}, frame, {
      width: el.clientWidth, height: el.clientHeight,
      layout: Object.assign({}, frame.layout, {
        fontFamily: '"JetBrains Mono", ui-monospace, Menlo, Consolas, monospace' }),
      timeScale: Object.assign({}, frame.timeScale, { rightOffset: 6 }),
      crosshair: Object.assign({}, frame.crosshair, { mode: LC.CrosshairMode.Normal }),
    }));
    // The price chart is disposed with its render (audit L4): render() is
    // re-entrant, and a second pass would otherwise stack a second chart in
    // the same box, its crosshair subscriptions still live. Registered first,
    // so (LIFO) it goes LAST, after every series user has been torn down.
    // Everything this render hung inside the chart box (the drawing canvas,
    // the measure label, the forecast tag, the zone tip, the replay bar...)
    // goes with it: #chart holds nothing a render did not put there.
    onRenderTeardown(() => {
      try { chart.remove(); } catch (_) {}
      try { el.replaceChildren(); } catch (_) {}
    });
    if (tzFmt) {
      chart.applyOptions({ localization: { timeFormatter: tzFmt.timeFormatter },
                           timeScale: { tickMarkFormatter: tzFmt.tickMarkFormatter } });
    }

    // The axis carries the same digits as every other price readout (F2).
    const prec = fmtDp(Math.abs(d.price || 1));
    const candle = chart.addCandlestickSeries(Object.assign(candleColorOpts(THEME), {
      borderVisible: false, priceFormat: { type: "price", precision: prec, minMove: Math.pow(10, -prec) },
      // The ENTRY tag and the series' own last-value label land on the same
      // strip of axis whenever price is near entry, and they overlap. The
      // header already prints the live price in large type on this mode, so
      // the duplicate is what gives way -- the five ladder tags are the thing
      // a reader came for. 5.0 keeps both, unchanged.
      lastValueVisible: !d._momentum,
      priceLineVisible: !d._momentum,
      // P4: a stock cannot trade below zero, so the axis must not either. The
      // fitted range ran negative on a $5 name once a wide Auto box and the
      // volume strip were both in the domain. Momentum only; the 5.0 chart is
      // left exactly as it was.
      autoscaleInfoProvider: d._momentum ? (orig) => {
        const r = orig();
        if (!r || !r.priceRange) return r;
        return { ...r, priceRange: { ...r.priceRange, minValue: Math.max(0, r.priceRange.minValue) } };
      } : undefined,
    }));
    const vol = chart.addHistogramSeries({ priceScaleId: "vol", priceFormat: { type: "volume" } });
    // TV keeps volume as a thin strip at the FOOT of the price pane. With the
    // oscillators moved to their own charts the price pane owns its whole
    // height again, so the strip can be slimmer than 5.0's.
    chart.priceScale("vol").applyOptions({
      scaleMargins: d._momentum ? { top: 0.90, bottom: 0 } : { top: 0.84, bottom: 0 } });
    if (d._momentum) {
      chart.priceScale("right").applyOptions({ scaleMargins: { top: 0.06, bottom: 0.14 } });
    }

    // TTM Squeeze momentum histogram (scalp 1H charts only) — its own pane band
    // below the price, with LazyBear-style colouring baked into the data.
    const hasMom = TF_ORDER.some((k) => tfs[k] && tfs[k].histogram);
    let momSeries = null;
    if (hasMom) {
      // squeeze the price into the top, leave room for the momentum pane
      chart.priceScale("right").applyOptions({ scaleMargins: { top: 0.05, bottom: 0.30 } });
      momSeries = chart.addHistogramSeries({
        priceScaleId: "mom", priceFormat: { type: "price", precision: 4, minMove: 0.0001 },
        lastValueVisible: false, priceLineVisible: false,
      });
      chart.priceScale("mom").applyOptions({ scaleMargins: { top: 0.72, bottom: 0.06 } });
    }

    // ── MOMENTUM sub-panes (2026-09-22): MACD and RSI, the two panes the
    // owner's TradingView layout carries beside the price. Each is its OWN
    // lightweight-charts instance under the price chart, time-synced to it
    // (see THREE REAL PANES below). Momentum only -- a 5.0 chart adds no
    // series and keeps its scale margins.
    let macdHistS = null, macdLineS = null, macdSigS = null, rsiS = null, rsiSigS = null;
    let alignPaneScales = () => {};   // set below; equal price-axis widths on all three charts
    let subCharts = [];
    if (d._momentum) {
      // ── THREE REAL PANES ──────────────────────────────────────────────────
      // These used to be `scaleMargins` bands on the PRICE chart, which is why
      // a $5 stock's axis ran to -8: an RSI band claiming 0-100 forces the
      // shared price scale to span both. lightweight-charts 4.1.3 has no
      // multi-pane API (`addPane` does not exist; that arrived in v5), so the
      // only way to give each oscillator its own axis is its own chart.
      //
      // Two extra charts are stacked under the price one and their time scales
      // are kept in lockstep. The guard flag is load-bearing: each chart's
      // range handler sets the others, so without it the first pan recurses
      // until the stack blows.
      const host = el.parentNode;
      const mkPane = (h) => {
        const box = document.createElement("div");
        box.className = "mom-pane";
        box.style.height = h;
        host.insertBefore(box, el.nextSibling);
        return box;
      };
      // inserted after `el`, so build BOTTOM-UP to end with MACD above RSI
      const rsiBox = mkPane("15vh");
      const macdBox = mkPane("15vh");
      // Phones: timeframe bar under the price pane, above MACD (see
      // placeMomTfBar). Re-placed when the viewport crosses the breakpoint
      // (rotation), and sent home on teardown so every render starts from the
      // same DOM. A 5.0 chart never reaches this block.
      const tfBar = $("#tf-toggle");
      const tfHome = tfBar ? { parent: tfBar.parentNode, next: tfBar.nextSibling } : null;
      const phoneMq = window.matchMedia ? window.matchMedia(PHONE_MQ) : null;
      const placeTfBar = () => placeMomTfBar(tfBar, macdBox, tfHome, !!(phoneMq && phoneMq.matches));
      placeTfBar();
      if (phoneMq && phoneMq.addEventListener) phoneMq.addEventListener("change", placeTfBar);
      onRenderTeardown(() => {
        if (phoneMq && phoneMq.removeEventListener) phoneMq.removeEventListener("change", placeTfBar);
        placeMomTfBar(tfBar, macdBox, tfHome, false);
      });
      const paneOpts = (box) => Object.assign({}, frame, {
        width: box.clientWidth, height: box.clientHeight,
        layout: Object.assign({}, frame.layout, {
          fontFamily: '"JetBrains Mono", ui-monospace, Menlo, Consolas, monospace' }),
        timeScale: Object.assign({}, frame.timeScale, { rightOffset: 6, visible: false }),
        crosshair: Object.assign({}, frame.crosshair, { mode: LC.CrosshairMode.Normal }),
        handleScroll: true, handleScale: true,
      });
      const macdChart = LC.createChart(macdBox, paneOpts(macdBox));
      const rsiChart = LC.createChart(rsiBox, Object.assign(paneOpts(rsiBox), {
        timeScale: Object.assign({}, frame.timeScale, { rightOffset: 6, visible: true }),
      }));
      subCharts = [macdChart, rsiChart];
      if (tzFmt) subCharts.forEach((c) => c.applyOptions({   // the RSI pane carries the visible axis
        localization: { timeFormatter: tzFmt.timeFormatter },
        timeScale: { tickMarkFormatter: tzFmt.tickMarkFormatter } }));
      // THE PANES RESIZE WITH THE PAGE (REFINE200 #102). They were sized once,
      // at creation, and the only ResizeObserver resized the PRICE chart: after
      // a window resize or a phone rotation both panes kept their old width
      // (measured: price 868px, panes 1468px at a 900px window), so bar i no
      // longer sat under candle i -- the logical-range sync and the equal
      // axis-width rule below both assume three equally wide plots.
      const paneRo = new ResizeObserver(() => {
        [[macdChart, macdBox], [rsiChart, rsiBox]].forEach(([c, b]) => {
          try { c.applyOptions({ width: b.clientWidth, height: b.clientHeight }); } catch (_) {}
        });
        alignPaneScales();
      });
      paneRo.observe(macdBox);
      paneRo.observe(rsiBox);
      onRenderTeardown(() => paneRo.disconnect());

      macdHistS = macdChart.addHistogramSeries({ priceLineVisible: false, lastValueVisible: false });
      macdLineS = macdChart.addLineSeries({ color: C("macdLine"), lineWidth: 2, priceLineVisible: false, lastValueVisible: false });
      macdSigS = macdChart.addLineSeries({ color: C("macdSignal"), lineWidth: 2, priceLineVisible: false, lastValueVisible: false });
      rsiS = rsiChart.addLineSeries({
        color: C("rsi"), lineWidth: 2, priceLineVisible: false, lastValueVisible: false,
        // RSI is a 0-100 oscillator, so pin the pane to it. Left to autoscale
        // the axis ran 0-150 because the 70/30 guides widen the range it fits.
        autoscaleInfoProvider: () => ({ priceRange: { minValue: 0, maxValue: 100 } }),
      });
      rsiSigS = rsiChart.addLineSeries({ color: C("rsiSignal"), lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
      // 70 / 50 / 30, on the RSI pane's own scale.
      [[70, C("rsiHigh")], [50, C("rsiMid")], [30, C("rsiLow")]]
        .forEach(([v, c]) => {
          try {
            rsiS.createPriceLine({ price: v, color: c, lineWidth: 1,
              lineStyle: LC.LineStyle.Dotted, axisLabelVisible: true, title: String(v) });
          } catch (_) { /* a refused guide must never cost the pane */ }
        });

      // Time-sync, both ways, behind one re-entrancy guard.
      let syncing = false;
      const chain = [chart, macdChart, rsiChart];
      // EQUAL AXIS WIDTHS (2026-10-13). A shared logical range only puts bar i
      // at the same x on all three charts if their PLOT areas are equally wide,
      // and each chart sizes its price axis to its own labels ("100" on the RSI
      // pane was 64px against the price chart's 58px), so the panes drifted
      // against the candles towards the right edge. Every chart's axis is held
      // at least as wide as the widest one; re-checked once per frame after a
      // range change, because the labels (and so the widths) move with zoom.
      let alignRaf = 0;
      alignPaneScales = () => {
        if (alignRaf) return;
        alignRaf = requestAnimationFrame(() => {
          alignRaf = 0;
          try {
            const ws = chain.map((c) => c.priceScale("right").width());
            const w = Math.max(...ws);
            if (!(w > 0)) return;
            chain.forEach((c, i) => {
              if (ws[i] !== w) c.applyOptions({ rightPriceScale: { minimumWidth: w } });
            });
          } catch (_) { /* a refused width must never cost the chart */ }
        });
      };
      onRenderTeardown(() => { if (alignRaf) cancelAnimationFrame(alignRaf); alignRaf = 0; });
      chain.forEach((c) => {
        c.timeScale().subscribeVisibleLogicalRangeChange((r) => {
          if (syncing || !r) return;
          syncing = true;
          try { chain.forEach((o) => { if (o !== c) o.timeScale().setVisibleLogicalRange(r); }); }
          finally { syncing = false; }
          alignPaneScales();
        });
      });
      // Crosshair follows across the panes, as TV's does.
      chain.forEach((c) => {
        c.subscribeCrosshairMove((param) => {
          if (syncing) return;
          syncing = true;
          try {
            chain.forEach((o) => {
              if (o === c) return;
              if (param && param.time != null) { try { o.setCrosshairPosition(0, param.time, o.__anchor); } catch (_) {} }
              else { try { o.clearCrosshairPosition(); } catch (_) {} }
            });
          } finally { syncing = false; }
        });
      });
      macdChart.__anchor = macdLineS;
      rsiChart.__anchor = rsiS;
      // render() is RE-ENTRANT (each data-fallback load can call it again;
      // timeframe clicks go through applyTF) -- so the two charts and their
      // host divs MUST be unwired here or a re-render leaves an orphaned chart
      // behind still subscribed to the shared time scale. This is exactly the
      // leak the teardown registry exists for.
      onRenderTeardown(() => {
        subCharts.forEach((c) => { try { c.remove(); } catch (_) {} });
        [macdBox, rsiBox].forEach((b) => { try { b.remove(); } catch (_) {} });
      });
    }

    // ── Session / weekend shading (UX-20 #9) — created BEFORE the flash series
    // so event flashes always paint over the calendar banding.
    const shadeSeries = chart.addHistogramSeries({
      priceScaleId: "shade", lastValueVisible: false, priceLineVisible: false,
    });
    chart.priceScale("shade").applyOptions({
      scaleMargins: { top: 0, bottom: 0 }, visible: false,
    });
    const applyShade = (key) => shadeSeries.setData(shadeRows((tfs[key] || {}).candles, key, intradayTz));

    // ── FLASH bands (2026-07-02, owner request) — a translucent full-height
    // column on every bar where a system spoke (VIVEK reaction/trigger,
    // PhaseMap sweep/displacement). The TradingView-style "review this bar"
    // visual cue: impossible to scroll past. Hidden price scale, value-1
    // columns stretched to the full pane.
    const flashSeries = chart.addHistogramSeries({
      priceScaleId: "flash", lastValueVisible: false, priceLineVisible: false,
    });
    chart.priceScale("flash").applyOptions({
      scaleMargins: { top: 0, bottom: 0 }, visible: false,
    });
    function setFlashes(items) {
      // 5.0's "review this bar" tint. A momentum chart already marks its
      // crosses and its divergences; a third highlight on the same bars is
      // noise, so this mode draws none.
      if (d._momentum) { flashSeries.setData([]); return; }
      // items: [{time, color}] — dedupe on time (lightweight-charts requires
      // ascending unique times)
      const seen = new Map();
      (items || []).forEach((f) => { if (f && f.time != null) seen.set(f.time, f.color); });
      flashSeries.setData([...seen.entries()]
        .sort((a, b) => a[0] - b[0])
        .map(([time, color]) => ({ time, value: 1, color })));
    }
    let vkFlashes = [], pmFlashes = [];

    // A short-history proxy level line (barsToVivekTF, finding #55) is dashed,
    // every other indicator solid. The pool below is reused by INDEX across
    // timeframes, so applyTF re-applies the style on every paint: a series
    // that drew the dashed proxy on Weekly is the solid SMA 200 on Daily.
    const lineStyleOf = (l) => (l && l.proxy ? LC.LineStyle.Dashed : LC.LineStyle.Solid);
    // One line series per indicator of the first timeframe; applyTF grows the
    // pool when another timeframe carries more lines and blanks the unused ones.
    const lineSeries = tfs[curTF].lines.map((l) => chart.addLineSeries({
      color: l.color, lineWidth: l.name === "SuperTrend" ? 1.5 : 2, lineStyle: lineStyleOf(l),
      priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
    }));
    // #73: tap a legend name to hide/show that SMA line. Tracked by NAME (line
    // counts differ per timeframe) so the choice survives TF switches. The
    // per-button click is wired inside legend() (idempotent onclick) so it
    // always references THIS render's series, never a stale earlier render.
    const hiddenSmas = new Set();
    function toggleSma(name) {
      if (hiddenSmas.has(name)) hiddenSmas.delete(name); else hiddenSmas.add(name);
      const cur = tfs[curTF];
      (cur ? cur.lines : []).forEach((l, i) => {
        if (l.name === name && lineSeries[i]) lineSeries[i].applyOptions({ visible: !hiddenSmas.has(name) });
      });
      if (cur) legend(cur);
    }

    // ── PhaseMap zone bands (?pm=1) — every scanned zone as a shaded band with
    // a labelled dotted midline. Bands are price-static, so only their time
    // span is refreshed per timeframe (applyPmZones, called from applyTF).
    const pmBands = [];
    if (pmRec) {
      const PM_COLS = {
        TARGET: [C("bullFill"), C("bullInk")],
        ENTRY_CONTINUATION: [C("zoneFill"), C("zone")],
        INVALIDATION_HARD: [C("bearFill"), C("bearInk")],
        INVALIDATION_MOMENTUM: [C("bearFill"), C("bearInk")],
        DEMAND: [C("warnFill"), C("warnInk")],
        SUPPLY: [C("warnFill"), C("warnInk")],
      };
      const PM_LABEL = { ENTRY_CONTINUATION: "ENTRY", INVALIDATION_HARD: "HARD INV",
        INVALIDATION_MOMENTUM: "50% INV", DEMAND: "DEMAND", SUPPLY: "SUPPLY" };
      // legend/tooltip groups — the four togglable families of zone
      const PM_GROUP = { TARGET: "target", ENTRY_CONTINUATION: "entry",
        INVALIDATION_HARD: "invalid", INVALIDATION_MOMENTUM: "invalid",
        DEMAND: "trap", SUPPLY: "trap" };
      const GROUP_LABEL = { target: "TARGETS", entry: "ENTRY", invalid: "INVALIDATION", trap: "TRAP" };
      const GROUP_COL = { target: C("bullInk"), entry: C("zone"), invalid: C("bearInk"), trap: C("warnInk") };
      // user prefs (persisted): overall band opacity + per-group visibility
      const OPACITY = { subtle: 0.55, normal: 1, bold: 1.7 };
      let zOp = "normal";
      try { zOp = localStorage.getItem("pm-zone-opacity") || "normal"; } catch (_) {}
      if (!(zOp in OPACITY)) zOp = "normal";
      let zHide = {};
      try { zHide = JSON.parse(localStorage.getItem("pm-zone-hidden") || "{}") || {}; } catch (_) {}
      const alphaScale = (rgba, mult) =>
        rgba.replace(/([\d.]+)\)$/, (_m, a) => Math.min(0.8, +a * mult).toFixed(3) + ")");
      // The zone labels use the ONE PhaseMap price formatter (phasemap-shared.js
      // loads first, pinned in chart_refine) — this was a copy of its old
      // 8-dp-and-strip rule that printed BONK/FLOKI bands as "0." (REFINE200 WP16).
      const pf = (x) => (window.PM && window.PM.fmtPrice ? window.PM.fmtPrice(x) : (x == null ? "—" : String(x)));
      // A band prints the way the ladder prints it (PM.fmtBand, ruleset 1.4.1).
      const pb = (lo, hi) => (window.PM && window.PM.fmtBand ? window.PM.fmtBand(lo, hi) : pf(lo) + "–" + pf(hi));
      const SRC_LABEL = { box_high: "box high", box_low: "box low", equal_highs: "equal highs",
        equal_lows: "equal lows", prior_high: "prior high", prior_low: "prior low",
        yearly_open: "yearly open", quarterly_open: "quarterly open", monthly_open: "monthly open",
        prior_yearly_close: "prior yearly close", fib_ext_10: "fib ext 1.0–1.272",
        fib_ext_1618: "fib ext 1.618–2.0", sweep_wick: "sweep wick" };

      function paintBand(b) {
        // Zone strength reads visually: ×N-confluence bands sit heavier on the
        // chart, dead (consumed/violated) bands fade right back, and the fill
        // runs as a soft top→bottom gradient — a band, not a hard-edged box.
        const cols = PM_COLS[b.z.type] || [C("neutralFill"), C("neutral")];
        const dead = b.z.status === "CONSUMED" || b.z.status === "VIOLATED";
        const strength = 1 + 0.35 * (Math.min(b.z.confluence || 1, 3) - 1);
        const mult = OPACITY[zOp] * strength * (dead ? 0.3 : 1);
        b.series.applyOptions({
          visible: !zHide[b.group],
          topFillColor1: alphaScale(cols[0], mult * 1.45),   // upper edge, denser
          topFillColor2: alphaScale(cols[0], mult * 0.55),   // fades toward the base
        });
        if (b.pl) { candle.removePriceLine(b.pl); b.pl = null; }
        if (!zHide[b.group]) b.pl = candle.createPriceLine(b.plOpts);
      }

      // UI100 #82 (2026-10-20): NARROW CHARTS (phones, < 560px) keep the zone
      // shading and its dotted midline but drop the midline's axis tag. "PM
      // DEMAND" and "PM HARD INV" stacked into the plan's own ENTRY / 200 SMA /
      // SL tags at the same prices and pushed them over the newest candles; the
      // tooltip and the PhaseMap box under the chart still name every zone.
      // (A price line's title only prints beside its axis label, so both go.)
      const pmNarrow = el.clientWidth > 0 && el.clientWidth < NARROW_CHART_PX;
      (pmRec.zones || []).forEach((z) => {
        const cols = PM_COLS[z.type] || [C("neutralFill"), C("neutral")];
        const dead = z.status === "CONSUMED" || z.status === "VIOLATED";
        const s = chart.addBaselineSeries({
          baseValue: { type: "price", price: z.low },
          topFillColor1: cols[0], topFillColor2: cols[0],
          topLineColor: "transparent", bottomLineColor: "transparent",
          bottomFillColor1: "transparent", bottomFillColor2: "transparent",
          lastValueVisible: false, priceLineVisible: false, crosshairMarkerVisible: false,
        });
        const label = z.type === "TARGET" ? z.id.toUpperCase() : (PM_LABEL[z.type] || z.type);
        const b = { series: s, z, group: PM_GROUP[z.type] || "trap", pl: null,
          plOpts: { price: (z.low + z.high) / 2, color: cols[1], lineWidth: 1,
            lineStyle: LC.LineStyle.Dotted, axisLabelVisible: !pmNarrow,
            title: `PM ${label}${z.confluence > 1 ? ` ×${z.confluence}` : ""}${dead ? ` · ${z.status.toLowerCase()}` : ""}` } };
        pmBands.push(b);
        paintBand(b);
      });

      const strip = document.createElement("div");
      strip.className = "pm-chart-strip";
      strip.style.cssText = "display:flex;flex-wrap:wrap;gap:8px;align-items:baseline;" +
        "font-family:'JetBrains Mono',ui-monospace,monospace;font-size:11px;color:var(--text-secondary);" +
        "padding:8px 10px;margin:8px 0;border:1px solid var(--border-default);border-radius:8px;background:var(--bg-panel);";
      const groups = [...new Set(pmBands.map((b) => b.group))];
      strip.innerHTML =
        `<span style="color:var(--teal);font-weight:700">PHASEMAP</span>` +
        `<span style="font-weight:700">${esc(pmRec.state.replace("_", " "))}</span>` +
        (pmRec.tier ? `<span style="color:var(--green-ink);font-weight:700">${esc(pmRec.tier)}</span>` : "") +
        `<span style="color:var(--text-muted)">${esc(pmRec.regime)}</span>` +
        (pmRec.next ? `<span style="flex:1 1 100%;color:var(--teal);line-height:1.5">` +
          `<b>WANTED NEXT</b> · ${esc(pmRec.next)}</span>` : "") +
        `<span style="flex:1 1 100%;color:var(--text-secondary);line-height:1.5">${esc(noDisclaimer(pmRec.narration))}</span>` +
        `<span style="flex:1 1 100%;display:flex;flex-wrap:wrap;gap:6px;align-items:center">` +
          `<span style="color:var(--muted-2)">ZONES</span>` +
          groups.map((g) => `<button class="pm-zone-toggle" data-zg="${g}" style="cursor:pointer;` +
            `font:inherit;padding:2px 9px;border-radius:999px;border:1px solid var(--border-default);` +
            `background:${zHide[g] ? "transparent" : "var(--bg-row-hover)"};color:${zHide[g] ? "var(--text-muted)" : GROUP_COL[g]};` +
            `${zHide[g] ? "text-decoration:line-through;" : ""}" ` +
            `title="Show/hide ${GROUP_LABEL[g].toLowerCase()} zones on the chart">${GROUP_LABEL[g]}</button>`).join("") +
          `<button class="pm-zone-op" style="cursor:pointer;font:inherit;padding:2px 9px;margin-left:6px;` +
            `border-radius:999px;border:1px dashed var(--border-default);background:transparent;color:var(--text-muted)" ` +
            `title="Cycle band opacity — subtle / normal / bold (saved)">◐ ${esc(zOp.toUpperCase())}</button>` +
        `</span>` +
        `<a href="phasemap.html" style="color:var(--teal)">PhaseMap tab →</a>`;
      // In the footer, not straight after the canvas (2026-10-13): on phones
      // the D / 3D / W bar sits under .chart-main (chart.css #72), so a strip
      // inside .chart-main pushed it ~250px down and off the first screen.
      // Desktop reads the same: chart, then this strip, then the metrics.
      const foot = document.querySelector(".chart-foot");
      if (foot) foot.prepend(strip); else el.insertAdjacentElement("afterend", strip);
      onRenderTeardown(() => strip.remove());
      strip.querySelectorAll(".pm-zone-toggle").forEach((btn) => btn.addEventListener("click", () => {
        const g = btn.dataset.zg;
        zHide[g] = !zHide[g];
        try { localStorage.setItem("pm-zone-hidden", JSON.stringify(zHide)); } catch (_) {}
        btn.style.background = zHide[g] ? "transparent" : "var(--bg-row-hover)";
        btn.style.color = zHide[g] ? "var(--text-muted)" : GROUP_COL[g];
        btn.style.textDecoration = zHide[g] ? "line-through" : "none";
        pmBands.filter((b) => b.group === g).forEach(paintBand);
      }));
      strip.querySelector(".pm-zone-op").addEventListener("click", (e) => {
        const order = ["subtle", "normal", "bold"];
        zOp = order[(order.indexOf(zOp) + 1) % order.length];
        try { localStorage.setItem("pm-zone-opacity", zOp); } catch (_) {}
        e.currentTarget.textContent = `◐ ${zOp.toUpperCase()}`;
        pmBands.forEach(paintBand);
      });

      // Hover/tap tooltip: every zone the cursor price sits inside, with
      // bounds, midpoint, status and the sources that flagged the band.
      const zoneTip = document.createElement("div");
      zoneTip.className = "pm-zone-tip";
      zoneTip.style.display = "none";
      el.style.position = "relative";
      el.appendChild(zoneTip);
      chart.subscribeCrosshairMove((param) => {
        if (!param || !param.point) { zoneTip.style.display = "none"; return; }
        const price = candle.coordinateToPrice(param.point.y);
        if (price == null) { zoneTip.style.display = "none"; return; }
        const hits = (pmRec.zones || []).filter((z) =>
          price >= z.low && price <= z.high && !zHide[PM_GROUP[z.type] || "trap"]);
        if (!hits.length) { zoneTip.style.display = "none"; return; }
        zoneTip.innerHTML = hits.map((z) => {
          const label = z.type === "TARGET" ? z.id.toUpperCase() : (PM_LABEL[z.type] || z.type);
          const col = (PM_COLS[z.type] || [0, C("neutral")])[1];
          const src = (z.sources || []).map((s2) => SRC_LABEL[s2] || s2).join(" + ");
          return `<div class="pm-zone-tip-row"><b style="color:${col}">${esc(label)}` +
            `${z.confluence > 1 ? ` ×${z.confluence}` : ""}</b> ` +
            `${pb(z.low, z.high)} · mid ${pf((z.low + z.high) / 2)} · ${esc(z.status)}` +
            (src ? `<span class="pm-zone-tip-src">${esc(src)}</span>` : "") + `</div>`;
        }).join("");
        zoneTip.style.display = "block";
        const w = zoneTip.offsetWidth, cw = el.clientWidth;
        zoneTip.style.left = Math.min(param.point.x + 14, Math.max(4, cw - w - 8)) + "px";
        zoneTip.style.top = (param.point.y + 14) + "px";
      });
    }
    function applyPmZones(key) {
      if (!pmBands.length) return;
      const cs = (tfs[key] || {}).candles || [];
      if (!cs.length) return;
      const t0 = cs[0].time, tN = cs[cs.length - 1].time;
      pmBands.forEach((b) => b.series.setData([
        { time: t0, value: b.z.high }, { time: tN, value: b.z.high }]));
      const bull = pmRec.direction === "bullish";
      const snap = (iso) => {
        const t = Math.floor(Date.parse(iso + "T00:00:00Z") / 1000);
        let best = null;
        for (let i = 0; i < cs.length; i++) { if (cs[i].time <= t + 86399) best = cs[i].time; else break; }
        return best;
      };
      const mm = pmRec.metrics || {};
      const sweepT = mm.sweep_date ? snap(mm.sweep_date) : null;
      const dispT = mm.displacement_date ? snap(mm.displacement_date) : null;
      // FLASH the event bars on every timeframe (amber = sweep, green = displacement)
      pmFlashes = [];
      if (sweepT) pmFlashes.push({ time: sweepT, color: C("warnFill") });
      if (dispT) pmFlashes.push({ time: dispT, color: C("bullFill") });
      setFlashes([...vkFlashes, ...pmFlashes]);
      // Sweep / displacement arrows — only where nothing else sets markers.
      if (!(tfs[key] || {}).levels && !(tfs[key] || {}).squeeze_dots &&
          typeof candle.setMarkers === "function") {
        // Seeded from the timeframe's own markers rather than []: a Momentum
        // chart sets Rule A marks with no `levels` field (its Auto plan box is
        // drawn by applyMomentumPlan, not from `levels`), which is exactly the branch
        // this block owns, and a bare [] would drop them the moment a ticker
        // also had a PhaseMap record. Behaviour-preserving elsewhere -- every
        // other path sets `markers` only alongside `levels`, which this block
        // already excludes.
        const ev = [];
        if (sweepT) ev.push({ time: sweepT, position: bull ? "belowBar" : "aboveBar",
          color: C("warnInk"), shape: bull ? "arrowUp" : "arrowDown", text: "SWEEP" });
        if (dispT) ev.push({ time: dispT, position: bull ? "belowBar" : "aboveBar",
          color: C("bullInk"), shape: bull ? "arrowUp" : "arrowDown", text: "DISPLACE" });
        const mk = ((tfs[key] || {}).markers || []).concat(bareMarks(el, ev));
        mk.sort((a, b) => a.time - b.time);
        candle.setMarkers(mk);
      }
    }

    // ENTRY's distance from price (#74), measured against the LIVE quote the
    // header shows and re-measured on every tick (REFINE200 #118). It was
    // computed once from the scan row's frozen price and labelled "vs live"
    // while the header ticked away from it (scans are up to an hour apart).
    // Until the first quote lands it says what it is measured against.
    const entryTags = [];                    // { handle, price, base }
    const vsLive = (price) => {
      const live = liveState.price != null && liveState.price > 0;
      const ref = live ? liveState.price : d.price;
      if (!(ref > 0) || price === ref) return "";
      const g = (price - ref) / ref * 100;
      // Before a quote: the scan row's price, or (a held position) the
      // chart's own last close -- named as what it is.
      return ` ${g >= 0 ? "+" : ""}${g.toFixed(2)}% vs ${live ? "live" : d._heldPlan ? "close" : "scan"}`;
    };
    onLiveTick(() => entryTags.forEach((t) => {
      try { t.handle.applyOptions({ title: t.base + vsLive(t.price) }); } catch (_) { /* line gone */ }
    }));

    // Non-VIVEK: static level lines drawn once. VIVEK draws its levels PER
    // timeframe (applyVivekLevels) so they update when you switch 4H / D / W.
    // UI100 #82 (2026-10-20): NARROW CHARTS (< 560px) print the bare name here
    // too, as applyVivekLevels does: a held position's "SL (as taken) -24.17% ·
    // 1.0R" ran across a third of a phone's plot. The footer has the numbers.
    const bareLines = el.clientWidth > 0 && el.clientWidth < NARROW_CHART_PX;
    // WHICH PLAN IS DRAWN (2026-12-22, see positionPlan). "lens" is the
    // route's own -- the scan ladder, a Specs row's lines, a journal link's
    // numbers; "position" is the open book row's, and takes over (below) the
    // moment the book says this name is held. Declared here because both
    // line painters read it. The static lines keep their handles so a switch
    // of view can take them down and put them back.
    let planView = "lens";
    let posPlan = null;                      // positionPlan(row) while held
    let staticHandles = [];
    const drawStaticLines = () => {
      if (d._vivek) return;
      (d.level_lines || []).forEach((L) => {
        if (L.price == null) return;
        let title = L.title || "";
        const ep = d.entry;
        if (bareLines) {
          // no suffix: see NARROW CHARTS above
        } else if (ep && ep > 0 && L.price !== ep) {
          const pct = ((L.price - ep) / ep * 100);
          title += ` ${pct >= 0 ? "+" : ""}${pct.toFixed(2)}%`;
          const riskDist = d.stop && d.stop > 0 ? Math.abs(ep - d.stop) : 0;
          if (riskDist > 0) {
            const rMult = Math.abs(L.price - ep) / riskDist;
            title += ` · ${rMult.toFixed(1)}R`;
          }
        } else if (ep && L.price === ep && L.title !== "ENTRY") {
          title += " · at entry";            // e.g. a stop trailed to breakeven
        }
        const isEntry = !bareLines && !!(ep && L.price === ep && L.title === "ENTRY");
        // #74: ENTRY line shows its gap from the current price (trigger distance).
        const handle = candle.createPriceLine({ price: L.price, color: L.color, lineWidth: 1,
          lineStyle: LC.LineStyle.Dashed, axisLabelVisible: true, title: isEntry ? title + vsLive(L.price) : title });
        staticHandles.push(handle);
        if (isEntry) entryTags.push({ handle, price: L.price, base: title });
      });
    };
    const clearStaticLines = () => {
      staticHandles.forEach((h) => { try { candle.removePriceLine(h); } catch (_) {} });
      staticHandles = [];
      if (!d._vivek) entryTags.length = 0;   // the static ENTRY line's live tag went with it
    };
    drawStaticLines();

    // MOMENTUM: the Pine template's AUTO trade box. Same five lines the owner's
    // TradingView layout draws (Entry / SL / TP1-3), from Final_Top_Script.pine's
    // own maths -- NOT from vivek.py, which is a different system and is not
    // consulted here. Redrawn per timeframe, and every timeframe (4H included)
    // carries its OWN plan, recomputed on its own bars by momentumFallback's build().
    let momHandles = [];
    // The two shaded zones the template draws: entry->stop in red, entry->TP3
    // in the direction colour. Baseline series with a PRICE baseline, the same
    // mechanism the PhaseMap bands use, so the fill is a real band rather than
    // a line pretending to be one.
    let momRiskBand = null, momRewardBand = null, momAthLine = null;
    if (d._momentum) {
      const mkBand = (fill) => chart.addBaselineSeries({
        baseValue: { type: "price", price: 0 },
        topFillColor1: fill, topFillColor2: fill,
        bottomFillColor1: fill, bottomFillColor2: fill,
        topLineColor: "transparent", bottomLineColor: "transparent",
        lastValueVisible: false, priceLineVisible: false, crosshairMarkerVisible: false,
      });
      momRiskBand = mkBand(C("bearFill"));
      momRewardBand = mkBand(C("accentFill"));
    }
    // The box spans the signal bar to the right edge, as the Pine box does.
    // When the signal IS the last bar (age 0, the day it fires) that is a
    // one-point series, which Lightweight Charts silently draws as NOTHING:
    // every rung and both bands vanished on exactly the day the signal was
    // newest, while the footer said "Signal 0b ago" (REFINE200 #103). The box
    // then starts one bar earlier, so it shows from day one with the signal
    // bar inside it.
    function momBoxSpan(pl, cs) {
      if (!cs.length) return [null, null];
      let x0 = pl && pl.bar && pl.bar.time ? pl.bar.time : cs[0].time;
      const xN = cs[cs.length - 1].time;
      if (x0 >= xN && cs.length > 1) x0 = cs[cs.length - 2].time;
      return [x0, xN];
    }
    function paintMomentumZones(pl, cs) {
      if (!momRiskBand) return;
      if (!pl || !cs.length) { momRiskBand.setData([]); momRewardBand.setData([]); return; }
      const [t0, tN] = momBoxSpan(pl, cs);
      const span = (base, top) => {
        const lo = Math.min(base, top), hi = Math.max(base, top);
        return { lo, hi, rows: [{ time: t0, value: hi }, { time: tN, value: hi }] };
      };
      const risk = span(pl.entry, pl.stop);
      momRiskBand.applyOptions({ baseValue: { type: "price", price: risk.lo } });
      momRiskBand.setData(risk.rows);
      const rew = span(pl.entry, pl.tp3);
      momRewardBand.applyOptions({ baseValue: { type: "price", price: rew.lo } });
      momRewardBand.setData(rew.rows);
    }
    // ATH — the horizontal the template pins at the highest high it can see.
    function paintMomentumAth(ath, pl) {
      if (!d._momentum) return;
      if (momAthLine) { try { candle.removePriceLine(momAthLine); } catch (_) {} momAthLine = null; }
      if (!isFinite(ath)) return;
      // Q29: on a name near its highs the ATH and SL axis labels land on the
      // same strip and overlap. The SL is the actionable one, so ATH keeps its
      // LINE and gives up its axis label when the two are within 1.5%.
      const clash = pl && isFinite(pl.stop) && ath > 0 &&
        Math.abs(ath - pl.stop) / ath < 0.015;
      momAthLine = candle.createPriceLine({ price: ath, color: C("bullInk"), lineWidth: 1,
        lineStyle: LC.LineStyle.Solid, axisLabelVisible: !clash, title: "ATH" });
    }
    // Markers for a Momentum timeframe, for the price pane and the RSI pane.
    // `tCut` (REPLAY, REFINE200 #112) keeps only what was KNOWABLE at that
    // bar: a scored cross at its own bar; a divergence, and the scan's Rule A
    // pair, only once the right-hand pivot that confirms it has closed. Replay
    // used to clip the candles and leave these drawn from the whole series.
    function momRsiMarks(key, tCut) {
      // The Bear/Bull labels the owner's RSI+ pane carries, placed on the
      // RSI line at the divergence PIVOT -- the same bar the price pane
      // marks, so the two panes agree about when it happened. EVERY
      // divergence in the series, not just the newest one: the scan row
      // carries only the current hit; the pane is history, and a reader
      // judging whether this signal is worth anything needs to see how the
      // previous ones resolved. On the PIVOT bar (Pine's offset = -lbR), so
      // the tag sits where the divergence is drawn rather than confirmed.
      const cs = (tfs[key] || {}).candles || [];
      // P13: one tag per bar. Two divergences confirming on the same candle
      // rendered their labels on top of each other and read as "BeaBear" --
      // the same collision the cross labels have (P5).
      const taken = new Set();
      const mk = ((tfs[key] || {}).divs || []).map((dv) => {
        const b = cs[dv.pivot];
        if (!b || taken.has(b.time)) return null;
        if (tCut != null && !(cs[dv.confirm] && cs[dv.confirm].time <= tCut)) return null;
        taken.add(b.time);
        return {
          time: b.time,
          position: dv.bull ? "belowBar" : "aboveBar",
          color: dv.bull ? C("accent") : C("down"),
          shape: dv.bull ? "arrowUp" : "arrowDown",
          text: dv.bull ? "Bull" : "Bear",
        };
      }).filter(Boolean);
      mk.sort((a, b) => a.time - b.time);
      return mk;
    }
    function momPriceMarks(key, tCut) {
      // Rule A marks for THIS timeframe (only 1D carries any) PLUS the scored
      // cross labels the template writes on price: "+3 Bullish" / "-2 Bearish",
      // signed so the direction reads without the word. Set before
      // applyPmZones. Caveat, recorded in reviews/2026-09-23-sweep.md: when
      // ?pm=1 brings a PhaseMap record with a sweep/displacement,
      // applyPmZones re-seeds from tfs[key].markers (Rule A marks only) and
      // so drops these cross labels on that timeframe.
      // NARROW CHARTS (< 560px): "BULL DIV" -> "DIV", "confirmed" -> a tick,
      // and a cross reads as its signed score alone ("+2"), because on a
      // phone the words piled into each other and under the TP tags.
      const narrow = el.clientWidth > 0 && el.clientWidth < NARROW_CHART_PX;
      const SHORT_TXT = { "BULL DIV": "DIV", "BEAR DIV": "DIV", confirmed: "\u2713" };
      // The Rule A pair is shown only once its confirmation bar has closed.
      const ruleA = (tfs[key] || {}).markers || [];
      const confT = ruleA.reduce((m, x) => Math.max(m, x.time), -Infinity);
      const base = ((tCut == null || confT <= tCut) ? ruleA : []).map((m) =>
        (narrow && SHORT_TXT[m.text] ? Object.assign({}, m, { text: SHORT_TXT[m.text] }) : m));
      const cs = (tfs[key] || {}).candles || [];
      // P5 LABEL DIET. Every cross in five years carried a text label, so the
      // flat 2021-2024 tape wore a pile-up of them that no one will ever read
      // and that hid the bars underneath. Text is now written only inside the
      // opening window; older crosses keep their DOT, so the history is still
      // visible without the essay. One text per bar, so two crosses on one
      // candle cannot stack into "BeaBear".
      const from = cs.length >= MOM_VIEW_MIN_BARS ? momentumViewStart(cs) : 0;
      const tMin = cs[from] ? cs[from].time : -Infinity;
      const titled = new Set();
      for (const x of ((tfs[key] || {}).crosses || [])) {
        const b = cs[x.i];
        if (!b || (tCut != null && b.time > tCut)) continue;
        const inWindow = b.time >= tMin && x.score !== 0 && !titled.has(b.time);
        if (inWindow) titled.add(b.time);
        const signed = `${x.bull ? "+" : "-"}${x.score}`;
        base.push({
          time: b.time, position: x.bull ? "belowBar" : "aboveBar",
          color: x.bull ? C("accent") : C("down"),
          shape: "circle",
          text: inWindow ? (narrow ? signed : `${signed} ${x.bull ? "Bullish" : "Bearish"}`) : "",
        });
      }
      // setMarkers requires ascending unique times; a cross and a Rule A mark
      // can land on one bar, so sort and let the later one sit beside it.
      base.sort((a, b) => a.time - b.time);
      return base;
    }
    // `upto` (REPLAY, REFINE200 #112): draw the box and the ATH as they stood
    // at bar `upto` -- the Auto plan recomputed on the bars up to the scrub
    // point, the highest high those bars reached -- instead of today's, which
    // were drawn from bars the replay has not reached yet.
    function applyMomentumPlan(key, upto) {
      momHandles.forEach((h) => { try { chart.removeSeries(h); } catch (_) {} });
      momHandles = [];
      const tfNow = tfs[key] || {};
      const cs = upto ? (tfNow.candles || []).slice(0, upto) : (tfNow.candles || []);
      const pl = upto ? momentumPlan(cs, tfNow.mp) : tfNow.plan;
      d._replayPlan = upto ? (pl || null) : undefined;
      const ath = upto ? cs.reduce((m, b) => (b.high > m ? b.high : m), -Infinity) : tfNow.ath;
      paintMomentumZones(pl, cs);
      paintMomentumAth(ath, pl);
      // The size line and ⧉ Plan read these two, so BOTH are set on every
      // timeframe (REFINE200 #110): a TF with no Auto box used to leave
      // _activeTf on the previous TF while ⧉ Plan fell back to the 1D plan,
      // and "My size" was never recomputed on a switch at all.
      d._activeTf = key;
      if (!pl) {
        d._activeLevels = null;
        if (typeof d._recalcMySize === "function") d._recalcMySize();
        return;
      }
      // TV tags the box with the NAME only and lets the axis label carry the
      // price -- "SL | 6.762". The 5.0 habit of appending "+15.00% · 1.0R"
      // turns five clean tags into five sentences, and the R ladder is already
      // in the footer.
      // P2: TIME-BOUNDED. createPriceLine spans the entire x-axis, so a plan
      // anchored to a July cross drew its SL back across 2024 -- a level that
      // did not exist then, on bars it was never measured against. Each rung is
      // now a two-point line SERIES from the signal bar to the last bar, and
      // the axis tag rides the series' own last-value label.
      const [x0, xN] = momBoxSpan(pl, cs);
      const line = (price, color, label, weight) => {
        if (price == null || !isFinite(price) || x0 == null || xN == null) return;
        const ser = chart.addLineSeries({
          color, lineWidth: weight || 1, lineStyle: LC.LineStyle.Dashed,
          priceLineVisible: false, lastValueVisible: true, crosshairMarkerVisible: false,
          title: label,
        });
        ser.setData([{ time: x0, value: price }, { time: xN, value: price }]);
        momHandles.push(ser);
      };
      line(pl.stop, C("bearInk"), "SL", 2);
      line(pl.entry, C("neutral"), "ENTRY", 2);
      line(pl.tp1, C("bullInk"), "TP1", 2);
      line(pl.tp2, C("bullInk"), "TP2", 1);
      line(pl.tp3, C("bullInk"), "TP3", 1);
      // `dir` travels with the box: a TF's Auto plan can face the other way
      // from the Daily one that set the header (MPL: 1D LONG, 1W SHORT).
      d._activeLevels = { entry: pl.entry, stop: pl.stop, tp1: pl.tp1, tp2: pl.tp2, tp3: pl.tp3, rr: 3,
                          dir: pl.dir === 1 ? "LONG" : "SHORT" };
      if (typeof d._recalcMySize === "function") d._recalcMySize();
    }

    // VIVEK: per-timeframe trade levels (200 SMA · SL · Entry · TP1/2/3),
    // redrawn whenever the timeframe changes, plus the matching footer.
    let vkHandles = [];
    function applyVivekLevels(key) {
      const lv = (tfs[key] || {}).levels;
      if (!lv) return;
      vkHandles.forEach((h) => { try { candle.removePriceLine(h); } catch (_) {} });
      vkHandles = [];
      entryTags.length = 0;            // the previous TF's ENTRY line is gone
      const ep = lv.entry;
      // NARROW CHARTS (phones, < 560px): the bare name only. "200 SMA·D +1.90%
      // vs live" spanned over half a 322px plot and sat on the newest candles;
      // the axis tag still prints the price and the footer carries the
      // distances and the R ladder. Read once per timeframe paint.
      const bare = el.clientWidth > 0 && el.clientWidth < NARROW_CHART_PX;
      // POSITION VIEW: the ladder is the scanner's CURRENT plan for a name the
      // bot already holds, so it is not drawn -- the position's own lines are
      // (applyPlanView). The markers below still are: they mark what the scan
      // saw on this timeframe's bars, they are not a plan.
      const held = planView === "position";
      // weight: 2 = the actionable trade (SL/Entry/TP1), 1 = context/secondary.
      const line = (price, color, label, weight, dotted) => {
        if (held || price == null || !isFinite(price)) return;
        let t = label;
        if (bare) {
          // no suffix: see NARROW CHARTS above
        } else if (ep && ep > 0 && price !== ep) {
          const pct = (price - ep) / ep * 100;
          t += ` ${pct >= 0 ? "+" : ""}${pct.toFixed(2)}%`;
          const rd = lv.stop ? Math.abs(ep - lv.stop) : 0;
          if (rd > 0) t += ` · ${(Math.abs(price - ep) / rd).toFixed(1)}R`;
        }
        // #74: the ENTRY line carries its distance from the current price —
        // how far price must travel to arm the trade. (SL/TP above are
        // labelled entry-relative — that's the R ladder of the plan itself.)
        const isEntry = !bare && price === ep;
        const handle = candle.createPriceLine({ price, color, lineWidth: weight || 1,
          lineStyle: dotted ? LC.LineStyle.Dotted : LC.LineStyle.Dashed, axisLabelVisible: true,
          title: isEntry ? t + vsLive(price) : t });
        vkHandles.push(handle);
        if (isEntry) entryTags.push({ handle, price, base: t });
      };
      // Visual hierarchy: the trade ladder (SL/Entry/TP1) is loudest; the 200 SMA
      // and the further targets are secondary. Swing lines were dropped — the
      // structure markers already show them, so the chart stays clean.
      // The level is named for what it IS (smaLevelName): "SMA 86·W (proxy)"
      // where the scan had 86 weekly bars, "200 SMA·W" otherwise. A phone
      // keeps the bare name ("SMA 86·W"); the footer says proxy.
      const lvlLabel = smaLevelName(lv) + "·" + smaTfCode(key, !!(tfs[key] || {}).approx) +
        (smaProxyWin(lv) && !bare ? " (proxy)" : "");
      line(lv.level, C("sma200"), lvlLabel, 1, true);
      line(lv.stop,  C("bearInk"), "SL",    2);
      line(lv.entry, C("entry"), "ENTRY", 2);
      line(lv.tp1,   C("bullInk"), "TP1",   2);
      line(lv.tp2,   C("bullInk"), "TP2",   1);
      line(lv.tp3,   C("bullInk"), "TP3",   1);
      // Markers (200 SMA reaction + entry trigger) for this TF, from Python,
      // plus the open-position entry marker if there is one. Not during a
      // replay: the Position / Scan plan switch is the one repaint that can
      // land inside one, and the full list drew marks from after the scrub
      // point on the last replayed candle. rApply has cut them; applyTF puts
      // them back on the way out.
      if (typeof candle.setMarkers === "function" && !replayCtl.active) {
        const ivSec = key === "4H" ? 14400 : key === "1W" ? 604800 : 86400;
        const ms = ((tfs[key] || {}).markers || []).slice();
        const em = buildEntryMarker(entryEpoch, ivSec, posDir);
        if (em) { ms.push(em); ms.sort((a, b) => a.time - b.time); }
        candle.setMarkers(bareMarks(el, ms));
        // FLASH the bars where the system spoke (blue tint = VIVEK events)
        vkFlashes = ms.map((m) => ({ time: m.time, color: C("accentFill") }));
        setFlashes([...vkFlashes, ...pmFlashes]);
      }
      // The notes under the footer describe THESE bars (how they compare with
      // TradingView's, a short-history level), so they follow the timeframe in
      // both views -- before the position view's early return.
      renderTfNotes(d, key, tfs[key]);
      // Position view: the footer, the size line and ⧉ Plan stay the
      // position's (applyPlanView set them); only the timeframe name moves.
      if (held) { d._activeTf = key; return; }
      // Expose the active timeframe's plan so the size calc and the ⧉ Plan copy
      // use THIS TF's levels.
      d._activeLevels = lv;
      d._activeTf = key;
      renderVivekFooter(d, lv, key);
      // TOP100 #39 — the size on screen is derived from `entry - stop`, so the
      // two lines above just invalidated it. Recompute the OUTPUT LINE only:
      // calling wireSizeCalc again would rebuild host.innerHTML and destroy the
      // caret mid-keystroke of anyone typing their account size. Guarded because
      // a chart with no entry/stop hides the panel and never sets the hook.
      if (typeof d._recalcMySize === "function") d._recalcMySize();
    }

    // ── open-position context (the manual entry marker and the live box are
    //    gone) ─────────────────────────────────────────────────────────────────
    const SYM    = (d.symbol || symbol).toUpperCase();
    const posDir = (d.dir || "LONG").toLowerCase() === "short" ? "short" : "long";
    // The ▶ ENTRY arrow marked YOUR open manual position's fill bar. The manual
    // journal was removed 2026-09-21, so there is never one to mark;
    // buildEntryMarker returns null on a null epoch, which is the no-op.
    const entryEpoch = null;

    function legend(tf) {
      // UI100 #83 (2026-10-20): the line values on ONE line -- "SMA 10 1.611
      // 20 1.622 43 1.711 200 1.754" -- not a row per line stacked over the
      // chart's corner. A first word every line shares (SMA / EMA) prints once,
      // and the values drop the currency sign the price axis never shows; the
      // full name stays on each toggle's title.
      const word = (n) => String(n).split(" ")[0];
      const lead = tf.lines.length > 1 && /^(SMA|EMA)$/.test(word(tf.lines[0].name)) &&
        tf.lines.every((l) => word(l.name) === word(tf.lines[0].name)) ? word(tf.lines[0].name) : "";
      const smas = tf.lines.map((l) => {
        const last = l.data.length ? l.data[l.data.length - 1].value : null;
        const off = hiddenSmas.has(l.name);
        const label = lead ? String(l.name).slice(lead.length + 1) : l.name;
        // The dashed proxy line says what it is where its name is read (#55):
        // on its title, and as "(proxy)" beside the number -- in a span of its
        // own, which a phone drops so the values stay on one row (chart.css).
        const tip = `Tap to ${off ? "show" : "hide"} the ${esc(l.name)} line` + (l.proxy
          ? ": the average of the bars the scan had on this timeframe, which its level here was measured on" : "");
        const labelHtml = l.proxy && / \(proxy\)$/.test(label)
          ? `${esc(label.replace(/ \(proxy\)$/, ""))}<span class="cl-px"> (proxy)</span>` : esc(label);
        // #73: each SMA name is a toggle button — tap to hide/show its line.
        return `<span class="cl-item${off ? " is-off" : ""}"><button type="button" class="cl-name" ` +
          `data-sma="${esc(l.name)}" style="color:${l.color}" aria-pressed="${off ? "false" : "true"}" ` +
          `title="${tip}">${labelHtml}</button>` +
          `${last != null ? fmt(last) : ""}</span>`;
      }).join("");
      // VIVEK: a small key so the reaction dot, the entry-trigger arrow and the
      // volume colours are self-explanatory. The dot is named for the level
      // this timeframe's plan reacted at ("SMA 86" on a short-history proxy).
      const key = d._vivek
        ? `<span class="cl-key"><span style="color:var(--chart-ind-sma200)">● ${esc(smaLevelName(tf.levels))} reaction</span>` +
          `<span style="color:var(--green-ink)">▲ entry trigger</span>` +
          `<span style="color:var(--chart-vol-spike)">▮ vol ≥1.5×</span>` +
          `<span style="color:var(--green-ink)">▮ rising</span><span style="color:var(--red-ink)">▮ falling</span></span>`
        : "";
      const host = $("#chart-legend");
      host.innerHTML = `<span id="cl-ohlc" class="cl-ohlc"></span>` +
        `<span class="cl-lines">${lead ? `<span class="cl-lead">${lead}</span>` : ""}${smas}</span>` + key;
      // #73: (re)wire each name button to this render's toggle. onclick is
      // idempotent, so rebuilding the legend on every TF switch never stacks.
      host.querySelectorAll(".cl-name[data-sma]").forEach((btn) => {
        btn.onclick = () => toggleSma(btn.dataset.sma);
      });
    }
    // Candle readout on hover: O/H/L/C + the period's % move (vs the prior
    // close), coloured. Updates the legend slot as the crosshair moves.
    // Audit F3: a move that rounds to zero reads "0.00%" with no arrow (it
    // printed "▼ -0.00%"), and the FIRST bar of a timeframe -- which has no
    // prior close -- says that it is measured against its own open instead of
    // switching base silently under the prior-close reading.
    function updateOHLC(param) {
      const host = document.getElementById("cl-ohlc");
      if (!host) return;
      const bar = param && param.seriesData && param.seriesData.get(candle);
      if (!bar || bar.close == null || !param.time) { host.innerHTML = ""; return; }
      const cs = (tfs[curTF] && tfs[curTF].candles) || [];
      const ch = ohlcChange(cs, param.time, bar);
      const cur = d.currency_symbol || "";
      host.innerHTML =
        `<span class="ohlc-v">O ${fmt(bar.open, cur)}</span>` +
        `<span class="ohlc-v">H ${fmt(bar.high, cur)}</span>` +
        `<span class="ohlc-v">L ${fmt(bar.low, cur)}</span>` +
        `<span class="ohlc-v">C ${fmt(bar.close, cur)}</span>` +
        (ch ? `<b class="ohlc-chg ${ch.cls}"${ch.title ? ` title="${esc(ch.title)}"` : ""}>${ch.text}</b>` : "");
    }
    chart.subscribeCrosshairMove(updateOHLC);

    // ── forward date projection ────────────────────────────────────────────
    // Hover to the RIGHT of the last candle to see the rough calendar date that
    // spot maps to — extrapolated from the average bar spacing (so weekends /
    // holidays are baked in). Point at where you think price is headed and this
    // tells you roughly WHEN.
    const fc = document.createElement("div");
    fc.className = "ct-forecast"; fc.hidden = true;
    el.appendChild(fc);
    const projFmt = (sec) => {
      const dstr = barDateStr(sec, curTF, { weekday: "short", day: "numeric", month: "short", year: "numeric" });
      return curTF === "4H"
        ? dstr + " · " + barTimeStr(sec)
        : dstr;
    };
    function updateForecast(param) {
      const cs = (tfs[curTF] && tfs[curTF].candles) || [];
      if (!param || !param.point || param.time || cs.length < 3) { fc.hidden = true; return; }
      const ts = chart.timeScale();
      const lastI = cs.length - 1;
      const lastX = ts.logicalToCoordinate(lastI);
      if (lastX == null) { fc.hidden = true; return; }
      const bs = (ts.options && ts.options().barSpacing) || 6;
      const ahead = (param.point.x - lastX) / bs;          // bars past the last candle
      if (ahead < 0.5) { fc.hidden = true; return; }        // only in the future zone
      const n = Math.min(30, lastI);
      const avgSec = n > 0 ? (cs[lastI].time - cs[lastI - n].time) / n : 86400;
      const projSec = cs[lastI].time + ahead * (avgSec > 0 ? avgSec : 86400);
      const days = Math.max(1, Math.round((projSec - cs[lastI].time) / 86400));
      fc.innerHTML =
        `<span class="fc-date">🔮 ${projFmt(projSec)}</span>` +
        `<span class="fc-in">≈ ${days} day${days === 1 ? "" : "s"} out · +${Math.round(ahead)} bars</span>`;
      fc.hidden = false;
      const w = el.clientWidth;
      fc.style.left = Math.min(Math.max(param.point.x, 78), w - 78) + "px";
      fc.style.top  = Math.max(6, (param.point.y || 44) - 48) + "px";
    }
    chart.subscribeCrosshairMove(updateForecast);

    function applyTF(key) {
      const tf = tfs[key]; if (!tf) return;
      if (replayCtl.active) replayCtl.abort();   // TF switch ends a replay silently
      curTF = key;
      renderTfVenue(d, key);
      shownTF = key;
      drawClear();                    // wipe the canvas state for the old TF…
      drawRestore();                  // …then load this TF's SAVED drawings (persistent)
      candle.setData(tf.candles);
      vol.setData(tf.volume);
      // Timeframes can carry DIFFERENT line counts (a thin 4H/3D/W history has
      // no SMA-200). Grow the series pool on demand and CLEAR every series the
      // new TF doesn't use — a stale line from the previous TF would otherwise
      // ghost across the chart and stretch the time axis (the "fucked 4H" bug).
      while (lineSeries.length < tf.lines.length) {
        const l = tf.lines[lineSeries.length];
        lineSeries.push(chart.addLineSeries({
          color: l.color, lineWidth: l.name === "SuperTrend" ? 1.5 : 2, lineStyle: lineStyleOf(l),
          priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
        }));
      }
      lineSeries.forEach((s, i) => {
        const l = tf.lines[i];
        if (l) {
          s.applyOptions({ color: l.color, lineStyle: lineStyleOf(l), visible: !hiddenSmas.has(l.name) });
          s.setData(l.data);
        } else { s.setData([]); }
      });

      // Momentum histogram + squeeze on/off markers under the price bars
      if (momSeries) momSeries.setData(tf.histogram || []);
      if (tf.squeeze_dots && typeof candle.setMarkers === "function") {
        // squeeze_dots has been [] since the scalp scan's static JSON was
        // retired (barsToTF); the live squeeze marks come from computeScalp
        // (setMarks). Only the entry marker is left to draw here.
        const em = buildEntryMarker(entryEpoch, 3600, posDir);
        candle.setMarkers(em ? [em] : []);
      }
      chart.timeScale().fitContent();
      // MOMENTUM first paint, on EVERY timeframe (P1). Runs AFTER fitContent
      // so the fallback is the shared behaviour: too few bars to window (a
      // young listing) and the chart simply fits what it has rather than
      // padding empty history.
      let momView = null;
      if (d._momentum) {
        const cs = (tfs[key] || {}).candles || [];
        if (cs.length >= MOM_VIEW_MIN_BARS) {
          momView = {
            from: momentumViewStart(cs),
            to: cs.length - 1 + 6,       // + rightOffset, so the last bar is not flush
          };
        }
      }
      // ...and a chart asked for a timeframe, on that one (askedView). Nothing else.
      const view = d._momentum ? momView : askedView(key, tf.candles.length);
      if (view) {
        try { chart.timeScale().setVisibleLogicalRange(view); }
        catch (_) { /* a refused range must never cost the chart */ }
      }
      legend(tf);
      if (d._vivek) {
        applyVivekLevels(key);               // re-read trade levels for this timeframe
        // Prominent notice on a reference timeframe (a 4H/3D view that borrowed
        // the Daily plan because the row has no plan of its own): the candles
        // are real, but the trade levels are the Daily plan's, so users aren't
        // misled.
        if (tfNotice) {
          const isRef = (tfs[key] || {}).approx;
          if (isRef) {
            const nm = key === "3D" ? "3-Day (3D)" : key;
            tfNotice.textContent =
              `${nm} view — trade levels shown are from the Daily plan (no separate ${key} plan yet). ` +
              `${nm} candles & SMAs are real.`;
          }
          // ...and only while that borrowed plan is what is drawn: in
          // position view the lines are the book's, not the Daily plan's.
          tfNotice.hidden = !isRef || planView === "position";
        }
      }
      if (d._momentum) {
        // SHIFT 3: HOW MUCH HISTORY IS ACTUALLY LOADED, per timeframe. The
        // first paint deliberately crops to the live move (P1), so a reader
        // cannot tell from the canvas whether the rest exists or was never
        // fetched. The chip states it: "1265 daily bars loaded" vs "312 4H
        // bars". It reports the SERIES, not the window.
        const barsChip = document.querySelector(".mom-bars");
        const nBars = ((tfs[key] || {}).candles || []).length;
        if (barsChip) {
          const unit = key === "4H" ? "4H" : key === "1W" ? "weekly" : key === "3D" ? "3-day" : "daily";
          barsChip.textContent = nBars ? `${nBars} ${unit} bars` : "";
          barsChip.hidden = !nBars;
        }
        // Panes follow the timeframe; a TF with no panes clears them rather
        // than leaving the Daily's series under a weekly chart.
        const pn = (tfs[key] || {}).panes || null;
        if (macdHistS) macdHistS.setData(pn ? pn.macdHist : []);
        if (macdLineS) macdLineS.setData(pn ? pn.macd : []);
        if (macdSigS) macdSigS.setData(pn ? pn.macdSignal : []);
        if (rsiSigS) rsiSigS.setData(pn ? pn.rsiSignal : []);
        if (rsiS) {
          rsiS.setData(pn ? pn.rsi : []);
          if (typeof rsiS.setMarkers === "function") rsiS.setMarkers(momRsiMarks(key));
        }
        applyMomentumPlan(key);
        renderMomentumFooter(d, key);       // the box changes per timeframe
        // Nap audit 2026-09-23: the view goes on ALL THREE charts, and only
        // once every series holds this timeframe's bars. It used to be set on
        // the price chart alone, BEFORE the MACD/RSI panes were fed, so the
        // panes' previous-timeframe range (Daily bar indices ~2100-2360 against
        // a 914-bar 4H series) synced back over it: every TF switch opened on
        // a stale window (ELS 4H showed Oct-Nov 2025, 3D showed 2021).
        if (momView) {
          [chart, ...subCharts].forEach((c) => {
            try { c.timeScale().setVisibleLogicalRange(momView); } catch (_) { /* never cost the chart */ }
          });
        }
        alignPaneScales();
      }
      if (d._momentum && typeof candle.setMarkers === "function") candle.setMarkers(momPriceMarks(key));
      applyPmZones(key);                     // PhaseMap bands ride every timeframe
      applyShade(key);                       // #9: session / weekend banding
      rsApply(key);                          // #8: re-map the RS overlay to this TF
    }

    // On-chart notice for reference timeframes (4H / 3D) — pinned over the candles.
    const tfNotice = d._vivek ? Object.assign(document.createElement("div"), {
      className: "tf-notice", hidden: true,
    }) : null;
    if (tfNotice) { el.style.position = "relative"; el.appendChild(tfNotice); }
    // MOMENTUM caption — always on, never dismissible. The box on this chart is
    // the Pine template's Auto plan (momentumPlan, run per timeframe), not a
    // 5.0 plan, and a reader cannot tell the two apart from the lines alone;
    // this says whose plan it is on every chart.
    // textContent, not innerHTML: it is a fixed string but the habit is the
    // point (escaping.test.js pins the family).
    // P6: the caption lives in the HEADER strip, not as a chip floating over
    // the candles. On the plot it covered bars and read as chart furniture; in
    // the header it reads as what it is, a statement about the page.
    // UI100 #79/#86 (2026-10-20): .ct-chips moved under the chart, so the
    // caption is the header's own last item -- on a phone a short line of its
    // own under the one-line header, never behind the ⋯ tap (saying whose plan
    // this is is the claim the mode exists to make). The bars-loaded count is
    // a quieter fact and joins the ⋯ group.
    if (d._momentum) {
      const host = document.querySelector(".chart-top");
      const extra = document.getElementById("ct-extra") || host;
      if (host && !host.querySelector(".mom-caption")) {
        const cap = document.createElement("span");
        cap.className = "mom-caption";
        cap.textContent = MOM_CAPTION;
        host.appendChild(cap);
      }
      if (extra && !extra.querySelector(".mom-bars")) {
        const b = document.createElement("span");
        b.className = "mom-bars";
        b.title = "Bars loaded for this timeframe. The first paint crops to the " +
          "live move — pan left to reach all of them.";
        b.hidden = true;
        extra.appendChild(b);
      }
    }

    const toggle = $("#tf-toggle");
    // Live Binance feed only for genuine crypto (by asset_type) — commodities and
    // stocks in the scalp universe stay on static scan data. VIVEK is a daily-200
    // SMA swing view, so it never switches into the intraday scalp stream (which
    // would recompute the BB/KC/EMA9/21 overlays we deliberately don't want here).
    // Same carve-out for a held journal position (_heldPlan) and a PhaseMap-only
    // chart (_pm): both already fetched real Daily/3D/Weekly/4H history above
    // (pmOnlyFallback / heldPlanFallback) specifically so it could be shown —
    // forcing the 15M/30M/1H live stream here discarded all of it and was the
    // reason a crypto position's chart never opened on Daily (2026-08-20).
    // `_momentum` too (REFINE200 #104, found on the way): a crypto Momentum
    // chart built its own D / 3D / W / 4H Auto plans and panes, and this line
    // then threw them away for the 15M / 30M / 1H scalp stream -- the panes
    // sat empty and the Momentum box never drew.
    const pair = (!d._vivek && !d._heldPlan && !d._pm && !d._momentum &&
                  (d.asset_type === "crypto" || market === "crypto")) ? cryptoPair(SYM) : null;
    const liveCtx = { chart, candle, vol, lineSeries, momSeries, posDir, entryEpoch, shadeSeries };
    wirePng(chart, d, () => curTF);   // #76: PNG export needs the live chart handle

    if (pair) {
      // Crypto → live intraday timeframes streamed from Binance (15M / 30M / 1H).
      renderBarsAsOf(false);                        // these candles ARE live: no stamp
      curTF = "1H";
      if (tfs["1H"]) applyTF("1H");                 // instant paint while REST loads
      const live = makeLive(d, pair, liveCtx);
      live.start();
      toggle.innerHTML = LIVE_TF_ORDER.map((k) =>
        `<button class="tf-btn${k === "1H" ? " is-active" : ""}" data-tf="${k}">${k}</button>`).join("");
      toggle.querySelectorAll(".tf-btn").forEach((b) => b.addEventListener("click", () => {
        toggle.querySelectorAll(".tf-btn").forEach((x) => x.classList.toggle("is-active", x === b));
        live.switchTo(b.dataset.tf);
      }));
    } else {
      // Everything else → the multi-timeframe bars the fallback already loaded
      // (live history; plans from the scan row).
      toggle.innerHTML = available.map((k) =>
        `<button class="tf-btn${k === curTF ? " is-active" : ""}" data-tf="${k}"` +
        `${tfTitle(k, tfs[k], d._momentum) ? ` title="${esc(tfTitle(k, tfs[k], d._momentum))}"` : ""}>${TF_LABEL[k]}</button>`).join("");
      const selectTF = (key) => {
        if (!tfs[key]) return;
        toggle.querySelectorAll(".tf-btn").forEach((x) => x.classList.toggle("is-active", x.dataset.tf === key));
        applyTF(key);
      };
      // VIVEK: a read-only "setups across timeframes" read that surfaces which
      // TF(s) have a live setup for this ticker (armed / entry / R:R / MTF
      // confluence) -- on the setup line and on each timeframe button.
      if (d._vivek) renderTFSetups(tfs, toggle);
      toggle.querySelectorAll(".tf-btn").forEach((b) =>
        b.addEventListener("click", () => selectTF(b.dataset.tf)));
      applyTF(curTF);
      // Poll a live (~15-min delayed) quote so the header price isn't frozen at
      // the last scan close. Covers ASX / NASDAQ stocks and scalp index /
      // commodity instruments (NAS100, US30, GOLD, SILVER, OIL).
      startStockLive(d, SYM);
      // ...while the candles under it stay as loaded: say when that was (#61).
      // Re-read on each quote tick, so the stamp gains its day once the page
      // has been open past Melbourne midnight; it writes only on a change.
      renderBarsAsOf(true);
      onLiveTick(() => renderBarsAsOf(true));
    }

    // ── CLAUDE'S POSITION LINES, on every entry route (see positionPlan) ─────
    // Price lines on the candle series, so they ride every timeframe and a
    // replay untouched. The BOT ENTRY tag keeps its own live-distance list:
    // applyVivekLevels empties entryTags on each timeframe paint.
    let posHandles = [];
    const posTags = [];
    onLiveTick(() => posTags.forEach((t) => {
      try { t.handle.applyOptions({ title: t.base + vsLive(t.price) }); } catch (_) { /* line gone */ }
    }));
    const clearPosLines = () => {
      posHandles.forEach((h) => { try { candle.removePriceLine(h); } catch (_) {} });
      posHandles = [];
      posTags.length = 0;
    };
    const drawPosLines = () => {
      clearPosLines();
      const bare = el.clientWidth > 0 && el.clientWidth < NARROW_CHART_PX;
      // The stop is created LAST, so it is the line left showing where a
      // trail sits exactly on the entry (a breakeven stop after TP1).
      const lines = positionLines(posPlan);
      lines.slice(1).concat(lines.slice(0, 1)).forEach((L) => {
        const base = positionLineTitle(L, posPlan, bare);
        const live = !bare && L.key === "entry";
        const handle = candle.createPriceLine({ price: L.price, color: C(L.token), lineWidth: L.weight,
          lineStyle: LC.LineStyle.Solid, axisLabelVisible: true, title: live ? base + vsLive(L.price) : base });
        posHandles.push(handle);
        if (live) posTags.push({ handle, price: L.price, base });
      });
    };
    // The plan this route drew of its own, as the switch names it; null where
    // there is none to switch to (a plain chart) or it IS the position (a
    // journal link). Momentum is null on purpose: the Auto box is that lens's
    // whole subject, so there the BOT lines are drawn beside it and nothing
    // of the lens is replaced.
    const lensPlan = d._momentum || d._heldPlan ? null
      : d._vivek ? { name: "Scan plan", what: "the scanner's current plan" }
      : !(d.entry != null && d.stop != null) ? null
      : d._pm ? { name: "PhaseMap plan", what: "PhaseMap's zone plan" }
      : mode === "spec" ? { name: "Specs plan", what: "the Specs row's plan" }
      : { name: "Scan plan", what: "the scanner's current plan" };
    // The switch: two buttons after Claude's position on the setup line. The
    // position is the lit one; the lens's plan is the quiet one beside it.
    const paintPlanSwitch = () => {
      if (!posPlan || !lensPlan) { setLinePart("csl-plan", "", ""); return; }
      const held = planView === "position";
      // The buttons are rebuilt on each paint: a keyboard press must not lose
      // its place, so focus goes back to the lit button when it was in here.
      const was = document.querySelector(".csl-plan");
      const refocus = !!(was && was.contains(document.activeElement));
      const btn = (view, on, label, title) =>
        `<button type="button" class="csl-pv${on ? " is-on" : ""}" data-view="${view}" aria-pressed="${on}" ` +
        `title="${esc(title)}">${esc(label)}</button>`;
      setLinePart("csl-plan", "",
        `<span class="csl-pv-lbl">Lines</span>` +
        btn("position", held, "Position", "Claude's position from the bot book: its entry, its live stop and the targets left") +
        btn("lens", !held, lensPlan.name, `${lensPlan.what.charAt(0).toUpperCase()}${lensPlan.what.slice(1)} for this name, not the position`),
        true);
      const line = document.getElementById("ct-setline");
      const me = line && line.querySelector(".csl-plan");
      if (!me) return;
      me.setAttribute("role", "group");
      me.setAttribute("aria-label", "Which plan's lines the chart draws");
      const banner = line.querySelector(".csl-pos");
      if (banner && banner.nextSibling !== me) banner.after(me);
      me.onclick = (e) => {
        const b = e.target && e.target.closest ? e.target.closest(".csl-pv") : null;
        if (!b || b.dataset.view === planView) return;
        planViewPick = b.dataset.view;
        applyPlanView(planViewPick);
      };
      if (refocus) { const lit = me.querySelector(".csl-pv.is-on"); if (lit) lit.focus(); }
    };
    function applyPlanView(view) {
      planView = posPlan && view === "position" ? "position" : "lens";
      const held = planView === "position";
      if (held) drawPosLines(); else clearPosLines();
      if (d._momentum) return;
      if (d._vivek) applyVivekLevels(curTF);   // the ladder and its footer follow the view
      else { clearStaticLines(); if (!held) { drawStaticLines(); footer(d); } }
      if (held) {
        renderPositionFooter(d, posPlan, lensPlan);
        // What "My size" and ⧉ Plan read: the trade as FILLED (the stop as
        // taken, so a trailed stop cannot size a position off zero risk).
        const tp = (k) => { const t = posPlan.tps.find((x) => x.key === k); return t ? t.price : null; };
        d._activeLevels = { entry: posPlan.entry, stop: posPlan.taken, tp1: tp("tp1"), tp2: tp("tp2"), tp3: tp("tp3"),
                            rr: posPlan.rr, dir: posPlan.dir, grade: posPlan.grade, tag: "Bot position, as taken" };
        if (typeof d._recalcMySize !== "function") wireSizeCalc(d);   // a chart with no plan of its own hid it
      } else if (!d._vivek) {
        d._activeLevels = undefined;           // back to the route's own top-level plan
      }
      // The chips are the LENS's read of the name: under the position's own
      // numbers they described another trade ("WATCHING (no trigger)" beneath a
      // LONG with TP1 banked, "CLEAN REACTION" of a SHORT the scan now reads).
      // They go with the lens's plan. PhaseMap's stay -- its zones are still
      // drawn, and ILLIQUID / HALT RISK must not drop out -- named as its own
      // (chart.css), because STALLED beside a position reads as the journal's.
      const chips = $("#ct-chips");
      if (chips) { chips.hidden = held && !d._pm; chips.classList.toggle("is-pm", held && !!d._pm); }
      // The scan's read on the setup line goes with its plan too ("D armed ·
      // R:R 4.88" over a position whose own panel says 1.29). It keeps its
      // ROOM on the line: where it wraps onto a row of its own (9 of 39 held
      // names at 360px), taking it out would move the chart 18px on each tap.
      const read = document.querySelector(".csl-mtf");
      if (read) read.style.visibility = held ? "hidden" : "";
      if (tfNotice) tfNotice.hidden = held || !(tfs[curTF] || {}).approx;
      if (typeof d._recalcMySize === "function") d._recalcMySize();
      paintPlanSwitch();
    }
    // The book says whether this name is held: the banner's own request, so
    // it costs nothing, and it never holds up the first paint -- the lens's
    // plan draws, then the position takes over when the answer is in (before
    // the first frame when the book was already read). A render that has
    // been torn down ignores the answer.
    let posAlive = true;
    onRenderTeardown(() => {
      posAlive = false; clearPosLines(); setLinePart("csl-plan", "", "");
      const chips = $("#ct-chips");            // static markup: the next render starts with it showing
      if (chips) { chips.hidden = false; chips.classList.remove("is-pm"); }
    });
    function adoptPosition(row) {
      if (!posAlive) return;
      const pp = positionFor(d, row);
      if (!pp) return;
      posPlan = pp;
      applyPlanView(planViewPick === "lens" && lensPlan ? "lens" : "position");
    }
    if (market !== "scalp") botPositionHere().then(adoptPosition).catch(() => { /* the lens's own plan stays drawn */ });

    // Fix-10 #4: ⧉ Plan — copy the ACTIVE timeframe's plan as pasteable text.
    const planBtn = $("#cf-plan");
    if (planBtn) planBtn.onclick = async () => {
      const noPlanHere = !!d._activeTf && d._activeLevels === null;
      const lv = d._activeLevels || { entry: d.entry, stop: d.stop, tp1: d.tp1, tp2: d.tp2, tp3: d.tp3, rr: d.rr };
      if (noPlanHere || lv.entry == null) {
        planBtn.textContent = noPlanHere ? `— no plan on ${d._activeTf}` : "— no plan";
        setTimeout(() => { planBtn.textContent = "⧉ Plan"; }, 1400);
        return;
      }
      const c = d.currency_symbol || "";
      const f = (v) => (v == null || !isFinite(v)) ? "—" : fmt(v, c);
      // Named for what it is, no disclaimer (owner ruling 2026-09-28), and no
      // empty "· ·" slot when the chart has no grade.
      // A plan that names itself (Claude's position) carries its own tag and
      // the grade it was TAKEN at, not the scan's grade for the name now.
      const tag = [lv.tag || `${d._activeTf || curTF} ${d._momentum ? "Auto plan" : "plan"}`,
        lv.tag ? lv.grade : d.grade, "Vivek 5.0"]
        .filter(Boolean).join(" · ");
      const txt = `${SYM} ${(lv.dir || d.dir || "LONG").toUpperCase()} — entry ${f(lv.entry)} · SL ${f(lv.stop)} · ` +
        `TP1 ${f(lv.tp1)} / TP2 ${f(lv.tp2)} / TP3 ${f(lv.tp3)} · R:R ${(+lv.rr || 0).toFixed(2)} (${tag})`;
      try { await navigator.clipboard.writeText(txt); planBtn.textContent = "✓ Copied"; }
      catch (_) { planBtn.textContent = "✗ Blocked"; }
      setTimeout(() => { planBtn.textContent = "⧉ Plan"; }, 1600);
    };

    // ── Drawing tools + measure + eraser ─────────────────────────────────────
    // Saved per ticker + timeframe in localStorage (see "persistence" below).
    // Points are anchored to chart coordinates so they track pan/zoom; a
    // timeframe switch swaps in that timeframe's saved set.
    initDrawing();
    const alertsApi = initAlerts();   // UX-20 #4: tap-to-set price alert lines
    initReplay();                     // UX-20 #7: bar-by-bar setup replay
    initCompare();                    // UX-20 #8: relative-strength overlay
    // UI100 #84 (2026-10-20): the phone's ✏ tools button docks at the end of
    // the timeframe row. Fixed to the screen corner it sat on the text under
    // the chart at every scroll position. Re-docked on every render, because
    // the row's buttons are rebuilt above.
    const fab = window.__ctSheet && window.__ctSheet.fab;
    if (fab && toggle) toggle.appendChild(fab);

    const ro = new ResizeObserver(() => {
      chart.applyOptions({ width: el.clientWidth, height: el.clientHeight });
      drawRedraw();
    });
    ro.observe(el);
    onRenderTeardown(() => ro.disconnect());   // render() is re-entrant (#80)

    // THEME SYNC: a 'vivek:theme' event on document re-reads the tokens and
    // re-applies them to every live chart instance (the price chart and the
    // Momentum sub-panes) and series, in place -- no re-render, no lost zoom.
    // Colours baked into built data (volume bars, indicator lines, the MACD
    // histogram) are swapped token for token by retintColors; the series on
    // screen are re-coloured, and the volume/histogram data repainted unless
    // a replay is cutting them (its next step repaints with the new colours).
    const reapplyChartTheme = () => {
      const prev = THEME || chartTheme();
      const next = chartTheme();
      THEME = next;
      const fr = chartFrameOpts(next);
      [chart].concat(subCharts).forEach((c) => { try { c.applyOptions(fr); } catch (_) {} });
      try { candle.applyOptions(candleColorOpts(next)); } catch (_) {}
      [[macdLineS, "macdLine"], [macdSigS, "macdSignal"], [rsiS, "rsi"], [rsiSigS, "rsiSignal"]]
        .forEach(([ser, k]) => { if (ser) { try { ser.applyOptions({ color: next[k] }); } catch (_) {} } });
      retintColors(tfs, prev, next);
      const tf = tfs[curTF];
      if (!tf) return;
      lineSeries.forEach((ser, i) => {
        const l = tf.lines && tf.lines[i];
        if (l) { try { ser.applyOptions({ color: l.color }); } catch (_) {} }
      });
      if (!replayCtl.active && !pair) {
        try { vol.setData(tf.volume || []); } catch (_) {}
        if (macdHistS && tf.panes) { try { macdHistS.setData(tf.panes.macdHist || []); } catch (_) {} }
      }
    };
    document.addEventListener("vivek:theme", reapplyChartTheme);
    onRenderTeardown(() => document.removeEventListener("vivek:theme", reapplyChartTheme));

    function initDrawing() {
      const cur = d.currency_symbol || "";
      const tools = $("#draw-tools");
      const canvas = document.createElement("canvas");
      canvas.className = "draw-layer";
      el.style.position = "relative";
      el.appendChild(canvas);   // removed with the render (L4, the chart teardown)
      // Relocate the drawing tools into the timeframe pill row for one clean
      // control strip, instead of a floating overlay. On phones the UX #7
      // bottom sheet owns the tools instead — don't steal them back from it.
      if (tools) {
        tools.hidden = false;
        const tgl = $("#tf-toggle");
        const inSheet = !!document.getElementById("ct-sheet");
        if (tgl && tools.parentNode !== tgl && !inSheet) { tools.classList.add("in-toggle"); tgl.appendChild(tools); }
      }
      // Floating stats label for the measure tool (price Δ, %, bars, time).
      const measureLabel = Object.assign(document.createElement("div"), { className: "measure-label" });
      el.appendChild(measureLabel);

      const ts = chart.timeScale();
      let tool = "cursor";            // cursor | trend | hline | alert | measure | erase
      let drawings = [];              // {type:'trend', a, b} | {type:'hline', price}
      let pending = null;             // first point of a trendline in progress
      let hover = null;               // live cursor point {x,y,logical,price}
      let measure = null;             // locked measurement {a, b}
      let measureDrag = null;         // {a} while dragging out a measurement
      let eraseIdx = -1;              // drawing under the cursor in erase mode

      const setPE = () => { canvas.style.pointerEvents = tool === "cursor" ? "none" : "auto"; };

      function sizeCanvas() {
        const r = el.getBoundingClientRect();
        const dpr = window.devicePixelRatio || 1;
        canvas.width = Math.max(1, Math.round(r.width * dpr));
        canvas.height = Math.max(1, Math.round(r.height * dpr));
        canvas.style.width = r.width + "px";
        canvas.style.height = r.height + "px";
        const ctx = canvas.getContext("2d");
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      }

      const xOf = (logical) => { const x = ts.logicalToCoordinate(logical); return x == null ? null : x; };
      const yOf = (price) => { const y = candle.priceToCoordinate(price); return y == null ? null : y; };

      // ── time helpers (for the measure tool's bar/day span) ──────────────────
      const PER_BAR_DAYS = { "1H": 1 / 24, "4H": 4 / 24, "1D": 1, "3D": 3, "1W": 7, "1M": 30, "3M": 91 };
      const timeAtLogical = (logical) => {
        const c = (tfs[curTF] && tfs[curTF].candles) || [];
        const i = Math.round(logical);
        return (i >= 0 && i < c.length) ? c[i].time : null;
      };
      function spanText(aLog, bLog) {
        const bars = Math.abs(Math.round(bLog - aLog));
        const t1 = timeAtLogical(aLog), t2 = timeAtLogical(bLog);
        const days = (t1 != null && t2 != null) ? Math.abs(t2 - t1) / 86400
                                                : bars * (PER_BAR_DAYS[curTF] || 1);
        let span;
        if (days < 1) span = `${Math.max(1, Math.round(days * 24))}h`;
        else if (days < 60) span = `${Math.round(days)}d`;
        else if (days < 365) span = `${Math.round(days / 7)}w`;
        else span = `${(days / 365).toFixed(1)}y`;
        return `${bars} bar${bars === 1 ? "" : "s"} · ${span}`;
      }
      // Time at a logical index, EXTRAPOLATED past the last bar (avg bar spacing)
      // so a measurement dragged into the future still gets a projected date.
      function timeAtLogicalExt(logical) {
        const c = (tfs[curTF] && tfs[curTF].candles) || [];
        if (!c.length) return null;
        const i = Math.round(logical), lastI = c.length - 1;
        if (i >= 0 && i <= lastI) return c[i].time;
        const n = Math.min(30, lastI);
        const avg = n > 0 ? (c[lastI].time - c[lastI - n].time) / n : 86400;
        return (i > lastI ? c[lastI].time + (logical - lastI) * avg
                          : c[0].time + logical * avg);
      }
      const fmtDT = (sec) => {
        if (sec == null) return "—";
        const d = barDateStr(sec, curTF, { day: "numeric", month: "short", year: "2-digit" });
        return (curTF === "4H" || curTF === "1H")
          ? d + " " + barTimeStr(sec)
          : d;
      };
      // "Jun 12 '26 → 15 Aug '26" for the two endpoints, earliest first.
      function datesText(aLog, bLog) {
        const [lo, hi] = aLog <= bLog ? [aLog, bLog] : [bLog, aLog];
        return `${fmtDT(timeAtLogicalExt(lo))} → ${fmtDT(timeAtLogicalExt(hi))}`;
      }

      // ── hit-testing (for the eraser) ────────────────────────────────────────
      function segDist(px, py, x1, y1, x2, y2) {
        const dx = x2 - x1, dy = y2 - y1, L2 = dx * dx + dy * dy;
        let t = L2 ? ((px - x1) * dx + (py - y1) * dy) / L2 : 0;
        t = Math.max(0, Math.min(1, t));
        return Math.hypot(px - (x1 + t * dx), py - (y1 + t * dy));
      }
      function distToDrawing(d2, px, py) {
        if (d2.type === "hline") { const y = yOf(d2.price); return y == null ? Infinity : Math.abs(py - y); }
        const x1 = xOf(d2.a.logical), y1 = yOf(d2.a.price), x2 = xOf(d2.b.logical), y2 = yOf(d2.b.price);
        if (x1 == null || y1 == null || x2 == null || y2 == null) return Infinity;
        return segDist(px, py, x1, y1, x2, y2);
      }
      function nearestDrawing(px, py) {
        let best = -1, bd = 9;        // 9px hit radius
        drawings.forEach((d2, i) => { const dd = distToDrawing(d2, px, py); if (dd < bd) { bd = dd; best = i; } });
        return best;
      }

      // ── the TradingView-style measurement box + stats label ─────────────────
      function drawMeasure(ctx, a, b) {
        const x1 = xOf(a.logical), y1 = yOf(a.price), x2 = xOf(b.logical), y2 = yOf(b.price);
        if (x1 == null || y1 == null || x2 == null || y2 == null) { measureLabel.style.display = "none"; return; }
        const up = b.price >= a.price, col = up ? C("bullInk") : C("bearInk");
        const left = Math.min(x1, x2), right = Math.max(x1, x2), top = Math.min(y1, y2), bot = Math.max(y1, y2);
        ctx.save();
        ctx.fillStyle = up ? C("bullFill") : C("bearFill");
        ctx.fillRect(left, top, right - left, bot - top);
        ctx.strokeStyle = col; ctx.lineWidth = 1.5; ctx.setLineDash([4, 3]);
        ctx.strokeRect(left, top, Math.max(1, right - left), Math.max(1, bot - top));
        // a vertical arrow down the middle showing the price travel direction
        const mx = (x1 + x2) / 2;
        ctx.setLineDash([]); ctx.beginPath(); ctx.moveTo(mx, y1); ctx.lineTo(mx, y2); ctx.stroke();
        ctx.restore();
        // stats label, centred on the box, on the far side of the move
        const delta = b.price - a.price, pct = a.price ? delta / a.price * 100 : 0;
        measureLabel.style.display = "block";
        measureLabel.style.borderColor = col; measureLabel.style.color = col;
        measureLabel.style.left = ((left + right) / 2) + "px";
        measureLabel.style.top = (up ? top - 8 : bot + 8) + "px";
        measureLabel.style.transform = `translate(-50%, ${up ? "-100%" : "0"})`;
        measureLabel.innerHTML =
          `<div class="ml-price">${fmtSignedPct(pct)} <span>${delta < 0 ? "-" : "+"}${fmt(Math.abs(delta), cur, a.price)}</span></div>` +
          `<div class="ml-time">${spanText(a.logical, b.logical)}</div>` +
          `<div class="ml-dates">${datesText(a.logical, b.logical)}</div>`;
      }

      function redraw() {
        const ctx = canvas.getContext("2d");
        const w = canvas.width / (window.devicePixelRatio || 1);
        const h = canvas.height / (window.devicePixelRatio || 1);
        ctx.clearRect(0, 0, w, h);
        const seg = (x1, y1, x2, y2) => { ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke(); };
        drawings.forEach((d2, i) => {
          const hot = (i === eraseIdx && (tool === "erase" || tool === "cursor"));   // erase target
          ctx.strokeStyle = hot ? C("bearInk") : C("draw");
          ctx.lineWidth = hot ? 2.5 : 1.5;
          if (d2.type === "hline") {
            const y = yOf(d2.price); if (y == null) return;
            ctx.setLineDash([5, 4]); seg(0, y, w, y); ctx.setLineDash([]);
          } else {
            const x1 = xOf(d2.a.logical), y1 = yOf(d2.a.price), x2 = xOf(d2.b.logical), y2 = yOf(d2.b.price);
            if (x1 == null || y1 == null || x2 == null || y2 == null) return;
            seg(x1, y1, x2, y2);
          }
        });
        ctx.lineWidth = 1.5; ctx.strokeStyle = C("draw");
        // live preview of the trendline being drawn
        if (tool === "trend" && pending && hover) {
          const x1 = xOf(pending.logical), y1 = yOf(pending.price);
          if (x1 != null && y1 != null) {
            ctx.setLineDash([3, 3]); ctx.strokeStyle = C("neutral");
            seg(x1, y1, hover.x, hover.y); ctx.setLineDash([]); ctx.strokeStyle = C("draw");
          }
        }
        // measurement: the dragging preview, else the locked one
        if (measureDrag && hover && hover.logical != null && hover.price != null) {
          drawMeasure(ctx, measureDrag.a, { logical: hover.logical, price: hover.price });
        } else if (measure) {
          drawMeasure(ctx, measure.a, measure.b);
        } else {
          measureLabel.style.display = "none";
        }
      }
      drawRedraw = redraw;
      drawClear = () => {
        drawings = []; pending = null; hover = null; measure = null; measureDrag = null; eraseIdx = -1;
        if (delBtn) { delBtn.style.display = "none"; delTarget = -1; }   // also clear the hover trash
        redraw();
      };

      // ── persistence (2026-07-03): drawings survive reloads and TF switches.
      // Stored per ticker + timeframe, anchored by BAR TIME + price (logical
      // indices shift as new bars arrive, times don't).
      const drawKey = () => `gbs:draw:${market}:${(d.symbol || symbol).toUpperCase()}:${curTF}`;
      const l2t = (l) => {
        const cs = (tfs[curTF] || {}).candles || [];
        if (!cs.length || l == null) return null;
        const i = Math.min(cs.length - 1, Math.max(0, Math.round(l)));
        return { t: cs[i].time, off: l - i };
      };
      const t2l = (a) => {
        const cs = (tfs[curTF] || {}).candles || [];
        if (!cs.length || !a || a.t == null) return null;
        let i = cs.findIndex((c) => c.time >= a.t);
        if (i < 0) i = cs.length - 1;
        return i + (a.off || 0);
      };
      function saveDrawings() {
        try {
          const ser = drawings.map((dr) => dr.type === "hline"
            ? { type: "hline", price: dr.price }
            : { type: "trend", a: { ...(l2t(dr.a.logical) || {}), price: dr.a.price },
                b: { ...(l2t(dr.b.logical) || {}), price: dr.b.price } });
          if (ser.length) localStorage.setItem(drawKey(), JSON.stringify(ser));
          else localStorage.removeItem(drawKey());
        } catch (_) {}
      }
      function restoreDrawings() {
        try {
          const raw = JSON.parse(localStorage.getItem(drawKey()) || "[]");
          drawings = raw.map((dr) => dr.type === "hline"
            ? { type: "hline", price: dr.price }
            : { type: "trend",
                a: { logical: t2l(dr.a), price: dr.a.price },
                b: { logical: t2l(dr.b), price: dr.b.price } })
            .filter((dr) => dr.type === "hline" ||
                    (dr.a.logical != null && dr.b.logical != null));
        } catch (_) { drawings = []; }
        redraw();
      }
      drawRestore = restoreDrawings;
      restoreDrawings();   // pick up saved drawings for the initial timeframe

      function ptFromEvent(ev) {
        const r = canvas.getBoundingClientRect();
        const x = ev.clientX - r.left, y = ev.clientY - r.top;
        return { x, y, logical: ts.coordinateToLogical(x), price: candle.coordinateToPrice(y) };
      }

      canvas.addEventListener("pointerdown", (ev) => {
        if (tool === "cursor") return;
        const p = ptFromEvent(ev);
        if (tool === "erase") {
          const i = nearestDrawing(p.x, p.y);
          if (i >= 0) { drawings.splice(i, 1); eraseIdx = -1; redraw(); saveDrawings(); }
          return;
        }
        if (tool === "alert") { alertsApi.toggleAt(p); return; }   // UX-20 #4
        if (p.logical == null || p.price == null) return;
        if (tool === "hline") {
          drawings.push({ type: "hline", price: p.price });
          saveDrawings();
        } else if (tool === "trend") {
          if (!pending) { pending = { logical: p.logical, price: p.price }; }
          else { drawings.push({ type: "trend", a: pending, b: { logical: p.logical, price: p.price } }); pending = null; saveDrawings(); }
        } else if (tool === "measure") {
          measure = null;                          // start a fresh measurement
          measureDrag = { a: { logical: p.logical, price: p.price } };
          hover = p;
          try { canvas.setPointerCapture(ev.pointerId); } catch (_) {}
        }
        redraw();
      });

      canvas.addEventListener("pointermove", (ev) => {
        const r = canvas.getBoundingClientRect();
        const x = ev.clientX - r.left, y = ev.clientY - r.top;
        if (tool === "trend" && pending) { hover = { x, y }; redraw(); }
        else if (tool === "measure" && measureDrag) {
          hover = { x, y, logical: ts.coordinateToLogical(x), price: candle.coordinateToPrice(y) };
          redraw();
        } else if (tool === "erase") {
          const i = nearestDrawing(x, y);
          if (i !== eraseIdx) { eraseIdx = i; el.style.cursor = i >= 0 ? "pointer" : "crosshair"; redraw(); }
        }
      });

      canvas.addEventListener("pointerup", (ev) => {
        if (tool !== "measure" || !measureDrag) return;
        try { canvas.releasePointerCapture(ev.pointerId); } catch (_) {}
        const r = canvas.getBoundingClientRect();
        const x = ev.clientX - r.left, y = ev.clientY - r.top;
        const ax = xOf(measureDrag.a.logical), ay = yOf(measureDrag.a.price);
        const moved = ax == null || ay == null || Math.abs(x - ax) > 3 || Math.abs(y - ay) > 3;
        const logical = ts.coordinateToLogical(x), price = candle.coordinateToPrice(y);
        measure = (moved && logical != null && price != null) ? { a: measureDrag.a, b: { logical, price } } : null;
        measureDrag = null; hover = null;
        redraw();
      });

      // ── simplest erase: hover any drawing (in the default cursor mode) and a
      // trash button appears right on it — one click deletes just that drawing.
      // No mode to enter; works alongside the eraser tool and "clear all".
      const delBtn = Object.assign(document.createElement("button"), {
        className: "draw-del-btn", type: "button", title: "Delete this drawing",
      });
      delBtn.textContent = "🗑";
      delBtn.style.display = "none";
      el.appendChild(delBtn);
      let delTarget = -1, overDel = false, hideTimer = 0;
      const scheduleHide = () => { clearTimeout(hideTimer); hideTimer = setTimeout(() => {
        if (!overDel) { delBtn.style.display = "none"; if (eraseIdx !== -1) { eraseIdx = -1; redraw(); } delTarget = -1; }
      }, 260); };
      delBtn.addEventListener("mouseenter", () => { overDel = true; clearTimeout(hideTimer); });
      delBtn.addEventListener("mouseleave", () => { overDel = false; scheduleHide(); });
      delBtn.addEventListener("click", () => {
        if (delTarget >= 0) { drawings.splice(delTarget, 1); delTarget = -1; eraseIdx = -1; delBtn.style.display = "none"; redraw(); saveDrawings(); }
      });
      chart.subscribeCrosshairMove((param) => {
        if (tool !== "cursor" || !param.point || !drawings.length) { scheduleHide(); return; }
        const i = nearestDrawing(param.point.x, param.point.y);
        if (i >= 0) {
          delTarget = i;
          delBtn.style.left = (param.point.x + 6) + "px";
          delBtn.style.top = (param.point.y - 6) + "px";
          delBtn.style.display = "flex";
          if (eraseIdx !== i) { eraseIdx = i; redraw(); }      // highlight the target red
        } else {
          scheduleHide();
        }
      });

      ts.subscribeVisibleLogicalRangeChange(redraw);

      function selectTool(name, btn) {
        // Phones: the tools live in the bottom sheet, which covered the chart
        // you just picked a tool to draw on. Close it so the next tap lands on
        // the canvas.
        if (name !== "cursor" && window.__ctSheet) window.__ctSheet.close();
        tool = name; pending = null; hover = null; measureDrag = null; eraseIdx = -1;
        if (name !== "measure") { measure = null; }     // leaving measure clears the box
        if (tools && btn) tools.querySelectorAll(".draw-btn[data-tool]").forEach((x) => x.classList.toggle("is-active", x === btn));
        setPE();
        el.style.cursor = name === "cursor" ? "" : "crosshair";
        redraw();
      }

      if (tools) {
        tools.querySelectorAll(".draw-btn[data-tool]").forEach((b) =>
          b.addEventListener("click", () => selectTool(b.dataset.tool, b)));
        const clearBtn = $("#draw-clear");
        if (clearBtn) clearBtn.addEventListener("click", () => { drawClear(); saveDrawings(); });
      }
      document.addEventListener("keydown", (ev) => {
        if (ev.key === "Escape" && tool !== "cursor") {
          const cursorBtn = tools && tools.querySelector('.draw-btn[data-tool="cursor"]');
          selectTool("cursor", cursorBtn);
        }
      });

      sizeCanvas(); setPE(); redraw();
      // keep the backing store in sync with chart resizes
      const cro = new ResizeObserver(() => { sizeCanvas(); redraw(); });
      cro.observe(el);
      onRenderTeardown(() => cro.disconnect());
    }

    // Small in-chart toast (alerts / replay / compare feedback).
    function chartToast(msg) {
      el.querySelectorAll(".pa-toast").forEach((x) => x.remove());   // never stack
      const t = document.createElement("div");
      t.className = "pa-toast";
      t.textContent = msg;
      el.appendChild(t);
      setTimeout(() => { t.classList.add("out"); setTimeout(() => t.remove(), 400); }, 5200);
    }

    // ── UX-20 #4: tap-to-set price alert lines ─────────────────────────────
    // The 🔔 drawing tool: tap a price → a dotted cyan alert line + a saved
    // one-shot alert (gbs:palerts:<market>:<SYM>). It fires as a browser
    // notification (+ in-page toast) when the live tick crosses the level
    // while this chart is open, AND the dashboard checks the same store
    // against every fresh scan — so the alert still lands when this tab is
    // long closed. Tap on/near an existing alert line removes it.
    function initAlerts() {
      const SYMU = (d.symbol || symbol).toUpperCase();
      const KEY = `gbs:palerts:${market}:${SYMU}`;
      const cur = d.currency_symbol || "";
      let list = [];
      try { list = JSON.parse(localStorage.getItem(KEY) || "[]") || []; } catch (_) {}
      const handles = new Map();
      const save = () => { try {
        if (list.length) localStorage.setItem(KEY, JSON.stringify(list));
        else localStorage.removeItem(KEY);
      } catch (_) {} };
      const draw = (a) => {
        handles.set(a, candle.createPriceLine({
          price: a.p, color: C("alert"), lineWidth: 1, lineStyle: LC.LineStyle.Dotted,
          axisLabelVisible: true, title: "⏰ ALERT",
        }));
      };
      const remove = (a) => {
        const pl = handles.get(a);
        if (pl) { try { candle.removePriceLine(pl); } catch (_) {} }
        handles.delete(a);
        list = list.filter((x) => x !== a);
        save();
      };
      const fire = (a, px) => {
        const msg = `${SYMU} crossed ${fmt(a.p, cur)} — now ${fmt(px, cur)}`;
        try {
          if ("Notification" in window && Notification.permission === "granted")
            new Notification(`⏰ ${SYMU} price alert`, {
              body: `${msg} · ${MARKET_LABEL[market] || market.toUpperCase()}`,
              icon: "icons/icon-192.png", tag: `pa:${market}:${SYMU}:${a.p}`,
            });
        } catch (_) {}
        chartToast(`⏰ ${msg}`);
        remove(a);
      };
      list.forEach(draw);
      let lastTick = null;
      onLiveTick((px) => {
        if (px == null) return;
        const prev = lastTick; lastTick = px;
        if (!list.length) return;
        list.slice().forEach((a) => {
          const ref = prev != null ? prev : a.ref;
          if (ref == null || ref === px) return;
          if ((ref < a.p && px >= a.p) || (ref > a.p && px <= a.p)) fire(a, px);
        });
      });
      return {
        toggleAt(p) {
          if (p.price == null || !isFinite(p.price)) return;
          for (const [a] of handles) {
            const ay = candle.priceToCoordinate(a.p);
            if (ay != null && p.y != null && Math.abs(ay - p.y) <= 8) {
              remove(a);
              chartToast(`Alert at ${fmt(a.p, cur)} removed`);
              return;
            }
          }
          const a = { p: p.price, ref: liveState.price ?? d.price ?? null, t: Date.now() };
          list.push(a); save(); draw(a);
          try {
            if ("Notification" in window && Notification.permission === "default")
              Notification.requestPermission();
          } catch (_) {}
          chartToast(`⏰ Alert set at ${fmt(a.p, cur)} — fires when price crosses it (here or on the dashboard)`);
        },
      };
    }

    // ── UX-20 #7: setup replay ─────────────────────────────────────────────
    // ▶ REPLAY rewinds the current timeframe to the signal bar (the first
    // Python marker — the 200-SMA reaction) and steps forward bar by bar:
    // slider scrub, ‹ › steps, space to auto-play, arrows on the keyboard.
    // Everything time-anchored (candles, volume, SMAs, momentum, markers,
    // flashes, shading, RS overlay, PhaseMap band spans) is clipped to the
    // scrub point; price-static lines (SL/Entry/TP, alerts) stay. Exiting
    // (or switching TF) restores the full view via applyTF. Live-streamed
    // scalp charts skip replay — the stream would fight the scrubber.
    function initReplay() {
      if (pair) return;
      const tgl = $("#tf-toggle");
      if (!tgl) return;
      const btn = document.createElement("button");
      btn.type = "button"; btn.className = "tf-btn replay-btn";
      btn.textContent = "▶ REPLAY";
      btn.title = "Setup replay — rewind to the signal bar, then step forward bar by bar";
      // Fix-10 #9: phones keep the timeframe row clean — the button lives in
      // the ✏ sheet's ANALYZE section there instead.
      const sheetRow = window.__ctSheet && window.__ctSheet.analyzeRow;
      (sheetRow || tgl).appendChild(btn);

      const bar = document.createElement("div");
      bar.className = "replay-bar"; bar.hidden = true;
      bar.innerHTML =
        `<button class="rp-btn" data-rp="sig" title="Jump back to the signal bar">⚑</button>` +
        `<button class="rp-btn" data-rp="back" title="Step back one bar (←)">‹</button>` +
        `<button class="rp-btn rp-play" data-rp="play" title="Play / pause (space)">▶</button>` +
        `<button class="rp-btn" data-rp="fwd" title="Step forward one bar (→)">›</button>` +
        `<input class="rp-slider" type="range" min="12" max="100" value="100" aria-label="Replay position" />` +
        `<span class="rp-pos"></span>` +
        `<button class="rp-btn rp-exit" data-rp="exit" title="Exit replay (Esc)">✕</button>`;
      el.appendChild(bar);
      const slider = bar.querySelector(".rp-slider");
      const posLbl = bar.querySelector(".rp-pos");
      const playBtn = bar.querySelector(".rp-play");

      let idx = 0, timer = 0;
      const cs = () => (tfs[curTF] || {}).candles || [];
      const stopPlay = () => { if (timer) { clearInterval(timer); timer = 0; playBtn.textContent = "▶"; } };

      function rApply(i) {
        const tf = tfs[curTF] || {}; const c = tf.candles || [];
        if (!c.length) return;
        idx = Math.max(Math.min(12, c.length), Math.min(i, c.length));
        const tCut = c[idx - 1].time;
        candle.setData(c.slice(0, idx));
        vol.setData((tf.volume || []).filter((p) => p.time <= tCut));
        lineSeries.forEach((s, k) => {
          const l = tf.lines && tf.lines[k];
          s.setData(l ? l.data.filter((pt) => pt.time <= tCut) : []);
        });
        if (momSeries) momSeries.setData((tf.histogram || []).filter((p) => p.time <= tCut));
        if (typeof candle.setMarkers === "function")
          candle.setMarkers(bareMarks(el, (tf.markers || []).filter((m) => m.time <= tCut)));
        setFlashes([...vkFlashes, ...pmFlashes].filter((f) => f.time <= tCut));
        shadeSeries.setData(shadeRows(c.slice(0, idx), curTF, intradayTz));
        rsTrim(tCut);
        pmBands.forEach((b) => b.series.setData(
          [{ time: c[0].time, value: b.z.high }, { time: tCut, value: b.z.high }]));
        // MOMENTUM (REFINE200 #112): the MACD / RSI panes, the divergence tags,
        // the cross labels, the Auto box and the ATH all stop at the scrub
        // point too. They were drawn from the WHOLE series, so a replay showed
        // the divergences, box and high that bars after the cut produced.
        if (d._momentum) {
          const pn = tf.panes || null;
          const upTo = (arr) => (arr || []).filter((p) => p.time <= tCut);
          if (macdHistS) macdHistS.setData(pn ? upTo(pn.macdHist) : []);
          if (macdLineS) macdLineS.setData(pn ? upTo(pn.macd) : []);
          if (macdSigS) macdSigS.setData(pn ? upTo(pn.macdSignal) : []);
          if (rsiSigS) rsiSigS.setData(pn ? upTo(pn.rsiSignal) : []);
          if (rsiS) {
            rsiS.setData(pn ? upTo(pn.rsi) : []);
            if (typeof rsiS.setMarkers === "function") rsiS.setMarkers(momRsiMarks(curTF, tCut));
          }
          if (typeof candle.setMarkers === "function") candle.setMarkers(momPriceMarks(curTF, tCut));
          applyMomentumPlan(curTF, idx);
          renderMomentumFooter(d, curTF, d._replayPlan);
        }
        chart.timeScale().fitContent();
        drawRedraw();
        slider.value = String(idx);
        posLbl.textContent = `${idx}/${c.length} · ` +
          barDateStr(tCut, curTF, { day: "numeric", month: "short", year: "2-digit" });
        if (idx >= c.length) stopPlay();
      }

      // Start point: the first marker (200-SMA reaction) on this TF, else ~30
      // bars back — "rewind to where the setup began".
      const sigIdx = () => {
        const c = cs();
        const mk = ((tfs[curTF] || {}).markers || [])[0];
        if (mk) { const i = c.findIndex((b) => b.time === mk.time); if (i >= 0) return Math.max(i + 1, 12); }
        return Math.max(12, c.length - 30);
      };

      function enter() {
        const c = cs();
        if (c.length < 15) { chartToast("Not enough bars on this timeframe to replay."); return; }
        if (window.__ctSheet) window.__ctSheet.close();   // show the chart, not the sheet
        replayCtl.active = true;
        btn.classList.add("is-active");
        bar.hidden = false;
        // chart.css hides the phone ✏ FAB while this is set: it sat on top of
        // the bar's ✕, so a tap meant to exit replay opened the tools sheet.
        document.body.classList.add("is-replay");
        slider.min = "12"; slider.max = String(c.length);
        rApply(sigIdx());
      }
      function exit() {
        if (!replayCtl.active) return;
        stopPlay();
        replayCtl.active = false;
        btn.classList.remove("is-active");
        bar.hidden = true;
        document.body.classList.remove("is-replay");
        applyTF(curTF);                 // full restore of the real view
      }
      replayCtl.abort = () => {         // applyTF repaints anyway — just reset UI state
        stopPlay();
        replayCtl.active = false;
        btn.classList.remove("is-active");
        bar.hidden = true;
        document.body.classList.remove("is-replay");
      };
      const togglePlay = () => {
        if (timer) { stopPlay(); return; }
        if (idx >= cs().length) rApply(sigIdx());
        playBtn.textContent = "❚❚";
        timer = setInterval(() => {
          if (idx >= cs().length) { stopPlay(); return; }
          rApply(idx + 1);
        }, 400);
      };

      btn.addEventListener("click", () => (replayCtl.active ? exit() : enter()));
      bar.addEventListener("click", (e) => {
        const b = e.target.closest("[data-rp]"); if (!b) return;
        const k = b.dataset.rp;
        if (k === "exit") exit();
        else if (k === "sig") { stopPlay(); rApply(sigIdx()); }
        else if (k === "back") { stopPlay(); rApply(idx - 1); }
        else if (k === "fwd") { stopPlay(); rApply(idx + 1); }
        else if (k === "play") togglePlay();
      });
      slider.addEventListener("input", () => { stopPlay(); rApply(+slider.value); });
      // Capture-phase keys so ←/→ scrub bars instead of jumping to the
      // prev/next SETUP (wireScanNav listens on the same document).
      document.addEventListener("keydown", (e) => {
        if (!replayCtl.active) return;
        if (e.key === "ArrowLeft") { e.preventDefault(); e.stopImmediatePropagation(); stopPlay(); rApply(idx - 1); }
        else if (e.key === "ArrowRight") { e.preventDefault(); e.stopImmediatePropagation(); stopPlay(); rApply(idx + 1); }
        else if (e.key === "Escape") { e.stopImmediatePropagation(); exit(); }
        else if (e.key === " ") { e.preventDefault(); e.stopImmediatePropagation(); togglePlay(); }
      }, true);
    }

    // ── UX-20 #8: relative-strength overlay ────────────────────────────────
    // ⚖ VS overlays a second instrument (market index / SPY / ETH / any
    // ticker) as a dashed pink line REBASED to this timeframe's first bar that
    // has compare data — divergence between the two lines IS the relative
    // strength.
    // The chip states who's leading over the window; choice persists per
    // market and re-applies on every chart until removed.
    function initCompare() {
      if (pair) return;
      const tgl = $("#tf-toggle");
      if (!tgl) return;
      const SYMU = (d.symbol || symbol).toUpperCase();
      const RS_KEY = `gbs:rs:${market}`;
      const IDX = market === "nasdaq" ? ["^NDX", "NDX"]
                : market === "crypto" ? ["BTC-USD", "BTC"] : ["^AXJO", "XJO"];
      const fmtPct = (x) => (x >= 0 ? "+" : "") + x.toFixed(1) + "%";

      const btn = document.createElement("button");
      btn.type = "button"; btn.className = "tf-btn rs-btn"; btn.textContent = "⚖ VS";
      btn.title = "Relative strength — overlay a rebased index or ticker to see who's leading";
      // Fix-10 #9: button folds into the phone sheet; the CHIP stays on the
      // timeframe row everywhere — it's the live overlay indicator/remover.
      const sheetRow = window.__ctSheet && window.__ctSheet.analyzeRow;
      (sheetRow || tgl).appendChild(btn);
      const chip = document.createElement("button");
      chip.type = "button"; chip.className = "tf-btn rs-chip"; chip.hidden = true;
      tgl.appendChild(chip);
      const menu = document.createElement("div");
      menu.className = "rs-menu"; menu.hidden = true;
      document.body.appendChild(menu);

      let rsSeries = null, rsBars = null, rsLabel = "";
      const ensureSeries = () => rsSeries || (rsSeries = chart.addLineSeries({
        color: C("compare"), lineWidth: 2, lineStyle: LC.LineStyle.Dashed,
        priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
      }));
      // Theme sync for the compare line (it lives in this closure). Reads the
      // tokens itself: this listener can run before render()'s re-read.
      const rsTheme = () => { if (rsSeries) { try { rsSeries.applyOptions({ color: chartTheme().compare }); } catch (_) {} } };
      document.addEventListener("vivek:theme", rsTheme);
      onRenderTeardown(() => document.removeEventListener("vivek:theme", rsTheme));
      // Map compare bars onto this TF's candle times (last daily close at or
      // before each bar; +86399s absorbs day-start timezone stamps).
      const mapRs = (c) => {
        let j = 0; const out = [];
        for (const b of c) {
          while (j + 1 < rsBars.length && rsBars[j + 1].time <= b.time + 86399) j++;
          if (rsBars[j].time <= b.time + 86399) out.push({ time: b.time, value: rsBars[j].close, mc: b.close });
        }
        return out;
      };

      rsApply = (key) => {
        if (!rsSeries) return;
        const c = (tfs[key] || {}).candles || [];
        if (!rsBars || !rsBars.length || !c.length) { rsSeries.setData([]); return; }
        const out = mapRs(c);
        if (out.length < 2) { rsSeries.setData([]); return; }
        const scale = out[0].mc / out[0].value;
        rsSeries.setData(out.map((p) => ({ time: p.time, value: p.value * scale })));
        const mPct = (out[out.length - 1].mc / out[0].mc - 1) * 100;
        const cPct = (out[out.length - 1].value / out[0].value - 1) * 100;
        const lead = mPct >= cPct;
        chip.textContent = `vs ${rsLabel} ${lead ? "▲" : "▼"} ✕`;
        chip.classList.toggle("lead", lead);
        chip.classList.toggle("lag", !lead);
        chip.title = `${SYMU} ${fmtPct(mPct)} vs ${rsLabel} ${fmtPct(cPct)} over this window — ` +
          `${SYMU} is ${lead ? "LEADING" : "LAGGING"}. The dashed pink line is ${rsLabel} ` +
          `rebased to the first bar. Tap to remove.`;
      };
      rsTrim = (tCut) => {              // replay support: clip to the scrub point
        if (!rsSeries || !rsBars || !rsBars.length) return;
        const c = ((tfs[curTF] || {}).candles || []).filter((b) => b.time <= tCut);
        const out = c.length >= 2 ? mapRs(c) : [];
        if (out.length < 2) { rsSeries.setData([]); return; }
        const scale = out[0].mc / out[0].value;
        rsSeries.setData(out.map((p) => ({ time: p.time, value: p.value * scale })));
      };

      // rsGen: the newest compare request owns the overlay (audit R11). Pick
      // ^AXJO then SPY and a late ^AXJO answer used to win (overlay, chip AND
      // the saved choice); remove the overlay mid-load and the late answer
      // brought it back. Every load and every clear bumps it; an answer from
      // an older generation is dropped.
      let rsGen = 0;
      function clearOverlay() {
        rsGen++;
        rsBars = null; rsLabel = "";
        if (rsSeries) rsSeries.setData([]);
        chip.hidden = true; btn.classList.remove("is-active");
        try { localStorage.removeItem(RS_KEY); } catch (_) {}
      }
      function load(cands, label, persist) {
        const gen = ++rsGen;
        const tryOne = (i) => {
          if (gen !== rsGen) return;                 // superseded: say and save nothing
          if (i >= cands.length) {
            if (persist) chartToast(`Couldn't load "${label}" — try the full Yahoo form (BHP.AX, ^NDX, BTC-USD).`);
            else { try { localStorage.removeItem(RS_KEY); } catch (_) {} }   // stale saved compare
            return;
          }
          yahooBars(cands[i], "1y", "1d")
            .then((bars) => {
              if (gen !== rsGen) return;
              if (!bars || bars.length < 5) throw new Error("empty");
              rsBars = bars; rsLabel = label;
              ensureSeries(); rsApply(curTF);
              chip.hidden = false; btn.classList.add("is-active");
              if (persist && window.__ctSheet) window.__ctSheet.close();   // #9: reveal the overlay
              if (persist) { try { localStorage.setItem(RS_KEY, JSON.stringify({ yf: cands[i], label })); } catch (_) {} }
            })
            .catch(() => tryOne(i + 1));
        };
        tryOne(0);
      }
      const normalize = (raw) => {
        const up = String(raw || "").trim().toUpperCase();
        if (!up || up.length > 15 || !/^[\w.\-^=]+$/.test(up)) return null;
        if (/[\^=.]/.test(up) || /-USD$/.test(up)) return { c: [up], label: up.replace(/\.AX$/, "") };
        if (market === "crypto") return { c: [up + "-USD"], label: up };
        if (market === "asx") return { c: [up + ".AX", up], label: up };   // try ASX first, then the bare US symbol
        return { c: [up], label: up };
      };

      const onDoc = (e) => { if (!menu.contains(e.target) && e.target !== btn) close(); };
      function close() { menu.hidden = true; document.removeEventListener("click", onDoc); }
      function openMenu() {
        menu.innerHTML =
          `<button class="rsm-opt" data-rs="idx">${IDX[1]} · market index</button>` +
          (market === "crypto"
            ? `<button class="rsm-opt" data-rs="eth">ETH · Ethereum</button>`
            : `<button class="rsm-opt" data-rs="spy">SPY · S&amp;P 500</button>`) +
          `<div class="rsm-custom"><input class="rsm-in" type="text" placeholder="Ticker (BHP, NVDA, ^NDX…)" ` +
            `spellcheck="false" autocomplete="off" /><button class="rsm-go" type="button" title="Apply">→</button></div>` +
          (rsBars ? `<button class="rsm-opt rsm-off" data-rs="off">✕ remove overlay</button>` : "");
        const r = btn.getBoundingClientRect();
        menu.style.left = Math.max(8, Math.min(r.left, innerWidth - 236)) + "px";
        menu.style.top = (r.bottom + 6) + "px";
        menu.hidden = false;
        const applyCustom = () => {
          const n = normalize(menu.querySelector(".rsm-in").value);
          if (n) { load(n.c, n.label, true); close(); }
        };
        menu.querySelector(".rsm-go").addEventListener("click", applyCustom);
        menu.querySelector(".rsm-in").addEventListener("keydown", (e) => { if (e.key === "Enter") applyCustom(); });
        menu.querySelectorAll(".rsm-opt").forEach((b) => b.addEventListener("click", () => {
          const k = b.dataset.rs;
          if (k === "idx") load([IDX[0]], IDX[1], true);
          else if (k === "spy") load(["SPY"], "SPY", true);
          else if (k === "eth") load(["ETH-USD"], "ETH", true);
          else if (k === "off") clearOverlay();
          close();
        }));
        setTimeout(() => document.addEventListener("click", onDoc), 0);
      }
      btn.addEventListener("click", () => (menu.hidden ? openMenu() : close()));
      chip.addEventListener("click", clearOverlay);

      // Sticky: re-apply the saved compare for this market on every chart.
      try {
        const saved = JSON.parse(localStorage.getItem(RS_KEY) || "null");
        if (saved && saved.yf) load([saved.yf], saved.label || saved.yf, false);
      } catch (_) {}
    }
  }

  // ── live-stream reconnect policy (TOP100 #82) ────────────────────────────
  // `ws.onclose = () => setTimeout(connect, 3000)` had three defects, and the
  // quiet one is the worst:
  //
  //   1. NO BACKOFF. Binance down, wifi off, a laptop lid closed on a coffee
  //      shop captive portal — the tab hammers a dead endpoint every 3s for as
  //      long as it is open. Overnight that is ~28,000 connection attempts from
  //      one tab, which is how an IP earns a rate-limit ban from the exchange
  //      whose prices the whole live box depends on.
  //   2. NO CAP, so nothing ever slows down; the failure never gets cheaper.
  //   3. THE DEAD END: `catch (_) { return; }` around `new WebSocket(...)`
  //      scheduled NOTHING. A constructor throw (blocked URL, exhausted socket
  //      pool) killed the feed permanently — the price box freezes on its last
  //      value and looks exactly like a market that has stopped moving.
  //
  // And the correctness bug underneath all three: a `setTimeout(connect, 3000)`
  // already in flight when `switchTo` fired kept its appointment, so socket B
  // (15m) came up beside socket A (1h) and both interleaved bars into the SAME
  // array and the SAME candle series. `wsGen` below is the fix — the same
  // generation-token shape as `_pollToken` in app.js (#79) — and it is what
  // makes the backoff safe to add rather than merely polite.
  const WS_BACKOFF_BASE_MS = 3000;    // ceiling for the first retry (the old fixed wait)
  const WS_BACKOFF_MAX_MS  = 60000;   // a dead feed retries once a minute, not 20x
  const WS_STABLE_MS       = 30000;   // uptime that counts as "this connection worked"
  // EQUAL jitter — the delay is drawn from [ceil/2, ceil], so it can never
  // exceed the cap. A ±25% scheme around the ceiling would overshoot MAX, and
  // the point of a cap is that it is one. Jitter at all because every open tab
  // on a network reconnects off the same outage: without it they retry in
  // lockstep for ever, which is a self-inflicted thundering herd.
  const wsBackoffMs = (fails, rnd) => {
    const ceil = Math.min(WS_BACKOFF_MAX_MS, WS_BACKOFF_BASE_MS * Math.pow(2, Math.max(0, fails | 0)));
    // The clamp is written to be TOTAL — every input maps to [0, 1], including
    // NaN. `Math.min(1, Math.max(0, rnd))` looks equivalent and is not: it
    // returns NaN for a NaN `rnd`, the delay comes back NaN, and
    // `setTimeout(fn, NaN)` fires IMMEDIATELY. That is a reconnect storm wearing
    // a backoff's clothes — the exact failure this function exists to prevent,
    // reachable only through the argument nobody checks. Unreachable today (the
    // one call site passes `Math.random()`), but "the delay never exceeds
    // WS_BACKOFF_MAX_MS" should be an invariant of the function, not a property
    // of its current caller.
    const j = rnd > 0 ? (rnd < 1 ? rnd : 1) : 0;   // NaN fails `> 0` and lands on 0
    return Math.round(ceil / 2 + (ceil / 2) * j);
  };
  // Reset on a STABLE close, never on `onopen`. Resetting when the socket opens
  // is the classic version of this bug: a server that accepts the handshake and
  // immediately hangs up would zero the counter every single time and put the
  // 3-second storm straight back, wearing a backoff's clothes. A failed
  // handshake (upMs 0) therefore counts as a failure, and so does a throw.
  const wsNextFails = (fails, upMs) => (upMs >= WS_STABLE_MS ? 0 : (fails | 0) + 1);

  // Live Binance feed controller. The forming candle ticks in real time, the
  // indicators recompute on each update, and the timeframe (15m/30m/1h) can be
  // switched on the fly. Falls back silently to whatever was painted if the
  // network/stream is unavailable.
  function makeLive(d, pair, S) {
    const cur = d.currency_symbol || "";
    const N_DISP = 120, KEEP = 1000;   // KEEP = Binance max per request → deepest intraday history
    const liveEl = $("#ct-live"), priceEl = $("#ct-price");
    let bars = [], ws = null, stopped = false, lastCalc = 0, lastPx = null;
    // wsGen is the generation token: every socket, every handler and every
    // pending retry timer is stamped with the generation that created it, and
    // anything from an older generation is inert. wsTimer holds the one pending
    // retry so closeWs can cancel it rather than merely outrun it.
    let wsGen = 0, wsFails = 0, wsTimer = null;
    let iv = "1h", ivSec = 3600;

    const streamURL = () => `wss://stream.binance.com:9443/ws/${pair.toLowerCase()}@kline_${iv}`;

    const setMarks = (marks) => {
      if (typeof S.candle.setMarkers !== "function") return;
      const em = buildEntryMarker(S.entryEpoch, ivSec, S.posDir);
      S.candle.setMarkers(em ? [...marks, em] : marks);
    };

    const volColor = (b) => (b.close >= b.open ? C("volUp") : C("volDown"));
    const applyAll = (fit) => {
      S.candle.setData(bars.map((b) => ({ time: b.time, open: b.open, high: b.high, low: b.low, close: b.close })));
      S.vol.setData(bars.map((b) => ({ time: b.time, value: Math.round(b.volume), color: volColor(b) })));
      // #9: alternating-day + weekend banding on the live intraday stream too
      if (S.shadeSeries) S.shadeSeries.setData(
        shadeRows(bars, iv === "1h" ? "1H" : iv === "30m" ? "30M" : "15M"));
      const c = computeScalp(bars, N_DISP);
      c.lineData.forEach((ld, i) => S.lineSeries[i] && S.lineSeries[i].setData(ld));
      if (S.momSeries) S.momSeries.setData(c.hist);
      setMarks(c.markers);
      if (fit) S.chart.timeScale().fitContent();
    };

    const setPrice = (px) => {
      liveState.price = px;
      if (priceEl) {
        priceEl.textContent = fmt(px, cur);
        if (lastPx != null && px !== lastPx) {
          priceEl.classList.remove("tick-up", "tick-down");
          void priceEl.offsetWidth;
          priceEl.classList.add(px > lastPx ? "tick-up" : "tick-down");
        }
        lastPx = px;
      }
      liveState.listeners.forEach((fn) => { try { fn(px); } catch (_) {} });
    };

    // The LIVE chip doubles as the feed's error state (audit R3): a failed
    // REST load says so, in place, and a tap retries it -- never a silent
    // `.catch(() => {})` that leaves the previous timeframe's bars under the
    // new button.
    let loadFailed = false;
    const liveOk = () => {
      loadFailed = false;
      if (!liveEl) return;
      liveEl.textContent = "● LIVE";
      liveEl.classList.remove("is-error");
      liveEl.style.color = ""; liveEl.style.animation = "";
      liveEl.removeAttribute("role"); liveEl.removeAttribute("tabindex");
      liveEl.title = "";
      liveEl.onclick = null;
      liveEl.hidden = false;
    };
    const liveFail = (ivKey) => {
      loadFailed = true;
      if (!liveEl) return;
      liveEl.textContent = `⚠ ${ivKey} feed failed · retry`;
      liveEl.classList.add("is-error");
      // inline until chart.css styles .ct-live.is-error: red ink, no pulse
      liveEl.style.color = "var(--red-ink)"; liveEl.style.animation = "none";
      liveEl.setAttribute("role", "button"); liveEl.setAttribute("tabindex", "0");
      liveEl.title = `Couldn't load the ${ivKey} bars from Binance. Tap to try again.`;
      liveEl.onclick = () => begin();
      liveEl.hidden = false;
    };

    // loadGen is the REST twin of wsGen: every load is stamped with the
    // generation that asked for it, and a load that resolves after a newer one
    // started (15m -> 30m -> 1h clicked quickly) is DISCARDED. Before, the
    // last load to land owned `bars` (15m bars under a 1h button) and every
    // landed load called connect(), so two or three sockets ran at once.
    let loadGen = 0;
    function load(gen) {
      return binanceKlines(pair, iv, KEEP).then((rows) => {
        if (stopped || gen !== loadGen) return false;       // superseded: paint nothing
        if (!rows || !rows.length) throw new Error("empty");
        bars = rows;
        applyAll(true);
        setPrice(bars[bars.length - 1].close);
        liveOk();
        return true;
      });
    }

    function retry(gen) {
      if (stopped || gen !== wsGen) return;
      const wait = wsBackoffMs(wsFails - 1, Math.random());
      clearTimeout(wsTimer);
      wsTimer = setTimeout(() => { if (!stopped && gen === wsGen) connect(); }, wait);
    }

    function connect() {
      if (stopped) return;
      // ONE live socket, ever: whatever is still open is shut (handlers off)
      // before the next one exists.
      if (ws) detachWs(ws);
      ws = null;
      const gen = wsGen;                 // this socket belongs to THIS generation
      let upAt = 0;
      let sock;
      try { sock = new WebSocket(streamURL()); }
      catch (_) {
        // Previously `return`, which ended the feed for good. A throw is a
        // failure like any other and must be retried on the same schedule.
        wsFails = wsNextFails(wsFails, 0);
        retry(gen);
        return;
      }
      ws = sock;
      const sockIv = iv;
      sock.onopen = () => { upAt = Date.now(); };
      sock.onmessage = (ev) => {
        if (gen !== wsGen || sock !== ws) return;    // a socket from a superseded timeframe
        let m; try { m = JSON.parse(ev.data); } catch (_) { return; }
        const k = m.k; if (!k) return;
        if (k.i && k.i !== sockIv) return;           // a frame for another interval
        const t = Math.floor(k.t / 1000);
        // QUOTE (USD) volume, as the REST bars carry it (audit B14).
        const bar = { time: t, open: +k.o, high: +k.h, low: +k.l, close: +k.c, volume: +k.q || 0 };
        const last = bars[bars.length - 1];
        if (last && last.time === t) bars[bars.length - 1] = bar;
        else if (!last || t > last.time) { bars.push(bar); if (bars.length > KEEP) bars.shift(); }
        else return;

        S.candle.update({ time: bar.time, open: bar.open, high: bar.high, low: bar.low, close: bar.close });
        S.vol.update({ time: bar.time, value: Math.round(bar.volume), color: volColor(bar) });
        setPrice(bar.close);

        const now = Date.now();               // throttle the heavier indicator recompute
        if (now - lastCalc > 700) {
          lastCalc = now;
          const c = computeScalp(bars, N_DISP);
          c.lineData.forEach((ld, i) => S.lineSeries[i] && S.lineSeries[i].setData(ld));
          if (S.momSeries) S.momSeries.setData(c.hist);
          setMarks(c.markers);
        }
      };
      sock.onclose = () => {
        if (gen !== wsGen || sock !== ws) return;    // closeWs() already moved on
        wsFails = wsNextFails(wsFails, upAt ? Date.now() - upAt : 0);
        retry(gen);
      };
      sock.onerror = () => { try { sock.close(); } catch (_) {} };
    }

    // Handlers off FIRST, then close: a socket already in the middle of
    // closing can still deliver a buffered frame into the wrong timeframe's
    // bar array, and its onclose would arm a retry for a stream nobody wants.
    function detachWs(sock) {
      try {
        sock.onopen = null; sock.onmessage = null; sock.onclose = null; sock.onerror = null;
        sock.close();
      } catch (_) {}
    }

    // Bumping the generation is what makes this a real cancel rather than a
    // request to stop: any handler or pending timer still holding the old `gen`
    // sees it no longer matches and does nothing.
    function closeWs() {
      wsGen++;
      clearTimeout(wsTimer); wsTimer = null;
      if (ws) detachWs(ws);
      ws = null;
    }

    // One path for the first load, a timeframe switch and a retry: cancel the
    // socket, stamp a new load generation, connect only if THIS load is still
    // the newest when it lands.
    function begin() {
      const gen = ++loadGen;
      closeWs();
      const ivKey = Object.keys(BINANCE_IV).find((k) => BINANCE_IV[k] === iv) || iv;
      return load(gen)
        .then((fresh) => { if (fresh && !stopped && gen === loadGen) connect(); })
        .catch(() => { if (!stopped && gen === loadGen) liveFail(ivKey); });
    }

    function start() { return begin(); }
    function switchTo(ivKey) {
      const niv = BINANCE_IV[ivKey];
      if (!niv) return;
      if (niv === iv && !loadFailed) return;     // same TF: only a failed load re-asks
      iv = niv; ivSec = niv === "15m" ? 900 : niv === "30m" ? 1800 : 3600;
      lastPx = null;
      // Safe to zero the counter here because `load()` must RESOLVE before
      // connect runs: a deliberate user action that also proves the network is
      // up should not inherit an outage's accumulated wait.
      wsFails = 0;
      return begin();
    }

    // This one used to be a `beforeunload`, and unlike the clearInterval pairs
    // it did real work — but at the wrong moment. makeLive is called from
    // INSIDE render (the crypto branch), so a re-render built a second
    // controller while the first kept streaming into the PREVIOUS chart's
    // series objects: not just wasted sockets, but `S.candle.update()` calls
    // against a chart that has been disposed. Tearing down per render closes
    // the socket at the instant it stops having anything valid to paint into;
    // at real page unload the browser drops the socket regardless.
    onRenderTeardown(() => { stopped = true; loadGen++; closeWs(); });
    return { start, switchTo };
  }

  // 🤖 Claude's open position on this name, pinned over the chart (owner
  // 2026-07-10): the scanner's read can flip AFTER entry — a long reclaim at
  // the 200-SMA can grade as a short reject hours later — so the chart must
  // state what direction the position was TAKEN as, and flag when the current
  // read disagrees. Wired from boot(), so it shows on every render path (held
  // position, Momentum, VIVEK, PhaseMap-only, live fallback), as the first part
  // of the setup line above .chart-main (setLinePart). UI100 #80 (2026-10-20):
  // one slim line with the MTF read, not a boxed banner of its own.
  async function wireBotPosBanner() {
    if (market === "scalp") return;
    if (!document.querySelector(".chart-main")) return;
    try {
      // The book first: only a HELD name needs the scan file (to say whether
      // the read flipped), so a chart of anything else never downloads it
      // here (REFINE200 #116 -- a VIVEK chart shares the request anyway).
      const book = await fetchJsonOnce("data/vivek_bot_book.json");
      if (!book) return;
      const want = (symbol || "").toUpperCase();
      // The same row render() draws the BOT lines from (openBotPosition), so
      // the words on this line and the lines under it cannot disagree.
      const pos = openBotPosition(book, symbol, market);
      if (!pos) return;
      const dirUp = String(pos.direction || "long").toUpperCase();
      let flip = "";
      const scan = await fetchJsonOnce(`data/${market}_vivek.json`);
      if (scan) {
        const row = (scan.results || []).find((r) => String(r.symbol).toUpperCase() === want);
        const nowDir = row ? String(row.dir || "").toUpperCase() : null;
        if (nowDir && nowDir !== dirUp) {
          // UI100 #80: a compact chip, the whole sentence on its title.
          const was = [pos.grade, dirUp, pos.entry_type].filter(Boolean).join(" ");
          flip = ` <span class="csl-flip" title="${esc(`The chart now reads ${nowDir} — this setup flipped ` +
            `AFTER entry. It was a ${was} when taken.`)}">⚠ now reads ${esc(nowDir)} · was ${esc(was)}</span>`;
        }
      }
      const isLong = dirUp !== "SHORT";
      const fp = (x) => x == null || !isFinite(x) ? "—"
        : x < 0.1 ? (+x).toFixed(4) : x < 2 ? (+x).toFixed(3) : (+x).toFixed(2);
      // The stop as TAKEN is entry -/+ the fill's 1R; a stop that has moved
      // since is the trail, and is named as one (REFINE200 #108).
      const r1 = +pos.risk > 0 ? +pos.risk : null;
      const taken = r1 != null ? (isLong ? pos.entry - r1 : pos.entry + r1) : null;
      const slTxt = taken != null && pos.stop != null && Math.abs(pos.stop - taken) > 1e-9 * Math.max(1, Math.abs(taken))
        ? `trail SL ${fp(pos.stop)} (${fp(taken)} as taken)` : `SL ${fp(pos.stop)}`;
      // The first target LEFT, by the BOT lines' own definition (positionPlan).
      // It printed TP1 whatever had been banked: WMT read "TP1 116.59" over a
      // panel ticking TP1 and TP2 (2026-12-22). With none left it names none.
      const plan = positionPlan(pos);
      const next = plan && plan.tps.find((t) => !t.banked);
      // The fill date as "16 Oct"; the full date is on the title.
      const day = /^\d{4}-\d{2}-\d{2}$/.test(String(pos.entry_date || ""))
        ? new Date(pos.entry_date + "T00:00:00Z").toLocaleDateString("en-AU",
            { day: "numeric", month: "short", timeZone: "UTC" })
        : String(pos.entry_date || "");
      // UI100 #80 (2026-10-20): the "pos" part of the setup line, where a boxed
      // "🤖 CLAUDE IS ▲ LONG <SYM>" banner was. The symbol is the header's.
      setLinePart("csl-pos", isLong ? "long" : "short",
        `<span title="${esc(`Claude's paper book holds ${want} ${dirUp}, taken ${pos.entry_date || "?"} @ ${fp(pos.entry)}`)}">` +
        `🤖 <b class="csl-dir">${isLong ? "▲ LONG" : "▼ SHORT"}</b><span class="csl-full"> held</span> · ${esc(day)} @ ${fp(pos.entry)} · ` +
        `${slTxt}${next ? ` · ${next.name} ${fp(next.price)}` : ""}</span>` + flip, true);
    } catch (_) { /* banner is best-effort */ }
  }



  // The scan file behind this chart's mode, and how its rows name a symbol.
  // ONE answer for the result meta and the prev/next list (REFINE200 #104).
  // A Momentum chart used to fall through both lookups to data/<market>.json,
  // a file that does not exist: a 404 on every Momentum open, and no arrows.
  // The _reversal / _short suffixes named lenses removed months ago (a mode
  // only m=scalp could ever reach, where the scalp file wins anyway).
  function scanSource() {
    if (market === "scalp") {
      return { file: "data/scalp.json", sOf: (r) => `${r.symbol}_${String(r.dir || "").toLowerCase()}` };
    }
    if (isMomentum) return { file: `data/momentum/${market}.json`, sOf: (r) => r.symbol };
    return { file: `data/${market}${mode === "spec" ? "_spec" : "_vivek"}.json`, sOf: (r) => r.symbol };
  }

  // ── prev / next through the list this chart was opened from ─────────────────
  // The list that was ON THE SCREEN (js/util.js keptList): its rows, its order,
  // its filters, and each row's own link, so a step from the journal stays on
  // held names and the back arrow still says Journal. With no such list (a
  // typed address, a shared link, a search result) it steps the scan file that
  // backs this chart, as it always did.
  async function wireScanNav() {
    if (!$("#ct-nav") || !symbol) return;
    const kept = VivekUtil.keptList();
    if (kept) {
      const n = kept.links.length;
      seenHere(kept.links[kept.at], kept.links.slice(0, kept.at));
      if (n > 1) wireSteps(kept.at, n, (i) => VivekUtil.stepList(kept, i), `${kept.at + 1} of ${n} on the list you came from`);
      return;
    }

    // src=phasemap|specs (2026-07-03): step through the lens the user came
    // from — previously the arrows only knew the VIVEK list, so browsing
    // PhaseMap/Specs results meant a round-trip to the tab per ticker.
    const navSrc = (params.get("src") || "").toLowerCase();
    const isScalp = market === "scalp";
    let { file, sOf } = scanSource();
    let hrefFor = (s) => isScalp
      ? `chart.html?m=scalp&s=${encodeURIComponent(s)}`
      // A Momentum chart steps the Momentum list and stays a Momentum chart.
      : isMomentum ? `chart.html?m=${market}&s=${encodeURIComponent(s)}&src=momentum`
      // ...and any other chart keeps the page it goes back to.
      : `chart.html?m=${market}&s=${encodeURIComponent(s)}&mode=${mode}` + (SRC_BACK_MAP[srcParam] ? `&src=${srcParam}` : "") +
        (askedTF ? `&tf=${askedTF}` : "");

    // flt=… carries the source page's filters + sort, so the arrows step
    // through exactly the list the user was looking at (2026-07-03).
    const fltRaw = (params.get("flt") || "").split("~");
    let listFilter = (rows) => rows;
    if (navSrc === "phasemap") {
      file = `data/phasemap/${market}/latest.json`;
      // one entry per (ticker, direction) so both sides of a name are stepped
      sOf = (r) => `${r.ticker}|${r.direction}`;
      hrefFor = (key) => {
        const [t, dir] = String(key).split("|");
        return `chart.html?m=${market}&s=${encodeURIComponent(t)}&dir=${dir}&src=phasemap` +
          (params.get("flt") ? `&flt=${encodeURIComponent(params.get("flt"))}` : "");
      };
      const [view, tier, dirF, hideIll, sort] = fltRaw;
      const PM_VIEWS = {
        setups: ["RUNNING", "DISPLACED"], watch: ["TRAP_SET", "SWEPT"],
        rotation: ["STALLED"], ended: ["COMPLETE", "DEAD"],
      };
      const states = PM_VIEWS[view] || null;   // all/watchlist -> no state filter
      const evDate = (r) => {
        const mm = r.metrics || {};
        return (mm.displacement_date || "") > (mm.sweep_date || "")
          ? mm.displacement_date : (mm.sweep_date || "");
      };
      const zRR = (r) => {
        const c = r.metrics && r.metrics.close;
        const hardZ = (r.zones || []).find((z) => z.id === "inv_hard");
        const tgtZ = (r.zones || []).find((z) => z.type === "TARGET" && z.status !== "CONSUMED" &&
          (r.direction === "bearish" ? (z.low + z.high) / 2 < c : (z.low + z.high) / 2 > c));
        if (c == null || !hardZ || !tgtZ) return null;
        const bull2 = r.direction !== "bearish";
        const rew = bull2 ? (tgtZ.low + tgtZ.high) / 2 - c : c - (tgtZ.low + tgtZ.high) / 2;
        const rsk = bull2 ? c - hardZ.low : hardZ.high - c;
        return rsk > 0 && rew > 0 ? rew / rsk : null;
      };
      listFilter = (rows) => {
        let out = rows.filter((r) =>
          (!states || states.includes(r.state)) &&
          (!tier || tier === "all" || r.tier === tier) &&
          (!dirF || dirF === "all" || r.direction === dirF) &&
          (hideIll !== "1" || !(r.tags || []).includes("ILLIQUID")));
        const bynum = (fn) => (a, b) => (fn(b) ?? -Infinity) - (fn(a) ?? -Infinity)
          || a.ticker.localeCompare(b.ticker);
        if (sort === "fresh") out = [...out].sort((a, b) =>
          String(evDate(b)).localeCompare(String(evDate(a))) || a.ticker.localeCompare(b.ticker));
        else if (sort === "turnover") out = [...out].sort(bynum((r) => r.metrics && r.metrics.avg_turnover_20d));
        else if (sort === "zrr") out = [...out].sort(bynum(zRR));
        return out;
      };
    } else if (navSrc === "specs") {
      file = `data/${market}_spec.json`;
      sOf = (r) => r.symbol;
      hrefFor = (s2) => `chart.html?m=${market}&s=${encodeURIComponent(s2)}&mode=spec&src=specs` +
        (params.get("flt") ? `&flt=${encodeURIComponent(params.get("flt"))}` : "");
      const [grade, sort] = fltRaw;
      listFilter = (rows) => {
        let out = rows.filter((r) => !grade || grade === "all" || r.grade === grade);
        const bynum = (fn, asc) => (a, b) => (asc ? 1 : -1) *
          ((fn(a) ?? (asc ? Infinity : -Infinity)) - (fn(b) ?? (asc ? Infinity : -Infinity)))
          || a.symbol.localeCompare(b.symbol);
        if (sort === "spike") out = [...out].sort(bynum((r) => r.spike_ratio));
        else if (sort === "rr") out = [...out].sort(bynum((r) => r.rr));
        else if (sort === "price") out = [...out].sort(bynum((r) => r.price, true));
        return out;
      };
    }

    fetchJsonOnce(file)
      .then((j) => {
        const list = listFilter((j && j.results) || []).map(sOf);
        const cur = navSrc === "phasemap"
          ? `${symbol.toUpperCase()}|${pmDirWanted || "bullish"}`
          : symbol.toUpperCase();
        const idx  = list.findIndex((s) => String(s).toUpperCase() === cur.toUpperCase());
        if (idx < 0 || list.length < 2) return;   // not in this list → leave nav hidden
        if (navSrc === "phasemap") seenHere(hrefFor(list[idx]));
        wireSteps(idx, list.length, (i) => hrefFor(list[i]), `Setup ${idx + 1} of ${list.length}`);
      })
      .catch(() => {});
  }

  // The way back opens on the chart last looked at (js/util.js chartSeen), also
  // when the browser's back button brings one back from memory.
  function seenHere(href, above) {
    const tell = () => VivekUtil.chartSeen(href, above);
    tell();
    window.addEventListener("pageshow", (e) => { if (e.persisted) tell(); });
  }

  // Row `idx` of `n`: the count, the two arrows, the ←/→ keys and the swipe.
  function wireSteps(idx, n, hrefAt, title) {
    const nav = $("#ct-nav"), prevB = $("#ct-prev"), nextB = $("#ct-next"), posEl = $("#ct-nav-pos");
    nav.hidden = false;
    posEl.textContent = `${idx + 1} / ${n}`;
    nav.title = title;                       // the count, where a 360px phone hides it
    const go = (i) => { if (i >= 0 && i < n) location.href = hrefAt(i); };
    prevB.disabled = idx === 0;
    nextB.disabled = idx === n - 1;
    prevB.onclick = () => go(idx - 1);
    nextB.onclick = () => go(idx + 1);
    document.addEventListener("keydown", (e) => {
      if (e.target && /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return;
      if (e.key === "ArrowLeft")  go(idx - 1);
      if (e.key === "ArrowRight") go(idx + 1);
    });
    // #75: swipe left/right to step the list — but NOT on the chart canvas
    // (it owns horizontal drag for panning) or the drawing layer. Swiping
    // the header / toolbar / footer frame changes setup; a clear, mostly-
    // horizontal flick only.
    let tsX = 0, tsY = 0, onCanvas = false;
    document.addEventListener("touchstart", (e) => {
      const t = e.changedTouches[0]; tsX = t.clientX; tsY = t.clientY;
      onCanvas = !!(e.target.closest && e.target.closest("#chart, .draw-layer, .draw-tools"));
    }, { passive: true });
    document.addEventListener("touchend", (e) => {
      if (onCanvas) return;
      const t = e.changedTouches[0];
      const dx = t.clientX - tsX, dy = t.clientY - tsY;
      if (Math.abs(dx) < 60 || Math.abs(dx) < Math.abs(dy) * 2) return;
      go(dx > 0 ? idx - 1 : idx + 1);        // swipe right → previous, left → next
    }, { passive: true });
  }

  // The base instrument symbol (scalp charts are keyed "<SYM>_<dir>", but the
  // live feeds want just "<SYM>").
  const baseSymbol = market === "scalp"
    ? symbol.replace(/_(long|short)$/i, "")
    : symbol;

  // Pull the scan-results row for this symbol so the live fallback can still
  // show grade / entry / stop / target even when the per-ticker chart JSON is
  // missing. Resolves to null if the results file or row isn't found.
  function fetchResultMeta() {
    const isScalp = market === "scalp";
    const { file, sOf } = scanSource();
    const want = symbol.toUpperCase();
    return fetchJsonOnce(file)
      .then((j) => {
        const rows = (j && j.results) || [];
        const found = rows.find((r) => String(sOf(r)).toUpperCase() === want);
        // Carry the per-scan currency onto a COPY of the row so the fallback
        // labels match (the parsed file is shared with the other readers).
        const row = found && j
          ? Object.assign({}, found, { currency_symbol: found.currency_symbol || j.currency_symbol || "$" })
          : found;
        // v5 payload split (2026-07-31): a split summary carries LITE plans
        // only, and the ladder below draws full per-TF plans + markers. Join
        // the detail sidecar for THIS symbol before handing the row on. A
        // failed sidecar fetch degrades to the summary row — the headline
        // entry/SL/TP fields still live there, so the chart still renders
        // its ladder; only per-TF depth is lost.
        if (row && j && +j.schema_version >= 5 && mode === "vivek" && !isScalp) {
          return fetch(`data/${market}_vivek_detail.json`, { cache: "no-cache" })
            .then((r) => (r.ok ? r.json() : null))
            .then((dj) => {
              const extra = dj && dj.rows && dj.rows[row.symbol];
              return extra ? Object.assign({}, row, extra) : row;
            })
            .catch(() => row);
        }
        return row || null;
      })
      .catch(() => null);
  }

  // IGNITION-only coins (2026-09-28): the lens lists names VIVEK has no row for
  // (28 of its rows at the time; TAO ran 7 days off the deck), and with no scan
  // row VIVEK_CRYPTO_SRC stayed at its Yahoo default — so the chart asked Yahoo
  // for "<SYM>-USD", which for TAO is not Bittensor, and failed with "No chart
  // data". The Ignition row names the venue its identity-checked bars came
  // from (`source`); hand it on in the scan row's shape (`data_source`) so
  // pmOnlyFallback / cryptoSrcFor read it unchanged. Crypto only (the lens's
  // market); a missing file or row resolves null and the chart draws as before.
  function ignitionMeta() {
    if (market !== "crypto") return Promise.resolve(null);
    const want = symbol.toUpperCase();
    return fetch(`data/ignition/${market}.json`, { cache: "no-cache" })
      .then((r) => (r.ok ? r.json() : null))
      .then((j) => {
        const row = ((j && j.results) || []).find((r) => String(r.symbol || "").toUpperCase() === want);
        if (!row) return null;
        return { symbol: row.symbol, name: row.name || row.symbol, data_source: row.source || "",
                 price: row.price != null ? row.price : null, asset_type: "crypto" };
      })
      .catch(() => null);
  }

  // No static chart anywhere → render from live history instead of dead-ending.
  function fallbackFromLive() {
    fetchResultMeta().then((meta) => liveFallback(baseSymbol, meta)).catch(bootFail);
  }
  // A throw anywhere in a builder (vivekFallback / pmOnlyFallback /
  // momentumFallback / liveFallback) used to become an unhandled rejection:
  // fail() never ran and "Loading chart…" stayed up for good with no Retry
  // (audit B12). Now it lands on the error state, which carries Retry.
  function bootFail(e) {
    try { console.error("chart: render failed", e); } catch (_) {}
    fail(`Couldn't draw the chart for ${String(baseSymbol || symbol).toUpperCase()} — something in its data was unexpected.`);
  }

  // ── Mobile control sheet (UX top-10 #7, 2026-07-26) ───────────────────────
  // On phones the drawing tools floated cramped over the canvas corner and the
  // Share/PNG actions sat below the fold. A ✏ FAB now opens a bottom sheet
  // holding those SECONDARY controls in thumb reach — the existing DOM nodes
  // are MOVED in (listeners intact), so nothing is re-wired. The timeframe bar
  // deliberately stays visible under the canvas: it's the most-used control
  // and never belongs behind an extra tap. Desktop unchanged.
  function initMobileSheet() {
    if (!window.matchMedia || !matchMedia("(max-width: 560px)").matches) return;
    const tools = document.getElementById("draw-tools");
    const share = document.getElementById("cf-share");
    const png = document.getElementById("cf-png");
    const tv = document.getElementById("cf-tv");
    const plan = document.getElementById("cf-plan");   // Fix-10 #4 rides along
    if (!tools) return;
    const fab = document.createElement("button");
    fab.id = "ct-fab"; fab.type = "button";
    fab.setAttribute("aria-haspopup", "dialog");
    fab.setAttribute("aria-expanded", "false");
    fab.title = "Chart tools — draw, share, export";
    fab.setAttribute("aria-label", "Chart tools");
    fab.textContent = "✏";
    const scrim = document.createElement("div");
    scrim.id = "ct-sheet-scrim"; scrim.hidden = true;
    const sheet = document.createElement("div");
    sheet.id = "ct-sheet"; sheet.hidden = true;
    sheet.setAttribute("role", "dialog");
    sheet.setAttribute("aria-label", "Chart tools");
    const secTools = document.createElement("div");
    secTools.className = "cts-sec";
    secTools.innerHTML = `<div class="cts-hd">Draw</div>`;
    secTools.appendChild(tools);            // move — listeners ride along
    // Fix-10 #9: an ANALYZE section — initReplay/initCompare drop their
    // buttons here on phones (instead of crowding the timeframe row).
    const secAn = document.createElement("div");
    secAn.className = "cts-sec";
    secAn.innerHTML = `<div class="cts-hd">Analyze</div>`;
    const anRow = document.createElement("div");
    anRow.className = "cts-actions";
    secAn.appendChild(anRow);
    const secActs = document.createElement("div");
    secActs.className = "cts-sec";
    secActs.innerHTML = `<div class="cts-hd">Share</div>`;
    const actRow = document.createElement("div");
    actRow.className = "cts-actions";
    [plan, share, png, tv].forEach((el) => { if (el) actRow.appendChild(el); });
    secActs.appendChild(actRow);
    sheet.appendChild(secTools); sheet.appendChild(secAn); sheet.appendChild(secActs);
    const setOpen = (open) => {
      sheet.hidden = !open; scrim.hidden = !open;
      fab.setAttribute("aria-expanded", open ? "true" : "false");
    };
    window.__ctSheet = { close: () => setOpen(false), analyzeRow: anRow, fab };
    fab.addEventListener("click", () => setOpen(sheet.hidden));
    scrim.addEventListener("click", () => setOpen(false));
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !sheet.hidden) { setOpen(false); fab.focus(); }
    });
    document.body.append(scrim, sheet);
    // UI100 #84 (2026-10-20): the button lives in the timeframe row (render()
    // re-docks it after rebuilding the row), not fixed over the page. Until
    // the first paint it waits there, hidden with the rest of the row.
    const tgl = document.getElementById("tf-toggle");
    (tgl || document.body).appendChild(fab);
    // The FAB follows the sheet, not the viewport width (chart.css): rotate a
    // phone to landscape and the controls are still one tap away
    // (REFINE200 #113).
    document.body.classList.add("ct-has-sheet");
  }

  // UI100 #79 (2026-10-20): on a phone the header is one line (chart.css) and
  // ⋯ opens the rest -- market, the quote's state, HIGH CONVICTION,
  // the data-honesty chips. A warning chip in there lights a dot on the
  // button, so a closed group never hides a "don't trust this blindly" note
  // without a trace. Those chips are un-hidden by fetches that land at any
  // time, so the dot follows their `hidden` attribute, not a call site.
  function initHeaderMore() {
    const btn = $("#ct-more"), extra = $("#ct-extra"), top = $(".chart-top");
    if (!btn || !extra || !top) return;
    btn.addEventListener("click", () => {
      const open = top.classList.toggle("is-open");
      btn.setAttribute("aria-expanded", open ? "true" : "false");
    });
    const sync = () => btn.classList.toggle("has-warn",
      [...extra.querySelectorAll(".ct-fundwarn")].some((w) => !w.hidden));
    if (typeof MutationObserver === "function") {
      new MutationObserver(sync).observe(extra, { subtree: true, attributes: true, attributeFilter: ["hidden"] });
    }
    sync();
  }

  // The daily and hourly prices a listed stock's chart opens on, asked for at
  // once instead of after the scan and PhaseMap files have arrived. The route
  // boot() then picks reads these replies through the same yahooBars call it
  // always made (a name with no plan that draws PhaseMap's saved candles leaves
  // the daily one unread). Crypto is left out: its source comes from its scan row.
  function startStockPrices() {
    if (market !== "asx" && market !== "nasdaq") return;
    const yf = yfTickerFor(baseSymbol, null);
    if (isMomentum || !fewPlans) yahooBars(yf, DAILY_RANGE, "1d", false, true);
    yahooBars(yf, "2y", "1h", false, true);
  }

  function boot() {
    initOffline();
    initHeaderMore();
    initMobileSheet();
    wireShare();
    if (!symbol) { emptyState(); return; }
    wireScanNav();
    wireBotPosBanner();
    // A real journal position (he=/hs= on the link) always wins over whatever
    // the live scan or PhaseMap would guess for this ticker — see heldPlan /
    // heldPlanFallback above. Checked before the VIVEK/PhaseMap/live-fallback
    // ladder below so a held trade never gets shown someone else's setup.
    if (heldPlan) {
      try { Promise.resolve(heldPlanFallback(baseSymbol, heldPlan)).catch(bootFail); }
      catch (e) { bootFail(e); }
      return;
    }
    if (isVivek || isMomentum) startStockPrices();
    // VIVEK has no per-ticker static chart files — render the 200 SMA reaction
    // live (with the full 5.0 level ladder). Three-tier fallback so a ticker
    // link NEVER dead-ends (owner rule 2026-07-02 after a journal name whose
    // setup had ended showed "Chart unavailable"):
    //   1. live VIVEK plan  -> full ladder chart (+ zones overlay if any)
    //   2. PhaseMap setup   -> zones-as-ladder chart
    //   3. neither          -> plain candles + SMAs, always renders
    // MOMENTUM: its own payload, its own stack, and the Pine template's Auto
    // box in place of the 5.0 ladder. The PhaseMap fetch runs alongside but
    // returns null unless ?pm=1 (fetchPhaseMapRec), so zones are opt-in.
    if (isMomentum) {
      Promise.all([momentumRow(baseSymbol), fetchPhaseMapRec()]).then(([mom, rec]) => {
        pmRec = rec;
        return momentumFallback(baseSymbol, mom);
      }).catch(bootFail);
      return;
    }
    if (isVivek) {
      Promise.all([fetchResultMeta(), fetchPhaseMapRec()]).then(([meta, rec]) => {
        pmRec = rec;
        const hasPlan = meta && meta.entry != null && meta.stop != null && meta.tp1 != null;
        if (hasPlan) { vivekFallback(baseSymbol, meta); return; }
        // rec may be null -> plain chart. No VIVEK row at all: the Ignition
        // row (if any) stands in, so the chart draws the venue that priced it.
        return (meta ? Promise.resolve(meta) : ignitionMeta())
          .then((m) => pmOnlyFallback(baseSymbol, m, rec));
      }).catch(bootFail);
      return;
    }
    // Non-VIVEK modes: straight to live bars. The static-chart fetch that used
    // to sit here could only ever 404 (see the note at the top of the file).
    fallbackFromLive();
  }

  boot();
})();
