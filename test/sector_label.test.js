/* THE ONE WORD BESIDE A TICKER (owner, 2027-01-01: "We need each ticker to state
 * which SECTOR it belongs to. i.e GOLD, i.e COPPER, i.e FINANCIALS").
 *
 *   1. js/sector-label.js, the shipped file: what it prints, before and after the
 *      published file lands, and what it never does (guess, throw, ask twice).
 *   2. It is the ONE reader, on every page, loaded straight after util.js.
 *   3. Each page's own markup, sliced from the shipped script and run with the
 *      shipped helper: the word is there, and the exchange's own group is not.
 *   4. The word never lands in a row's `sector`: the FUND / REIT test and the
 *      bot's SECTOR n/6 chip read that field.
 *
 * Run:  node test/sector_label.test.js
 */
"use strict";
const assert = require("assert").strict;
const fs = require("fs");
const path = require("path");
const { loadSector, SRC, FIXTURE } = require("./_vivek_sector");

const PUB = path.join(__dirname, "..", "public");
const js = (f) => fs.readFileSync(path.join(PUB, "js", f), "utf8");
const queue = [];
const test = (name, fn) => queue.push([name, fn]);
const tick = () => new Promise((r) => setImmediate(r));
// A const arrow or a function of a page script, by name: the parser finds its end.
const slice = (src, name) => {
  const at = src.search(new RegExp(`^ *(?:const ${name} = |(?:async )?function ${name}\\()`, "m"));
  assert.ok(at >= 0, `no ${name} in the script`);
  for (let i = src.indexOf("\n", at); i > 0; i = src.indexOf("\n", i + 1)) {
    const piece = src.slice(at, i);
    if (!/[;}]\s*(\/\/.*)?$/.test(piece)) continue;
    try { new Function(piece); return piece; } catch (_) { /* not whole yet */ }
  }
  throw new Error(`${name} has no end`);
};

const DOC = { updated: "2027-01-04",
  labels: { asx: { ZINC: "BHM", GOLD: "BGL NST", "OIL & GAS": "HZN", "IRON ORE": "AMD", MINING: "BCI" }, nasdaq: { TECH: "AAPL AMD" } },
  also: { asx: { BHM: "silver, lead", NST: "silver", HZN: "helium, power, copper", BCI: "salt, potash" }, nasdaq: {} },
  homes: { ZINC: "materials", GOLD: "materials", "OIL & GAS": "energy", TECH: "information technology", FUND: "" } };
const KEPT = JSON.stringify(DOC);
const answers = (body, ok = true) => { const seen = []; const f = (url, o) => { seen.push([url, o]); return Promise.resolve({ ok, json: async () => JSON.parse(body) }); }; f.seen = seen; return f; };

// ── 1. the helper ───────────────────────────────────────────────────────────
test("a pill says the company's main word, and the rest of what it digs in its tooltip", () => {
  const S = loadSector({ kept: KEPT });
  assert.equal(S.pill("asx", "BHM"), '<span class="badge sector" data-sec="asx:BHM" title="Zinc, also silver and lead">ZINC</span>');
  assert.equal(S.pill("ASX", " nst "), '<span class="badge sector" data-sec="asx:NST" title="Gold, also silver">GOLD</span>', "any case, trimmed");
  assert.equal(S.pill("asx", "HZN"), '<span class="badge sector" data-sec="asx:HZN" title="Oil &amp; gas, also helium, power and copper">OIL &amp; GAS</span>');
  assert.equal(S.more("asx", "BCI"), "Mining: salt and potash", "a word for what has none of its own: it says what");
  assert.equal(S.pill("nasdaq", "AAPL"), '<span class="badge sector" data-sec="nasdaq:AAPL">TECH</span>', "nothing more to say: no tooltip, so the row's own shows through");
  assert.deepEqual([S.of("asx", "BHM"), S.of("asx", "BGL"), S.of("asx", "ZZZ")], [{ word: "ZINC", title: "Zinc, also silver and lead" }, { word: "GOLD", title: "" }, null]);
  assert.deepEqual([S.word("asx", "BGL"), S.more("asx", "BGL"), S.more("asx", "BHM"), S.home("asx", "BHM"), S.home("nasdaq", "AAPL"), S.home("asx", "AMD")],
    ["GOLD", "", "Zinc, also silver and lead", "materials", "information technology", ""]);
  assert.deepEqual([S.known("GOLD"), S.known("gold"), S.known("TIN"), S.known("toString")], [true, false, false, false]);
});
test("a code listed on both exchanges is two companies", () => {
  const S = loadSector({ kept: KEPT });
  assert.deepEqual([S.word("asx", "AMD"), S.word("nasdaq", "AMD")], ["IRON ORE", "TECH"], "Arrow Minerals and the chip maker");
});
test("a coin, another market and no ticker at all get nothing, whatever is in the file", async () => {
  const S = loadSector({ kept: null, fetch: answers(JSON.stringify({ labels: { crypto: { GOLD: "PAXG" }, asx: { GOLD: "BGL" } } })) });
  for (const [m, s] of [["crypto", "PAXG"], ["crypto", "BTC"], ["scalp", "GOLD"], ["us", "AAPL"], ["", "BGL"], [null, null], ["asx", ""], ["asx", undefined]]) {
    assert.equal(S.pill(m, s), "", `${m} ${s} before the file`);
  }
  await S.load();
  assert.deepEqual([S.pill("crypto", "PAXG"), S.word("crypto", "PAXG"), S.of("crypto", "PAXG")], ["", "", null]);
});
test("a first visit: an empty hidden pill holds the place, and is filled, put right or taken away when the file lands", async () => {
  const el = (key) => { const at = { "data-sec": key }; return { textContent: "", hidden: true, title: "", gone: false, getAttribute: (k) => at[k],
    removeAttribute(k) { if (k === "title") this.title = null; }, remove() { this.gone = true; } }; };
  const page = [el("asx:BHM"), el("nasdaq:AAPL"), el("asx:ZZZ")];
  const asked = answers(KEPT);
  const S = loadSector({ kept: null, fetch: asked, document: { querySelectorAll: (q) => { assert.equal(q, ".badge.sector[data-sec]"); return page; } } });
  assert.equal(S.pill("asx", "BHM"), '<span class="badge sector" data-sec="asx:BHM" hidden></span>');
  assert.equal(S.of("asx", "BHM"), null);
  assert.equal(await S.load(), true, "the words moved: a page that lays itself out by them paints again");
  assert.deepEqual(page.map((e) => [e.textContent, e.hidden, e.title, e.gone]),
    [["ZINC", false, "Zinc, also silver and lead", false], ["TECH", false, null, false], ["", true, "", true]]);
  assert.equal(S.pill("asx", "ZZZ"), "", "the file has answered and has no word for it: no empty pill, no guess");
  assert.equal(asked.seen.length, 1);
  assert.equal(asked.seen[0][0], "data/sector_labels.json", "no query on it: sw.js would keep a copy for every value");
  assert.equal(asked.seen[0][1].cache, "no-cache");
  await S.load(); await S.load();
  assert.equal(asked.seen.length, 1, "one request a page");
});
test("the kept copy paints first, a newer file replaces it, and the same file moves nothing", async () => {
  const saved = [];
  const store = (text) => ({ getItem: (k) => { assert.equal(k, "gbs:sector-labels"); return text; }, setItem: (k, v) => saved.push(v) });
  const same = loadSector({ localStorage: store(KEPT), fetch: answers(KEPT) });
  assert.equal(same.word("asx", "BHM"), "ZINC", "there before any request has answered");
  assert.equal(await same.load(), false);
  assert.equal(saved.length, 0);
  const next = JSON.parse(KEPT); next.labels.asx = { SILVER: "BHM", GOLD: "BGL" };
  const S = loadSector({ localStorage: store(KEPT), fetch: answers(JSON.stringify(next)) });
  assert.equal(await S.load(), true);
  assert.deepEqual([S.word("asx", "BHM"), S.word("asx", "HZN"), saved], ["SILVER", "", [JSON.stringify(next)]]);
});
test("no file, a broken one, no storage: no words, no throw, and the kept ones stand", async () => {
  const dead = { getItem() { throw new Error("blocked"); }, setItem() { throw new Error("full"); } }, wait = (fn) => setImmediate(fn);
  for (const fetch of [() => Promise.reject(new Error("offline")), answers(KEPT, false), answers("[]"), answers("null"), answers('{"labels":{"asx":{}}}'),
                       answers('{"labels":{"asx":{"GOLD":{"toString":1}}}}'), () => Promise.resolve({ ok: true, json: () => Promise.reject(new Error("cut off")) })]) {
    const S = loadSector({ kept: null, fetch, wait });
    assert.equal(await S.load(), false);
    assert.equal(S.pill("asx", "BHM"), "", "an empty grey pill for ever would be worse than none");
    const K = loadSector({ kept: KEPT, fetch });
    assert.equal(await K.load(), false);
    assert.equal(K.word("asx", "BHM"), "ZINC", "yesterday's words are better than none");
  }
  const S = loadSector({ localStorage: dead, fetch: answers(KEPT) });
  assert.equal(await S.load(), true);
  assert.equal(S.word("asx", "BGL"), "GOLD");
  for (const kept of ["{ cut", "7", '{"labels":3}', '"x"']) assert.equal(loadSector({ kept }).word("asx", "BGL"), "", kept);
});
test("no answer and nothing kept: it asks again after 5 and 30 seconds, because nothing else on the page ever would", async () => {
  // the half minute this goes live, the new page's file is a 404 from the old site: no words and no Sector menu until a reload
  const go = async (bodies, kept) => {
    const seen = [], waits = [];
    const S = loadSector({ kept, wait: (fn, ms) => { waits.push(ms); setImmediate(fn); },
      fetch: () => { const b = bodies[Math.min(seen.length, bodies.length - 1)]; seen.push(b); return Promise.resolve({ ok: !!b, json: async () => JSON.parse(b) }); } });
    const first = S.pill("asx", "BHM"), moved = await S.load();
    return { S, moved, first, asks: seen.length, waits };
  };
  const late = await go([null, KEPT], null);
  assert.deepEqual([late.asks, late.waits, late.moved, late.S.word("asx", "BHM")], [2, [5000], true, "ZINC"]);
  assert.match(late.first, / hidden><\/span>$/, "its place is held meanwhile");
  const never = await go([null], null);
  assert.deepEqual([never.asks, never.waits, never.moved, never.S.pill("asx", "BHM")], [3, [5000, 30000], false, ""]);
  const row = { getAttribute: () => "asx:BHM", hidden: true, gone: false, remove() { this.gone = true; } };
  const dark = loadSector({ kept: null, wait: (fn) => setImmediate(fn), fetch: async () => ({ ok: false }), document: { querySelectorAll: () => [row] } });
  await dark.load();
  assert.deepEqual([row.gone, row.hidden], [false, true], "35 seconds in, somebody is reading: its place stays, empty");
  const had = await go([null], KEPT);
  assert.deepEqual([had.asks, had.S.any()], [1, true], "yesterday's words are in hand: once is enough");
});
test("what the file says cannot become markup", () => {
  const S = loadSector({ kept: JSON.stringify({ labels: { asx: { '<img src=x onerror="1">': "BAD" } }, also: { asx: { BAD: '"><b>x' } } }) });
  assert.ok(!/<img|<b>/.test(S.pill("asx", "BAD")) && !/<img/.test(S.pill("asx", '"><img src=x>')), S.pill("asx", "BAD"));
});
test("a page that says data-lazy asks only when somebody asks it to", async () => {
  const asked = answers(KEPT), S = loadSector({ kept: null, lazy: true, fetch: asked });
  await tick();
  assert.equal(asked.seen.length, 0);
  await S.load();
  assert.equal(asked.seen.length, 1);
  assert.match(slice(js("nav.js"), "cpOpen"), /window\.VivekSector\.load\(\)/, "the palette asks when it opens");
  const now = answers(KEPT); loadSector({ kept: null, fetch: now });
  assert.equal(now.seen.length, 1, "every other page: as the script loads");
});
test("one quiet grey pill: the market cap's twin, never a colour a sector", () => {
  const css = fs.readFileSync(path.join(PUB, "css", "styles.css"), "utf8");
  const look = (sel) => (css.match(new RegExp(`^${sel.replace(/\./g, "\\.")} *\\{([^}]*)\\}`, "m")) || [])[1].replace(/font-weight:[^;]*;|\s/g, "");
  assert.equal(look(".badge.sector"), look(".badge.mcap"));
  assert.match(css, /\.badge\.sector\[hidden\] \{ display: none !important; \}/, "a page's own display on it must never draw it empty");
  for (const f of fs.readdirSync(path.join(PUB, "css"))) {
    const text = fs.readFileSync(path.join(PUB, "css", f), "utf8");
    for (const m of text.matchAll(/([^{}]*\.badge\.sector[^{}]*)\{([^}]*)\}/g)) {
      assert.ok(!/--(green|red|orange|blue|purple|teal|gold)|#[0-9a-f]{3}/i.test(m[2]), `${f}: ${m[1].trim()} gives a sector a colour`);
    }
  }
  assert.ok(!/--(green|red|orange|blue)|style=/.test(SRC));
});

test("the deck asks by market AND ticker: 48 codes are on both exchanges, 15 coins have an ASX share's", () => {
  const word = (market, win) => new Function("state", "window", slice(js("app.js"), "sectorWord") + "\nreturn sectorWord;")({ market }, win)({ symbol: "AMD" });
  const asked = [], V = { VivekSector: { word: (m, s) => { asked.push(`${m}:${s}`); return ""; } } };
  for (const m of ["asx", "nasdaq", "crypto"]) word(m, V);
  assert.deepEqual(asked, ["asx:AMD", "nasdaq:AMD", "crypto:AMD"]);
  assert.equal(word("asx", {}), "", "no helper: no word, and the rows are still drawn");
});
test("no stylesheet picks out one word, and none takes the word away", () => {
  for (const f of fs.readdirSync(path.join(PUB, "css"))) {
    const body = fs.readFileSync(path.join(PUB, "css", f), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
    assert.ok(!/\[data-sec(tor)?\s*[~|^$*]?=/.test(body), `${f} styles one sector's word`);
    for (const m of body.matchAll(/([^{}]*\.badge\.sector[^{}]*)\{([^}]*)\}/g)) {
      if (/display:\s*none|visibility:\s*hidden/.test(m[2])) assert.match(m[1].trim(), /^\.badge\.sector\[hidden\]$/, `${f}: ${m[1].trim()} hides the word`);
    }
  }
});

// ── 2. one reader, on every page ────────────────────────────────────────────
test("no other script reads the file, and every page has the helper straight after util.js", () => {
  for (const f of fs.readdirSync(path.join(PUB, "js")).filter((n) => n.endsWith(".js") && n !== "sector-label.js")) {
    const code = js(f).split("\n").filter((l) => !/^\s*(\/\/|\*|\/\*)/.test(l)).join("\n");
    assert.ok(!/["'`]data\/sector_labels\.json/.test(code), `${f} reads data/sector_labels.json itself: go through window.VivekSector`);
    assert.ok(!/\b(VivekSector|VS|api|S)\.(pill|word|more|home|of)\(\s*["'`]/.test(code), `${f} asks for one market whatever the row's own is: 48 codes are on both exchanges, 15 coins have an ASX share's`);
  }
  const lazy = [];
  for (const f of fs.readdirSync(PUB).filter((n) => n.endsWith(".html"))) {
    const html = fs.readFileSync(path.join(PUB, f), "utf8");
    const at = html.search(/<script src="js\/util\.js\?v=\d+"><\/script>/);
    if (at < 0) { assert.equal(f, "offline.html"); continue; }
    const m = /^<script src="js\/util\.js\?v=\d+"><\/script>\s*<script src="js\/sector-label\.js\?v=\d+"( data-lazy)?><\/script>/.exec(html.slice(at));
    assert.ok(m, `${f}: sector-label.js must follow util.js, undeferred`);
    assert.ok(!/["'`][./]*data\/sector_labels\.json/.test(html), `${f}: a script in the page reads the file itself`);
    if (m[1]) lazy.push(f);
  }
  assert.deepEqual(lazy, ["404.html", "about.html", "phasemap-insights.html", "phasemap-legend.html", "system.html"], "only a page that prints no ticker of its own may wait");
});

// ── 3. every page's own row ─────────────────────────────────────────────────
const S = loadSector({ kept: KEPT });
const W = { VivekSector: S };
const ZINC = S.pill("asx", "BHM");
test("journal and quiet trades: after the market, off the ticker and never off the book row's own sector", () => {
  const J = js("journal.js"), tag = new Function("window", "marketOf", slice(J, "sectorTag") + "\nreturn sectorTag;");
  const t = { symbol: "bhm", market: "asx", sector: "Consumer Discretionary Distribution & Retail" };
  assert.equal(tag(W, (x) => x.market)(t), ZINC);
  assert.deepEqual([tag(W, (x) => x.market)({ symbol: "BTC", market: "crypto" }), tag({}, (x) => x.market)(t)], ["", ""], "no coin, and no helper = no word");
  assert.match(slice(J, "symCell"), /\$\{marketChip\(t\)\}\$\{sectorTag\(t\)\}/, "one place draws all four lists");
  const Q = js("stalled.js");
  assert.equal(new Function("window", slice(Q, "sectorTag") + "\nreturn sectorTag;")(W)(t), ZINC);
  assert.match(slice(Q, "rowHTML"), /<\/em>\$\{sectorTag\(pos\)\}<\/span>/);
  assert.ok(!/sectorTag/.test(slice(Q, "pickHTML")), "the Close buttons name a ticker that is labelled just above");
});
test("the journal waits for the words a moment, never for long", async () => {
  const run = (load, had) => new Function("window", "withTimeout", slice(js("journal.js"), "loadLabels") + "\nreturn loadLabels;")({ VivekSector: { any: () => !!had, load } },
    (p, ms) => { assert.ok(ms <= 1500, "a hung label file may not hold the page"); return Promise.race([p, new Promise((_, no) => setTimeout(() => no(new Error("late")), 5))]); })();
  await run(() => Promise.resolve(true));
  await run(() => new Promise(() => {}));
  await run(() => { throw new Error("waited with the words already on the device"); }, true);
});
test("Specs, PhaseMap and Alerts", () => {
  const win = { VivekSector: S };
  new Function("window", "VivekUtil", "document", "location", "fetch", js("phasemap-shared.js"))(win, {}, {}, {}, () => {});
  const { identityHTML, sectorPillHTML, isFundReit } = win.PM;
  assert.equal(sectorPillHTML("asx", "BHM"), ZINC);
  const reit = { ticker: "BHM", name: "Dexus", sector: "Equity Real Estate Investment Trusts (REITs)" };
  const card = identityHTML(reit, "asx");
  assert.ok(card.includes(`${ZINC} Dexus`) && !/Equity Real Estate/.test(card), card);
  assert.ok(card.includes("FUND / REIT") && isFundReit(reit), "a REIT with no fund word in its name keeps its tag: that test reads the record's own sector");
  assert.equal(identityHTML({ ticker: "BTC", name: "Bitcoin", sector: "Crypto" }, "crypto"), '<div class="pm-identity">Bitcoin</div>', "PhaseMap files a coin under \"Crypto\"");
  const strip = (m, ticker) => win.PM.confluenceBannerHTML([{ ticker, side: "long", lenses: ["PHASEMAP", "VIVEK"], count: 2 }], m);
  assert.match(strip("asx", "BHM"), /title="ZINC · PHASEMAP \+ VIVEK — open/, "the strip of aligned names fits a phone to the pixel: the word is in the tooltip");
  assert.match(strip("crypto", "BTC"), /title="PHASEMAP \+ VIVEK — open/);
  assert.match(js("phasemap.js"), /\$\{PM\.identityHTML\(rec, state\.market\)\}/);
  assert.match(js("phasemap.js"), /\$\{compact \? sectorCell\(rec\) : ""\}\$\{PM\.headBadgesHTML\(rec\)\}/, "COMPACT (what a phone opens in) has no company line: the word is in the head");
  assert.match(slice(js("specs.js"), "rowHTML"), /<span class="rname">\$\{PM\.sectorPillHTML \? PM\.sectorPillHTML\(state\.market, r\.symbol\) : ""\}<span class="cname">/);
  // While a deploy lands a page can be handed the last version of the shared script, which has no such function: no rows at all, unguarded.
  for (const f of ["specs.js", "phasemap.js"]) for (const line of js(f).split("\n")) {
    if (line.includes("PM.sectorPillHTML(")) assert.match(line, /PM\.sectorPillHTML (=== "function" )?\? /, `${f} calls it without asking: ${line.trim()}`);
  }
  assert.match(slice(js("specs.js"), "rowHTML"), /isFundReit\(\{ name: r\.name, sector: r\.sector, ticker: r\.symbol \}\)/);
  const A = js("alerts.js"), sec = new Function("window", slice(A, "secPill") + "\nreturn secPill;");
  assert.deepEqual([sec(W)("asx", "BHM"), sec(W)("crypto", "BTC"), sec({})("asx", "BHM")], [ZINC, "", ""]);
  assert.match(slice(A, "rowHTML"), /secPill\(e\.market, e\.ticker\)/);
  assert.match(A, /secPill\(r\.market, r\.sym\)/, "his own price-alert lines");
  assert.match(js("specs.js"), /PM\.sectorPillHTML\(m, g\.symbol\)/, "the graduates under the Specs list");
});
test("Ignition, the search palette, the deck's search and the NEWS page", () => {
  const ig = new Function("window", slice(js("ignition.js"), "sectorHTML") + "\nreturn sectorHTML;");
  assert.deepEqual([ig(W)("asx", "BHM"), ig(W)("crypto", "QNT"), ig({})("asx", "BHM")], [ZINC, "", ""]);
  for (const f of ["triggerCardHTML", "coiledRowHTML"]) assert.match(slice(js("ignition.js"), f), /symLink\(market, r\.symbol\)\}?(?: \+ |\$\{)sectorHTML\(market, r\.symbol\)/, f);
  const N = js("nav.js"), at = N.indexOf("const cpSector =");
  const row = (w) => new Function("window", "MKT_LABEL", N.slice(at, N.indexOf("function cpRender()", at)) + "return cpMineRow;")(w, { asx: "ASX" })({ s: "BHM", m: "asx", kind: "bot" });
  assert.ok(row(W).includes(`<span class="cp-lbl">BHM${ZINC}</span>`) && row({}).includes('<span class="cp-lbl">BHM</span>'), row(W));
  assert.equal((N.match(/<span class="cp-lbl">\$\{t\.s\}\$\{cpSector\(t\)\}<\/span>/g) || []).length, 2, "his positions and the setups");
  assert.equal((js("app.js").match(/<span class="sr-sym">\$\{esc\(r\.(?:symbol|ticker)\)\}\$\{srSector\(market, r\.(?:symbol|ticker)\)\}<\/span>/g) || []).length, 3, "the deck's search: all three kinds of row");
  const movers = (w) => new Function("window", "esc", "fmtMoney", "fmtPct", "cls", slice(js("sectors.js"), "moversHTML") + "\nreturn moversHTML;")(w, String, String, String, () => "");
  const tm = { winners: [{ symbol: "BHM", name: "Broken Hill Mines", sector: "Materials", pct: 1, tier: "mega" }], losers: [] };
  assert.ok(movers(W)(tm, "asx").includes(`<span class="mv-name">${ZINC}Broken Hill Mines</span>`));
  assert.ok(movers({})(tm, "asx").includes('<span class="mv-name">Broken Hill Mines · Materials</span>'), "no helper: as it read before");
  assert.match(js("sectors.js"), /moversHTML\(m\.top_movers, isAsx \? "asx" : "nasdaq"\)/, "that page calls NASDAQ \"us\"");
});

// ── 4. the word is beside the row's own sector, never in it ─────────────────
test("no page writes the word into a row: FUND / REIT and the bot's SECTOR n/6 chip read that field", () => {
  for (const f of fs.readdirSync(path.join(PUB, "js")).filter((n) => n.endsWith(".js"))) {
    for (const line of js(f).split("\n")) {
      const m = /\b(\w+)\.sector = (.*)/.exec(line.split("//")[0]);
      if (m) assert.equal(`${f}: ${m[0].trim()}`, "app.js: r.sector = e.sector;", "only the old sidecar fill may set a row's sector, and only a blank one");
      assert.ok(!/(\bsector|\["sector"\])\s*(:|(\|\||\?\?)?=(?!=))[^,;]*(sectorWord\(|VivekSector|\.word\()/.test(line.split("//")[0]), `${f} puts the word in a sector field: ${line.trim()}`);
    }
  }
  const D = js("app.js");
  assert.match(slice(D, "sectorCapChip"), /sectorKeyOf\(r\.symbol, r\.sector, /);
  assert.ok(!/VivekSector|sectorWord/.test(slice(D, "sectorCapChip") + slice(D, "sectorKeyOf") + slice(D, "isFundReit")));
});
test("the fixture the browser tests read is the published file's shape, and holds no stamp they could trip on", () => {
  const f = JSON.parse(FIXTURE);
  assert.deepEqual(Object.keys(f), ["updated", "labels", "also", "homes"]);
  assert.ok(Object.keys(f.labels.asx).length > 10 && Object.keys(f.labels.nasdaq).length > 3);
});

let finished = false;
process.on("exit", () => { if (!finished) { console.error("FAIL  the sector label tests did not finish (a promise never settled)"); process.exitCode = 1; } });
(async () => {
  console.log("sector_label.test.js");
  let passed = 0, failed = 0;
  for (const [name, fn] of queue) {
    try { await fn(); passed++; console.log(`  ok  ${name}`); }
    catch (e) { failed++; console.error(`  FAIL  ${name}\n     ${e && e.stack}`); }
  }
  finished = true;
  console.log(`\nsector_label.test.js: ${passed} passed, ${failed} failed`);
  process.exit(failed ? 1 : 0);
})();
