/* A page load while a deploy is landing (25 Dec 2026): the rules behind
 * test/e2e/changeover.e2e.js, which plays the whole thing in a real browser.
 *
 * For about half a minute after a deploy Cloudflare answers each request from the
 * old site or the new one, and it ignores the ?v= when it looks a file up. A new
 * page could so be handed an old script and keep it for a year (_headers). Three
 * things stop that, and each is held here:
 *   1. every ?v= file opens with the address its pages use for it, so a wrong one
 *      can be told from the right one;
 *   2. telemetry.js reads that line back after the load, asks again for a wrong
 *      file and loads the page again: three times at most, never under somebody
 *      using it;
 *   3. sw.js passes a wrong file on but never keeps it.
 *
 * The shipped telemetry.js and sw.js are run whole, against stand-ins for the
 * browser.
 */
"use strict";
const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");

const PUB = path.join(__dirname, "..", "public");
const read = (rel) => fs.readFileSync(path.join(PUB, rel), "utf8");
const TELE = read("js/telemetry.js");
const SW = read("sw.js");

let passed = 0, failed = 0;
const Q = [];
const test = (n, f) => Q.push([n, f]);

// ---------------------------------------------------------------------------
// 1. every ?v= file says which one it is
// ---------------------------------------------------------------------------
const PAGES = fs.readdirSync(PUB).filter((f) => f.endsWith(".html"));
const refsOf = (html) => [...html.matchAll(/(?:src|href)="((?:js|css)\/[\w.-]+\?v=\d+)"/g)].map((m) => m[1]);

test("every ?v= file opens with the address its pages use for it", () => {
  const refs = new Set(PAGES.flatMap((f) => refsOf(read(f))));
  assert.ok(refs.size >= 30, `only ${refs.size} ?v= files found across public/*.html: the pattern has stopped matching`);
  const wrong = [];
  for (const ref of refs) {
    const first = read(ref.split("?")[0]).split("\n", 1)[0];
    if (first !== `/* ${ref} */`) wrong.push(`public/${ref.split("?")[0]}: the first line must read  /* ${ref} */  (it reads  ${first.slice(0, 60)})`);
  }
  assert.deepEqual(wrong, [], "a file that does not say which version it is gets taken for the wrong one:\n" + wrong.join("\n") + "\n");
});

test("every page with a ?v= file loads telemetry.js before any other", () => {
  let seen = 0;
  for (const f of PAGES) {
    const refs = refsOf(read(f));
    if (!refs.length) continue;
    seen++;
    assert.match(refs[0], /^js\/telemetry\.js\?v=\d+$/, `${f}: nothing on it would notice a wrong file`);
  }
  assert.ok(seen >= 13, `only ${seen} pages`);
});

// ---------------------------------------------------------------------------
// 2. telemetry.js
// ---------------------------------------------------------------------------
const SITE = "https://x.test/";
/* One page load, on a clock of its own. `held` is what this browser was given for
 * each address, `site` what the site answers when it is asked past every cache: a
 * version, a list of versions (one per ask), "none" (a file that does not say), or
 * "down". `neverCame`: files whose tag failed. `store`: the tab's sessionStorage. */
async function load({ held = {}, site = {}, neverCame = [], store = new Map(), at = 0, touch, touchAfter }) {
  const on = {}, asks = [], waits = [], timers = [], reloads = [], prompts = [], taps = [];
  let now = at;
  class Clock extends Date { static now() { return now; } }
  const body = (v) => (v === "none" ? "(function () { /* as it was */ })();" : `/* js/x.js?v=${v} */\nrest`);
  const fetch = (url, o) => {
    if (url === "version.json") return new Promise(() => {});
    const ref = url.replace(SITE, "");
    asks.push(`${o.cache} ${ref}`);
    // a browser refuses the one without the other
    if (o.cache === "only-if-cached" && o.mode !== "same-origin") return Promise.reject(new TypeError("only-if-cached needs same-origin"));
    const from = o.cache === "reload" ? site[ref] : held[ref];
    const v = Array.isArray(from) ? (from.length > 1 ? from.shift() : from[0]) : from;
    if (v === "down" || v === undefined) return Promise.reject(new TypeError("Failed to fetch"));
    return Promise.resolve(new Response(body(v), { status: v === 503 ? 503 : 200 }));
  };
  const window = { addEventListener: (ev, f) => { (on[ev] = on[ev] || []).push(f); } };
  const fire = (ev, e) => (on[ev] || []).forEach((f) => f(e || {}));
  const document = { addEventListener() {}, getElementById: () => null, body: { appendChild: () => prompts.push(now) },
    createElement: () => ({ style: {}, setAttribute() {}, addEventListener: (ev, f) => taps.push(f) }) };
  const no = () => { throw new Error("blocked"); };
  const sessionStorage = store === "blocked" ? { getItem: no, setItem: no }
    : store === "full" ? { getItem: () => null, setItem: no }
    : { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, v) };
  // The browser's own list of what it loaded (a preload and its use are two lines).
  // The document has no tags to read instead: chart.js can clear them (its fail()).
  const names = Object.keys(held);
  const entries = [...names, "data/asx_vivek.json?v=9", "fonts/inter-600.woff2", ...names].map((n) => ({ name: SITE + n }))
    .concat({ name: "https://elsewhere.test/js/theirs.js?v=1" });
  const later = (f, ms) => { if (ms !== 15000) { waits.push(ms); timers.push([now + ms, f]); } };   // 15000: section 2's own
  new Function("window", "document", "navigator", "performance", "fetch", "sessionStorage", "location", "setTimeout", "console", "Date", TELE)(
    window, document, {}, { getEntriesByType: (t) => (t === "resource" ? entries : []) }, fetch, sessionStorage,
    { origin: SITE.slice(0, -1), reload: (forced) => reloads.push(forced) }, later, { error() {} }, Clock);
  for (const n of neverCame) fire("error", { target: { [n.endsWith(".css") ? "href" : "src"]: SITE + n } });
  fire("error", { target: { src: SITE + "icons/icon-192.png" } });
  if (touch && touchAfter === undefined) fire(touch);
  if (touch && touchAfter !== undefined) timers.push([now + touchAfter, () => fire(touch)]);
  fire("load");
  const settle = async () => { for (let i = 0; i < 60; i++) await new Promise((r) => setImmediate(r)); };
  await settle();
  for (let n = 0; timers.length && !reloads.length; n++) {
    assert.ok(n < 20, "it never stops");
    timers.sort((x, y) => x[0] - y[0]);
    const [when, f] = timers.shift();
    now = when; f(); await settle();
  }
  return { asks, waits, reloads, prompts, taps, store, now, asked: asks.filter((x) => x.startsWith("reload")).length };
}
const A = "js/journal.js?v=123", B = "css/journal.css?v=61";

test("a healthy page: one look at each copy it holds, the site never asked, no reload, no prompt", async () => {
  const r = await load({ held: { [A]: 123, [B]: 61 } });
  assert.deepEqual(r.asks.sort(), [`only-if-cached ${B}`, `only-if-cached ${A}`].sort());
  assert.deepEqual([r.reloads, r.prompts, r.waits], [[], [], []]);
});

test("a new page handed an old file: asked for again past every cache until it comes, then the page loads again", async () => {
  const r = await load({ held: { [A]: 122, [B]: 61 }, site: { [A]: [122, 122, 123] } });
  assert.deepEqual(r.asks.filter((x) => x.startsWith("reload")), [`reload ${A}`, `reload ${A}`, `reload ${A}`]);
  assert.deepEqual([r.reloads, r.prompts, r.now], [[false], [], 3000]);
});

test("two wrong files: the one that has come is not asked for again, and the page waits for both", async () => {
  const other = "js/fx.js?v=3";
  const r = await load({ held: { [A]: 122, [other]: 2 }, site: { [A]: [122, 123], [other]: 3 } });
  assert.deepEqual(r.asks.filter((x) => x.startsWith("reload")), [`reload ${A}`, `reload ${other}`, `reload ${A}`]);
  assert.deepEqual([r.reloads, r.now], [[false], 1000]);
});

test("a wrong stylesheet: the forced reload, or Firefox paints the old one again from memory", async () => {
  assert.deepEqual((await load({ held: { [A]: 122, [B]: 60 }, site: { [A]: 123, [B]: 61 } })).reloads, [true]);
});

test("a file that does not say which one it is counts as the wrong one", async () => {
  assert.equal((await load({ held: { [A]: "none" }, site: { [A]: 123 } })).reloads.length, 1);
});

test("a file that never came (a new one, which the old site does not have) counts too", async () => {
  for (const name of [A, B]) {
    const r = await load({ neverCame: [name], site: { [name]: ["down", 503, +name.split("=")[1]] } });
    assert.deepEqual([r.asked, r.reloads.length, r.now], [3, 1, 3000], name);
  }
});

test("an old page handed a new file: the page is the old half, so it loads again at once", async () => {
  const r = await load({ held: { [A]: 124 }, site: { [A]: 124 } });
  assert.deepEqual([r.reloads, r.prompts, r.now], [[false], [], 0]);
});

test("once was not enough: the prompt at once, two more tries 5 and 30 seconds after the first, and never a fourth", async () => {
  const wrong = { held: { [A]: 122 }, site: { [A]: 123 } };
  const first = await load(wrong);
  assert.deepEqual([first.reloads.length, first.prompts, first.now], [1, [], 0]);
  const second = await load({ ...wrong, store: first.store, at: 2000 });
  assert.deepEqual([second.reloads.length, second.prompts, second.now], [1, [2000], 5000]);
  const third = await load({ ...wrong, store: first.store, at: 7000 });
  assert.deepEqual([third.reloads.length, third.prompts, third.now], [1, [7000], 30000]);
  const fourth = await load({ ...wrong, store: first.store, at: 32000 });
  assert.deepEqual([fourth.reloads.length, fourth.prompts], [0, [32000]]);
  fourth.taps.forEach((f) => f());
  assert.deepEqual(fourth.reloads, [true], "the prompt's tap is the forced reload: it gets everything again");
  const nextDeploy = await load({ ...wrong, store: first.store, at: 330001 });
  assert.deepEqual([nextDeploy.reloads.length, nextDeploy.prompts], [1, []], "a tab that stays open for days is not left out");
});

test("no way to count the reloads: the prompt, never a reload", async () => {
  for (const store of ["blocked", "full"]) {
    const r = await load({ held: { [A]: 122 }, site: { [A]: 123 }, store });
    assert.deepEqual([store, r.reloads, r.prompts.length], [store, [], 1]);
  }
});

test("a page somebody is using is never reloaded under them", async () => {
  for (const touch of ["pointerdown", "keydown", "wheel", "click"]) {
    const r = await load({ held: { [A]: 122 }, site: { [A]: 123 }, touch });
    assert.deepEqual([touch, r.reloads, r.prompts.length], [touch, [], 1]);
  }
  const waiting = await load({ held: { [A]: 122 }, site: { [A]: 123 }, store: new Map([["gbs:reloads", "[0]"]]), at: 1000, touch: "keydown", touchAfter: 2000 });
  assert.deepEqual(waiting.reloads, [], "nor when they start while it waits for the next");
});

test("a site that never has the file: seven asks over about a minute, then the page is left alone", async () => {
  for (const site of [122, "down", 503]) {
    const r = await load({ held: { [A]: 122 }, site: { [A]: site } });
    assert.deepEqual([site, r.asked, r.waits, r.reloads, r.prompts], [site, 7, [1000, 2000, 4000, 8000, 16000, 32000], [], []]);
    // measured on a real deploy (25 Dec 2026): old and new answers mixed for 30 seconds
    assert.ok(r.now > 2 * 30000);
  }
});

test("a copy that cannot be read, or is not held, is not a wrong one", async () => {
  for (const held of ["down", 503]) {
    const r = await load({ held: { [A]: held } });
    assert.deepEqual([held, r.asked, r.reloads, r.prompts], [held, 0, [], []]);
  }
});

// ---------------------------------------------------------------------------
// 3. sw.js
// ---------------------------------------------------------------------------
/* `answers(url, mode)` = the body the network (or the browser's own cache under
 * the worker) gives; null = the connection failed. */
function worker(answers) {
  const store = new Map(), asks = [], on = {};
  const key = (k) => new URL(typeof k === "string" ? k : k.url, SITE).href;
  const cache = { put: async (k, res) => { store.set(key(k), await res.text()); }, keys: async () => [...store.keys()].map((url) => ({ url })),
    delete: async (k) => store.delete(key(k)), match: async (k) => (store.has(key(k)) ? new Response(store.get(key(k))) : undefined) };
  const caches = { open: async () => cache, match: cache.match, keys: async () => [] };
  const fetch = async (r, o) => {
    const url = key(r), mode = (o && o.cache) || r.cache || "default";
    asks.push(`${mode} ${url.replace(SITE, "")}`);
    const text = answers(url.replace(SITE, ""), mode);
    if (text === null) throw new TypeError("Failed to fetch");
    return typeof text === "string" ? new Response(text) : text;
  };
  const self = { location: { origin: "https://x.test" }, addEventListener: (ev, f) => { on[ev] = f; }, skipWaiting() {}, clients: { claim() {} } };
  const api = new Function("self", "caches", "fetch", SW + "\nreturn { cacheFirst };")(self, caches, fetch);
  const ask = async (ref, more) => (await api.cacheFirst({ url: SITE + ref, method: "GET", cache: "default", destination: "script", ...more })).text();
  const install = () => new Promise((r) => on.install({ waitUntil: (p) => p.then(r) }));
  return { ask, install, asks, store, kept: () => [...store.keys()].map((k) => k.replace(SITE, "")) };
}
const RIGHT = `/* ${A} */\nnew`, WRONG = "/* js/journal.js?v=122 */\nold";

test("the worker keeps the right file, and answers from it", async () => {
  const w = worker(() => RIGHT);
  assert.equal(await w.ask(A), RIGHT);
  assert.equal(await w.ask(A), RIGHT);
  assert.deepEqual([w.kept(), w.asks], [[A], [`default ${A}`]]);
});

test("a wrong file is passed on and never kept: next time it asks again", async () => {
  for (const body of [WRONG, "(function () { /* does not say */ })();"]) {
    const w = worker(() => body);
    assert.equal(await w.ask(A), body);
    assert.deepEqual(w.kept(), []);
  }
});

test("a page's own load gets one try past the browser's copy; telemetry.js's look does not", async () => {
  const pinned = (_, mode) => (mode === "reload" ? RIGHT : WRONG);
  const page = worker(pinned);
  assert.equal(await page.ask(A), RIGHT, "the page never sees the old file");
  assert.deepEqual([page.kept(), page.asks], [[A], [`default ${A}`, `reload ${A}`]]);
  const look = worker(pinned);
  assert.equal(await look.ask(A, { cache: "only-if-cached", mode: "same-origin", destination: "" }), WRONG, "it asks what this page was given");
  assert.deepEqual([look.kept(), look.asks], [[], [`only-if-cached ${A}`]]);
  const offline = worker((_, mode) => (mode === "reload" ? null : WRONG));
  assert.equal(await offline.ask(A), WRONG, "a second try that fails must not cost the first answer");
});

test("\"reload\" is asked past the worker's own copy too, and the answer replaces it", async () => {
  const w = worker(() => RIGHT);
  w.store.set(SITE + A, WRONG);
  assert.equal(await w.ask(A), WRONG);
  assert.equal(await w.ask(A, { cache: "reload", destination: "" }), RIGHT);
  assert.equal(await w.ask(A), RIGHT);
});

test("the shell stored at install holds no wrong file", async () => {
  const html = `<link rel="stylesheet" href="${B}"><script src="${A}"></script>`;
  const w = worker((ref) => (ref === "index.html" ? html : ref === A ? WRONG : ref === B ? `/* ${B} */` : "offline"));
  await w.install();
  assert.deepEqual(w.kept().sort(), [B, "index.html", "offline.html"].sort());
});

test("fonts, icons and vendor files are kept as before: their names carry the version", async () => {
  const w = worker(() => "bytes");
  for (const f of ["fonts/inter-600.woff2", "icons/icon-192.png", "vendor/lightweight-charts-4.1.3.js"]) await w.ask(f);
  assert.equal(w.kept().length, 3);
});

// A promise that never settles would let node exit 0 with the queue half run.
let finished = false;
process.on("exit", () => { if (!finished) { console.error("FAIL  the changeover tests did not finish"); process.exitCode = 1; } });
(async () => {
  for (const [n, f] of Q) {
    try { await f(); passed++; console.log("PASS  " + n); }
    catch (e) { failed++; console.error("FAIL  " + n + "\n      " + ((e && e.stack) || e)); }
  }
  finished = true;
  if (failed) { console.error(`\n${failed} of ${passed + failed} changeover tests FAILED`); process.exit(1); }
  console.log(`\nALL ${passed} changeover tests passed`);
})();
