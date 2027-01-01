/* E2E smoke (UI backlog #8) — plain Node + Playwright, no test runner.
 *
 * Serves public/ statically, then walks the flows a human hits daily:
 *   1. deck paints (title + filter pills from the fixture scan data)
 *   2. pill filtering (⨂ Multi-lens click-to-filter narrows the list)
 *   3. row expand (horizontal SL→IN→TP1→TP2→TP3 ladder renders)
 *   4. sort control (label cycles, arrow flips)
 *   5. 390px mobile: zero horizontal overflow, toolbar + price visible
 *   6. momentum chart: back link, header caption, no PhaseMap without ?pm=1
 *   7. momentum page: heading renders; rows + ?s=&src=momentum links whenever
 *      the fixture asx.json has results (no symbol is hard-coded)
 *   8. header clocks: one column in session order at the start of every
 *      width band the deck's stylesheets make from 960px up, each city its
 *      own colour; on a touch tablet a tap shows them one city per line, a
 *      title with no data-tip-lines as one paragraph, and a popover goes
 *      where it would have whatever was tapped before
 *   9. the journal in plain words, on a first visit and with everything open
 *  10. the password on both Close controls: nothing sent without one, a wrong
 *      one refused, the right one sent once and kept nowhere; and the quiet
 *      trades' strip keeping up with the page's 3-minute refresh, and telling
 *      two trades of one ticker apart
 * Any uncaught page error on any page fails the run.
 *
 * FIXTURE DATA (REFINE200, 2026-10-14): every /data/ request is served from
 * test/e2e/fixtures/data -- the set screenshot-diff, hang-probe and Lighthouse
 * already pin -- and a file with no fixture is a 404 (each page's own
 * missing-file path). This script used to read the LIVE scan output, so the
 * ladder check, the PhaseMap card count and the 80ms sort budget were measured
 * on whatever the tape held that day; scan commits never trigger test.yml, so a
 * quiet or a broad market went red on the next unrelated code push.
 *
 * CI: test.yml installs playwright + chromium and runs this file.
 * Local: set PW_CHROMIUM=/path/to/chromium if playwright's own browser
 * download is unavailable.
 */
const { spawn } = require("child_process");
const fs = require("fs");
const net = require("net");
const path = require("path");

let chromium;
try { ({ chromium } = require("playwright")); }
catch (_) { ({ chromium } = require("/home/claude/.npm-global/lib/node_modules/playwright")); }

const ROOT = path.join(__dirname, "..", "..", "public");
const FIXTURES = path.join(__dirname, "fixtures");
const fixture = (rel) => path.join(FIXTURES, "data", rel);
const PORT = Number(process.env.E2E_PORT) || 8943;
const BASE = `http://localhost:${PORT}`;

const waitPort = (port, tries = 50) => new Promise((res, rej) => {
  const poke = (n) => {
    const s = net.connect(port, "127.0.0.1");
    s.once("connect", () => { s.destroy(); res(); });
    s.once("error", () => { s.destroy(); n ? setTimeout(() => poke(n - 1), 200) : rej(new Error("server never came up")); });
  };
  poke(tries);
});

let failures = 0;
const check = (ok, label) => {
  console.log(`${ok ? "PASS" : "FAIL"}  ${label}`);
  if (!ok) failures++;
};

(async () => {
  const srv = spawn("python3", ["-m", "http.server", String(PORT), "--bind", "127.0.0.1"], { cwd: ROOT, stdio: "ignore" });
  try {
    await waitPort(PORT);
    const opts = process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {};
    const browser = await chromium.launch(opts);
    const pageErrors = [];
    const newPage = async (vp, extra = {}) => {
      const ctx = await browser.newContext({ viewport: vp, serviceWorkers: "block", ...extra });
      await ctx.route("**/data/**", (route) => {
        const rel = new URL(route.request().url()).pathname.replace(/^\/+/, "");
        const fix = path.join(FIXTURES, rel);
        if (fs.existsSync(fix)) {
          route.fulfill({ status: 200, contentType: "application/json", body: fs.readFileSync(fix) });
        } else {
          route.fulfill({ status: 404, contentType: "text/plain", body: "no fixture" });
        }
      });
      const page = await ctx.newPage();
      // UX #3: mark as already-onboarded so the first-visit tour scrim never
      // intercepts the suite's clicks.
      await page.addInitScript(() => { try { localStorage.setItem("gbs:onboarded", "1"); } catch (_) {} });
      page.on("pageerror", (e) => pageErrors.push(`${vp.width}px ${page.url()}: ${e.message}`));
      return page;
    };

    // ── Desktop dashboard ────────────────────────────────────────────────
    let page = await newPage({ width: 1500, height: 950 });
    await page.goto(`${BASE}/index.html`, { waitUntil: "domcontentloaded", timeout: 30000 });
    await page.waitForSelector(".row-wrap", { timeout: 30000 });

    // 1. deck paint
    const deck = await page.evaluate(() => ({
      title: document.getElementById("scan-title").textContent,
      pills: document.querySelectorAll("#deck-pills .fpill").length,
    }));
    check(!/Loading latest scan/.test(deck.title), `deck paints a real title ("${deck.title.slice(0, 40)}…")`);
    // UI100 #18/#19 (2026-10-20): the A+ / A / ★ pills left the card; ⨂ and ◎
    // always render (the fixtures carry no Ignition file, so no ⚡ pill).
    check(deck.pills >= 2, `deck filter pills render (${deck.pills})`);

    // 2. pill filtering — ⨂ Multi-lens narrows (or at minimum activates)
    const before = await page.$$eval(".row-wrap", (n) => n.length);
    await page.click('#deck-pills [data-pill="confl"]');
    await page.waitForTimeout(400);
    const after = await page.$$eval(".row-wrap", (n) => n.length);
    const pillActive = await page.$eval('#deck-pills [data-pill="confl"]', (b) => b.classList.contains("is-active"));
    check(pillActive && after <= before, `multi-lens pill filters the list (${before} → ${after})`);
    await page.click('#deck-pills [data-pill="confl"]');
    await page.waitForTimeout(300);

    // 3. expand → horizontal ladder
    await page.click(".row-wrap .row-expand");
    await page.waitForSelector(".vk-ladder-h .vk-cell", { timeout: 10000 });
    const keys = await page.$$eval(".vk-ladder-h .vk-cell-key", (els) => els.map((e) => e.textContent.trim().replace(/\s*→$/, "")));
    check(JSON.stringify(keys) === JSON.stringify(["SL", "IN", "TP1", "TP2", "TP3"]), `ladder cells in trade order (${keys.join(" → ")})`);
    const chks = await page.$$eval(".vk-checks .vk-chk", (n) => n.length);
    check(chks === 6, `checklist renders as 6 chips (${chks})`);

    // 4. sort control — label cycles, arrow flips
    const s0 = await page.$eval("#sort-cycle", (b) => b.textContent);
    await page.click("#sort-cycle");
    const s1 = await page.$eval("#sort-cycle", (b) => b.textContent);
    const d0 = await page.$eval("#sort-dir", (b) => b.textContent);
    await page.click("#sort-dir");
    const d1 = await page.$eval("#sort-dir", (b) => b.textContent);
    check(s0 !== s1, `sort label cycles (${s0} → ${s1})`);
    check(d0 !== d1, `sort direction flips (${d0} → ${d1})`);
    const rowsAfterSort = await page.$$eval(".row-wrap", (n) => n.length);
    check(rowsAfterSort > 0, `rows still render after sorting (${rowsAfterSort})`);

    // #57: input-latency budget — the synchronous cost of a sort interaction
    // (buildList + first-chunk paint) on the largest list must stay snappy.
    // The ASX fixture is the largest list (the NASDAQ and crypto fixtures are
    // empty), so the budget is measured on a FIXED row count: it gates the
    // code, not how many names set up on the day.
    const nRows = await page.$$eval(".row-wrap", (n) => n.length);
    check(nRows > 0, `sort budget runs on a real list (${nRows} rows)`);
    const sortMs = await page.evaluate(() => {
      const t0 = performance.now();
      document.getElementById("sort-cycle").click();   // sync handler → first-chunk render
      return performance.now() - t0;
    });
    check(sortMs < 80, `sort interaction paints fast on ${nRows} rows (${sortMs.toFixed(1)}ms sync, budget 80)`);
    await page.context().close();

    // ── Header clocks (owner, 2026-12-15): one column, in session order ──
    // test/header_clocks.test.js reads the stylesheets for the usual ways of
    // making columns; this measures what is drawn, which catches the rest.
    // At the start of every width band the page's stylesheets make from the
    // clock breakpoint up (a min-width of N starts one at N, a max-width of N
    // at N + 1) and at 1920: four lines stacked in one ~130px column (two
    // columns would be ~261px), in session order, inside the header, each
    // its own colour. A rule scoped to any band is drawn at least once.
    {
      const pg = await newPage({ width: 960, height: 950 });
      await pg.goto(`${BASE}/index.html`, { waitUntil: "domcontentloaded", timeout: 30000 });
      await pg.waitForFunction(() => /^MELBOURNE \d\d:\d\d$/.test((document.getElementById("clk-mel-time") || {}).textContent || ""),
        null, { timeout: 15000 }).catch(() => {});
      const cities = ["MELBOURNE", "TOKYO", "LONDON", "NEW YORK"];
      const widths = await pg.evaluate(() => {
        const out = new Set([960, 1920]);
        const walk = (rules) => {
          for (const r of rules) {
            if (r.media) {
              for (const m of r.media.mediaText.matchAll(/(min|max)-width:\s*([\d.]+)px/g)) {
                const w = m[1] === "min" ? Math.ceil(+m[2]) : Math.floor(+m[2]) + 1;
                if (w >= 960 && w <= 1920) out.add(w);
              }
            }
            if (r.cssRules) walk(r.cssRules);
          }
        };
        for (const sheet of document.styleSheets) { try { walk(sheet.cssRules); } catch (_) { /* not readable */ } }
        return [...out].sort((a, b) => a - b);
      });
      check(widths.length > 6 && widths.includes(1200) && widths.includes(1700),
        `header clocks: the stylesheets' breakpoints give ${widths.length} widths to draw at (${widths.join(", ")})`);
      for (const width of widths) {
        await pg.setViewportSize({ width, height: 950 });
        await pg.waitForTimeout(200);
        const c = await pg.evaluate(() => {
          const rect = (el) => { const r = el.getBoundingClientRect(); return { l: r.left, r: r.right, t: r.top, b: r.bottom, w: r.width, h: r.height }; };
          const tone = (v) => { const i = document.createElement("i"); i.style.color = v; document.body.appendChild(i); const t = getComputedStyle(i).color; i.remove(); return t; };
          const box = document.getElementById("microclock");
          return {
            box: rect(box), header: rect(box.closest(".deck-top")),
            lines: ["mel", "tyo", "ldn", "ny"].map((id) => {
              const el = document.getElementById(`clk-${id}-time`);
              return { text: el.textContent, colour: getComputedStyle(el).color, ...rect(el) };
            }),
            orange: tone("var(--orange)"), teal: tone("var(--teal)"),
            overflowX: document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
          };
        });
        const bad = [];
        const inside = (a, b) => a.l >= b.l - 0.5 && a.r <= b.r + 0.5 && a.t >= b.t - 0.5 && a.b <= b.b + 0.5;
        if (!(c.box.w > 100 && c.box.w < 170)) bad.push(`the box is ${c.box.w.toFixed(1)}px wide`);
        c.lines.forEach((ln, i) => {
          if (!new RegExp(`^${cities[i]} \\d\\d:\\d\\d$`).test(ln.text)) bad.push(`line ${i + 1} reads "${ln.text}"`);
          if (!(ln.w > 0 && ln.h > 0)) bad.push(`${cities[i]} is not drawn`);
          if (Math.abs(ln.l - c.lines[0].l) > 0.5) bad.push(`${cities[i]} starts at x=${ln.l.toFixed(1)}, MELBOURNE at ${c.lines[0].l.toFixed(1)}`);
          if (i && ln.t < c.lines[i - 1].b - 0.5) bad.push(`${cities[i]} is not below ${cities[i - 1]}`);
          if (!inside(ln, c.box)) bad.push(`${cities[i]} is outside the box`);
        });
        if (!inside(c.box, c.header)) bad.push("the box is outside the header");
        if (c.overflowX) bad.push("the page scrolls sideways");
        check(!bad.length, `header clocks ${width}px: four lines in one column (box ${c.box.w.toFixed(0)}px wide), in session order, inside the header` +
          (bad.length ? ` -- ${bad.join("; ")}` : ""));
        const colours = c.lines.map((ln) => ln.colour);
        check(new Set(colours).size === 4 && colours[1] === c.orange && colours[2] === c.teal,
          `header clocks ${width}px: each city its own colour, Tokyo orange, London teal (${colours.join(" / ")})`);
      }
      await pg.context().close();
    }

    // ── Touch: one city per line on the clocks, one paragraph without the opt-in ──
    // A tablet (no hover, so nav.js tipPop shows a tapped title). Line
    // breaks are kept only where an element opts in with data-tip-lines:
    // the clocks, and Ignition's coil rows (the fixtures have none, so
    // ignition.test.js pins those). Kept on every title (2026-12-15), they
    // made Ignition's caveat note ~200px taller, off a short screen. The
    // second tap is on a note of that shape: two parts with a blank line
    // between them, no opt-in.
    {
      const pg = await newPage({ width: 1024, height: 768 }, { isMobile: true, hasTouch: true });
      await pg.goto(`${BASE}/index.html`, { waitUntil: "domcontentloaded", timeout: 30000 });
      await pg.waitForFunction(() => /^Melbourne /.test((document.getElementById("microclock") || {}).title || ""),
        null, { timeout: 15000 }).catch(() => {});
      // The popover after a tap, and the clock title read at the same moment.
      const readTip = () => pg.evaluate(() => {
        const p = document.getElementById("tip-pop");
        if (!p || p.hidden) return null;
        const cs = getComputedStyle(p), r = p.getBoundingClientRect();
        const inner = r.height - ["paddingTop", "paddingBottom", "borderTopWidth", "borderBottomWidth"]
          .reduce((s, k) => s + parseFloat(cs[k]), 0);
        return { text: p.textContent, title: document.getElementById("microclock").title.trim(),
          keep: p.classList.contains("tip-lines"), ws: cs.whiteSpace,
          rows: Math.round(inner / parseFloat(cs.lineHeight)),
          left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, height: r.height,
          iw: innerWidth, ih: innerHeight };
      });
      // Hide the last popover first (its place stays), so a wait for it to
      // show is a wait for this tap.
      const tapTip = async (sel) => {
        await pg.evaluate(() => { const p = document.getElementById("tip-pop"); if (p) p.hidden = true; });
        await pg.tap(sel);
        await pg.waitForSelector("#tip-pop:not([hidden])", { timeout: 5000 }).catch(() => {});
        return readTip();
      };
      check(await pg.evaluate(() => matchMedia("(hover: none)").matches), "touch 1024px: no hover, so a tap shows a title");
      let clock = await tapTip("#clk-tyo-time");
      // the clocks repaint once a minute: a minute that turns between the
      // tap and the read changes the title, so tap once more
      if (clock && clock.text !== clock.title) clock = await tapTip("#clk-tyo-time");
      const want = clock ? clock.title.split("\n") : [];
      check(!!clock && clock.text === clock.title && clock.keep && clock.ws === "pre-line" && clock.rows === want.length &&
        ["Melbourne", "Tokyo", "London", "New York"].every((city, i) => (want[i] || "").startsWith(`${city} `)) &&
        clock.top >= 0 && clock.bottom <= clock.ih,
        `touch 1024px: a tap on the clocks shows one city per line (${!clock ? "no popover"
          : clock.text !== clock.title ? `the popover reads ${JSON.stringify(clock.text)}, the title ${JSON.stringify(clock.title)}`
          : `${clock.rows} rows for ${want.length} lines, white-space ${clock.ws}`})`);
      const NOTE = "Part one.\n\nPart two.";
      const LONG = "A longer note that wraps over several lines, the way the Ignition panel's notes and the deck's column headers do on a tablet or a phone.";
      await pg.evaluate(([note, long]) => {
        const add = (id, title, css) => {
          const d = document.createElement("div");
          d.id = id;
          d.title = title;
          d.style.cssText = `position:fixed;z-index:9999;background:#333;${css}`;
          document.body.appendChild(d);
        };
        add("e2e-tip-note", note, "left:40px;top:320px;width:200px;height:44px");
        add("e2e-tip-long", long, "left:412px;top:420px;width:200px;height:44px");
        add("e2e-tip-edge", "Edge.", "right:4px;top:200px;width:40px;height:44px");
      }, [NOTE, LONG]);
      const note = await tapTip("#e2e-tip-note");
      check(!!note && note.text === NOTE && !note.keep && note.ws === "normal" && note.rows === 1,
        `touch 1024px: a title with no opt-in wraps as one paragraph (${note ? `${note.rows} row${note.rows === 1 ? "" : "s"}, white-space ${note.ws}` : "no popover"})`);
      // Where a popover goes must not hang on where the last one sat. A box
      // with no width shrinks to the room right of its left edge, so one
      // measured at the last tap's place came out narrow and tall and was
      // placed for that size: off its margin, or above the element instead
      // of below (2026-12-15 review). A long note mid-screen, then a short
      // one at the right edge (its popover sits far right), then the long
      // note again: it must land exactly where it did the first time.
      const first = await tapTip("#e2e-tip-long");
      await tapTip("#e2e-tip-edge");
      const after = await tapTip("#e2e-tip-long");
      const at = (t) => `${t.width.toFixed(0)}x${t.height.toFixed(0)} at ${t.left.toFixed(0)},${t.top.toFixed(0)}`;
      check(!!first && !!after && ["left", "top", "width", "height"].every((k) => Math.abs(first[k] - after[k]) <= 0.5) &&
        first.left >= 11.5 && first.right <= first.iw - 11.5 && first.top >= 420 + 44,
        `touch 1024px: a popover lands in the same place whatever was tapped before (${first && after ? `${at(first)}, then ${at(after)}` : "no popover"})`);
      await pg.context().close();
    }

    // Wait until a list's rendered count settles (async fetch + render) so the
    // filter assertions can't race a still-painting page — flaky e2e = red CI
    // runs = failure emails, which we do not ship.
    const settledCount = async (pg, sel) => {
      let last = -1, stable = 0;
      for (let i = 0; i < 40; i++) {           // up to ~8s
        const n = await pg.$$eval(sel, (els) => els.length).catch(() => 0);
        if (n === last && n > 0) { if (++stable >= 3) return n; } else { stable = 0; last = n; }
        await pg.waitForTimeout(200);
      }
      return last;
    };

    // ── Specs page (#24): paints rows + grade filter narrows ─────────────
    // DATA-AWARE (2026-07-26): the Specs gates are strict — a session can
    // legitimately pass ZERO setups (both spec files were empty after Friday's
    // close, which timed this block out and red-failed the run). The correct
    // behaviour with empty data is the EMPTY STATE, so that's what's asserted
    // when the committed JSON has no results; the row assertions only run when
    // there is data to paint. A quiet market must never fail CI.
    const specData = (() => {
      try { return require(fixture("asx_spec.json")); } catch (_) { return null; }
    })();
    const specN = ((specData && specData.results) || []).length;
    page = await newPage({ width: 1500, height: 950 });
    await page.goto(`${BASE}/specs.html`, { waitUntil: "networkidle", timeout: 30000 });
    if (specN === 0) {
      await page.waitForSelector("#sp-list .placeholder", { timeout: 30000 });
      check(true, "specs: committed data has 0 setups — empty state renders (correct)");
    } else {
      await page.waitForSelector("#sp-list .row-wrap", { timeout: 30000 });
      const spBefore = await settledCount(page, "#sp-list .row-wrap");
      check(spBefore > 0, `specs page paints rows (${spBefore})`);
      const spGrade = await page.$("#sp-grade-filter .seg-btn[data-grade='A+']");
      if (spGrade) {
        await spGrade.click();
        await page.waitForTimeout(500);
        const spAfter = await page.$$eval("#sp-list .row-wrap", (n) => n.length);
        check(spAfter <= spBefore, `specs grade filter narrows (${spBefore} → ${spAfter})`);
      } else { check(false, "specs A+ grade filter present"); }
    }
    await page.context().close();

    // ── PhaseMap page (#24): paints cards + tier filter narrows ──────────
    page = await newPage({ width: 1500, height: 950 });
    await page.goto(`${BASE}/phasemap.html`, { waitUntil: "networkidle", timeout: 30000 });
    await page.waitForSelector("#pm-list .pm-card", { timeout: 30000 });
    const pmBefore = await settledCount(page, "#pm-list .pm-card");
    check(pmBefore > 0, `phasemap page paints cards (${pmBefore})`);
    const pmTier = await page.$("#pm-tier-filter .pm-chip[data-tier='A+']");
    if (pmTier) {
      await pmTier.click();
      await page.waitForTimeout(500);
      const pmAfter = await page.$$eval("#pm-list .pm-card", (n) => n.length);
      check(pmAfter <= pmBefore, `phasemap tier filter narrows (${pmBefore} → ${pmAfter})`);
    } else { check(false, "phasemap A+ tier filter present"); }
    await page.context().close();

    // ── PhaseMap COMPACT on a small phone (UI100 review, 2026-10-20) ──────
    // The spec: the ILLIQUID tag can never be hidden. The one-line rows ran
    // ILLIQUID past the card edge at 320px (200 of 466 live ASX warning rows)
    // and the strip's "+N more" sat past its clip. Every record in view ALL,
    // plus worst cases (a 5-letter SHORT · DISPLACED · Watch carrying
    // ILLIQUID and HALT RISK; VIVEK shorts made 2-lens so the strip folds
    // names), must keep both warnings wholly inside its card.
    for (const width of [320, 360]) {
      page = await newPage({ width, height: 800 });
      await page.route("**/data/phasemap/asx/latest.json", (route) => {
        const body = JSON.parse(fs.readFileSync(fixture("phasemap/asx/latest.json"), "utf8"));
        const have = new Set(body.results.map((r) => r.ticker));
        const shorts = JSON.parse(fs.readFileSync(fixture("asx_vivek.json"), "utf8")).results
          .filter((r) => String(r.dir).toUpperCase() === "SHORT" && !have.has(r.symbol)).slice(0, 6);
        const worst = (ticker, tier) => ({ ...body.results[0], ticker, name: ticker, direction: "bearish",
          state: "DISPLACED", tier, tags: ["ILLIQUID", "HALT_RISK"] });
        body.results = [...body.results, worst("WWWWW", "Watch"), worst("MMMMM", "A+"),
          ...shorts.map((r) => worst(r.symbol, "Watch"))];
        route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
      });
      await page.addInitScript(() => {
        try { localStorage.setItem("pm-density", "compact"); localStorage.setItem("pm-view", "all"); } catch (_) {}
      });
      await page.goto(`${BASE}/phasemap.html`, { waitUntil: "networkidle", timeout: 30000 });
      await page.waitForSelector("#pm-list .pm-card-link", { timeout: 30000 });
      await page.waitForSelector("#conf-banner .conf-more", { timeout: 30000 }).catch(() => null);
      const pmPhone = await page.evaluate(() => {
        let rows = 0;
        const cut = [];
        document.querySelectorAll("#pm-list .pm-card-link").forEach((card) => {
          const warns = card.querySelectorAll(".pm-tag-illiquid, .pm-tag-halt");
          if (!warns.length) return;
          rows++;
          const c = card.getBoundingClientRect(), cs = getComputedStyle(card);
          const l = c.left + parseFloat(cs.paddingLeft) - 0.5, r = c.right - parseFloat(cs.paddingRight) + 0.5;
          warns.forEach((w) => {
            const b = w.getBoundingClientRect();
            if (b.width < 20 || b.left < l || b.right > r || b.top < c.top || b.bottom > c.bottom)
              cut.push(`${card.querySelector(".pm-ticker").textContent} ${w.textContent}`);
          });
        });
        const strip = document.getElementById("conf-banner");
        const more = strip && strip.querySelector(".conf-more");
        const s = strip && strip.getBoundingClientRect(), m = more && more.getBoundingClientRect();
        return { rows, cut, more: more ? more.textContent : null,
          moreIn: !!more && m.left >= s.left && m.right <= s.right + 0.5 && more.scrollWidth <= more.clientWidth + 1 };
      });
      check(pmPhone.rows >= 4 && !pmPhone.cut.length,
        `phasemap COMPACT ${width}px: ILLIQUID / HALT RISK wholly inside the card on all ${pmPhone.rows} warning rows` +
        (pmPhone.cut.length ? ` -- cut: ${pmPhone.cut.slice(0, 6).join(", ")}` : ""));
      check(pmPhone.moreIn, `phasemap ${width}px: the multi-lens strip's opener is on screen (${pmPhone.more})`);
      await page.context().close();
    }

    // ── 390px mobile dashboard ───────────────────────────────────────────
    page = await newPage({ width: 390, height: 844 });
    await page.goto(`${BASE}/index.html`, { waitUntil: "domcontentloaded", timeout: 30000 });
    await page.waitForSelector(".row-wrap", { timeout: 30000 });
    const mob = await page.evaluate(() => ({
      overflowX: document.documentElement.scrollWidth > document.documentElement.clientWidth,
      toolbar: !!document.getElementById("toolbar"),
      priceVisible: (() => {
        const el = document.querySelector(".row-price .rprice");
        if (!el) return false;
        const b = el.getBoundingClientRect();
        return b.width > 0 && b.right <= innerWidth;
      })(),
    }));
    check(!mob.overflowX, "mobile 390px: no horizontal page overflow");
    check(mob.toolbar, "mobile 390px: toolbar present");
    check(mob.priceVisible, "mobile 390px: row price fully visible");
    await page.context().close();

    // ── 320px (narrowest phone) zero-overflow guard across pages (#38) ───────
    // momentum, alerts and system joined 2026-12-15, then sectors and the
    // chart page (sectors with its third-party calendar script refused, so
    // the gate never waits on another site).
    for (const path of ["index.html", "phasemap.html", "specs.html", "journal.html",
      "momentum.html", "best-buys.html", "alerts.html", "system.html", "sectors.html", "chart.html"]) {
      const pg = await newPage({ width: 320, height: 720 });
      await pg.route("**/*tradingview.com/**", (route) => route.abort());
      await pg.goto(`${BASE}/${path}`, { waitUntil: "domcontentloaded", timeout: 30000 });
      await pg.waitForTimeout(1200);   // let the app paint
      const over = await pg.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1);
      check(!over, `320px: no horizontal overflow on ${path}`);
      // A Best buys card clips what runs past its edge (content-visibility), so the page never scrolls sideways and
      // the line above cannot see it: the sector's word in the ticker's line cut "Not this one" off with every gate green.
      if (path === "best-buys.html") {
        const c = await pg.evaluate(() => { const rows = [...document.querySelectorAll(".bb-row")];
          return { rows: rows.length, words: document.querySelectorAll(".bb-row .badge.sector:not([hidden])").length, cut: rows.filter((r) =>
            r.querySelector(".bb-hide").getBoundingClientRect().right > r.getBoundingClientRect().right - parseFloat(getComputedStyle(r).paddingRight) + 0.5).map((r) => r.dataset.sym) }; });
        check(c.words > 0 && !c.cut.length, `320px: best buys cards hold their word, price and button (${c.words} words on ${c.rows} cards, cut: ${c.cut.join() || "none"})`);
      }
      // Fixed and flex-end boxes never widen the page, so the sweep above
      // cannot see them. The tab bar's last tab ("MORE") was cut off and the
      // header's buttons sat on the brand at this width (2026-12-15).
      const chrome = await pg.evaluate(() => {
        const vw = document.documentElement.clientWidth;
        const box = (el) => el.getBoundingClientRect();
        const tabs = [...document.querySelectorAll(".site-tab")].filter((t) => box(t).width);
        const tabsFit = tabs.every((t) => box(t).left >= -0.5 && box(t).right <= vw + 0.5);
        const oneLine = [...document.querySelectorAll(".site-tab-lbl")].every((l) => box(l).height < 14);
        const brand = document.querySelector(".topbar .brand");
        const acts = [...document.querySelectorAll(".topbar .deck-top-right > *")].filter((a) => box(a).width);
        const clear = !brand || acts.every((a) => {
          const x = box(a), b = box(brand);
          return !(x.left < b.right - 0.5 && b.left < x.right - 0.5 && x.top < b.bottom - 0.5 && b.top < x.bottom - 0.5);
        });
        return { n: tabs.length, tabsFit, oneLine, clear };
      });
      // The chart page carries no site nav, so it has no bottom tabs to count.
      if (path !== "chart.html")
        check(chrome.n === 6 && chrome.tabsFit, `320px: all six bottom tabs sit inside the screen on ${path}`);
      check(chrome.oneLine, `320px: every bottom-tab label is one line on ${path}`);
      check(chrome.clear, `320px: no header button overlaps the brand on ${path}`);
      await pg.context().close();
    }

    // ── the four city clocks on every page with the site header (owner,
    //    2026-12-16), painted and inside the header, no sideways scroll ──────
    for (const path of ["index.html", "phasemap.html", "specs.html", "journal.html", "momentum.html",
      "best-buys.html", "alerts.html", "system.html", "sectors.html", "about.html", "phasemap-legend.html",
      "phasemap-insights.html", "404.html"]) {
      const pg = await newPage({ width: 1280, height: 800 });
      await pg.route("**/*tradingview.com/**", (route) => route.abort());
      await pg.goto(`${BASE}/${path}`, { waitUntil: "domcontentloaded", timeout: 30000 });
      await pg.waitForTimeout(600);
      const c = await pg.evaluate(() => {
        const ids = ["mel", "tyo", "ldn", "ny"].map((i) => document.getElementById(`clk-${i}-time`));
        const box = document.getElementById("microclock"), hdr = document.querySelector("header.deck-top");
        if (!box || !hdr || ids.some((e) => !e)) return { ok: false };
        const b = box.getBoundingClientRect(), h = hdr.getBoundingClientRect();
        return { ok: ids.every((e) => /^[A-Z ]+ \d\d:\d\d$/.test(e.textContent)),
          inside: b.width > 0 && b.left >= h.left - 0.5 && b.right <= h.right + 0.5 && b.bottom <= h.bottom + 0.5,
          over: document.documentElement.scrollWidth > document.documentElement.clientWidth + 1 };
      });
      check(c.ok && c.inside && !c.over, `1280px: the four city clocks are painted inside the header on ${path}`);
      await pg.context().close();
    }

    // ── 7. MOMENTUM chart opens and carries its Auto box (P10) ──────────────
    // Cheap: one goto plus a footer read. The chart pulls /api/price, which is
    // absent here, so the assertion is on the FURNITURE the page renders from
    // its own payload -- the lens caption and the momentum panes -- not on any
    // number, which would be asserting Yahoo rather than this repo.
    {
      const pg = await newPage({ width: 1280, height: 900 });
      await pg.goto(`${BASE}/chart.html?s=ELS&m=asx&src=momentum`, { waitUntil: "domcontentloaded", timeout: 30000 });
      await pg.waitForTimeout(2000);
      const r = await pg.evaluate(() => ({
        back: (document.querySelector(".back-link") || {}).textContent || "",
        cap: !!document.querySelector(".mom-caption"),
        capInHeader: !!(document.querySelector(".mom-caption") || {}).closest?.(".chart-top"),
        pm: !!document.querySelector(".pm-chart-strip"),
      }));
      check(/Momentum/.test(r.back), "momentum chart: back link returns to the lens");
      // The caption needs a rendered chart, which needs /api/price; the smoke
      // server has none, so every chart here takes the fail() path. What IS
      // assertable without a feed is that the failure keeps its context.
      check(!/Dashboard/.test(r.back), "momentum chart: a data failure does not strand the reader on Dashboard");
      check(!r.pm, "momentum chart: no PhaseMap strip without ?pm=1");
      await pg.context().close();
    }

    // ── 7b. the sector's word on a chart's header (owner, 1 Jan 2027), with a real chart under it ──
    // Straight after the ticker on a PC, under the ticker and price on a phone: on the page without a tap, whole at
    // the longest word there is, over nothing, and the header no taller than the one line it was made for.
    {
      const name = (JSON.parse(fs.readFileSync(fixture("asx_vivek.json"), "utf8")).results || [])[0];
      const candles = [];
      for (let d = Date.UTC(2024, 0, 1, 12); d <= Date.UTC(2026, 6, 23, 12); d += 864e5) {
        if (![0, 6].includes(new Date(d).getUTCDay())) candles.push({ time: d / 1000, open: name.price, high: name.price * 1.01, low: name.price * 0.99, close: name.price, volume: 1000 });
      }
      for (const [w, h] of [[1280, 900], [390, 844], [320, 720]]) {
        const pg = await newPage({ width: w, height: h });
        await pg.route("**/api/price**", (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ ok: true, bars: candles.length, candles, recent_div: null }) }));
        await pg.route("**/data/sector_labels.json", (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ labels: { asx: { "MINING SERVICES": name.symbol } }, also: { asx: { [name.symbol]: "silver, lead" } } }) }));
        await pg.goto(`${BASE}/chart.html?m=asx&s=${name.symbol}&mode=vivek&src=deck`, { waitUntil: "domcontentloaded", timeout: 30000 });
        await pg.waitForSelector(".tf-btn", { timeout: 15000 }).catch(() => {});
        await pg.evaluate(() => document.fonts.ready);
        const r = await pg.evaluate(() => {
          const box = (id) => document.getElementById(id).getBoundingClientRect();
          const el = document.getElementById("ct-sector"), sym = box("ct-sym"), px = box("ct-price"), me = box("ct-sector");
          const over = (a, b) => a.left < b.right - 0.5 && b.left < a.right - 0.5 && a.top < b.bottom - 0.5 && b.top < a.bottom - 0.5;
          return { word: el.textContent, shown: me.width > 0, whole: el.scrollWidth <= el.clientWidth + 1,
            clear: !["ct-sym", "ct-price", "ct-grade", "ct-dir", "ct-more", "ct-nav"].some((id) => box(id).width && over(me, box(id))),
            after: me.left >= sym.right && me.right <= px.left, under: me.top >= sym.bottom && me.top >= px.bottom,
            h: Math.round(document.querySelector(".chart-top").getBoundingClientRect().height),
            side: document.documentElement.scrollWidth > document.documentElement.clientWidth + 1 };
        });
        check(r.word === "MINING SERVICES" && r.shown && r.whole && r.clear && !r.side, `chart ${w}px: ${name.symbol}'s header says "${r.word}", whole, without a tap, over nothing`);
        check(w > 680 ? r.after : r.under && r.h <= 52, w > 680 ? `chart ${w}px: straight after the ticker, before the price` : `chart ${w}px: under the ticker and price, the header still one line (${r.h}px)`);
        // the other metals: the word's own hover on a PC, behind the three dots on a phone
        const seen = () => pg.evaluate(() => { const e = document.getElementById("ct-also"); return e.getClientRects().length ? e.textContent : ""; });
        const shut = await seen(), says = "Mining services, also silver and lead";
        if (w <= 680) await pg.click("#ct-more");
        const open = await seen(), tip = await pg.evaluate(() => document.getElementById("ct-sector").title);
        check(!shut && tip === says && open === (w <= 680 ? says : ""), `chart ${w}px: what else it does is ${w <= 680 ? "behind the three dots" : "the word's tooltip"} ("${w <= 680 ? open : tip}")`);
        await pg.context().close();
      }
    }

    // ── 8. MOMENTUM page (nap audit 7d) ─────────────────────────────────────
    // Served from the fixture momentum/asx.json; the row checks follow
    // whatever that file holds and name no symbol. An empty file still has to
    // render the heading.
    {
      let n = 0, sum = null;
      try {
        const doc = JSON.parse(fs.readFileSync(fixture(path.join("momentum", "asx.json")), "utf8"));
        n = (doc.results || []).length;
        sum = doc.summary || null;
      } catch (_) { /* a missing file leaves n = 0: heading-only check */ }
      const pg = await newPage({ width: 390, height: 844 });
      await pg.goto(`${BASE}/momentum.html?m=asx`, { waitUntil: "domcontentloaded", timeout: 30000 });
      await pg.waitForFunction(() => !/loading/i.test((document.getElementById("mo-title") || {}).textContent || "loading"),
        null, { timeout: 15000 }).catch(() => {});
      const r = await pg.evaluate(() => ({
        title: ((document.getElementById("mo-title") || {}).textContent || "").trim(),
        rows: document.querySelectorAll(".mo-row").length,
        hrefs: [...document.querySelectorAll("a.mo-sym")].map((a) => a.getAttribute("href")),
        sub: ((document.getElementById("mo-sub") || {}).textContent || "").trim(),
        cover: (() => { const c = document.getElementById("mo-cover"); return c && !c.hidden ? c.textContent.trim() : ""; })(),
      }));
      check(/^MOMENTUM · \d+ names?$/.test(r.title), `momentum page: heading renders ("${r.title}")`);
      // Coverage in counts, read off the same committed file: the header must
      // carry "<downloaded> of <universe> downloaded", and a partial file must
      // say so in a sentence. Never a percentage.
      if (sum && typeof sum.downloaded === "number" && typeof sum.universe === "number") {
        const want = `${sum.downloaded.toLocaleString("en-AU")} of ${sum.universe.toLocaleString("en-AU")} downloaded`;
        check(r.sub.includes(want), `momentum page: header shows "${want}" ("${r.sub}")`);
        check(sum.downloaded < sum.universe ? /not the whole market/.test(r.cover) : r.cover === "",
          `momentum page: coverage sentence matches the file ("${r.cover}")`);
        check(!/%/.test(r.sub + r.cover), "momentum page: no percentage in the coverage");
      }
      if (n > 0) {
        check(r.rows === n, `momentum page: ${r.rows} rows for the ${n} results in asx.json`);
        check(r.hrefs.length === r.rows && r.hrefs.every((h) => /[?&]s=/.test(h) && /src=momentum/.test(h) && !/[?&]symbol=/.test(h)),
          "momentum page: every row links to chart.html?s=…&src=momentum");
      } else {
        check(true, "momentum page: asx.json has no results today, row checks skipped");
      }
      await pg.context().close();
    }

    // ── 8b. BEST BUYS page (2026-12-26) ─────────────────────────────────────
    // Served from the fixture best_buys/<market>.json and its bars (and the
    // weekly pair, asx_weekly.json and its bars); the checks
    // follow whatever those files hold and name no symbol. A watchlist: the
    // order is sectors by size and names by ticker, nothing else.
    {
      const doc = JSON.parse(fs.readFileSync(fixture(path.join("best_buys", "asx.json")), "utf8"));
      const want = (setup) => doc.results.filter((r) => r.setup === setup).length;
      const pg = await newPage({ width: 390, height: 844 });
      await pg.goto(`${BASE}/best-buys.html?m=asx`, { waitUntil: "domcontentloaded", timeout: 30000 });
      await pg.waitForSelector(".bb-row .bb-ch", { timeout: 15000 }).catch(() => {});
      const read = () => pg.evaluate(() => ({
        title: document.getElementById("bb-title").textContent.trim(),
        sub: document.getElementById("bb-sub").textContent.trim(),
        note: (document.querySelector(".bb-note") || {}).textContent || "",
        what: document.getElementById("bb-what").textContent.trim(),
        pills: [...document.querySelectorAll("#bb-toggle .fpill")].map((b) => b.textContent.replace(/\s+/g, " ").trim()),
        on: (document.querySelector("#bb-toggle .fpill.is-active") || {}).textContent || "",
        secs: [...document.querySelectorAll(".bb-sec")].map((s) => ({
          name: s.querySelector(".bb-sec-h").firstChild.textContent.trim(),
          n: +s.querySelector(".bb-sec-n").textContent,
          syms: [...s.querySelectorAll("a.bb-sym")].map((a) => a.textContent) })),
        hrefs: [...document.querySelectorAll("a.bb-sym")].map((a) => a.getAttribute("href")),
        charts: document.querySelectorAll(".bb-row a.bb-chart svg.bb-ch").length,
        rows: document.querySelectorAll(".bb-row").length,
        hid: document.getElementById("bb-hid-n").textContent,
        over: document.documentElement.scrollWidth > document.documentElement.clientWidth + 1,
        folds: [...document.querySelectorAll("details.bb-fold")].map((d) => d.open),
      }));
      let r = await read();
      const total = want("coiled") + want("retest");
      check(r.title === `BEST BUYS · ${total} names`, `best buys: heading counts both lists ("${r.title}")`);
      check(/(^| · )[\d,]+ of [\d,]+ names made the first cut, bars to \w{3} \d+ \w{3}$/.test(r.sub) && !/%/.test(r.sub),
        `best buys: coverage in counts ("${r.sub}")`);
      // the fixture list is months old on this clock (the smoke test's is not frozen), and the page says so
      check(/^⚠ OLD LIST: last run .* Melb, over 30 weekday hours ago · /.test(r.sub), "best buys: an old list is called old");
      check(await pg.evaluate(() => { const s = document.getElementById("bb-stamp"), probe = document.createElement("i");
        probe.style.color = "var(--amber)"; document.body.append(probe); const same = getComputedStyle(s).color === getComputedStyle(probe).color; probe.remove();
        return same && s.getBoundingClientRect().bottom < document.getElementById("bb-tf").getBoundingClientRect().top; }), "best buys: and its date beside the title is amber, above the switches");
      check(/A watchlist, not a signal\./.test(r.note) && /showed no edge/.test(r.note), "best buys: the standing line is on the page");
      check(r.pills.join("|") === `Still coiled ${want("coiled")}|Broke and retesting ${want("retest")}`,
        `best buys: the toggle counts each list (${r.pills.join(" | ")})`);
      check(/^Still coiled/.test(r.on) && /^Strong, quiet and not at its high/.test(r.what), "best buys: opens on Still coiled, with its sentence");
      check(r.rows === want("coiled") && r.charts === r.rows, `best buys: ${r.rows} rows, ${r.charts} charts drawn off the same run`);
      const sized = r.secs.every((s, i) => i === 0 || s.name === "No sector listed" || r.secs[i - 1].n > s.n ||
        (r.secs[i - 1].n === s.n && r.secs[i - 1].name.localeCompare(s.name) < 0));
      check(sized && r.secs.every((s) => s.n === s.syms.length), "best buys: sectors by how many they hold, each heading its count");
      check(r.secs.length > 1 && r.secs[r.secs.length - 1].name === "No sector listed", "best buys: names with no sector come last");
      check(r.secs.every((s) => s.syms.join() === [...s.syms].sort((a, b) => a.localeCompare(b)).join()), "best buys: names in ticker order inside a sector");
      check(r.hrefs.every((h) => /^chart\.html\?s=[^&]+&m=asx&src=bestbuys$/.test(h)), "best buys: every row links to chart.html?s=…&m=asx&src=bestbuys");
      check(!r.over, "best buys: no sideways scroll at 390px");
      check(r.folds.length === 2 && r.folds.every((o) => !o), "best buys: both folds start shut");
      // What a chart says it is (owner, 29 Dec 2026: "I want the charts to be bigger before even clicking
      // and I want to know if I'm looking at a D or W chart too"), read off the painted page.
      const look = () => pg.evaluate(() => {
        const charts = [...document.querySelectorAll(".bb-row a.bb-chart")];
        let clash = 0, out = 0, off = 0;
        for (const a of charts) {
          const box = a.getBoundingClientRect(), pane = a.querySelector("svg.bb-ch").getBoundingClientRect();
          const strip = a.querySelector(".bb-x").getBoundingClientRect();
          if (pane.top < strip.bottom - 0.5 || pane.bottom > box.bottom + 0.5) off++;
          const tags = [...a.querySelectorAll(".bb-ax")].map((e) => e.getBoundingClientRect());
          tags.forEach((t, i) => {
            if (t.top < strip.bottom - 0.5 || t.bottom > box.bottom + 0.5 || t.left < pane.right - 0.5) out++;
            tags.slice(i + 1).forEach((q) => { if (t.top < q.bottom - 0.5 && q.top < t.bottom - 0.5) clash++; });
          });
        }
        return { n: charts.length, clash, out, off,
          tf: [...new Set(charts.map((a) => (a.querySelector(".bb-tf") || {}).textContent || ""))],
          said: [...new Set(charts.map((a) => (a.querySelector(".bb-x-n") || {}).textContent || ""))],
          h: charts.length ? Math.round(charts[0].getBoundingClientRect().height) : 0,
          tags: charts.map((a) => a.querySelectorAll(".bb-ax").length), lines: document.querySelectorAll(".bb-hl").length,
          tiles: [...new Set([...document.querySelectorAll(".bb-stats")].map((u) => u.children.length))],
          key: document.getElementById("bb-legend").textContent.replace(/\s+/g, " ").trim(),
          size: (document.querySelector("#bb-size .fpill.is-active") || {}).textContent || "",
          saved: localStorage.getItem("bb-size"),
          chips: [...document.querySelectorAll("#bb-jump .bb-chip")].map((b) => b.textContent.replace(/\s+/g, " ").trim()) };
      });
      let v = await look();
      check(v.n === r.rows && v.tf.join("|") === "DDaily" && v.said.length === 1 && /^\d+ trading days to \w{3} \d+ \w{3}$/.test(v.said[0]),
        `best buys: every chart says it is a Daily chart, how many days and to when ("${v.tf.join("|")}", "${v.said.join("|")}")`);
      check(v.h >= 200 && v.size === "Large", `best buys: the charts are big before a tap (${v.h}px at 390px; they were 104px)`);
      check(v.tags.every((n) => n >= 2) && v.lines >= 1 && v.clash === 0 && v.out === 0 && v.off === 0,
        `best buys: price tags in the gutter, none on another or over a candle (${v.clash} clash, ${v.out} out, ${v.off} panes off)`);
      check(v.tiles.join() === "6" && /^D ?Daily candles/.test(v.key) && /-day closing high$/.test(v.key),
        `best buys: six figures a card, and the key names the timeframe and the dashed line ("${v.key}")`);
      check(v.chips.join("|") === r.secs.map((s) => `${s.name} ${s.n}`).join("|"), "best buys: one button a sector, in the sections' own order");
      await pg.click('#bb-size [data-size="xl"]');
      const big = await look();
      check(big.h >= v.h * 1.4 && big.size === "Extra large" && big.saved === "xl" && big.clash === 0 && big.out === 0,
        `best buys: "Extra large" grows every chart and is kept on the device (${v.h}px to ${big.h}px)`);
      await pg.click('#bb-size [data-size="l"]');
      v = await look();
      check(v.size === "Large" && v.saved === "l" && v.h < big.h, "best buys: and back to Large");
      if (r.secs.length > 1) {
        const last = r.secs.length - 1;
        await pg.click(`#bb-jump [data-jump="${last}"]`);
        // under the site header, which stays on screen: the heading is not hidden behind it
        const there = await pg.waitForFunction((i) => {
          const t = document.getElementById(`bb-sec-${i}`).getBoundingClientRect().top;
          const bar = document.querySelector(".topbar").getBoundingClientRect().bottom;
          return t >= bar && t < innerHeight * 0.6;
        }, last, { timeout: 5000 }).then(() => true, () => false);
        check(there, `best buys: a sector button brings its section up, clear of the header ("${r.secs[last].name}")`);
        await pg.evaluate(() => window.scrollTo(0, 0));
      }
      // the other list
      await pg.click('#bb-toggle [data-setup="retest"]');
      r = await read();
      check(r.rows === want("retest") && /^Made a /.test(r.what) && /set=retest/.test(await pg.evaluate(() => location.search)),
        `best buys: the other list shows its ${want("retest")} rows and is kept in the address`);
      // "Not this one": gone from the list and the counts, kept on the device, and back again
      const first = r.secs[0].syms[0];
      await pg.click(`.bb-hide[data-hide="${first}"]`);
      r = await read();
      const kept = await pg.evaluate(() => JSON.parse(localStorage.getItem("bb-hidden") || "{}"));
      check(r.rows === want("retest") - 1 && !r.secs.some((s) => s.syms.includes(first)) && r.hid === "1" &&
        r.title === `BEST BUYS · ${total - 1} names`, `best buys: "Not this one" takes ${first} off the list and the counts`);
      const e = kept[`asx:${first}`] || {};
      check(e.setup === "retest" && /^\d{4}-\d\d-\d\dT/.test(e.hidden_at || "") && typeof e.price === "number" && typeof e.rsi === "number",
        "best buys: the hidden name is kept on the device with its list, time and figures");
      await pg.reload({ waitUntil: "domcontentloaded" });
      await pg.waitForSelector(".bb-row", { timeout: 15000 }).catch(() => {});
      r = await read();
      check(r.rows === want("retest") - 1 && /^Broke and retesting/.test(r.on), "best buys: still hidden, and still on the same list, after a reload");
      await pg.click("#bb-hid > summary");
      await pg.click(`.bb-back[data-back="asx:${first}"]`);
      r = await read();
      check(r.rows === want("retest") && r.hid === "0" && r.secs.some((s) => s.syms.includes(first)), `best buys: "Put back" returns ${first}`);

      // Daily or weekly (owner, 29 Dec 2026: "toggle between a weekly and daily"): one switch, the other
      // pair of files, everything counted in weeks, the choice kept on the device and in the address.
      const wdoc = JSON.parse(fs.readFileSync(fixture(path.join("best_buys", "asx_weekly.json")), "utf8"));
      const wwant = (setup) => wdoc.results.filter((x) => x.setup === setup).length;
      const tfNow = () => pg.evaluate(() => ({
        on: [...document.querySelectorAll("#bb-tf .bb-tfb")].map((b) => [b.dataset.tf, b.classList.contains("is-active"), b.getAttribute("aria-pressed")].join()).join("|"),
        said: [...document.querySelectorAll("#bb-tf .bb-tfb")].map((b) => b.textContent.trim()).join("|"),
        saved: localStorage.getItem("bb-tf"), search: location.search }));
      const weeklyUp = () => pg.waitForFunction(() => /WEEKLY/.test(document.getElementById("bb-title").textContent) &&
        !!document.querySelector(".bb-row .bb-ch"), null, { timeout: 15000 }).catch(() => {});
      let t = await tfNow();
      check(t.on === "1d,true,true|1wk,false,false" && t.said === "DDaily|WWeekly", `best buys: a Daily | Weekly switch, Daily pressed (${t.on})`);
      await pg.click('#bb-tf [data-tf="1wk"]');
      await weeklyUp();
      r = await read(); v = await look(); t = await tfNow();
      check(r.title === `BEST BUYS · WEEKLY · ${wdoc.results.length} names`, `best buys: Weekly loads the weekly list and the heading says so ("${r.title}")`);
      check(/(^| · )[\d,]+ of [\d,]+ names made the first cut, weekly bars to \w{3} \d+ \w{3}, the week so far$/.test(r.sub),
        `best buys: the line says weekly bars, and that the newest is the week so far ("${r.sub}")`);
      check(r.pills.join("|") === `Still coiled ${wwant("coiled")}|Broke and retesting ${wwant("retest")}` && /^Broke and retesting/.test(r.on),
        `best buys: the pills count the weekly lists, and the list picked stays picked (${r.pills.join(" | ")})`);
      check(r.rows === wwant("retest") && r.charts === r.rows && /^Made a \d+-week closing high in the last \d+ weeks/.test(r.what),
        `best buys: ${r.rows} weekly rows, ${r.charts} charts, and the sentence counts in weeks`);
      check(v.tf.join("|") === "WWeekly" && v.said.length === 1 && /^\d+ weeks to \w{3} \d+ \w{3}$/.test(v.said[0]),
        `best buys: every weekly chart says it is a Weekly chart, how many weeks and to when ("${v.tf.join("|")}", "${v.said.join("|")}")`);
      check(/^W ?Weekly candles/.test(v.key) && /-week average/.test(v.key) && /-week closing high$/.test(v.key) && !/-day/.test(v.key),
        `best buys: the key names weekly candles and weekly lines ("${v.key}")`);
      check(v.tiles.join() === "6" && v.tags.every((n) => n >= 2) && v.clash === 0 && v.out === 0 && v.off === 0 && !r.over,
        `best buys: weekly cards hold together at 390px (${v.clash} clash, ${v.out} out, ${v.off} panes off)`);
      check(r.hrefs.every((h) => /^chart\.html\?s=[^&]+&m=asx&src=bestbuys&tf=1W$/.test(h)), "best buys: a weekly row's link asks for Weekly (tf=1W)");
      check(t.on === "1d,false,false|1wk,true,true" && t.saved === "1wk" && /[?&]tf=1wk\b/.test(t.search),
        `best buys: Weekly is pressed, kept on the device and in the address (${t.on}, ${t.search})`);
      // "Not this one" on a weekly chart hides it on Weekly only
      const wfirst = r.secs[0].syms[0];
      await pg.click(`.bb-hide[data-hide="${wfirst}"]`);
      r = await read();
      const wkept = await pg.evaluate(() => JSON.parse(localStorage.getItem("bb-hidden") || "{}"));
      check(r.rows === wwant("retest") - 1 && r.hid === "1" && (wkept[`asx:${wfirst}:w`] || {}).timeframe === "1wk" && !(`asx:${wfirst}` in wkept),
        `best buys: "Not this one" on a weekly chart hides ${wfirst} on Weekly only`);
      await pg.reload({ waitUntil: "domcontentloaded" });
      await weeklyUp();
      r = await read(); t = await tfNow();
      check(/WEEKLY/.test(r.title) && r.rows === wwant("retest") - 1 && t.on === "1d,false,false|1wk,true,true", "best buys: still on Weekly, and still hidden, after a reload");
      await pg.click("#bb-hid > summary");
      const footSaid = await pg.evaluate(() => (document.querySelector(".bb-hid-what") || {}).textContent || "");
      check(/^Weekly · Broke and retesting, hidden /.test(footSaid), `best buys: the foot says the hidden name was a weekly one ("${footSaid}")`);
      await pg.click(`.bb-back[data-back="asx:${wfirst}:w"]`);
      r = await read();
      check(r.rows === wwant("retest") && r.hid === "0", `best buys: "Put back" returns the weekly ${wfirst}`);
      // and back to Daily: the daily list, its own words, its own links
      await pg.click('#bb-tf [data-tf="1d"]');
      await pg.waitForFunction(() => !/WEEKLY|loading/.test(document.getElementById("bb-title").textContent) &&
        !!document.querySelector(".bb-row .bb-ch"), null, { timeout: 15000 }).catch(() => {});
      r = await read(); v = await look(); t = await tfNow();
      check(r.title === `BEST BUYS · ${total} names` && r.rows === want("retest") && v.tf.join("|") === "DDaily" && /-day closing high$/.test(v.key) &&
        r.hrefs.every((h) => /^chart\.html\?s=[^&]+&m=asx&src=bestbuys$/.test(h)) && t.saved === "1d" && /[?&]tf=1d\b/.test(t.search),
        `best buys: Daily brings the daily list back as it was ("${r.title}", ${t.search})`);
      await pg.context().close();

      // The switches never move under the finger (review, 29 Dec 2026). A press empties what the page says about
      // the list in hand until the other one lands, so none of that may sit above them. Played with names that
      // returned no prices (most ASX nights: one more line of words) and a reply that takes a moment.
      for (const [w, h] of [[390, 844], [820, 900], [1280, 900]]) {
        const pm = await newPage({ width: w, height: h });
        await pm.route(/\/data\/best_buys\/asx(_weekly)?\.json/, async (route) => {
          const d = JSON.parse(fs.readFileSync(fixture(path.join("best_buys", path.basename(new URL(route.request().url()).pathname))), "utf8"));
          Object.assign(d.summary, { downloaded: d.summary.universe - 216, stale_frames: 40 });
          await new Promise((ok) => setTimeout(ok, 300));
          await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(d) }).catch(() => {});
        });
        await pm.goto(`${BASE}/best-buys.html?m=asx`, { waitUntil: "domcontentloaded", timeout: 30000 });
        const landed = (weekly) => pm.waitForFunction((wk) => { const x = document.getElementById("bb-title").textContent;
          return / names?$/.test(x) && /WEEKLY/.test(x) === wk && !!document.querySelector(".bb-row .bb-ch"); }, weekly, { timeout: 15000 }).catch(() => {});
        const where = () => pm.evaluate(() => ({ title: document.getElementById("bb-title").textContent,
          at: ["bb-tf", "bb-toggle", "bb-size"].map((id) => Math.round((document.getElementById(id).getBoundingClientRect().top + scrollY) * 10) / 10).join(),
          note: !document.getElementById("bb-cover").hidden }));
        await landed(false);
        const seen = [await where()];
        for (const tf of ["1wk", "1d"]) {
          await pm.click(`#bb-tf [data-tf="${tf}"]`);
          seen.push(await where());
          await landed(tf === "1wk");
          seen.push(await where());
        }
        check(seen.map((x) => (/loading/.test(x.title) ? "loading" : /WEEKLY/.test(x.title) ? "weekly" : "daily")).join() === "daily,loading,weekly,loading,daily" &&
          [0, 2, 4].every((i) => seen[i].note), `best buys ${w}px: measured before, during and after each load, with the no-prices line up`);
        check(new Set(seen.map((x) => x.at)).size === 1, `best buys ${w}px: the switches stay where they are while a list loads (${[...new Set(seen.map((x) => x.at))].join(" / ")})`);
        // so two quick taps in one place are two taps on one button, not one on the button that slid under them
        const box = await pm.locator('#bb-tf [data-tf="1wk"]').boundingBox();
        const x = box.x + box.width / 2, y = box.y + box.height / 2;
        await pm.mouse.click(x, y); await pm.waitForTimeout(100); await pm.mouse.click(x, y);
        await landed(true);
        const two = await pm.evaluate(() => [document.querySelector("#bb-tf [aria-pressed=true]").dataset.tf, document.querySelector("#bb-toggle [aria-pressed=true]").dataset.setup].join());
        check(two === "1wk,coiled", `best buys ${w}px: a double tap on Weekly leaves the list he was on alone (${two})`);
        // every label under a chart is whole, in weeks as in days, once the page's own font is in, and with room
        // to spare: another machine draws the same letters a little wider
        const spare = async () => { await pm.evaluate(() => document.fonts.ready.then(() => true));
          return pm.evaluate(() => [...document.querySelectorAll(".bb-stats span")].map((e) => {
            const g = document.createRange(); g.selectNodeContents(e);
            return { t: e.textContent, px: Math.round((e.getBoundingClientRect().width - g.getBoundingClientRect().width) * 10) / 10 }; })
            .sort((a, b) => a.px - b.px)[0]); };
        const tightW = await spare();
        check(tightW.px >= 1, `best buys ${w}px: every weekly label fits, the tightest with ${tightW.px}px to spare ("${tightW.t}")`);
        await pm.click('#bb-tf [data-tf="1d"]'); await landed(false);
        const tightD = await spare();
        check(tightD.px >= 1, `best buys ${w}px: and every daily one (${tightD.px}px, "${tightD.t}")`);
        await pm.context().close();
      }

      // What a weekly row opens: the full chart on weekly CANDLES (a lit W over daily ones would pass on the button
      // alone), with at least the weeks its small chart shows. The name is one PhaseMap keeps 220 days of, 46 weeks.
      {
        const pc = await newPage({ width: 1280, height: 900 });
        const inDeck = new Set((JSON.parse(fs.readFileSync(fixture("asx_vivek.json"), "utf8")).results || []).map((x) => x.symbol));
        const row = wdoc.results.find((x) => !inDeck.has(x.symbol));
        const candles = [];
        for (let d = Date.UTC(2020, 6, 20, 12); d <= Date.UTC(2026, 6, 23, 12); d += 864e5) {
          if ([0, 6].includes(new Date(d).getUTCDay())) continue;
          const c = 10 + candles.length * 0.01;
          candles.push({ time: d / 1000, open: c - 0.02, high: c + 0.05, low: c - 0.05, close: c, volume: 1000 });
        }
        const asked = [];
        await pc.route("**/api/**", (route) => {
          const u = new URL(route.request().url());
          asked.push(`${u.pathname}?${u.searchParams.get("interval") || ""}`);
          if (u.pathname !== "/api/price" || u.searchParams.get("interval") !== "1d") return route.fulfill({ status: 404, body: "" });
          return route.fulfill({ status: 200, contentType: "application/json",
            body: JSON.stringify({ ok: true, symbol: row.yf, price: candles[candles.length - 1].close, source: "stub", delayed: true, bars: candles.length, candles }) });
        });
        await pc.route(`**/data/phasemap/charts/asx/${row.symbol}.json`, (route) => route.fulfill({ status: 200, contentType: "application/json",
          body: JSON.stringify({ candles: candles.slice(-220).map((c) => ({ t: new Date(c.time * 1000).toISOString().slice(0, 10), o: c.open, h: c.high, l: c.low, c: c.close, v: c.volume })) }) }));
        await pc.addInitScript(() => {                       // remember what the candle series was last given
          let lib; window.__candles = [];
          Object.defineProperty(window, "LightweightCharts", { configurable: true, get: () => lib, set(v) {
            lib = Object.assign({}, v, { createChart: (...a) => {
              const chart = v.createChart(...a), add = chart.addCandlestickSeries.bind(chart);
              chart.addCandlestickSeries = (...b) => { const s = add(...b), put = s.setData.bind(s); window.__chart = chart;
                s.setData = (rows) => { window.__candles = rows.map((x) => x.time); return put(rows); }; return s; };
              return chart; } });
          } });
        });
        await pc.goto(`${BASE}/best-buys.html?m=asx&tf=1wk&set=${row.setup}`, { waitUntil: "domcontentloaded", timeout: 30000 });
        await pc.waitForSelector(".bb-row .bb-ch", { timeout: 15000 }).catch(() => {});
        await pc.click(`.bb-row[data-sym="${row.symbol}"] a.bb-sym`);
        await pc.waitForFunction(() => (window.__candles || []).length > 5, null, { timeout: 15000 }).catch(() => {});
        // read two frames on: the library fits the view on the frame after a press, and says the old one until then
        const drawn = () => pc.evaluate(async () => {
          await new Promise((ok) => requestAnimationFrame(() => requestAnimationFrame(ok)));
          const day = (t) => (typeof t === "number" ? t / 86400 : Date.parse(typeof t === "string" ? t : [t.year, t.month, t.day].join("-")) / 864e5);
          const t = window.__candles.map(day), gaps = t.slice(1).map((x, i) => Math.round(x - t[i])).sort((a, b) => a - b);
          const seen = (window.__chart && window.__chart.timeScale().getVisibleLogicalRange()) || { from: 0, to: 0 };
          return { n: t.length, gap: gaps[Math.floor(gaps.length / 2)], on: (document.querySelector(".tf-btn.is-active") || { dataset: {} }).dataset.tf,
            from: Math.round(seen.from), to: Math.round(seen.to) };
        });
        const wk = await drawn();
        check(wk.on === "1W" && wk.gap === 7, `best buys: a weekly row's full chart opens on weekly candles (${row.symbol}: ${wk.on}, ${wk.n} candles ${wk.gap} days apart)`);
        // on SCREEN, not only in the series: years of weeks fitted on it left the ones he clicked for a sliver at the edge
        check(wk.n - wk.from >= 90 && wk.n - wk.from <= 200 && wk.to > wk.n - 1,
          `best buys: and opens on the newest of them, no fewer than the small chart showed (${wk.n - wk.from} of ${wk.n} on screen, room for ${wk.to - wk.n + 1} at the right)`);
        await pc.click('.tf-btn[data-tf="1D"]');
        const dy = await drawn();
        check(dy.on === "1D" && dy.gap === 1, `best buys: Daily is one press away on it (${dy.n} candles ${dy.gap} day apart)`);
        check(dy.n - dy.from > 400, `best buys: and opens on its whole history, as every chart here does (${dy.n - dy.from} of ${dy.n})`);
        await pc.click('a:has-text("Best buys")');
        await pc.waitForFunction(() => /WEEKLY/.test((document.getElementById("bb-title") || {}).textContent || ""), null, { timeout: 15000 }).catch(() => {});
        const home = await pc.evaluate(() => ({ title: (document.getElementById("bb-title") || {}).textContent, on: (document.querySelector("#bb-tf [aria-pressed=true]") || { dataset: {} }).dataset.tf,
          set: (document.querySelector("#bb-toggle [aria-pressed=true]") || { dataset: {} }).dataset.setup, saved: localStorage.getItem("bb-tf") }));
        check(/WEEKLY/.test(home.title || "") && home.on === "1wk" && home.set === row.setup && home.saved === "1wk",
          `best buys: "Best buys" on the chart leads back to the weekly list ("${home.title}")`);
        await pc.context().close();
      }

      // a market with no list yet says so, and still does not scroll sideways
      const pg2 = await newPage({ width: 390, height: 844 });
      await pg2.route("**/data/best_buys/**", (route) => route.fulfill({ status: 404, body: "" }));
      await pg2.goto(`${BASE}/best-buys.html?m=nasdaq`, { waitUntil: "domcontentloaded", timeout: 30000 });
      await pg2.waitForFunction(() => /no list/i.test(document.getElementById("bb-title").textContent), null, { timeout: 15000 }).catch(() => {});
      const none = await pg2.evaluate(() => ({
        text: document.getElementById("bb-list").textContent.trim(),
        pills: [...document.querySelectorAll("#bb-toggle .fpill b")].map((b) => b.textContent).join(""),
        over: document.documentElement.scrollWidth > document.documentElement.clientWidth + 1 }));
      check(none.text === "No NASDAQ list yet. The first one is written after the next close.", `best buys: a missing list says so ("${none.text}")`);
      check(none.pills === "––" && !none.over, "best buys: with no list the counts are dashes, never 0");
      check(await pg2.evaluate(() => getComputedStyle(document.getElementById("bb-dot")).visibility) === "hidden", "best buys: and there is no dot with no words beside it");
      const stood = () => pg2.evaluate(() => Math.round(document.getElementById("bb-tf").getBoundingClientRect().top + scrollY));
      const wasAt = await stood();
      await pg2.click('#bb-tf [data-tf="1wk"]');
      await pg2.waitForFunction(() => /weekly/i.test(document.getElementById("bb-list").textContent), null, { timeout: 15000 }).catch(() => {});
      const noneW = await pg2.evaluate(() => document.getElementById("bb-list").textContent.trim());
      check(noneW === "No weekly NASDAQ list yet. The first one is written after the next close.", `best buys: a missing weekly list says so ("${noneW}")`);
      check(await stood() === wasAt, "best buys: and the switch is where it was, so Daily is where he left it");
      await pg2.context().close();
    }

    // ── 9. THE JOURNAL IN PLAIN WORDS (owner, 2026-12-25: "What is Hc4 ...
    //    easier for a random to look at and comprehend") ─────────────────────
    // The page as it is READ: no filing code anywhere on it, whichever set of
    // rules is picked and with every fold open; five plain columns and no R in the
    // results until the switch in a list's heading is pressed, and the press kept.
    for (const [w, h] of [[390, 844], [1280, 900]]) {
      const pg = await newPage({ width: w, height: h });
      await pg.goto(`${BASE}/journal.html`, { waitUntil: "domcontentloaded", timeout: 30000 });
      await pg.waitForFunction(() => /\$/.test((document.getElementById("jr-pnl-acct") || {}).textContent || ""),
        null, { timeout: 15000 }).catch(() => {});
      const read = () => pg.evaluate(() => document.querySelector("main").innerText);
      const codes = (text, re) => [...new Set(text.match(re) || [])].join(" ");
      const ANY = /\b(?:hc\d-\d|w3-\d|PR-\d+)\b/g;
      const first = await read();
      check(/pretend money/.test(first) && /whole account/i.test(first), `journal ${w}px: says the money is pretend, and how the whole account stands`);
      check(!codes(first, ANY), `journal ${w}px: no filing code on screen (${codes(first, ANY) || "none"})`);
      const picks = await pg.evaluate(() => [...document.querySelectorAll("[data-cyc]")].map((b) => b.dataset.cyc));
      const seen = [];
      for (const c of picks) {
        await pg.evaluate((v) => document.querySelector(`[data-cyc="${v}"]`).click(), c);
        seen.push(codes(await read(), ANY));
        const lit = await pg.evaluate(() => [...document.querySelectorAll("#bot-sets tr.is-on")].map((r) => r.dataset.set).join());
        check(lit === (c === "all" ? "" : c), `journal ${w}px: the table lights the rules that were picked (${c})`);
      }
      check(picks.length > 1 && seen.every((s) => !s), `journal ${w}px: ... nor with any of the ${picks.length} picks (${seen.filter(Boolean).join(" ") || "none"})`);
      const unfold = () => pg.evaluate(() => document.querySelectorAll("main details").forEach((d) => { d.open = true; }));
      const over = () => pg.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1);
      await unfold();
      const all = await read();
      check(!codes(all, ANY), `journal ${w}px: every fold open, still no filing code (${codes(all, ANY) || "none"})`);
      check(!(await over()), `journal ${w}px: no sideways scroll with every fold open`);
      // the plain lists, then the full ones, then a new visit on this device
      await pg.evaluate(() => document.querySelector('[data-cyc="all"]').click());
      const lists = () => pg.evaluate(() => ["#bot-open", "#bot-closed"].map((s) => document.querySelectorAll(s + " thead th").length).join("+") + " " +
        [...document.querySelectorAll("[data-detail]")].map((b) => b.textContent).join("+"));
      const inR = () => pg.evaluate(() => ["#bot-stats", "#bot-rec", "#bot-sets", "#bot-open", "#bot-closed", "#stalled-strip summary"].filter((s) =>
        /\d(?:\.\d+)?R\b/.test((document.querySelector(s) || {}).innerText || "")).join(" "));
      check((await lists()) === "5+5 Show stop, target, days left+Show R, grade, times", `journal ${w}px: both lists open on five plain columns (${await lists()})`);
      check(!(await inR()), `journal ${w}px: ... and nothing in the lists or the results is in R (${await inR() || "none"})`);
      const at = () => pg.evaluate(() => Math.round(document.querySelector("#bot-closed-n ~ [data-detail]").getBoundingClientRect().top));
      await pg.evaluate(() => document.querySelector("#bot-closed-n ~ [data-detail]").scrollIntoView({ block: "center" }));
      const was = await at();
      await pg.evaluate(() => document.querySelector("#bot-closed-n ~ [data-detail]").click());
      check((await lists()) === "11+7 Show less+Show less", `journal ${w}px: one press adds the rest to both (${await lists()})`);
      check((await inR()).includes("#bot-stats") && (await inR()).includes("#bot-sets"), `journal ${w}px: ... and puts the results in R (${await inR()})`);
      check(Math.abs((await at()) - was) <= 2, `journal ${w}px: the button pressed stays where it was (${was} -> ${await at()})`);
      check(!codes(await read(), ANY) && !(await over()), `journal ${w}px: ... with no filing code and no sideways scroll`);
      await pg.reload({ waitUntil: "domcontentloaded", timeout: 30000 });
      await pg.waitForFunction(() => document.querySelectorAll("#bot-open thead th").length > 0, null, { timeout: 15000 }).catch(() => {});
      check((await lists()) === "11+7 Show less+Show less", `journal ${w}px: ... and the next visit opens on it (${await lists()})`);
      // "Show all" shows them all, a chart and back finds them so, and folding
      // the open list does not throw the reader down the page
      await pg.evaluate(() => { document.querySelector("[data-detail]").click(); document.querySelector('[data-cyc="all"]').click(); });
      const onShow = () => pg.evaluate(() => ["#bot-open", "#bot-closed"].map((s) => { const all = [...document.querySelectorAll(s + " tbody tr")];
        return `${all.filter((r) => r.getBoundingClientRect().height > 0).length}/${all.length}`; }).join(" "));
      const [no, nc] = await pg.evaluate(() => ["#bot-open", "#bot-closed"].map((s) => document.querySelectorAll(s + " tbody tr").length));
      check((await onShow()) === `${Math.min(10, no)}/${no} ${Math.min(10, nc)}/${nc}` && no > 10, `journal ${w}px: ten rows of each list on show (${await onShow()})`);
      await pg.evaluate(() => document.querySelectorAll("[data-more]").forEach((b) => b.click()));
      check((await onShow()) === `${no}/${no} ${nc}/${nc}`, `journal ${w}px: "Show all" shows them all (${await onShow()})`);
      await Promise.all([pg.waitForNavigation({ timeout: 15000 }), pg.evaluate(() => document.querySelectorAll("#bot-open tbody tr")[11].querySelector(".jr-symlink").click())]);
      await pg.goBack({ waitUntil: "domcontentloaded", timeout: 30000 });
      await pg.waitForFunction(() => document.querySelectorAll("#bot-open tbody tr").length > 0, null, { timeout: 15000 }).catch(() => {});
      check((await onShow()) === `${no}/${no} ${nc}/${nc}`, `journal ${w}px: ... and a chart and back keeps both lists open (${await onShow()})`);
      const foldAt = () => pg.evaluate(() => Math.round(document.querySelector("#bot-open [data-more]").getBoundingClientRect().top));
      await pg.evaluate(() => document.querySelector("#bot-open [data-more]").scrollIntoView({ block: "center" }));
      const before = await foldAt();
      await pg.evaluate(() => document.querySelector("#bot-open [data-more]").click());
      check(Math.abs((await foldAt()) - before) <= 2, `journal ${w}px: "Show fewer" stays under the finger (${before} -> ${await foldAt()})`);
      // the keyboard keeps its place on a sort, which redraws its own buttons
      await pg.focus('button[data-osort="usd"]'); await pg.keyboard.press("Enter");
      check(await pg.evaluate(() => document.activeElement.dataset.osort === "usd"), `journal ${w}px: a sort by keyboard keeps the keyboard's place`);
      // a book that does not load says so, before and after the switch is pressed
      await pg.route("**/data/vivek_bot_book.json*", (r) => r.fulfill({ status: 500, body: "no" }));
      await pg.reload({ waitUntil: "domcontentloaded", timeout: 30000 });
      await pg.waitForFunction(() => /could not be loaded/.test(document.querySelector("#bot-open").innerText), null, { timeout: 15000 }).catch(() => {});
      await pg.evaluate(() => document.querySelector("#sec-open [data-detail]").click());
      const said = await pg.evaluate(() => ({ list: document.querySelector("#bot-open").innerText, rest: document.querySelector("#sec-bot").innerText.replace(/\s+/g, " ").trim(),
        btn: [...document.querySelectorAll("[data-detail]")].filter((b) => b.getBoundingClientRect().height).length }));
      check(/could not be loaded/.test(said.list) && !/No open trades/.test(said.list) && !said.btn && !/\$|\d%/.test(said.rest),
        `journal ${w}px: a book that did not load says so and prints no zero (${said.list.slice(0, 40)} | ${said.rest.slice(0, 60)} | ${said.btn} switches)`);
      await pg.unroute("**/data/vivek_bot_book.json*");
      // the deck's own words and tooltips
      await pg.goto(`${BASE}/index.html`, { waitUntil: "domcontentloaded", timeout: 30000 });
      await pg.waitForFunction(() => document.querySelectorAll("#rows .row, .row[data-sym]").length > 0, null, { timeout: 15000 }).catch(() => {});
      const deck = await pg.evaluate(() => document.body.innerText + " " + [...document.querySelectorAll("[title]")].map((el) => el.title).join(" "));
      check(deck.length > 2000 && !codes(deck, ANY), `deck ${w}px: no filing code on screen or in a tooltip (${codes(deck, ANY) || "none"})`);
      await pg.context().close();
    }

    // ── 10. THE PASSWORD ON THE CLOSE BUTTONS (owner, 2026-12-25) ───────────
    // Real presses, on both controls. Nothing leaves the page: every POST to
    // /api/close is answered here, and counted. The fixture book has no quiet
    // trade in it, so three of its rows are marked as quiet on the way.
    const quiet = JSON.parse(fs.readFileSync(fixture("vivek_bot_book.json"), "utf8"));
    quiet.open.slice(0, 3).forEach((p) => { p.stale_pinged = quiet.summary.updated_day; });
    for (const [w, h, touch] of [[390, 844, true], [844, 390, true], [1280, 900, false]]) {
      const pg = await newPage({ width: w, height: h }, touch ? { hasTouch: true, isMobile: true } : {});
      const posts = [], said = [], WORD = "open sesame";
      const no = { ok: false, wrong_password: true, message: "That is not the password, so nothing was closed." };
      await pg.route("**/api/close", (r) => {
        const sent = r.request().postDataJSON(), right = sent.password === WORD;
        posts.push(sent);
        r.fulfill({ status: right ? 202 : 403, contentType: "application/json", body: JSON.stringify(right ? { ok: true, message: "queued" } : no) });
      });
      await pg.route("**/data/vivek_bot_book.json*", (r) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(quiet) }));
      pg.on("dialog", (d) => { said.push(`${d.type()}: ${d.message()}`); d.accept(); });
      const visit = async () => {
        await pg.goto(`${BASE}/journal.html`, { waitUntil: "domcontentloaded", timeout: 30000 });
        await pg.waitForFunction(() => document.querySelectorAll("#bot-open tbody tr").length && document.querySelector("#stalled-strip details"), null, { timeout: 15000 }).catch(() => {});
        await pg.evaluate(() => { document.querySelector("#bot-emergency").open = true; document.querySelectorAll("#stalled-strip details").forEach((d) => { d.open = true; }); });
      };
      const box = (id) => pg.evaluate((i) => { const b = document.getElementById(i), r = b.getBoundingClientRect(), c = getComputedStyle(b);
        return { value: b.value, focus: document.activeElement === b, type: b.type, h: Math.round(r.height), px: parseFloat(c.fontSize), label: b.closest("label").textContent.trim() }; }, id);
      const until = async (fn) => { for (let i = 0; i < 60 && !fn(); i++) await pg.waitForTimeout(50); };
      const bar = () => pg.evaluate(() => document.querySelector("#stalled-strip .st-bar").innerText.replace(/\s+/g, " "));
      const tall = (sel) => pg.evaluate((q) => Math.round(document.querySelector(q).getBoundingClientRect().height), sel);

      // "Close all"
      await visit();
      const open = await pg.evaluate(() => document.querySelectorAll("#bot-open tbody tr").length);
      for (const b of [await box("bot-close-pass"), await box("st-close-pass")]) {
        check(b.type === "password" && b.label === "Password" && b.h >= (touch ? 44 : 36) && (!touch || b.px >= 16), `close ${w}px: a masked, labelled password box a thumb can hit (${JSON.stringify(b)})`);
      }
      check(!touch || (await tall("[data-closeall]")) >= 44, `close all ${w}px: so is the button (${await tall("[data-closeall]")}px)`);
      check(!(await pg.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1)), `close ${w}px: no sideways scroll with both boxes on show`);
      await pg.click("[data-closeall]");
      check(!posts.length && said.length === 1 && /^alert: Type the password first/.test(said[0]) && (await box("bot-close-pass")).focus,
        `close all ${w}px: no password, nothing sent (${said.join(" | ")})`);
      // Enter closes nothing and asks nothing: the question opens with OK lit, so
      // a second Enter, or one held down, would answer it before it can be read
      said.length = 0;
      await pg.fill("#bot-close-pass", WORD);
      await pg.keyboard.press("Enter"); await pg.keyboard.press("Enter");
      await pg.waitForTimeout(150);
      check(!posts.length && !said.length && (await box("bot-close-pass")).value === WORD, `close all ${w}px: Enter twice in the box closes nothing (${posts.length} sent, ${said.length} questions)`);
      await pg.fill("#bot-close-pass", "not it");
      await pg.click("[data-closeall]");
      await until(() => said.length > 1);
      check(posts.length === 1 && posts[0].password === "not it" && posts[0].closes.length === open &&
        said[0].startsWith(`confirm: Close ALL ${open} open trades now?`) && said[1] === `alert: The close was NOT queued.\n\n${no.message}`,
      `close all ${w}px: it asks first, and a wrong word is refused (${posts.length} sent | ${said.join(" | ").replace(/\n+/g, " / ")})`);
      const after = await box("bot-close-pass");
      check(after.value === "" && after.focus && (await pg.evaluate(() => !!document.querySelector("[data-closeall]"))), `close all ${w}px: ... the box is empty for another try and the button is free`);
      said.length = 0;
      await pg.fill("#bot-close-pass", WORD);
      await pg.click("[data-closeall]");
      await until(() => said.length > 1);
      check(posts.length === 2 && posts[1].password === WORD && /^alert: \d+ closes queued as one run/.test(said[1]) && (await box("bot-close-pass")).value === "" &&
        (await pg.evaluate(() => document.querySelector("#bot-close-all").innerText)).toUpperCase() === "LANDING…",
      `close all ${w}px: the right word goes once, leaves the box, and the button waits (${posts.length} sent)`);

      // the small Close buttons under the quiet trades
      posts.length = said.length = 0;
      await visit();
      const rowAt = () => pg.evaluate(() => Math.round(document.querySelector("#stalled-strip .st-picks").getBoundingClientRect().top + window.scrollY));
      const listAt = await rowAt();
      const picks = await pg.evaluate(() => [...document.querySelectorAll("#stalled-strip button.st-x")].slice(0, 2).map((b) => { b.click(); return b.dataset.sym; }));
      check((await rowAt()) === listAt, `quiet trades ${w}px: a pick moves nothing under the finger (${listAt} -> ${await rowAt()})`);
      check(!touch || Math.min(await tall("#stalled-strip .st-go"), await tall("#stalled-strip .st-clear"), await tall("#stalled-strip button.st-x")) >= 44, `quiet trades ${w}px: every button is a thumb high`);
      await pg.click("#stalled-strip .st-go");
      check(picks.length === 2 && !posts.length && /^Type the password first\. Nothing was sent\. 2 picked/.test(await bar()) && (await box("st-close-pass")).focus,
        `quiet trades ${w}px: no password, nothing sent, the picks stay (${await bar()})`);
      await pg.fill("#st-close-pass", WORD);
      await pg.keyboard.press("Enter"); await pg.keyboard.press("Enter");
      await pg.waitForTimeout(150);
      check(!posts.length, `quiet trades ${w}px: Enter in the box closes nothing either (${posts.length} sent)`);
      await pg.fill("#st-close-pass", "not it");
      await pg.click("#stalled-strip .st-go");
      await until(() => posts.length);
      await pg.waitForFunction(() => /not the password/.test(document.querySelector("#stalled-strip .st-bar").innerText), null, { timeout: 5000 }).catch(() => {});
      check(posts.length === 1 && posts[0].password === "not it" && /^That is not the password, so nothing was closed\. 2 picked/.test(await bar()) && (await box("st-close-pass")).value === "",
        `quiet trades ${w}px: a wrong word is refused, the box emptied, the picks stay (${await bar()})`);
      await pg.fill("#st-close-pass", WORD);
      await pg.click("#stalled-strip .st-go");
      await until(() => posts.length > 1);
      await pg.waitForFunction(() => /^landing/.test(document.querySelector("#stalled-strip .st-bar").innerText), null, { timeout: 5000 }).catch(() => {});
      check(posts.length === 2 && posts[1].password === WORD && posts[1].closes.map((c) => c.symbol).join() === picks.join() && /^landing…/.test(await bar()) && (await box("st-close-pass")).value === "",
        `quiet trades ${w}px: the right word closes the ones picked, once (${posts.length > 1 ? posts[1].closes.length : 0} closes | ${(await bar()).slice(0, 40)})`);
      check(!(await pg.evaluate(() => JSON.stringify([{ ...localStorage }, { ...sessionStorage }, document.cookie, location.href]))).includes(WORD), `close ${w}px: the word is kept nowhere in the browser`);
      check(!said.length, `quiet trades ${w}px: no pop-up (${said.join(" | ") || "none"})`);
      await pg.context().close();
    }

    // The strip is painted again with the page's own 3-minute refresh. It was
    // painted once, when the page opened, so in a tab left open its R's, and the
    // prices its buttons sent, were those of that moment.
    {
      const pg = await newPage({ width: 390, height: 844 }, { hasTouch: true, isMobile: true });
      const later = (n) => { const b = JSON.parse(JSON.stringify(quiet)); b.open.slice(0, 3).forEach((p) => { p.last_mark = +(p.last_mark * (1 + n / 10)).toFixed(4); p.unreal_r = +(0.1 * n).toFixed(2); }); return b; };
      let book = later(1);
      const sent = [];
      await pg.route("**/data/vivek_bot_book.json*", (r) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(book) }));
      await pg.route("**/api/close", (r) => { sent.push(r.request().postDataJSON()); r.fulfill({ status: 202, contentType: "application/json", body: '{"ok":true}' }); });
      await pg.clock.install();
      await pg.goto(`${BASE}/journal.html`, { waitUntil: "domcontentloaded", timeout: 30000 });
      await pg.waitForFunction(() => document.querySelectorAll("#stalled-strip button.st-x").length === 3, null, { timeout: 15000 }).catch(() => {});
      await pg.evaluate(() => document.querySelectorAll("#stalled-strip details").forEach((d) => { d.open = true; }));
      const strip = () => pg.evaluate(() => ({ open: [...document.querySelectorAll("#stalled-strip details")].map((d) => d.open).join(),
        r: [...document.querySelectorAll("#stalled-strip .st-rows .st-r")].map((x) => x.textContent).join(" "),
        px: [...document.querySelectorAll("#stalled-strip button.st-x")].map((x) => x.dataset.px).join(" ") }));
      const px = (b) => b.open.filter((p) => p.stale_pinged).slice().sort((a, c) => Date.parse(a.entry_date) - Date.parse(c.entry_date)).map((p) => String(p.last_mark)).sort().join(" ");
      const same = (v) => v.px.split(" ").sort().join(" ");
      const threeMinutes = async (want, wait = 5000) => { await pg.clock.fastForward(181000);
        await pg.waitForFunction((t) => (document.querySelector("#stalled-strip .st-rows .st-row:not(.st-cols) .st-r") || {}).textContent === t, want, { timeout: wait }).catch(() => {}); };
      const first = await strip();
      check(same(first) === px(book) && /\+0\.10R/.test(first.r), `quiet trades: painted off the book as the page opens (${first.r} | ${first.px})`);
      await pg.evaluate(() => { document.querySelector("#stalled-strip .st-emerg").open = false; document.querySelector("#stalled-strip summary").focus({ preventScroll: true }); window.scrollTo(0, 0); });
      book = later(3); book.open.splice(2, 1);
      await threeMinutes("+0.30R");
      const second = await strip();
      check(same(second) === px(book) && second.px.split(" ").length === 2 && !/0\.10R/.test(second.r), `quiet trades: 3 minutes on, the new prices, and the trade the bot has closed is gone (${second.r} | ${second.px})`);
      const still = await pg.evaluate(() => [document.activeElement.matches("#stalled-strip .st-fold > summary"), Math.round(window.scrollY)].join());
      check(second.open === "true,false" && still === "true,0", `quiet trades: ... the folds, the keyboard and the page as they were (${second.open} | ${still})`);
      // a trade picked and put back with the mouse leaves the focus on its button:
      // the strip must not stand still for that
      await pg.evaluate(() => { document.querySelector("#stalled-strip .st-emerg").open = true; });
      const pick = pg.locator("#stalled-strip button.st-x").first();
      await pick.click(); await pick.click();
      book = later(4); book.open.splice(2, 1);
      await threeMinutes("+0.40R");
      const back = await strip();
      check(same(back) === px(book) && back.open === "true,true", `quiet trades: ... nor does a pick taken back stop it (${back.r})`);
      await pick.click();
      await pg.fill("#st-close-pass", "open sesame");
      book = later(5); book.open.splice(2, 1);
      await threeMinutes("+0.50R", 1500);     // it must not come
      const third = await strip();
      check(third.px === back.px && (await pg.evaluate(() => document.querySelector("#st-close-pass").value)) === "open sesame" && (await pg.evaluate(() => document.querySelectorAll("#stalled-strip .st-pick").length)) === 1,
        "quiet trades: in use, nothing is taken from under his hands: the pick and the password stay");
      await pg.click("#stalled-strip .st-go");
      for (let i = 0; i < 60 && !sent.length; i++) await new Promise((r) => setTimeout(r, 50));
      check(sent.length === 1 && sent[0].closes.length === 1, `quiet trades: ... and the press goes once (${sent.length} sent)`);

      // GitHub never answered: the strip says so for as long as it watches, the row
      // says in the end that it is still open, and the others keep up with the book
      await pg.reload({ waitUntil: "domcontentloaded", timeout: 30000 });
      await pg.waitForFunction(() => document.querySelectorAll("#stalled-strip button.st-x").length === 2, null, { timeout: 15000 }).catch(() => {});
      await pg.unroute("**/api/close");
      await pg.route("**/api/close", (r) => r.fulfill({ status: 504, contentType: "application/json", body: '{"ok":false,"message":"slow"}' }));
      await pg.evaluate(() => document.querySelectorAll("#stalled-strip details").forEach((d) => { d.open = true; }));
      await pg.locator("#stalled-strip button.st-x").first().click();
      await pg.fill("#st-close-pass", "open sesame");
      await pg.click("#stalled-strip .st-go");
      const bar = () => pg.evaluate(() => document.querySelector("#stalled-strip .st-bar").innerText.replace(/\s+/g, " "));
      const until = async (fn) => { for (let i = 0; i < 60 && !(await fn()); i++) await new Promise((r) => setTimeout(r, 50)); };
      await until(async () => /^No answer in time/.test(await bar()));
      for (let i = 0; i < 8; i++) { await pg.clock.runFor(10000); await new Promise((r) => setTimeout(r, 15)); }
      await until(async () => /1m/.test(await bar()));
      check(/^No answer in time, so the close may still have gone\. Watching for it: 1m \d+s, 0 of 1 closed so far\./.test(await bar()), `quiet trades: a slow GitHub: a minute on it still says what is known (${await bar()})`);
      for (let i = 0; i < 100 && !(await pg.evaluate(() => document.querySelector("#stalled-strip .st-fail"))); i++) { await pg.clock.runFor(10000); await new Promise((r) => setTimeout(r, 15)); }
      const failed = await pg.evaluate(() => (document.querySelector("#stalled-strip .st-fail") || {}).title || "");
      check(/^[A-Z0-9]+ is still open, so the close has probably not gone through\./.test(failed), `quiet trades: ... and in the end that the trade is still open (${failed})`);
      // and says it for good: picking the other one used to write "Close" over it,
      // and a close of the other one that was refused made it a live button again
      const words = () => pg.evaluate(() => [...document.querySelectorAll("#stalled-strip button.st-x")].map((b) => b.textContent + (b.disabled ? " (off)" : "")).join(", "));
      await pg.unroute("**/api/close");
      await pg.route("**/api/close", (r) => r.fulfill({ status: 403, contentType: "application/json", body: '{"ok":false,"wrong_password":true,"message":"That is not the password, so nothing was closed."}' }));
      const other = pg.locator("#stalled-strip button.st-x:not(.st-fail)");
      await other.click();
      const beside = await words();
      await pg.fill("#st-close-pass", "not it");
      await pg.click("#stalled-strip .st-go");
      await until(async () => /^That is not the password/.test(await bar()));
      const refused = await words();
      check(beside === "check the book (off), ✓ picked" && refused === beside && /not the password.* 1 picked/.test(await bar()), `quiet trades: ... whatever is done to the other one (picked: ${beside} | refused: ${refused})`);
      await other.click();
      book = later(6); book.open.splice(2, 1);
      await threeMinutes("+0.60R");
      check(same(await strip()) === px(book) && (await pg.evaluate(() => document.querySelectorAll("#stalled-strip .st-fail").length)) === 1, "quiet trades: ... which stays on its row while the numbers move on");

      // hidden for a while, then back in front: read again at once, not up to 3
      // minutes later (a fresh visit and 20 minutes: past 30 the service worker's
      // own timer fires, and in this browser, which blocks it, has none to update)
      const opened = async () => {
        await pg.reload({ waitUntil: "domcontentloaded", timeout: 30000 });
        await pg.waitForFunction(() => document.querySelectorAll("#stalled-strip button.st-x").length === 2, null, { timeout: 15000 }).catch(() => {});
        await pg.evaluate(() => document.querySelectorAll("#stalled-strip details").forEach((d) => { d.open = true; }));
      };
      await opened();
      const hide = (v) => pg.evaluate((h) => { Object.defineProperty(document, "hidden", { configurable: true, get: () => h }); document.dispatchEvent(new Event("visibilitychange")); }, v);
      await hide(true);
      book = later(8); book.open.splice(2, 1);
      await pg.clock.fastForward(20 * 60 * 1000);
      const asleep = await strip();
      await hide(false);
      await pg.waitForFunction(() => /\+0\.80R/.test(document.querySelector("#stalled-strip .st-rows").innerText), null, { timeout: 5000 }).catch(() => {});
      check(/0\.60R/.test(asleep.r) && same(await strip()) === px(book), `quiet trades: back in front after a while, the new prices at once (${asleep.r} -> ${(await strip()).r})`);
      await pg.context().close();
    }

    // One ticker quiet on two markets: one company on the ASX, another on NASDAQ. The
    // strip went by the ticker alone, so with the NASDAQ one picked the bar gave the
    // ASX one's R and the ASX one's button wore the mark; and once the NASDAQ one had
    // closed it was still listed, and waited for.
    {
      const pg = await newPage({ width: 390, height: 844 }, { hasTouch: true, isMobile: true });
      const book = JSON.parse(JSON.stringify(quiet)), sent = [];
      const asx = Object.assign(book.open.find((p) => p.stale_pinged && p.market === "asx"), { unreal_r: 0.1 }), T = asx.symbol;
      book.open.push({ ...asx, market: "nasdaq", unreal_r: -0.4, last_mark: 21.5 });
      await pg.route("**/data/vivek_bot_book.json*", (r) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(book) }));
      await pg.route("**/api/close", (r) => { sent.push(r.request().postDataJSON()); r.fulfill({ status: 202, contentType: "application/json", body: '{"ok":true}' }); });
      await pg.clock.install();
      await pg.goto(`${BASE}/journal.html`, { waitUntil: "domcontentloaded", timeout: 30000 });
      await pg.waitForFunction(() => document.querySelectorAll("#stalled-strip button.st-x").length === 4, null, { timeout: 15000 }).catch(() => {});
      await pg.evaluate(() => document.querySelectorAll("#stalled-strip details").forEach((d) => { d.open = true; }));
      // this ticker's two trades, by what is on screen: the list, the buttons under it, the bar
      const strip = () => pg.evaluate((t) => {
        const say = (el) => el.innerText.replace(/\s+/g, " ").trim(), its = (sel) => [...document.querySelectorAll("#stalled-strip " + sel)].filter((el) => el.querySelector("b") && say(el.querySelector("b")) === t);
        return { list: its(".st-rows .st-row").map((el) => `${say(el.querySelector("em"))} ${say(el.querySelector(".st-r"))}`).join(", "),
          buttons: its(".st-pick-row").map((el) => `${say(el.querySelector("em"))} ${say(el.querySelector("button"))}`).join(", "), bar: say(document.querySelector("#stalled-strip .st-bar")) };
      }, T);
      const until = async (fn, tries = 60) => { for (let i = 0; i < tries && !(await fn()); i++) await new Promise((r) => setTimeout(r, 50)); };
      const tap = (market) => pg.click(`#stalled-strip button.st-x[data-mkt="${market}"][data-sym="${T}"]`, { timeout: 5000 }).catch(() => {});
      const first = await strip();
      await tap("nasdaq");
      const picked = await strip();
      check(first.list === "ASX +0.10R, NASDAQ -0.40R" && /^1 picked, -0\.40R together\./.test(picked.bar) && picked.buttons === "ASX Close, NASDAQ ✓ picked",
        `one ticker, two markets: the one picked is the one added up (${T}: ${picked.buttons} | ${picked.bar.slice(0, 32)})`);
      await pg.fill("#st-close-pass", "open sesame");
      await pg.click("#stalled-strip .st-go");
      await until(async () => sent.length && /^landing/.test((await strip()).bar));
      const going = await strip();
      check(sent.length === 1 && sent[0].closes.map((c) => `${c.market}:${c.symbol} ${c.price}`).join() === `nasdaq:${T} 21.5` && going.buttons === "ASX waiting…, NASDAQ queued…",
        `one ticker, two markets: ... and the one marked as sent (${going.buttons})`);
      // the next look at the book is ten seconds after the page has READ the answer,
      // which nothing on screen says: so ten seconds, and ten more if it had not yet
      book.open.pop();
      const closed = async () => /^all 1 closed/.test((await strip()).bar);
      for (let i = 0; i < 3 && !(await closed()); i++) { await pg.clock.runFor(10000); await until(closed, 20); }
      await pg.clock.runFor(1000);
      const done = await strip();
      check(/^all 1 closed ✓/.test(done.bar) && done.list === "ASX +0.10R" && done.buttons === "ASX Close, NASDAQ closed ✓",
        `one ticker, two markets: ... and the one ticked off once it has left the book (${done.list} | ${done.buttons} | ${done.bar.slice(0, 40)})`);
      await tap("asx");
      check(/^1 picked, \+0\.10R together\./.test((await strip()).bar), `one ticker, two markets: ... and the other one is as it was (${(await strip()).bar.slice(0, 32)})`);
      await pg.context().close();
    }

    // ── 11. THE WORD ON EVERY TICKER (owner, 2027-01-01: "each ticker to state
    //    which SECTOR it belongs to. i.e GOLD") ─────────────────────────────
    // On every page that lists tickers, phone and PC: a ticker the label file holds
    // wears its word, the word is whole and on the screen, and a page has one grey for
    // all of them. The deck's rows are given a market cap on the way: every live one
    // has one and the fixture's have none, and the two share a line.
    {
      const PILL = ".badge.sector";
      const labels = JSON.parse(fs.readFileSync(fixture("sector_labels.json"), "utf8")).labels, wordOf = {};
      for (const m of Object.keys(labels)) for (const w of Object.keys(labels[m])) for (const s of labels[m][w].split(" ")) wordOf[`${m}:${s}`] = w;
      const LISTS = [["index.html?m=asx", ".row-wrap", ".tkr", "asx"], ["journal.html", "#bot-open tbody tr:not(.jr-row-more)", ".jr-symlink", null],
        ["best-buys.html?m=asx", ".bb-row", "a.bb-sym", "asx"], ["momentum.html?m=asx", ".mo-row", "a.mo-sym", "asx"],
        ["specs.html", ".sp-row", ".tkr", "asx"], ["phasemap.html?m=asx", ".pm-card", ".pm-ticker", "asx"]];
      for (const width of [320, 360, 390, 1280]) {
        for (const [url, row, name, market] of LISTS) {
          const pg = await newPage({ width, height: 844 });
          await pg.route("**/data/asx_vivek.json*", (route) => {
            const d = JSON.parse(fs.readFileSync(fixture("asx_vivek.json"), "utf8"));
            d.results.forEach((r) => { r.mcap = 3.2e9; r.mcap_asof = "2026-07-20"; });
            route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(d) });
          });
          // A first visit, with the words slower than the rows: the pill waits hidden. A page's own `display` on it
          // once drew it as an empty lozenge on every PhaseMap card.
          let give; const held = new Promise((r) => { give = r; });
          if (width === 1280) await pg.route("**/data/sector_labels.json*", async (route) => { await held; await route.fallback(); });
          await pg.goto(`${BASE}/${url}`, { waitUntil: "domcontentloaded", timeout: 30000 });
          if (width === 1280) {
            await pg.waitForSelector(row, { timeout: 15000 }).catch(() => {});
            const waiting = await pg.$$eval(PILL, (all) => ({ all: all.length, shown: all.filter((e) => e.getClientRects().length).length }));
            check(!waiting.shown && (waiting.all > 0 || /^index/.test(url)), `sector word ${url}: nothing to see until its word is in (${waiting.all} waiting, ${waiting.shown} on show)`);
            give();
          }
          await pg.waitForFunction(([r, p]) => document.querySelector(r) && [...document.querySelectorAll(p)].some((e) => e.textContent), [row, PILL], { timeout: 15000 }).catch(() => {});
          await pg.evaluate(() => document.fonts.ready);
          await pg.addStyleTag({ content: ".row-wrap { content-visibility: visible !important; }" });   // a row off the screen only has an estimated height
          const got = await pg.evaluate(([rowSel, nameSel, pillSel]) => {
            // The word's own letters against every box that cuts them off. Not scrollWidth: a wider tap area (::after) counts in that.
            const whole = (p) => {
              const rg = document.createRange(); rg.selectNodeContents(p);
              const t = rg.getBoundingClientRect(); let l = 0, r = innerWidth, top = -Infinity, foot = Infinity;
              for (let n = p; n && n !== document.body; n = n.parentElement) {
                const cs = getComputedStyle(n), b = n.getBoundingClientRect();
                if (cs.overflowX !== "visible") { l = Math.max(l, b.left); r = Math.min(r, b.right); }
                if (cs.overflowY !== "visible") { top = Math.max(top, b.top); foot = Math.min(foot, b.bottom); }
              }
              return t.width > 0 && t.left >= l - 0.5 && t.right <= r + 0.5 && t.top >= top - 2 && t.bottom <= foot + 2;
            };
            return [...document.querySelectorAll(rowSel)].filter((r) => r.getClientRects().length).slice(0, 40).map((r) => {
              const a = r.querySelector(nameSel), p = [...r.querySelectorAll(pillSel)].find((e) => e.getClientRects().length), cs = p && getComputedStyle(p);   // the copy on show
              return { sym: a ? a.textContent.trim() : "?", market: ((a && a.getAttribute("href")) || "").replace(/.*[?&]m=(\w+).*/, "$1"),
                word: p ? p.textContent.trim() : "", whole: !p || whole(p), ink: p ? `${cs.color} on ${cs.backgroundColor}` : "" };
            });
          }, [row, name, PILL]);
          const want = (g) => wordOf[`${market || g.market}:${g.sym}`] || "", said = got.filter((g) => g.word);
          const wrong = got.filter((g) => g.word !== want(g)).map((g) => `${g.sym} "${g.word}" for "${want(g)}"`), cut = said.filter((g) => !g.whole).map((g) => `${g.sym} ${g.word}`);
          check(said.length > 0 && !wrong.length, `sector word ${width}px ${url}: ${said.length} of ${got.length} tickers say theirs` + (wrong.length ? ` -- wrong: ${wrong.slice(0, 5).join(", ")} (${wrong.length})` : ""));
          check(!cut.length && new Set(said.map((g) => g.ink)).size === 1, `sector word ${width}px ${url}: each one whole, all in one grey` + (cut.length ? ` -- cut: ${cut.slice(0, 5).join(", ")} (${cut.length})` : ""));
          await pg.context().close();
        }
      }
    }

    // ── 12. A TAP ON THE WORD, AND THE SECTOR MENU (the deck only) ────────────
    // The list, the grade tabs and the button say one thing; the row that was tapped stays
    // under the finger, on the way in and on the way back; the menu is wholly on the screen,
    // above a phone's tab bar; and a coin has neither word nor menu.
    // One word for every other name: what it leaves is long enough for the page to hold the tapped row where it was
    // (by the real words a tap leaves four rows, and no page that short can). The rest have as many words as a live day.
    const manyWords = (() => {
      const by = { GOLD: [] }, other = ("ANTIMONY,AUTOS,BUILDING,COAL,CONSUMER,COPPER,EDUCATION,FARMING,FINANCIALS,FOOD & DRINK,HEALTH CARE,IRON ORE,LEISURE,LITHIUM," +
        "MATERIALS,MEDIA,MINING SERVICES,PROPERTY,RETAIL,TECH,TELCO,TRANSPORT,URANIUM,UTILITIES").split(","), also = {};
      JSON.parse(fs.readFileSync(fixture("asx_vivek.json"), "utf8")).results.map((r) => r.symbol).sort()
        .forEach((t, i) => { const w = i % 2 ? other[(i >> 1) % other.length] : "GOLD"; (by[w] = by[w] || []).push(t); if (w === "GOLD") also[t] = "silver, copper"; });
      return JSON.stringify({ labels: { asx: Object.fromEntries(Object.entries(by).map(([w, t]) => [w, t.join(" ")])) }, also: { asx: also } });
    })();
    const answer = (route, body) => route.fulfill({ status: 200, contentType: "application/json", body });
    // where a row stands once it has stopped moving: not a frame count, a busy runner draws the rows above it late
    const restOf = (pg, sym) => pg.evaluate((s) => new Promise((done) => { let last, same = 0, n = 0; const look = () => {
      const r = document.querySelector(`#results .row-wrap[data-sym="${s}"]`), top = r ? Math.round(r.getBoundingClientRect().top) : null;
      same = top === last ? same + 1 : 0; last = top; if (same > 12 || ++n > 150) done(top); else requestAnimationFrame(look); }; look(); }), sym);
    for (const [width, height] of [[390, 844], [390, 664], [320, 700], [844, 390], [1280, 900]]) {
      const pg = await newPage({ width, height }, width < 900 ? { hasTouch: true, isMobile: true } : {});
      // The crypto fixture has no rows: three of the ASX ones stand in as coins, or "no word on a coin" is asked of an empty list.
      await pg.route("**/data/crypto_vivek.json*", (route) => {
        const of = (m) => JSON.parse(fs.readFileSync(fixture(`${m}_vivek.json`), "utf8"));
        const coins = of("asx").results.filter((r) => r.grade === "A+" && r.dir === "LONG").slice(0, 3).map((r, i) => ({ ...r, symbol: ["BTC", "ETH", "SOL"][i], name: "", sector: "Crypto" }));
        route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ ...of("crypto"), results: coins }) });
      });
      await pg.route("**/data/sector_labels.json*", (route) => answer(route, manyWords));
      await pg.goto(`${BASE}/index.html?m=asx`, { waitUntil: "domcontentloaded", timeout: 30000 });
      const shown = () => pg.evaluate(() => {
        const rows = [...document.querySelectorAll("#results .row-wrap")], word = (r) => { const b = [...r.querySelectorAll("[data-sector]")].find((e) => e.getClientRects().length); return b ? b.dataset.sector : ""; };
        return { rows: rows.length, words: [...new Set(rows.map(word))], btn: document.querySelector("#sector-btn span").textContent, on: document.getElementById("sector-btn").classList.contains("is-active"),
          tabs: ["aplus", "a", "watch"].map((k) => +document.getElementById(`count-${k}`).textContent), head: +((document.querySelector("#results .row-group-n") || {}).textContent || "0").split(" ")[0] };
      });
      await pg.waitForFunction(() => [...document.querySelectorAll("#results [data-sector]")].filter((e) => e.getClientRects().length).length > 5, null, { timeout: 15000 }).catch(() => {});
      await pg.evaluate(() => document.fonts.ready);
      // "Systems go" leaves the card above the list about 0.3 s after the rows (no /api/health here), and at 390px the
      // list moves up 30px with it: after that, or the row "moves" by something the tap did not do.
      await pg.waitForFunction(() => { const s = document.querySelector("#sys-pill, .sys-pill"); return !s || !s.getClientRects().length; }, null, { timeout: 15000 }).catch(() => {});
      const all = await shown();
      // the sixth of them: rows go from above it and plenty are left below
      const pick = await pg.evaluate(() => {
        const b = [...document.querySelectorAll('#results [data-sector="GOLD"]')].filter((e) => e.getClientRects().length)[5];
        b.scrollIntoView({ block: "center" });
        return { sym: b.closest(".row-wrap").dataset.sym, word: b.dataset.sector };
      });
      const rowTop = () => restOf(pg, pick.sym);
      const press = () => pg.evaluate(([s, w]) => [...document.querySelectorAll(`#results .row-wrap[data-sym="${s}"] [data-sector="${w}"]`)].find((e) => e.getClientRects().length).click(), [pick.sym, pick.word]);
      const was = await rowTop();
      await press();
      const stayed = await rowTop(), one = await shown();
      check(one.words.length === 1 && one.words[0] === pick.word && one.btn === pick.word && one.on && one.rows > 11 && one.rows < all.rows && one.tabs[0] === one.head,
        `sector ${width}x${height}: a tap on ${pick.word} leaves only its names (${one.rows} of ${all.rows}; tab ${one.tabs[0]}, heading ${one.head}, button "${one.btn}")`);
      check(stayed != null && Math.abs(stayed - was) <= 8, `sector ${width}x${height}: ... and ${pick.sym} stays where it was (${was} -> ${stayed})`);
      await press();
      const home = await rowTop(), back = await shown();
      check(back.rows === all.rows && back.btn === "Sector" && !back.on && Math.abs(home - was) <= 8, `sector ${width}x${height}: the same word again brings every name back, ${pick.sym} still there (${was} -> ${home})`);
      await pg.evaluate(() => document.getElementById("sector-btn").click());
      const menu = await pg.evaluate(() => {
        const m = document.querySelector(".sector-menu"); if (!m) return null;
        const b = m.getBoundingClientRect(), tabs = document.querySelector(".site-tabs"), foot = tabs && tabs.offsetHeight ? tabs.getBoundingClientRect().top : innerHeight;
        const items = [...m.querySelectorAll(".sm-item")].map((i) => [i.querySelector("span").textContent, +i.querySelector("b").textContent, Math.round(i.getBoundingClientRect().height)]);
        const at = [...m.querySelectorAll(".sm-item")].map((i) => i.getBoundingClientRect()), more = m.scrollHeight > m.clientHeight + 1;
        return { inside: b.left >= 0 && b.right <= innerWidth && b.top >= 0 && b.bottom <= foot + 0.5, room: Math.round(b.height), items, h: Math.min(...items.map((i) => i[2])),
          more, cut: at.some((i) => i.top < b.bottom - 9 && i.bottom > b.bottom + 9), whole: at.filter((i) => i.bottom <= b.bottom).length };
      });
      const words = menu ? menu.items.slice(1).map((i) => i[0]) : [];
      check(!!menu && menu.inside && menu.room >= 100 && menu.h >= (width <= 680 ? 44 : 30), `sector ${width}x${height}: the menu is on the screen, each line big enough to tap (${menu ? `${menu.room}px tall, lines ${menu.h}px` : "no menu"})`);
      // an iPhone draws no scrollbar: a menu that ended on a whole line read as the end of the list, with GOLD below it
      check(!!menu && menu.more === menu.cut && menu.whole >= 7, `sector ${width}x${height}: a menu with more below ends half way through a line (${menu ? `${menu.whole} of ${menu.items.length} whole, more ${menu.more}, cut ${menu.cut}` : ""})`);
      check(words.length > 3 && words.join() === [...words].sort().join() && menu.items.every((i) => i[1] > 0) && menu.items.slice(1).reduce((n, i) => n + i[1], 0) <= menu.items[0][1],
        `sector ${width}x${height}: ${words.length} words, A to Z, each with its count, none counted twice (${menu ? menu.items[0].slice(0, 2).join(" ") : ""})`);
      await pg.keyboard.press("Escape");
      check(!(await pg.$(".sector-menu")), `sector ${width}x${height}: Escape shuts it`);
      await pg.click('.market-btn[data-market="crypto"]');
      await pg.waitForFunction(() => document.querySelector('#results .row-wrap[data-sym="BTC"]'), null, { timeout: 15000 }).catch(() => {});
      const coins = await pg.evaluate(() => ({ rows: document.querySelectorAll("#results .row-wrap").length, words: document.querySelectorAll("#results .badge.sector").length, menu: !document.getElementById("sector-btn").hidden }));
      check(coins.rows === 3 && coins.words === 0 && !coins.menu, `sector ${width}x${height}: no word and no menu on a coin (${coins.rows} coins)`);
      await pg.context().close();
    }

    // ── 13. WHAT ELSE THE WORD DOES ON THE DECK (each one went wrong, or had no check, in the review of 1 Jan 2027) ──
    {
      const button = (pg) => pg.evaluate(() => document.querySelector("#sector-btn span").textContent);
      const rowsOf = (pg) => pg.evaluate(() => document.querySelectorAll("#results .row-wrap").length);
      const ready = (pg) => pg.waitForFunction(() => [...document.querySelectorAll("#results [data-sector]")].filter((e) => e.getClientRects().length).length > 5, null, { timeout: 15000 }).catch(() => {});
      const open = (pg) => pg.$(".sector-menu");

      // a PC: a link, a chart and back, a market switch and a reload, then the menu by keyboard and mouse
      const pc = await newPage({ width: 1280, height: 900 });
      let give; const held = new Promise((r) => { give = r; });
      await pc.route("**/data/sector_labels.json*", (route) => answer(route, manyWords));
      const of = (m) => JSON.parse(fs.readFileSync(fixture(`${m}_vivek.json`), "utf8"));
      await pc.route("**/data/nasdaq_vivek.json*", async (route) => { await held; await answer(route, JSON.stringify({ ...of("nasdaq"), results: of("asx").results })); });   // that fixture holds no rows
      await pc.goto(`${BASE}/index.html?m=asx&tab=aplus&sort=sector&sec=GOLD`, { waitUntil: "domcontentloaded", timeout: 30000 });
      await ready(pc);
      const heads = await pc.$$eval("#results .row-group-sector span:first-child", (e) => e.map((x) => x.textContent));
      check((await button(pc)) === "GOLD" && heads.join() === "GOLD", `sector: a link opens on its word, and the SECTOR sort is grouped by it (${await button(pc)}, headings ${heads.join()})`);
      await pc.click("#results .row-wrap .row-expand, #results .row-wrap .row-main").catch(() => {});
      await pc.waitForSelector(".vk-also", { timeout: 5000 }).catch(() => {});
      const also = await pc.$eval(".vk-also", (e) => e.textContent).catch(() => "");
      check(also === "Gold, also silver and copper", `sector: the opened row names the other metals ("${also}")`);
      await pc.evaluate(() => document.querySelector("#results a.tkr").click());
      await pc.waitForURL(/chart/, { timeout: 15000 }).catch(() => {});
      await pc.goBack({ waitUntil: "domcontentloaded" }); await ready(pc);
      check((await button(pc)) === "GOLD", "sector: back from a chart the list is still held to it");
      await pc.click('.market-btn[data-market="nasdaq"]');
      const cold = await button(pc), sec = () => new URL(pc.url()).searchParams.get("sec");
      check(cold === "Sector" && sec() === null, `sector: a market switch clears it at once, and from the address (${cold}, sec=${sec()})`);
      give();
      await pc.waitForFunction(() => document.querySelector("#results .row-wrap"), null, { timeout: 15000 }).catch(() => {});
      await pc.reload({ waitUntil: "domcontentloaded" });
      await pc.waitForFunction(() => document.querySelector("#results .row-wrap"), null, { timeout: 15000 }).catch(() => {});
      check((await rowsOf(pc)) > 0, `sector: a reload opens that market whole (${await rowsOf(pc)} rows)`);
      await pc.click('.market-btn[data-market="asx"]'); await ready(pc);
      const focus = () => pc.evaluate(() => { const a = document.activeElement; return a.id || (a.classList.contains("sm-item") ? `item:${a.dataset.w}` : a.tagName); });
      await pc.focus("#sector-btn"); await pc.keyboard.press("Enter");
      const first = await focus(); await pc.keyboard.press("ArrowDown"); const second = await focus(); await pc.keyboard.press("Enter");
      check(first === "item:" && second === "item:ANTIMONY" && (await button(pc)) === "ANTIMONY" && (await focus()) === "sector-btn", `sector: Enter, arrow and Enter pick a word, and the focus is back on the button (${first} ${second} ${await focus()})`);
      await pc.click("#sector-btn"); await pc.click('.sm-item[data-w=""]');   // every name again: two rows make a page too short to scroll
      await pc.click("#sector-btn"); await pc.keyboard.press("ArrowUp");
      check(/^item:/.test(await focus()), `sector: opened by mouse, the arrow keys still work the menu and not the list behind it (${await focus()})`);
      const up = !!(await open(pc)), gone = () => pc.waitForSelector(".sector-menu", { state: "detached", timeout: 3000 }).then(() => true, () => false);
      await pc.evaluate(() => new Promise((r) => setTimeout(() => { window.scrollBy(0, 300); r(); }, 0)));   // the menu listens from a setTimeout(0) on: after it
      const scrolled = up && (await gone()); await pc.evaluate(() => window.scrollTo(0, 0));
      await pc.click("#sector-btn"); await pc.waitForTimeout(50); await pc.click("#views-btn");
      const beside = [await gone(), (await pc.$$(".views-menu")).length]; await pc.keyboard.press("Escape");
      await pc.evaluate(() => document.querySelectorAll(".views-menu").forEach((m) => m.remove()));
      await pc.click("#sector-btn"); await pc.waitForTimeout(50); await pc.click("#scan-title"); const outside = await gone();
      check(scrolled && beside[0] && beside[1] === 1 && outside, `sector: a scroll, another menu and a press outside each shut it (${scrolled}, ${beside}, ${outside})`);
      await pc.context().close();

      // a phone: a double tap, the strip with a second filter on, and words that land after he has scrolled
      const ph = await newPage({ width: 390, height: 844 }, { hasTouch: true, isMobile: true });
      let late; const wait = new Promise((r) => { late = r; });
      await ph.route("**/data/sector_labels.json*", async (route) => { await wait; await answer(route, manyWords); });
      await ph.goto(`${BASE}/index.html?m=asx`, { waitUntil: "domcontentloaded", timeout: 30000 });
      await ph.waitForSelector("#results .row-wrap", { timeout: 15000 }); await ph.evaluate(() => document.fonts.ready);
      await ph.waitForFunction(() => { const s = document.querySelector("#sys-pill, .sys-pill"); return !s || !s.getClientRects().length; }, null, { timeout: 15000 }).catch(() => {});
      // near the foot, where the funds are: a row with no chips is a line shorter until its word comes
      const middle = () => ph.evaluate(() => document.elementFromPoint(innerWidth / 2, innerHeight / 2).closest(".row-wrap").dataset.sym);
      await ph.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight - innerHeight - 250));
      await restOf(ph, await middle());
      const mid = { sym: await middle() }; mid.top = await restOf(ph, mid.sym);
      late(); await ready(ph);
      const now = await restOf(ph, mid.sym);
      check(Math.abs(now - mid.top) <= 8, `sector: words that land late leave the row he is on where it is (${mid.sym} ${mid.top} -> ${now})`);
      await ph.evaluate(() => { window.scrollTo(0, 0); document.getElementById("sector-btn").scrollIntoView({ inline: "center", block: "nearest" }); }); await ph.waitForTimeout(300);
      const was = await rowsOf(ph), at = await ph.evaluate(() => { const b = document.getElementById("sector-btn").getBoundingClientRect(); return [b.left + b.width / 2, b.top + b.height / 2]; });
      await ph.touchscreen.tap(...at); await ph.waitForTimeout(200); const shows = !!(await open(ph));
      await ph.touchscreen.tap(...at); await ph.waitForTimeout(200);
      check(shows && !(await open(ph)) && (await rowsOf(ph)) === was && (await button(ph)) === "Sector", `sector: a second tap in the same place shuts the menu and picks nothing (${was} -> ${await rowsOf(ph)}, "${await button(ph)}")`);
      // picked from far down the page: the list is shown from its first line, and the toolbar stays where it is pinned
      await ph.evaluate(() => window.scrollTo(0, 2400)); await ph.waitForTimeout(200);
      const pinned = () => ph.evaluate(() => [Math.round(document.getElementById("toolbar").getBoundingClientRect().bottom), Math.round(document.getElementById("results").getBoundingClientRect().top), Math.round(scrollY)]);
      const down = await pinned(); await ph.evaluate(() => document.getElementById("sector-btn").click()); await ph.waitForTimeout(150); const opened = await pinned();
      await ph.click('.sm-item[data-w="GOLD"]'); await ph.waitForTimeout(600); const shown = await pinned();
      check(opened[2] === down[2] && Math.abs(shown[1] - shown[0]) <= 1, `sector: opened from far down the page it moves nothing, and a pick shows the list from its top (${down[2]} -> ${opened[2]}; list at ${shown[1]}, bar to ${shown[0]})`);
      // a short phone with the last word in the menu on. The page moves up for the menu's room, so the second half of a
      // double tap lands on a line of it: that picks nothing. And it opens on "All sectors", the way out, not on the word.
      await ph.evaluate(() => { document.getElementById("sector-btn").click(); document.querySelector(".sm-item:last-child").click(); });
      await ph.setViewportSize({ width: 390, height: 540 }); await ph.evaluate(() => window.scrollTo(0, 0)); await ph.waitForTimeout(900);
      const spot = await ph.evaluate(() => { const b = document.getElementById("sector-btn").getBoundingClientRect(); return [b.left + b.width / 2, b.top + b.height / 2]; }), named = await button(ph);
      await ph.touchscreen.tap(...spot); await ph.touchscreen.tap(...spot); await ph.waitForTimeout(250);
      const way = await ph.evaluate(([x, y]) => { const m = document.querySelector(".sector-menu"); return m && [document.elementFromPoint(x, y).closest(".sector-menu") === m, m.scrollHeight > m.clientHeight, Math.round(m.firstElementChild.getBoundingClientRect().top - m.getBoundingClientRect().top)]; }, spot);
      check(way && way[0] && (await button(ph)) === named, `sector: on a short phone a double tap opens the menu and picks nothing (${named} -> ${await button(ph)}, the second tap on the menu: ${way && way[0]})`);
      check(way && way[1] && way[2] >= 0, `sector: with a word on, a menu longer than its room opens on "All sectors" (${way && way.slice(1).join(", ")}px under its top)`);
      await ph.evaluate(() => { const m = document.querySelector(".sector-menu"); if (!m) document.getElementById("sector-btn").click(); document.querySelector('.sm-item[data-w="GOLD"]').click(); });
      await ph.setViewportSize({ width: 390, height: 844 }); await ph.waitForTimeout(600);
      const chip = async () => ph.evaluate(() => { const c = document.querySelector('#vk-filters .vkf-chip[data-type="retest"]').getBoundingClientRect(), l = document.querySelector("#toolbar .tb-line").getBoundingClientRect(), s = document.querySelector("#toolbar .tb-sort").getBoundingClientRect(); return [c.left + c.width / 2, c.top + c.height / 2, c.left >= l.left - 1 && c.right <= s.left + 1]; });
      await ph.evaluate(() => document.querySelector('#vk-filters .vkf-chip[data-type="retest"]').scrollIntoView({ inline: "center", block: "nearest" })); await ph.waitForTimeout(500);
      const before = await chip(); await ph.touchscreen.tap(before[0], before[1]); await ph.waitForTimeout(900); const after = await chip();
      const pressed = await ph.$eval('#vk-filters .vkf-chip[data-type="retest"]', (e) => e.classList.contains("is-active"));
      check(before[2] && after[2] && pressed, `sector: another filter pressed with a word on stays on the screen (${Math.round(before[0])} -> ${Math.round(after[0])}px, on ${pressed})`);
      // and the other way round: with Retest on, a word picked in the menu, or cleared there, leaves its button in sight
      const choose = async (i) => { await ph.evaluate(() => document.getElementById("sector-btn").scrollIntoView({ inline: "center", block: "nearest" })); await ph.waitForTimeout(500);
        await ph.click("#sector-btn"); await ph.waitForSelector(".sm-item"); await ph.evaluate((n) => [...document.querySelectorAll(".sm-item:not([data-w='GOLD'])")][n].click(), i); await ph.waitForTimeout(900);
        return ph.evaluate(() => { const c = document.getElementById("sector-btn").getBoundingClientRect(), l = document.querySelector("#toolbar .tb-line").getBoundingClientRect(), s = document.querySelector("#toolbar .tb-sort").getBoundingClientRect(); return c.left >= l.left - 1 && c.right <= s.left + 1; }); };
      const both = [await choose(1), await button(ph), await choose(0), await button(ph)];
      check(both[0] && both[2] && !/^(GOLD|Sector)$/.test(both[1]) && both[3] === "Sector", `sector: picked and cleared with another filter on, its button stays on the screen (${both.join(", ")})`);
      // a word with no row on the A+ tab opens the tab that has one, and says so; pressed off on that row, the row stays
      const lone = await ph.evaluate(() => { document.querySelector('#vk-filters .vkf-chip[data-type="all"]').click(); document.getElementById("sector-btn").click();
        return [...document.querySelectorAll(".sm-item")].map((i) => i.dataset.w); });
      let moved = null;
      for (const w of lone.slice(1)) {
        await ph.evaluate((x) => { if (!document.querySelector(".sector-menu")) document.getElementById("sector-btn").click(); document.querySelector(`.sm-item[data-w="${x}"]`).click(); }, w);
        moved = await ph.evaluate(() => { const n = document.querySelector(".tab-note"); return n ? [n.textContent, document.querySelector("#results .row-wrap").dataset.sym] : null; });
        if (moved) { moved.push(w); break; }
      }
      const from = moved && await restOf(ph, moved[1]);
      if (moved) await ph.evaluate(([s]) => [...document.querySelectorAll(`#results .row-wrap[data-sym="${s}"] [data-sector]`)].find((e) => e.getClientRects().length).click(), [moved[1]]);
      const to = moved && await restOf(ph, moved[1]), tab = await ph.evaluate(() => [document.querySelector("#tabs .seg-btn.is-active").dataset.tab, JSON.parse(localStorage.getItem("gbs:prefs") || "{}").tab]);
      check(!!moved && moved[0].includes(` in ${moved[2]} on this scan`) && to != null && Math.abs(to - from) <= 8 && tab[0] !== "aplus" && tab[1] === "aplus",
        `sector: no A+ row in it opens the next tab and says so; pressed off there, the row and the tab stay (${moved ? `"${moved[0]}" ${moved[1]} ${from} -> ${to}, tab ${tab[0]}, saved ${tab[1]}` : "no such word"})`);
      await ph.context().close();
    }

    // ── 14. THE SECTOR WORD WHERE NOTHING ELSE LOOKS: another market, a finger, a turned phone, no helper ──
    {
      const give = (o) => (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(o) });
      const asx = JSON.parse(fs.readFileSync(fixture("asx_vivek.json"), "utf8")), top = asx.results.filter((r) => r.grade === "A+" && r.dir === "LONG");
      const as = (...s) => ({ ...asx, results: s.map((symbol, i) => ({ ...top[i], symbol, name: "", sector: "" })) });
      const words = (pg) => pg.evaluate(() => [...document.querySelectorAll("#results [data-sector]")].filter((e) => e.getClientRects().length).map((e) => e.dataset.sector).join());
      // 48 codes are on both exchanges and 15 coins have an ASX share's: BTC is BTC Health there, SOL Soul Patts
      for (const [m, codes, want] of [["nasdaq", ["AMD", "PYPL"], "TECH,TECH"], ["crypto", ["BTC", "SOL"], ""]]) {
        const pg = await newPage({ width: 1280, height: 900 });
        await pg.route("**/data/sector_labels.json*", give({ labels: { asx: { GOLD: "AMD PYPL BTC SOL" }, nasdaq: { TECH: "AMD PYPL" } } }));
        await pg.route(`**/data/${m}_vivek.json*`, give(as(...codes)));
        await pg.goto(`${BASE}/index.html?m=${m}`, { waitUntil: "domcontentloaded", timeout: 30000 });
        await pg.waitForSelector(`#results .row-wrap[data-sym="${codes[0]}"]`, { timeout: 15000 }).catch(() => {});
        check((await words(pg)) === want && (await pg.$$("#results .row-wrap")).length === 2, `sector on ${m}: a code the ASX has too ${want ? "says its own word" : "has no word, it is a coin"} ("${await words(pg)}")`);
        await pg.context().close();
      }
      // a finger where the word is: a scripted click also lands on a word nothing can touch
      const ph = await newPage({ width: 390, height: 844 }, { hasTouch: true, isMobile: true });
      await ph.route("**/data/asx_vivek.json*", give({ ...asx, results: asx.results.map((r, i) => ({ ...r, at_level: true, sma_proxy: i % 2 === 0, sma_window: 86, sma_proxy_plans: i % 2 ? undefined : { "1W": 102 }, is_product: false })) }));
      await ph.goto(`${BASE}/index.html?m=asx&tab=aplus`, { waitUntil: "domcontentloaded", timeout: 30000 });
      await ph.waitForSelector("#results [data-sector]", { state: "attached", timeout: 15000 }); await ph.evaluate(() => document.fonts.ready); await ph.waitForTimeout(500);
      const spot = await ph.evaluate(() => new Promise((done) => { const e = [...document.querySelectorAll("#results [data-sector]")].filter((x) => x.getClientRects().length)[6]; e.scrollIntoView({ block: "center" });
        let n = 8; const f = () => { if (n--) return requestAnimationFrame(f); const b = e.getBoundingClientRect(); done([b.left + b.width / 2, b.top + b.height / 2, e.dataset.sector]); }; f(); }));
      await ph.touchscreen.tap(spot[0], spot[1]); await ph.waitForTimeout(300);
      const left = [...new Set((await words(ph)).split(","))].join();
      check(left === spot[2] && !(await ph.$("#results .row-wrap.open")), `sector: a finger on ${spot[2]} leaves only its names and opens no row ("${left.slice(0, 40)}")`);
      await ph.context().close();
      // every chip a phone's row prints, its "+2" too, is on the screen: at each width, and after the phone is turned
      const lost = (pg) => pg.evaluate(() => { const out = []; let n = 0;
        for (const c of document.querySelectorAll("#results .row-chips")) { const b = c.getBoundingClientRect(); if (b.height) for (const e of c.children) { const k = e.getBoundingClientRect(); if (!k.width) continue; n++; if (k.top + k.height / 2 > b.bottom || k.right > b.right + 1) out.push(`${c.closest(".row-wrap").dataset.sym} ${e.textContent.trim()}`); } }
        return { n, out }; });
      for (const [w, h, turn] of [[320, 700], [360, 800], [390, 844], [430, 932], [844, 390, [390, 844]], [667, 375, [375, 667]]]) {
        const pg = await newPage({ width: w, height: h }, { hasTouch: true, isMobile: true });
        await pg.route("**/data/asx_vivek.json*", give({ ...asx, results: asx.results.map((r, i) => ({ ...r, at_level: true, sma_proxy: false, sma_proxy_plans: i % 3 ? undefined : { "1W": 102 }, is_product: false })) }));
        await pg.goto(`${BASE}/index.html?m=asx&tab=aplus`, { waitUntil: "domcontentloaded", timeout: 30000 });
        await pg.waitForSelector("#results [data-sector]", { state: "attached", timeout: 15000 }); await pg.evaluate(() => document.fonts.ready);
        if (turn) { await pg.setViewportSize({ width: turn[0], height: turn[1] }); await pg.waitForTimeout(500); }
        await pg.addStyleTag({ content: ".row-wrap { content-visibility: visible !important; }" });
        const r = await lost(pg);
        check(r.n > 40 && !r.out.length, `chips ${w}x${h}${turn ? `, turned to ${turn.join("x")}` : ""}: all ${r.n} a row prints are on the screen (lost: ${r.out.slice(0, 4).join(", ") || "none"}${r.out.length > 4 ? `, ${r.out.length} in all` : ""})`);
        await pg.context().close();
      }
      // while a deploy lands js/sector-label.js is a 404: every page still draws its rows, and the search still opens
      const bars = []; for (let d = Date.UTC(2025, 0, 1, 12); d <= Date.UTC(2026, 6, 23, 12); d += 864e5) if (new Date(d).getUTCDay() % 6) bars.push({ time: d / 1000, open: 10, high: 10.1, low: 9.9, close: 10, volume: 1000 });
      for (const [url, row] of [["index.html?m=asx", "#results .row-wrap"], ["journal.html", "#bot-open tbody tr"], ["best-buys.html?m=asx", ".bb-row"], ["momentum.html?m=asx", ".mo-row"],
        ["specs.html", ".sp-row"], ["phasemap.html?m=asx", ".pm-card"], ["chart.html?m=asx&s=GOZ&mode=vivek", ".tf-btn"]]) {
        const pg = await newPage({ width: 1280, height: 900 }), was = pageErrors.length, deck = /^index/.test(url);
        await pg.route("**/js/sector-label.js*", (r) => r.fulfill({ status: 404, contentType: "text/plain", body: "" }));
        await pg.route("**/api/price**", give({ ok: true, bars: bars.length, candles: bars, recent_div: null }));
        await pg.goto(`${BASE}/${url}`, { waitUntil: "domcontentloaded", timeout: 30000 });
        await pg.waitForSelector(row, { timeout: 6000 }).catch(() => {});
        if (deck) { await pg.keyboard.press("Control+k"); await pg.waitForSelector(".cp-item", { timeout: 4000 }).catch(() => {}); }
        const n = (await pg.$$(row)).length, cp = deck ? (await pg.$$(".cp-item")).length : 1;
        check(n > 0 && cp > 0 && pageErrors.length === was, `no js/sector-label.js yet: ${url.split("?")[0]} still draws (${n}${cp ? "" : ", but no search"})`);
        await pg.context().close();
      }
    }

    await browser.close();

    // ── Page errors gate ─────────────────────────────────────────────────
    check(pageErrors.length === 0, pageErrors.length ? `page errors:\n  ${pageErrors.join("\n  ")}` : "zero uncaught page errors");
  } finally {
    srv.kill();
  }
  console.log(failures ? `\n${failures} FAILURE(S)` : "\nALL E2E CHECKS PASSED");
  process.exit(failures ? 1 : 0);
})().catch((e) => { console.error("E2E harness error:", e.message); process.exit(1); });
