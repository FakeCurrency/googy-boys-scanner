/* Paper-trade journal — Claude's paper book (data/vivek_bot_book.json),
 * written server-side every scan and read-only here. (The manual "Me" book
 * that sat beside it — localStorage + KV sync — was removed 2026-09-21.)
 *
 * The book is sized by the VIVEK bot rules: a fixed $2,500 of notional per
 * position out of a $150,000 book (60 slots; 30 × $5,000 from 2026-07-28 until
 * the owner's 2026-09-27 resize). $ P&L uses 1R = the $ risked —
 * which under fixed sizing VARIES per trade with the stop distance, instead
 * of being the same 0.35% of equity every time.
 *
 *  All R/$ and equity curves are computed at render time from the book's
 *  server-side marks, which every scan refreshes.
 */
(() => {
  "use strict";
  const $  = (s) => document.querySelector(s);

  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const up  = (s) => esc(String(s == null ? "" : s).toUpperCase());
  // Numbers headed for an attribute — digits only, so attribute-safe by
  // construction, and a missing value stays missing rather than becoming the
  // empty string that `+` would silently read as 0. Mirrors app.js.
  const numAttr = (v) => (v == null || !isFinite(+v)) ? "" : String(+v);

  const GRADE_CLS = { "A+": "g-aplus", "A": "g-a", "B+": "g-b", "B": "g-b", "WATCH": "g-c", "C": "g-c" };
  const rcls = (r) => (r >= 0 ? "r-pos" : "r-neg");
  // Rounded BEFORE the sign is chosen (audit F3, 2026-12-02): a -0.001R value
  // printed "-0.00R". `|| 0` folds the -0 that rounding leaves into +0.
  const rfmt = (r) => (r == null || isNaN(r) ? "—" : ((v) => (v >= 0 ? "+" : "") + v.toFixed(2) + "R")(+(+r).toFixed(2) || 0));
  // #81: bucket a realised-R into a colour-scale class. Wins run open-ended
  // (+3R happens); losses are capped near the -1R stop, so the scale is
  // asymmetric — deeper green the bigger the win, red past the full stop.
  const rBucket = (r) =>
    r == null || isNaN(r) ? "rc-na"
    : r >= 2 ? "rc-p3" : r >= 1 ? "rc-p2" : r > 0 ? "rc-p1"
    : r === 0 ? "rc-flat" : r > -1 ? "rc-n1" : "rc-n2";
  // A realised-R rendered as a filled colour-scale chip (#81).
  const rChip = (r) => `<span class="jr-rchip ${rBucket(r)}">${rfmt(r)}</span>`;
  // ONE formatter per (locale, options), built once and reused. Building an
  // Intl formatter is the slow part of toLocaleString: the page made a new
  // one for every price, dollar figure and date in every row, which was about
  // half the time the first paint took (profiled 2026-12-16). The output is
  // the same text toLocaleString gives for the same locale and options.
  const _fmtMemo = new Map();
  const _memoFmt = (Ctor, tag, loc, o) => {
    const k = tag + (loc || "") + JSON.stringify(o || {});
    let f = _fmtMemo.get(k);
    if (!f) { f = new Ctor(loc, o); _fmtMemo.set(k, f); }
    return f;
  };
  const DTF = (loc, o) => _memoFmt(Intl.DateTimeFormat, "d", loc, o);
  const NF = (loc, o) => _memoFmt(Intl.NumberFormat, "n", loc, o);
  const pcls = (v) => (v >= 0 ? "r-pos" : "r-neg");
  const dfmt = (v) => (v == null || isNaN(v) ? "—" : (v >= 0 ? "+" : "-") + "$" + NF(undefined, { maximumFractionDigits: 0, minimumFractionDigits: 0 }).format(Math.abs(v)));
  const d2   = (v) => (v == null || isNaN(v) ? "—" : (v >= 0 ? "+" : "-") + "$" + NF("en-AU", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(Math.abs(v)));
  // PRICE FORMATTING (UI pass 2026-08-18). A flat `maximumFractionDigits: 6`
  // let every float artefact the engine produces reach the screen: entries as
  // 34.279999 / 182.589996, stops as 21.934136 / 108.716691. Six decimals on a
  // stop reads as machine output, not a price, and it was the most visually
  // damaging thing on the page. Precision now follows MAGNITUDE, which is what
  // decides how many decimals carry information: a $182 stock quotes in cents,
  // a $1.45 ASX name in tenths of a cent, a sub-cent micro-cap needs the tail.
  // DISPLAY ONLY - no stored value, no R, no sizing, nothing the bot reads.
  const px   = (v) => {
    if (v == null || isNaN(v)) return "—";
    const n = +v, a = Math.abs(n);
    // Under $1 the decimals follow the leading digit: four significant figures
    // (audit F2, 2026-12-02). The old fixed 6 decimals cut a 0.0000091 crypto
    // mark to 0.000009 and anything under 5e-7 to "0". Capped at 12 places.
    const dp = a >= 10 ? 2 : a >= 1 ? 3
      : a > 0 ? Math.min(12, Math.max(4, 3 - Math.floor(Math.log10(a)))) : 2;
    // $1 and over always carries its cents (218.90 beside 221.92, not
    // 218.9): a column of prices lines up by the decimal.
    return NF(undefined, { minimumFractionDigits: a >= 1 ? 2 : 0, maximumFractionDigits: dp }).format(n);
  };
  const round = (v, n) => +(+v).toFixed(n);

  // FETCH TIMEOUTS (audit 2026-12-02). A request that never answers used to
  // hold the page on "Loading…" for as long as the browser cared to wait.
  // Every read and the one write on this page now give up after
  // FETCH_TIMEOUT_MS, landing in the same error state a failed request does
  // (and the 3-minute refresh retries the reads). AbortSignal.timeout where
  // the browser has it, else an AbortController + setTimeout.
  const FETCH_TIMEOUT_MS = 15000;
  // One implementation for every page: js/util.js (deadline + fallback).
  const timeoutSignal = (ms) => VivekUtil.timeoutSignal(ms || FETCH_TIMEOUT_MS);
  const fetchT = (url, opts, ms) => fetch(url, VivekUtil.timedInit(opts, ms || FETCH_TIMEOUT_MS));
  // The same cap on a promise this file does not own (nav.js's shared book
  // read): it rejects with a `timeout` error the callers already handle.
  const withTimeout = (p, ms) => VivekUtil.withTimeout(p, ms || FETCH_TIMEOUT_MS);
  const isTimeoutErr = (e) => !!e && (e.timeout === true || e.name === "TimeoutError" || e.name === "AbortError");

  // "market:SYMBOL" → { grade, dir } from that market's own latest scan: the
  // grade fallback for rows that lack one, plus the direction flipChip compares
  // against. By ticker alone it gave Peet (PPC, ASX) the reading of Pilgrim's
  // Pride (PPC, NASDAQ) until 22 Dec 2026. No key = no reading: that scan does
  // not list the name, or its file has not loaded.
  const scanMeta = new Map();
  // "market:SYMBOL" → last scan price. Read only by openMetric's non-bot
  // branch, which served the manual book (removed 2026-09-21); bot rows carry
  // server-side marks.
  const scanPrice = new Map();
  // "market:SYMBOL" → how many sessions old that price is. SPARSE, mirroring the
  // scan's own `price_age`: a key is present ONLY when the mark is older than
  // today, so absent means fresh (TOP100 #24).
  //
  // Why this exists: a scan back-fills any ticker Yahoo dropped from the
  // last-good frame cache, and that cached close is published into `prices`
  // looking exactly like a live one. The bot's server-side marks come off the
  // same merged frames that feed that map — so a name Yahoo has not returned in
  // a week was drawing a week-old close as its current price, computing an
  // unrealised R off it, and showing nothing at all to say so. The number is not wrong so much as it is
  // not what it claims to be, and that is the failure worth surfacing.
  //
  // The cache is only one way to get there, and by Dec 2026 the rare one: of the
  // 418 ASX names with an age on 22 Dec none came from it. A name that has not
  // traded yet, or has stopped trading, carries an age too, so the badge names
  // the DAY the price is from and never a cause (staleNote).
  const scanAge = new Map();
  const ageOf = (key) => scanAge.get(key) || 0;
  const staleWord = (d) => `${d} session${d === 1 ? "" : "s"}`;
  // "market" → the market's own calendar date of the scan those ages were
  // measured on (the slim prices file's generated_at). shutAge and staleAge
  // (beside noSession, below) read it: a scan that ran on a day the exchange
  // was shut has no close newer than the last session's for ANY name.
  const scanDay = new Map();
  // ... and the instant itself (ms): how old that market's marks are (marksAge).
  const scanAt = new Map();
  // Markets whose prices file failed on the LATEST load. Their scan day and
  // ages above are then the last good file's: still right for the badge, but
  // the book is read separately and may be newer, so the headline's "shut
  // ...: last session's closes" note is left out for them until a good load.
  const scanMiss = new Set();

  // ── VIVEK sizing + cost model (live source: data/bot_rules.json) ───────────
  // ONE book of 60 slots across all three markets, $2,500 a position, $150,000
  // total (owner, 2026-09-27; 30 × $5,000 from 2026-07-28). Was 3 × $10k risk-%
  // books before that; the account is now a single $150k pool, so starting
  // capital is EQUITY, not 3 × EQUITY (the old START_CAPITAL constant was
  // exactly that 3× product and is now gone).
  // Everything below is an OFFLINE FALLBACK only — loadBotRules() overrides
  // from bot_rules.json (published from scanner/config.py every scan), so this
  // file can never drift from the executing bot silently again.
  let EQUITY = 150000;                     // fallback — bot_rules.account_equity wins
  let POSITION_NOTIONAL = 2500;            // fallback — 0 would mean risk-% mode
  // True only once bot_rules.json has PUBLISHED position_notional. The
  // off-scale $ marker (legacySized) keys on it: a marker about SCALE must
  // never be driven by the hand-typed fallback above.
  let NOTIONAL_LIVE = false;
  let RISK_PCT = 0.35;                     // adopted + drift-checked only (the JS sizer went, REFINE200 #94)
  const money0 = (v) => "$" + NF(undefined).format(Math.round(v));
  // Starting capital shown to the user. Derived, never hardcoded, so it tracks
  // whatever the bot publishes.
  const startCapital = () => EQUITY;
  const LEVERAGE = { asx: 5, nasdaq: 5, crypto: 3 };                    // fallback
  // Exit ladder — FALLBACK ONLY. The live one is scanner/config.py
  // VIVEK_TP_SCALE_LONG / _SHORT, published as bot_rules.tp_scale and adopted
  // by loadBotRules() below (TOP100 #33). Note it sums to 0.90 by design: a
  // 10% runner is left on after TP3 and is closed by hand.
  const SCALE = { long: [0.25, 0.50, 0.15], short: [0.50, 0.25, 0.15] };
  const COMMISSION_BPS = { asx: 2, nasdaq: 1, crypto: 6, default: 2 };  // fallback
  const SLIPPAGE_BPS   = { asx: 5, nasdaq: 4, crypto: 8, default: 5 };  // fallback
  // The 28-day time stop (config VIVEK_BOT_MAX_HOLD_DAYS; 0 = off). FALLBACK
  // ONLY: loadBotRules adopts bot_rules.max_hold_days. The open table's
  // countdown reads it (2026-11-02).
  let MAX_HOLD_DAYS = 28;
  // The exchanges' full-day closures, { market: { "YYYY-MM-DD": name } }
  // (config MARKET_HOLIDAYS, published as bot_rules.market_holidays and
  // adopted by loadBotRules). The bot books nothing on one, so the countdown
  // rolls past it. No fallback copy on purpose: without the rules file only
  // weekends roll, and a date is never typed twice (2026-12-22).
  let HOLIDAYS = {};
  // bot_rules.json `capacity` (the owner's "20 more", 2 Nov): the days slots
  // free as time stops fall due, and each market's GICS sector load. null
  // until the rules load -- the lines it feeds then say nothing, never a guess.
  let CAPACITY = null, MAX_OPEN = null, SECTOR_CAP = 0;
  // Each market's own calendar (config MARKETS[m].timezone). The engine
  // counts a position's days held against the MARKET's date, not the
  // viewer's, so the countdown does too (pinned by test_js_config_mirrors).
  const MARKET_TZ = { asx: "Australia/Sydney", nasdaq: "America/New_York", crypto: "UTC" };

  // The page's ONE read of the book and the rules (nav.js window.VivekBook,
  // REFINE200 #68): stalled.js and the status sheet read the same promise, so
  // the ~370 KB book crosses the network once per page load instead of three
  // or four times. `fresh` is the 3-minute refresh. The direct fetch is the
  // fallback for a page without the shared loader.
  const sharedRead = (kind, fresh) => {
    const VB = typeof window !== "undefined" ? window.VivekBook : null;
    if (VB) return withTimeout(kind === "book" ? VB.get({ fresh }) : VB.rules({ fresh }));
    return fetchT(kind === "book" ? "data/vivek_bot_book.json" : "data/bot_rules.json", { cache: "no-cache" })
      .then((r) => {
        if (!r.ok) { const e = new Error("HTTP " + r.status); e.status = r.status; throw e; }
        return r.json();
      });
  };

  // Adopt the EXECUTING bot's numbers; warn when the JS fallbacks have drifted.
  async function loadBotRules(fresh) {
    try {
      const j = await sharedRead("rules", fresh);
      const drift = {};
      // account_equity + position_notional joined the published set on
      // 2026-07-28 with the fixed-notional switch. A bot_rules.json older than
      // that omits them, so `typeof === "number"` (not `!= null`) is what keeps
      // the fallbacks standing rather than zeroing the book on a stale file.
      for (const [key, cur, set] of [
        ["risk_pct", () => RISK_PCT, (v) => { RISK_PCT = v; }],
        ["account_equity", () => EQUITY, (v) => { EQUITY = v; }],
        ["position_notional", () => POSITION_NOTIONAL, (v) => { POSITION_NOTIONAL = v; }],
      ]) {
        if (typeof j[key] === "number" && j[key] !== cur()) {
          drift[key] = { fallback: cur(), live: j[key] };
          set(j[key]);
        }
      }
      // Outside the drift loop on purpose: that loop only fires when live and
      // fallback DIFFER, and since 2026-09-27 they agree (2500 === 2500).
      if (typeof j.position_notional === "number") NOTIONAL_LIVE = true;
      // The time stop the countdown counts to. 0 is a real value (off), so
      // the test is the type, never truthiness.
      if (typeof j.max_hold_days === "number" && isFinite(j.max_hold_days)) MAX_HOLD_DAYS = j.max_hold_days;
      adoptHolidays(j);
      CAPACITY = j.capacity && typeof j.capacity === "object" ? j.capacity : null;
      if (typeof j.max_open_total === "number" && j.max_open_total > 0) MAX_OPEN = j.max_open_total;
      if (typeof j.max_per_sector === "number") SECTOR_CAP = j.max_per_sector;
      // The current cycle and the cells it trades (REFINE200 #37/#125): read,
      // never hard-coded, so the next cycle's scoreboard needs no edit here.
      if (typeof j.cycle_tag === "string" && j.cycle_tag.trim()) LIVE_CYCLE = j.cycle_tag.trim();
      const cells = cellsOf(j.entry_cells);
      if (cells) ENTRY_CELLS = cells;
      // Which closes are the RULES' (NEXT100 #9): config VIVEK_BOT_RULES_EXITS
      // as published. Adopted IN PLACE (the SCALE pattern), so the decider
      // split, the mechanism line, the cumulative-R chart, the cycle board and
      // the checkpoint strip all follow config with no edit here. A missing,
      // empty or malformed list keeps the fallback literal.
      const ex = j.rules_exits;
      if (Array.isArray(ex) && ex.length && ex.every((x) => typeof x === "string" && x.trim())) {
        const live = ex.map((x) => x.trim().toLowerCase());
        if (live.join("|") !== MECHANICAL_EXITS.join("|")) {
          drift.rules_exits = { fallback: MECHANICAL_EXITS.slice(), live: live.slice() };
          MECHANICAL_EXITS.splice(0, MECHANICAL_EXITS.length, ...live);
        }
      }
      // The exit ladder (TOP100 #33). These three fractions decide how much of
      // a position each TP books. The page used them for the manual book's R;
      // since that went (2026-09-21) nothing here reads SCALE — every R shown is
      // the server's — so it is adopted and drift-logged only (journal_money
      // pins that it can be replaced). They were a hand-typed copy of
      // scanner/config.py VIVEK_TP_SCALE_LONG/SHORT that nothing compared. A
      // trade already carries its own `scale` from the day it was taken
      // so adopting a new ladder only ever affects positions opened from here
      // on, which is the correct scope.
      if (j.tp_scale && typeof j.tp_scale === "object") {
        for (const side of ["long", "short"]) {
          const v = j.tp_scale[side];
          if (!Array.isArray(v) || v.length !== 3 || !v.every((x) => typeof x === "number")) continue;
          if (v.every((x, i) => x === SCALE[side][i])) continue;
          drift["tp_scale." + side] = { fallback: SCALE[side].slice(), live: v.slice() };
          SCALE[side] = v.slice();
        }
      }
      for (const [key, tgt] of [["leverage", LEVERAGE], ["commission_bps", COMMISSION_BPS], ["slippage_bps", SLIPPAGE_BPS]]) {
        const src = j[key];
        if (!src || typeof src !== "object") continue;
        for (const k in tgt) {
          if (typeof src[k] === "number" && src[k] !== tgt[k]) {
            drift[key + "." + k] = { fallback: tgt[k], live: src[k] };
            tgt[k] = src[k];
          }
        }
      }
      if (Object.keys(drift).length) {
        console.warn("[journal] fallbacks drifted from bot_rules.json (scanner/config.py) — live values now in effect:", drift);
        RULES_GEN++;  // no reader since 2026-09-21; journal_money.test pins the bump
      }
    } catch (_) { /* offline — fallbacks stand */ }
  }

  const STOCK_TYPES = new Set(["asx", "nasdaq", "commodity", "index"]);
  const NONCRYPTO = new Set(["NAS100","US30","SPX500","GER40","UK100","JP225",
    "GOLD","SILVER","OIL","WTI","BRENT","NATGAS","COPPER","PLATINUM","PALLADIUM","WHEAT","COFFEE"]);

  function isCryptoTrade(t) {
    // Bot trades carry `market` ("asx"/"nasdaq"/"crypto"); manual trades from the
    // chart carry `asset_type`. Prefer whichever is set so a bot ASX position is
    // never mistaken for crypto (which would misprice + misclassify it).
    const a = (t && (t.market || t.asset_type)) || null;
    if (a === "crypto") return true;
    if (STOCK_TYPES.has(a)) return false;
    if (a == null || a === "") return !NONCRYPTO.has(String((t && t.symbol) || "").toUpperCase());
    return false;
  }
  // Market key for sizing/costs: crypto / asx / nasdaq (stocks default to nasdaq fees).
  function marketOf(t) {
    if (isCryptoTrade(t)) return "crypto";
    if (t.market === "asx" || t.asset_type === "asx") return "asx";
    return "nasdaq";
  }

  // (sizeOf and costR — JS mirrors of vivek_bot.size_position and
  // vivek_journal._cost_r — had no caller on the page since the manual journal
  // went, 2026-09-21: every bot row arrives sized and netted by the server.
  // Deleted with their test slices, REFINE200 #94.)

  const rOf = (price, entry, risk, isLong) => (isLong ? (price - entry) : (entry - price)) / risk;

  // ── an open row's PRICE, its room to the stop and the next target, and its
  //    time stop (2026-11-02, owner items 8/9) ────────────────────────────────
  const finiteOr = (v) => (typeof v === "number" && isFinite(v) ? v : null);
  // The price the server last marked this row at. `last_mark` is the mark
  // itself. The old Now cell rebuilt a price from unreal_r instead, and
  // unreal_r is scaled to the share still OPEN (vivek_guard._unreal_r): once
  // TP1 has booked 25%, entry + unreal_r x risk sits a quarter of the way
  // short of the real price. The fallback below undoes that scaling (1 -
  // booked_pct is vivek_guard._remaining) for a row that carries no mark.
  function markOf(t) {
    const m = finiteOr(t.last_mark);
    if (m != null && m > 0) return m;
    const ur = finiteOr(t.unreal_r), risk = finiteOr(t.risk), entry = finiteOr(t.entry);
    const rem = Math.min(1, Math.max(0, 1 - (finiteOr(t.booked_pct) || 0)));
    if (ur == null || !(risk > 0) || entry == null || !(rem > 0)) return null;
    const perUnit = ur / rem;
    return String(t.direction || "long").toLowerCase() === "short" ? entry - perUnit * risk : entry + perUnit * risk;
  }
  // Distance from the current mark to the stop, and to the next target the
  // ladder has not booked, in R of the ORIGINAL risk (the row's `risk`, 1R at
  // entry) -- price distance, not P&L, so a part-booked runner reads the same
  // as a fresh row. Past TP1 the stop sits at breakeven, so "to stop" is then
  // the cushion above entry. Past TP3 there is no target left (null).
  function roomOf(t) {
    const risk = finiteOr(t.risk), mark = markOf(t), stop = finiteOr(t.stop);
    if (!(risk > 0) || mark == null) return { stop: null, target: null, tp: null };
    const short = String(t.direction || "long").toLowerCase() === "short";
    const next = !t.tp1_hit ? ["TP1", t.tp1] : !t.tp2_hit ? ["TP2", t.tp2] : !t.tp3_hit ? ["TP3", t.tp3] : [null, null];
    const tpPx = finiteOr(next[1]);
    const toStop = stop == null ? null : (short ? stop - mark : mark - stop) / risk;
    const toTarget = tpPx == null ? null : (short ? mark - tpPx : tpPx - mark) / risk;
    return { stop: finiteOr(toStop), target: finiteOr(toTarget), tp: tpPx == null ? null : next[0] };
  }
  // A market's calendar date ("YYYY-MM-DD") at an instant.
  function marketDay(mkt, ms) {
    try {
      return DTF("en-CA", { timeZone: MARKET_TZ[mkt] || "UTC",
        year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(ms));
    } catch (_) { return new Date(ms).toISOString().slice(0, 10); }
  }
  // bot_rules.market_holidays -> HOLIDAYS: the days the exchange is shut, the
  // engine's own table. A missing or malformed one changes nothing (the
  // weekend-only roll, or the last good table on a refresh).
  function adoptHolidays(j) {
    const hol = j && j.market_holidays;
    if (hol && typeof hol === "object" && !Array.isArray(hol)) HOLIDAYS = hol;
  }
  // A SHUT DAY, as the engine reads one (scanner/time_stop.py no_session): a
  // stock market has no session at all on a weekend or on a full-day closure
  // in HOLIDAYS; crypto trades every day. `dayMs` is a UTC-midnight date.
  // holidayOf names the closure (null on any other day, weekends included).
  // The engine's test is KEY MEMBERSHIP, so a listed day is shut here too
  // whatever its name holds: one that is empty or not text reads as a plain
  // "exchange holiday" in the tooltip, never as an open day.
  // `table` is the adopted HOLIDAYS unless a caller hands in its own copy of
  // bot_rules.market_holidays (stalled.js does, through timeStopOf below).
  function holidayOf(mkt, dayMs, table = HOLIDAYS) {
    const shut = (table || {})[mkt];
    const iso = new Date(dayMs).toISOString().slice(0, 10);
    if (!shut || typeof shut !== "object" || !Object.prototype.hasOwnProperty.call(shut, iso)) return null;
    return typeof shut[iso] === "string" && shut[iso] ? shut[iso] : "exchange holiday";
  }
  function noSession(mkt, dayMs, table = HOLIDAYS) {
    if (mkt === "crypto") return false;
    const wd = new Date(dayMs).getUTCDay();
    return wd === 0 || wd === 6 || holidayOf(mkt, dayMs, table) != null;
  }
  // A scan still runs on a day the exchange is shut (the bot books nothing on
  // it), and on that day EVERY name's newest close is the last session's, so
  // the scan's price_age is 1 or more across the whole market. That is not
  // what the stale badge is for (one name's price falling behind the rest),
  // and badging all 60 rows teaches the eye to read past it.
  // shutAge = how old the newest close CAN be on the day of the latest scan:
  // 0 unless that day is a LISTED closure, then the days back to the last
  // session (the closure, plus any weekend or closure before it). A scan on a
  // plain weekend gets no allowance, as before this existed: scheduled scans
  // do not run then, and one started by hand still badges every stock row.
  function shutAge(mkt, day = scanDay.get(mkt), table = HOLIDAYS) {
    const d0 = Date.parse(day || "");
    if (!isFinite(d0) || holidayOf(mkt, d0, table) == null) return 0;
    let n = 0;
    for (let d = d0; n < 14 && noSession(mkt, d, table); d -= 864e5) n++;
    return n;
  }
  // The age the stale badge shows for a held row: 0 while the mark is no older
  // than the last session's close, the scan's own figure once it is.
  function staleAge(mkt, sym) {
    const d = ageOf(mkt + ":" + String(sym || "").toUpperCase());
    return d > shutAge(mkt) ? d : 0;
  }
  // What the badge says of a held row's price, "" while it is as new as the
  // scan. A share the run has stamped as not trading (last_trade_day: a whole
  // session has gone by without a trade) says since when: the feed back-fills
  // its missed days with flat bars, so its age never read more than one session
  // however long it had been halted (PPC, 22 Dec 2026). Any other old price
  // says the day it is from, off the row's own last_mark_day; a row marked on
  // the scan's own day is not old, whatever the scan's copy of the name was.
  function staleNote(t) {
    const day = (iso) => /^\d{4}-\d\d-\d\d$/.test(iso || "") && !isNaN(Date.parse(iso)) ? prDate(iso) : "";
    if (day(t.last_trade_day)) return `no trade since ${day(t.last_trade_day)}`;
    const mkt = marketOf(t), d = staleAge(mkt, t.symbol), from = day(t.last_mark_day);
    if (!d || (from && t.last_mark_day >= scanDay.get(mkt))) return "";
    return from ? `price from ${from}` : `close ${staleWord(d)} old`;
  }
  // The headline's one note for it, e.g. "ASX + NASDAQ shut Fri, 25 Dec
  // (Christmas Day): last session's closes" -- the stock markets among `rows`
  // whose latest scan ran on a listed closure ("" when none did).
  function shutScanNote(rows) {
    const by = new Map();
    for (const mkt of new Set(rows.map(marketOf))) {
      const day = scanDay.get(mkt);
      const name = day ? holidayOf(mkt, Date.parse(day)) : null;
      // ... and for a market whose BOOK rows are already marked off a later bar
      // (last_mark_day): a failed load can reach this page as a good one, when
      // the service worker answers a dead request with its last cached copy.
      const moved = rows.some((t) => marketOf(t) === mkt && String(t.last_mark_day || "") > day);
      if (!name || scanMiss.has(mkt) || moved) continue;
      const k = day + "|" + name.replace(/ \(observed.*$/, " observed");
      by.set(k, (by.get(k) || []).concat(String(mkt).toUpperCase()));
    }
    // Two closures (NASDAQ's Friday and the ASX's Monday, 28 Dec 2026) share
    // ONE tail: said per closure the line ran to five rows on a phone.
    const parts = Array.from(by.entries()).sort().map(([k, ms]) => {
      const [day, name] = k.split("|");
      return `${ms.sort().join(" + ")} shut ${dueLabel(day)} (${name})`;
    });
    return parts.length ? parts.join(" · ") + ": last session's closes" : "";
  }
  // THE TIME STOP, as the engine applies it (vivek_run.run_market): a row that
  // has not reached TP1 closes at the first IN-SESSION run whose market date
  // is MORE than max_hold_days calendar days after entry_date -- so day
  // max_hold + 1 (29), never day 28 -- and a stock whose day lands on a shut
  // day (noSession) goes at the next session's run. Time-stop closes in the
  // live book land ON OR AFTER that day (a missed run is a day late). `shut`
  // lists the exchange holidays the day rolled past, [[ISO day, name], ...].
  // null = no time stop applies: past TP1 (a runner is exempt), the rule
  // switched off, or no entry date.
  // `hold` and `table` are this page's adopted rules unless a caller hands in
  // the ones IT read: the STALLED strip does (window.VivekJournal, at the end
  // of this file), because it can render before loadBotRules has adopted
  // anything, and it must count to this same day.
  function timeStopOf(t, ms, hold = MAX_HOLD_DAYS, table = HOLIDAYS) {
    if (!(hold > 0) || t.tp1_hit) return null;
    const e = Date.parse(String(t.entry_date || "").slice(0, 10));
    if (!isFinite(e)) return null;
    const mkt = marketOf(t);
    let due = e + (hold + 1) * 864e5;
    const shut = [];
    while (noSession(mkt, due, table)) {
      const name = holidayOf(mkt, due, table);
      if (name) shut.push([new Date(due).toISOString().slice(0, 10), name]);
      due += 864e5;
    }
    const cur = Date.parse(marketDay(mkt, ms));
    if (!isFinite(cur)) return null;
    return { left: Math.round((due - cur) / 864e5), held: Math.round((cur - e) / 864e5),
             due: new Date(due).toISOString().slice(0, 10), shut };
  }

  // ── rules generation stamp ──
  //
  // Session-scoped generation stamp (TOP100 #26). loadBotRules() bumps it when
  // bot_rules.json disagrees with the fallbacks. Nothing reads it since the
  // manual-row sizing cache it invalidated went 2026-09-21; journal_money.test
  // still pins the bump.
  let RULES_GEN = 1;


  // FX honesty: ASX positions are priced in A$ while NASDAQ/crypto are US$.
  // Every $ AGGREGATE on this page converts ASX P&L to US$ at the scan's
  // published AUD/USD rate (read through fx.js) so the book's totals stop
  // mixing currencies at face value (~50% overstatement of ASX P&L).
  let FX_AUDUSD = 0.66;                       // fallback until fx.json loads
  // The ONE test for "this row's own figures are A$". fxOf converts on it and
  // faceMoney0 (the off-scale tip) labels on it, so a tip can never call a
  // figure A$ on a row whose $ cell was not converted, or the reverse.
  const isAudRow = (t) => (t.market || t.asset_type) === "asx";
  const fxOf = (t) => (isAudRow(t) ? FX_AUDUSD : 1);
  const dollarsOf = (t) => (t.realized_r != null && t.risk_usd != null
    ? t.realized_r * t.risk_usd * fxOf(t) : null);
  // The rate as public/js/fx.js picked it (audit S5 ruling, 2026-12-02):
  // published, else this browser's last good rate, else the config fallback,
  // with its date and a stale flag for the caption. null until loaded. fx.js
  // is the ONE reader of data/fx.json (the stalled strip reads it too, so the
  // two can never disagree); without it (journal.html always loads it) the
  // fallback above stands, captioned as a bare rate.
  let FX_INFO = null;
  async function loadFx() {
    const VF = typeof window !== "undefined" ? window.VivekFx : null;
    if (!VF) return;
    try { FX_INFO = await VF.load(); FX_AUDUSD = +FX_INFO.rate; } catch (_) { /* keep fallback */ }
  }
  // The caption beside every combined $ figure: the rate AND its date (or that
  // it is stale / the fallback), never a bare number.
  function fxNoteText() {
    const VF = typeof window !== "undefined" ? window.VivekFx : null;
    const rate = VF && FX_INFO ? VF.fxCaption(FX_INFO) : `AUD/USD ${FX_AUDUSD.toFixed(4)}`;
    return ` · $ figures in US$ — ASX P&L converted at ${rate}`;
  }

  // ── time helpers ──────────────────────────────────────────────────────────
  function openedMs(t) {
    if (t.opened_at) { const at = Date.parse(t.opened_at); return isNaN(at) ? null : at; }
    // Fallback for a row without opened_at (audit B29, 2026-12-02; every row
    // carries it today): the entry date + time on the MARKET's own clock, not
    // the viewer's -- `${date}T10:00` parsed in Melbourne put a NASDAQ entry
    // 14-16 hours off. Wall time -> UTC via the zone's offset at that instant.
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(t.entry_date || ""));
    const hm = /^(\d{1,2}):(\d{2})/.exec(String(t.entry_time || "10:00")) || [0, 10, 0];
    if (!m) return null;
    const wall = Date.UTC(+m[1], +m[2] - 1, +m[3], +hm[1], +hm[2]);
    const tz = MARKET_TZ[t.market || t.asset_type] || "UTC";
    try {
      const p = {};
      for (const x of DTF("en-US", { timeZone: tz, hourCycle: "h23",
        year: "numeric", month: "numeric", day: "numeric", hour: "numeric", minute: "numeric" })
        .formatToParts(wall)) p[x.type] = +x.value;
      const off = Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute) - wall;
      return wall - off;
    } catch (_) { return wall; }
  }
  // A close booked before 22 Dec 2026 carries a DATE, not a time: its row
  // never recorded when in the day it closed (exits[] is dates too). This used
  // to parse `${exit_date}T16:00` and every closed trade read "04:00 PM" — a
  // time that never happened, for crypto and NASDAQ closes alike — and hold
  // durations were measured to it (REFINE200 #187). The close writer now
  // stamps `closed_at` (UTC) on every close, and that instant is used; without
  // it the close is the local midnight of its date, which is only ever used to
  // ORDER rows, never printed as a time.
  function exitMs(t) {
    const at = Date.parse(t.closed_at || "");
    if (!isNaN(at)) return at;
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(t.exit_date || ""));
    return m ? new Date(+m[1], +m[2] - 1, +m[3]).getTime() : null;
  }
  // The local calendar day a close belongs to, "YYYY-MM-DD" — the week review
  // buckets on this rather than on millisecond arithmetic, which a DST change
  // inside the week shifts by an hour.
  const ymd = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  function exitDay(t) {
    const at = Date.parse(t.closed_at || "");
    if (!isNaN(at)) return ymd(new Date(at));
    const m = /^\d{4}-\d{2}-\d{2}/.exec(String(t.exit_date || ""));
    return m ? m[0] : null;
  }
  // Held, in whole days, from the DATES (the engine's own hold_days when the
  // row carries it — (exit day - entry_date).days — else the same subtraction
  // here). "—" when either date is missing.
  function holdText(t) {
    let d = typeof t.hold_days === "number" ? t.hold_days : null;
    if (d == null) {
      const a = Date.parse(String(t.entry_date || "").slice(0, 10));
      const b = Date.parse(String(t.exit_date || "").slice(0, 10));
      if (isFinite(a) && isFinite(b) && b >= a) d = Math.round((b - a) / 864e5);
    }
    return d == null ? "—" : `${d}d`;
  }
  // An OPEN row's age: hours through its first day, then the whole days the
  // time stop and the stalled strip count, date to date on the market's own
  // calendar (timeStopOf's `held`, which a runner has none of). It was hours
  // since the fill, rounded (22 Dec 2026), so one page read 48d here and "47d
  // held" in the strip; rounding down instead would put the NASDAQ rows a day
  // short of it.
  function ageText(t, nowMs) {
    const at = openedMs(t);
    if (at == null || nowMs < at) return "—";
    const h = Math.floor((nowMs - at) / 3.6e6);
    if (h < 24) return `${h}h`;
    const e = Date.parse(String(t.entry_date || "").slice(0, 10)), cur = Date.parse(marketDay(marketOf(t), nowMs));
    return `${isFinite(e) && isFinite(cur) ? Math.round((cur - e) / 864e5) : Math.floor(h / 24)}d`;
  }

  // ── stats + equity ────────────────────────────────────────────────────────
  // A drawdown is a property of the ORDER trades closed in, not of the set
  // (TOP100 #30). `closed` arrives in whatever order the store appended it —
  // for the bot book that is market-by-market, so every ASX trade of the
  // year lands before the first NASDAQ one (then crypto) — and max drawdown was being measured
  // by walking that arbitrary permutation, while the equity chart directly
  // beside it sorted by exit time. The two numbers described different curves.
  // Both now walk THIS order, so they cannot disagree again.
  const byExit = (closed) => closed.slice().sort((a, b) => (exitMs(a) || 0) - (exitMs(b) || 0));

  function stats(closed, openN) {
    const ordered = byExit(closed);
    const rs = ordered.map((t) => t.realized_r).filter((r) => r != null);
    const ds = ordered.map((t) => dollarsOf(t)).filter((v) => v != null);
    const wins = rs.filter((r) => r > 0).length;
    // Max drawdown on the cumulative R curve (audit B22, 2026-12-02). It used
    // to walk the $ curve, which strings the ~$5,000, ~$2,500 and risk-% eras
    // together and converts every historical ASX close at TODAY's AUD/USD.
    // The project rule is "Compare R, not dollars": R is like-for-like across
    // every resize, so the drawdown is measured, and labelled, in R.
    let cum = 0, peak = 0, dd = 0;
    for (const v of rs) { cum += v; peak = Math.max(peak, cum); dd = Math.min(dd, cum - peak); }
    return {
      n: closed.length, open: openN,
      totalR: rs.reduce((a, b) => a + b, 0),
      totalD: ds.reduce((a, b) => a + b, 0),
      win: rs.length ? (100 * wins / rs.length) : null,
      maxDDR: round(dd, 6),
    };
  }
  // Equity series ordered by exit time: cumulative R and cumulative $.
  function series(closed) {
    const sorted = byExit(closed.filter((t) => t.realized_r != null));
    let r = 0, d = 0;
    const pts = [{ r: 0, d: 0, date: sorted.length ? sorted[0].entry_date || null : null }];
    for (const t of sorted) { r += t.realized_r; d += (dollarsOf(t) || 0); pts.push({ r: round(r, 3), d: round(d, 2), date: exitDay(t) }); }
    return pts;
  }

  // THE RECORD TILES (finding #38, 22 Dec): the RULES' closes of the view the
  // cycle switch has in force, never pooled with the hand closes (recordNote
  // prints those on their own line underneath). `s` is stats() over those
  // rules closes, `rec` the same view through viewRecord (decision_pack's
  // maths). Beside the rules' R a trade sits the same figure with every open
  // row added at its mark: closes alone leave the runners out. An empty set
  // reads as a dash, never a fake +0.00R. Inert: text only.
  function statCards(host, s, rec) {
    const cell = (label, val, cls) =>
      `<div class="stat-card"><div class="stat-label">${label}</div><div class="stat-value ${cls || ""}">${val}</div></div>`;
    const note = (t) => `<span class="stat-note">${t}</span>`;
    // The pack's own three decimals, for checking a tile against its printout.
    const r3 = (v) => `${pyRound(v, 3) >= 0 ? "+" : ""}${pyRound(v, 3).toFixed(3)}R`;
    const any = rec.nRules > 0, anyOpen = rec.nOpen > 0;
    // The exits are read off the list in force (config's, once the rules file
    // has landed), never typed again here.
    const ruleTip = `The average R of the closes the rules made (${esc(MECHANICAL_EXITS.join(", "))}) in this view. Hand closes are not in it.` +
      (any ? ` ${rfmt(rec.rulesR)} over ${rec.nRules} = ${r3(rec.rulesAvg)} a trade.` : "");
    const openTip = "The rules closes at their realised R plus every open row at its booked + open R (the last scan's marks), averaged over both, as the decision pack values an open row. Marks are not results." +
      (rec.withOpenN ? ` ${rfmt(rec.withOpenR)} over ${rec.withOpenN} (${rec.nRules} closes + ${rec.nOpen} open) = ${r3(rec.withOpenAvg)} a trade.` : "");
    host.innerHTML =
      cell("Rules closes", `${rec.nRules}<span class="stat-sub">${any ? "" : " yet"} · ${rec.nOpen} open</span>`, "") +
      cell(`<span title="${ruleTip}">R a trade</span>`, any ? rfmt(rec.rulesAvg) : "—", any ? rcls(rec.rulesAvg) : "") +
      cell(`<span title="${openTip}">With open rows</span>`,
        rec.withOpenN ? rfmt(rec.withOpenAvg) + note(anyOpen ? `at their marks, over ${rec.withOpenN}` : "no open rows left") : "—",
        rec.withOpenN ? rcls(rec.withOpenAvg) : "") +
      cell("Total R", any ? rfmt(rec.rulesR) + note(dfmt(s.totalD)) : "—", any ? rcls(rec.rulesR) : "") +
      cell("Win rate", any ? `${pyRound(100 * rec.wins / rec.nRules, 0)}%` + note(`${rec.wins} of ${rec.nRules}`) : "—", "") +
      cell(`<span title="Peak-to-trough of the rules closes' cumulative realised R, walked in exit order. In R, not dollars: position size changed across the book's sizing eras, so a $ drawdown would not be like-for-like.">Max drawdown (R)</span>`,
        any ? rfmt(s.maxDDR) : "—", any && s.maxDDR < 0 ? "r-neg" : "");
  }
  // Under the tiles: what they leave out. The hand closes of the view, kept
  // apart, and the account value, which is the WHOLE book whatever the switch
  // shows (start capital plus every realised close, rules and by hand). The
  // hand closes carry their $ so that, with every cycle in view, the curve's
  // closing $ plus this line's $ is the account value's change.
  function recordNote(rec, book, view) {
    const where = view === "all" ? "" : ` in ${esc(view)}`;
    const hand = !(rec.nRules + rec.nHand + rec.nOpen) ? ""      // an empty view: recordEmpty has said it
      : rec.nHand
        ? `<div class="jr-rec-line">By hand${where}: <b>${rec.nHand}</b> close${rec.nHand === 1 ? "" : "s"} · ` +
          `<b>${rfmt(rec.handR)}</b> (${dfmt(stats(rec.hand, 0).totalD)}) · ${rfmt(rec.handAvg)} a trade, ` +
          `kept apart from the tiles and the curve.</div>`
        : `<div class="jr-rec-line">By hand${where}: none.</div>`;
    const all = stats(((book && book.closed) || []).filter(Boolean), 0);
    return hand + `<div class="jr-rec-line">Account value <b>${money0(startCapital() + all.totalD)}</b> from ` +
      `${money0(startCapital())}: every close in the book, rules and by hand.</div>`;
  }
  // A cycle with no row yet says so in words in place of six dashes, names
  // what the open rows are instead (`mix` = openMix without its "none" tail)
  // and where the other records are. Words only: the switch is the control.
  function recordEmpty(view, mix) {
    return `<div class="jr-rec-empty"><b>${esc(view)}</b> · 0 closes yet, 0 open.` +
      (mix ? ` The open rows are ${esc(mix)}.` : "") +
      ` Each earlier cycle, and All, is on the switch above.</div>`;
  }

  // Dual-line equity chart: cumulative $ (filled) + cumulative R (line), each
  // normalised to its own range inside the same box, with end-value labels.
  function drawEquity(elId, pts, label) {
    const el = $("#" + elId);
    if (!el) return;
    if (!pts || pts.length < 2) {
      el.innerHTML = `<div class="jr-empty">No rules closes yet${label ? ` in ${esc(label)}` : ""} — the curve appears here.</div>`;
      return;
    }
    const w = 1000, h = 120, pad = 8;
    const norm = (vals) => {
      const mn = Math.min(0, ...vals), mx = Math.max(0, ...vals), rng = (mx - mn) || 1;
      return (v) => h - pad - ((v - mn) / rng) * (h - 2 * pad);
    };
    const xs = (i) => pad + (i / (pts.length - 1)) * (w - 2 * pad);
    const ds = pts.map((p) => p.d), rs = pts.map((p) => p.r);
    const yD = norm(ds), yR = norm(rs);
    const lineD = pts.map((p, i) => `${xs(i).toFixed(1)},${yD(p.d).toFixed(1)}`).join(" ");
    const lineR = pts.map((p, i) => `${xs(i).toFixed(1)},${yR(p.r).toFixed(1)}`).join(" ");
    const area = `${pad},${yD(0).toFixed(1)} ${lineD} ${xs(pts.length - 1).toFixed(1)},${yD(0).toFixed(1)}`;
    const endD = ds[ds.length - 1], endR = rs[rs.length - 1];
    // Softer, muted up/down colours + a fade-to-transparent gradient fill.
    const col = endD >= 0 ? "#3fb784" : "#d07070";
    const gid = elId + "-g";
    const dated = pts.filter((p) => p.date);
    const dlabel = (s) => s ? new Date(s + "T00:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short" }) : "";
    const first = dated.length ? dlabel(dated[0].date) : "";
    const last = dated.length ? dlabel(dated[dated.length - 1].date) : "";
    el.innerHTML = `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" class="jr-eqsvg">
      <defs><linearGradient id="${gid}" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stop-color="${col}" stop-opacity="0.16"/><stop offset="1" stop-color="${col}" stop-opacity="0"/>
      </linearGradient></defs>
      <line x1="0" y1="${yD(0).toFixed(1)}" x2="${w}" y2="${yD(0).toFixed(1)}" stroke="#222a38" stroke-width="1" stroke-dasharray="2 4"/>
      <polygon points="${area}" fill="url(#${gid})"/>
      <polyline points="${lineD}" fill="none" stroke="${col}" stroke-width="1.6" stroke-linejoin="round"/>
      <polyline points="${lineR}" fill="none" stroke="#7aa7e6" stroke-width="1.1" stroke-dasharray="4 5" opacity="0.5"/>
    </svg>
    <div class="jr-eqaxis"><span>${first}</span><span>${last}</span></div>
    <div class="jr-eqtags"><span class="${pcls(endD)}">${dfmt(endD)}</span><span class="lg-r">${rfmt(endR)}</span></div>`;
  }

  // ── CUMULATIVE R · RULES vs BY HAND (owner item 7, 2026-11-02) ───────────
  // The curve above draws the rules' closes of the view the cycle switch
  // shows (finding #38, 22 Dec; it pooled every close before). This one is
  // the WHOLE book whatever the switch shows, split the way the
  // decider line under "Closed trades" does (MECHANICAL_EXITS = the rules;
  // anything else, an absent reason included, is a hand close) and draws each
  // as its own cumulative-R step line on ONE R axis, by exit date, with a
  // marker where each cycle's first entry landed (cycles read off the rows'
  // own `cycle` tags, so a new cycle needs no edit here). R, not dollars:
  // R is comparable across the 2026-07-28 and 2026-09-27 resizes; $ is not.
  // Hover or arrow keys read both lines on any date; the fold under the
  // chart is the same numbers as a table. Display only.
  // RH_TOP: a band above the plotted range where the cycle labels sit, so a
  // label never prints over a line.
  const RH_W = 1000, RH_H = 150, RH_PAD = 10, RH_TOP = 26;
  let rhModel = null;          // the drawn chart, read by the crosshair handlers
  let rhTableOpen = false;     // the table fold survives the 3-minute repaint
  const isMechanical = (t) => MECHANICAL_EXITS.includes(String(t.exit_reason || "").toLowerCase());
  // One point per exit DAY: both running totals after every close that day.
  function rulesHandSeries(closed) {
    const rows = byExit((closed || []).filter((t) => t && typeof t.realized_r === "number"
      && isFinite(t.realized_r) && exitDay(t)));
    const pts = [];
    let rules = 0, hand = 0, rn = 0, hn = 0;
    for (const t of rows) {
      if (isMechanical(t)) { rules += t.realized_r; rn += 1; } else { hand += t.realized_r; hn += 1; }
      const day = exitDay(t);
      const p = { day, rules: round(rules, 3), hand: round(hand, 3), rn, hn };
      if (pts.length && pts[pts.length - 1].day === day) pts[pts.length - 1] = p; else pts.push(p);
    }
    return pts;
  }
  // Each cycle tag and the first entry date carrying it.
  function cycleStarts(d) {
    const first = new Map();
    for (const r of [...((d && d.open) || []), ...((d && d.closed) || [])]) {
      const tag = r && r.cycle ? String(r.cycle) : "";
      const day = String((r && r.entry_date) || "").slice(0, 10);
      if (!tag || !/^\d{4}-\d{2}-\d{2}$/.test(day)) continue;
      if (!first.has(tag) || day < first.get(tag)) first.set(tag, day);
    }
    return [...first.entries()].map(([tag, day]) => ({ tag, day })).sort((a, b) => a.day.localeCompare(b.day));
  }
  // Per cycle (untagged rows = before the cycles): the table view.
  function rulesHandByCycle(closed) {
    const by = new Map();
    for (const t of closed || []) {
      if (!t || typeof t.realized_r !== "number" || !isFinite(t.realized_r)) continue;
      const k = t.cycle ? String(t.cycle) : "";
      const b = by.get(k) || { cycle: k, rn: 0, rr: 0, hn: 0, hr: 0 };
      if (isMechanical(t)) { b.rn += 1; b.rr += t.realized_r; } else { b.hn += 1; b.hr += t.realized_r; }
      by.set(k, b);
    }
    return [...by.values()];
  }
  function drawRulesHand(elId, d) {
    const el = $("#" + elId);
    if (!el) return;
    const prior = el.querySelector(".rh-table");
    if (prior) rhTableOpen = prior.open;
    const pts = rulesHandSeries(d.closed);
    if (pts.length < 2) {
      rhModel = null;
      el.innerHTML = `<div class="jr-empty">Not enough closed trades yet - the rules and by-hand curves appear here.</div>`;
      return;
    }
    const DAY = 864e5;
    const starts = cycleStarts(d);
    const t0 = Math.min(Date.parse(pts[0].day), ...starts.map((s) => Date.parse(s.day)).filter(isFinite));
    const t1 = Date.parse(pts[pts.length - 1].day);
    const span = Math.max(DAY, t1 - t0);
    const X = (day) => RH_PAD + ((Date.parse(day) - t0) / span) * (RH_W - 2 * RH_PAD);
    const vals = pts.flatMap((p) => [p.rules, p.hand]);
    const mn = Math.min(0, ...vals), mx = Math.max(0, ...vals), rng = (mx - mn) || 1;
    const Y = (v) => RH_H - RH_PAD - ((v - mn) / rng) * (RH_H - RH_PAD - RH_TOP);
    // Step-after: a running total holds its value until the next close.
    const path = (k) => `M${RH_PAD.toFixed(1)},${Y(0).toFixed(1)}` +
      pts.map((p) => ` H${X(p.day).toFixed(1)} V${Y(p[k]).toFixed(1)}`).join("") +
      ` H${(RH_W - RH_PAD).toFixed(1)}`;
    const pct = (x) => `${((x / RH_W) * 100).toFixed(2)}%`;
    const last = pts[pts.length - 1];
    const fmt = (x) => `${x >= 0 ? "+" : ""}${x.toFixed(2)}R`;
    const dl = (day) => new Date(day + "T00:00:00Z").toLocaleDateString(undefined, { day: "numeric", month: "short", timeZone: "UTC" });
    const marks = starts.filter((s) => Date.parse(s.day) >= t0 && Date.parse(s.day) <= t1);
    rhModel = { pts, X, pct, fmt, dl, idx: null, el };
    const cycles = rulesHandByCycle(d.closed);
    const order = ["", ...starts.map((s) => s.tag)];
    const cycRows = order.map((k) => cycles.find((c) => c.cycle === k)).filter(Boolean).map((c) =>
      `<tr><td>${c.cycle ? esc(c.cycle) : "before the cycles"}</td>` +
      `<td class="num">${c.rn}</td><td class="num">${c.rn ? fmt(c.rr) : "—"}</td>` +
      `<td class="num">${c.hn}</td><td class="num">${c.hn ? fmt(c.hr) : "—"}</td></tr>`).join("");
    el.innerHTML =
      `<div class="rh-legend">` +
        `<span class="rh-item"><i class="rh-key rh-key-rules"></i>rules <b>${fmt(last.rules)}</b> <span class="rh-n">${last.rn} closes</span></span>` +
        `<span class="rh-item"><i class="rh-key rh-key-hand"></i>by hand <b>${fmt(last.hand)}</b> <span class="rh-n">${last.hn} closes</span></span>` +
      `</div>` +
      `<div class="rh-plot" tabindex="0" role="img" aria-label="${esc(`Cumulative R by exit date. Rules ${fmt(last.rules)} over ${last.rn} closes; by hand ${fmt(last.hand)} over ${last.hn}. Arrow keys step through the dates.`)}">` +
        `<svg viewBox="0 0 ${RH_W} ${RH_H}" preserveAspectRatio="none" class="rh-svg" aria-hidden="true">` +
          `<line class="rh-zero" x1="0" x2="${RH_W}" y1="${Y(0).toFixed(1)}" y2="${Y(0).toFixed(1)}" vector-effect="non-scaling-stroke"/>` +
          marks.map((s) => `<line class="rh-cyc" x1="${X(s.day).toFixed(1)}" x2="${X(s.day).toFixed(1)}" y1="0" y2="${RH_H}" vector-effect="non-scaling-stroke"/>`).join("") +
          `<path class="rh-line rh-hand" d="${path("hand")}" vector-effect="non-scaling-stroke"/>` +
          `<path class="rh-line rh-rules" d="${path("rules")}" vector-effect="non-scaling-stroke"/>` +
        `</svg>` +
        marks.map((s) => `<span class="rh-cyc-lbl" style="left:${pct(X(s.day))}" title="${esc(`${s.tag}: first entry ${dl(s.day)}`)}">${esc(s.tag)}</span>`).join("") +
        `<span class="rh-zero-lbl" style="top:${((Y(0) / RH_H) * 100).toFixed(2)}%">0R</span>` +
        `<span class="rh-cross" hidden></span><div class="rh-tip" hidden></div>` +
      `</div>` +
      `<div class="jr-eqaxis"><span>${esc(dl(new Date(t0).toISOString().slice(0, 10)))}</span><span>${esc(dl(last.day))}</span></div>` +
      `<details class="rh-table"${rhTableOpen ? " open" : ""}><summary>As a table, by cycle</summary>` +
        `<div class="jr-hc-scroll"><table class="jr-hc-tbl"><thead><tr><th>Cycle</th><th class="num">Rules</th><th class="num">Rules R</th>` +
        `<th class="num">By hand</th><th class="num">Hand R</th></tr></thead><tbody>${cycRows}</tbody></table></div></details>`;
    wireRulesHand(el);
  }
  // The crosshair: snaps to the nearest exit day and reads BOTH lines there.
  // Bound once to the host, which survives every repaint (the repaint swaps
  // its innerHTML), and reads whatever rhModel the last paint left.
  function rhShow(i) {
    const m = rhModel;
    if (!m) return;
    const plot = m.el.querySelector(".rh-plot");
    const cross = plot && plot.querySelector(".rh-cross"), tip = plot && plot.querySelector(".rh-tip");
    if (!cross || !tip) return;
    if (i == null) { cross.hidden = true; tip.hidden = true; m.idx = null; return; }
    const p = m.pts[Math.max(0, Math.min(m.pts.length - 1, i))];
    m.idx = m.pts.indexOf(p);
    const x = m.X(p.day);
    cross.hidden = false; cross.style.left = m.pct(x);
    tip.hidden = false;
    tip.textContent = "";
    const head = document.createElement("div"); head.className = "rh-tip-d"; head.textContent = m.dl(p.day);
    tip.appendChild(head);
    for (const [k, name, n] of [["rules", "rules", p.rn], ["hand", "by hand", p.hn]]) {
      const row = document.createElement("div"); row.className = "rh-tip-row";
      const key = document.createElement("i"); key.className = `rh-key rh-key-${k}`;
      const v = document.createElement("b"); v.textContent = m.fmt(p[k]);
      const lbl = document.createElement("span"); lbl.textContent = ` ${name} · ${n}`;
      row.append(key, v, lbl); tip.appendChild(row);
    }
    // keep the tip inside the plot: flip to the left of the line past midway
    const left = x / RH_W > 0.6;
    tip.style.left = left ? "" : m.pct(x);
    tip.style.right = left ? `${(100 - (x / RH_W) * 100).toFixed(2)}%` : "";
  }
  function wireRulesHand(el) {
    if (el.dataset.rhWired) return;
    el.dataset.rhWired = "1";
    const plotOf = (e) => e.target && e.target.closest ? e.target.closest(".rh-plot") : null;
    el.addEventListener("pointermove", (e) => {
      const plot = plotOf(e), m = rhModel;
      if (!plot || !m) return;
      const box = plot.getBoundingClientRect();
      if (!(box.width > 0)) return;
      const x = ((e.clientX - box.left) / box.width) * RH_W;
      let best = 0, gap = Infinity;
      m.pts.forEach((p, i) => { const g = Math.abs(m.X(p.day) - x); if (g < gap) { gap = g; best = i; } });
      rhShow(best);
    });
    el.addEventListener("pointerleave", () => rhShow(null));
    el.addEventListener("keydown", (e) => {
      const m = rhModel;
      if (!m || !plotOf(e)) return;
      if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
        e.preventDefault();
        const step = e.key === "ArrowLeft" ? -1 : 1;
        rhShow(m.idx == null ? (step < 0 ? m.pts.length - 1 : 0) : m.idx + step);
      } else if (e.key === "Escape") rhShow(null);
    });
    el.addEventListener("focusout", (e) => { if (plotOf(e)) rhShow(null); });
  }

  // ── tables ────────────────────────────────────────────────────────────────
  const gradeChip = (g) => g ? `<span class="g ${GRADE_CLS[g] || "g-c"}">${esc(g)}</span>` : "—";
  // Full-word, dog-balls direction pill (owner 2026-07-10): a trade's
  // AT-ENTRY direction must be unmissable, because the scan's read can flip
  // after entry and the chart may show the opposite setup today.
  // UI100 #59 (2026-10-20): the book is long-only (owner, 2026-09-21), so a
  // green LONG pill on every row said nothing. Only a SHORT is marked now; a
  // read that flipped after entry still gets flipChip below.
  const dirChip = (d) => (d === "short" ? `<span class="dir dir-s">▼ SHORT</span>` : "");
  // Review chip — this position was flagged HEAVY when the bot took it
  // (server-side, scanner/broker/vivek_bot.review_flags; owner 2026-07-28:
  // "Flag this in the future so i can verify whether claude or I should take
  // the position or not"). The review push goes through the NOTICE tier, which
  // has had no channel since the 2026-08-27 Discord removal, so this chip is
  // where the flag is actually seen.
  //
  // It renders on CLOSED rows too, on purpose. The flag records what was known
  // at ENTRY, and the only way to ever learn whether the threshold is set
  // sensibly is to be able to look back at the flagged ones and see how they
  // actually went. Hiding it once the trade closes would delete exactly the
  // evidence that answers that.
  //
  // Absent key = written before flags existed. Empty array = checked, clean.
  // Both render nothing, but they are not the same thing and the book keeps
  // them apart — do not collapse the two by defaulting the key server-side.
  // UI100 #61 (2026-10-20): drawn as small muted text, not a boxed chip — a
  // flag informs, it never gates (journal.css .jr-review).
  const reviewChip = (t) => {
    const f = (t.review || [])[0];
    if (!f) return "";
    const share = f.share_pct != null ? `${Math.round(f.share_pct)}% of the day` : "heavy";
    const title = f.note ? String(f.note)
      : "Flagged heavy at entry — a big share of the daily loss guard in one name";
    return `<span class="jr-review" title="${esc(title)}">⚑ ${esc(share)}</span>`;
  };
  // Warn chip when the CURRENT scan reads the opposite way to an open trade.
  // UI100 #60 (2026-10-20): "⚠ CHART NOW READS SHORT" (a pulsing 172px pill)
  // became a small "⚠ chart short"; the tooltip still says what happened.
  const flipChip = (t) => {
    if (t.status === "closed") return "";
    const now = (scanMeta.get(symKey(t)) || {}).dir;
    if (!now) return "";
    const trade = String(t.direction || "long").toUpperCase() === "SHORT" ? "SHORT" : "LONG";
    if (String(now).toUpperCase() === trade) return "";
    return `<span class="jr-flip" title="The scanner's read on this chart flipped AFTER entry — the position was taken as ${trade}">⚠ chart ${esc(String(now).toLowerCase())}</span>`;
  };
  // Grade + setup type: the bot logs both on every row. For a row that lacks a
  // grade, fall back to the live scan's grade for the symbol so it isn't blank
  // (scanMeta comes from the slim <mkt>_prices.json, which carries grade + dir
  // only — no entry trigger, so a missing entry_type stays missing).
  const symKey = (t) => marketOf(t) + ":" + String((t && t.symbol) || "").toUpperCase();
  const gradeOf = (t) => t.grade || (scanMeta.get(symKey(t)) || {}).grade || null;
  const entryTypeOf = (t) => t.entry_type || null;

  // Setup tag: the timeframe + entry trigger of the trade — e.g. "Weekly
  // reclaim". UI100 #65 (2026-10-20): muted text, no longer a box coloured by
  // trigger — every open row carried one, so the colour separated nothing.
  const TF_NAME = { "1W": "Weekly", "1D": "Daily", "3D": "3-Day", "4H": "4-Hour" };
  function setupChip(t) {
    const et = String(entryTypeOf(t) || "").toLowerCase();
    const tf = t.timeframe || "";
    if (!et && !tf) return "";
    const tfn = TF_NAME[tf] || tf;
    const label = et ? `${tfn} ${et}` : tfn;
    return `<span class="jr-setup" title="Setup">${esc(label)}</span>`;
  }
  // Market tag: which book the ticker belongs to — ASX / NASDAQ / Crypto.
  // UI100 #64 (2026-10-20): muted text, not a coloured box.
  const MKT_LABEL = { asx: "ASX", nasdaq: "NASDAQ", crypto: "CRYPTO" };
  function marketChip(t) {
    const m = marketOf(t);
    return `<span class="jr-mkt" title="Market">${MKT_LABEL[m] || up(m)}</span>`;
  }
  // Held-plan passthrough (2026-08-20): the chart never recomputes a trade's
  // levels — it reads them from whatever it's given. Left to a bare s=/m=
  // link it falls back to the LIVE scan's current guess for that ticker,
  // which can be a totally different setup (different entry, different
  // direction, weeks apart) from the position actually sitting in this
  // journal. Pass the trade's own real entry/stop/targets/direction on the
  // link so the chart it opens shows what was actually taken, not a fresh
  // guess. Bot rows carry entry/stop/tp1-3, so the helper passes them through.
  function heldPlanQS(t) {
    const n = (v) => (typeof v === "number" && isFinite(v)) ? v : null;
    const he = n(t.entry), hs = n(t.stop);
    if (he == null || hs == null) return "";
    const ht1 = n(t.tp1), ht2 = n(t.tp2), ht3 = n(t.tp3);
    const hd = String(t.direction || "long").toLowerCase() === "short" ? "short" : "long";
    let qs = `&he=${he}&hs=${hs}&hd=${hd}`;
    if (ht1 != null) qs += `&ht1=${ht1}`;
    if (ht2 != null) qs += `&ht2=${ht2}`;
    if (ht3 != null) qs += `&ht3=${ht3}`;
    return qs;
  }
  // Symbol cell links to the chart for that ticker, with the market + setup
  // tags and any review / flip flag after it.
  const symCell = (t) =>
    `<td class="jr-sym" data-label="Position"><a class="jr-symlink" href="chart.html?s=${esc(t.symbol)}&m=${marketOf(t)}&src=journal${heldPlanQS(t)}" title="Open ${up(t.symbol)} chart">` +
    `${dirChip(t.direction)}${up(t.symbol)}</a>${marketChip(t)}${setupChip(t)}${reviewChip(t)}${flipChip(t)}</td>`;
  // Date + time stamp from a parsed epoch (opened_at is a real UTC instant).
  function stamp(ms) {
    if (ms == null) return "—";
    const d = new Date(ms); if (isNaN(d)) return "—";
    // Melbourne on screen, whatever clock the device keeps (it used to
    // follow the browser's own zone and date order).
    return DTF("en-AU", { timeZone: "Australia/Melbourne", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }).format(d);
  }
  // The Closed cell: a real closed_at gets date + time, a date-only close gets
  // the DATE alone — never an invented time (REFINE200 #187).
  function closeStamp(t) {
    if (!isNaN(Date.parse(t.closed_at || ""))) return stamp(Date.parse(t.closed_at));
    const ms = exitMs(t);
    return ms == null ? "—" : DTF(undefined, { day: "numeric", month: "short" }).format(new Date(ms));
  }

  // Now / Unreal-R / Unreal-$ cells (returned as parts; liveCells joins them).
  //  • Positions are marked to market by the scan SERVER-SIDE every run
  //    (unreal_r / unreal_usd live in the book JSON), so render those straight
  //    away — reliable, refreshed each scan, no client fetch.
  function liveCellParts(t, side) {
    const isLong = t.direction !== "short";
    if (side === "bot") {
      // The row's own last mark (markOf, 2026-11-02): rebuilding a price from
      // unreal_r understated every part-booked runner -- see markOf.
      const now = markOf(t);
      const ur = t.unreal_r, ud = t.unreal_usd != null ? t.unreal_usd * fxOf(t) : null;
      // The bot side is marked SERVER-SIDE, but off the same merged frames the
      // price map comes from — so it inherits the same fossil risk and earns the
      // same badge (TOP100 #24). The class and title are set inline here
      // (this branch returns HTML).
      const old = staleNote(t);
      const cls = "num jr-now" + (old ? " jr-stale" : "");
      // batch-100 item 24: distance to the REAL stop rides the Now cell —
      // "how much tide can this survive" per row (the -3% stress line above
      // is the book-level twin). Wins the title only when the cell is not
      // already explaining a stale mark; stale beats distance.
      const mark = now;
      const dist = (mark != null && t.stop != null && mark > 0)
        ? (isLong ? (mark - t.stop) / mark : (t.stop - mark) / mark) : null;
      const tip = old
        ? ` title="${old[0].toUpperCase() + old.slice(1)}: the latest scan had no newer price for this name."`
        : (dist != null && isFinite(dist)
          ? ` title="Stop ${(dist * 100).toFixed(1)}% away from the last mark"` : "");
      // batch-100 item 25: the open trade's high-water (MFE) on the R cell —
      // an open +0.1R that has already been +1.2R is a different position.
      const hw = typeof t.mfe_r === "number"
        ? ` title="High-water ${t.mfe_r >= 0 ? "+" : ""}${t.mfe_r.toFixed(2)}R (best unrealized so far)"` +
          ` data-note="high-water ${t.mfe_r >= 0 ? "+" : ""}${t.mfe_r.toFixed(2)}R"` : "";
      // data-note: the same fact as the title, short enough to PRINT under the
      // value on a touch phone, where a title is unreachable (journal.css,
      // hover:none). A sentence-length title wraps to three lines in a card.
      const note = old ? ` data-note="${old}"`
        : (dist != null && isFinite(dist) ? ` data-note="stop ${(dist * 100).toFixed(1)}% away"` : "");
      return {
        now: `<td class="${cls}" data-label="Now"${tip}${note}>${now != null ? px(now) : "—"}</td>`,
        ur: `<td class="num jr-ur ${ur != null ? rcls(ur) : ""}" data-label="R"${hw}>${ur != null ? rfmt(ur) : "—"}</td>`,
        ud: `<td class="num jr-ud ${ud != null ? pcls(ud) : ""}${legacyCell(t, side).cls}" data-label="$"${legacyCell(t, side).tip}>${ud != null ? d2(ud) : "—"}</td>`,
      };
    }
    return {
      now: `<td class="num jr-now" data-label="Now" data-entry="${numAttr(t.entry)}" data-stop="${numAttr(t.stop)}" data-long="${esc(isLong)}" data-ru="${numAttr(t.risk_usd)}">…</td>`,
      ur: `<td class="num jr-ur" data-label="R">—</td>`,
      ud: `<td class="num jr-ud${legacyCell(t, side).cls}" data-label="$"${legacyCell(t, side).tip}>—</td>`,
    };
  }
  // Now+R+$ as three adjacent cells (for the per-section tables).
  function liveCells(t, side) {
    const p = liveCellParts(t, side);
    return p.now + p.ur + p.ud;
  }

  // ── sorting the open tables (owner-requested 2026-08-07) ──────────────────
  // "I want to toggle by which one is currently in the BEST $ or R."
  //
  // Module-level so it survives a re-render, exactly like `wkOffset` below —
  // `renderAll()` re-enters openRows from scratch every 3 minutes and would
  // otherwise throw the choice away.
  //
  // KEPT FOR THIS TAB'S SESSION ONLY (2026-12-22). Opening a chart and coming
  // back is still the same question ("what is my biggest winner?"), so the
  // order holds. It is not a setting: a sticky "$ descending" would silently
  // bury the thing the default order exists for — the position you opened most
  // recently, which is the one most likely to still need a decision — under a
  // sort you chose weeks ago and no longer remember.
  //
  const OPEN_SORT_KEYS = ["opened", "r", "usd", "stop", "target", "time"];
  const OPEN_SORT_LABELS = { opened: "Newest", r: "R", usd: "$", stop: "Stop", target: "Target", time: "Time" };
  const OPEN_SORT_TIPS = {
    opened: "Most recently opened first",
    r: "Biggest unrealised R first",
    usd: "Biggest unrealised $ first",
    stop: "Closest to its stop first (R from the last mark)",
    target: "Closest to its next target first (R from the last mark)",
    time: "Soonest 28-day time stop first (runners past TP1 have none and sit last)",
  };
  // The direction a column opens in (2026-11-02). The first three ask "what
  // is my best" (descending); the room and time-stop columns ask "what is
  // nearest" (ascending). Either way the first click puts the answer on top.
  const OPEN_SORT_FIRST = { opened: -1, r: -1, usd: -1, stop: 1, target: 1, time: 1 };
  let openSort = { key: "opened", dir: -1 };   // dir -1 = best/newest at the top
  try {
    const [k, d] = (sessionStorage.getItem("gbs:jr-sort") || "").split(":");
    if (OPEN_SORT_KEYS.includes(k)) openSort = { key: k, dir: d === "1" ? 1 : -1 };
  } catch (_) { /* storage blocked: the default order */ }

  // The two numbers a row can be sorted by — ONE resolver, so the order can
  // never disagree with the cells it is ordering. It still takes `side`: the
  // non-bot branch below priced the manual book off scanPrice, and is
  // unreachable from the page since that book went (paintOpen is only called
  // with "bot") — kept because journal_money.test exercises it.
  //
  // Returns null, never 0, when a value cannot be resolved. An unpriced row is
  // UNKNOWN, not flat, and sorting it as flat drops it into the middle of the
  // table where it reads as a real number someone might act on.
  function openMetric(t, side) {
    if (side === "bot") {
      return {
        r: typeof t.unreal_r === "number" ? t.unreal_r : null,
        usd: typeof t.unreal_usd === "number" ? t.unreal_usd * fxOf(t) : null,
      };
    }
    const price = scanPrice.get(marketOf(t) + ":" + String(t.symbol || "").toUpperCase());
    const risk = t.risk != null ? t.risk : Math.abs(t.entry - (t.stop ?? t.entry));
    if (price == null || !(risk > 0) || t.entry == null) return { r: null, usd: null };
    const r = rOf(price, t.entry, risk, t.direction !== "short");
    if (!isFinite(r)) return { r: null, usd: null };
    return { r, usd: t.risk_usd != null ? r * t.risk_usd * fxOf(t) : null };
  }

  const openSortValue = (t, side, key) =>
    (key === "opened" ? openedMs(t)
      : key === "stop" || key === "target" ? roomOf(t)[key]
      : key === "time" ? ((timeStopOf(t, Date.now()) || {}).left ?? null)
      : openMetric(t, side)[key]);

  // House rule (see byExit above): never sort the caller's array in place.
  // `state.bot.open` is the live book, and reordering it
  // would silently reorder every other surface that reads them.
  // The house null-last comparator (audit B17, 2026-12-02; the owner's
  // canonical form, shared verbatim with the deck): missing values -- null,
  // undefined, NaN, "" -- sink to the BOTTOM in both directions.
  const { cmpNullLast } = VivekUtil;   // the one null-last comparator (js/util.js)

  function sortedOpen(list, side) {
    const { key, dir } = openSort;
    const newestFirst = (a, b) => (openedMs(b) || 0) - (openedMs(a) || 0);
    return list.slice().sort((a, b) => {
      const va = openSortValue(a, side, key), vb = openSortValue(b, side, key);
      // Unresolvable values sink to the BOTTOM in both directions. Flipping the
      // sort must never promote "we don't know" to the top of the table.
      // Ties (and two unknowns) fall back to newest-opened first.
      return cmpNullLast(va, vb, dir) || newestFirst(a, b);
    });
  }

  // The control lives in the SECTION-TITLE line, not in a row of its own.
  // Two reasons, and the second is the load-bearing one:
  //   1. that line already exists, so nothing below it moves;
  //   2. `.jr-cardable thead` is clipped to 1px in card mode (journal.css), so
  //      below 680px the clickable headers are physically unreachable. A
  //      control that disappears on a phone is not a control.
  function openSortControl() {
    return `<span class="jr-osort">` + OPEN_SORT_KEYS.map((k) => {
      const on = openSort.key === k;
      const arrow = on ? (openSort.dir < 0 ? " ↓" : " ↑") : "";
      return `<button type="button" class="jr-osort-b${on ? " on" : ""}" data-osort="${k}"` +
        ` title="${esc(OPEN_SORT_TIPS[k])}${on ? " — click again to reverse" : ""}">` +
        `${OPEN_SORT_LABELS[k]}${arrow}</button>`;
    }).join("") + `</span>`;
  }

  function setOpenSort(key) {
    if (!OPEN_SORT_KEYS.includes(key)) return;
    // Re-clicking the live column reverses it; a NEW column always opens with
    // the answer to its question on top: best-first for R / $ / newest,
    // nearest-first for the stop, the target and the time stop.
    if (openSort.key === key) openSort = { key, dir: -openSort.dir };
    else openSort = { key, dir: OPEN_SORT_FIRST[key] || -1 };
    try { sessionStorage.setItem("gbs:jr-sort", `${openSort.key}:${openSort.dir}`); } catch (_) { /* this page only */ }
    paintOpen("bot");
  }

  // Just the open table + its control — NOT renderSide, which also redraws the
  // equity SVG and the stat cards. A sort click changes neither.
  // WHEN THE NEXT CYCLE CAN TRADE (the owner's "20 more" #13 and #17, 2 Nov).
  // A full book takes nothing new, so the line under the open table says when
  // slots free (bot_rules.json capacity.time_stops_due -- the engine's own day,
  // vivek_journal.time_stop_due, on the exchange's calendar: New York's Wednesday
  // ends on his Thursday morning) and a fold shows each market's GICS sector
  // load against the per-market cap. Both READ-ONLY: no control, no call.
  const fmtDue = (iso) => {
    // By hand, not toLocaleDateString: ICU builds disagree on "Wed 11 Nov"
    // vs "Wed, 11 Nov", and the deck's nextSlots prints the same day.
    const t = Date.parse(`${iso}T12:00:00Z`);
    if (!isFinite(t)) return String(iso);
    const d = new Date(t);
    return `${"Sun Mon Tue Wed Thu Fri Sat".split(" ")[d.getUTCDay()]} ${d.getUTCDate()} ` +
      `${"Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ")[d.getUTCMonth()]}`;
  };
  // `begun`: the live cycle has taken a trade, so there is no first one to come.
  function capacityText(nOpen, begun) {
    if (!(MAX_OPEN > 0)) return "";
    if (nOpen < MAX_OPEN) return `${MAX_OPEN - nOpen} of ${MAX_OPEN} slots free.`;
    const due = (CAPACITY && Array.isArray(CAPACITY.time_stops_due) ? CAPACITY.time_stops_due : [])
      .filter((d) => Array.isArray(d) && typeof d[0] === "string" && +d[1] > 0);
    if (!due.length) return `${nOpen} of ${MAX_OPEN} slots · full.`;
    const head = due.slice(0, 4).map((d) => `${fmtDue(d[0])} (${d[1]})`).join(" · ");
    const rest = due.slice(4).reduce((a, d) => a + (+d[1]), 0);
    return `${nOpen} of ${MAX_OPEN} slots · full. Slots free as time stops fall due (each market's own date): ${head}` +
      (rest ? ` · ${rest} more by ${fmtDue(due[due.length - 1][0])}` : "") +
      ", unless a stop or TP1 comes first." +
      (begun ? "" : ` ${LIVE_CYCLE} takes its first trade in the first free slot.`);
  }
  function sectorLoadHTML() {
    const load = CAPACITY && CAPACITY.sector_load && typeof CAPACITY.sector_load === "object" ? CAPACITY.sector_load : null;
    if (!load || !(SECTOR_CAP > 0)) return { html: "", full: 0 };
    let full = 0;
    const lines = Object.keys(load).sort().map((mk) => {
      const parts = Object.entries(load[mk] || {}).sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1))
        .map(([k, n]) => {
          const at = n >= SECTOR_CAP;
          if (at) full += 1;
          return `<span class="jr-sec${at ? " jr-sec-full" : ""}">${esc(k)} ${n}/${SECTOR_CAP}</span>`;
        });
      return `<div class="jr-sec-line"><b>${esc(mk.toUpperCase())}</b> ${parts.join(" · ") || "none"}</div>`;
    });
    return { html: lines.join(""), full };
  }
  function paintCapacity(open) {
    const sec = $("#sec-open");
    if (!sec) return;
    // Both displays are facts about the OPEN BOOK, so like the table above
    // (paintOpen) they wait for it (review, 22 Dec). init's first paint ran
    // on the rules alone with an empty list: on every load, until the rows
    // landed, the line read "60 of 60 slots free." over a full book, and the
    // fold painted under "Loading…" was then shoved off the screen by the
    // rows (most of the page's load shift on the live book). A first load
    // that FAILED knows no count either: the line printed the same sentence
    // above paintLoadFailure's "any zero figures are not real". A failed
    // refresh keeps the last good book (TOP100 #29), and with it both.
    const failed = !!botLoadErr && !open.length && !((state.bot || {}).closed || []).length;
    const known = (botTried || open.length > 0) && !failed;
    let line = $("#bot-capacity");
    if (!line) {
      line = document.createElement("div");
      line.id = "bot-capacity"; line.className = "jr-cap-line";
      const title = sec.querySelector(".jr-section-title");
      if (title) title.after(line); else sec.prepend(line);
    }
    // While the book is still on its way the line holds its place with a
    // blank (journal.html ships it that way), so the sentence that lands
    // moves nothing when it fits one line.
    const begun = [...open, ...((state.bot || {}).closed || [])].some((t) => t && t.cycle === LIVE_CYCLE);
    const txt = known ? capacityText(open.length, begun) : botTried ? "" : "\u00a0";
    line.textContent = txt;
    line.hidden = !txt;
    let fold = $("#bot-sectors");
    const { html, full } = known ? sectorLoadHTML() : { html: "", full: 0 };
    if (!html) { if (fold) fold.hidden = true; return; }
    if (!fold) {
      fold = document.createElement("details");
      fold.id = "bot-sectors"; fold.className = "jr-fold jr-fold-quiet jr-sectors";
      fold.innerHTML = `<summary></summary><div class="jr-sec-body"></div>`;
      const em = $("#bot-emergency");
      if (em) em.before(fold); else sec.append(fold);
    }
    fold.hidden = false;
    fold.querySelector("summary").textContent =
      `Sector load (GICS, ${SECTOR_CAP} per sector per market)` + (full ? ` · ${full} full` : "");
    fold.querySelector(".jr-sec-body").innerHTML = html + earningsLineHTML(open, (state.bot || {}).closed);
  }
  // Finding #102 (22 Dec): the NASDAQ earnings buffer can only act on a date
  // it knows. One muted line in the sector fold (a fact about the fills, never
  // a badge: finding #89) counts the fills that had none, read off the
  // report-only `earnings` stamp (NEXT100 #2): the lookup failed, or it
  // answered with no `next` date. "No date" can simply mean the next report
  // was not scheduled yet, so this is the share the buffer had nothing to
  // check on, not the share inside it. Rows filled before the stamp existed
  // are left out of both counts and said so.
  function earningsSeen(rows) {
    const nas = (rows || []).filter((t) => t && marketOf(t) === "nasdaq");
    const stamped = nas.filter((t) => t.earnings && typeof t.earnings === "object");
    const failed = stamped.filter((t) => t.earnings.lookup === "failed").length;
    const noDate = stamped.filter((t) => t.earnings.lookup !== "failed" && !t.earnings.next).length;
    return { stamped: stamped.length, unstamped: nas.length - stamped.length, failed, noDate, unknown: failed + noDate };
  }
  function earningsLineHTML(open, closed) {
    const o = earningsSeen(open), all = earningsSeen([...(open || []), ...(closed || [])]);
    if (!all.stamped) return "";
    const how = [all.failed ? `lookup failed ${all.failed}` : "", all.noDate ? `no date listed ${all.noDate}` : ""]
      .filter(Boolean).join(", ");
    return `<div class="jr-sec-line jr-earn-line"><b>NASDAQ</b> earnings date unknown at the fill on ` +
      (o.stamped ? `${o.unknown} of ${o.stamped} open position${o.stamped === 1 ? "" : "s"}, ` : "") +
      `${all.unknown} of ${all.stamped} stamped fill${all.stamped === 1 ? "" : "s"} in all` +
      (how ? ` (${how})` : "") + `.` + (all.unknown ? ` The earnings buffer had nothing to check on those.` : "") +
      (o.unstamped ? ` ${o.unstamped} older open position${o.unstamped === 1 ? " carries" : "s carry"} no stamp.` : "") +
      `</div>`;
  }

  function paintOpen(side) {
    const host = $("#" + side + "-open");
    // UI100 review (2026-10-20): until a book load has been TRIED the table
    // keeps journal.html's "Loading…" placeholder. init's first paint ran on
    // the rules alone, and an empty list there printed a false "No open
    // positions." straight under the hero that the real rows then shoved
    // down (CLS). A failed first load is paintLoadFailure's to say.
    if (host && (botTried || state[side].open.length)) host.innerHTML = openRows(state[side].open, side, Date.now());
    // typeof: the tests slice paintOpen alone; in the page it is always here.
    if (side === "bot" && typeof paintCapacity === "function") paintCapacity(state.bot.open || []);
    // Guarded: journal.js can land one commit ahead of the journal.html that
    // adds this host, and the page must stay whole in between.
    const sortHost = $("#" + side + "-open-sort");
    if (sortHost) sortHost.innerHTML = state[side].open.length ? openSortControl() : "";
    // Same guard as above: journal.js can land a commit ahead of the journal.html
    // that adds this host. While a close-all is in flight the button reads Sending
    // and is disabled, so a second click cannot race the first.
    const allHost = $("#" + side + "-close-all");
    if (allHost) {
      allHost.innerHTML = closeAllBusy === "landing"
        ? `<button type="button" class="jr-close-all" disabled title="The close run was queued. This unlocks once the published book no longer lists the rows it sent, or after ~16 minutes.">Landing…</button>`
        : closeAllBusy
          ? `<button type="button" class="jr-close-all" disabled>Sending…</button>`
          : closeAllControl(side, state[side].open);
    }
    // The control lives inside the folded "Emergency close" section (owner,
    // 2026-10-14: "I'm no longer going to close anything by hand" —
    // REFINE200 #89). The fold is hidden while there is nothing to close.
    const fold = $("#" + side + "-emergency");
    if (fold) fold.hidden = !state[side].open.length;
  }

  // ROOM + TIME STOP (owner items 8/9, 2026-11-02). Three cells per open row:
  // R from the last mark to the stop, R to the next unbooked target, and the
  // 28-day time stop's countdown -- each sortable, so "which positions are
  // near either end" and "what is due this week" are one tap. Display only:
  // nothing here changes a stop, a target or the time stop.
  const fmtRoom = (x) => `${x.toFixed(2)}R`;
  const dueLabel = (iso) => DTF(undefined,
    { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" }).format(new Date(iso + "T00:00:00Z"));
  function roomCells(t, nowMs) {
    const rm = roomOf(t);
    const stopTip = rm.stop == null ? "No stop distance (the row has no mark or no risk)"
      : rm.stop < 0 ? `The last mark is ${fmtRoom(-rm.stop)} through the stop - the rules close it at the next in-session scan`
      : `${fmtRoom(rm.stop)} of price between the last mark and the stop (1R = the risk at entry)`;
    const tgtTip = rm.target == null
      ? (t.tp3_hit ? "Past TP3 - no target left; the trail manages the rest" : "No target distance (the row has no mark or no target)")
      : `${fmtRoom(rm.target)} from the last mark to ${rm.tp} (1R = the risk at entry)`;
    const ts = timeStopOf(t, nowMs);
    const tsTip = !ts
      ? (t.tp1_hit ? "Past TP1 - a runner is exempt from the time stop"
        : MAX_HOLD_DAYS > 0 ? "No entry date on this row" : "The time stop is switched off")
      : ts.left <= 0
        ? `Past ${MAX_HOLD_DAYS} days without TP1 (held ${ts.held} days) - the rules close it at the next in-session scan`
        : `Closes on or after ${dueLabel(ts.due)} unless TP1 is hit first - the ${MAX_HOLD_DAYS}-day time stop (held ${ts.held} days)` +
          // An exchange holiday pushed the day back: say which, so day 29 on
          // the calendar and the day named here are not a puzzle. Kept short
          // (a phone shows a tapped tooltip for four seconds) and tenseless
          // (it is still read after the day has passed); an observed day says
          // so: "Mon, 28 Dec (Boxing Day observed)".
          (ts.shut.length ? `. Shut ${ts.shut.map(([d, n]) => `${dueLabel(d)} (${n.replace(/ \(observed.*$/, " observed")})`).join(" and ")}: no trades on a shut day` : "");
    // A week or less to go reads warmer: "what is due this week" at a glance.
    const tsCls = ts && ts.left <= 7 ? " jr-ts-soon" : "";
    return `<td class="num jr-rs" data-label="To stop" title="${esc(stopTip)}">${rm.stop == null ? "—" : fmtRoom(rm.stop)}</td>` +
      `<td class="num jr-rt" data-label="To target"${rm.tp ? ` data-tp="${esc(rm.tp)}"` : ""} title="${esc(tgtTip)}">${rm.target == null ? "—" : fmtRoom(rm.target)}</td>` +
      `<td class="num jr-ts${tsCls}" data-label="Time stop" title="${esc(tsTip)}">${!ts ? "—" : ts.left <= 0 ? "due" : `${ts.left}d`}${d14Sub(t)}</td>`;
  }
  // THE DAY-14 STAMP on an open row (the owner's "20 more" #16): the engine's
  // report-only `d14` (vivek_run._stamp_d14) -- R and best R at day 14, and
  // whether PR-16's day-14 cut would have closed it. Never a control.
  function d14Sub(t) {
    const d = t && t.d14;
    if (!d || typeof d !== "object" || typeof d.r !== "number") return "";
    const pr = PREREG.find((x) => x.kind === "shadow") || { floor: 0.5 };
    const best = typeof d.mfe_r === "number" ? d.mfe_r : null;
    const cut = !d.tp1_hit && best != null && best < pr.floor;
    const tip = `Day-14 stamp (report only): on ${d.day}, day ${d.held}, this position was ` +
      `${rfmt(d.r)}; its best so far ${best == null ? "unknown" : rfmt(best)}; TP1 ${d.tp1_hit ? "hit" : "not hit"}. ` +
      (cut ? `The day-14 cut PR-16 measures would have closed it here (best under +${pr.floor}R).`
        : `The day-14 cut PR-16 measures would have kept it.`);
    return `<span class="num-sub jr-d14${cut ? " jr-d14-cut" : ""}" title="${esc(tip)}">d14 ${rfmt(d.r)}${cut ? " ✂" : ""}</span>`;
  }

  // The book's open-positions table: the essentials per row (the comparison
  // overview that showed the full detail went 2026-09-21). On a phone
  // (journal.css, ≤680px) each row is two compact lines — symbol · market ·
  // R · $, then entry → now · stop · opened — instead of an 8-cell card
  // (UI100 #63); the Opened cell's stamp and age are separate spans for that.
  function openRows(list, side, nowMs) {
    if (!list.length) return `<div class="jr-empty">No open positions.</div>`;
    // Sortable columns carry data-osort and are picked up by the same delegated
    // click handler the control uses. No caret is drawn here on purpose: the
    // section-title control is the single place the active sort is shown, so
    // there is one visual source of truth rather than two that can disagree.
    const sortTh = (key, label) => {
      const on = openSort.key === key;
      return `<th class="num jr-sortable" data-osort="${key}"` +
        ` aria-sort="${on ? (openSort.dir < 0 ? "descending" : "ascending") : "none"}"` +
        ` title="${esc(OPEN_SORT_TIPS[key])}">${label}</th>`;
    };
    const head = `<tr><th>Symbol</th><th>Gr</th><th class="num">Entry</th><th class="num">Stop</th><th class="num">Now</th>
      ${sortTh("r", "R")}${sortTh("usd", "$")}${sortTh("stop", "To stop")}${sortTh("target", "To target")}${sortTh("time", "Time stop")}${sortTh("opened", "Opened")}</tr>`;
    const rows = sortedOpen(list, side).map((t) => {
      // jr-ts-on: a time stop applies. On a phone its countdown takes the
      // Opened slot (journal.css): days left and days held say the same thing.
      return `<tr data-tid="${esc(t.id)}" data-side="${side}"${timeStopOf(t, nowMs) ? ' class="jr-ts-on"' : ""}>
        ${symCell(t)}
        <td data-label="Grade">${gradeChip(gradeOf(t))}</td>
        <td class="num" data-label="Entry">${px(t.entry)}</td>
        <td class="num" data-label="Stop">${px(t.stop)}</td>
        ${liveCells(t, side)}
        ${roomCells(t, nowMs)}
        <td class="num jr-stamp" data-label="Opened"><span class="jr-at">${stamp(openedMs(t))}</span><span class="num-sub jr-age">${ageText(t, nowMs)}</span></td></tr>`;
    }).join("");
    return `<table class="jr-table jr-cardable jr-open-tbl"><thead>${head}</thead><tbody>${rows}</tbody></table>`;
  }

  // LEGACY SIZING marker (2026-08-20). The 2026-07-28 resize restated the OPEN
  // book to fixed $5,000 notional but deliberately never touched CLOSED rows —
  // they are the clean dollar record of what was really held (CLAUDE.md,
  // RESIZE). Their dollars are therefore a different SCALE (~$256 average
  // notional vs $5,000): the resize moved total open P&L by ~$800 while R did
  // not move at all. R is comparable across the boundary; dollars are not.
  // Bot-book rows only — `sizing_mode` is "fixed_notional" on every
  // post-resize row, "risk_pct" on legacy-sized ones, and ABSENT on rows
  // written before the field existed, which on the bot book is the same
  // pre-resize cohort. Manual ("Me") rows are hand-sized; no marker.
  // Deliberately the same volume as .jr-stale: a dotted underline + tooltip
  // on the $ cell, no colour, no icon — a legibility fix, not a warning.
  //
  // OFF-SCALE fixed-notional rows (owner, 2026-09-27). The notional moved
  // $5,000 -> $2,500 (60 slots). The OPEN book is restated to $2,500, the
  // CLOSED $5,000 rows are not and must not be (same RESIZE rule) — and they
  // are stamped "fixed_notional", so the sizing_mode test alone cannot see
  // them. A fixed-notional row is therefore also marked when its own notional
  // sits more than 1% off the PUBLISHED position_notional, and its tooltip
  // names both figures. Gated on NOTIONAL_LIVE: the e2e fixture's
  // bot_rules.json publishes no notional while its fixed_notional rows carry
  // $36-$872, so an ungated test would underline every row and move the
  // journal screenshots. Compared at face value, as the bot books it (an ASX
  // row's $2,500 is A$ — see #61); an FX-converted notional would need this
  // test revisited. The TIP says so: both of its figures are face value in the
  // row's own currency, so an ASX row prints "A$" (faceMoney0) while the $ cell
  // beside it is US$-converted by fxOf — a bare "$" there read as US$ and
  // overstated an ASX holding by the FX rate.
  const offNotional = (t) => NOTIONAL_LIVE && POSITION_NOTIONAL > 0
    && t.notional > 0 && Math.abs(t.notional - POSITION_NOTIONAL) > 0.01 * POSITION_NOTIONAL;
  const legacySized = (t, side) => side === "bot"
    && (t.sizing_mode !== "fixed_notional" || offNotional(t));
  const LEGACY_TIP = "Sized under the pre-2026-07-28 rules (risk-% of the old equity, ~$250 notional)"
    + " - this row's dollars are a different scale from current fixed-notional rows and are not"
    + " like-for-like. Compare R, not dollars.";
  const faceMoney0 = (t, v) => (isAudRow(t) ? "A" : "") + money0(v);
  const offScaleTip = (t) => `Held at ${faceMoney0(t, t.notional)} notional - the book now sizes each`
    + ` position at ${faceMoney0(t, POSITION_NOTIONAL)}, so this row's dollars are a different scale`
    + " and are not like-for-like. Compare R, not dollars.";
  const legacyCell = (t, side) => !legacySized(t, side) ? { cls: "", tip: "" }
    : { cls: " jr-oldsize",
        tip: ` title="${esc(t.sizing_mode === "fixed_notional" ? offScaleTip(t) : LEGACY_TIP)}"` };

  // UX-20 #13: registry backing the per-row 📤 trade-card buttons — rebuilt on
  // every render so data-card="side:idx" always resolves to the row it sits on.
  const cardReg = { bot: [], me: [] };
  // WHO DECIDED — the split the whole record turns on (2026-08-13).
  //
  // The bot book is meant to be evidence about the FROZEN RULES. It is not,
  // and has not been for two weeks: on the live book 21 of 40 closes carry
  // exit_reason "manual", i.e. the owner clicked Close. Every aggregate on this
  // page — win rate, expectancy, the equity curve, max drawdown — sums all forty
  // as one series. (The deck's record line has printed rules and you
  // separately since 2026-08-19.)
  // The two halves do not resemble each other: the rules produced -6.97R over
  // 19 trades, the owner's closes +0.16R over 21. Read as one number they
  // cancel into a shrug.
  //
  // This is REPORT-ONLY and deliberately so. It changes nothing about what the
  // bot takes, nothing about the stats() series, and nothing about what any
  // existing consumer reads — it states the composition of the row set the
  // reader is about to look at, immediately above it. Splitting the equity
  // curve itself is a bigger call and is the owner's.
  //
  // 22 Dec 2026 (finding #38, phase 1 of that day's plan): the record tiles
  // and the equity curve now read the RULES' closes alone (viewRecord,
  // statCards) and the hand closes print on their own line under the tiles.
  // This line still states the composition of the closed list beneath it,
  // which shows every close. The Performance fold reads the rules' closes
  // alone as well (NEXT100 #55), of every cycle.
  //
  // The list is config VIVEK_BOT_RULES_EXITS (NEXT100 #9), published as
  // bot_rules.json rules_exits: loadBotRules adopts it IN PLACE, so every
  // reader below follows config. This literal is the offline FALLBACK only,
  // pinned to config by tests/test_js_config_mirrors.py.
  const MECHANICAL_EXITS = ["stop", "time", "trail", "target"];

  function deciderSplit(list) {
    const rows = Array.isArray(list) ? list : [];
    const closed = rows.filter((t) => t && t.status === "closed");
    const r = (t) => (typeof t.realized_r === "number" ? t.realized_r : 0);
    const bot = closed.filter((t) => MECHANICAL_EXITS.includes(String(t.exit_reason || "").toLowerCase()));
    // Anything not mechanical is a human act. An ABSENT exit_reason counts as
    // manual for the same reason closedRows renders it that way: a row with no
    // recorded mechanism was not closed by one.
    const own = closed.filter((t) => !MECHANICAL_EXITS.includes(String(t.exit_reason || "").toLowerCase()));
    const sum = (a) => a.reduce((n, t) => n + r(t), 0);
    return { n: closed.length, bot: bot.length, own: own.length,
             botR: sum(bot), ownR: sum(own) };
  }

  function deciderHTML(list) {
    const s = deciderSplit(list);
    if (!s.n) return "";
    const fmt = (x) => (x >= 0 ? "+" : "") + x.toFixed(2) + "R";
    // Silent when there is nothing to disambiguate — a book closed entirely by
    // the rules needs no caveat, and a line that always shows stops being read.
    if (!s.own || !s.bot) return exitMechHTML(list) + tfLineHTML(list);
    return `<div class="jr-decider">` +
      `<span class="jr-dec-bot">🤖 rules closed <b>${s.bot}</b> · <b>${fmt(s.botR)}</b></span>` +
      `<span class="jr-dec-own">✋ you closed <b>${s.own}</b> · <b>${fmt(s.ownR)}</b></span>` +
      `<span title="The tiles and the equity curve above read the rules' closes only (22 Dec), and so does the Performance fold, over every cycle; this list shows every close. They are different questions.">` +
      `the tiles and curve above: rules closes only</span></div>` + exitMechHTML(list) + tfLineHTML(list);
  }

  // EXIT MECHANISM SHAPE (2026-08-20). deciderSplit answers WHO closed; this
  // answers HOW the rules side closed — the rules' one aggregate R was hiding
  // whether the loss is concentrated in stops, time-stops, trails or targets,
  // which is exactly the question the Sep-4+ wave of mechanical exits makes
  // answerable. DISPLAY-ONLY like everything around it: it changes nothing
  // about how exit_reason is set, nothing in stats(), nothing any consumer
  // reads — it walks the same closed rows and prints their composition.
  // Reasons render in MECHANICAL_EXITS order so the line reads the same way
  // every day; a mechanism with no closes is omitted, not shown as zero.
  function exitMechSplit(list) {
    const rows = Array.isArray(list) ? list : [];
    const closed = rows.filter((t) => t && t.status === "closed");
    const r = (t) => (typeof t.realized_r === "number" ? t.realized_r : 0);
    return MECHANICAL_EXITS.map((reason) => {
      const of = closed.filter((t) => String(t.exit_reason || "").toLowerCase() === reason);
      // batch-100 item 30: median hold — a stop at day 9 and a stop at day 26
      // are different failures, and the mechanism line is where that reads.
      const holds = of.map((t) => t.hold_days).filter((h) => typeof h === "number").sort((a, b) => a - b);
      return {
        reason,
        n: of.length,
        wins: of.filter((t) => r(t) > 0).length,
        losses: of.filter((t) => r(t) < 0).length,
        r: of.reduce((n, t) => n + r(t), 0),
        med_hold: holds.length ? holds[Math.floor(holds.length / 2)] : null,
      };
    }).filter((b) => b.n > 0);
  }

  // By ENTRY TIMEFRAME (batch-100 item 23) — the live evidence has the whole
  // realized bleed in 1D entries while 1W sits near breakeven; this keeps
  // that split visible as it evolves. Same restraint as the mech line: counts
  // + R, silent below two timeframes. The LINE reads the rules' closes alone,
  // like the exit line above it (22 Dec 2026): with the owner's hand closes in
  // it, Daily read +2.18R over 28 while the rules' own 16 had lost 7.00R.
  function tfSplit(list) {
    const rows = (Array.isArray(list) ? list : []).filter((t) => t && t.status === "closed");
    const by = {};
    for (const t of rows) {
      const tf = t.timeframe || "?";
      const r = typeof t.realized_r === "number" ? t.realized_r : 0;
      const b = by[tf] = by[tf] || { n: 0, w: 0, l: 0, r: 0 };
      b.n++; if (r > 0) b.w++; else if (r < 0) b.l++; b.r += r;
    }
    return by;
  }
  function tfLineHTML(list) {
    const by = tfSplit((Array.isArray(list) ? list : []).filter((t) =>
      t && MECHANICAL_EXITS.includes(String(t.exit_reason || "").toLowerCase())));
    const keys = ["1W", "3D", "1D"].filter((k) => by[k]);
    if (keys.length < 2) return "";
    const fmt = (x) => (x >= 0 ? "+" : "") + x.toFixed(2) + "R";
    const cells = keys.map((k) =>
      `<span class="jr-mech-cell">${esc(k)} <b>${by[k].n}</b> (${by[k].w}W–${by[k].l}L) · <b>${fmt(by[k].r)}</b></span>`);
    return `<div class="jr-mech" title="The RULES' closes by ENTRY timeframe — where their R was made and lost, by the level the trade was taken on. Hand closes are not in it.">` +
      `<span class="jr-mech-label">rules by timeframe:</span> ${cells.join(" ")}</div>`;
  }

  function exitMechHTML(list) {
    const mechs = exitMechSplit(list);
    // One mechanism is not a shape — the aggregate already says everything.
    if (mechs.length < 2) return "";
    const fmt = (x) => (x >= 0 ? "+" : "") + x.toFixed(2) + "R";
    const cells = mechs.map((b) =>
      `<span class="jr-mech-cell">${esc(b.reason)} <b>${b.n}</b> (${b.wins}W–${b.losses}L) · <b>${fmt(b.r)}</b>${b.med_hold != null ? ` · ~${b.med_hold}d` : ""}</span>`);
    return `<div class="jr-mech" title="How the RULES side closed — same rows the split above counts, broken down by exit mechanism.">` +
      `<span class="jr-mech-label">rules by exit:</span> ${cells.join(" ")}</div>`;
  }

  // CLOSED-TRADE PREVIEW (UI pass 2026-08-18). The closed table was the single
  // largest object on the page - 1,884px for 45 rows, 36% of a 5,183px journal -
  // and it grows for ever, so the page got worse every time a trade closed. The
  // rows are NOT dropped: everything past the preview is rendered into the same
  // DOM, in the same order, with the same indices, hidden by one class. That
  // matters because `data-card="side:idx"` indexes into `cardReg[side]`, so
  // slicing the array here would silently point every share-card button at the
  // wrong trade. Toggling a class cannot.
  // Excursion honesty on closed rows (batch-100 WS-C). The R a trade ENDED at
  // hides the shape of its life: a -1R that peaked at +0.9R and a -1R that
  // never ticked positive are different lessons. MFE/MAE ride the R cell's
  // tooltip, and a full stop whose MFE never cleared 0.01R gets the quiet
  // dagger — the live book's whole rules-side bleed had exactly that shape
  // (wrong from entry), and it is the distinction that decides whether a loss
  // asks for ENTRY tuning or EXIT tuning.
  const excursionTip = (t) => {
    const bits = [];
    if (typeof t.mfe_r === "number") bits.push(`high-water ${t.mfe_r >= 0 ? "+" : ""}${t.mfe_r.toFixed(2)}R`);
    if (typeof t.mae_r === "number") bits.push(`worst ${t.mae_r.toFixed(2)}R`);
    // data-note: printed under the R on a touch phone (journal.css, hover:none).
    return bits.length ? ` title="${esc(bits.join(" · "))}" data-note="${esc(bits.join(" · "))}"` : "";
  };
  const wrongFromEntry = (t) =>
    String(t.exit_reason || "").toLowerCase() === "stop"
    && typeof t.mfe_r === "number" && t.mfe_r <= 0.01;
  const wfeMark = (t) => wrongFromEntry(t)
    ? ` <span class="jr-wfe" title="Never ticked positive before the stop — wrong from entry, not a winner given back. Entry-quality evidence, not exit-tuning evidence.">†</span>`
    : "";
  // Static mechanism definitions (batch-100 item 29) — what each exit chip
  // MEANS, deliberately free of any live numbers that could go stale.
  const REASON_TIP = {
    stop: "Full stop-out - the plan's stop was hit (a rules exit)",
    time: "28-day time-stop - the rules closed it for sitting still (a rules exit)",
    trail: "Trailing stop after TP1 - the rules protected a partial winner",
    target: "Final target hit - the rules banked the full ladder",
    manual: "Closed by hand - a human decision, not a rules exit",
  };
  const reasonTip = (r) => REASON_TIP[String(r || "manual").toLowerCase()] || "";

  const CLOSED_PREVIEW = 10;
  function closedRows(list, side) {
    // Under one cycle's view an empty list names the cycle: the book's other
    // closes are a tap away on the switch, not gone.
    if (!list.length) return `<div class="jr-empty">No closed trades yet${cycleView === "all" ? "" : ` in ${esc(cycleView)}`}.</div>`;
    const head = `<tr><th>Symbol</th><th>Gr</th><th class="num">R</th><th class="num">$</th>
      <th class="num">Opened</th><th class="num">Closed</th><th>Reason</th></tr>`;
    const sorted = list.slice().sort((a, b) => (exitMs(b) || 0) - (exitMs(a) || 0));
    if (side) cardReg[side] = sorted;
    const rows = sorted.map((t, i) => {
      const d = dollarsOf(t);
      const lg = legacyCell(t, side);
      return `<tr${i >= CLOSED_PREVIEW ? ' class="jr-row-more"' : ""}>
        ${symCell(t)}
        <td data-label="Grade">${gradeChip(gradeOf(t))}</td>
        <td class="num" data-label="R"${excursionTip(t)}>${t.realized_r == null ? "—" : rChip(t.realized_r)}</td>
        <td class="num ${d == null ? "" : pcls(d)}${lg.cls}" data-label="$"${lg.tip}>${d == null ? "—" : d2(d)}</td>
        <td class="num jr-stamp" data-label="Opened">${stamp(openedMs(t))}</td>
        <td class="num jr-stamp" data-label="Closed">${closeStamp(t)}<span class="num-sub"> · ${holdText(t)}</span></td>
        <td data-label="Reason">${t.entry_type ? `<span class="jr-pat" title="Entry pattern">${esc(t.entry_type)}</span> ` : ""}<span class="jr-reason jr-reason-${esc(t.exit_reason || "manual")}" title="${esc(reasonTip(t.exit_reason))}">${esc(t.exit_reason || "manual")}</span>${wfeMark(t)}${t.note ? ` <span class="jr-note-tag" title="${esc(t.note)}">📝</span>` : ""}${side && t.realized_r != null ? ` <button class="jr-card-btn" type="button" data-card="${side}:${i}" title="Download this trade as a shareable card image" aria-label="Download trade card">📤</button>` : ""}</td></tr>`;
    }).join("");
    const hidden = Math.max(0, sorted.length - CLOSED_PREVIEW);
    const more = hidden
      ? `<button class="jr-more-btn" type="button" data-more data-all="Show all ${sorted.length} closed trades " aria-expanded="false">` +
        `Show all ${sorted.length} closed trades <span class="jr-more-n">+${hidden}</span></button>`
      : "";
    return `<div class="jr-closed-wrap">` +
      `<table class="jr-table jr-cardable"><thead>${head}</thead><tbody>${rows}</tbody></table>` +
      `${more}</div>`;
  }

  // The closed list's one fold: for the tap, and for a repaint that found it open.
  function foldClosed(btn, open) {
    if (!btn) return;                          // ten closes or fewer: nothing to fold
    btn.closest(".jr-closed-wrap").classList.toggle("is-open", open);
    btn.setAttribute("aria-expanded", open ? "true" : "false");
    btn.firstChild.nodeValue = open ? "Show fewer " : btn.dataset.all;
  }

  // UX-20 #13: render a closed trade as a 1000×525 dark PNG card (canvas —
  // no libs) and download it. Symbol, side, grade, entry→exit, the R multiple
  // as the hero number, $ P&L, dates/duration/reason, brand + disclaimer.
  function downloadTradeCard(key) {
    const [side, idx] = String(key).split(":");
    const t = (cardReg[side] || [])[+idx];
    if (!t || t.realized_r == null) return;
    const W = 1000, H = 525, dpr = 2;
    const cv = document.createElement("canvas");
    cv.width = W * dpr; cv.height = H * dpr;
    const x = cv.getContext("2d");
    x.scale(dpr, dpr);
    const r = t.realized_r, win = r > 0;
    const col = win ? "#2fd07f" : r < 0 ? "#ff5b5b" : "#aab4c5";
    // backdrop: near-black with a soft tinted glow from the result side
    x.fillStyle = "#0b0f16"; x.fillRect(0, 0, W, H);
    const glow = x.createRadialGradient(W - 190, H / 2, 40, W - 190, H / 2, 430);
    glow.addColorStop(0, win ? "rgba(47,208,127,0.16)" : r < 0 ? "rgba(255,91,91,0.14)" : "rgba(120,130,150,0.10)");
    glow.addColorStop(1, "rgba(0,0,0,0)");
    x.fillStyle = glow; x.fillRect(0, 0, W, H);
    x.strokeStyle = "rgba(110,125,150,0.28)"; x.lineWidth = 2;
    x.strokeRect(1, 1, W - 2, H - 2);
    const mono = "'JetBrains Mono', ui-monospace, monospace";
    const sans = "Inter, system-ui, sans-serif";
    // header: brand + book + paper tag
    x.fillStyle = "#5b6577"; x.font = `800 20px ${sans}`;
    x.fillText("VIVEK 5.0", 48, 62);
    x.font = `600 15px ${sans}`;
    x.fillText(`${side === "bot" ? "🤖 CLAUDE'S BOT" : "✏️ MANUAL BOOK"} · PAPER TRADE`, 158, 61);
    // symbol + direction + grade
    const sym = up(t.symbol);
    x.fillStyle = "#e5e9f0"; x.font = `800 58px ${sans}`;
    x.fillText(sym, 46, 148);
    const symW = x.measureText(sym).width;
    const dirShort = (t.direction || "long") === "short";
    x.fillStyle = dirShort ? "#ff5b5b" : "#2fd07f"; x.font = `800 24px ${sans}`;
    x.fillText(dirShort ? "▼ SHORT" : "▲ LONG", 58 + symW, 146);
    const g = gradeOf(t);
    if (g) { x.fillStyle = "#ffb020"; x.font = `700 22px ${mono}`; x.fillText(g, 62 + symW + (dirShort ? 118 : 108), 146); }
    x.fillStyle = "#8b96a9"; x.font = `600 17px ${sans}`;
    x.fillText(`${(marketOf(t) || "").toUpperCase()}${t.entry_type ? " · " + String(t.entry_type_label || t.entry_type).toLowerCase() : ""}${t.timeframe ? " · " + (TF_NAME[t.timeframe] || t.timeframe) : ""}`, 48, 182);
    // entry → exit (magnitude-scaled precision — no float noise on the card)
    const exit = t.exit_price ?? t.exit;
    const fp = (v) => v == null || !isFinite(v) ? "—"
      : Math.abs(v) >= 100 ? (+v).toFixed(2) : Math.abs(v) >= 1 ? (+v).toFixed(3)
      : Math.abs(v) >= 0.01 ? (+v).toFixed(4) : (+v).toFixed(6);
    x.fillStyle = "#aab4c5"; x.font = `600 21px ${mono}`;
    x.fillText(`${fp(t.entry)}  →  ${fp(exit)}`, 48, 262);
    x.fillStyle = "#5b6577"; x.font = `600 15px ${sans}`;
    x.fillText("entry → exit", 48, 288);
    // dates + duration + reason
    x.fillStyle = "#8b96a9"; x.font = `600 16px ${mono}`;
    x.fillText(`${stamp(openedMs(t))} → ${closeStamp(t)}  ·  ${holdText(t)}  ·  ${t.exit_reason || "manual"}`, 48, 344);
    // the hero number: realised R (+ $ underneath when known)
    x.textAlign = "right";
    x.fillStyle = col; x.font = `800 96px ${mono}`;
    x.fillText(`${r >= 0 ? "+" : ""}${r.toFixed(2)}R`, W - 52, 200);
    const d = dollarsOf(t);
    if (d != null) { x.font = `700 34px ${mono}`; x.fillText(`${d >= 0 ? "+" : "−"}US$${Math.abs(d).toFixed(2)}`, W - 54, 250); }
    x.textAlign = "left";
    // footer rule + caption
    x.strokeStyle = "rgba(110,125,150,0.22)"; x.beginPath(); x.moveTo(48, H - 92); x.lineTo(W - 48, H - 92); x.stroke();
    x.fillStyle = "#5b6577"; x.font = `600 14px ${sans}`;
    x.fillText("Three-lens 200-SMA scanner · paper journal — every trade logged, wins and losses alike.", 48, H - 58);
    cv.toBlob(async (blob) => {
      if (!blob) return;
      const doDownload = () => {
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = `vivek-trade-${sym}-${(t.exit_date || "").replaceAll("-", "") || "card"}.png`;
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(a.href), 4000);
      };
      // Fix-10 #5: clipboard-first — paste straight into any chat; the
      // toast offers the file too. Falls back to a plain download wherever
      // the clipboard image API isn't available.
      let copied = false;
      try {
        if (navigator.clipboard && window.ClipboardItem) {
          await navigator.clipboard.write([new ClipboardItem({ "image/png": blob })]);
          copied = true;
        }
      } catch (_) {}
      if (copied) gbsToast("📋 Trade card copied — paste it anywhere · tap here to download the file too", doDownload);
      else { doDownload(); gbsToast("⬇ Trade card downloaded"); }
    }, "image/png");
  }

  // Small bottom toast (shared by the trade-card copy + future notices).
  function gbsToast(msg, onTap) {
    document.querySelectorAll(".gbs-toast").forEach((x) => x.remove());
    const el = document.createElement("div");
    el.className = "gbs-toast" + (onTap ? " tappable" : "");
    el.textContent = msg;
    if (onTap) el.addEventListener("click", () => { try { onTap(); } catch (_) {} el.remove(); });
    document.body.appendChild(el);
    setTimeout(() => { el.classList.add("out"); setTimeout(() => el.remove(), 400); }, 5600);
  }

  // ── state + render ────────────────────────────────────────────────────────
  const state = { bot: { open: [], closed: [] } };

  function splitBot(book) {
    const open = (book.open || []).slice();
    const closed = (book.closed || []).slice();
    // Bot trades already carry net realized_r + risk_usd from the server.
    // updated_at rides along so the UI can show how fresh the bot's marks are.
    return { open, closed, updated_at: book.updated_at || null };
  }

  // w3-1 PROGRESS (2026-08-15) → w3-1 EXIT EVIDENCE (Session B, 2026-08-19).
  //
  // The line used to say how far the pre-registered cycle had travelled —
  // stamped-open count, gated closes out of 30, and the band the readout will
  // be judged against (pess +0.056 / mid +0.10 R/trade, fixed at sign-off
  // 2026-08-02, so hard-coding them records the experiment rather than
  // inventing a number). What it did NOT say is WHO took each of those closes,
  // and at head every single one is the owner's: 3 of 3 manual, 0 by the rules.
  //
  // THAT IS THE WHOLE POINT OF THIS SURFACE. A cycle counting to 30 closes
  // implies the 30 will measure the ruleset. If the exits are hand-taken the
  // number measures the owner's timing instead, and reading it as a verdict on
  // the rules is how a rules problem gets attributed to the market — or, worse,
  // how a rules SUCCESS gets attributed to a ruleset that never took an exit.
  // The split is therefore stated on the face of the strip, not derived by
  // anyone later, and the zero case is called out in words rather than left as
  // a "0" nobody reads.
  //
  // DISPLAY-ONLY, and deliberately inert: no button, no link, no wording that
  // suggests closing anything. It is a `<details>` closed by default, muted,
  // below the fold of its own strip. The one thing it must never become is a
  // nudge to cut more positions by hand — that would make the surface CAUSE
  // the confound it exists to report. Renders nothing when no row carries a
  // w3-1 stamp (pre-cycle books, and rows opened after w3-1 ended, which
  // carry hc4-1).
  //
  // THE CYCLE ENDED 2026-09-21 AND ITS READOUT IS IN (REFINE200 #194). New
  // rows have carried hc4-1 since then; w3-1's still-open rows keep their tag
  // and keep closing. Past 30 closes the strip stopped counting toward a
  // target it had passed and never printed the result, so it now says the
  // cycle ended, names the current one, and prints the pre-registered readout
  // — the FIRST 30 gated closes in exit order — against the band fixed at
  // sign-off (pess +0.056 / mid +0.10 R/trade; kill at or below -0.05,
  // scripts/evidence_brief.py's frozen protocol). It states where the number
  // landed; what to do about it stays the owner's call.
  const W3_TAG = "w3-1";
  const W3_TARGET = 30;
  const W3_ENDED = "2026-09-21";
  const W3_BAND = { pess: 0.056, mid: 0.10, kill: -0.05 };

  // The readout, or null before the 30th gated close. Ties on the 30th exit
  // date keep book order (a stable sort), the order the engine closed them in.
  function w3Readout(d) {
    const rows = ((d && d.closed) || []).filter((r) => r && String(r.cycle || "") === W3_TAG)
      .slice().sort((a, b) => String(a.exit_date || "").localeCompare(String(b.exit_date || "")));
    if (rows.length < W3_TARGET) return null;
    const R = (r) => (typeof r.realized_r === "number" ? r.realized_r : 0);
    const avg = (a) => (a.length ? a.reduce((n, r) => n + R(r), 0) / a.length : null);
    const rules = rows.filter((r) => MECHANICAL_EXITS.includes(String(r.exit_reason || "").toLowerCase()));
    const first = rows.slice(0, W3_TARGET);
    return {
      at: String(first[first.length - 1].exit_date || ""),
      readout: avg(first), all: avg(rows), n: rows.length,
      rules: avg(rules), rulesN: rules.length,
    };
  }
  // Where a per-trade figure sits against the pre-registered band, in words.
  const w3Verdict = (x) => (x <= W3_BAND.kill
    ? `below the band (pess +${W3_BAND.pess}) and at or past the ${W3_BAND.kill} kill line`
    : x < W3_BAND.pess ? `below the band (pess +${W3_BAND.pess})`
    : x < W3_BAND.mid ? `inside the band (pess +${W3_BAND.pess} to mid +${W3_BAND.mid.toFixed(2)})`
    : `at or above the band's mid (+${W3_BAND.mid.toFixed(2)})`);

  // Who took the exit. MECHANICAL_EXITS is the same list deciderSplit uses
  // (defined above), so the strip and the closed-table caption can never disagree
  // about a row; an ABSENT exit_reason counts as a human act for the reason
  // stated there — a row with no recorded mechanism was not closed by one.
  function w3Rows(d) {
    const rows = (d.closed || []).filter((r) => r && String(r.cycle || "") === W3_TAG);
    return rows.map((r) => {
      const reason = String(r.exit_reason || "").toLowerCase();
      const mech = MECHANICAL_EXITS.includes(reason);
      return {
        symbol: String(r.symbol || "?"),
        market: String(r.market || ""),
        who: mech ? "rules" : "you",
        path: reason || "unrecorded",
        r: typeof r.realized_r === "number" ? r.realized_r : null,
        held: typeof r.hold_days === "number" ? r.hold_days : null,
        exit: String(r.exit_date || ""),
      };
    }).sort((a, b) => String(b.exit).localeCompare(String(a.exit)));
  }

  // TIDE LINE (batch-100 WS-D, 2026-08-20). The 2026-08-20 edge research
  // measured that a mere reversion of breadth to its 6-month mean (~a -3%
  // tape) erases over half the book's unrealized R without firing one stop —
  // and the only place that fact lived was a chat log. The daily
  // book_stress.json publishes the stress table; this renders its first two
  // shocks as ONE quiet line so "how much of this profit is tide" is on the
  // page the profit is on. INERT like the w3 strip: no control, no verb, and
  // hidden entirely until the artefact exists. Unpriced rows are named (the
  // report skips-and-counts them; hiding that count would overstate safety).
  // The file is written once a day, so the line ends with when it was made
  // (22 Dec 2026): the counts and the marks around it are live, and its base
  // can be 1R to 2R behind them late in a day.
  let TIDE = null, TIDE_REQ = false;
  function tideHTML(t, open) {
    if (!t || !Array.isArray(t.shocks) || !t.shocks.length || !t.n_long) return "";
    const fmtR = (x) => `${x >= 0 ? "+" : ""}${(+x).toFixed(1)}R`;
    // batch-100 item 26: the winners/losers split of the SAME unrealized total
    // (17 winners can hide 13 losers behind one green number).
    const rs = (open || []).map((p) => p && p.unreal_r).filter((r) => typeof r === "number" && isFinite(r));
    const wl = rs.length ? ` (${rs.filter((r) => r > 0).length}W/${rs.filter((r) => r <= 0).length}L)` : "";
    const cells = t.shocks.slice(0, 2).map((s) =>
      `−${s.shock_pct}% tape ⇒ <b>${fmtR(s.unreal_r)}</b> (${s.stopped} stop${s.stopped === 1 ? "" : "s"})`);
    const skipped = t.n_skipped_unpriced
      ? ` · <span class="jr-tide-warn">${t.n_skipped_unpriced} unpriced row${t.n_skipped_unpriced === 1 ? "" : "s"} uncounted</span>` : "";
    const full = (t.shocks || []).map((s) =>
      `-${s.shock_pct}%: ${fmtR(s.unreal_r)} unrealized, ${s.stopped} stopped, gives back ${fmtR(s.given_back_r)}`).join("; ");
    const made = Date.parse(t.generated_at || "");
    const asOf = isFinite(made) ? ` · as of ${stamp(made)}` : "";
    return `<div class="jr-tide" id="bot-tide" title="Uniform pullback applied to every long's mark against its REAL stop (${esc(t.method || "")}). Full table: ${esc(full)}.">` +
      `<span class="jr-tide-label">tide check:</span> base <b>${fmtR(t.base_unreal_r)}</b> unrealized over ${t.n_long} longs${wl} · ` +
      cells.join(" · ") + skipped + asOf + `</div>`;
  }
  function renderTide() {
    document.querySelectorAll("#bot-tide").forEach((el) => el.remove());
    const host = $("#bot-stats");
    if (!host) return;
    if (TIDE) { host.insertAdjacentHTML("beforebegin", tideHTML(TIDE, (state.bot || {}).open)); return; }
    if (TIDE_REQ) return;
    TIDE_REQ = true;
    fetchT("data/book_stress.json", { cache: "no-cache" })
      .then((r) => (r.ok ? r.json() : null))
      .then((j) => { if (j) { TIDE = j; renderTide(); } })
      // absent artefact -> no line, never an error. A network failure or a
      // timeout is not "absent": the next render may ask again.
      .catch(() => { TIDE_REQ = false; });
  }

  function w3Line(d) {
    const tag = (r) => String((r && r.cycle) || "");
    const openN = d.open.filter((r) => tag(r) === W3_TAG).length;
    const rows = w3Rows(d);
    const closedN = rows.length;
    if (!openN && !closedN) return "";
    const byRules = rows.filter((x) => x.who === "rules").length;
    const byOwner = closedN - byRules;

    // The counts clause is omitted at zero closes: "0 by the rules · 0 by you"
    // is noise before the cycle has produced anything to attribute.
    const split = closedN
      ? ` · <b>${byRules}</b> by the rules · <b>${byOwner}</b> by you` : "";

    // The plain-words zero case. Only when closes EXIST and none are the
    // rules' — a cycle with no closes yet has nothing to disclaim.
    const flag = (closedN && !byRules)
      ? `<p class="jr-w3-flag">Every gated close so far is one you took by hand — ` +
        `<b>${byOwner}</b> of ${byOwner}. Until the rules take an exit of their own, ` +
        `this sample measures your timing, not the ruleset's.</p>`
      : "";

    const fmt = (x) => (x == null ? "—" : `${x >= 0 ? "+" : ""}${x.toFixed(2)}R`);
    const list = closedN
      ? `<details class="jr-w3-fold"><summary>The ${closedN} gated exit${closedN === 1 ? "" : "s"}</summary>` +
        `<ul class="jr-w3-list">` +
        rows.map((x) =>
          `<li>` +
          `<span class="w3-sym">${esc(x.symbol)}</span>` +
          `<span class="w3-mkt">${esc(x.market.toUpperCase())}</span>` +
          `<span class="w3-who w3-who-${x.who === "rules" ? "bot" : "own"}">` +
            `${x.who === "rules" ? "🤖 rules" : "✋ you"} · ${esc(x.path)}</span>` +
          `<span class="w3-r ${x.r != null && x.r >= 0 ? "pos" : "neg"}">${fmt(x.r)}</span>` +
          `<span class="w3-held">${x.held == null ? "" : x.held + "d"}</span>` +
          `</li>`).join("") +
        `</ul></details>`
      : "";

    // Past the target the counter becomes the readout (REFINE200 #194).
    const ro = w3Readout(d);
    const count = ro ? `<b>${closedN}</b> closes` : `<b>${closedN}/${W3_TARGET}</b> closes`;
    const readout = ro
      ? `<p class="jr-w3-readout">Readout at ${W3_TARGET} closes (${esc(ro.at)}): <b>${fmt(ro.readout)}</b> a trade — ` +
        `${w3Verdict(ro.readout)}. All ${ro.n} closes to date: ${fmt(ro.all)}` +
        `${ro.rulesN ? `; the rules' own ${ro.rulesN} exit${ro.rulesN === 1 ? "" : "s"}: ${fmt(ro.rules)}` : ""}.</p>`
      : "";

    return `<div class="jr-w3" id="bot-w3">` +
      `<div class="jr-w3-hd" title="Pre-registered live cycle w3-1 (owner-signed 2026-08-02): rules frozen, readout at ${W3_TARGET} gated closes against the pre-registered band. It ended ${W3_ENDED} when the bot moved to the four-cell rules; its still-open rows keep the tag and keep closing. This strip tracks the experiment only; the tiles below read whichever cycle the switch shows, and All takes in the pre-cycle history.">` +
        `🔬 w3-1 · <span class="jr-w3-ended">ended ${W3_ENDED} · ${esc(LIVE_CYCLE)} is current</span> · ` +
        `<b>${openN}</b> ${ro ? "still open" : "gated open"} · ${count}${split}</div>` +
      readout + flag + list +
      `<div class="jr-w3-band">band pess +0.056 / mid +0.10 R · kill ≤ −0.05</div></div>`;
  }

  // ── CURRENT-CYCLE SCOREBOARD, PER ENTRY CELL (REFINE200 #37) ──────────────
  // The bot trades four cells (1W reclaim, 1W break, 3D reclaim, 1D break),
  // and whatever is eventually decided about the cycle will be decided per
  // cell, so this strip counts each cell straight off the book: rows open,
  // rows closed, what the RULES' exits made (total and average R), and any
  // hand closes kept apart — a hand close measures timing, not the cell. The
  // cycle tag and the cells are read from bot_rules.json (cycle_tag,
  // entry_cells); the constants are the offline fallback. Same restraint as
  // the w3-1 strip: INERT — no control, no link, no call to act. Silent until
  // a row carries the tag.
  const CYCLE_TAG = "hc4-4";   // = config VIVEK_BOT_CYCLE_TAG — offline fallback only
  let LIVE_CYCLE = CYCLE_TAG;
  // = config VIVEK_BOT_ENTRY_CELLS, in the order the bot walks them.
  let ENTRY_CELLS = [["1W", "reclaim"], ["1W", "break"], ["1D", "break"]];
  // bot_rules.json's {tf: [entry types]} as an ordered list of [tf, type]
  // pairs, or null when the key is missing or malformed (the fallback stands).
  const cellsOf = (ec) => {
    if (!ec || typeof ec !== "object" || Array.isArray(ec)) return null;
    const out = [];
    for (const tf of Object.keys(ec)) {
      if (!Array.isArray(ec[tf])) return null;
      for (const et of ec[tf]) out.push([String(tf).toUpperCase(), String(et).toLowerCase()]);
    }
    return out.length ? out : null;
  };

  // Per-cell counts for the rows stamped `tag`. A stamped row outside every
  // cell (none exist today) lands in an "other" bucket rather than vanishing.
  function cycleCells(d, tag, cells) {
    const blank = (tf, et) => ({ tf, et, open: 0, closed: 0, rules: 0, rulesR: 0, hand: 0, handR: 0 });
    const out = cells.map(([tf, et]) => blank(tf, et));
    const other = blank("", "other");
    const find = (r) => out.find((c) => c.tf === String(r.timeframe || "").toUpperCase()
      && c.et === String(r.entry_type || "").toLowerCase()) || other;
    for (const r of (d && d.open) || []) if (r && r.cycle === tag) find(r).open += 1;
    for (const r of (d && d.closed) || []) {
      if (!r || r.cycle !== tag) continue;
      const c = find(r);
      const R = typeof r.realized_r === "number" ? r.realized_r : 0;
      c.closed += 1;
      // Same classifier as deciderSplit: an absent exit_reason is a human act.
      if (MECHANICAL_EXITS.includes(String(r.exit_reason || "").toLowerCase())) { c.rules += 1; c.rulesR += R; }
      else { c.hand += 1; c.handR += R; }
    }
    return other.open || other.closed ? out.concat([other]) : out;
  }

  function cycleLine(d) {
    const tag = LIVE_CYCLE;
    const cells = cycleCells(d, tag, ENTRY_CELLS);
    const sum = (k) => cells.reduce((n, c) => n + c[k], 0);
    const openN = sum("open"), closedN = sum("closed"), rulesN = sum("rules"), handN = sum("hand");
    if (!openN && !closedN) return "";
    const fmt = (x) => `${x >= 0 ? "+" : ""}${x.toFixed(2)}R`;
    const label = (c) => (c.tf ? `${TF_NAME[c.tf] || c.tf} ${c.et}` : "outside the cells");
    const rowsHTML = cells.map((c) =>
      `<tr><td>${esc(label(c))}</td>` +
      `<td class="num">${c.open}</td><td class="num">${c.closed}</td>` +
      `<td class="num">${c.rules ? `<span class="${rcls(c.rulesR)}">${fmt(c.rulesR)}</span>` : "—"}</td>` +
      `<td class="num">${c.rules ? `<span class="${rcls(c.rulesR / c.rules)}">${fmt(c.rulesR / c.rules)}</span>` : "—"}</td>` +
      `<td class="num">${c.hand ? `${c.hand} · ${fmt(c.handR)}` : "0"}</td></tr>`).join("");
    return `<div class="jr-hc" id="bot-hc">` +
      `<div class="jr-hc-hd" title="The cycle the bot is in now (bot_rules.json cycle_tag), counted per entry cell. Rules exits are stops, time-stops, trails and targets; a hand close is counted apart because it measures timing, not the cell.">` +
        `🧪 ${esc(tag)} · current cycle · <b>${openN}</b> open · <b>${closedN}</b> closed` +
        `${closedN ? ` · <b>${rulesN}</b> by the rules${handN ? ` · <b>${handN}</b> by hand` : ""}` : ""}</div>` +
      `<div class="jr-hc-scroll"><table class="jr-hc-tbl"><thead><tr><th>Cell</th><th class="num">Open</th><th class="num">Closed</th>` +
        `<th class="num">Rules R</th><th class="num">Avg R</th><th class="num">By hand</th></tr></thead>` +
        `<tbody>${rowsHTML}</tbody></table></div></div>`;
  }

  // ── THE PRE-REGISTERED CHECKPOINTS (owner item 6, 2026-11-02) ─────────────
  // The decision pack (docs/DECISIONS_2026-10-14.md) froze nine checkpoints
  // on 14 Oct. PR-0..PR-3 are judged on hc4-1 RULES closes and each is read
  // ONCE, on the day its n-th close lands (one second read when the first
  // lands between the lines); PR-4..PR-8 are decided off the book (the
  // decision replay, the A+ rosters, Ignition's forward test).
  // scripts/decision_pack.py is the canonical evaluator. This is its mirror,
  // so the journal can say where each one stands from the book it already
  // has. PREREG is decision_pack.PREREG as JSON plus a display `label`, pinned
  // key for key by tests/test_checkpoint_mirror.py; prEvaluate is pinned to
  // decision_pack.evaluate on the shared cases in
  // tests/fixtures/checkpoint_cases.json, run by that pytest AND by
  // test/journal_checkpoints.test.js -- so the two cannot drift apart.
  // It replaces the "Strategy review checkpoint: n/30" line, whose host
  // (#review-checkpoint) had left journal.html, so it rendered nowhere.
  // INERT like the cycle board and the w3-1 strip: a fold, no control, no
  // call to act. It states the register's verdicts; acting on one is the
  // owner's call, and the register's replay veto is read first.
  // Set 3 Nov 2026 (NEXT100 #5, owner-approved): PR-1 carries its replay-veto
  // read (`veto`: its trip holds for one final re-read at 40 closes), and
  // hc4-2's live lines carry `read: "entry"` -- read over the cycle's first n
  // entries at their time-stop horizon, so prEvaluate also takes the open rows.
  // Frozen 24 Dec 2026 (his number 18): PR-17..PR-21 read hc4-4's entries the
  // same way. Their new shapes are decision_pack's: a pooled cohort
  // ("cells:a|b"), a first read with a deadline (PR-19, the one line that asks
  // what day it is; the day is handed in), a gap-only line paired by entry
  // week (PR-20) and the GO line (kind "go", prEvaluateGo).
  /* PREREG-BEGIN */
  const PREREG = [
    {"id": "PR-0", "item": "cycle", "kind": "live", "cohort": "all", "min_n": 40, "line": -0.25, "pass": 0.0, "then": {"min_n": 80, "line": -0.25}, "action": "owner review of the whole rule set before any further change", "label": "whole cycle"},
    {"id": "PR-1", "item": "#2", "kind": "live", "cohort": "cell:3D reclaim", "min_n": 20, "line": -0.3, "pass": 0.0, "then": {"min_n": 40, "line": -0.15}, "veto": {"read_on": "2026-11-03", "replay_avg": 0.054, "replay_n": 689, "min_avg": 0.05, "source": "3 Nov decision replay, hc4-2 code"}, "action": "drop 3D reclaim from the entry cells for new entries", "label": "3D reclaim"},
    {"id": "PR-2", "item": "#1", "kind": "live", "cohort": "market:asx", "versus": "market:nasdaq", "gap": 0.3, "min_n": 15, "line": -0.3, "then": {"min_n": 30, "line": -0.3}, "action": "stop NEW ASX entries; open ASX positions run to their exits", "label": "ASX vs NASDAQ"},
    {"id": "PR-3", "item": "#3", "kind": "live", "cohort": "grade:A", "versus": "grade:A+", "gap": 0.3, "min_n": 15, "line": -0.3, "then": {"min_n": 30, "line": -0.3}, "action": "bot back to A+ only", "label": "A vs A+"},
    {"id": "PR-4", "item": "#4", "kind": "replay", "min_gain": 0.05, "action": "weekly-level only, if it beats weekly+3d by >= +0.05R/trade in ASX and NASDAQ separately and in both halves", "label": "weekly level only"},
    {"id": "PR-5", "item": "#137/#153", "kind": "replay", "min_gain": 0.1, "min_n": 200, "action": "arm 1W/3D on completed candles only, if completed beats forming by >= +0.10R/trade with >= 200 trades in each arm", "label": "completed candles"},
    {"id": "PR-6", "item": "#36", "kind": "rosters", "since": "2026-09-21", "read_on": "2026-10-27", "min_n": 40, "gap_pp": 1.0, "horizon": "20", "action": "demote the High-conviction badge to a plain tag (display only)", "label": "High-conviction badge"},
    {"id": "PR-7", "item": "#32", "kind": "replay", "min_gain": 0.03, "action": "change the 28-day time stop, only if 21/42/off beats 28 by >= +0.03R/trade in ASX and NASDAQ separately", "label": "time stop length"},
    {"id": "PR-8", "item": "#47", "kind": "forward", "min_n": 30, "action": "drop Ignition's 3x volume rule if, on >= 30 forward trades in a market, the no-volume-rule variant does at least as well", "label": "Ignition volume rule"},
    {"id": "PR-9", "item": "hc4-2", "cycle": "hc4-2", "kind": "live", "read": "entry", "cohort": "all", "min_n": 40, "line": -0.25, "pass": 0.0, "then": {"min_n": 80, "line": -0.25}, "action": "owner review of the whole rule set before any further change", "label": "whole cycle"},
    {"id": "PR-10", "item": "hc4-2", "cycle": "hc4-2", "kind": "live", "read": "entry", "cohort": "cell:1W reclaim", "min_n": 20, "line": -0.3, "pass": 0.0, "then": {"min_n": 40, "line": -0.15}, "action": "drop 1W reclaim from the entry cells for new entries", "label": "1W reclaim"},
    {"id": "PR-11", "item": "hc4-2", "cycle": "hc4-2", "kind": "live", "read": "entry", "cohort": "cell:1W break", "min_n": 20, "line": -0.3, "pass": 0.0, "then": {"min_n": 40, "line": -0.15}, "action": "drop 1W break from the entry cells for new entries", "label": "1W break"},
    {"id": "PR-12", "item": "hc4-2", "cycle": "hc4-2", "kind": "live", "read": "entry", "cohort": "cell:3D reclaim", "min_n": 20, "line": -0.3, "pass": 0.0, "then": {"min_n": 40, "line": -0.15}, "action": "drop 3D reclaim from the entry cells for new entries", "label": "3D reclaim"},
    {"id": "PR-13", "item": "hc4-2", "cycle": "hc4-2", "kind": "live", "read": "entry", "cohort": "cell:1D break", "min_n": 20, "line": -0.3, "pass": 0.0, "then": {"min_n": 40, "line": -0.15}, "action": "drop 1D break from the entry cells for new entries", "label": "1D break"},
    {"id": "PR-14", "item": "hc4-2", "cycle": "hc4-2", "kind": "live", "read": "entry", "cohort": "market:asx", "versus": "market:nasdaq", "gap": 0.3, "min_n": 15, "line": -0.3, "then": {"min_n": 30, "line": -0.3}, "action": "stop NEW ASX entries; open ASX positions run to their exits", "label": "ASX vs NASDAQ"},
    {"id": "PR-15", "item": "hc4-2", "cycle": "hc4-2", "kind": "live", "read": "entry", "cohort": "grade:A", "versus": "grade:A+", "gap": 0.3, "min_n": 15, "line": -0.3, "then": {"min_n": 30, "line": -0.3}, "action": "bot back to A+ only", "label": "A vs A+"},
    {"id": "PR-16", "item": "#4", "cycle": "hc4-2", "kind": "shadow", "min_n": 40, "min_gain": 0.05, "day": 14, "floor": 0.5, "action": "propose a day-14 cut for the next cycle (exit a pre-TP1 trade whose best R by day 14 is under +0.5R), if it beats the rules by >= +0.05R/trade in ASX and NASDAQ separately", "label": "day-14 cut"},
    {"id": "PR-17", "item": "hc4-4", "cycle": "hc4-4", "kind": "live", "read": "entry", "se": "week", "cohort": "all", "min_n": 40, "line": -0.25, "then": {"min_n": 80, "line": -0.15}, "action": "owner review of the whole rule set before any further change", "label": "whole cycle"},
    {"id": "PR-18", "item": "hc4-4", "cycle": "hc4-4", "kind": "live", "read": "entry", "se": "week", "cohort": "cell:1W reclaim", "min_n": 30, "line": -0.3, "then": {"min_n": 60, "line": -0.15}, "action": "drop 1W reclaim from the entry cells for new entries", "label": "1W reclaim"},
    {"id": "PR-19", "item": "hc4-4", "cycle": "hc4-4", "kind": "live", "read": "entry", "se": "week", "cohort": "cells:1W break|1D break", "min_n": 15, "line": -0.3, "deadline": "2027-03-31", "deadline_min_n": 10, "action": "drop 1W break and 1D break from the entry cells for new entries", "label": "1W break + 1D break"},
    {"id": "PR-20", "item": "hc4-4", "cycle": "hc4-4", "kind": "live", "read": "entry", "se": "week", "cohort": "market:asx", "versus": "market:nasdaq", "pair": "week", "gap": 0.3, "min_n": 15, "action": "stop NEW ASX entries; open ASX positions run to their exits", "label": "ASX vs NASDAQ"},
    {"id": "PR-21", "item": "hc4-4", "cycle": "hc4-4", "kind": "go", "read": "entry", "se": "week", "cohort": "all", "min_n": 150, "min_weeks": 20, "se_mult": 2.5, "market_min_n": 40, "market_floor": -0.1, "max_n": 300, "action": "not passed by 300 entries: the rule set is replaced, not tuned", "label": "GO line"}
  ];
  /* PREREG-END */
  // decision_pack.HC41's tag and grade-label date (pinned with PREREG). The
  // checkpoints judge hc4-1 whatever cycle bot_rules.json names as current.
  const PREREG_COHORT = { tag: "hc4-1", grade_label_fixed: "2026-09-24" };

  // Python 3's round(x, nd): the EXACT decimal value of the double, ties to
  // even (CPython rounds through dtoa, then back to the nearest double).
  // decision_pack compares its ROUNDED averages with each line, so a mirror
  // that rounded any other way (toFixed sends an exact half up) could
  // disagree with it exactly on a line. toFixed(100) is the double's exact
  // expansion for every value this page meets (a double >= 2^-40 has fewer
  // than 100 fractional digits); the rounding is done on that string.
  function pyRound(x, nd) {
    if (typeof x !== "number" || !isFinite(x)) return x;
    const s = Math.abs(x).toFixed(100);
    const dot = s.indexOf(".");
    const keep = s.slice(0, dot) + s.slice(dot + 1, dot + 1 + nd);
    const rest = s.slice(dot + 1 + nd);
    const half = "5" + "0".repeat(rest.length - 1);
    // same-length digit strings compare as the numbers they spell
    const upward = rest > half || (rest === half && Number(keep[keep.length - 1]) % 2 === 1);
    const digits = (BigInt(keep) + (upward ? 1n : 0n)).toString().padStart(nd + 1, "0");
    const out = Number(digits.slice(0, digits.length - nd) + "." + digits.slice(digits.length - nd));
    return out === 0 ? 0 : (x < 0 ? -out : out);
  }
  // decision_pack's helpers, line for line. A rules close is a
  // MECHANICAL_EXITS reason after strip() + lower(), exactly as is_rules().
  const prR = (r) => (typeof r.realized_r === "number" && r.realized_r === r.realized_r ? r.realized_r : 0);
  const prIsRules = (r) => MECHANICAL_EXITS.includes(String(r.exit_reason || "").trim().toLowerCase());
  const prStr = (v) => (v == null ? "None" : String(v));
  const prDay = (r) => String(r.exit_date || "");
  function prStats(rows) {
    const vals = rows.map(prR);
    const n = vals.length;
    if (!n) return { n: 0, avg: null };
    const tot = vals.reduce((a, b) => a + b, 0);    // left to right from 0, as decision_pack stats() adds
    return { n, avg: pyRound(tot / n, 3) };
  }
  function prSelect(rows, spec) {
    if (spec === "all") return rows.slice();
    const i = spec.indexOf(":");
    const kind = i < 0 ? spec : spec.slice(0, i), val = i < 0 ? "" : spec.slice(i + 1);
    if (kind === "cell") return rows.filter((r) => `${prStr(r.timeframe)} ${prStr(r.entry_type)}` === val);
    if (kind === "cells") {
      const vals = val.split("|");
      return rows.filter((r) => vals.includes(`${prStr(r.timeframe)} ${prStr(r.entry_type)}`));
    }
    if (kind === "market") return rows.filter((r) => r.market === val);
    if (kind === "grade") return rows.filter((r) => r.grade === val
      && String(r.entry_date || "") >= PREREG_COHORT.grade_label_fixed);
    return [];
  }
  // A read at n: every close up to and including the day the n-th landed.
  function prRead(rows, n) {
    const dated = rows.slice().sort((a, b) => {
      const da = prDay(a), db = prDay(b);
      if (da !== db) return da < db ? -1 : 1;
      const sa = String(a.symbol || ""), sb = String(b.symbol || "");
      return sa < sb ? -1 : sa > sb ? 1 : 0;
    });
    if (dated.length < n) return null;
    const cutoff = prDay(dated[n - 1]);
    return { rows: dated.filter((r) => prDay(r) <= cutoff), cutoff };
  }
  function prTrips(pr, pool, rows, cutoff, line) {
    const s = prStats(rows);
    if (s.avg == null || s.avg > line) return { tripped: false, s, vs: null };
    if (!pr.versus) return { tripped: true, s, vs: null };
    const vs = prStats(prSelect(pool, pr.versus).filter((r) => prDay(r) <= cutoff));
    return { tripped: vs.avg != null && s.avg <= vs.avg - pr.gap, s, vs };
  }
  // decision_pack.cycle_of: an entry judges hc4-1 unless it names a cycle.
  const prCycle = (pr) => pr.cycle || PREREG_COHORT.tag;
  // decision_pack.read_mode / horizon_value / horizon_entries (NEXT100 #5,
  // set 3 Nov): hc4-2's lines read the cycle's first n ENTRIES, each at its
  // time-stop horizon -- a runner's `horizon` stamp R, else a rules close's
  // realised R; a row closed by hand before its horizon leaves the cohort.
  const prMode = (pr) => pr.read || "close";
  const prEntryDay = (r) => String(r.entry_date || "");
  const PR_HAND = "hand";
  function prHorizon(r, isOpen) {
    const h = r.horizon;
    if (h && typeof h === "object" && typeof h.r === "number" && isFinite(h.r) &&
        typeof h.day === "string" && h.day.length >= 10) return [h.r, h.day];
    if (isOpen) return null;
    if (!prIsRules(r)) return PR_HAND;
    return [prR(r), prDay(r)];
  }
  function prEntries(tag, closed, open) {
    const out = [];
    for (const [rows, isOpen] of [[closed || [], false], [open || [], true]]) {
      for (const r of rows) {
        if (!r || r.cycle !== tag) continue;
        const v = prHorizon(r, isOpen);
        if (v !== PR_HAND) out.push({ r, v });
      }
    }
    const key = (e) => [prEntryDay(e.r), String(e.r.opened_at || ""), String(e.r.symbol || "")];
    return out.sort((a, b) => {
      const x = key(a), y = key(b);
      for (let i = 0; i < 3; i++) if (x[i] !== y[i]) return x[i] < y[i] ? -1 : 1;
      return 0;
    });
  }
  // decision_pack.iso_week: "2026-W40" for an ISO date, null for anything else.
  function prIsoWeek(day) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(day || "").slice(0, 10));
    if (!m) return null;
    const y = Number(m[1]), mo = Number(m[2]), dd = Number(m[3]);
    const d = new Date(Date.UTC(y, mo - 1, dd));
    if (d.getUTCFullYear() !== y || d.getUTCMonth() !== mo - 1 || d.getUTCDate() !== dd) return null;
    d.setUTCDate(dd + 4 - (d.getUTCDay() || 7));            // the Thursday of the ISO week
    const wy = d.getUTCFullYear();
    const wk = Math.ceil(((d - Date.UTC(wy, 0, 1)) / 86400000 + 1) / 7);
    return `${wy}-W${String(wk).padStart(2, "0")}`;
  }
  // decision_pack._close_reader / _entry_reader: { now, read(n, line) }.
  function prCloseReader(pr, closed) {
    const pool = (closed || []).filter((r) => r && r.cycle === prCycle(pr) && prIsRules(r));
    const rows = prSelect(pool, pr.cohort);
    const now = prStats(rows);
    const read = (n, line) => {
      const got = prRead(rows, n);
      if (!got) return null;
      const t = prTrips(pr, pool, got.rows, got.cutoff, line);
      return { tripped: t.tripped, s: t.s, vs: t.vs, day: got.cutoff };
    };
    return { now: { n: now.n, avg: now.avg }, read };
  }
  function prEntryReader(pr, closed, open) {
    const ents = prEntries(prCycle(pr), closed, open);
    const val = new Map(ents.filter((e) => e.v != null).map((e) => [e.r, e.v]));
    const all = ents.map((e) => e.r);
    const rows = prSelect(all, pr.cohort);
    const vrows = pr.versus ? prSelect(all, pr.versus) : [];
    const statsOf = (rs) => prStats(rs.map((r) => ({ realized_r: val.get(r)[0] })));
    const read = (n, line) => {
      const cohort = rows.slice(0, n);
      if (cohort.length < n) return null;
      const last = prEntryDay(cohort[cohort.length - 1]);
      // paired by entry week (PR-20): the versus entries of the cohort's own ISO weeks
      const weeks = new Set(cohort.map((r) => prIsoWeek(prEntryDay(r))));
      const both = cohort.concat(vrows.filter((r) => (pr.pair === "week"
        ? weeks.has(prIsoWeek(prEntryDay(r))) : prEntryDay(r) <= last)));
      if (both.some((r) => !val.has(r))) return null;
      const day = both.reduce((m, r) => (val.get(r)[1] > m ? val.get(r)[1] : m), "");
      const s = statsOf(cohort);
      // no line (PR-20): the gap to the versus cohort alone decides
      if (s.avg == null || (line != null && s.avg > line)) return { tripped: false, s, vs: null, day };
      if (!pr.versus) return { tripped: true, s, vs: null, day };
      const vs = statsOf(both.slice(cohort.length));
      return { tripped: vs.avg != null && s.avg <= vs.avg - pr.gap, s, vs, day };
    };
    const valued = rows.filter((r) => val.has(r));
    const now = statsOf(valued);
    return { now: { n: now.n, avg: now.avg, entries: rows.length, rows }, read };
  }
  // decision_pack.vetoes / veto_reason (PR-1, set 3 Nov): a first-read trip
  // holds for ONE final re-read at then.min_n with then.line. The words are
  // decision_pack's, character for character (the shared cases compare them).
  const prVetoes = (pr) => !!(pr.veto && typeof pr.veto === "object" && pr.veto.replay_avg >= pr.veto.min_avg);
  const prSigned = (x, nd) => `${x >= 0 ? "+" : ""}${pyRound(x, nd).toFixed(nd)}`;
  function prVetoReason(pr, unit, final) {
    const v = pr.veto, then = pr.then;
    if (final) return `final re-read at ${then.min_n} ${unit} after the replay veto (line ${prSigned(then.line, 2)}R; no second veto)`;
    return `replay veto: ${v.source} (read ${v.read_on}) has the cohort at ${prSigned(v.replay_avg, 3)}R a trade over ${v.replay_n}, `
      + `at or over ${prSigned(v.min_avg, 2)}R, so the trip holds for one final re-read at ${then.min_n} ${unit} with the line at ${prSigned(then.line, 2)}R`;
  }
  // decision_pack.utc_today / deadline_n (PR-19): the UTC date, asked only
  // whether a line's deadline has passed; and how many entries its first read
  // takes -- min_n, or the entries dated up to the deadline once that has
  // passed (null when they are under deadline_min_n: NO READ).
  const prUtcDay = () => new Date().toISOString().slice(0, 10);
  const PR_NO_READ = "cannot be read live, decide from the replay";
  function prDeadlineN(pr, rows, day) {
    const by = rows.filter((r) => prEntryDay(r) <= pr.deadline).length;
    if (by >= pr.min_n || day <= pr.deadline) return [pr.min_n, by];
    return [by >= pr.deadline_min_n ? by : null, by];
  }
  // decision_pack.evaluate: NOT DUE, TRIPPED, CLEAR or HOLD (a deadline line
  // can also read NO READ). `day` is read only by a deadline line.
  function prEvaluate(pr, closed, open, day) {
    const entry = prMode(pr) === "entry";
    const rd = entry ? prEntryReader(pr, closed, open) : prCloseReader(pr, closed);
    const out = { id: pr.id, n: rd.now.n, avg: rd.now.avg, min_n: pr.min_n };
    if (entry) out.entries = rd.now.entries;
    let n1 = pr.min_n;
    if ("deadline" in pr) {
      const [n, by] = prDeadlineN(pr, rd.now.rows, day || prUtcDay());
      if (n == null) return Object.assign(out, { verdict: "NO READ", by_deadline: by, reason: PR_NO_READ });
      n1 = n;
    }
    const first = rd.read(n1, pr.line);
    if (!first) { out.verdict = "NOT DUE"; return out; }
    const put = (x) => Object.assign(out, { read_on: x.day, read_n: x.s.n, read_avg: x.s.avg,
                                            versus_avg: x.vs ? x.vs.avg : null });
    put(first);
    const then = pr.then;
    if (first.tripped) {
      if (!prVetoes(pr)) { out.verdict = "TRIPPED"; return out; }
      const unit = entry ? "entries" : "closes";
      const again = rd.read(then.min_n, then.line);
      if (!again) return Object.assign(out, { verdict: "HOLD", reason: prVetoReason(pr, unit, false) });
      put(again);
      return Object.assign(out, { second: true, verdict: again.tripped ? "TRIPPED" : "CLEAR",
                                  reason: prVetoReason(pr, unit, true) });
    }
    if ("pass" in pr && first.s.avg >= pr.pass) { out.verdict = "CLEAR"; return out; }
    const second = then ? rd.read(then.min_n, then.line) : null;
    if (!then) out.verdict = "CLEAR";
    else if (!second) out.verdict = "HOLD";
    else {
      put(second);
      Object.assign(out, { second: true, verdict: second.tripped ? "TRIPPED" : "CLEAR" });
    }
    return out;
  }

  // decision_pack.week_groups / week_se / evaluate_go (PR-21, the GO line).
  // prFsum is CPython's sum() over floats (3.12 on: Neumaier's compensated
  // sum), because alert_edge_report.clustered_se, the one home of the
  // week-clustered SE, adds with it; prClusteredSe is that function.
  function prFsum(xs) {
    let s = 0, c = 0;
    for (const x of xs) {
      const t = s + x;
      c += Math.abs(s) >= Math.abs(x) ? (s - t) + x : (x - t) + s;
      s = t;
    }
    return c && isFinite(c) ? s + c : s;
  }
  function prClusteredSe(groups) {
    const gs = groups.filter((g) => g.length);
    const n = gs.reduce((a, g) => a + g.length, 0), k = gs.length;
    if (k < 2) return NaN;
    const mean = prFsum(gs.map((g) => prFsum(g))) / n;
    return Math.sqrt(k / (k - 1) * prFsum(gs.map((g) => prFsum(g.map((v) => v - mean)) ** 2))) / n;
  }
  const PR_MARKETS = ["asx", "nasdaq", "crypto"];
  function prEvaluateGo(pr, closed, open) {
    const ents = prEntries(prCycle(pr), closed, open);
    const val = new Map(ents.filter((e) => e.v != null).map((e) => [e.r, e.v]));
    const rows = prSelect(ents.map((e) => e.r), pr.cohort);
    const weeksOf = (rs) => new Set(rs.map((r) => prIsoWeek(prEntryDay(r)))).size;
    const statsOf = (rs) => prStats(rs.map((r) => ({ realized_r: val.get(r)[0] })));
    const out = { id: pr.id, n: rows.filter((r) => val.has(r)).length, entries: rows.length,
                  weeks: weeksOf(rows), min_n: pr.min_n };
    const read = (n) => {
      const cohort = rows.slice(0, n);
      if (cohort.length < n || cohort.some((r) => !val.has(r))) return null;
      const s = statsOf(cohort);
      const by = new Map();
      for (const r of cohort) {
        const w = prIsoWeek(prEntryDay(r));
        if (!by.has(w)) by.set(w, []);
        by.get(w).push(val.get(r)[0]);
      }
      const raw = prClusteredSe([...by.values()]);
      const se = isFinite(raw) ? raw : null;
      let tot = 0;
      for (const r of cohort) tot += val.get(r)[0];
      const lower = se != null ? pyRound(tot / n - pr.se_mult * se, 3) : null;
      const by_market = {};
      for (const m of PR_MARKETS) by_market[m] = statsOf(cohort.filter((r) => r.market === m));
      const under = PR_MARKETS.filter((m) => by_market[m].n >= pr.market_min_n && by_market[m].avg < pr.market_floor);
      const weeks = weeksOf(cohort);
      return { passed: weeks >= pr.min_weeks && lower != null && lower > 0 && !under.length,
               day: cohort.reduce((m, r) => (val.get(r)[1] > m ? val.get(r)[1] : m), ""),
               s, se: se != null ? pyRound(se, 3) : null, lower, weeks, by_market, under };
    };
    const put = (x) => Object.assign(out, { read_on: x.day, read_n: x.s.n, read_avg: x.s.avg, read_se: x.se,
      read_weeks: x.weeks, lower: x.lower, by_market: x.by_market, under: x.under });
    let n1 = null;
    for (let n = pr.min_n; n <= Math.min(rows.length, pr.max_n); n++) {
      if (weeksOf(rows.slice(0, n)) >= pr.min_weeks) { n1 = n; break; }
    }
    if (n1 == null && rows.length >= pr.max_n) n1 = pr.max_n;
    const first = n1 != null ? read(n1) : null;
    if (!first) { out.verdict = "NOT DUE"; return out; }
    put(first);
    if (first.passed) { out.verdict = "PASS"; return out; }
    if (n1 === pr.max_n) { out.verdict = "NOT PASSED"; return out; }
    const last = read(pr.max_n);
    if (!last) { out.verdict = "HOLD"; return out; }
    put(last);
    return Object.assign(out, { second: true, verdict: last.passed ? "PASS" : "NOT PASSED" });
  }

  // decision_pack.whatif_d14 / evaluate_shadow (PR-16, hc4-2): the day-14
  // cut's R for a closed row, and the once-only read of cut vs rules per
  // market. Same rounding as Python: round(x, 4) per row, round(gain, 3).
  const SHADOW_MARKETS = ["asx", "nasdaq"];
  function prWhatifD14(r, floor) {
    const d = r.d14;
    if (d && typeof d === "object" && !d.tp1_hit && typeof d.mfe_r === "number" && d.mfe_r < floor
        && typeof d.r === "number") {
      return pyRound(d.r - (Number(r.cost_r) || 0), 4);
    }
    return prR(r);
  }
  function prEvaluateShadow(pr, closed) {
    const pool = (closed || []).filter((r) => r && r.cycle === prCycle(pr) && prIsRules(r));
    const out = { id: pr.id, n: pool.length, min_n: pr.min_n };
    const first = prRead(pool, pr.min_n);
    if (!first) { out.verdict = "NOT DUE"; return out; }
    const by = {};
    for (const m of SHADOW_MARKETS) {
      const rows = first.rows.filter((r) => r.market === m);
      const rules = prStats(rows);
      const cut = prStats(rows.map((r) => ({ realized_r: prWhatifD14(r, pr.floor) })));
      const gain = rules.avg != null && cut.avg != null ? pyRound(cut.avg - rules.avg, 3) : null;
      by[m] = { n: rules.n, rules_avg: rules.avg, cut_avg: cut.avg, gain };
    }
    const passed = SHADOW_MARKETS.every((m) => by[m].gain != null && by[m].gain >= pr.min_gain);
    Object.assign(out, { read_on: first.cutoff, read_n: first.rows.length, by_market: by,
                         verdict: passed ? "TRIPPED" : "CLEAR" });
    return out;
  }

  // decision_pack.out_of_reach: what to say of a line whose cycle ended with
  // too few rows for the read it waits for ("" for any other line).
  function prOutOfReach(pr, verdict, closed, open) {
    const tag = prCycle(pr), entry = prMode(pr) === "entry";
    const due = verdict === "NOT DUE" ? pr : verdict === "HOLD" ? pr.then : null;
    if (!due || tag === LIVE_CYCLE) return "";
    const mine = (r) => r && r.cycle === tag;
    const rows = entry ? prEntries(tag, closed, open).map((e) => e.r)
      : (closed || []).filter((r) => mine(r) && prIsRules(r)).concat((open || []).filter(mine));
    const most = prSelect(rows, pr.cohort || "all").length;
    if (!rows.length || most >= due.min_n) return "";
    return `at most ${most} of the ${due.min_n} ${entry ? "entries" : "closes"} its next read needs: ${tag} has ended, `
      + `so the verdict stays ${verdict}`;
  }

  const OFF_BOOK = { replay: "the decision replay", rosters: "the A+ rosters", forward: "Ignition's forward test" };
  const prDate = (iso) => (iso ? new Date(iso + "T00:00:00Z").toLocaleDateString(undefined,
    { day: "numeric", month: "short", timeZone: "UTC" }) : "");
  // When each cycle's register was frozen (display only; decision_pack's own
  // comments carry the dates).
  const PREREG_FROZEN = { "hc4-1": "14 Oct", "hc4-2": "2 Nov", "hc4-4": "24 Dec" };
  // One fold per cycle, newest first; a cycle's fold appears once a row
  // carries its tag (hc4-1's keeps reading as its open rows close).
  function checkpointLine(d) {
    const cycles = [];
    for (const p of PREREG) if (!cycles.includes(prCycle(p))) cycles.push(prCycle(p));
    const folds = cycles.slice().reverse().map((tag) => checkpointFold(d, tag)).join("");
    return folds ? `<div class="jr-pr" id="bot-pr">${folds}</div>` : "";
  }
  // `day` (ISO) is handed to the one line that has a deadline (PR-19); left
  // out, that line asks the clock for the UTC date.
  function checkpointFold(d, tag, day) {
    const tagged = (r) => r && r.cycle === tag;
    if (!((d && d.open) || []).some(tagged) && !((d && d.closed) || []).some(tagged)) return "";
    const fmt = (x) => (x == null ? "—" : `${x >= 0 ? "+" : ""}${x.toFixed(2)}R`);
    const vCls = { "TRIPPED": "pr-trip", "HOLD": "pr-hold", "CLEAR": "pr-clear", "NOT DUE": "pr-wait",
                   "NO READ": "pr-wait", "PASS": "pr-clear", "NOT PASSED": "pr-trip" };
    const mine = PREREG.filter((p) => prCycle(p) === tag);
    const onBook = (p) => p.kind === "live" || p.kind === "shadow" || p.kind === "go";
    const judged = mine.filter(onBook)
      .map((p) => [p, p.kind === "shadow" ? prEvaluateShadow(p, d.closed)
        : p.kind === "go" ? prEvaluateGo(p, d.closed, d.open) : prEvaluate(p, d.closed, d.open, day)]);
    const off = mine.filter((p) => !onBook(p));
    const vsName = (p) => String(p.versus || "").split(":").pop().toUpperCase();
    // An entry-cohort line (hc4-2, NEXT100 #5) counts entries, a close-order
    // line closes; a trip the replay veto holds waits for its final re-read.
    const byEntry = (p) => prMode(p) === "entry";
    const got = (p, v) => (byEntry(p) ? v.entries : v.n);
    // What an entry-cohort line waits for: its first n entries at their time-stop
    // horizon. How many of them are in, and how many are there (decision_pack
    // entry_wait). A held line counted every entry taken instead, so PR-12
    // read "2nd read 51/40", overdue, with 22 of the 40 at day 29.
    const horizonDay = MAX_HOLD_DAYS + 1;
    const cohortAt = (p, n) => {
      const ents = prEntries(tag, d.closed, d.open);
      const there = new Set(ents.filter((e) => e.v != null).map((e) => e.r));
      const all = ents.map((e) => e.r), first = prSelect(all, p.cohort).slice(0, n);
      const at = (rows) => rows.filter((r) => there.has(r)).length;
      // a two-sided line waits for the other side's entries up to the same day
      // too (prEntryReader): an ASX row gets there a session before NASDAQ's
      const last = first.length === n ? prEntryDay(first[n - 1]) : "";
      const wks = new Set(first.map((r) => prIsoWeek(prEntryDay(r))));
      const vs = last && p.versus ? prSelect(all, p.versus).filter((r) => (p.pair === "week"
        ? wks.has(prIsoWeek(prEntryDay(r))) : prEntryDay(r) <= last)) : [];
      return { entered: first.length, there: at(first),
        vs: vs.length ? `and ${at(vs)} of the ${vs.length} ${vsName(p)} entries over the same ${p.pair === "week" ? "weeks" : "days"}` : "" };
    };
    const over = (p, v) => prOutOfReach(p, v.verdict, d.closed, d.open);
    const status = (p, v) => (over(p, v) ? "cycle ended"
      : p.kind === "go" ? (v.verdict === "NOT DUE" ? `${Math.min(v.entries, p.min_n)}/${p.min_n} in`
        : v.verdict === "HOLD" ? `final read ${Math.min(v.n, p.max_n)}/${p.max_n} at day ${horizonDay}` : "")
      : v.verdict === "NOT DUE" ? `${Math.min(got(p, v), p.min_n)}/${p.min_n}${byEntry(p) ? " in" : ""}`
      : v.verdict === "HOLD" && p.then ? `${v.reason ? "re-read" : "2nd read"} `
        + (byEntry(p) ? `${cohortAt(p, p.then.min_n).there}/${p.then.min_n} at day ${horizonDay}` : `${got(p, v)}/${p.then.min_n}`) : "");
    const summary = judged.map(([p, v]) =>
      `<span class="pr-cell">${esc(p.id)} <b class="${vCls[v.verdict]}">${esc(v.verdict)}</b>` +
      `${status(p, v) ? ` <span class="pr-n">${esc(status(p, v))}</span>` : ""}</span>`).join("") +
      (off.length ? `<span class="pr-cell pr-offbook">${esc(off.map((p) => p.id).join(" · "))} off the book</span>` : "");
    const goBar = (p) => `PASS needs the average R, less ${p.se_mult} standard errors taken from entry weeks, above 0, `
      + `over ${p.min_weeks} or more entry weeks, and no market with ${p.market_min_n} or more entries under ${fmt(p.market_floor)}`;
    const readText = (p, v) => {
      const ended = over(p, v);
      if (p.kind === "go") {
        if (v.verdict === "NOT DUE") {
          return `${v.entries} of the first ${p.min_n} entries in, ${v.n} at their day-${horizonDay} horizon, `
            + `over ${v.weeks} entry week${v.weeks === 1 ? "" : "s"} · ${goBar(p)} · `
            + (ended || `read once at ${p.min_n} entries over ${p.min_weeks} or more entry weeks, and once more at ${p.max_n}`);
        }
        const low = v.lower == null ? "—" : fmt(v.lower);
        let s = `read ${prDate(v.read_on)}: ${fmt(v.read_avg)} over ${v.read_n} entries at their horizon, `
          + `${v.read_weeks} entry weeks, standard error ${v.read_se == null ? "—" : v.read_se.toFixed(2) + "R"}, `
          + `average less ${p.se_mult} errors ${low}`;
        if (v.under.length) s += ` · under ${fmt(p.market_floor)}: ${v.under.map((m) => m.toUpperCase()).join(", ")}`;
        s += ` · ${goBar(p)}`;
        if (ended) s += ` · ${ended}`;
        else if (v.verdict === "HOLD") s += ` · final read once the first ${p.max_n} entries are at day ${horizonDay} (${v.n} now)`;
        return s;
      }
      if (v.verdict === "NO READ") {
        return `${v.by_deadline} entries by ${prDate(p.deadline)}, under the ${p.deadline_min_n} a read needs · ${v.reason}`;
      }
      if (v.verdict === "NOT DUE" && byEntry(p)) {
        const c = cohortAt(p, p.min_n);
        return `${c.entered} of the first ${p.min_n} entries in, ${c.there}`
          + ` at their day-${horizonDay} horizon${c.vs ? ` (${c.vs})` : ""} · `
          + (ended || `read once ${c.vs ? "all" : `the first ${p.min_n} all`} are`)
          + (p.deadline && !ended ? `, or on the entries taken by ${prDate(p.deadline)} if that comes first (under ${p.deadline_min_n} by then: ${PR_NO_READ})` : "");
      }
      if (v.verdict === "NOT DUE") return `${v.n} of ${p.min_n} rules closes so far${ended ? ` · ${ended}` : ""}`;
      if (p.kind === "shadow") {
        return `read ${prDate(v.read_on)} over ${v.read_n} closes: ` + SHADOW_MARKETS.map((m) => {
          const b = v.by_market[m];
          return `${m.toUpperCase()} rules ${fmt(b.rules_avg)} vs cut ${fmt(b.cut_avg)}`;
        }).join(" · ") + ` · the cut must win by +${p.min_gain.toFixed(2)}R in each`;
      }
      let s = `read ${prDate(v.read_on)}: ${fmt(v.read_avg)} over ${v.read_n} ${byEntry(p) ? "entries at their horizon" : "closes"}`;
      if (v.versus_avg != null) s += ` vs ${vsName(p)} ${fmt(v.versus_avg)}`;
      const line = v.second ? p.then.line : p.line;
      s += line == null ? ` · trips ${p.gap.toFixed(2)}R or more below ${vsName(p)}`
        : ` · line ${fmt(line)}${p.versus ? ` and ${p.gap.toFixed(2)}R below ${vsName(p)}` : ""}`;
      if (v.reason) s += ` · ${v.reason}`;
      if (ended) s += ` · ${ended}`;
      else if (v.verdict === "HOLD" && p.then) {
        const c = byEntry(p) ? cohortAt(p, p.then.min_n) : { there: got(p, v) };
        const now = `(${c.there} now${c.vs ? `, ${c.vs}` : ""})`;
        s += v.reason ? ` ${now}`
          : byEntry(p) ? ` · second read once the first ${p.then.min_n} entries are at day ${horizonDay} ${now}`
          : ` · second read at ${p.then.min_n} closes ${now}`;
      }
      return s;
    };
    // A line whose answer the rules already carry says so (PR-1 and PR-12: the
    // 3D reclaim left the entry cells with hc4-3 on 22 Dec 2026, and both went
    // on asking for it). Read off the cells bot_rules.json publishes, so the
    // next cell dropped needs no edit here; display only, the register's own
    // words and verdicts stay as frozen.
    const alreadyDone = (p) => String(p.cohort || "").startsWith("cell:")
      && !ENTRY_CELLS.some(([tf, et]) => p.cohort === `cell:${tf} ${et}`);
    const judgedItems = judged.map(([p, v]) =>
      `<li><span class="pr-id">${esc(p.id)}</span><span class="pr-what">${esc(p.label)}</span>` +
      `<b class="pr-v ${vCls[v.verdict]}">${esc(v.verdict)}</b>` +
      `<span class="pr-read">${esc(readText(p, v))}</span>` +
      `<span class="pr-act">${p.kind === "go" ? "Written down" : "Pre-registered response"}: ${esc(p.action)}` +
      `${alreadyDone(p) ? " · already done: the live cycle no longer trades this setup" : ""}</span></li>`).join("");
    const offItems = off.map((p) =>
      `<li><span class="pr-id">${esc(p.id)}</span><span class="pr-what">${esc(p.label)}</span>` +
      `<span class="pr-v pr-wait">off the book</span>` +
      `<span class="pr-read">decided by ${esc(OFF_BOOK[p.kind] || p.kind)}, not by closes</span>` +
      `<span class="pr-act">${esc(p.action)}</span></li>`).join("");
    const frozen = PREREG_FROZEN[tag] || "";
    const howRead = mine.some(byEntry)
      ? `Each live line is read once, over the cycle's first n ${esc(tag)} entries, on the day the last of them reaches its time-stop horizon (set 3 Nov) - never as a rolling number.`
      : `Each is read once, on the day its n-th ${esc(tag)} rules close lands - never as a rolling number.`;
    return `<details class="jr-pr-fold" data-cycle="${esc(tag)}"><summary title="The checkpoints the owner's decision pack froze${frozen ? ` on ${esc(frozen)}` : ""} (docs/DECISIONS_2026-10-14.md). ${howRead} Mirrors scripts/decision_pack.py.">` +
        `📋 ${esc(tag)} checkpoints${frozen ? ` <span class="pr-frozen">frozen ${esc(frozen)}</span>` : ""}${summary}</summary>` +
        `<ul class="jr-pr-list">${judgedItems}${offItems}</ul>` +
        `<p class="jr-pr-note">A verdict is the frozen line's. Before acting on a trip the register's replay veto is read: ` +
        `if the decision replay shows the same cohort at +0.05R a trade or better (stocks, with the time stop), it holds for one more read at the line's second n, and that read is final (PR-1: re-read at 40 closes, set 3 Nov).</p>` +
      `</details>`;
  }

  // THE CYCLE SWITCH (the owner's "20 more" #15, 2 Nov): the record tiles,
  // the equity curve and the closed trades for one cycle or for all of them,
  // so a new cycle's record is not read through the old one's. The cycle
  // lines, checkpoints and the rules-vs-hand chart above stay whole.
  // Finding #38 (22 Dec): with nothing saved the page opens on the LIVE cycle
  // (bot_rules.json cycle_tag), which has a pill before its first fill; "All"
  // stays one tap away. The choice is a per-viewer convenience (localStorage,
  // try/catch) and a saved one wins while the switch still offers it.
  // cycleSaved is what this viewer picked ("" = nothing); cycleView is the
  // view in force, resolved by cyclePick on every paint because the live
  // cycle arrives with the rules file and the book's cycles with the book.
  const CYC_KEY = "gbs:jr-cycle";
  let cycleSaved = "";
  try { cycleSaved = localStorage.getItem(CYC_KEY) || ""; } catch (_) { /* private window */ }
  let cycleView = "all";
  function cyclesIn(d) {
    const first = {};
    for (const r of [...(d.closed || []), ...(d.open || [])]) {
      if (!r || !r.cycle) continue;
      const e = String(r.entry_date || "");
      if (!(r.cycle in first) || e < first[r.cycle]) first[r.cycle] = e;
    }
    return Object.keys(first).sort((a, b) => (first[a] < first[b] ? -1 : 1));
  }
  // The pills: the book's cycles oldest first, then the live cycle when no
  // row carries it yet.
  function cycleTags(d) {
    const tags = cyclesIn(d);
    if (LIVE_CYCLE && !tags.includes(LIVE_CYCLE)) tags.push(LIVE_CYCLE);
    return tags;
  }
  function cyclePick(d) {
    const tags = cycleTags(d);
    // An empty book has nothing to narrow: no switch, every row in view.
    if (!((d.closed || []).length + (d.open || []).length)) { cycleView = "all"; return ""; }
    cycleView = cycleSaved === "all" || tags.includes(cycleSaved) ? cycleSaved : LIVE_CYCLE;
    const btn = (v, label) => `<button type="button" class="jr-cyc-b${cycleView === v ? " is-on" : ""}" ` +
      `data-cyc="${esc(v)}" aria-pressed="${cycleView === v}">${esc(label)}</button>`;
    return `<span class="jr-cyc" role="group" aria-label="Show one cycle">` +
      btn("all", "All") + tags.map((t) => btn(t, t === LIVE_CYCLE ? `${t} · live` : t)).join("") + `</span>`;
  }
  const inView = (rows) => cycleView === "all" ? rows : rows.filter((r) => r && r.cycle === cycleView);
  // A pill was tapped. The live cycle IS the default, so picking it clears
  // the saved choice: the page then follows the next cycle when this one ends
  // instead of staying on an ended one. "All" or an older cycle is a choice
  // and is kept.
  function pickCycle(pick) {
    cycleSaved = pick === LIVE_CYCLE ? "" : pick;
    try {
      if (cycleSaved) localStorage.setItem(CYC_KEY, cycleSaved); else localStorage.removeItem(CYC_KEY);
    } catch (_) { /* per-viewer only */ }
    renderSide("bot", true);
  }

  // THE RECORD the tiles print (finding #38, 22 Dec): the view's closes the
  // RULES made, the hand closes kept apart, and beside the rules figure the
  // same closes plus every open row at its mark. decision_pack's maths through
  // its line-for-line mirrors: a rules close is prIsRules, a close is worth
  // prR, an open row its booked + open R (decision_pack.open_r: realized_r +
  // unreal_r, a non-number 0), and every total is added left to right.
  const openRowR = (r) => prR(r) + (typeof r.unreal_r === "number" && r.unreal_r === r.unreal_r ? r.unreal_r : 0);
  function viewRecord(d) {
    const closed = ((d && d.closed) || []).filter(Boolean), open = ((d && d.open) || []).filter(Boolean);
    const rules = closed.filter(prIsRules), hand = closed.filter((r) => !prIsRules(r));
    const add = (vals) => vals.reduce((a, b) => a + b, 0);
    const rulesR = add(rules.map(prR)), handR = add(hand.map(prR));
    const withOpenR = add(rules.map(prR).concat(open.map(openRowR)));
    const n = rules.length + open.length;
    return {
      rules, nRules: rules.length, rulesR, rulesAvg: rules.length ? rulesR / rules.length : null,
      wins: rules.filter((r) => prR(r) > 0).length,
      hand, nHand: hand.length, handR, handAvg: hand.length ? handR / hand.length : null,
      nOpen: open.length, withOpenN: n, withOpenR, withOpenAvg: n ? withOpenR / n : null,
    };
  }
  // The open rows by the cycle that took them, newest cycle first, and (unless
  // `tail` is false) the live cycle named even at none: the open book is not
  // the live cycle's until its rows have turned over. "" when no open row
  // carries a cycle: there is no mix to state.
  function openMix(open, tail) {
    const rows = (open || []).filter(Boolean);
    const n = {};
    for (const r of rows) { const k = r.cycle ? String(r.cycle) : ""; n[k] = (n[k] || 0) + 1; }
    const parts = cyclesIn({ open: rows }).reverse().map((t) => `${n[t]} ${t}`);
    if (!parts.length) return "";
    if (n[""]) parts.push(`${n[""]} untagged`);
    if (tail !== false && LIVE_CYCLE && !n[LIVE_CYCLE]) parts.push(`none ${LIVE_CYCLE}`);
    return parts.join(" · ");
  }

  // `viewOnly` = a cycle pill was tapped: redraw what follows the chosen cycle
  // (the pills, the record and its note, the curve, the closed list) and leave
  // what reads the whole book as it is (the boards above the tiles, the
  // rules-v-hand chart, the open table and its folds).
  function renderSide(side, viewOnly) {
    const d0 = state[side], pre = side;
    // The switch is resolved BEFORE the rows are narrowed: cyclePick settles
    // which view is in force (a saved choice, else the live cycle).
    const pickHTML = side === "bot" ? cyclePick(d0) : "";
    // The bot side reads through the cycle switch; the record, the curve and
    // the closed table below see only the chosen cycle.
    const d = side === "bot" ? { ...d0, closed: inView(d0.closed || []), open: inView(d0.open || []) } : d0;
    if (side === "bot") {
      const pick = $("#bot-cycle-pick") || (() => {
        const hd = document.querySelector("#sec-bot .side-hd");
        if (!hd) return null;
        hd.insertAdjacentHTML("beforeend", `<span id="bot-cycle-pick"></span>`);
        return $("#bot-cycle-pick");
      })();
      if (pick) pick.innerHTML = pickHTML;
    }
    // The record is the RULES' closes of the view (finding #38): the tiles
    // and the curve read them alone, and the hand closes print apart.
    const rec = viewRecord(d);
    const s = stats(rec.rules, d.open.length);
    const tiles = $("#" + pre + "-stats"), noteEl = $("#" + pre + "-rec");
    if (rec.nRules + rec.nHand + rec.nOpen || cycleView === "all") statCards(tiles, s, rec);
    else tiles.innerHTML = recordEmpty(cycleView, openMix(d0.open, false));
    if (noteEl) noteEl.innerHTML = d0.open.length || d0.closed.length ? recordNote(rec, d0, cycleView) : "";
    if (side === "bot" && !viewOnly) {
      const host = $("#bot-stats");
      // The checkpoint folds and the old cycle's list of exits keep their
      // open/shut state across the 3-minute repaint: a re-render must not snap
      // shut what the owner is reading.
      const w3Open = !!document.querySelector("#bot-w3 details[open]");
      document.querySelectorAll("#bot-w3, #bot-hc").forEach((el) => el.remove());
      const prOpen = [...document.querySelectorAll("#bot-pr details[open]")].map((f) => f.dataset.cycle);
      document.querySelectorAll("#bot-pr").forEach((el) => el.remove());
      // The current cycle first, its checkpoints, then the ended cycle
      // (REFINE200 #37/#194; owner item 6).
      if (host) host.insertAdjacentHTML("beforebegin", cycleLine(d0));
      if (host) host.insertAdjacentHTML("beforebegin", checkpointLine(d0));
      for (const f of document.querySelectorAll("#bot-pr details")) if (prOpen.includes(f.dataset.cycle)) f.open = true;
      if (host) host.insertAdjacentHTML("beforebegin", w3Line(d0));
      if (w3Open) document.querySelectorAll("#bot-w3 details").forEach((f) => { f.open = true; });
      renderTide();
    }
    // The same rules closes as the tiles, in the same exit order, so the Max
    // drawdown tile and this curve cannot describe different sets (TOP100 #30).
    drawEquity(pre + "-equity", series(rec.rules), cycleView === "all" ? "" : cycleView);
    if (!viewOnly) {
      if (side === "bot") drawRulesHand("bot-rchart", d0);
      paintOpen(side);
    }
    // So does the closed list: until 22 Dec 2026 the repaint folded it and threw
    // whoever was reading it up the page, every three minutes. A tap on another
    // cycle starts it shut, because that is another list.
    const box = $("#" + pre + "-closed");
    const wasOpen = !viewOnly && !!box.querySelector(".jr-closed-wrap.is-open");
    box.innerHTML = deciderHTML(d.closed) + closedRows(d.closed, side);
    if (wasOpen) foldClosed(box.querySelector("[data-more]"), true);
    $("#" + pre + "-open-n").textContent = d0.open.length ? `(${d0.open.length})` : "";
    $("#" + pre + "-closed-n").textContent = d.closed.length ? `(${d.closed.length})` : "";
    return s;
  }


  // ── Edge headline card (UX top-10 #8, 2026-07-26) ─────────────────────────
  // The best setup the bot trades NOW, over the rules' closes of every cycle,
  // plus a caution line when another readable one is bleeding. One number,
  // zero new data. Lives in the Performance fold. (The full edge/lens tracker
  // TABLES left journal.html on 2026-09-21 and their renderers were deleted
  // 2026-10-14, REFINE200 WP16; pinned in test/hygiene.test.js.)
  //
  // Until 22 Dec 2026 it read every close, hand closes too, in every setup
  // ever traded, from 4 closes: it headed "What's working" with Daily reclaim,
  // which the rules closed at -0.61R a trade and the bot no longer takes. Now
  // a setup is read from CELL_MIN_N closes -- the count at which the
  // register first reads a cell, and the "~20 per cell" the System page says this
  // card needs -- anything short of that is named as too few to read, and
  // "working" is only ever said of an average above zero.
  const CELL_MIN_N = Math.min(...PREREG.filter((p) => String(p.cohort || "").startsWith("cell:")).map((p) => p.min_n));
  function edgeHTML(closed, cells) {
    const all = cells.map(([tf, et]) => ({ tf, et, key: `${TF_NAME[tf] || tf} ${et}`, n: 0, wins: 0, sumR: 0 }));
    for (const t of closed || []) {
      if (!t || typeof t.realized_r !== "number" || !isMechanical(t)) continue;
      const c = all.find((x) => x.tf === String(t.timeframe || "").toUpperCase()
        && x.et === String(entryTypeOf(t) || "").toLowerCase());
      if (!c) continue;
      c.n += 1; c.sumR += t.realized_r; if (t.realized_r > 0) c.wins += 1;
    }
    if (!all.some((c) => c.n)) return "";
    const avg = (c) => c.sumR / c.n;
    const read = all.filter((c) => c.n >= CELL_MIN_N).sort((a, b) => avg(b) - avg(a));
    const few = all.filter((c) => c.n < CELL_MIN_N).map((c) => `${c.key} (${c.n})`).join(", ");
    const lbl = (words) => `<span class="jr-ec-lbl" title="The rules' closes only, every cycle, in the setups the bot trades now. A setup is read from ${CELL_MIN_N} closes.">${words}</span>`;
    if (!read.length) return lbl("Too few closes to read a setup") + `<span class="jr-ec-sub">${esc(few)} of ${CELL_MIN_N} each</span>`;
    const best = read[0], worst = read[read.length - 1];
    return lbl(+avg(best).toFixed(2) > 0 ? "📈 What's working" : "No setup is ahead yet") +
      `<span class="jr-ec-cell">${esc(best.key)}</span>` +
      `<b class="jr-ec-r ${rcls(avg(best))}">${rfmt(avg(best))} avg</b>` +
      `<span class="jr-ec-sub">${Math.round(100 * best.wins / best.n)}% win · ${best.n} rules closes` +
        `${few ? ` · too few to read: ${esc(few)}` : ""}</span>` +
      (worst !== best && avg(worst) < -0.2
        ? `<span class="jr-ec-warn">⚠ leaking: ${esc(worst.key)} ${rfmt(avg(worst))} over ${worst.n}</span>` : "");
  }
  function renderEdgeCard() {
    const box = $("#jr-edge-card");
    if (!box) return;
    box.innerHTML = edgeHTML(state.bot.closed, ENTRY_CELLS);
    box.hidden = !box.innerHTML;
  }

  // UI100 #62 (2026-10-20): the "Claude · new positions" box (every position
  // opened in the last 7 days, newest first) was removed — it repeated the top
  // of the Open positions table, which now sits straight under the hero and
  // opens newest first.

  // HOW OLD THE MARKS ARE, for each market that holds a position (22 Dec 2026).
  // The headline and the book card printed the combined book's updated_at,
  // which the hourly crypto run rewrites whatever it marked: "marked 26m ago"
  // over 59 stock rows last marked 7 and 16 hours earlier. Each market's own
  // prices file says when it was last scanned, and the book's stamp caps it:
  // a book that has not refreshed holds no newer mark. With no prices file
  // read yet the book's stamp is all there is, and is named as that.
  //
  // `text` names each market (the book card's note, and the headline's title);
  // `span` is the newest and the oldest of the same ages for the headline,
  // whose line journal.css reserves to the pixel: the three names wrapped it
  // onto one more line on every phone, and the page jumped when it landed.
  //
  // `late` is the amber, and only for what has no closing bell to excuse it:
  // the book itself (rewritten every hour of every day) and crypto's marks,
  // past MARK_LATE_MIN. An old stock mark is normal while its market is shut,
  // so it is never amber here; the status lamp judges a stopped stock scan, in
  // session hours.
  const MARK_LATE_MIN = 120;
  function marksAge(open, now) {
    const min = (ms) => (isFinite(ms) ? Math.max(0, Math.round((now - ms) / 60000)) : null);
    const say = (m) => (m < 60 ? `${m}m` : m < 2880 ? `${Math.round(m / 60)}h` : `${Math.round(m / 1440)}d`);
    const book = min(Date.parse(state.bot.updated_at || ""));
    const known = [], unknown = [];
    for (const [mkt, name] of [["asx", "ASX"], ["nasdaq", "NASDAQ"], ["crypto", "crypto"]]) {
      if (!(open || []).some((t) => marketOf(t) === mkt)) continue;
      const m = min(scanAt.has(mkt) ? scanAt.get(mkt) : NaN);
      if (m == null) unknown.push(name);
      else known.push({ mkt, name, m: Math.max(m, book || 0) });
    }
    const crypto = known.find((k) => k.mkt === "crypto");
    const line = (ages) => known.length
      ? `marked ${ages} ago` + (unknown.length ? ` (${unknown.join(", ")} unknown)` : "")
      : book != null ? `book updated ${say(book)} ago` : "";
    const ms = known.map((k) => k.m);
    return {
      text: line(known.map((k) => `${k.name} ${say(k.m)}`).join(", ")),
      span: line([...new Set([say(Math.min(...ms)), say(Math.max(...ms))])].join(" to ")),
      late: Math.max(book || 0, crypto ? crypto.m : 0) > MARK_LATE_MIN,
    };
  }

  // ── OPEN POSITIONS P&L headline (owner 2026-07-22): the total $ up/down on
  // current positions, before anything else on the page. Marked from the book
  // JSON (the last scan's server-side marks). All US$ per the page convention
  // (fx-note).
  function renderPnlHeadline() {
    const box = $("#jr-pnl");
    if (!box) return;
    const botOpen = state.bot.open || [];
    const total = botOpen.reduce((s, t) => s + (t.unreal_usd != null ? t.unreal_usd * fxOf(t) : 0), 0);
    const nOpen = botOpen.length;
    // style.display as well as `hidden`: journal.css's `.jr-pnl { display:flex }`
    // outranks the [hidden] UA rule, so the attribute alone never hid it. The
    // card is deliberately ON SCREEN from first paint (its "—" placeholder and
    // the phone min-height reserve the space the figures will fill — UI review
    // 2026-10-13, CLS); it only goes once a load has been TRIED and the book
    // has no positions.
    if (!nOpen) { box.hidden = true; if (botTried) box.style.display = "none"; return; }
    box.hidden = false; box.style.display = "";
    const totEl = $("#jr-pnl-total");
    totEl.textContent = d2(total);
    totEl.className = "jr-pnl-total " + pcls(total);
    const marks = marksAge(botOpen, Date.now()), age = marks.span ? ` · ${marks.span}` : "";
    // TOP100 #24. Surfaced here as well as on the row, because this headline is
    // the one number on the page that gets read every time, and a total summed
    // partly from week-old closes should not present itself as today's P&L in
    // silence.
    const fossil = botOpen.filter(staleNote).length;
    // ... and a scan that ran on a shut exchange is said once, here, instead
    // of on every row (staleAge leaves the last session's close unbadged).
    const shutNote = shutScanNote(botOpen);
    // Which cycle's rules took the open rows (finding #38): the figure above
    // is not the live cycle's until its rows have turned over.
    const mix = openMix(botOpen);
    // A failed REFRESH over a good copy (TOP100 #29) is said here too: the open
    // table sits straight under this line since UI100 #53, above the book
    // card's own note, and its marks are as old as the last good load.
    $("#jr-pnl-sub").title = marks.text;
    $("#jr-pnl-sub").textContent =
      `${nOpen} open position${nOpen === 1 ? "" : "s"}${mix ? ` (${mix})` : ""} · US$${age}` +
      (shutNote ? ` · ${shutNote}` : "") +
      (fossil > 0 ? ` · ${fossil} priced off a stale close` : "") +
      (botLoadErr ? ` · ⚠ refresh failed (${botLoadErr}) — marks frozen` : "");
    // The realised mini-sparkline was retired from this header (UI pass
    // 2026-08-18) - see journal.html. drawEquity still draws the full
    // per-book equity curves, so nothing else changes; this block simply stops
    // re-stating a number that appears three more times below. The
    // "🤖 Claude · N open" chip beside the total went too (UI100 #57): it
    // repeated the total and the count on the line above it.
  }

  // THE FOLD READS THE RULES' CLOSES ONLY (NEXT100 #55, 22 Dec 2026). The week
  // review, R distribution and Exit quality pooled the hand closes, so with the
  // tiles split one page gave two answers to what a trade makes: -0.17R over
  // 241 here, -0.28R over 169 there. All three now take their rows from here:
  // the tiles' own viewRecord, over the whole book, each close at the tiles'
  // own value (prR: a close with no R is 0R there too).
  const foldCloses = () => viewRecord(state.bot).rules.map((t) => ({ ...t, realized_r: prR(t) }));
  // What the cards leave out, in one line at the top of the fold; nothing at
  // all when no trade was closed by hand.
  function renderFoldHand() {
    const el = $("#jr-perf-hand");
    if (!el) return;
    const { nHand, handAvg } = viewRecord(state.bot);
    el.textContent = !nHand ? ""
      : nHand === 1 ? `1 closed by hand is not in here: ${rfmt(handAvg)}.`
      : `${nHand} closed by hand are not in here: ${rfmt(handAvg)} a trade.`;
  }

  // UX-20 #11 (supersedes #84's rolling bot digest): WEEK REVIEW — calendar
  // weeks (Mon–Sun, local), the rules' closes, with ‹ › paging back through history
  // and a per-day dot strip. The ritual it enables: every Friday, page the
  // last few weeks and watch net R by week — the only trend that matters.
  let wkOffset = 0;   // 0 = this week, 1 = last week, …
  function weekBounds(off) {
    const now = new Date();
    const dow = (now.getDay() + 6) % 7;              // Mon=0 … Sun=6
    const mon = new Date(now.getFullYear(), now.getMonth(), now.getDate() - dow - off * 7);
    const start = mon.getTime();
    // The week's seven local dates, Mon first — what a close's exitDay() is
    // matched against, day by day (REFINE200 #187), never in milliseconds.
    const days = Array.from({ length: 7 }, (_, i) =>
      ymd(new Date(mon.getFullYear(), mon.getMonth(), mon.getDate() + i)));
    return { start, end: start + 7 * 86400e3, mon, days };
  }
  function renderWeeklyDigest() {
    const box = $("#jr-digest");
    if (!box) return;
    const rules = foldCloses();
    if (!rules.length) { box.hidden = true; return; }
    box.hidden = false;
    const { start, mon, days: weekDays } = weekBounds(wkOffset);
    const closes = rules.filter((t) => weekDays.includes(exitDay(t)));
    const fmtD = (d) => d.toLocaleDateString(undefined, { day: "numeric", month: "short" });
    const range = $("#jr-digest-range");
    if (range) range.textContent = wkOffset === 0
      ? `this week · from ${fmtD(mon)}`
      : `${fmtD(mon)} – ${fmtD(new Date(start + 6 * 86400e3))}`;
    const nextB = $("#jr-wk-next");
    if (nextB) nextB.disabled = wkOffset === 0;
    const grid = $("#jr-digest-grid");
    const days = $("#jr-wk-days");
    if (!closes.length) {
      grid.innerHTML = `<div class="jr-empty jr-wk-empty">No rules closes this week${wkOffset ? "" : " yet"} — ‹ pages back through past weeks.</div>`;
      if (days) days.innerHTML = "";
      return;
    }
    const totalR = closes.reduce((s, t) => s + t.realized_r, 0);
    const totalD = closes.reduce((s, t) => s + (dollarsOf(t) || 0), 0);
    const wins = closes.filter((t) => t.realized_r > 0).length;
    const best  = closes.reduce((a, b) => (a == null || b.realized_r > a.realized_r ? b : a), null);
    const worst = closes.reduce((a, b) => (a == null || b.realized_r < a.realized_r ? b : a), null);
    const cell = (label, val, cls) =>
      `<div class="jr-dg-cell"><span class="jr-dg-label">${label}</span><span class="jr-dg-val ${cls || ""}">${val}</span></div>`;
    grid.innerHTML =
      cell("Rules closes", `${closes.length}`, "") +
      cell("Net R", rfmt(totalR), rcls(totalR)) +
      cell("Net $", dfmt(totalD), pcls(totalD)) +
      cell("Win rate", Math.round((wins / closes.length) * 100) + "%", "") +
      (best ? cell("Best", up(best.symbol) + " " + rfmt(best.realized_r), rcls(best.realized_r)) : "") +
      (worst && worst !== best ? cell("Worst", up(worst.symbol) + " " + rfmt(worst.realized_r), rcls(worst.realized_r)) : "");
    if (days) {
      const byDay = Array.from({ length: 7 }, () => []);
      closes.forEach((t) => {
        const i = weekDays.indexOf(exitDay(t));
        if (i >= 0) byDay[i].push(t);
      });
      const names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
      days.innerHTML = byDay.map((list, i) =>
        `<span class="jr-wk-day"><i>${names[i]}</i><span class="jr-wk-dots">${list.map((t) =>
          `<b class="${t.realized_r > 0 ? "dot-win" : t.realized_r < 0 ? "dot-loss" : "dot-flat"}" title="${up(t.symbol)} ${rfmt(t.realized_r)}"></b>`).join("") || `<b class="dot-none"></b>`}</span></span>`).join("");
    }
  }

  // Fix-10 #1: EXIT QUALITY — the bot book records every trade's best (MFE)
  // and worst (MAE) excursion in R. Comparing those to what was actually
  // booked answers the questions a raw win rate can't: are winners being cut
  // early, are stops honest (slippage), and how many losers were green first.
  // The rules' exits only (foldCloses): a hand close says nothing about them.
  // A close within this much of -1R counts as "at the stop" — marking is
  // ~15-min delayed, so demanding an exact -1.00R would flag rounding as gaps.
  const SLIP_EPS = 0.05;

  function renderExitQuality() {
    const box = $("#jr-xq");
    if (!box) return;
    const closed = foldCloses().filter((t) => t.mfe_r != null && t.mae_r != null);
    if (closed.length < 4) { box.hidden = true; return; }
    const winners = closed.filter((t) => t.realized_r > 0);
    const losers = closed.filter((t) => t.realized_r < 0);
    const avg = (arr, f) => arr.length ? arr.reduce((s, t) => s + f(t), 0) / arr.length : null;
    const cell = (label, val, cls, title) =>
      `<div class="jr-dg-cell" title="${esc(title || "")}"><span class="jr-dg-label">${label}</span><span class="jr-dg-val ${cls || ""}">${val}</span></div>`;
    let cells = "", verdicts = [];
    // winners: peak vs booked
    if (winners.length) {
      const wR = avg(winners, (t) => t.realized_r), wMFE = avg(winners, (t) => t.mfe_r);
      const giveback = wMFE - wR;
      const kept = wMFE > 0 ? `${Math.round((wR / wMFE) * 100)}%` : "";
      cells += cell("Winners", `${winners.length} · avg ${rfmt(wR)}`, rcls(wR));
      cells += cell("Peak vs booked", `${rfmt(wMFE)} → ${rfmt(wR)}`, giveback > 0.8 ? "neg" : "",
        "Average best excursion (MFE) vs what the exits actually booked");
      if (kept) cells += cell("Capture", kept, "",
        "Booked R as a share of the average peak — 100% would mean top-ticking every exit");
      // The share itself (22 Dec 2026). It said "capturing most of the winners'
      // move" at anything under 0.8R given back, 50% included, and past that it
      // argued for a wider trail.
      verdicts.push(`Winners peaked at ${rfmt(wMFE)} on average and booked ${rfmt(wR)}${kept ? `, ${kept} of it` : ""}.`);
    } else {
      cells += cell("Winners", "0 yet", "");
    }
    // losers: stop honesty + saveable. The average alone lies when one gap
    // dominates (six exits near -1R plus a single -2.1R read as "-1.15R avg",
    // which used to slip under a 0.25R verdict gate while the cell above it
    // shouted "past plan"). Count how many actually breached the stop and name
    // the worst one, and drive the verdict off the SAME threshold as the cell
    // so the panel can never contradict itself.
    if (losers.length) {
      const lR = avg(losers, (t) => t.realized_r);
      // SLIPPAGE IS MEASURED ON STOP EXITS ONLY (REFINE200 #186). It used to be
      // -1 minus the average of EVERY loser, and most losers are not stops —
      // time-stops and trails close well inside -1R — so the cell
      // read "≈none" beside a count of 15 stop breaches. A stop exit's
      // distance past -1R is the only thing slippage means.
      const why = (t) => String(t.exit_reason).trim().toLowerCase();
      const stops = losers.filter((t) => why(t) === "stop");
      const sR = stops.length ? avg(stops, (t) => t.realized_r) : null;
      const slip = sR == null ? null : -1 - sR;    // how far past -1R the average STOP lands
      const worst = losers.reduce((w, t) => (t.realized_r < w.realized_r ? t : w), losers[0]);
      const breached = losers.filter((t) => t.realized_r < -1 - SLIP_EPS);
      const saveable = losers.filter((t) => t.mfe_r >= 0.5);
      cells += cell("Losers", `${losers.length} · avg ${rfmt(lR)}`, rcls(lR));
      cells += cell("Stop slippage",
        slip == null ? "no stop exits yet" : slip <= SLIP_EPS ? "≈none" : `${rfmt(-slip)} avg past plan`,
        slip != null && slip > SLIP_EPS ? "neg" : "",
        sR == null ? "No loser has closed at its stop yet"
          : `Stop exits only (${stops.length}, average ${rfmt(sR)}) against the -1R plan — gaps/slippage land a stop beyond it. Time-stops and trails are not stops.`);
      cells += cell("Worst loss", `${up(worst.symbol)} ${rfmt(worst.realized_r)}`, rcls(worst.realized_r),
        "The single deepest close — the tail the average hides");
      cells += cell("Past the stop", `${breached.length}/${losers.length}`, breached.length ? "neg" : "",
        `Losers that closed more than ${SLIP_EPS.toFixed(2)}R past -1R. Anything nearer than that counts as at the stop.`);
      cells += cell("Were green first", `${saveable.length}/${losers.length} ≥ +0.5R`, "",
        "Losers that had been up +0.5R or more at their best");
      if (breached.length) {
        // Driven off the same stop-exit average as the cell, so the two can
        // never disagree about whether stops are slipping. How far, not why
        // (22 Dec 2026): it said "gap/slippage rather than a rule problem",
        // which nothing here measures, and the decision pack puts about half
        // of what it can measure (ASX stops) down to waiting for the next scan.
        const stopClause = sR == null ? ""
          : slip > SLIP_EPS
            ? ` Stop exits average ${rfmt(sR)} over ${stops.length} — about ${slip.toFixed(2)}R past plan.`
            : ` Stop exits average ${rfmt(sR)} over ${stops.length} — at the plan.`;
        // The allowance is in the sentence: the R distribution above counts
        // every close at or past −1R (40 when this said "29 past the stop").
        verdicts.push(`${breached.length} of ${losers.length} losers closed more than ${SLIP_EPS.toFixed(2)}R past −1R` +
          ` (worst ${up(worst.symbol)} at ${rfmt(worst.realized_r)}).${stopClause}` +
          ` The average loser is ${rfmt(lR)}.`);
      } else {
        verdicts.push(`No loser closed more than ${SLIP_EPS.toFixed(2)}R past −1R (average ${rfmt(lR)}).`);
      }
      // By what closed them (22 Dec 2026): it said all 12 were up "before
      // stopping" when 5 had stopped and 7 had run out of time, and called that
      // evidence for an earlier break-even move, which the winners such a stop
      // would have cut were never counted against.
      if (saveable.length >= 2) {
        const HOW = { stop: "at the stop", time: "on the time stop", trail: "on the trailing stop", target: "at a target" };
        const parts = MECHANICAL_EXITS.map((x) => [HOW[x] || `on ${x}`, saveable.filter((t) => why(t) === x).length])
          .filter(([, n]) => n).map(([how, n], i) => `${n} ${i ? "" : "closed "}${how}`);
        verdicts.push(`${saveable.length} losers were up +0.5R or more first: ${parts.join(", ")}.`);
      }
    }
    const sub = $("#jr-xq-sub");
    if (sub) sub.textContent = `${closed.length} rules closes with excursion marks`;
    $("#jr-xq-grid").innerHTML = cells;
    $("#jr-xq-verdict").textContent = verdicts.join(" ");
    box.hidden = false;
  }

  // UX-20 #10: R-distribution histogram — every rules close (foldCloses)
  // bucketed by realised R. Pure CSS bars; hidden until 5 closes exist.
  function renderRDist() {
    const box = $("#jr-rdist");
    if (!box) return;
    const closed = foldCloses();
    if (closed.length < 5) { box.hidden = true; return; }
    const BUCKETS = [
      { lbl: "≤−2R", lo: -Infinity, hi: -2 }, { lbl: "−2…−1", lo: -2, hi: -1 },
      { lbl: "−1…0", lo: -1, hi: 0 }, { lbl: "0…1", lo: 0, hi: 1 },
      { lbl: "1…2", lo: 1, hi: 2 }, { lbl: "2…3", lo: 2, hi: 3 }, { lbl: ">3R", lo: 3, hi: Infinity },
    ];
    const counts = BUCKETS.map((b) => closed.filter((t) => t.realized_r > b.lo && t.realized_r <= b.hi).length);
    const max = Math.max(...counts, 1);
    const avg = closed.reduce((s, t) => s + t.realized_r, 0) / closed.length;
    const sub = $("#jr-rdist-sub");
    // "every cycle": the tiles below follow the cycle switch, this does not.
    // The average is said once, in the caption: here it took a phone's header
    // to a second line.
    if (sub) sub.textContent = `${closed.length} rules closes, every cycle`;
    $("#jr-rdist-bars").innerHTML = BUCKETS.map((b, i) => {
      const h = counts[i] ? Math.max(6, Math.round((counts[i] / max) * 64)) : 2;
      return `<div class="jr-rd-col" title="${counts[i]} trade${counts[i] === 1 ? "" : "s"} closed ${b.lbl}">
        <span class="jr-rd-n">${counts[i] || ""}</span>
        <i class="jr-rd-bar ${b.hi <= 0 ? "neg" : "pos"}" style="height:${h}px"></i>
        <span class="jr-rd-lbl">${b.lbl}</span></div>`;
    }).join("");
    // Describe the histogram that is actually on screen. The old caption was
    // static prose about an idealised curve ("losses clustered at -1R with a
    // right tail past +2R") and read as a description of the bars beneath it —
    // so a book with no right tail at all still claimed to have one.
    const note = $("#jr-rdist-note");
    if (note) note.textContent = rdistNote(counts, closed.length, avg);
    box.hidden = false;
  }

  // counts index: 0 = <=-2R, 1 = -2..-1, 2 = -1..0, 3 = 0..1, 4 = 1..2, 5 = 2..3, 6 = >3R
  // Phrasing tracks the buckets exactly — bucket 1 is "at or just past -1R"
  // (it spans just past -2R up to and including -1R), NOT "inside the stop", or
  // this caption would contradict the exit-quality panel's past-the-stop count
  // directly below it.
  //
  // The approving sentence ("the shape the rules are built to produce") is
  // only ever printed for a book whose average close is POSITIVE: it used to
  // fire on any book with one >+1R winner and a thin left tail, and a book
  // averaging -0.13R a trade was told it had the intended shape. Losses are
  // described by bucket, literally (REFINE200 #186).
  function rdistNote(counts, n, avg) {
    const deepLoss = counts[0], nearStop = counts[1], insideStop = counts[2];
    const losses = deepLoss + nearStop + insideStop;
    const wins = counts[3] + counts[4] + counts[5] + counts[6];
    const rightTail = counts[4] + counts[5] + counts[6];   // better than +1R
    const want = " A healthy curve clusters losses at −1R and earns a right tail past +2R.";
    const avgOk = typeof avg === "number" && isFinite(avg);
    const each = avgOk ? `${rfmt(avg)} a trade on average. ` : "";
    if (!wins) {
      const parts = [];
      if (insideStop) parts.push(`${insideStop} closed inside −1R`);
      if (nearStop) parts.push(`${nearStop} at or just past it`);
      if (deepLoss) parts.push(`${deepLoss} beyond −2R`);
      return each + `All ${n} closes sit left of zero — ${parts.join(", ")}.` +
        ` There is no right tail yet, and the right tail is where the expectancy lives:` +
        ` this system's edge assumes a handful of +2R and better winners pay for a majority of −1R losses.`;
    }
    if (!rightTail) {
      return each + `${wins} of ${n} closes are green but none has cleared +1R, against ${losses} losses` +
        `${deepLoss ? ` (${deepLoss} deeper than −2R)` : ""}.` +
        ` Winners are being booked before they can pay for a full loss.` + want;
    }
    if (deepLoss >= Math.max(1, Math.round(losses * 0.25))) {
      return each + `${deepLoss} of ${losses} losses landed past −2R — a fat left tail means stops are being` +
        ` overrun, and each one costs two-plus winners to repair.` + want;
    }
    return each + `${deepLoss + nearStop} closed at or past −1R and ${insideStop} between −1R and 0,` +
      ` against ${rightTail} winner${rightTail === 1 ? "" : "s"} past +1R` +
      (!avgOk ? "." : avg > 0 ? " — that is the shape the rules are built to produce."
        : ": the right tail is not yet paying for the losses.");
  }

  function renderAll() {
    renderSide("bot");
    renderPnlHeadline();
    renderFoldHand();
    renderWeeklyDigest();
    renderRDist();               // UX-20 #10
    renderExitQuality();         // Fix-10 #1
    renderEdgeCard();
    const note = $("#bot-note");
    if (note) {
      if (botLoadErr) {
        // TOP100 #29. Takes priority over the freshness line, which would
        // otherwise print a reassuring "marked 4m ago" off the timestamp of the
        // stale copy still in memory — the marks are as old as the last
        // SUCCESSFUL load, not as old as that field claims.
        const stale = state.bot.open.length || state.bot.closed.length;
        note.textContent = stale
          ? `⚠ bot book failed to load (${botLoadErr}) — showing the last good copy, marks are frozen`
          : `⚠ bot book failed to load (${botLoadErr})`;
        note.style.color = "var(--red)";
      } else if (state.bot.open.length || state.bot.closed.length) {
        // Freshness instead of blank: how old are the bot's marks, per market?
        const marks = marksAge(state.bot.open, Date.now());
        note.textContent = marks.text;
        note.style.color = marks.late ? "var(--orange)" : "";
      } else {
        note.textContent = "No trades in the book yet — the bot\u2019s paper trades appear here as it takes them.";
      }
    }
    // UI100 #58 (2026-10-20): the topbar's "$145,094 · 60 open" stamp is gone —
    // the P&L hero and the Account value line under the tiles say both.
    paintLoadFailure();
    const fxn = $("#fx-note");
    if (fxn) fxn.textContent = fxNoteText();
    // (The "Strategy review checkpoint: n/30" line that sat here wrote into
    // #review-checkpoint, a host journal.html no longer had, so it rendered
    // nowhere. The decision pack's own checkpoints replace it: checkpointLine,
    // owner item 6, 2026-11-02.)
  }

  // A load that FAILED with nothing in memory (UI review 2026-10-13, states-1)
  // used to paint as a real, empty, all-green book: $150,000 account value,
  // +$0, 0 open, "No open positions", under one small red line. Zeros that are
  // not real are worse than no figures, so the body class hides every block
  // that would print one (journal.css, .jr-book-failed) and the open table
  // says plainly what happened. A failed REFRESH over a good copy is TOP100
  // #29's case and is untouched: those rows are real, just frozen. The next
  // successful load clears the class and repaints #bot-open.
  function paintLoadFailure() {
    const failed = !!botLoadErr && !state.bot.open.length && !state.bot.closed.length;
    document.body.classList.toggle("jr-book-failed", failed);
    if (!failed) return;
    const host = $("#bot-open");
    if (host) {
      host.innerHTML = `<div class="jr-empty jr-load-err" role="alert">Couldn't load Claude's book ` +
        `(${esc(botLoadErr)}). Check your connection and reload — any zero figures are not real.</div>`;
    }
  }

  // TOP100 #29: a failed refresh keeps the LAST GOOD BOOK on screen, so the
  // error has to be surfaced or a frozen book looks like an unchanged one.
  // r.ok is checked too: a 404 (never published) and a 500 both used to fall
  // through in silence.
  let botLoadErr = null;
  let botTried = false;        // a load has completed (either way) — see renderPnlHeadline
  async function loadBot(fresh) {
    try {
      const book = await sharedRead("book", fresh);
      // A 200 that is not a book (no open or closed list) is a FAILED load,
      // not an empty book: it used to paint "No open positions" and a
      // $150,000 account over 60 real positions.
      if (!book || typeof book !== "object" || !(Array.isArray(book.open) || Array.isArray(book.closed))) {
        const bad = new Error("bad book"); bad.shape = true; throw bad;
      }
      state.bot = splitBot(book);
      botLoadErr = null;   // cleared only by a load that actually succeeded
    } catch (e) {
      botLoadErr = e && e.status ? `HTTP ${e.status}` : e && e.shape ? "unreadable file"
        : isTimeoutErr(e) ? "timed out" : "unreachable";
    } finally {
      botTried = true;
    }
  }

  // Pull per-symbol grade/dir (the grade-column fallback and flipChip's
  // direction) and the stale-age map scanAge from the slim per-market
  // <m>_prices.json (~5% the size of the full scan files). scanPrice is still
  // filled but only openMetric's unreachable non-bot branch reads it.
  // Re-runnable: prices overwrite, readings are replaced a market at a time,
  // and a file that did not load leaves its market as the last good one had
  // it. (The pre-deploy fallback that read `prices`
  // out of the full <m>_vivek.json went with that field, REFINE200 #72: the
  // slim file has been the only source every real run reads since 2026-07-20.)
  async function loadScanMeta() {
    const markets = ["asx", "nasdaq", "crypto"];
    await Promise.all(markets.map(async (mkt) => {
      try {
        const r = await fetchT(`data/${mkt}_prices.json`, { cache: "no-cache" });
        if (!r.ok) { scanMiss.add(mkt); return; }
        const j = await r.json();
        scanMiss.delete(mkt);
        // This market's readings are replaced whole: a flip that flipped back
        // and a name that left the scan both lose their tag on this load.
        const rows = j.rows || {};
        for (const k of scanMeta.keys()) if (k.startsWith(mkt + ":")) scanMeta.delete(k);
        for (const sym in rows) {
          const row = rows[sym] || {};
          scanMeta.set(mkt + ":" + String(sym).toUpperCase(), { grade: row.grade || null, dir: row.dir || null });
        }
        // The day the ages below were measured on (the market's own date).
        const at = Date.parse(j.generated_at || "");
        if (isFinite(at)) scanDay.set(mkt, marketDay(mkt, at)); else scanDay.delete(mkt);
        if (isFinite(at)) scanAt.set(mkt, at); else scanAt.delete(mkt);
        const pm = j.prices || {}, ages = j.price_age || {};
        for (const sym in pm) {
          if (pm[sym] == null) continue;
          const k = mkt + ":" + String(sym).toUpperCase();
          scanPrice.set(k, +pm[sym]);
          // `price_age` is SPARSE — present only for marks older than today.
          // The delete is the load-bearing half: this loader re-runs every
          // three minutes, and a name that has just come back into the scan
          // must LOSE its badge. A stale badge that never clears is worse
          // than none, because it teaches you to read past the ones that
          // are real.
          const a = +ages[sym] || 0;
          if (a > 0) scanAge.set(k, a); else scanAge.delete(k);
        }
      } catch (_) { scanMiss.add(mkt); /* a missing/blocked file: keep the last good one */ }
    }));
  }

  // ── CLOSE ALL — one button per side (owner ask, 2026-09-17: "the ability to
  //    Close all trades i've taken and also all trades Claude has taken ... a
  //    button for each") ─────────────────────────────────────────────────────
  //
  // ONE button now (2026-09-21): the manual journal it used to sit beside was
  // removed, so this closes the BOT BOOK — the one and only track record.
  // SERVER-side via POST /api/close with journal_type "bot", using the
  // pre-existing BATCH shape (N closes in ONE workflow run). That adds a
  // CALLER, not a capability: the stalled strip has posted that exact body
  // since 2026-08-13, and it is the validated, rate-limited dispatcher. Each
  // row books at its OWN last_mark — the number the Open R beside it was
  // computed from — so what you read is what you book.
  //
  // FAIL-CLOSED: a position with no honest price is SKIPPED and
  // NAMED, never closed at a guess — the stalled strip's rule, for the same
  // reason. If that leaves nothing closable the button says so and sends
  // nothing. And the confirm states the exact count BEFORE anything happens,
  // because this is the most destructive control on the page.
  //
  // A 202 from /api/close is an ACCEPTED DISPATCH, not a landed close (the gap
  // where six closes went missing on 2026-08-07), so the message says queued
  // and points at the book rather than claiming the positions are closed.

  // /api/close's own batch ceiling = the 60-slot book cap (owner, 2026-09-27;
  // was 30), so a FULL book closes in one run. tests/test_close_ceiling_parity.py
  // pins it to close.js, vivek_run CLOSE_BATCH_MAX and config.
  const CLOSE_ALL_MAX = 60;
  // false | "sending" (the POST is out) | "landing" (accepted; waiting for the
  // published book to drop the rows). Truthy = the button stays locked.
  let closeAllBusy = false;
  // True from an answer that was the login page (VivekUtil.loginAnswered) until
  // the next try: the way in then stands under the button, through every
  // repaint. An alert cannot hold a link.
  let closeAllLogin = false;
  // AUDIT R13 (2026-12-02): the lock used to lift on the 202, while the book
  // still listed every row, so a second Close-all a minute later dispatched a
  // second run that failed red ("no open position matches"). The lock now
  // holds until the published book no longer lists any row that was sent, or
  // the window below passes -- the stalled strip's window, sized for a close
  // queued behind a ~13-minute scan in the `scan` mutex.
  const CLOSE_ALL_POLL_MS = 15000, CLOSE_ALL_POLL_TRIES = 64;   // 16 min

  // Poll the book until none of `sent` ("market:SYMBOL") is still open, or the
  // window runs out; then unlock. Each poll is a real refresh (loadBot fresh)
  // that repaints the page, so the rows visibly leave as the run lands.
  function watchCloseAll(sent) {
    let tries = 0;
    const stillOpen = () => (state.bot.open || []).some((p) =>
      sent.has(String(p.market || "").toLowerCase() + ":" + String(p.symbol || "").toUpperCase()));
    const release = () => { closeAllBusy = false; paintOpen("bot"); };
    const tick = () => {
      tries += 1;
      Promise.resolve()
        .then(() => loadBot(true))
        .then(() => { renderAll(); })
        .catch(() => {})
        .then(() => {
          if (!stillOpen()) return release();
          if (tries >= CLOSE_ALL_POLL_TRIES) return release();
          setTimeout(tick, CLOSE_ALL_POLL_MS);
        });
    };
    setTimeout(tick, CLOSE_ALL_POLL_MS);
  }

  // A bot row's honest close price: its OWN last_mark. Same fail-closed test as
  // stalled.js's closePrice — no finite positive mark means no close, not a guess.
  function botMark(p) {
    const v = p && p.last_mark;
    return (typeof v === "number" && isFinite(v) && v > 0) ? v : null;
  }

  function closeAllControl(side, list) {
    if (!list.length) return "";
    const who = side === "bot" ? "Claude's" : "your";
    return `<button type="button" class="jr-close-all" data-closeall="${side}"` +
      ` title="Close all ${list.length} of ${who} open positions. The exact count is confirmed first; nothing is sent until then.">` +
      `Close all ${list.length}</button>` +
      (closeAllLogin ? `<span class="jr-login-note">Nothing was closed: this button needs you to log in first. ` +
        `Log in, come back here and press it again.${VivekUtil.loginLink("/api/close")}</span>` : "");
  }

  function closeAllBot() {
    const open = (state.bot.open || []).slice();
    const entries = [], noPx = [];
    for (const p of open) {
      const px = botMark(p);
      if (px == null) noPx.push(String(p.symbol || "?").toUpperCase());
      else entries.push({ symbol: p.symbol, market: p.market, direction: p.direction, price: px });
    }
    if (!entries.length) {
      alert(open.length
        ? `None of Claude's ${open.length} open position(s) carry a usable last mark, so there is no honest price to book them at. Close them via close_position.yml (journal_type=bot) instead.`
        : "Claude holds no open positions.");
      return;
    }
    // Deliberately REFUSE rather than truncate: silently sending the first 60 of
    // 64 is the same failure as the six closes that went missing in 2026-08-07.
    if (entries.length > CLOSE_ALL_MAX) {
      alert(`${entries.length} closable positions is over the ${CLOSE_ALL_MAX}-per-run limit of /api/close.\n\n` +
            `Nothing was sent. Close them in batches from the stalled strip — that is safer than silently sending only the first ${CLOSE_ALL_MAX}.`);
      return;
    }
    const skipNote = noPx.length
      ? `\n\nSKIPPED, left open (no usable mark): ${noPx.join(", ")}`
      : "";
    if (!confirm(`Close ALL ${entries.length} of Claude's open positions?\n\n` +
                 `They are queued as ONE workflow run. Each books at its own last mark — the price the Open R beside it is computed from.\n\n` +
                 `This writes the bot book, which is the real track record, and cannot be undone from this page.${skipNote}`)) return;
    if (closeAllBusy) return;
    closeAllBusy = "sending";
    closeAllLogin = false;
    paintOpen("bot");
    const sent = new Set(entries.map((e) =>
      String(e.market || "").toLowerCase() + ":" + String(e.symbol || "").toUpperCase()));
    // The lock outlives this chain only on an ACCEPTED (or possibly accepted)
    // dispatch; every refusal unlocks at once so the fix can be retried.
    let landing = false;
    // The chain is RETURNED, not fired and forgotten: the click handler ignores
    // it, but a caller that wants to know when the dispatch settled (the tests
    // do) must be able to await it.
    return fetch("/api/close", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...VivekUtil.loginHeader },
      body: JSON.stringify({ journal_type: "bot", closes: entries }),
      signal: timeoutSignal(),
      redirect: "manual",   // this and the header: so a login's answer is not a dead line (util.js)
    })
      .then((r) => r.json().catch(() => ({})).then((b) => ({ ok: r.ok, b, login: !r.ok && VivekUtil.loginAnswered("/api/close", r, b) })))
      .then(({ ok, b, login }) => {
        // The login answered, not the endpoint: nothing was sent on, and
        // nothing is sent again by itself. The unlock below paints the note.
        if (login) {
          closeAllLogin = true;
          alert("The close was NOT queued.\n\nThis button needs you to log in first. The Log in link is now under the button.");
          return;
        }
        if (ok) landing = true;
        alert(ok
          ? `${entries.length} closes queued as one run. The book updates when that run lands — the button stays locked until it does (up to ~16 minutes behind a scan).`
          : `The close was NOT queued.\n\n${(b && b.message) || "Unknown error."}`);
      })
      .catch((e) => {
        // A timed-out POST may still have reached the dispatcher, so it is
        // watched like an accepted one rather than unlocked for a second send.
        if (isTimeoutErr(e)) {
          landing = true;
          alert("No answer from the server in time — the close MAY have been queued. " +
                "The button stays locked while the book is watched; check Claude's open positions before trying again.");
          return;
        }
        alert("The close was NOT queued — the request could not reach the server.");
      })
      .finally(() => {
        if (landing) { closeAllBusy = "landing"; paintOpen("bot"); watchCloseAll(sent); return; }
        closeAllBusy = false; paintOpen("bot");
      });
  }




  // ── wire-up ───────────────────────────────────────────────────────────────
  function wire() {
    document.addEventListener("click", (e) => {
      const card = e.target.closest("[data-card]");
      if (card) { downloadTradeCard(card.getAttribute("data-card")); return; }   // UX-20 #13
      // Closed-trade preview: reveal in place. Delegated because the table is
      // re-rendered on every refresh, so a bound listener would die on the next
      // paint (renderSide opens the new one again when this one was open).
      const more = e.target.closest("[data-more]");
      if (more) { foldClosed(more, more.getAttribute("aria-expanded") !== "true"); return; }
      // Both affordances — the section-title buttons and the clickable column
      // headers — are the same attribute, so they cannot drift apart.
      const osort = e.target.closest("[data-osort]");
      if (osort) { setOpenSort(osort.getAttribute("data-osort")); return; }
      const cyc = e.target.closest("[data-cyc]");
      if (cyc) { pickCycle(cyc.getAttribute("data-cyc") || "all"); return; }
      const all = e.target.closest("[data-closeall]");
      if (all) { closeAllBot(); return; }
    });
    // UX-20 #11: page the week review back / forward
    const wp = $("#jr-wk-prev"), wn = $("#jr-wk-next");
    if (wp) wp.addEventListener("click", () => { wkOffset++; renderWeeklyDigest(); });
    if (wn) wn.addEventListener("click", () => { if (wkOffset > 0) { wkOffset--; renderWeeklyDigest(); } });
    // Pick up a fresh scan while the page is open: re-pull the bot book + the
    // scan's prices every few minutes and re-render. The RULES too (review
    // RR-2, 2026-09-28): the off-scale marker compares each row's notional to
    // the published position_notional, so a tab that read the rules once and
    // then picked up a restated book would mark every restated row against a
    // size the bot no longer trades. loadBotRules only writes on a change, so
    // an unchanged file is a no-op.
    setInterval(async () => {
      if (document.hidden) return;
      await Promise.all([loadBot(true), loadScanMeta(), loadBotRules(true)]);
      renderAll();
    }, 180000);
  }

  async function init() {
    // Back from a chart (js/util.js): the place on the list, and the closed
    // trades unfolded if they were.
    const back = VivekUtil.keepPlace({ list: "#bot-open, #bot-closed",
      view: () => ({ closed: !!document.querySelector("#bot-closed .jr-closed-wrap.is-open") }) });
    // ONE paint, once everything it reads has settled, and all of it asked for
    // at once. The rules are in that list (#40): a paint without them would
    // print every $ figure off the FALLBACK constants. Until 22 Dec 2026 a
    // first paint ran on the rules alone, behind the "Loading…" below that
    // hides every block it drew, and the prices files waited for it.
    // UI100 review (2026-10-20): journal.html ships <body class="jr-loading">,
    // which keeps the open table on "Loading…", holds its section at a
    // screen's height and keeps every block below it out of the layout
    // (journal.css). Lifted once the first book load has SETTLED — success or
    // failure, so a failed load still says so in plain words — and only after
    // the repaint that follows it, so the rows land in space that was already
    // theirs (the before/after CLS is noted at .jr-loading in journal.css).
    try {
      await Promise.all([loadBotRules(), loadBot(), loadScanMeta(), loadFx()]);
      renderAll();
    } finally {
      document.body.classList.remove("jr-loading");
    }
    wire();
    const more = back && back.closed ? document.querySelector("#bot-closed [data-more]") : null;
    if (more) more.click();
  }

  // stalled.js (the next script on journal.html) asks THIS file for a row's
  // time-stop day and for the market's own date, so the STALLED strip counts
  // to the same day as the open table WHEN IT IS PAINTED: the engine's day
  // 29 on the market's own date, rolled past a weekend or an exchange
  // closure, is defined in timeStopOf alone. (The strip is painted once per
  // page load and the table every three minutes, so a tab left open across
  // the market's midnight, or one whose first rules read failed, can show
  // the strip a refresh behind until it is reloaded.)
  window.VivekJournal = { timeStopOf, marketDay };

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
