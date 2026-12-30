#!/usr/bin/env node
/* From a list to a chart and back, without losing his place (2026-12-22).
 *
 * What was wrong, as walked on a phone:
 *   - the chart's < and > stepped the raw scan file: from the deck's A+ longs
 *     the next chart was a short that is not on that list, and from the journal
 *     a name the book does not hold, with "Journal" turned into "Dashboard";
 *   - every list but the deck came back at the top, and the live host's
 *     redirect (/chart.html -> /chart) had quietly broken the deck's too;
 *   - Momentum forgot the market, "Ignition" came back to a shut panel.
 *
 * public/js/util.js holds the one answer (keepPlace / keptList). It runs here
 * whole, as shipped, over a small page: rows with heights, one sessionStorage
 * per tab, the browser's own words for how a page was reached. The callers are
 * sliced out of the shipped files, never re-typed.
 * Run with: node test/keep_place.test.js
 */
"use strict";
const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");

const JS = path.join(__dirname, "..", "public", "js");
const read = (f) => fs.readFileSync(path.join(JS, f), "utf8");
const UTIL = read("util.js"), APP = read("app.js"), CHART = read("chart.js"), MOM = read("momentum.js");

const tests = [];
const test = (name, fn) => tests.push([name, fn]);

function fnSrc(src, name) {
  let at = src.search(new RegExp(`\\bfunction\\s+${name}\\s*\\(`));
  assert.ok(at >= 0, `no declaration of function ${name}()`);
  if (src.slice(Math.max(0, at - 6), at) === "async ") at -= 6;
  for (let i = src.indexOf("}", at); i > 0; i = src.indexOf("}", i + 1)) {
    try { new Function(`return (${src.slice(at, i + 1)});`); return src.slice(at, i + 1) + "\n"; } catch (_) { /* keep walking */ }
  }
  assert.fail(`could not slice ${name}()`);
}
function constSrc(src, name) {
  const at = src.search(new RegExp(`\\bconst\\s+${name}\\s*=`));
  assert.ok(at >= 0, `no const ${name}`);
  for (let i = src.indexOf(";", at); i > 0; i = src.indexOf(";", i + 1)) {
    try { new Function(src.slice(at, i + 1)); return src.slice(at, i + 1) + "\n"; } catch (_) { /* keep walking */ }
  }
  assert.fail(`could not slice const ${name}`);
}

// ── a browser tab, and the pages opened in it ───────────────────────────────
const SITE = "https://site.test";
// `fault`: "refused" = private mode, every call throws; "full" = no room left
function tab(fault, kept) {
  const m = kept || new Map();
  const no = () => { throw new Error(fault); };
  return { kept: m, storage: {
    getItem: (k) => (fault === "refused" ? no() : m.has(k) ? m.get(k) : null),
    setItem: (k, v) => (fault ? no() : m.set(k, String(v))),
    removeItem: (k) => (fault === "refused" ? no() : m.delete(k)),
  } };
}
// A page: `above` px of header, then a box "#list" of rows [href, height, how?]:
// "folded" = not laid out at all, "shut" = its size kept, unseen (a button in a
// Specs row that is not open). `cover` = the header that stays on the screen.
// `from` is the page before it (a site path or a whole address), `type` the
// browser's word for the visit: navigate, reload, back_forward.
function open(t, url, { from = "", type = "navigate", above = 100, auto = false, cover = 0 } = {}) {
  const at = new URL(url, SITE);
  const P = { y: 0, above, below: 0, rows: [], moves: [], on: {}, docOn: {}, ro: null, raf: [], timers: [], replaced: [], H: 844 };
  const total = () => P.above + P.rows.reduce((a, r) => a + r.offsetHeight, 0) + P.below;
  const root = { style: {}, contains: () => false, get scrollHeight() { return Math.max(total(), P.H, parseFloat(root.style.minHeight) || 0); } };
  P.root = root;
  const box = { contains: () => false, matches: (s) => s === "#list", closest: (s) => (s === "#list" ? box : null), parentElement: null,
    querySelectorAll: () => P.rows.slice() };
  P.draw = (list) => {
    P.rows = list.map(([href, h, how]) => { const hidden = how === "folded"; return {
      href, style: {}, isRow: true, parentElement: box, offsetParent: null, shut: how === "shut",
      contains(n) { return n === this; },
      getBoundingClientRect() { return { left: 0, width: 390, top: this.offsetTop - P.y, height: this.offsetHeight }; },
      getAttribute: (k) => (k === "href" ? href : null),
      closest(s) { return s === "#list" ? box : s.includes("chart.html?") ? this : null; },
      matches: (s) => s.includes("chart.html?"),
      checkVisibility: () => !hidden,
      get offsetHeight() { return hidden ? 0 : h; },
      get offsetTop() { return P.above + P.rows.slice(0, P.rows.indexOf(this)).reduce((a, r) => a + r.offsetHeight, 0); },
      get isConnected() { return P.rows.includes(this); },
      get previousElementSibling() { return P.rows[P.rows.indexOf(this) - 1] || null; },
      get nextElementSibling() { return P.rows[P.rows.indexOf(this) + 1] || null; },
    }; });
  };
  const document = {
    referrer: from ? new URL(from, SITE).href : "",
    body: { offsetTop: 0, get offsetHeight() { return total(); } }, documentElement: root,
    addEventListener: (n, fn) => { (P.docOn[n] = P.docOn[n] || []).push(fn); },
    querySelectorAll: (sel) => { const q = /^\[href\^="([^"]*)"\]/.exec(sel)[1]; return P.rows.filter((r) => r.href.startsWith(q)); },
    elementFromPoint: (x, y) => (y < 0 || y >= P.H ? null : y < cover ? root
      : P.rows.find((r) => r.offsetHeight && !r.shut && P.y + y >= r.offsetTop && P.y + y < r.offsetTop + r.offsetHeight) || box),
  };
  const window = { innerWidth: 390, innerHeight: P.H, get scrollY() { return P.y; },
    scrollTo: (x, y) => { P.y = Math.max(0, Math.min(y, root.scrollHeight - P.H)); P.moves.push(P.y); },
    addEventListener: (n, fn) => { (P.on[n] = P.on[n] || []).push(fn); },
    removeEventListener: (n, fn) => { P.on[n] = (P.on[n] || []).filter((f) => f !== fn); } };
  class ResizeObserver {
    constructor(fn) { this.fn = fn; this.live = false; P.ro = this; }
    observe() { this.live = true; this.seen = null; }
    disconnect() { this.live = false; }
  }
  // one painted frame, in a browser's order: the scroll events of the last
  // one, frame callbacks, then the observers
  const scrolled = () => (P.on.scroll || []).slice().forEach((fn) => fn());
  P.paint = () => {
    if (P.last !== P.y) { P.last = P.y; scrolled(); }
    P.raf.splice(0).forEach((fn) => fn());
    if (P.ro && P.ro.live && P.ro.seen !== total()) { P.ro.seen = total(); P.ro.fn(); }
    return P;
  };
  P.top = (href) => { const r = P.rows.find((x) => x.href === href); return r.offsetTop - P.y; };
  P.tap = (i) => { P.docOn.click.forEach((fn) => fn({ target: P.rows[i] })); return P; };
  P.touch = () => (P.on.touchstart || []).slice().forEach((fn) => fn());
  P.scroll = (y) => { window.scrollTo(0, y); P.last = P.y; scrolled(); };
  P.leave = () => (P.on.pagehide || []).slice().forEach((fn) => fn());
  const history = { state: null, scrollRestoration: "auto", replaceState: (s, _, u) => P.replaced.push(String(u)) };
  P.history = history;
  P.U = new Function("window", "document", "location", "history", "sessionStorage", "performance", "ResizeObserver",
    "requestAnimationFrame", "getComputedStyle", "setTimeout", "clearTimeout", UTIL + "\nreturn window.VivekUtil;")(
    window, document, { href: at.href, origin: at.origin, pathname: at.pathname, search: at.search }, history, t.storage,
    { getEntriesByType: () => [{ type }] }, ResizeObserver, (fn) => P.raf.push(fn),
    (n) => ({ contentVisibility: auto && n.isRow ? "auto" : "visible", visibility: n.shut ? "hidden" : "visible" }), (fn, ms) => P.timers.push([fn, ms]), () => {});
  return P;
}
const link = (s, q = "&src=journal") => `chart.html?s=${s}&m=asx${q}`;
const rows = (...names) => names.map((n) => [link(n), 100]);
// the chart that link opens, as the live host names it (no .html)
const chart = (t, href, from) => open(t, "/chart?" + href.split("?")[1], { from: from || "/journal" });

// ── the list ────────────────────────────────────────────────────────────────
test("the chart steps the list that was on the screen: its rows, its order, each row's own link", () => {
  const t = tab(), p = open(t, "/journal.html");
  p.draw(rows("ZIP", "BHP", "ACF", "WES", "CBA"));      // sorted by something other than the name
  p.U.keepPlace({ list: "#list" });
  p.tap(2);
  const k = chart(t, link("ACF")).U.keptList();
  assert.deepEqual(k.links, ["ZIP", "BHP", "ACF", "WES", "CBA"].map((s) => link(s)));
  assert.equal(k.at, 2);
  const U = chart(t, link("ACF")).U;
  assert.equal(U.stepList(U.keptList(), 3), link("WES"), "a step is that row's own link, so its way back is the same");
  assert.equal(chart(t, link("WES")).U.keptList().at, 3, "and the next chart is on the same list, one further");
});

test("a row's second link is the same row, and a folded row is not on the screen", () => {
  const t = tab(), p = open(t, "/momentum.html");
  p.draw([[link("A"), 40], [link("A"), 40], [link("B"), 40, "folded"], [link("C"), 40]]);
  p.U.keepPlace({ list: "#list" });
  p.tap(1);
  assert.deepEqual(JSON.parse(t.kept.get("gbs:list")), { links: [link("A"), link("C")], at: 0 });
  p.tap(3);
  assert.equal(JSON.parse(t.kept.get("gbs:list")).at, 1);
});

test("a name on the list twice: the one that was tapped, and after the browser's back the nearer one", () => {
  const t = tab(), p = open(t, "/journal.html");
  p.draw(rows("ACF", "BHP", "ACF", "WES"));
  p.U.keepPlace({ list: "#list" });
  p.tap(2);
  const U = chart(t, link("ACF")).U;
  assert.equal(U.keptList().at, 2);
  U.stepList(U.keptList(), 3);
  assert.equal(chart(t, link("ACF")).U.keptList().at, 2, "back from WES is the ACF beside it, not the first one");
});

test("a chart opened any other way is on no list: typed, searched, an old list, another tab", () => {
  const t = tab();
  assert.equal(chart(t, link("ACF")).U.keptList(), null, "nothing stored");
  const p = open(t, "/journal.html");
  p.draw(rows("ACF", "BHP"));
  p.U.keepPlace({ list: "#list" });
  p.tap(0);
  assert.equal(chart(t, link("ACF", "")).U.keptList(), null, "the same name from a search (no src) is not this list's row");
  assert.equal(chart(t, "chart.html?s=ACF&m=nasdaq&src=journal").U.keptList(), null, "nor the same letters on another market");
  assert.equal(chart(t, link("CSL")).U.keptList(), null, "nor a name that is not on it");
  assert.equal(chart(tab(), link("ACF")).U.keptList(), null, "a second tab has its own list");
  t.kept.set("gbs:list", '{"links":["javascript:alert(1)",7,null],"at":0}');
  assert.equal(chart(t, link("ACF")).U.keptList(), null, "and a damaged record is no list");
});

test("a link that is not on the page's own list clears the last one", () => {
  const t = tab(), p = open(t, "/");
  p.draw(rows("ACF", "BHP"));
  p.U.keepPlace({ list: "#list", links: () => [link("BHP")] });
  p.tap(1);
  assert.equal(JSON.parse(t.kept.get("gbs:list")).at, 0, "the page's own answer is the list");
  p.tap(0);
  assert.ok(!t.kept.has("gbs:list"), "a chip or a search result leaves no list behind");
});

test("storage refused or full: nothing breaks, and an old list is never left to steer a new chart", () => {
  const p = open(tab("refused"), "/journal.html", { from: "/chart?s=ACF&m=asx&src=journal" });
  p.draw(rows("ACF", "BHP"));
  assert.equal(p.U.keepPlace({ list: "#list" }), null);
  p.tap(1); p.leave();
  assert.equal(chart(tab("refused"), link("BHP")).U.keptList(), null);

  const before = tab(), q = open(before, "/journal.html");
  q.draw(rows("ACF", "BHP"));
  q.U.keepPlace({ list: "#list" });
  q.tap(1);
  const full = tab("full", before.kept), r = open(full, "/journal.html");
  r.draw(rows("WES", "BHP"));
  r.U.keepPlace({ list: "#list" });
  r.tap(1);
  assert.equal(chart(full, link("BHP")).U.keptList(), null, "BHP is on both lists; the old one must not answer");
});

// ── the place ───────────────────────────────────────────────────────────────
const NAMES = Array.from({ length: 40 }, (_, i) => "N" + i);
// He scrolls to 1500, taps row 17 (300px down the screen) and goes to its chart.
function left(t, over = {}) {
  const p = open(t, over.url || "/journal.html");
  p.draw(rows(...NAMES));
  p.U.keepPlace({ list: "#list", view: () => ({ q: "x" }) });
  p.y = 1500;
  p.tap(17); p.leave();
  assert.equal(p.top(link("N17")), 300);
  return t;
}
const CHART_PAGE = "/chart?s=N17&m=asx&src=journal";

test("back by the chart's arrow or the browser's own button; never on a reload or a fresh visit", () => {
  const came = (o, url = "/journal.html") => open(left(tab()), url, o).U.keepPlace({ list: "#list", view: () => null });
  assert.deepEqual(came({ from: CHART_PAGE }), { q: "x" }, "the arrow (the live host's name for the chart)");
  assert.deepEqual(came({ from: "/chart.html?s=N17" }), { q: "x" }, "the arrow (a local server's)");
  assert.deepEqual(came({ from: CHART_PAGE }, "/journal"), { q: "x" }, "and the list page under either name");
  assert.deepEqual(came({ type: "back_forward" }), { q: "x" }, "the browser's back button");
  assert.equal(came({}), null, "a typed address");
  assert.equal(came({ from: "/phasemap" }), null, "another page of the site");
  assert.equal(came({ from: CHART_PAGE, type: "reload" }), null, "a reload still names the chart as the last page");
  assert.equal(came({ from: "https://elsewhere.test/chart" }), null, "another site's chart");
  assert.equal(came({ from: CHART_PAGE }, "/alerts.html"), null, "another list's place");
});

test("the deck is / and /index.html alike", () => {
  const t = left(tab(), { url: "/" });
  assert.deepEqual(open(t, "/index.html", { from: CHART_PAGE }).U.keepPlace({ list: "#list" }), { q: "x" });
});

test("fromChart: the chart's own parameters, only when its arrow led here", () => {
  const at = (o) => open(tab(), "/momentum.html", o).U.fromChart();
  assert.equal(at({ from: "/chart?s=NVDA&m=nasdaq&src=momentum" }).get("m"), "nasdaq");
  for (const o of [{}, { from: "/phasemap?m=nasdaq" }, { from: "https://elsewhere.test/chart?m=nasdaq" },
    { from: "/chart?m=nasdaq", type: "reload" }, { from: "/chart?m=nasdaq", type: "back_forward" }]) assert.equal(at(o), null);
});

test("the row he tapped is put back where it was, once it is there, and stays there while the page fills in", () => {
  const p = open(left(tab()), "/journal.html", { from: CHART_PAGE });
  p.U.keepPlace({ list: "#list" });
  p.paint();
  assert.deepEqual(p.moves, [], "an empty page is not scrolled");
  assert.equal(p.history.scrollRestoration, "manual", "the browser's own late guess is held off");
  p.draw(rows(...NAMES)); p.paint();
  assert.equal(p.top(link("N17")), 300, "the first paint with the row in it has it in place");
  p.above += 50; p.paint();
  assert.equal(p.top(link("N17")), 300, "a strip that lands above it later moves nothing he is looking at");
  p.draw([...rows("NEW1", "NEW2"), ...rows(...NAMES)]); p.paint(); p.paint();
  assert.equal(p.top(link("N17")), 300, "nor do two new rows above it");
  p.touch();
  assert.equal(p.history.scrollRestoration, "auto");
  p.above += 50; p.paint();
  assert.equal(p.top(link("N17")), 350, "after his first touch the page is his");
});

test("a scroll of his own ends it too: the scrollbar, or a tap on the phone's status bar", () => {
  const p = open(left(tab()), "/journal.html", { from: CHART_PAGE });
  p.U.keepPlace({ list: "#list" });
  p.draw(rows(...NAMES)); p.paint(); p.paint();
  p.above += 50; p.paint(); p.paint();
  assert.equal(p.top(link("N17")), 300, "the page's own moves do not count as his");
  p.above += 60; p.scroll(p.y + 60);            // the browser kept the screen still by itself
  p.above += 50; p.paint();
  assert.equal(p.top(link("N17")), 300, "nor do the browser's");
  p.scroll(0);
  p.above += 50; p.paint();
  assert.equal(p.y, 0, "he went to the top, and is not pulled back down");
});

test("the row has gone: the same scroll once the page is long enough, else the top", () => {
  const p = open(left(tab()), "/journal.html", { from: CHART_PAGE });
  p.U.keepPlace({ list: "#list" });
  p.draw(rows(...NAMES.slice(0, 12))); p.paint();
  assert.deepEqual(p.moves, [], "a page too short to reach it is left alone, never dragged to its end");
  p.draw(rows(...NAMES.filter((n) => n !== "N17"))); p.paint();
  assert.equal(p.y, 1500);
});

test("one of the last rows: in place at once, though what comes under it is not there yet", () => {
  // the deck's first paint is before the phone's bottom bar has padded the page:
  // the browser would not scroll that far, and the row jumped up a moment later
  const t = tab(), p = open(t, "/journal.html");
  p.draw(rows(...NAMES)); p.below = 200;
  p.U.keepPlace({ list: "#list" });
  p.y = 3456;                                   // the very end of the page
  p.tap(38); p.leave();
  const was = p.top(link("N38"));
  const back = () => { const q = open(t, "/journal.html", { from: "/chart?s=N38&m=asx&src=journal" }); q.U.keepPlace({ list: "#list" }); q.draw(rows(...NAMES)); q.paint(); return q; };
  const q = back();
  assert.equal(q.top(link("N38")), was, "in place on the first paint");
  q.below = 200; q.paint(); q.touch();
  assert.equal(q.top(link("N38")), was);
  assert.equal(q.root.style.minHeight, "", "the page has its own height again");
  const r = back();                             // and if that part never comes
  r.touch();
  assert.equal(r.top(link("N38")), was, "handing the page over moves nothing");
  assert.ok(r.root.style.minHeight);
  r.scroll(3000);
  assert.equal(r.root.style.minHeight, "", "the lent room goes once he has scrolled off it");
  assert.equal(r.y, 3000);
});

test("left by the button of an opened row: the row is on the screen when he is back, though it is shut again", () => {
  // N17 open: its name, then (`gap` px down) a "View chart" button with the same link
  const opened = (gap) => NAMES.flatMap((n) => (n === "N17" ? [[link(n), 100], ["", gap], [link(n), 100]] : [[link(n), 100]]));
  const go = (gap, y, back) => {
    const t = tab(), p = open(t, "/journal.html", { cover: 160 });
    p.draw(opened(gap));
    p.U.keepPlace({ list: "#list" });
    p.y = y;
    p.tap(19); p.leave();
    const was = [p.rows[17].offsetTop - p.y, p.rows[19].offsetTop - p.y];
    const q = open(t, "/journal.html", { from: CHART_PAGE });
    q.U.keepPlace({ list: "#list" });
    q.draw(back(gap)); q.paint(); q.paint();
    return { was, now: q.top(link("N17")) };
  };
  const gone = () => rows(...NAMES);                                        // the deck draws the panel when it is opened
  const shut = (gap) => opened(gap).map((r, i) => (i === 18 || i === 19 ? [...r, "shut"] : r));   // Specs keeps it, unseen
  // the name was on the screen: it is where it was, and the rows above it have not moved
  assert.deepEqual(go(80, 1500, gone), { was: [300, 480], now: 300 });
  assert.deepEqual(go(80, 1500, shut), { was: [300, 480], now: 300 });
  // the name was off the top, or under the header that stays put: it stands where his finger was
  assert.deepEqual(go(600, 2000, gone), { was: [-200, 500], now: 500 });
  assert.deepEqual(go(600, 2000, shut), { was: [-200, 500], now: 500 });
  assert.deepEqual(go(80, 1780, gone), { was: [20, 200], now: 200 });
});

test("a row whose link changed after `src` is still that row (a held stop that trailed)", () => {
  const t = tab(), p = open(t, "/journal.html");
  p.draw(NAMES.map((n) => [link(n) + "&sl=1.20", 100]));
  p.U.keepPlace({ list: "#list" });
  p.y = 1500; p.tap(17); p.leave();
  const q = open(t, "/journal.html", { from: CHART_PAGE });
  q.U.keepPlace({ list: "#list" });
  q.draw([...rows("NEW"), ...NAMES.map((n) => [link(n) + "&sl=1.35", 100])]); q.paint();
  assert.equal(q.top(link("N17") + "&sl=1.35"), 300);
});

test("after a few steps the way back opens on the chart he last looked at, at the height he left", () => {
  const t = left(tab());                                       // he tapped N17, 300px down the screen
  const see = (s) => { const U = chart(t, link(s)).U, k = U.keptList(); U.chartSeen(k.links[k.at], k.links.slice(0, k.at)); return [U, k]; };
  const lands = () => {
    const p = open(t, "/journal.html", { from: CHART_PAGE });
    p.U.keepPlace({ list: "#list" });
    p.draw(rows(...NAMES)); p.paint();
    return NAMES.find((n) => p.top(link(n)) === 300);
  };
  let [U, k] = see("N17");
  assert.equal(lands(), "N17", "no step: the row he tapped");
  U.stepList(k, 18); [U, k] = see("N18"); U.stepList(k, 19); see("N19");
  assert.equal(lands(), "N19");
  see("N18");
  assert.equal(lands(), "N18", "the browser's back button, one chart at a time");
  chart(t, "chart.html?m=asx&s=N30&src=phasemap").U.chartSeen("chart.html?m=asx&s=N30&src=phasemap");
  assert.equal(lands(), "N18", "a chart that goes back to another page says nothing about this list");
});

test("the deck's charts and Ignition's go back to the deck; a name there twice is the one he stepped to", () => {
  for (const q of ["&src=deck", "&src=ignition"]) {
    const t = tab();
    t.kept.set("gbs:place", JSON.stringify({ page: "index", y: 900, row: link("A", q), nth: 0, top: 210, view: { x: 1 } }));
    chart(t, link("B", q)).U.chartSeen(link("B", q), [link("A", q), link("B", q), link("C", q)]);
    assert.deepEqual(JSON.parse(t.kept.get("gbs:place")), { page: "index", y: 900, row: link("B", q), nth: 1, top: 210, view: { x: 1 } });
  }
  const none = tab();
  chart(none, link("B")).U.chartSeen(link("B"));
  assert.ok(!none.kept.has("gbs:place"), "a chart opened from nowhere leaves no place behind");
});

test("rows the browser only guesses the height of are drawn around him before he is put there", () => {
  const p = open(left(tab()), "/", { from: CHART_PAGE });
  const t = left(tab(), { url: "/" });
  const q = open(t, "/", { from: CHART_PAGE, auto: true });
  q.U.keepPlace({ list: "#list" });
  assert.equal(q.U.heldRow(), link("N17"), "the page is told which row it is, to draw that far at once");
  q.draw(rows(...NAMES)); q.paint();
  const drawn = q.rows.filter((r) => r.style.contentVisibility === "visible").map((r) => r.href);
  assert.ok(drawn.includes(link("N9")) && drawn.includes(link("N17")) && drawn.includes(link("N30")));
  assert.equal(p.U.heldRow(), "", "nothing is held on a page that did not ask");
});

test("an address that names a market follows the switch; one that does not is left alone", () => {
  const p = open(tab(), "/?m=asx&x=1");
  p.U.nameMarket("crypto");
  assert.deepEqual(p.replaced, [SITE + "/?m=crypto&x=1"]);
  const q = open(tab(), "/");
  q.U.nameMarket("crypto");
  assert.deepEqual(q.replaced, []);
});

// ── the chart's arrows, as shipped ──────────────────────────────────────────
function arrows(qs, { kept = null, results = [] } = {}) {
  const params = new URLSearchParams(qs), src = params.get("src") || "", mode = params.get("mode") || "vivek";
  const mk = () => ({ hidden: true, textContent: "", title: "", disabled: false, onclick: null });
  const el = { "#ct-nav": mk(), "#ct-prev": mk(), "#ct-next": mk(), "#ct-nav-pos": mk() };
  const on = {}, asked = [], seen = [], loc = { href: "" };
  const wire = new Function("$", "symbol", "market", "mode", "isMomentum", "params", "srcParam", "pmDirWanted", "VivekUtil",
    "location", "document", "fetchJsonOnce", "window",
    constSrc(CHART, "TF_ORDER") + constSrc(CHART, "askedTF") + constSrc(CHART, "SRC_BACK_MAP") + fnSrc(CHART, "scanSource") + fnSrc(CHART, "wireScanNav") + fnSrc(CHART, "seenHere") +
    fnSrc(CHART, "wireSteps") + "return wireScanNav;")(
    (s) => el[s], params.get("s"), params.get("m"), mode, src === "momentum", params, src, params.get("dir"),
    { keptList: () => kept, stepList: (k, i) => k.links[i], chartSeen: (h, above) => { seen.push([h, (above || []).length]); } }, loc,
    { addEventListener: (n, fn) => { on[n] = fn; } },
    (f) => { asked.push(f); return Promise.resolve({ results }); }, { addEventListener: (n, fn) => { on[n] = fn; } });
  return { el, on, asked, seen, loc, ready: wire().then(() => new Promise((r) => setImmediate(r))) };
}

test("on a kept list the arrows, keys and swipe step it, count it, and keep the way back", async () => {
  const links = ["ZIP", "BHP", "ACF"].map((s) => link(s));
  const c = arrows("s=BHP&m=asx&src=journal", { kept: { links, at: 1 }, results: [{ symbol: "BHP" }, { symbol: "AAA" }] });
  await c.ready;
  assert.equal(c.el["#ct-nav"].hidden, false);
  assert.equal(c.el["#ct-nav-pos"].textContent, "2 / 3", "the list he saw, not the scan file");
  assert.deepEqual(c.asked, [], "and no file is read to count it");
  assert.deepEqual(c.seen, [[link("BHP"), 1]], "the list is told which chart he is on");
  c.on.pageshow({ persisted: false }); assert.equal(c.seen.length, 1);
  c.on.pageshow({ persisted: true }); assert.equal(c.seen.length, 2, "and again when the back button brings this one back");
  c.el["#ct-next"].onclick(); assert.equal(c.loc.href, link("ACF"));
  c.el["#ct-prev"].onclick(); assert.equal(c.loc.href, link("ZIP"));
  c.on.keydown({ key: "ArrowRight" }); assert.equal(c.loc.href, link("ACF"));
  const at = (x) => ({ changedTouches: [{ clientX: x, clientY: 0 }], target: {} });
  c.on.touchstart(at(200)); c.on.touchend(at(300)); assert.equal(c.loc.href, link("ZIP"), "a swipe right is the one before");
});

test("the ends of a kept list stop there, and a list of one shows no arrows", async () => {
  const links = ["ZIP", "BHP"].map((s) => link(s));
  const c = arrows("s=BHP&m=asx&src=journal", { kept: { links, at: 1 } });
  await c.ready;
  assert.equal(c.el["#ct-next"].disabled, true);
  c.on.keydown({ key: "ArrowRight" }); assert.equal(c.loc.href, "");
  const one = arrows("s=BHP&m=asx&src=journal", { kept: { links: [link("BHP")], at: 0 } });
  await one.ready;
  assert.equal(one.el["#ct-nav"].hidden, true);
  assert.deepEqual(one.asked, [], "the scan file is not his list either");
});

test("with no list a chart steps the scan file as before, and now keeps its way back", async () => {
  const results = [{ symbol: "AAA" }, { symbol: "BHP" }, { symbol: "CCC" }];
  const plain = arrows("m=asx&s=BHP&mode=vivek", { results });
  await plain.ready;
  assert.deepEqual(plain.asked, ["data/asx_vivek.json"]);
  assert.equal(plain.el["#ct-nav-pos"].textContent, "2 / 3");
  plain.el["#ct-next"].onclick(); assert.equal(plain.loc.href, "chart.html?m=asx&s=CCC&mode=vivek");
  const held = arrows("s=BHP&m=asx&src=journal", { results });
  await held.ready;
  held.el["#ct-next"].onclick(); assert.equal(held.loc.href, "chart.html?m=asx&s=CCC&mode=vivek&src=journal");
  const deck = arrows("m=asx&s=BHP&mode=vivek&src=deck", { results });
  await deck.ready;
  deck.el["#ct-next"].onclick();
  assert.equal(deck.loc.href, "chart.html?m=asx&s=CCC&mode=vivek", "no list: the deck's mark is not passed on");
});

test("a chart asked to open on weeks steps to the next one on weeks, and says so after src", async () => {
  // a weekly Best buys row opened in a new tab: no kept list there (review, 29 Dec 2026)
  const results = [{ symbol: "AAA" }, { symbol: "BHP" }, { symbol: "CCC" }];
  const next = async (qs) => { const c = arrows(qs, { results }); await c.ready; c.el["#ct-next"].onclick(); return c.loc.href; };
  assert.equal(await next("s=BHP&m=asx&src=bestbuys&tf=1W"), "chart.html?m=asx&s=CCC&mode=vivek&src=bestbuys&tf=1W");
  assert.equal(await next("s=BHP&m=asx&src=bestbuys"), "chart.html?m=asx&s=CCC&mode=vivek&src=bestbuys", "a daily row's link says no timeframe");
  assert.equal(await next("s=BHP&m=asx&src=bestbuys&tf=junk"), "chart.html?m=asx&s=CCC&mode=vivek&src=bestbuys", "nor does one nobody has");
});

test("PhaseMap's arrows still walk its filters from the address", async () => {
  const flt = "setups~all~bullish~0~fresh";
  const rec = (ticker, direction, state, d) => ({ ticker, direction, state, tier: "A", metrics: { displacement_date: d } });
  const c = arrows(`m=asx&s=BHP&dir=bullish&src=phasemap&flt=${encodeURIComponent(flt)}`, { results: [
    rec("BHP", "bullish", "RUNNING", "2026-12-18"), rec("CBA", "bearish", "RUNNING", "2026-12-18"),
    rec("WES", "bullish", "DEAD", "2026-12-18"), rec("ZIP", "bullish", "DISPLACED", "2026-12-21")] });
  await c.ready;
  assert.equal(c.el["#ct-nav-pos"].textContent, "2 / 2");
  assert.deepEqual(c.seen, [[`chart.html?m=asx&s=BHP&dir=bullish&src=phasemap&flt=${encodeURIComponent(flt)}`, 0]]);
  c.el["#ct-prev"].onclick();
  assert.equal(c.loc.href, `chart.html?m=asx&s=ZIP&dir=bullish&src=phasemap&flt=${encodeURIComponent(flt)}`);
});

// ── a phone's markers ───────────────────────────────────────────────────────
test("a narrow chart draws its markers without the words the right edge cut off", () => {
  const bare = new Function(constSrc(CHART, "NARROW_CHART_PX") + constSrc(CHART, "bareMarks") + "return bareMarks;")();
  const marks = [{ time: 1, shape: "circle", color: "gold", text: "200 SMA" }, { time: 2, shape: "arrowUp", text: "retest" }];
  assert.deepEqual(bare({ clientWidth: 390 }, marks), [{ time: 1, shape: "circle", color: "gold", text: "" }, { time: 2, shape: "arrowUp", text: "" }]);
  assert.equal(marks[1].text, "retest", "the shared list keeps its words: a wide chart reads the same one");
  assert.equal(bare({ clientWidth: 1100 }, marks), marks);
  assert.equal(bare({ clientWidth: 0 }, marks), marks, "a chart with no width yet is not called narrow");
  // every place that draws them (Momentum's own shorten theirs already)
  assert.match(fnSrc(CHART, "applyVivekLevels"), /candle\.setMarkers\(bareMarks\(el, ms\)\)/);
  assert.match(fnSrc(CHART, "applyPmZones"), /\.concat\(bareMarks\(el, ev\)\)/);
  assert.match(fnSrc(CHART, "rApply"), /candle\.setMarkers\(bareMarks\(el, /);
});

// ── the pages ───────────────────────────────────────────────────────────────
test("Momentum opens on the address's market, then the chart's, then the one last picked", () => {
  const mk = (search, chartM, saved, broken) => new Function("MARKETS", "VivekUtil", "location", "localStorage",
    fnSrc(MOM, "marketFromUrl") + "return marketFromUrl;")(["asx", "nasdaq", "crypto"],
    { fromChart: () => (chartM ? new URLSearchParams({ m: chartM }) : null) }, { search },
    { getItem: (k) => { if (broken) throw new Error("refused"); assert.equal(k, "mo-market"); return saved; } });
  assert.equal(mk("", null, null)(), "asx", "a first visit");
  assert.equal(mk("", null, "nasdaq")(), "nasdaq", "the market he picked last time");
  assert.equal(mk("", "crypto", "nasdaq")(), "crypto", "the chart's own market wins over it");
  assert.equal(mk("", null, "asx")("nasdaq"), "nasdaq", "the browser's back: the market he left, whatever another tab picked");
  assert.equal(mk("?m=asx", "crypto", "nasdaq")("nasdaq"), "asx", "an address with ?m= beats them all");
  assert.equal(mk("?m=nyse", null, "lse")(), "asx", "unknown names are nobody's market");
  assert.equal(mk("", "nasdaq", null, "refused")(), "nasdaq", "storage refused: the chart still knows");
  const init = fnSrc(MOM, "init");
  assert.equal((init.match(/saveMarket\(state\.market\);/g) || []).length, 2, "saved on opening and on every tap");
  assert.match(MOM, /localStorage\.setItem\("mo-market", m\)/);
});

// The deck's boot block, as shipped: from its keepPlace call to the end of the block.
const BOOT = (() => {
  const a = APP.indexOf("    const panel = () => document.getElementById(\"ignition-panel\");");
  const z = APP.indexOf("\n  }\n", a);
  assert.ok(a > 0 && z > a, "the deck's way-back block is gone");
  return APP.slice(a, z);
})();
function deckBoot({ back = null, from = null, market = "asx" } = {}) {
  const state = { market, tab: "aplus", mode: "vivek", _rows: [{ symbol: "ZIP" }, { symbol: "BHP" }] };
  const log = { toggled: [], applied: null, opts: null };
  new Function("state", "VivekUtil", "window", "document", "consumeViewApply", "captureView", "isTab", "isMarket", "deckHref", BOOT)(
    state, { keepPlace: (o) => { log.opts = o; return back; }, fromChart: () => (from ? new URLSearchParams(from) : null) },
    { Ignition: { toggle: (m, px) => log.toggled.push([m, px]) } }, { getElementById: () => ({ hidden: true }) },
    (v) => { log.applied = v; }, () => ({ market: state.market }), (t) => ["aplus", "a", "watch"].includes(t),
    (m) => ["asx", "nasdaq", "crypto"].includes(m), (s) => `chart.html?m=${state.market}&s=${s}&mode=vivek&src=deck`);
  return { state, log };
}

test("the deck comes back on the market, tab and list it was left with", () => {
  const { state, log } = deckBoot({ back: { market: "nasdaq", tab: "a", picked: true, funds: false, all: true, ign: 0 }, market: "asx" });
  assert.equal(state.market, "nasdaq");
  assert.equal(log.applied.tab, "a", "through the same code a saved view uses");
  assert.deepEqual([state.tabExplicit, state.dimFunds, state._showAll], [true, false, true]);
  assert.deepEqual(log.toggled, [], "a shut Ignition panel stays shut");
  const plain = deckBoot({});
  assert.equal(plain.log.applied, null, "a fresh visit is given nothing back");
  // the list a chart steps is the deck's whole list, in its order; Ignition's rows are the panel's
  const row = (inPanel) => ({ closest: () => (inPanel ? {} : null) });
  assert.deepEqual(plain.log.opts.links(row(false)), ["ZIP", "BHP"].map((s) => `chart.html?m=asx&s=${s}&mode=vivek&src=deck`));
  assert.equal(plain.log.opts.links(row(true)), undefined);
});

test("← Ignition opens the panel for the chart's market, once", () => {
  assert.deepEqual(deckBoot({ from: "s=TAO&m=crypto&src=ignition" }).log.toggled, [["crypto", null]], "with nothing stored too");
  assert.deepEqual(deckBoot({ back: { market: "crypto", tab: "a", ign: 412 }, from: "s=TAO&m=crypto&src=ignition" }).log.toggled,
    [["crypto", 412]], "at the height it had");
  assert.deepEqual(deckBoot({ back: { market: "asx", tab: "a", ign: 300 } }).log.toggled, [["asx", 300]], "the browser's back button too");
  assert.deepEqual(deckBoot({ from: "s=BHP&m=asx&src=deck" }).log.toggled, [], "a deck chart does not");
  assert.deepEqual(deckBoot({}).log.toggled, [], "nor a reload, nor a later visit");
});

test("the deck's own links say so, so only they step its list", () => {
  const href = new Function("state", constSrc(APP, "deckHref") + "return deckHref;")({ market: "asx", mode: "vivek" });
  assert.equal(href("A&B"), "chart.html?m=asx&s=A%26B&mode=vivek&src=deck");
  assert.ok(!/gbs:scroll/.test(APP), "one way of keeping the place, not two");
  assert.match(APP, /VivekUtil\.nameMarket\(state\.market\);/, "a market tap follows into the address");
});

test("Specs' rows do not slide in when he is put back on one", () => {
  const src = read("specs.js");
  const row = (held) => new Function("state", "GRADE_VAR", "PM", "alignedOf", "fp", "VivekUtil", "$", fnSrc(src, "rowHTML") + "return rowHTML;")(
    { market: "asx", grade: "all", sort: "score", data: {} }, {},
    new Proxy({ esc: String }, { get: (o, k) => o[k] || (() => "") }), () => null, String, { heldRow: () => held }, () => null)(
    { symbol: "AEU", name: "Atomic", grade: "A", price: 0.2, targets: [], chips: [], reasons: [] }, 3);
  assert.match(row("chart.html?m=asx&s=AEU&mode=spec&src=specs"), /^<div class="row-wrap sp-row"[^>]*;animation:none">/);
  assert.ok(!/animation/.test(row("")), "a fresh visit keeps it");
});

test("the deck's status pill has its place before the first rows, and is seen only with an answer", async () => {
  const mk = (answer) => {
    const kids = [], sub = { appendChild: (n) => kids.push(n) };
    const doc = { querySelector: (s) => (s === ".deck-sub" ? sub : null), getElementById: (id) => kids.find((k) => k.id === id) || null,
      createElement: () => ({ style: {}, setAttribute() {}, addEventListener() {} }) };
    const f = new Function("document", "fetchT", "MEASURE", "toggleSysPopover", "vbReady", "window",
      fnSrc(APP, "sysPill") + fnSrc(APP, "renderSystemStatus") + "return { sysPill, renderSystemStatus };")(
      doc, async () => { if (!answer) throw new Error("offline"); return { ok: true, status: 200, json: async () => answer }; }, false, () => {}, null, {});
    return { kids, ...f };
  };
  const up = mk({ ok: true, age_h: 0.5, max_h: 4 });
  up.sysPill();
  assert.equal(up.kids[0].style.visibility, "hidden");
  assert.equal(up.kids[0].textContent, "● Systems go", "the width it will have");
  await up.renderSystemStatus();
  assert.equal(up.kids.length, 1, "one pill");
  assert.equal(up.kids[0].style.visibility, "");
  assert.equal(up.kids[0].className, "sys-pill ok");
  const down = mk(null);
  down.sysPill();
  await down.renderSystemStatus();
  assert.equal(down.kids[0].hidden, true, "no answer: no pill, as before");
  const boot = APP.indexOf("if (!MEASURE) sysPill();");
  assert.ok(boot > 0 && boot < APP.indexOf("\n  load().then(() => {"), "made before the first rows are");
});

test("every list page keeps its place, and loads the helper before it asks", () => {
  for (const [page, js, list] of [["index", "app", "#results, #ignition-panel"], ["journal", "journal", "#bot-open, #bot-closed"],
    ["phasemap", "phasemap", "#pm-list"], ["specs", "specs", "#sp-list"], ["alerts", "alerts", "#al-list"], ["momentum", "momentum", "#mo-list"],
    ["best-buys", "best-buys", "#bb-list"]]) {
    const src = read(js + ".js"), html = fs.readFileSync(path.join(JS, "..", page + ".html"), "utf8");
    assert.equal((src.match(/VivekUtil\.keepPlace\(/g) || []).length, 1, `${js}.js asks once`);
    assert.ok(new RegExp(`list: "${list}"`).test(src), `${js}.js: ${list}`);
    for (const id of list.split(", ")) assert.ok(html.includes(`id="${id.slice(1)}"`), `${page}.html has ${id}`);
    const u = html.search(/<script src="js\/util\.js/), p = html.search(new RegExp(`js/${js}\\.js`));
    assert.ok(u > 0 && u < p, `${page}.html loads util.js first`);
  }
  assert.match(fs.readFileSync(path.join(JS, "..", "chart.html"), "utf8"), /<script src="js\/util\.js/);
});

(async () => {
  let bad = 0;
  for (const [name, fn] of tests) {
    try { await fn(); console.log(`  ok  ${name}`); }
    catch (e) { bad++; console.log(`  FAIL  ${name}\n    ${(e.stack || String(e)).split("\n").slice(0, 6).join("\n    ")}`); }
  }
  console.log(`keep_place.test.js: ${tests.length - bad}/${tests.length} passed`);
  process.exit(bad ? 1 : 0);
})();
