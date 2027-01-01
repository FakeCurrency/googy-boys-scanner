# Vivek 5.0 — CLAUDE.md

Read at the start of every session; read it fully before touching code. This
is the OPERATING MANUAL: what is true now, the rules that bind, and the owner
rulings that are settled. The long-form record — every incident, measurement
and design argument behind these rules — is `docs/claude-history.md`
(rewritten 2026-10-14, REFINE200 #98; the 2,763-line predecessor sits whole at
its end). Before "fixing" anything pinned below, read its section there.

---

## What this project is

A **multi-lens trading scanner** plus Claude's **paper-trade bot book**. Owner:
Vivek ("Viv", Melbourne). Brand everywhere: **Vivek 5.0** — never "Googy Boys
Scanner", never "Vivek's Beta Scanner" as the primary name ("BETA SCANNER" as a
subtitle under the wordmark is fine). **Personal use only** (2026-09-28): no
disclaimers anywhere (the Discord digest included), no business goal, no
compliance or "reads like advice" flags. **PAPER ONLY**: `bybit_client.py` /
`alpaca_client.py` survive only as the kill switch's flatten path; no LIVE key is
set (the Bybit testnet key and the Alpaca paper pair are; the owner keeps the
Bybit ones, 2026-12-22: "Keep bybit keys").

**Lenses in confluence** (direction-aligned 2+/3 agreements → banners, the
ALERTS log, the deck's ⨂ Multi-lens pill and row chips — all carrying
`PM.CONFLUENCE_UNPROVEN`, an evidence note, not a disclaimer: alignment added
nothing in the study, and no overall edge over the index has been shown in the
forward ledger; it types no ledger figure, because the ledger moves every day, and
system.html, about.html and alerts.html carry the same words,
`test/refine_deck.test.js`):

1. **VIVEK** (`scanner/vivek.py` + `scan.py`) — price reacting at its 200-SMA on
   Weekly / 3-Day / Daily levels (4H plans are display only). Grades
   A+/A/B+/WATCH; plans with entry/SL/TP1-3; entry types reclaim/retest/break;
   armed vs watching. The bot trades it.
2. **PhaseMap** (`phasemap/`) — liquidity sweep → displacement; zones are always
   bands. The owner's master spec is law.
3. **Specs** (`scanner/spec.py`, `spec_run.py`) — sub-$0.50 base breakouts on a
   ≥3× volume spike (ASX only since 2026-12-22, "Drop the tab": the NASDAQ
   half listed nothing in 100 nights; its last empty file stays for the
   readers). A shortlist generator, NOT an entry system. Its 9-over-26 bonus
   needs the cross inside `SPEC_CROSS_LOOKBACK` (12) bars.

**Report-only, outside confluence and every signal path (test-fenced):**
**MOMENTUM** (`scanner/momentum/`) — a 20/50/200-EMA + RSI-divergence screen
per market after its close; **IGNITION** (`scanner/ignition/`) — coil →
breakout on crypto, ASX and NASDAQ; **BEST BUYS** (`scanner/best_buys/`,
2026-12-26) — the daily-chart setups he likes on the ASX and NASDAQ, strong
shares that are "still coiled" or "broke and retesting", grouped by sector,
and since 2026-12-29 the same two shapes read on weekly candles as a second
list. It is a watchlist and NOT an edge: his two blind chart tests showed none (a
hint, then no edge shown), so it is never ranked, coloured or worded as one.
Fenced by `tests/test_best_buys_fences.py`.

---

## Owner rulings — settled; do not re-litigate or re-propose

- **Personal use, no disclaimers, the brand rule** (above). **PAPER ONLY.**
- **PhaseMap spec is law**: never change detection maths or zone definitions
  without asking him; bump `RULESET_VERSION` (`phasemap/config.py`) on ANY
  detection-parameter change; deterministic, no LLM in any scan path.
- **Long only.** Shorts were shown to him with the numbers and declined
  (2026-09-21, "Yeah lets not do shorts").
- **Wide stops already taken keep full size** (2026-07-28). Never run
  `resize_book_notional.py --max-stop-pct`; never re-raise the trim. The rows
  booked over 25% at the fill (CVLT, SMCI, BNB) are managed as taken — never
  closed to "fix" the gate (it binds new entries only).
- **Crypto liquidity floor stays $3M** on single-venue volume ("Keep",
  2026-09-28).
- **Sizing: $2,500 × 60 open, 6 per sector PER MARKET** (2026-09-27), in each
  market's own currency (A$ on the ASX; KEPT 2026-07-29).
- **No hand closes from 2026-10-14** ("I'm no longer going to close anything by
  hand"): hc4-1 was the first clean test of the rules alone; **hc4-2** (live
  from 2 Nov, items 2, 3, 4, 6, 7 approved; 1 and 5 not) is the second. No rule
  changes mid-cycle (one exception, on his own order of 22 Dec inside hc4-2:
  no trades on a shut market, "Session gate and shut days" below; an hc4-2
  read can be split on that date). **hc4-3** ran from 22 Dec 2026 ("Do it
  all", then "New cycle now") to 24 Dec. **hc4-4** is live from 24 Dec 2026
  ("Yes on all", then "Start hc4-4 when built"): an ended cycle's open rows
  run to their exits under the rules they were opened with, but for hc4-4's
  sale rule, which covers every open row. Trade-affecting proposals go in
  `docs/DECISIONS_2026-10-14.md` and land together as the next cycle. Which
  trades get taken is always his call.
- **Removed features stay removed** (write-ups in `docs/claude-history.md`):
  the Discord ALERT router (2026-08-27); the AI BOT page + scalp-era Bybit
  execution and risk stack (2026-09-17); TURTLE (2026-09-17); HORIZON + REGIME
  (2026-09-20); the MY JOURNAL "Me" side, stars, KV journal sync, `/api/tick`,
  `stop_watcher.yml` (2026-09-21); the NEWS page's ELI5 box, biggest-volume
  list, indices cards and TradingView widget (2026-09-27; `sectors.html`
  stays); WHAT NEEDS MY EYES (2026-10-09); the Reversals/Fib engine (REFINE200);
  the 2026-07-09 "track-record journal" (every armed A+/A, uncapped) as a
  headline number; the RECS page + its daily `reco_note.yml` note (2026-10-20,
  "It's a waste, I dont use it"; MOMENTUM took its phone tab;
  `tests/test_recs_removed.py`).
- **Discord carries only the morning-plays digest**, on its own secret
  `DISCORD_MORNING_WEBHOOK_URL`. The removed alert webhook's secret name must
  never appear in a workflow, even in a comment (`tests/test_alert_credentials.py`).
- **`TELEGRAM_ENABLED` stays False** — the owner's scalp-era mute.
- **No SHA-pinning of the six first-party actions** (TOP100 #56; actions/download-artifact
  joined 2026-11-03 for the replay summary); third-party
  actions must be 40-hex pinned; nothing floats on `@main`/`@latest`.
- **Reliability without paying** (2026-10-06): free cron-job.org jobs are the
  real clock. **The ASX close is 16:40 Sydney** ("Fix it properly").
- **Crypto prices come from exchange klines** (2026-09-28).
- **HIGH CONVICTION = the bot's cells** (four from 2026-09-20, "Drop it" to
  the structure branch; THREE since hc4-3, 2026-12-22: 1W reclaim, 1W break,
  1D break; the 3D reclaim went on PR-1's final trip); the bot trades them at
  A/A+ (2026-09-21). Since hc4-2 (PR-6 tripped,
  approved 2 Nov) the deck and chart show them as a plain **"Bot cell"** tag
  (`×n` for several cells), not a gold 🎯 badge; the Discord digest's wording
  is unchanged.
- **Every ticker says its sector in one word** (2027-01-01: "We need each ticker to state which
  SECTOR it belongs to / i.e GOLD / i.e COPPER / i.e FINANCIALS"). His four answers: a miner or an
  energy name says what it digs or pumps, everybody else one broad word; the main metal only, the
  others in the tooltip and the opened row; on every page, not in the Discord digest; a tap on the
  word filters the main list, and a menu counts each one. Shown and not picked: a colour a sector
  (one quiet grey for all) and words for coins. The bot's limit of 6 in a sector never reads it
  ("The sector word" below).
- **The bar for real money is set** (2026-12-24, his number 19; the decision doc, "The bar for
  real money"): per market, the register's GO line passed on its own entries AND the full replay
  ahead of a similar share bought the same day and of an index fund after fees, in both halves;
  A$100,000, A$2,000 a trade (50 open at most); a pause at A$10,000 down that only he lifts; put
  away on 31 Dec 2027 if nothing has passed. No market passes today. Paper settings are unchanged.
- **Review flags inform, never gate.**
- **No trades on a shut market** (2026-12-22, "stop the bot trading on days the
  market's shut"): on a full-day exchange closure in `config.MARKET_HOLIDAYS`
  the bot opens nothing and books no stop, target, trail or time stop; the scan
  still runs. Rows already booked on one (Thanksgiving, 26 Nov 2026: GLBE,
  GRFS, HSTM, WFRD opened; DORM, IMCR, OCFC, TYRA time-stopped) are kept as
  taken. Half days (early closes) are sessions.
- **Which setups pay best is settled** (2026-12-25; he asked to "really highlight
  statistically which trades pay best or have the best probability"): about 4,600 forms
  were tried on 2018 to mid-2022, the best for each market was tested once on Aug 2022 to
  Oct 2026, and nothing earned a colour (ASX, calm shares +0.06R at 1.0 errors; NASDAQ,
  shares above their year's busiest days' price +0.02R at 0.6; 2.25 needed). No more looking
  for it in the deck's own facts, prices and volumes, no re-tuning, and those years are used
  up: a next idea needs new data. How OFTEN a plan wins passed ("The win chance" below). A
  rainbow on the 60-and-over rows that says "most likely to win" and no more is his call.
- **The blind chart test tests his eye, not the scanner** (2026-12-25, "Yeah build it"; the decision
  doc, "the blind chart test"): a private claude.ai page of his, "Blind chart test", 340 old A+/A charts
  with no name or date, one go, marked once. **Until the page has shown him the marking nobody, Claude
  included, opens his saved answers except to count them, or tells him how he is doing, how a chart ended
  or which kinds of chart did better**; no chart of it goes into a chat or a picture, and the page is not
  republished while he is at it (that reloads it in his hand). `scripts/research/blind_test_marker.py` is the
  second program that must agree with the page; it is run after the result, never before. A YES changes
  nothing in the bot, the deck or the real-money bar: next come live charts, on paper, with their own pass mark.
  **26 Dec: a HINT after three rounds** (luck 5.7 in 100, both programs; a YES needs 1), never to be told or worded as
  an edge. He stopped there and opened the results, so the test is over and the silence is lifted for the 180 charts he
  judged. **Test two (26 Dec, "I want to do the test again / Re design it"; the decision doc, "test two")**: a second
  private page, "Blind chart test 2": 240 of the unopened charts, 8 rounds of 30, Pass / Buy / Best, each round's outcomes
  shown once its answers are locked, marked once after round 8. Until then nobody tells him anything the page has not
  shown him, and the page is not republished while he is at it. **Its answer (26 Dec): NO EDGE SHOWN** (luck 60 in
  100, both programs). A hint and a no: never tell or word his eye as an edge. Both chart sets are used up.
- **Findings, not bugs — do not "fix"**: grade hysteresis never demoting an
  oscillating A+/A (TOP100 #70: each 8 re-earns A+); caching a blank sector
  (#65); the SUN/AFG sector-label divergence (owner decision).
- **Open owner decisions** (do not decide them): data provider (EODHD/Norgate),
  Cloudflare Access on `/api/scan` (on `/api/close` it is on and stays: "Keep both locks",
  "Site and Functions"), an alert channel (the ntfy push is built;
  he only has to set `NTFY_TOPIC`),
  yfinance 1.4.1 → 1.7.0, widening Ignition NASDAQ past Global Select, every
  OWNER item in the decision pack.

## Project rules

1. **Git first, always:** other sessions + CI push constantly. Before ANY
   commit: `git stash -q -u; git pull -q --rebase origin main; git stash pop -q`.
   A full pytest run leaves `journal/` byte-clean (a hard check since
   NEXT100 #10: tests/conftest.py hashes journal/ on the session controller
   at start and finish and fails the session naming any changed file), so a
   diff in `journal/alert_state.json` after tests is a real alert-state
   change — never discard it with `git checkout`.
2. **Version bump:** every edit to ANY `public/js/*.js` or `public/css/*.css`
   bumps its `?v=` in every referencing HTML page AND in the file's own first
   line, which is that same address (`/* js/journal.js?v=123 */`): one find and
   replace over `public/` does both (assets are cached immutable for a year — a
   missed bump pins the old file). Read numbers from the HTML.
3. **Config first:** every threshold lives in `scanner/config.py` (or
   `phasemap/config.py`) before use. Bot rules publish to
   `public/data/bot_rules.json` each scan; JS mirrors of config are
   parity-pinned (`tests/test_js_config_mirrors.py`) — never type a number twice.
4. **PhaseMap spec is law.** Published `latest.json` is SLIM and compact
   (narrations in the `narrations.json` sidecar); dated snapshots keep the full
   spec schema.
5. **Tests gate everything:** pytest + every `node test/*.test.js` green; CI
   runs them on every push.
6. **Pinned deps:** `requirements.txt` (production) pins the trade path exactly;
   `requirements-dev.txt` adds test tooling. Bump deliberately, never `>=`.
7. **Atomic writes** for journal/state/published JSON (temp + `os.replace`;
   publish through `output.write_json`).
8. **The owner says what to do; Claude ships it** (2026-09-28). Branch, open a
   PR, and once checks are green merge with **Rebase and merge** — never
   squash, never a merge commit (the owner's `SHIP.bat` convention). No need
   to ask before merging. Production deploys only from `main`.
9. **ASCII-only prints/logs** in scanner code (cp1252 consoles; test-guarded).
10. **CF Functions are the Workers runtime**: no Node builtins, env via
    `context.env`. KV `JOURNAL_KV` backs the scan/close/morning-plays limiters
    and the access log (the name is historical).

---

## Tech stack and layout

| Layer | What |
|---|---|
| Engines | Python 3.12 (`scanner/`, `phasemap/`) in GitHub Actions |
| Site | Vanilla JS + CSS on **Cloudflare Pages** (`public/`, no build step), iOS-style dark theme, PWA |
| API | Pages Functions `functions/api/*.js` (Workers runtime) |
| Clocks | **cron-job.org** (primary, via `/api/heartbeat` + `/api/morning_plays`) + GitHub crons (backups) |
| Data | stocks: `yfinance` (pinned; ~15 min delayed, survivor-biased); crypto: exchange daily klines via `data.fetch`, identity-checked |

```
scanner/            config.py (ALL constants) · vivek.py · scan.py · run.py (CLI, publishes bot_rules.json)
                    data.py + exchange_data.py (the one fetch path) · universe.py · conviction.py
                    confluence_alert.py · vivek_backtest.py + vivek_parity.py (+ replay_stats.py,
                    replay_noise.py, replay_replicate.py, replay_summary.py,
                    replay_pieces.py, replay_halves.py, replay_fair.py) ·
                    vivek_journal.py (trade primitives + the one close writer) · spec*.py · ignition/ · momentum/ · best_buys/
                    watchdog.py · sectorcache.py · marketcaps.py · history_archive.py ·
                    sector_labels.py (the word beside a ticker, display only)
scanner/broker/     vivek_bot.py (decisions, RINGFENCED) · vivek_run.py (the paper book) ·
                    mark_sanity.py (which prices the book accepts, splits) · vivek_guard.py ·
                    kill_switch.py (+ bybit/alpaca flatten) · alert_router/dispatch
phasemap/           PhaseMap package (engine/narrate/output/backtest/tests)
public/             the site; public/data/ = published JSON
functions/api/      scan, close, heartbeat, health, morning_plays, price/quote
journal/            the bot book (canonical per-market files) + state
data/               sector_map.json (a SIGNAL path), sector_labels.json (the word beside a ticker:
                    display only), edge ledgers, history archive,
                    universe cache, research/ (parity/fill/confluence/light-run studies; not on the site)
scripts/            CI-side tools (gates, edge pipeline, ops, digest, resize, decision pack);
                    research/ (run by hand, stdlib + the git CLI, no workflow:
                    history studies, the blind chart test's second marker)
tests/ · test/      pytest · JS suites (+ test/e2e Playwright)
docs/               claude-history.md · DECISIONS_2026-10-14.md · REFINE200 ledger ·
                    REPO_SIZE.md · archive/ (dated working notes)
reviews/            dated reviews (tests read some; do not move)
```

**Docs:** `README.md`, `ROADMAP.md` (honest state), `OPERATIONS.md` (runbooks
+ **who triggers what**), `HEALTHCHECK.md` (owner's daily check), `FRONTEND.md`
(site architecture). `docs/archive/` holds TOP100, REFINEMENTS, BATCH100,
PROPOSALS_2026-09-04, the handoffs, the N30 pack and the research ledger;
references like "TOP100 #48", "REFINEMENTS #108" or "P12" are item numbers in
them.

---

## Workflows (35)

| Workflow | Trigger | Does |
|---|---|---|
| `scan.yml` | heartbeat dispatches (cron-job.org) + superset crons; gate `scripts/scan_gate.py` | VIVEK scan of the market(s) in hours + their book slice + confluence alert (and, before the download, the word for any new listing, display only). Hours = `config.MARKET_SCAN_WINDOWS` (ASX 11:00–16:45 Sydney, NASDAQ 10:30–16:45 NY, weekdays) + a missed closing scan; ≤1 stock market per scheduled run, never crypto; gate crash fails open |
| `crypto_bot.yml` | GitHub's `:22` + `:52`, the backup clock (cron-job.org's 8587599 runs the hourly crypto scan through `scan.yml`) | crypto scan + crypto book slice; hosts the watchdog |
| `kill_switch.yml` | every completed `scan.yml`/`crypto_bot.yml` run (`workflow_run`, since 2026-12-21: cron-job.org's clock) + `15,45 * * * *` as the fallback | job `check`: per-market session-loss check + watchdog; job `watchdog-alarm`: one red run per CRITICAL episode, which since 2026-12-22 includes a fired kill switch (`kill_switch_<market>`), a loss-guard halt (`loss_guard_<market>`) and the GitHub key's expiry (the holiday-list and key alarms repeat every 7 days, `WATCHDOG_ALARM_REPEAT_DAYS`) |
| `close_position.yml` | manual | `journal_type=bot` closes (batch ≤ 60), only with `confirm` = CLOSE (left on NO: a grey run in which no job ran; "Site and Functions"); re-dispatches itself (max 3) if the mutex evicts it |
| `resize_book.yml` | push touching `.github/resize-kick`; manual (dry by default) | one-shot open-book restatement + `bot_rules.json`, one commit |
| `confluence.yml` | `workflow_run` after the nightly PhaseMap run + `45 8` backstop | the confluence pass over fresh PhaseMap files (alert log + signed state). A run the Actions token started (every after-close one) does NOT wake it (seen 22 Dec): the pass inside the next `scan.yml`, hourly day and night, picks those alignments up |
| `phasemap.yml` | one market after its close (started by `phasemap_due.yml`); all three at `30 8` UTC (lands hours late) | PhaseMap + schema gate, Specs with the ASX; healthy markets always land. An after-close run (`after_close`) only WARNS on thin coverage or a failed scan: the nightly is the red alarm |
| `phasemap_due.yml` | after each morning_plays run; manual | `scripts/phasemap_due.py` names the ONE market whose newest final bar its `latest.json` lacks and starts `phasemap.yml` for it: never while a run of it is going, at most `AFTER_CLOSE_MAX_TRIES` (2) a market and session, nothing when GitHub's run list cannot be read. Commits nothing (no assert_staged, no WATCHDOG entry) |
| `ignition.yml` · `_asx` · `_nasdaq` | crypto `14 0`, ASX `24 6`, NASDAQ `34 21` + backstops, intraday, a Sunday replay; push `.github/ignition[-asx\|-nasdaq]-kick` | IGNITION screen + chart sidecar (+ replay); structural twins |
| `momentum.yml` | `30 6`, `30 21` Mon–Fri, `20 8`, `41 */3`, after each morning_plays run | MOMENTUM, the newest market due |
| `best_buys.yml` | `47 5,6`, `37 20,21` Mon–Fri, `13 */6`, after each morning_plays run; push to main touching `.github/best-buys-kick` (its one word, asx or nasdaq, names the market; any other word leaves it to the gate); manual (asx, nasdaq, auto; dry run) | BEST BUYS, the newer market due (`scripts/best_buys_due.py`): the daily list and the weekly one, each with its mini charts, four files, one commit. A run whose weekly list was not made still commits the daily pair and then ends red. Report only |
| `morning_plays.yml` | cron-job.org ladders via `/api/morning_plays`; backstops `58 5,6`, `50 7,8`, `50 21,22` Mon–Fri | HIGH CONVICTION digest to Discord |
| `alert_returns.yml` | `20 22` + `50 23` backstop | the edge pipeline |
| `evidence_brief.yml` | `0 21` | read-only brief → step summary |
| `backup_book.yml` | woken by every completed `scan.yml`/`crypto_bot.yml` run (`workflow_run`: cron-job.org's clock, 2026-12-08) + `35 21`/`35 23` fallbacks; ONE gate for all of them (the slot opens 21:35Z and is taken once a snapshot stamped at/after that opening exists; a manual run or a re-run always snapshots) | `backups/<stamp>/` (keep 30) + 90-day artifact + an encrypted off-site copy to Cloudflare R2 (`backup_journal.py offsite`, `tests/test_backup_offsite.py`): one notice and nothing else until all five of its secrets are set, and it can never fail the job (a failed copy is a warning on a green run) |
| `lens_backtest.yml` | Sunday `0 8` | replays → `vivek_backtest.json`; in the VIVEK and Specs replays a market whose prices came back for under `LENS_BACKTEST_MIN_COVERAGE` (75%) of its names keeps its last good result, with that run's date (PhaseMap's own replay: 50%, under Lenses) |
| `vivek_backtest.yml` | 1st `0 8` | `vivek_backtest_longonly.json`, under the same 75% floor |
| `decision_replay.yml` | push `.github/replay-kick`; manual | READ-ONLY parity replay + V1–V17 + live-vs-replay → summary, the LOG + 90-day artifact; red if `public/data` moved. Its second job `commit-summary` (the only one with `contents: write`, own concurrency group, no WATCHDOG entry: it only follows a replay) commits `data/research/decision_replay/summary.json` + `inputs.json` (NEXT100 #14) |
| `full_replay.yml` | manual; push `.github/full-replay-kick` | READ-ONLY: the decision replay over EVERY name (about 3,150), in pieces. `plan` writes one list, `pieces` (matrix, at most 8 at once) find the signals, `pool` runs one book over all of them at the live caps plus the two-halves check → summary, the LOG + 90-day artifact. Commits nothing, no WATCHDOG entry. A lost piece: "Re-run failed jobs" within 7 days. First run 23 Dec 2026 on his yes (ten years, 16 pieces, about 40 minutes; what it said is under GAME PLAN); another run is his call |
| `lens_trial.yml` | manual; push `.github/lens-trial-kick` | READ-ONLY: the four-way test. PhaseMap, Momentum, Ignition and a plain strongest-shares rule, each against a similar share bought the same day and an index fund held the same days, over every ASX and NASDAQ name and ten years, in pieces like the full replay (`plan` → `pieces` → `pool`, `scanner/lens_trial.py`). The pass mark was written before a price was run (the decision doc, "the other three screens take the same exam"). `pool` marks 40 blind runs first; if more than 5 pass, every answer reads NO ANSWER → summary, the LOG (it ends in the monthly figures, so the marking can be redone from it) + 90-day artifact. Commits nothing, no WATCHDOG entry. A lost piece: "Re-run failed jobs" within 7 days. One run, no second try with a kinder setting. Since 28 Dec 2026 a kick file whose one word is `small` runs the small-shares exam instead (the ASX alone: Specs, Ignition and the plain rule among shares trading A$50,000 to under A$250,000 a day; `--exam small`, its own pass mark in the decision doc, "the small end of the ASX takes the same exam", `tests/test_small_trial.py`); the button runs the four-way test, and so does a kick file whose one word is `four`. A push runs the exam its kick file names and no other: the file taken out or left empty runs nothing (a green run with one notice, in which only the plan job ran), and a file that names no exam (a mistyped word, a capital letter, anything beside the word) is a red run that runs nothing; it never falls back to the four-way test. One kick a push, and the next only when the run before has finished: the exams share the one file and one group a branch, GitHub gives one run for a push however many commits it holds, and a third run that arrives while one is going and one is waiting cancels the one that was waiting. Five more words, each run once, sit the later exams of that day (the decision doc, "the checks on the small-shares pass, a lower bar, and one left-field rule"; `tests/test_small_trial_more.py`): `early` (the small-shares exam on buys from 2011 to 2018, every later price cut off), `bands` (Specs and the plain rule in each half of the band, cut at A$100,000 a day), `halt` (one rule, back from the halt), and `bands-early` and `halt-early` (those two on the years before 2019, only if their first run passes). For `small`, `bands` and `halt` the years end on 31 Dec 2026 (96 months): a download that reaches 2027 is cut off there and the report says so. Where a piece's own calendar is not the market's, the pool finds that piece's trades again on the market's (a correction of 28 Dec, the decision doc's A.3; it holds for `small` too) and the report prints both answers: the first way beside the corrected one, which stands (`tests/test_small_trial_calendar.py`). The first screen says what the rules written first make of a pass, never a bare "Passed" for `bands` or `halt`. The second copy of the exam (run from its branch, never merged) knows `small` and `early` only: given another exam's run it marks nothing and ends red |
| `sec_data_check.yml` | manual; push `.github/sec-data-check-kick` | READ-ONLY, no prices and no returns: the first step of number 23 (a). Downloads the SEC's free files (insiders' purchases by quarter from 2018 Q4, two quarters of results, the ticker file, the filing histories) and counts what two rules in draft would get on the scanner's NASDAQ names (`scripts/sec_data_check.py`, stdlib only, numbers in `config.SEC_CHECK_*`), against go / no-go lines written first (the decision doc, "Number 23 (a): the data check, and the lines written before it"). Needs the secret `SEC_USER_AGENT`, sent to www.sec.gov only and never printed; unset = a green run that asks for nothing. Green on every answer: read the `SEC DATA CHECK: OK|PARTIAL|COULD NOT FETCH|COULD NOT CHECK` line → summary, the LOG + 90-day artifact. Commits nothing, no WATCHDOG entry. First run 24 Dec: the insiders' cluster rule goes on (1,287 signals), the profit rule stops (about 2,117 reports, 3,000 asked for) and never meets a price. The same run also writes the list the insider rule's exam reads (`--lines-out`: every qualifying purchase on every US company's Form 4s, the people only as numbers) as its own 90-day artifact `insider-lines-<run id>`; it moves none of the counts. An insider file that is not at its usual address (HTTP 404) is looked for once on the SEC's own page of those files; a quarter that ended more than `SEC_CHECK_OUT_BY_DAYS` (100) days ago is said to be missing, never "not out yet". A GO there is not a pass: the exam's pass mark was written after it and before any price was run (the decision doc, "24 Dec 2026: the insider rule takes the same exam"; `config.INSIDER_TRIAL_*`, held to its words by `tests/test_insider_trial.py`) |
| `insider_trial.yml` | manual; push `.github/insider-trial-kick` (either gives the run number of the SEC data check) | READ-ONLY: the insider rule's exam. Two or more officers or directors reported buying within about a week, US$100,000 together: bought at the next open, sold after 21 daily prices, against similar shares and an index fund, on the scanner's NASDAQ list (QQQ) and on all US shares (SPY), judged apart (first run 24 Dec: NOT SHOWN on both lists, under GAME PLAN; `scanner/insider_rule.py` the rule, `scanner/insider_trial.py` plan / piece / pool; the marking is `lens_trial_score.py`, handed its own groups and a bar of fourteen lines). `plan` takes the artifact `insider-lines-<run id>` of `sec_data_check.yml` and refuses one that is not whole or does not reach September 2026, and a directory that does not answer: no fallback list. 200 blind runs are marked first; more than 8 passing on a list, or a lean over half an error, and both answers read NO ANSWER → summary, the LOG (the monthly figures, then every trade, signal and month packed between @@BEGIN and @@END; its last line is the answer) + 90-day artifact with `marks.json`, which a second copy of the exam is laid beside: no answer counts until that one agrees on the same prices. Commits nothing, no WATCHDOG entry, never handed `SEC_USER_AGENT`. A lost piece: "Re-run failed jobs" within 7 days. One run, no second try with a kinder setting; the law is the decision doc, "24 Dec 2026: the insider rule takes the same exam" |
| `asx_announcements_check.yml` | manual; push to main touching `.github/asx-announcements-kick` | READ-ONLY, no price scored and no return: the wide search's B (29 Dec, "Yes to all"). Counts ASX announcement HEADLINES off the ASX's own yearly lists (`scripts/asx_announcements_check.py`, numbers and the frozen words in `config.ASX_ANN_CHECK_*`, held to the decision doc by `tests/test_asx_announcements_check.py`): 20 probe names first, then every ASX name trading A$300,000 a day (funds and trusts out) for 2019 to 2026, ONE request at a time to www.asx.com.au only, no announcement opened, nothing through anybody else's servers; two to four hours (stops asking after 300 minutes). Three go lines written first (the decision doc, "B. ASX company announcements: a count first, with no price in it"). Green on every answer: read the `ASX ANNOUNCEMENTS CHECK: GO|NO GO|COULD NOT FETCH|COULD NOT CHECK` line. A NO GO drops the idea for good, so it is said only on a clear miss; a reader that could not read the page (nobody had seen it when the reader was written) is COULD NOT CHECK, mended from the first raw pages, which the log shows between @@RAW BEGIN and @@RAW END. A GO is not a pass: the exam's pass mark is written after it and before any price. Commits nothing, no WATCHDOG entry. First run 29 Dec: NO GO (107 events, 600 needed), the idea is dropped; another run is his call |
| `dip_rule_check.yml` | manual; push to main touching `.github/dip-rule-kick` | READ-ONLY: the wide search's D, part one. SPY bought the open after a close above its 200-day average with a 2-session RSI under 10, sold on the first bounce (`scanner/dip_rule.py`, `scripts/dip_rule_check.py`, `config.DIP_RULE_*`, `tests/test_dip_rule.py`), on 2008 to 2018 with every later price cut off first, against the same trades moved 1 to 60 sessions later. Those years are in print, so it can FAIL here and cannot pass: the last line is `DIP RULE CHECK: FAILED|NOT FAILED|COULD NOT CHECK|COULD NOT FETCH`, and the word "pass" is in none of its output. One run; part two is forward on paper from 1 Jan 2027 and needs no code (the decision doc, "D. The index fund on a sharp dip in an uptrend"). Fenced from every trade path. Commits nothing, no WATCHDOG entry |
| `dispatch_scan.yml` | push `.github/scan-kick` | a real `scan.yml` dispatch — how a cloud session triggers a scan |
| `ops.yml` | manual | cron-job.org + Cloudflare actions |
| `clock_check.yml` | `33 1` daily; manual | are the cron-job.org jobs still on? ONE read of the job list (`scripts/cronjob_check.py` over `config.CLOCK_JOBS`): red, one run a day until fixed, for a job that is missing, off, has no next run, calls something else or has gone quiet. A failed last call is a WARNING line; no key, no answer or a 429 is `COULD NOT CHECK` and green. Read-only: own group, no WATCHDOG entry |
| `test.yml` · `test_alerts.yml` | push (path-filtered)/PR · manual | the CI gate · alert-path self-test |
| `commit_sentinel.yml` | every push to main not made with a workflow's own token (merges and hand pushes, never the scans' data commits) | unknown pushers/identities, force-pushes, a push of 20+ commits (GitHub lists only 20); detection only |
| `crypto_source_check.yml` · `data_depth.yml` | manual (+ `.github/crypto-source-kick`) | read-only venue check + dry crypto scan · history-depth probe |
| `chart_parity.yml` | `47 22` nightly; manual (rows, symbols, seed) | READ-ONLY probe: a few published rows per market, history from `/api/price` through chart.js's own functions, each published 1D/3D/1W/4H level rebuilt as the scan saw it and compared at 0.05%; table in the step summary. WARNING-ONLY (green on a mismatch): read the `CHART PARITY: OK|PARTIAL|MISMATCH|NOTHING COMPARED|PROBE FAILED` line. No WATCHDOG entry, no commit |

Exact crons, backstops and what a missed run looks like: `OPERATIONS.md` →
"Who triggers what".

### Scheduling — the real clock is cron-job.org

GitHub's free scheduler runs crons late or not at all (week to 5 Oct: 5/35 ASX,
8/35 NASDAQ, 41/~168 crypto), so free cron-job.org jobs ping the site (each in
its market's timezone, DST-proof) and GitHub's crons are backups. Manage with
`ops.yml cronjob-*`.

| Job id | Schedule | Hits |
|---|---|---|
| 8587588 | ASX hourly, :10 11–16 Sydney, weekdays | `/api/heartbeat?market=asx&stale_min=…` |
| 8587590 | `scan ASX close (Sydney)` 16:40, weekdays | `…market=asx&stale_min=15` — the on-time closing scan |
| 8587683 | `scan ASX close probe (Sydney)` 17:20, weekdays | `…market=asx&stale_min=40` — heals only if no scan stamped ≥16:40 |
| 8587599 | crypto :22 hourly UTC, daily | `…market=crypto&stale_min=45` |
| 8587591 | NASDAQ open 10:40 New York, weekdays | `…market=nasdaq…` |
| 8587598 | NASDAQ hourly :10 11–16 New York, weekdays | `…market=nasdaq…` |
| 8424425 | `slot=asx (post-close ladder, UTC)` every 30 min 06:15–10:45 UTC Mon–Fri | `/api/morning_plays?slot=asx&key=…` |
| 8424432 | `slot=us` every 30 min 20:15–23:45 UTC Mon–Fri | `/api/morning_plays?slot=us&key=…` |

cron-job.org switches a job off by itself after a run of failed calls, so
`clock_check.yml` reads its job list once a day (on GitHub's clock, on purpose:
a check cron-job.org started would stop with the jobs it checks). The jobs it
expects are `config.CLOCK_JOBS`, held to this table both ways and to the ids in
OPERATIONS.md and the check-in skill (`tests/test_cronjob_check.py`): a job
added, retired or created again (a new id) changes all four. `quiet_max_h` is in
WEEKDAY hours on the job's own calendar for a weekday job (25 with several calls
a day, 50 with one), plain hours for crypto (6). The list carries the ladders'
`key=`, which GitHub cannot mask, so no TEXT cron-job.org sends is ever printed:
every word comes from config or the script.

### CI and workflow rules (each test-pinned)

- **The `scan` mutex serialises book writers and is JOB-scoped** (`scan`,
  `crypto`, `close`, `resize` jobs; `confluence.yml` is the one WORKFLOW-level
  member). Never move it up: GitHub keeps one pending run per group, so
  workflow scope let gate jobs evict each other (`tests/test_workflow_mutex.py`).
- **Writer jobs check out the branch TIP** (`ref: ${{ github.ref }}`; resize
  `ref: main`) — a queued job otherwise replays a stale book over newer writes.
  A commit renaming an output path keeps the old path written for one cycle.
- **Must-change gate:** every committing workflow runs
  `scripts/assert_staged.sh` after staging (ANY-OF: list canonical files, never
  only a derived view): scan, crypto_bot, phasemap, backup_book,
  alert_returns, momentum, best_buys and the ignition twins (per path), decision_replay's
  commit-summary (ANY-OF the two summary paths), close_position
  (`journal_type=bot`), resize_book (behind `--check` exit 3). `confluence.yml`
  gates on an unstaged tree instead (pinned decision). A new committing
  workflow also needs a `WATCHDOG_RUNS` entry unless pinned otherwise
  (momentum, best_buys, ignition, read-only workflows).
- **`git add a b` is all-or-nothing and banned** — one pathspec per call;
  `|| true` only beside assert_staged. A bot close that stages nothing fails.
- **Market-hours crons fire a SUPERSET; the in-job gate decides** in the
  market's own calendar. `bash -e` is on, `pipefail` is not (set it on every
  `| tee`); every `run:` block passes `bash -n`. No CI skip token on a merge
  that must fire a push workflow.
- **Ops: read the log, not the colour.** A failed `ops.yml` action is a GREEN
  run; read `OPS RESULT: OK|FAILED (exit N)`. Actions:
  `cronjob-list/get/history/create/update/delete` (update merges into the live schedule),
  `cf-list-vars/set-var/delete-var/redeploy`, read-only `cf-deployments` and
  `site-probe` (`paths` = up to 10 site GETs). Confirm mutations with a
  read-back; "merged" is not "live". Output is redacted, and the args never go
  through a step's `env`: the runner prints that block in the public log, so
  `ops.py` reads them from the run's event file. Pass a credential
  failure (missing secret, 401/403) to the owner yourself.
- **Bare-Python jobs stay stdlib-only, imports inside functions too**: the
  digest, the scan gate, backup, the sentinel, the evidence brief, the
  clock check, the SEC data check and ops run with no `pip install`; `tests/test_bare_python_jobs.py` finds them from the
  workflows and walks each script's imports at every depth (3 Nov: a lazy
  import through `vivek_journal` reached numpy and crashed the ASX digest).
- **Every job carries `timeout-minutes`** (TOP100 #44): one stuck run in the
  `scan` group silently costs a whole session.
- **Routines can't help** (no MCP connectors, no push token); a cloud session
  triggers work by pushing a kick file.

---

## The bot book — the one and only track record

- **Layout:** canonical `journal/vivek_bot_book.<market>.json` (a market's run
  writes only its own); `journal/vivek_bot_book.json` + the public twin are a
  DERIVED view (`python -m scanner.broker.vivek_run --rebuild-combined`;
  `--verify` is a failing gate in the scan/close workflows). `--verify` also
  proves the book APPEND-ONLY against git HEAD (NEXT100 #7: HEAD's closed rows
  present and identical, its open rows still present by id, the closed count
  never falling except exactly the MAX_CLOSED trim; no git = one notice) and
  checks open-row money (entry/risk/units/notional finite > 0, a long's stop
  never below entry - risk, booked_pct = the sum of exits; `risk_usd`, where
  present, finite > 0) and each open row's `entry_date` (22 Dec: it reads the way
  the time stop reads it, `_held_days`, and is not after the market's own date of
  the book's `updated_at`). One bad open row on main fails every scan and resize,
  and any close of another row, until the book is put right. A restore from a
  backup lists the rows it drops; `--verify --no-head` skips only that leg, is
  for restores only and never appears in a workflow (pinned). The book files
  are written through `scanner.output` (a non-finite value becomes null with
  one WARNING; #8), and a non-finite fill, stop or risk is refused
  (`bad_fill`). An unreadable book aborts the runner. **Never hand-edit rows;
  never edit a closed row.**
- **What it takes** (cycle `hc4-4`, since 2026-12-24; hc4-1 ran 2026-09-21 →
  2026-11-02, hc4-2 2026-11-02 → 2026-12-22, hc4-3 2026-12-22 → 2026-12-24):
  `grade_raw` A/A+, LONG,
  the first armed complete plan walking `VIVEK_BOT_ENTRY_CELLS` 1W (reclaim,
  break) → 1D (break), on a row reacting at a weekly/3d level
  (`VIVEK_BOT_LEVEL_TF_ALLOW`). Funds/REITs out (the bot's own ringfenced
  matcher, whole words since hc4-4), and since hc4-3 preferred lines, notes, warrants and
  LICs too (`VIVEK_BOT_EXCLUDE_PRODUCTS`: the name against
  `config.PRODUCT_NAME_PATTERNS`, skip `listed_product`; the bot still never
  reads the display field `is_product`). Gates: min price, min ADV and ≤2% of ADV, R:R ≥ 1.5,
  stop 1–25% (re-read at the FILL), NASDAQ earnings buffer 3 days on the
  market's date, 7-day re-entry cooldown, data ≤3 days old; a fill off a reused
  cache frame is skipped and retried; since hc4-4 the share's own bar for the
  day, and a buy after the bell waits for the next open (below). Cells pinned equal to
  `conviction.HC_CELLS` (`tests/test_bot_alignment.py`).
- **hc4-4 changed** (owner, 24 Dec; `tests/test_hc44_rules.py`; the decision
  doc, "24 Dec 2026: cycle hc4-4 starts"; one config switch a rule).
  - Names (ringfenced `vivek_bot.py`, loosened on his ruling): the fund words
    match whole words only (`VIVEK_BOT_FUND_WHOLE_WORDS`; NFLX, WTFC, TRMK,
    TRST, ARC, ITS trade); an "Investments Limited" name is a LIC only under a
    blank or financial sector (`VIVEK_BOT_LIC_NEEDS_SECTOR`,
    `VIVEK_BOT_LIC_SECTORS`; PMV, NZK trade); a listing class of "Business
    Development Company" or exactly "Depositary Shares" is a listed product
    (`VIVEK_BOT_EXCLUDE_LISTING_CLASSES`); `VIVEK_BOT_REFUSE_SYMBOLS` is the
    per-market ticker list (`vivek_bot.refused_symbol`, read in `plan_trade`;
    NASDAQ: CSWC, NMFC, HRZN, RWAY as `listed_product`, eight REITs as
    `fund_reit`; the ASX has its own REG). Rows already open stay (GAIN).
    SPYX and QQQX are out of the crypto universe (`universe.CRYPTO_SKIP`).
  - **A buy after the bell waits for the next open**
    (`VIVEK_BOT_POST_BELL_NEXT_OPEN`): on a stock run with the regular session
    shut (`_post_bell`), a plan that passed every fill check is not filled. The
    intent goes on that market's canonical book, top-level `pending` (written
    through `scanner.output`, never in the combined book or its twin, checked
    by `--verify`: `_pending_problems`; `day` and `due` must be ISO date
    strings and `due` the first session after `day`, else the run drops it as
    `bad_intent`). It holds no slot. On its `due` day (the next session) it
    is DECIDED ONCE, BEFORE that scan's rows, by the first in-session run
    with the regular session open that has the share's own bar for the day,
    fetched that run. That run fills it or ends it: a halted book
    (`loss_guard`), `vivek_bot.decide()` again (caps, sector, company,
    cooldown: it does not wait for room), the earnings check, then the fill
    at the day's OPEN through `_ticket_to_position` (stop cap, don't-chase,
    fill R:R) plus the stop floor (`open_refused`). Before that run (a cached
    frame, no own bar yet) it waits; with the regular session shut it never
    fills; after its session, `intent_lapsed`. Finished intents are filed on
    `pending_done` (200 kept). The filled row carries `intent` {day, close,
    recorded_at}, never `post_bell`. A symbol with a live intent, or one
    whose intent ended that day without a fill (`pending_done` with that
    `due`, the one thing read off it), never reaches `decide()` for the rest
    of that market day: no fresh buy at the current price. The scan's bot
    line says it (`pending_note`).
  - **The share's own bar** (stocks): a buy needs a bar dated today in the
    name's own frame (`VIVEK_BOT_FILL_NEEDS_OWN_BAR`, skip `no_own_bar`,
    retried next run). So does a sale, on EVERY open row
    (`VIVEK_BOT_SALE_NEEDS_OWN_BAR`, `vivek_run._sale_gate`): with none, no
    stop, target, trail or time stop is booked. The way out: after
    `VIVEK_BOT_STALE_SALE_SESSIONS` (2) full sessions since the last bar with
    volume, a DUE sale (stop hit at that price, or the time stop) is booked at
    the CLOSE OF THAT LAST TRADED BAR, never a later padding bar's; the row
    keeps its real `exit_reason` and carries `stale_close` {price_date,
    sessions}. The hold is bounded: the first market day a due sale is held
    is stamped on the row (`sale_hold` {since, runs}; removed when the
    share's own bar is seen or the sale books), and the same 2 full sessions
    after `since` the way out fires whatever the volume column says (a feed
    one session behind, a volume that does not read, no volume column);
    `stale_close` then carries `since` too. Hand closes are never gated.
  - A RECLAIM's R:R is re-measured at the fill too
    (`VIVEK_BOT_FILL_RECHECK_TRIGGERS` = break, reclaim).
  - ASX confluence alerts are not logged off a scan stamped from the bell to
    bar-final (`CONF_ALERT_WAIT_BAR_FINAL`, `confluence_alert.waits_for_final_bar`),
    and only while that stamp is from the current Sydney day and the clock is
    before 16:40 Sydney: a stamp from an earlier day never waits.
  - Known limits (the decision doc lists them): an intent's min-price and ADV
    gates are not read again at the open; a closure nobody listed on the due
    day lapses the intent; a bar that turns up late in the session still
    fills at the morning's open; whole-word matching leaves the plurals
    ("Funds", "REITs") to the sector label (RFF, C2F unchanged today); the
    LIC sector test is an exact match on four labels.
  - The replay mirrors the names and the reclaim check; it cannot model the
    bar rules (it already fills at the next open, on the name's own bars).
    Tests whose frames end on one fixed day switch the two own-bar rules off
    in their autouse fixture, as they do the no-bar rule.
  Its checkpoint lines are PR-17..PR-21 (below).
- **hc4-3 changed** (owner, 22 Dec; `tests/test_hc43_rules.py`): no 3D
  reclaim (a row with only that plan is `no_cell_plan`, and a row is now
  graded on its 1W or 1D cell plan, else its first armed plan); the listed
  product block above; the crypto universe drops CHFAU and the "PC" + seven
  digit loan notes; the Coinbase reader drops a candle that has not opened
  yet and a bar dated after today always counts as forming; the loss guard
  values a position whose print mark-sanity refused this run at its last
  ACCEPTED mark (`guard_price_of`), as the kill switch does; the kill switch
  keeps the book's mark over a stock quote whose newest bar is older than
  `last_mark_day`. Half days stay ordinary sessions (his call). **No bar for
  the day = a shut market** (`vivek_run.no_bar_today`,
  `VIVEK_BOT_SKIP_NO_BAR_TODAY`, switched on by him the same day; the count
  over the bot's own window: 1,066 scans across 178 ordinary sessions, one
  firing, ASX 10:18 Fri 25 Sep before any name had traded, nothing booked on
  that scan; every scan of every shut day had no bar): a stock market's
  in-session run whose frames hold not one bar dated today opens, closes and
  time-stops nothing, which covers a one-off closure no calendar lists. It is
  judged AFTER the held-name refetch (a refetched bar for today keeps the
  session open and its stop is booked). Every skip is counted on the market's
  canonical book (top-level `no_bar`: day, runs in a row, first, last; never
  in the combined book or its public twin; the first in-session run with a
  bar removes it), is said on the scan's bot line (`vivek_run.no_bar_note`),
  and a run of them is an alarm (`no_bar_<market>`, the Watchdog bullet). A
  held row's close that is not a finite number above zero is no price: the
  row is UNPRICED that run (`[bad_price]`). `tests/test_no_bar_hardening.py`,
  `tests/test_no_bar_alarm.py`. A 7-day wait
  after a time stop was replayed the same day (V12) and did nothing: NOT
  adopted. hc4-3 has no checkpoint lines of its own: the five drafted for it
  were frozen on 24 Dec for hc4-4 (PR-17..PR-21, below), because hc4-3 ends
  before it has entries to read. The draft go-live bar still waits for his
  ruling in the decision doc.
- **hc4-2 added** (owner-approved 2 Nov; `tests/test_hc42_rules.py`): the row
  is GRADED on the plan the bot walks to (`vivek.first_cell_tf`, used by
  scan.py and the backtest; no cell plan = the first armed plan, as before,
  #7); the W+H4 point needs BOTH 200-SMAs within `VIVEK_NEAR_TOL` of the PRICE
  (`vivek.w_h4_confluence`, #148); a BREAK's R:R is re-measured from the fill
  and refused under `VIVEK_BOT_MIN_RR` (`VIVEK_BOT_FILL_RECHECK_TRIGGERS`,
  skip `fill_rr`, #152 — a fill at/past TP1 was already refused by
  `vivek_journal._snapshot`'s don't-chase guard); **one position per company on a market**
  (`VIVEK_BOT_ONE_PER_COMPANY`: the issuer before " - " in the name, crypto
  exempt, drop `dup_company`, #12); a `d14` stamp at held ≥
  `VIVEK_BOT_D14_STAMP_DAYS` (14) records r / mfe_r / tp1_hit — REPORT ONLY,
  it never closes anything (PR-16 reads it).
- **Report-only stamps (NEXT100 #2, 3 Nov; nothing reads them to decide):** new
  fills carry `adv` (the ADV the liquidity gates read; null = exempt) +
  `adv_share`, `score`, `rank`/`rank_of` (place among the run's slot seekers:
  decide() plans plus capacity-capped rows), `freed_by` {id, exit_reason} (the
  same-run close whose position slot it took), `trigger_bar` (read off the
  scan row's plan: the ringfenced plan_trade never copied it) +
  `trigger_bar_forming`, and on NASDAQ `earnings` {next, lookup: ok|failed}
  (`_earnings_dates` returns None on a failed lookup, still failing open). A
  still-open row at held >= `VIVEK_BOT_HORIZON_STAMP_DAYS` (max hold + 1 = 29;
  a runner past TP1) gets `horizon` {day, held, r, booked, tp1_hit} once, on
  the first in-session run; hc4-2's entry-cohort reads use it (hc4-1 runners
  already past day 29 are stamped late; nothing reads theirs). Stamps are
  guarded: a failure logs one WARNING and never costs the fill or the save.
- **Fill-bar and close stamps (22 Dec; report only, each in its own guard,
  optional on a row, never back-filled):** new fills carry `level` +
  `sma_window` (of the plan the bot walked to, so the row's `timeframe`, not
  always its `level_tf`), `level_asof` (the newest daily bar that plan was
  built on), `fill_bar` {date, open} and, only when the regular session was
  shut at the fill (in practice 16:00-16:15), `post_bell: true`; a later
  in-session run then writes `next_open` {date, open} once. Every close
  carries `closed_at` (UTC, `opened_at`'s format; the journal and the deck
  date and order closes by it). A close `run_market` books also carries
  `stop_bar` {date, open, low} (stop and trail exits; the exit day's bar,
  still forming) and `resting_stop` {hit, px, r} (rows that never reached TP1:
  what an order resting at the original stop would have got, before costs).
  Since 29 Dec 2026 a RULES close of a row that DID reach TP1 carries it too, as {hit, px, r, tp1, tp1_day,
  tp1_bar} (`vivek_run._resting_stop_tp1`): the same three read over the bars after the fill bar and before
  the bar TP1 was booked on (the row's own `exits` entry); `tp1_bar` true when that bar itself traded at or
  under the stop (order unknown from daily bars: counted as not touched). No key when the row has no single
  readable TP1 date, no `fill_bar`, or (stocks) the frame no longer reproduces `fill_bar.open`, whether or
  not a bar touched: a row never goes missing because of how it came out. The decision pack's "Where the stop
  is filled" section is the ONE read of it (`config.VIVEK_PACK_RESTING_*`: closes of rows opened from 22 Dec,
  at 150 closes or 30 Sep 2027, under 80 NO READ; the decision doc, "A. Where a stop gets filled";
  `tests/test_resting_stop_tp1.py`); the older before-TP1 table leaves the new rows out.
  Three nulls = never reached; NO key = not known, never "not reached": stock
  bars are dividend-adjusted, so an earlier touch counts only when the frame
  reproduces `fill_bar.open` within `VIVEK_BOT_RESTING_STOP_BASIS_TOL`, and
  rows opened before 22 Dec have no `fill_bar` (the decision pack says how many
  closes that leaves out; do not judge its table before about 20 Jan). A split
  divides `level` and both opens once, in `vivek_run._restate_fill_stamps`;
  never add them to `mark_sanity._SPLIT_PRICE_FIELDS`. A test that compares
  saved books must drop `closed_at` as it drops `opened_at`. Tests:
  `tests/test_fill_bar_stamps.py`, `tests/test_close_stamps.py`. An open stock
  row carries `last_trade_day` (22 Dec) while the share is not trading: the date of
  its newest bar with volume above 0, written once a whole session has passed
  without a trade (Yahoo fills a halted share's past days with flat bars of volume
  0) and removed by the first run that sees a trade or cannot tell. A row that
  closes with it on keeps it. The watchdog and the journal's Now cell read it;
  nothing decides on it.
- **Capacity:** 60 open across ALL markets (`VIVEK_BOT_MAX_OPEN_TOTAL`),
  $150,000 notional, one per symbol PER MARKET, **6 per sector PER MARKET**
  (`sectorcache.global_sector_load` warns when one real sector exceeds it summed
  across markets). Since hc4-2 a sector is its **GICS-11 bucket**
  (`VIVEK_BOT_SECTOR_GICS` folds Yahoo's and the ASX's labels — "banks" and
  "financial services" are one "financials"; vivek_bot `_sector_key`,
  sectorcache and app.js `sectorKeyOf` via `bot_rules.json` `sector_gics`;
  #13/#143). Sibling books are read fail-closed. A plan refused at the
  fill releases its slot to the next-ranked row (`VIVEK_BOT_REFILL_PASSES` 2).
- **Sizing:** fixed $2,500 (`VIVEK_BOT_POSITION_NOTIONAL`; 0 = old risk-% path),
  units = notional / entry, market currency. Dollars at risk vary with the stop
  (~$25–$625): position COUNT is the risk dial — never re-clamp `risk_pct` in
  fixed mode. New rows store `risk_usd` at the fill (`risk_usd_basis: "fill"`)
  and `sizing_mode`. Equity ($150,000) only scales guards and leverage.
- **Compare R, not dollars**: $ P&L is not like-for-like across the 2026-07-28
  resize or the SIZING 2 resize commit (restated rows carry `resized_at`);
  split any hc4-1 read there, not at a calendar date.
- **Management:** TP ladder + trail, 28-day time stop (pre-TP1, fires on the
  first in-session priced run with held > 28 CALENDAR days counted on the
  market's own date, never market days (`vivek_run._held_days`): day 29, or a
  stock market's first session after it, because the stop fires only in
  session (`time_stop.time_stop_due` models that weekend-or-holiday roll for
  display; nothing decides on it); the journal's countdown and the stalled
  strip count to that day; the boundary is one case table,
  `tests/fixtures/time_stop_cases.json`, run through `time_stop_due`, a real
  `run_market` and journal.js `timeStopOf`, NEXT100 #3), mark-sanity
  (`VIVEK_MARK_SANITY_PCT` 35%/60%; pauses on a suspect mark, alerts on the 2nd
  hit, accepts on the 3rd; only while the market is open). A split accepted by
  mark-sanity is restated (prices ÷ ratio, units × ratio, R unchanged, audited
  in `splits`). A listed ratio is a split only when the vendor's bar for the
  last mark's own session no longer holds that mark
  (`mark_sanity._own_bar_still_holds`: Low −3% .. High +6%,
  `VIVEK_SPLIT_RATIO_TOL` / `VIVEK_SPLIT_REBASE_TOL`, the High side wide enough
  for a dividend re-base); if it still does, the move was real and is booked as
  one (`tests/test_split_vs_crash.py`). A bar it cannot read keeps the old
  answer. MAE/MFE fold every accepted mark and exit fill. Held names with
  a missing/stale frame are refetched first; a mark off a reused cache frame
  older than `VIVEK_BOT_MAX_MARK_AGE_H` (2h) is UNPRICED (`unpriced_runs`; the
  watchdog warns from 3 runs, red at 10).
- **Closes:** one writer (`vivek_journal._close_remaining`) for stop, time stop
  and hand close; new closes drop `unreal_r`/`unreal_usd` and KEEP
  `day_marks` (the loss guard measures the closing day from it); stops record
  `stop_slip_r`. Hand closes are emergencies only (`close_position.yml`
  `journal_type=bot`, or the journal's collapsed "Emergency close" folds →
  `/api/close`); `swing`/`scalp` edit the retired legacy journals. A hand
  close at a price that is not a finite number above zero is refused with the
  book untouched (`close_bot_position` and the batch pre-check; `/api/close`
  already refused one, a "nan" typed into close_position.yml did not).
  `vivek_run._restamp` is the one writer of `summary` + `guard` after a close.
- **A bot-run crash fails the scan run after publishing.** Broker code and
  the scan engine (`vivek.py`, `scan.py`, `run.py` and their publishers) read
  `config.NAME` directly, never `getattr` with a default
  (`tests/test_bot_config_reads.py` lists the files).
- **`scanner/broker/vivek_bot.py` is RINGFENCED** (never autonomous): only
  mechanical or monotonically TIGHTENING changes, flagged in the commit.
- **`data/sector_map.json` is a SIGNAL path**: `vivek_run` merges sectors into
  the rows `decide()` sees (blank fields only; scan rows → universe file →
  cache), seeded from the open book. A sector-less row is exempt from the cap,
  so cache edits are trade changes. Crypto uses `crypto-major`/`crypto-alt`. A
  refresh that failed (it broke, could not write the map, or got no answer for any
  name asked) exits 1; scan.yml prints a warning on the run page and scans on.
- **Session gate and shut days** (owner, 2026-12-22): every fill, stop, target,
  trail and time stop sits behind `vivek_journal.market_open` (the delayed
  session window, `VIVEK_JOURNAL_SESSION` + `VIVEK_JOURNAL_FEED_DELAY_MIN`).
  `time_stop.no_session` is the ONE definition of a shut DAY: a weekend, or a
  full-day closure in `config.MARKET_HOLIDAYS`; crypto has none. `market_open`
  and `time_stop_due` both read it, so the journal counts to a day the engine
  can act on. The gate holds the RULES, never the owner: an emergency hand
  close still books on a closure (pinned; the slot it frees waits for the
  next session). A run on a shut day still prices, guards and SAVES the book
  (the freshness alarms read `updated_at`) and records no skips; the scan log's
  bot line says why (`vivek_run.shut_all_day`: "... | NASDAQ is shut all day
  (Christmas Day): nothing opened, closed or time-stopped"). `bot_rules.json`
  publishes the table as `market_holidays` and journal.js adopts it
  (`adoptHolidays`; no date is typed in the browser); the stalled strip asks
  journal.js for each row's day (`window.VivekJournal.timeStopOf`, handed the
  strip's own rules read; `marketDay` for a runner's days held), so the strip
  and the Time stop column count to one day (both are repainted every 3
  minutes, the strip unless somebody is using it). A scan that ran on a closure has no close newer than the last
  session's for any name, so the journal's stale badge waives exactly that
  much (`staleAge` against `shutAge`, measured from the prices file's
  `generated_at`) and the headline says once "ASX shut Fri, 25 Dec (Christmas
  Day): prices from the last trading day". The check-in script carries its own copy of
  the roll (`time_stop_day`, held to the engine by
  `tests/test_vivek5_checkin.py`) and prints "was SHUT all day" under that
  market's scans.
  The table must not lapse: the watchdog raises CRITICAL `holiday_table`
  (one finding for the whole table) from `WATCHDOG_HOLIDAY_TABLE_MIN_DAYS`
  (45) before the earlier market's last listed closure, and a second,
  `holiday_table_lapsed`, the day after a market's last one. Extending it is
  ONE edit, in config: the whole year, both markets together (the case
  table's `holidays` block is a checked subset). Pins:
  `tests/test_shut_days.py` (a real `run_market` on a closure books nothing;
  the same run with the table emptied books everything), the case table,
  `test/time_stop_cases.test.js`. Known gaps on 22 Dec, none of which
  decides a trade: the deck does not say a market is shut (the Discord
  digest does); nothing on the
  journal says a market is shut before that day's first scan. Two limits DO
  decide trades and are the owner's call (the decision record's "Not
  covered"): half days and one-off closures are not in the table.
- **`bot_rules.json`** carries rules AND state (`open_total`, `closed_total`;
  `null` = unreadable), `rules_exits` (a classification,
  not a gate), `market_holidays` (the closure table the session gate
  reads) and `fail_open` (per market, the last in-session run only: fills
  taken past a gate that could not be answered, plus `sector_merge_failed`;
  counting only, `vivek_run.LAST_FAIL_OPEN`; while the sector cap cannot see its
  rows it also carries `sector_rows`, `sector_rows_blank`, `sector_cap_off_runs`
  and `sector_cap_off_since`, which the watchdog raises as `sector_cap_<market>`);
  unenforced limits sit under `not_enforced`. Readers: status.js, journal.js, the deck, the evidence brief.
  Moving the cap or the notional also moves the close ceilings and fallbacks
  (`close.js`, journal.js, `vivek_run.CLOSE_BATCH_MAX`, close_position.yml,
  status.js `FALLBACK_CAP`, system.html) — `tests/test_close_ceiling_parity.py`
  names every one.

**Loss guards** (`vivek_guard.py`): daily 3% / weekly 6% of equity per market
($4,500 / $9,000). P&L is WINDOWED off `day_marks` (each position's mark
carried into the session), so windows telescope to whole-life P&L;
`_stamp_day_ref` runs BEFORE `_mark_sanity` so an overnight gap lands in the
session it gapped into. Closed trades are windowed too. Weekly = 7 calendar
days incl. today. **Fail closed:** an unpriced position is valued at its stop;
an unreadable week is an `unmeasured` breach; NaN-safe. A breach halts NEW
entries; it never liquidates. The status lamp shows it AMBER (the machine
working), not red.

**Kill switch** (`kill_switch.py`, after every finished scan; the half-hourly
cron is the fallback): each market's session over the
market-local day via `vivek_guard.session_pnl` (live quote, else `last_mark`);
it does NOT value unpriced rows at the stop; limit 0 = off. A breach flattens
only the broker holding that market (`VIVEK_KILL_SWITCH_BROKERS`; asx is
paper-only; a missing market falls back to Bybit-then-Alpaca with a WARNING).
No LIVE key is set. Alpaca's PAPER pair is, so a NASDAQ fire tells that paper
account to close everything and cancel its orders; the Bybit testnet key has no
secret, so a crypto fire reaches nothing. It never edits the book. If the book
cannot be read it says nothing was checked (an `::error::` line, the run stays
green), never OK. Its verdict goes to the watchdog step of the same job through
the file `KILL_SWITCH_RESULT` names (report only, believed for
`WATCHDOG_KILL_SWITCH_RESULT_MAX_AGE_MIN` 30 min): the `check` job stays green
and the `watchdog-alarm` job carries the red.

**Review flags.** `review_flags()` runs in `plan_trade` AFTER every rule said
take and only adds a key — **a flag is not a gate**
(`test_a_flagged_plan_is_still_taken_because_a_flag_is_not_a_gate` must never
be "fixed"). Flag when 1R ≥ `VIVEK_BOT_REVIEW_DAILY_LOSS_PCT` (7.5) % of the
daily limit ($337.50 = a 13.5% stop at $2,500; asserted below the ~13.9% the
25% stop cap allows). Ticket → book row → `_notify_reviews` (NOTICE, rate 0,
one message per run, worded as ALREADY TAKEN). Renders on closed rows too; an
absent `review` is not an empty list; restated rows keep `review_before`.

**Resizing** (`scripts/resize_book_notional.py`, run by `resize_book.yml`): a
restatement, not a trade — entry, stop, `risk`, TPs, marks, exits and `_r`
fields frozen and verified; CLOSED rows never touched; sized off
`signal_entry` against `entry - risk` (the ORIGINAL stop) via
`vivek_bot.size_position`; review flags rescaled; dry by default, idempotent;
`--check` exits 0 at target / 3 pending / 4 un-restatable row / 2 refused.

**Cycles and the decision pack.** **w3-1** (2026-08-02 → 2026-09-21, the
weekly/3d gate) ENDED; its n=30 read is a KILL (−0.192R/trade). **hc4-1**
(2026-09-21 → 2026-11-02) ENDED with PR-0, PR-1 and PR-6 TRIPPED (27-28 Oct).
PR-1's trip was held under the replay veto (set 3 Nov, below) and read once
more on 16 Nov: −0.264R over 42 closes against −0.15R, TRIPPED, final. Its
response (no new 3D reclaims) went in with hc4-3 on 22 Dec.
**hc4-2** (2026-11-02 → 2026-12-22) ENDED on the owner's ruling. Its
entry-cohort lines keep their dates: PR-9, PR-14 and PR-15 have every entry
in and are read on 24 Dec, PR-10 on 30 Dec, PR-12 on 11 Jan 2027 (first read
22 Dec: −0.162R over 20, HOLD); PR-11 and PR-13 got no entries and cannot be
read; PR-16 stands at 29 of 40. Never pooled with a later cycle's.
**hc4-3** (2026-12-22 → 2026-12-24) ENDED on the owner's ruling, with no lines of its own.
**hc4-4** (`VIVEK_BOT_CYCLE_TAG`) is live from 24 Dec; the journal's per-cell
board reads `cycle_tag` + `entry_cells` from `bot_rules.json`. **A new cycle
adds its row to `config.VIVEK_BOT_CYCLES` (tag, first day) and to `RULE_SETS` in
`public/js/util.js` (the same, plus one plain sentence on what changed) in the
commit that changes the tag**: the pages print the day, never the tag (the System page once)
(`tests/test_js_config_mirrors.py`).
`docs/DECISIONS_2026-10-14.md` holds the OWNER items and a frozen register
PR-0..PR-21, pinned to `PREREG` in `scripts/decision_pack.py`
(`tests/test_decision_pack.py`; moving a line means editing both). Every line
carries its `cycle`: PR-0..PR-3 read hc4-1's rules closes (PR-0 and PR-1
TRIPPED; PR-2 CLEAR on its 20 Nov second read, −0.235R over 31 ASX closes; PR-3
on HOLD for good, −0.115R over 15 on 16 Nov and at most 27 of the 30 closes its
second read needs), PR-4..PR-8 are decided off the book (`OFF_BOOK_READS` in
the pack logs what came of each; a new read edits that log), PR-9..PR-16 read
hc4-2's rows, PR-17..PR-21 read hc4-4's entries (frozen 24 Dec 2026, his
number 18; "not started" until a row carries the hc4-4 tag): PR-17 the cycle
(40 entries at −0.25R, then 80 at −0.15R), PR-18 the weekly reclaim (30 at
−0.30R, then 60 at −0.15R), PR-19 the two break setups pooled (15 entries, or
those taken by 31 Mar 2027 if sooner; under 10 by then is NO READ, "cannot be
read live, decide from the replay"; the only line that asks the date, which
every test hands it), PR-20 ASX against the NASDAQ entries of the same entry
weeks (15 ASX entries; trips on a 0.30R gap alone) and PR-21 the GO line
(`kind: "go"`, `evaluate_go` / journal.js `prEvaluateGo`: PASS when the average
R less 2.5 week-clustered standard errors is above 0 and no market with 40 or
more entries is under −0.10R; first read at 150 entries over 20 entry weeks,
one final read at 300, then NOT PASSED: the rule set is replaced, not tuned).
Never pooled with another cycle's. PR-16 is a SHADOW line (`kind: "shadow"`): the day-14 what-if
against the rules' own result, per market — it reads the `d14` stamp and never
closes anything. Each hc4-1 checkpoint is read ONCE on the day its n-th rules
close lands (+ one second read), never rolling. **Set 3 Nov 2026 (NEXT100 #5,
owner-approved):** PR-1 carries its replay-veto read as data (`veto`: +0.054R a
trade over 689, the 3 Nov replay on hc4-2 code), so its first-read trip HOLDs
until the 40th hc4-1 3D-reclaim rules close and is then read once more at
−0.15R, FINAL (no second veto); hc4-2's live lines PR-9..PR-15 carry
`read: "entry"`: each reads the line's first n hc4-2 entries (entry_date, then
opened_at, then symbol) at their time-stop horizon (a runner's `horizon` stamp
R, else a rules close's realised R; a hand close before the horizon leaves
the cohort), on the day the last of them (and every versus entry up to the
cohort's last entry date) gets there. Beside every read the pack prints the
SE of the mean R, the ISO entry weeks and the replay's same-cohort same-weeks
figure from `data/research/decision_replay/summary.json` (schema 1, in the
decision_pack docstring; each replay on main commits it and the pack prints its
date; under 10 trades it says "too few to read"). The pack values an open row at
booked + open R (`realized_r` + `unreal_r`) and dates time stops with
`time_stop.time_stop_due`; it stays stdlib-only (it imports scanner.config,
scanner.time_stop and scripts/alert_edge_report.py, all stdlib);
`python scripts/decision_pack.py` prints verdicts. The journal's checkpoint
strip is its JS mirror (`journal.js` `PREREG` + `prEvaluate` +
`prEvaluateShadow`), one list per cycle, newest first: the register literal is
pinned key for key and both evaluators run `tests/fixtures/checkpoint_cases.json`
(`tests/test_checkpoint_mirror.py`, `test/journal_checkpoints.test.js`), so a
register change edits the doc, the script and the JS together. On screen the
register is said in plain words worked out from its own fields (`prPlain`,
`prWord`, `checkpointFold`: "Failed", "Undecided", "Too early"; the id small at
the end of the line), inside one shut fold at the foot of the results card that
counts its failures on its own line. A line whose cell is no longer in
`bot_rules.json` `entry_cells` ends "Done: the bot no longer buys these."
(display only, outside the pinned register). Items 1 (drop
the 3D reclaim; it waited for the replay-veto figure, and PR-1 has since
tripped for good) and 5 (crypto slots) were NOT approved. The 3 Nov replay on hc4-2 code (the decision pack's "What the 3
Nov replay said"): stock 3D reclaims +0.054R/trade over 689 (over the veto's
+0.05R line), V7 no-ASX the first variant to PASS the gate, V9/V10/V11 and the
day-14 cut fail, and on hc4-1's matched trades the replay lost what live lost. **Rules vs owner:** an absent `exit_reason` is a human
act; a rules exit is `config.VIVEK_BOT_RULES_EXITS` (stop/time/trail/target,
NEXT100 #9), the ONE definition behind every rules-close figure: APPEND-ONLY,
lowercase, never "manual" (`tests/test_rules_exits.py`; a new close path must
add its reason there). Python readers import it; `bot_rules.json` publishes it as
`rules_exits`, and the `MECHANICAL_EXITS` literals in app.js, journal.js and
status.js are only offline fallbacks pinned to config. The
two records print separately, never pooled; evidence strips stay INERT (no
controls or calls-to-action).

---

## Data and engine truths

- **One fetch entry point:**
  `scanner/data.py::fetch(market, tickers, period, interval, ref_prices)` for
  every caller. Stocks → `download()`; crypto with
  `CRYPTO_DATA_SOURCE = "exchange"` → `exchange_data.py` (keyless; revert = one
  line). Venues from a US runner: `data-api.binance.vision` answers,
  `api.binance.com` 451 / `api.bybit.com` 403, Coinbase answers (no 4h). Probed
  on BTC; a refusing venue is dropped for the run.
- **A ticker is not an identity.** A source's latest close must sit within
  `CRYPTO_IDENTITY_TOL` (0.40) of CoinGecko's price or it is rejected for that
  coin (nothing confirms → left out, never refilled from cache; exchange mode
  has its own cache file). A HELD coin must reproduce its stored `anchor`
  [date, close] within `CRYPTO_ANCHOR_TOL` (0.15) — a real past close, never a
  mark. Bars older than `EXCHANGE_MAX_BAR_AGE_DAYS` (1) skip the venue. On a
  CoinGecko outage coins anchor to their last checked cached close, else are
  REFUSED. Quantised Yahoo crypto series are refused. PhaseMap and Momentum
  crypto stay on Yahoo by scope.
- **Cloudflare cannot reach Binance**: the chart fetches Binance bars/quotes
  from the BROWSER (proxy as fallback; server Binance off unless
  `PRICES_TRY_BINANCE=1`); a fallback series outside the identity band shows
  "price source unavailable".
- **Frame cache:** back-fills dropped tickers up to `FRAME_CACHE_MAX_AGE_DAYS`
  (10), never past (a fossil can fabricate a stop-out); never saves an empty
  dict; a reused frame is a tagged copy whose ORIGINAL `fetched_at` keeps
  ageing (`data.mark_age_h`, unknown = inf). Rows publish a sparse `price_age`.
  A reused frame also keeps the last bar it was fetched with. Since 24 Dec
  2026 (owner, his number 9) the VIVEK scan judges that bar, forming or
  final, at the frame's own ORIGINAL `fetched_at` and never at its own clock
  (`data.judged_at`, `scan._completed`): a bar that was still forming at the
  fetch is dropped like any forming bar, on that day's later scans and on a
  later day's, so an intraday price is no longer graded as the day's close.
  A reused frame whose fetch time cannot be read loses its last bar (unknown
  is treated as forming). Published rows only: no bot rule moved (the bot
  already refuses to fill off a reused frame), and the prices file's mark is
  still the frame's last price, with its age. Before the fix 16.5% of rows
  read a different last close next session after a scan that reused frames,
  0.9% after one that downloaded every name; no ASX scan has reused a frame
  since the 22 Dec sweep fix, so the fix is proven by its tests, not yet by a
  live scan (`tests/test_reused_frame_bar.py`).
- **Yahoo takes back daily closes it has already served** (US from about 20:15
  New York, ASX indices yesterday's close during the next session). The NEWS
  page's index and sector cards publish the two `closes` they were measured on,
  and `sectors.carry_forward` keeps a close a later read has lost; movers are
  ranked on one session only (`MOVER_SESSION_MIN_SHARE`).
- **The download's second pass asks only for names Yahoo has carried**
  (`data.carried_by_yahoo`: the frame cache's). Every name is still asked in the
  first pass, and with no cache every failure is swept, as before.
- **Bar-final:** `config.BAR_FINAL` is the one table (ASX 16:40 Sydney — the
  auction reaches Yahoo ~20 min late; NASDAQ 16:30 New York); the Ignition,
  Momentum/Specs and digest ASX gates derive from it. Exceptions: the ledger's
  ASX 16:45 and the US digest's 16:05. Shared clock `scripts/_marketclock.py`;
  pins `tests/test_bar_final.py`. Frame ages use the market's calendar. At the
  after-the-bell scan (16:00 to 16:15) the bar is not final: 72.7% of ASX rows
  read a different last close a session later, typically by 0.42% (NASDAQ
  5.5%, 0.061%).
- **Light-run study** (22 Dec, report only,
  `data/research/light_run/summary.md`; regenerate with `python3
  scripts/research/light_run_study.py --write`, helpers with `--self-test`):
  157 of the 162 hc4 fills booked in session were already on the previous
  close's list in the same cell (113 of 120 on the first scan stamped once
  the bar was final). 5 were not (CEH, PPS, OBL, AEP, GOMINING), and for CEH,
  PPS and AEP the reading the bot followed was the wrong one: a lost bar on
  13 Oct, one scan's different older prices on 28 Sep. The other 25 fills
  were booked by the closing scan, 24 of them stock fills in the 15 minutes
  after the bell, which a signal run placed after bar-final cannot book.
- **Holidays:** `config.MARKET_HOLIDAYS` is the dated full-day closure table
  (asx, nasdaq; from 2026-09-01 to the end of 2027; early closes not listed;
  re-checked 22 Dec against the price archive's precedents, two calendar
  libraries and the exchanges' notices: none wrong or missing, the ASX trades
  Mon 26 Apr 2027; a one-off closure such as a day of mourning has to be
  added by hand when it is announced, with the same date in `EXTRA` in
  `tests/test_market_holidays.py`, or CI is red). Since 2026-12-22 the bot's session gate
  reads it (above: nothing is booked on a closure). The decision pack lists
  the time stops a closure moved and audits anything the book dated on one
  (`shut_day_bookings`; after the ruling that is a FAULT line, printed when
  the pack is run: no workflow runs it). PhaseMap treats a closure like a
  weekend: no after-close run starts and the nightly carries its last scan
  instead of scanning the same bars again (`session.latest_trading_session`,
  through the same `no_session`). Momentum never calls a bar from the newest
  finished session too old (`run.newest_session`, the same way): one run on the
  last day of a four-day close, while a download blocked on the first day back
  still keeps the old file and shows STALE.
  Nothing else DECIDES on it: the VIVEK scans, the other lenses, the digest's
  send gate and the freshness probes treat a holiday weekday as a session, so
  a scan still runs and the digest still goes out, with one line saying the
  market was shut (`morning_plays.shut_note`, below). The NEWS page's headings
  read `shut` off each market's block in `sectors.json` (`sectors.py` `_shut`,
  through the same `no_session`: true from the first day with no session until
  the next open, weekends included; written every run, never carried), so a
  shut market reads "What happened (last ASX session)" or "(last US session)",
  never "in progress" or "overnight" (`tests/fixtures/news_heading_cases.json`,
  run by the writer's test and the page's). The displayed time-stop
  days (the digest's capacity line, `bot_rules.json` `capacity`, the journal)
  follow `time_stop_due` (`tests/test_market_holidays.py` pins the table,
  `tests/test_shut_days.py` the gate and the capacity line,
  `test/time_stop_cases.test.js` the journal).
- **NaN discipline:** guard with `not (x > 0)`, never `x <= 0` (#63 — a NaN risk
  passed every gate and disarmed the guards; publish-time scrubbing never
  reached the in-memory rows the bot reads). Publish via `output.write_json`.
  `rsi()` is NaN in warm-up and on halted series. `supertrend` is a numpy loop,
  bit-identical to the old one (not vectorisable) — keep it.
- **`sma_proxy`** marks a plan measured on < 200 bars; reported, never filtered.
- **`is_product`** (`scan.py::_product_tag`): display-only fund/LIC/preferred
  verdict, word-boundary matched (the bot's substring matcher finds "ETF" in
  "NETFLIX"); LIC pattern plural only; preferred units, classes and preference
  shares and equity units since 2026-12. It is WIDER than the bot's own fund
  test, so a tagged preferred line or LIC can still be in the book (HBANP);
  Momentum's product filter borrows the same patterns.
  `true`/`false` beat the keyword guess,
  absent falls back to it. Fenced both ways (`tests/test_product_flag.py`).
- **HIGH CONVICTION**: `scanner/conviction.py` is the one definition; Python
  readers import it, app.js/chart.js carry it as a JSON literal pinned by
  `tests/test_conviction.py`. On screen it is the plain "Bot cell" tag (hc4-2,
  PR-6). The tag's title and the expanded row carry each
  cell's live rules record for the current cycle (app.js `cellRecord`, held to
  the journal's `cycleCells` by `test/journal_checkpoints.test.js`; 2 Nov).
- **Universe:** crypto pages CoinGecko at its 250 cap. The peg rule only ever
  REMOVES names (ticker shapes, an explicit list, name words, a behavioural
  dollar-peg net); gold/silver tokens stay. Re-run `crypto_source_check` after
  a universe change. Failed directory fetches fall back to
  `data/universe_cache/`.
- **The win chance** (`scanner/plan_odds.py`, 2026-12-25; DISPLAY ONLY): how many in 100
  plans of this shape make money, reach target 1 or hit the stop first inside 28 days, from
  the stop, target 1 and the daily range alone, nothing fitted. Right on 18,812 setups it had
  never seen (said 52.5, was 52.4; said 45, 60, 65, was 46, 61, 64). `run.py` works it out
  beside the rows (`vk["plan_odds"]`, in its own try) and `scan.published()` stamps `odds`
  {w, t, s} on the published copy only: the bot never sees it (`tests/test_plan_odds.py`).
  Only on rows like the ones tested (`config.ODDS_*`: an armed A+/A long, no fund, a stop 1%
  to 80% away, a daily range of 1% or more, the bot's floors AS THEY STOOD then, never its
  live ones); any other row shows nothing. **A high chance is a near target, not a
  better trade:** 60 and over won 63 in 100 and made no more money, and on the ASX a broker's
  A$6 minimum on A$2,500 takes 65 down to 45. So never colour it, make a high one stand out,
  or word it as if it paid more. On the deck "55% win" under the price (nearest 5), ODDS after
  SCORE in the sort, the rest in the opened row (`test/plan_odds.test.js`). Formula and floors
  are frozen: a change is a new test. The tests' table, `public/data/plan_odds_test.json`
  (copied into the e2e fixtures), is written by hand, no scan writes it, and its figures are held
  to the decision doc. **Coins and far stops** (over 25% away; the bot never buys those, the deck
  lists them) sat their own two tests the same day (he: "I want the nubmers to run on crypto nasdaq
  asap"; the decision doc, "the win number on coins"). A coin gets 28 trading days, not 21, and
  0.28% in fees. Makes money, said and was: coins 49.0 and 44.8 over 1,392 setups (single
  half-years up to 23 out), ASX far stops 48.7 and 43.0, NASDAQ far stops 49.0 and 49.3. Which of the
  three passed where is `config.ODDS_SHOWN`; one that failed is not published there (no `t` on a
  coin with a near stop, only `w` on an ASX plan with a far one). A coin is held to the scan's
  clock (its last closed UTC day or the one before), never to the list's newest bar: Yahoo serves
  a coin's closed day about 7 hours late. **The key** ("There needs to be a
  key somewhere to indicate what 45% win acutally means"): `#odds-key` in index.html, one line over
  the list and the rest on a tap; plain markup, its figures the tests' own.
- **The sector word** (`scanner/sector_labels.py`, 2027-01-01; DISPLAY ONLY, fenced both ways in
  `tests/test_sector_labels.py`): GOLD, COPPER, FINANCIALS, from `config.SECTOR_LABELS` and no
  other list. Three files, one writer each. `data/sector_labels.json` is the table, one line a
  ticker {label, also, name, why}, 3,462 names: every miner and energy name was read twice blind
  and then a third time, the ASX ones against their own announcement headlines of 2026 (1 Jan
  2027); everybody else once, held against Yahoo's industry. **People edit it and no workflow
  may**: it is kept OUT of scan.yml's `SHARED` list on purpose, because `push_paths.sh` puts back
  a run's own copy of every path it lists, changed or not, and a hand edit merged while a scan ran
  would be undone without a word. `data/sector_labels_new.json` is the scan step's: listings not in
  the table yet, named by rule (a miner by the metal in its name, or Yahoo's industry where its
  description agrees, else MINING or ENERGY; anybody else by the ASX's group, or Yahoo's industry
  and sector on NASDAQ; at most 5 questions to Yahoo a run, most runs none).
  `public/data/sector_labels.json` is what the pages read, rebuilt each scan, written only when a
  word changed. Those two go to the push only when the run changed them, for the same reason.
  - **To change a word:** edit its line, run `python -m scanner.sector_labels --format`, commit
    both files. `--check` lists the new and the renamed names a person should look at. ENERGY is
    only ever a rule's answer: a looked-up name says oil and gas, uranium, coal.
  - A producer takes the metal that earns most, an explorer the one it is working on now. So BHP
    is COPPER (54% of its earnings in the year to June 2026), not iron ore. Some go stale: a
    company that changes metal keeps its old word until somebody edits the line.
  - **Never write the word into a row's `sector`**, in Python or in the browser: that field is the
    exchange's own label, and the bot's fund test, its 6-per-sector limit, FUND / REIT and the
    deck's n/6 chip read it (it names the bot's own group, "MATERIALS 6/6", because a GOLD row
    under "SECTOR 6/6" read as six gold). Never stamp it in `scan.published()` either: the bot's
    command line reads that file back.
- **The published payload** is `scan.published()`: a COPY with caps/sectors on
  rows — never the rows the bot reads. Caps > 30 days old show their date.

---

## Lenses

**PhaseMap.** Each market is scanned on weekdays once its own daily bar is final
(2026-12-22, finding #76): ASX from 16:45 Sydney, NASDAQ from 16:30 New York,
crypto from 08:00 UTC (`CRYPTO_DAY_READY_UTC`; Yahoo serves the closed UTC day
hours late). The 08:30 UTC run of all three is the backstop, crypto's weekend
scan and the red alarm; behind a day's after-close runs it only downloads again a
market Yahoo had cut short (the ASX on 10 of its 18 fresh scans to 22 Dec).
`session.newest_bar` is the one answer the gate and the carry both ask, and the
gate reads GitHub's run list BEFORE it checks out main, so a scan that lands in
between is not started twice. So the three markets normally carry different days,
and one Melbourne day can hold two scans of a market: tell scans apart by
`as_of`, never by `run_date` alone.
`phasemap.run` exits 0 published / 3 carried (no new completed bar, exchange
holidays included, crypto too; records re-published with `carried_from`, or
nothing written when the file already has today's `run_date` or a rescan found
exactly what it holds) / 4 refused (coverage < `PUBLISH_MIN_COVERAGE` 0.5; last
good files kept) / 1 failed. A last scan that covered under `CARRY_MIN_COVERAGE`
(0.80; crypto 0.60, `CARRY_MIN_COVERAGE_CRYPTO`) is downloaded again before it is
carried, and gives way only to one with more names. The
weekly replay (`phasemap.backtest`) refuses under the same 0.5 floor (exit 4, a
warning in `lens_backtest.yml`; last week's files stand), and its `--limit`
writes to scratch. PhaseMap's stock bars go on to Specs inside both jobs
(the weekly one hands over the ASX only; `--frames-out` / `--frames-in`, a pickle in `$RUNNER_TEMP`, at most
`SPEC_FRAMES_MAX_AGE_H` 2 hours old); without them Specs downloads its own,
unless its list already reads to the newest session (exit 5: only `checked_at`
moves, which the page's 30-hour age badge reads, so a weekend is not "old") or the
run is an after-close one (`--no-download`). A run of NASDAQ or crypto alone runs
no Specs.
`phasemap.yml`'s
scan step never fails; commits gate per market; a bad market turns the nightly
red after the healthy ones land. Header: `run_date` (Melbourne), `as_of` (the
newest completed bar at least half the names have), `fetched`, `carried_from`.
Chart files rewrite only on byte
change; 2 dated snapshots kept; `--limit`/`--tickers` write to scratch unless
`--publish`. Publishing knobs live outside `PhaseMapConfig` (no RULESET bump).
The tree must not mention `IGNITION_`. Inverted-looking grades and crypto on
Yahoo are OWNER (spec) items. `RULESET_VERSION` is 1.4.1 (owner, 2026-12-24:
a quiet range that ends with no sweep is dropped, so a later sweep takes the
current 40-bar range; a band one price wide is printed as that one price and a
floored edge without its trailing zeros ("0.00000001"), on the cards, the
ladder and the chart (`fmt_band` / `PM.fmtBand`, one case table,
`tests/fixtures/phasemap_band_cases.json`; the data is still a band, and a trap
card's equal lows or highs keep "1.300–1.300"); no HALT RISK from zero volume on a name the feed has no
volume for at all. The hit-rate sentence is silent until the next Sunday
replay writes the statistics at 1.4.1. 1.4.0, 2026-12-22:
the zero-volume HALT RISK tag, gapped targets consumed, the range cleared on
reset, bands never at zero or one price, "closed through" on the cards).
**In the weekly replay a signal whose price never came back to its entry level is no
purchase** (fixed 23 Dec, with his number 21; `harness._entry` is the one way a purchase is
counted). It used to be booked at the signal day's close, which nobody could know on the
day, and made-up prices with nothing in them printed +1.9% at 20 sessions that way. It still
counts for the T1 hits, the stalls and the counts. The random line beside the gains
(`random_baseline`, `matched`) is the signals' own orders put down again on random LATER
days. A lead over it is no sign of good picks: the same orders the same day on 20 shares about
as jumpy gained about as much at 20 sessions (lead -0.02% on the ASX, -0.01% on NASDAQ, errors
0.2; run 51265046176, 23 Dec). A stats file says how it counted (`fill_rule: "touch"`); one without the field is an
old one, and the Insights page says it reads too high. **The T1 hit rate is not an edge:**
prices with nothing in them hit T1 42% to 44% of the time (published: NASDAQ 41%, ASX 30%),
and it still counts signals nobody could buy (stored ASX prices: 35.7% of all, 29.8% of those
that could be bought). Since 24 Dec 2026 (his number 22) the Insights page says so: every card
that prints the rate ends in one muted sentence (phasemap-insights.js `T1_NOTE`, the same words
typed in the page), and the old "Liquidity is the edge" card is "Liquid names and thin names,
counted apart" and claims none (`test/phasemap_page.test.js`). Never word a PhaseMap figure as
an edge. No signal, zone, grade or ruleset moved.

**IGNITION** (REPORT-ONLY). COIL: SMA 9/26/43/200 within 12%, ATR% bottom 25%
and 20d volume bottom 35% of a 2-year window, ≥50% under the 3-year high; a
COILED row also needs the trigger's base-turnover floor (2026-10-15: untraded
sub-cent "flat bases" filled the ASX list; triggers unchanged, no bump).
TRIGGER (completed bar): coiled in the prior 10 bars, close > the 60-bar base
high, volume ≥ 3× its 20-day average, ≤60% over the 9-SMA, turnover floors.
Stop = max(base low, base high − 1 ATR); exit next open after a close under
the 9-SMA; no TP ladder. States IGNITING → RUNNING → CLOSED (kept 20 bars) and
COILED; `provisional` = the forming bar qualifies. A last-bar trigger prices
off the forming OPEN (at/under the stop = `gap_below_stop`, no trade). Any
threshold change bumps `IGNITION_RULESET_VERSION` (1.0.0). Calendar windows
rescale by `engine.bars()`; every market needs an entry in every
`*_BY_MARKET` dict (gated).

| | crypto | ASX | NASDAQ (Global Select only) |
|---|---|---|---|
| bars/yr · floors base / trigger day | 365 · $1M / $3M | 252 · A$100k / A$300k | 252 · US$1M / US$3M |
| cost RT · data-age ceiling | 0.30% · 3d | 1.0% · 5d | 0.5% · 5d |
| regime · design case (never scored) | BTC · QNT | `^AXJO` · DTR | `^IXIC` · none |
| forward bucket from | 2026-09-28 | 2026-09-29 | 2026-10-08 |
| replay vs random timing | +1.15R, CI −0.06..+2.59, P 0.062 | +0.42R, CI +0.12..+0.73, P 0.009 | +0.06R, P 0.24 — "no edge shown" |

Replay honesty: realised trades only; baseline = random timing on the same name
within ±182 bars, draws filed by their parent trade's date; the statistic is
`versus.random_timing`; the grid is robustness, never a menu; trail-26 is the
pre-registered forward comparison; a Sunday cron per market replays so the
forward bucket fills. Trading it needs the forward bucket to beat random timing
AND the owner's ruling; random timing has since proved too easy an opponent, and
the four-way test (23 Dec) did not show a lead over similar shares (213 trades,
too few to judge); since 24 Dec 2026 (his number 22) the panel's evidence line
ends in that sentence on ASX and NASDAQ (ignition.js `randomNote`; crypto, which
did not sit the test, says only that random days are easy and no lead over
similar coins has been tested; `test/ignition.test.js`). Fences (`tests/test_ignition_fences.py`, both ways):
nothing in `broker/`, vivek, scan, conviction, confluence, morning_plays or
run.py reaches the lens. NASDAQ bars count as forming until 16:30 New York. A
stale stock tape (> `IGNITION_LAG_RERUN_SHARE` lagging) reruns a backstop and
shows STALE. Mini charts: `<market>_charts.json`, display only, drawn only when
its `generated_at` equals the screen's; a failed sidecar write fails the run;
contract in `scanner/ignition/thumbs.py`. Porting a market: the
`port-ignition` skill.

**MOMENTUM** (REPORT-ONLY): one market per run, the newest due
(`scripts/momentum_due.py`, stdlib): stocks from their bar-final until the next
open, crypto from 08:00 UTC, once Yahoo serves the day that closed (at 00:30
the file was a day behind); completed bars only; a run that can screen nothing
(a blocked download with nothing cached, or every bar over 3 days old) keeps
the last good file (exit 3); a bar from the newest finished session is never
too old (`run.newest_session`), so on the last day of a four-day close the run
publishes that session's list again; own group, assert_staged on
its one path, no WATCHDOG entry; shorts labelled from its own replay. The page
remembers its market (`mo-market`); `?m=` wins.

**BEST BUYS** (REPORT-ONLY, 2026-12-26; the brief is
`docs/BEST_BUYS_BRIEF_2026-12-26.md`). Daily completed bars, ASX and NASDAQ,
every number in `config.BEST_BUYS_*`. Liquid: 20-day average turnover of
A$300k / US$3M, at most one day in 20 with no volume. Strong: close above the
50-day average and at or above 0.99 of the 20-day, in the top 45% of the 60-day
high-low range, RSI(14) 48 to 72. STILL COILED adds: close above the 20-day, a
5-day change above -1%, the 60-day closing high more than 10 bars ago and at
least 2% above the close, ATR% in the lower half of its last 200 bars, the 9,
26 and 43 EMAs within 6% of the price of each other. BROKE AND RETESTING: a
60-day closing high 1 to 10 bars ago, the close 1% to 9% under it. He marked
the coiled half 10 of 10 and the retest half 13 of 24, and no number split his
yes from his no there, so it has no "extended" cap: he prunes with the page's
"Not this one" button, which hides a row on that device only (localStorage
`bb-hidden`; no KV, no stars). A rule number change bumps
`BEST_BUYS_RULESET_VERSION` (1.2.0). **Funds and trusts are left out** (owner, 2026-12-26: "Leave funds and trusts out"; 1.1.0; `scanner/best_buys/products.py`, `BEST_BUYS_EXCLUDE_PRODUCTS`): a row that matched is dropped when its sector label says REIT or is a no-operating-sector one ("Not Applic": the ASX's ETFs, LICs and income trusts), its name holds a fund word as a whole word or matches `config.PRODUCT_NAME_PATTERNS` ("Investments Limited" only under a blank or financial label, as the bot has it: PMV stays) or the bot's listing classes, or its ticker is on the bot's per-market list of property trusts and lending funds listed as plain shares (`VIVEK_BOT_REFUSE_SYMBOLS`: LAMR, PECO). Other NASDAQ property trusts filed under "Real Estate" with no such word (UNIT, HST) are not caught. The word lists are the bot's, copied into config and held to it by `tests/test_best_buys_products.py`; a blank sector is not a fund. `summary.products_left_out` counts them and the page's fold says the number. A real company with "Trust" or "Fund" as a whole word in its name goes too. One market a run, the newer due
(`scripts/best_buys_due.py`, stdlib: from bar-final until the next open);
`scanner.best_buys.run` exits 0 published (both lists) / 3 kept the last good
files (no data, or every frame too old; a warning on a green run, no commit) /
4 the daily list published and the weekly one not (below) / 1 failed.
Two files a list in `public/data/best_buys/`: `<market>.json` (rows in a
fixed order that ranks nothing: setup, sector, ticker) and
`<market>_charts.json` (mini charts, drawn only when its `generated_at` equals
the list's); the weekly list's are `<market>_weekly.json` and
`<market>_weekly_charts.json`. A row's sector is the universe list's own label, else the saved
one in `data/sector_map.json`, folded into the bot's GICS-11 buckets; the lens
only reads sectors and never refreshes or writes them.
`best_buys.yml`: own group, assert_staged once for each path it stages (four,
or the daily two after an exit 4), no
WATCHDOG entry (pinned, `tests/test_best_buys_workflow.py`). On the page
sectors are ordered by how many setups each holds, and that count is the only
order there is: never ranked, coloured or worded as an edge. The page is
`best-buys.html` (`js/best-buys.js`, `test/best_buys.test.js`; FRONTEND.md "Best
buys"): a desktop nav pill, in the MORE sheet on a phone (nav.js `OFF_TAB`: the
bar keeps five tabs), its chart links `src=bestbuys`. Since 29 Dec 2026 (owner:
"I want the charts to be bigger before even clicking and I want to know if I'm
looking at a D or W chart too") the charts are 264px tall, two to a row (212px on
a phone; "Extra large" is one to a row, kept on the device as `bb-size`), and each
says what it is in a strip along its top: the letter and the word from the list
file's own `timeframe` (best-buys.js `TIMEFRAMES`; one the table does not hold gets
no badge, never a guess), its bar count and last day. The price tags, the dashed
line at the row's closing high and the six tiles are the same ink on every card
and rate nothing. A run that downloaded
nothing fresh keeps the last good files (exit 3), and `summary.downloaded`
counts fresh frames only. Known on day one, all his to prune or rule on: about
300 NASDAQ names have no saved sector (since 2027-01-01 the page files each under
its word's sector, so "No sector listed", always the last group, is only for a
name with no word); the rules as the brief
words them, on the house RSI (Wilder), listed 44 ASX and 70 NASDAQ names on the
stored bars where the draft he marked listed 36 and 51, and no reading of the
rules gave the draft's counts.

**The weekly list** (owner, 2026-12-29: "Cant we make this scanner on the best
buys page toggle between a weekly and daily"; ruleset 1.2.0;
`tests/test_best_buys_weekly.py`). `config.BEST_BUYS_TIMEFRAMES` is ("1d",
"1wk"). The weekly list is the SAME rules and the SAME numbers counted in
weekly bars (a 60-week closing high, the 20- and 50-week averages, a 5-week
change, RSI(14) of weeks): nothing was tuned for it, and a number moved for one
list moves the other. Its bars are made from the same completed daily bars
(`engine.weekly`: Monday-to-Sunday weeks on the exchange's own dates, each
stamped with its last session), so a run is still ONE download, now of
`BEST_BUYS_DATA_PERIOD` 5 years (it was 2). The newest weekly bar is THE WEEK SO
FAR until its last session is in, as on any weekly chart: the file says so in
`week_closed` (false until then), the page's line ends "the week so far", and
a row can leave the list again before Friday. Liquidity is never read in weeks:
the turnover floor and the untraded-days rule are the daily bars' on both lists
(`engine.liquidity`). A name needs `BEST_BUYS_MIN_BARS` (120) bars of the list's
own kind, so about 2.3 years of prices for the weekly one: a newer listing can
be on Daily and not on Weekly. Each list's two files carry one `generated_at`
of their own (the weekly stamp is taken after the whole weekly screen, several
seconds later), and each bars file says its `timeframe`. If the weekly list
fails, cannot be written, or no name has the history for it, the run prints the
reason as an `::error::` line and exits 4: the workflow commits the daily pair,
THEN ends red, and the weekly page keeps its last list, if it has one (a fault
in the weekly list never costs the daily page its list; only a run killed
outright loses both). `scripts/best_buys_due.py` reads the daily list alone, so
after an exit 4 no later wake-up tries again before the market's next close:
name the market in a dispatch or the kick file to retry sooner. The night's
prices are saved by `actions/cache/save` straight after the screen, because a
combined cache step skips its save on a red job and those prices are what fill
in the names Yahoo drops from the next night's daily list. On the page a static
switch (`#bb-tf`, Daily | Weekly, before the two list pills) picks the pair of
files; NOTHING THAT CHANGES HEIGHT MAY SIT ABOVE IT (the coverage lines empty
while a list loads: above it they moved it under the finger, and a second tap
hit another button; the browser smoke test measures it);
the choice is kept on the device (`bb-tf`) and in the address (`?tf=1d|1wk`,
which wins). Every sentence, tile, legend and price tag takes its unit from the
FILE's own `timeframe` (best-buys.js `countsIn`; an unknown one reads as daily
and gets no badge), and "traded a day" stays a day's on both. "Not this one"
hides a name on the timeframe it was judged on, and only there: a weekly entry
is keyed `<market>:<TICKER>:w` and carries `timeframe: "1wk"`; daily keys are
what they were. A weekly row's link ends `&tf=1W` (after `src=bestbuys`, which
is where the list keeps its place), and chart.js opens on the timeframe `tf`
names when that chart has it, else on its own default, as before, and on that
timeframe's newest 130 candles (`askedView`; a chart nobody asked a timeframe of
still opens on its whole history: never window that shared path); its < > step
carries `tf` on, its Share link hands over the timeframe on screen, and a name
drawn off PhaseMap's saved candles (220 days, 46 weeks) reads its live history
first when it was asked for weeks.
Nothing else sends `tf`. Never word the weekly list as the stronger or the safer one: it is
the same watchlist on slower candles. Known on day one: the weekly counts are
small on the ASX (many of the names that fit weekly there are funds or
trusts, which the fund rule leaves out: 22 of 61 on the stored bars of 3 Sep,
14 of 19 on those of 24 Dec); the weekly ATR test wants 200 weeks and uses
what a name has when it has fewer (never under 100), as the daily one does with
days; no NASDAQ
weekly list has been cut from stored bars (there are none here), so its first
real one is the first anybody sees.

**Specs:** keeps the last good file on an outage (exit 3), skips stale frames,
drops forming bars, and screens a name Yahoo dropped that night off its last
good bars (at most 5 days old; its own `specs-frames-` cache in `phasemap.yml`;
the row carries an AS OF chip). Retiring it is an OWNER item.

**Confluence:** `confluence_alert.py` writes the ALERTS log
(`public/data/phasemap/alert_history.json`, a rolling 800-row window) and the
SIGNED push-owed state (`journal/confluence_state.json`; an undelivered
alignment holds a negative count, so a future channel's first run pings what is
still current). Push delivery went with Discord.

---

## Evidence pipeline (`alert_returns.yml`, daily)

`alert_returns.py` (1/5/10/20-session forward returns →
`data/alert_forward_returns.json`) → `edge_rosters.py` (daily A+ roster
baseline: monthly shards `data/edge_rosters/<YYYY-MM>.json`, no cap;
`data/edge_rosters.json` is the summary the backstop reads) → `book_stress.py`
→ `alert_edge_report.py` (step summary, read-only) → `edge_summary.py`
(`public/data/edge_summary.json`, schema 3: per market, excess vs index,
counted exclusions, plus `bot_setups` and `weekly`; additive, every schema-2
block unchanged).

- A SIDE LEDGER: the scripts READ `alert_history.json`, never write it; the
  rosters, the summary and the decision pack IMPORT the report's maths — never
  re-type a statistic. `alert_returns.py` stops (exit 2) on an unreadable
  ledger; it never starts a fresh one over the old rows.
- **Which cell a roster row sat in** (22 Dec): rows carry `level_tf` and
  `armed_plans` ({timeframe: trigger}; null = cannot tell), copied off the scan
  row, report-only. `edge_rosters.py` backfills them blank-only from the row's
  own scan (`generated_at` = `snapshot_at`, never a later one) inside the 5-day
  lookback; `--backfill-days N` reaches further where git holds the history;
  rows from before 14 Oct can never be filled. The report's BOT SETUPS cut reads
  the cell under `VIVEK_BOT_ENTRY_CELLS` + `VIVEK_BOT_LEVEL_TF_ALLOW` as they
  stand now, so weeks from before those cells were chosen are a look back, not
  a forward test; products count in its "other" line; its first week is a
  backlog. BY ISO WEEK prints both SEs (`clustered_se()` in
  `alert_edge_report.py` is the one home of the week-clustered one; read the
  larger). The alignment ledger carries no timeframe, trigger or level and
  cannot be cut by cell. `edge_rosters.py --dry-run` still downloads prices
  (it only skips the write): it is not an offline check.
- Returns FREEZE at first measurement and read COMPLETED bars only
  (`ALERT_RETURNS_BAR_FINAL`). New stamps carry `stamped_at`, `base_bar`,
  `price_source`, `bench` (`ALERT_RETURNS_BENCHMARK`). Weekend stock alerts file
  under Monday; crypto prices via `data.fetch`; base bar within 5 days; context
  fields blank-only and frozen. `clean()` drops weekend copies and wrong-token
  crypto rows; `EDGE_SECTOR_ALIASES` is analysis-only.
- The pre-2026-10-05 ASX stamp "contamination" does NOT reproduce (0 of 10,777
  checkable stamps differ) — closed. Open: 67 post-fix stamps reading the 13 Oct
  bar differ; pruning old weekend / wrong-token rows is an OWNER call.
- `evidence_brief.py` (exit 1 = names an issue, still green) prints the w3-1
  verdict, the live cycle's line and the engine's `stale_pinged` stalls.

---

## Alerts, watchdog and the digest

- **Router** (`alert_router.smart_send` → `alert_dispatch`): tables live ONLY
  in config (`ALERT_SEVERITY`, `ALERT_CHANNELS`, `ALERT_RATE_LIMITS`); every key
  needs a literal emitter (`tests/test_alert_blackout.py`). **No channel is
  configured**, so `smart_send` logs "NOBODY WAS TOLD"; the alarms are GitHub's
  red-run emails and run-page annotations. A new channel = a sender in
  `alert_dispatch`, wired in `alert_dispatch.deliver`/`watchdog._dispatch`,
  named in `ALERT_CHANNELS`, proven with `test_alerts.yml`. `smart_send`
  returns whether a channel accepted the message, and the loss guard stamps
  `notified` only then, so an unheard breach is tried again on the next scan.
- **Phone push (ntfy, built 2026-12-22, OFF until the owner sets the GitHub
  secret `NTFY_TOPIC`; `NTFY_SERVER` optional, default https://ntfy.sh).** With
  no topic every log line, run page and state file is what it was. It rides the
  two tiered paths only (`smart_send` -> `deliver`, and `watchdog._dispatch`),
  never the untiered `alert_dispatch.send()`. The phone hears CRITICAL only:
  loud first, ordinary 6-hourly reminders (weekly for
  `WATCHDOG_ALARM_REPEAT_DAYS`), and an all-clear for what it was told
  (`ALERT_CHANNELS["CRITICAL_RECOVERY"]`). ONE step pushes watchdog findings:
  kill_switch.yml's watchdog, which keeps the memory. The scan steps push a
  loss-guard halt, so a halt rings twice. crypto_bot's watchdog step and the
  kill-switch check step must never get the topic
  (`tests/test_ntfy_channel.py`). `told` (a channel ACCEPTED it), not
  "configured", is what spares a finding the red run (`raise_alarm`), so a
  refused push still ends as GitHub's email. The topic is the feed's password:
  request body only, never a URL, a log or an exception text.
- **Every credential goes through `config.clean_secret`** (ends stripped of
  BOM/zero-width chars; `_secrets.js cleanSecret()` is the Functions twin).
  Discord 403s Python's default User-Agent: use a named UA.
- **Watchdog** (`scanner/watchdog.py`): content probes + run-history probes
  (`WATCHDOG_RUNS`, judged by each workflow's working `job`; scan.yml
  session-aware). Findings are annotated (`::error::` CRITICAL / `::warning::` /
  `::notice::` recovery; first / 6h / recovery). Never make the watchdog step
  fail (the cache would never save); the `watchdog-alarm` job carries the red.
  The committed `backups/` dir is load-bearing for its `backup_stale` probe.
  Each stock market is also judged on its own canonical book's `updated_at`
  in SESSION hours (`market_session_hours`: inside MARKET_SCAN_WINDOWS on the
  market's own clock, DST-safe): past `WATCHDOG_STOCK_SCAN_MAX_SESSION_H` (3)
  it raises CRITICAL `scan_stale_<market>` (NEXT100 #13); crypto keeps the
  `book_stale` rule. The Python helper and health.js `sessionHours` run the
  same `tests/fixtures/session_hours_cases.json`. `no_bar_<market>` reads the
  `no_bar` record off the same canonical book: session hours since its
  `first`, less the days `MARKET_HOLIDAYS` lists, WARNING from
  `WATCHDOG_NO_BAR_WARN_SESSION_H` (1), CRITICAL and one red run past the same
  3 once a SECOND run has found the same (one skip with no run after it is a dead
  scan clock, `scan_stale_<market>`'s to say). A closure nobody listed and a price feed with no bar for the day look the
  same to it, so its message names both; listing the date ends it, and so does
  the first in-session run with a bar. `probe_held_prices` reads each stock
  market's open rows, counted to its latest run and never to now. WARNING
  `no_trade_<market>` (never red) once a held share has gone
  `WATCHDOG_NO_TRADE_SESSIONS` (2) full sessions without a trade: its
  `last_trade_day`, or its `last_mark_day` when a priced row's bars have simply
  ended and the feed is not at fault. `behind_<market>` when at least
  `WATCHDOG_BEHIND_MIN_SHARE` (a quarter) and `WATCHDOG_BEHIND_MIN_NAMES` (3) of
  its held names have a `last_mark_day` older than that run's day: WARNING, and
  CRITICAL once the watchdog's own state has held it open past the same 3 session
  hours. The book alone cannot say how long: a row can lose a bar it had an hour
  ago. It runs from `run()` after the state is loaded, not from `probe_content`.
  Silent on all 772 stock books saved since 13 Oct (`tests/test_held_prices.py`).
  CRITICAL `holiday_table`
  fires when the closure table is about to run out, `holiday_table_lapsed`
  once it has (the bot book's "Session gate and shut days"). A loss-guard halt
  is read off `guard[market].breached` in the canonical book (the field the
  lamp reads; the lamp stays AMBER); an "unmeasured" one is a pricing problem,
  not a measured loss. The GitHub key: only kill_switch.yml sets
  `WATCHDOG_SITE_HEALTH=1`, one GET of `/api/health` a run, CRITICAL
  `dispatch_token` at `WATCHDOG_DISPATCH_TOKEN_MIN_DAYS` (30: its own number,
  deliberately earlier than health.js `TOKEN_WARN_DAYS` 14). WARNING
  `queue_wait_scan.yml` past `WATCHDOG_QUEUE_WAIT_MAX_MIN` (10 min), measured
  on scan.yml's `gate`, which must stay that run's first job: no needs, no
  concurrency group, no display name (pinned). Three findings say a check that
  protects the book got no answer (2026-12-22, `probe_unanswered`;
  `tests/test_quiet_failures.py`): `sector_cap_<market>` (stock markets, off
  `fail_open`; CRITICAL from `WATCHDOG_SECTOR_CAP_MAX_RUNS` 2), `unpriced_<market>`
  (a held row's `unpriced_runs`: WARNING 3, CRITICAL 10, and one more red run for
  each further position that gets there) and `earnings_blind_nasdaq` (the newest 3
  fills in a row with a failed lookup, CRITICAL once they cover 2 days). They count
  runs or trades, never hours, and move no trade. A probe that could not LOOK (no
  verdict on crypto_bot's copy, the site or GitHub unreachable, a crashed probe, or any
  file in the checkout that is missing or does not read: `unanswered_unread`) leaves its
  open findings as they were: never recovered, never raised twice, and named on the run
  page ("still open, could not be checked this run"). A new finding read off a file
  adds its line to `_unanswered_records`. The per-market books are read whether or not
  the combined one is there. `run_<workflow>` and `queue_wait_<workflow>`, read off
  GitHub's API, start every run as not judged and leave only on what ends them
  (`probe_runs`): a success inside the limit (scan.yml's is its `scan` job's own) while
  the newest run has not FAILED, and a newer run that did the work and started on time.
- **Morning plays** (`scripts/morning_plays.py`): HIGH CONVICTION longs, no
  funds, grouped by market then label, one symbol per line, every new name
  listed (no per-market cut). An empty market reads "(none today)" or "(nothing
  new: N already shared in the last 7 days)". Scans still run on a day the
  exchange is shut, so the digest still goes out, with a line under its header:
  "ASX was shut Fri 25 Dec (Christmas Day): prices are from Thu 24 Dec."
  (`shut_note`, read off the scan's own stamp; the shut days are the bot's own,
  `time_stop.no_session`). Slots: ASX after
  its close, NASDAQ + Crypto the next Melbourne morning (`MORNING_PLAYS_SLOTS`
  targets are a FLOOR). A `--slot` run sends only on a POST-CLOSE scan
  (`MORNING_PLAYS_SLOT_GATE`: ASX 16:40, US 16:05 NY) once the owed session has
  ended; a per-day slot marker stops doubles; a 7-day de-dup records only
  DELIVERED names; `--force` touches no state. State is an actions/cache file
  (job read-only). Missing secret = green warning; failed delivery = exit 1.
  `/api/morning_plays` (`MORNING_PLAYS_TRIGGER_SECRET`, fails closed 503/401,
  5-min KV cooldown per slot) is driven by the cron-job.org ladders. Manual
  dispatch: `slot` blank = force-send every market (a test, writes no state);
  `slot=asx|us` = run that slot now AND mark it sent.

---

## Site and Functions

- **`/api/health`** — the ALARM: 200 while the published book is < 4h old
  (`max_h`), else 503; GitHub-independent; `?market=` is a manual probe; its
  `breached:[{market,kind}]` feeds the status lamp. It also lists each stock
  market whose `<market>_prices.json` is more than 3 session hours old as
  `{market, kind:"stale", session_h, updated_at}`, and carries the
  `GH_DISPATCH_TOKEN` expiry read from KV only (`token_expires`,
  `token_days_left`, `token_expiring` inside `TOKEN_WARN_DAYS` 14, whose one
  home is health.js). Neither moves its 200/503 (NEXT100 #12/#13). The same
  KV read reports `kv_read_ok` (false = KV unreadable; a READ probe only, no
  canary write, so a spent daily put quota is not seen there): viewing FAILS
  OPEN (no status change; the lamp shows an amber "KV unreadable" note) while
  every endpoint a caller can fire at will (scan, close, morning_plays) FAILS
  CLOSED 503 `kv_ok:false` on any KV read or write error, and the SCAN toast /
  close dialogs print that message; the healer alone fails open, on purpose
  (A11, 2 Dec). `?strict=1` (2026-12-22, for a second uptime monitor; nothing in
  the repo calls it and the lamp must not) answers 503 when the book is old, a
  stock market is `kind:"stale"`, or a stock price file cannot be read. Its body
  is the default body with `ok` = the strict verdict plus `book_ok`, `strict`,
  `stale_markets`, `unjudged_markets`. Any other strict value, or strict with
  `?market=`, is a 400. The default answer did not change.
- **`_token_expiry.js`** (NEXT100 #12): `_dispatch.js` reads
  `github-authentication-token-expiration` off every GitHub answer into KV key
  `gh_token_expiry` (read first, write only on change; an accepted 204 with no
  header drops the key); it never throws, never logs, never sees the token.
  Every `dispatchWorkflow` call passes `kv: env.JOURNAL_KV` (pinned).
- **`/api/heartbeat`** — the HEALER: dispatches a scan only when overdue;
  `stale_min` floored per market (`STALE_FLOOR_MIN` asx/nasdaq 15, crypto 45,
  all 90 — check the cron-job.org jobs before raising one); 25-min heal window;
  **30 heals per market per UTC day**; 200 when it heals, 503 only when it
  cannot heal, 400 on an unknown market.
- **Function limits and headers** live in `functions/api/_limits.js` (the one
  home of the caps, cooldowns and the repo default) and `_middleware.js`
  (nosniff, Referrer-Policy, HSTS on every Function reply; no script CSP).
  A deep-history stitch with a window that failed after one retry answers
  `partial: true, missing_windows: n`, `no-store`, never edge-cached; the
  chart shows a muted "partial history" note.
- **`/api/scan`, `/api/close`** — same-origin JSON POST only (415 non-JSON, 403
  cross-site; no Origin/Sec-Fetch-Site = non-browser, let through to the password
  (closing) and the limits).
  `/api/scan` needs `market` ∈ asx|nasdaq|crypto|all. `/api/close` takes
  `{journal_type:"bot", password, closes:[...]}`, 60 closes per UTC day. **A close from the
  site books the BOOK'S price, never the page's** (2026-12-25: a page left open sent the
  prices it was painted with, and they were booked): the endpoint passes on the published
  book's `last_mark` at that moment, and the run, which can wait 15 minutes behind a scan,
  books the mark the row carries as it is closed (`vivek_run.close_bot_batch`, `at_mark`;
  the single form still books the price typed). The price a page sends is a check (more than
  50% away and nothing is closed) and stands in only for a row with no mark. A 504 (GitHub
  gave no answer in time) means it MAY have gone: both controls watch the book for it, as for
  a POST with no answer, and never say it did not go. Limiters refuse 503 on a KV error. Day counters are
  per market (`ratelimit:<scan|pwclose>:day:<market>:<date>`), the global caps
  read their sum; an "all" scan or heal writes every market's cooldown
  (`_limits.js` `cooldownWriteKeys`, A2/A3, 2 Dec). The access log keeps
  every 2xx and one refused marker per IP per hour, never bodies. A GET of
  either answers one constant page with the way back (`_login_page.js`, 22 Dec:
  handlers that take no argument, so no query, KV or secret is read and nothing
  is dispatched; HEAD and other methods fall through as before). When a login
  page answers a POST in place of the endpoint, the three callers (SCAN, close
  all, the stalled strip) say so and show a "Log in" link; nothing is resent
  (`test/login_link.test.js`). Cloudflare Access is the stronger lock: found in front of
  `/api/close` on 25 Dec 2026, not of `/api/scan`. These notes had called it pending, and he
  was told that anybody could press "Close all" without anyone trying the live address: a
  setting only he can see is checked on the site before it is stated.
- **Closing needs his password** (owner, 2026-12-25: "I like this option: you keep the
  button, with a login on"; the smaller Close buttons under the quiet trades too), **after
  Cloudflare's own login** in front of `/api/close` (the same day, shown both: "Keep both
  locks"). Settled: neither comes off without his word. The word
  is the Cloudflare secret `CLOSE_PASSWORD`. It is his choice and settled, and **never
  written down**, nor described, in this public repository, a log, a commit or a message.
  `/api/close` checks it before it looks at what to close: constant time; 403 with
  `wrong_password` for a wrong or missing one (never a 401, which the page may take for
  Cloudflare's login); 503 with none set; no fallback word in the code; no count of wrong
  tries. The page has a box for it at each control (`.close-pass`), outside what it repaints;
  the press empties the box, and **Enter in it does nothing**, on purpose (when it pressed
  the button, a second Enter answered the question, which opens with OK lit, before it could
  be read: all 55 trades sent in 89 ms, in a test).
  - **The site's old copies** (Cloudflare keeps every past deploy at an address of its own,
    with the code and settings of its day). Those from before the password never ask, so
    `close_position.yml` runs `close` only when its list `confirm` says CLOSE, which only this
    version sends; its default, NO, is there on purpose (without one GitHub refuses them, the
    old copy gives back its one-a-minute wait, and anybody can call GitHub with the site's key
    without a brake). Those made since would go on taking an old word, so `/api/close` answers at
    `SITE_HOST` alone (`_limits.js`, `config.SITE_URL`'s host: a new domain changes both). All
    of them share the KV, so the limiter's keys are `ratelimit:pwclose:*`, not the old names.
  - **To check it live** POST an EMPTY `closes` list to the main address: a wrong word reads
    403 with `wrong_password`, the right one 400 "Batch must contain 1-60 closes.", and
    neither can close anything. With Cloudflare's login in front (25 Dec 2026) the POST gets
    its 302 to `cloudflareaccess.com` and never reaches this code: closing then takes that
    login AND the password, and the password alone cannot be tried from outside. Never send
    the right word from a workflow (its log is public) or try one on the button. To change
    it: `ops.yml cf-set-var`, type `secret_text`; it counts from the next deploy.
  - Pins: `test/api_guards.test.js`, `test/close_all.test.js`, `test/login_link.test.js`,
    `tests/test_close_password.py`, section 10 of the browser smoke test.
- **`/api/price`, `/api/quote`**: one upstream round; never cache an empty
  (→ 502 no-store); bare tickers are stocks.
- **`public/_headers`**: `/js /css /vendor /fonts` immutable for a year;
  replacing Cache-Control needs `! Cache-Control` first. Syntax-check Functions
  with `node --input-type=module --check < f`.
- **While a deploy lands, the `?v=` alone is not enough** (25 Dec 2026). For up to
  half a minute (two live deploys measured: 30 seconds, and under one) Cloudflare
  answers each request from the old site or the new one, and Pages ignores the `?v=`
  when it looks a file up. A new page was handed the old `journal.js`, and the browser would
  have kept it a year under the new address, reload button included. So every `?v=`
  file's first line is its own address (rule 2), and `telemetry.js` reads it back
  after the load in the copies the page was given (`only-if-cached`: an ordinary view
  costs no request; a private Safari window keeps no copies and asks twice). A file
  that says another version, or never came, is asked for past every cache (seven asks
  over 63 seconds), and then the page loads again by itself: at once, then 5 and 30
  seconds after the first, never more, and never under somebody who has touched the
  page (they get the "new version" prompt). A wrong stylesheet makes that
  `location.reload(true)`: over a plain reload Firefox paints the old one from memory,
  and only Firefox reads the argument. `sw.js` passes a wrong file on but never keeps
  it, and gives a page's own load one try past the browser's copy; not telemetry's
  look (a fetch has no `destination`), which must hear what the page was really given.
  The year in `_headers` stays (the figures are there): revalidating instead slowed
  every view without the worker and did not cure it, because the worker kept the old
  file all the same. `test/changeover.test.js`; `test/e2e/changeover.e2e.js` plays it
  in Chromium (no Playwright `route()` or `page.clock` there: one switches off the
  cache under test, the other empties the list the check reads). Run by hand in
  Safari's engine and Firefox the same day.
- **Status lamp** (`status.js`): READ-ONLY — GET only to published assets and
  `/api/health` (pinned), no storage writes; it must NEVER call
  `/api/heartbeat` (page views would fire heals). Thresholds are borrowed from
  health.js (4h), heartbeat.js (90m) and `bot_rules.json`, and pinned. Uptime
  is measured in the browser from `funnel_history.json` (two readers only:
  app.js, status.js). Routine stalls don't light it; it mounts in
  `.deck-top-right`, never inside `.nav-pills`. It lights AMBER for a quiet
  stock market (health's `kind:"stale"` entries, kept apart from the loss
  guards) and for the GitHub key inside health's warning window ("GitHub key
  expires in N days"); it carries no threshold for either. It hands its newest
  health read to the deck's "Systems go" pill (`window.VivekHealth`): one read a
  page, one answer in both places.
- **A lens that could not be read is not an empty one**: `PM.loadConfluence` returns
  `missing` beside the alignments. The deck then shows a dash (or "8+", a floor),
  never a 0 the missing file could change, and says "Loading the lens files" until
  they land.
- **Whose reading it is** (22 Dec 2026): a chart with no scanner plan (`d._pm`) is
  headed by PhaseMap's grade and side, and wears search's "PM" over the grade (beside
  it, it takes the ticker's room on a phone). Insights' VIVEK card calls the long-only
  replay "every armed A+ or A setup" and prints the bot's own share beside it
  (`evidence_by_market`, through `VivekBook.rules()`) only when both files carry the
  same `generated_at`.

## Frontend rules

- **One theme: the iOS dark palette** (owner, 2026-12-06: "i want the color
  scheme back to where it was as of 3-4 weeks ago"). Every stylesheet in
  `public/css/` is the pre-2-Dec version (`--bg #10141b`, panels `#1c222d` /
  `#232a38` / `#2c3546`, iOS accents `#30d158` / `#ff453a` / `#0a84ff` /
  `#ff9f0a`, `-ink` text twins, full-height tinted grade column, coloured
  chips, plan prices and filled "on" pills) plus three non-colour fixes kept
  on top: the 1200px filter-chip breakpoint, the PhaseMap band wrap (U1) and
  the NUMERIC PRECISION tabular-digits block. The four palette passes of 2-3
  Dec (institutional terminal, matte graphite, Daylight default, TradingView)
  were reverted, and with them `js/theme.js`, the Graphite/Daylight switch
  and every `data-theme` rule (`test/contrast.test.js` pins their absence;
  re-proposing a light theme or a new palette is the owner's call).
  **Text uses the `-ink` tokens** (`--blue-ink`, `--red-ink`, `--purple-ink`)
  — the base colours are for fills/borders. `test/contrast.test.js` checks
  the text and UI tokens on `--bg` / `--panel` / `--panel-2`. Every
  price/%/R/score/time figure is `tabular-nums lining-nums`.
- **Chart colours** are chart.js `CHART_TOKENS`: each names a `--chart-*`
  token in `styles.css :root` and a fallback equal to it (pinned by
  `test/chart_tokens.test.js`; no colour literal below the table). The
  values are the pre-2-Dec chart literals: a transparent pane, `#aab4c5`
  axis text, `#2fd07f` / `#ff5b5b` candles, the cyan volume spike.
- **`public/js/util.js` (`VivekUtil`)** is the ONE null-last comparator
  (`cmpNullLast`) and the ONE timed-fetch helper: a page calls its own
  `fetch(url, VivekUtil.timedInit(opts, ms))`, which composes the caller's
  signal WITH the deadline (never one instead of the other). Loaded
  non-deferred before the first script that uses it; referenced as the bare
  global `VivekUtil`. `status.js` keeps its own (the read-only lamp); pinned by
  `test/shared_util.test.js`. It is also the one place that tells a login
  page's answer from ours (`loginAnswered`, `loginLink`; the three POSTs use
  `redirect: "manual"` and send `loginHeader`, X-Requested-With:
  XMLHttpRequest, and the helper is asked only about refusals).
  And it is the ONE way of keeping the reader's place between a list and a chart
  (2026-12-22): a list page calls `VivekUtil.keepPlace({list, links, view})` once,
  before its first paint, and the chart's < > step `VivekUtil.keptList()` (the
  rows that were on screen, each with its own link; PhaseMap keeps its own `flt=`
  stepping; no such list = the scan file, as before). Two records in the tab's
  sessionStorage: `gbs:list`, which the chart steps, and `gbs:place`, read back only
  on the way back (a chart's arrow, or the browser's own back button), never on a
  reload or a fresh visit; storage refused or full = a first visit. A row left by its
  own "View chart" button is kept by its name link, because the row is shut on the way
  back. After a few steps the way back opens on the chart last looked at (`chartSeen`).
  Page names are compared without `.html`: the live host redirects /chart.html to
  /chart (`test/keep_place.test.js`).
- **`public/js/sector-label.js` (`window.VivekSector`) is the ONE reader of
  `data/sector_labels.json`**, loaded straight after util.js on every page (`data-lazy` on the five
  that print no ticker of their own). A page prints `pill(market, symbol)` and nothing else: "" for
  a coin or a name with no word (never a guess, never the exchange's group), an empty hidden pill
  while the file is on its way, filled when it lands. The last copy is kept on the device
  (`gbs:sector-labels`), so a return visit paints with the words on. Market AND ticker, always: 48
  codes are on both exchanges. Every caller guards (`window.VivekSector ? ... : ""`): while a deploy
  lands the file can be a 404. Only the main list's pill is a button (tap = filter, `state.vkSector`
  through `filterRows`, never saved in `gbs:prefs`, cleared on a market switch; a word picked in the
  menu opens the first grade tab that holds one, `tabView`); there it follows
  the market cap on a PC and leads the chip line on a phone (beside the ticker on a row with no
  chips), which is why the phone's two-chip budget counts it. Best buys keeps its eleven exchange sectors and files a name that has none
  under its word's (`home`). `test/sector_label.test.js`.
- **FX** (S5 ruling, 2 Dec): sizing and trade metrics stay in each market's
  currency and R. `public/js/fx.js` (`window.VivekFx`) is the ONE AUD/USD
  reader (fx.json → this browser's last good → `FX_AUDUSD_FALLBACK`; stale
  past `FX_AUDUSD_STALE_DAYS`, still used); every cross-currency figure (the
  journal's US$ totals, the A$ "My size" account on a US$ row) carries its
  caption "AUDUSD 0.6637 (3 Dec)". Nothing blocks on FX.
- **Melbourne on screen**, market-local/UTC in tooltips (`PM.fmtMelb`); zone
  labels are the abbreviation at the instant (AEDT/AEST, EDT/EST).
- Chart: daily+ stock bars re-stamped to their EXCHANGE date; intraday stock
  bars on the exchange's clock; 4H plans on UTC 4H bins; MACD/RSI keep one
  point per candle (charts sync by bar index). Under 560px (`NARROW_CHART_PX`)
  markers are drawn without their words (`bareMarks`): the right edge cut the
  newest one.
- **A held name's chart draws the BOOK row's own levels on every route** (deck,
  alerts, stalled strip, palette, bare link, journal link): solid "BOT SL" ("BOT
  TRAIL SL" once the stop has moved), "BOT ENTRY" and "BOT TP1..3" for targets
  not yet banked. One definition (chart.js `openBotPosition` / `positionPlan` /
  `positionLines`, adopted in `render()`); display only. It is the default
  whenever the open book holds the symbol; the lens's own plan is one tap away
  ("Lines: Position | Scan plan"), the two are never drawn together, and the tap
  lives for the page load only. The scan's rule chips, and its read on the line
  above the chart ("D armed · R:R 4.88"), show with the scan plan only; the read is
  hidden in place (`visibility`), never taken out, so a tap cannot move the chart.
  PhaseMap's chips stay in both, labelled as PhaseMap's. That line names the first
  target NOT yet banked, off the same `positionPlan`, and none once all three are.
  A journal link to the same open trade (matched
  by row id) uses the same drawing; a closed trade's link keeps its own lines;
  Momentum keeps its Auto box with the BOT lines beside it. Size and R there are
  measured off the stop AS TAKEN. A book that did not load is said on the line
  above the chart (`botPositionHere`), never drawn as "not held". Pinned by
  `test/chart_position.test.js`.
- **Level names on the chart:** a plan with `sma_proxy` is the average of
  `sma_window` (< 200) bars; `smaLevelName` / `smaProxyWin` are the one source
  of its name ("SMA 86", marked "(proxy)"), never "200 SMA", and
  `barsToVivekTF(bars, proxyWin)` draws that same average dashed. The write-up
  (`vivekWriteup`) never prints one timeframe's numbers under another's name.
  The TradingView note is per timeframe (`renderTfNotes`): stock Daily and
  Weekly should match with dividend adjustment on (off when the feed sent raw
  prices, which the note then says); 3-Day (72h grid) and 4H (UTC bins) will not. "bars as of HH:MM" is when the candles were loaded: only the
  header price refreshes on an open chart, and there is no refetch on focus (a
  second `render()` resets timeframe, zoom, replay and drawings). A direct
  Binance series is checked against the scan price over its last 7 days'
  range (`cryptoSeriesIdentityOk`, `CRYPTO_IDENTITY_TOL`) before anything is
  drawn, and a short one says "partial history"; `#ct-venue` says "scan read: X;
  chart: Y" when the two differ, per timeframe (4H reads the hourly pull). The nightly chart check takes these functions
  out by NAME: do not rename them alone, and keep `proxyWin` without a default.
  Pinned by `test/chart_honesty.test.js`.
- An element `hidden` by default with a class-level `display` needs
  `.x[hidden] { display: none; }` (no global `[hidden]` rule).
- Nav pills hidden ≤680px; every page uses `topbar deck-top`. `nav.js` owns nav,
  footer, `tipPop()` and `window.VivekBook` (the one shared book + rules read on
  a nav page; app.js reads through it with `{fresh:true}` on its
  own refresh — chart.js, which has no nav.js, keeps its own fetch). One page
  width: `--page-max` (1320px) in `:root`, centred; sticky bars are solid
  (no `backdrop-filter`; overlays may keep theirs). On a touch screen
  `tipPop()` shows a tapped title as one paragraph; only an element with
  `data-tip-lines` keeps its line breaks, and only two have it: the header
  clocks and Ignition's coil rows, one field per line (owner, 2026-12-15:
  "Coil rows too"). With breaks kept on every title, Ignition's caveat note
  ran off a short screen (`test/header_clocks.test.js` holds the list).
- **The journal is written for somebody who has never seen it** (owner, 2026-12-25:
  "These terms don't make sense to me ... What is Hc4 ... easier for a random to
  look at an comprehend"). Nine AI readers, told to play strangers, read it cold,
  four of them the old page: every one took the green total of the open trades for
  the result, on a day the account was down $7,253. What binds any new text there:
  - **No filing code on screen.** A set of rules goes by the day it started, "the
    24 Dec rules" (`VivekUtil.rulesDay` / `rulesName` / `rulesWhat`, table
    `RULE_SETS`); not by a number, because hc4-3 would be the fourth and hc4-4 the
    fifth. A PR id is in a line's tooltip and is never printed. The deck's cell
    record, the status sheet and system.html use the same names (system.html gives
    the tag once, beside its heading). The browser smoke test reads the journal with
    every set picked and every fold open, and the deck with its tooltips.
  - **Plain first.** Both lists open on five columns anybody can read, ten rows and a
    "Show all", and the results are in dollars and cents ("-28c for each $1 at
    risk"). One switch (`toggleDetail`, `gbs:jr-detail`, kept on this device), a button
    in either list's heading named for what it adds there, brings the stop, the
    targets, days left, the grade, the buying signal, the tags and every R. A new
    column, tag or R goes behind it unless a stranger can read it; what changes the
    meaning of a figure (an old price, a part already sold) is said in both. The one
    R on the plain page is the by-hand chart's, with what an R is above it.
  - **One idea, one word:** open / closed; closed "by the bot" or "by hand" (never
    "you"); quiet (was stalled), places (was book slots; the deck's strip and the
    status sheet say the same words), time limit, set of rules (was cycle). Why a
    trade closed is `VivekUtil.exitWord` on every page. Not on screen: the book,
    gated, rules closes, live (it reads as real money), HOLD (it reads as keep the
    shares), TP1, d14. A test line that was not crossed "Did not fail"; "Passed" is
    for the GO line alone.
  - **Two figures of one size on top:** the open trades' total, first (his ruling of
    22 Jul), and beside it the whole account (`accountNow`: every closed trade, what
    open trades have banked at their targets, what they stand at; an open trade is
    worth what `vivek_guard` says), "counted from $150,000" and with no start date:
    until 28 Jul 2026 it was three pots of $10,000. `accountLines` adds it up line by
    line, to the cent, in the fold at the foot of the page, and `recordNote` leads
    from the results' total to it, in figures the page prints elsewhere.
  - What an R is stands straight above the first one on the page. A reclaim "came back above"
    its average and a break "went above" its last high, never "closed": most are
    bought before the week or the 3 days are over, and closed means sold here.
  - Companies are named beside their tickers (`shortName`), but in the detailed list
    at widths of 681 to 1259px, where eleven columns leave no room.
- **The journal is the bot book only**; a failed book load says so, never a
  fake empty book. Its QUIET TRADES strip (`stalled.js`) lists exactly the rows the
  engine stamped `stale_pinged` (no stall logic of its own), each known by market AND
  ticker (`market:SYMBOL`, as `watchCloseAll` has it), never by the ticker alone: some are one
  company on the ASX and another on NASDAQ (25 Dec 2026). It is a one-line fold,
  shut by default, under the open trades (UI100). Its dollars are `risk_usd`, what
  each whole position stood to lose at its first stop (a resized row's is restated
  with its size), so the line says "at risk at their first stops", never "at risk".
  About half are part-sold winners, so never "barely moved": it is what is still held that
  is within half an R. The journal draws it once on open, when the book,
  prices, FX rate and rules have all settled (asked for together), and again with each
  refresh (journal.js `readAgain`: every 3 minutes, and at once when the page comes back in
  front; `refreshStrip` → `window.VivekStalled.refresh`, folds kept), never while it is in use
  (`inUse`: a pick, a word in the password box, a close on its way, the KEYBOARD on one of its
  controls; a mouse leaves the focus behind and does not count). The server's price does not
  depend on it. A tap on a set of
  rules redraws only the record, its note, the curve and the closed list
  (`renderSide(side, viewOnly)`): a block that starts reading the chosen set must
  move into that group (`test/journal_checkpoints.test.js`). The open-table sort is
  kept for the tab's session only (`gbs:jr-sort`), never as a setting.
- **A page that redraws itself keeps what the reader opened** (22 Dec): the
  journal's 3-minute refresh used to fold the closed list and throw him up the
  page (`foldList`), and the deck's 5-minute re-read, a filter or a sort shut
  the row he had open (`openedRows` / `reopenRows`, one market only).
- **An ASX or NASDAQ chart asks for its prices beside the scan file**
  (`startStockPrices`, 22 Dec; FRONTEND.md): an early reply is used once, by the
  first reader of that address.
- **A fetch result is applied only to the market it was started for** (TOP100
  #78/#79 and REFINE200 race guards on the deck, Specs, Momentum, PhaseMap): a
  poll that lands after a market switch is dropped; a cached payload is painted
  with its age, never as live.
- PWA: `sw.js` network-first for `data/` + HTML (keyed by path, `/data/` capped
  at 40), cache-first for `?v=` assets, never `/api/`; bump `CACHE` (now
  `vivek5-v16`; pages key by path, `?v=` assets by full URL and only when the file says it is
  that version) on scheme changes. `public/version.json` is the deploy stamp.
- Preview: launch config "scanner" (`python serve.py 8765 public`); canvas pages
  time out on screenshots — verify by DOM. The `run-googy-boys-scanner` skill
  drives the site headless.

## Tests & CI

- `pip install -r requirements-dev.txt`; CI runs
  `pytest -n auto --dist loadfile -rs --durations=15` (no extra `-q`), pyflakes over tests, `bash -n`
  over workflow `run:` blocks, every JS suite and the e2e job.
  `pytest -m "not slow"` skips replay-heavy tests locally.
- **No test may reach Yahoo or an exchange** (`tests/conftest.py`;
  `tests/test_network_guards.py`). Corpus tests read `tests/fixtures/history/`.
- **A new `test/*.test.js` needs its own `node test/<file>` step** in test.yml
  (gated); new `tests/*.py` need none. Gates carry `if: success() || failure()`.
- **A push to main runs the gates unless it touches only `public/data/**` or
  `backups/**`** (`paths-ignore`, since 21 Dec 2026), and a scan's own commit never
  runs them, so gate on fixtures: a gate reading `public/data/` is a delayed fuse on
  the next code push.
- **Tests read the SHIPPED artefact**: slice real functions from
  `public/js/*.js` (`new Function(body)()`, one realm; `fnSrc()` lets the parser
  find a function's end). Mutation-verify new pins.
- **Screenshot gate**: clock frozen to the fixtures' `FROZEN_MS`; the key
  digests the fixtures + Playwright version (`screenshot-baselines-v40`); a
  `.clock` sentinel discards (never fails) a foreign baseline; NO
  `restore-keys`; > 2% drift on a deliberate change → bump the key, record it.
- **Lighthouse gate** serves a STAGED root on the fixtures: 1.7 MB transfer,
  CLS 0.5; the live payload is reported, never gated.
- **Reproduce a red e2e job** instead of inferring:
  `git worktree add -f /tmp/ci-repro <sha>`, then
  `PW_CHROMIUM=/opt/pw-browsers/chromium node test/e2e/smoke.e2e.js` (never
  `npx playwright install`). `cmd | tail; echo $?` reports `tail`'s status.
- **"Page crashed" in a browser script of your own** is the test tool, not the site: with
  `page.route()` on and the service worker running, Chromium's worker thread stops itself on the
  second page load (32 of 32, on the site before and after the sector word; 0 of 288 without the
  route, 1 Jan 2027). Open the context with `serviceWorkers: "block"`, as the suites here do.

## Secrets

GitHub: `DISCORD_MORNING_WEBHOOK_URL`; `CRONJOB_API_KEY` (ops.yml and
clock_check.yml), `CLOUDFLARE_API_TOKEN` (Pages: Edit) and
`CLOUDFLARE_ACCOUNT_ID` (ops.yml only), all three set 2026-09-10; `BYBIT_*` (testnet), `ALPACA_*` (legacy), `TELEGRAM_*`
(muted). Off-site backup, unset until owner step 4 in OPERATIONS.md:
`OFFSITE_BACKUP_PASSPHRASE`, `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`,
`R2_SECRET_ACCESS_KEY`, `R2_BUCKET`. Phone alert, unset until owner step 1:
`NTFY_TOPIC` (`NTFY_SERVER` optional). `SEC_USER_AGENT` (SET 2026-12-24;
sec_data_check.yml only): the line that tells the SEC who is asking, a short
project name and a contact address of his choosing. Its value is his alone: it
is never typed into a file, a log, a commit or a chat, and the script never
prints it. Cloudflare: `GH_DISPATCH_TOKEN` (repo-scoped PAT; stored as Text —
never print values; its expiry shows on /api/health and the lamp, and a renewed
token updates the date on the next dispatch), `MORNING_PLAYS_TRIGGER_SECRET` (SET; the ladders use it
daily), `CLOSE_PASSWORD` (SET 2026-12-25: the word the journal's Close buttons ask for; his alone,
never typed into a file, a log or a commit). **Orphaned, safe to delete:** the old Discord alert webhook secret,
`TICK_SECRET`, `GBS_SYNC_CODE`. **Pending owner:** a data-provider key,
the four switch-on steps in OPERATIONS.md "Owner steps" (phone alert,
Cloudflare Access for SCAN, uptime monitor, off-site backup).

## Running locally

```bash
pip install -r requirements-dev.txt
python -m pytest -n 4 --dist loadfile      # full gate (counts drift; read the run)
for f in test/*.test.js; do node "$f" >/dev/null || echo "FAIL $f"; done
python -m scanner.run --market asx         # VIVEK scan (--limit 40 for a quick slice)
python -m phasemap.run --market asx        # PhaseMap (--limit writes to scratch)
python -m scanner.broker.vivek_run --verify   # book integrity, read-only
python scripts/decision_pack.py            # decision-pack checkpoints, read-only
python serve.py                            # local site on :8765
```

Owner's machine: `C:\dev\googy-boys-scanner` (moved OFF OneDrive after a sync
rollback corrupted the tree — never use a synced folder); `.venv` is 3.14, CI
3.12. The check-in skill (`.claude/skills/vivek5-checkin/`) answers "how's the
scanner?"; its copies of config windows/gates and the cron-job.org ids above
are pinned by `tests/test_vivek5_checkin.py`. A check-in never calls
`/api/heartbeat`, `/api/scan`, `/api/close` or `/api/morning_plays`, never
re-sends the digest, and asks before any mutating ops action.

---

## REFINE200 (2026-10-14)

Owner: *"Give me 200 things worth refining and fixing. Then just go ahead and
do it."* Ledger: `docs/REFINE200_2026-10-14.md`; trade-affecting items are in
the decision pack `docs/DECISIONS_2026-10-14.md`. No trade rule moved.

- **Bot/guards:** slot release on a refused fill, `risk_usd` at the fill, split
  restatement, market-date earnings check, ADV without the forming bar, one
  close writer, stop slippage, direct config reads, a crash fails the run;
  windowed closing day, 7-day week, fail-closed unreadable week, NaN-safety;
  the kill switch measures the guard's window (`trade_pnl` removed).
- **Evidence:** benchmark-excess returns, per-market summary, exclusions,
  monthly roster shards, `stamped_at`, the frozen PR-0..PR-8 register,
  `decision_replay.yml`, honest backtest/parity (causal mask, house fills,
  level gate, one chronological book, cooldown).
- **Data/lenses:** BTC venue probe, quantised-crypto refusal, more pegs out,
  caps on rows; PhaseMap outage floor + carry-forward + per-market outcomes;
  Ignition stale-tape reruns, "no edge shown", weekly replays, trail-26;
  Momentum/Specs on completed bars and BAR_FINAL.
- **Ops/site:** watchdog annotations + alarm job, one bar-final table, ledger
  backups, Python 3.12, `requirements-dev.txt`, xdist, network-refusing tests;
  same-origin endpoints, close price band, healer floors, `_headers`, one book
  read per page, emergency-close folds, the hc4-1 cell board, a capped SW.
- **Docs/repo:** this rewrite; notes → `docs/archive/`; research →
  `data/research/`; orphans and `.bat` launchers deleted; OPERATIONS "Who
  triggers what"; `docs/REPO_SIZE.md`.
- **Owner actions outstanding:** Cloudflare Access (#55), an alert channel
  (#78), the checkpoints, yfinance 1.7.0 (#84). (The two dead state files
  were deleted with the owner's OK, 2026-10-14.)

---

## UI100 (2026-10-20)

Owner: *"Go through the entire user interface from a PHONE and from a PC and
suggest 100 things worth correcting for a snappier, smoother, easier on the
eye, not 10000 things on the screen … Then we execute."* Ledger with the
measurements: `docs/UI100_2026-10-20.md`. Display, layout, wording and loading
only — no trade rule, grade, gate or book row moved.

- **Frame:** two-row phone header; Melbourne, Tokyo, London and New York
  clocks, on EVERY page with the site header from 960px up (owner,
  2026-12-16; one painter, `public/js/clocks.js`, loaded straight after each
  header, the box in each page's own markup) (owner, 2026-12-15: London back, teal, then Tokyo for the Asia
  session, orange; one line each in session order, one column so no header
  breakpoint moved; `test/header_clocks.test.js`),
  HH:MM, repainted once a minute (no 1 Hz timers in the header); no refresh
  countdown, BACK pill or rotating quote; MOMENTUM is a plain nav pill.
- **Deck:** with nothing saved it opens on **Longs** (`gbs:prefs.dir`; a saved
  choice, a view or `?dirf=` wins; "all" = both) and the A+/A/WATCH tab counts
  follow the side, and the sector when one is picked, so tab, section bar and list agree. The number on a filter
  button and on the Multi-lens pill is the rows it leaves across the three tabs
  with the other buttons as they stand (an entry type counts its own rows: two
  pressed show both); the list and the numbers share `filterRows` (22 Dec;
  `test/deck_truth.test.js`). The grade tabs and At level leave funds out of their
  number (owner, 2026-08-13), but not with one sector picked: he asked for it by name, and
  PROPERTY, FUND and ETF are nearly all funds. An empty list names the tab that holds the rows ("They
  are on the WATCH tab"), asked of `buildList` itself; the name is a press of that tab
  (`data-go-tab`), so it saves what the tab saves, and it carries no number (a tab's
  header leaves funds out). With no scan loaded for the market every number and
  the Pipeline fold is a dash; with Multi-lens on and the lens files still coming
  the numbers are "…", never 0. "Scanned" is the file's `scanned` (names with
  prices); `universe_size` is called listed. No A+/A/★ pills on the
  status card (the toolbar has the counts), no SMA legend, no deck stalled strip
  (the count is in the book line). Phone rows: grade edge, at most two WHOLE
  chips (never an ellipsis), ~84px.
- **PhaseMap:** a phone with no saved `pm-density` opens in COMPACT (one line
  per record, and on a phone a small second one for the sector word since 2027-01-01;
  ILLIQUID / HALT RISK never dropped from it). The engine's trailing
  "Analysis only — not financial advice." is stripped at DISPLAY
  (`PM.stripDisclaimer`; chart.js has its own) — the engine still writes it by
  spec Section 6, and dropping it at the source is an OWNER (spec) item.
- **Loading:** system.html fetches the backtest files only as their section
  approaches; alerts render only the newest day until another is opened.


---

## NEXT100 (2026-11-03)

Owner: *"come up with another 100 things worth refining/fixing ... Chasing
profitability"* → "Do it all please". The staged list with the evidence for
each item was reviewed twice against the repo and the book; Stage 1 (items
1-13) shipped as PR #86 and the first half of Stage 2 (14-18, 20) as the next
PR, both on 3-4 Nov. No trade rule moved; Stage 7 (83-100) is trade-affecting
and goes to the hc4-3 decision pack with its replay test first (#96, no
trades on a shut market, shipped early on the owner's order of 22 Dec).

- **Stage 2, the replay as a fair judge (simulation only):** the decision
  replay runs at LIVE SLOT PRESSURE (`VIVEK_PARITY_SLOT_SCALE` "universe":
  the book cap and per-market sector cap scaled to the pooled sample share,
  floor `VIVEK_PARITY_SLOT_SCALE_MIN` 3 / 1 per sector; the unscaled baseline
  prints beside it) and every R/slot-month carries total R and the LIVE-MIX R
  (per-market averages reweighted to the hc4-1/hc4-2 market mix read from the
  book at run time) — `scanner/replay_stats.py`, #15. NASDAQ (and any blank)
  replay sectors are filled read-only from `data/sector_map.json` → the
  universe cache → the book and bucketed through the bot's `_sector_key`;
  blank stays exempt (#20). A variant that passes the grid is re-run with the
  baseline on a second sample sharing no name with the first
  (`scanner/replay_replicate.py`, `VIVEK_PARITY_REPLICATE`): verdicts read
  "PASS (replicated)" / "PASS (not replicated)", only a replicated pass can
  be `best_variant`, a thin second draw is flagged (#18). `scanner/replay_noise.py`
  (#16/#17): `versus.random_timing` (every taken trade against
  `VIVEK_PARITY_RANDOM_DRAWS` 20 random signal days on the SAME series within
  ±`VIVEK_PARITY_RANDOM_WINDOW_BARS` 182, the plan re-anchored to the random
  fill, through the replay's own exit model; P = share of random books
  averaging ≥ the real mean R); beside every variant the paired entry-month
  block-bootstrap 90% band of the R/slot-month difference, P(no gain)
  (variant ≤ baseline; an identical variant reads 1.0) and a dropout-placebo
  pass rate scored with the real `variant_passes` gate. Reading rule: a PASS
  whose placebo rate is high or whose band straddles 0 cannot carry a money
  decision. Since 23 Dec 2026 the placebo prints "says nothing: N out, M in"
  where other names took the variant's freed slots (18 of 23 on a full-size
  book; it had printed "0% of 200" for V14, which no draw could have moved).
  Which names get a slot moves a full-size book by about 15R in ten years by
  itself, so ask how much of a gain came from trades the rule touched. `scanner/replay_summary.py`
  (#14) writes `data/research/decision_replay/summary.json` (schema 1, the
  live-rules arm's taken trades, each variant's verdict; the decision pack's
  same-weeks figure reads it; `run.slot_scale` names the caps the book ran at)
  and `inputs.json` (per name first/last bar, bar count, a close-series digest
  and one per full calendar year: the closed years tell a yfinance re-base from
  the same tape a week longer); a force-closed end-of-data trade is an OPEN row,
  a runner past TP1 included (its `exit_reason` keeps "trail"/"target",
  `closed_by` = "eod" says it is still open). Expect ~2 min more
  per replay, ~2× only on a run where a variant passes. Tests:
  `tests/test_replay_fair_judge.py`, `test_replay_noise.py`,
  `test_replay_summary.py`, `test_decision_replay_workflow.py`.
- **The full-size replay (22 Dec 2026, simulation only; first run 23 Dec, what it
  said is under GAME PLAN):** `scanner/replay_pieces.py` (plan / piece /
  pool) cuts the signal pass over every name into pieces and hands them back to
  `run_parity(loaded=..., halves=True)`; pooled and whole runs are the same, value
  for value. The pool refuses a missing, unreadable or doubled piece and one from
  another list, an earlier run's list, another period, ruleset or commit. A thin
  download (`VIVEK_PARITY_PIECE_MIN_PRICED`) opens the report as LOW PRICES, a piece
  priced on a later day as PRICED ON DIFFERENT DAYS; no price at all from
  `VIVEK_PARITY_PIECE_DEAD_FROM` (5) names or more of a market fails the piece. With
  every name drawn there is no second sample, so `scanner/replay_halves.py` runs the
  live rules and each passing variant on two fixed halves of the list at half the
  caps: "PASS (both halves)" / "(one half only)" / "(neither half)", and only the
  first can be `best_variant`. That is not proof: 2.6% of 1,600 made-up variants
  that change nothing read both halves. "Beat random days by more than luck" needs
  BOTH Ps at or under `VIVEK_PARITY_HALVES_MAX_P` (0.10): the share of random books as
  good, and since 23 Dec **P by month** (`replay_noise._p_by_month`: whole entry months
  resampled, because the trades of one month win and lose together; none under
  `VIVEK_PARITY_MIN_MONTHS` 12). P by month is a STRICT bar, not the chance of luck (with
  no edge it reads 0.10 or less 3 times in 100), kept so because random days are an easy
  opponent: half of them lie before the signal, on the way down to the level, which hands
  the rules about 0.02R. So every replay report also asks two fairer questions
  (`scanner/replay_fair.py`, `versus.fair`): the PICK, against another share of that
  market about as jumpy bought the SAME day, and the DAY, against the same book bought
  LATER (every trade moved the same number of bars, 60 books; P = the share that did as
  well, nothing resampled). Read these two first; no gate reads them. A run of one
  market can pass no variant (the gate needs ASX and NASDAQ). Tests:
  `test_replay_pieces.py`, `test_replay_halves.py`, `test_replay_noise.py`,
  `test_replay_fair.py`, `test_full_replay_workflow.py`.
- **V13 to V17 (22 Dec 2026, simulation only; nothing here is live):** all out on
  day 14, R:R at every fill, no short-history level, half at TP1, the entry stop
  until TP2. One `ParityRules` knob each, all off by default; numbers in
  `VIVEK_PARITY_EXIT_ALL_DAYS` and `VIVEK_PARITY_HALF_AT_TP1_SCALE`. The report's
  `baseline.history` table splits the live rules' trades by a full 200 bars
  against a short history, and the short ones into "the download starts too late"
  and "the name is young": the download's first day is the market's newest bar less
  the period asked for, never read off the names, and bars that begin within
  `VIVEK_PARITY_DOWNLOAD_START_DAYS` (30) of it count as listed before it. 244 of
  the 305 weekly trades in the 22 Dec run stood on a short average only because its
  prices start in Dec 2021, which the live scan rarely meets, so a big run is better
  read on ten years. The replay fills at the next open, so it cannot price a fill booked after
  the bell or on a day the name did not trade. `tests/test_replay_untested_ideas.py`.

## 20 MORE (2026-11-03)

Owner: *"I want to do another 20 odd things"* → "all the new ones" (the 16
items that move no trade rule; 9–12 went into the decision pack as
next-cycle candidates H1–H4). No trade rule, grade, gate or book row moved.

- **Decision replay** (`scanner/vivek_parity.py`): its baseline is the live
  rules, so since hc4-3 it opens no 3D reclaim and V6 / V8 are read the other
  way round (`V6_with_3d_reclaim`, `V8_3d_reclaim_off_asx_only`: the cell put
  back). Since hc4-3 it and both backtests also leave out every name the bot
  refuses as a listed product (`vivek_backtest.sample_less_products`, the bot's
  own matcher and switch). The draw is made as before and those names are then
  taken out of it, so the rule moves no other name, in the first draw or in the
  replication's second (`vivek_parity.drawn_symbol_map`); a listing added or
  dropped still re-draws a sample. The header line, `params.products_removed`
  and `coverage[market].product_rule` say how many went
  (`tests/test_replay_products.py`). `tests/test_product_rule_universe.py` pins
  what the bot's two name rules say today about 145 real names: a red line
  there means the bot's trades changed, which is the owner's ruling (the names
  he may want to move: `docs/archive/PRODUCT_RULE_NAMES_2026-12-22.md`).
  It mirrors hc4-2 (a break's
  R:R re-checked at the fill → `fill_rr`; one per company → `dup_company`;
  GICS sectors via the bot's `_sector_key`); a day's candidates go in the
  live scan's order (grade → score → R:R, `_rank_key`; `_build_row` now
  carries `score`/`rr`); variants V9 (no 1W break), V10 (1D break crypto
  only), V11 (cut at −0.5R adverse, `VIVEK_PARITY_MAE_CUTS`); house-fill
  R/slot-month; `ranking` (signals refused for a full book shadow-played
  once per episode, taken vs refused on contested days); the full markdown
  printed into the LOG (a cloud session reads logs, never artifacts);
  artifact 90 days. `decision_replay.yml` then runs `scanner/live_vs_replay.py`
  (each hc4-1 trade beside the replay's trade on that symbol).
- **Decision pack** adds three report-only readouts: stop fills past the stop
  (ASX split into gap vs scan lag from the archive), the −0.5R cut what-if,
  R per slot-month per cycle.
- **`bot_rules.json`** gains `capacity` (`time_stops_due`, `sector_load`),
  `skips` (`vivek_run.LAST_SKIPS`, why each row the deck tags "Bot cell" was
  not taken at the last in-session run, merged over the last published
  record) and
  `evidence_by_market` (replay under the bot's entry rule as it stands now · live
  rules closes of every cycle and setup, dropped ones included · A+ longs vs the
  index). `scanner/time_stop.py` `time_stop_due` is
  the ONE definition of the time-stop day that repo code imports (stdlib-only:
  the digest and the decision pack import the file; `vivek_journal` re-exports
  it; journal.js `timeStopOf` is the browser's; the check-in script, which
  imports nothing from the repo, holds a copy pinned to it by
  `tests/test_vivek5_checkin.py`); `next_slot_day` is the same day for the
  "next slots" lines (`capacity.time_stops_due`, the digest's "Bot book full"
  line), moved on to today, or the market's next session day, while a row
  past its day is still open. Only the refusals `vivek_bot.decide()` makes
  itself (already held, same company, cooldown, the caps) carry the symbol
  (MECHANICAL, flagged); `_record_skips` names the earlier ones (stop, thin,
  grade, fund, side) from the rows `decide()` was given, and records
  `level_gate` for the rows the level gate kept from it (2026-12). Every code
  needs its words in app.js `NOT_TAKEN` (pinned).
- **Site:** deck — the Bot-cell tag carries the bot's own "not taken"
  reason (`NOT_TAKEN`, inside the tag, never a new chip) and the book fold the
  next slot day; journal — room-for-more line, GICS industry fold, the day-14
  reading under "Days left" (with the day it was really taken: rows already past
  day 14 when the stamp began were read late), the switch between sets of rules
  (tiles/running total/closed list only; `gbs:jr-cycle`); system page — the by-market evidence card (via
  `VivekBook.rules()`, never a third download); Ignition — the forward
  bucket's count beside the replay's.
- **Digest:** one line under the header when the book is full, with the
  next time-stop day. **Actions:** checkout@v5, setup-python@v6,
  setup-node@v5, cache@v5, upload-artifact@v5 (Node 24).

## GAME PLAN, phases 1-3 and 6 (2026-12-22)

Owner: *"sprawl as many agents as required to come up with a game plan in
phases to improve it all ... so I can automate my trading"* → "Go phases 1 2 3
6". The plan is `docs/GAMEPLAN_2026-12-22.md` (9 phases, the road to real
money, his open decisions); its 140 reviewed findings are
`docs/archive/GAMEPLAN_2026-12-22_findings.json`. No trade rule, grade, gate
or book row moved in these phases. Phase 4's main run, the full replay, ran on
23 Dec (its own bullet below); phases 5, 7, 8 and 9 have not started.

- **The 22 Dec replay on hc4-3 code** ("What the 22 Dec replay said" in the
  decision doc): today's rules lost (346 trades, −0.100R; 1W reclaim −0.092R
  over 300), the 7-day wait did nothing, and the 3D reclaim put back scored
  better (V8 +0.238R over 95). It and the 3 Nov run drew different names
  (33 shared) and the weekly reclaim changed sign between them, so neither
  figure is quoted for or against a rule any more; hc4-3 was left alone.
- **The full replay (23 Dec: every name, ten years, hc4-3 rules; "What it said" in
  the decision doc). No edge shown.** 2,865 trades at +0.032R (+0.060R with stops
  filled at the stop), $42,000 to $69,000 before fees with an error of about $47,000:
  level with a share about as jumpy bought the same day (+0.006R apart, P 0.30) and with
  the same book bought later (+0.011R apart, P 0.30), and behind an index fund by 0.6%
  to 1.0% of the position a trade (error 0.4).
  - By the letter of the question written before the run the rules PASS (they beat
    random days on the whole list and in both halves). That was overruled after the
    figures were in, because random days proved too easy an opponent; say so whenever
    the answer is quoted.
  - The nearest thing to an edge is the DAY on the 1,672 trades most like the live ones
    (a full 200 bars): +0.036R, and 1 of 60 later books did as well (P 0.02). Four fifths
    of it is one half of the list and an eighth the last three years; a similar share
    bought on those days did nearly as well (+0.019R apart, P 0.17), an index fund better.
  - 141 trades bought in six market rebounds made four fifths of what is left after fees.
  - **None of 23 rule changes and none of nine new ideas cleared the bar set beforehand.**
    The nine are dropped for good: never re-tuned and tried again. V14 (the reward check at
    every fill) may go into hc4-4 as a stricter rule, not as a gain; the 3D reclaim stays
    out. No market passes for real money.
  - Waiting on the paper book cannot settle it: a true +0.05R a trade needs about 13 years
    against zero, about 3 against a similar share bought the same day. A next search is
    judged on those two opponents and the fund, and locks away whole MONTHS, not names: an
    idea about the state of the market reads the same weeks in both halves of the names.
- **The four-way test (23 Dec, his number 21, "Test the other screens"; simulation only,
  no trade path reads it):** PhaseMap, Momentum, Ignition and one plain rule (hold the past
  year's 30 strongest shares a market, swapped monthly), each against the average of the 20
  shares most like the one bought, bought the same day, and against STW or QQQ held the same
  days. `scanner/lens_trial_rules.py` (one share's bars in, the screens' trades out),
  `lens_trial_score.py` (similar shares, the fund, months, the bar, verdicts),
  `lens_trial.py` (plan / piece / pool, the report), run by `lens_trial.yml`. The pass mark
  was written and pushed before the code and is the law: the decision doc, "the other three
  screens take the same exam", with every later change logged there and
  `tests/test_lens_trial_score.py` holding `config.LENS_TRIAL_*` to its words. 40 blind runs
  are marked first; more than 5 passing = no answer counts. One run, no second try with a
  kinder setting. The years before 2019 stay unopened: they are the second exam.
  - **What it said (run 51259261754, 23 Dec; "What it said" in the decision doc): nobody passed
    anywhere, nobody came close.** Bar 2.53 errors, best of the twelve 0.51. Lead a trade over
    a similar share, both markets: PhaseMap -0.13% (error 0.17, 4,503 trades), Momentum -0.06%
    (0.13, 12,301), Ignition -0.65% (0.72, only 213: too few to judge), the plain rule +0.49%
    (1.49, 1,951). After fees against the index fund: -0.61%, -0.67%, -1.46%, -0.01%. A second
    copy of the test found the same 19,021 trades and verdicts. For Momentum that is an answer:
    even the top of its range would not pay the fees. For PhaseMap nearly: a small lead could
    still hide (one market alone, or the companies missing from the list, about 0.25% a trade).
  - Settled by it: no more looking for a share-picking rule in these screens, no re-tuning and
    trying again. They stay report-only. Never show or word one of them as an edge.
  - Any new rule can sit the same exam: add it in `lens_trial_rules.py`, write its pass mark
    down and push it first, and count it as one more chance to be lucky. The marking and the
    lessons are in the pass mark's twelve changes; the two that matter most: a survivors' list
    rises, so the similar shares need the same money at work every morning (condition 5), and a
    false price fills nothing.
  - When to run it: Tuesday to Saturday, 8:45 to 10 am Melbourne: the US close is final and the
    ASX is not open yet. Yahoo takes back the last US close from about 20:15 New York for one to
    twelve hours, so a run in the Melbourne afternoon can end NASDAQ a day early for most names and
    open with PRICED ON DIFFERENT DAYS, as this one did (4:46 pm). It touches the last day only.
- **The insider rule's exam (24 Dec, his number 23 a, "Both, fund page first"; simulation only):**
  two or more officers or directors buying within about a week, US$100,000 together, bought at the
  next open and held 21 daily prices. **NOT SHOWN on both lists** (run 51529206070; the second
  copy, run 51530189106, found the same trades and verdicts; "What it said" at the end of the
  decision doc). Scanner's NASDAQ list: +1.64% a trade over similar shares (716 trades, 2.79 errors,
  bar 2.62), failed only condition 3 (US$400 behind QQQ after fees over 2019 to 2022); half the
  lead is 5 trades, most of the rest 2025. All US shares: +0.52% (error 0.55).
  - Settled by it: no more looking for a rule in US company news; the rule is never re-tuned and
    tried again, and a near miss is not shown as an edge. The profit rule was dropped untested.
  - The second copy of the exam was never merged (the pass mark's point 13 is met by the run above).
    `insider_trial.yml` stays for the record: another run is a second try, so it is his call.
- **The small end of the ASX (28 Dec, "Judge number 2", then "Yes run the checks / Then lower bar to
  100k volume ... / Then surprise me"; simulation only):** the same exam on ASX shares that trade
  A$50,000 to under A$250,000 a day, ground the bot's floor had kept out of every judged figure:
  Specs' A+ and A cards, Ignition, and the plain strongest-shares rule (`lens_trial.py --exam small`,
  `lens_trial_rules.specs_signals`, `tests/test_small_trial.py`, `tests/test_small_trial_more.py`; the
  pass marks and "What they said" are in the decision doc, "the small end of the ASX takes the same
  exam" and "the checks on the small-shares pass, a lower bar, and one left-field rule").
  - The morning (run 52202714503): Specs PASSED (+3.96% a trade over similar small shares, 473
    trades, 2.94 errors, bar 2.50) and the plain rule PASSED (+2.89%, 2.66); Ignition NOT SHOWN.
    A second program written from the words alone AGREED trade for trade (run 52241513408).
  - **The years before 2019 (run 52241513245, second copy agreed): nobody passed, so both passes
    are TURNED DOWN.** Specs +4.21% over 199 trades, 2.24 errors (too few to rule out luck); the
    plain rule 2.88 errors but A$28,800 behind the index fund over 2011 to 2014.
  - The band cut at A$100,000 (run 52242332811): Specs' lead is about 4% in both halves; the
    smaller half passed by a hair (2.53) and failed its own early years (run 52243788465, 1.20).
  - "Back from the halt" (buy a small share that returns from a 2 to 5 day halt and closes up,
    run 52243097339): NOT SHOWN, -0.53% over 495 trades. Dropped.
  - **With one ASX price step charged on every buy and sale** (evening, "Run Specs again with the
    price step charged"; the same saved prices marked again, runs 52285210240 and 52285275724,
    second program AGREES; the decision doc, "Specs again, with the price step charged"): Specs'
    lead over similar shares that pay nothing is -0.60% a trade in 2019 to 2026 and +0.12% in 2011
    to 2018 (errors 1.20 and 1.82); with the similar shares charged too, +2.81% and +2.66%; behind
    the index fund in both. The step costs about 4% of the money in a trade, which is the whole
    lead. By the rule written first that is the end of Specs as a thing to trade. `python -m
    scanner.lens_trial remark` marks a finished run's saved pieces again (small and early only, by
    hand: no workflow runs it; `tests/test_small_trial_step.py`).
  - Settled by it: Specs and the plain rule are never shown or worded as an edge, nothing in the
    bot moves, and none of the three is re-tuned and tried again. No run charges for the price
    step, about 1.8% of the price a side at these buys, which is about Specs' whole lead.
- **The wide search (28 to 29 Dec, "Find me an edge attack this from many different angles", then "Yes
  to all"; the decision doc, "the wide search, and the three things he said yes to"):** 61 ideas from
  16 angles, each attacked; no return was run for any; eight were left and none is a strategy that works.
  - **The index dip rule (SPY, 2-session RSI under 10 above the 200-day average): FAILED and dropped**
    (run 52390392365: 80 trades in 2008 to 2018, +0.160% a trade, P 0.164 against the same trades moved
    later; US$11,144 against US$21,379 in the fund). Never tried again with other numbers or on
    another fund; `dip_rule_check.yml` stays for the record.
  - **ASX guidance-upgrade headlines: NO GO and dropped** (run 52388811238: the reader read the real page,
    232,051 rows and none unread; 107 matching headlines since 2019 on 382 names, 600 needed). No exam was
    written and no price run; never put up again with other words. `asx_announcements_check.yml` stays for
    the record.
  - **Where a stop gets filled:** a cost read on the book's own closes, never a pick (the bot book's
    "Fill-bar and close stamps"); one read at 150 closes or 30 Sep 2027.
  - Fully franked dividends wait on a paid franking history (his open data-provider decision).
  - Dead and not to be put up again: timing the index fund in or out (a rule that sits in cash cannot
    beat the fund), options selling and coin funding carry (they need a short side), US company news.
- **A count of closed trades alone reads 0.1R to 0.2R too low on a young book** (23
  Dec): stops and the 28-day clock close the losers inside a month, the winners stay
  open. hc4-1's lines count that way: on ten years of the same setups, ending at 0R,
  PR-0's (-0.25R at 40) is crossed four or five times in ten and PR-1's final one (-0.15R
  at 40) about six, so neither trip says much (the 3D reclaim stays out because the replay
  shows no gain from it; all 159 live ones, open rows included, average -0.12R). Print
  "closes + open" beside any closed-only figure, and draw new lines on entries, as PR-9 on
  do.
  Counted alike, the live book and the replay agree on the same days (all 302 trades
  -0.085R against -0.09R to -0.13R): no fault in the bot.
- **Deck (phase 1):** the bot strip's recent events come from app.js
  `bookEvents()`: every close is considered (the combined book's closed list
  is market-ordered, never chronological); a close with `closed_at` is
  ordered by it and shows an age, a date-only close sits at its exit date and
  shows the date. A saved or default grade tab with no row for the side on
  screen gives way to the first tab with one (A+, A, WATCH) under one muted
  `.tab-note` line; `gbs:prefs.tab` is never rewritten by it and an explicit
  choice (a tap, the arrow keys, `?tab=`, a saved view) stops it.
  `triggerState()` is the one place a `trigger_bar` is aged: a trigger on a
  bar still forming at the scan is current; it mirrors
  `vivek_run._trigger_bar_forming` (one case table,
  `tests/test_trigger_bar_forming_mirror.py`). The SMA-proxy chip covers
  every shown plan measured on a short history (`proxyPlans()`).
- **Journal (phase 1; what it opens on changed 25 Dec):** the switch opens on
  All trades until the bot has closed `CELL_MIN_N` (20) trades of the cycle in force
  (`defaultView`; opening on the new cycle whatever it held put three empty boxes
  over 250 closed trades), then on that cycle; the line under the pills says which
  and why. A saved `gbs:jr-cycle` still wins ("live" = the cycle in force, whichever
  it is by then; tapping what the page would open on anyway clears it). `setsTable`
  sets every cycle side by side, open trades and hand closes included, with what
  changed in each. The six tiles and one set's running total are the RULES' closes of the
  view (`viewRecord`, built on `prIsRules` / `prR` / `pyRound`); "Average, open
  trades included" = rules closes at realised R plus every open row at `realized_r +
  unreal_r`; under the tiles, in sentences: why the average is what it is, the hand
  closes (R and $), and the way to the whole account (`recordNote`). The Performance fold's week review, R distribution
  and Exit quality read the rules' closes of EVERY cycle through the same
  `viewRecord` (`foldCloses`); one line at its top (`renderFoldHand`) counts the
  hand closes they leave out (NEXT100 #55). One case table, `tests/fixtures/record_cases.json`,
  holds `viewRecord` to the decision pack's own helpers
  (`tests/test_journal_record_mirror.py`, `test/journal_checkpoints.test.js`):
  changing either side means editing both. The top card's reserved height is
  five measured bands in journal.css (re-measure when its words change); the
  room-for-more line and the industry fold wait
  for the book like the table above them, never "60 of 60 slots free" over
  a full book; the fold's last line counts NASDAQ fills with no earnings
  date known at the fill (report only).
- **Specs and the system page (phase 1):** the Specs header dot is green
  only when the night's own download covered the whole ASX list, else amber
  with one sentence in counts under the pills ("covers 1,184 of 2,064 names;
  the other 880 returned no bars", "N on saved bars"). About 210 ASX names
  never return bars, so it is amber most nights, as Momentum's is (a
  threshold is his call). The system page's by-market card labels its replay
  column "replay, no time stop" and says it is not the live exit rule
  (`tests/test_system_card_labels.py` holds the label to its facts).
- **Decision pack (phase 3):** beside every rules-closes figure the pack
  prints "closes + open" (rules closes plus every open row at booked + open
  R, with the SE; hand closes stay out; an open row is a mark, not a
  result). New report-only sections: Scoreboard, Each cycle three ways (R,
  dollars as sized, dollars at an equal risk a trade), Entry stamps (score,
  rank third, forming trigger bar; under `VIVEK_PACK_MIN_N` 20 = "too few to
  read"), R net of an ASSUMED broker minimum fee, Whole shares and ASSUMED
  exchange ticks, Re-entries, Fill and close stamps. The ASSUMED tables
  (`VIVEK_ASSUMED_BROKER_MIN_FEE`, `VIVEK_ASSUMED_TICK_SIZE`,
  `VIVEK_PACK_EQUAL_RISK_PCT`, `VIVEK_PACK_COARSE_TICK_R`) are UNVERIFIED (no
  broker is chosen) and only the pack may read them, but for the broker minimum,
  which the four-way test charges too (`scanner/lens_trial_score.py`; fenced,
  `tests/test_decision_pack_scoreboard.py`). The checkpoints header says when
  `summary.json`'s cycle is not the live cycle; the evidence brief's
  live-cycle line ends "closes + open: ...".
- **Chart and engine parity (phase 6):** two suites joined by
  `tests/fixtures/chart_engine_parity.json`: `tests/test_chart_engine_parity.py`
  rebuilds it from the engine's own resamplers and SMA over 12 frozen
  histories and fails on drift; `test/chart_engine_parity.test.js` makes the
  shipped chart.js reproduce it. After a deliberate engine resampling or SMA
  change: `python3 tests/test_chart_engine_parity.py --write`, then the node
  suite; red there means the chart draws other bars than the engine grades.
  The weekly STAMP differs by design (the engine labels a week by its Friday,
  the chart by the week's last session); sessions, prices, the distance
  between the stamps and the marker lookup are pinned instead.
  `scripts/chart_parity_probe.js` (the nightly `chart_parity.yml`) slices
  chart.js by name (`SLICED_CONSTS`, `SLICED_FUNCTIONS`, `CHART_CALLS`): a
  rename in chart.js needs the same edit there; a constant or helper those
  lean on is taken along by itself (`sliceChart`). `FAIL_ON_MISMATCH` is the
  one switch that turns a nightly mismatch, or a run that compared nothing,
  red (his call, after a few weeks of tables). Crypto rows read from Binance
  and crypto 4H levels are not probed.
- **ASX coverage (phase 6; on the deck since 24 Dec, his number 10):**
  `<market>_vivek.json` carries `priceable`, `not_priceable` and
  `coverage_priceable_pct`: coverage over the lines a feed can price (a line
  is left out only when its sector is in `universe.NO_CLASS_SECTORS`, "Not
  Applic" or "Class Pend", a blank sector is not one, AND it has no frame
  this scan; about 99.6 on a healthy ASX scan, the same as `coverage_pct` on
  NASDAQ and crypto). **The deck's ASX coverage reads that figure** (owner,
  24 Dec 2026: "Show ASX coverage as 99.6% of what can be priced, and turn
  its dot amber under 95%"): app.js `scanCoverage` is the one reader, behind
  both the amber pill (`#scan-fresh`) and the tooltip of the line under the
  title, which say "99.6% coverage of the 1,856 lines that can be priced"
  and "208 lines have no price feed and are left out". The pill turns amber
  under `config.SCAN_COVERAGE_PRICEABLE_AMBER_PCT` ({"asx": 95}; mirrored in
  app.js with the old 80 and the 50-name floor, pinned by
  `tests/test_js_config_mirrors.py`). A market not named there (NASDAQ,
  crypto, which sits near 88 every day) and a file without the three keys
  keep the old reading: `coverage_pct` under 80. Naming another market is
  his call. `coverage_pct` itself is UNCHANGED (about 90 on the ASX), and
  run.py's "!! LOW" still counts every line for itself, before the scan, so
  the scan LOG still lets a scan missing up to 196 real ASX names pass; the
  deck now goes amber once 93 of the 1,856 are missing. The system page's coverage table
  shows counts, never a percentage, and did not change. A reused cached
  frame counts as data in all of them: read `from_cache` beside them. The
  rule keeps no memory, so labelled funds lost with a cold cache are left
  out too and an outage can read high (1.4 points at worst so far, 6.4 at
  most). Nothing is dropped from the universe on those labels (120 labelled
  lines price). Fenced: nothing in the trade path reads the keys or the
  floor, and no Python reads the floor at all
  (`tests/test_coverage_priceable.py`; the deck's cases are in
  `test/deck_truth.test.js`).
- **The 22 Dec rule changes, reviewed again overnight:** what was fixed, what
  waits for his OK and what needs his ruling is in the decision doc ("22 Dec
  2026, overnight: the live changes were reviewed again"). The fix
  for a REAL late-session halving booked as a share split came in on his yes.
- **Rule words on screen follow the rules file:** system.html fills the entry
  cells (`entry_cells`, `entry_cells_list`, `entry_cells_walk`), the day the rules
  started, the cycle tag and the listed-product row from `bot_rules.json`; the typed words are the
  offline fallback, held to config by `tests/test_rule_wording.py`
  (`test/rule_wording.test.js` runs the page's own hydrator). The status sheet
  counts a cycle's closes with no target: a cycle's checkpoint lines, when it
  has them, are the journal's "How the rules were tested" fold.
