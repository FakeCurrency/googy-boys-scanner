#!/usr/bin/env node
/* The chart and the engine build the SAME bars -- the chart's half of the proof
   (finding #54, 2026-12-22).

   A VIVEK chart draws the engine's level, stop and markers over candles the
   browser resamples itself. The two agreed when measured by hand and nothing
   kept it that way. tests/test_chart_engine_parity.py writes what the ENGINE
   (scanner/vivek.py) makes of the frozen history into
   tests/fixtures/chart_engine_parity.json and fails when that file drifts from
   the engine; this suite runs the SHIPPED chart code over the same history and
   must reproduce the file. Neither side can move alone.

   The chart's functions are sliced out of public/js/chart.js by
   scripts/chart_parity_probe.js loadChart() -- the loader the nightly live
   probe uses too, so a rename in chart.js is red here, on the push.

   WHAT IS COMPARED
     * daily bars: the proxy's session-open stamps (computed by Python's
       zoneinfo, in the file) through toExchangeDates must land on the
       engine's dates, in both DST regimes, Sydney and New York;
     * 3-Day bars: stamp, sessions held and every price, exactly;
     * weekly bars: sessions held and every price, exactly. The STAMP is
       deliberately not compared for equality: the engine labels a week by
       its Friday, the chart stamps the week's last session, and 108 of the
       3,189 weeks here differ on purpose (a Friday holiday, or the forming
       week). Pinned instead: the distance between the two (`back`), and that
       the chart's own marker lookup puts an engine date on that candle;
     * the level: smaArr on the chart's bars against the engine's published
       level at several as-of points, short-history stand-ins included, and
       the "SMA 200" line the chart actually draws;
     * a 7-day calendar (crypto's) and a 4H leg across both DST switches.

   Then the nightly probe's own arithmetic, offline: a fake site built from
   the same history and the engine's levels, so the as-of alignment, the
   verdicts and the read-only fences are tested without the network.

   Mutations are kept as tests ("a chart that ... is caught"): each breaks a
   COPY of the shipped chart source in memory and must turn its check red.

   Run with: node test/chart_engine_parity.test.js
*/
"use strict";
const assert = require("assert").strict;
const crypto = require("crypto");
const fs = require("fs");
const path = require("path");

// No test here may reach the network. Every probe test hands runProbe a fake
// site; one that forgot to would otherwise GET the live site from CI.
const OFFLINE = () => { throw new Error("chart_engine_parity.test.js must not reach the network"); };
globalThis.fetch = OFFLINE;
require("net").Socket.prototype.connect = OFFLINE;

const ROOT = path.join(__dirname, "..");
const P = require(path.join(ROOT, "scripts", "chart_parity_probe.js"));
const EXP = JSON.parse(fs.readFileSync(path.join(ROOT, "tests", "fixtures", "chart_engine_parity.json"), "utf8"));
const CHART_SRC = fs.readFileSync(path.join(ROOT, "public", "js", "chart.js"), "utf8");
const IND_SRC = fs.readFileSync(path.join(ROOT, "public", "js", "chart-indicators.js"), "utf8");
const REGEN = "python3 tests/test_chart_engine_parity.py --write";

let passed = 0, failed = 0;
const QUEUE = [];
function test(name, fn) { QUEUE.push({ name, fn }); }
const suite = (name) => QUEUE.push({ suite: name });
async function runQueue() {
  for (const item of QUEUE) {
    if (item.suite) { console.log(`\n-- ${item.suite} --`); continue; }
    try { await item.fn(); console.log(`  ok    ${item.name}`); passed++; }
    catch (e) { console.error(`  FAIL  ${item.name}\n     ${e.stack || e.message}`); failed++; }
  }
}

/* ── helpers ───────────────────────────────────────────────────────────── */
const DAY = 86400;
const FIELDS = ["open", "high", "low", "close", "volume"];
// A float average against the engine's: the same closes summed in another
// order agree to ~1e-13; one different bar moves a 200-bar average ~1e-5.
const LEVEL_REL = 1e-9;
const dayEpoch = (iso) => Date.parse(iso + "T00:00:00Z") / 1000;
const isoDay = (t) => new Date(t * 1000).toISOString().slice(0, 10);
const isoTime = (t) => new Date(t * 1000).toISOString().replace(".000Z", "Z");
const addDays = (iso, n) => isoDay(dayEpoch(iso) + n * DAY);
const last = (a) => a[a.length - 1];
const round8 = (x) => Math.round(x * 1e8) / 1e8;

const HISTORY = {};
function history(sym) {
  if (!HISTORY[sym]) {
    const doc = JSON.parse(fs.readFileSync(path.join(ROOT, "tests", "fixtures", "history", "asx", sym + ".json"), "utf8"));
    HISTORY[sym] = doc.bars.map((b) => ({ day: b[0], open: b[1], high: b[2], low: b[3], close: b[4], volume: b[5] }));
  }
  return HISTORY[sym];
}
const NAMES = Object.keys(EXP.symbols);
const bar = (r, time) => ({ time, open: r.open, high: r.high, low: r.low, close: r.close, volume: r.volume });
// The UTC offset (minutes) of the session open of daily bar `i`, from the file.
function offsetAt(runs, i) {
  let off = runs[0][1];
  for (const [from, minutes] of runs) { if (from <= i) off = minutes; else break; }
  return off;
}
const openEpoch = (r, i, runs, openMin) => dayEpoch(r.day) + openMin * 60 - offsetAt(runs, i) * 60;
// Daily bars as /api/price serves them: stamped at the session OPEN, in UTC.
const served = (rows, runs, openMin) => rows.map((r, i) => bar(r, openEpoch(r, i, runs, openMin)));
// Daily bars already on a calendar date at 00:00Z (crypto; a saved scan file).
const dated = (rows) => rows.map((r) => bar(r, dayEpoch(r.day)));

const sha16 = (buf) => crypto.createHash("sha256").update(buf).digest("hex").slice(0, 16);
function digestField(bars, field) {
  const b = Buffer.alloc(8 * bars.length);
  bars.forEach((x, i) => b.writeDoubleBE(x[field], i * 8));
  return sha16(b);
}
function digestTimes(bars) {
  const b = Buffer.alloc(8 * bars.length);
  bars.forEach((x, i) => b.writeBigInt64BE(BigInt(x.time), i * 8));
  return sha16(b);
}
function digestDaily(bars) {
  const b = Buffer.alloc(48 * bars.length);
  bars.forEach((x, i) => {
    b.writeBigInt64BE(BigInt(x.time), i * 48);
    FIELDS.forEach((f, k) => b.writeDoubleBE(x[f], i * 48 + 8 + k * 8));
  });
  return sha16(b);
}
// How many input bars each resampled bar holds, read off the chart's OWN
// aggregation: with every volume set to 1 the summed volume is the count.
const ones = (bars) => bars.map((b) => Object.assign({}, b, { volume: 1 }));
const held = (resampled) => resampled.map((b) => String(b.volume)).join("");
// The engine's labels: `first`, then one step per character.
function labels(sec, unitDays) {
  const out = [sec.first];
  for (const ch of sec.step) out.push(addDays(last(out), +ch * unitDays));
  return out;
}

/* ── the checks (each takes the chart under test, so a mutant can be run) ── */

// The proxy's daily bars for an ASX name -> the chart's exchange dates.
function checkDaily(chart, name) {
  const sym = EXP.symbols[name], rows = history(name);
  const sess = chart.tickerSession(sym.yf);
  assert.deepEqual(sess, chart.MOM_SESSION.asx, `${sym.yf} is not read on the ASX's clock`);
  const raw = served(rows, sym.open_utc, EXP.session.asx.open);
  const out = chart.toExchangeDates(raw, sess);
  assert.equal(out.length, rows.length, `${name}: ${rows.length} sessions became ${out.length} daily bars`);
  out.forEach((b, i) => {
    if (b.time !== dayEpoch(rows[i].day)) {
      assert.fail(`${name}: the session of ${rows[i].day} (served at ${isoTime(raw[i].time)}) is dated ${isoTime(b.time)} by the chart`);
    }
  });
  assert.equal(digestDaily(out), sym.daily,
    `${name}: the history fixture is not the one the expected file was written from (${REGEN})`);
  return out;
}

function resampled(chart, daily, tf) {
  return tf === "3D" ? chart.bucketBars(daily, 3 * DAY) : chart.resampleWeekly(daily);
}

// 3-Day or weekly bars against the engine's section `sec`.
function checkBars(chart, name, daily, sec, tf) {
  const got = resampled(chart, daily, tf);
  const counts = held(resampled(chart, ones(daily), tf));
  const want = labels(sec, tf === "3D" ? 3 : 7);
  assert.equal(want.length, sec.n, `${name} ${tf}: the expected file's own stamps and count disagree`);
  for (let i = 0; i < Math.max(got.length, want.length); i++) {
    // The chart stamps a week with its LAST SESSION, `back` days before the
    // engine's Friday label; a 3-Day bar carries the engine's own stamp.
    const stamp = want[i] == null ? "none" : addDays(want[i], tf === "1W" ? -sec.back[i] : 0);
    const mine = got[i] ? isoTime(got[i].time) : "none";
    if (mine !== (stamp === "none" ? stamp : stamp + "T00:00:00Z") || counts[i] !== sec.counts[i]) {
      assert.fail(`${name} ${tf} bar ${i}: the chart's is stamped ${mine} holding ${counts[i] || 0} session(s); ` +
        `the engine's is ${want[i] || "none"}` + (tf === "1W" ? ` (last session ${stamp})` : "") +
        ` holding ${sec.counts[i] || 0}`);
    }
  }
  FIELDS.forEach((f, k) => assert.equal(digestField(got, f), sec.ohlcv[k],
    `${name} ${tf}: same bars, but the chart's ${f} values are not the engine's`));
  const plain = (i) => [want[i], got[i].open, got[i].high, got[i].low, got[i].close, got[i].volume];
  const n = got.length;
  assert.deepEqual([plain(0), plain(1)], sec.head, `${name} ${tf}: first two bars`);
  assert.deepEqual([plain(n - 2), plain(n - 1)], sec.tail, `${name} ${tf}: last two bars`);
  return { got, want };
}

// An engine marker is a DATE (its bar's label). The chart finds the candle
// with barAtDate: it must be the candle built from that bar's sessions.
function checkMarkers(chart, name, tf, got, want, every) {
  for (let i = 0; i < want.length; i += every) {
    assert.equal(chart.barAtDate(got, want[i]), got[i],
      `${name} ${tf}: an engine marker dated ${want[i]} lands on another candle`);
  }
  assert.equal(chart.barAtDate(got, last(want)), last(got), `${name} ${tf}: the newest marker`);
}

// The level at every as-of cut, and the line the chart draws for it.
function checkLevels(chart, name, daily, sma, tally) {
  sma.cuts.forEach((n, i) => {
    const cut = daily.slice(0, n);
    const frames = { "1D": cut, "3D": resampled(chart, cut, "3D"), "1W": resampled(chart, cut, "1W") };
    for (const tf of ["1D", "3D", "1W"]) {
      const [bars, level] = sma[tf][i], frame = frames[tf];
      assert.equal(frame.length, bars, `${name} ${tf} after ${n} sessions: the chart has ${frame.length} bars, the engine ${bars}`);
      const drawn = chart.barsToVivekTF(frame).lines.find((l) => /^SMA 200\b/.test(l.name));
      if (level === null) {
        assert.ok(bars < EXP.engine.min_tf_bars, `${name} ${tf}: no level on ${bars} bars`);
        tally.none += 1;
        continue;
      }
      const w = Math.min(EXP.engine.sma, bars);
      const mine = last(chart.smaArr(frame.map((b) => b.close), w));
      const rel = Math.abs(mine / level - 1);
      assert.ok(rel <= LEVEL_REL,
        `${name} ${tf} after ${n} sessions: the chart's bars average ${mine}, the engine published ${level} (window ${w})`);
      tally.max = Math.max(tally.max, rel);
      if (bars >= EXP.engine.sma) {
        // What is on screen: the "SMA 200" line ends on the newest candle at the engine's level.
        assert.ok(drawn, `${name} ${tf}: no "SMA 200" line on ${bars} bars`);
        assert.equal(last(drawn.data).value, mine, `${name} ${tf}: the drawn line is not smaArr(close, 200)`);
        assert.equal(last(drawn.data).time, last(frame).time);
        tally.full += 1;
      } else {
        // A short history gets NO drawn 200: the level on screen is the plan's own line.
        assert.equal(drawn, undefined, `${name} ${tf}: a "SMA 200" line on only ${bars} bars`);
        tally.proxy += 1;
        // ... and, in a chart.js that takes the plan's window (finding #55), a
        // drawn average of its own: that line must end at the engine's level
        // too. (On exactly min_tf_bars bars it is one point, which is no line.)
        if (chart.barsToVivekTF.length > 1 && bars > EXP.engine.min_tf_bars) {
          const own = chart.barsToVivekTF(frame, w).lines.find((l) => l.proxy);
          assert.ok(own, `${name} ${tf}: no short-history line on ${bars} bars`);
          const end = last(own.data);
          assert.ok(end.time === last(frame).time && Math.abs(end.value / level - 1) <= LEVEL_REL,
            `${name} ${tf} after ${n} sessions: the drawn short-history line ends at ${end.value}, the engine published ${level}`);
        }
      }
    }
  });
}

const sevenDayRows = (name) => history(name).map((r, i) => Object.assign({}, r, { day: addDays(EXP.seven_day.start, i) }));

// The 4H leg's hourly bars: one flat bar per pattern entry from the session open.
function hourlyLeg() {
  const leg = EXP.four_hour, sym = EXP.symbols[leg.symbol], rows = history(leg.symbol);
  const from = rows.length - leg.sessions, out = [];
  rows.slice(from).forEach((r, k) => {
    const open = openEpoch(r, from + k, sym.open_utc, EXP.session.asx.open);
    leg.pattern.forEach((field, h) => {
      out.push({ time: open + h * 3600, open: r[field], high: r[field], low: r[field], close: r[field], volume: r.volume });
    });
  });
  return out;
}

function checkFourHour(chart) {
  const leg = EXP.four_hour, sec = leg["4H"], hourly = hourlyLeg();
  const got = chart.bucketBars(hourly, 4 * 3600);
  assert.equal(got.length, sec.n, `4H: the chart has ${got.length} bars, the engine ${sec.n}`);
  assert.equal(held(chart.bucketBars(ones(hourly), 4 * 3600)), sec.counts, "4H: the chart's bars hold other hours than the engine's");
  assert.equal(digestTimes(got), sec.times,
    `4H: the chart's bars start at other times than the engine's (chart ${isoTime(got[0].time)}, ${isoTime(got[1].time)}; engine ${sec.head[0][0]}, ${sec.head[1][0]})`);
  FIELDS.forEach((f, k) => assert.equal(digestField(got, f), sec.ohlcv[k], `4H: the chart's ${f} values are not the engine's`));
  const plain = (b) => [isoTime(b.time), b.open, b.high, b.low, b.close, b.volume];
  assert.deepEqual(got.slice(0, 2).map(plain), sec.head);
  assert.deepEqual(got.slice(-2).map(plain), sec.tail);
  const [bars, level] = leg.level;
  assert.equal(got.length, bars);
  const mine = last(chart.smaArr(got.map((b) => b.close), Math.min(EXP.engine.sma, bars)));
  assert.ok(Math.abs(mine / level - 1) <= LEVEL_REL, `4H level: chart ${mine}, engine ${level}`);
  return got;
}

/* ── mutants: a broken COPY of the shipped chart ───────────────────────── */

// The chart sources with `from` replaced by `to` inside one named function of
// chart.js (or, with fn === null, anywhere in chart-indicators.js).
function mutantSources(fn, from, to) {
  if (fn) {
    const body = P.fnSrc(CHART_SRC, fn);
    assert.equal(body.split(from).length - 1, 1, `mutation target moved: ${fn} no longer contains "${from}" once`);
    return { chartSrc: CHART_SRC.replace(body, body.replace(from, to)), indSrc: IND_SRC };
  }
  assert.equal(IND_SRC.split(from).length - 1, 1, `mutation target moved: chart-indicators.js no longer contains "${from}" once`);
  return { chartSrc: CHART_SRC, indSrc: IND_SRC.replace(from, to) };
}
const withMutant = (fn, from, to, body) => body(P.loadChart(ROOT, mutantSources(fn, from, to)));
const MONDAY_WEEKS = ["resampleWeekly", "((dow + 1) % 7)", "((dow + 6) % 7)"];
const LATE_3D = ["bucketBars", "Math.floor(b.time / widthSec)", "Math.floor((b.time + 86400) / widthSec)"];

/* ═══════════════ the wiring ═══════════════════════════════════════════════ */
suite("the chart's own code, sliced by name");

const CHART = P.loadChart();

test("the loader takes the three resamplers and their callers out of the shipped chart.js", () => {
  for (const fn of ["bucketBars", "resampleWeekly", "toExchangeDates", "barAtDate", "yahooBars", "vivekCryptoBars"]) {
    assert.ok(P.SLICED_FUNCTIONS.includes(fn), `${fn} is not sliced`);
    assert.equal(typeof CHART[fn], "function");
    assert.ok(CHART_SRC.includes(CHART[fn].toString()), `${fn} is not the shipped source`);
  }
  assert.ok(IND_SRC.includes(CHART.smaArr.toString()), "smaArr is chart-indicators.js's own");
});

test("a function chart.js no longer declares fails the load by name", () => {
  assert.throws(() => P.fnSrc(CHART_SRC, "noSuchChartFunction"), /declares function noSuchChartFunction 0 times/);
  assert.throws(() => P.constSrc(CHART_SRC, "NO_SUCH_CONST"), /declares const NO_SUCH_CONST 0 times/);
});

test("a name a later chart.js hands the sliced code is taken along, constant or helper", async () => {
  // chart.js changes most weeks. On 22 Dec alone the crypto refusal gained a
  // look-back constant and a helper (finding #59) and the short-history line
  // began to read VIVEK_MIN_TF_BARS (#55). A loader that took only the names on
  // its lists would answer "<name> is not defined", and only in the branch that
  // reads it, which is how such a hole stays unseen.
  const decl = P.constSrc(CHART_SRC, "venueRefused"), was = decl.replace(/^const venueRefused =/, "").replace(/;$/, "");
  assert.ok(was.length > 20 && was.length < decl.length - 20, "venueRefused is no longer one const");
  const later = CHART_SRC.replace(decl, () => `const PARITY_WEEK = 7;
  const parityLookBack = parityWeeks(2);
  function parityWeeks(n) { return n * PARITY_WEEK; }
  function parityElsewhere() {
    const parityLookBack = 1;              // another function's local of the same name
    return parityLookBack;
  }
  const parityPage = document.title;       // these need a page, and none of them is used below:
  const parityKey = document.title;        // a word in a string, a key, a property,
  const parityProp = document.title;       // a parameter and a local
  const parityParam = document.title;
  const parityLocal = document.title;
  const venueRefused = (...parityParam) => {
    const parityLocal = (${was})(...parityParam);
    return Object.assign(parityLocal, { parityKey: parityLookBack, say: "parityPage", p: parityLocal.parityProp });
  };`);
  const now = [...P.sliceChart(CHART_SRC).keys()], then = [...P.sliceChart(later).keys()];
  assert.deepEqual(then.filter((n) => !now.includes(n)).sort(), ["PARITY_WEEK", "parityLookBack", "parityWeeks"],
    "exactly what venueRefused leans on, and nothing that only shares a word with it");
  assert.deepEqual(now.filter((n) => P.SUPPLIED.includes(n)), [], "what loadChart supplies is never sliced");
  // Run it: a proxy series closing at three times the scan's price is refused,
  // as the chart's own refusal, by this chart.js and by the later one.
  const fetch = async () => ({ ok: true, status: 200,
    json: async () => ({ ok: true, candles: [{ time: 0, open: 3, high: 3, low: 3, close: 3, volume: 1 }] }) });
  for (const [chartSrc, days] of [[CHART_SRC, null], [later, 14]]) {
    const chart = P.loadChart(ROOT, { chartSrc, fetch });
    chart.setCrypto("yahoo", 1);
    let refusal = null;
    try { await chart.vivekCryptoBars("COIN", "5y", "1d", true); } catch (e) { refusal = e; }
    assert.ok(refusal && refusal.venueRefused === true, `refused as: ${refusal && refusal.message}`);
    if (days) assert.equal(refusal.parityKey, days);
  }
});

test("the probe asks for what the VIVEK chart asks for, and buckets as it does", () => {
  const vf = P.fnSrc(CHART_SRC, "vivekFallback"), C = P.CHART_CALLS;
  const has = (s) => assert.ok(vf.includes(s), `vivekFallback no longer contains: ${s}`);
  assert.equal(C.stockDaily[0], "DAILY_RANGE");
  has(`yahooBars(yfTickerFor(SYM, assetType), ${C.stockDaily[0]}, "${C.stockDaily[1]}", true)`);
  has(`vivekCryptoBars(SYM, "${C.cryptoDaily[0]}", "${C.cryptoDaily[1]}", true)`);
  has(`vivekCryptoBars(SYM, "${C.hourly[0]}", "${C.hourly[1]}")`);
  has(`yahooBars(yfTickerFor(SYM, assetType), "${C.hourly[0]}", "${C.hourly[1]}")`);
  assert.equal(C.threeDaySec, 3 * DAY);
  has("bucketBars(daily, 3 * 86400)");
  has("resampleWeekly(daily)");
  assert.equal(C.fourHourSec, 4 * 3600);
  has("bucketBars(intraday, 4 * 3600)");
});

test("the chart's session clocks are the engine's", () => {
  // The probe tells a forming bar from a final one off MOM_SESSION's close;
  // the engine decides the same thing off config.VIVEK_JOURNAL_SESSION.
  assert.deepEqual(JSON.parse(JSON.stringify(CHART.MOM_SESSION)), EXP.session);
});

test("a row is requested under the engine's own Yahoo ticker", () => {
  for (const name of NAMES) assert.equal(CHART.yfTickerFor(name, "asx"), EXP.symbols[name].yf);
  assert.equal(CHART.yfTickerFor("PEP", "nasdaq"), "PEP");
  assert.equal(CHART.yfTickerFor("XMR", "crypto"), "XMR-USD");
  assert.equal(CHART.tickerSession("XMR-USD"), null, "crypto bars are UTC days already and are left as served");
});

/* ═══════════════ daily bars ═══════════════════════════════════════════════ */
suite("daily bars land on the engine's dates");

const DAILY = {};
test("every ASX session, served at its open in UTC, is dated as the engine dates it", () => {
  let shifted = 0, total = 0;
  for (const name of NAMES) {
    DAILY[name] = checkDaily(CHART, name);
    const sym = EXP.symbols[name], rows = history(name);
    assert.equal(rows.length, sym.bars);
    assert.equal(rows[0].day, sym.first);
    assert.equal(last(rows).day, sym.last);
    served(rows, sym.open_utc, EXP.session.asx.open).forEach((b, i) => { total += 1; if (isoDay(b.time) !== rows[i].day) shifted += 1; });
  }
  assert.equal(total, EXP.totals.daily);
  // Not a vacuous pass: under daylight saving the served stamp's UTC date is
  // the day BEFORE the session, which is the case the re-stamp exists for.
  assert.ok(shifted > 5000 && shifted < total - 5000, `${shifted} of ${total} sessions carry the previous UTC date`);
});

test("both Sydney offsets are in the history, as zoneinfo sees them", () => {
  for (const name of NAMES) {
    const offs = new Set(EXP.symbols[name].open_utc.map((r) => r[1]));
    assert.deepEqual([...offs].sort((a, b) => a - b), [600, 660], name);
  }
});

test("a bar already on its date, a live bar stamped late in the session, and a repeated date", () => {
  const name = "CBA", sym = EXP.symbols[name], rows = history(name), sess = CHART.MOM_SESSION.asx;
  assert.deepEqual(CHART.toExchangeDates(DAILY[name], sess), DAILY[name], "re-stamping twice moves nothing");
  // The newest bar of a live response is stamped at the last trade, 16:10 Sydney.
  const raw = served(rows, sym.open_utc, EXP.session.asx.open);
  const live = raw.slice(0, -1).concat([Object.assign({}, last(raw), { time: last(raw).time + 370 * 60 })]);
  assert.equal(last(CHART.toExchangeDates(live, sess)).time, dayEpoch(last(rows).day));
  // The same session twice (a repeated live bar): the second replaces the first.
  const twice = raw.concat([Object.assign({}, last(raw), { time: last(raw).time + 600, close: 1.23 })]);
  const out = CHART.toExchangeDates(twice, sess);
  assert.equal(out.length, rows.length);
  assert.equal(last(out).close, 1.23);
});

test("New York sessions keep their date in both DST regimes", () => {
  const leg = EXP.new_york, rows = history(leg.symbol), sess = CHART.tickerSession("PEP");
  assert.deepEqual(sess, CHART.MOM_SESSION.nasdaq);
  assert.deepEqual([...new Set(leg.open_utc.map((r) => r[1]))].sort((a, b) => a - b), [-300, -240]);
  const raw = served(rows, leg.open_utc, EXP.session.nasdaq.open);
  CHART.toExchangeDates(raw, sess).forEach((b, i) => {
    if (b.time !== dayEpoch(rows[i].day)) assert.fail(`the New York session of ${rows[i].day} is dated ${isoTime(b.time)}`);
  });
  // ... and a date at 00:00Z is not read on New York's clock (20:00 the evening before).
  assert.deepEqual(CHART.toExchangeDates(dated(rows), sess).map((b) => b.time), rows.map((r) => dayEpoch(r.day)));
});

/* ═══════════════ 3-Day and weekly bars ════════════════════════════════════ */
suite("3-Day and weekly candles are the engine's bars");

const BARS = {};
test("3-Day: every bar's stamp, sessions and prices on all twelve names", () => {
  let n = 0;
  for (const name of NAMES) {
    const r = checkBars(CHART, name, DAILY[name], EXP.symbols[name]["3D"], "3D");
    checkMarkers(CHART, name, "3D", r.got, r.want, 37);
    BARS[name] = { "3D": r };
    n += r.got.length;
  }
  assert.equal(n, EXP.totals["3D"]);
});

test("weekly: every bar's sessions and prices; the stamp is the last session, not the Friday", () => {
  let n = 0, differs = 0, forming = 0;
  for (const name of NAMES) {
    const sec = EXP.symbols[name]["1W"];
    const r = checkBars(CHART, name, DAILY[name], sec, "1W");
    BARS[name]["1W"] = r;
    n += r.got.length;
    r.got.forEach((b, i) => { if (isoDay(b.time) !== r.want[i]) differs += 1; });
    if (isoDay(last(r.got).time) !== last(r.want)) forming += 1;
    // Every engine label is a Friday; the chart's stamp is inside that week.
    r.want.forEach((label, i) => {
      assert.equal(new Date(label + "T00:00:00Z").getUTCDay(), 5, `${name}: engine label ${label}`);
      assert.ok(+sec.back[i] >= 0 && +sec.back[i] <= 6);
    });
  }
  assert.equal(n, EXP.totals["1W"]);
  // The deliberate difference, counted: equal prices under a different stamp.
  assert.equal(differs, EXP.totals.weekly_stamp_differs);
  assert.equal(forming, EXP.totals.weekly_stamp_differs_forming);
  assert.ok(differs > forming && forming > 0, "holiday weeks AND forming weeks are both in the history");
});

test("an engine weekly marker (dated by the Friday) lands on that week's candle, holiday and forming weeks included", () => {
  for (const name of NAMES) checkMarkers(CHART, name, "1W", BARS[name]["1W"].got, BARS[name]["1W"].want, 1);
});

/* ═══════════════ the level ════════════════════════════════════════════════ */
suite("the 200 SMA level");

test("smaArr on the chart's bars is the engine's level at every as-of cut, short histories included", () => {
  const tally = { full: 0, proxy: 0, none: 0, max: 0 };
  for (const name of NAMES) checkLevels(CHART, name, DAILY[name], EXP.symbols[name].sma, tally);
  assert.deepEqual([tally.full, tally.proxy, tally.none],
    [EXP.totals.levels, EXP.totals.levels_proxy, EXP.totals.levels_none]);
  assert.ok(tally.max < 1e-11, `largest relative difference ${tally.max}`);
});

test("the cuts cover every position of a forming week and of a forming 3-Day bar", () => {
  const week = new Set(), three = new Set();
  for (const name of NAMES) {
    const sma = EXP.symbols[name].sma, rows = history(name);
    assert.ok(sma.cuts.length >= 8);
    for (const n of sma.cuts.slice(-5)) {
      week.add(new Date(rows[n - 1].day + "T00:00:00Z").getUTCDay());
      three.add((dayEpoch(rows[n - 1].day) / DAY) % 3);
    }
  }
  assert.deepEqual([...week].sort((a, b) => a - b), [1, 2, 3, 4, 5]);
  assert.deepEqual([...three].sort((a, b) => a - b), [0, 1, 2]);
});

/* ═══════════════ a 7-day calendar and 4H ══════════════════════════════════ */
suite("a 7-day calendar (crypto's) and the 4H bars");

function checkSevenDay(chart) {
  const tally = { full: 0, proxy: 0, none: 0, max: 0 };
  for (const name of Object.keys(EXP.seven_day.symbols)) {
    const leg = EXP.seven_day.symbols[name], daily = dated(sevenDayRows(name));
    const d3 = checkBars(chart, name + " 7-day", daily, leg["3D"], "3D");
    checkMarkers(chart, name + " 7-day", "3D", d3.got, d3.want, 37);
    const wk = checkBars(chart, name + " 7-day", daily, leg["1W"], "1W");
    checkMarkers(chart, name + " 7-day", "1W", wk.got, wk.want, 1);
    checkLevels(chart, name + " 7-day", daily, leg.sma, tally);
  }
  return tally;
}

test("weeks run Saturday to Friday and 3-Day bars count from the epoch when every day trades", () => {
  const tally = checkSevenDay(CHART);
  assert.ok(tally.full > 20 && tally.proxy > 5, JSON.stringify(tally));
  // Seven sessions a week: the membership a Monday-to-Sunday week would get wrong.
  for (const name of Object.keys(EXP.seven_day.symbols)) {
    assert.match(EXP.seven_day.symbols[name]["1W"].counts, /^[1-7]7{100,}[1-7]$/);
  }
});

test("4H bars cut on UTC, on hourly bars served on Sydney's clock across both DST switches", () => {
  const got = checkFourHour(CHART);
  // Both regimes really are in the slice: under AEDT a session spans three
  // UTC buckets (1 + 4 + 1 hours), under AEST two (4 + 2).
  const counts = EXP.four_hour["4H"].counts;
  assert.ok(counts.includes("141") && counts.includes("42"), "the 4H leg no longer crosses a DST switch");
  assert.ok(got.length > 2 * EXP.engine.sma);
});

/* ═══════════════ mutations ════════════════════════════════════════════════ */
suite("a chart that drifts from the engine is caught");

test("weeks cut Monday to Sunday: invisible on a Mon-Fri history, caught on the 7-day calendar", () =>
  withMutant(...MONDAY_WEEKS, (mutant) => {
    for (const name of NAMES) checkBars(mutant, name, DAILY[name], EXP.symbols[name]["1W"], "1W");   // still passes
    assert.throws(() => checkSevenDay(mutant), /7-day 1W bar \d+: the chart's is stamped/);
  }));

test("a weekly candle stamped with the week's first session", () =>
  withMutant("resampleWeekly", "cur.time = b.time;", "", (mutant) => {
    assert.throws(() => checkBars(mutant, "CBA", DAILY.CBA, EXP.symbols.CBA["1W"], "1W"), /CBA 1W bar 0: the chart's is stamped/);
  }));

test("3-Day bars cut a day late", () =>
  withMutant(...LATE_3D, (mutant) => {
    assert.throws(() => checkBars(mutant, "CBA", DAILY.CBA, EXP.symbols.CBA["3D"], "3D"), /CBA 3D bar 0: the chart's is stamped/);
    assert.throws(() => checkFourHour(mutant), /4H: /);
  }));

test("a resampled bar that keeps its first close, or drops a high", async () => {
  await withMutant("bucketBars", "cur.close = b.close;", "", (mutant) => {
    assert.throws(() => checkBars(mutant, "CBA", DAILY.CBA, EXP.symbols.CBA["3D"], "3D"), /the chart's close values are not the engine's/);
  });
  await withMutant("resampleWeekly", "cur.high = Math.max(cur.high, b.high);", "", (mutant) => {
    assert.throws(() => checkBars(mutant, "CBA", DAILY.CBA, EXP.symbols.CBA["1W"], "1W"), /the chart's high values are not the engine's/);
  });
});

test("daily bars read on the UTC date instead of the exchange's", () =>
  withMutant("toExchangeDates", "exchangeDay(b.time, sess.tz)", "new Date(b.time * 1000).toISOString().slice(0, 10)", (mutant) => {
    assert.throws(() => checkDaily(mutant, "CBA"), /CBA: the session of \d{4}-\d\d-\d\d \(served at [^)]*\) is dated/);
  }));

test("an ASX ticker read on New York's clock", () =>
  withMutant("tickerSession", "return MOM_SESSION.asx;", "return MOM_SESSION.nasdaq;", (mutant) => {
    assert.throws(() => checkDaily(mutant, "CBA"), /not read on the ASX's clock/);
  }));

test("an average over one bar too many", () =>
  withMutant(null, "if (i >= p - 1) o[i] = sum / p;", "if (i >= p - 1) o[i] = sum / (p + 1);", (mutant) => {
    const tally = { full: 0, proxy: 0, none: 0, max: 0 };
    assert.throws(() => checkLevels(mutant, "CBA", DAILY.CBA, EXP.symbols.CBA.sma, tally), /the chart's bars average/);
  }));

test("an expected file that was edited by hand", () => {
  const sec = JSON.parse(JSON.stringify(EXP.symbols.CBA["1W"]));
  sec.counts = sec.counts.slice(0, 40) + (sec.counts[40] === "5" ? "4" : "5") + sec.counts.slice(41);
  assert.throws(() => checkBars(CHART, "CBA", DAILY.CBA, sec, "1W"), /CBA 1W bar 40/);
  const moved = JSON.parse(JSON.stringify(EXP.symbols.CBA["3D"]));
  moved.ohlcv[3] = "0".repeat(16);
  assert.throws(() => checkBars(CHART, "CBA", DAILY.CBA, moved, "3D"), /close values are not the engine's/);
});

/* ═══════════════ the nightly probe, offline ═══════════════════════════════ */
suite("the nightly probe: the scan's clock");

const ASX = EXP.session.asx, NQ = EXP.session.nasdaq;

test("scanAsOf is scan.py's forming-bar rule", () => {
  // [generated_at, data_age_days, session] -> [last bar the frame held, dropped as forming?]
  const cases = [
    ["2026-12-22T16:44:43+11:00", 0, ASX, "2026-12-22", false],   // after the close: today's bar is kept
    ["2026-12-22T16:00:00+11:00", 0, ASX, "2026-12-22", false],   // the close minute itself is not "before"
    ["2026-12-22T15:59:59+11:00", 0, ASX, "2026-12-22", true],    // still in session: dropped
    ["2026-12-22T11:10:05+11:00", 0, ASX, "2026-12-22", true],
    ["2026-12-22T11:10:05+11:00", 1, ASX, "2026-12-21", false],   // yesterday's bar is complete
    ["2026-12-21T16:14:04-05:00", 0, NQ, "2026-12-21", false],
    ["2026-12-21T10:40:00-05:00", 0, NQ, "2026-12-21", true],
    ["2026-12-21T10:40:00-05:00", 3, NQ, "2026-12-18", false],    // Monday reading Friday's frame
    ["2026-12-22T09:24:16+00:00", 0, null, "2026-12-22", true],   // crypto: today's bar forms all day
    ["2026-12-22T23:59:59+00:00", 0, null, "2026-12-22", true],
    ["2026-12-22T09:24:16+00:00", 1, null, "2026-12-21", false],
    ["2026-12-22T09:24:16+00:00", -1, null, "2026-12-23", true],  // a bar dated after the scan's day
    ["2026-12-22T09:24:16Z", 0, null, "2026-12-22", true],
  ];
  for (const [stamp, age, sess, rawLast, forming] of cases) {
    const a = P.scanAsOf(stamp, age, sess);
    assert.deepEqual([a.rawLast, a.forming], [rawLast, forming], `${stamp} age ${age}`);
    assert.equal(a.epoch, Date.parse(stamp) / 1000);
  }
  assert.equal(P.scanAsOf("yesterday", 0, ASX), null);
  assert.equal(P.scanAsOf(null, 0, ASX), null);
});

test("alignDaily cuts to the scan's bar and puts the scan's own close on it", () => {
  const bars = ["2026-12-17", "2026-12-18", "2026-12-21", "2026-12-22"].map((d, i) => ({ time: dayEpoch(d), close: 10 + i }));
  const kept = P.alignDaily(bars, P.scanAsOf("2026-12-21T16:44:43+11:00", 0, ASX), 12.5);
  assert.deepEqual(kept.bars.map((b) => b.close), [10, 11, 12.5]);
  assert.equal(kept.lastDay, "2026-12-21");
  assert.ok(Math.abs(kept.gapPct - (12 / 12.5 - 1) * 100) < 1e-12);
  assert.equal(bars[2].close, 12, "the chart's own bars are not edited");
  const forming = P.alignDaily(bars, P.scanAsOf("2026-12-21T11:10:00+11:00", 0, ASX), 11);
  assert.deepEqual(forming.bars.map((b) => b.close), [10, 11]);
  // A frame whose last bar the chart does not have is not comparable.
  const gone = P.alignDaily(bars, P.scanAsOf("2026-12-19T16:44:43+11:00", 0, ASX), 11);
  assert.deepEqual(gone.bars, []);
  assert.match(gone.why, /no bar for 2026-12-19 \(its last is 2026-12-18\)/);
  assert.match(P.alignDaily([], P.scanAsOf("2026-12-21T16:44:43+11:00", 0, ASX), 1).why, /no daily bar/);
});

/* ── a fake site, built from the history and the engine's own levels ───── */

const SILENT = { sleep: async () => {}, spacingMs: 0, retryPauseMs: 0, seed: "test" };
function fakeFetch(handler, seen) {
  return async (href, init) => {
    const u = new URL(href);
    seen.push({ path: u.pathname + u.search, method: (init && init.method) || "GET" });
    const res = handler(u) || { status: 404, body: {} };
    const status = res.status || 200;
    return { ok: status >= 200 && status < 300, status, json: async () => JSON.parse(JSON.stringify(res.body)) };
  };
}
const tzOf = (minutes) => (minutes < 0 ? "-" : "+") + String(Math.abs(minutes) / 60).padStart(2, "0") + ":00";
const priceBody = (yf, candles, extra) => Object.assign({ ok: true, symbol: yf, price: last(candles).close,
  source: "yahoo-deep", delayed: true, bars: candles.length, basis: "adj", flat: 0, degraded: false,
  recent_div: null, candles }, extra);
// The plans a scan would publish for `name` after `n` sessions, from the engine's levels.
function enginePlans(sma, n) {
  const i = sma.cuts.indexOf(n), plans = {};
  assert.ok(i >= 0, `no engine level recorded after ${n} sessions`);
  for (const tf of ["1D", "3D", "1W"]) {
    const [bars, level] = sma[tf][i];
    if (level !== null) plans[tf] = { level: round8(level), sma_window: Math.min(EXP.engine.sma, bars), sma_proxy: bars < EXP.engine.sma };
  }
  return plans;
}
/* One ASX scan of CBA: it read `n` sessions (its last bar is session n-1,
   or session n when `forming`), at `clock` on `day`. The site serves every
   session of the history, so later bars must be cut by the probe. */
function cbaScan(opts) {
  const name = "CBA", sym = EXP.symbols[name], rows = history(name);
  const n = opts.n, lastSeen = opts.forming ? n : n - 1;
  const day = opts.day || rows[lastSeen].day;
  const generated_at = `${day}T${opts.clock}${tzOf(offsetAt(sym.open_utc, lastSeen))}`;
  const plans = Object.assign(enginePlans(sym.sma, n), opts.plans);
  const candles = opts.candles || served(rows, sym.open_utc, ASX.open);
  const seen = [];
  const fetchImpl = fakeFetch((u) => {
    if (u.pathname === "/data/asx_vivek.json") {
      return { body: { generated_at, results: [{ symbol: name, price: round8(rows[n - 1].close), data_age_days: opts.age || 0 }] } };
    }
    if (u.pathname === "/data/asx_vivek_detail.json") return { body: { generated_at: opts.detailStamp || generated_at, rows: { [name]: { plans } } } };
    if (u.pathname === "/api/price" && u.searchParams.get("interval") === "1d") {
      return opts.daily ? opts.daily(u) : { body: priceBody(sym.yf, candles, opts.extra) };
    }
    if (u.pathname === "/api/price") return opts.hourly ? opts.hourly(u) : { status: 502, body: { ok: false } };
    return null;
  }, seen);
  return { seen, generated_at, fetchImpl, run: (more) => P.runProbe(Object.assign({ markets: ["asx"], fetchImpl,
    symbols: [{ market: "asx", symbol: name }], with4h: !!opts.hourly }, SILENT, more)) };
}
const CBA_N = 1284;                       // two sessions before the end of the file
// "The same level": the chart's value is the engine's to the 8 decimals a
// scan publishes (half a unit of the last one, plus float dust).
const exact = (l) => l.verdict === "ok" && Math.abs(l.chart - l.published) <= 5.5e-9 + 1e-11 * l.published;

suite("the nightly probe: rebuilding a published level from the chart's bars");

test("a closing scan: later sessions are cut, the scan's close stands in for the final one, all three levels match", async () => {
  const sym = EXP.symbols.CBA, rows = history("CBA");
  // The site's bar for the scan's last session has since moved 3% (the closing auction).
  const candles = served(rows, sym.open_utc, ASX.open).map((b, i) => (i === CBA_N - 1 ? Object.assign({}, b, { close: b.close * 1.03 }) : b));
  const site = cbaScan({ n: CBA_N, clock: "16:44:43", candles });
  const rep = await site.run();
  assert.deepEqual(rep.lines.map((l) => [l.tf, l.window]), [["1D", 200], ["3D", 200], ["1W", 200]]);
  assert.ok(rep.lines.every(exact), JSON.stringify(rep.lines));
  assert.deepEqual(rep.counts, { ok: 3, mismatch: 0, skip: 0 });
  assert.match(rep.lines[0].note, new RegExp(`as of ${rows[CBA_N - 1].day}; the chart's close for that bar is \\+3\\.00% from the scan's`));
  // The request is the chart's own: its ticker, its range, its interval, GET.
  assert.deepEqual(site.seen.map((s) => s.path), ["/data/asx_vivek.json", "/data/asx_vivek_detail.json",
    `/api/price?symbol=CBA.AX&range=${CHART.DAILY_RANGE}&interval=1d`]);
  assert.ok(site.seen.every((s) => s.method === "GET"));
  assert.equal(rep.gets, 3);
});

test("an in-session scan: the forming bar is dropped, exactly as the engine dropped it", async () => {
  // Scanned at 14:10 on the session AFTER the engine's last complete bar.
  const rep = await cbaScan({ n: CBA_N, forming: true, clock: "14:10:00" }).run();
  assert.ok(rep.lines.length === 3 && rep.lines.every(exact), JSON.stringify(rep.lines));
  assert.match(rep.lines[0].note, new RegExp(`^as of ${history("CBA")[CBA_N - 1].day}$`));
  // The same instant read as a closing scan keeps that bar and is NOT the engine's frame.
  const wrong = await cbaScan({ n: CBA_N, forming: true, clock: "16:44:43" }).run();
  assert.ok(wrong.lines.some((l) => !exact(l)), "keeping the forming bar must move a level");
});

test("a reused frame: data_age_days puts the as-of bar days before the scan", async () => {
  const rows = history("CBA");
  const day = addDays(rows[CBA_N - 1].day, 2);
  const rep = await cbaScan({ n: CBA_N, clock: "11:10:00", day, age: 2 }).run();
  assert.ok(rep.lines.length === 3 && rep.lines.every(exact), JSON.stringify(rep.lines));
});

test("short-history stand-ins are rebuilt on the engine's own window", async () => {
  // After 150 sessions every timeframe averages fewer than 200 bars.
  const rep = await cbaScan({ n: 150, clock: "16:44:43" }).run();
  assert.deepEqual(rep.lines.map((l) => [l.tf, l.window, l.proxy]), [["1D", 150, true], ["3D", 70, true], ["1W", 31, true]]);
  assert.ok(rep.lines.every(exact), JSON.stringify(rep.lines));
  assert.ok(rep.lines.every((l) => /short-history average/.test(l.note)));
});

test("a re-based series is a MISMATCH, on every timeframe, with a warning for each", async () => {
  const sym = EXP.symbols.CBA;
  const candles = served(history("CBA"), sym.open_utc, ASX.open).map((b) => Object.assign({}, b, { close: b.close * 1.01 }));
  const rep = await cbaScan({ n: CBA_N, clock: "16:44:43", candles }).run();
  assert.deepEqual(rep.lines.map((l) => l.verdict), ["mismatch", "mismatch", "mismatch"]);
  assert.ok(rep.lines.every((l) => l.diffPct > 0.9 && l.diffPct < 1.01));
  const notes = P.annotations(rep);
  assert.equal(notes.length, 3);
  assert.match(notes[0], /^::warning title=Chart and scan disagree::ASX CBA 1D: the chart's bars give [\d.]+, the scan published [\d.]+ \(\+0\.99\d\d%, tolerance 0\.05%\)$/);
  assert.match(P.headline(rep), /^MISMATCH \(3 of 3 level\(s\) outside 0\.05%\)$/);
  assert.match(P.renderMarkdown(rep), /\| ASX \| CBA \| 1W \| 200 \| [\d.]+ \| [\d.]+ \| \+0\.99\d\d% \| MISMATCH \|/);
});

test("one wrong bar inside the window, and one wrong published level", async () => {
  const sym = EXP.symbols.CBA;
  const candles = served(history("CBA"), sym.open_utc, ASX.open).map((b, i) => (i === CBA_N - 60 ? Object.assign({}, b, { close: b.close * 1.2 }) : b));
  const bad = await cbaScan({ n: CBA_N, clock: "16:44:43", candles }).run();
  assert.equal(bad.lines[0].verdict, "mismatch", "a 20% wrong close moves the daily 200 by 0.1%");
  const plans = { "3D": Object.assign(enginePlans(sym.sma, CBA_N)["3D"], { level: round8(sym.sma["3D"][sym.sma.cuts.indexOf(CBA_N)][1] * 1.001) }) };
  const off = await cbaScan({ n: CBA_N, clock: "16:44:43", plans }).run();
  assert.deepEqual(off.lines.map((l) => l.verdict), ["ok", "mismatch", "ok"]);
});

test("the tolerance is a share of the published level, both ways", () => {
  assert.equal(P.TOLERANCE_PCT, 0.05);
  const bars = Array.from({ length: 200 }, (_, i) => ({ time: i * DAY, close: 100 }));
  const at = (level) => P.levelOn(CHART, bars, { level, sma_window: 200 });
  assert.ok(Math.abs(at(100 / 1.0004).diffPct - 0.04) < 1e-9 && Math.abs(at(100 / 0.9994).diffPct + 0.06) < 1e-9);
  assert.match(P.levelOn(CHART, bars.slice(1), { level: 100, sma_window: 200 }).why, /the chart has 199 bars, the scan averaged 200/);
  assert.match(P.levelOn(CHART, bars, { level: 0, sma_window: 200 }).why, /no level or window/);
  assert.deepEqual([0, 0.05, -0.05, 0.0501, -0.2].map((d) => P.judged(d)), ["ok", "ok", "ok", "mismatch", "mismatch"]);
});

test("a sub-cent coin: the scan's 8-decimal rounding is allowed for, a wrong level is not", async () => {
  // The 7-day CBA leg as a coin trading at 0.0000013: round(level, 8) keeps
  // three figures of it, up to 0.4% from the level the engine averaged.
  const name = "CBA", leg = EXP.seven_day.symbols[name], n = 1285, K = 1e-8;
  const rows = sevenDayRows(name).map((r) => Object.assign({}, r, { open: r.open * K, high: r.high * K, low: r.low * K, close: r.close * K }));
  const generated_at = `${rows[n].day}T09:24:16+00:00`;
  const plans = enginePlans(leg.sma, n);
  for (const tf of Object.keys(plans)) plans[tf].level = round8(plans[tf].level * K);
  const site = (detailPlans) => fakeFetch((u) => {
    if (u.pathname === "/data/crypto_vivek.json") {
      return { body: { generated_at, results: [{ symbol: "DUST", price: round8(rows[n - 1].close), data_age_days: 0, data_source: "yahoo" }] } };
    }
    if (u.pathname === "/data/crypto_vivek_detail.json") return { body: { generated_at, rows: { DUST: { plans: detailPlans } } } };
    return { body: priceBody("DUST-USD", dated(rows), { source: "yahoo" }) };
  }, []);
  const run = (detailPlans) => P.runProbe(Object.assign({ markets: ["crypto"], fetchImpl: site(detailPlans) }, SILENT));
  const rep = await run(plans);
  assert.deepEqual(rep.lines.map((l) => l.verdict), ["ok", "ok", "ok"], JSON.stringify(rep.lines));
  const rounded = rep.lines.filter((l) => Math.abs(l.diffPct) > P.TOLERANCE_PCT);
  assert.ok(rounded.length >= 1, "the rounding really is larger than the tolerance here");
  assert.ok(rounded.every((l) => /inside the 8-decimal rounding of the published level$/.test(l.note)), JSON.stringify(rounded));
  assert.equal(P.PUBLISHED_DECIMALS, 8);
  // Two units of the last decimal further out is not rounding.
  const off = JSON.parse(JSON.stringify(plans));
  off["1D"].level = round8(off["1D"].level + 2e-8);
  assert.deepEqual((await run(off)).lines.map((l) => l.verdict), ["mismatch", "ok", "ok"]);
  assert.deepEqual([P.judged(0.3, 0.38), P.judged(0.5, 0.38)], ["ok-rounding", "mismatch"]);
});

suite("the nightly probe: what is not a mismatch");

test("a dividend that went ex after the scan explains a re-based series", async () => {
  const sym = EXP.symbols.CBA, rows = history("CBA");
  const candles = served(rows, sym.open_utc, ASX.open).map((b) => Object.assign({}, b, { close: b.close * 1.01 }));
  const exOpen = openEpoch(rows[CBA_N], CBA_N, sym.open_utc, ASX.open);        // the next session's open
  const rep = await cbaScan({ n: CBA_N, clock: "16:44:43", candles, extra: { recent_div: { date: exOpen, amount: 2.5 } } }).run();
  assert.deepEqual(rep.lines.map((l) => l.verdict), ["skip", "skip", "skip"]);
  assert.match(rep.lines[0].note, new RegExp(`re-based by a dividend that went ex ${rows[CBA_N].day}, after the scan read its frame`));
  assert.deepEqual(P.annotations(rep).length, 1, "nothing compared is said once, and is not a mismatch");
  // The same dividend BEFORE the scan re-based the engine's frame too: compared, and wrong.
  const before = openEpoch(rows[CBA_N - 3], CBA_N - 3, sym.open_utc, ASX.open);
  const cmp = await cbaScan({ n: CBA_N, clock: "16:44:43", candles, extra: { recent_div: { date: before, amount: 2.5 } } }).run();
  assert.deepEqual(cmp.lines.map((l) => l.verdict), ["mismatch", "mismatch", "mismatch"]);
});

test("history the proxy could not serve whole is listed, never judged", async () => {
  const cases = [
    [{ extra: { partial: true, missing_windows: 2 } }, /partial history \(2 window\(s\) missing\)/],
    [{ extra: { basis: "raw" } }, /price basis is raw, the scan reads adj/],
    [{ extra: { degraded: true } }, /coarser interval/],
    [{ daily: () => ({ status: 502, body: { ok: false } }) }, /\/api\/price answered 502/],
    [{ daily: () => ({ body: { ok: false, error: "x" } }) }, /carried no data/],
  ];
  for (const [opts, why] of cases) {
    const rep = await cbaScan(Object.assign({ n: CBA_N, clock: "16:44:43" }, opts)).run();
    assert.deepEqual(rep.lines.map((l) => l.verdict), ["skip", "skip", "skip"], String(why));
    assert.match(rep.lines[0].note, why);
    assert.match(P.headline(rep), /^NOTHING COMPARED/);
    assert.deepEqual([P.exitCode(rep), P.exitCode(rep, true)], [0, 2],
      "a warning while the switch is off; not a pass once it is on");
  }
});

test("a 502 is asked once more before the row is given up", async () => {
  let calls = 0;
  const sym = EXP.symbols.CBA;
  const daily = () => (++calls === 1 ? { status: 502, body: { ok: false } }
    : { body: priceBody(sym.yf, served(history("CBA"), sym.open_utc, ASX.open)) });
  const rep = await cbaScan({ n: CBA_N, clock: "16:44:43", daily }).run();
  assert.ok(rep.lines.every(exact));
  assert.equal(rep.gets, 4);
});

test("a summary and a detail file from different scans are not mixed", async () => {
  const site = cbaScan({ n: CBA_N, clock: "16:44:43", detailStamp: "2026-01-01T00:00:00+11:00" });
  const rep = await site.run();
  assert.deepEqual(rep.lines, []);
  assert.match(rep.notes[0], /^asx: scan files not read \(asx_vivek\.json and its detail file are from different scans\)$/);
  assert.equal(site.seen.length, 4, "both files are read once more, then the market is left");
});

test("a market where nothing was compared is never part of an OK", async () => {
  const cba = cbaScan({ n: CBA_N, clock: "16:44:43" });
  const plans = { "1D": { level: 1, sma_window: 200, sma_proxy: false } };
  const crypto = (src) => ({ generated_at: "2026-12-22T09:24:16+00:00",
    results: [{ symbol: "COIN", price: 1, data_age_days: 0, data_source: src }] });
  // ASX answers; NASDAQ's files do not; the scan read its one coin from `src`,
  // whose history /api/price cannot serve.
  const run = (src, markets) => P.runProbe(Object.assign({ with4h: false, markets, fetchImpl: async (href, init) => {
    const p = new URL(href).pathname, json = (status, body) => ({ ok: status < 300, status, json: async () => body });
    if (p.includes("nasdaq")) return json(503, {});
    if (p === "/data/crypto_vivek.json") return json(200, crypto(src));
    if (p === "/data/crypto_vivek_detail.json") return json(200, { generated_at: crypto(src).generated_at, rows: { COIN: { plans } } });
    if (/COIN/.test(href)) return json(502, {});
    return cba.fetchImpl(href, init);
  } }, SILENT));
  const rep = await run("yahoo");
  assert.deepEqual(rep.counts, { ok: 3, mismatch: 0, skip: 1 });
  assert.equal(P.headline(rep), "PARTIAL (3 level(s) within 0.05%, 1 not compared; nothing compared on NASDAQ, CRYPTO)");
  assert.deepEqual(P.annotations(rep).map((a) => a.split("::")[1]),
    ["warning title=Chart parity proved nothing on NASDAQ", "warning title=Chart parity proved nothing on CRYPTO"]);
  assert.match(P.renderMarkdown(rep), /\*\*PARTIAL \(3 level/);
  // No coin read from Yahoo leaves nothing to compare by design: said, not warned about.
  const venue = await run("binance_vision");
  assert.match(P.headline(venue), /^PARTIAL \(3 level\(s\) within 0\.05%; nothing compared on NASDAQ, CRYPTO\)$/);
  assert.equal(P.annotations(venue).length, 1);
  const both = await run("binance_vision", ["asx", "crypto"]);
  assert.equal(P.headline(both), "OK (3 level(s) within 0.05%; nothing compared on CRYPTO)");
  assert.deepEqual(P.annotations(both), []);
  // A mismatch keeps its own word and still names the silent market.
  const bad = JSON.parse(JSON.stringify(rep));
  bad.lines[0].verdict = "mismatch"; bad.counts = { ok: 2, mismatch: 1, skip: 1 };
  assert.match(P.headline(bad), /^MISMATCH \(1 of 3 level\(s\) outside 0\.05%, 1 not compared; nothing compared on NASDAQ, CRYPTO\)$/);
});

test("a level measured on a cut-down history is a MISMATCH, not a short-history average", async () => {
  // A feed that answers short leaves the scan a weekly frame of 52 bars on a
  // name with hundreds: it publishes their average as a stand-in level, while
  // the chart's own bars hold a full 200. Averaging the same 52 bars here would
  // agree with it perfectly and prove nothing.
  const weeks = CHART.resampleWeekly(DAILY.CBA.slice(0, CBA_N)).map((b) => b.close);
  const short = { level: round8(last(CHART.smaArr(weeks, 52))), sma_window: 52, sma_proxy: true };
  const rep = await cbaScan({ n: CBA_N, clock: "16:44:43", plans: { "1W": short } }).run();
  assert.deepEqual(rep.lines.map((l) => [l.tf, l.verdict]), [["1D", "ok"], ["3D", "ok"], ["1W", "mismatch"]]);
  assert.ok(weeks.length > 200 && rep.lines[2].note.endsWith(`short-history average; the scan averaged 52 bars, the chart holds ${weeks.length}`),
    rep.lines[2].note);
  assert.ok(Math.abs(rep.lines[2].chart / EXP.symbols.CBA.sma["1W"][EXP.symbols.CBA.sma.cuts.indexOf(CBA_N)][1] - 1) <= LEVEL_REL,
    "the chart's side of the row is its own 200, the level a whole history gives");
  assert.equal(P.FULL_WINDOW, EXP.engine.sma);
});

suite("the nightly probe: a whole market, 4H and crypto");

/* One ASX scan of all twelve names on the newest date in the history; every
   other name's frame ends earlier, so its row carries the age the engine
   would publish. */
function asxMarket() {
  const newest = NAMES.map((n) => EXP.symbols[n].last).sort().pop();
  const lead = NAMES.find((n) => EXP.symbols[n].last === newest);
  const generated_at = `${newest}T16:44:43${tzOf(offsetAt(EXP.symbols[lead].open_utc, EXP.symbols[lead].bars - 1))}`;
  const results = [], detail = {}, seen = [];
  for (const name of NAMES) {
    const sym = EXP.symbols[name];
    results.push({ symbol: name, price: round8(last(history(name)).close),
      data_age_days: (dayEpoch(newest) - dayEpoch(sym.last)) / DAY });
    detail[name] = { plans: enginePlans(sym.sma, sym.bars) };
  }
  const fetchImpl = fakeFetch((u) => {
    if (u.pathname === "/data/asx_vivek.json") return { body: { generated_at, results } };
    if (u.pathname === "/data/asx_vivek_detail.json") return { body: { generated_at, rows: detail } };
    if (u.pathname !== "/api/price") return null;
    const name = (u.searchParams.get("symbol") || "").replace(/\.AX$/, "");
    return { body: priceBody(name + ".AX", served(history(name), EXP.symbols[name].open_utc, ASX.open)) };
  }, seen);
  return { fetchImpl, seen, results };
}

test("twelve names off one scan, eleven of them on a frame days old", async () => {
  const { fetchImpl, results } = asxMarket();
  assert.ok(results.filter((r) => r.data_age_days > 0).length >= 8);
  const all = await P.runProbe(Object.assign({ markets: ["asx"], fetchImpl, with4h: false,
    symbols: NAMES.map((symbol) => ({ market: "asx", symbol })) }, SILENT));
  assert.equal(all.lines.length, 36);
  assert.ok(all.lines.every(exact), JSON.stringify(all.lines.filter((l) => !exact(l))));
  assert.match(P.headline(all), /^OK \(36 level\(s\) within 0\.05%\)$/);
  // Sampled instead of named: the seed fixes the rows, and says so in the report.
  const a = await P.runProbe(Object.assign({ markets: ["asx"], fetchImpl, with4h: false, rows: 4 }, SILENT, { seed: "2026-12-22" }));
  const b = await P.runProbe(Object.assign({ markets: ["asx"], fetchImpl, with4h: false, rows: 4 }, SILENT, { seed: "2026-12-22" }));
  const c = await P.runProbe(Object.assign({ markets: ["asx"], fetchImpl, with4h: false, rows: 4 }, SILENT, { seed: "2026-12-23" }));
  assert.equal(a.scans[0].picked.length, 4);
  assert.deepEqual(a.scans[0].picked, b.scans[0].picked);
  assert.notDeepEqual(a.scans[0].picked, c.scans[0].picked);
  assert.ok(a.lines.length === 12 && a.lines.every(exact));
  assert.match(P.renderMarkdown(a), /Seed `2026-12-22`, 6 site requests\./);
  // Naming symbols reads only their markets: no other market's file is asked for.
  const only = asxMarket();
  const named = await P.runProbe(Object.assign({ fetchImpl: only.fetchImpl, with4h: false,
    symbols: [{ market: "asx", symbol: NAMES[0] }] }, SILENT));
  assert.deepEqual(named.scans.map((x) => x.market), ["asx"]);
  assert.deepEqual(named.notes, []);
  assert.deepEqual(only.seen.map((x) => x.path.split("?")[0]), ["/data/asx_vivek.json", "/data/asx_vivek_detail.json", "/api/price"]);
});

// The 4H leg's hourly bars as the proxy serves them, plus what a scan at
// 16:44 on the last session could NOT have seen.
function hourlySite(extraBars) {
  const leg = EXP.four_hour, sym = EXP.symbols[leg.symbol], rows = history(leg.symbol);
  const hourly = hourlyLeg().concat(extraBars || []);
  const plan = { level: round8(leg.level[1]), sma_window: EXP.engine.sma, sma_proxy: false };
  return (opts) => cbaScan(Object.assign({ n: rows.length, clock: "16:44:43", plans: { "4H": plan },
    hourly: (u) => ({ body: priceBody(sym.yf, hourly, { basis: "raw", source: "yahoo", symbol: u.searchParams.get("symbol") }) }) }, opts));
}

test("4H: rebuilt from hourly bars up to the scan; a bar the delayed feed had not delivered is set aside", async () => {
  const rows = history("CBA"), sym = EXP.symbols.CBA, n = rows.length;
  const open = openEpoch(rows[n - 1], n - 1, sym.open_utc, ASX.open);
  const flat = (time, px) => ({ time, open: px, high: px, low: px, close: px, volume: 1 });
  // Nothing after the engine's last hourly bar: the plain read matches.
  const plain = await hourlySite([])().run();
  const h4 = plain.lines.find((l) => l.tf === "4H");
  assert.ok(exact(h4), JSON.stringify(h4));
  assert.equal(h4.note, "hourly bars up to the scan");
  assert.ok(plain.lines.filter((l) => l.tf !== "4H").every(exact));
  // The 16:00 closing-auction bar reached the feed after the 16:44 scan (it
  // is ~20 minutes late), and tomorrow's bars came later still.
  const auction = flat(open + 6 * 3600, last(rows).close * 1.02);
  const tomorrow = flat(open + 24 * 3600, last(rows).close * 1.5);
  const site = hourlySite([auction, tomorrow])();
  const late = await site.run();
  const l = late.lines.find((x) => x.tf === "4H");
  assert.ok(exact(l), JSON.stringify(l));
  assert.equal(l.note, "hourly bars up to the scan, less the newest");
  assert.equal(last(site.seen).path, `/api/price?symbol=CBA.AX&range=${P.CHART_CALLS.hourly[0]}&interval=${P.CHART_CALLS.hourly[1]}`);
});

test("4H: a difference inside the forming bar's range is the forming bar; outside it, a mismatch", async () => {
  const leg = EXP.four_hour, sym = EXP.symbols.CBA, w = EXP.engine.sma, n = history("CBA").length;
  const hourly = hourlyLeg(), newest = last(hourly), Z = hourly[hourly.length - 2].close;
  // The scan ran at 15:30 with the 15:00 hourly bar trading at X, 15% above
  // the 14:00 close Z; the bar went on to close at Y, 30% above. The engine
  // averaged X. The site now serves Y, and dropping the bar would leave Z.
  const X = Z * 1.15, Y = Z * 1.30;
  const published = leg.level[1] + (X - newest.close) / w;
  const moved = hourly.slice(0, -1).concat([Object.assign({}, newest, { open: Z, low: Z, high: Y, close: Y })]);
  const at = (level) => cbaScan({ n: n - 1, forming: true, clock: "15:30:00",
    plans: { "4H": { level: round8(level), sma_window: w, sma_proxy: false } },
    hourly: (u) => ({ body: priceBody(sym.yf, moved, { basis: "raw", symbol: u.searchParams.get("symbol") }) }) }).run();
  const inside = await at(published);
  const l = inside.lines.find((x) => x.tf === "4H");
  assert.equal(l.verdict, "ok");
  assert.ok(Math.abs(l.diffPct) > P.TOLERANCE_PCT, `the level really is ${l.diffPct}% out`);
  assert.match(l.note, /^hourly bars up to the scan; inside the forming 4H bar's range \(\+\/-0\.14\d\d%\)$/);
  assert.ok(inside.lines.filter((x) => x.tf !== "4H").every(exact), "the daily levels end on the bar before the forming one");
  // The same bars against a level 0.3% away: no forming bar explains that.
  const outside = (await at(published * 0.997)).lines.find((x) => x.tf === "4H");
  assert.equal(outside.verdict, "mismatch");
  assert.equal(P.judged(0.08, 0, 0.04), "ok-forming");
  assert.equal(P.judged(0.1, 0, 0.04), "mismatch");
});

test("crypto: only a row the scan read from Yahoo is rebuilt, through the chart's identity check", async () => {
  const name = "CBA", leg = EXP.seven_day.symbols[name], rows = sevenDayRows(name);
  const n = 1285, generated_at = `${rows[n].day}T09:24:16+00:00`;     // day n's bar is forming
  const results = [
    { symbol: "COIN", price: round8(rows[n - 1].close), data_age_days: 0, data_source: "yahoo" },
    { symbol: "VENUE", price: 5, data_age_days: 0, data_source: "binance_vision" },
    { symbol: "BASE", price: 5, data_age_days: 0, data_source: "coinbase" },
  ];
  const detail = { COIN: { plans: Object.assign(enginePlans(leg.sma, n), { "4H": { level: 100, sma_window: 200 } }) },
                   VENUE: { plans: { "1D": { level: 5, sma_window: 200 } } },
                   BASE: { plans: { "1D": { level: 5, sma_window: 200 } } } };
  const seen = [];
  let scale = 1;
  const fetchImpl = fakeFetch((u) => {
    if (u.pathname === "/data/crypto_vivek.json") return { body: { generated_at, results } };
    if (u.pathname === "/data/crypto_vivek_detail.json") return { body: { generated_at, rows: detail } };
    return { body: priceBody("COIN-USD", dated(rows).map((b) => Object.assign({}, b, { close: b.close * scale })), { source: "yahoo" }) };
  }, seen);
  const run = (more) => P.runProbe(Object.assign({ markets: ["crypto"], fetchImpl }, SILENT, more));
  const rep = await run();
  assert.deepEqual(rep.scans[0].picked, ["COIN"]);
  assert.ok(rep.lines.length === 3 && rep.lines.every(exact), JSON.stringify(rep.lines));
  // The row has a 4H plan, and it is left alone: one pull, the daily one.
  assert.deepEqual(rep.lines.map((l) => l.tf), ["1D", "3D", "1W"]);
  assert.match(rep.notes.join("\n"), /crypto: 4H levels not probed \(the scan builds them on a venue's own 4h candles\)/);
  assert.match(rep.lines[0].note, new RegExp(`^as of ${rows[n - 1].day}$`));
  assert.deepEqual(seen.map((s) => s.path).filter((p) => p.startsWith("/api/")),
    [`/api/price?symbol=COIN-USD&type=crypto&range=${P.CHART_CALLS.cryptoDaily[0]}&interval=${P.CHART_CALLS.cryptoDaily[1]}&src=yahoo`]);
  assert.match(rep.notes.join("\n"), /crypto: 1 on binance_vision, 1 on coinbase not probed/);
  // Naming a Binance row does not get it fetched.
  const named = await run({ symbols: [{ market: "crypto", symbol: "VENUE" }] });
  assert.deepEqual(named.lines, []);
  assert.match(named.notes.join("\n"), /crypto: no comparable row for VENUE/);
  // A proxy series that prices another instrument is refused by the chart's own band.
  scale = 3;
  const other = await run();
  assert.deepEqual(other.lines.map((l) => l.verdict), ["skip", "skip", "skip"]);
  assert.match(other.lines[0].note, /price source unavailable: the proxy's series is outside the scan's identity band/);
});

test("a chart that buckets 3-Day bars a day late is a MISMATCH in the probe's table", async () => {
  const rep = await cbaScan({ n: CBA_N, clock: "16:44:43" }).run(mutantSources(...LATE_3D));
  assert.deepEqual(rep.lines.map((l) => [l.tf, l.verdict]), [["1D", "ok"], ["3D", "mismatch"], ["1W", "ok"]]);
});

suite("the nightly probe: read-only, bounded, warning-only");

test("only GETs of published data files and /api/price leave the probe", async () => {
  const seen = [];
  const site = P.makeSite({ base: "https://example.test", fetchImpl: fakeFetch(() => ({ body: {} }), seen), sleep: async () => {}, spacingMs: 0, retryPauseMs: 0 });
  for (const ok of ["/data/asx_vivek.json", "data/crypto_vivek_detail.json", "/api/price?symbol=CBA.AX&range=2y&interval=1h"]) {
    assert.equal((await site.fetch(ok, { cache: "no-store" })).status, 200, ok);
  }
  const refused = ["/api/heartbeat?market=asx", "/api/scan", "/api/close", "/api/morning_plays?slot=asx", "/api/health",
    "/api/quote?symbol=X", "/data/../api/scan", "/data/asx_vivek.json?x=1", "/journal.html", "https://elsewhere.test/data/asx_vivek.json",
    "https://query1.finance.yahoo.com/v8/finance/chart/X", "https://api.binance.com/api/v3/klines"];
  for (const bad of refused) await assert.rejects(site.fetch(bad), /the probe may not request/, bad);
  await assert.rejects(site.fetch("/api/price?symbol=X", { method: "POST" }), /only sends GET/);
  assert.equal(seen.length, 3);
  assert.ok(seen.every((s) => s.method === "GET"));
  assert.equal(site.gets(), 3);
});

test("a run that has used its time budget starts nothing more, and still reports", async () => {
  // A clock that jumps two and a half minutes every time it is read: the
  // first row starts inside the six-minute budget, nothing after it does.
  const { fetchImpl, seen } = asxMarket();
  let t = 0;
  const now = () => (t += 150000);
  const symbols = NAMES.slice(0, 3).map((symbol) => ({ market: "asx", symbol })).concat([{ market: "nasdaq", symbol: "PEP" }]);
  const rep = await P.runProbe(Object.assign({ fetchImpl, with4h: false, symbols, now }, SILENT));
  assert.deepEqual(rep.lines.map((l) => [l.symbol, l.tf]), ["1D", "3D", "1W"].map((tf) => [NAMES[0], tf]));
  assert.ok(rep.lines.every(exact));
  assert.deepEqual(rep.notes, ["nasdaq: not read (the run's time budget was spent)",
    "2 picked row(s) not probed (the run's time budget was spent)"]);
  assert.deepEqual(seen.map((x) => x.path.split("?")[0]), ["/data/asx_vivek.json", "/data/asx_vivek_detail.json", "/api/price"]);
  assert.match(P.renderMarkdown(rep), /- 2 picked row\(s\) not probed \(the run's time budget was spent\)/);
  assert.equal(P.exitCode(rep, true), 0);
  // The budget leaves the runner's own limit well clear. What is in hand when it
  // is spent may still run on: a row makes two requests, a market's scan files
  // four (each read twice), each a timeout, a pause and a second timeout.
  const rowWorst = 2 * (2 * CHART.PRICE_FETCH_TIMEOUT_MS + P.RETRY_PAUSE_MS);
  const filesWorst = 4 * (2 * P.DATA_TIMEOUT_MS + P.RETRY_PAUSE_MS);
  assert.ok(rowWorst <= 2 * 60 * 1000 && filesWorst < 5 * 60 * 1000, `${rowWorst} ms, ${filesWorst} ms`);
  assert.ok(P.RUN_BUDGET_MS + Math.max(rowWorst, filesWorst) <= 11 * 60 * 1000, "a run must end inside eleven minutes");
});

test("a run cannot exceed its request ceiling, and the default run fits well inside it", async () => {
  const site = P.makeSite({ base: "https://example.test", fetchImpl: fakeFetch(() => ({ body: {} }), []), sleep: async () => {}, spacingMs: 0, retryPauseMs: 0 });
  for (let i = 0; i < P.MAX_GETS; i++) await site.fetch("/data/a.json");
  await assert.rejects(site.fetch("/data/a.json"), /stops at 60 requests/);
  // Two data files a market; a daily and an hourly pull per stock row, a daily pull per crypto row.
  const perRun = (rows) => P.MARKETS.length * 2 + rows * (2 + 2 + 1);
  assert.deepEqual(P.MARKETS, ["asx", "nasdaq", "crypto"]);
  assert.equal(perRun(P.ROWS_PER_MARKET), 26);
  assert.ok(2 * perRun(P.ROWS_PER_MARKET) <= P.MAX_GETS, "a default run fits even if every request is retried");
  assert.ok(perRun(P.MAX_ROWS_PER_MARKET) <= P.MAX_GETS);
  assert.ok(P.MAX_SYMBOLS * 2 + P.MARKETS.length * 2 <= P.MAX_GETS, "a run of named symbols fits");
});

test("no exchange is read: a Binance pull through the chart's crypto path is refused", async () => {
  const chart = P.loadChart(ROOT, { fetch: () => { throw new Error("fetched"); } });
  chart.setCrypto("binance", null);
  await assert.rejects(chart.vivekCryptoBars("BTC", "5y", "1d", true), /the probe reads no exchange/);
});

test("the sample: seeded, and never without a short-history row when the market has one", () => {
  const rows = Array.from({ length: 40 }, (_, i) => ({ symbol: "S" + String(i).padStart(2, "0") }));
  const detail = {};
  rows.forEach((r) => { detail[r.symbol] = { plans: { "1D": { sma_proxy: false }, "1W": { sma_proxy: false } } }; });
  const names = (seed, d) => P.pickRows(rows, d || detail, 4, seed).map((r) => r.symbol);
  assert.deepEqual(names("a"), names("a"));
  assert.deepEqual(P.pickRows(rows.slice().reverse(), detail, 4, "a").map((r) => r.symbol), names("a"), "the file's order does not matter");
  assert.notDeepEqual(names("a"), names("b"));
  assert.equal(new Set(names("a")).size, 4);
  const seenAcross = new Set();
  for (let i = 0; i < 40; i++) names("day" + i).forEach((s) => seenAcross.add(s));
  assert.ok(seenAcross.size >= 35, `forty nights reach ${seenAcross.size} of 40 names`);
  const withProxy = JSON.parse(JSON.stringify(detail));
  const plain = names("a");
  const odd = rows.map((r) => r.symbol).find((s) => !plain.includes(s));
  withProxy[odd].plans["1W"].sma_proxy = true;
  const picked = names("a", withProxy);
  assert.deepEqual(picked.slice(0, 3), plain.slice(0, 3));
  assert.equal(picked[3], odd);
  assert.deepEqual(P.pickRows(rows.slice(0, 2), detail, 4, "a").length, 2);
});

test("this suite cannot reach the network, and a probe without a fake site reads nothing", async () => {
  assert.throws(() => globalThis.fetch("https://example.test/"), /must not reach the network/);
  assert.throws(() => require("net").connect(9, "127.0.0.1"), /must not reach the network/);
  const rep = await P.runProbe(Object.assign({ markets: ["asx"] }, SILENT));
  assert.deepEqual(rep.lines, []);
  assert.match(rep.notes[0], /^asx: scan files not read \(chart_engine_parity\.test\.js must not reach the network\)$/);
  assert.match(P.headline(rep), /^NOTHING COMPARED/);
});

test("warning-only: one switch, and it is off", () => {
  assert.equal(P.FAIL_ON_MISMATCH, false);
  const rep = { counts: { ok: 2, mismatch: 1, skip: 0 } };
  assert.equal(P.exitCode(rep), 0);
  assert.equal(P.exitCode(rep, true), 1, "the switch turns a mismatch red");
  assert.equal(P.exitCode({ counts: { ok: 3, mismatch: 0, skip: 4 } }, true), 0);
  // A check that checked nothing is not a pass.
  const nothing = { counts: { ok: 0, mismatch: 0, skip: 9 } };
  assert.deepEqual([P.exitCode(nothing), P.exitCode(nothing, true)], [0, 2]);
});

test("a probe that cannot run says so in one warning and, while the switch is off, exits 0", async () => {
  const lines = [], log = console.log;
  console.log = (s) => lines.push(String(s));
  let code;
  try { code = await P.main(["--rows", "99"], {}); } finally { console.log = log; }
  assert.equal(code, 0);
  assert.match(lines[0], /^::warning title=Chart parity probe did not run::Error: --rows is 1 to 6/);
  assert.match(lines[1], /^CHART PARITY: PROBE FAILED \(--rows is 1 to 6\)$/);
  // A step summary that cannot be written costs a warning, not the run.
  lines.length = 0;
  console.log = (s) => lines.push(String(s));
  try { code = await P.main(["--rows", "99"], { GITHUB_STEP_SUMMARY: path.join(__dirname, "no-such-dir", "summary.md") }); }
  finally { console.log = log; }
  assert.equal(code, 0);
  assert.equal(lines.filter((l) => /^::warning title=Chart parity summary not written::/.test(l)).length, 1);
});

test("the command line: dispatch inputs arrive as environment, validated, never as code", () => {
  assert.deepEqual(P.parseArgs([], {}), {});
  assert.deepEqual(P.parseArgs([], { PROBE_ROWS: "", PROBE_SYMBOLS: " ", PROBE_SEED: "" }), {});
  assert.deepEqual(P.parseArgs([], { PROBE_ROWS: "2", PROBE_SYMBOLS: "asx:cba, nasdaq:PEP", PROBE_SEED: "2026-12-22" }),
    { rows: 2, symbols: [{ market: "asx", symbol: "CBA" }, { market: "nasdaq", symbol: "PEP" }], seed: "2026-12-22" });
  assert.deepEqual(P.parseArgs(["--rows", "3", "--no-4h", "--markets", "asx,crypto"], { PROBE_ROWS: "2" }),
    { rows: 3, markets: ["asx", "crypto"], with4h: false });
  for (const bad of [{ PROBE_ROWS: "0" }, { PROBE_ROWS: "7" }, { PROBE_ROWS: "2; rm" }, { PROBE_SYMBOLS: "CBA" },
    { PROBE_SYMBOLS: "lse:VOD" }, { PROBE_SYMBOLS: "asx:$(id)" }, { PROBE_SEED: "a b" }]) {
    assert.throws(() => P.parseArgs([], bad), /--(rows|symbols|seed)/, JSON.stringify(bad));
  }
  assert.throws(() => P.parseArgs(["--markets", "lse"], {}), /--markets takes asx,nasdaq,crypto/);
});

runQueue().then(() => {
  console.log(`\n${passed} passed, ${failed} failed`);
  process.exit(failed ? 1 : 0);
});
