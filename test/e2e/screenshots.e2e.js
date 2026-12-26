/* Mobile screenshot matrix (UI backlog #40).
 *
 * Captures every key page at the three phone widths the owner actually uses
 * (360 / 390 / 430) so a human — or a future diffing step — can eyeball the
 * mobile layout each run. In CI these land as an uploaded artifact
 * (test.yml). Also asserts zero horizontal overflow at each width and fails
 * the run if any page overflows, so a regression can't slip through silently.
 *
 * Local: node test/e2e/screenshots.e2e.js  (writes to test/e2e/__shots__/)
 *   PW_CHROMIUM=/path/to/chromium to point at a prebuilt browser.
 *
 * FIXTURE DATA (REFINE200, 2026-10-14): every /data/ request is served from
 * test/e2e/fixtures/data (a missing fixture is a 404), the set screenshot-diff
 * pins. The overflow gate used to draw 11 pages from the LIVE scan and book, so
 * a long name or a wide number in that day's tape could fail the next code push.
 */
const { spawn } = require("child_process");
const net = require("net");
const fs = require("fs");
const path = require("path");

let chromium;
try { ({ chromium } = require("playwright")); }
catch (_) { ({ chromium } = require("/home/claude/.npm-global/lib/node_modules/playwright")); }

const ROOT = path.join(__dirname, "..", "..", "public");
const FIXTURES = path.join(__dirname, "fixtures");
const OUT = path.join(__dirname, "__shots__");
const PORT = Number(process.env.E2E_PORT) || 8944;
const BASE = `http://localhost:${PORT}`;
const WIDTHS = [360, 390, 430];
// Every nav page that draws only our own content. system.html joined on
// 2026-10-05 after it scrolled 109px sideways at 390px with nothing here to
// notice. sectors.html stays out: its TradingView calendar is third-party
// content, and this gate is about our layout.
const PAGES = ["index.html", "journal.html", "phasemap.html", "specs.html", "chart.html",
  "system.html", "momentum.html", "best-buys.html", "alerts.html", "phasemap-insights.html", "about.html"];

const waitPort = (port, tries = 50) => new Promise((res, rej) => {
  const poke = (n) => {
    const s = net.connect(port, "127.0.0.1");
    s.once("connect", () => { s.destroy(); res(); });
    s.once("error", () => { s.destroy(); n ? setTimeout(() => poke(n - 1), 200) : rej(new Error("server never came up")); });
  };
  poke(tries);
});

let failures = 0;
(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const srv = spawn("python3", ["-m", "http.server", String(PORT), "--bind", "127.0.0.1"], { cwd: ROOT, stdio: "ignore" });
  try {
    await waitPort(PORT);
    const opts = process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {};
    const browser = await chromium.launch(opts);
    // The widths run side by side, each in its own context: one after another
    // they were a quarter of the browser job, the job CI waits for (2026-12-21).
    await Promise.all(WIDTHS.map(async (w) => {
      const ctx = await browser.newContext({ viewport: { width: w, height: 900 }, isMobile: true, hasTouch: true, serviceWorkers: "block" });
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
      await page.addInitScript(() => { try { localStorage.setItem("gbs:onboarded", "1"); } catch (_) {} });
      for (const pg of PAGES) {
        try {
          await page.goto(`${BASE}/${pg}`, { waitUntil: "domcontentloaded", timeout: 30000 });
          await page.waitForTimeout(1600);
          const over = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1);
          const name = `${pg.replace(".html", "")}_${w}.png`;
          await page.screenshot({ path: path.join(OUT, name), fullPage: false });
          console.log(`${over ? "OVERFLOW" : "ok  "}  ${name}`);
          if (over) failures++;
        } catch (e) {
          console.log(`ERROR   ${pg} @${w}: ${e.message}`);
          failures++;
        }
      }
      await ctx.close();
    }));
    await browser.close();
  } finally {
    srv.kill();
  }
  console.log(failures ? `\n${failures} overflow/error(s)` : `\nAll ${WIDTHS.length * PAGES.length} shots captured, zero overflow`);
  process.exit(failures ? 1 : 0);
})().catch((e) => { console.error("matrix harness error:", e.message); process.exit(1); });
