# Vivek 5.0 — FRONTEND.md

How the static frontend (`public/`) is put together: the deck architecture,
the breakpoint scale, the cache layers, and the
conventions every page follows. Read this before touching the UI — it is the
map that keeps the pages consistent. (Added 2026-07-24 as UI backlog #100;
refreshed 2026-10-14, REFINE200 #100: the ★ My Names page, the stars, the AI BOT
page and the manual "Me" journal are gone — the journal shows the bot book only.)

Companion docs: `CLAUDE.md` (project-wide rules), `docs/archive/UI_BACKLOG.md` (the 100-item
UI programme this file closes out).

---

## The stack

Vanilla JS + CSS, no framework, no build step. Every page is a hand-written
`.html` file in `public/` that loads shared scripts and one page script. Served
static by Cloudflare Pages; the only server code is the Pages Functions in
`functions/api/*` (a separate Workers runtime — see CLAUDE.md).

```
public/
  index.html          the dashboard (the scanner "deck"), incl. the ⚡ Ignition panel
  chart.html          per-ticker chart (lightweight-charts; js/chart-indicators.js
                      holds the pure indicator maths and loads first)
  journal.html        Claude's paper book — the one track record (bot book only)
  phasemap*.html      PhaseMap lens + insights + key/legend
  specs.html          Specs lens
  momentum.html       MOMENTUM lens (report-only)
  best-buys.html      BEST BUYS watchlist (report-only; two chart shapes, by sector)
  alerts.html         multi-lens alignment history (a rolling window)
  sectors.html        NEWS & markets (movers, calendar)
  system.html         SYSTEM: the bot's rulebook + backtest evidence
  about.html          HOW IT WORKS
  404.html · offline.html   not-found page · the service worker's offline fallback
  _headers            Cloudflare cache/security headers (?v= assets immutable)
  css/                styles.css (tokens + dashboard) + per-page sheets
  js/                 shared modules + one script per page
  data/               JSON published by the Actions pipeline
  version.json        deploy stamp (skew detection)
```

---

## Deck architecture (the dashboard)

The dashboard is a "command deck": one dense control surface, then the list.
Top to bottom:

- **City clocks on every page** (owner, 2026-12-16): each page's header holds
  the `#microclock` box in its own markup and loads `js/clocks.js` (the one
  painter) straight after `</header>`, not deferred, so the times are there on
  the first frame. Hidden under 960px, as on the deck: there the script
  builds and paints nothing, and it paints the moment the window widens. The chart
  page has its own header and no clocks.
- **Deck header** (`.topbar.deck-top`) — brand · market switch · nav · clocks
  (Melbourne, Tokyo, London, New York, one line each in session order,
  HH:MM, repainted once a minute; London and Tokyo added 2026-12-15,
  owner; weekday and date in the tooltip, which a tap on a touch screen
  shows one city per line) · actions. Solid
  background, no backdrop blur; on phones two rows (brand + actions, then the
  market switch) (UI100, 2026-10-20). The SAME header structure is now on every page (backlog #87): brand,
  the nav-pills mount, and a right-aligned `.deck-top-right` group. `js/nav.js`
  injects the nav into `#site-nav` and appends the shared footer — it is the one
  shared header/footer include.
- **Deck** (`.deck`) — status line (freshness; the coverage pill shows only
  when degraded) + click-to-filter **pills** (`.fpill`: ⚡ Ignition (first, on
  the crypto/ASX/NASDAQ decks), ⨂ Multi-lens, ◎ At level) + the quiet ⊘ products
  toggle + the one-line book summary. The A+/A shortcut pills and the top pick
  went with UI100 (the toolbar carries the grade counts); each pill is a filter
  toggle carrying `aria-pressed`.
- **Toolbar** (`.toolbar`) — one sticky line: grade tabs (A+/A/WATCH, counted
  on the side showing — Longs by default — and on the sector when one is picked), the
  Sector button and its menu, VIVEK filter chips (each number is the
  rows it leaves with the other buttons as they stand), and a cycling sort. Pins under the header
  and slims on scroll.
- **Rows** (`#results`) — one `.row-wrap` per result: grade group, ticker,
  direction arrow, sparkline, price, R:R, confluence chips, the SMA-proxy chip,
  the sector word (next section) and the market cap (with its date when over 30 days old). Under the price an A+
  or A long the scan could judge carries its chance of making money, "55% win"
  (`.rodds`: to the nearest 5, one plain style, never a colour); the opened row
  says the rest (`.vk-odds`) and ODDS sorts by it. The key to it is one line
  between the toolbar and the list (`#odds-key` in index.html, a `<details>`
  with no script): "45% win = 45 of 100 trades like it make money in 28 days",
  with what past trades did behind a tap (2026-12-25). Rows are keyboard-operable
  (`role=button`, `tabindex=0`, `aria-expanded`, Enter/Space to expand). Grade
  is always the letter and direction always an arrow shape (▲/▼) — never colour
  alone (backlog #95). Large lists window at 300 rows (`state._showAll`).

`app.js` is the dashboard controller: SWR paint, filtering, sort, rows, search,
the deck pills, live clocks. The deck reads the position cap from
`data/bot_rules.json`. Once idle it fetches the plans behind the rows
(`<market>_vivek_detail.json`, again after a market switch) and the other markets'
lists; the search files are fetched when the search box gets the focus. On Data
Saver none of this is fetched ahead. On nav pages `nav.js`'s `window.VivekBook` is the one shared
read of the bot book + rules: app.js reads through it with
`{fresh:true}` on its own refresh; chart.js (no nav.js) keeps its own.

An ASX or NASDAQ chart on the VIVEK or Momentum route asks for its daily and
hourly prices in `boot()` (`startStockPrices`), beside the scan file. `yahooBars`
hands each early reply to the first reader of that address, once, and drops an
unread one after 20 seconds. PhaseMap and Ignition links start only the hourly
prices. Crypto waits for its scan row, which names the venue.

---

## The sector word (every page, 2027-01-01)

One word beside each ticker says what the company does: GOLD, COPPER, FINANCIALS. Owner: "We need
each ticker to state which SECTOR it belongs to". `js/sector-label.js` (`window.VivekSector`) is the
one reader of `data/sector_labels.json`; how the words are chosen and kept is in CLAUDE.md ("The
sector word"). It is display only, one quiet grey (`.badge.sector`, the market-cap pill's twin) and
never on a coin.

- **Where it sits:** the deck, after the market cap on a PC (before it from 681 to 759px, so the
  cap is what gives way) and first on the chip line on a phone, or beside the ticker on a row with
  no chips (a dimmed fund), which so grows a line only where the word finds no room there: beside HELD
  or SECTOR 6/6, or a long word on a phone under 375px; the journal's four lists and the
  quiet trades, after the market; the chart's header, after the ticker, on a small row of its own
  under 680px; PhaseMap, on the company line, or beside the ticker in COMPACT and under it on a
  phone; Specs, Momentum, Ignition, Best buys, Alerts, both searches and the NEWS movers, beside the
  ticker or the name. PhaseMap's multi-lens strip has it in each name's tooltip
  only: on a phone it fits its names to the pixel.
- **Filter (the deck only):** a tap on the word, or the toolbar's Sector menu, sets `state.vkSector`;
  the same word again, or "All sectors", clears it. `filterRows` applies it first, so the list, every
  chip's number, Multi-lens and At level follow; the three grade tabs and the list's heading count it
  too, its funds included (PROPERTY, FUND and ETF are nearly all funds). It travels in a saved view,
  in the way back from a chart and in `?sec=GOLD`; it is not in `gbs:prefs` and a market switch clears
  it. The row whose word was tapped stays under the finger both ways, where the page that is left is
  long enough to hold it there.
- **The menu** is a popover, A to Z, each word with the rows it would leave on the three tabs: arrow
  keys, Enter and Escape stay inside it; a scroll, a press outside and the bar's other menus shut it.
  Longer than the screen, it is cut through the middle of a line, because an iPhone draws no
  scrollbar, and a press opens it on "All sectors", the way out, whatever word is on. Opening it may
  lift the page to make room, no further than the toolbar's pin; where it did, a press on a line
  within 0.4 s is the second half of a double tap and picks nothing. On a phone the control just
  pressed, this button or a filter, stays in sight on the strip, whatever else is on
  (`_justPressed`). A pick shows the list from its first line. A word with no
  row on the tab showing opens the first tab that has one, under the line that says so (`tabView`);
  pressed off on a row there, that tab stays (`state._stay`, never saved).
- **The SECTOR sort** groups by the word. The opened row names the other metals ("Zinc, also silver
  and lead"), and so does the tooltip.
- **Not the same thing:** the row's "MATERIALS 6/6" chip (the bot already holds its six there; on a
  phone it says SECTOR 6/6, as it did everywhere until the word came) and the journal's "Open trades by
  industry" count the bot's own eleven groups, where gold and copper are both materials.
- A new page that lists tickers prints `VivekSector.pill(market, symbol)` beside each, guarded.

---

## Best buys (the watchlist page, 2026-12-26)

`best-buys.html` + `js/best-buys.js` + `css/best-buys.css`: a report-only
watchlist of the two chart shapes the owner picks by eye, ASX and NASDAQ.
His two blind chart tests showed no edge in them, and the page says so in a
line that is always on screen. Nothing on it ranks.

- **Data:** `data/best_buys/<market>.json` (rows, `params`, `summary`) and
  `data/best_buys/<market>_charts.json` (bars for the mini charts, keyed by
  the row's `yf`), written by `scanner/best_buys/run.py`; the weekly list's
  pair is `<market>_weekly.json` and `<market>_weekly_charts.json` (`FILE_TAG`,
  held to the run's own table by `tests/test_best_buys_weekly.py`). The list paints
  first; the bars are fetched beside it. A chart is drawn only when the bars
  file's `generated_at` is the list's own string and the row's bars `end` on
  its `last_bar`; otherwise a dashed box holds the place (a bars file from
  another run is read up to four times in all, 30 seconds apart; when the bars are the newer of the two, the list is read again once).
- **Order:** sectors by how many rows they hold in the chosen list (ties by
  name, "No sector listed" last), rows by ticker. They are the exchange's eleven; a row the file has
  no sector for (about one NASDAQ name in five) is filed under its own word's (`filed`, 2027-01-01). No score, no sort control,
  no colour on a row; green and red are inside the candles only.
- **Words:** every rule number in a sentence or a figure is read from the
  file's `params` (`setupSentence`, `figures`, `meaningItems`); none is typed
  in the script, so a rule moved in `scanner/config.py` moves the page with
  the next scan.
- **Kept on the device:** `bb-market`, `bb-setup`, `bb-tf` (`?m=`, `?set=`
  and `?tf=` win) and `bb-hidden`, the "Not this one" list: an object keyed
  `<market>:<TICKER>` (a weekly entry `<market>:<TICKER>:w`, with
  `timeframe: "1wk"` inside it) holding the list it was on, when, its bar,
  price and the rule figures. A hidden ticker is off both lists of its market
  ON THAT TIMEFRAME until "Put back" (the fold at the foot, which also copies
  the stored JSON and marks a weekly entry "Weekly"). A browser that will not
  save still hides for the page view and says so.
- **Daily or weekly (owner, 2026-12-29: "toggle between a weekly and
  daily"):** `#bb-tf`, two static buttons before the list pills, in
  `TF_ORDER`'s order and named from `TIMEFRAMES` (the table behind the badge on
  a chart). `state.tf` picks the pair of files (`listUrl`, `chartsUrl`); a
  reply is dropped unless it is for the market AND the timeframe still on
  screen, and the one re-read a pair of stamps gets is counted per timeframe.
  Which list opens: the address's `tf`, else the chart the reader came back
  from (its link's `tf=1W` means Weekly, none means Daily), else the view left
  for a chart, else `bb-tf`, else Daily (`tfFromUrl`). Every word that counts
  bars takes its unit from the FILE's own `timeframe` through `countsIn` (weeks
  on `1wk`; anything the table does not hold reads as daily): the list's
  sentence, the six tiles, their tooltips, the fold, the legend, the "60W
  high" tag and the heading ("BEST BUYS · WEEKLY · N names"). The coverage
  line under the switches says "weekly bars to <day>" and ends "the week so
  far" while the file's `week_closed` is false. "Traded a day" is a day's on both. With no
  weekly file yet the page says "No weekly ASX list yet." and keeps the switch.
  **The switch never moves when it is pressed:** the title (the "scanned" stamp
  on a line of its own under 680px) and the standing note are all that sits
  above it, and what is said about the list in hand (its sentence, the coverage
  line, the note on names with no prices) comes after it, because a press
  empties those until the other list lands. A line that can be empty, or wrap
  differently from one list to the next, goes below the switches. So that an old
  list is still seen at a glance, its "scanned" stamp beside the title is amber
  (`.bb-stamp.is-old`); the words are in the coverage line.
- **Charts:** a row links to `chart.html?s=<ticker>&m=<market>&src=bestbuys`
  (the bare ticker; chart.js adds `.AX`), and a weekly row's link ends
  `&tf=1W`: chart.js opens on the timeframe `tf` names when the chart has it
  (any letter case), else on its default as before (`askedTF`). It goes after
  `src` because the list keeps its place by the link up to `src`
  (`VivekUtil.keepPlace`). A chart that was asked for a timeframe opens on that
  one's newest 130 candles, the rest a drag away (`askedView`); one that was not
  opens on everything it holds, as every other chart on the site does. The < >
  step carries `tf` on, and the Share link hands over the timeframe on screen.
  A name
  PhaseMap knows and the deck does not is drawn from PhaseMap's saved 220 days;
  asked for weeks, `pmOnlyFallback` reads the live history first (the saved
  file is 46 weekly candles, half of what the card shows) and falls back to the
  saved one. `src=bestbuys` gives the chart its
  "← Best buys" link (`SRC_BACK_MAP`) and the < > step the list that was on
  screen (`VivekUtil.keepPlace` / `keptList`). A name with no scan row draws
  as a plain chart (PhaseMap's saved candles, else live history).
- **What a chart says it is (owner, 2026-12-29: "I want the charts to be
  bigger before even clicking and I want to know if I'm looking at a D or W
  chart too"):** two cards to a row on a desktop and one on a phone, the chart
  264px tall (212px on a phone; it was 118 and 104). "Extra large" (`#bb-size`,
  kept on the device as `bb-size`) puts one to a row at 440px (320px). A strip
  along the top of every drawn chart gives the timeframe as a letter and a
  word, read from the list file's own `timeframe` through `TIMEFRAMES` (`1d` =
  D, Daily; one the table does not hold gets no badge, never a guess), then how
  many bars the chart holds and the day it ends on. A gutter on the right
  holds three price tags (the row's closing high, the last close, the window's
  low), placed by `chartMarks` on the candles' own scale (`chartScale`,
  `chartY`: a tag that would sit on the one above is moved down, a price off
  the pane has none), and a dashed line marks the closing high. All of it is
  HTML over the SVG (`overlayHTML`); the SVG still holds no text. Under the
  chart the figures are six tiles (`stats`; the plain sentences of `figures`
  are the strip's tooltip), six to a line or three, never four and two. One
  button a sector (`jumpHTML`, `#bb-jump`) leads to its section, in the
  sections' own order. Every card carries the same ink: a tag, a line or a
  tile marks a level and rates nothing.
- **Nav:** a desktop pill after MOMENTUM; on a phone it is in the MORE sheet
  (`OFF_TAB` in nav.js), because the bottom bar holds five.
- **Tests:** `test/best_buys.test.js` runs the script's pure block on the
  fixtures under `test/e2e/fixtures/data/best_buys/` (ASX daily, NASDAQ daily
  and ASX weekly: `asx_weekly.json` and its bars were cut by the real run over
  the stored ASX history, their dates moved to the daily fixture's); the
  browser smoke test has a block for the page, the switch included, and it is
  on the 320px, clocks and 360/390/430 lists.

---

## Breakpoint scale

Design desktop-first; the responsive tiers narrow it. The load-bearing tiers:

| max-width | what changes |
|-----------|--------------|
| 1760 / 1600 | wide-desktop grid reflows (stat/section columns) |
| 1200 / 880  | stats collapse to 2-up, then 1-up |
| 768 / 680   | tablet: nav + toolbar tighten |
| 600 / 560   | **the phone tier** — the big one: single-column, bottom-tab nav, cards instead of tables, full-bleed chart, controls to thumb-reach |

Above 680px the nav pills take their own header row (per-header width bands);
at ≤680px they are hidden and the bottom tab bar owns navigation. Two hard test
widths are gated in CI: **390px** (modern phone) and **320px**
(the narrowest supported). `test/e2e/smoke.e2e.js` fails on any horizontal
overflow at 320px across index/phasemap/specs/journal; the screenshot
matrix (`screenshots.e2e.js`) shoots 360/390/430. Any new component MUST hold
320px with no page overflow — tables scroll inside `.jr-table-wrap`/equivalent,
they don't stretch the page.

---

## Cache layers

Four cooperating layers keep paint instant without ever serving stale trades:

1. **`js/cache.js` (`window.GBSCache`)** — the SWR scan cache (unit-tested in
   `test/cache.test.js`, backlog #97). `set/get` is a 5-min TTL full cache;
   `getStale` returns an EXPIRED payload so a cold load paints the last scan
   instantly while the fresh fetch runs; `setHead/getHead` is a slim always-
   written entry (stats + first 60 rows, heavy per-row fields stripped) so a
   market whose full payload tops the **500KB cap** still paints. The 500KB cap
   is a safety rail on the shared localStorage quota and is never raised.
2. **`sessFetch` (app.js)** — per-session `sessionStorage` cache for small
   side files (backtests, market caps) so a tab revisit doesn't refetch. The sector words keep
   their last good copy in localStorage (`gbs:sector-labels`, about 36 KB) and are asked for again
   on every page view.
3. **Slim head-cache key** — `gbs:cache:head:` vs the full `gbs:cache:`; head
   payloads are marked `_head`, shown only under the "updating…" flag, and NEVER
   enter `state.cache`.
4. **`sw.js`** — the service worker: network-first for `data/` + HTML (fresh
   data always wins; data keyed by PATH with the query dropped, `/data/` capped at
   40 entries), cache-first for `?v=` assets (immutable — every edit bumps `?v=`;
   older `?v=` copies are evicted; a file whose first line names another version
   is passed on, never kept), never caches `/api/`. App-shell precached on
   install. Bump its `CACHE` name (`vivek5-v16` since 2026-12-25) on a scheme
   change. `public/_headers` serves `/js /css /vendor /fonts` immutable for a
   year, so a missed `?v=` bump pins the old file.

**While a deploy lands** (up to half a minute) Cloudflare answers from the old
site and the new one at once, so a new page can be handed an old script under its
new `?v=`. `js/telemetry.js` notices (each file's first line says which one it
is), asks again until the site has the right one, and the page loads again by
itself. The story, and why the year-long cache stays, is in `public/_headers`.

---

## Conventions

- **Versioning** — every edit to a `public/js/*.js` or `public/css/*.css` bumps
  its `?v=N` in EVERY referencing HTML page and in its own first line, which is
  the same address: `/* js/journal.js?v=123 */`. Replace the one string over
  `public/`, then restamp `version.json` (`tests/test_version_stamp.py` prints
  it). Read the numbers from the HTML, not from docs. `sw.js` cache-firsts on the
  `?v=` so a stale asset can't linger.
- **Design tokens** — colours/spacing live in `styles.css :root`
  (`--bg/panel/text/muted/green/red/blue/…`). Never hardcode a hex that a token
  covers. TEXT uses the `-ink` twins (`--blue-ink`, `--red-ink`,
  `--purple-ink`): the base blue/red/purple fail AA as text (2026-10-13 UI
  review); fills and borders stay on the base tokens. A CI gate (`test/contrast.test.js`, #96) holds text tokens to WCAG AA
  (≥4.5:1) and accent/UI colours to ≥3:1 on the dark surfaces.
- **Timestamps** — Melbourne on screen, market-local/UTC in the tooltip
  (`PM.fmtMelb`). Relative times ("4h ago") for logs, full time in the tooltip.
- **Tooltips on touch** — a screen with no hover never shows a `title`, so
  `nav.js tipPop()` shows a tapped title in `#tip-pop` (not on links, buttons
  or other controls). It wraps as one paragraph. An element that needs its
  line breaks opts in with `data-tip-lines`: the header clocks, one city per
  line, and Ignition's coil rows, one field per line (~200px on a 390x664
  phone; measure a new field there first). Not every title: kept breaks made
  Ignition's caveat note ~200px taller, off the bottom of a short touch
  screen (2026-12-15). `test/header_clocks.test.js` holds the list. The popover
  is measured at the screen's left edge before it is placed: a fixed box
  with no width shrinks to the room right of its left edge, so measured
  where the last one sat it came out narrow and tall and landed off its
  margin or on the wrong side of the element.
- **Accessibility** — one universal `:focus-visible` ring (green + halo);
  toggles carry `aria-pressed`, disclosures `aria-expanded`;
  `prefers-reduced-motion` zeroes ALL animation/transition durations.
- **UX top-10 (2026-07-26)** — CLS pass (space reserved pre-data + metric-
  matched font fallbacks; lighthouse gate at <0.50), the status lamp
  (`status.js`, fed by `/api/health`), first-visit onboarding (`gbs:onboarded`),
  proportional plan axis in row detail, intent prefetch +
  view transitions + scroll restore (nav.js/app.js), chart mobile control
  sheet. (The ★ arm/trigger notifications went with the stars, 2026-09-21.)
- **Screenshot-diff fixtures** — `test/e2e/fixtures/data/` freezes all /data/
  requests during the diff so live scan commits can't drift the shots.
- **Telemetry** (`js/telemetry.js`, #99) — loaded first in `<head>` on every
  page: a `window.onerror`/`unhandledrejection` beacon (ring buffer +
  `window.__gbsErrors()`), plus `version.json` skew detection (offers a refresh
  when a new deploy lands while a tab is open; the SW `controllerchange` is the
  same signal), plus the check above for a file from the wrong side of a deploy.
- **Shared chrome** — `nav.js` owns the nav strip and the footer include; don't
  hand-roll either. The brand block is uniform across pages.
- **The sector word** — `js/sector-label.js` (`VivekSector`, straight after util.js) is the one
  reader of `data/sector_labels.json`; see "The sector word" above. Guard every call: while a
  deploy lands the script can be a 404, and a bare one drew no rows at all.
- **Shared helpers** — `js/util.js` (`VivekUtil`, loaded non-deferred before
  the first script that uses it) holds the one null-last comparator
  (`cmpNullLast`) and the one timed fetch: `fetch(url, VivekUtil.timedInit(opts,
  ms))` composes the caller's AbortSignal with the deadline. Don't copy either
  into a page script (`test/shared_util.test.js`). It also knows when a login
  page answered SCAN or the emergency close instead of the endpoint
  (`loginAnswered`, and `loginLink` for the "Log in" link the three callers
  show; `test/login_link.test.js`). And it keeps the reader's place between a
  list and a chart: `keepPlace()` once per list page, `keptList()` on the chart
  (`test/keep_place.test.js`). Chart colours are
  `CHART_TOKENS` entries mirrored 1:1 from `styles.css` `--chart-*`
  (`test/chart_tokens.test.js`).

---

## Testing gates (what CI runs on every push — `test.yml`)

- **JS unit** — every `test/*.test.js` (each needs its own step in test.yml —
  a test enforces it): the SWR cache, design-token contrast, escaping, the
  journal money maths, the status lamp, the Ignition panel, the Functions and
  more; most slice the SHIPPED functions out of `public/js` and run them.
  `node --check` on every shipped script; Functions are checked as modules.
- **E2E** (Playwright) — `smoke.e2e.js` walks the daily flows (deck paint, pill
  filter, row expand, sort, specs, phasemap) desktop + 390px + a 320px
  overflow sweep on the fixture data set, failing on any uncaught page error;
  `screenshots.e2e.js` shoots the 360/390/430 matrix; `screenshot-diff.e2e.js`
  compares four views against cached baselines with the page clock frozen;
  `lighthouse.e2e.js` is a regression tripwire (CLS 0.5 + a 1.7 MB transfer
  budget on a staged fixture root, loaded with `?lite=1`).

Local: serve `public/` on a static server and point Playwright at the pre-
installed chromium (`PW_CHROMIUM` / `CHROME_PATH`). Canvas-heavy pages (chart)
time out on screenshots — verify them via DOM checks, not screenshots.

---

## UX-20 additions (2026-07-26)

- **⌘K palette** (`nav.js`) — every nav page gets Ctrl/Cmd-K: commands (pages,
  markets, page-registered actions via `window.GBSPalette.register`) + a
  cross-market setup search indexed lazily from the slim `*_prices.json`
  files. The mobile MORE sheet's SEARCH row opens the same overlay.
- **Chart page** (`chart.js`) — 🔔 tap-to-set price alerts (one-shot, stored in
  `gbs:palerts:<market>:<sym>`; the dashboard re-checks the store on every
  scan), ▶ REPLAY bar-by-bar scrubber, ⚖ VS relative-strength overlay (rebased
  dashed line, persisted per market), and session/weekend shading (hidden-scale
  histogram under the flash bands).
- **Journal** — written in plain words for a first-time reader since 2026-12-25
  (what binds new text there: CLAUDE.md, Frontend rules). Top to bottom: one line on
  what it is and a fold with the words explained; the open trades' total beside the
  whole account; the open trades (five plain columns; one switch, `gbs:jr-detail`,
  adds the rest to both lists and puts the results in R); quiet trades; more numbers; the results, for all
  trades or one set of rules (named by its start date, `js/util.js` `RULE_SETS`),
  the sets side by side, the bot against closes by hand, the closed list, how the
  rules were tested; how the money works and the account added up.
  Also: calendar week review with ‹ › paging, the R-distribution
  histogram, and per-row 📤 trade-card PNG export (canvas). Since 2026-12-22 the
  week review, R distribution and Exit quality read the rules' closes only; one
  line above them counts the hand closes. (Since 2026-09-21
  the journal is the bot book only; since 2026-10-14 its close buttons sit in
  collapsed "Emergency close" folds — the owner no longer closes by hand; since
  2026-12-25 each has a password box beside it (`.close-pass`): typed for every
  press, checked by `/api/close`, and Enter in it does nothing. A close is booked
  at the book's last price, not the page's; the quiet trades' strip is painted again
  with the page's refresh, every 3 minutes and at once when the page comes back in
  front, unless it is in use.)
- **Dashboard** — per-setup position sizing in the row detail (shares the
  chart's `gbs:mysize-*` store), row density modes (`body.density-compact`),
  SECTOR in the sort cycle (grouped headers; ODDS joined it on 2026-12-25), and a ⚠ partial-scan pill when
  a payload's universe reads far below the market's typical size.
- **PWA round 2** — manifest shortcuts + dedicated maskable icons,
  `offline.html` as the SW's navigation last-resort (precached).
- **NOT done: splitting `app.js` into lazy modules** (chart.js's pure
  indicator maths did move to `js/chart-indicators.js`, REFINE200 #96). Deliberate: the detail
  builders share ~20 closures with the main IIFE, and the intent (don't pay
  for unused work) is already served by lazy detail render, row windowing,
  `?lite=1`, SWR + head-start fetch. Revisit only with a build step.

## Universe resilience (2026-07-26)

`scanner/universe.py` retries directory fetches (3x, backoff) and snapshots
every successful full fetch to `data/universe_cache/<market>.json` (committed
by scan.yml/crypto_bot.yml). A failed fetch falls back to the last-good
snapshot BEFORE the bundled CSV — after a Saturday ASX scan silently ran on
93 names when asx.com.au flaked. The ASX cache + `data_universe/asx_tickers.csv`
were seeded from a mirror of the official directory (2,212 names, GICS
sectors); every successful live fetch replaces the cache, the CSV stays as it
was seeded. The dashboard's ⚠ partial-scan pill is the client-side tripwire.
