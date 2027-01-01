/* js/stalled.js?v=27 */
/* STALLED — the position decision surface (2026-08-01).

   Renders the positions the stale probe has already flagged (`stale_pinged`,
   stamped by scanner/broker/vivek_run._stale_probe) into #stalled-strip on
   journal.html, so the owner can see exactly what is locking capacity.

   ONE LINE UNTIL TAPPED (UI100 #54/#55, 2026-10-20). The journal used to open
   on this 23-row table. It is now a <details>, shut by default, whose summary
   is the count and the combined R ("⏳ 23 stalled · +0.49R combined"); the
   totals, the rows and the Emergency close fold sit inside. The "Your call"
   column became "Status": nothing is closed by hand since 2026-10-14, so the
   column states where each row stands with the rules.

   WHY IT EXISTS. The probe's push ping is a moment; this is the standing
   answer to "what is squatting my slots right now". The two automatic rules
   leave a gap on purpose — MAX_HOLD_DAYS only time-stops pre-TP1 stalls, and a
   runner past TP1 is exempt from it forever — so a +0.1R runner can hold one
   of the book's scarce slots (60 since 2026-09-27; 30 when this was written)
   for months with nothing on any page saying so. With the book at its global
   cap, every stalled row is a slot a new A/A+ setup cannot have.

   EMERGENCY ONLY, FOLDED AWAY (2026-10-14, owner: "I'm no longer going to
   close anything by hand"). The hc4-1 sample is meant to measure the rules,
   and a hand close in it measures the owner's timing instead, so the per-row
   Close buttons now sit inside a collapsed, plainly labelled "Emergency
   close" <details> under the list, shut by default. The write path itself is
   unchanged and still works for a genuine emergency.

   ONE WRITE PATH, AND IT IS THE OWNER'S FINGER (owner-ruled 2026-08-07).
   Nothing here decides. No threshold, no timer, no condition in this file
   closes anything — a row is stalled if and only if the engine stamped it,
   and nothing is sent until a human has done TWO deliberate things: picked
   the row(s), then pressed the one confirm control that names exactly what
   it is about to do.

   ONE RUN FOR THE LOT (2026-08-13, owner: "close each one FAST"). The first
   version sent one workflow run per close and serialised them, which was
   correct about the collision and wrong about the unit of work: the collision
   was never between CLOSES, it was between concurrent RUNS racing the same
   book files through the scan mutex. Nine closes as nine runs is nine
   dispatch->run->deploy round trips (~half an hour of watching "waiting…");
   nine closes as ONE batch run is one checkout, one commit, one deploy —
   roughly the wall-clock of one. So the strip now collects picks and sends
   them as a single POST, and the pipeline closes them sequentially
   in-process where there is no race to lose.

   The clauses every future edit must preserve:

     * NOTHING HERE DECIDES — see above. Picking is a human act per row; the
       confirm states the count and the prices come from the rows themselves.
     * The write is exactly one call, POST /api/close, with journal_type
       hard-coded "bot". One request regardless of how many rows are picked.
       That endpoint is the pre-existing, validated, rate-limited dispatcher;
       this file adds a caller, not a capability.
     * Each row books at its OWN last_mark in the book as the close is booked
       (vivek_run.close_bot_batch, 2026-12-25; close.js already sends the one
       of the moment the press arrives). Until then it booked the one this
       strip was painted with, hours old in a tab left open. The one
       sent from here is what the R beside it and the bar's total are computed
       from: the strip is painted again with the page's own refresh, unless
       somebody is using it, and then it keeps its numbers until they are done.
       A row with no usable mark cannot be picked at all (fail-closed: no
       honest price, no pick).
     * A TRADE IS ITS MARKET AND ITS TICKER, "nasdaq:CCP", in every lookup, set
       and map here, as it is in the book, on the server and in journal.js's
       watchCloseAll. Never the ticker alone: some are one company on the ASX and
       another on NASDAQ. Until 25 Dec 2026, with one of those quiet on both, the
       bar gave the other one's R, the other one's button wore the mark, and the
       one that had closed was waited for as if it had not.
     * "closed ✓" is only ever claimed once the trade is actually gone from
       the PUBLISHED book. A 202 is an accepted dispatch, not a landed close —
       that gap is where six closes went missing on 2026-08-07 — so the strip
       polls the same artifact the whole page reads and settles each row
       individually. An entry the batch run did not close stays in the open
       book and honestly times out to "check the book"; one that was closed
       another way first (say a time-stop beat us to it) has left the book
       too, so it settles as closed like any landed close.
     * Still no localStorage, no sessionStorage, no KV, no second endpoint.
     * THE PASSWORD (owner, 2026-12-25) goes with the POST and is checked by the
       SERVER. This file cannot know the word: it carries what was typed, sends
       nothing while the box is empty, and the press empties the box.

   test/stalled.test.js pins the clauses above against the shipped source, the
   password's in test/login_link.test.js. */
(() => {
  "use strict";

  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  // The page's ONE read of the book and the rules (nav.js window.VivekBook,
  // REFINE200 #68) — journal.js reads the same promise. A poll passes `bust`
  // to get past every cache layer (?t= + no-store). The direct fetch is the
  // fallback for a page without the shared loader.
  // Fetch timeouts (audit 2026-12-02): every read and the one POST give up
  // after FETCH_TIMEOUT_MS and land in the failure path (a hidden strip, a
  // retried poll, or -- for the POST -- the landing watch, since a timed-out
  // dispatch may still have reached the server).
  const FETCH_TIMEOUT_MS = 15000;
  const timeoutSignal = (ms) => VivekUtil.timeoutSignal(ms || FETCH_TIMEOUT_MS);   // js/util.js
  const fetchT = (url, opts, ms) => fetch(url, VivekUtil.timedInit(opts, ms || FETCH_TIMEOUT_MS));
  const withTimeout = (p, ms) => VivekUtil.withTimeout(p, ms || FETCH_TIMEOUT_MS);
  const isTimeoutErr = (e) => !!e && (e.timeout === true || e.name === "TimeoutError" || e.name === "AbortError");

  const BOOK_URL = "data/vivek_bot_book.json";
  const readBook = (bust) => {
    const VB = window.VivekBook;
    if (VB) return withTimeout(VB.get(bust != null ? { bust } : undefined));
    return fetchT(BOOK_URL + (bust != null ? "?t=" + bust : ""), { cache: bust != null ? "no-store" : "no-cache" })
      .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); });
  };
  const readRules = () => {
    const VB = window.VivekBook;
    if (VB) return withTimeout(VB.rules());
    return fetchT("data/bot_rules.json", { cache: "no-cache" })
      .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); });
  };

  // ── the cohort ─────────────────────────────────────────────────────────────
  // The engine's mark is the whole definition. `status === "open"` is belt and
  // braces (the probe only stamps open rows; closed rows keep their old stamp
  // but live in book.closed, which this never reads), and a row that started moving again LOSES its stamp on the
  // next scan — so this list is exactly the probe's current cohort, never a
  // memory of it.
  const stalledRows = (book) =>
    ((book && book.open) || []).filter((p) => p && p.status === "open" && p.stale_pinged);

  // Day arithmetic in the BOOK's own calendar, not the browser's. The probe
  // computed "held" against the scan day, and `summary.updated_day` is that
  // day as of the last time the engine touched the book — so the numbers here
  // reproduce the probe's rather than drifting overnight with the viewer's
  // clock. Date-only ISO strings parse as UTC midnight by spec, so the
  // subtraction is timezone-proof. (On the journal page a row's days held,
  // days flagged and days to the time stop come from journal.js instead, on
  // the market's own date today: see journalStop and journalDay. This day is
  // then only the fallback and the sort key.)
  const daysBetween = (a, b) => {
    const ta = Date.parse(String(a || "")), tb = Date.parse(String(b || ""));
    if (!isFinite(ta) || !isFinite(tb)) return null;
    return Math.round((tb - ta) / 86400000);
  };

  // "25 Nov", the way the journal writes its days (journal.js prDate).
  const dayWord = (iso) => VivekUtil.dayMonth(iso) || "a day the book does not give";
  // The day it was bought as Melbourne had it, like the table above the strip: a
  // New York buy is the next morning there (HSTM read 26 Nov under a 27 Nov).
  const boughtDay = (pos) => {
    const at = Date.parse(pos.opened_at || "");
    return isFinite(at) ? new Intl.DateTimeFormat("en-CA", { timeZone: "Australia/Melbourne", year: "numeric", month: "2-digit", day: "2-digit" }).format(at) : pos.entry_date;
  };

  const bookDay = (book) => {
    const d = book && book.summary && book.summary.updated_day;
    if (d && isFinite(Date.parse(d))) return d;
    return new Date().toISOString().slice(0, 10);   // first-load fallback only
  };

  // ── the time-stop day ──────────────────────────────────────────────────────
  // journal.js owns it (timeStopOf, the browser's ONE definition of the day
  // the engine can act: day 29 on the market's own date, rolled past a
  // weekend or a listed exchange closure -- owner, 2026-12-22: the bot books
  // nothing on a shut market). The strip used to count plain calendar days to
  // day 29 from the book's UTC day, so it read "due" on a holiday the engine
  // sits out and disagreed with the open table above it. It hands in the
  // rules IT read, because it can render before journal.js has adopted its
  // own copy. Returns {left, held, due, shut}; null when no time stop applies
  // (a runner); undefined when journal.js is not on the page, and the row
  // then falls back to calendar days.
  const journalStop = (pos, rules, nowMs) => {
    const J = (typeof window !== "undefined" && window.VivekJournal) || null;
    if (!J || typeof J.timeStopOf !== "function") return undefined;
    const hold = rules && typeof rules.max_hold_days === "number" && isFinite(rules.max_hold_days)
      ? rules.max_hold_days : undefined;
    const shut = rules && rules.market_holidays;
    return J.timeStopOf(pos, nowMs, hold,
      shut && typeof shut === "object" && !Array.isArray(shut) ? shut : undefined);
  };

  // The market's own date now, as journal.js counts it (undefined when
  // journal.js is not on the page). A row with no time stop -- a runner --
  // has no journalStop answer to take its days from, so its "held" and
  // "flagged N days ago" are counted to THIS day: every row of the strip then
  // reads one clock, not the book's last-update day for runners only.
  const journalDay = (pos, nowMs) => {
    const J = (typeof window !== "undefined" && window.VivekJournal) || null;
    if (!J || typeof J.marketDay !== "function") return undefined;
    const d = J.marketDay(String((pos && pos.market) || "").toLowerCase(), nowMs);
    return typeof d === "string" && isFinite(Date.parse(d)) ? d : undefined;
  };

  // ── the Status column ──────────────────────────────────────────────────────
  // What closes the row, by the rules: before TP1 its stop or the 28d
  // time-stop; past TP1 (a runner, no time-stop) its trailing stop or its
  // targets. This function only says which — it does nothing about it, and it
  // never points at a hand close: the owner ended those on 2026-10-14, and
  // "a manual close is the only thing that frees this slot" was untrue (13
  // runners had closed on their trailing stop by 2026-12-22). (Headed "Your
  // call" until UI100 #55.)
  // `dueIn` is the journal's own count of days to the time-stop day
  // (journalStop above); without it the count is plain calendar days.
  const framing = (pos, held, maxHold, dueIn) => {
    if (pos.tp1_hit) {
      return {
        kind: "runner",
        label: "no time limit",
        detail: "It has reached its first target, so it has no time limit. Any targets left sell more of it, and its raised stop closes the rest.",
      };
    }
    // The engine closes on the first in-session day held is MORE than
    // maxHold (vivek_run: held > max_hold), so the first eligible day is
    // maxHold + 1 -- every time-stop close in the book landed on day 29. This
    // counted to day 28 and said "due" a day early (2026-11-02; the journal's
    // open-table countdown reads the same day).
    const left = dueIn != null ? dueIn
      : (maxHold != null && held != null) ? maxHold + 1 - held : null;
    const due = left != null && left <= 0;
    if (left == null) return { kind: "timed", label: "—", detail: "The day it was bought cannot be read, so the days it has left are not known." };
    return {
      kind: due ? "due" : "timed",
      label: due ? "out of time" : (left + " day" + (left === 1 ? "" : "s") + " left"),
      detail: due ? "It has not reached its first target and its " + (maxHold || 28) + " days are up, so the bot sells it at the next check while the market is open."
        : "It has not reached its first target, so the bot sells it on the first trading day after day " + (maxHold || 28) + ", which is in " + left + " day" + (left === 1 ? "" : "s") +
          ", unless its stop or first target comes first.",
    };
  };

  // ── the summary line ───────────────────────────────────────────────────────
  // Slots are the number that matters: the cap is global, so a full book
  // declines every new setup that passed every quality check. The stalled rows
  // are NOT the only slots that can come free: any open row's slot frees when
  // the rules close it (29 of the 81 rules closes from 2 Nov to 22 Dec 2026
  // were never stamped), so no line here says so. Risk is stated in both currencies the
  // book itself uses — combined R (comparable across the 2026-07-28 resize)
  // and the dollars risked at entry as a share of equity. Those dollars are
  // risk_usd: what the whole position stood to lose at its FIRST stop (a
  // resized row's is restated with its size). A raised stop or a booked TP
  // never shrinks it, so the line does not call it "at risk": on 22 Dec 2026
  // eight of the 25 rows had their stop at or above entry.
  //
  // DOLLARS ARE CONVERTED, NOT ADDED AT FACE VALUE (REFINE200 #190). An ASX
  // row's risk_usd is A$ (the notional is booked in each market's own
  // currency), so summing it with US$ rows overstated the total by the FX
  // rate. The rate comes through the site's ONE AUD/USD reader (fx.js
  // window.VivekFx, audit S5 ruling 2026-12-02): the published data/fx.json
  // inside the config sanity band, else this browser's last good rate, else
  // the config fallback -- the SAME rate and caption the journal's own US$
  // figures use, so the two can never disagree. `fx` is { rate, caption }
  // and the converted total carries the caption ON SCREEN (rate, its date,
  // "stale" past FX_AUDUSD_STALE_DAYS). Without fx.js (fx null) the two
  // currencies are reported side by side and no equity share is claimed.
  const isAsx = (p) => String((p && p.market) || "").toLowerCase() === "asx";
  const summarize = (rows, book, rules, fx) => {
    const fin = (v) => (typeof v === "number" && isFinite(v)) ? v : null;
    const totalR = rows.reduce((s, p) => s + (fin(p.unreal_r) || 0), 0);
    const riskAud = rows.filter(isAsx).reduce((s, p) => s + (fin(p.risk_usd) || 0), 0);
    const riskUs = rows.filter((p) => !isAsx(p)).reduce((s, p) => s + (fin(p.risk_usd) || 0), 0);
    const rate = fx && fin(fx.rate) > 0 ? fx.rate : null;
    const fxCaption = rate != null
      ? (typeof fx.caption === "string" && fx.caption ? fx.caption : `AUDUSD ${rate.toFixed(4)}`) : null;
    const hasAud = rows.some(isAsx);
    const riskUsd = !hasAud ? riskUs : rate != null ? riskUs + riskAud * rate : null;
    const equity = fin(rules && rules.account_equity);
    const maxOpen = fin(rules && rules.max_open_total) || fin(rules && rules.max_positions);
    const open = ((book && book.open) || []).filter((p) => p && p.status === "open").length;
    const free = maxOpen != null ? Math.max(0, maxOpen - open) : null;
    return {
      n: rows.length, totalR, riskUsd, riskUs, riskAud, rate, fxCaption,
      riskPct: equity && riskUsd != null ? 100 * riskUsd / equity : null,
      open, maxOpen, free, atCap: maxOpen != null && open >= maxOpen,
    };
  };

  // ── render helpers ─────────────────────────────────────────────────────────
  // Rounded BEFORE the sign is chosen (audit F3): -0.001 is "+0.00R", never "-0.00R".
  const fmtR = (v) => (typeof v === "number" && isFinite(v))
    ? ((x) => (x >= 0 ? "+" : "") + x.toFixed(2) + "R")(+v.toFixed(2) || 0) : "—";
  const money = (n) => "$" + Math.round(n).toLocaleString("en-US");
  const MKT = { asx: "ASX", nasdaq: "NASDAQ", crypto: "CRYPTO" };
  // What the company does, in one word (js/sector-label.js): "" for a coin, and with no label file.
  const sectorTag = (pos) => { const VS = (typeof window !== "undefined" && window.VivekSector) || null; return VS ? VS.pill(pos.market, pos.symbol) : ""; };

  // US$ when the ASX share could be converted; otherwise each currency on its
  // own, never one figure that silently mixes them.
  const riskClause = (s) => {
    if (s.riskUsd != null) {
      const conv = !!(s.riskAud && s.rate != null);
      const how = conv ? ` title="ASX trades converted to US dollars at ${esc(s.fxCaption)}"` : "";
      return `<b${how}>US${money(s.riskUsd)}</b> at risk at their first stops` +
        (s.riskPct != null ? " (" + s.riskPct.toFixed(1) + "% of the starting account)" : "") +
        (conv ? ` <small class="st-fx">· ASX ones at ${esc(s.fxCaption)}</small>` : "");
    }
    return `<b>US${money(s.riskUs)}</b> + <b>A${money(s.riskAud)}</b> at risk at their first stops`;
  };

  // "places", the deck strip's word too ("book slots" until 25 Dec 2026): the
  // cap is the whole book's, and the bot takes A and A+ (REFINE200 #190).
  const slotsClause = (s) => {
    if (s.maxOpen == null) return "";
    return (s.n === 1 ? "it takes" : "they take") + " <b>" + s.n + " of the " + s.maxOpen + "</b> places" + (s.atCap ? ", and the rest are <b>full</b>" : ", and " + s.free + " are free");
  };

  // The price this strip sends: the row's OWN last_mark, the number `unreal_r`
  // beside it was computed from. The server books the book's own at that moment
  // and checks this one against it. FAIL-CLOSED: no finite positive mark means
  // no honest price, which means no pick, not a guess.
  const closePrice = (pos) => {
    const v = pos && pos.last_mark;
    return (typeof v === "number" && isFinite(v) && v > 0) ? v : null;
  };
  // The currency is the row's own (audit H5, 2026-12-02): an ASX mark is A$,
  // everything else US$ -- the same split riskClause prints. Under $1 the
  // precision follows magnitude (4 significant figures, audit F2) so a
  // sub-cent crypto mark never reads as $0.0000.
  const fmtPx = (v, mkt) => (String(mkt || "").toLowerCase() === "asx" ? "A$" : "US$") +
    (v >= 1 ? v.toFixed(2) : v.toFixed(Math.min(12, Math.max(4, 3 - Math.floor(Math.log10(v))))));

  const tipFor = (sym, px, mkt) => "Pick " + sym + " to close at its last price, " +
    fmtPx(px, mkt) + ". Picking sends nothing: only the Close button in the bar does, " +
    "once, for everything picked.";

  const closeCell = (pos) => {
    const px = closePrice(pos);
    if (px == null) {
      return `<span class="st-x st-x-off" title="This row carries no usable last mark, so there is no honest price to book a close at. Close it via the close_position workflow (journal_type=bot) instead.">no price</span>`;
    }
    const sym = String(pos.symbol || "").toUpperCase();
    return `<button type="button" class="st-x" data-sym="${esc(sym)}"
      data-mkt="${esc(String(pos.market || "").toLowerCase())}"
      data-dir="${esc(pos.direction === "short" ? "short" : "long")}"
      data-px="${esc(String(px))}"
      title="${esc(tipFor(sym, px, pos.market))}">Close</button>`;
  };

  // `ts` is journalStop's answer for the row: the days held and the days to
  // the time stop then read exactly as the open table's cell does. "Flagged
  // N days ago" is counted to the SAME day (entry + held, the market's own
  // date), so one tooltip never mixes that clock with the book's last-update
  // day: overnight the two are a day apart. `day` is the market's own date
  // too on the journal page (journalDay), which is what a runner's row --
  // no `ts` -- counts to; off that page it is the book's day.
  const rowHTML = (pos, day, maxHold, ts) => {
    const held = ts ? ts.held : daysBetween(pos.entry_date, day);
    const sinceEntry = ts ? daysBetween(pos.entry_date, pos.stale_pinged) : null;
    const marked = sinceEntry != null && held != null ? held - sinceEntry : daysBetween(pos.stale_pinged, day);
    const f = framing(pos, held, maxHold, ts ? ts.left : null);
    const ur = (typeof pos.unreal_r === "number" && isFinite(pos.unreal_r)) ? pos.unreal_r : null;
    const sym = String(pos.symbol || "?").toUpperCase();
    // The ticker opens the chart, same convention as every other surface in the
    // app (app.js, alerts.js): chart.html?m=<market>&s=<SYM>&mode=vivek. The
    // strip is on the journal, so the chart's back arrow goes there.
    const href = `chart.html?m=${encodeURIComponent(String(pos.market || ""))}&s=${encodeURIComponent(sym)}&mode=vivek&src=journal`;
    return `<div class="st-row st-${f.kind}" data-row="${esc(String(pos.market || "").toLowerCase() + ":" + sym)}">
      <span class="st-sym"><a class="st-chart" href="${esc(href)}" title="Open the ${esc(sym)} chart"><b>${esc(sym)}</b></a>
        <em>${esc(MKT[pos.market] || String(pos.market || "").toUpperCase())}</em>${sectorTag(pos)}</span>
      <span class="st-days" title="Bought ${held == null ? "?" : held} day${held === 1 ? "" : "s"} ago, on ${esc(dayWord(boughtDay(pos)))}. Last noted as quiet ${marked == null ? "?" : marked} day${marked === 1 ? "" : "s"} ago.">
        ${held == null ? "—" : `<i class="st-held">held </i>${held} day${held === 1 ? "" : "s"}`}</span>
      <span class="st-r ${ur == null ? "" : ur >= 0 ? "st-up" : "st-down"}">${fmtR(ur)}</span>
      <span class="st-grade">${esc(pos.grade || "—")}</span>
      <span class="st-call" title="${esc(f.detail)}">${esc(f.label)}</span>
    </div>`;
  };

  // The Close control for one row, inside the folded Emergency close section.
  const pickHTML = (pos) => {
    const sym = String(pos.symbol || "?").toUpperCase();
    return `<span class="st-pick-row"><b>${esc(sym)}</b>` +
      `<em>${esc(MKT[pos.market] || String(pos.market || "").toUpperCase())}</em>` +
      `${closeCell(pos)}</span>`;
  };

  // ── the close control: pick rows → ONE confirm → ONE request ───────────────
  // Two deliberate acts before anything is sent, same safety property the old
  // two-click design had, but the second act is now shared by the whole batch:
  // picking arms a ROW (visibly, reversibly), and only the bar's confirm —
  // which states the count — sends. A single mis-click can pick, never close.
  const picked = new Map();            // "mkt:SYM" -> {sym, mkt, dir, px}
  let inFlight = null;                 // null | { pending:Set<"mkt:SYM">, total, t0 }

  // "mkt:SYM" names a trade everywhere here (the header says why); a row has it as
  // its data-row, a button in two halves.
  const keyOf = (btn) => btn.dataset.mkt + ":" + btn.dataset.sym;
  const buttonOf = (host, key) => [...host.querySelectorAll("button.st-x")].find((b) => keyOf(b) === key);

  const pickedR = (host) => {
    // Combined OPEN R of the picked rows, read from the rendered cells so the
    // bar can never disagree with the column beside it.
    let sum = 0, any = false;
    picked.forEach((_, key) => {
      const row = host.querySelector('.st-row[data-row="' + key + '"] .st-r');
      const v = row ? parseFloat(String(row.textContent).replace(/[+R]/g, "")) : NaN;
      if (isFinite(v)) { sum += v; any = true; }
    });
    return any ? sum : null;
  };

  const barHTML = (host) => {
    if (inFlight) {
      const secs = Math.round((Date.now() - inFlight.t0) / 1000);
      const mins = Math.floor(secs / 60);
      const landed = inFlight.total - inFlight.pending.size;
      if (inFlight.unsure) {
        return `<span class="st-bar-err">No answer in time, so the close may still have gone.</span>
          <span class="st-bar-msg">Watching for it: ${mins ? mins + "m " : ""}${secs % 60}s, ${landed} of ${inFlight.total} closed so far.
          Behind a scan this can take about 15 minutes.</span>`;
      }
      return `<span class="st-bar-msg">landing… ${mins ? mins + "m " : ""}${secs % 60}s.
        One run closes all ${inFlight.total}, and each row is ticked off once it is in the record
        (${landed} of ${inFlight.total} so far). Behind a scan this can take about 15 minutes.</span>`;
    }
    const n = picked.size;
    if (!n) return "";
    const r = pickedR(host);
    return `<span class="st-bar-msg"><b>${n}</b> picked${r == null ? "" : ", <b>" + fmtR(r) + "</b> together"}.
        Each closes at its last price.</span>
      <button type="button" class="st-go" data-go="1">Close ${n} now</button>
      <button type="button" class="st-clear" data-clear="1">clear</button>`;
  };

  const paintBar = (host) => {
    const bar = host.querySelector(".st-bar");
    if (!bar) return;
    const inner = barHTML(host);
    bar.innerHTML = inner;
    bar.hidden = !inner;
  };

  // Its close has been looked for in the book, and its button says what came of it:
  // that word stands, and the button stays off, whatever is done to another trade.
  // (Until 25 Dec 2026 a pick wrote "Close" over "check the book", and a later batch
  // that was refused made it a live button again.)
  const settled = (btn) => btn.classList.contains("st-sent") || btn.classList.contains("st-fail");

  const paintPicks = (host) => {
    host.querySelectorAll("button.st-x").forEach((b) => {
      if (settled(b) || b.classList.contains("st-wait")) return;
      const on = picked.has(keyOf(b));
      b.classList.toggle("st-pick", on);
      b.textContent = on ? "✓ picked" : "Close";
    });
    paintBar(host);
  };

  const clearPicks = (host) => { picked.clear(); paintPicks(host); };

  // ── landing watch: poll the PUBLISHED book, settle each row as it lands ────
  // A 202 is an accepted dispatch, not a landed close. One fetch per tick
  // covers every pending trade. The window is sized for the WORST honest
  // case, not the best: close_position holds the `scan` mutex and a scan run
  // takes up to ~13 minutes, so a close legitimately queues that long before
  // its own ~1-2 min of work — the old 3-minute window read that as failure
  // and flipped healthy closes to "check the book" (2026-08-13, the lesson of
  // the all-waiting screenshot).
  const POLL_MS = 10000, POLL_TRIES = 96;   // 16 min

  const settleRow = (host, key, landed) => {
    const btn = buttonOf(host, key);
    if (!btn) return;
    const sym = btn.dataset.sym;
    btn.disabled = true;
    btn.classList.remove("st-wait", "st-pick", "st-fail");
    btn.classList.add(landed ? "st-sent" : "st-fail");
    btn.textContent = landed ? "closed ✓" : "check the book";
    btn.title = landed
      ? sym + " is closed. It leaves this list in a few minutes."
      : sym + " is still open, so the close has probably not gone through. Reload the page to try again, " +
        "or ask Claude to look.";
    if (landed) {
      const row = host.querySelector('.st-row[data-row="' + key + '"]');
      if (row) { row.classList.add("st-gone"); setTimeout(() => { row.remove(); }, 900); }
    }
  };

  const releaseHolds = (host) => {
    host.querySelectorAll("button.st-x.st-wait").forEach((b) => {
      b.disabled = false;
      b.classList.remove("st-wait");
      b.textContent = "Close";
      b.title = tipFor(b.dataset.sym, parseFloat(b.dataset.px), b.dataset.mkt);
    });
  };

  const finishFlight = (host) => {
    const flight = inFlight;
    inFlight = null;
    // Anything still pending after the window is an honest unknown.
    flight.pending.forEach((key) => settleRow(host, key, false));
    releaseHolds(host);
    paintBar(host);
  };

  const watchLanding = (host) => {
    let tries = 0;
    const tick = () => {
      if (!inFlight) return;
      tries += 1;
      readBook(tries + "_" + inFlight.pending.size)
        .catch(() => null)
        .then((bk) => {
          if (!inFlight) return;
          if (bk) {
            const open = new Set(((bk.open || []))
              .filter((p) => p && p.status === "open")
              .map((p) => String(p.market || "").toLowerCase() + ":" + String(p.symbol || "").toUpperCase()));
            Array.from(inFlight.pending).forEach((key) => {
              if (!open.has(key)) { inFlight.pending.delete(key); settleRow(host, key, true); }
            });
          }
          if (inFlight.pending.size === 0) {
            const total = inFlight.total;
            inFlight = null;
            releaseHolds(host);
            const bar = host.querySelector(".st-bar");
            if (bar) bar.innerHTML = `<span class="st-bar-msg">all <b>${total}</b> closed ✓ Their places are free.</span>`;
            return;
          }
          paintBar(host);   // elapsed + landed count stay live
          if (tries >= POLL_TRIES) return finishFlight(host);
          setTimeout(tick, POLL_MS);
        })
        .catch(() => {
          if (!inFlight) return;
          if (tries >= POLL_TRIES) return finishFlight(host);
          setTimeout(tick, POLL_MS);
        });
    };
    setTimeout(tick, POLL_MS);
  };

  // One line at the head of the bar, over the picks, which stay as they are.
  const say = (host, html) => {
    paintBar(host);
    const bar = host.querySelector(".st-bar");
    if (bar) bar.insertAdjacentHTML("afterbegin", html);
  };

  const send = (host) => {
    if (inFlight || !picked.size) return;
    const box = host.querySelector("#st-close-pass"), pass = box ? box.value.trim() : "";
    if (!pass) {
      say(host, `<span class="st-bar-err">Type the password first. Nothing was sent.</span> `);
      if (box) box.focus();
      return;
    }
    box.value = "";
    const entries = Array.from(picked.values());
    inFlight = {
      pending: new Set(picked.keys()),
      total: entries.length,
      t0: Date.now(),
    };
    picked.clear();
    inFlight.pending.forEach((key) => {
      const btn = buttonOf(host, key);
      if (btn) {
        btn.disabled = true;
        btn.classList.remove("st-pick");
        btn.textContent = "queued…";
        btn.title = "In the batch — waiting for it to leave the published book.";
      }
    });
    // Every unpicked live button is held for the duration of the ONE flight —
    // a second batch racing the first is exactly the two-runs collision the
    // batch exists to remove.
    host.querySelectorAll("button.st-x").forEach((b) => {
      if (b.disabled || b.classList.contains("st-sent")) return;
      b.disabled = true; b.classList.add("st-wait");
      b.textContent = "waiting…";
      b.title = "A batch is in flight. It unlocks when that run lands in the published book.";
    });
    paintBar(host);
    // journal_type is hard-coded "bot" and must stay that way: this strip
    // writes the ONE track record or nothing.
    fetch("/api/close", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...VivekUtil.loginHeader },
      body: JSON.stringify({
        journal_type: "bot", password: pass,
        closes: entries.map((e) => ({ symbol: e.sym, market: e.mkt, direction: e.dir, price: e.px })),
      }),
      signal: timeoutSignal(),
      redirect: "manual",   // this and the header: so a login's answer is not a dead line (util.js)
    })
      .then((r) => {
        // GitHub gave our server no answer in time: like a POST that gets none (below).
        if (r.status === 504) throw Object.assign(new Error("504"), { timeout: true });
        return r.json().catch(() => ({})).then((b) => ({ ok: r.ok, b, login: !r.ok && VivekUtil.loginAnswered("/api/close", r, b) }));
      })
      .then(({ ok, b, login }) => {
        if (ok) { watchLanding(host); return; }
        if (b && b.wrong_password) box.focus();
        // Not accepted. A 4xx/502 means nothing was dispatched; the login page
        // (util.js) means nothing got that far. (A 504 is not here: see above.)
        // Restore the picks either way so one fix (say, a rate-limit minute)
        // doesn't cost the whole selection.
        const flight = inFlight; inFlight = null;
        entries.forEach((e) => picked.set(e.mkt + ":" + e.sym, e));
        host.querySelectorAll("button.st-x").forEach((btn) => {
          if (settled(btn)) return;
          btn.disabled = false; btn.classList.remove("st-wait");
        });
        paintPicks(host);
        const bar = host.querySelector(".st-bar");
        if (bar) bar.insertAdjacentHTML("afterbegin", login
          ? `<span class="st-bar-err">Nothing was closed: this needs you to log in first. Log in, come back here and pick the rows again.</span> ${VivekUtil.loginLink("/api/close")} `
          : `<span class="st-bar-err">${esc((b && b.message) || "The batch was rejected — try again.")}</span> `);
        void flight;
      })
      .catch((err) => {
        // No answer in time: the dispatch MAY have landed, so watch the book
        // exactly as for an accepted batch rather than re-arming a second send.
        if (isTimeoutErr(err)) {
          inFlight.unsure = true;          // the bar says so until it is settled
          paintBar(host);
          watchLanding(host);
          return;
        }
        const flight = inFlight; inFlight = null;
        entries.forEach((e) => picked.set(e.mkt + ":" + e.sym, e));
        host.querySelectorAll("button.st-x").forEach((btn) => {
          if (settled(btn)) return;
          btn.disabled = false; btn.classList.remove("st-wait");
        });
        paintPicks(host);
        const bar = host.querySelector(".st-bar");
        if (bar) bar.insertAdjacentHTML("afterbegin",
          `<span class="st-bar-err">Could not reach /api/close. Check the connection and try again.</span> `);
        void flight;
      });
  };

  function render(host, book, rules, fx) {
    const rows = stalledRows(book);
    if (!rows.length) { host.hidden = true; host.innerHTML = ""; return; }
    const day = bookDay(book);
    const maxHold = rules && typeof rules.max_hold_days === "number" ? rules.max_hold_days : 28;
    const s = summarize(rows, book, rules, fx);
    // Longest-held first: the row that has been asking for a decision longest
    // is the one the summary is really about.
    const ordered = rows.slice().sort((a, b) =>
      (daysBetween(b.entry_date, day) || 0) - (daysBetween(a.entry_date, day) || 0));
    const now = Date.now();
    host.hidden = false;
    // Folded to one line (UI100 #54): the summary is the count and the combined
    // R, and everything else — the totals, the rows, the Emergency close fold —
    // opens on a tap. Shut on every load; nothing is remembered.
    host.innerHTML = `
      <details class="st-fold">
        <summary class="st-head"><span class="st-tag" title="Open for two weeks or more, and up or down by less than half an R on what is still held. This is normal and needs nothing from anyone: the bot closes these trades by its own rules, at the stop or when the time limit runs out (${maxHold} days).">💤 <b>${s.n}</b> quiet trade${s.n === 1 ? "" : "s"}:</span>
          <span class="st-head-r">open two weeks or more, and only a little up or down. Nothing to do.</span></summary>
        <p class="st-sum">Open for two weeks or more, and up or down by less than half an R on what is still held: <b class="${s.totalR >= 0 ? "st-up" : "st-down"}">${fmtR(s.totalR)}</b> together. The bot closes them by its own rules.
          ${riskClause(s)}${slotsClause(s) ? " · " + slotsClause(s) : ""}.</p>
        <div class="st-rows">
          <div class="st-row st-cols"><span>Trade</span><span>Held</span><span>R</span><span>Grade</span><span>Time limit</span></div>
          ${ordered.map((p) => rowHTML(p, journalDay(p, now) || day, maxHold, journalStop(p, rules, now))).join("")}
        </div>
        <details class="st-emerg">
          <summary>Emergency close</summary>
          <p class="st-emerg-note">For the owner, and only if the bot itself has gone wrong. It closes these by its own rules, and a trade closed by hand spoils the test of them. Press Close beside each trade you want gone: that only picks it. Then type the password under the list and press the red button that appears there. Each closes at its last price.</p>
          <div class="st-picks">${ordered.map(pickHTML).join("")}</div>
          <label class="close-pass">Password <input type="password" id="st-close-pass" autocomplete="off"></label>
          <div class="st-bar" hidden></div>
        </details>
      </details>
      <!-- The explainer moved into the strip's own tooltip (UI pass
           2026-08-18): three permanent lines of teaching copy at full contrast,
           read once and scrolled past every day since, sitting in the block
           that most needs to read as an ACTION list. Words unchanged - hover
           or long-press the STALLED tag. -->`;
  }

  // The strip again off a newer book. As they were: the folds, the keyboard on one
  // of their headings, and the word on a row whose close did not land.
  function repaint(host, book, rules, fx) {
    const folds = () => [...host.querySelectorAll("details")], heads = () => [...host.querySelectorAll("summary")];
    const open = folds().map((d) => d.open), at = heads().indexOf(document.activeElement);
    const failed = [...host.querySelectorAll("button.st-fail")].map(keyOf);
    render(host, book, rules, fx);
    folds().forEach((d, i) => { d.open = !!open[i]; });
    failed.forEach((key) => settleRow(host, key, false));
    if (at >= 0 && heads()[at]) heads()[at].focus({ preventScroll: true });
  }

  // Is anybody busy in it? Then it is left alone: a trade picked, a batch on its
  // way, a word in the password box, or the keyboard on anything but a fold's
  // heading. The KEYBOARD: a mouse leaves the focus on a button it has un-picked,
  // or on a ticker opened in a new tab, and the strip stood still for hours.
  function inUse(host) {
    const box = host.querySelector("#st-close-pass"), el = document.activeElement;
    return !!inFlight || picked.size > 0 || !!(box && box.value) ||
      (host.contains(el) && el.tagName !== "SUMMARY" && el.matches(":focus-visible"));
  }

  // ── mount ──────────────────────────────────────────────────────────────────
  // #88 discipline: the catch is scoped to the fetch and parse only — hiding
  // the strip is the right answer to "the file is not there", and the wrong
  // answer to a renderer fault, which must reach window.onerror instead.
  const report = (err) => { setTimeout(() => { throw err; }, 0); };

  const host = document.getElementById("stalled-strip");
  if (host) {
    // Delegated, bound ONCE at mount rather than per render: render() replaces
    // innerHTML wholesale, so per-button listeners would be re-attached (and
    // leaked) on every repaint. Anything that is not a live control falls
    // straight through — clicking the ticker link must never be intercepted.
    host.addEventListener("click", (ev) => {
      const go = ev.target.closest && ev.target.closest("button.st-go");
      if (go && host.contains(go)) { send(host); return; }
      const clr = ev.target.closest && ev.target.closest("button.st-clear");
      if (clr && host.contains(clr)) { clearPicks(host); return; }
      const btn = ev.target.closest && ev.target.closest("button.st-x");
      if (!btn || btn.disabled || !host.contains(btn)) return;
      if (inFlight) return;            // belt and braces: they are already disabled
      const k = keyOf(btn);
      if (picked.has(k)) picked.delete(k);
      else picked.set(k, {
        sym: btn.dataset.sym,
        mkt: btn.dataset.mkt,
        dir: btn.dataset.dir,
        px: parseFloat(btn.dataset.px),
      });
      paintPicks(host);
    });
    // Escape empties the basket (never mid-flight — that train has left).
    // Deliberately NOT on outside-click: a multi-row selection is minutes of
    // reading; losing it to a stray click elsewhere on the page would be the
    // new way to hate this strip.
    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape" && !inFlight && picked.size) clearPicks(host);
    });
    // An answer that is not a book is a failed read, as journal.js has it
    // (loadBot), not a book with no quiet trades in it.
    const isBook = (b) => { if (!b || !Array.isArray(b.open)) throw new Error("not a book"); return b; };
    const read = () => Promise.all([
      readBook().then(isBook),
      // Rules are a degrade, not a dependency: without them the strip still
      // lists the cohort, it just cannot name the cap or the equity share.
      readRules().catch(() => null),
      // So is the FX rate, read through fx.js (the ONE AUD/USD reader: sanity
      // band, last-good, fallback, stale caption). load() never rejects and
      // never blocks; without fx.js the risk is shown per currency.
      (window.VivekFx
        ? window.VivekFx.load().then((f) => ({ rate: f.rate, caption: window.VivekFx.fxCaption(f) }))
        : Promise.resolve(null)).catch(() => null),
    ]);
    const paint = (how, got) => {
      try { how(host, got[0], got[1], got[2]); } catch (err) { host.hidden = true; report(err); }
    };
    read()
      .catch(() => { host.hidden = true; return null; })
      .then((got) => { if (got) paint(render, got); });
    // journal.js calls this after its own refresh, whose book is then the page's
    // shared one. A read that fails keeps what is on screen. A strip that is not on
    // screen waits for the next page load, as it always has. A trade that has closed
    // meanwhile (the bot's doing, or "Close all") is nobody's pick any more: the
    // strip used to go on offering it.
    window.VivekStalled = { refresh: async () => {
      if (host.hidden || inFlight) return;
      const got = await read().catch(() => null);
      if (!got || host.hidden || inFlight) return;
      const open = new Set(got[0].open.filter((p) => p && p.status === "open")
        .map((p) => String(p.market || "").toLowerCase() + ":" + String(p.symbol || "").toUpperCase()));
      const had = picked.size;
      Array.from(picked.keys()).forEach((k) => { if (!open.has(k)) picked.delete(k); });
      if (!inUse(host)) paint(repaint, got); else if (picked.size !== had) paintPicks(host);
    } };
  }
})();