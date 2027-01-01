/* js/specs.js?v=26 */
/* SPECS tab — volume-spike breakouts from a base (sub-$0.50 names).
   Deck layout (backlog #19-20, owner 2026-07-22): the page now uses the SAME
   command-bar + pill + row-card language as the SCAN dashboard — grade rail
   rows that expand, filter pills with live counts (Multi-lens is a
   click-to-filter, like SCAN), seg toolbar for grade/sort. Logic unchanged.
   (Stars and the watchlist view were removed 2026-09-21.) */
(() => {
  "use strict";

  const MARKETS = ["asx"];   // NASDAQ dropped 2026-12-22 (nothing listed in 100 nights)
  const GRADE_VAR = { "A+": "var(--grade-aplus)", A: "var(--grade-a)", B: "var(--grade-b)" };

  const state = {
    data: null, grade: "all", q: "", sort: "default",
    // Audit 2026-12-02 (R6): set from a market switch until that market's
    // file lands; while it is set no row is drawn, so a grade, sort or
    // search tap cannot redraw the previous market's names with links to the
    // new market's chart. gen/ctrl drop and abort a superseded load.
    loading: true, gen: 0, ctrl: null,
    confOnly: false,   // deck pill: only rows with 2+ lens alignment
    confl: null,
    market: (() => {
      try {
        const m = localStorage.getItem("sp-market");
        return MARKETS.includes(m) ? m : "asx";
      } catch (_) { return "asx"; }
    })(),
  };

  const $ = (sel, el = document) => el.querySelector(sel);
  const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
  const fp = (x) => {
    if (x == null || !isFinite(x)) return "—";
    return x < 0.1 ? x.toFixed(4) : x < 2 ? x.toFixed(3) : x.toFixed(2);
  };
  // CANONICAL NULL-LAST SORT (owner spec, audit 2026-12-02): a missing value
  // (null, undefined, NaN, "") sorts LAST in both directions; the direction
  // is an argument, never sort-then-reverse.
  const { cmpNullLast } = VivekUtil;   // the one null-last comparator (js/util.js)
  const alignedOf = (r) => {
    const ci = state.confl ? state.confl.of(r.symbol) : null;
    return ci && ci.side === "long" ? ci : null;   // specs are long-only
  };

  function rowHTML(r, idx) {
    const cur = (state.data && state.data.currency_symbol) || "A$";
    const ci = alignedOf(r);
    const gc = GRADE_VAR[r.grade] || "var(--grade-c)";
    const fund = PM.isFundReit({ name: r.name, sector: r.sector, ticker: r.symbol });
    const chartHref = `chart.html?m=${state.market}&s=${encodeURIComponent(r.symbol)}&mode=spec&src=specs&flt=${encodeURIComponent(state.grade + "~" + state.sort)}`;
    const chips = [
      fund ? `<span class="rbadge fundwarn" title="REIT / ETF / LIC / managed fund">⚠ FUND / REIT</span>` : "",
      ci ? PM.confluenceChipHTML(ci, "SPECS") : "",
      `<span class="rbadge wk" title="Volume vs its 20-day average${r.spike_date ? `, on ${PM.esc(PM.fmtDay(r.spike_date))}` : ""}">⚡ ${PM.esc(String(r.spike_ratio))}× volume</span>`,
      r.low_rr ? `<span class="chip warn">LOW R:R</span>` : "",
      // a name Yahoo dropped is screened off its last good bars (spec_run.py)
      r.last_bar < (state.data && state.data.last_closed_bar)
        ? `<span class="chip warn" title="Yahoo had no newer price for this one: its price and levels are from ${PM.esc(PM.fmtDay(r.last_bar))}">AS OF ${PM.esc(PM.fmtDay(r.last_bar).toUpperCase())}</span>` : "",
    ].filter(Boolean);
    const detailChips = (r.chips || []).map((c) => `<span class="chip">${PM.esc(c)}</span>`).join("");
    // no entrance slide when he is being put back on a row: he has seen this list
    const still = VivekUtil.heldRow() ? ";animation:none" : "";
    return `<div class="row-wrap sp-row" data-idx="${idx}" style="--grade-color:${gc};--row-i:${Math.min(idx, 12)}${still}">
      <div class="row">
        <div class="row-grade">${PM.esc(r.grade)}</div>
        <div class="row-main">
          <div class="row-line1">
            <a class="tkr" href="${chartHref}" title="Open chart">${PM.esc(r.symbol)}</a>
            <span class="badge dir long">LONG</span>
            <span class="rname">${PM.sectorPillHTML ? PM.sectorPillHTML(state.market, r.symbol) : ""}<span class="cname">${PM.esc(r.name)}</span></span>
            <span class="rprice">${cur}${fp(r.price)}</span>
          </div>
          <div class="row-chips">${chips.join("")}</div>
        </div>
        <div class="row-right">
          <div class="row-kpis">
            <span class="rk-score">${r.score}<span class="rk-max">/${r.score_max}</span></span>
            <span class="rk-rr ${r.low_rr ? "low" : ""}">${r.rr != null ? r.rr.toFixed(1) + "R" : "—"}</span>
          </div>
          <button class="row-expand" title="Details" aria-label="Toggle details" aria-expanded="false">
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.2"><polyline points="6 9 12 15 18 9"/></svg>
          </button>
        </div>
      </div>
      <div class="detail-anim">
        <div class="detail-inner">
          <div class="row-detail sp-detail">
            <div class="detail-prices">
              <div class="dp-cell"><span class="dp-lbl">Entry</span><span class="dp-val">${cur}${fp(r.entry)}</span></div>
              <div class="dp-cell"><span class="dp-lbl">Stop</span><span class="dp-val pct-down">${cur}${fp(r.stop)}</span></div>
              <div class="dp-cell"><span class="dp-lbl">Target</span><span class="dp-val pct-up">${cur}${fp(r.target)}</span></div>
              <div class="dp-cell"><span class="dp-lbl">Off high</span><span class="dp-val">${r.off_high_pct != null ? r.off_high_pct + "%" : "—"}</span></div>
            </div>
            ${detailChips ? `<div class="detail-chips">${detailChips}</div>` : ""}
            ${r.analysis ? `<div class="rd-analysis"><p>${PM.esc(r.analysis)}</p></div>` : ""}
            <a class="vk-chart-btn sp-chart-link" href="${chartHref}">View chart →</a>
          </div>
        </div>
      </div>
    </div>`;
  }

  function visibleRows() {
    const q = state.q.trim().toUpperCase();
    if (!state.data) return [];
    let rows = state.data.results.filter((r) =>
      (state.grade === "all" || r.grade === state.grade) &&
      (!q || r.symbol.toUpperCase().includes(q)));
    if (state.confOnly) rows = rows.filter((r) => alignedOf(r));
    const bynum = (fn, asc) => (a, b) => cmpNullLast(fn(a), fn(b), asc ? 1 : -1)
      || String(a.symbol || "").localeCompare(String(b.symbol || ""));
    if (state.sort === "spike") return [...rows].sort(bynum((r) => r.spike_ratio));
    if (state.sort === "rr") return [...rows].sort(bynum((r) => r.rr));
    if (state.sort === "price") return [...rows].sort(bynum((r) => r.price, true));
    return rows;   // default: grade / score / R:R order from the scan file
  }

  // Deck pills (backlog #19): grade counts as tab shortcuts, Multi-lens as a
  // click-to-filter toggle — the SCAN page pattern, replacing the old banner.
  // the lenses that could not be read, in words (loadConfluence's `missing`); "" = none
  const lensLost = () => ((state.confl && state.confl.missing) || []).join(", ").replace(/, (?=[^,]*$)/, " and ");
  function renderPills() {
    const box = $("#sp-pills");
    if (!box) return;
    const res = (state.data && state.data.results) || [];
    // while a market loads the counts are "…", never the previous market's;
    // after a FAILED load there is no count at all (a "…" would read as
    // still loading under the retry line)
    const n = (g) => (state.data ? res.filter((r) => r.grade === g).length : (state.loading ? "…" : null));
    // a lens file not read: the names found are a floor ("5+"), none found is "–" (as on the deck)
    const found = res.filter((r) => alignedOf(r)).length;
    const nConf = !state.confl || !state.data ? (state.loading || state.data ? "…" : null)
      : !lensLost() || found === res.length ? found : found ? `${found}+` : "–";
    const pill = (attrs, cls, label, count, title, active) =>
      `<button class="fpill ${cls}${active ? " is-active" : ""}" ${attrs} aria-pressed="${active ? "true" : "false"}" title="${PM.esc(title)}">` +
      `${label}${count == null ? "" : ` <b>${count}</b>`}</button>`;
    box.innerHTML =
      pill(`data-g="A+"`, "g", "A+", n("A+"), "Filter to A+ specs", state.grade === "A+") +
      pill(`data-g="A"`, "", "A", n("A"), "Filter to A specs", state.grade === "A") +
      pill(`data-g="B"`, "", "B", n("B"), "Filter to B specs", state.grade === "B") +
      pill(`data-pill="confl"`, "o", "⨂ Multi-lens", nConf,
        "Specs that another lens agrees with right now — click to filter", state.confOnly);
    box.querySelectorAll("[data-g]").forEach((b) => b.addEventListener("click", () => {
      state.grade = state.grade === b.dataset.g ? "all" : b.dataset.g;
      $$("#sp-grade-filter .seg-btn").forEach((c) => c.classList.toggle("is-active", c.dataset.grade === state.grade));
      renderPills(); render();
    }));
    box.querySelectorAll("[data-pill]").forEach((b) => b.addEventListener("click", () => {
      state.confOnly = !state.confOnly;
      renderPills(); render();
    }));
  }

  function render() {
    const list = $("#sp-list");
    // No scan loaded. While a market loads: a loading line, never the old
    // market's rows (R6). After a failed load #sp-sub already says why and
    // offers a retry, so do not ALSO claim "no setups / the gates are strict".
    if (!state.data) {
      list.innerHTML = state.loading
        ? `<div class="placeholder"><p>Loading the ${PM.esc(state.market.toUpperCase())} specs scan…</p></div>`
        : "";
      return;
    }
    const rows = visibleRows(), lost = lensLost();
    list.innerHTML = rows.length
      ? rows.map(rowHTML).join("")
      : state.confOnly && lost
      ? `<div class="placeholder"><h3>Couldn't load ${lost}</h3>
         <p>So Multi-lens can't tell if any spec here lines up. Reload to try again, or tap ⨂ Multi-lens to see the specs without it.</p></div>`
      : state.confOnly && !state.confl
      ? `<div class="placeholder"><h3>Loading the lens files…</h3>
         <p>Multi-lens can't tell which specs line up until they are in.</p></div>`
      : `<div class="placeholder"><h3>No spec setups in this view</h3>
         <p>${state.confOnly
          ? "No multi-lens agreement among these specs right now — tap the pill to widen."
          : "The gates are strict (3× volume spike + base + breakout, all mandatory)."}</p></div>`;

    $$(".row-wrap", list).forEach((row) => {
      row.querySelector(".row").addEventListener("click", (e) => {
        if (e.target.closest("a.tkr")) return;
        const open = row.classList.toggle("open");
        const btn = row.querySelector(".row-expand");
        if (btn) btn.setAttribute("aria-expanded", String(open));
      });
    });
  }

  // ── Specs → VIVEK graduates (owner-ruled, 2026-07-31) ────────────────────
  // Report-only evidence strip: names this lens surfaced FIRST that later
  // appeared in the published VIVEK scan — the discovery lens feeding the
  // core lens, counted. Reads data/spec_graduation.json (written nightly by
  // scanner/specgrad.py); absent, broken or empty → the strip stays hidden.
  // Nothing here feeds grades, filters or the bot — display only.
  async function loadGrads() {
    const host = $("#sp-grads");
    if (!host) return;
    host.hidden = true;
    const m = state.market;                   // the market this fetch is FOR
    try {
      const res = await PM.fetchTimeout("data/spec_graduation.json", { cache: "no-cache" });
      if (!res.ok) return;                    // no registry yet — invisible
      const reg = await res.json();
      if (m !== state.market) return;         // switched while in flight
      const mk = (reg && reg.markets && reg.markets[state.market]) || {};
      const grads = Array.isArray(mk.graduates) ? mk.graduates : [];
      const total = Number(mk.graduated_total) || grads.length;
      const watching = mk.seen && typeof mk.seen === "object"
        ? Object.keys(mk.seen).length : 0;
      // From the market alone — state.data may still hold the PREVIOUS
      // market's payload when this fires at the top of a market switch.
      const cur = state.market === "asx" ? "A$" : "$";
      // UI100 #97 (2026-10-20): the strip folds to one line ("SPECS → VIVEK
      // · 51 graduates ▸"); the note and the latest six open under it. A fold
      // the reader opened stays open across a market switch.
      const wasOpen = !!host.querySelector(".spg-fold[open]");
      const fold = (n, note, body) => `<details class="spg-fold"${wasOpen ? " open" : ""}>
          <summary class="spg-head">
            <span class="spg-title">SPECS → VIVEK</span>
            <b class="spg-count">${Number(n) || 0}</b>
            <span class="spg-lbl">graduate${Number(n) === 1 ? "" : "s"}</span>
          </summary>
          <p class="spg-note">${note}</p>${body}
        </details>`;
      if (!total && !watching) {
        // The registry exists but this market has nothing recorded yet —
        // say so instead of vanishing, so "no graduates" reads as the
        // surface's honest state rather than a broken strip (owner item 3;
        // still display-only, still fed by the same report file).
        host.innerHTML = fold(0, `None yet for ${PM.esc(state.market.toUpperCase())} — Specs names enter the watch on first appearance and are counted when they later cross into the published VIVEK scan.`, "");
        host.hidden = false;
        return;
      }
      const rows = grads.slice(-6).reverse().map((g) => `<div class="spg-row">
          <b class="spg-sym">${PM.esc(g.symbol || "")}</b>
          ${PM.sectorPillHTML ? PM.sectorPillHTML(m, g.symbol) : ""}
          <span class="spg-name">${PM.esc(g.name || "")}</span>
          <span class="spg-path">${PM.esc(cur)}${fp(g.spec_price)} → ${PM.esc(cur)}${fp(g.vivek_price)}</span>
          ${g.grade ? `<span class="spg-grade" title="VIVEK grade on graduation day">${PM.esc(g.grade)}</span>` : ""}
          <span class="spg-days" title="Days from first Specs appearance to VIVEK graduation">${PM.esc(g.days != null ? g.days + "d" : "—")}</span>
        </div>`).join("");
      host.innerHTML = fold(total,
        `Names this lens surfaced first that later crossed into the published VIVEK scan · watching ${Number(watching) || 0}` +
        (grads.length ? ` · the latest ${Math.min(6, grads.length)}:` : ""),
        rows ? `<div class="spg-rows">${rows}</div>` : "");
      host.hidden = false;
    } catch (_) { /* report-only strip — it never breaks the page */ }
  }

  function syncMarketButtons() {
    $$("#sp-market .market-btn").forEach((b) => {
      const on = b.dataset.market === state.market;
      b.classList.toggle("is-active", on);
      b.setAttribute("aria-selected", String(on));
    });
  }

  // COVERAGE, in counts and never as a percentage: the reading momentum.js
  // coverage() already gives its page. The publisher (scanner/spec_run.py)
  // writes `universe_size` = the WHOLE ASX list, not the sub-$0.50 names;
  // `downloaded` = how many of them returned bars that night; and, from
  // 2026-12-22, `cached` = how many more were screened off the bars an
  // earlier run saved (the frame cache). The file of 22 Dec read "1,184 of
  // 2,064 downloaded" beside a green dot: 880 names were never screened.
  // `line` goes in the header as it always has (REFINE200 #179); `note` is
  // one sentence, whenever the night's own download was short of the list;
  // `partial` turns the dot amber with it, so a green dot never sits beside a
  // short count, even on a night the saved bars filled every gap.
  // The words say what the file says and no more. The names left over
  // "returned no bars" that night (Momentum's verb): most are names Yahoo
  // never answers for, but on a throttled night with nothing saved they are
  // names that do trade. Saved bars are "saved", never "older": on a weekend
  // run they can end on the same last bar as the night's download.
  // The sentence is kept short (two lines on a phone with or without the
  // saved-bars count) because the row it sits in is reserved at that height
  // while the file loads. An older file carries the universe size alone,
  // which is NOT how many names were scanned, so it is named as what it is
  // and nothing is claimed about the rest.
  function coverage(d) {
    const n = (v) => (typeof v === "number" && isFinite(v) ? v : null);
    const fmt = (v) => v.toLocaleString("en-AU");
    const got = n(d && d.downloaded), all = n(d && d.universe_size);
    if (got == null) return { line: all != null ? `universe ${fmt(all)}` : "", note: "", partial: false };
    if (all == null) return { line: `${fmt(got)} downloaded`, note: "", partial: false };
    const line = `${fmt(got)} of ${fmt(all)} downloaded`;
    if (got >= all) return { line, note: "", partial: false };   // the whole list downloaded
    const kept = n(d.cached) > 0 ? d.cached : 0;   // absent before 2026-12-22
    const missing = all - got - kept;
    const saved = kept ? `, ${fmt(kept)} on saved bars` : "";
    // missing <= 0 needs kept > 0 here, so the second sentence always names
    // the saved bars that closed the gap.
    const note = missing > 0
      ? `This screen covers ${fmt(got + kept)} of ${fmt(all)} names${saved}; the other ${fmt(missing)} returned no bars.`
      : `This screen covers all ${fmt(all)} names${saved}.`;
    return { line, note, partial: true };
  }

  async function load() {
    // The market this call is FOR. A switch can land while the fetch is in
    // flight; applying the old answer would put ASX rows under the NASDAQ
    // heading and join NASDAQ confluence onto them (Tier 5 #79's app.js bug,
    // REFINE200 #175). Both the success and the failure path check it.
    const m = state.market;
    state.gen = (state.gen || 0) + 1;
    const gen = state.gen;
    // D4: the status dot follows the load (sync / fresh / partial / stale /
    // failed).
    const setDot = (cls, title) => {
      const dot = typeof document !== "undefined" ? document.getElementById("sp-dot") : null;
      if (!dot) return;
      dot.className = "deck-dot " + cls;
      dot.title = title || "";
    };
    // The coverage sentence under the pills. While a file loads the row is
    // kept, empty, at the height the sentence usually takes (phasemap.css
    // .sp-cover.is-wait; specs.html starts it that way), so the toolbar and
    // the list under the deck do not hop when it lands. After that it is
    // there only when the loaded file's download was short: a switch or a
    // failed load never leaves the last file's count on screen.
    const setCover = (text, waiting) => {
      const cover = $("#sp-cover");
      if (!cover) return;
      cover.textContent = text || "";
      cover.className = "sp-cover" + (waiting ? " is-wait" : "");
      cover.hidden = !text && !waiting;
    };
    if (state.ctrl) { try { state.ctrl.abort(); } catch (_) { /* already done */ } }
    const ctrl = typeof AbortController === "function" ? new AbortController() : null;
    state.ctrl = ctrl;
    const stale = () => gen !== state.gen || m !== state.market;
    state.data = null;
    state.loading = true;
    state.confl = null;
    $("#sp-title").textContent = `SPECS · ${m.toUpperCase()} · loading…`;
    setDot("sync", "Loading the latest scan");
    setCover("", true);
    renderPills();
    render();
    loadGrads();   // graduation strip rides beside the scan, never gates it
    try {
      const res = await PM.fetchTimeout(`data/${m}_spec.json`,
        ctrl ? { cache: "no-cache", signal: ctrl.signal } : { cache: "no-cache" });
      if (!res.ok) throw new Error("HTTP " + res.status);
      const data = await res.json();
      if (stale()) return;
      state.data = data;
      state.loading = false;
      $("#sp-title").textContent =
        `SPECS · ${m.toUpperCase()} · ${state.data.results.length} setups`;
      const cov = coverage(state.data);
      // Its age counts from the last time a run looked: with no newer session
      // (a weekend, a holiday) the nightly leaves the list and stamps checked_at.
      const staleBadge = PM.staleBadgeHTML(state.data.checked_at || state.data.generated_at);
      $("#sp-sub").innerHTML = PM.esc(
        `${PM.fmtMelb(state.data.generated_at)} · ${cov.line ? cov.line + " · " : ""}` +
        `volume-spike breakouts · sub-$0.50 · the discovery lens`)
        + staleBadge;
      // D4 (audit 2026-12-02): the dot was never set, so a stale file showed
      // the default green "live" dot. Stale = the same rule as the badge.
      // 22 Dec 2026: a current file whose download was short of the market
      // is amber too (Momentum's rule), with the count in words under the
      // pills.
      const isStale = !!staleBadge;
      setDot(isStale ? "is-stale warn" : (cov.partial ? "is-partial warn" : "is-fresh"),
        isStale ? "The last scan is older than expected"
          : (cov.partial ? "The scan is current, but its download did not cover the whole market" : "Scan is current"));
      setCover(cov.note);
      state.confl = null;
      renderPills();
      PM.loadConfluence(m).then((c) => {
        if (stale()) return;
        state.confl = c;
        renderPills();
        render();
      });
    } catch (err) {
      if (stale()) return;
      state.data = null;
      state.loading = false;
      setDot("warn", "The scan could not be loaded");
      setCover("");
      renderPills();
      $("#sp-title").textContent = `SPECS · ${state.market.toUpperCase()}`;
      // Same split as the other lens pages (2026-07-29): only a 404 means the
      // scan is missing; a network/CDN failure gets the truth and a retry.
      if (PM.loadFailKind(err) === "missing") {
        $("#sp-sub").textContent = `No ${state.market.toUpperCase()} specs scan yet (${err.message})`;
      } else {
        $("#sp-sub").innerHTML =
          PM.esc(`Couldn't load the ${state.market.toUpperCase()} specs scan — connection problem. `) +
          PM.retryHTML("sp-retry-load");
        const b = document.getElementById("sp-retry-load");
        if (b) b.addEventListener("click", () => { b.disabled = true; load(); });
      }
    }
    render();
  }

  $$("#sp-market .market-btn").forEach((btn) => btn.addEventListener("click", () => {
    if (btn.dataset.market === state.market) return;
    state.market = btn.dataset.market;
    try { localStorage.setItem("sp-market", state.market); } catch (_) {}
    syncMarketButtons();
    load();
  }));
  $$("#sp-grade-filter .seg-btn").forEach((chip) => chip.addEventListener("click", () => {
    $$("#sp-grade-filter .seg-btn").forEach((c) => c.classList.toggle("is-active", c === chip));
    state.grade = chip.dataset.grade;
    renderPills();
    render();
  }));
  $$("#sp-sort-filter .seg-btn").forEach((chip) => chip.addEventListener("click", () => {
    $$("#sp-sort-filter .seg-btn").forEach((c) => c.classList.toggle("is-active", c === chip));
    state.sort = chip.dataset.sort;
    render();
  }));
  $("#sp-search").addEventListener("input", (e) => { state.q = e.target.value; render(); });

  // Back from a chart (js/util.js): the filters, and the place on the list.
  const KEPT = ["grade", "sort", "q", "confOnly"];
  const back = VivekUtil.keepPlace({ list: "#sp-list",
    view: () => Object.fromEntries(KEPT.map((k) => [k, state[k]])) });
  if (back) {
    KEPT.forEach((k) => { if (typeof back[k] === typeof state[k]) state[k] = back[k]; });
    $$("#sp-grade-filter .seg-btn").forEach((c) => c.classList.toggle("is-active", c.dataset.grade === state.grade));
    $$("#sp-sort-filter .seg-btn").forEach((c) => c.classList.toggle("is-active", c.dataset.sort === state.sort));
    $("#sp-search").value = state.q;
  }

  syncMarketButtons();
  load();
})();
