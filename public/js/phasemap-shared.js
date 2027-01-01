/* js/phasemap-shared.js?v=35 */
/* PHASEMAP shared helpers (window.PM) — loaded by index,
   phasemap, specs, momentum and chart (the PhaseMap chart lives in chart.js).
   Everything rendered comes straight from the scan snapshot — nothing freestyle. */
window.PM = (() => {
  "use strict";

  // Tiers read the MAGNITUDE (a negative is formatted like its positive).
  // Below 0.001 it prints 4 SIGNIFICANT figures in plain decimals: PhaseMap
  // publishes 6 (REFINE200 #132 — BONK/FLOKI zones sit at 1e-5..1e-6), and the
  // old 8-dp-and-strip rule kept one or two of them, printed a sub-1e-8 band
  // as "0." and 0 itself as "0." too (REFINE200 WP16). A value that ROUNDS up
  // to 0.001 drops to the next tier; past 20 decimals it goes exponential.
  const fmtPrice = (x) => {
    if (x == null || !isFinite(x)) return "—";
    if (x === 0) return "0";
    const a = Math.abs(x);
    if (a >= 1000) return x.toLocaleString("en-AU", { maximumFractionDigits: 0 });
    const r = Math.abs(Number(x.toPrecision(4)));
    if (r < 0.001) {
      const dp = 3 - Math.floor(Math.log10(r));
      return dp > 20 ? x.toPrecision(4) : x.toFixed(dp);
    }
    if (a < 0.1) return x.toFixed(4);
    if (a < 2) return x.toFixed(3);
    return x.toFixed(2);
  };
  // Both edges of a band as they are printed (ruleset 1.4.1). The same rule as
  // phasemap/narrate/renderer.py fmt_edges, over this page's own fmtPrice; both
  // run tests/fixtures/phasemap_band_cases.json. An edge floored at one
  // published price step prints as itself with no trailing zeros; two edges that print alike while the
  // published prices are further apart get more decimals until they differ; a
  // band no wider than one published price is that one price. The two numbers
  // are phasemap/config.py price_decimals and PRICE_SIG_FIGS (pinned).
  const PUBLISH_DP = 4;
  const PUBLISH_SIG = 6;
  const fmtEdges = (low, high) => {
    const a = fmtPrice(low), b = fmtPrice(high);
    if (typeof low !== "number" || typeof high !== "number" ||
        !isFinite(low) || !isFinite(high)) return [a, b];
    const ref = Math.max(Math.abs(low), Math.abs(high));
    if (!(ref > 0)) return [a, b];
    const pdp = Math.max(PUBLISH_DP, PUBLISH_SIG - 1 - Math.floor(Math.log10(ref)));
    const step = Math.pow(10, -pdp);
    if (low > 0 && low <= 1.5 * step && high > 2.5 * step) {
      // the floor price itself, plain decimals, no trailing zeros
      const d = Math.min(20, 11 - Math.floor(Math.log10(low)));
      return [low.toFixed(d).replace(/0+$/, ""), b];
    }
    if (a !== b) return [a, b];
    if (Math.round((high - low) / step) > 1) {
      const from = (a.split(".")[1] || "").length + 1;
      for (let d = from; d <= Math.min(pdp, 20); d++) {
        const a2 = low.toFixed(d), b2 = high.toFixed(d);
        if (a2 !== b2) return [a2, b2];
      }
    }
    return [a, a];
  };
  const fmtBand = (low, high) => {
    const e = fmtEdges(low, high);
    return e[0] === e[1] ? e[0] : e[0] + "–" + e[1];
  };
  // A 'YYYY-MM-DD' calendar day as "15 Dec" (the year only when it is not
  // this one). Anything else is returned as it came.
  const fmtDay = (ymd) => {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(ymd == null ? "" : ymd));
    if (!m) return String(ymd == null ? "" : ymd);
    const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
    const o = { timeZone: "UTC", day: "numeric", month: "short" };
    if (+m[1] !== new Date().getFullYear()) o.year = "numeric";
    return d.toLocaleDateString("en-AU", o);
  };
  const fmtPct = (x) => (x == null ? "—" : (x * 100).toFixed(1) + "%");
  // F4 (audit 2026-12-02): under $1k a day prints whole dollars, never
  // "$0k" (a $320/day ILLIQUID name read "turnover $0k"); a non-number is a
  // dash, never "$NaNk".
  const fmtTurnover = (x) => {
    if (x == null || typeof x !== "number" || !isFinite(x)) return "—";
    if (x >= 1e9) return "$" + (x / 1e9).toFixed(1) + "B";
    if (x >= 1e6) return "$" + (x / 1e6).toFixed(1) + "M";
    if (x >= 999.5) return "$" + Math.round(x / 1e3) + "k";
    return "$" + Math.round(x);
  };
  // Null-safe like the other nine copies. This one was `String(s)`, so
  // `esc(null)` rendered the literal word "null" into the page — which is why
  // several call sites here and in phasemap.js/specs.js carry a
  // defensive `|| ""`. The guard belongs in one place, not at every caller.
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  const SOURCE_LABELS = {
    box_high: "box high", box_low: "box low",
    equal_highs: "equal highs", equal_lows: "equal lows",
    prior_high: "prior high", prior_low: "prior low",
    yearly_open: "yearly open", quarterly_open: "quarterly open",
    monthly_open: "monthly open", prior_yearly_close: "prior yearly close",
    fib_ext_10: "fib ext 1.0–1.272", fib_ext_1618: "fib ext 1.618–2.0",
    sweep_wick: "sweep wick",
  };
  const srcText = (z) => (z.sources || []).map((s) => SOURCE_LABELS[s] || s).join(" + ");

  const BAND_CLASS = {
    TARGET: "pm-band-target",
    ENTRY_CONTINUATION: "pm-band-entry",
    INVALIDATION_HARD: "pm-band-kill",
    INVALIDATION_MOMENTUM: "pm-band-kill",
    DEMAND: "pm-band-trap",
    SUPPLY: "pm-band-trap",
  };
  const BAND_LABEL = {
    TARGET: "TARGET",
    ENTRY_CONTINUATION: "ENTRY",
    INVALIDATION_HARD: "HARD INVALID.",
    INVALIDATION_MOMENTUM: "50% INVALID.",
    DEMAND: "DEMAND",
    SUPPLY: "SUPPLY",
  };
  const zoneLabel = (z) =>
    z.type === "TARGET" ? z.id.toUpperCase() : (BAND_LABEL[z.type] || z.type);

  function ladderHTML(rec) {
    const close = rec.metrics && rec.metrics.close;
    const rows = rec.zones.map((z) => ({ kind: "zone", z, mid: (z.low + z.high) / 2 }));
    if (close != null) rows.push({ kind: "price", mid: close });
    rows.sort((a, b) => b.mid - a.mid);
    return rows.map((row) => {
      if (row.kind === "price") {
        return `<div class="pm-price-row">
          <span class="pm-price-label">${fmtPrice(close)}</span>
          <span class="pm-price-line"><span>CURRENT</span></span>
        </div>`;
      }
      const z = row.z;
      const cls = BAND_CLASS[z.type] || "pm-band-trap";
      const done = z.status === "CONSUMED" ? " pm-band-consumed"
        : z.status === "VIOLATED" ? " pm-band-violated" : "";
      const conf = z.confluence > 1 ? ` ×${z.confluence}` : "";
      // UI100 #77 (2026-10-20): a spent zone fades as a whole rung (its
      // prices too), so the live bands are what the eye lands on.
      return `<div class="pm-rung${done ? " pm-rung-done" : ""}">
        <span class="pm-rung-prices">${fmtBand(z.low, z.high)}</span>
        <span class="pm-band ${cls}${done}">
          <span class="pm-band-label">${esc(zoneLabel(z))}${conf}</span>
          <span class="pm-band-status">${esc(z.status)}</span>
          <span class="pm-band-sources">${esc(srcText(z))}</span>
        </span>
      </div>`;
    }).join("");
  }

  function metricsHTML(rec) {
    const m = rec.metrics || {};
    const bits = [];
    if (m.retrace_pct != null) bits.push(`retrace <b>${fmtPct(m.retrace_pct)}</b>`);
    if (m.dist_to_yearly_open_pct != null)
      bits.push(`vs yearly open <b>${fmtPct(m.dist_to_yearly_open_pct)}</b>`);
    const warn = rec.tags.includes("ILLIQUID");
    bits.push(`<span class="${warn ? "pm-metric-warn" : ""}">turnover <b>${fmtTurnover(m.avg_turnover_20d)}</b></span>`);
    if (m.sweep_date) bits.push(`swept <b>${esc(m.sweep_date)}</b>`);
    if (m.displacement_date) bits.push(`displaced <b>${esc(m.displacement_date)}</b>`);
    if (m.bars_in_box != null) bits.push(`in box <b>${m.bars_in_box} bars</b>`);
    return bits.map((b) => `<span>${b}</span>`).join("");
  }

  const TIER_CLASS = { "A+": "pm-tier-aplus", A: "pm-tier-a", Watch: "pm-tier-watch" };

  /* REIT / ETF / LIC / managed fund — the ONE shared keyword list, matched on
     word boundaries and overridden by the published is_product flag. chart.js
     keeps no list of its own: its isFundReit delegates here (pinned in
     test/chart_refine.test.js), and app.js mirrors the same rule. */
  const FUND_NAME_KW = ["REIT", "TRUST", "FUND", "ETF", "SPDR", "ISHARES",
    "VANGUARD", "BETASHARES", "VANECK", "GLOBAL X"];
  const FUND_SECTOR_HINTS = ["reit", "real estate investment trust"];
  const NON_OP_SECTORS = ["not applicable", "not applic", "n/a"];
  // (2026-08-01, owner display fix) WORD-BOUNDARY keyword matching. The old
  // includes() matched "ETF" INSIDE "N-ETF-LIX" and badged Netflix as a fund.
  // \b keeps "CHARTER HALL TRUST" caught while leaving NETFLIX/TRUSTEE-class
  // names alone. The keyword LIST is unchanged — only how it is matched.
  const FUND_KW_RE = new RegExp("\\b(" + FUND_NAME_KW
    .map((kw) => kw.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|") + ")\\b");

  function isFundReit(rec) {
    // Published flag first (2026-08-19): the scanner now ships `is_product` on
    // every result row — server-side classification that also catches the
    // LIC/preferred classes no keyword here matches (AFI-class names,
    // "…% Preferred Stock" lines). The keyword heuristic below stays as the
    // fallback for payloads that predate the field and for records (PhaseMap,
    // Specs, chart) that never carry it. Honouring an explicit false is
    // deliberate too: absent means "old payload, guess", false means "the
    // classifier looked and says operating company".
    if (rec && rec.is_product === true) return true;
    if (rec && rec.is_product === false) return false;
    const sector = String(rec.sector || "").trim().toLowerCase();
    if (FUND_SECTOR_HINTS.some((h) => sector.includes(h))) return true;
    if (NON_OP_SECTORS.includes(sector)) return true;
    const name = String(rec.name || rec.ticker || "").toUpperCase();
    return FUND_KW_RE.test(name);
  }

  function identityHTML(rec, market) {
    const bits = [];
    const pill = sectorPillHTML(market, rec.ticker);
    if (pill) bits.push(pill);
    if (rec.name && rec.name !== rec.ticker) bits.push(esc(rec.name));
    // the fund test reads the record's own sector, never the label
    if (isFundReit(rec)) bits.push(`<span class="pm-tag pm-tag-fund">FUND / REIT</span>`);
    return bits.length ? `<div class="pm-identity">${bits.join(" ")}</div>` : "";
  }
  // What the company does, in one word (js/sector-label.js), for the pages that share
  // this file. Looked up beside the record: rec.sector stays the exchange's own label.
  const sectorPillHTML = (market, symbol) =>
    (typeof window !== "undefined" && window.VivekSector ? window.VivekSector.pill(market, symbol) : "");

  /* Non-color glyph per state — direction/state must survive greyscale and
     red-green colorblindness (WCAG 1.4.1: color is never the only signal). */
  const STATE_GLYPH = {
    TRAP_SET: "◎", SWEPT: "◉", DISPLACED: "▲", RUNNING: "▶",
    STALLED: "⏸", COMPLETE: "✓", DEAD: "✕",
  };

  /* Plain-English meaning of each scan tag (hover title on the head's
     warning chips; the same words are in the glossary drawer and the WHY
     FLAGGED list).
     Restates phasemap/engine (scanner.py _tags / module0_tags,
     setup_engine.py) — explanation only, nothing here decides a tag. */
  const TAG_HELP = {
    FAST_FLIP: "The sweep printed early in the week (Monday or Tuesday). A bonus tag; a late-week sweep (Thursday or Friday) drops the tier one step instead.",
    ANCHOR_CONTEXT: "The sweep ran past the yearly or quarterly open and price has since closed back over it (under it, for a short). It is the condition for the A+ tier.",
    ANCHOR_CAUTION: "Price is just short of a yearly, quarterly or monthly open and no sweep has printed yet this quarter. Manipulation often happens just beyond an anchor, so treat that level with care.",
    ILLIQUID: "Average turnover is below the $200k/day floor. A warning, never a filter.",
    HALT_RISK: "A gap of more than 5 calendar days between bars somewhere in the last 60, or no trades at all in the last 6 sessions (a possible trading halt).",
  };

  // UI100 #72 (2026-10-20): the card head carries side · state · grade only.
  // The regime and the engine tags (FAST_FLIP, ANCHOR_CONTEXT, ANCHOR_CAUTION)
  // moved into "Why flagged"; the two WARNINGS keep a head chip (warnTagsHTML).
  function headBadgesHTML(rec) {
    const long = rec.direction === "bullish";
    const tier = rec.tier
      ? `<span class="pm-tier ${TIER_CLASS[rec.tier] || ""}">${esc(rec.tier)}</span>` : "";
    // The glyphs are spans so a phone's one-line COMPACT row can drop them
    // (the words stay, so colour is still never the only signal).
    return `
      <span class="pm-dir ${long ? "pm-dir-long" : "pm-dir-short"}"><span class="pm-glyph">${long ? "▲" : "▼"} </span>${long ? "LONG" : "SHORT"}</span>
      <span class="pm-state pm-state-${esc(rec.state)}"><span class="pm-glyph">${STATE_GLYPH[rec.state] || ""} </span>${esc(rec.state.replace("_", " "))}</span>
      ${tier}`;
  }
  const WARN_TAGS = { ILLIQUID: ["pm-tag-illiquid", "ILLIQUID"], HALT_RISK: ["pm-tag-halt", "HALT RISK"] };
  function warnTagsHTML(rec) {
    return (rec.tags || []).filter((t) => WARN_TAGS[t]).map((t) =>
      `<span class="pm-tag ${WARN_TAGS[t][0]}" title="${esc(TAG_HELP[t])}">${WARN_TAGS[t][1]}</span>`).join("");
  }

  /* ── Phase stepper ───────────────────────────────────────────────────────
     The lens's lifecycle as a horizontal progress strip. Steps are marked
     reached ONLY from printed evidence (state + sweep/displacement dates) —
     the stepper never claims progress the scan hasn't reported. STALLED and
     DEAD are off-path terminals appended after the furthest reached step. */
  const PHASE_PATH = ["TRAP_SET", "SWEPT", "DISPLACED", "RUNNING", "COMPLETE"];
  function stepperHTML(rec) {
    const m = rec.metrics || {};
    const onPath = PHASE_PATH.indexOf(rec.state);
    // furthest step with evidence: state itself if on-path, else dates
    let reached = onPath >= 0 ? onPath
      : m.displacement_date ? 2
      : m.sweep_date ? 1 : 0;
    const terminal = onPath === -1 ? rec.state : null;   // STALLED | DEAD
    const steps = PHASE_PATH.map((s, i) => ({
      cls: i < reached ? "is-done" : i === reached && !terminal ? "is-now"
        : i === reached ? "is-done" : "",
      term: s, label: s.replace("_", " "),
    }));
    if (terminal) {
      steps.splice(reached + 1, 0,
        { cls: `is-now is-terminal pm-step-${terminal}`, term: terminal, label: terminal });
      steps.length = reached + 2;   // the path beyond a terminal never happens
    }
    // UI100 review (2026-10-20): a narrow phone shows the step before the
    // current one, the current one and the next (the whole path ran past
    // the card at 360-375px: "… RUNNING › COM…"). is-far / is-later mark the
    // rest and a "…" end says steps are folded; phasemap.css hides them
    // below 381px. Every step stays in the markup.
    const cur = terminal ? reached + 1 : reached;
    const fold = (i) => (i < cur - 1 ? " is-far" : i > cur + 1 ? " is-later" : "");
    const html = steps.map((st, i) =>
      // an arrow left of the current step goes with the step before it
      (i ? `<span class="pm-step-arrow${fold(i < cur ? i - 1 : i)}">›</span>` : "") +
      `<span class="pm-step ${esc(st.cls)}${fold(i)}" data-term="${esc(st.term.toLowerCase())}">` +
      `<span class="pm-step-dot">${STATE_GLYPH[st.term]}</span>${esc(st.label)}</span>`).join("");
    const lead = cur > 1 ? `<span class="pm-step-fold" aria-hidden="true">…<span class="pm-step-arrow">›</span></span>` : "";
    const tail = steps.length - 1 > cur + 1 ? `<span class="pm-step-fold" aria-hidden="true"><span class="pm-step-arrow">›</span>…</span>` : "";
    return `<div class="pm-stepper" title="Where this name sits in the trap lifecycle">` +
      lead + html + tail + `</div>`;
  }

  /* ── "Why flagged" panel ─────────────────────────────────────────────────
     Plain-language restatement of the fields the scan actually printed —
     state semantics mirror the KEY & LEGEND page; every bullet is tied to a
     datum in the record. Nothing here computes or predicts anything. */
  const STATE_WHY = {
    TRAP_SET: "Price is compressed in a tight box with a liquidity pool (equal lows or highs) resting at its edge, not swept yet. No zones are drawn until the sweep prints; nothing is confirmed at this stage.",
    SWEPT: "Price ran through the mapped liquidity pool — the sweep printed. Now waiting for displacement to confirm intent.",
    DISPLACED: "After the sweep, price displaced away with conviction — the confirmation evidence this lens waits for has printed.",
    RUNNING: "Displacement confirmed and price is travelling toward its target zones — the setup is live.",
    STALLED: "The move touched its 50% zone before completing — rotation, not trend. It cannot resume: it dies on a daily close through the hard invalidation, or drops off the list after a set number of sessions.",
    COMPLETE: "The final target zone was reached — this setup has fully played out.",
    DEAD: "Price violated the hard invalidation zone — the idea is invalidated and the setup is finished.",
  };
  // lazy: the summary only — the PhaseMap page fills the list from
  // whyListHTML on the first open (UI100 #74, 2026-10-20: ~25 nodes a card
  // that a closed panel never shows).
  function whyHTML(rec, lazy) {
    return `<details class="pm-why"><summary>WHY FLAGGED <span class="pm-why-chev">▾</span></summary>
      ${lazy ? "" : whyListHTML(rec)}</details>`;
  }
  function whyListHTML(rec) {
    const m = rec.metrics || {};
    const rows = [];
    const term = (label, key) => `<button class="pm-term" data-term="${esc(key)}" ` +
      `title="What does '${esc(label)}' mean?">${esc(label)}<sup>?</sup></button>`;
    rows.push(STATE_WHY[rec.state] || "");
    if (rec.regime) rows.push(`${term("Regime", "regime")}: <b>${esc(rec.regime)}</b>.`);
    if (m.sweep_date) rows.push(`${term("Sweep", "swept")} printed on <b>${esc(m.sweep_date)}</b>.`);
    if (m.displacement_date) rows.push(`${term("Displacement", "displaced")} printed on <b>${esc(m.displacement_date)}</b>.`);
    if (m.retrace_pct != null) rows.push(`Retrace so far: <b>${fmtPct(m.retrace_pct)}</b>.`);
    if (m.bars_in_box != null) rows.push(`<b>${m.bars_in_box}</b> bars spent in the ${term("box", "box")}.`);
    const live = rec.zones.filter((z) => z.status !== "CONSUMED" && z.status !== "VIOLATED").length;
    if (rec.zones.length) rows.push(`<b>${rec.zones.length}</b> ${term("zones", "zone")} mapped, <b>${live}</b> still live — every one a price band, never a single price.`);
    if (rec.tier) rows.push(`Scan ${term("tier", "tier")}: <b>${esc(rec.tier)}</b>.`);
    if (rec.tags.includes("ILLIQUID")) rows.push(`<b>ILLIQUID</b> — average turnover is below the $200k/day floor; fills and exits will be harder than the chart implies.`);
    if (rec.tags.includes("HALT_RISK")) rows.push(`<b>HALT RISK</b> — this name carries a trading-halt risk flag from the scan.`);
    if (rec.tags.includes("FAST_FLIP")) rows.push(`${term("FAST_FLIP", "fast_flip")} — the sweep printed early in the week (Mon/Tue).`);
    if (rec.tags.includes("ANCHOR_CONTEXT")) rows.push(`${term("ANCHOR_CONTEXT", "anchor_context")} — the sweep ran past the yearly or quarterly open and price has closed back over it.`);
    if (rec.tags.includes("ANCHOR_CAUTION")) rows.push(`${term("ANCHOR_CAUTION", "anchor_caution")} — price is just short of an anchor open, with no sweep yet this quarter.`);
    // the head no longer prints tags (UI100 #72): a tag the engine adds later
    // must still surface somewhere, so an unknown one is listed as-is
    rec.tags.filter((t) => !TAG_HELP[t]).forEach((t) => rows.push(`Scan tag <b>${esc(t)}</b>.`));
    return `<ul>${rows.filter(Boolean).map((r) => `<li>${r}</li>`).join("")}</ul>`;
  }

  /* ── Glossary (plain-language, mirrors the KEY & LEGEND page) ───────────── */
  const GLOSSARY = [
    ["zone", "Zone", "A price BAND with an upper and lower bound — never a single price. Every level PhaseMap draws is a zone."],
    ["trap_set", "Trap set", "The starting state: price is compressed in a tight box with a liquidity pool resting at its edge, not swept yet. The zones are drawn when the sweep prints."],
    ["swept", "Sweep", "Price runs through a mapped liquidity pool (e.g. equal lows), taking out the resting orders there. The trap springs — but a sweep alone confirms nothing."],
    ["displaced", "Displacement", "A decisive move away after the sweep. This is the confirmation evidence the lens waits for before a setup counts."],
    ["box", "Box", "The consolidation range price built before the event — its high and low are the liquidity zones most likely to be swept."],
    ["tier", "Tier", "The scan's quality bucket for the setup (A+ / A / Watch), from the ruleset — not a prediction."],
    ["regime", "Regime", "The broader behaviour the scan reads this name in (e.g. ROTATION) — context, not a signal."],
    ["target", "Target zone", "Where the move is headed if the setup plays out. Consumed targets are greyed out."],
    ["hard_invalidation", "Hard invalidation", "The zone that proves the idea wrong. Price closing through it kills the setup (DEAD)."],
    ["momentum_invalidation", "50% invalidation", "The softer warning level — losing it means momentum has failed even if the hard line survives."],
    ["confluence", "Confluence (×N)", "N independent sources land on the same band (e.g. box low + fib extension) — the band is merged and marked ×N."],
    ["flashed", "⚡ FLASHED", "The sweep or displacement printed on the latest scan day — fresh evidence worth reviewing now."],
    ["stalled", "Stalled", "The move touched its 50% zone before completing — rotation, not trend. It never resumes: it dies on a close through the hard invalidation or drops off after a set number of sessions."],
    ["dead", "Dead", "The hard invalidation was violated — the setup is finished."],
    ["complete", "Complete", "The final target zone was reached — the setup fully played out."],
    ["running", "Running", "Displacement confirmed and price is travelling toward its targets — the setup is live."],
    ["trap", "Trap (demand/supply)", "The amber zones where the liquidity grab happens — accumulation territory in the spec's colour system."],
    ["fast_flip", "FAST_FLIP tag", TAG_HELP.FAST_FLIP],
    ["anchor_context", "ANCHOR_CONTEXT tag", TAG_HELP.ANCHOR_CONTEXT],
    ["anchor_caution", "ANCHOR_CAUTION tag", TAG_HELP.ANCHOR_CAUTION],
  ];
  function glossaryHTML() {
    return GLOSSARY.map(([key, name, body]) =>
      `<div class="pm-gloss-item" id="gloss-${esc(key)}"><b>${esc(name)}</b><p>${esc(body)}</p></div>`).join("");
  }

  /* read-aloud (Web Speech API) — degrades silently where unsupported */
  // R14 (audit 2026-12-02): the utterance being spoken is remembered beside
  // its button. A cancelled utterance fires onend/onerror ASYNCHRONOUSLY,
  // after the next one has started: its handler may only clear the state it
  // owns, or it wiped the NEW button's speaking mark and a second tap on that
  // button restarted the reading instead of stopping it.
  let speakingBtn = null;
  let speakingU = null;
  function toggleSpeak(btn, text) {
    const synth = window.speechSynthesis;
    if (!synth) return;
    if (speakingBtn === btn && synth.speaking) {
      stopSpeak();
      return;
    }
    synth.cancel();
    if (speakingBtn) speakingBtn.classList.remove("is-speaking");
    const u = new SpeechSynthesisUtterance(text);
    u.lang = "en-AU";
    u.onend = u.onerror = () => {
      btn.classList.remove("is-speaking");
      if (speakingU === u) { speakingBtn = null; speakingU = null; }
    };
    btn.classList.add("is-speaking");
    speakingBtn = btn;
    speakingU = u;
    synth.speak(u);
  }
  // Stops any reading in progress. A page that rebuilds its cards calls it
  // first: the rebuilt list has no button that could stop the old audio.
  function stopSpeak() {
    const synth = window.speechSynthesis;
    if (speakingBtn) speakingBtn.classList.remove("is-speaking");
    speakingBtn = null;
    speakingU = null;
    if (synth && (synth.speaking || synth.pending)) synth.cancel();
  }

  /* ── Multi-lens confluence ──────────────────────────────────────────────
     The rare event: the SAME name with an ACTIVE setup on more than one
     lens, direction-aligned (VIVEK LONG + PhaseMap bullish + Specs = the
     full house). Computed client-side from the three latest scan files so
     it's always as fresh as whatever each lens last published. */
  const PM_ACTIVE_STATES = ["SWEPT", "DISPLACED", "RUNNING"];
  // REFINE200 #41: an evidence note, not a disclaimer. The study is finished
  // (vivek_confluence_study.json, C1 gap +0.0005R). The forward ledger moves
  // every day, so none of its figures is typed here and no ranking is claimed:
  // until 2026-12-22 this read "has not beaten plain A+", which the ledger's
  // 20-session row no longer bore out. "Overall" is every market together
  // against the index; one market alone can be up. system.html, about.html and
  // alerts.html carry the same words (test/refine_deck.test.js).
  const CONFLUENCE_UNPROVEN =
    "Unproven: multi-lens alignment added nothing in the study, and no overall edge over the index has been shown in the forward ledger.";
  // REFINE200 #70: the three fields this needs (ticker / direction / state)
  // ship in PhaseMap's slim confluence.json; the 1MB latest.json is only the
  // fallback for a market that has not published the slim file yet (404) or
  // a body that does not parse. Returns the latest.json shape ({results}).
  async function loadPhaseMapRows(market, grab) {
    const slim = await grab(`data/phasemap/${market}/confluence.json`);
    if (slim && Array.isArray(slim.rows)) return { results: slim.rows };
    return grab(`data/phasemap/${market}/latest.json`);
  }
  // `missing` (2026-12-22) names the lenses whose file could not be read: no
  // answer, an error status, or a body with no list in it. Such a file used to
  // count as an empty one, so "not known" read as "no names line up" (and a
  // junk list threw, which left the deck on "…" for good). An empty list is an
  // answer. A lens with no file for the market (crypto Specs) is not missing.
  async function loadConfluence(market, vivekData = null) {
    const rowsOf = (d) => (d && Array.isArray(d.results) ? d.results.filter(Boolean) : null);
    const grab = (url) => fetchTimeout(url, { cache: "no-cache" })
      .then((r) => (r.ok ? r.json() : null)).catch(() => null);
    // Wave 2 (2026-07-22): the dashboard already holds the full VIVEK payload
    // it just rendered — callers can pass it in so the same file isn't
    // downloaded twice per load. Callers that pass nothing behave as before.
    const [vivek, pm, spec] = (await Promise.all([
      vivekData ? Promise.resolve(vivekData) : grab(`data/${market}_vivek.json`),
      loadPhaseMapRows(market, grab),
      // No crypto Specs file exists — the guard every reader has always used.
      market !== "crypto" ? grab(`data/${market}_spec.json`) : null,
    ])).map(rowsOf);
    const missing = [!vivek && "VIVEK", !pm && "PhaseMap", !spec && market !== "crypto" && "Specs"].filter(Boolean);
    const map = {};
    const ent = (t) => (map[t] = map[t] || { long: [], short: [] });
    (vivek || []).forEach((r) => {
      const e = ent(r.symbol);
      const side = String(r.dir || "LONG").toUpperCase() === "SHORT" ? "short" : "long";
      if (!e[side].includes("VIVEK")) e[side].push("VIVEK");
    });
    (pm || []).forEach((r) => {
      if (!PM_ACTIVE_STATES.includes(r.state)) return;
      const e = ent(r.ticker);
      const side = r.direction === "bearish" ? "short" : "long";
      if (!e[side].includes("PHASEMAP")) e[side].push("PHASEMAP");
    });
    (spec || []).forEach((r) => {
      const e = ent(r.symbol);
      if (!e.long.includes("SPECS")) e.long.push("SPECS");
    });
    return {
      missing,
      of(ticker) {
        const e = map[ticker];
        if (!e) return null;
        const side = e.long.length >= e.short.length ? "long" : "short";
        const lenses = e[side];
        if (lenses.length < 2) return null;
        return { ticker, lenses, side, count: lenses.length };
      },
      all() {
        return Object.keys(map)
          .map((t) => this.of(t))
          .filter(Boolean)
          .sort((a, b) => b.count - a.count || a.ticker.localeCompare(b.ticker));
      },
    };
  }

  /* Banner body for the PhaseMap page's multi-lens strip (its only caller):
     capped list of aligned names, triples as pulsing beacons, links to the
     combined chart. UI100 #75 (2026-10-20): the label carries the evidence
     note, "ALIGNMENT" can drop on a phone, and "+N more" is a button the
     page wires to show the rest. The sector's word is in a name's tooltip only
     (2027-01-01): a phone fits these names to the pixel. */
  function confluenceBannerHTML(rows, market, cap = 10) {
    if (!rows || !rows.length) return "";
    return `<span class="conf-banner-label" title="${esc(CONFLUENCE_UNPROVEN)}">⨂ MULTI-LENS<span class="conf-banner-long"> ALIGNMENT</span></span>` +
      rows.slice(0, cap).map((x) => {
        const dir = x.side === "short" ? "&dir=bearish" : "&dir=bullish";
        const arrow = x.side === "short" ? "▼" : "▲";
        const cls = x.count >= 3 ? "pm-conf pm-conf-3" : "";
        const tag = x.count >= 3 ? "🎯 " : "";
        const word = typeof window !== "undefined" && window.VivekSector ? window.VivekSector.word(market, x.ticker) : "";
        return `<a class="${cls}" title="${esc((word ? word + " · " : "") + x.lenses.join(" + "))} — open the combined chart" ` +
          `href="chart.html?m=${market}&s=${encodeURIComponent(x.ticker)}&pm=1${dir}">` +
          `${tag}${esc(x.ticker)} ${arrow}${x.count >= 3 ? " ×3" : ""}</a>`;
      }).join("") +
      (rows.length > cap ? `<button type="button" class="conf-more" data-conf-more title="Show every aligned name">+${rows.length - cap} more</button>` : "");
  }

  /* ONE timestamp convention (2026-07-05): every scan stamp renders in
     Melbourne time — the owner's clock. Market-local time goes in tooltips
     via the caller, never as the primary display. */
  function fmtMelb(iso) {
    try {
      const d = new Date(iso);
      if (isNaN(d)) return String(iso || "");
      return d.toLocaleString("en-AU", {
        timeZone: "Australia/Melbourne",
        weekday: "short", day: "numeric", month: "short",
        hour: "numeric", minute: "2-digit",
      }) + " Melb";
    } catch (_) { return String(iso || ""); }
  }

  /* Staleness: lens data refreshes nightly — shout when it's older than that.
     Accepts 'YYYY-MM-DD' (PhaseMap run_date) or a full ISO stamp (Specs). */
  function staleBadgeHTML(stamp) {
    if (!stamp) return "";
    const t = Date.parse(String(stamp).length <= 10 ? stamp + "T00:00:00" : stamp);
    if (!isFinite(t)) return "";
    const hours = (Date.now() - t) / 3600000;
    const limit = String(stamp).length <= 10 ? 48 : 30;   // date-only gets a day's grace
    if (hours < limit) return "";
    const days = Math.floor(hours / 24);
    const age = days >= 2 ? `${days} DAYS` : `${Math.round(hours)}H`;
    return ` <span class="pm-stale-badge" title="This lens refreshes nightly — the last ` +
      `successful scan is older than expected. A weekend or market holiday is ` +
      `the usual benign cause; if it is a weekday, check the GitHub Actions runs.">` +
      `⚠ SCAN ${age} OLD</span>`;
  }

  function confluenceChipHTML(info, currentLens) {
    if (!info) return "";
    const others = info.lenses.filter((l) => l !== currentLens);
    if (!others.length) return "";
    const triple = info.count >= 3;
    return `<span class="pm-conf${triple ? " pm-conf-3" : ""}" ` +
      `title="Multiple independent lenses have an ACTIVE ${info.side} setup on this ` +
      `name right now — review every view. ${CONFLUENCE_UNPROVEN}">` +
      `${triple ? "🎯 " : "⨂ "}${info.count}-LENS · +${others.join(" +")}</span>`;
  }

  /* UI100 #68 (2026-10-20): the same chip cut to its mark ("⨂ 2" / "🎯 3")
     for the PhaseMap page's one-line COMPACT rows. The lenses and the
     evidence note move into the title, so nothing is lost but width. */
  function confluenceMarkHTML(info, currentLens) {
    if (!info) return "";
    const others = info.lenses.filter((l) => l !== currentLens);
    if (!others.length) return "";
    const triple = info.count >= 3;
    return `<span class="pm-conf pm-conf-mark${triple ? " pm-conf-3" : ""}" ` +
      `title="${esc(info.count)}-lens ${esc(info.side)} alignment: ${esc(info.lenses.join(" + "))} ` +
      `each have an ACTIVE setup on this name right now. ${CONFLUENCE_UNPROVEN}">` +
      `${triple ? "🎯" : "⨂"} ${esc(info.count)}</span>`;
  }

  /* UI100 #71 (2026-10-20): the owner's no-disclaimers ruling (2026-09-28)
     on screen. The engine still ends every narration with "Analysis only —
     not financial advice." (spec Section 6; dropping it at the source is the
     owner's spec call), so the page drops that closing sentence at display
     time. Only a LAST sentence naming "not financial advice" goes. */
  const DISCLAIMER_TAIL_RE = /(^|[.!?])\s*[^.!?]*\bnot financial advice\b[.!?]?\s*$/i;
  function stripDisclaimer(text) {
    return String(text == null ? "" : text).replace(DISCLAIMER_TAIL_RE, "$1");
  }


  /* Data-fetch timeout (2026-07-29, Phase B). A NETWORK FAILURE rejects and
   * lands in the cold-load retry states below — but a HUNG connection neither
   * resolves nor rejects, and was the one remaining mechanism that could
   * leave the deck on "Loading latest scan…" forever. Every scan/data load
   * now carries an abort signal so a hang BECOMES a rejection and takes the
   * same honest retry path as any other failure.
   *
   * 20s: the ASX payload is ~2MB (≈0.5MB compressed) and a slow-3G phone
   * legitimately needs 10–15s — a tighter limit would abort real progress on
   * the exact devices that most need the data. Feature-detected: a browser
   * without AbortSignal.timeout gets the old no-timeout behaviour rather
   * than a synchronous throw on every fetch.
   *
   * KEEP IN STEP with the inline copy in index.html's head-start preload —
   * that script runs before this file loads and cannot use PM; a test pins
   * the two numbers to each other. */
  const DATA_FETCH_TIMEOUT_MS = 20000;

  //
  // Audit 2026-12-02 (S8 / market-switch races): a caller's own
  // `opts.signal` (a page aborting the previous market's fetch on a switch)
  // is KEPT and combined with the timeout -- it used to be overwritten -- and
  // a browser without AbortSignal.timeout gets an AbortController + timer
  // instead of no timeout at all.
  // One implementation for every page: js/util.js.
  const fetchTimeout = (url, opts, ms) => fetch(url, VivekUtil.timedInit(opts, ms || DATA_FETCH_TIMEOUT_MS));

  /* Cold-load failure classification (2026-07-29). Every lens page's
   * first-load catch used to say "No scan yet — run the scanner", which
   * misdiagnoses the failures that actually happen in the field: the USER'S
   * connection is down (phone, train, cafe wifi) or the CDN hiccuped — cases
   * where the data exists and "run the scanner" is wrong twice over, and where
   * the honest answer is a retry button, not a shrug. Only a 404 means the
   * artefact is genuinely missing; everything else — network throw, 5xx,
   * empty message — is "unreachable" and worth retrying.
   *
   * The two message shapes it has to read (both real, do not "simplify"):
   *   app.js               throw new Error(res.status)   → "404"
   *   phasemap.js/specs.js throw new Error("HTTP " + s)  → "HTTP 404"
   */
  function loadFailKind(err) {
    const m = /(\d{3})$/.exec(String((err && err.message) || "").trim());
    return m && +m[1] === 404 ? "missing" : "unreachable";
  }

  // One retry control everywhere (reuses the market-btn pill so no CSS ships).
  // Pages wire the click themselves — an onclick string would be an eval sink.
  function retryHTML(id) {
    return `<button type="button" class="market-btn pm-retry" id="${esc(id)}">` +
      `Tap to retry</button>`;
  }

  return { fmtPrice, fmtEdges, fmtBand, fmtTurnover, fmtDay, esc,
           ladderHTML, metricsHTML, headBadgesHTML, warnTagsHTML, identityHTML, sectorPillHTML,
           stepperHTML, whyHTML, whyListHTML, glossaryHTML, stripDisclaimer,
           isFundReit, toggleSpeak, stopSpeak,
           loadConfluence, loadPhaseMapRows, CONFLUENCE_UNPROVEN,
           confluenceChipHTML, confluenceMarkHTML, confluenceBannerHTML,
           staleBadgeHTML, fmtMelb, loadFailKind, retryHTML,
           fetchTimeout, DATA_FETCH_TIMEOUT_MS };
})();
