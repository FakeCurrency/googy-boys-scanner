#!/usr/bin/env node
/* =========================================================================
   Chart vs scan: do the levels the SCAN published sit where the CHART's own
   bars put them?  (finding #54, 2026-12-22)

   A VIVEK chart draws the engine's level, stop and markers over candles the
   BROWSER builds: daily bars from /api/price, re-dated to the exchange's
   calendar (toExchangeDates), bucketed into 3-Day and Weekly candles
   (bucketBars / resampleWeekly) and averaged (smaArr). The engine builds its
   own bars in pandas from its own download. Measured by hand the two agreed
   to 0.0003%; nothing kept them agreeing. This file is the part that does.

   TWO USERS, ONE LOADER
     * test/chart_engine_parity.test.js (every push) takes loadChart() from
       here and runs the shipped chart.js over the frozen history against the
       engine's own numbers (tests/fixtures/chart_engine_parity.json).
     * .github/workflows/chart_parity.yml (nightly) runs this file as a
       script against the LIVE site.
     One loader on purpose: a rename in chart.js turns the push-time suite
     red; it cannot wait to break the nightly quietly.

   NOTHING HERE RE-TYPES CHART CODE. loadChart() slices the real functions out
   of public/js/chart.js by asking the parser where each declaration ends, and
   the probe fetches through the chart's own yahooBars / vivekCryptoBars, so
   the URL, the exchange-date re-stamp and the crypto identity check are the
   chart's. The only thing injected is `fetch`.

   WHAT THE NIGHTLY RUN DOES (read-only: GET only, and only to
   /data/<name>.json and /api/price on the site)
     1. reads <market>_vivek.json + <market>_vivek_detail.json;
     2. picks a few rows per market (seeded by the UTC date, so a run can be
        repeated with --seed; one short-history row is included when the
        sample would otherwise have none);
     3. per row, fetches the chart's daily and hourly history and rebuilds the
        1D / 3D / 1W / 4H level on the chart's bars AS THE SCAN SAW THEM
        (scanAsOf: scan.py drops a daily bar that was still forming at the
        scan's own clock, and the row's `price` is the close it read last);
     4. compares with the published `level` at TOLERANCE_PCT and writes a
        table to the step summary.

   NOT A MISMATCH: a row whose history could not be read (502, partial deep
   history, raw basis), a series re-based by a dividend that went ex after the
   scan, a chart with fewer bars than the engine averaged. Those are listed as
   "not compared" with the reason. Crypto rows the scan read from Binance are
   counted and left alone: the chart reads Binance from the reader's browser,
   Cloudflare cannot, and this probe reads no exchange. Crypto 4H levels are
   left alone too: the scan builds them on a venue's own 4h candles and the
   row does not say which, so there is no like-for-like series to rebuild.

   NOT A PASS EITHER. A run that compared nothing says NOTHING COMPARED. A run
   where one market gave nothing to compare says PARTIAL, names it and warns
   about it, except crypto on a day the scan read no coin from Yahoo: named,
   but there was nothing here to read.

   WARNING-ONLY FOR NOW. See FAIL_ON_MISMATCH.

   Run:  node scripts/chart_parity_probe.js [--rows 4] [--markets asx,nasdaq]
           [--symbols asx:CBA,nasdaq:PEP] [--seed 2026-12-22] [--no-4h]
           [--base https://...] [--json report.json]
   ========================================================================= */
"use strict";

const fs = require("fs");
const path = require("path");

const ROOT = path.join(__dirname, "..");

/* -- the knobs (their one home) ------------------------------------------ */

// THE ONE SWITCH. While false nothing this probe finds turns the run red: a
// mismatch, an unreachable site and a crash of the probe are each a
// `::warning::` and the process exits 0. Flip to true once a few weeks of
// nightly tables show it does not cry wolf: a mismatch then exits 1, and a run
// that compared nothing at all or crashed exits 2 (a check that checked
// nothing is not a pass). GitHub emails the owner about each.
const FAIL_ON_MISMATCH = false;

// A level counts as agreeing within this share of the published level. The
// hand measurement was 0.0003% on daily-and-above and 0.003% on 4H; one
// different close in a 200-bar average moves it ~0.005% per 1% of price.
const TOLERANCE_PCT = 0.05;
// The scan publishes a level, and the close it read last, rounded to this
// many decimals (vivek.py build_tf_plan, scan.py `price`). On a sub-cent coin
// that rounding is a visible share of the level, so it is allowed for on top
// of the tolerance rather than read as drift.
const PUBLISHED_DECIMALS = 8;
// The engine's window (config.VIVEK_SMA): it averages the last min(this, the
// bars it had) closes.
const FULL_WINDOW = 200;

const DEFAULT_BASE = "https://googy-boys-scanner.pages.dev";
const MARKETS = ["asx", "nasdaq", "crypto"];
const ROWS_PER_MARKET = 4;
const MAX_ROWS_PER_MARKET = 6;
const MAX_SYMBOLS = 12;
// Hard ceiling on site requests in one run, retries included. The default run
// makes 26 when nothing is asked twice: two data files per market, a daily and
// an hourly pull per stock row, a daily pull per crypto row.
const MAX_GETS = 60;
const GET_SPACING_MS = 400;          // /api/price allows 120 a minute per IP
const RETRY_PAUSE_MS = 10000;        // one retry after a 429 / 5xx / timeout
const DATA_TIMEOUT_MS = 30000;
// No new market or row is started once a run has taken this long: a site that
// hangs on every request must end as a short table, not as a job the runner
// kills at its timeout (that would be a red run from a warning-only probe).
// What is in hand then can still take two minutes (a row) or under five (a
// market's scan files, each read twice); the workflow allows fifteen.
const RUN_BUDGET_MS = 6 * 60 * 1000;
const USER_AGENT = "chart-parity-probe";

// What the VIVEK chart asks for and how it buckets, as chart.js vivekFallback
// writes it. test/chart_engine_parity.test.js reads those call sites and
// fails if one of these stops being what the chart does.
const CHART_CALLS = {
  stockDaily: ["DAILY_RANGE", "1d"],
  cryptoDaily: ["5y", "1d"],
  hourly: ["2y", "1h"],
  threeDaySec: 3 * 86400,
  fourHourSec: 4 * 3600,
};
// The feed runs ~15-20 minutes behind, so the scan's hourly download ended on
// the newest hourly bar at the scan or on the one before it (measured 22 Dec:
// the 16:44 Sydney scan had not yet received the 16:00 closing-auction bar).
// The 4H level is rebuilt both ways and the closer one is judged.
const H4_FEED_LAG_BARS = 1;

/* -- the chart's own code ------------------------------------------------ */

// What this file and the push-time suite use, by name: one that chart.js no
// longer declares fails the load. A constant or a helper THESE lean on inside
// chart.js needs no entry here; sliceChart takes it along.
const SLICED_CONSTS = ["PRICE_FETCH_TIMEOUT_MS", "DAILY_RANGE", "YF_TICKER", "DAILY_UP_INTERVAL",
  "MOM_SESSION", "_sessFmt", "CRYPTO_IDENTITY_TOL", "cryptoSrcFor", "venueRefused"];
const SLICED_FUNCTIONS = ["yfTickerFor", "yahooBars", "bucketBars", "resampleWeekly", "sessionClock",
  "exchangeDay", "tickerSession", "toExchangeDates", "barAtDate", "barsToVivekTF",
  "cryptoIdentityOk", "vivekCryptoBars"];
// What the sliced code uses and loadChart supplies instead of chart.js: the
// page's state, the one function that reaches an exchange, the colour stamp,
// and what a page hands in.
const SUPPLIED = ["DATA_META", "VIVEK_CRYPTO_SRC", "VIVEK_CRYPTO_REF", "binanceDirectBars", "tc",
  "smaArr", "fetch", "market"];

function declAt(src, re, what) {
  const hits = [...src.matchAll(re)];
  if (hits.length !== 1) {
    throw new Error(`public/js/chart.js declares ${what} ${hits.length} times at its top level; ` +
      "scripts/chart_parity_probe.js slices it by name (loadChart)");
  }
  return hits[0].index + hits[0][0].search(/\S/);
}
const word = (name) => name.replace(/\$/g, "\\$") + "(?![\\w$])";
// A declaration's source, cut where the PARSER says it ends. chart.js is one
// wrapper function, so its own top level is two spaces in: a local of the same
// name deeper down is another thing.
function fnSrc(src, name) {
  const at = declAt(src, new RegExp(`^  (?:async )?function ${word(name)}\\s*\\(`, "gm"), `function ${name}`);
  for (let i = src.indexOf("{", at); i >= 0 && i < src.length; i++) {
    if (src[i] !== "}") continue;
    const cand = src.slice(at, i + 1);
    try { new Function("return (" + cand + ");"); return cand; } catch (_) { /* keep walking */ }
  }
  throw new Error(`could not slice function ${name} out of chart.js`);
}
function constSrc(src, name) {
  const at = declAt(src, new RegExp(`^  (?:const|let) ${word(name)}\\s*=`, "gm"), `const ${name}`);
  for (let i = src.indexOf(";", at); i > 0; i = src.indexOf(";", i + 1)) {
    const cand = src.slice(at, i + 1);
    try { new Function(cand); return cand; } catch (_) { /* keep walking */ }
  }
  throw new Error(`could not slice const ${name} out of chart.js`);
}

const TOP_LEVEL = /^  (?:async )?(const|let|function) ([A-Za-z_$][\w$]*)/gm;
// Comments, strings, template text and regexes: a word in there is not a name.
const TEXT = /\/\*[^]*?\*\/|\/\/.*|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`|(?<=[(,=:[!&|?{]\s*)\/(?:\\.|\[(?:\\.|[^\]\\])*\]|[^/\\[])+\//g;
// What a piece of source binds itself: a local, or a parameter less its default.
const OWN = /\b(?:const|let|var)\s+([\w$]+)|\bfunction\s*[\w$]*\s*\(([^()]*)\)|\(([^()]*)\)\s*=>|([\w$]+)\s*=>/g;
// The names a piece of source takes from outside itself. A property (`x.name`,
// `{ name: 1 }`) is left out (`...name` is not one), and so is a name the code
// binds itself; `${...}` inside a template is code and is kept.
function namesIn(code) {
  const bare = code
    .replace(TEXT, (m) => (m[0] === "`" ? [...m.matchAll(/\$\{([^{}]*)\}/g)].map((x) => x[1]).join(" ") : " "))
    .replace(/([{,]\s*)[\w$]+\s*:/g, "$1");
  const words = (text) => text.match(/(?<![\w$])(?<!(?<!\.\.)\.)[A-Za-z_$][\w$]*/g) || [];
  const own = new Set([...bare.matchAll(OWN)].flatMap((m) => words(m.slice(1).join(",").replace(/=[^,]*/g, ""))));
  return new Set(words(bare).filter((n) => !own.has(n)));
}

/* The listed declarations, and every top-level constant or helper of chart.js
   they lean on, followed until nothing new turns up. A later chart.js that
   hands one of them a new name (the crypto identity look-back and the
   short-history line of 22 Dec both did) then runs here as it runs on the
   page, instead of failing on "<name> is not defined" in a branch that no
   test happened to take. */
function sliceChart(src) {
  const top = new Map([...src.matchAll(TOP_LEVEL)].map((m) => [m[2], m[1] === "function" ? fnSrc : constSrc]));
  const taken = new Map();                      // name -> its source
  const take = (name, cut) => {
    if (taken.has(name) || SUPPLIED.includes(name)) return;
    taken.set(name, cut(src, name));
    for (const n of namesIn(taken.get(name))) if (top.has(n)) take(n, top.get(n));
  };
  SLICED_CONSTS.forEach((n) => take(n, constSrc));
  SLICED_FUNCTIONS.forEach((n) => take(n, fnSrc));
  // In the page's own order: a constant is set before the next one reads it.
  return new Map([...taken].sort((a, b) => src.indexOf(a[1]) - src.indexOf(b[1])));
}

const noFetch = () => Promise.reject(new Error("no fetch was handed to loadChart"));

/* The shipped chart functions, runnable outside a page. `deps.fetch` is the
   one thing the chart reaches for that a page provides (yahooBars and
   vivekCryptoBars call it with the chart's own URL). `deps.chartSrc` /
   `deps.indSrc` stand in for the two files: the push-time suite hands in a
   deliberately broken copy to prove its checks can fail. */
function loadChart(root = ROOT, deps = {}) {
  const chartSrc = deps.chartSrc || fs.readFileSync(path.join(root, "public", "js", "chart.js"), "utf8");
  const indSrc = deps.indSrc || fs.readFileSync(path.join(root, "public", "js", "chart-indicators.js"), "utf8");
  const win = {};
  new Function("window", indSrc)(win);
  const ind = win.ChartIndicators;
  if (!ind || typeof ind.smaArr !== "function") {
    throw new Error("public/js/chart-indicators.js no longer exports smaArr");
  }
  const sliced = [...sliceChart(chartSrc).values()].join("\n");
  const body = `"use strict";
    let DATA_META = null, VIVEK_CRYPTO_SRC = "yahoo", VIVEK_CRYPTO_REF = null;
    // The probe reads no exchange: a Binance-sourced row is never fetched.
    const binanceDirectBars = () => Promise.reject(new Error("the probe reads no exchange"));
    const tc = (k) => ({ tok: k });      // the chart's colour stamp; colours are not compared
    ${sliced}
    return {
      DAILY_RANGE, MOM_SESSION, CRYPTO_IDENTITY_TOL, PRICE_FETCH_TIMEOUT_MS,
      bucketBars, resampleWeekly, sessionClock, exchangeDay, tickerSession, toExchangeDates,
      barAtDate, barsToVivekTF, smaArr,
      yfTickerFor, yahooBars, vivekCryptoBars, cryptoSrcFor, cryptoIdentityOk,
      dataMeta: () => DATA_META,
      clearDataMeta: () => { DATA_META = null; },
      setCrypto: (src, ref) => { VIVEK_CRYPTO_SRC = src; VIVEK_CRYPTO_REF = ref; },
    };`;
  return new Function("smaArr", "fetch", "market", body)(ind.smaArr, deps.fetch || noFetch, deps.market || "");
}

/* -- the site, read-only ------------------------------------------------- */

const DATA_PATH = /^\/data\/[a-z0-9_]+\.json$/;

/* Every request of a run goes through here: GET only, only a published data
   file or /api/price, spaced, counted and capped. */
function makeSite({ base, fetchImpl, sleep, priceTimeoutMs, spacingMs = GET_SPACING_MS, retryPauseMs = RETRY_PAUSE_MS }) {
  const origin = new URL(base);
  let gets = 0, lastAt = 0;
  const wait = sleep || ((ms) => new Promise((r) => setTimeout(r, ms)));
  const once = async (u, ms) => {
    if (gets >= MAX_GETS) throw new Error(`the probe stops at ${MAX_GETS} requests in one run`);
    const due = lastAt + spacingMs - Date.now();
    if (due > 0) await wait(due);
    gets += 1;
    lastAt = Date.now();
    return fetchImpl(u.href, { method: "GET", cache: "no-store", headers: { "User-Agent": USER_AGENT },
                               signal: AbortSignal.timeout(ms) });
  };
  async function fetchSite(target, init) {
    const u = new URL(String(target).replace(/^(?!\/|https?:)/, "/"), origin);
    if (init && init.method && String(init.method).toUpperCase() !== "GET") {
      throw new Error("the probe only sends GET");
    }
    const price = u.pathname === "/api/price";
    if (u.origin !== origin.origin || !(price || (DATA_PATH.test(u.pathname) && !u.search))) {
      throw new Error(`the probe may not request ${u.origin === origin.origin ? u.pathname : u.origin}`);
    }
    const ms = price ? priceTimeoutMs || DATA_TIMEOUT_MS : DATA_TIMEOUT_MS;
    let r = null, err = null;
    try { r = await once(u, ms); } catch (e) { err = e; }
    if (err || r.status === 429 || r.status >= 500) {
      await wait(retryPauseMs);
      r = await once(u, ms);
    }
    return r;
  }
  return { fetch: fetchSite, gets: () => gets };
}

/* -- the scan's clock ---------------------------------------------------- */

const isoDay = (t) => new Date(t * 1000).toISOString().slice(0, 10);
const dayEpoch = (iso) => Date.parse(iso + "T00:00:00Z") / 1000;
const addDays = (iso, n) => isoDay(dayEpoch(iso) + n * 86400);
const STAMP = /^(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2}):\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/;

/* Which daily bar the scan's levels end on -- scan.py's own rule, from what
   it publishes. `generated_at` is the scan's `now` on the MARKET's clock, the
   same instant _bar_is_forming read; the row's `data_age_days` is that date
   minus the frame's last bar. The last bar was DROPPED when it was dated
   after the scan's day, or was that day's bar with the session not yet closed
   (a stock: before `session.close` minutes; crypto, no session: always). */
function scanAsOf(generatedAt, dataAgeDays, session) {
  const m = STAMP.exec(String(generatedAt || ""));
  if (!m) return null;
  const age = Number.isFinite(+dataAgeDays) ? Math.trunc(+dataAgeDays) : 0;
  const day = m[1], minute = +m[2] * 60 + +m[3];
  const rawLast = addDays(day, -age);
  const forming = rawLast > day || (rawLast === day && (!session || minute < session.close));
  return { epoch: Date.parse(generatedAt) / 1000, day, minute, rawLast, forming };
}

/* The chart's daily bars cut to what the scan had, with the scan's own last
   close (the row's `price`) on the last bar: a scan run before the closing
   auction printed read a slightly different close for that one bar, and that
   is timing, not drift. `gapPct` says how far the chart's close for the bar
   is from the scan's. */
function alignDaily(daily, asOf, price) {
  const cut = daily.filter((b) => (asOf.forming ? isoDay(b.time) < asOf.rawLast : isoDay(b.time) <= asOf.rawLast));
  if (!cut.length) return { bars: [], why: "the chart has no daily bar the scan could have read" };
  const last = cut[cut.length - 1], lastDay = isoDay(last.time);
  if (!asOf.forming && lastDay !== asOf.rawLast) {
    return { bars: [], why: `the chart has no bar for ${asOf.rawLast} (its last is ${lastDay})` };
  }
  const known = price > 0;
  return {
    bars: known ? cut.slice(0, -1).concat([Object.assign({}, last, { close: price })]) : cut,
    lastDay,
    gapPct: known ? (last.close / price - 1) * 100 : null,
  };
}

const lastOf = (a) => a[a.length - 1];

/* The chart-side level for a plan: the engine's own average, min(200, bars)
   closes, over the CHART's bars. A plan on fewer than 200 was measured on
   every bar the scan had, so a chart that holds more says the scan read a
   cut-down history. Averaging the scan's own `sma_window` there would call a
   wrong level right, so the chart's count decides and the note names both. */
function levelOn(chart, bars, plan) {
  const said = +plan.sma_window, published = +plan.level;
  if (!(said > 0) || !(published > 0)) return { why: "the scan published no level or window" };
  if (bars.length < said) return { why: `the chart has ${bars.length} bars, the scan averaged ${said}` };
  const w = said < FULL_WINDOW ? Math.min(FULL_WINDOW, bars.length) : said;
  const level = lastOf(chart.smaArr(bars.map((b) => b.close), w));
  if (!(level > 0)) return { why: "the chart's bars give no average" };
  // Half a unit of the last published decimal on the level, and the same on
  // the one close taken from the row, which reaches the average as 1/window.
  const roundPct = 0.5 * 10 ** -PUBLISHED_DECIMALS * (1 + 1 / w) / published * 100;
  return { level, diffPct: (level / published - 1) * 100, roundPct,
           cut: w > said ? `the scan averaged ${said} bars, the chart holds ${bars.length}` : "" };
}

function line(market, symbol, tf, plan, extra) {
  return Object.assign({ market, symbol, tf, window: plan ? plan.sma_window : null,
    proxy: !!(plan && plan.sma_proxy), published: plan ? plan.level : null,
    chart: null, diffPct: null, verdict: "skip", note: "" }, extra);
}
/* How a difference reads: inside the tolerance; inside it once the published
   rounding is allowed for; inside it once the forming 4H bar is (the 4H leg
   says what that is); or a mismatch. The first three are all "ok" in the
   table, each with its reason in the note. */
function judged(diffPct, roundPct = 0, formingPct = 0) {
  const d = Math.abs(diffPct);
  if (d <= TOLERANCE_PCT) return "ok";
  if (d <= TOLERANCE_PCT + roundPct) return "ok-rounding";
  if (d <= TOLERANCE_PCT + roundPct + formingPct) return "ok-forming";
  return "mismatch";
}
const ROUNDING_NOTE = `inside the ${PUBLISHED_DECIMALS}-decimal rounding of the published level`;

/* -- one row ------------------------------------------------------------- */

const errText = (e) => {
  if (e && e.venueRefused) return "price source unavailable: the proxy's series is outside the scan's identity band";
  const msg = String((e && e.message) || e);
  return /^\d{3}$/.test(msg) ? `/api/price answered ${msg}` : `fetch failed (${msg.slice(0, 80)})`;
};
// Why a pull cannot stand in for the scan's frame (null: it can).
function unusable(meta, wantBasis) {
  if (!meta) return "the response carried no data";
  if (meta.degraded) return "the proxy served a coarser interval than asked";
  if (meta.partial) return `partial history (${meta.missing_windows || "?"} window(s) missing)`;
  if (wantBasis && meta.basis !== wantBasis) return `price basis is ${meta.basis || "unknown"}, the scan reads ${wantBasis}`;
  return null;
}

async function probeRow(chart, market, row, plans, generatedAt, with4h) {
  const sym = String(row.symbol || "");
  const out = [];
  const crypto = market === "crypto";
  const session = crypto ? null : chart.MOM_SESSION[market];
  const asOf = scanAsOf(generatedAt, row.data_age_days, session);
  const price = +row.price;
  const yf = crypto ? null : chart.yfTickerFor(sym, row.asset_type || market);
  const pull = async (range, interval) => {
    chart.clearDataMeta();
    if (crypto) {
      chart.setCrypto(chart.cryptoSrcFor(row), price > 0 ? price : null);
      return chart.vivekCryptoBars(sym, range, interval, true);
    }
    return chart.yahooBars(yf, range, interval, true);
  };

  const dailyTfs = ["1D", "3D", "1W"].filter((tf) => plans[tf]);
  const skipDaily = (why) => dailyTfs.forEach((tf) => out.push(line(market, sym, tf, plans[tf], { note: why })));
  if (!asOf) {
    skipDaily("the scan's generated_at could not be read");
  } else if (dailyTfs.length) {
    let daily = null, why = null;
    try {
      const [range, interval] = crypto ? CHART_CALLS.cryptoDaily : [chart.DAILY_RANGE, CHART_CALLS.stockDaily[1]];
      daily = await pull(range, interval);
      why = unusable(chart.dataMeta(), "adj");
    } catch (e) { why = errText(e); }
    const meta = chart.dataMeta() || {};
    const aligned = why ? null : alignDaily(daily, asOf, price);
    if (aligned && !aligned.bars.length) why = aligned.why;
    // A dividend that went ex AFTER the scan read its frame re-bases every
    // earlier bar the chart now serves; the scan's level was right when read.
    const div = meta.recent_div;
    if (!why && div && +div.date > 0) {
      const exDay = session ? chart.exchangeDay(+div.date, session.tz) : isoDay(+div.date);
      if (+div.date > asOf.epoch || (asOf.rawLast < asOf.day && exDay > asOf.rawLast)) {
        why = `re-based by a dividend that went ex ${exDay}, after the scan read its frame`;
      }
    }
    if (why) {
      skipDaily(why);
    } else {
      const frames = { "1D": aligned.bars,
                       "3D": chart.bucketBars(aligned.bars, CHART_CALLS.threeDaySec),
                       "1W": chart.resampleWeekly(aligned.bars) };
      for (const tf of dailyTfs) {
        const got = levelOn(chart, frames[tf], plans[tf]);
        if (got.why) { out.push(line(market, sym, tf, plans[tf], { note: got.why })); continue; }
        const notes = [`as of ${aligned.lastDay}`];
        if (plans[tf].sma_proxy) notes.push("short-history average");
        if (got.cut) notes.push(got.cut);
        if (tf === "1D" && aligned.gapPct != null && Math.abs(aligned.gapPct) >= 0.1) {
          notes.push(`the chart's close for that bar is ${signed(aligned.gapPct, 2)} from the scan's`);
        }
        const verdict = judged(got.diffPct, got.roundPct);
        if (verdict === "ok-rounding") notes.push(ROUNDING_NOTE);
        out.push(line(market, sym, tf, plans[tf], { chart: got.level, diffPct: got.diffPct,
          verdict: verdict === "mismatch" ? verdict : "ok", note: notes.join("; ") }));
      }
    }
  }

  // Stocks only: a crypto 4H plan is built on a venue's own 4h candles (see
  // the header), which runProbe says once per run instead of once per row.
  if (with4h && !crypto && plans["4H"] && asOf) {
    const plan = plans["4H"];
    let hourly = null, why = null;
    try {
      hourly = await pull(CHART_CALLS.hourly[0], CHART_CALLS.hourly[1]);
      why = unusable(chart.dataMeta(), null);
    } catch (e) { why = errText(e); }
    let best = null;
    if (!why) {
      // With and without the newest hourly bar (H4_FEED_LAG_BARS). The 4H bar
      // that was forming at the scan closed wherever the price went
      // afterwards, so its range is how far that one close can have moved the
      // average: a difference inside it is the forming bar, not drift.
      const seen = hourly.filter((b) => b.time <= asOf.epoch);
      for (let lag = 0; lag <= H4_FEED_LAG_BARS; lag++) {
        const h4 = chart.bucketBars(seen.slice(0, seen.length - lag), CHART_CALLS.fourHourSec);
        const got = levelOn(chart, h4, plan);
        if (got.why) { if (!best) best = { why: got.why }; continue; }
        const end = lastOf(h4);
        const slackPct = (end.high - end.low) / (+plan.sma_window * +plan.level) * 100;
        const cand = { level: got.level, diffPct: got.diffPct, cut: got.cut, slackPct, lag,
                       verdict: judged(got.diffPct, got.roundPct, slackPct) };
        const rank = (c) => (c.verdict === "mismatch" ? 1 : 0) * 1e9 + Math.abs(c.diffPct);
        if (!best || best.why || rank(cand) < rank(best)) best = cand;
      }
      if (best && best.why) why = best.why;
    }
    if (why) {
      out.push(line(market, sym, "4H", plan, { note: why }));
    } else {
      const notes = [best.lag ? "hourly bars up to the scan, less the newest" : "hourly bars up to the scan"];
      if (plan.sma_proxy) notes.push("short-history average");
      if (best.cut) notes.push(best.cut);
      if (best.verdict === "ok-rounding") notes.push(ROUNDING_NOTE);
      if (best.verdict === "ok-forming") notes.push(`inside the forming 4H bar's range (+/-${best.slackPct.toFixed(4)}%)`);
      out.push(line(market, sym, "4H", plan, { chart: best.level, diffPct: best.diffPct,
        verdict: best.verdict === "mismatch" ? best.verdict : "ok", note: notes.join("; ") }));
    }
  }
  return out;
}

/* -- which rows ---------------------------------------------------------- */

// A small seeded generator (xmur3 + mulberry32): the same seed, the same rows.
function seeded(seed) {
  let h = 1779033703 ^ seed.length;
  for (let i = 0; i < seed.length; i++) {
    h = Math.imul(h ^ seed.charCodeAt(i), 3432918353);
    h = (h << 13) | (h >>> 19);
  }
  let a = (h ^ (h >>> 16)) >>> 0;
  return () => {
    a = (a + 0x6D2B79F5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/* `count` rows of `rows`, in an order fixed by `seed`. When none of them is a
   short-history row and the market has one, the last pick gives way to it:
   the stand-in average is the level most likely to differ. */
function pickRows(rows, detail, count, seed) {
  const pool = rows.slice().sort((a, b) => String(a.symbol).localeCompare(String(b.symbol)));
  const rnd = seeded(seed);
  for (let i = pool.length - 1; i > 0; i--) {
    const j = Math.floor(rnd() * (i + 1));
    [pool[i], pool[j]] = [pool[j], pool[i]];
  }
  const isProxy = (r) => Object.values(((detail[r.symbol] || {}).plans) || {}).some((p) => p && p.sma_proxy);
  const picks = pool.slice(0, count);
  if (picks.length && !picks.some(isProxy)) {
    const spare = pool.slice(count).find(isProxy);
    if (spare) picks[picks.length - 1] = spare;
  }
  return picks;
}

/* -- the run ------------------------------------------------------------- */

async function readJson(site, file) {
  const r = await site.fetch(`/data/${file}`);
  if (!r.ok) throw new Error(`${file} answered ${r.status}`);
  return r.json();
}

/* One scan, read whole: the summary and its detail sidecar must be the same
   run (a scan can land between the two GETs; read once more, then give up). */
async function readScan(site, market) {
  for (let attempt = 0; attempt < 2; attempt++) {
    const main = await readJson(site, `${market}_vivek.json`);
    const detail = await readJson(site, `${market}_vivek_detail.json`);
    if (main && detail && main.generated_at && main.generated_at === detail.generated_at) {
      return { generatedAt: main.generated_at, rows: main.results || [], detail: detail.rows || {} };
    }
  }
  throw new Error(`${market}_vivek.json and its detail file are from different scans`);
}

async function runProbe(opts = {}) {
  const wanted = opts.symbols || [];                      // [{ market, symbol }]
  // Named symbols: only their markets are read at all.
  const markets = (opts.markets || MARKETS).filter((m) => !wanted.length || wanted.some((w) => w.market === m));
  const count = Math.max(1, Math.min(MAX_ROWS_PER_MARKET, opts.rows || ROWS_PER_MARKET));
  const seed = String(opts.seed || new Date().toISOString().slice(0, 10));
  const with4h = opts.with4h !== false;
  const base = opts.base || DEFAULT_BASE;
  // The chart is handed the site's fetch; the site waits on /api/price as
  // long as the chart itself does (PRICE_FETCH_TIMEOUT_MS, read off chart.js).
  let site = null;
  const chart = loadChart(opts.root || ROOT, { fetch: (url, init) => site.fetch(url, init),
                                               chartSrc: opts.chartSrc, indSrc: opts.indSrc });
  site = makeSite({ base, fetchImpl: opts.fetchImpl || globalThis.fetch, sleep: opts.sleep,
                    priceTimeoutMs: chart.PRICE_FETCH_TIMEOUT_MS, spacingMs: opts.spacingMs,
                    retryPauseMs: opts.retryPauseMs });
  const report = { seed, base, tolerancePct: TOLERANCE_PCT, failOnMismatch: FAIL_ON_MISMATCH,
                   markets, scans: [], lines: [], notes: [] };
  const now = opts.now || Date.now, started = now();
  const spent = () => now() - started >= (opts.budgetMs || RUN_BUDGET_MS);
  let unprobed = 0;

  for (const market of markets) {
    if (spent()) { report.notes.push(`${market}: not read (the run's time budget was spent)`); continue; }
    let scan;
    try { scan = await readScan(site, market); }
    catch (e) { report.notes.push(`${market}: scan files not read (${String(e.message || e).slice(0, 120)})`); continue; }
    let pool = scan.rows.filter((r) => r && r.symbol && scan.detail[r.symbol] && scan.detail[r.symbol].plans);
    if (market === "crypto") {
      // Like for like only: the proxy serves Yahoo's series, so only a row the
      // scan itself read from Yahoo can be rebuilt from it.
      const other = {};
      pool = pool.filter((r) => {
        if (r.data_source === "yahoo") return true;
        const k = String(r.data_source || "unknown");
        other[k] = (other[k] || 0) + 1;
        return false;
      });
      const left = Object.keys(other).sort().map((k) => `${other[k]} on ${k}`);
      if (left.length) {
        report.notes.push(`crypto: ${left.join(", ")} not probed (the chart reads that venue from the browser, ` +
          "or draws Yahoo candles under its levels; this probe reads only /api/price)");
      }
      if (with4h) report.notes.push("crypto: 4H levels not probed (the scan builds them on a venue's own 4h candles)");
    }
    const named = wanted.filter((w) => w.market === market).map((w) => w.symbol);
    let picks;
    if (named.length) {
      picks = named.map((s) => pool.find((r) => String(r.symbol).toUpperCase() === s)).filter(Boolean);
      const missing = named.filter((s) => !picks.some((r) => String(r.symbol).toUpperCase() === s));
      if (missing.length) report.notes.push(`${market}: no comparable row for ${missing.join(", ")}`);
    } else {
      picks = pickRows(pool, scan.detail, count, `${seed}:${market}`);
    }
    report.scans.push({ market, generatedAt: scan.generatedAt, rows: scan.rows.length,
                        comparable: pool.length, picked: picks.map((r) => r.symbol) });
    for (const row of picks) {
      if (spent()) { unprobed += 1; continue; }
      try {
        report.lines.push(...await probeRow(chart, market, row, scan.detail[row.symbol].plans, scan.generatedAt, with4h));
      } catch (e) {
        report.notes.push(`${market} ${row.symbol}: not compared (${String(e.message || e).slice(0, 120)})`);
      }
    }
  }
  if (unprobed) report.notes.push(`${unprobed} picked row(s) not probed (the run's time budget was spent)`);
  report.gets = site.gets();
  report.counts = { ok: 0, mismatch: 0, skip: 0 };
  for (const l of report.lines) report.counts[l.verdict] += 1;
  return report;
}

/* -- the report ---------------------------------------------------------- */

const signed = (x, dp) => (x >= 0 ? "+" : "") + x.toFixed(dp) + "%";
const num = (x) => (x == null || !isFinite(x) ? "-" : String(Number((+x).toPrecision(9))));
const VERDICT = { ok: "ok", mismatch: "MISMATCH", skip: "not compared" };

// The markets this run was asked for that gave not one compared level. An "OK"
// earned on one market must not cover for another: the headline says PARTIAL.
const silentMarkets = (report) => report.markets.filter((m) =>
  !report.lines.some((l) => l.market === m && l.verdict !== "skip"));
// Crypto on a day the scan read no coin from Yahoo leaves this probe nothing to
// compare BY DESIGN: named in the headline and the notes, not warned about.
const nothingToRead = (report, m) => m === "crypto" && report.scans.some((s) => s.market === m && !s.comparable);

function headline(report) {
  const c = report.counts, compared = c.ok + c.mismatch;
  if (!compared) return `NOTHING COMPARED (${c.skip} level(s) not comparable; the probe proved nothing)`;
  const silent = silentMarkets(report);
  const says = c.mismatch ? "MISMATCH" : silent.some((m) => !nothingToRead(report, m)) ? "PARTIAL" : "OK";
  return `${says} (` + (c.mismatch ? `${c.mismatch} of ${compared} level(s) outside` : `${compared} level(s) within`) +
    ` ${report.tolerancePct}%` + (c.skip ? `, ${c.skip} not compared` : "") +
    (silent.length ? `; nothing compared on ${silent.map((m) => m.toUpperCase()).join(", ")}` : "") + ")";
}

function renderMarkdown(report) {
  const out = ["## Chart vs scan levels", "",
    `**${headline(report)}**`, "",
    `Each published level rebuilt from the chart's own bars (/api/price through chart.js), as the scan saw them. ` +
    `Tolerance ${report.tolerancePct}%. ` +
    (report.failOnMismatch ? "A mismatch fails this run." : "Warning-only: a mismatch does not fail this run.") +
    ` Seed \`${report.seed}\`, ${report.gets} site requests.`, ""];
  for (const s of report.scans) {
    out.push(`- ${s.market.toUpperCase()}: scan of ${s.generatedAt}, ${s.rows} rows` +
      (s.comparable !== s.rows ? ` (${s.comparable} comparable)` : "") +
      `, probed ${s.picked.length ? s.picked.join(", ") : "none"}`);
  }
  for (const n of report.notes) out.push(`- ${n}`);
  out.push("", "| Market | Symbol | TF | Window | Published | Chart | Diff | Verdict | Note |",
    "|---|---|---|---:|---:|---:|---:|---|---|");
  for (const l of report.lines) {
    out.push(`| ${l.market.toUpperCase()} | ${l.symbol} | ${l.tf} | ${l.window == null ? "-" : l.window} | ` +
      `${num(l.published)} | ${num(l.chart)} | ${l.diffPct == null ? "-" : signed(l.diffPct, 4)} | ` +
      `${VERDICT[l.verdict]} | ${String(l.note || "").replace(/\|/g, "/")} |`);
  }
  return out.join("\n") + "\n";
}

// GitHub annotations: one per mismatch, one when nothing could be compared,
// else one per market that should have been and was not.
function annotations(report) {
  const out = [];
  for (const l of report.lines.filter((x) => x.verdict === "mismatch")) {
    out.push(`::warning title=Chart and scan disagree::${l.market.toUpperCase()} ${l.symbol} ${l.tf}: ` +
      `the chart's bars give ${num(l.chart)}, the scan published ${num(l.published)} (${signed(l.diffPct, 4)}, ` +
      `tolerance ${report.tolerancePct}%)`);
  }
  if (!(report.counts.ok + report.counts.mismatch)) {
    out.push("::warning title=Chart parity proved nothing::no published level could be rebuilt from the chart's bars this run");
  } else {
    for (const m of silentMarkets(report).filter((x) => !nothingToRead(report, x))) {
      out.push(`::warning title=Chart parity proved nothing on ${m.toUpperCase()}::no published ` +
        `${m.toUpperCase()} level could be compared this run (the run summary says why)`);
    }
  }
  return out;
}

const exitCode = (report, failOnMismatch = FAIL_ON_MISMATCH) => (!failOnMismatch ? 0
  : report.counts.mismatch > 0 ? 1 : report.counts.ok > 0 ? 0 : 2);

/* -- command line -------------------------------------------------------- */

function parseArgs(argv, env = {}) {
  const opts = {};
  const val = (flag, envName) => {
    const i = argv.indexOf(flag);
    const v = i >= 0 ? argv[i + 1] : env[envName];
    return v == null || String(v).trim() === "" ? null : String(v).trim();
  };
  const rows = val("--rows", "PROBE_ROWS");
  if (rows != null) {
    if (!/^\d+$/.test(rows) || +rows < 1 || +rows > MAX_ROWS_PER_MARKET) {
      throw new Error(`--rows is 1 to ${MAX_ROWS_PER_MARKET}`);
    }
    opts.rows = +rows;
  }
  const markets = val("--markets", null);
  if (markets != null) {
    opts.markets = markets.split(",").map((m) => m.trim().toLowerCase()).filter(Boolean);
    const bad = opts.markets.filter((m) => !MARKETS.includes(m));
    if (bad.length || !opts.markets.length) throw new Error(`--markets takes ${MARKETS.join(",")}`);
  }
  const symbols = val("--symbols", "PROBE_SYMBOLS");
  if (symbols != null) {
    opts.symbols = symbols.split(",").map((s) => s.trim()).filter(Boolean).map((s) => {
      const m = /^([a-z]+):([A-Za-z0-9.\-]{1,12})$/.exec(s);
      if (!m || !MARKETS.includes(m[1])) throw new Error(`--symbols takes market:SYMBOL pairs, not "${s.slice(0, 24)}"`);
      return { market: m[1], symbol: m[2].toUpperCase() };
    });
    if (!opts.symbols.length || opts.symbols.length > MAX_SYMBOLS) throw new Error(`--symbols takes 1 to ${MAX_SYMBOLS} names`);
  }
  const seed = val("--seed", "PROBE_SEED");
  if (seed != null) {
    if (!/^[A-Za-z0-9:_.\-]{1,40}$/.test(seed)) throw new Error("--seed is up to 40 letters, digits or : _ . -");
    opts.seed = seed;
  }
  const base = val("--base", null);
  if (base != null) opts.base = base;
  const json = val("--json", null);
  if (json != null) opts.json = json;
  if (argv.includes("--no-4h")) opts.with4h = false;
  return opts;
}

// The step summary is a convenience: failing to write it must not cost the run.
function toSummary(env, text) {
  if (!env.GITHUB_STEP_SUMMARY) return;
  try { fs.appendFileSync(env.GITHUB_STEP_SUMMARY, text); }
  catch (e) { console.log(`::warning title=Chart parity summary not written::${String((e && e.message) || e).slice(0, 160)}`); }
}

async function main(argv = process.argv.slice(2), env = process.env) {
  try {
    const opts = parseArgs(argv, env);
    const report = await runProbe(opts);
    if (opts.json) fs.writeFileSync(opts.json, JSON.stringify(report, null, 1));
    const md = renderMarkdown(report);
    console.log(md);
    toSummary(env, md);
    for (const a of annotations(report)) console.log(a);
    console.log(`CHART PARITY: ${headline(report)}`);
    return exitCode(report);
  } catch (e) {
    // The probe itself failed (not the chart): loud, and red only once the
    // switch is on.
    const msg = String((e && e.stack) || e).split("\n").slice(0, 3).join(" / ");
    console.log(`::warning title=Chart parity probe did not run::${msg}`);
    console.log(`CHART PARITY: PROBE FAILED (${String((e && e.message) || e).slice(0, 160)})`);
    toSummary(env, `## Chart vs scan levels\n\n**The probe did not run:** ${msg}\n`);
    return FAIL_ON_MISMATCH ? 2 : 0;
  }
}

module.exports = {
  FAIL_ON_MISMATCH, TOLERANCE_PCT, PUBLISHED_DECIMALS, DEFAULT_BASE, MARKETS, ROWS_PER_MARKET,
  MAX_ROWS_PER_MARKET, MAX_SYMBOLS, MAX_GETS, CHART_CALLS, H4_FEED_LAG_BARS, SLICED_CONSTS, SLICED_FUNCTIONS,
  SUPPLIED, FULL_WINDOW, RUN_BUDGET_MS, RETRY_PAUSE_MS, DATA_TIMEOUT_MS,
  loadChart, sliceChart, namesIn, fnSrc, constSrc, makeSite, scanAsOf, alignDaily, levelOn, judged, probeRow, pickRows, seeded,
  runProbe, renderMarkdown, annotations, headline, exitCode, parseArgs, main,
};

if (require.main === module) {
  main().then((code) => { process.exitCode = code; });
}
