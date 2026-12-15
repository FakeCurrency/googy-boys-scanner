/* Markets & Sectors — single page, ASX (left) + US (right) side by side.
   Renders public/data/sectors.json with sector explanations, biggest movers,
   a live "next market-moving event" countdown and a data-derived
   hawkish/dovish read on the latest high-impact print. (Explain-like-I'm-5,
   biggest volume, the index cards and the US top-stories widget were removed
   2026-09-27, owner: "I don't need it".) */
(() => {
  "use strict";

  // What each sector is, in plain words, with a few example tickers.
  const SECTOR_INFO = {
    // ASX
    XMJ: ["Miners & resources", "BHP, RIO, FMG"],
    XEJ: ["Oil, gas & uranium", "WDS, STO, PDN"],
    XFJ: ["Banks & insurers", "CBA, NAB, MQG"],
    XHJ: ["Healthcare & biotech", "CSL, COH, RMD"],
    XDJ: ["Discretionary retail", "WES, JBH, ALL"],
    XSJ: ["Food & staples", "WOW, COL, TWE"],
    XIJ: ["Technology", "WTC, XRO, TNE"],
    XUJ: ["Power & gas utilities", "ORG, AGL, APA"],
    XNJ: ["Industrials & transport", "TCL, BXB, QAN"],
    XTJ: ["Telcos & media", "TLS, TPG, CAR"],
    XPJ: ["A-REITs (property trusts)", "GMG, SCG, SGP"],
    XGD: ["Gold miners", "NST, EVN, NEM"],
    // US
    XLK: ["Tech & semiconductors", "AAPL, MSFT, NVDA"],
    XLF: ["Banks & financials", "JPM, BAC, BRK.B"],
    XLE: ["Oil & gas", "XOM, CVX, COP"],
    XLV: ["Healthcare & pharma", "LLY, UNH, JNJ"],
    XLI: ["Industrials & defense", "GE, CAT, BA"],
    XLY: ["Discretionary", "AMZN, TSLA, HD"],
    XLP: ["Consumer staples", "PG, KO, COST"],
    XLU: ["Utilities", "NEE, SO, DUK"],
    XLB: ["Materials & chemicals", "LIN, SHW, FCX"],
    XLRE: ["Real estate (REITs)", "PLD, AMT, EQIX"],
    XLC: ["Comms & media", "META, GOOGL, NFLX"],
  };

  // TOP100 #75. This covered [&<>] only, while `macroCardHTML` interpolates
  // straight into a double-quoted attribute (`data-countdown="${esc(ev.when)}"`)
  // — a `"` in that value closed the attribute and everything after it was
  // parsed as markup. Now the same five characters every other page escapes.
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  // sectors.py writes every calendar time and the "Read updated" stamp in
  // Sydney's zone. The abbreviation is read off that zone AT THE INSTANT --
  // AEDT in summer, AEST in winter -- never typed (it was a literal "AEST" all
  // year until 2026-10-05). Only en-AU names these zones; en-US prints GMT+11.
  const SYD = "Australia/Sydney";
  const sydAbbr = (when) => {
    try {
      const part = new Intl.DateTimeFormat("en-AU", { timeZone: SYD, timeZoneName: "short" })
        .formatToParts(new Date(when)).find((p) => p.type === "timeZoneName");
      return part ? part.value : "";
    } catch (_) { return ""; }
  };
  const fmtPct = (v) => (typeof v !== "number" || !isFinite(v)) ? "" : (v >= 0 ? "+" : "") + v.toFixed(2) + "%";
  const cls = (v) => (typeof v !== "number" || !isFinite(v)) ? "" : (v >= 0 ? "sec-up" : "sec-down");

  // CANONICAL NULL-LAST SORT (owner spec, audit 2026-12-02): a missing value
  // (null, undefined, NaN, "") sorts LAST in both directions; the direction
  // is an argument, never sort-then-reverse.
  const { cmpNullLast } = VivekUtil;   // the one null-last comparator (js/util.js)

  // S8 (audit 2026-12-02): a hung connection becomes a rejection after this
  // long, so the page reaches its "reload to retry" line instead of sitting
  // on "Loading…" until the OS gives up. This page has no PM.fetchTimeout.
  const FETCH_TIMEOUT_MS = 15000;
  const fetchT = (url, opts) => fetch(url, VivekUtil.timedInit(opts, FETCH_TIMEOUT_MS));   // js/util.js
  const fmtMoney = (v) => {
    if (v == null) return "—";
    if (v >= 1e9) return "$" + (v / 1e9).toFixed(2) + "b";
    if (v >= 1e6) return "$" + (v / 1e6).toFixed(1) + "m";
    if (v >= 1e3) return "$" + (v / 1e3).toFixed(0) + "k";
    return "$" + Math.round(v);
  };

  // ---- macro: next market-moving event + latest result --------------------
  function nextEvent(m) {
    const up = (m.upcoming || []).filter((e) => e.when);
    const highs = up.filter((e) => e.impact === "High");
    return (highs[0] || up[0] || null);
  }

  // L5 (audit 2026-12-02): the macro card is handed only the events still to
  // come -- or one that began within HAPPENING_GRACE_MS, the "happening now /
  // awaiting result" window. It used to get the whole list, so an event
  // already past when the file was written read "Happening now" from the
  // first paint and the card never moved on; tickCountdowns re-picks it once
  // the shown event leaves that window.
  const HAPPENING_GRACE_MS = 30 * 60 * 1000;
  function stillToCome(m, now) {
    const t0 = (now == null ? Date.now() : now) - HAPPENING_GRACE_MS;
    const up = ((m && m.upcoming) || []).filter((e) => e && e.when && Date.parse(e.when) > t0);
    return Object.assign({}, m || {}, { upcoming: up });
  }

  function macroCardHTML(m) {
    const ev = nextEvent(m);
    const latest = m.latest_event;
    let html = "";
    if (ev) {
      const exp = ev.forecast ? `Market expects <b>${esc(ev.forecast)}</b>${ev.previous ? ` · prev ${esc(ev.previous)}` : ""}`
        : (ev.previous ? `Previous ${esc(ev.previous)}` : "High-impact event");
      html += `<div class="macro-card next">
        <div class="macro-label">⏳ Next market-moving event</div>
        <div class="macro-title">${esc(ev.title)}</div>
        <div class="macro-when">${esc(ev.date)}${ev.time ? ` · ${esc(`${ev.time} ${sydAbbr(ev.when)}`.trim())}` : ""}</div>
        <div class="macro-countdown" data-countdown="${esc(ev.when)}">—</div>
        <div class="macro-exp">${exp}</div>
      </div>`;
    }
    if (latest && latest.tone) {
      const toneTxt = latest.tone === "hawkish" ? "🦅 Hawkish-leaning"
        : latest.tone === "dovish" ? "🕊️ Dovish-leaning" : "➖ In line";
      html += `<div class="macro-card result tone-${esc(latest.tone)}">
        <div class="macro-label">Latest result · ${esc(latest.when_lbl || "")}</div>
        <div class="macro-title">${esc(latest.title)}</div>
        <div class="macro-result-row">
          <span class="macro-actual">Actual <b>${esc(latest.actual)}</b></span>
          <span class="macro-vs">vs f/c ${esc(latest.forecast || "—")}</span>
          ${latest.previous ? `<span class="macro-vs">prev ${esc(latest.previous)}</span>` : ""}
        </div>
        <div class="macro-tone tone-${esc(latest.tone)}">${toneTxt} — came in ${esc(latest.surprise || "")}.</div>
        <div class="macro-note">Auto-read from the print (actual vs forecast) — not market sentiment.</div>
      </div>`;
    }
    return html;
  }

  // ---- sectors (with plain-English meaning + example tickers) --------------
  function sectorsHTML(list) {
    // best day first; a sector with no change figure sorts last
    const sorted = (list || []).filter(Boolean).slice()
      .sort((a, b) => cmpNullLast(a.chg_pct, b.chg_pct, -1));
    const fin = (v) => typeof v === "number" && isFinite(v);
    const maxAbs = Math.max(0.5, ...sorted.filter((s) => fin(s.chg_pct)).map((s) => Math.abs(s.chg_pct)));
    return `<div class="sec-srows">` + sorted.map((s) => {
      // B26 (audit 2026-12-02): a sector missing from SECTOR_INFO has no
      // description line. It used to print its name (already on the line
      // above) escaped TWICE ("Oil &amp;amp; Gas").
      const info = Object.prototype.hasOwnProperty.call(SECTOR_INFO, s.symbol) ? SECTOR_INFO[s.symbol] : null;
      const desc = info ? `${info[0]} — e.g. ${info[1]}` : "";
      const w = fin(s.chg_pct) ? Math.abs(s.chg_pct) / maxAbs * 100 : 0;
      const color = fin(s.chg_pct) && s.chg_pct < 0 ? "var(--red)" : "var(--green)";
      return `<div class="sec-srow">
        <div class="sec-sleft">
          <div class="sec-sname"><b>${esc(s.symbol)}</b> ${esc(s.name)}</div>
          ${desc ? `<div class="sec-sdesc">${esc(desc)}</div>` : ""}
        </div>
        <div class="sec-sright">
          <div class="sec-spct ${cls(s.chg_pct)}">${fmtPct(s.chg_pct)}</div>
          <div class="sec-sbar"><i style="width:${w}%;background:${color}"></i></div>
        </div>
      </div>`;
    }).join("") + `</div>`;
  }

  // ---- winners / losers ---------------------------------------------------
  // Each side is split into MEGA companies (big-money rotation) and SMALL caps
  // (discovery), grouped under their own sub-header.
  function moversHTML(tm) {
    if (!tm) return "";
    const item = (m) => `
      <li class="mv-item">
        <span class="mv-sym">${esc(m.symbol)}</span>
        <span class="mv-name">${esc(m.name)}${m.sector ? ` · ${esc(m.sector)}` : ""}</span>
        <span class="mv-cap">${m.mcap ? fmtMoney(m.mcap) : ""}</span>
        <span class="mv-pct ${cls(m.pct)}">${fmtPct(m.pct)}</span>
      </li>`;
    const tierBlock = (arr, tier, label) => {
      const picks = (arr || []).filter((m) => (m.tier || "small") === tier);
      if (!picks.length) return "";
      return `<div class="mv-tier-label">${label}</div>
        <ul class="mv-list">${picks.map(item).join("")}</ul>`;
    };
    const col = (arr, dir, head) => {
      const mega  = tierBlock(arr, "mega",  "Mega caps");
      const small = tierBlock(arr, "small", "Small caps");
      const body = (mega + small) || '<ul class="mv-list"><li class="mv-empty">—</li></ul>';
      return `<div class="mv-col"><div class="mv-head ${dir}">${head}</div>${body}</div>`;
    };
    return `<div class="mv-wrap">
      ${col(tm.winners, "up", "▲ Biggest winners")}
      ${col(tm.losers, "down", "▼ Biggest losers")}
    </div>`;
  }

  function upcomingHTML(upc) {
    // No list at all = the read failed or the file carries none: say nothing
    // was read, not that the days ahead are quiet.
    if (!Array.isArray(upc)) return '<li class="upc-empty">\u2014</li>';
    if (!upc.length) {
      return '<li class="upc-empty">No high-impact events flagged in the next few days — ' +
             'the live economic calendar below has the full schedule.</li>';
    }
    return upc.map((e) => {
      const fp = e.forecast ? `f/c ${esc(e.forecast)}${e.previous ? ` · prev ${esc(e.previous)}` : ""}`
        : (e.previous ? `prev ${esc(e.previous)}` : "");
      return `<li class="upc-item">
        <span class="upc-when">${esc(e.date)}${e.time ? ` · ${esc(e.time)}` : ""}</span>
        <span class="upc-title">${esc(e.title)}</span>
        <span class="upc-impact ${esc((e.impact || "").toLowerCase())}">${esc(e.impact)}</span>
        ${fp ? `<span class="upc-fp">${fp}</span>` : ""}
      </li>`;
    }).join("");
  }

  // REFINE200 #142: every scan rewrites sectors.json, so a stamp inside a
  // market's session means its numbers are that session SO FAR, not "the last
  // session" (the box read "What happened (last ASX session)" over 12:26 pm
  // intraday moves). Read in the market's own clock, weekdays, open until the
  // delayed feed shows the close (ASX 16:40 Sydney, the closing-scan gate;
  // US 16:30 New York, the bar-final time).
  const SESSION = {
    asx: { tz: SYD, open: 10 * 60, close: 16 * 60 + 40 },
    us:  { tz: "America/New_York", open: 9 * 60 + 30, close: 16 * 60 + 30 },
  };
  function sessionLive(iso, key) {
    const ses = SESSION[key];
    const t = new Date(iso || "");
    if (!ses || isNaN(t)) return false;
    const parts = new Intl.DateTimeFormat("en-US", { timeZone: ses.tz, weekday: "short",
      hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(t);
    const get = (type) => (parts.find((p) => p.type === type) || {}).value;
    if (get("weekday") === "Sat" || get("weekday") === "Sun") return false;
    const mins = (+get("hour") % 24) * 60 + +get("minute");
    return mins >= ses.open && mins < ses.close;
  }

  function columnHTML(key, m, generatedAt) {
    const isAsx = key === "asx";
    const live = sessionLive(generatedAt, key);
    const summaryTitle = live
      ? `Today so far (${isAsx ? "ASX" : "US"} session in progress)`
      : isAsx ? "What happened (last ASX session)" : "What happened overnight (US session)";
    const rotation = (esc(m.rotation) || "—") + (m.rotation_detail ? ` <span class="rot-detail">${esc(m.rotation_detail)}</span>` : "");
    return `
      <div class="col-head"><span class="col-flag">${isAsx ? "🇦🇺" : "🇺🇸"}</span><h3>${esc(m.label || (isAsx ? "ASX" : "US"))}</h3></div>

      <div class="macro-host" id="macro-${key}">${macroCardHTML(stillToCome(m))}</div>

      <div class="sec-box overnight">
        <div class="sec-box-title">${summaryTitle}</div>
        <p class="sec-box-text">${esc(m.summary) || "—"}</p>
      </div>

      <div class="sec-box rotation">
        <div class="sec-box-title">Money rotation — which stocks moved</div>
        <p class="sec-box-text">${rotation}</p>
      </div>

      <div class="sec-sub-title">Biggest winners &amp; losers</div>
      ${moversHTML(m.top_movers)}

      <div class="sec-sub-title">Sectors — what each one is</div>
      ${sectorsHTML(m.sectors)}

      <div class="sec-sub-title">📅 Major upcoming events</div>
      <div class="sec-upcoming"><ul class="upc-list">${upcomingHTML(m.upcoming)}</ul></div>

      <div class="sec-sub-title">Economic calendar</div>
      <div class="tv-host" id="tv-calendar-${key}"></div>`;
  }

  function mountWidget(hostId, src, config) {
    const host = document.getElementById(hostId);
    if (!host) return;
    host.innerHTML = '<div class="tradingview-widget-container" style="height:100%;width:100%">'
      + '<div class="tradingview-widget-container__widget" style="height:100%;width:100%"></div></div>';
    const s = document.createElement("script");
    s.type = "text/javascript"; s.async = true; s.src = src;
    s.textContent = JSON.stringify(config);
    // The embed is a third party's script. If it cannot be fetched (blocked,
    // offline) or never draws its frame, say so: the box used to sit empty,
    // 420px of dark panel under the heading "Economic calendar".
    const failed = () => {
      if (!host.isConnected || host.querySelector("iframe")) return;
      host.className = "tv-host tv-failed";
      host.innerHTML = '<p class="tv-fail-note">The live calendar didn\u2019t load (TradingView ' +
        "couldn\u2019t be reached from this device). The events listed above are from the last scan.</p>";
    };
    s.onerror = failed;
    setTimeout(failed, WIDGET_TIMEOUT_MS);
    host.className = "tv-host";
    host.firstChild.appendChild(s);
  }
  const WIDGET_TIMEOUT_MS = 12000;

  function mountWidgets(key) {
    const theme = "dark"; // site is dark-only (terminal theme)
    const country = key === "asx" ? "au" : "us";
    // isTransparent must stay FALSE: TradingView's iframe ignores the
    // transparency request intermittently and falls back to a white body,
    // which then gets dark-theme (pale) text painted over it — unreadable.
    // Letting the widget own its background guarantees dark-on-dark.
    mountWidget(`tv-calendar-${key}`, "https://s3.tradingview.com/external-embedding/embed-widget-events.js", {
      colorTheme: theme, isTransparent: false, locale: "en",
      countryFilter: country, importanceFilter: "0,1", width: "100%", height: "100%",
    });
  }

  // ---- live countdown ticker ---------------------------------------------
  // L5 (audit 2026-12-02): one self-scheduling timer instead of a 1 Hz
  // interval for the page's whole life. It ticks every second only while a
  // countdown shows seconds (under a day away), every 30 s otherwise, and
  // stops when there is nothing to count. An event past its "happening now"
  // window re-picks the card's next event (only the macro card is redrawn:
  // the calendar widgets are left alone).
  let lastData = null;
  function countdownText(t, now) {
    let s = Math.floor((t - now) / 1000);
    if (s <= 0) return { text: "Happening now / awaiting result", live: true, secs: false };
    const d = Math.floor(s / 86400); s -= d * 86400;
    const h = Math.floor(s / 3600); s -= h * 3600;
    const m = Math.floor(s / 60); s -= m * 60;
    const parts = [];
    if (d) parts.push(d + "d");
    if (h || d) parts.push(h + "h");
    parts.push(m + "m");
    if (!d) parts.push(s + "s");
    return { text: "in " + parts.join(" "), live: false, secs: !d };
  }
  function tickCountdowns() {
    clearTimeout(window._cdTimer);
    const now = Date.now();
    let expired = false;
    document.querySelectorAll("[data-countdown]").forEach((el) => {
      const t = Date.parse(el.getAttribute("data-countdown"));
      if (!isNaN(t) && t <= now - HAPPENING_GRACE_MS) expired = true;
    });
    if (expired && lastData) {
      ["asx", "us"].forEach((key) => {
        const host = document.getElementById(`macro-${key}`);
        const m = (lastData.markets && lastData.markets[key]) || {};
        if (host) host.innerHTML = macroCardHTML(stillToCome(m, now));
      });
    }
    let delay = 0;
    document.querySelectorAll("[data-countdown]").forEach((el) => {
      const t = Date.parse(el.getAttribute("data-countdown"));
      if (isNaN(t)) { el.textContent = ""; return; }
      const c = countdownText(t, now);
      el.textContent = c.text;
      if (c.live) el.classList.add("live");
      const want = c.secs ? 1000 : 30000;
      delay = delay ? Math.min(delay, want) : want;
    });
    if (delay) window._cdTimer = setTimeout(tickCountdowns, delay);
  }

  function render(data) {
    lastData = data;
    ["asx", "us"].forEach((key) => {
      const m = (data.markets && data.markets[key]) || {};
      document.getElementById(`col-${key}`).innerHTML = columnHTML(key, m, data.generated_at);
    });
    ["asx", "us"].forEach(mountWidgets);
    tickCountdowns();
  }

  // The digits AND the label in Sydney's zone. The digits used to be the
  // browser's own zone beside a fixed "AEST", so away from Sydney/Melbourne
  // the two did not even describe the same clock.
  const SECTORS_STALE_DAYS = 2;
  function updatedLine(iso) {
    const dt = new Date(iso || "");
    // No readable stamp: say so (this line used to print "Invalid Date,
    // Invalid Date").
    if (isNaN(dt)) return "Read time unknown \u00b7 calendar & countdown are live";
    const day = dt.toLocaleDateString(undefined, { timeZone: SYD, weekday: "short", day: "numeric", month: "short" });
    const time = dt.toLocaleTimeString(undefined, { timeZone: SYD, hour: "numeric", minute: "2-digit" });
    // Every scan rewrites this file, so a read two days old is a stalled
    // one: name its age instead of leaving the date to be noticed.
    const ageD = Math.floor((Date.now() - dt.getTime()) / 86400000);
    const old = ageD >= SECTORS_STALE_DAYS ? `\u26a0 ${ageD} days old \u00b7 ` : "";
    return `${old}Read updated ${day}, ${time} ${sydAbbr(dt)} · calendar & countdown are live`;
  }

  // B25 (audit 2026-12-02): the catch covers the FETCH AND THE PARSE only.
  // A render fault used to land in it too and was reported as a connection
  // problem over two blank columns; it now says what it is and is re-raised
  // to window.onerror.
  function renderFault(err) {
    try {
      document.getElementById("sec-sub").textContent =
        "Couldn't draw the sector page (a page fault, not your connection) — reload to retry.";
    } catch (_) { /* nothing more to say */ }
    setTimeout(() => { throw err; }, 0);
  }
  function load() {
    fetchT("data/sectors.json", { cache: "no-cache" })
      .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then((d) => {
        try {
          document.getElementById("sec-sub").textContent = updatedLine(d.generated_at);
        } catch (_) {}
        try { render(d); } catch (err) { renderFault(err); }
      }, () => {
        // A network failure, a timeout, a non-OK status (the 404/5xx throw
        // above) or a bad JSON body. The copy says "connection problem" for all
        // of them rather than "no sector data yet", which told people to wait
        // for a scan that had already happened (2026-07-29). A reload retries;
        // the calendar is a separate fetch and still loads.
        const sub = document.getElementById("sec-sub");
        sub.innerHTML = esc("Couldn't reach sector data (connection problem); the calendar still loads below. ") +
          '<button type="button" class="market-btn pm-retry" id="sec-retry">Tap to retry</button>';
        const b = document.getElementById("sec-retry");
        if (b) b.addEventListener("click", () => { b.disabled = true; load(); });
        try { render({ markets: { asx: {}, us: {} } }); } catch (err) { renderFault(err); }
      });
  }
  load();
})();
