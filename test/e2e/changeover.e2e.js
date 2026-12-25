/* A page load while a deploy is landing (25 Dec 2026).
 *
 * WHAT HAPPENED: seconds after a merge went live, one fresh load of /journal got
 * the NEW page, which asks for js/journal.js?v=120, and the OLD journal.js. Pages
 * ignores the ?v= when it looks a file up, and while a deploy lands the edge
 * answers each request from the old site or the new one (measured the same day on
 * three published files: they flipped back and forth for 30 seconds). _headers
 * lets a browser keep a ?v= file for a year without asking again, so that browser
 * would have run the old script on every later visit, reload button included.
 *
 * WHAT THIS PROVES, in a real browser: js/telemetry.js sees that a file is not the
 * version the page asked for, asks again until the site has it, and the page loads
 * again by itself; sw.js never keeps the wrong one; and none of it costs a healthy
 * page a single request. (Chromium. On 25 Dec 2026 the same flows were run by hand
 * in Safari's engine, WebKitGTK 2.52, and in Firefox 162.)
 *
 * The site is served here by a stand-in for Pages: public/ under the real
 * _headers, ETags, the ?v= ignored, and an edge that can still answer from the
 * site as it was before the deploy. No Playwright route() anywhere: it switches
 * the browser's HTTP cache off, and the cache is the thing under test. /data/ is
 * the fixture set the other browser tests read.
 *
 * CI: test.yml's e2e job runs this file. Local:
 *   PW_CHROMIUM=/opt/pw-browsers/chromium node test/e2e/changeover.e2e.js
 */
"use strict";
const crypto = require("crypto");
const fs = require("fs");
const http = require("http");
const path = require("path");
const { parse, combine } = require("../_pages_headers.js");

let chromium;
try { ({ chromium } = require("playwright")); }
catch (_) { ({ chromium } = require("/home/claude/.npm-global/lib/node_modules/playwright")); }

// CHANGEOVER_PUBLIC: another copy of the site, to watch this suite fail on it.
const PUB = process.env.CHANGEOVER_PUBLIC || path.join(__dirname, "..", "..", "public");
const FIXTURES = path.join(__dirname, "fixtures");
const RULES = parse(fs.readFileSync(path.join(PUB, "_headers"), "utf8"));
const TYPES = { ".html": "text/html; charset=utf-8", ".js": "application/javascript", ".css": "text/css; charset=utf-8",
  ".json": "application/json", ".woff2": "font/woff2", ".png": "image/png", ".ico": "image/x-icon" };

const PAGE = fs.readFileSync(path.join(PUB, "journal.html"), "utf8");
const versionOf = (file) => Number(new RegExp(`"${file.replace(/[.]/g, "\\.")}\\?v=(\\d+)"`).exec(PAGE)[1]);
const JOURNAL = "js/journal.js", N = versionOf(JOURNAL);

/* The site before this deploy: the page asked for one version lower of these
 * files, and each file said so. The old journal.js draws nothing and leaves a
 * mark, so "the journal is on the screen" means the new one ran; the old
 * stylesheet leaves a mark of its own on the page. */
const MOVED = [JOURNAL, "css/journal.css", "js/telemetry.js"];
const lower = (text, file) => text.split(`${file}?v=${versionOf(file)}`).join(`${file}?v=${versionOf(file) - 1}`);
const before = (file, body) => {
  if (file === "journal.html") return MOVED.reduce(lower, String(body));
  if (file === JOURNAL) return `/* ${JOURNAL}?v=${N - 1} */\nwindow.__oldScript = true;\nsessionStorage.setItem("e2e:old", "ran");\n`;
  if (file === "css/journal.css") return `${lower(String(body), file)}\nhtml { --from-old-site: 1; }\n`;
  return MOVED.includes(file) ? lower(String(body), file) : body;
};

/* One edge. `behind[file]` = which of its next answers still come from the old
 * site: the first n, or a list with one entry per answer (1 = old). `old[file]` =
 * what the old site has there, if not before(); null = no such file. `asked` =
 * every request, in order. */
async function edge() {
  const e = { behind: {}, old: {}, asked: [] };
  const fromOld = (file) => {
    const b = e.behind[file];
    if (Array.isArray(b)) return !!b.shift();
    if (!(b > 0)) return false;
    e.behind[file] = b - 1;
    return true;
  };
  const srv = http.createServer((q, s) => {
    const url = new URL(q.url, "http://x");
    let file = url.pathname.slice(1) || "index.html";
    if (!path.extname(file)) file += ".html";
    e.asked.push(q.url);
    const at = path.join(file.startsWith("data/") ? FIXTURES : PUB, file);
    if (!fs.existsSync(at) || url.pathname.startsWith("/api/")) {
      s.writeHead(404, { "cache-control": "no-store" });   // what Pages sends for a file it does not have
      return s.end();
    }
    let body = fs.readFileSync(at);
    if (fromOld(file)) {
      if (e.old[file] === null) { s.writeHead(404, { "cache-control": "no-store" }); return s.end(); }
      body = Buffer.from(e.old[file] || before(file, body));
    }
    const etag = `"${crypto.createHash("md5").update(body).digest("hex")}"`;
    const head = { "content-type": TYPES[path.extname(file)] || "application/octet-stream", etag };
    for (const [k, v] of combine(RULES, url.pathname)) if (k !== "strict-transport-security") head[k] = v;
    if (q.headers["if-none-match"] === etag) { s.writeHead(304, head); return s.end(); }
    s.writeHead(200, head);
    s.end(body);
  });
  await new Promise((r) => srv.listen(0, "127.0.0.1", r));
  e.base = `http://localhost:${srv.address().port}`;
  e.askedFor = (file) => e.asked.filter((u) => u.startsWith(`/${file}?`)).length;
  e.close = () => { srv.closeAllConnections(); srv.close(); };
  return e;
}

let failures = 0;
const check = (ok, label) => { console.log(`${ok ? "PASS" : "FAIL"}  ${label}`); if (!ok) failures++; };

(async () => {
  const browser = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  // A visitor: a browser of their own, and what their page shows.
  const visitor = async (serviceWorkers) => {
    const e = await edge();
    const ctx = await browser.newContext({ serviceWorkers });
    const page = await ctx.newPage();
    await page.addInitScript(() => { sessionStorage.setItem("e2e:loads", 1 + Number(sessionStorage.getItem("e2e:loads"))); });
    const v = {
      e, ctx, page,
      open: () => page.goto(`${e.base}/journal`, { waitUntil: "load", timeout: 30000 }),
      loads: () => page.evaluate(() => Number(sessionStorage.getItem("e2e:loads"))),
      ranOld: () => page.evaluate(() => sessionStorage.getItem("e2e:old") === "ran"),
      oldSheet: () => page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--from-old-site") !== ""),
      drawn: (ms) => page.waitForFunction(() => !window.__oldScript && document.querySelectorAll("#bot-open tbody tr").length > 0, null, { timeout: ms || 15000 })
        .then(() => true, () => false),
      prompt: (ms) => page.waitForSelector("#gbs-update-nudge", { timeout: ms }).then(() => true, () => false),
      close: async () => { await ctx.close(); e.close(); },
    };
    return v;
  };

  const flows = {
    async "a first visit"(say) {
      const v = await visitor("block");
      v.e.behind = { [JOURNAL]: 2, "css/journal.css": 1, "js/telemetry.js": 1 };
      await v.open();
      say((await v.ranOld()) && (await v.oldSheet()), "the new page was handed the old journal.js, as on 25 Dec, and the old stylesheet");
      say((await v.drawn()) && !(await v.oldSheet()), "nobody touched it, and the journal is on the screen in its new clothes");
      await v.page.waitForTimeout(1500);
      say((await v.loads()) === 2, `it loaded once more, and once only (${await v.loads()} loads)`);
      const n = v.e.asked.length;
      await v.open();
      say(await v.drawn(), "the next visit is right");
      const again = v.e.asked.slice(n).filter((u) => /\?v=/.test(u));
      say(!again.length, `... from this browser's own copies, still kept for a year (${again.join(" ") || "no ?v= file asked for"})`);
      await v.close();
    },

    async "a returning visitor, the service worker answering"(say) {
      const v = await visitor("allow");
      const always = Infinity;
      v.e.behind = { "journal.html": always, [JOURNAL]: always, "css/journal.css": always, "js/telemetry.js": always };
      await v.open();
      await v.page.waitForFunction(() => !!navigator.serviceWorker.controller, null, { timeout: 15000 });
      await v.open();
      say((await v.loads()) === 2 && !(await v.prompt(300)), "before the deploy: the worker answers, nothing to put right");
      v.e.behind = { [JOURNAL]: 2 };                       // the deploy lands; the worker tries twice
      await v.page.evaluate(() => sessionStorage.removeItem("e2e:old"));
      await v.open();
      say(await v.ranOld(), "the new page was handed the old journal.js through the worker");
      say(await v.drawn(), "nobody touched it, and the journal is on the screen");
      say((await v.loads()) === 4, `it loaded once more, and once only (${(await v.loads()) - 2} loads since the deploy)`);
      const kept = await v.page.evaluate(async (file) => {
        const out = [];
        for (const name of await caches.keys()) {
          for (const k of await (await caches.open(name)).keys()) {
            if (!k.url.includes(`/${file}?`)) continue;
            out.push(`${k.url.split("?")[1]} holds ${(await (await caches.match(k)).text()).split("\n")[0]}`);
          }
        }
        return out.join(", ");
      }, JOURNAL);
      say(kept === `v=${N} holds /* ${JOURNAL}?v=${N} */`, `the worker keeps the right file and only that (${kept || "nothing"})`);
      const n = v.e.askedFor(JOURNAL);
      await v.open();
      say((await v.drawn()) && v.e.askedFor(JOURNAL) === n, "the next visit is right, from the worker's copy");
      await v.close();
    },

    async "a copy the browser already keeps, and nothing on the page to notice"(say) {
      // What this change's own deploy can leave behind: the old telemetry.js, from
      // before it could tell, kept for a year beside the old journal.js.
      const v = await visitor("allow");
      v.e.behind = { [JOURNAL]: 1, "js/telemetry.js": 1 };
      v.e.old["js/telemetry.js"] = "/* as it was before 25 Dec 2026 */\n";
      await v.open();
      await v.page.waitForFunction(() => !!navigator.serviceWorker.controller, null, { timeout: 15000 });
      say((await v.ranOld()) && !(await v.page.evaluate(() => "__gbsErrors" in window)) && (await v.loads()) === 1, "the visit itself stays wrong");
      await v.page.evaluate(() => sessionStorage.removeItem("e2e:old"));
      await v.open();
      say((await v.drawn()) && !(await v.ranOld()) && (await v.page.evaluate(() => "__gbsErrors" in window)) && (await v.loads()) === 2,
        "from the next visit the worker asks past the browser's copies, and neither old file runs again");
      await v.close();
    },

    async "the other half: an old page handed a new script"(say) {
      const v = await visitor("block");
      v.e.behind = { "journal.html": 1 };
      await v.open();
      say(await v.page.waitForFunction(() => Number(sessionStorage.getItem("e2e:loads")) === 2, null, { timeout: 10000 }).then(() => true, () => false),
        "the page loads again to get its new half");
      await v.page.waitForTimeout(1500);
      const refs = await v.page.evaluate((f) => document.querySelector(`script[src^="${f}?"]`).getAttribute("src"), JOURNAL);
      say(refs === `${JOURNAL}?v=${N}` && (await v.drawn()) && (await v.loads()) === 2, `... once, and is the new page now (${refs}, ${await v.loads()} loads)`);
      await v.close();
    },

    async "a reload that lands on the old page"(say) {
      const v = await visitor("block");
      v.e.behind = { "journal.html": [0, 1], [JOURNAL]: [1] };   // new page + old script, then old page + new script
      await v.open();
      say((await v.prompt(10000)) && (await v.loads()) === 2, "once was not enough, and the prompt is there");
      await v.page.waitForTimeout(1000);
      say((await v.loads()) === 2, `it does not go round in circles (${await v.loads()} loads)`);
      say((await v.page.waitForFunction(() => Number(sessionStorage.getItem("e2e:loads")) === 3, null, { timeout: 10000 }).then(() => true, () => false)) &&
        (await v.drawn()) && !(await v.prompt(300)), "5 seconds after the first it loads again by itself, and the journal is on the screen");
      await v.page.waitForTimeout(1500);
      say((await v.loads()) === 3, "and that is the last time");
      await v.close();
    },

    async "a deploy that adds a file"(say) {
      const v = await visitor("block");
      v.e.old["js/fx.js"] = null;
      v.e.behind = { "js/fx.js": 2 };
      await v.open();
      say(await v.page.evaluate(() => typeof window.VivekFx === "undefined"), "the old site has no such file, so the new page is without it");
      say(await v.page.waitForFunction(() => typeof window.VivekFx === "object" && Number(sessionStorage.getItem("e2e:loads")) === 2, null, { timeout: 10000 })
        .then(() => true, () => false), "it is asked for again, and the page loads again with it");
      await v.close();
    },

    async "a page somebody is already using"(say) {
      const v = await visitor("block");
      v.e.behind = { [JOURNAL]: 3 };
      await v.open();
      await v.page.mouse.click(4, 400);
      say(await v.prompt(12000), "it offers the refresh");
      say((await v.loads()) === 1, "... and does not reload under them");
      await v.page.click("#gbs-update-nudge");
      say((await v.drawn()) && (await v.loads()) === 2, "one tap, and the journal is on the screen");
      await v.close();
    },

    async "a site that never has the file"(say) {
      const v = await visitor("block");
      v.e.behind = { [JOURNAL]: Infinity };
      await v.open();
      await v.page.waitForTimeout(5000);
      const n = v.e.askedFor(JOURNAL);
      say((await v.loads()) === 1 && !(await v.prompt(100)), `the page is left alone (${await v.loads()} load)`);
      say(n >= 3 && n <= 5, `... and asks less and less often (${n} times in 5 seconds, the page's own included)`);
      await v.close();
    },

    async "an ordinary visit"(say) {
      const v = await visitor("block");
      await v.open();
      say(await v.drawn(), "the journal is on the screen");
      await v.page.waitForTimeout(1000);
      const files = v.e.asked.filter((u) => /\?v=/.test(u));
      say(files.length > 10 && new Set(files).size === files.length, `the check costs no request: ${files.length} ?v= files, each asked for once`);
      say((await v.loads()) === 1 && !(await v.prompt(100)), "one load, no prompt");
      await v.close();
    },
  };

  try {
    // Side by side: each has its own browser context and its own edge.
    await Promise.all(Object.entries(flows).map(async ([name, run]) => {
      const lines = [];
      try { await run((ok, label) => lines.push([ok, `${name}: ${label}`])); }
      catch (err) { lines.push([false, `${name}: ${err.message.split("\n")[0]}`]); }
      for (const [ok, label] of lines) check(ok, label);
    }));
  } finally {
    await browser.close();
  }
  console.log(failures ? `\n${failures} changeover FAILURE(S)` : "\nAll changeover checks passed");
  process.exit(failures ? 1 : 0);
})();
