# Best buys tab: the brief (26 Dec 2026)

Build a new REPORT-ONLY lens and tab called "Best buys": a watchlist of the chart setups Viv likes, grouped by
sector. Follow CLAUDE.md's project rules (config first, version bumps, tests, PR then rebase-merge).

## Why
Viv sat two blind chart tests on 26 Dec 2026 (`docs/DECISIONS_2026-10-14.md`, "the blind chart test" and "test two").
His eye showed no proven edge (a hint, then no edge shown), so this tab is never worded, coloured or shown as an edge,
and nothing in the trade path reads it (fence it like Ignition and Momentum; `tests/test_ignition_fences.py` is the
model). It is a watchlist tool. His words: "if we have a dedicated scanning section to show me these types of setups
one I could manage my watchlist much better so I could group the charts sectors".

## The pattern, from his own answers
Across 420 test charts, his "Best" picks against his passes: price about 4% above its 20-day average (passes 4.5%
below), up about 4% over five days, in the upper part of the 60-day range (72% against 36%), RSI about 60 (against
42), a slightly tighter daily range. He confirmed: strength first, tightness as a bonus.

Draft rules on daily bars, which he judged on 34 live charts:

- Liquidity: 20-day average turnover at least A$300k (ASX) or US$3M (NASDAQ); at most one zero-volume day in 20.
- Strong: close above the 50-day simple average and at or above 0.99 x the 20-day; position in the 60-day high-low
  range at least 0.55; RSI(14) from 48 to 72. The coiled half also needs close above the 20-day and a five-day change
  above -1%.
- **Still coiled:** last 60-day closing high more than 10 bars ago; close at least 2% under it; 14-day ATR% in the
  lower half of its own history; EMA 9/26/43 within 6% of price of each other.
- **Broke and retesting:** a 60-day closing high 1 to 10 bars ago; close now 1% to 9% under it.

## His marks
- Still coiled: 10 of 10 yes. Ship as drafted.
- Broke and retesting: 13 of 24 yes over two batches (3 of 10, then 10 of 14). The second batch ran on purpose from 0%
  to 21% above the 50-day average, and he said yes to the two most extended. Reasons on his noes: too extended x4, too
  choppy x3, not tight enough x2, pullback too deep x1, one unexplained.
- No single number separates his yes from his no on the retest half (distance above the 50-day, EMA spread, size of
  the run-up, ATR% and a choppiness ratio were tried). So add no "extended" cap. Ship the retest half as drafted and
  let him prune.

## What he asked for
1. A dedicated tab for ASX and NASDAQ.
2. A toggle between "Still coiled" and "Broke and retesting".
3. Grouped by sector, sectors ordered by how many setups each has.
4. Plain words on screen (CLAUDE.md, "Frontend rules").

Also: a "Not this one" button on each row that hides it on his device (localStorage only; journal stars and KV sync
are removed features and stay removed). If cheap, keep the hidden tickers with their numbers for a later pass.

## Notes for the build
- Thresholds in `scanner/config.py` first. Completed bars only; the one fetch path and `config.BAR_FINAL`.
- The draft ran on the roughly 1,100 names with stored PhaseMap chart files (about 220 daily bars each) and found 36
  ASX and 51 NASDAQ names on 26 Dec. Momentum (`scanner/momentum/`, `momentum.yml`) is the closest model for a lens
  that downloads its own bars over the whole list, one market a run after its close, with its own page.
- Sectors: `data/sector_map.json` (keys like `asx:LNW`), fallback `data/universe_cache/<market>.json` `items`; bucket
  with the bot's GICS-11 map so groups match the rest of the site.
- Each row links to the chart page; a mini chart a row (Ignition's `thumbs.py` sidecar) with candles, the 20- and
  50-day averages and volume matches how he judged them.
- A new `test/*.test.js` needs its own step in `test.yml`; add the tab to the nav on every page.
- Done: lens, workflow and page live on main, fenced from the trade path by test, sectors ranked by count, the toggle
  and the hide button working, and Viv has looked at the live tab.
