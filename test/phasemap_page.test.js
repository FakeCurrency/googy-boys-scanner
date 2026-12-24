/* PHASEMAP page — the market-switch race and the FLASHED/bars-to header.
 *
 * Runs the SHIPPED public/js/phasemap.js end to end under a stub DOM: its IIFE
 * boots, wires the market buttons and calls load(); the test clicks the
 * buttons and resolves each market's fetches in the order a phone sees them
 * (the 1 MB ASX file lands after the 150 KB crypto one). A re-typed copy of
 * load() would drift in step with the bug it exists to catch.
 *
 *   folded #127  whichever fetch resolved LAST won state.data: tap NASDAQ then
 *                CRYPTO, crypto lands first, NASDAQ second -> the crypto tab
 *                showed NASDAQ cards and wrote them into pm-seen:crypto, so
 *                the next crypto visit badged everything NEW.
 *   #196         FLASHED compared evidence dates with run_date (the Melbourne
 *                date the nightly published, a day after the bar) and fired
 *                0 times in 21 snapshots; it now keys off as_of.
 *   UI100        (2026-10-20) a phone opens COMPACT unless a density is saved;
 *                COMPACT builds the head line only; the engine's closing
 *                "not financial advice" sentence never reaches the screen;
 *                engine tags left the head for "Why flagged" while ILLIQUID
 *                stays on it (spec: the tag can never be disabled).
 *
 * Sandboxed with `new Function(...)` (same realm), per the repo's JS-suite rule.
 */
"use strict";

const assert = require("assert");
const fs = require("fs");
const path = require("path");
// The page scripts take the comparator and the timed fetch from the global
// VivekUtil (public/js/util.js); the harnesses below run sliced page code, so
// they get the shipped one.
globalThis.VivekUtil = require("./_vivek_util.js").loadUtil();

const SRC = fs.readFileSync(path.join(__dirname, "..", "public", "js", "phasemap.js"), "utf8");
const SHARED_SRC = fs.readFileSync(path.join(__dirname, "..", "public", "js", "phasemap-shared.js"), "utf8");
// The shipped PM.fmtDay, sliced out of phasemap-shared.js (never a copy). It
// prints the year once a day is not in the current one, so it runs on the
// payloads' own clock: on the real one these checks went red every 1 January.
const NOW = Date.parse("2026-10-14T06:00:00Z");
class PayloadDate extends Date {
  constructor(...a) { if (a.length) super(...a); else super(NOW); }
  static now() { return NOW; }
}
const SHIPPED_FMT_DAY = (() => {
  const a = SHARED_SRC.indexOf("const fmtDay = ");
  const b = SHARED_SRC.indexOf("const fmtPct", a);
  if (a < 0 || b < 0) throw new Error("PM.fmtDay not found in phasemap-shared.js");
  return new Function("Date", SHARED_SRC.slice(a, b) + "; return fmtDay;")(PayloadDate);
})();
// the real shared helpers (window.PM), for the UI100 pins below
const REAL = (() => { const w = {}; new Function("window", SHARED_SRC)(w); return w.PM; })();

let checks = 0;
const ok = (cond, msg) => { assert.ok(cond, msg); checks++; };
const eq = (a, b, msg) => { assert.strictEqual(a, b, msg); checks++; };

// ── a stub DOM: every selector maps to one remembered element ─────────────
function stubEl(name) {
  const t = { name, textContent: "", innerHTML: "", hidden: false, className: "",
              dataset: {}, style: {}, listeners: {}, parentNode: null };
  const self = new Proxy(t, {
    get(o, k) {
      if (k in o) return o[k];
      if (k === "querySelector") return () => null;
      if (k === "querySelectorAll") return () => [];
      if (k === "classList") return { toggle() {}, add() {}, remove() {}, contains: () => false };
      if (k === "addEventListener") return (ev, fn) => { (o.listeners[ev] = o.listeners[ev] || []).push(fn); };
      if (typeof k === "symbol") return undefined;
      return () => self;
    },
    set(o, k, v) { o[k] = v; return true; },
  });
  return self;
}

// The multi-lens strip is the one element phasemap.js creates, inserts and
// removes itself: a live node that remembers every body it was given. Its
// width (opts.strip.fit) is a function of the names drawn into it.
function stripEl(byId, log, fit) {
  const node = {
    id: "", className: "", _html: "", more: null, children: [], style: {},
    classList: { toggle() {}, add() {}, remove() {}, contains: () => false },
    get innerHTML() { return this._html; },
    set innerHTML(v) {
      this._html = v; log.push(v);
      this.more = /data-conf-more/.test(v) ? stubEl("conf-more") : null;
    },
    querySelector(sel) { return sel === "[data-conf-more]" ? this.more : null; },
    remove() { if (byId[this.id] === this) delete byId[this.id]; },
    get scrollWidth() { return fit ? fit((this._html.match(/<a /g) || []).length, !!this.more) : 0; },
    get clientWidth() { return fit ? 266 : 0; },
  };
  return node;
}

function boot(initialMarket, opts = {}) {
  const els = {};
  const byId = {};
  const stripLog = [];
  const el = (sel) => (els[sel] = els[sel] || stubEl(sel));
  if (opts.strip) el("#pm-tabs").parentNode = { insertBefore: (n) => { byId[n.id] = n; } };
  const buttons = ["asx", "nasdaq", "crypto"].map((m) => {
    const b = stubEl(`btn-${m}`);
    b.dataset.market = m;
    return b;
  });
  const store = new Map([...(initialMarket ? [["pm-market", initialMarket]] : []),
                         ...Object.entries(opts.store || {})]);
  const localStorage = {
    getItem: (k) => (store.has(k) ? store.get(k) : null),
    setItem: (k, v) => store.set(k, String(v)),
  };
  // the view tabs and their count badges (audit 2026-12-02 pins below)
  const tabs = Object.keys({ setups: 1, watch: 1, rotation: 1, ended: 1, all: 1 }).map((v) => {
    const t = stubEl(`tab-${v}`);
    t.dataset.view = v;
    return t;
  });
  const counts = tabs.map((t) => { const c = stubEl(`count-${t.dataset.view}`); c.dataset.count = t.dataset.view; return c; });
  const document = {
    querySelector: (sel) => el(sel),
    querySelectorAll: (sel) => (sel === "#pm-market .market-btn" ? buttons
      : sel === "#pm-tabs .pm-tab" ? tabs : sel === "[data-count]" ? counts : []),
    getElementById: (id) => byId[id] || null,
    createElement: (tag) => (opts.strip ? stripEl(byId, stripLog, opts.strip.fit) : stubEl(tag)),
    addEventListener() {},
    body: stubEl("body"),
    activeElement: null,
  };
  // every data fetch parks until the test resolves it (a status other than
  // 200 answers like a failed CDN request)
  const pending = {};
  const json = (body, status = 200) => ({ ok: status === 200, status, json: async () => body });
  const PM = {
    fmtDay: SHIPPED_FMT_DAY,
    esc: (s) => String(s == null ? "" : s),
    fetchTimeout: (url) => new Promise((resolve) => { pending[url] = (body, status) => resolve(json(body, status)); if (PM.onFetch) PM.onFetch(url); }),
    loadConfluence: () => Promise.resolve({ of: () => null, all: () => [] }),
    staleBadgeHTML: () => "", loadFailKind: () => "unreachable", retryHTML: () => "",
    confluenceChipHTML: () => "", confluenceBannerHTML: () => "", headBadgesHTML: () => "",
    identityHTML: () => "", stepperHTML: () => "", ladderHTML: () => "", whyHTML: () => "",
    metricsHTML: () => "", glossaryHTML: () => "", toggleSpeak() {},
    warnTagsHTML: () => "", confluenceMarkHTML: () => "", stripDisclaimer: REAL.stripDisclaimer,
    ...(opts.PM || {}),
  };
  const winListeners = {};
  const window = { location: { href: "" }, innerWidth: 390,
    addEventListener: (ev, fn) => { winListeners[ev] = fn; } };
  if ("phone" in opts) window.matchMedia = (q) => ({ matches: !!opts.phone && /max-width: 680px/.test(q) });
  new Function("window", "document", "localStorage", "PM", SRC)(window, document, localStorage, PM);
  const click = (m) => buttons.find((b) => b.dataset.market === m).listeners.click[0]();
  const tab = (v) => tabs.find((t) => t.dataset.view === v).listeners.click[0]();
  const search = (q) => el("#pm-search").listeners.input[0]({ target: { value: q } });
  const count = (v) => String(counts.find((c) => c.dataset.count === v).textContent);
  return { els, store, pending, click, tab, search, count, byId, stripLog, window, winListeners };
}

const settle = () => new Promise((r) => setImmediate(r));

function payload(market, tickers, extra = {}) {
  return {
    run_date: "2026-10-14", ruleset_version: "1.3.1", universe_size: 100, ...extra,
    results: tickers.map((t) => ({
      ticker: t, direction: "bullish", state: "DISPLACED", tier: "A", tags: [],
      regime: "EXPANSION", zones: [], next: "", name: t, sector: "",
      metrics: { displacement_date: extra.as_of || "2026-10-13", sweep_date: "2026-10-10" },
    })),
  };
}

async function deliver(app, market, body) {
  app.pending[`data/phasemap/${market}/latest.json`](body);
  app.pending[`data/phasemap/${market}/narrations.json`]({ run_date: body.run_date, narrations: {} });
  await settle(); await settle();
}

(async () => {
  // 1. The race: NASDAQ then CRYPTO tapped, crypto lands first, NASDAQ and the
  //    boot-time ASX load land after it. The crypto tab must stay crypto.
  {
    const app = boot("asx");
    app.click("nasdaq");
    app.click("crypto");
    await deliver(app, "crypto", payload("crypto", ["BTC"], { as_of: "2026-10-13" }));
    await deliver(app, "nasdaq", payload("nasdaq", ["AAPL"], { as_of: "2026-10-13" }));
    await deliver(app, "asx", payload("asx", ["BHP"], { as_of: "2026-10-13" }));
    const sub = app.els["#pm-sub"].innerHTML;
    ok(sub.startsWith("CRYPTO · "), `the header names the market on screen: ${sub}`);
    const list = app.els["#pm-list"].innerHTML;
    ok(list.includes("BTC") && !list.includes("AAPL") && !list.includes("BHP"),
      "a slow, superseded market's cards never paint over the current one");
    eq(app.store.get("pm-market"), "crypto", "the remembered market is the tapped one");
    ok(app.store.has("pm-seen:crypto"), "the current market's memory is written");
    ok(!app.store.has("pm-seen:nasdaq") && !app.store.has("pm-seen:asx"),
      "a superseded load writes no 'since you last checked' memory");
    ok(Object.keys(JSON.parse(app.store.get("pm-seen:crypto")).states).every((k) => k.startsWith("BTC|")),
      "pm-seen:crypto holds crypto names only");
  }

  // 2. FLASHED keys off as_of (the bar date), not run_date.
  {
    const app = boot("asx");
    await deliver(app, "asx", payload("asx", ["BHP"], { as_of: "2026-10-13", fetched: 1712,
                                                        universe_size: 1924 }));
    const list = app.els["#pm-list"].innerHTML;
    ok(list.includes("⚡ FLASHED"), "a displacement on the newest completed bar is FLASHED");
    const sub = app.els["#pm-sub"].innerHTML;
    ok(sub.includes("scan 14 Oct · bars to 13 Oct"), `header shows both dates: ${sub}`);
    ok(sub.includes("1,712 of 1,924 tickers fetched"),
      `header says how much was fetched: ${sub}`);
  }
  {
    const app = boot("asx");
    const old = payload("asx", ["BHP"]);        // pre-as_of payload: run_date reading kept
    old.results[0].metrics.displacement_date = "2026-10-13";
    await deliver(app, "asx", old);
    ok(!app.els["#pm-list"].innerHTML.includes("⚡ FLASHED"),
      "an old payload without as_of falls back to run_date (no false flash)");
    ok(app.els["#pm-sub"].innerHTML.includes("100 tickers scanned"), "old header wording kept");
  }

  // 3. A carried snapshot says so.
  {
    const app = boot("asx");
    await deliver(app, "asx", payload("asx", ["BHP"], { as_of: "2026-10-09",
                                                        carried_from: "2026-10-10" }));
    ok(app.els["#pm-sub"].innerHTML.includes("bars to 9 Oct (no new bar since the 10 Oct scan)"),
      "a carried-forward snapshot names the scan it carries");
    eq(SHIPPED_FMT_DAY("2026-01-02"), "2 Jan", "a day in this year needs no year");
    eq(SHIPPED_FMT_DAY("2025-12-30"), "30 Dec 2025", "a day in another year says which");
  }

  // 3b. Each market is scanned after its own close (22 Dec 2026), so the three
  //     tabs carry three days, and one Melbourne day can hold two scans: the
  //     nightly's, then the one after the close.
  {
    const app = boot("asx");
    const days = { asx: ["2026-10-14", "2026-10-14"], nasdaq: ["2026-10-14", "2026-10-13"],
                   crypto: ["2026-10-13", "2026-10-12"] };
    for (const m of Object.keys(days)) {
      if (m !== "asx") app.click(m);
      const [run_date, as_of] = days[m];
      await deliver(app, m, { ...payload(m, ["X"], { as_of }), run_date });
      const want = `${m.toUpperCase()} · scan ${SHIPPED_FMT_DAY(run_date)} · bars to ${SHIPPED_FMT_DAY(as_of)} ·`;
      ok(app.els["#pm-sub"].innerHTML.startsWith(want), `each tab says its own days: ${app.els["#pm-sub"].innerHTML}`);
    }

    const visit = async (seen, tickers, as_of) => {
      const a = boot("asx", { store: seen ? { "pm-seen:asx": seen } : {} });
      a.els["#pm-since"] = stubEl("since");
      a.els["#pm-since"].querySelector = () => stubEl("dismiss");
      await deliver(a, "asx", payload("asx", tickers, { as_of }));
      return { said: a.els["#pm-since"].innerHTML, seen: a.store.get("pm-seen:asx") };
    };
    const morning = await visit(null, ["BHP"], "2026-10-13");
    eq(morning.said, "", "a first visit has nothing to compare with");
    const again = await visit(morning.seen, ["BHP", "CBA"], "2026-10-13");
    eq(again.said, "", "the same scan a second time is not news");
    const evening = await visit(morning.seen, ["BHP", "CBA"], "2026-10-14");
    ok(evening.said.includes("SINCE YOU LAST CHECKED (bars to 13 Oct): <b>1</b> new name "),
      `the second scan of one day is: ${evening.said}`);
    const old = JSON.stringify({ run_date: "2026-10-13", states: { "BHP|bullish": "DISPLACED" } });
    ok((await visit(old, ["BHP", "CBA"], "2026-10-13")).said.includes("(scan 13 Oct): <b>1</b> new name "),
      "a memory saved before it kept the bar's day still compares");
    eq((await visit(old.replace("10-13", "10-14"), ["BHP", "CBA"], "2026-10-14")).said, "",
      "and one from the same day stays quiet");
  }

  // 4. Insights (REFINE200 #200): ALL SIGNALS pools longs with signed
  //    shorts, so its random comparator is the draws signed to the same mix,
  //    not the long-only drift (+0.9% read as a loss to +1.9%).
  {
    const INS = fs.readFileSync(path.join(__dirname, "..", "public", "js", "phasemap-insights.js"), "utf8");
    const stats = (all20, rnd20, matched20) => ({
      generated: "2026-10-11", ruleset_version: "1.3.1", cohorts: {},
      all: { fwd_5: 0.001, fwd_10: 0.002, fwd_20: all20 },
      baselines: { random: { fwd_5: 0.004, fwd_10: 0.009, fwd_20: rnd20,
        ...(matched20 == null ? {} : { matched: { fwd_5: 0, fwd_10: 0, fwd_20: matched20 } }) } },
    });
    const run = async (asx, nas, specs) => {
      const els = {};
      const document = { getElementById: (id) => (els[id] = els[id] || { innerHTML: "", textContent: "" }) };
      const files = { "data/phasemap/stats/asx.json": asx, "data/phasemap/stats/nasdaq.json": nas,
                      "data/phasemap/stats/specs_asx.json": specs };
      const fetch = (url) => Promise.resolve({ ok: url in files, json: async () => files[url] });
      new Function("fetch", "document", INS)(fetch, document);
      await settle(); await settle(); await settle();
      return els;
    };
    const line = (await run(stats(0.0086, 0.0189, 0.0003), stats(0.01, 0.02, 0.001)))["fi-frontload"].innerHTML;
    ok(line.includes("20: +0.9% vs +0.0%"), `ASX compares with the matched mix: ${line}`);
    ok(line.includes("NASDAQ at 20: +1.0% vs +0.1%"), "NASDAQ too");
    // The Specs sentence says how much of the market came back, and when: a
    // starved Sunday keeps the last good file.
    const specs = { generated: "2026-12-20", period: "5y", all: { n: 9782, fwd_5: -0.01, fwd_10: -0.01, fwd_20: -0.02 } };
    const spLine = async (sp) => (await run(stats(0, 0, 0), null, sp))["fi-specs"].innerHTML;
    const counted = await spLine({ ...specs, universe: 2066, priced: 1850 });
    ok(counted.includes("9,782 replayed spec signals (5y ASX, 1,850 of 2,066 names, run 2026-12-20): buying"),
      `the Specs sentence names its sample: ${counted}`);
    ok((await spLine(specs)).includes("(5y ASX, run 2026-12-20): buying"),
      "a Specs file from before the count keeps working");
    const old = await run(stats(0.0086, 0.0189, null), null);
    ok(old["fi-frontload"].innerHTML.includes("20: +0.9% vs +1.9%"),
      "an older stats file without `matched` keeps working");
    eq(old["fi-generated"].textContent, "2026-10-11, ruleset v1.3.1", "nor does one without a count of the names it had");
    // The hit is a daily close through T1's far edge (28% of a sample of ASX
    // signals); price touched the zone on 92%, which is what "reached" reads as.
    const cohort = (t1_hit_pct, mae) => ({ t1_hit_pct, mae });
    const page = await run({ ...stats(0, 0, 0), universe: 2066, priced: 1850,
      cohorts: { liquid: cohort(37.3, -0.08), illiquid: cohort(25.3, -0.15) } }, null);
    ok(page["fi-liquidity"].innerHTML.includes("ASX liquid names: 37.3% closed through T1 inside 20 sessions"),
      `the liquidity finding says what was counted: ${page["fi-liquidity"].innerHTML}`);
    eq(page["fi-generated"].textContent, "2026-10-11, ruleset v1.3.1, 1,850 of 2,066 ASX names",
      "the page says how many names the replay had");

    // Until 23 Dec 2026 the replay booked a signal whose price never came back
    // to the entry level at the signal's close: the ones that ran away, about
    // +2% at 20 sessions out of nothing. The files change on the next weekly
    // run, never by hand, so the page says which way the file it read counts.
    const half = (fwd_20, filled, never_filled) => ({ ...cohort(30, -0.08), fwd_20, filled, never_filled });
    const counted20 = (d, way) => ({ ...d, ...way, cohorts: { liquid: cohort(37.3, -0.08), illiquid: cohort(25.3, -0.15),
      "in-sample": half(0.009, 84, 16), "out-of-sample": half(0.003, 43, 7) } });
    const before = counted20(stats(0.0086, 0.0189, 0.0003), {});
    const after = (filled, never_filled) => counted20(stats(0.0012, 0.0189, 0.0021), { fill_rule: "touch", filled, never_filled, waiting: 9 });
    const TOO_HIGH = "gains still count signals whose price never came back to the entry level, " +
      "so they read too high; the next weekly replay corrects them.";
    const LEFT_OUT = "Signals whose price never came back to the entry level were never bought and are left out of the gains: ";
    const PAYS = "No fees are taken off. What counts is the signal line's lead over the random line, and even that is no sign of good picks: when it was checked it was small enough to be luck, and other shares about as jumpy, given the same orders on the same days, had gained about as much after 20 sessions.";
    const cards = async (asx, nas) => {
      const els = await run(asx, nas);
      const got = ["fi-frontload", "fi-oos", "fi-liquidity"].map((id) => els[id].innerHTML);
      for (const html of got) {
        ok(!/NaN|undefined|null|\[object|today|advice/i.test(html), `no hole and no loose word: ${html}`);
        ok(!/\b20\d\d\b/.test(html), `no date typed in: ${html}`);
      }
      return got;
    };
    {
      const [edge, oos, liquid] = await cards(before, before);
      ok(edge.includes("20: +0.9% vs +0.0%. NASDAQ at 20: +0.9% vs +0.0%. These " + TOO_HIGH), `an old file is flagged: ${edge}`);
      ok(!edge.includes(PAYS), "and no lead is read off figures that read too high");
      ok(oos.includes("+0.9% in-sample vs +0.3% out-of-sample (hit rates 30% vs 30%). These " + TOO_HIGH), `in the split too: ${oos}`);
      ok(liquid.includes("The drawdowns still count signals whose price never came back to the entry level, so they read " +
        "too mild; the next weekly replay corrects them."), `a drawdown errs the other way: ${liquid}`);
      ok(![edge, oos, liquid].some((html) => html.includes("left out") || html.includes("leave out")), "an old file leaves nobody out");
      ok((await cards(before, null))[0].includes("These " + TOO_HIGH), "with the NASDAQ file missing as well");
    }
    {
      const [edge, oos, liquid] = await cards(after(850, 150), after(415, 85));
      ok(edge.includes("ASX signals vs the same orders on random later days — 5 sessions: +0.1% vs"), `the new line's opponent: ${edge}`);
      ok(edge.includes("20: +0.1% vs +0.2%. NASDAQ at 20: +0.1% vs +0.2%. " + LEFT_OUT +
        "15% of the ASX ones, 17% of the NASDAQ ones. " + PAYS), `a new file says who is counted: ${edge}`);
      ok(oos.includes(LEFT_OUT + "16% in-sample, 14% out-of-sample. Expect live results"), `each half its own share: ${oos}`);
      ok(liquid.includes("The drawdowns leave out signals whose price never came back to the entry level; the hit rates count them."),
        `and what the drawdowns are of: ${liquid}`);
      ok(![edge, oos, liquid].some((html) => html.includes("still count")), "the old warning is gone");
      ok(!/\bpays\b/.test(edge), "ahead of random days before fees is not money made");
      ok((await cards(after(850, 150), null))[0].includes(LEFT_OUT + "15% of the ASX ones. " + PAYS), "one market alone");
    }
    // a market Yahoo cut short on the Sunday keeps its old file for a week
    const behind = (await cards(after(850, 150), before))[0];
    ok(behind.includes(LEFT_OUT + "15% of the ASX ones. The NASDAQ " + TOO_HIGH) && !behind.includes(PAYS), `NASDAQ behind: ${behind}`);
    const ahead = (await cards(before, after(415, 85)))[0];
    ok(ahead.includes("random entry with the same long/short mix") &&
      ahead.includes(LEFT_OUT + "17% of the NASDAQ ones. The ASX " + TOO_HIGH) && !ahead.includes(PAYS), `ASX behind: ${ahead}`);
    // the page's own words, shown when no file can be read: the gains typed there were the old way's
    const HTML = fs.readFileSync(path.join(__dirname, "..", "public", "phasemap-insights.html"), "utf8");
    const typed = (id) => new RegExp(`id="${id}">.*?</div>`).exec(HTML)[0];
    // (the evidence note's "42% to 44%" is no gain: it is taken out before the look)
    const lessNote = (html) => html.replace(/<span class="pm-lg-note">.*?<\/span>/, "");
    ok(!/\d%/.test(typed("fi-frontload") + lessNote(typed("fi-oos"))), "no gain is typed into the page");
    ok(!/drawdown/.test(typed("fi-liquidity")), "nor a drawdown");

    // Owner, 24 Dec 2026 (his number 22): the first-target rate reads like an
    // edge and is not one (made-up prices hit T1 42% to 44% of the time), and
    // the liquidity card claimed one. Every card that prints the rate says so,
    // from the file or from the page's own typed words.
    {
      const T1_NOTE = '<span class="pm-lg-note">Prices with nothing in them close through the first target ' +
        "about 42% to 44% of the time, so this rate is no sign of an edge.</span>";
      const LIQUID = "The sweep the engine looks for needs resting orders to run, and thin names have few, so the " +
        "two groups are counted apart; the HIDE ILLIQUID toggle shows the liquid end alone. Neither figure is an " +
        "edge: no rule in PhaseMap has been shown to beat similar shares or an index fund (four-way test, 23 Dec).";
      const TITLE = '<span class="pm-lg-term">Liquid names and thin names, counted apart</span>';
      const tiers = { "tier A+": cohort(52.5, -0.05), "tier A": cohort(41.8, -0.05) };
      const full = (d) => ({ ...d, cohorts: { ...d.cohorts, ...tiers } });
      const els = await run(full(after(850, 150)), full(after(415, 85)));
      const RATE_CARDS = ["fi-liquidity", "fi-aplus", "fi-oos"];
      for (const id of RATE_CARDS) {
        const live = els[id].innerHTML;
        ok(/\d%/.test(live), `${id} prints a first-target rate`);
        ok(live.endsWith(T1_NOTE), `${id} says the rate is no sign of an edge: ${live}`);
        ok(typed(id).endsWith(T1_NOTE + "</div>"), `and so do the page's own words: ${typed(id)}`);
      }
      const liquid = els["fi-liquidity"].innerHTML;
      ok(liquid.startsWith(TITLE) && liquid.includes(LIQUID + T1_NOTE), `the liquidity card claims no edge: ${liquid}`);
      ok(typed("fi-liquidity").includes(TITLE) && typed("fi-liquidity").includes(LIQUID + T1_NOTE), "typed alike");
      ok(els["fi-frontload"].innerHTML.startsWith('<span class="pm-lg-term">Signals vs random days, horizon by horizon</span>') &&
        typed("fi-frontload").includes(">Signals vs random days, horizon by horizon<"), "no card is titled an edge");
      const shown = RATE_CARDS.concat("fi-frontload").map((id) => els[id].innerHTML + typed(id)).join(" ");
      for (const bad of [/is the edge/i, /measured edge/i, /earns its keep/i, /edge vs random/i, /advice/i])
        ok(!bad.test(shown), `gone from the cards: ${bad}`);
      ok(!/—/.test(T1_NOTE + LIQUID), "no em dash in the new words");
      const PM_CSS = fs.readFileSync(path.join(__dirname, "..", "public", "css", "phasemap.css"), "utf8");
      ok(/\.pm-lg-note\s*\{[^}]*color:\s*var\(--muted\)/.test(PM_CSS), "the note is muted, in an existing token");
    }

    // The VIVEK card called the long-only replay "the trades the bot takes":
    // 1,841 of them, of which the bot's entry rule takes 252 (22 Dec 2026).
    const RUN = "2026-12-02T05:34:22Z";
    const report = { generated_at: RUN, params: { period: "10y" }, portfolio: { params: { not_simulated: ["time_stop", "daily_guard"] } },
      results: { overall: { n: 1841, win_rate: 47.5, expectancy_r: 0.015, profit_factor: 1.03, total_r: 28.1 } } };
    const rulesOf = (generated_at) => Promise.resolve({ evidence_by_market: {
      asx: { backtest: { n: 49, avg_r: 0.107, generated_at }, live: { n: 72, avg_r: -0.247 } },
      nasdaq: { backtest: { n: 132, avg_r: 0.261, generated_at }, live: null },
      crypto: { backtest: { n: 71, avg_r: -0.009, generated_at } }, nyse: { backtest: null } } });
    const card = async (files, book) => {
      const els = {}, asked = [];
      const fetch = (url) => { asked.push(url); return Promise.resolve({ ok: url in files, json: async () => files[url] }); };
      new Function("fetch", "document", "window", INS)(fetch,
        { getElementById: (id) => (els[id] = els[id] || { innerHTML: "", textContent: "" }) }, book ? { VivekBook: book } : {});
      await settle(); await settle(); await settle();
      ok(!asked.some((u) => /bot_rules/.test(u)), "the rules come from nav.js's one read, never a second download");
      return (els["fi-vivek"] || { innerHTML: "" }).innerHTML;
    };
    const LONG = { "data/vivek_backtest_longonly.json": report };
    const own = await card(LONG, { rules: () => rulesOf(RUN) });
    ok(own.includes("1841 walk-forward trades (long-only, every armed A+ or A setup; 10y, real engine, next-bar-open fills, " +
      "stop-first, no time stop, costs included): 47.5% win rate"), `the label says what the trades are: ${own}`);
    ok(own.includes("+28.1R total. The bot's own rule takes 252 of them: +0.155R expectancy. By signal level"),
      `and the bot's own figure stands beside it: ${own}`);
    ok(!/the trades the bot takes/.test(INS.replace(/\/\/[^\n]*/g, "")), "the old label is gone");
    // no figure to print beside THIS report: say where it is, and keep the card
    const some = "The bot's own rule takes only some of them: see section 8 of the System page.";
    for (const book of [{ rules: () => rulesOf("2026-12-30T05:00:00Z") }, { rules: () => Promise.reject(new Error("down")) },
      { rules: () => Promise.resolve(null) }, { rules: () => Promise.resolve({}) }, {}, null]) {
      const html = await card(LONG, book);
      ok(html.includes("1841 walk-forward trades") && html.includes(some) && !/252/.test(html), `no figure of another run: ${html}`);
    }
    const both = await card({ "data/vivek_backtest.json": { ...report, generated_at: "2026-12-20T14:15:58Z", portfolio: {} } }, { rules: () => rulesOf(RUN) });
    ok(both.includes("(both directions, shorts included; 10y") && both.includes(some) && !/252/.test(both), `the fallback report: ${both}`);
    ok(!/time stop/.test(both), "a report that does not say so is not said to lack a time stop");
    const SYS = fs.readFileSync(path.join(__dirname, "..", "public", "system.html"), "utf8");
    ok(/<h2>8 \u00b7 Backtest evidence[\s\S]*?<\/section>/.exec(SYS)[0].includes('id="sys-backtest"'),
      "section 8 of the System page is still where the bot's figure is");
  }

  // 5. UI100 #67: a phone with no saved density opens COMPACT; a saved pick
  //    wins; a PC (or no matchMedia) keeps FULL.
  {
    const dens = async (opts) => {
      const app = boot("asx", opts);
      await deliver(app, "asx", payload("asx", ["BHP"], { as_of: "2026-10-13" }));
      return app.els["#pm-list"].className;
    };
    ok((await dens({ phone: true })).includes("pm-density-compact"), "a phone opens COMPACT");
    ok((await dens({ phone: true, store: { "pm-density": "full" } })).includes("pm-density-full"),
      "a saved density wins on a phone");
    ok((await dens({ phone: false })).includes("pm-density-full"), "a PC keeps FULL");
    ok((await dens({})).includes("pm-density-full"), "no matchMedia: FULL");
  }

  // 6. UI100 #68/#71: COMPACT builds the head line only; FULL shows the
  //    narrative without the engine's closing disclaimer sentence.
  {
    const narr = "Displacement confirmed on 2026-10-13. Analysis only — not financial advice.";
    const run = async (density) => {
      const app = boot("asx", { store: { "pm-density": density } });
      app.pending["data/phasemap/asx/latest.json"](payload("asx", ["BHP"], { as_of: "2026-10-13" }));
      app.pending["data/phasemap/asx/narrations.json"]({ run_date: "2026-10-14", narrations: { "BHP|bullish": narr } });
      await settle(); await settle();
      return app.els["#pm-list"].innerHTML;
    };
    const compact = await run("compact");
    ok(compact.includes("BHP") && compact.includes("pm-card-head"), "COMPACT renders the head line");
    ok(!/pm-ladder|pm-narration|pm-metrics|pm-why/.test(compact), "COMPACT builds nothing under the head");
    const full = await run("full");
    ok(full.includes("Displacement confirmed on 2026-10-13.") && /pm-metrics/.test(full), "FULL shows the narrative and stats");
    ok(!/financial advice/i.test(full), "the disclaimer sentence never reaches the screen");
    ok(!/pm-metrics/.test(await run("cozy")), "COZY skips the stats line it never showed");
  }

  // 7. UI100 shared helpers: the head keeps side · state · grade; engine tags
  //    and the regime moved into "Why flagged"; ILLIQUID keeps a head chip
  //    outside the extras box that may drop a chip (spec: never disabled).
  {
    const rec = { ticker: "X", direction: "bullish", state: "RUNNING", tier: "A+", regime: "ROTATION",
                  tags: ["FAST_FLIP", "ANCHOR_CONTEXT", "ILLIQUID", "SOME_NEW_TAG"], metrics: {}, zones: [] };
    const head = REAL.headBadgesHTML(rec);
    ok(/LONG/.test(head) && /RUNNING/.test(head) && /A\+/.test(head), "head: side, state, grade");
    ok(!/FAST_FLIP|ANCHOR_CONTEXT|ROTATION|ILLIQUID/.test(head), "head: no engine tags, no regime");
    const warn = REAL.warnTagsHTML(rec);
    ok(/ILLIQUID/.test(warn) && !/FAST_FLIP|ANCHOR/.test(warn), "warnings: ILLIQUID only");
    const why = REAL.whyListHTML(rec);
    ["FAST_FLIP", "ANCHOR_CONTEXT", "ROTATION", "ILLIQUID", "SOME_NEW_TAG"].forEach((t) =>
      ok(why.includes(t), `"Why flagged" carries ${t}`));
    ok(!/<ul>/.test(REAL.whyHTML(rec, true)) && /<ul>/.test(REAL.whyHTML(rec)), "whyHTML(rec, true) is the summary only");
    ok(/headBadgesHTML\(rec\)\}\$\{PM\.warnTagsHTML\(rec\)\}/.test(SRC) && !/pm-head-extra[^`]*warnTagsHTML/.test(SRC),
      "phasemap.js puts the warnings beside the grade, outside the extras box");
    eq(REAL.stripDisclaimer("A. B. Analysis only — not financial advice."), "A. B.", "the closing sentence goes");
    eq(REAL.stripDisclaimer("No advice talk here."), "No advice talk here.", "other text is untouched");
  }

  // 8. UI100 #75: the strip and the compact mark keep the evidence note.
  {
    const rows = [{ ticker: "A", side: "long", lenses: ["VIVEK", "PHASEMAP"], count: 2 },
                  { ticker: "B", side: "long", lenses: ["VIVEK", "PHASEMAP"], count: 2 }];
    const strip = REAL.confluenceBannerHTML(rows, "asx", 1);
    ok(strip.includes(REAL.CONFLUENCE_UNPROVEN), "the strip carries CONFLUENCE_UNPROVEN");
    ok(/data-conf-more[^>]*>\+1 more</.test(strip), "+N more is a button");
    ok(REAL.confluenceMarkHTML(rows[0], "PHASEMAP").includes(REAL.CONFLUENCE_UNPROVEN),
      "the compact multi-lens mark carries CONFLUENCE_UNPROVEN");
  }

  // ── UI100 review (2026-10-20): the defects two verifiers reproduced ─────
  const conflFor = (m) => {
    const rows = Array.from({ length: 12 }, (_, i) =>
      ({ ticker: `${m.toUpperCase()}${i}`, side: "long", lenses: ["VIVEK", "PHASEMAP"], count: 2 }));
    return { of: (t) => rows.find((r) => r.ticker === t) || null, all: () => rows };
  };
  const stripPM = { loadConfluence: (m) => Promise.resolve(conflFor(m)),
                    confluenceBannerHTML: REAL.confluenceBannerHTML };

  // 9. #3 (race guard): the multi-lens strip belongs to the market it was
  //    read for. state.confl outlived a failed switch, so "+N more" or a
  //    rotate after ASX -> NASDAQ (NASDAQ's file failing) redrew 39 ASX
  //    names linking to chart.html?m=nasdaq&s=ADH.
  {
    const app = boot("asx", { strip: {}, PM: stripPM });
    await deliver(app, "asx", payload("asx", ["BHP"], { as_of: "2026-10-13" }));
    const strip = app.byId["conf-banner"];
    ok(strip && strip.innerHTML.includes("m=asx&s=ASX0") && strip.more, "the ASX strip draws, with its +N more");
    const tapMore = strip.more.listeners.click[0];
    app.click("nasdaq");
    const kept = app.byId["conf-banner"];
    ok(kept.style.visibility === "hidden" && !/ASX\d/.test(kept.innerHTML),
      "a market switch takes the other market's names down at once (its line is kept, unseen)");
    app.pending["data/phasemap/nasdaq/latest.json"](null, 503);
    app.pending["data/phasemap/nasdaq/narrations.json"](null, 503);
    await settle(); await settle();
    ok(/Couldn't load the NASDAQ/.test(app.els["#pm-sub"].textContent), "NASDAQ's load failed");
    tapMore();
    ok(!app.byId["conf-banner"], '"+N more" after the failed load draws no strip');
    app.window.innerWidth = 360;
    app.winListeners.resize();
    await new Promise((r) => setTimeout(r, 260));
    ok(!app.byId["conf-banner"], "nor does a rotate");
    ok(!app.stripLog.some((h) => /m=nasdaq[^"]*s=ASX/.test(h)), "an ASX name never links to the NASDAQ chart");
  }

  // 9b. The strip used to be asked for after the scan and to land on top of
  //     the drawn cards: the list slid down 50px a second after it was read
  //     (2026-12-22). Its line is kept, unseen, until the answer is in.
  {
    const asks = [];
    const sent = [];
    const late = { ...stripPM, onFetch: (url) => sent.push(url),
      loadConfluence: (m) => new Promise((res) => asks.push([m, res, sent.join()])) };
    const none = { of: () => null, all: () => [] };
    const cards = payload("asx", ["BHP"], { as_of: "2026-10-13" });
    const strip = (app) => app.byId["conf-banner"];
    const unseen = (app) => strip(app).style.visibility === "hidden" && /<a /.test(strip(app).innerHTML);

    const app = boot("asx", { strip: {}, PM: late });
    eq(asks.length, 1, "the multi-lens files are asked for beside the scan, not after it");
    eq(asks[0][2], "data/phasemap/asx/latest.json,data/phasemap/asx/narrations.json",
      "and behind the scan's own two files, which draw the cards");
    ok(unseen(app), "the strip's line is there, unseen, before the cards are");
    await deliver(app, "asx", cards);
    const line = strip(app);
    ok(unseen(app), "and while they are drawn and the answer is still out");
    asks[0][1](conflFor("asx"));
    await settle();
    ok(strip(app) === line && line.style.visibility === "" && line.innerHTML.includes("s=ASX0"),
      "the answer fills that same line");

    // nothing aligned, the cards already drawn: the empty line goes with the
    // reader's next redraw, not from under his thumb
    const quiet = boot("asx", { strip: {}, PM: late });
    await deliver(quiet, "asx", cards);
    asks[1][1](none);
    await settle();
    ok(strip(quiet) && unseen(quiet), "nothing aligned: the drawn cards do not move");
    quiet.tab("watch");
    ok(!strip(quiet), "and the empty line goes when the list is redrawn");

    // nothing aligned, known before the cards: no line at all
    const early = boot("asx", { strip: {}, PM: late });
    asks[2][1](none);
    await settle();
    ok(!strip(early), "an answer that beats the cards leaves no empty line");
    await deliver(early, "asx", cards);
    ok(!strip(early), "nor do the cards bring it back");

    // no scan, no strip -- whichever of the two is in first
    const down = boot("asx", { strip: {}, PM: late });
    down.pending["data/phasemap/asx/latest.json"](null, 503);
    down.pending["data/phasemap/asx/narrations.json"](null, 503);
    await settle(); await settle();
    ok(!strip(down), "a failed scan keeps no line");
    asks[3][1](conflFor("asx"));
    await settle();
    ok(!strip(down), "and an answer that lands after it draws no strip");
  }

  // 9c. An address that names a market (?m=asx) follows the switch, or the way
  //     back from a chart would undo it.
  {
    const named = [];
    const was = VivekUtil.nameMarket;
    VivekUtil.nameMarket = (m) => named.push(m);
    try { boot("asx").click("crypto"); } finally { VivekUtil.nameMarket = was; }
    eq(named.join(), "crypto", "a market tap renames the market in the address");
  }

  // 10. #2: the one-line phone strip drops whole names until "+N more"
  //     fits (at 320px it sat past the clip: 75 NASDAQ names unreachable).
  //     Here a name is 80px, the label 70, the opener 60, the strip 266.
  {
    const fit = (names, more) => 70 + 80 * names + (more ? 60 : 0);
    const app = boot("asx", { phone: true, strip: { fit }, store: { "pm-density": "compact" }, PM: stripPM });
    await deliver(app, "asx", payload("asx", ["BHP"], { as_of: "2026-10-13" }));
    const html = app.byId["conf-banner"].innerHTML;
    eq((html.match(/<a /g) || []).length, 1, "the strip keeps the names that fit beside the opener");
    ok(/data-conf-more[^>]*>\+11 more</.test(html), "and the opener counts every name it folded");
    ok(html.includes(REAL.CONFLUENCE_UNPROVEN), "the strip keeps CONFLUENCE_UNPROVEN");
  }

  // CSS rules as {sel, body}, comments out, @media bodies flattened
  const CSS = fs.readFileSync(path.join(__dirname, "..", "public", "css", "phasemap.css"), "utf8")
    .replace(/\/\*[\s\S]*?\*\//g, "");
  const RULES = [...CSS.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
    .map((m) => ({ sel: m[1].trim(), body: m[2] }));
  const targets = (re) => RULES.filter((r) => r.sel.split(",").some((s) => re.test(s.trim())));

  // 11. #1 (spec: the ILLIQUID tag can never be hidden): the COMPACT head
  //     wraps rather than run a warning past the card edge (the nowrap line
  //     clipped it on 200 of 466 ASX warning rows at 320px), nothing hides
  //     or clips a warning chip, and the extras box -- the only place a chip
  //     may drop -- holds CHART → but never a warning.
  {
    const head = targets(/\.pm-density-compact\b.*\.pm-card-head$/);
    ok(head.some((r) => /flex-wrap:\s*wrap\b/.test(r.body)), "the COMPACT head line wraps");
    ok(!head.some((r) => /nowrap/.test(r.body)), "no rule pins the COMPACT head to one line");
    const warn = targets(/(\.pm-tag-illiquid|\.pm-tag-halt|\.pm-card-head\s*>\s*\.pm-tag)$/);
    ok(warn.length >= 3, `the warning chip rules are found (${warn.length})`);
    ok(!warn.some((r) => /display:\s*none|visibility:\s*hidden|overflow:|max-width|text-overflow/.test(r.body)),
      "no rule hides, clips or shortens a warning chip");
    ok(/pm-head-extra">\$\{extra\}\$\{cue\}/.test(SRC), "COMPACT puts CHART → last in the extras box");
    const extra = targets(/\.pm-density-compact \.pm-head-extra$/);
    ok(extra.some((r) => /flex:\s*1 1 0\b/.test(r.body)), "the extras box never opens a line of its own (basis 0)");
  }

  // 12. #4: below 381px the stepper keeps the step before the current one,
  //     the current one and the next (the whole path ran past the card at
  //     360-375px: "… RUNNING › COM…"); the rest stay in the markup, marked.
  {
    const rec = (state, metrics = {}) => ({ state, metrics });
    const cases = [rec("TRAP_SET"), rec("SWEPT"), rec("DISPLACED"), rec("RUNNING"), rec("COMPLETE"),
      rec("STALLED", { sweep_date: "x", displacement_date: "y" }), rec("DEAD", { sweep_date: "x" }), rec("STALLED")];
    for (const r of cases) {
      const html = REAL.stepperHTML(r);
      const steps = html.match(/class="pm-step [^"]*"/g);
      const shown = steps.filter((c) => !/\bis-(far|later)\b/.test(c));
      ok(shown.length <= 3 && shown.some((c) => /\bis-now\b/.test(c)),
        `${r.state}: at most 3 steps on a narrow phone, the current one among them (${shown.length})`);
      const folds = (html.match(/pm-step-fold/g) || []).length;
      const arrows = (html.match(/class="pm-step-arrow"/g) || []).length;
      eq(arrows, shown.length - 1 + folds, `${r.state}: one arrow between each shown step (and in each "…")`);
    }
    eq(REAL.stepperHTML(rec("RUNNING")).match(/class="pm-step /g).length, 5, "every step stays in the markup");
    ok(/@media \(max-width: 380px\)\s*\{[^@]*\.pm-step\.is-far[^}]*display:\s*none/.test(CSS),
      "phasemap.css folds is-far / is-later steps below 381px");
  }

  // 13. #7: the stepper dims by colour, never opacity (muted-2 at 0.6 read
  //     3.8:1 on the card, under the 4.5:1 the contrast gate holds text to).
  {
    const step = targets(/\.pm-step(per|-arrow|-fold)?\b/);
    ok(step.length >= 6, `the stepper rules are found (${step.length})`);
    ok(!step.some((r) => /opacity/.test(r.body)), "no stepper text carries an opacity");
  }

  // 14. #5: two-up, the loading skeletons take a whole row each.
  ok(/@media \(min-width: 1100px\)\s*\{[^@]*\.pm-list > \.pm-skel\s*\{\s*grid-column:\s*1 \/ -1/.test(CSS),
    "the loading skeletons span the 2-up grid");

  // ── audit 2026-12-02 (R5, B23, B24, D3, null-last sort) ───────────────
  // R5: a market switch drops the old market's cards AT ONCE, and a tab or
  //     search tap during the load never redraws them with new-market links.
  {
    const app = boot("asx");
    await deliver(app, "asx", payload("asx", ["CBA", "BHP"], { as_of: "2026-10-13" }));
    ok(app.els["#pm-list"].innerHTML.includes("CBA"), "ASX cards drawn");
    app.click("crypto");
    ok(!app.els["#pm-list"].innerHTML.includes("CBA"), "the switch clears the ASX cards at once");
    ok(app.els["#pm-list"].innerHTML.includes("pm-skel"), "and shows the loading skeleton");
    app.tab("all");
    app.search("CB");
    const mid = app.els["#pm-list"].innerHTML;
    ok(!mid.includes("CBA") && mid.includes("pm-skel"),
      "a tab or search tap during the load redraws no ASX card (no chart.html?m=crypto&s=CBA)");
    eq(app.count("all"), "\u2013", "the tab counts are cleared with the old market (a dash: no scan in hand is not a real 0)");
    app.search("");
    await deliver(app, "crypto", payload("crypto", ["BTC"], { as_of: "2026-10-13" }));
    ok(app.els["#pm-list"].innerHTML.includes("BTC"), "the new market draws when it lands");
  }
  // R5: a superseded load of the SAME market (a retry) is dropped too.
  {
    const app = boot("asx");
    const firstLatest = app.pending["data/phasemap/asx/latest.json"];
    const firstNarr = app.pending["data/phasemap/asx/narrations.json"];
    app.click("nasdaq"); app.click("asx");          // a second ASX load supersedes the first
    await deliver(app, "asx", payload("asx", ["NEW"], { as_of: "2026-10-13" }));
    firstLatest(payload("asx", ["OLD"], { as_of: "2026-10-12" }));
    firstNarr({ run_date: "2026-10-14", narrations: {} });
    await settle(); await settle();
    const list = app.els["#pm-list"].innerHTML;
    ok(list.includes("NEW") && !list.includes("OLD"), "the older reply of the same market never paints");
  }
  // B23: a tab's count follows every active filter (search, tier, side, liquidity).
  // B24: a query with a space matches ("CB A" finds CBA) and an exact ticker ranks first.
  {
    const app = boot("asx", { store: { "pm-view": "all" } });
    const p = payload("asx", ["XCBAX", "CBA", "BHP"], { as_of: "2026-10-13" });
    p.results[2].state = "TRAP_SET";
    await deliver(app, "asx", p);
    eq(app.count("all"), "3", "all three names counted");
    eq(app.count("watch"), "1", "BHP is a WATCH name");
    app.search("CB A");
    const list = app.els["#pm-list"].innerHTML;
    ok(list.includes(">CBA<") && list.includes(">XCBAX<"), `"CB A" finds CBA (and XCBAX): ${list.length}`);
    ok(list.indexOf(">CBA<") < list.indexOf(">XCBAX<"), "the exact ticker ranks before a substring hit");
    eq(app.count("all"), "2", "the ALL badge counts the search's matches");
    eq(app.count("watch"), "0", "and the WATCH badge counts none (BHP does not match)");
  }
  // D3: a corrupt saved preset never leaves the page without a view.
  {
    const app = boot("asx", { store: { "pm-presets": JSON.stringify([{ name: "bad", view: "watchlist", tier: 7, dir: "up", sort: "x" }]) } });
    await deliver(app, "asx", payload("asx", ["BHP"], { as_of: "2026-10-13" }));
    ok(!/state\.view === "watchlist"/.test(SRC), "the dead watchlist branch is gone");
    ok(app.els["#pm-list"].innerHTML.includes("BHP"), "the page renders beside a corrupt preset");
    const fnAt = SRC.indexOf("function applyPreset(");
    const fnEnd = SRC.indexOf("\n  }\n", fnAt) + 4;
    const st = { view: "all", tier: "A", dir: "bullish", sort: "fresh", hideIlliquid: true };
    const apply = new Function("VIEWS", "FILTER_DEFAULTS", "state", "lsSet", "syncFilterButtons", "render", "PAGE",
      SRC.slice(SRC.indexOf("const PRESET_OK = {"), fnAt) + SRC.slice(fnAt, fnEnd) + "\nreturn applyPreset;")(
      { setups: [], all: [] }, { view: "setups", tier: "all", dir: "all", sort: "default" }, st,
      () => {}, () => {}, () => {}, 60);
    apply({ view: "watchlist", tier: 7, dir: "up", sort: "x" });
    eq(JSON.stringify([st.view, st.tier, st.dir, st.sort, st.hideIlliquid]),
      JSON.stringify(["setups", "all", "all", "default", false]),
      "every corrupt preset field falls back to its default");
    apply(null);
    eq(st.view, "setups", "a null preset is ignored, not thrown on");
  }
  // null-last sort: TURNOVER and Z-R:R put a name with no figure LAST.
  {
    const app = boot("asx", { store: { "pm-view": "all", "pm-sort": "turnover" } });
    const p = payload("asx", ["NOTURN", "SMALL", "BIG"], { as_of: "2026-10-13" });
    p.results[1].metrics.avg_turnover_20d = 1e5;
    p.results[2].metrics.avg_turnover_20d = 9e6;
    await deliver(app, "asx", p);
    const list = app.els["#pm-list"].innerHTML;
    ok(list.indexOf(">BIG<") < list.indexOf(">SMALL<") && list.indexOf(">SMALL<") < list.indexOf(">NOTURN<"),
      "largest turnover first, the name with none last");
  }
  // Z-R:R measures to the first target still AHEAD of price. A gap can jump a
  // band no wick touches, which stays UNTESTED: on 21 Dec 2026 that left 28
  // names with no figure and sorted last (ACS is 2.25 to its next target). The
  // chart page's prev/next list has its own copy and must walk the same order.
  {
    const cut = (src, head, end) => {
      const a = src.indexOf(head), b = src.indexOf(end, a);
      assert.ok(a >= 0 && b > a, `${head} moved`);
      return src.slice(a, b + end.length);
    };
    const CHART = fs.readFileSync(path.join(__dirname, "..", "public", "js", "chart.js"), "utf8");
    const page = new Function(cut(SRC, "function zoneRR(rec) {", "\n  }\n") + "return zoneRR;")();
    const chart = new Function(cut(CHART, "const zRR = (r) => {", "\n      };\n") + "return zRR;")();
    const rec = (direction, stop, ...targets) => ({ direction, metrics: { close: 10 }, zones: [
      { id: "inv_hard", type: "INVALIDATION_HARD", status: "UNTESTED", low: stop, high: stop },
      ...targets.map(([mid, status], i) => (
        { id: `t${i + 1}`, type: "TARGET", status, low: mid - 0.25, high: mid + 0.25 }))] });
    for (const [what, r, want] of [
      ["a long that gapped over T1", rec("bullish", 8, [9, "UNTESTED"], [13, "UNTESTED"]), 1.5],
      ["a short that gapped under T1", rec("bearish", 12, [11, "UNTESTED"], [7, "UNTESTED"]), 1.5],
      ["a T1 still ahead", rec("bullish", 8, [11, "TESTED"], [13, "UNTESTED"]), 0.5],
      ["a consumed T1", rec("bullish", 8, [11, "CONSUMED"], [13, "UNTESTED"]), 1.5],
      ["every target behind price", rec("bullish", 8, [9, "UNTESTED"]), null],
    ]) {
      eq(page(r), want, `${what}: the page's Z-R:R`);
      eq(chart(r), want, `${what}: the chart's prev/next order`);
    }
  }
  // R14: a market switch (or a retry) swaps the cards for the skeleton, so a
  // reading in progress is stopped AT ONCE, not when the next market lands --
  // a failed load would otherwise play on with no button left to stop it.
  {
    let stops = 0;
    const app = boot("asx", { PM: { stopSpeak: () => { stops++; } } });
    await deliver(app, "asx", payload("asx", ["BHP"], { as_of: "2026-10-13" }));
    const before = stops;
    app.click("nasdaq");
    ok(stops > before, "the switch stops the reading before the NASDAQ reply resolves");
    ok(!/BHP/.test(app.els["#pm-list"].innerHTML), "and the old cards are gone");
  }

  // Ruleset 1.4.1: a band one published price wide prints as that price, a
  // floored edge as 0, and two edges the short print would show alike get more
  // decimals. One case table with the card sentences' printer
  // (phasemap/narrate/renderer.py fmt_band, phasemap/tests/test_units.py).
  {
    const cases = JSON.parse(fs.readFileSync(
      path.join(__dirname, "..", "tests", "fixtures", "phasemap_band_cases.json"), "utf8")).cases;
    ok(cases.length >= 10, "the band case table is there");
    for (const c of cases) eq(REAL.fmtBand(c.low, c.high), c.js, `fmtBand: ${c.what}`);
    eq(REAL.fmtBand(null, 1), "—–1.000", "a missing edge is a dash, as before");
    const rec = { metrics: { close: 0.125 }, zones: [
      { id: "demand", type: "DEMAND", status: "TESTED", low: 0.11, high: 0.110001 },
      { id: "inv_hard", type: "INVALIDATION_HARD", status: "UNTESTED", low: 1e-6, high: 0.11 },
      { id: "t1", type: "TARGET", status: "UNTESTED", low: 0.14, high: 0.15 }] };
    const html = REAL.ladderHTML(rec);
    ok(html.includes('<span class="pm-rung-prices">0.110</span>'), "the ladder prints a one-price band once");
    ok(html.includes('<span class="pm-rung-prices">0.000001–0.110</span>'), "and a floored edge as the floor price");
    ok(html.includes('<span class="pm-rung-prices">0.140–0.150</span>'), "an ordinary band is unchanged");
    ok(!html.includes("0.110–0.110"), "never a range of two equal prices");
  }

  console.log(`phasemap_page.test.js: ${checks} checks passed`);
})().catch((e) => { console.error(e); process.exit(1); });
