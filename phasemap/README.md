# PhaseMap — zone-based AMD scanner

The second of the site's three lenses (VIVEK, PhaseMap, Specs). Built from the
"PHASEMAP — MASTER BUILD PROMPT" spec (single source of truth for detection
math and zone definitions — **do not change either without the owner's
sign-off**). Product name lives in one constant: `config.PRODUCT_NAME`.

Hard product rule: every actionable level is a ZONE (price band), never a
single price. Analysis tool only — no advice language; every narration ends
with the disclaimer line.

## Status

| Milestone | State |
|---|---|
| M1 detection engine (modules 0–5, zones, state machine, JSON writer) | ✅ built, all 8 spec fixtures pass |
| M2 narration engine (full state × direction template set) | ✅ built, coverage-tested |
| M3 frontend (tab, cards, zone ladder, legend + SVG diagrams) | ✅ built as vanilla-JS pages (`public/phasemap.html`, `phasemap-legend.html`, `js/phasemap.js`, `css/phasemap.css`) — owner chose a separate tab in the existing app over the spec's React scaffold |
| M4 backtest & proof harness (fills the `{stats}` slot) | ✅ built — `python -m phasemap.backtest --market asx --period 5y --write-stats`; reports in `backtest/reports/`, stats artefacts in `backtest/stats/` (run.py refuses them unless sample ≥ 30 AND ruleset matches). **All numbers are survivor-biased until the data moves off yfinance** — the report banner says so |
| M5 SMT divergence module | 🔜 deferred (Phase 2) — `smt` publishes null; nothing grades on it |
| M6 chop/liquidity heatmap | 🔜 deferred (Phase 3) |

## Running

Automated, two ways into `.github/workflows/phasemap.yml`:

- **After each close, one market** (weekdays): `phasemap_due.yml` wakes on every
  digest run and `scripts/phasemap_due.py` starts the market whose bar has just
  become final: ASX 16:45 Sydney, NASDAQ 16:30 New York, crypto 08:00 UTC (Yahoo
  serves the closed UTC day hours after midnight). At most
  `AFTER_CLOSE_MAX_TRIES` a market and session, and a starved one only warns.
- **All three, every day**: scheduled for 08:30 UTC, but GitHub runs it hours
  late, at any time of day. The backstop, the weekend's crypto scan and the red
  alarm; behind a day's after-close runs it only carries, after one more
  download of a market Yahoo cut short.

`run_date` is the Melbourne date a market was published and `as_of` the completed
bar its results were read to; the page shows both, and the three markets normally
carry different days. Every snapshot passes the writer's schema gate before it is
committed (Cloudflare redeploys). Manual trigger: Actions → "PhaseMap nightly
scan" → Run workflow, or `gh workflow run phasemap.yml`.

- **No unfinished bar is ever scanned.** Crypto drops the forming UTC candle;
  ASX and NASDAQ drop today's bar until its bar-final time
  (`scanner.config.ALERT_RETURNS_BAR_FINAL`: 16:45 Sydney / 16:30 New York) — a
  late cron otherwise read a mid-session NASDAQ candle (`data/session.py`).
- **No new bar, no rescan.** When a market has no newly completed bar since the
  last snapshot (weekends, exchange holidays, a pre-final run, the nightly behind
  an after-close run), the last scan's records are re-published under today's
  `run_date` with `carried_from` set and `as_of` unchanged; exit code 3. On the
  day they were scanned nothing is written at all. A last scan that Yahoo cut
  short (under `CARRY_MIN_COVERAGE`; crypto has its own share) is downloaded
  again first, and replaced only by one with more names. `--force` rescans anyway.
- **An outage keeps the last good files.** Below `PUBLISH_MIN_COVERAGE` of the
  universe fetched, nothing is written or pruned and the run exits 4. The
  backtest keeps last week's files the same way.
- **One download for two lenses.** `--frames-out DIR` leaves the stock bars for
  Specs (ASX), which runs next in the same job and reads them with
  `--frames-in DIR`. No bars there and a list that already reads to the newest
  session: Specs leaves it as it is and stamps `checked_at`.
- **A quick test never touches the live data.** `--limit`/`--tickers` write to
  a scratch dir unless `--publish` is given, and a partial run never prunes.

```bash
python -m phasemap.run                    # all markets: asx + nasdaq + crypto
python -m phasemap.run --market asx       # one market (full ASX directory ~2,000 names)
python -m phasemap.run --market nasdaq --limit 50
python -m phasemap.run --market asx --tickers BHP,CBA
python -m pytest phasemap/tests -q       # acceptance + unit suite
```

Output per market: `public/data/phasemap/<market>/latest.json` (slim,
compact — the page reads it), `narrations.json` (the narration sidecar),
`confluence.json` (ticker/direction/state only, for the multi-lens chips),
and the two newest dated full-schema snapshots `YYYY-MM-DD.json`; plus
`public/data/phasemap/charts/<market>/<TICKER>.json` (candles + that
ticker's published record and narration) for the chart page, rewritten only
when their bytes change. Deterministic: same bars + same
`config.RULESET_VERSION` → byte-identical JSON (confluence.json carries a
`generated_at` stamp). Crypto turnover uses Volume directly (Yahoo quotes
crypto volume in USD already); tick sizes are market-aware (`engine/buffers.py`).

## Layout

```
config.py       every tunable parameter + RULESET_VERSION (bump on any change)
data/           provider-agnostic bar source (yfinance = PROTOTYPE ONLY)
engine/         buffers, indicators, zones, setup_engine (state machine), scanner
narrate/        deterministic templates + renderer (no LLM in the scan path)
output/         JSON snapshot writer + hand-rolled schema validator
backtest/       the weekly replay: harness, R model, reports/ and stats/
tests/          synth.py fixture builders + the 8 M1 acceptance fixtures
```

## Spec deviations / interpretations (flagged to owner)

1. **Displacement window = 5 bars** (Module 3 + state machine + fixture 3),
   not the "10 bars" line in Module 2 — the 10 is kept as a re-detection
   cooldown (`sweep_active_bars`), which a *deeper* sweep may override.
2. Config is `config.py` not YAML (spec allows either; repo convention, no
   PyYAML dependency).
3. Output dir is `public/data/phasemap/` (the static dir Cloudflare Pages
   serves) rather than the spec's `scans/phasemap/`.
4. ATR20 = simple mean of True Range including the current bar (documented in
   `engine/indicators.py`); ATR is NOT Wilder-smoothed by spec.
5. TRAP_SET records only surface when a resting equal-lows/highs cluster
   exists (the Watch-tier pre-alert condition); the compression state still
   tracks internally without one.
6. Data: yfinance is the prototyping provider only. Production needs
   EODHD/Norgate (full microcap coverage + delisted history for M4).

## Guardrails (non-negotiable, from the spec)

Zones never single prices · template-only narration, disclaimer always
appended · states after evidence, never predictions · original artwork only
(M3) · no performance claims until M4 fills `{stats}` · every parameter in
config with `RULESET_VERSION` bumped on change · ILLIQUID tag can never be
disabled.
