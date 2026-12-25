/* js/phasemap-insights.js?v=14 */
/* Insights page — live numbers (2026-07-03). The findings render from the
   LATEST weekly backtest artefacts (public/data/phasemap/stats/*.json)
   instead of hand-written figures that silently rot. If the stats files are
   missing, the static text (last committed run) stays as the fallback. */
(() => {
  "use strict";

  // S8 (audit 2026-12-02): a hung connection becomes a rejection after this
  // long (the static fallback text then stays), instead of never settling.
  // This page has no PM.fetchTimeout.
  const FETCH_TIMEOUT_MS = 15000;
  const fetchT = (url, opts) => fetch(url, VivekUtil.timedInit(opts, FETCH_TIMEOUT_MS));   // js/util.js
  const grab = (url) => fetchT(url, { cache: "no-cache" })
    .then((r) => (r.ok ? r.json() : null)).catch(() => null);
  const spct = (x) => (x == null ? "—" : (x >= 0 ? "+" : "") + (x * 100).toFixed(1) + "%");
  const hit = (c) => (c && c.t1_hit_pct != null ? c.t1_hit_pct + "%" : "—");

  // How a stats file counted a purchase (phasemap/backtest/report.py FILL_RULE).
  // "touch": bought only when price came back to the entry level. A file with no
  // such field also booked the signals that never came back, at the signal's
  // close: the ones that ran away, so its gains read too high. The two markets
  // can differ: one Yahoo cut short keeps its old file another week.
  const touched = (d) => !!d && d.fill_rule === "touch";
  const stillCount = (what, reads) => `${what} still count signals whose price never came back to ` +
    `the entry level, so they read ${reads}; the next weekly replay corrects them.`;
  const leftOut = (...shares) => "Signals whose price never came back to the entry level were never " +
    `bought and are left out of the gains: ${shares.join(", ")}.`;
  const away = (s) => Math.round((100 * s.never_filled) / (s.filled + s.never_filled || 1)) + "%";
  // Owner, 24 Dec 2026 (his number 22): the first-target rate reads like an
  // edge and is not one. Made-up prices with nothing in them hit T1 42% to
  // 44% of the time (docs/DECISIONS_2026-10-14.md), so every card that prints
  // the rate carries this sentence. An evidence note, not a disclaimer. The
  // page's typed fallback carries the same words (test/phasemap_page.test.js).
  const T1_NOTE = "Prices with nothing in them close through the first target about 42% to 44% of the time, so this rate is no sign of an edge.";
  const t1Note = `<span class="pm-lg-note">${T1_NOTE}</span>`;
  const set = (id, term, html) => {
    const el = document.getElementById(id);
    if (el) el.innerHTML = `<span class="pm-lg-term">${term}</span>${html}`;
  };

  // The bot's own share of the long-only report: the replay half of
  // bot_rules.json `evidence_by_market` (scanner/run.py), off the one rules
  // read nav.js already makes here. Files of two different runs, or no rules:
  // where the figure is instead of the figure.
  const rulesRead = typeof window !== "undefined" && window.VivekBook && window.VivekBook.rules
    ? Promise.resolve(window.VivekBook.rules()).catch(() => null) : Promise.resolve(null);
  const botsOwn = (rules, vb) => {
    const own = Object.values((rules && rules.evidence_by_market) || {})
      .map((m) => m && m.backtest).filter((b) => b && b.n);
    const n = own.reduce((a, b) => a + b.n, 0);
    if (!n || own.some((b) => b.generated_at !== vb.generated_at))
      return "The bot's own rule takes only some of them: see section 8 of the System page. ";
    const r = own.reduce((a, b) => a + b.n * b.avg_r, 0) / n;
    return `The bot's own rule takes ${n} of them: ${r >= 0 ? "+" : ""}${r.toFixed(3)}R expectancy. `;
  };
  // The report says itself that its exits have no time stop; the bot's have.
  const noTimeStop = (vb) => [].concat(((vb.portfolio || {}).params || {}).not_simulated || [])
    .some((x) => /^time_stop\b/.test(x));

  // VIVEK walk-forward replay — fills independently of the PhaseMap stats.
  // REFINE200 #193: the LONG-ONLY report leads (the bot is long-only since
  // 2026-09-21); the both-directions report (shorts included) is only the
  // fallback, and the card says which it read. Neither is the trades the bot
  // takes, as the label had it: 252 of the long-only 1,841 (22 Dec 2026).
  Promise.all([grab("data/vivek_backtest_longonly.json"), grab("data/vivek_backtest.json"), rulesRead])
    .then(([lo, both, rules]) => {
      const pickVb = [[lo, "long-only, every armed A+ or A setup"], [both, "both directions, shorts included"]]
        .find(([d]) => d && d.results && d.results.overall && d.results.overall.n);
      if (!pickVb) return;
      const [vb, which] = pickVb;
      const r = vb.results;
      const o = r.overall;
      const lv = r.by_level_tf || {};
      const cohort = (m, label) => (m && m.n
        ? `${label}: ${m.n} trades, ${m.win_rate}% win, ${m.expectancy_r >= 0 ? "+" : ""}${m.expectancy_r}R exp` : null);
      const parts = [cohort(lv.weekly, "Weekly-200"), cohort(lv["3d"], "3-Day-200"),
                     cohort(lv.h4, "Daily-200 (H4 proxy)")].filter(Boolean).join(" · ");
      const pf = o.profit_factor === null ? "∞" : o.profit_factor;
      set("fi-vivek", "VIVEK, replayed with real management",
        `${o.n} walk-forward trades (${which}; ${(vb.params && vb.params.period) || ""}, real engine, ` +
        `next-bar-open fills, stop-first, ${noTimeStop(vb) ? "no time stop, " : ""}costs included): ${o.win_rate}% win rate, ` +
        `${o.expectancy_r >= 0 ? "+" : ""}${o.expectancy_r}R expectancy, profit factor ${pf}, ` +
        `${o.total_r >= 0 ? "+" : ""}${o.total_r}R total. ${botsOwn(rules, vb)}By signal level — ${parts || "n/a"}. ` +
        `Where a level's expectancy holds up is where its badge earns a place on the chart.`);
    });

  // REFINE200 #193: the section heading's signal count is the sum of the
  // stats files' all.n (it was a typed "17,180" while the files said 29,008).
  const yearsOf = (p) => { const m = /^(\d+)y$/.exec(String(p || "")); return m ? `${m[1]}-YEAR` : ""; };
  function signalHeading(stats) {
    const live = stats.filter((d) => d && d.all && typeof d.all.n === "number");
    if (!live.length) return null;
    const total = live.reduce((a, d) => a + d.all.n, 0);
    const yrs = yearsOf(live[0].period);
    return `WHAT THE ${yrs ? yrs + " " : ""}REPLAY MEASURED (${total.toLocaleString("en-AU")} SIGNALS ` +
      `ACROSS ${live.length} MARKET${live.length === 1 ? "" : "S"})`;
  }
  Promise.all(["asx", "nasdaq", "crypto"].map((m) => grab(`data/phasemap/stats/${m}.json`)))
    .then((stats) => {
      const h = document.getElementById("fi-heading");
      const text = signalHeading(stats);
      if (h && text) h.textContent = text;
    });

  Promise.all([
    grab("data/phasemap/stats/asx.json"),
    grab("data/phasemap/stats/nasdaq.json"),
    grab("data/phasemap/stats/specs_asx.json"),
  ]).then(([asx, nas, sp]) => {
    if (!asx || !asx.cohorts) return;   // no artefacts yet — keep static text
    const c = asx.cohorts, n = (nas && nas.cohorts) || {};

    const gen = document.getElementById("fi-generated");
    if (gen) gen.textContent = `${asx.generated}, ruleset v${asx.ruleset_version}` +
      `${asx.priced ? `, ${asx.priced.toLocaleString()} of ${asx.universe.toLocaleString()} ASX names` : ""}`;

    if (c["liquid"] && c["illiquid"])
      set("fi-liquidity", "Liquid names and thin names, counted apart",
        `ASX liquid names: ${hit(c["liquid"])} closed through T1 inside 20 sessions with ` +
        `${spct(c["liquid"].mae)} average worst drawdown. Illiquid names: ` +
        `${hit(c["illiquid"])} and ${spct(c["illiquid"].mae)}. Stocks ≥$1: ` +
        `${hit(c["price >= $1"])} hit. Cents stocks: ${hit(c["cents (<$1)"])}. ` +
        (touched(asx) ? "The drawdowns leave out signals whose price never came back to the entry " +
          "level; the hit rates count them. " : `${stillCount("The drawdowns", "too mild")} `) +
        "The sweep the engine looks for needs resting orders to run, and thin names have few, so the two " +
        "groups are counted apart; the HIDE ILLIQUID toggle shows the liquid end alone. Neither figure is an " +
        "edge: no rule in PhaseMap has been shown to beat similar shares or an index fund (four-way test, " +
        "23 Dec)." + t1Note);

    if (n["tier A+"] && c["tier A+"])
      set("fi-aplus", "A+ means different things per market",
        `NASDAQ: A+ (anchor-context) setups hit T1 ${hit(n["tier A+"])} vs ` +
        `${hit(n["tier A"])} for plain A. ASX: A+ ${hit(c["tier A+"])} vs A ` +
        `${hit(c["tier A"])}. Same rules, different market character.` + t1Note);

    // ALL SIGNALS pools longs with direction-signed shorts, so its comparator
    // is `matched`, the same mix: the signals' own orders on random later days
    // (harness.random_baseline), or close entries signed to it in a file from
    // before `fill_rule`. The long-only drift is not: against it a +0.9% edge
    // read as a loss (REFINE200 #200). Older stats still lack `matched`.
    const mix = (b) => (b && b.random && (b.random.matched || b.random)) || {};
    const rb = mix(asx.baselines);
    const nrb = mix(nas && nas.baselines);
    const files = [["ASX", asx], ["NASDAQ", nas]].filter(([, d]) => d && d.all);
    const oldWay = files.filter(([, d]) => !touched(d)).map(([m]) => m);
    const newWay = files.filter(([, d]) => touched(d)).map(([m, d]) => `${away(d)} of the ${m} ones`);
    set("fi-frontload", "Signals vs random days, horizon by horizon",
      `ASX signals vs ${touched(asx) ? "the same orders on random later days" : "random entry with the same long/short mix"}` +
      ` — 5 sessions: ${spct(asx.all.fwd_5)} vs ` +
      `${spct(rb.fwd_5)} · 10: ${spct(asx.all.fwd_10)} vs ${spct(rb.fwd_10)} · ` +
      `20: ${spct(asx.all.fwd_20)} vs ${spct(rb.fwd_20)}. NASDAQ at 20: ` +
      `${spct(nas && nas.all && nas.all.fwd_20)} vs ${spct(nrb.fwd_20)}. ` +
      (newWay.length ? `${leftOut(...newWay)} ` : "") +
      (oldWay.length ? stillCount(newWay.length ? `The ${oldWay[0]} gains` : "These gains", "too high")
        // The check: 23 Dec 2026, on the four-way run's own prices; its figures are in
        // docs/DECISIONS_2026-10-14.md, "Found on the way: PhaseMap's published gain".
        : "No fees are taken off. What counts is the signal line's lead over the random line, and even " +
          "that is no sign of good picks: when it was checked it was small enough to be luck, and other " +
          "shares about as jumpy, given the same orders on the same days, had gained about as much " +
          "after 20 sessions."));

    if (asx.stall)
      set("fi-fifty", "The 50% rule, measured",
        `Of ${asx.stall.stalled.toLocaleString()} ASX signals that touched the 50% ` +
        `zone: the stall saved capital ${asx.stall.saved_capital.toLocaleString()} ` +
        `times and cut a winner ${asx.stall.cut_winner.toLocaleString()} times. ` +
        `A momentum-quality filter, not a profit switch — its job is routing slow ` +
        `setups out of the continuation playbook.`);

    if (c["in-sample"] && c["out-of-sample"])
      set("fi-oos", "In-sample vs out-of-sample",
        `ASX fwd-20: ${spct(c["in-sample"].fwd_20)} in-sample vs ` +
        `${spct(c["out-of-sample"].fwd_20)} out-of-sample (hit rates ` +
        `${hit(c["in-sample"])} vs ${hit(c["out-of-sample"])}). ` +
        (touched(asx) ? leftOut(`${away(c["in-sample"])} in-sample`, `${away(c["out-of-sample"])} out-of-sample`)
          : stillCount("These gains", "too high")) +
        ` Expect live results closer to the out-of-sample column than the headline.` + t1Note);

    if (sp && sp.all)
      set("fi-specs", "Specs is a discovery lens, not an entry system",
        `${sp.all.n.toLocaleString()} replayed spec signals (${sp.period} ASX` +
        `${sp.priced ? `, ${sp.priced.toLocaleString()} of ${sp.universe.toLocaleString()} names` : ""}` +
        `${sp.generated ? `, run ${sp.generated}` : ""}): ` +
        `buying the signal close returned ${spct(sp.all.fwd_5)} / ` +
        `${spct(sp.all.fwd_10)} / ${spct(sp.all.fwd_20)} at 5/10/20 sessions vs ` +
        `${spct(sp.baseline_random && sp.baseline_random.fwd_20)} for random entry ` +
        `on the same cheap universe. Use SPECS to find names waking up, then ` +
        `demand structure (a trap, a reclaim, a level) before anything else.`);
  });
})();
