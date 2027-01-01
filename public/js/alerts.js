/* js/alerts.js?v=18 */
/* ALERTS page — the multi-lens alignment log (push delivery was removed
   2026-08-27, so this page is the only place they show). Reads
   public/data/phasemap/alert_history.json, a ROLLING window: confluence_alert
   keeps only the newest HISTORY_CAP entries, so the sub-line says how far back
   it reaches (REFINE200 #192) rather than implying it is every alignment.
   2026-07-10: market filter + collapsible day groups (the log grew fast —
   ~27 alignments/day — so only the newest day starts expanded; since UI100
   #94 a collapsed day is not rendered until it is opened). */
(() => {
  "use strict";
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  // One timestamp convention: Melbourne on screen, UTC in the tooltip.
  const melbFmtD = new Intl.DateTimeFormat("en-CA", { timeZone: "Australia/Melbourne",
    year: "numeric", month: "2-digit", day: "2-digit" });
  const melbFmtT = new Intl.DateTimeFormat("en-AU", { timeZone: "Australia/Melbourne",
    hour: "numeric", minute: "2-digit" });
  const melbDay = (iso) => { const d = new Date(iso); return isNaN(d) ? String(iso).slice(0, 10) : melbFmtD.format(d); };
  const melbClock = (iso) => { const d = new Date(iso); return isNaN(d) ? "" : melbFmtT.format(d); };
  const melbTime = (iso) => { const c = melbClock(iso); return c ? c + " Melb" : ""; };
  // #88: relative time on screen (the daily glance), full Melbourne + UTC in
  // the tooltip. The row also prints the Melbourne clock time beside it
  // ("5h · 4:46 pm"), since a phone has no hover; the day group's heading
  // carries the date. Compact on purpose ("now", "12m", "5h", "3d" -- no
  // "ago"): at 360px a 5-letter NASDAQ row's second line has no room for
  // "23h ago · 12:59 pm", and the time would drop onto a third line.
  // UI100 #93 (2026-10-20): the row is one line (two on a phone since the
  // sector's word, 2027-01-01), and on a phone only the clock time shows (.al-rel hides the relative part at <= 560px).
  // CANONICAL NULL-LAST SORT (owner spec, audit 2026-12-02): a missing value
  // (null, undefined, NaN, "") sorts LAST in both directions; the direction
  // is an argument, never sort-then-reverse.
  const { cmpNullLast } = VivekUtil;   // the one null-last comparator (js/util.js)

  // S8 (audit 2026-12-02): a hung connection becomes a rejection after this
  // long, so the page reaches its "Tap to retry" state instead of sitting on
  // "Loading…" until the OS gives up. This page has no PM.fetchTimeout.
  const FETCH_TIMEOUT_MS = 15000;
  const fetchT = (url, opts) => fetch(url, VivekUtil.timedInit(opts, FETCH_TIMEOUT_MS));   // js/util.js

  const relTime = (iso) => {
    const t = Date.parse(iso || ""); if (!isFinite(t)) return "";
    const s = Math.max(0, (Date.now() - t) / 1000);
    if (s < 60) return "now";
    const m = s / 60; if (m < 60) return Math.round(m) + "m";
    const h = m / 60; if (h < 24) return Math.round(h) + "h";
    return Math.floor(h / 24) + "d";
  };

  // byDay: the filtered rows per Melbourne day from the last render, so a
  // collapsed day can draw its rows when it is opened. toggled: the days the
  // reader opened or closed by hand, as they left them (kept across filter
  // taps and searches).
  const state = { entries: [], market: "all", q: "", triplesOnly: false, failed: false,
                  byDay: {}, toggled: {} };

  // UI100 #93 (2026-10-20): one line per alignment — ticker · side · lens
  // count · market · sector (2027-01-01) · time; on a phone market and sector
  // take a small second one. 797 of 800 logged rows were PHASEMAP + VIVEK, so
  // that pair is implied and named only in the tooltip; any other set of
  // lenses (every 3-lens row, a SPECS pair) is still spelled out. The blue
  // "new since your last visit" dot went (its gbs:alerts-seen key is still
  // written after a load, as a prior-use marker only -- see the fetch below).
  const IMPLIED_LENSES = "PHASEMAP + VIVEK";
  // What the company does, in one word (js/sector-label.js): "" for a coin.
  const secPill = (m, s) => (window.VivekSector ? window.VivekSector.pill(m, s) : "");
  function rowHTML(e) {
    const triple = e.count >= 3;
    const arrow = e.side === "short" ? "▼" : "▲";
    const dir = e.side === "short" ? "&dir=bearish" : "&dir=bullish";
    const lenses = (e.lenses || []).join(" + ");
    return `<a class="al-row${triple ? " al-row-triple" : ""}" ` +
      `href="chart.html?m=${esc(e.market)}&s=${encodeURIComponent(e.ticker)}&src=alerts${dir}" ` +
      `title="${esc(`${e.count}-lens alignment${lenses ? ": " + lenses : ""}`)}">` +
      `<span class="pm-ticker">${esc(e.ticker)}</span>` +
      `<span class="pm-dir ${e.side === "short" ? "pm-dir-short" : "pm-dir-long"}">${arrow} ${esc(String(e.side).toUpperCase())}</span>` +
      `<span class="pm-conf${triple ? " pm-conf-3" : ""}">${triple ? "🎯" : "⨂"} ${esc(e.count)}</span>` +
      `<span class="al-tags"><span class="pm-sector">${esc(String(e.market).toUpperCase())}</span>` +
      secPill(e.market, e.ticker) +
      (lenses && lenses !== IMPLIED_LENSES ? `<span class="al-lenses">${esc(lenses)}</span>` : "") + `</span>` +
      `<span class="al-time" data-iso="${esc(e.date)}" title="${esc(melbTime(e.date))} · UTC ${esc(String(e.date).slice(11, 16))}">` +
        (relTime(e.date) && melbClock(e.date)
          ? `<span class="al-rel">${esc(relTime(e.date))} · </span>${esc(melbClock(e.date))}`
          : esc(relTime(e.date) || melbClock(e.date))) + `</span>` +
      `</a>`;
  }

  // " · newest 800 kept, back to 26 Sep": the oldest entry's Melbourne date,
  // read off the file, so the window is stated, never assumed. UI100 #95
  // (2026-10-20): worded short so the whole sub-line fits one phone line.
  const melbShort = new Intl.DateTimeFormat("en-AU", { timeZone: "Australia/Melbourne",
    day: "numeric", month: "short" });
  function windowNote(entries) {
    let oldest = Infinity;
    for (const e of entries || []) {
      const t = Date.parse((e && e.date) || "");
      if (isFinite(t) && t < oldest) oldest = t;
    }
    if (!isFinite(oldest)) return "";
    return ` · newest ${entries.length} kept, back to ${melbShort.format(new Date(oldest))}`;
  }

  // UI100 #94 (2026-10-20): only the newest day is open, and a collapsed day
  // holds no rows until it is opened (800 rows were ~6,600 DOM nodes). A
  // ticker search narrow enough to read opens every day it matches, whatever
  // the reader opened or closed before it (UI100 review: a remembered close
  // used to hide a matching day).
  const OPEN_ALL_MAX = 150;
  // The day key is already a Melbourne calendar date (YYYY-MM-DD). Shown as
  // "Tue 15 Dec", the form every other page uses; the key stays in the title.
  const dayFmt = new Intl.DateTimeFormat("en-AU", { timeZone: "UTC", weekday: "short", day: "numeric", month: "short" });
  function dayLabel(day) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(day || ""));
    if (!m) return day;
    const t = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3], 12));
    if (isNaN(t)) return day;
    const now = new Date().getUTCFullYear();
    return dayFmt.format(t).replace(",", "") + (+m[1] !== now ? " " + m[1] : "");
  }
  function dayGroupHTML(day, dayRows, byDefault, openAll) {
    const open = openAll ||
      (Object.prototype.hasOwnProperty.call(state.toggled, day) ? state.toggled[day] : byDefault);
    const triples = dayRows.filter((e) => e.count >= 3).length;
    return `<details class="al-day-group" data-day="${esc(day)}" data-rendered-open="${open ? 1 : 0}"${open ? " open" : ""}>
        <summary class="al-day-summary">
          <span class="al-day-date" title="${esc(day)}">${esc(dayLabel(day))}</span>
          <span class="al-day-count">${dayRows.length} alignment${dayRows.length === 1 ? "" : "s"}${triples ? ` · 🎯 ${triples} triple${triples === 1 ? "" : "s"}` : ""}</span>
          <span class="al-day-chev" aria-hidden="true">▾</span>
        </summary>
        <div class="al-day">${open ? dayRows.map(rowHTML).join("") : ""}</div>
      </details>`;
  }
  // Draws a day's rows the first time it opens, and remembers the reader's
  // open/close so a filter tap or a search keeps it.
  // UI100 review (2026-10-20): only a toggle the READER caused is a choice.
  // Chrome also fires `toggle` for every <details open> that render() inserts;
  // that one arrives with the open state render() stamped on the group
  // (data-rendered-open), so it is not recorded -- it used to be read as the
  // reader re-choosing the default, which deleted their real choice. A
  // reader's toggle is stored as they left it (not deleted when it matches
  // the default) and becomes the group's new stamp.
  function onDayToggle(ev) {
    const g = ev.target;
    if (!g || !g.classList || !g.classList.contains("al-day-group")) return;
    const day = g.dataset.day;
    const now = g.open ? "1" : "0";
    if (g.dataset.renderedOpen !== now) {
      state.toggled[day] = g.open;
      g.dataset.renderedOpen = now;
    }
    const box = g.querySelector(".al-day");
    if (g.open && box && !box.firstElementChild) box.innerHTML = (state.byDay[day] || []).map(rowHTML).join("");
  }

  function render() {
    const list = document.getElementById("al-list");
    const sub = document.getElementById("al-sub");
    sub.title = "";
    if (state.failed) {
      // A failed load is not an empty log: say so, and offer a retry (a filter
      // tap must not repaint it as "No alignments logged yet").
      sub.textContent = "Couldn't load the alert history (connection problem).";
      list.innerHTML = '<div class="pm-empty"><button type="button" class="pm-chip" ' +
        'id="al-retry">Tap to retry</button></div>';
      const retry = document.getElementById("al-retry");
      if (retry) retry.addEventListener("click", () => { retry.disabled = true; loadHistory(); });
      return;
    }
    const q = state.q.trim().toUpperCase();
    const rows = state.entries.filter((e) =>
      (state.market === "all" || e.market === state.market) &&
      (!state.triplesOnly || e.count >= 3) &&
      (!q || String(e.ticker || "").toUpperCase().includes(q)));
    // UI100 review (2026-10-20): the market's name is not repeated here (the
    // active chip says it; "493 NASDAQ alignments" pushed the date off a
    // 360px line), and a search that finds nothing still says how far back
    // the log it searched reaches.
    if (!rows.length) {
      sub.textContent = state.entries.length
        ? "No alignments match the current filters" + windowNote(state.entries)
        : "No alignments logged yet — the log fills as the scans run.";
      list.innerHTML = "";
      return;
    }
    sub.textContent = `${rows.length} alignment${rows.length === 1 ? "" : "s"}` +
      windowNote(state.entries);
    sub.title = sub.textContent;
    const byDay = {};
    rows.forEach((e) => {
      const day = melbDay(e.date || "");
      (byDay[day] = byDay[day] || []).push(e);
    });
    state.byDay = byDay;
    const openAll = !!q && rows.length <= OPEN_ALL_MAX;
    list.innerHTML = Object.keys(byDay).sort().reverse()
      .map((day, i) => dayGroupHTML(day, byDay[day], i === 0, openAll)).join("");
  }
  // `toggle` does not bubble: listen in the capture phase.
  document.getElementById("al-list").addEventListener("toggle", onDayToggle, true);

  document.querySelectorAll("#al-market .pm-chip").forEach((chip) =>
    chip.addEventListener("click", () => {
      document.querySelectorAll("#al-market .pm-chip").forEach((c) =>
        c.classList.toggle("is-active", c === chip));
      state.market = chip.dataset.market;
      render();
    }));

  const triplesChip = document.getElementById("al-triples");
  if (triplesChip) triplesChip.addEventListener("click", () => {
    state.triplesOnly = !state.triplesOnly;
    triplesChip.classList.toggle("is-active", state.triplesOnly);
    render();
  });
  const search = document.getElementById("al-search");
  if (search) search.addEventListener("input", () => { state.q = search.value || ""; render(); });

  // Back from a chart (js/util.js): the filters, the days left open, and the
  // place on the list.
  const KEPT = ["market", "q", "triplesOnly", "toggled"];
  const back = VivekUtil.keepPlace({ list: "#al-list",
    view: () => Object.fromEntries(KEPT.map((k) => [k, state[k]])) });
  if (back) {
    KEPT.forEach((k) => { if (back[k] != null && typeof back[k] === typeof state[k]) state[k] = back[k]; });
    document.querySelectorAll("#al-market .pm-chip").forEach((c) =>
      c.classList.toggle("is-active", c.dataset.market === state.market));
    if (triplesChip) triplesChip.classList.toggle("is-active", state.triplesOnly);
    if (search) search.value = state.q;
  }

  function loadHistory() {
    fetchT("data/phasemap/alert_history.json", { cache: "no-cache" })
      .then((r) => { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then((j) => {
        // A 200 with no entries list is a failed read, not an empty log
        // ("No alignments logged yet" over a file that never arrived).
        if (!j || !Array.isArray(j.entries)) throw new Error("bad payload");
        return j;
      })
      .then((j) => {
        state.failed = false;
        state.entries = j.entries;
        render();
        // UI100 review (2026-10-20): no NEW dot reads this any more (UI100 #93);
        // it stays because app.js's PRIOR_USE_KEYS counts it as proof this
        // browser has used the site before (it gates the first-visit tour).
        try { localStorage.setItem("gbs:alerts-seen", String(Date.now())); } catch (_) {}
      }, () => {
        // the FETCH AND THE PARSE only: a render fault is not a connection
        // problem, and surfaces as an unhandled rejection instead
        state.failed = true;
        render();
      });
  }
  loadHistory();

  // ── Fix-10 #2: YOUR price-alert lines, managed here ───────────────────────
  // Every ⏰ one-shot alert set with the chart's 🔔 tool (gbs:palerts:*), in
  // one place: level, direction it's waiting on, when it was set, one-tap
  // remove, and a link to the chart it lives on. Fires happen on the chart
  // page (live tick) and the dashboard (every scan) — this is the ledger.
  function paEsc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g,
      (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }
  function paFmt(v) {
    if (v == null || !isFinite(v)) return "—";
    const a = Math.abs(v);
    return a >= 100 ? (+v).toFixed(2) : a >= 1 ? (+v).toFixed(3) : a >= 0.01 ? (+v).toFixed(4) : (+v).toFixed(6);
  }
  function paAgo(t) {
    if (!t) return "";
    const m = Math.max(0, Math.round((Date.now() - t) / 60000));
    return m < 60 ? `${m}m ago` : m < 2880 ? `${Math.round(m / 60)}h ago` : `${Math.round(m / 1440)}d ago`;
  }
  // B28 (audit 2026-12-02): the side an alert waits on, read off the price it
  // was set at (`ref`). An alert saved before any price had loaded has no
  // ref, and the chart then fires it on a cross EITHER way (its first live
  // tick becomes the reference); it used to be listed as "crosses below".
  function paWaitLabel(a) {
    const ref = a && typeof a.ref === "number" && isFinite(a.ref) ? a.ref : null;
    const p = a && typeof a.p === "number" && isFinite(a.p) ? a.p : null;
    if (ref == null || p == null || ref === p) return "↕ crosses either way";
    return ref < p ? "▲ crosses above" : "▼ crosses below";
  }
  function renderPriceAlerts() {
    let host = document.getElementById("pa-manager");
    if (!host) {
      host = document.createElement("section");
      host.id = "pa-manager";
      host.className = "pa-manager";
      const anchor = document.querySelector(".pm-filters");
      if (!anchor || !anchor.parentNode) return;
      anchor.parentNode.insertBefore(host, anchor);
      host.addEventListener("click", (e) => {
        const del = e.target.closest("[data-pa-del]");
        if (!del) return;
        const [key, idx] = del.getAttribute("data-pa-del").split("|");
        try {
          const list = JSON.parse(localStorage.getItem(key) || "[]") || [];
          list.splice(+idx, 1);
          if (list.length) localStorage.setItem(key, JSON.stringify(list));
          else localStorage.removeItem(key);
        } catch (_) {}
        renderPriceAlerts();
      });
    }
    const rows = [];
    try {
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i);
        if (!k || k.indexOf("gbs:palerts:") !== 0) continue;
        const parts = k.split(":");
        const market = parts[2] || "", sym = parts[3] || "";
        let list = [];
        try { list = JSON.parse(localStorage.getItem(k) || "[]") || []; } catch (_) { continue; }
        list.forEach((a, idx) => rows.push({ k, idx, market, sym, a }));
      }
    } catch (_) {}
    if (!rows.length) { host.hidden = true; return; }
    rows.sort((x, y) => x.market.localeCompare(y.market) || x.sym.localeCompare(y.sym) ||
      cmpNullLast(x.a && x.a.p, y.a && y.a.p, 1));
    const MKT = { asx: "ASX", nasdaq: "NASDAQ", crypto: "CRYPTO", scalp: "SCALP" };
    host.hidden = false;
    host.innerHTML =
      `<div class="pa-mg-hd">⏰ Your price-alert lines <b>${rows.length}</b>` +
      `<span class="pa-mg-sub">set with the 🔔 tool on any chart · one-shot — they fire on the chart and on every scan, then clear</span></div>` +
      `<div class="pa-mg-rows">` +
      rows.map((r) => {
        return `<div class="pa-mg-row">` +
          `<a class="pa-mg-sym" href="chart.html?m=${paEsc(r.market)}&s=${encodeURIComponent(r.sym)}&mode=vivek" title="Open the chart">${paEsc(r.sym)}</a>` +
          `<span class="pa-mg-mkt">${MKT[r.market] || paEsc(r.market.toUpperCase())}</span>` +
          secPill(r.market, r.sym) +
          `<span class="pa-mg-px">${paEsc(paWaitLabel(r.a))} <b>${paFmt(r.a.p)}</b></span>` +
          `<span class="pa-mg-ago" data-t="${paEsc(r.a.t || "")}">${paAgo(r.a.t)}</span>` +
          `<button class="pa-mg-del" type="button" data-pa-del="${paEsc(r.k)}|${r.idx}" title="Remove this alert" aria-label="Remove alert">✕</button>` +
        `</div>`;
      }).join("") + `</div>`;
  }
  renderPriceAlerts();
  // B28: the relative times ("5h", "12m ago") are worked out once per paint;
  // a page left open would show them frozen. Once a minute, only the text of
  // those spans is refreshed (no list rebuild, so open days and scroll stay).
  function refreshTimes() {
    if (typeof document.hidden === "boolean" && document.hidden) return;
    document.querySelectorAll(".al-time[data-iso]").forEach((el) => {
      const rel = el.querySelector(".al-rel");
      const r = relTime(el.getAttribute("data-iso"));
      if (rel && r) rel.textContent = r + " · ";
    });
    document.querySelectorAll(".pa-mg-ago[data-t]").forEach((el) => {
      el.textContent = paAgo(+el.getAttribute("data-t"));
    });
  }
  setInterval(refreshTimes, 60000);
  window.addEventListener("storage", (e) => { if (e.key && e.key.indexOf("gbs:palerts:") === 0) renderPriceAlerts(); });
})();
