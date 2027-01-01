/* js/best-buys.js?v=7 */
/* BEST BUYS: a watchlist of two chart shapes, grouped by sector. REPORT-ONLY.
 *
 * Reads two published files a market and timeframe, `data/best_buys/<market>.json`
 * (the rows) and `data/best_buys/<market>_charts.json` (the bars for the mini
 * charts), and draws them; the weekly list's two are `<market>_weekly.json`
 * and `<market>_weekly_charts.json`. It posts nothing and knows nothing about
 * the paper book, the grades or any other lens.
 *
 * WHAT BINDS THIS PAGE (owner, 26 Dec 2026):
 *
 * 1. IT IS A WATCHLIST, NOT A SIGNAL. The shapes are the ones he picks by eye,
 *    and his two blind chart tests showed no edge in them. So nothing here
 *    ranks: sectors are ordered by how many names they hold, names by ticker,
 *    and no colour, score or sort says one row is better than another.
 * 2. EVERY RULE NUMBER ON SCREEN IS READ FROM THE FILE (`params`). Nothing is
 *    typed here twice, so a rule that moves in scanner/config.py moves the
 *    sentences with the next scan.
 * 3. A CHART IS DRAWN ONLY OFF THE SAME RUN AS ITS ROW: the bars file's
 *    `generated_at` must equal the list's, and the row's bars must end on the
 *    bar the row was screened on. Otherwise a dashed box holds the place.
 * 4. "NOT THIS ONE" IS KEPT ON THIS DEVICE ONLY (localStorage `bb-hidden`),
 *    with the row's figures, so what he threw out can be studied later.
 * 5. EVERY CHART SAYS WHAT IT IS (owner, 29 Dec 2026: "I want the charts to
 *    be bigger before even clicking and I want to know if I'm looking at a D
 *    or W chart too"): the letter and the word come from the list file's own
 *    `timeframe`, the count of bars from the bars it was handed, and the
 *    dashed line is the row's own closing high. What is written over a chart
 *    is the same for every row: it marks levels, it rates nothing.
 * 6. DAILY OR WEEKLY IS ONE SWITCH (owner, 29 Dec 2026: "Cant we make this
 *    scanner on the best buys page toggle between a weekly and daily"). The
 *    weekly list is the SAME rules and numbers read on weekly candles, written
 *    by the same run; the page only asks for the other pair of files. Every
 *    sentence, tile and key counts in the list's own bars ("60-week high"),
 *    read off the file's `timeframe`; "traded a day" stays a day on both. A
 *    name hidden on one timeframe is not hidden on the other: he judged that
 *    chart. A weekly row's link opens the full chart on Weekly (`tf=1W`).
 * 7. ONE WORD SAYS WHAT EACH COMPANY DOES (owner, 1 Jan 2027: "We need each
 *    ticker to state which SECTOR it belongs to"): js/sector-label.js's word,
 *    the same one as on every other page, on every card, also where it repeats
 *    the heading (most cards are read with no heading on the screen). The
 *    sections stay the exchange's eleven sectors, biggest first.
 *
 * The functions between the two "pure" marks touch no page state; they are
 * sliced out by name and run by test/best_buys.test.js.
 */
(() => {
  "use strict";

  const esc = PM.esc;                       // one escaper, shared, null-safe
  const { fmtPrice, fmtMelb, loadFailKind, retryHTML, fetchTimeout } = PM;

  // ── pure: constants ──────────────────────────────────────────────────────
  const MARKETS = ["asx", "nasdaq"];
  const SETUPS = [["coiled", "Still coiled"], ["retest", "Broke and retesting"]];
  const SETUP_LABEL = { coiled: "Still coiled", retest: "Broke and retesting" };
  const NO_SECTOR = "No sector listed";
  const CCY = { asx: "A$", nasdaq: "US$" };
  const HIDDEN_KEY = "bb-hidden";
  // A market's list is written once a weekday after its close; past this many
  // WEEKDAY hours since the last run it has missed one.
  const STALE_WEEKDAY_H = 30;
  // The list and its bars from different runs: read the bars again, this soon,
  // this many times.
  const CHART_RETRY_MS = 30 * 1000;
  const CHART_MAX_TRIES = 4;
  // Mini-chart geometry in viewBox units: x = bar index, y 0..H, the price
  // pane on top, the volume strip at the foot. Colours live in best-buys.css.
  // TAG_*: the price tags in the gutter, in the same units. Two tags closer
  // than TAG_GAP would sit on each other, so the lower one is moved down.
  const CH = { H: 100, PRICE: 78, VOL: 20, PAD: 0.06, BODY: 0.62, MIN_BODY: 1.2, LOG_RATIO: 3,
               TAG_GAP: 14, TAG_MIN: 7, TAG_MAX: 94 };
  // The list file's `timeframe`: the letter on a chart, the word, what one bar
  // is, and how a sentence counts its bars. One this table does not hold is
  // not named on a chart (never a guess).
  const TIMEFRAMES = {
    "1d": { code: "D", word: "Daily", unit: "trading days", one: "day", many: "days", abbr: "d" },
    "1wk": { code: "W", word: "Weekly", unit: "weeks", one: "week", many: "weeks", abbr: "w" },
    "1w": { code: "W", word: "Weekly", unit: "weeks", one: "week", many: "weeks", abbr: "w" },
    "1mo": { code: "M", word: "Monthly", unit: "months", one: "month", many: "months", abbr: "mo" },
  };
  // The two lists a market has, in the order of the switch's buttons
  // (scanner/config.py BEST_BUYS_TIMEFRAMES), and what each one's two files
  // are called (scanner/best_buys/run.py FILE_TAG). Held to both by
  // tests/test_best_buys_weekly.py. The choice is kept on this device.
  const TF_ORDER = ["1d", "1wk"];
  const FILE_TAG = { "1d": "", "1wk": "_weekly" };
  const TF_KEY = "bb-tf";
  // The full chart's own name for a list's timeframe, sent as `tf` so a weekly
  // row opens on weekly candles. Daily is the chart's own default: nothing sent.
  const CHART_TF = { "1wk": "1W" };
  // The two chart sizes; the choice is kept on this device.
  const SIZES = ["l", "xl"];
  const SIZE_KEY = "bb-size";
  // What is kept with a hidden name, beside when and from which list.
  const KEPT_FIGURES = ["vs_sma_fast_pct", "vs_sma_slow_pct", "range_pos", "rsi", "change_pct", "high_close",
    "bars_since_high", "below_high_pct", "atr_pct", "atr_rank", "ema_spread_pct", "turnover"];

  const DAY_NAMES = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  const MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  // ── pure: small helpers ──────────────────────────────────────────────────
  // A number the file carries, or null: NaN, Infinity and strings are missing,
  // never coerced, so a missing field reads as a dash and not as 0.
  function num(x) { return typeof x === "number" && isFinite(x) ? x : null; }
  function obj(x) { return x && typeof x === "object" && !Array.isArray(x) ? x : {}; }
  function isDay(s) { return typeof s === "string" && /^\d{4}-\d{2}-\d{2}$/.test(s); }
  function own(o, k) { return Object.prototype.hasOwnProperty.call(o, k); }
  function isMarket(m) { return MARKETS.indexOf(m) >= 0; }
  function isSetup(s) { return own(SETUP_LABEL, String(s)); }
  function isSize(s) { return SIZES.indexOf(s) >= 0; }
  function isTf(t) { return TF_ORDER.indexOf(t) >= 0; }
  // How a list counts: in weeks on the weekly one; in days on the daily one and
  // on a file that names no timeframe this table holds (every list before the
  // weekly one existed).
  function countsIn(tf) {
    const k = String(tf == null ? "" : tf).toLowerCase();
    return own(TIMEFRAMES, k) ? TIMEFRAMES[k] : TIMEFRAMES["1d"];
  }
  function isWeekly(tf) { return countsIn(tf).code === "W"; }

  // "4.6" from 4.63, "8" from 8.0: one decimal under 10, none from 10 up.
  function fmtNum(x) {
    const v = num(x);
    if (v == null) return "–";
    const a = Math.abs(v);
    return a >= 10 ? String(Math.round(a)) : String(Math.round(a * 10) / 10);
  }
  // "A$3.9M", "US$310k": a day's turnover in the market's own currency.
  function fmtMoney(x, market) {
    const v = num(x), c = CCY[market] || "$";
    if (v == null) return "–";
    if (v >= 1e9) return c + (v / 1e9).toFixed(1) + "B";
    if (v >= 1e6) return c + (v / 1e6).toFixed(1) + "M";
    if (v >= 999.5) return c + Math.round(v / 1e3) + "k";
    return c + Math.round(v);
  }
  function days(n) { return n === 1 ? "1 day" : `${n} days`; }
  // A count of the list's own bars: "3 days" on the daily list, "3 weeks" on the weekly.
  function span(n, tf) { const w = countsIn(tf); return n === 1 ? `1 ${w.one}` : `${n} ${w.many}`; }
  // "Thu 24 Dec" out of "2026-12-24"; anything else as it came. Spelled here,
  // not by the browser's locale (which writes "July" and "Sept" in full).
  function dayLabel(ymd) {
    if (!isDay(ymd)) return String(ymd == null ? "" : ymd);
    const d = new Date(ymd + "T00:00:00Z");
    if (isNaN(d)) return ymd;
    return `${DAY_NAMES[d.getUTCDay()]} ${d.getUTCDate()} ${MONTH_NAMES[d.getUTCMonth()]}`;
  }
  // The Melbourne calendar day of an instant, as "2026-12-26" ("" if unreadable).
  function melbDay(iso) {
    const d = new Date(iso);
    if (isNaN(d)) return "";
    try { return new Intl.DateTimeFormat("en-CA", { timeZone: "Australia/Melbourne" }).format(d).slice(0, 10); }
    catch (_) { return String(iso).slice(0, 10); }
  }
  // The company, without its listing class: "Bilibili Inc. - American
  // Depositary Shares" is "Bilibili Inc.". Nothing when it only repeats the ticker.
  function cleanName(name, symbol) {
    const n = String(name == null ? "" : name).split(" - ")[0].trim();
    return n.toUpperCase() === String(symbol == null ? "" : symbol).toUpperCase() ? "" : n;
  }
  // The chart page takes the bare ticker and the market (it adds ".AX" itself).
  // `src` is letters only: the list page's place is kept by it (js/util.js),
  // and the row is known by the link up to there, so `tf` comes after it.
  function chartHref(market, symbol, tf) {
    return "chart.html?s=" + encodeURIComponent(symbol == null ? "" : symbol) +
      "&m=" + encodeURIComponent(market) + "&src=bestbuys" +
      (own(CHART_TF, String(tf)) ? "&tf=" + CHART_TF[tf] : "");
  }
  function fileTag(tf) { return own(FILE_TAG, String(tf)) ? FILE_TAG[tf] : ""; }
  function listUrl(market, tf) { return `data/best_buys/${market}${fileTag(tf)}.json`; }
  function chartsUrl(market, tf) { return `data/best_buys/${market}${fileTag(tf)}_charts.json`; }

  // ── pure: hidden names (this device only) ────────────────────────────────
  // A name is hidden on the timeframe it was judged on. The daily list's keys
  // are what they always were ("asx:BHP"); the weekly list's end ":w".
  function hiddenKey(market, symbol, tf) {
    return `${market}:${String(symbol == null ? "" : symbol).toUpperCase()}${isWeekly(tf) ? ":w" : ""}`;
  }
  function isHidden(hidden, market, symbol, tf) { return own(obj(hidden), hiddenKey(market, symbol, tf)); }
  // What is stored for one hidden name: which list it was on, when, the bar
  // and price it was hidden at, and the figures the rules measured. A weekly
  // row's figures count in weeks, so its entry says so; one with no
  // `timeframe` is a daily row's, as every entry was.
  function hiddenEntry(row, nowIso, tf) {
    const r = obj(row);
    const e = { setup: r.setup, hidden_at: nowIso, last_bar: r.last_bar, price: r.price };
    if (isWeekly(tf)) e.timeframe = "1wk";
    KEPT_FIGURES.forEach((k) => { e[k] = r[k]; });
    return e;
  }
  // New objects, never the old one changed: the caller keeps what it had if the save fails.
  function withHidden(hidden, market, row, nowIso, tf) {
    return Object.assign({}, obj(hidden),
      { [hiddenKey(market, obj(row).symbol, tf)]: hiddenEntry(row, nowIso, tf) });
  }
  function withoutHidden(hidden, key) {
    const out = {};
    Object.keys(obj(hidden)).forEach((k) => { if (k !== key) out[k] = hidden[k]; });
    return out;
  }
  // The stored object, or {}: site data blocked, nothing saved, or not ours.
  function readHidden(storage) {
    try {
      const got = JSON.parse(storage.getItem(HIDDEN_KEY) || "{}");
      const out = {};
      Object.keys(obj(got)).forEach((k) => {
        if (/^[a-z]+:.+/.test(k) && got[k] && typeof got[k] === "object") out[k] = got[k];
      });
      return out;
    } catch (_) { return {}; }
  }
  // true when it was saved; false when the browser refused (private mode, full).
  function writeHidden(storage, hidden) {
    try { storage.setItem(HIDDEN_KEY, JSON.stringify(obj(hidden))); return true; } catch (_) { return false; }
  }
  // The foot's list: every hidden name on this device, newest first.
  function hiddenList(hidden) {
    return Object.keys(obj(hidden)).map((key) => {
      const at = key.indexOf(":"), rest = key.slice(at + 1), weekly = /.:w$/.test(rest);
      return { key, market: key.slice(0, at), symbol: weekly ? rest.slice(0, -2) : rest, weekly,
               entry: obj(hidden[key]) };
    }).sort((a, b) => String(b.entry.hidden_at || "").localeCompare(String(a.entry.hidden_at || "")) ||
      a.key.localeCompare(b.key));
  }

  // ── pure: the list ───────────────────────────────────────────────────────
  // One list's rows for a market, the ones hidden on its timeframe taken out,
  // in ticker order.
  function rowsFor(results, setup, market, hidden, tf) {
    return (Array.isArray(results) ? results : [])
      .filter((r) => r && r.setup === setup && !isHidden(hidden, market, r.symbol, tf))
      .sort((a, b) => String(a.symbol).localeCompare(String(b.symbol)));
  }
  // A row the list's file has no sector for (about one NASDAQ name in five) goes under
  // the sector its word belongs to, or a card would say TECH under "No sector listed".
  // A name with no word stays there. Display only: the file is not touched.
  function filed(r, market) {
    const key = r.sector_key || typeof VivekSector === "undefined" ? "" : VivekSector.home(market, r.symbol);
    return key ? Object.assign({}, r, { sector_key: key, sector_name: key.charAt(0).toUpperCase() + key.slice(1) }) : r;
  }
  // The two numbers on the toggle. null (a dash) with no list in hand, never 0.
  function countsFor(payload, market, hidden) {
    if (!payload || !Array.isArray(payload.results)) return { coiled: null, retest: null };
    const out = {};
    SETUPS.forEach(([key]) => { out[key] = rowsFor(payload.results, key, market, hidden, payload.timeframe).length; });
    return out;
  }
  // Sectors by how many rows each holds (ties by name), "No sector listed"
  // always last; the rows inside stay in the order they came (ticker order).
  // This orders groups by size only: it says nothing about any row.
  function groupBySector(rows) {
    const by = new Map();
    (rows || []).forEach((r) => {
      const key = String(r.sector_key == null ? "" : r.sector_key);
      if (!by.has(key)) by.set(key, { key, name: key ? String(r.sector_name || key) : NO_SECTOR, rows: [] });
      by.get(key).rows.push(r);
    });
    return [...by.values()].sort((a, b) =>
      (a.key === "") - (b.key === "") || b.rows.length - a.rows.length || a.name.localeCompare(b.name));
  }

  // ── pure: the words (every rule number comes from `params`) ──────────────
  // One sentence saying what the chosen list is, counted in the list's own bars.
  function setupSentence(setup, params, tf) {
    const p = obj(params), w = countsIn(tf);
    const now = isWeekly(tf) ? "the latest close" : "today's close";
    const need = setup === "coiled"
      ? ["sma_fast", "sma_slow", "range_len", "coil_min_bars_since_high", "coil_min_below_high_pct", "coil_max_atr_rank"]
      : ["sma_slow", "range_len", "retest_max_bars_since_high", "retest_min_below_high_pct", "retest_max_below_high_pct"];
    if (need.some((k) => num(p[k]) == null)) return "";
    if (setup === "coiled") {
      const quiet = p.coil_max_atr_rank === 0.5 ? "the quieter half"
        : `the quietest ${fmtNum(p.coil_max_atr_rank * 100)}%`;
      return `Strong, quiet and not at its high: above its ${p.sma_fast}- and ${p.sma_slow}-${w.one} averages, ` +
        `in the upper part of its ${p.range_len}-${w.one} range, last ${p.range_len}-${w.one} closing high more than ` +
        `${span(p.coil_min_bars_since_high, tf)} ago and at least ${fmtNum(p.coil_min_below_high_pct)}% above ` +
        `${now}, a ${w.word.toLowerCase()} range in ${quiet} of its own history.`;
    }
    return `Made a ${p.range_len}-${w.one} closing high in the last ${span(p.retest_max_bars_since_high, tf)} and has ` +
      `come back ${fmtNum(p.retest_min_below_high_pct)}% to ${fmtNum(p.retest_max_below_high_pct)}% from it, ` +
      `still above its ${p.sma_slow}-${w.one} average.`;
  }
  // The plain figures under one row's chart, for the list it is on. Every
  // length is in the list's own bars; what a share trades is always a day's.
  function figures(row, params, market, tf) {
    const r = obj(row), p = obj(params), w = countsIn(tf), out = [];
    const len = num(p.range_len) == null ? "" : `${p.range_len}-${w.one} `;
    const below = num(r.below_high_pct), since = num(r.bars_since_high);
    if (below != null && since != null) {
      out.push(r.setup === "retest"
        ? `New ${len}high ${span(since, tf)} ago, now ${fmtNum(below)}% under it`
        : `${fmtNum(below)}% under its ${len}high, set ${span(since, tf)} ago`);
    }
    const slow = num(r.vs_sma_slow_pct);
    if (slow != null && num(p.sma_slow) != null) {
      out.push(`${fmtNum(slow)}% ${slow < 0 ? "below" : "above"} its ${p.sma_slow}-${w.one} average`);
    }
    if (num(r.rsi) != null) out.push(`${isWeekly(tf) ? "Weekly RSI" : "RSI"} ${Math.round(r.rsi)}`);
    if (num(r.turnover) != null) out.push(`${fmtMoney(r.turnover, market)} traded a day`);
    return out;
  }
  // The same figures as short tiles, [label, value]: each stands alone, so a
  // row can be read at a glance. A missing figure has no tile, never a 0.
  function stats(row, params, market, tf) {
    const r = obj(row), p = obj(params), w = countsIn(tf), out = [];
    const len = num(p.range_len) == null ? "" : `${p.range_len}${w.abbr} `;
    const signed = (v) => `${v < 0 ? "\u2212" : "+"}${fmtNum(v)}%`;
    if (num(r.below_high_pct) != null) out.push([`Under ${len}high`, `${fmtNum(r.below_high_pct)}%`]);
    if (num(r.bars_since_high) != null) out.push(["Since high", span(r.bars_since_high, tf)]);
    if (num(r.vs_sma_slow_pct) != null && num(p.sma_slow) != null) {
      out.push([`vs ${p.sma_slow}${w.abbr} average`, signed(r.vs_sma_slow_pct)]);
    }
    if (num(r.change_pct) != null && num(p.change_len) != null) {
      out.push([`${p.change_len}-${w.one} change`, signed(r.change_pct)]);
    }
    if (num(r.rsi) != null) out.push([isWeekly(tf) ? "Weekly RSI" : "RSI", String(Math.round(r.rsi))]);
    if (num(r.turnover) != null) out.push(["Traded a day", fmtMoney(r.turnover, market)]);
    return out;
  }
  // The fold: what each figure on a row means, and what was left out first.
  // Worded for the list in hand, off its own `timeframe`.
  function meaningItems(payload, market) {
    const p = obj(obj(payload).params), s = obj(obj(payload).summary);
    if (num(p.range_len) == null || num(p.sma_slow) == null) return [];
    const tf = obj(payload).timeframe, w = countsIn(tf), weekly = isWeekly(tf);
    const now = weekly ? "the latest close" : "today's close";
    const floor = num(obj(p.min_turnover)[market]);
    const items = [
      weekly
        ? ["Weeks", "This is the weekly list: the same rules and the same numbers as the daily one, counted in " +
            "weekly candles. One candle is one week of trading, Monday to Friday, and the newest is the week so " +
            "far until its last session is in."]
        : ["Days", "Trading days: one for each daily price, so a week is 5."],
      [`${p.range_len}-${w.one} high`, `The highest ${w.word.toLowerCase()} close of the last ${p.range_len} ${w.unit}. A row says how ` +
        `far ${now} is under it and how long ago it was set.`],
      [`${p.sma_slow}-${w.one} average`, `The average close of the last ${p.sma_slow} ${w.unit} (the ` +
        `${num(p.sma_fast) == null ? "shorter" : p.sma_fast + "-" + w.one} one is the other line on each chart). A row ` +
        `says how far ${now} is above it.`],
    ];
    if (num(p.change_len) != null) {
      items.push([`${p.change_len}-${w.one} change`, `How far ${now} is from the close ` +
        `${span(p.change_len, tf)} earlier.`]);
    }
    if (num(p.rsi_len) != null && num(p.rsi_min) != null && num(p.rsi_max) != null) {
      items.push([weekly ? "Weekly RSI" : "RSI", `A 0 to 100 reading of how much of the last ${p.rsi_len} ${w.many}' movement was up. ` +
        `Both lists keep ${fmtNum(p.rsi_min)} to ${fmtNum(p.rsi_max)}: rising, not stretched.`]);
    }
    if (floor != null && num(p.turnover_len) != null) {
      items.push(["Traded a day", (weekly ? "Counted in days on the weekly list too. " : "") +
        `The average value of shares traded a day over the last ${p.turnover_len} days. ` +
        `A name under ${fmtMoney(floor, market)} a day is left out` +
        (num(p.max_zero_vol_days) != null && num(p.zero_vol_len) != null
          ? `, and so is one with more than ${days(p.max_zero_vol_days)} without a trade in the last ${p.zero_vol_len}.`
          : ".")]);
    }
    items.push(["Headings and words", "The headings are the market's eleven broad sectors. The word on a card is what that company does, " +
      "so the two can differ: a gold miner is under Materials, a supermarket under Consumer staples."]);
    if (weekly && num(p.min_bars) != null) {
      items.push(["History", `A name needs ${p.min_bars} weekly candles, about ${fmtNum(p.min_bars / 52)} years of ` +
        `prices, so a newer listing can be on the daily list and not on this one.`]);
    }
    const skipped = obj(s.skipped_by_reason);
    const why = Object.keys(skipped).filter((k) => num(skipped[k]) > 0).sort()
      .map((k) => `${skipped[k].toLocaleString("en-AU")} ${k}`);
    if (why.length) items.push(["Left out before the rules ran", why.join("; ") + "."]);
    if (p.exclude_products === true) {
      const n = num(s.products_left_out);
      items.push(["Funds and trusts", "Funds, trusts, REITs, ETFs, listed investment companies, lending funds, preferred lines, " +
        "notes, warrants and equity units are left out, read off the name and the sector label." +
        (n != null ? ` ${n.toLocaleString("en-AU")} matched the rules this run and ${n === 1 ? "was" : "were"} left out.` : "")]);
    }
    return items;
  }

  // ── pure: freshness and coverage (read off the file, never worked out) ───
  // Hours between two instants (ms) that fall on a UTC weekday.
  function weekdayHours(from, to) {
    if (!(to > from)) return 0;
    let ms = 0, t = from;
    while (t < to) {
      const next = Math.min(to, (Math.floor(t / 86400000) + 1) * 86400000);
      const dow = new Date(t).getUTCDay();
      if (dow !== 0 && dow !== 6) ms += next - t;
      t = next;
    }
    return ms / 3600000;
  }
  // null when fresh, else one sentence saying why not. A weekend never counts.
  function staleOf(payload, now) {
    if (!payload || typeof payload !== "object") return null;
    const gen = Date.parse(payload.generated_at);
    if (!isFinite(gen)) return "the file carries no readable run time";
    if (weekdayHours(gen, now) <= STALE_WEEKDAY_H) return null;
    return `last run ${fmtMelb(payload.generated_at)}, over ${STALE_WEEKDAY_H} weekday hours ago`;
  }
  // Coverage in counts, never a percentage. `line` is the one below the
  // switches; `note` is a sentence only when names were lost on the way.
  function coverage(payload) {
    const s = obj(obj(payload).summary), fmt = (v) => v.toLocaleString("en-AU");
    const all = num(s.universe), got = num(s.downloaded), seen = num(s.screened), old = num(s.stale_frames);
    // The weekly list's newest candle is the week so far until its week is over
    // (the file's own `week_closed`).
    const weekly = isWeekly(obj(payload).timeframe);
    const bar = isDay(obj(payload).last_closed_bar)
      ? `${weekly ? "weekly bars" : "bars"} to ${dayLabel(payload.last_closed_bar)}` +
        (weekly && payload.week_closed === false ? ", the week so far" : "") : "";
    if (seen == null) return { line: bar, note: "", partial: false };
    const line = (all == null ? `${fmt(seen)} names made the first cut`
      : `${fmt(seen)} of ${fmt(all)} names made the first cut`) +
      (bar ? `, ${bar}` : "");
    const notes = [];
    const missing = all != null && got != null ? all - got : 0;
    if (missing > 0) notes.push(`${fmt(missing)} of ${fmt(all)} names returned no daily prices`);
    if (old > 0) notes.push(`${fmt(old)} ${old === 1 ? "was" : "were"} skipped because the newest price was too old`);
    return { line, note: notes.length ? notes.join("; ") + "." : "", partial: missing > 0 };
  }

  // ── pure: mini charts ────────────────────────────────────────────────────
  // "wait" = same-size dashed boxes (loading, or bars from another run);
  // "absent" = no bars file; "ok" = draw. The join is the run's own stamp, and
  // bars that say which timeframe they are must say the list's (a file from
  // before 29 Dec 2026 says none: those were daily, and so was their list).
  function chartsState(status, charts, payload) {
    if (status === "loading") return "wait";
    if (status !== "ok") return "absent";
    const c = obj(charts), p = obj(payload), g = c.generated_at;
    return typeof g === "string" && g === p.generated_at &&
      (c.timeframe == null || c.timeframe === p.timeframe) ? "ok" : "wait";
  }
  // The row's bars, or null: an own key only, and only when they end on the
  // bar the row was screened on.
  function seriesFor(charts, r) {
    const rows = obj(obj(charts).rows), k = r && r.yf;
    const s = typeof k === "string" && own(rows, k) ? rows[k] : null;
    return s && typeof s === "object" && Array.isArray(s.c) && s.c.length >= 2 &&
      isDay(s.end) && s.end === r.last_bar ? s : null;
  }
  // A price the file carries, above zero, or null; and a whole column of them.
  function posNum(v) { return num(v) != null && v > 0 ? v : null; }
  function posArr(a) { return Array.isArray(a) ? a.map(posNum) : []; }
  // The price scale one chart is drawn on: the candles' own highs and lows,
  // padded; log once the range spans CH.LOG_RATIO. null with no price at all.
  function chartScale(s) {
    const ext = posArr(obj(s).h).concat(posArr(obj(s).l)).filter((y) => y != null);
    if (!ext.length) return null;
    const hi = Math.max(...ext), lo = Math.min(...ext);
    const F = hi / lo >= CH.LOG_RATIO ? Math.log : (y) => y;
    let top = F(hi), bot = F(lo);
    const pad = top > bot ? (top - bot) * CH.PAD : (Math.abs(top) || 1) * CH.PAD;   // a flat tape stays drawable
    top += pad; bot -= pad;
    return { hi, lo, F, top, bot };
  }
  // Where a price sits on the chart box, 0 (top) to CH.H (foot): the same sum
  // the candles are placed with. null for one that is off the price pane.
  function chartY(sc, price) {
    const p = posNum(price);
    if (!sc || p == null) return null;
    const y = (sc.top - sc.F(p)) / (sc.top - sc.bot) * CH.PRICE;
    return y >= 0 && y <= CH.PRICE ? Math.round(y * 10) / 10 : null;
  }
  // What is written over one chart: the row's own closing high (a dashed line
  // and its tag), the last close and the window's low. `y` is where the price
  // is; `at` is where its tag is written, moved down when it would sit on the
  // tag above. A price that is missing or off the pane has no tag and no line.
  function chartMarks(s, r) {
    const sc = chartScale(s);
    if (!sc) return null;
    const c = posArr(obj(s).c);
    let floor = CH.TAG_MIN;
    const place = (price) => {
      const y = chartY(sc, price);
      if (y == null) return null;
      const at = Math.max(y, floor);
      if (at > CH.TAG_MAX) return null;
      floor = at + CH.TAG_GAP;
      return { y, at: Math.round(at * 10) / 10, price };
    };
    // The bars are kept at fewer figures than the row's price: the same close,
    // so the tag says it as the head of the card does (never 16.29 beside 16.28).
    const end = c.length ? c[c.length - 1] : null, px = posNum(obj(r).price);
    const close = end != null && px != null && Math.abs(px - end) <= end * 1e-3 ? px : end;
    return { high: place(obj(r).high_close), last: place(close), low: place(sc.lo) };
  }
  // The file's timeframe as { code, word, unit }, or null for one with no name here.
  function timeframeOf(tf) {
    const k = String(tf == null ? "" : tf).toLowerCase();
    if (!own(TIMEFRAMES, k)) return null;
    const { code, word, unit } = TIMEFRAMES[k];
    return { code, word, unit };
  }
  // One row's chart as an inline SVG string, or "" when the bars are unusable.
  // Back to front: volume, wicks, bodies, then the two averages (clipped to
  // the price pane). One path per colour, so the element count does not grow
  // with the bars. The y-range comes from the candles, never the averages;
  // log scale once the range spans CH.LOG_RATIO. This only draws: no maths on
  // the bars beyond placing them.
  function chartSVG(s) {
    const arrOf = posArr;
    const [o, h, l, c] = ["o", "h", "l", "c"].map((k) => arrOf(obj(s)[k]));
    const n = c.length;
    if (n < 2 || o.length !== n || h.length !== n || l.length !== n) return "";
    const v = Array.isArray(s.v) && s.v.length === n ? s.v.map(num) : [];
    const sc = chartScale(s);
    if (!sc) return "";
    const { F, top, bot } = sc;
    const r1 = (y) => Math.round(y * 10) / 10;
    const Y = (p) => r1((top - F(p)) / (top - bot) * CH.PRICE);
    const HAIR = ' vector-effect="non-scaling-stroke"', W = ` stroke-width="${CH.BODY}"`;
    const path = (cls, d, extra) => (d ? `<path class="${cls}" d="${d}"${extra || ""}/>` : "");
    const vmax = Math.max(0, ...v.filter((q) => q != null));
    const d = { wu: "", wd: "", bu: "", bd: "", vu: "", vd: "" };
    for (let i = 0; i < n; i++) {
      if (o[i] == null || h[i] == null || l[i] == null || c[i] == null) continue;
      const up = c[i] >= o[i];
      let y1 = Y(Math.max(o[i], c[i])), y2 = Y(Math.min(o[i], c[i]));
      if (y2 - y1 < CH.MIN_BODY) { const m = (y1 + y2) / 2; y1 = r1(m - CH.MIN_BODY / 2); y2 = r1(m + CH.MIN_BODY / 2); }
      d[up ? "wu" : "wd"] += `M${i} ${Y(h[i])}V${Y(l[i])}`;
      d[up ? "bu" : "bd"] += `M${i} ${y1}V${y2}`;
      if (vmax > 0 && v[i] != null && v[i] > 0) {
        d[up ? "vu" : "vd"] += `M${i} ${CH.H}V${r1(CH.H - Math.min(v[i], vmax) / vmax * CH.VOL)}`;
      }
    }
    const ma = (Array.isArray(s.ma) ? s.ma : []).slice(0, 2).map((a, j) => {
      const vals = arrOf(a);
      if (vals.length !== n) return "";
      let p = "", pen = "M";
      vals.forEach((y, i) => { if (y == null) { pen = "M"; return; } p += `${pen}${i} ${Y(y)}`; pen = "L"; });
      return path(`ch-s${j}`, p, HAIR);
    }).join("");
    return `<svg class="bb-ch" viewBox="-0.5 0 ${n} ${CH.H}" preserveAspectRatio="none" focusable="false">` +
      path("ch-vu", d.vu, W) + path("ch-vd", d.vd, W) +
      path("ch-wu", d.wu, HAIR) + path("ch-wd", d.wd, HAIR) +
      path("ch-bu", d.bu, W) + path("ch-bd", d.bd, W) +
      (ma ? `<svg x="-0.5" y="0" width="${n}" height="${CH.PRICE}" viewBox="-0.5 0 ${n} ${CH.PRICE}" ` +
            `preserveAspectRatio="none">${ma}</svg>` : "") + `</svg>`;
  }
  // What is written on a drawn chart, as markup. A strip along the top says
  // what the chart is: the timeframe (the letter and the word), how many bars
  // it holds and the day it ends on. In the gutter on the right, the price
  // tags. Nothing is written over a candle but the dashed line. `ctx` is
  // { tf, rangeLen }: the list file's timeframe and the rules' range length.
  function overlayHTML(s, r, ctx) {
    const c = obj(ctx), t = timeframeOf(c.tf), m = chartMarks(s, r);
    const n = Array.isArray(obj(s).c) ? s.c.length : 0;
    const tag = (cls, mark, cap) => (mark
      ? `<span class="bb-ax${cls}" style="--y:${mark.at}"><small>${esc(cap)}</small>${esc(fmtPrice(mark.price))}</span>` : "");
    return `<span class="bb-x">` +
        (t ? `<span class="bb-tf"><b>${esc(t.code)}</b>${esc(t.word)}</span>` : "") +
        `<span class="bb-x-n">${n} ${esc(t ? t.unit : "bars")}` +
          `${isDay(obj(s).end) ? ` to ${esc(dayLabel(s.end))}` : ""}</span>` +
        `<span class="bb-x-open">Full chart \u203a</span></span>` +
      (m && m.high ? `<span class="bb-hl" style="--y:${m.high.y}"></span>` : "") +
      (m ? tag(" is-high", m.high, num(c.rangeLen) == null ? "High" : `${c.rangeLen}${countsIn(c.tf).code} high`) +
           tag(" is-last", m.last, "Close") + tag("", m.low, "Low") : "");
  }
  // The chart slot for one row: the chart, linked to the full one, with what
  // is written over it, or a same-size dashed box. The ticker stays the one
  // tab stop and the name.
  function chartHTML(href, s, state, over) {
    const svg = state === "ok" && s ? chartSVG(s) : "";
    return svg
      ? `<a class="bb-chart" href="${esc(href)}" tabindex="-1" aria-hidden="true">${svg}${over || ""}</a>`
      : `<span class="bb-chart is-none" aria-hidden="true"></span>`;
  }
  // What is on every chart, once a page: the timeframe, which line is which
  // (the bars file's own lengths) and the dashed line (the rules' range).
  function legendHTML(smas, tf, rangeLen) {
    const a = Array.isArray(smas) ? smas.filter((x) => num(x) != null).slice(0, 2) : [];
    if (a.length < 2) return "";
    const t = timeframeOf(tf), one = countsIn(tf).one;
    return (t ? `<span class="bb-key"><i class="bb-key-tf" aria-hidden="true">${esc(t.code)}</i>${esc(t.word)} candles</span>` : "") +
      a.map((len, j) => `<span class="bb-key"><i class="bb-key-line s${j}" aria-hidden="true"></i>` +
        `${esc(len)}-${one} average</span>`).join("") +
      (num(rangeLen) != null ? `<span class="bb-key"><i class="bb-key-line is-dash" aria-hidden="true"></i>` +
        `${esc(rangeLen)}-${one} closing high</span>` : "");
  }

  // ── pure: markup ─────────────────────────────────────────────────────────
  // The company's one word (js/sector-label.js); "" where that script or a word is missing.
  const sectorTag = (market, symbol) => (typeof VivekSector === "undefined" ? "" : VivekSector.pill(market, symbol));
  function rowHTML(r, market, params, charts, cstate, tf) {
    const href = chartHref(market, r.symbol, tf);
    const name = cleanName(r.name, r.symbol);
    const s = seriesFor(charts, r);
    // The tiles are the figures at a glance; the same figures in plain words
    // are the strip's tooltip (a tap shows it on a touch screen).
    const said = figures(r, params, market, tf).join(" \u00b7 ");
    return `<article class="bb-row" data-sym="${esc(r.symbol)}">` +
      `<div class="bb-head">` +
        `<a class="bb-sym" href="${esc(href)}">${esc(r.symbol)}</a>` +
        `<span class="bb-id">${sectorTag(market, r.symbol)}<span class="bb-name">${esc(name)}</span></span>` +
        `<span class="bb-price">${num(r.price) == null ? "" : esc((CCY[market] || "$") + fmtPrice(r.price))}</span>` +
        `<button type="button" class="bb-hide" data-hide="${esc(r.symbol)}" ` +
          `title="Hide ${esc(r.symbol)} on this device. It can be put back at the foot of the page.">Not this one</button>` +
      `</div>` +
      chartHTML(href, s, cstate, cstate === "ok" && s ? overlayHTML(s, r, { tf, rangeLen: obj(params).range_len }) : "") +
      `<ul class="bb-stats"${said ? ` title="${esc(said)}"` : ""}>` +
        stats(r, params, market, tf).map(([k, v]) => `<li><span>${esc(k)}</span><b>${esc(v)}</b></li>`).join("") + `</ul>` +
    `</article>`;
  }
  function listHTML(rows, market, params, charts, cstate, tf) {
    return groupBySector(rows).map((g, i) =>
      `<section class="bb-sec" id="bb-sec-${i}">` +
        `<h2 class="bb-sec-h">${esc(g.name)} <span class="bb-sec-n">${g.rows.length}</span></h2>` +
        `<div class="bb-grid">${g.rows.map((r) => rowHTML(r, market, params, charts, cstate, tf)).join("")}</div>` +
      `</section>`).join("");
  }
  // One button a sector, in the order the sections come in (by how many names
  // each holds), each leading to its section. Nothing with under two sectors.
  function jumpHTML(rows) {
    const gs = groupBySector(rows);
    if (gs.length < 2) return "";
    return gs.map((g, i) => `<button type="button" class="bb-chip" data-jump="${i}">${esc(g.name)} ` +
      `<b>${g.rows.length}</b></button>`).join("");
  }
  function hiddenHTML(hidden) {
    const list = hiddenList(hidden);
    if (!list.length) return `<p class="bb-hid-none">Nothing is hidden.</p>`;
    return `<ul class="bb-hid-list">` + list.map((x) =>
      `<li><b>${esc(x.symbol)}</b> <span class="bb-hid-mk">${esc(x.market.toUpperCase())}</span>` +
      `<span class="bb-hid-what">${x.weekly ? "Weekly \u00b7 " : ""}${esc(SETUP_LABEL[x.entry.setup] || "")}` +
      `${melbDay(x.entry.hidden_at) ? ", hidden " + esc(dayLabel(melbDay(x.entry.hidden_at))) : ""}</span>` +
      `<button type="button" class="bb-back" data-back="${esc(x.key)}">Put back</button></li>`).join("") + `</ul>`;
  }
  // ── pure: end ────────────────────────────────────────────────────────────

  const state = { market: "asx", setup: "coiled",
                  tf: "1d",     // which list: "1d" daily, "1wk" weekly
                  data: null, err: null, loading: true,
                  charts: null, chartsStatus: "loading", chartTries: 0, chartTimer: 0,
                  hidden: {}, saved: true,
                  size: "l",    // chart size: "l" two to a row, "xl" one to a row
                  gen: 0,       // load generation: a superseded reply is dropped
                  ctrl: null }; // the running load's AbortController
  const $ = (id) => document.getElementById(id);
  const store = () => { try { return window.localStorage; } catch (_) { return null; } };
  const getSaved = (k) => { try { return localStorage.getItem(k); } catch (_) { return null; } };
  const putSaved = (k, v) => { try { localStorage.setItem(k, v); } catch (_) { /* site data blocked */ } };

  /* ---- data ------------------------------------------------------------ */

  // The market to open on: the one the address names, else the chart's own
  // when "← Best buys" led here, else the one left for a chart, else the last
  // one picked, else ASX. The list (coiled / retest) the same way.
  function marketFromUrl(left) {
    const chart = VivekUtil.fromChart();
    return [new URLSearchParams(location.search).get("m"), chart && chart.get("m"), left, getSaved("bb-market")]
      .find(isMarket) || "asx";
  }
  function setupFromUrl(left) {
    return [new URLSearchParams(location.search).get("set"), left, getSaved("bb-setup")].find(isSetup) || "coiled";
  }
  // Daily or weekly: the address, else the list of the chart whose "← Best
  // buys" led here (a weekly row's link says so, a daily row's says nothing),
  // else the one left for a chart, else the last one picked, else Daily.
  function tfFromUrl(left) {
    const chart = VivekUtil.fromChart();
    const from = chart && chart.get("src") === "bestbuys"
      ? TF_ORDER.find((k) => own(CHART_TF, k) && CHART_TF[k] === chart.get("tf")) || "1d" : null;
    return [new URLSearchParams(location.search).get("tf"), from, left, getSaved(TF_KEY)].find(isTf) || "1d";
  }
  function keepInUrl(key, value) {
    try {
      const u = new URL(location.href);
      u.searchParams.set(key, value);
      history.replaceState(null, "", u);
    } catch (_) { /* the address stays as it was */ }
  }

  async function load(market, tf) {
    // The rows go the moment a load starts; the old load's fetch is aborted,
    // and its generation makes any late reply a no-op, so one market's rows
    // never sit under the other's heading, nor the daily list under Weekly.
    state.gen = (state.gen || 0) + 1;
    const gen = state.gen;
    if (state.ctrl) { try { state.ctrl.abort(); } catch (_) { /* already done */ } }
    const ctrl = typeof AbortController === "function" ? new AbortController() : null;
    state.ctrl = ctrl;
    clearTimeout(state.chartTimer);
    const superseded = () => gen !== state.gen || market !== state.market || tf !== state.tf;
    const opts = () => (ctrl ? { cache: "no-cache", signal: ctrl.signal } : { cache: "no-cache" });
    Object.assign(state, { loading: true, err: null, data: null, charts: null, chartsStatus: "loading", chartTries: 0 });
    render();
    let payload = null;
    try {
      // Scoped to the fetch and the parse. The renderer runs AFTER, outside:
      // a renderer fault must not read as "the list is not there yet".
      const res = await fetchTimeout(listUrl(market, tf), opts());
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      payload = await res.json();
      // A 200 with no results list is a failed read, not a quiet day.
      if (!payload || !Array.isArray(payload.results)) throw new Error("bad payload");
    } catch (err) {
      if (superseded()) return;
      Object.assign(state, { err, data: null, loading: false, chartsStatus: "absent" });
      render();
      return;
    }
    if (superseded()) return;
    state.data = payload;
    state.loading = false;
    render();
    loadCharts(market, tf, gen, opts);   // beside the list, never in its way
  }

  // The bars for the mini charts. Absent or broken = dashed boxes, never an
  // error on the page. A file from another run is read again a few times.
  let rereadFor = "";                            // outside `state`: load() must not reset it
  async function loadCharts(market, tf, gen, opts) {
    const superseded = () => gen !== state.gen || market !== state.market || tf !== state.tf;
    let charts = null, status = "absent";
    try {
      const res = await fetchTimeout(chartsUrl(market, tf), opts());
      if (res.ok) { charts = await res.json(); status = charts && typeof charts === "object" ? "ok" : "absent"; }
    } catch (_) { /* dashed boxes */ }
    if (superseded()) return;
    state.charts = charts;
    state.chartsStatus = status;
    renderList();
    if (status !== "ok" || chartsState(status, charts, state.data) !== "wait") return;
    // Bars from a NEWER run than the list in hand: the list is the old one, so
    // read it again, once for that pair of stamps (it cannot loop).
    const pair = `${market} ${fileTag(tf)} ${obj(state.data).generated_at} ${charts.generated_at}`;
    if (Date.parse(charts.generated_at) > Date.parse(obj(state.data).generated_at) && rereadFor !== pair) {
      rereadFor = pair;
      load(market, tf);
      return;
    }
    if (++state.chartTries < CHART_MAX_TRIES) {
      state.chartTimer = setTimeout(() => { if (!superseded()) loadCharts(market, tf, gen, opts); }, CHART_RETRY_MS);
    }
  }

  /* ---- chrome ---------------------------------------------------------- */

  function renderHead() {
    const title = $("bb-title"), sub = $("bb-sub"), dot = $("bb-dot"), cover = $("bb-cover"), stamp = $("bb-stamp");
    if (state.loading || !state.data) { stamp.textContent = ""; stamp.title = ""; }
    if (state.loading) {
      title.textContent = "BEST BUYS · loading…";
      dot.className = "deck-dot sync";
      sub.textContent = "";                      // never the last market's line under the new button
      cover.textContent = ""; cover.hidden = true;
      return;
    }
    if (!state.data) {
      title.textContent = "BEST BUYS · no list";
      dot.className = "deck-dot is-stale warn";
      sub.textContent = "";
      cover.textContent = ""; cover.hidden = true;
      return;
    }
    const c = countsFor(state.data, state.market, state.hidden);
    const n = c.coiled + c.retest;
    // The weekly list says so in its heading; the daily one reads as it always did.
    title.textContent = `BEST BUYS · ${isWeekly(state.data.timeframe) ? "WEEKLY · " : ""}${n} ${n === 1 ? "name" : "names"}`;
    const cov = coverage(state.data);
    const stale = staleOf(state.data, Date.now());
    dot.className = stale ? "deck-dot is-stale warn" : (cov.partial ? "deck-dot is-partial warn" : "deck-dot is-fresh");
    sub.textContent = [...(stale ? [`⚠ OLD LIST: ${stale}`] : []), cov.line].filter(Boolean).join(" · ");
    cover.textContent = cov.note; cover.hidden = !cov.note;
    stamp.textContent = state.data.generated_at ? `scanned ${fmtMelb(state.data.generated_at)}` : "";
    stamp.classList.toggle("is-old", !!stale);     // the words are in the line below; this one is always in view
    stamp.title = state.data.last_closed_bar ? `last closed bar ${state.data.last_closed_bar}` : "";
  }

  function renderToggle() {
    const c = countsFor(state.data, state.market, state.hidden);
    $("bb-toggle").innerHTML = SETUPS.map(([key, label]) => {
      const on = state.setup === key;
      // No list in hand (loading or failed): a dash, not a real-looking 0.
      return `<button type="button" class="fpill${on ? " is-active" : ""}" data-setup="${esc(key)}" ` +
        `aria-pressed="${on ? "true" : "false"}">${esc(label)} <b>${c[key] == null ? "–" : c[key]}</b></button>`;
    }).join("");
    $("bb-what").textContent = setupSentence(state.setup, state.data && state.data.params,
      state.data && state.data.timeframe);
  }

  // Daily or weekly: the pressed button of the two.
  function renderTf() {
    document.querySelectorAll("#bb-tf [data-tf]").forEach((b) => {
      const on = b.dataset.tf === state.tf;
      b.classList.toggle("is-active", on);
      b.setAttribute("aria-pressed", on ? "true" : "false");
    });
  }

  function renderMarkets() {
    document.querySelectorAll("#bb-market .market-btn").forEach((b) => {
      const on = b.dataset.market === state.market;
      b.classList.toggle("is-active", on);
      b.setAttribute("aria-selected", on ? "true" : "false");
    });
  }

  function emptyHTML() {
    const weekly = isWeekly(state.tf);
    const mk = (weekly ? "weekly " : "") + esc(state.market.toUpperCase());
    if (state.loading) return `<p class="bb-empty">Loading…</p>`;
    if (state.err) {
      if (loadFailKind(state.err) === "missing") {
        return `<p class="bb-empty">No ${mk} list yet. The first one is written after the next close.</p>`;
      }
      return `<p class="bb-empty">Could not load the ${mk} list. This looks like a connection problem, ` +
        `not a missing list.</p><p class="bb-empty">${retryHTML("bb-retry")}</p>`;
    }
    const all = ((state.data && state.data.results) || []).filter((r) => r && r.setup === state.setup).length;
    if (all) return `<p class="bb-empty">Every name on this list is hidden on this device. They are at the foot of the page.</p>`;
    return `<p class="bb-empty">${weekly ? "Nothing fits on weekly candles today." : "Nothing fits today."}</p>`;
  }

  function renderList() {
    const list = $("bb-list");
    const tf = obj(state.data).timeframe, params = obj(obj(state.data).params);
    const rs = (state.data ? rowsFor(state.data.results, state.setup, state.market, state.hidden, tf) : [])
      .map((r) => filed(r, state.market));
    const cstate = chartsState(state.chartsStatus, state.charts, state.data);
    list.innerHTML = rs.length
      ? listHTML(rs, state.market, params, state.charts, cstate, tf) : emptyHTML();
    const retry = $("bb-retry");
    if (retry) retry.addEventListener("click", () => load(state.market, state.tf));
    $("bb-jump").innerHTML = rs.length ? jumpHTML(rs) : "";
    const key = $("bb-legend");
    key.innerHTML = rs.length ? legendHTML(obj(state.charts).smas || [params.sma_fast, params.sma_slow],
      tf, params.range_len) : "";
    key.hidden = !key.innerHTML;
  }

  // The chart size on the list and on its two buttons.
  function renderSize() {
    $("bb-list").classList.toggle("is-xl", state.size === "xl");
    document.querySelectorAll("#bb-size [data-size]").forEach((b) => {
      const on = b.dataset.size === state.size;
      b.classList.toggle("is-active", on);
      b.setAttribute("aria-pressed", on ? "true" : "false");
    });
  }
  // A change that moves every card's height: the card being read stays where it is.
  function keepRowInView(change) {
    const row = [...document.querySelectorAll("#bb-list .bb-row")].find((el) => el.getBoundingClientRect().bottom > 0);
    const before = row ? row.getBoundingClientRect().top : 0;
    change();
    if (row && window.scrollY > 0) window.scrollBy(0, row.getBoundingClientRect().top - before);
  }

  function renderMeaning() {
    const items = meaningItems(state.data, state.market);
    $("bb-meaning").innerHTML = items.length
      ? `<dl>${items.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>`
      : `<p>The list has not loaded, so its settings are not known yet.</p>`;
  }

  function renderHidden() {
    const n = Object.keys(state.hidden).length;
    $("bb-hid-n").textContent = String(n);
    $("bb-hid-body").innerHTML = hiddenHTML(state.hidden);
    $("bb-copy").hidden = !n;
    $("bb-unsaved").hidden = state.saved;
    const box = $("bb-copy-box");                // the fallback box follows the list, or goes
    if (!n) { box.value = ""; box.hidden = true; }
    else if (!box.hidden) box.value = JSON.stringify(state.hidden, null, 2);
  }

  function render() {
    renderHead();
    renderMarkets();
    renderTf();
    renderToggle();
    renderSize();
    renderList();
    renderMeaning();
    renderHidden();
  }

  /* ---- hiding ---------------------------------------------------------- */

  // The page view always follows the tap; whether the browser kept it is said
  // in one line at the foot when it did not.
  function setHidden(next) {
    state.hidden = next;
    const s = store();
    state.saved = !!s && writeHidden(s, next);
    renderHead();
    renderToggle();
    renderList();
    renderHidden();
  }

  async function copyHidden(btn) {
    const text = JSON.stringify(state.hidden, null, 2);
    let done = false;
    try { await navigator.clipboard.writeText(text); done = true; } catch (_) { /* no clipboard: show it */ }
    const box = $("bb-copy-box");
    if (!done) { box.value = text; box.hidden = false; box.focus(); box.select(); }
    else { box.value = ""; box.hidden = true; }
    btn.textContent = done ? "Copied" : "Select and copy the text below";
    setTimeout(() => { btn.textContent = "Copy the list"; }, 2500);
  }

  /* ---- wiring ---------------------------------------------------------- */

  function init() {
    // Back from a chart (js/util.js): the list he was on, and the place on it.
    const back = VivekUtil.keepPlace({ list: "#bb-list",
      view: () => ({ market: state.market, setup: state.setup, tf: state.tf }) }) || {};
    state.market = marketFromUrl(back.market);
    state.setup = setupFromUrl(back.setup);
    state.tf = tfFromUrl(back.tf);
    putSaved("bb-market", state.market);
    putSaved("bb-setup", state.setup);
    putSaved(TF_KEY, state.tf);
    const s = store();
    state.hidden = s ? readHidden(s) : {};
    state.size = [getSaved(SIZE_KEY)].find(isSize) || "l";

    $("bb-market").addEventListener("click", (e) => {
      const b = e.target.closest(".market-btn");
      if (!b || b.dataset.market === state.market || !isMarket(b.dataset.market)) return;
      state.market = b.dataset.market;
      putSaved("bb-market", state.market);
      keepInUrl("m", state.market);
      load(state.market, state.tf);
    });
    $("bb-tf").addEventListener("click", (e) => {
      const b = e.target.closest("[data-tf]");
      if (!b || b.dataset.tf === state.tf || !isTf(b.dataset.tf)) return;
      state.tf = b.dataset.tf;
      putSaved(TF_KEY, state.tf);
      keepInUrl("tf", state.tf);
      load(state.market, state.tf);
    });
    $("bb-toggle").addEventListener("click", (e) => {
      const b = e.target.closest("[data-setup]");
      if (!b || b.dataset.setup === state.setup || !isSetup(b.dataset.setup)) return;
      state.setup = b.dataset.setup;
      putSaved("bb-setup", state.setup);
      keepInUrl("set", state.setup);
      renderToggle();
      renderList();
    });
    $("bb-size").addEventListener("click", (e) => {
      const b = e.target.closest("[data-size]");
      if (!b || b.dataset.size === state.size || !isSize(b.dataset.size)) return;
      state.size = b.dataset.size;
      putSaved(SIZE_KEY, state.size);
      keepRowInView(renderSize);
    });
    $("bb-jump").addEventListener("click", (e) => {
      const b = e.target.closest("[data-jump]");
      const sec = b && document.getElementById(`bb-sec-${b.dataset.jump}`);
      if (!sec) return;
      // Land under the site header, which stays on screen and is one or two
      // rows tall by width: measured at the tap, never a typed height.
      const bar = document.querySelector(".topbar");
      const stuck = bar && /sticky|fixed/.test(getComputedStyle(bar).position) ? bar.getBoundingClientRect().bottom : 0;
      sec.style.scrollMarginTop = `${Math.round(Math.max(0, stuck)) + 16}px`;
      const calm = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      sec.scrollIntoView({ behavior: calm ? "auto" : "smooth", block: "start" });
    });
    $("bb-list").addEventListener("click", (e) => {
      const b = e.target.closest("[data-hide]");
      if (!b || !state.data) return;
      const row = state.data.results.find((r) => r && r.symbol === b.dataset.hide && r.setup === state.setup) ||
        state.data.results.find((r) => r && r.symbol === b.dataset.hide);
      if (row) setHidden(withHidden(state.hidden, state.market, row, new Date().toISOString(), state.data.timeframe));
    });
    $("bb-hid-body").addEventListener("click", (e) => {
      const b = e.target.closest("[data-back]");
      if (b) setHidden(withoutHidden(state.hidden, b.dataset.back));
    });
    $("bb-copy").addEventListener("click", (e) => copyHidden(e.currentTarget));
    // The words can land after the list (a first visit): the sections read them too (filed).
    if (typeof VivekSector !== "undefined") {
      VivekSector.load().then((moved) => { if (moved && state.data) renderList(); });
    }
    load(state.market, state.tf);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
