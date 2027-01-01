/* js/nav.js?v=43 */
/* Shared site navigation — one nav, every page.
 *
 * The app grew to 13 pages but navigation stayed hub-and-spoke (everything via
 * the dashboard) with a different link set on every page. This renders ONE
 * consistent nav into the `#site-nav` mount on each page:
 *
 *   • Desktop: pill row — VIVEK 5.0 · PHASEMAP · SPECS · MOMENTUM ·
 *     BEST BUYS · ALERTS · JOURNAL · MORE ▾ (the MORE menu holds NEWS /
 *     SYSTEM / HOW IT WORKS — see the MORE list below; AI BOT was REMOVED
 *     2026-09-17 with its whole scalp-era bot; TRACK and
 *     DEBUG are retired; the TURTLE tab was REMOVED 2026-09-17, owner: "I
 *     don't use it and never have").
 *     (The LISTS below are the truth, this is a map, so re-check it here
 *     first if it ever drifts again.)
 *   • Mobile (≤680px): the pill row hides and a fixed bottom TAB BAR appears
 *     with the five primary destinations — one-thumb navigation.
 *
 * The current page is highlighted in both. Pages opt in by including this
 * script + an element with id="site-nav"; the chart page deliberately stays
 * minimal (focused view, has its own back-link context).
 */
(() => {
  "use strict";

  // ── ONE bot-book read per page (REFINE200 #68) ─────────────────────────────
  // vivek_bot_book.json is the biggest file most pages load (~370 KB, growing
  // with every close) and one page used to fetch it three or four times: this
  // file's tab badge, the status lamp, journal.js and the stalled strip each
  // asked for it on their own. nav.js runs first on every nav page, so the
  // shared loader lives here. window.VivekBook.get() hands every caller on the
  // page the SAME promise, and .rules() does the same for bot_rules.json.
  //   {fresh: true}  a deliberate re-read (the journal's 3-minute refresh, the
  //                  status sheet opening). It replaces the shared copy only
  //                  when it succeeds, so a failed refresh never throws away a
  //                  good book.
  //   {bust: x}      adds ?t=x and no-store, for a poll that must get past every
  //                  cache layer (the stalled strip waiting for a close to land).
  // A failed FIRST read is not kept: the next caller tries again. A rejection
  // carries the HTTP status as err.status (absent = the network failed).
  // chart.html does not load nav.js and keeps its own fetch; app.js
  // reads through here too, with {fresh:true} on its own refresh
  // cadence (UI100 #92/#100, 2026-10-20).
  //
  // UI100 review (2026-10-20): every read carries a 20s abort, the deck's
  // own fetch timeout. Before #100 app.js read the rules through
  // PM.fetchTimeout; since then it shares THIS request (the tab badge starts
  // it at defer time), and a bare fetch on a hung connection never settles —
  // the bot strip stayed blank and the entry-quality fallback never ran, for
  // the life of the tab. Now a hang rejects at 20s like any failure, the memo
  // drops it, and the next caller asks again. 20000ms — KEEP IN STEP with
  // PM.DATA_FETCH_TIMEOUT_MS (phasemap-shared.js) and index.html's head
  // preload: nav.js runs before PM on most pages, so it carries the number
  // itself (test/staleview.test.js pins all three). Feature-detected: no
  // AbortSignal.timeout → the old no-timeout read.
  // One timed fetch for this file (2026-12-02 audit pass): AbortSignal.timeout
  // where the browser has it, an AbortController + timer where it does not
  // (the old read simply ran with NO timeout there), so a hung connection
  // always becomes a rejection.
  const timedFetch = (url, opts, ms) => fetch(url, VivekUtil.timedInit(opts, ms));   // js/util.js

  const VivekBook = (() => {
    const URLS = { book: "data/vivek_bot_book.json", rules: "data/bot_rules.json" };
    const READ_TIMEOUT_MS = 20000;
    const memo = { book: null, rules: null };
    // Audit R9 (2026-12-02): every read takes a sequence number, and the memo
    // only ever moves FORWARD — two overlapping {fresh:true} reads (the deck's
    // poll and the status sheet) used to leave the memo on whichever RESOLVED
    // last, which could be the older book.
    const seq = { book: 0, rules: 0 };
    const adopted = { book: 0, rules: 0 };
    const read = (url, cache) =>
      timedFetch(url, { cache }, READ_TIMEOUT_MS).then((r) => {
        if (!r.ok) { const e = new Error("HTTP " + r.status); e.status = r.status; throw e; }
        return r.json();
      });
    const load = (kind, opts) => {
      const o = opts || {};
      const bust = o.bust != null;
      if (memo[kind] && !o.fresh && !bust) return memo[kind];
      const n = ++seq[kind];
      const p = read(URLS[kind] + (bust ? "?t=" + encodeURIComponent(String(o.bust)) : ""),
        bust ? "no-store" : "no-cache");
      if (!memo[kind]) memo[kind] = p;          // the first reader shares its request
      p.then((j) => {
        if (n < adopted[kind]) return;          // a newer read already landed
        adopted[kind] = n;
        memo[kind] = p;
        if (kind === "book") bookSeen(j);
      }, () => { if (memo[kind] === p) memo[kind] = null; });
      return p;
    };
    return { get: (o) => load("book", o), rules: (o) => load("rules", o) };
  })();
  window.VivekBook = VivekBook;

  const PRIMARY = [
    { href: "index.html",           label: "SCAN",       tab: "📡", key: "index" },
    { href: "phasemap.html",        label: "PHASEMAP",   tab: "🗺️", key: "phasemap" },
    // UI100 #8 (2026-10-20): "SPECS ⚡" → "SPECS" — the ⚡ is Ignition's mark on
    // the deck, and the tab/sheet/palette each had to strip it again.
    { href: "specs.html",           label: "SPECS",      tab: "⚡", key: "specs" },
    { href: "momentum.html",        label: "MOMENTUM",   tab: "🟣", key: "momentum" },
    // BEST BUYS (2026-12-26): a report-only watchlist page. A desktop pill; on a
    // phone it is in the MORE sheet (OFF_TAB below), because the bar holds five.
    { href: "best-buys.html",       label: "BEST BUYS",  tab: "🔭", key: "best-buys" },
    { href: "alerts.html",          label: "ALERTS",     tab: "🔔", key: "alerts" },
    { href: "journal.html",         label: "JOURNAL",    tab: "📒", key: "journal" },
  ];
  // THE BOTTOM TAB BAR FITS EXACTLY 5, and the constraint is CSS rather than
  // anything in this file: styles.css's `.site-tabs` is
  // `grid-template-columns: repeat(6, 1fr)` = 5 tabs + the MORE button. A 6th
  // tab becomes a 7th grid child and overflows on every phone. (RECS held a
  // slot from 2026-07-22 until the owner removed the page, 2026-10-20 — "I
  // don't use it"; MOMENTUM took its tab.)
  //
  // OFF_TAB is the SINGLE SOURCE for both derivations below. They used to be
  // two independent predicates each keyed on the literal "alerts", so adding a
  // PRIMARY entry silently did two wrong things at once: widened TABS to six,
  // and left the new key out of the sheet — which on a phone is a shipped page
  // with NO entry point at all, because the pill row is display:none under
  // 680px. A set cannot drift from itself.
  const OFF_TAB = new Set(["alerts", "best-buys"]);
  const TABS = PRIMARY.filter((x) => !OFF_TAB.has(x.key));
  const MORE = [
    { href: "sectors.html", label: "NEWS",         key: "sectors", tab: "📰" },
    { href: "system.html",  label: "SYSTEM",       key: "system", tab: "⚙️" },
    { href: "about.html",   label: "HOW IT WORKS", key: "about", tab: "❓" },
  ];
  // Everything not on the 5-slot bottom bar, for the mobile MORE sheet (#30):
  // the OFF_TAB keys (top-pill-only on desktop) plus the MORE set. (SPECS took
  // the slot ★ MY NAMES vacated when that page was removed, 2026-09-21.)
  const SHEET = [
    ...PRIMARY.filter((x) => OFF_TAB.has(x.key)),
    ...MORE,
  ];

  // (debug.html retired 2026-07-21 with the scalp-era data surfaces it read —
  //  system.html + /api/health are the live diagnostics now.)

  // Current page key from the path ("/" and "/index.html" are both the scanner;
  // the phasemap sub-pages highlight the PHASEMAP destination).
  function pageKey() {
    const f = (location.pathname.split("/").pop() || "index.html").toLowerCase();
    const base = f.replace(/\.html$/, "") || "index";
    if (base.startsWith("phasemap")) return "phasemap";
    return base;
  }

  // Fix-10 #6: active price-alert count (⏰ lines set on charts) — shown on
  // the ALERTS nav pill and the mobile MORE sheet row so armed alerts are
  // visible from anywhere, not only on the charts that own them.
  function paCount() {
    let n = 0;
    try {
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i);
        if (!k || k.indexOf("gbs:palerts:") !== 0) continue;
        const list = JSON.parse(localStorage.getItem(k) || "[]");
        if (Array.isArray(list)) n += list.length;
      }
    } catch (_) {}
    return n;
  }

  function render() {
    const mount = document.getElementById("site-nav");
    const here = pageKey();
    const more = MORE;
    const paN = paCount();

    if (mount) {
      const pill = (it) => {
        const label = it.key === "index" ? "VIVEK 5.0" : it.label;
        return `<a class="howto-link${it.key === here ? " is-here" : ""}" href="${it.href}">` +
          `${label}` +
          `${it.key === "alerts" && paN ? ` <span class="nav-count" title="${paN} active price-alert line${paN === 1 ? "" : "s"}">${paN}</span>` : ""}</a>`;
      };
      const moreActive = more.some((it) => it.key === here);
      // UI100 #6 (2026-10-20): the "← BACK" pill is gone — the browser's back
      // does it, and it was one more pill in a strip that already overflowed.
      mount.innerHTML =
        PRIMARY.map(pill).join("") +
        `<span class="nav-more">` +
          `<button class="howto-link nav-more-btn${moreActive ? " is-here" : ""}" type="button" aria-haspopup="true" aria-expanded="false">MORE ▾</button>` +
          `<span class="nav-more-menu" hidden>` +
            more.map((it) => `<a class="nav-more-item${it.key === here ? " is-here" : ""}" href="${it.href}">${it.label}</a>`).join("") +
          `</span>` +
        `</span>`;

      const btn = mount.querySelector(".nav-more-btn");
      const menu = mount.querySelector(".nav-more-menu");
      if (btn && menu) {
        const close = () => { menu.hidden = true; btn.setAttribute("aria-expanded", "false"); };
        btn.addEventListener("click", (e) => {
          e.stopPropagation();
          const open = !menu.hidden;
          if (open) { close(); return; }
          // Fixed positioning (2026-07-22): the deck topbar's nav strip is a
          // scroll container, which CLIPS absolutely-positioned children — the
          // menu opened invisibly. Anchor it to the button in viewport space.
          const r = btn.getBoundingClientRect();
          menu.style.position = "fixed";
          menu.style.top = `${Math.round(r.bottom + 6)}px`;
          menu.style.left = "auto";
          menu.style.right = `${Math.max(8, Math.round(window.innerWidth - r.right))}px`;
          menu.hidden = false;
          btn.setAttribute("aria-expanded", "true");
          window.addEventListener("scroll", close, { once: true, passive: true });
        });
        document.addEventListener("click", close);
        // a11y-8: Escape closes AND returns focus to MORE — closing a menu that
        // held focus used to drop the keyboard user back at <body>.
        document.addEventListener("keydown", (e) => {
          if (e.key !== "Escape" || menu.hidden) return;
          const had = menu.contains(document.activeElement);
          close();
          if (had || document.activeElement === btn) btn.focus();
        });
      }
      stripOverflow(mount);
    }

    // Bottom tab bar (mobile only via CSS). Appended once per page.
    if (!document.querySelector(".site-tabs")) {
      const bar = document.createElement("nav");
      bar.className = "site-tabs";
      bar.setAttribute("aria-label", "Primary");
      const sheetActive = SHEET.some((it) => it.key === here);
      // #30: a 6th MORE tab opens a bottom sheet with every overflow
      // destination — the only way to reach MOMENTUM/ALERTS/NEWS/SYSTEM/
      // HOW IT WORKS on a phone (the desktop pill row is hidden there).
      const moreTab =
        `<button class="site-tab site-tab-more${sheetActive ? " is-here" : ""}" type="button" aria-haspopup="dialog" aria-expanded="false">` +
        `<span class="site-tab-ico" aria-hidden="true">⋯</span>` +
        `<span class="site-tab-lbl">MORE</span></button>`;
      const tabHTML = TABS.map((it) => {
        const tabLabel = it.key === "index" ? "VIVEK 5.0" : it.label;
        return `<a class="site-tab${it.key === here ? " is-here" : ""}" href="${it.href}" data-tabkey="${it.key}">` +
          `<span class="site-tab-ico" aria-hidden="true">${it.tab}<span class="site-tab-badge" data-badge="${it.key}" hidden></span></span>` +
          `<span class="site-tab-lbl">${tabLabel}</span></a>`;
      }).join("");
      bar.innerHTML = tabHTML + moreTab;
      document.body.appendChild(bar);
      document.body.classList.add("has-site-tabs");
      decorateTabBadges();
      buildMoreSheet(here);
      a2hsNudge();
    }
  }

  // design-6 / chart-15 (UI review 2026-10-13): when the pill strip is wider
  // than the room it has, say so and keep "you are here" visible. The strip
  // gets .nav-ovf while it overflows (styles.css fades its cut edge) and
  // .nav-end once it is scrolled to the end; on first layout the current
  // page's pill is scrolled into view WITHIN the strip — scrollLeft only, so
  // the page itself never moves. No-op when everything fits.
  function stripOverflow(strip) {
    let scrolled = false;
    const sync = () => {
      const ovf = strip.scrollWidth > strip.clientWidth + 1;
      strip.classList.toggle("nav-ovf", ovf);
      strip.classList.toggle("nav-end", ovf && strip.scrollLeft + strip.clientWidth >= strip.scrollWidth - 2);
      if (ovf && !scrolled) {
        scrolled = true;
        const here = strip.querySelector(".howto-link.is-here");
        if (here) {
          const s = strip.getBoundingClientRect(), h = here.getBoundingClientRect();
          if (h.right > s.right - 32 || h.left < s.left) {
            strip.scrollLeft += h.left - s.left - Math.max(0, (s.width - h.width) / 2);
          }
        }
      }
    };
    strip.addEventListener("scroll", () => {
      strip.classList.toggle("nav-end", strip.scrollLeft + strip.clientWidth >= strip.scrollWidth - 2);
    }, { passive: true });
    if (typeof ResizeObserver === "function") new ResizeObserver(sync).observe(strip);
    else window.addEventListener("resize", sync, { passive: true });
    requestAnimationFrame(sync);
  }

  // hover-4 (UI review 2026-10-13): on a touch screen a title= tooltip can
  // never be read — there is no hover. A tap on a NON-interactive element that
  // carries a title shows the text in one shared popover for 4s or until the
  // next tap. It never takes the tap: the listener is passive, calls no
  // preventDefault/stopPropagation, and the popover is pointer-events:none,
  // so a row still expands and a link still navigates. Taps on links,
  // buttons, inputs and other controls show nothing (their title is a label
  // for the action, and the action is what the tap is for). No storage, no
  // network.
  function tipPop() {
    if (!(window.matchMedia && window.matchMedia("(hover: none)").matches)) return;
    const CONTROL = "a[href], button, input, select, textarea, label, summary, [role='button'], [role='tab'], [role='link'], [contenteditable]";
    let pop = null, timer = 0, y0 = 0, down = null;
    const hide = () => { clearTimeout(timer); if (pop) pop.hidden = true; };
    // The browser's touch adjustment re-targets a tap (touchstart, pointer
    // and click alike) to a nearby box — a 40x11px day-% arrives as the price
    // column it sits in. So the element under the finger is looked up from
    // the pointerdown's raw coordinates.
    document.addEventListener("pointerdown", (e) => { down = { x: e.clientX, y: e.clientY, at: Date.now() }; }, { passive: true, capture: true });
    document.addEventListener("click", (e) => {
      const under = down && Date.now() - down.at < 1000 ? document.elementFromPoint(down.x, down.y) : null;
      const t = under && e.target && e.target.contains && e.target.contains(under) ? under : e.target;
      down = null;
      const el = t && t.closest ? t.closest("[title]") : null;
      const text = el ? (el.getAttribute("title") || "").trim() : "";
      const ctl = t && t.closest ? t.closest(CONTROL) : null;
      // a control inside (or being) the titled element owns this tap
      if (!el || !text || (ctl && (ctl === el || el.contains(ctl)))) { hide(); return; }
      if (!pop) {
        pop = document.createElement("div");
        pop.id = "tip-pop";
        pop.setAttribute("role", "status");
        pop.hidden = true;
        document.body.appendChild(pop);
      }
      pop.textContent = text;
      // Line breaks only where the element opts in with data-tip-lines: the
      // city clocks, one line per city, and Ignition's coil rows, one field
      // per line (test/header_clocks.test.js holds the list). Every other
      // title wraps as one paragraph: Ignition's caveat note keeps blank lines
      // between its parts, and with them kept it ran ~200px taller, off the
      // bottom of a short touch screen (2026-12-15 review).
      pop.classList.toggle("tip-lines", el.hasAttribute("data-tip-lines"));
      // Measured from the screen's top-left corner. A fixed box with no width
      // shrinks to the room right of its left edge, so measured at the last
      // tap's place it read narrow and tall, and was placed for that size:
      // off its margin, or above the element instead of below.
      pop.style.left = "0px";
      pop.style.top = "0px";
      pop.hidden = false;
      const r = el.getBoundingClientRect();
      const pw = pop.offsetWidth, ph = pop.offsetHeight;
      const left = Math.max(12, Math.min(window.innerWidth - pw - 12, r.left + r.width / 2 - pw / 2));
      const below = r.bottom + 8 + ph <= window.innerHeight - 70;   // clear of the tab bar
      pop.style.left = `${Math.round(left)}px`;
      pop.style.top = `${Math.round(below ? r.bottom + 8 : Math.max(8, r.top - ph - 8))}px`;
      clearTimeout(timer);
      timer = setTimeout(hide, 4000);
      y0 = window.scrollY;
    }, { passive: true });
    // A real scroll moves the element out from under its tip. (A tap that
    // also expands a row can nudge the page a few px — that is not a scroll.)
    window.addEventListener("scroll", () => { if (Math.abs(window.scrollY - y0) > 24) hide(); }, { passive: true });
  }

  // #43: one-time "Add to Home Screen" nudge on phones. Uses the Chrome/
  // Android beforeinstallprompt when available, and an iOS Safari hint
  // otherwise. Shown on each phone page load until dismissed or accepted
  // (localStorage flag), never when already installed (standalone) or on
  // desktop.
  function a2hsNudge() {
    let dismissed = false;
    try { dismissed = localStorage.getItem("gbs:a2hs") === "done"; } catch (_) { return; }
    if (dismissed) return;
    const standalone = (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches) || window.navigator.standalone === true;
    if (standalone) return;
    if (!(window.matchMedia && window.matchMedia("(max-width: 680px)").matches)) return;   // phones only
    const markDone = () => { try { localStorage.setItem("gbs:a2hs", "done"); } catch (_) {} };
    const show = (html, onAdd) => {
      if (document.querySelector(".a2hs")) return;
      const bar = document.createElement("div");
      bar.className = "a2hs";
      bar.innerHTML = `<span class="a2hs-ico" aria-hidden="true">📲</span><span class="a2hs-msg">${html}</span>` +
        (onAdd ? `<button class="a2hs-add" type="button">Add</button>` : "") +
        `<button class="a2hs-x" type="button" aria-label="Dismiss">✕</button>`;
      document.body.appendChild(bar);
      requestAnimationFrame(() => bar.classList.add("in"));
      const close = () => { markDone(); bar.classList.remove("in"); setTimeout(() => bar.remove(), 250); };
      bar.querySelector(".a2hs-x").addEventListener("click", close);
      const add = bar.querySelector(".a2hs-add");
      if (add) add.addEventListener("click", async () => { const fn = onAdd; close(); try { await fn(); } catch (_) {} });
    };
    let deferred = null;
    window.addEventListener("beforeinstallprompt", (e) => {
      e.preventDefault(); deferred = e;
      show("Add Vivek 5.0 to your home screen — full-screen, one tap away.",
        async () => { try { deferred.prompt(); await deferred.userChoice; } catch (_) {} });
    });
    const ua = navigator.userAgent || "";
    const isIOS = /iphone|ipad|ipod/i.test(ua);
    const isSafari = /safari/i.test(ua) && !/crios|fxios|chrome|android/i.test(ua);
    if (isIOS && isSafari) {
      setTimeout(() => show('Install Vivek 5.0: tap <b>Share</b>, then <b>Add to Home Screen</b>.', null), 2600);
    }
  }

  // #30: the mobile MORE bottom sheet — a scrimmed panel that slides up with
  // the overflow destinations as big touch rows. Dismiss on scrim tap, close
  // button, Esc, or picking a destination.
  function buildMoreSheet(here) {
    if (document.querySelector(".more-sheet-scrim")) return;
    const scrim = document.createElement("div");
    scrim.className = "more-sheet-scrim";
    scrim.hidden = true;
    scrim.innerHTML =
      `<div class="more-sheet" role="dialog" aria-modal="true" aria-label="More destinations">` +
        `<div class="more-sheet-grip" aria-hidden="true"></div>` +
        `<div class="more-sheet-hd">More<button class="more-sheet-x" type="button" aria-label="Close">✕</button></div>` +
        `<div class="more-sheet-list">` +
          // UX-20 #15: global search reachable with a thumb — opens the palette
          `<button class="more-sheet-row more-sheet-search" type="button">` +
          `<span class="more-sheet-ico" aria-hidden="true">🔎</span>` +
          `<span class="more-sheet-lbl">SEARCH EVERYTHING</span>` +
          `<span class="more-sheet-go" aria-hidden="true">›</span></button>` +
          SHEET.map((it) =>
            `<a class="more-sheet-row${it.key === here ? " is-here" : ""}" href="${it.href}">` +
            `<span class="more-sheet-ico" aria-hidden="true">${it.tab || "•"}</span>` +
            `<span class="more-sheet-lbl">${it.label}` +
            `${it.key === "alerts" && paCount() ? ` <span class="nav-count">${paCount()}</span>` : ""}</span>` +
            `<span class="more-sheet-go" aria-hidden="true">›</span></a>`).join("") +
        `</div>` +
      `</div>`;
    document.body.appendChild(scrim);

    const btn = document.querySelector(".site-tab-more");
    const open = () => {
      scrim.hidden = false;
      requestAnimationFrame(() => scrim.classList.add("is-open"));
      if (btn) btn.setAttribute("aria-expanded", "true");
      document.addEventListener("keydown", onEsc);
    };
    const close = () => {
      scrim.classList.remove("is-open");
      if (btn) btn.setAttribute("aria-expanded", "false");
      document.removeEventListener("keydown", onEsc);
      setTimeout(() => { scrim.hidden = true; }, 220);   // after the slide-out
    };
    const onEsc = (e) => { if (e.key === "Escape") close(); };
    if (btn) btn.addEventListener("click", open);
    scrim.addEventListener("click", (e) => { if (e.target === scrim) close(); });
    scrim.querySelector(".more-sheet-x").addEventListener("click", close);
    const searchRow = scrim.querySelector(".more-sheet-search");
    if (searchRow) searchRow.addEventListener("click", () => { close(); setTimeout(() => window.GBSPalette && window.GBSPalette.open(), 240); });
  }

  // Live badge count on the bottom tabs (backlog #29): the bot's open-position
  // count on JOURNAL — a glance-value the owner asked for. (The SCAN A+ badge
  // was retired 2026-08-13; the reason is kept below.) Lightweight: reads the same slim published files the rest
  // of the site uses, fails silent (no badge) if anything is unreachable, and
  // never blocks nav render.
  function setBadge(key, n) {
    const el = document.querySelector(`.site-tab-badge[data-badge="${key}"]`);
    if (!el) return;
    if (n > 0) { el.textContent = n > 99 ? "99+" : String(n); el.hidden = false; }
    else { el.hidden = true; }
  }
  // A book this page loaded anyway (journal, stalled strip, status sheet) is
  // where the count actually lives, so it overrides the rules-file figure and
  // keeps the badge live as closes land.
  let badgeFromBook = false;
  function bookSeen(d) {
    badgeFromBook = true;
    setBadge("journal", ((d && d.open) || []).length);
  }
  function decorateTabBadges() {
    // SCAN: RETIRED 2026-08-13, and the reason is worth keeping.
    //
    // This badge counted `r.grade === "A+"` straight out of <m>_prices.json and
    // rendered it on the mobile tab bar — the first number a phone user sees.
    // On the 2026-08-13 ASX scan it read 96 while the page it links to read 52,
    // because 44 of those 96 are cash/bond/ETF products. The deck stopped
    // counting products as opportunity that morning; this badge never heard.
    //
    // It cannot be corrected here at any sensible price. The fund test is a
    // NAME regex (PM.isFundReit / FUND_KW_RE), <m>_prices.json ships no `name`
    // at all — only grade, grade_raw and dir — and the file that does
    // is 448 KB, which is not a badge's budget. The remaining options were a
    // THIRD copy of the keyword list in a file loaded on every page (a
    // mirror-drift hazard) or leaving it
    // wrong. A badge that overstates opportunity by 85% is worse than no badge:
    // it is the app disagreeing with itself in the one place a glance lands.
    //
    // The real fix is server-side — publish a tradeable count in the sidecar,
    // once the heuristic has ONE home instead of two. Until then this stays off
    // and the deck's own pills are the only place the number is stated.
    // JOURNAL: bot open positions (the one track record). Read from
    // bot_rules.json's open_total (a few KB, published every scan) so a page
    // with no other use for the book does not download ~370 KB for a badge
    // (REFINE200 #68); the shared book read is the fallback for a rules file
    // that predates the key.
    VivekBook.rules()
      .then((r) => (r && typeof r.open_total === "number" ? r.open_total
        : VivekBook.get().then((d) => ((d && d.open) || []).length)))
      .then((n) => { if (!badgeFromBook) setBadge("journal", n); })
      .catch(() => {});
  }

  // #91: one shared footer include — the same credit (where the data comes
  // from) on every nav page. Pages that already ship their own
  // <footer class="site-footer"> (dashboard / journal / system) keep
  // it, carrying this same line; the lens & utility pages get this appended.
  // UI100 #12 (2026-10-20): one short line. The scan cadence and the venue
  // list it used to spell out are on the system page; stampVersion() adds the
  // build.
  function renderFooter() {
    if (document.querySelector("footer.site-footer")) return;   // page has its own
    const f = document.createElement("footer");
    f.className = "site-footer gbs-shared-foot";
    f.innerHTML =
      '<p class="credit">Vivek 5.0 · stocks ~15&nbsp;min delayed (Yahoo) · crypto from exchange bars</p>';
    document.body.appendChild(f);
  }

  // UX top-10 #10: instant-feeling navigation — prefetch a page the moment the
  // user shows INTENT (hover / touchstart on any internal link), so the real
  // click lands on a warm cache. One <link rel=prefetch> per URL per session;
  // SW + HTTP caching make repeats free. Skips downloads and cross-origin.
  const _prefetched = new Set();
  function prefetchHref(href) {
    try {
      const u = new URL(href, location.href);
      if (u.origin !== location.origin || !/\.html($|\?)/.test(u.pathname + u.search)) return;
      const key = u.pathname + u.search;
      if (_prefetched.has(key)) return;
      _prefetched.add(key);
      const l = document.createElement("link");
      l.rel = "prefetch"; l.href = key; l.as = "document";
      document.head.appendChild(l);
    } catch (_) {}
  }
  ["mouseover", "touchstart"].forEach((ev) =>
    document.addEventListener(ev, (e) => {
      const a = e.target && e.target.closest && e.target.closest("a[href]");
      if (a && !a.target) prefetchHref(a.getAttribute("href"));
    }, { passive: true, capture: true }));

  // ── ⌘K command palette + global setup search (UX-20 #15+#16) ─────────────
  // One overlay on every nav page: type to filter COMMANDS (go-to-page, open
  // a market, page-registered actions) and to search the CURRENT SETUPS in
  // all three markets at once (indexed lazily from the slim *_prices.json
  // files, fetched on the palette's first open — ~50KB total).
  // ⌘K / Ctrl-K opens it; the mobile MORE sheet gets a SEARCH row; ↑↓ move,
  // Enter runs, Esc closes. Pages add their own commands via
  // window.GBSPalette.register([{label, hint, run}]).
  const cpExtra = [];
  let cpEl = null, cpInput = null, cpList = null, cpSel = 0, cpIndex = null, cpIndexP = null, cpMine = [];
  const MKT_LABEL = { asx: "ASX", nasdaq: "NASDAQ", crypto: "CRYPTO" };

  function cpCommands() {
    const go = (href) => () => { location.href = href; };
    const base = [...PRIMARY, ...MORE].map((it) => ({
      label: `Go · ${it.label}`, hint: it.tab || "→", run: go(it.href),
    }));
    const mkts = ["asx", "nasdaq", "crypto"].map((m) => ({
      label: `Dashboard · ${MKT_LABEL[m]}`, hint: "📡", run: go(`index.html?m=${m}`),
    }));
    return [...mkts, ...base, ...cpExtra];
  }
  // Audit S6 (2026-12-02): the index is rebuilt once it is CP_INDEX_TTL_MS
  // old, and straight away after a build where any file failed (a market that
  // failed once used to stay missing until the page reloaded). Keystrokes
  // during a build queue ONE re-render, not one each.
  const CP_INDEX_TTL_MS = 5 * 60 * 1000;
  const CP_FETCH_TIMEOUT_MS = 15000;
  let cpIndexAt = 0, cpIndexOk = false, cpRenderQueued = false;
  function cpLoadIndex() {
    if (cpIndexP) return cpIndexP;
    if (cpIndex && cpIndexOk && Date.now() - cpIndexAt < CP_INDEX_TTL_MS) return Promise.resolve(cpIndex);
    const grab = (u) => timedFetch(u, { cache: "no-cache" }, CP_FETCH_TIMEOUT_MS)
      .then((r) => (r.ok ? r.json() : null)).catch(() => null);
    const p = Promise.all([
      ...["asx", "nasdaq", "crypto"].map((m) => grab(`data/${m}_prices.json`)),
      VivekBook.get().catch(() => null),
    ]).then(([pa, pn, pc, book]) => {
        const out = [];
        [pa, pn, pc].forEach((d, i) => {
          const m = ["asx", "nasdaq", "crypto"][i];
          const rows = (d && d.rows) || {};
          for (const sym in rows) {
            const r = rows[sym] || {};
            out.push({ s: String(sym).toUpperCase(), m, g: r.grade || "", d: r.dir || "" });
          }
        });
        cpIndex = out;
        // Fix-10 #3: the bot's open positions rank first in the palette.
        const mine = new Map();
        const put = (s, m, kind) => {
          const key = `${m}:${s}`;
          if (!s || mine.has(key)) return;
          mine.set(key, { s, m, kind });
        };
        ((book && book.open) || []).forEach((p) =>
          put(String(p.symbol || "").toUpperCase(), p.market || "asx", "bot"));
        // (The manual journal and the ★ watchlists were removed 2026-09-21;
        // "yours" is the bot's open book now, which is the only book there is.)
        cpMine = [...mine.values()].sort((a, b) => a.s.localeCompare(b.s));
        cpIndexAt = Date.now();
        cpIndexOk = !!(pa && pn && pc);
        return out;
      }).finally(() => { if (cpIndexP === p) cpIndexP = null; });
    cpIndexP = p;
    return p;
  }
  function cpQueueRender() {
    if (cpRenderQueued) return;
    cpRenderQueued = true;
    cpLoadIndex().then(() => {
      cpRenderQueued = false;
      if (cpEl && !cpEl.hidden) cpRender();
    }, () => { cpRenderQueued = false; });
  }
  function cpEnsure() {
    if (cpEl) return;
    cpEl = document.createElement("div");
    cpEl.className = "cp-overlay";
    cpEl.hidden = true;
    cpEl.innerHTML =
      `<div class="cp-box" role="dialog" aria-modal="true" aria-label="Command palette">` +
        `<div class="cp-input-row"><span class="cp-glyph" aria-hidden="true">⌘</span>` +
        `<input class="cp-input" type="text" placeholder="Search setups or type a command…" ` +
          `autocomplete="off" autocapitalize="off" spellcheck="false" />` +
        `<kbd class="cp-esc">Esc</kbd></div>` +
        `<div class="cp-list" role="listbox"></div>` +
      `</div>`;
    document.body.appendChild(cpEl);
    cpInput = cpEl.querySelector(".cp-input");
    cpList = cpEl.querySelector(".cp-list");
    cpEl.addEventListener("click", (e) => { if (e.target === cpEl) cpClose(); });
    cpInput.addEventListener("input", () => { cpSel = 0; cpRender(); });
    cpInput.addEventListener("keydown", (e) => {
      const items = cpList.querySelectorAll(".cp-item");
      if (e.key === "ArrowDown") { e.preventDefault(); cpSel = Math.min(cpSel + 1, items.length - 1); cpPaintSel(); }
      else if (e.key === "ArrowUp") { e.preventDefault(); cpSel = Math.max(cpSel - 1, 0); cpPaintSel(); }
      else if (e.key === "Enter") { e.preventDefault(); const it = items[cpSel]; if (it) it.click(); }
      else if (e.key === "Escape") { e.preventDefault(); cpClose(); }
    });
    cpList.addEventListener("click", (e) => {
      const it = e.target.closest(".cp-item");
      if (!it) return;
      cpClose();
      if (it.dataset.href) location.href = it.dataset.href;
      else if (it.dataset.cmd != null) { const c = cpRendered[+it.dataset.cmd]; if (c && c.run) c.run(); }
    });
  }
  let cpRendered = [];
  function cpPaintSel() {
    cpList.querySelectorAll(".cp-item").forEach((el, i) => el.classList.toggle("is-sel", i === cpSel));
    const sel = cpList.querySelector(".cp-item.is-sel");
    if (sel && sel.scrollIntoView) sel.scrollIntoView({ block: "nearest" });
  }
  // One word on what the company does, where this page has js/sector-label.js.
  const cpSector = (t) => (window.VivekSector ? window.VivekSector.pill(t.m, t.s) : "");
  const CP_KIND = { bot: ["🤖", "bot position", "journal"] };
  const cpMineRow = (t) => {
    const [ico, label, src] = CP_KIND[t.kind] || ["•", "", "index"];
    return `<button class="cp-item" type="button" data-href="chart.html?m=${t.m}&s=${encodeURIComponent(t.s)}&mode=vivek&src=${src}" role="option">` +
      `<span class="cp-ico cp-mine" aria-hidden="true">${ico}</span>` +
      `<span class="cp-lbl">${t.s}${cpSector(t)}</span>` +
      `<span class="cp-meta"><span class="cp-kind">${label} · </span>${MKT_LABEL[t.m] || t.m}</span></button>`;
  };
  function cpRender() {
    const q = (cpInput.value || "").trim().toLowerCase();
    const cmds = cpCommands().filter((c) => !q || c.label.toLowerCase().includes(q));
    cpRendered = cmds;
    let html = "";
    // Fix-10 #3: your names first — always a peek on empty query, and matches
    // rank above the general scan results when typing.
    if (cpMine.length) {
      const Q = q.toUpperCase();
      const mine = q ? cpMine.filter((t) => t.s.includes(Q)) : cpMine.slice(0, 5);
      if (mine.length) html += `<div class="cp-hd">Yours</div>` + mine.slice(0, 6).map(cpMineRow).join("");
    }
    const cmdRows = cmds.slice(0, q ? 5 : 14).map((c, i) =>
      `<button class="cp-item" type="button" data-cmd="${i}" role="option">` +
      `<span class="cp-ico" aria-hidden="true">${c.hint || "→"}</span><span class="cp-lbl">${c.label}</span></button>`).join("");
    if (cmdRows) html += `<div class="cp-hd">Commands</div>` + cmdRows;
    if (q) {
      if (!cpIndex) {
        html += `<div class="cp-hd">Setups</div><div class="cp-note">Searching the latest scans…</div>`;
        cpQueueRender();
      } else {
        const Q = q.toUpperCase();
        const starts = cpIndex.filter((t) => t.s.startsWith(Q));
        const incl = cpIndex.filter((t) => !t.s.startsWith(Q) && t.s.includes(Q));
        const hits = [...starts, ...incl].slice(0, 8);
        if (hits.length) {
          html += `<div class="cp-hd">Setups · all markets</div>` + hits.map((t) =>
            `<button class="cp-item" type="button" data-href="chart.html?m=${t.m}&s=${encodeURIComponent(t.s)}&mode=vivek" role="option">` +
            `<span class="cp-ico ${t.d === "SHORT" ? "cp-short" : "cp-long"}" aria-hidden="true">${t.d === "SHORT" ? "▼" : "▲"}</span>` +
            `<span class="cp-lbl">${t.s}${cpSector(t)}</span>` +
            `<span class="cp-meta">${t.g ? `<b class="cp-grade">${t.g}</b> · ` : ""}${MKT_LABEL[t.m]}</span></button>`).join("");
        } else if (!cmds.length) {
          html += `<div class="cp-note">No matching setup or command — the search covers names currently in the three scans.</div>`;
        }
      }
    }
    cpList.innerHTML = html || `<div class="cp-note">Type to search…</div>`;
    cpPaintSel();
  }
  function cpOpen() {
    if (window.VivekSector) window.VivekSector.load();   // a page with no tickers of its own has not asked yet
    cpEnsure();
    cpSel = 0;
    cpEl.hidden = false;
    cpInput.value = "";
    cpRender();
    cpLoadIndex();
    setTimeout(() => cpInput.focus(), 30);
  }
  function cpClose() { if (cpEl) cpEl.hidden = true; }
  window.GBSPalette = { open: cpOpen, register: (cmds) => { (cmds || []).forEach((c) => c && c.label && cpExtra.push(c)); } };
  document.addEventListener("keydown", (e) => {
    if ((e.metaKey || e.ctrlKey) && String(e.key).toLowerCase() === "k") { e.preventDefault(); cpEl && !cpEl.hidden ? cpClose() : cpOpen(); }
  });

  // Visible deploy stamp (2026-08-20, Task 14). version.json has carried a
  // real deploy/schema stamp since 2026-08-13 and nothing on the live pages
  // surfaced it — "which build am I looking at" needed devtools. One lazy
  // fetch (cache: no-store, the same discipline telemetry.js is test-pinned
  // to — a cached stamp is a stamp that cannot change), rendered small and
  // dim in three quiet places: the bottom of the desktop MORE menu, the
  // bottom of the mobile MORE sheet, and appended to the shared footer's
  // credit line. Fails silent — no stamp is better than a wrong one.
  function stampVersion() {
    timedFetch("version.json", { cache: "no-store" }, CP_FETCH_TIMEOUT_MS)
      .then((r) => (r.ok ? r.json() : null))
      .then((v) => {
        const ver = v && typeof v.version === "string" ? v.version : "";
        if (!ver) return;
        const mk = (cls) => {
          const el = document.createElement("span");
          el.className = cls;
          el.textContent = `build ${ver}`;
          el.title = "Deployed build (public/version.json — the skew stamp telemetry checks on focus)";
          return el;
        };
        const menu = document.querySelector(".nav-more-menu");
        if (menu) menu.appendChild(mk("nav-version"));
        const sheet = document.querySelector(".more-sheet-list");
        if (sheet) sheet.appendChild(mk("more-sheet-version"));
        const foot = document.querySelector("footer.site-footer .credit");
        if (foot) foot.append(` · build ${ver}`);
      })
      .catch(() => {});
  }

  // Page switches: fetch the next page as soon as it looks likely (pointer
  // resting on a nav link, or the press starting), so the tap finds the
  // document already here. The browser's own speculation rules where it has
  // them, PREFETCH only: the page is downloaded, never run, so nothing is
  // dispatched, counted or read early. Same-origin nav links only; never an
  // /api/ address. No support = nothing happens.
  function preloadNav() {
    try {
      if (!(HTMLScriptElement.supports && HTMLScriptElement.supports("speculationrules"))) return;
      if (document.querySelector('script[type="speculationrules"]')) return;
      const s = document.createElement("script");
      s.type = "speculationrules";
      s.textContent = JSON.stringify({ prefetch: [{
        where: { and: [
          { selector_matches: "#site-nav a, .site-tabs a" },
          { href_matches: "/*.html" },
          { not: { href_matches: "/api/*" } },
        ] },
        eagerness: "moderate",
      }] });
      document.head.appendChild(s);
    } catch (_) {}
  }

  function init() { render(); renderFooter(); stampVersion(); tipPop(); preloadNav(); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
