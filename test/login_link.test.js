#!/usr/bin/env node
/* The login in front of SCAN and the emergency close (2026-12-22).
 *
 * The owner can put Cloudflare's login (Access) on /api/scan and /api/close
 * (OPERATIONS.md, "Owner steps", step 2). A POST without the login is then
 * answered by the login page: a redirect to another host, or a 401. The page's
 * fetch used to follow that redirect, the browser blocked it, and SCAN said
 * "Couldn't reach the scan service": wrong, and a dead end in the installed
 * app, which has no address bar to log in with.
 *
 *   1. js/util.js tells the login's answer from every answer of our own.
 *   2. The three callers (SCAN, close all, the stalled strip) say it in words,
 *      give a link, and send nothing again by themselves. Every other answer
 *      reads word for word as it did.
 *   3. Opening the address (where the login leaves him) gives one constant
 *      page with the way back. It reads nothing and starts nothing.
 *
 * The pages' real handlers are sliced out of the shipped files and run; the
 * endpoints run whole, as the modules they are.
 *
 * Run with: node test/login_link.test.js
 */
"use strict";
const assert = require("assert").strict;
const fs = require("fs");
const os = require("os");
const path = require("path");
const { pathToFileURL } = require("url");
const U = require("./_vivek_util.js").loadUtil();

const ROOT = path.join(__dirname, "..");
const PUB = path.join(ROOT, "public");
const API = path.join(ROOT, "functions", "api");
const js = (f) => fs.readFileSync(path.join(PUB, "js", f), "utf8");
const APP = js("app.js"), JOURNAL = js("journal.js"), STALLED = js("stalled.js");

const QUEUE = [];
const suite = (name) => QUEUE.push({ suite: name });
const test = (name, fn) => QUEUE.push({ name, fn });
const settle = async () => { for (let i = 0; i < 10; i++) await new Promise((r) => setImmediate(r)); };
function between(src, a, b, what) {
  const i = src.indexOf(a), j = i < 0 ? -1 : src.indexOf(b, i);
  assert.ok(i >= 0 && j > i, `${what}: no block from "${a}" to "${b}" (renamed?)`);
  return src.slice(i, j);
}

// ── answers ─────────────────────────────────────────────────────────────────
const J = (status, body) => () => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const H = (status) => () => new Response("<h1>a page</h1>", { status, headers: { "Content-Type": "text/html" } });
const fails = (e) => () => { throw e; };
const named = (name) => Object.assign(new Error(name), { name });
// What a browser hands back for a redirect it was told not to follow: no
// status, no body. (Node's own fetch differs here, so it is written out.)
const opaque = () => ({ type: "opaqueredirect", status: 0, ok: false, json: () => Promise.reject(new SyntaxError("Unexpected end of JSON input")) });
const LOGIN = { "a redirect to the login": opaque, "a 401 page": H(401), "an empty 401": () => new Response("", { status: 401 }),
                "a 401 in somebody else's JSON": J(401, { error: "unauthorized" }), "a 401 whose JSON is null": J(401, null) };

// ── the page's own handlers, run against one answer ─────────────────────────
function el() {
  const cls = new Set();
  return {
    html: "", dataset: {}, disabled: false, hidden: false, title: "", cls,
    get textContent() { return this.html.replace(/<[^>]*>/g, ""); },
    set textContent(v) { this.html = String(v).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); },
    get innerHTML() { return this.html; },
    set innerHTML(v) { this.html = v; },
    set className(v) { cls.clear(); String(v).split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    insertAdjacentHTML(where, h) { this.html = where === "afterbegin" ? h + this.html : this.html + h; },
    classList: {
      add: (...c) => c.forEach((x) => cls.add(x)), remove: (...c) => c.forEach((x) => cls.delete(x)),
      contains: (c) => cls.has(c), toggle: (c, on) => { if (on) cls.add(c); else cls.delete(c); },
    },
  };
}
const poster = (answers, posts) => (url, init) => {
  posts.push({ url, init });
  const next = Array.isArray(answers) ? answers[Math.min(posts.length, answers.length) - 1] : answers;
  try { return Promise.resolve(next()); } catch (e) { return Promise.reject(e); }
};

/* The deck's SCAN: the click handler and its toast. */
async function scan(answers, util = U) {
  const src = between(APP, '$("#reload-btn").addEventListener("click"', "\n    // (Audit D1", "app.js SCAN");
  const posts = [], calls = [], timers = [], btn = el(), toast = el();
  let onPage = false;
  btn.addEventListener = (_, fn) => { btn.click = fn; };
  const document = { getElementById: () => (onPage ? toast : null), createElement: () => toast, body: { appendChild: () => { onPage = true; } } };
  const post = poster(answers, posts);
  new Function("$", "state", "document", "VivekUtil", "fetchT", "setTimeout", "clearTimeout", "setMarketButtonsBusy", "load", "pollForFreshScan", "_offline", src)(
    () => btn, { market: "asx", mode: "vivek", cache: {}, cacheAt: {} }, document, util, (u, o) => post(u, util.timedInit(o, 15000)),
    (fn, ms) => { timers.push({ fn, ms }); return timers.length; }, () => {}, () => {}, async () => {}, () => calls.push("poll"), false);
  const press = async () => {
    timers.length = 0; await btn.click(); await settle();
    timers.filter((t) => t.ms === 800).forEach((t) => t.fn());
    return { html: toast.html, cls: [...toast.cls].sort().join(" "), stays: timers.map((t) => t.ms).filter((ms) => ![12000, 800].includes(ms)).pop() };
  };
  return { posts, calls, press, btn, toast, timers };
}

/* The journal's close all: the button, the paint and the send. */
async function closeAll(answers, util = U) {
  const src = between(JOURNAL, "const FETCH_TIMEOUT_MS =", "\n  // The same cap on a promise", "journal.js helpers") +
    between(JOURNAL, "const isTimeoutErr = (e) =>", ";\n", "journal.js isTimeoutErr") + ";\n" +
    between(JOURNAL, "function paintOpen(side) {", "\n  // ROOM + TIME STOP", "journal.js paintOpen") +
    between(JOURNAL, "const CLOSE_ALL_MAX =", "\n  // ── wire-up", "journal.js CLOSE ALL") +
    "\n;return { closeAllBot, paintOpen, busy: () => closeAllBusy };";
  const posts = [], alerts = [], timers = [], host = el(), box = { value: "open sesame", focus() {} };
  const open = [{ symbol: "FPH", market: "asx", direction: "long", last_mark: 33.5 }, { symbol: "BTC", market: "crypto", direction: "long", last_mark: 9 }];
  const page = new Function("$", "state", "VivekUtil", "fetch", "alert", "confirm", "setTimeout", "botTried", "openRows", "openSortControl", "loadBot", "renderAll", src)(
    (sel) => ({ "#bot-close-all": host, "#bot-close-pass": box }[sel] || null), { bot: { open, closed: [] } }, util, poster(answers, posts),
    (m) => alerts.push(m), () => true, (fn, ms) => { timers.push({ fn, ms }); return timers.length; }, true, () => "", () => "", async () => {}, () => {});
  const press = async () => { box.value = "open sesame"; await page.closeAllBot(); await settle(); return { said: alerts[alerts.length - 1], html: host.html }; };
  page.paintOpen("bot");
  return { posts, alerts, timers, host, page, press, box };
}

/* The stalled strip's batch close: two rows picked, one left alone. */
async function stalled(answers, util = U) {
  const src = between(STALLED, "const esc = (s) =>", ";\n", "stalled.js esc") + ";\n" +
    between(STALLED, "const FETCH_TIMEOUT_MS =", "\n  const BOOK_URL", "stalled.js helpers") +
    between(STALLED, "const picked = new Map();", "\n  function render(host", "stalled.js close control") +
    "\n;return { picked, send, flying: () => !!inFlight };";
  const posts = [], timers = [], bar = el(), box = { value: "open sesame", focused: 0, focus() { this.focused++; } };
  const rows = [["asx", "FPH", 33.5], ["nasdaq", "INCY", 61.2], ["crypto", "BNB", 600]].map(([mkt, sym, px]) => {
    const b = el(); b.dataset = { mkt, sym, px: String(px), dir: "long" }; return b;
  });
  const host = {
    querySelector: (sel) => (sel === ".st-bar" ? bar : sel === "#st-close-pass" ? box : rows.find((b) => sel === `button.st-x[data-sym="${b.dataset.sym}"]`) || null),
    querySelectorAll: (sel) => rows.filter((b) => sel === "button.st-x" || (sel === "button.st-x.st-wait" && b.cls.has("st-wait"))),
  };
  const page = new Function("VivekUtil", "fetch", "setTimeout", "fmtR", "tipFor", "readBook", src)(
    util, poster(answers, posts), (fn, ms) => { timers.push({ fn, ms }); return timers.length; }, String, () => "tip", async () => null);
  rows.slice(0, 2).forEach((b) => page.picked.set(`${b.dataset.mkt}:${b.dataset.sym}`, { sym: b.dataset.sym, mkt: b.dataset.mkt, dir: "long", px: 1 }));
  const press = async (typed = "open sesame") => { box.value = typed; page.send(host); await settle(); return { html: bar.html }; };
  return { posts, timers, page, press, rows, box, bar, picked: () => [...page.picked.keys()] };
}

// ── the endpoints, whole ────────────────────────────────────────────────────
// Node reads a .js file as a module only beside a package.json that says so.
let api = null, tmp = null;
async function loadApi() {
  tmp = fs.mkdtempSync(path.join(os.tmpdir(), "login-link-"));
  fs.writeFileSync(path.join(tmp, "package.json"), '{"type":"module"}');
  for (const f of fs.readdirSync(API).filter((x) => x.endsWith(".js"))) fs.copyFileSync(path.join(API, f), path.join(tmp, f));
  const mod = (f) => import(pathToFileURL(path.join(tmp, f)).href);
  api = { "/api/scan": await mod("scan.js"), "/api/close": await mod("close.js"), page: await mod("_login_page.js"), mw: await mod("_middleware.js") };
}
/* Every kind of answer the two POST endpoints give, from the endpoints. */
async function ownAnswers(address) {
  const out = [], real = { fetch: globalThis.fetch, log: console.log };
  const good = address === "/api/scan" ? { market: "asx" } : { journal_type: "bot", password: "open sesame", closes: [{ symbol: "FPH", market: "asx", direction: "long", price: 33.5 }] };
  const kv = (o) => { const m = new Map(); return { get: async (k) => { if (o && o.down) throw new Error("down"); return o && o.day && k.includes(":day:") ? "9999" : m.has(k) ? m.get(k) : null; },
    put: async (k, v) => { if (o && o.down) throw new Error("down"); m.set(k, String(v)); }, delete: async (k) => { m.delete(k); }, list: async () => ({ keys: [], list_complete: true }) }; };
  const ask = async (label, { body = good, env = {}, headers = {}, github = 204, at } = {}) => {
    globalThis.fetch = async () => { if (github instanceof Error) throw github; return new Response(null, { status: github }); };
    console.log = () => {};
    try {
      const request = new Request((at || "https://googy-boys-scanner.pages.dev") + address, { method: "POST", headers: { "Content-Type": "application/json", ...headers }, body: JSON.stringify(body) });
      const res = await api.mw.onRequest({ next: () => api[address].onRequestPost({ request, env: { GH_DISPATCH_TOKEN: "t", CLOSE_PASSWORD: "open sesame", JOURNAL_KV: kv(), ...env } }) });
      out.push({ label, status: res.status, type: res.headers.get("content-type"), location: res.headers.get("location"), text: await res.text() });
    } finally { globalThis.fetch = real.fetch; console.log = real.log; }
  };
  await ask("accepted");
  await ask("cross-site", { headers: { Origin: "https://evil.example", "Sec-Fetch-Site": "cross-site" } });
  await ask("not JSON", { headers: { "Content-Type": "text/plain" } });
  await ask("nonsense body", { body: { password: "open sesame" } });
  if (address === "/api/close") {
    await ask("no password", { body: { ...good, password: undefined } });
    await ask("wrong password", { body: { ...good, password: "sesame" } });
    await ask("no password set", { env: { CLOSE_PASSWORD: "" } });
    await ask("an old copy", { at: "https://0a1b2c3d.googy-boys-scanner.pages.dev" });
  }
  await ask("not configured", { env: { GH_DISPATCH_TOKEN: "" } });
  await ask("KV down", { env: { JOURNAL_KV: kv({ down: true }) } });
  await ask("day cap", { env: { JOURNAL_KV: kv({ day: true }) } });
  const once = { JOURNAL_KV: kv() }; await ask("first", { env: once }); await ask("too soon", { env: once });
  for (const s of [401, 403, 404, 422, 429, 500]) await ask("GitHub " + s, { github: s });
  await ask("GitHub unreachable", { github: new TypeError("fetch failed") });
  await ask("GitHub timeout", { github: named("AbortError") });
  return out;
}

// ═══════════════════════════ 1. the helper ══════════════════════════════════
suite("util.js loginAnswered: the login's answer, and nothing else");

const BOTH = ["/api/scan", "/api/close"];

test("a redirect the browser did not follow, or a 401 that is not ours, is the login", async () => {
  for (const p of BOTH) {
    for (const [what, answer] of Object.entries(LOGIN)) {
      const res = answer(), body = await res.json().catch(() => ({}));
      assert.equal(U.loginAnswered(p, res, body), true, `${p}: ${what}`);
    }
    assert.equal(U.loginAnswered(p, { status: 401 }, null), true, "a caller that could not parse a body");
  }
});

test("our own JSON is never the login, whatever its status, a 401 included", () => {
  for (const p of BOTH) {
    for (const status of [200, 202, 400, 401, 403, 409, 415, 429, 500, 502, 503, 504]) {
      for (const ok of [true, false]) assert.equal(U.loginAnswered(p, { type: "basic", status }, { ok, message: "x" }), false, `${p} ${status}`);
    }
  }
});

test("any other status without our JSON (a 403, a 404, a 500, a 502 page) is not the login either", () => {
  for (const p of BOTH) for (const status of [0, 200, 302, 403, 404, 405, 500, 501, 502, 503, 520]) assert.equal(U.loginAnswered(p, { type: "basic", status }, {}), false, `${p} ${status}`);
});

test("only the two exact addresses, only a real answer; nothing throws on a missing one", () => {
  for (const p of ["/api/heartbeat", "/api/health", "/api/price", "/api/quote", "/api/morning_plays", "/api/scan/", "/api/scan?x=1", "https://evil.example/api/scan", "/", "", undefined, null]) {
    assert.equal(U.loginAnswered(p, opaque(), {}), false, String(p));
    assert.equal(U.loginAnswered(p, { status: 401 }, {}), false, String(p));
    assert.equal(U.loginLink(p), "", String(p));
  }
  for (const res of [undefined, null, {}, { ok: true }, { ok: false }]) assert.equal(U.loginAnswered("/api/close", res, {}), false);
});

test("the link is the address itself, in the same window, and says Log in", () => {
  for (const p of BOTH) assert.equal(U.loginLink(p), `<a class="login-link" href="${p}">Log in</a>`);
});

// ═══════════════════════════ 2. the callers ═════════════════════════════════
suite("the three buttons on the login's answer: plain words, a link, nothing sent again");

for (const [what, answer] of Object.entries(LOGIN)) {
  test(`SCAN on ${what}`, async () => {
    const s = await scan(answer), r = await s.press();
    assert.equal(r.html, 'SCAN needs you to log in first, so no scan was started. Log in, come back here and tap SCAN again.<a class="login-link" href="/api/scan">Log in</a>');
    assert.equal(r.cls, "has-login scan-toast show warn");
    assert.equal(r.stays, 30000, "long enough to read and tap");
    assert.equal(s.posts.length, 1); assert.deepEqual(s.calls, [], "no scan is waited for");
    assert.equal(s.btn.disabled, false, "the button is free for the tap after the login");
  });
  test(`close all on ${what}`, async () => {
    const c = await closeAll(answer), r = await c.press();
    assert.equal(r.said, "The close was NOT queued.\n\nThis button needs you to log in first. The Log in link is now under the button.");
    assert.ok(r.html.includes('data-closeall="bot"') && !/disabled/.test(r.html), "the button is free again");
    assert.ok(r.html.endsWith('<span class="jr-login-note">Nothing was closed: this button needs you to log in first. Log in, come back here and press it again.' +
      '<a class="login-link" href="/api/close">Log in</a></span>'), r.html);
    assert.equal(c.posts.length, 1); assert.equal(c.alerts.length, 1);
    assert.equal(c.timers.length, 0, "no landing watch: nothing was sent on"); assert.equal(c.page.busy(), false);
  });
  test(`the stalled strip on ${what}`, async () => {
    const t = await stalled(answer), r = await t.press();
    assert.ok(r.html.startsWith('<span class="st-bar-err">Nothing was closed: this needs you to log in first. Log in, come back here and pick the rows again.</span> ' +
      '<a class="login-link" href="/api/close">Log in</a> '), r.html);
    assert.equal(t.posts.length, 1); assert.equal(t.timers.length, 0, "no landing watch"); assert.equal(t.page.flying(), false);
    assert.deepEqual(t.picked(), ["asx:FPH", "nasdaq:INCY"], "the picks are kept, as for any refusal");
    assert.ok(t.rows.every((b) => !b.disabled));
  });
}

test("close all: the note survives a repaint, goes on the next try, and that try is one more POST", async () => {
  const c = await closeAll([opaque, J(429, { ok: false, message: "Give it a minute." }), J(202, { ok: true })]);
  assert.ok(!c.host.html.includes("Log in"), "nothing about a login before one answered");
  await c.press();
  c.page.paintOpen("bot");
  assert.ok(c.host.html.includes("jr-login-note"), "the 3-minute refresh must not take the link away");
  let r = await c.press();
  assert.equal(c.posts.length, 2); assert.equal(r.said, "The close was NOT queued.\n\nGive it a minute.");
  assert.ok(!r.html.includes("Log in"), "logged in and refused for another reason: the login is not blamed again");
  r = await c.press();
  assert.equal(c.posts.length, 3); assert.match(r.said, /^2 closes queued as one run\./);
  assert.ok(!c.host.html.includes("Log in") && c.page.busy() === "landing");
});

test("SCAN: the next ordinary message is an ordinary toast again", async () => {
  const s = await scan([opaque, J(429, { ok: false, message: "Give it a minute." })]);
  await s.press();
  const r = await s.press();
  assert.deepEqual([r.html, r.cls, r.stays], ["Give it a minute.", "scan-toast show warn", 6000]);
});

test("a 504 is watched like a POST with no answer: the lock holds, nothing is sent again, the picks do not come back", async () => {
  for (const answer of [J(504, { ok: false, message: "GitHub did not answer in time." }), H(504)]) {
    const c = await closeAll(answer), t = await stalled(answer);
    await c.press(); await t.press();
    assert.deepEqual([c.page.busy(), c.timers.length, c.posts.length], ["landing", 1, 1]);
    assert.deepEqual([t.page.flying(), t.timers.length, t.posts.length, t.picked()], [true, 1, 1, []]);
    // ... and the strip goes on saying so while it watches: the first look at the
    // book used to paint "landing…" over it, as if the close had been accepted
    t.timers.shift().fn(); await settle();
    assert.match(t.bar.html, /^<span class="st-bar-err">No answer in time/);
    assert.ok(!/landing/.test(t.bar.html), t.bar.html);
  }
});

// ── the password on the strip's own Close (owner, 2026-12-25) ───────────────
// The close-all's half is in test/close_all.test.js.
test("the strip: an empty box sends nothing, says so once however often it is pressed, and keeps the picks", async () => {
  const t = await stalled(J(202, { ok: true }));
  for (const typed of ["", "  "]) {
    const r = await t.press(typed);
    assert.equal(r.html, '<span class="st-bar-err">Type the password first. Nothing was sent.</span> <span class="st-bar-msg"><b>2</b> picked.\n        Each closes at its last price.</span>\n' +
      '      <button type="button" class="st-go" data-go="1">Close 2 now</button>\n      <button type="button" class="st-clear" data-clear="1">clear</button>');
  }
  assert.deepEqual([t.posts.length, t.box.focused, t.page.flying(), t.picked()], [0, 2, false, ["asx:FPH", "nasdaq:INCY"]]);
  assert.ok(t.rows.every((b) => !b.disabled), "nothing is held for a batch that never went");
});

test("the strip: the press takes the word out of the box into the one POST, whatever comes of it; the picks stay until one goes", async () => {
  const t = await stalled([J(403, { ok: false, wrong_password: true, message: "That is not the password, so nothing was closed." }),
    J(429, { ok: false, message: "Give it a minute." }), J(202, { ok: true })]);
  const r = await t.press(" open sesame ");
  assert.ok(r.html.startsWith('<span class="st-bar-err">That is not the password, so nothing was closed.</span> '), r.html);
  assert.deepEqual([t.box.value, t.box.focused, t.picked().length], ["", 1, 2], "back in the box for another try");
  await t.press();
  assert.deepEqual([t.box.value, t.box.focused, t.picked().length], ["", 1, 2]);
  await t.press();
  assert.deepEqual([t.box.value, t.picked().length], ["", 0]);
  assert.deepEqual(t.posts.map((p) => JSON.parse(p.init.body).password), ["open sesame", "open sesame", "open sesame"]);
  assert.deepEqual(Object.keys(JSON.parse(t.posts[0].init.body)).sort(), ["closes", "journal_type", "password"]);
});

// Two ways to be told, because nobody could try it on a phone: the redirect
// itself, and (the header Cloudflare names for this) a 401 instead of it.
test("each asks for the redirect itself instead of following it, says it is a script's request, and changes nothing else", async () => {
  for (const [name, run] of [["scan", scan], ["close all", closeAll], ["stalled", stalled]]) {
    const d = await run(J(202, { ok: true })); await d.press();
    const { signal, ...init } = d.posts[0].init;
    assert.ok(signal, name + " lost its deadline");
    assert.deepEqual(Object.keys(init).sort(), ["body", "headers", "method", "redirect"], name);
    assert.deepEqual([init.method, init.redirect, init.headers], ["POST", "manual", { "Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest" }], name);
  }
});

suite("every other answer reads word for word as before");

test("all that our endpoints answer: JSON with a true/false ok, no redirect, no 401; shown as it was", async () => {
  const text = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const esc = (s) => text(s).replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  for (const address of BOTH) {
    const list = await ownAnswers(address);
    assert.deepEqual([...new Set(list.map((a) => a.status))].sort(), [202, 400, 403, 415, 429, 502, 503, 504], address);
    for (const a of list) {
      const body = JSON.parse(a.text), again = () => new Response(a.text, { status: a.status });
      assert.ok(a.type === "application/json" && typeof body.ok === "boolean" && !a.location && body.message, `${address} ${a.label}`);
      assert.equal(U.loginAnswered(address, again(), body), false, `${address} ${a.label}`);
      if (address === "/api/scan") {
        const s = await scan(again), r = await s.press();
        const cls = body.ok ? "scan-toast show" : a.status === 503 ? "info scan-toast show" : "scan-toast show warn";
        assert.deepEqual([r.html, r.cls, r.stays, s.calls.length], [text(body.message), cls, 6000, body.ok ? 1 : 0], a.label);
      } else {
        const c = await (await closeAll(again)).press(), t = await (await stalled(again)).press();
        if (body.ok) { assert.match(c.said, /^2 closes queued as one run\./); assert.match(t.html, /^<span class="st-bar-msg">landing…/); continue; }
        // GitHub too slow to answer our server: it may have gone, so neither
        // control says it did not, and both watch the book for it.
        if (a.status === 504) {
          assert.match(c.said, /^No answer from the server in time — the close MAY have been queued\./);
          assert.match(t.html, /^<span class="st-bar-err">No answer in time, so the close may still have gone\.<\/span>\s*<span class="st-bar-msg">Watching for it: 0s, 0 of 2 closed so far\./);
          continue;
        }
        assert.equal(c.said, "The close was NOT queued.\n\n" + body.message, a.label);
        assert.ok(t.html.startsWith(`<span class="st-bar-err">${esc(body.message)}</span> <span class="st-bar-msg"><b>2</b> picked`), a.label + t.html);
        assert.ok(!/login/.test(c.html + t.html), a.label);
      }
    }
  }
});

test("an answer with no words of ours, a dead line and a timeout keep their own words", async () => {
  const S = async (a) => { const s = await scan(a), r = await s.press(); return [r.html, r.cls]; };
  const C = async (a) => (await (await closeAll(a)).press()).said;
  const T = async (a) => (await (await stalled(a)).press()).html.split("</span>")[0].replace('<span class="st-bar-err">', "");
  assert.deepEqual(await S(J(200, { ok: true })), ["Scan started — results will update in ~10–20 min.", "scan-toast show"]);
  for (const s of [403, 404, 500, 501, 502]) assert.deepEqual(await S(H(s)), ["Couldn't start a scan — reloaded latest data.", "scan-toast show warn"]);
  assert.deepEqual(await S(H(503)), ["Couldn't start a scan — reloaded latest data.", "info scan-toast show"]);
  assert.deepEqual(await S(J(500, null)), ["Couldn't start a scan — reloaded latest data.", "scan-toast show warn"], "a body that is the word null is an answer, not a dead line");
  assert.deepEqual(await S(fails(new TypeError("Failed to fetch"))), ["Couldn't reach the scan service — reloaded latest data.", "scan-toast show warn"]);
  assert.deepEqual(await S(fails(named("AbortError"))), ["Scan service timed out — reloaded latest data instead.", "scan-toast show warn"]);
  assert.equal(await C(H(403)), "The close was NOT queued.\n\nUnknown error.");
  assert.equal(await C(fails(new TypeError("Failed to fetch"))), "The close was NOT queued — the request could not reach the server.");
  assert.equal(await C(fails(named("TimeoutError"))), "No answer from the server in time — the close MAY have been queued. " +
    "The button stays locked while this page watches for it; check the open trades before trying again.");
  assert.equal(await T(H(502)), "The batch was rejected — try again.");
  assert.equal(await T(fails(new TypeError("Failed to fetch"))), "Could not reach /api/close. Check the connection and try again.");
  assert.equal(await T(fails(named("TimeoutError"))), "No answer in time, so the close may still have gone.");
});

// The scripts are cached for a year by their ?v= number. With an older util.js
// still in a browser, asking it about an ACCEPTED answer would throw, land in
// the dead-line branch and call a queued close "NOT queued": an invitation to
// send it twice. So nobody asks unless the answer was a refusal.
test("an accepted answer is accepted without asking the helper", async () => {
  const { loginHeader, loginAnswered, loginLink, ...older } = U;
  void loginHeader; void loginAnswered; void loginLink;
  const yes = J(202, { ok: true, message: "Queued." });
  const s = await scan(yes, older), r = await s.press();
  assert.deepEqual([r.html, r.cls, s.calls], ["Queued.", "scan-toast show", ["poll"]]);
  const c = await closeAll(yes, older);
  assert.match((await c.press()).said, /^2 closes queued as one run\./);
  assert.equal(c.page.busy(), "landing");
  const t = await stalled(yes, older);
  assert.match((await t.press()).html, /^<span class="st-bar-msg">landing…/);
  assert.deepEqual([t.page.flying(), t.timers.length], [true, 1], "the landing watch runs");
});

test("a thumb can hit the link: 44px, a toast that takes the tap, above the tab bar, in front of the 'new version' bar, and no hidden link", () => {
  const css = fs.readFileSync(path.join(PUB, "css", "styles.css"), "utf8");
  const rule = (sel) => { const i = css.indexOf("\n" + sel + " {"); assert.ok(i >= 0, "no rule " + sel); return css.slice(i, css.indexOf("}", i)); };
  assert.ok(Number((rule(".login-link").match(/min-height: (\d+)px/) || [])[1]) >= 44);
  assert.match(rule(".scan-toast"), /pointer-events: none/);
  assert.match(rule(".scan-toast.has-login.show"), /pointer-events: auto/);
  assert.match(rule(".scan-toast.has-login:not(.show) .login-link"), /visibility: hidden/);
  assert.match(rule("  body.has-site-tabs .scan-toast.has-login"), /bottom: calc\(76px/);
  // The "new version, tap to refresh" bar sits in the same place and stays until
  // it is tapped: over the toast it hid the words and took taps meant for the link.
  const front = Number((rule(".scan-toast.has-login").match(/z-index: (\d+)/) || [])[1]);
  const bars = ["telemetry.js", "sw-register.js"].flatMap((f) => [...js(f).matchAll(/z-index:\s*(\d+)/g)].map((m) => Number(m[1])));
  assert.equal(bars.length, 2, "the two 'new version' bars");
  assert.ok(front > Math.max(...bars), `the toast with the link (${front}) is behind the 'new version' bar (${bars})`);
});

// ═══════════════════════════ 3. the address, opened ═════════════════════════
suite("GET /api/scan and GET /api/close: one constant page, the way back, nothing started");

const PAGE_OF = { "/api/scan": { href: "/", file: "index.html", button: 'id="reload-btn"' }, "/api/close": { href: "/journal.html", file: "journal.html", button: 'id="bot-close-all"' } };
// Anything a handler could read, booby-trapped: touching it is the failure.
const trap = (what) => new Proxy(function () {}, { get: (_, k) => { throw new Error(`a GET read ${what}.${String(k)}`); }, has: () => { throw new Error(`a GET looked into ${what}`); }, apply: () => { throw new Error(`a GET called ${what}`); } });
async function get(address, url, headers) {
  const real = globalThis.fetch; let hits = 0;
  globalThis.fetch = async () => { hits++; return new Response(null, { status: 204 }); };
  try {
    const context = { request: new Request(url || "https://site.example" + address, { headers: headers || {} }), env: trap("env"), waitUntil: trap("waitUntil"), params: trap("params") };
    const res = await api.mw.onRequest({ next: () => api[address].onRequestGet(context) });
    return { status: res.status, headers: res.headers, text: await res.text(), hits };
  } finally { globalThis.fetch = real; }
}

test("it takes no argument, so it cannot read the request, KV or a secret; it dispatches nothing", async () => {
  for (const address of BOTH) {
    assert.equal(api[address].onRequestGet.length, 0, address);
    const src = fs.readFileSync(path.join(API, path.basename(address) + ".js"), "utf8");
    assert.ok(src.includes(`\nexport const onRequestGet = () => loginPage("${address}");\n`), `${address}: the GET is one line, outside withAccessLog (which writes to KV)`);
    const r = await get(address);
    assert.deepEqual([r.status, r.hits], [200, 0], address);
  }
  const code = fs.readFileSync(path.join(API, "_login_page.js"), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  assert.ok(!/env|context|request|fetch|import|JOURNAL_KV|TOKEN|searchParams/i.test(code), "the page's own file must stay a constant");
});

test("a hostile query string, path or header changes not one byte", async () => {
  for (const address of BOTH) {
    const plain = (await get(address)).text;
    for (const q of ["?next=https://evil.example/", "?from=//evil.example", "?return=javascript:alert(1)", "?market=crypto&stale_min=1", "?journal_type=bot&closes=[]",
      "?x=%3Cscript%3Ealert(1)%3C/script%3E", "?" + "a".repeat(4000), "#<img src=x onerror=alert(1)>"]) {
      const r = await get(address, "https://site.example" + address + q, { Referer: "https://evil.example/" + q, "X-Forwarded-Host": "evil.example", Cookie: "a=<script>" });
      assert.equal(r.text, plain, q); assert.equal(r.hits, 0, q); assert.equal(r.headers.get("location"), null, q);
    }
  }
});

test("one link, to this site's page that has the button; no script, nothing loaded from anywhere", async () => {
  for (const [address, to] of Object.entries(PAGE_OF)) {
    const { text } = await get(address);
    assert.deepEqual([...text.matchAll(/\b(?:href|src|action|content)="([^"]*)"/g)].map((m) => m[1]).filter((v) => /[/:]/.test(v)), [to.href], address);
    assert.ok(!/<script|<iframe|<form|<img|<link|\son\w+=|url\(|@import|http-equiv|javascript:/i.test(text), address);
    assert.ok(fs.readFileSync(path.join(PUB, to.file), "utf8").includes(to.button), `${to.file} no longer has the button ${address} sends him back to`);
    assert.ok(/does not (start a scan|close anything)/.test(text) && /asked to log in, that worked/.test(text), "what it is, and what to do next");
    assert.match(text, /^<!doctype html>\n<html lang="en">/);
  }
  const elsewhere = fs.readdirSync(PUB).filter((f) => f.endsWith(".html")).filter((f) => { const h = fs.readFileSync(path.join(PUB, f), "utf8");
    return (f !== "index.html" && h.includes('id="reload-btn"')) || (f !== "journal.html" && (h.includes('id="bot-close-all"') || h.includes("js/stalled.js"))); });
  assert.deepEqual(elsewhere, [], "a button on a second page needs a way back to that page too");
});

test("never stored, never indexed, never framed by another site; the site's own security headers", async () => {
  const site = Object.fromEntries([...fs.readFileSync(path.join(PUB, "_headers"), "utf8").split("\n/*\n")[1].split("\n\n")[0].matchAll(/^ {2}([\w-]+): (.+)$/gm)].map((m) => [m[1], m[2]]));
  delete site["Cache-Control"];
  assert.equal(Object.keys(site).length, 5, "the security headers public/_headers gives every page");
  for (const address of BOTH) {
    const { headers } = await get(address);
    for (const [k, v] of Object.entries(site)) assert.ok((headers.get(k) || "").includes(v), `${address}: ${k} is "${headers.get(k)}", the pages send "${v}"`);
    assert.equal(headers.get("content-type"), "text/html; charset=utf-8");
    assert.equal(headers.get("cache-control"), "no-store");
    assert.equal(headers.get("x-robots-tag"), "noindex");
    assert.match(headers.get("content-security-policy"), /^default-src 'none'; style-src 'unsafe-inline'; /, "no script may run on it");
    assert.equal(headers.get("set-cookie"), null);
  }
});

test("GET and POST only: HEAD and every other method fall through as they always have", () => {
  for (const address of BOTH) assert.deepEqual(Object.keys(api[address]).sort(), ["onRequestGet", "onRequestPost"], address);
  assert.deepEqual(Object.keys(api.page), ["loginPage"], "the helper is not an endpoint of its own");
});

suite("nobody else");

test("only the three callers and the helper name the two addresses; the status lamp uses neither", () => {
  const code = (f) => js(f).replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:"'`\\])\/\/.*$/gm, "$1");
  const all = fs.readdirSync(path.join(PUB, "js")).filter((f) => f.endsWith(".js"));
  assert.deepEqual(all.filter((f) => /\/api\/(scan|close)\b/.test(code(f))).sort(), ["app.js", "journal.js", "stalled.js", "util.js"]);
  assert.deepEqual(all.filter((f) => /loginHeader|loginAnswered|loginLink/.test(code(f))).sort(), ["app.js", "journal.js", "stalled.js", "util.js"]);
  assert.ok(!/api\/scan|api\/close|login/i.test(code("status.js")), "the lamp is read-only");
});

(async () => {
  let passed = 0, failed = 0;
  try {
    await loadApi();
    for (const t of QUEUE) {
      if (t.suite) { console.log(`\n── ${t.suite} ──`); continue; }
      try { await t.fn(); console.log(`  ✓  ${t.name}`); passed++; }
      catch (e) { console.error(`  ✗  ${t.name}\n     ${e.message}`); failed++; }
    }
  } finally { if (tmp) fs.rmSync(tmp, { recursive: true, force: true }); }
  console.log(`\nlogin_link.test.js: ${passed} passed, ${failed} failed`);
  process.exitCode = failed || !passed ? 1 : 0;
})();
