/* js/system-backtest.js?v=15 */
/* Live backtest evidence on the SYSTEM page (owner, 2026-09-20).
 *
 * "Every time we run a back test I want the results to be seen on the HOW THE
 * SYSTEM works page."
 *
 * Context that sets the bar: this scanner exists to narrow down plays taken on
 * real money, and the owner trades HIGH CONVICTION LONGS because a backtest
 * said that cohort had the edge. So the page must show what the CURRENT report
 * says, not a number typed in once. Before this, section 4 asserted "~65% win,
 * +0.85R avg" for high conviction while the shipped long-only file put the
 * whole weekly cohort at 51.9% and +0.178R. A hard-coded claim cannot be wrong
 * loudly; it just ages.
 *
 * Reads the two published reports and renders whichever are present:
 *   vivek_backtest_longonly.json  the LONG-ONLY replay — the one that matches
 *                                 how the owner actually trades, so it leads.
 *   vivek_backtest.json           both directions, the canonical record.
 *
 * Honest by construction: every table states its own sample size and the share
 * of the universe it covers, because these replays run a slice, not the market.
 * Missing files, missing cohorts and missing fields all render as a dash — an
 * absent number is shown as absent rather than as a zero.
 */
(() => {
  "use strict";

  const $ = (s) => document.querySelector(s);
  const host = $("#sys-backtest");
  if (!host) return;

  const num = (v) => (typeof v === "number" && isFinite(v) ? v : null);
  const pct = (v) => (num(v) == null ? "—" : `${v.toFixed(1)}%`);
  const r2 = (v) => (num(v) == null ? "—" : (v >= 0 ? "+" : "") + v.toFixed(3));
  const int = (v) => (num(v) == null ? "—" : String(Math.round(v)));
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  /* Positive expectancy is the only thing that matters here, so it is the only
   * thing coloured. Win rate is deliberately NOT coloured: a 45% win rate with
   * a positive R is a good system and colouring it red would teach the wrong
   * lesson every time the page is read. */
  const rCls = (v) => (num(v) == null ? "" : v > 0.0005 ? "bt-pos" : v < -0.0005 ? "bt-neg" : "bt-flat");

  const row = (label, m, note) => {
    if (!m) return `<tr><td>${esc(label)}</td><td colspan="4" class="bt-none">not in this report</td></tr>`;
    return `<tr><td>${esc(label)}${note ? ` <span class="bt-note">${esc(note)}</span>` : ""}</td>` +
      `<td>${int(m.n)}</td><td>${pct(m.win_rate)}</td>` +
      `<td class="${rCls(m.avg_r)}">${r2(m.avg_r)}</td>` +
      `<td>${num(m.profit_factor) == null ? "—" : m.profit_factor.toFixed(2)}</td></tr>`;
  };

  const table = (title, rows) =>
    `<table class="sys-t bt-t"><tr><th>${esc(title)}</th><th>trades</th><th>win</th>` +
    `<th>avg R</th><th>profit factor</th></tr>${rows}</table>`;

  function coverageLine(d) {
    const cov = d.coverage || {};
    const parts = Object.keys(cov).sort().map((m) => {
      const c = cov[m] || {};
      const got = num(c.priced) == null ? c.symbols : c.priced;      // names whose prices came back
      const p = num(got) != null && num(c.universe) ? 100 * got / c.universe : num(c.sampled_pct);
      return `${esc(m.toUpperCase())} ${int(got)}/${int(c.universe)}` +
             (p == null ? "" : ` (${p.toFixed(1)}%)`) +
             (c.kept ? ` from ${c.generated_at ? `the ${esc(String(c.generated_at).slice(0, 10))}` : "an earlier"} run` : "");
    });
    const p = d.params || {};
    return `<p class="bt-cov"><strong>Sample:</strong> ${parts.join(" · ") || "—"} ` +
      `over ${esc(p.period || "?")}, ${esc(p.timeframes ? p.timeframes.join("/") : "?")}. ` +
      `This is a SLICE of each market, not the whole of it — the percentages above are the coverage.</p>`;
  }

  /* NO TIME STOP (22 Dec 2026). The walk-forward replay behind these tables,
   * and behind the by-market card's replay column, never closes a trade on
   * the clock: a trade leaves at its stop, its trail or its last target
   * (scanner/vivek_backtest.py), and each report says so itself by listing
   * `time_stop` under portfolio.params.not_simulated. The live book closes a
   * trade that has not reached TP1 after max_hold_days, and that one rule made
   * 116 of its 169 rules closes by 22 Dec 2026. So a replay R is not what the
   * live exit rule would have made, and the card showed +0.107R and +0.261R
   * beside -0.247R and -0.302R live with nothing to say the two were not like
   * for like. The page now says it in words wherever it shows a replay R.
   * `hold` is bot_rules.json max_hold_days off the page's one rules read: a
   * number of days; 0 = the live time stop is off, so there is nothing to
   * say; null = not read (the label stays, without the day count). */
  const holdOf = (rules) => (rules && num(rules.max_hold_days) != null ? rules.max_hold_days : null);
  const liveTimeStop = (hold) => (hold > 0
    ? `the live book closes a trade that has not reached TP1 after ${int(hold)} days`
    : `the live book closes a trade that stalls short of TP1 on its time stop`);
  const listsTimeStop = (d) => {
    const ns = (((d || {}).portfolio || {}).params || {}).not_simulated;
    return Array.isArray(ns) && ns.some((x) => /^time_stop\b/.test(String(x)));
  };
  // One line under a report's sample line, only when THAT report says its
  // exits had no time stop: a report that models one, or does not say, gets
  // no line.
  function exitLine(d, hold) {
    if (hold === 0 || !listsTimeStop(d)) return "";
    return `<p class="bt-cov"><strong>Exits:</strong> no time stop in this replay, ` +
      `so it is not the live exit rule: ${liveTimeStop(hold)}; here it runs until its stop or a target.</p>`;
  }

  /* REFINE200 #184: one report, one population. The long-only report reads
   * the *_long cohorts (falling back to the unsuffixed ones, which in that
   * file ARE long-only); the both-directions report reads the unsuffixed,
   * both-direction cohorts. Before this, the both-directions block read the
   * *_long keys first, so its conviction / timeframe / trigger tables summed
   * to the 837 longs while its grade table and Overall counted all 1,457 —
   * one table set whose rows did not add up to its own total. The per-cell
   * table is long-only by construction and says so in that block. */
  const pick = (res, key, longOnly) =>
    (longOnly ? (res[key + "_long"] || res[key]) : res[key]) || {};

  function block(d, title, lead, longOnly, hold) {
    const res = d.results || {};
    const conv = pick(res, "by_conviction", longOnly);
    const gen = d.generated_at ? String(d.generated_at).slice(0, 10) : "—";

    let html = `<h3 class="bt-h">${esc(title)} <span class="bt-when">run ${esc(gen)}</span></h3>`;
    html += `<p class="bt-lead">${lead}</p>`;
    html += coverageLine(d);
    html += exitLine(d, hold);

    // The cohort the owner actually trades leads the panel. The rule that
    // produced it travels with the report (conviction_rule, since 2026-09-20):
    // a file written under the old "weekly reclaim, A/A+ or strong structure"
    // definition says so beside the row instead of wearing the new label.
    const rule = res.conviction_rule ||
      "weekly reclaim, A/A+ or strong structure (the rule BEFORE 2026-09-20 — next run re-measures the widened one)";
    html += table("High conviction", [
      row("🎯 High conviction", conv.high, rule),
      row("Everything else", conv.rest),
    ].join(""));
    if (!conv.high) {
      html += `<p class="bt-none">This report predates the high-conviction cohort. ` +
        `The next backtest run fills it in.</p>`;
    }
    // The four cells the widened rule is built from, one at a time (long only).
    const cells = res.by_conviction_cell_long;
    if (cells && Object.keys(cells).length) {
      html += table(longOnly ? "By conviction cell" : "By conviction cell (longs)",
        Object.keys(cells).map((k) => row(k, cells[k])).join(""));
    }

    const byTf = pick(res, "by_timeframe", longOnly);
    html += table("By timeframe", ["1W", "3D", "1D"].map((k) => row(k, byTf[k])).join(""));

    const byGrade = res.by_grade || {};
    html += table("By grade", ["A+", "A"].map((k) => row(k, byGrade[k])).join(""));

    const byEt = pick(res, "by_entry_type", longOnly);
    html += table("By entry trigger",
      ["reclaim", "retest", "break"].map((k) => row(k, byEt[k])).join(""));

    html += table("Overall", row("all trades in this report", res.overall));
    return html;
  }

  // S8 (audit 2026-12-02): every read carries a timeout, so a stalled
  // connection becomes a failure instead of "Loading…" until the OS gives up.
  // This page has no PM.fetchTimeout. A FAILED read (dropped, timed out, a
  // 5xx) is told apart from an ABSENT report (a 404, an unreadable body): the
  // first gets a retry, the second the "not published yet" line.
  const FETCH_TIMEOUT_MS = 15000;
  const FAILED = { failed: true };
  const fetchT = (url, opts) => fetch(url, VivekUtil.timedInit(opts, FETCH_TIMEOUT_MS));   // js/util.js
  const load = (f) => fetchT(f, { cache: "no-cache" })
    .then((r) => (r.ok ? r.json().catch(() => null) : (r.status === 404 ? null : FAILED)),
          () => FAILED);

  /* BY MARKET, THREE READINGS SIDE BY SIDE (the owner's "20 more" #7, 2 Nov):
   * the 10-year long-only replay under the bot's own entry rule and the paper
   * book's rules closes (bot_rules.json `evidence_by_market`, scanner/run.py),
   * and A+ longs against the index over 20 sessions -- read here straight off
   * the evidence pipeline's edge_summary.json, which the engine is fenced from
   * reading. Nothing is re-derived; a reading a file lacks is a dash. */
  const pctPts = (v) => (num(v) == null ? "—" : `${v >= 0 ? "+" : ""}${(v * 100).toFixed(1)}%`);
  const indexOf = (edge, m) => {
    const x = (((((edge || {}).by_market || {})[m] || {}).baseline_aplus || {})["20"] || {}).excess;
    const lg = (x && x.long) || null;
    return lg && num(lg.mean) != null ? { n: lg.n, mean: lg.mean } : null;
  };
  function marketCard(ev, edge, hold) {
    if (!ev || typeof ev !== "object") return "";
    const mkts = ["asx", "nasdaq", "crypto"].filter((m) => ev[m]);
    if (!mkts.length) return "";
    const cell = (m, money) => !m || num(m.n) == null || !m.n ? `<td class="bt-none">—</td>`
      : `<td class="${rCls(money ? m.mean : m.avg_r)}">${money ? pctPts(m.mean) : r2(m.avg_r) + "R"}` +
        ` <span class="bt-note">n ${int(m.n)}</span></td>`;
    const bt0 = (ev[mkts[0]] || {}).backtest || {};
    // The replay column is the long-only walk-forward backtest (scanner/run.py
    // _evidence_by_market), which has no time stop: said in the column's own
    // heading, at the figure, and in the lead (tests/test_system_card_labels.py
    // holds the label to that source). It is also cut to the bot's entry rule as
    // it stands now, while the live column is every rules close the book has
    // made (on 2026-12-22 only 63 of 169 were in the current setups: too few a
    // market for a column of their own), so the lead and the heading say so.
    const noTs = hold !== 0;
    return `<h3 class="bt-h">By market, three readings <span class="bt-when">replay run ` +
      `${esc(String(bt0.generated_at || "—").slice(0, 10))}</span></h3>` +
      `<p class="bt-lead">Side by side so a market's story reads in one line: what a trade ` +
      `made in the ${esc(bt0.period || "")} replay of the bot's own entry rule as it stands now, what one made ` +
      `among all the trades the paper bot has closed by its own rules (every set of them and every setup, ` +
      `dropped ones included), and how A+ longs did against the market's index over 20 sessions. ` +
      (noTs ? `<strong>The replay has no time stop, so it is not the live exit rule:</strong> ` +
        `${liveTimeStop(hold)}, while the replay holds it until its stop or a target. ` : "") +
      `Different samples and periods — read them as three witnesses, not one number.</p>` +
      `<table class="sys-t bt-t bt-mkt"><tr><th>market</th><th>replay${noTs ? ", no time stop" : ""}, avg R</th>` +
      `<th>the bot's closed trades, all rules and setups, avg R</th><th>A+ longs vs the index, 20 sessions</th></tr>` +
      mkts.map((m) => `<tr><td>${esc(m.toUpperCase())}</td>${cell(ev[m].backtest)}` +
        `${cell(ev[m].live)}${cell(indexOf(edge, m), true)}</tr>`).join("") + `</table>`;
  }
  /* HOW OFTEN A TRADE LIKE THIS WINS (owner, 25 Dec 2026: "really highlight
   * statistically which trades pay best or have the best probability"). The tests
   * behind the deck's "55% win", from data/plan_odds_test.json: shares first, then
   * coins and far stops, each run once on years the formula had never seen
   * (docs/DECISIONS_2026-10-14.md, its last two sections). None is rerun, so no
   * scan writes the file. The first one found no kind of setup that paid best:
   * said here, and nowhere drawn as a colour. */
  const PAY_RULE = { calm: "the calmest fifth of the list against the wildest",
    crowd: "the fifth furthest above the price of their year's busiest days against the fifth furthest below it" };
  function oddsCard(t) {
    if (!t || t.v !== 1 || !Array.isArray(t.chance)) return "";
    const month = (ym) => { const [y, m] = String(ym).split("-"); return `${"Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ")[m - 1]} ${y}`; };
    const p1 = (v) => (num(v) == null ? "—" : `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(1)}%`);
    const n0 = (v) => (num(v) == null ? "—" : Math.round(v).toLocaleString("en-AU"));
    const hi = t.high || {}, lo = t.rest || {}, pay = t.pay || {}, fee = t.broker_minimum, two = [["t1", "Target 1"], ["stop", "The stop first"]];
    const later = t.later || [], coins = t.coins, WHO = { coins: "Coins", asx: "ASX", nasdaq: "NASDAQ" };
    const one = (m, name) => (pay[m] ? `on ${name}, ${PAY_RULE[pay[m].rule] || "the best rule"} (${pay[m].r < 0 ? "−" : "+"}${Math.abs(pay[m].r)}R, ${pay[m].errors.toFixed(1)} times its own error)` : "");
    return `<h3 class="bt-h">How often a trade like this wins <span class="bt-when">tested once, ${esc(t.run)}</span></h3>` +
      `<p class="bt-lead">The “% win” on the deck: how many in 100 trades of that shape make money inside 28 days when bought at the last close, after ` +
      `about 0.1% in fees. It comes from how far the stop and target 1 are and how much the share moves in a day. Nothing in it was fitted to results. ` +
      `On ${n0(t.setups)} ASX and NASDAQ setups it had never seen, ${esc(month(t.from))} to ${esc(month(t.to))}, it said ${t.said.toFixed(1)} in 100 and ${t.made.toFixed(1)} made money. ` +
      two.map(([k, name]) => (t[k] ? `${name}: said ${t[k].said.toFixed(1)}, was ${t[k].was.toFixed(1)}. ` : "")).join("") +
      `No number on a row means its kind was not tested, not that the chance is low.</p>` +
      `<table class="sys-t bt-t"><tr><th>It said</th><th>made money</th><th>setups</th><th>average a trade</th></tr>` +
      t.chance.map((c) => `<tr><td>${int(c.said)} in 100</td><td>${int(c.made)}</td><td>${n0(c.setups)}</td><td>${p1(c.pct)}</td></tr>`).join("") + `</table>` +
      `<p class="bt-cov">Steps with fewer than ${int(t.least_setups)} setups are left out.</p>` +
      `<p class="bt-lead"><strong>A high chance did not pay more.</strong> The setups it put at ${int(t.high_from)} or more won ${int(hi.made)} in 100, but the wins ` +
      `averaged ${p1(hi.wins)} and the losses ${p1(hi.losses)}. The rest won ${int(lo.made)} in 100, ${p1(lo.wins)} against ${p1(lo.losses)}. ` +
      (fee ? `And a broker's minimum eats a small win: at A$${fee.asx} a deal on A$${n0(fee.on)}, the ASX setups it put at ${int(t.high_from)} or more made money ` +
        `${int(fee.asx_high_made)} times in 100, not ${int(fee.asx_high_before)}. ` : "") +
      `The whole market moves it too: single half-years were up to ${int(t.worst_half_year)} in 100 out here, and up to ${int(t.worst_before)} in the years before.</p>` +
      (later.length ? `<p class="bt-lead"><strong>Coins, and trades with a stop more than 25% away,</strong> sat their own test the same day, on the same years. The formula ` +
        `is the same; a coin gets 28 trading days, not 21, and about ${coins.fee}% in fees.</p>` +
        `<table class="sys-t bt-t"><tr><th>Tested</th><th>it said</th><th>made money</th><th>setups</th></tr>` +
        later.map((c) => `<tr><td>${WHO[c.who]}, stop ${c.stop === "far" ? "over 25% away" : "within 25%"}</td><td>${c.said.toFixed(1)} in 100</td><td>${c.made.toFixed(1)}</td><td>${n0(c.setups)}</td></tr>`).join("") + `</table>` +
        `<p class="bt-lead">All four are inside the limits set beforehand, but the number ran high on coins (about ${int(coins.said - coins.made)} in 100) and on the ASX's far stops (about ` +
        `${int(later.filter((c) => c.who === "asx").reduce((_, c) => c.said - c.made, 0))}). A coin's is the roughest: coins rise and fall together, so single half-years were up to ${int(coins.worst_half_year)} in 100 out, and ` +
        `the ${n0(coins.setups)} setups are in ${int(coins.names)} coins still traded today; the ones that died are not in the test, which flatters it. A chance that failed its test (TP1 on ` +
        `coins with a near stop, TP1 and the stop on the ASX with a far one) is left out of the opened row.</p>` : "") +
      `<p class="bt-lead"><strong>Which kind of setup pays best? None showed it.</strong> About ${n0(pay.tried)} ideas were tried on the years before. The best one ` +
      `for each market was then tested once on these years: ${[one("asx", "the ASX"), one("nasdaq", "NASDAQ")].filter(Boolean).join("; ")}. ` +
      `The mark set beforehand was ${pay.needed} times, so no row on the deck is coloured for it.</p>`;
  }
  function showOdds() {
    const el = $("#sys-odds");
    if (!el) return;
    load("data/plan_odds_test.json").then((t) => paint(t === FAILED
      ? `<p class="bt-none">The win-chance test could not be loaded (connection problem).</p>` : oddsCard(t), el));
  }

  // The page's one rules read (nav.js window.VivekBook, loaded before this
  // script). Without it there is no card -- never a second download.
  const rulesRead = () => (typeof window !== "undefined" && window.VivekBook && window.VivekBook.rules
    ? Promise.resolve(window.VivekBook.rules()).catch(() => null) : Promise.resolve(null));

  function show() {
    const rules = rulesRead();
    return Promise.all([
      load("data/vivek_backtest_longonly.json"),
      load("data/vivek_backtest.json"),
      rules,
      // The index column's file, only when there is a card to put it in.
      rules.then((r) => (r && r.evidence_by_market ? load("data/edge_summary.json") : null)),
    ]).then(render).catch(() => {
      paint(`<p class="bt-none">The backtest reports could not be loaded.</p>`);
    });
  }

  // A failed read ends on a line that says so and a retry, never on
  // "Loading…" and never on "not published yet".
  const RETRY_ID = "bt-retry";
  function failedHTML(what) {
    return `<p class="bt-none">${esc(what)} could not be loaded (connection problem). ` +
      `<button type="button" class="market-btn pm-retry" id="${RETRY_ID}">Tap to retry</button></p>`;
  }
  function wireRetry() {
    const b = typeof document.getElementById === "function" ? document.getElementById(RETRY_ID) : null;
    if (b && typeof b.addEventListener === "function") {
      b.addEventListener("click", () => { b.disabled = true; showOdds(); show(); });
    }
  }

  /* UI100 review (2026-10-20): the reader's place survives the swap. The
   * tables are ~1,700-2,400px taller than the "Loading…" line, and the
   * browser's own scroll anchoring keeps the TOP of the viewport still --
   * which, for a reader who came back UP into section 8 from section 9, is
   * section 8's last paragraph, so section 9 (what they were reading) went
   * ~2,000px down the page with scrollY unchanged (overflow-anchor on the
   * host does not help; the host sat ~+195px down the screen). So when the
   * "Loading…" line is above the top third of the screen -- or above the
   * screen altogether -- most of what is being read is BELOW it: the element
   * after it (the next section) is held where it was and the tables open
   * above it. Lower down the screen (a reader scrolling down into section 8,
   * or one who scrolled up past the line and is reading section 8's opening)
   * and after a jump to #backtest, the plain behaviour stays: the tables
   * grow below what is being read. The browser's anchoring is off for the
   * one swap so the page is moved once, by us, not twice. */
  const READ_LINE = 1 / 3;     // of the viewport's height, from its top
  let keepBelow = false;       // false for a #backtest jump: its heading stays put
  const nextAfter = (el) => {
    while (el && !el.nextElementSibling) el = el.parentElement;
    return el ? el.nextElementSibling : null;
  };
  function paint(html, el = host) {
    const next = keepBelow ? nextAfter(el) : null;
    let before = null;
    if (next && el.getBoundingClientRect().top < window.innerHeight * READ_LINE) {
      before = next.getBoundingClientRect().top;
    }
    const root = before == null ? null : (document.scrollingElement || document.documentElement);
    const anchor = root ? root.style.overflowAnchor : "";
    if (root) root.style.overflowAnchor = "none";
    el.innerHTML = html;
    if (root) {
      const moved = next.getBoundingClientRect().top - before;
      if (moved) window.scrollBy(0, moved);
      root.style.overflowAnchor = anchor;
    }
  }

  function render([lo0, both0, rules, edge0]) {
    const isFailed = (x) => x === FAILED;
    const lo = isFailed(lo0) ? null : lo0, both = isFailed(both0) ? null : both0;
    const edge = isFailed(edge0) ? null : edge0;
    const hold = holdOf(rules);
    const card = marketCard(rules && rules.evidence_by_market, edge, hold);
    if (!lo && !both) {
      paint(card + (isFailed(lo0) || isFailed(both0)
        ? failedHTML("The backtest reports")
        : `<p class="bt-none">No backtest report is published yet.</p>`));
      wireRetry();
      return;
    }
    let html = card;
    if (lo) {
      html += block(lo, "Long-only replay",
        "The one that matches the direction these plays are traded in: longs only, " +
        "no shorts. Read this first.", true, hold);
    }
    if (both) {
      html += block(both, "Both directions",
        "The canonical record, longs and shorts together. Kept because it is the " +
        "full picture, not because it is the one being traded.", false, hold);
    }
    if (isFailed(lo0) || isFailed(both0)) {
      html += failedHTML(isFailed(lo0) ? "The long-only report" : "The both-directions report");
    }
    paint(html);
    wireRetry();
  }

  // UI100 #99 (2026-10-20): the two reports are ~1.8 MB together and sit in
  // section 8 of 12, so they load as the section comes within ~1.5 screens
  // BELOW the viewport (or into it), not on page open. The margin is below
  // only, and the top 150px (the sticky header) does not count: a contents
  // jump to section 9 leaves section 8's last few pixels under the header,
  // and loading there would push the section the reader jumped to ~2,000px
  // down the page. A link straight to #backtest (or a jump to it) loads them
  // at once; no IntersectionObserver (old browser, the test sandbox) means
  // load now, as before. UI100 review (2026-10-20): coming back UP into
  // section 8 still loads them (the reader is reaching the section), and
  // paint() above keeps the section they came from where it was.
  let started = false;
  const start = () => { if (!started) { started = true; showOdds(); show(); } };
  const atBacktest = () => typeof location !== "undefined" && location.hash === "#backtest";
  const IO = typeof window !== "undefined" ? window.IntersectionObserver : undefined;
  if (!IO || atBacktest()) { start(); return; }
  keepBelow = true;
  const io = new IO((entries) => {
    if (entries.some((e) => e.isIntersecting)) { io.disconnect(); start(); }
  }, { rootMargin: "-150px 0px 1200px 0px" });
  io.observe(host);
  window.addEventListener("hashchange", () => {
    if (atBacktest()) { keepBelow = false; io.disconnect(); start(); }
  });
})();
