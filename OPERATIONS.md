# Vivek 5.0 — Operations Runbook

Last updated: 2026-12-22 (the kill switch's real clock, Runbook 8 "the bot is
unattended", the owner's switch-on steps, the timed restore drill, the off-site
copy and the Cloudflare Pages build count); before that 2026-10-14 (REFINE200
#88/#100: every workflow, the cron-job.org clock, "Who triggers what", and the
kill switch / watchdog / alert sections). `CLAUDE.md` holds the rules; this
file is how to run it and what to do when something breaks.

---

## Quick reference

| What | Command |
|------|---------|
| Run a VIVEK scan | `python -m scanner.run --market asx` (or nasdaq / crypto; `--limit 40` for a quick slice) |
| Check the kill switch (loss check, flattens only on a breach) | `python -m scanner.broker.kill_switch --dry-run` |
| Audit bot-book integrity (read-only; append-only vs git HEAD + open-row money and entry dates) | `python -m scanner.broker.vivek_run --verify` (`--no-head` only to check a restore, Runbook 2) |
| Rebuild the derived combined book | `python -m scanner.broker.vivek_run --rebuild-combined` |
| Is every open row at the configured notional? (read-only) | `python scripts/resize_book_notional.py --check` — exit 0 yes / 3 rows to restate / 4 an off-target row it cannot restate (Runbook 7) |
| Freshness watchdog (read-only preview) | `python -m scanner.watchdog --dry-run` |
| Decision-pack checkpoints (read-only) | `python scripts/decision_pack.py` |
| Run all tests | `pip install -r requirements-dev.txt && python -m pytest -n 4 --dist loadfile`, then every `node test/*.test.js` |
| Serve the site locally | `python serve.py` (http://localhost:8765) |

---

## How the system runs day-to-day

Two clocks drive everything. **cron-job.org** (free, keeps real time) pings the
site's `/api/heartbeat` and `/api/morning_plays`, which dispatch GitHub Actions
workflows; **GitHub's own crons** are the backups (GitHub runs them late or not
at all: in the week to 5 Oct it ran 5/35 ASX, 8/35 NASDAQ and 41/~168 crypto
scans). Cloudflare Pages serves `public/` on every push to `main`.

**A day an exchange is shut** (a public holiday; owner ruling 2026-12-22).
Nothing changes in the schedule: the weekday scans still run and still publish
(at the last session's closing prices), so "Last scanned", `/api/health` and
the watchdog read as on any other day, and the NEWS page heads those numbers
as the last session's. What changes is the paper bot: on a
full-day closure in `config.MARKET_HOLIDAYS` it opens nothing and books no
stop, target, trail or time stop for that market, and the scan log's bot line
says so: `bot book: N open | 0 short | NASDAQ is shut all day (Christmas Day):
nothing opened, closed or time-stopped`. A time stop that falls on the day
fires at the next session; the journal's countdown shows that day. The
decision pack (`python scripts/decision_pack.py`, "Market holidays") lists the
moved time stops and anything the book ever dated on a closure.

A closure the table does not list is caught by its prices (also since
2026-12-22): a stock market's in-session run that finds no price bar dated
today opens, closes and time-stops nothing either, and the bot line says `ASX
has no price bar for <date>`. A price feed that has stopped sending today's
prices looks exactly the same to the bot, so it is an alarm once it lasts:
`no_bar_<market>` under "Watchdog alerts".

### The cron-job.org jobs

Managed from a session with `ops.yml` (`cronjob-list` / `cronjob-get` /
`cronjob-history` / `cronjob-update` …; confirm every change with a read-back).
Each job runs in its market's own timezone, so DST never moves it.

| Job id | Name / schedule | Calls | Effect |
|---|---|---|---|
| 8587588 | ASX hourly, :10 11:10–16:10 Sydney, weekdays | `/api/heartbeat?market=asx&stale_min=…` | heals an overdue ASX scan |
| 8587590 | `scan ASX close (Sydney)`, 16:40 Sydney, weekdays | `/api/heartbeat?market=asx&stale_min=15` | **the on-time ASX closing scan** (the 16:10 ping's scan lands ~16:20, so at 16:40 the ASX is stale and heals on final prices) |
| 8587683 | `scan ASX close probe (Sydney)`, 17:20 Sydney, weekdays | `/api/heartbeat?market=asx&stale_min=40` | heals only when no scan stamped at/after 16:40 has landed |
| 8587599 | crypto, :22 every hour UTC, every day | `/api/heartbeat?market=crypto&stale_min=45` | **the hourly crypto scan** (it starts `scan.yml` for crypto; since 15 Dec it has started 164 crypto scans, GitHub 26) |
| 8587591 | NASDAQ open, 10:40 New York, weekdays | `/api/heartbeat?market=nasdaq…` | the first NASDAQ scan |
| 8587598 | NASDAQ hourly, :10 11:10–16:10 New York, weekdays | `/api/heartbeat?market=nasdaq…` | heals an overdue NASDAQ scan; the 16:10 one is the post-close scan |
| 8424425 | `slot=asx (post-close ladder, UTC)`, every 30 min 06:15–10:45 UTC, Mon–Fri | `/api/morning_plays?slot=asx&key=…` | dispatches morning_plays.yml; the first rung after the ASX closing scan sends the ASX digest |
| 8424432 | `slot=us`, every 30 min 20:15–23:45 UTC, Mon–Fri | `/api/morning_plays?slot=us&key=…` | the NASDAQ + Crypto digest, the same way |

cron-job.org switches a job off by itself after a run of failed calls.
`clock_check.yml` reads the list once a day and goes red naming any job that is
off, gone, pointed somewhere else or silent (what to click: HEALTHCHECK.md, "Run
failed: Clock check"). A job created again gets a new id: change it in
`config.CLOCK_JOBS`, this table, CLAUDE.md's table and the check-in skill's
`references/schedule.md`; `tests/test_cronjob_check.py` fails until all four agree.

`/api/heartbeat` dispatches `scan.yml` only when that market's
`public/data/<m>_prices.json` is older than `stale_min` (floored per market:
asx/nasdaq 15, crypto 45, all 90), at most 30 heals per market per UTC day,
with a 25-minute heal window per market. `scan.yml`'s gate
(`scripts/scan_gate.py`) then scans only a market that is in its hours (or owes
its closing scan). Each completed morning_plays run also wakes `momentum.yml`,
`best_buys.yml` and `phasemap_due.yml`.

### Workflows (all 35)

| Workflow | Trigger | What it does |
|---|---|---|
| `scan.yml` | heartbeat dispatches + GitHub superset crons (gate decides) | VIVEK scan of the market(s) in hours + their slice of the paper book + the confluence alert. ASX 11:00–16:45 Sydney, NASDAQ 10:30–16:45 New York, weekdays; never crypto on a schedule |
| `crypto_bot.yml` | GitHub's `:22` and `:52`, every day, the backup clock | crypto scan + crypto slice of the book, skipped while the live crypto scan is under 65 min old; hosts the watchdog (annotates only) |
| `kill_switch.yml` | every completed `scan.yml` / `crypto_bot.yml` run (workflow_run, since 2026-12-21) + a `15,45` cron as the fallback | per-market session-loss check on the book; hosts the watchdog; the `watchdog-alarm` job goes red once per CRITICAL episode |
| `close_position.yml` | manual | closes bot-book positions (`journal_type=bot`, batch up to 60) — Runbook 4 |
| `resize_book.yml` | push touching `.github/resize-kick`; manual (dry run by default) | one-shot restatement of the OPEN book at the configured notional + republished `bot_rules.json` — Runbook 7 |
| `phasemap.yml` | one market after its close (started by `phasemap_due.yml`, weekdays); all three at `30 8` UTC (GitHub runs it hours late, at any time of day) | PhaseMap + schema gate, and Specs with the ASX. The run's title says which: "PhaseMap after the close - asx", "PhaseMap nightly scan", "PhaseMap by hand - asx" |
| `phasemap_due.yml` | every completed morning_plays run; manual | names the one market whose newest finished bar PhaseMap has not read and starts `phasemap.yml` for it (twice at most per market and session); most runs start nothing |
| `confluence.yml` | when the nightly PhaseMap run completes; `45 8` UTC backstop | the confluence check over the fresh PhaseMap files. An after-close run does not wake it; the next hourly scan does the same check |
| `ignition.yml` | `14 0` UTC + backstops `14 1,2` + intraday `44 5,11,17,21` + Sunday `37 3` replay; push `.github/ignition-kick` | IGNITION crypto screen + mini charts (+ replay) |
| `ignition_asx.yml` | `24 6` UTC Mon–Fri + backstops `24 7,9` + intraday `54 0,2,4` + Sunday `17 2` replay; push `.github/ignition-asx-kick` | IGNITION ASX |
| `ignition_nasdaq.yml` | `34 21` UTC Mon–Fri + backstops `34 22,23` + intraday `54 14,16,18` + Sunday `47 4` replay; push `.github/ignition-nasdaq-kick` | IGNITION NASDAQ |
| `momentum.yml` | `30 6`, `30 21` Mon–Fri, `20 8` daily, `41 */3` backstop; after every morning_plays run | MOMENTUM: screens the newest market due |
| `best_buys.yml` | `47 5,6` (ASX) and `37 20,21` (NASDAQ) Mon–Fri, `13 */6` backstop; after every morning_plays run; push to main touching `.github/best-buys-kick`; manual (market asx, nasdaq or auto; dry run) | BEST BUYS (report only): screens the newer market due and commits its daily list and its weekly one, each with its mini charts (four files). A weekly list that could not be made: the daily pair is committed, then the run ends red |
| `morning_plays.yml` | dispatched by the cron-job.org ladders; backstop crons `58 5,6`, `50 7,8` (ASX) and `50 21,22` (US), Mon–Fri | the HIGH CONVICTION digest to Discord |
| `alert_returns.yml` | `20 22` UTC + `50 23` backstop | the edge pipeline: forward returns, rosters, book stress, report, `edge_summary.json` |
| `evidence_brief.yml` | `0 21` UTC | read-only evidence brief into the run's step summary |
| `backup_book.yml` | every completed `scan.yml` / `crypto_bot.yml` run (workflow_run) + `35 21` / `35 23` UTC fallbacks, all through one slot gate | nightly `backups/<stamp>/` + 90-day artifact + an encrypted copy outside GitHub once its secrets are set ("Off-site copy") |
| `lens_backtest.yml` | Sunday `0 8` UTC | PhaseMap/Specs/VIVEK replays → Insights (`vivek_backtest.json`) |
| `vivek_backtest.yml` | 1st of the month `0 8` UTC | long-only evidence `vivek_backtest_longonly.json` |
| `decision_replay.yml` | push touching `.github/replay-kick`; manual | READ-ONLY replay of the live rules + decision variants; artifact + step summary |
| `full_replay.yml` | manual; push touching `.github/full-replay-kick` | READ-ONLY replay of the live rules over every name, in pieces; about 40 minutes over ten years (23 Dec 2026); tables in the step summary and the log, report artifact 90 days. If a piece fails, press "Re-run failed jobs" within 7 days. If the report opens with LOW PRICES, re-run that one piece's job (the arrow beside it) and the pool follows |
| `lens_trial.yml` | manual; push touching `.github/lens-trial-kick` | READ-ONLY four-way test: PhaseMap, Momentum, Ignition and a plain strongest-shares rule against a similar share and an index fund, over every ASX and NASDAQ name, in pieces; five minutes on its first real run (23 Dec 2026); best started between 8:45 and 10 am Melbourne, Tuesday to Saturday, when the US close is final and the ASX is not open yet; the report in the step summary and the log, report artifact 90 days. If a piece fails, press "Re-run failed jobs" within 7 days. If the report opens with LOW PRICES, re-run that one piece's job (the arrow beside it) and the pool follows. If it opens with NO ANSWER, the test itself is wrong somewhere and no verdict in it counts. A kick file whose one word is `small` runs the small-shares exam of 28 Dec 2026 instead (ASX only); the button runs the four-way test, and so does a kick file whose one word is `four`. A push runs the exam its kick file names and no other: the file taken out or left empty runs nothing (a green run with one notice, in which only the plan job ran), and a file that names no exam (a mistyped word, a capital letter, anything beside the word) is a red run that runs nothing; it never falls back to the four-way test. One kick a push, and the next only when the run before has finished: the exams share the one file and one group a branch, GitHub gives one run for a push however many commits it holds, and a third run that arrives while one is going and one is waiting cancels the one that was waiting. Five more words, each run once, sit the later exams of that day (the decision doc, "the checks on the small-shares pass, a lower bar, and one left-field rule"; `tests/test_small_trial_more.py`): `early` (the small-shares exam on buys from 2011 to 2018, every later price cut off), `bands` (Specs and the plain rule in each half of the band, cut at A$100,000 a day), `halt` (one rule, back from the halt), and `bands-early` and `halt-early` (those two on the years before 2019, only if their first run passes). For `small`, `bands` and `halt` the years end on 31 Dec 2026 (96 months): a download that reaches 2027 is cut off there and the report says so. Where a piece's own calendar is not the market's, the pool finds that piece's trades again on the market's (a correction of 28 Dec, the decision doc's A.3; it holds for `small` too) and the report prints both answers: the first way beside the corrected one, which stands (`tests/test_small_trial_calendar.py`). The first screen says what the rules written first make of a pass, never a bare "Passed" for `bands` or `halt`. The second copy of the exam (run from its branch, never merged) knows `small` and `early` only: given another exam's run it marks nothing and ends red |
| `sec_data_check.yml` | manual; push touching `.github/sec-data-check-kick` | READ-ONLY count of the SEC's free files (insiders' purchases, quarterly results, filing histories) for the two news rules in draft: no prices, no returns; under two minutes on 24 Dec; the report in the step summary and the log, report artifact 90 days. A second 90-day artifact, `insider-lines-<run id>`, is the list of insiders' purchases the exam reads (no names); the log's block "The list of purchases for the exam" says what is in it and whether the series of quarters is whole. An insider file that has moved is looked for on the SEC's own page; `PARTIAL (insider file ... is missing)` means it was not found there either. Needs the `SEC_USER_AGENT` secret (owner step 5); without it the run is green and asks the SEC for nothing. Green on every answer: read the last line, `SEC DATA CHECK: OK`, `PARTIAL (...)`, `COULD NOT FETCH (...)` or `COULD NOT CHECK (...)`. Its GO and STOP lines are read against numbers written first (the decision record, "Number 23 (a): the data check") |
| `insider_trial.yml` | manual; push touching `.github/insider-trial-kick` | READ-ONLY exam of the insider rule: shares that two or more of their company's bosses reported buying, held for a month, against similar shares and an index fund, on the scanner's NASDAQ list and on all US shares, in pieces; about ten minutes by its own sum. It needs one thing, the run number of the SEC data check whose list of purchases it reads (the digits at the end of that run's address): typed on the button, or alone in the kick file. That run's artifact `insider-lines-<run id>` is kept 90 days. Best started between 8:45 and 10 am Melbourne, Tuesday to Saturday. The report in the step summary and the log, report artifact 90 days. If the plan stops, it says why. The list of purchases is not whole: run the SEC data check again and give its new number. A directory did not answer: run it again; it takes no older list instead. If a piece fails, press "Re-run failed jobs" within 7 days. If the report opens with LOW PRICES or CLOSES MISSING, re-run the job of the piece it names (the arrow beside it) and the pool follows. PRICED ON DIFFERENT DAYS needs nothing. If it opens with NO ANSWER, the marking failed its own check: no verdict counts, and it is run again only if a plain mistake is found. The log's last line is the answer (above it are lines of packed figures, @@). No answer counts until the second copy of the exam has found the same on the same prices. One run: nothing is changed and tried again |
| `dip_rule_check.yml` | manual; push to main touching `.github/dip-rule-kick` | READ-ONLY: the index dip rule on 2008 to 2018 (the wide search's D, part one), where it can fail and cannot pass. Under a minute of work; the report in the step summary and the log, which ends in every trade between @@BEGIN and @@END and then `DIP RULE CHECK: FAILED`, `NOT FAILED`, `COULD NOT CHECK (...)` or `COULD NOT FETCH (...)`. Green on every answer. Commits nothing, own group, no watchdog entry. One run: another is his call |
| `asx_announcements_check.yml` | manual; push to main touching `.github/asx-announcements-kick` (the merge that first brings that file to main is such a push, so it starts the first run) | READ-ONLY count of the ASX's own yearly lists of announcement headlines (the wide search's B): no price scored, no returns, no announcement opened. Twenty probe names first, then every ASX name trading A$300,000 a day (funds and trusts out) for each year from 2019: about 3,800 pages, ONE at a time, a second after the last answer ended, to www.asx.com.au only, so two to four hours (the script stops asking after 300 minutes, the job's limit is 330; the probe prints the pace). A page is tried again only after an HTTP 5xx or a timeout; a refusal never, and ten answers in a row that are no list stop the run. The report in the step summary and the log; the 90-day artifact holds it, `events.json`, `price_sensitive_headlines.json.gz`, `names.json` and the first raw pages (the page had never been seen when the reader was written: a `COULD NOT CHECK` is mended from them). Green on every answer: read the last line, `ASX ANNOUNCEMENTS CHECK: GO`, `NO GO (...)`, `COULD NOT FETCH (...)` or `COULD NOT CHECK (...)`. A NO GO drops the idea for good, so it is said only on a clear miss: a list known to be cut short (a further page) or lists not had that could hold the shortfall read COULD NOT CHECK or COULD NOT FETCH. Commits nothing, own group, no watchdog entry. The go lines were written first (the decision record, "B. ASX company announcements: a count first, with no price in it"); another run after an answer is his call |
| `dispatch_scan.yml` | push touching `.github/scan-kick` | dispatches `scan.yml` (market=all) — how a cloud session triggers a scan |
| `ops.yml` | manual | cron-job.org / Cloudflare actions for a Claude session (a failed action is a green run; read the `OPS RESULT` line) |
| `clock_check.yml` | `33 1` UTC daily; manual | reads cron-job.org's job list once; red when one of the eight jobs above is missing, switched off, has no next run, calls something else or has gone quiet. No key or no usable answer = a green run whose last line says `COULD NOT CHECK` |
| `test.yml` | push to main (path-filtered) / PR | the CI gate (pytest, JS suites, e2e) |
| `test_alerts.yml` | manual | alert-path self-test — sends one test message through every configured channel |
| `commit_sentinel.yml` | every push to main except the workflows' own data pushes (GitHub starts no workflow for a push made with a workflow's token: it ran for 25 of the 1,467 pushes in the 30 days to 22 Dec) | flags unknown pushers / identities, force-pushes and a push of 20 or more commits, which GitHub lists only in part (detection only) |
| `crypto_source_check.yml` | manual; push `.github/crypto-source-kick` | read-only crypto venue check + a dry crypto scan |
| `data_depth.yml` | manual | read-only probe of how much free history each source serves |
| `chart_parity.yml` | `47 22` UTC nightly; manual (`rows`, `symbols`, `seed`) | read-only check that the published 1D/3D/1W/4H levels sit where the chart's own bars put them; a mismatch is a warning on a GREEN run (read the `CHART PARITY:` line) |

---

## Who triggers what

For every scheduled job: what normally starts it, what catches a miss, and
what a missed run looks like from the outside. "Heal" = a cron-job.org ping
through `/api/heartbeat` that dispatches `scan.yml`.

| Job | Primary clock | Backstops | A missed run looks like |
|---|---|---|---|
| ASX intraday scans | cron-job.org **8587588** (hourly :10 Sydney) | GitHub `scan.yml` `7 0-6 * * 1-5` superset; any later heal | deck "Last scanned" for ASX over ~1h in session; status lamp amber past 90 min; watchdog `scan.yml` WARNING after ~12 session-hours |
| ASX closing scan | cron-job.org **8587590** (16:40 Sydney) | **8587683** probe (17:20 Sydney); GitHub `41 5,6` and `57 5,6`; the next heal ("missed closing scan") | the ASX scan stamped before 16:40 (pre-auction prices on the deck and the bot's ASX marks); the ASX digest waits — the ladder keeps retrying until a post-close scan exists |
| NASDAQ scans (incl. the post-close one) | cron-job.org **8587591** (10:40 NY) + **8587598** (hourly :10 NY, the 16:10 ping is the closing scan) | GitHub `37 14,15`, `7 16-21`, closing `47 20,21`; any later heal | NASDAQ "Last scanned" over ~1h in session; the US digest waits for a scan stamped after 16:05 NY |
| Crypto scan + book | cron-job.org **8587599** (`:22` every hour UTC, through `/api/heartbeat`, which runs `scan.yml` for crypto) | GitHub `crypto_bot.yml` `:22` and `:52`, skipped while the live crypto scan is under 65 min old | crypto "Last scanned" over ~1h; `/api/health` goes 503 once the book is 4h old; watchdog crypto scan WARNING at 4h |
| Kill switch + watchdog | every `scan.yml` / `crypto_bot.yml` run that FINISHES wakes `kill_switch.yml` (workflow_run, since 2026-12-21; the first wake-up ran at 02:15 UTC on the 22nd), so it rides cron-job.org's clock: 16 wake-ups in its first 7 hours, the checks (one cron run among them) 3 to 51 min apart, median 22 | GitHub's `15,45` cron, which GitHub ran 3 to 4 times a day in place of 48 (100 runs from 15 Nov to 21 Dec, longest gap 26.4h; 28 runs in the 6.5 days to 22 Dec, median gap 5.3h); `crypto_bot.yml` also runs the watchdog, annotations only | when scans stop, the wake-ups stop with them and only the cron is left, so a "Watchdog CRITICAL" email can wait hours (Runbook 8). The watchdog does not watch `kill_switch.yml`'s own runs (dropped 2026-10-14) |
| Morning plays — ASX slot | cron-job.org **8424425** ladder (06:15–10:45 UTC) | GitHub `58 5,6`, `50 7,8` | no ASX post in the Discord channel by ~17:30 Melbourne; morning_plays runs that say "not post-close yet" (normal before the closing scan lands) |
| Morning plays — US slot | cron-job.org **8424432** ladder (20:15–23:45 UTC) | GitHub `50 21,22` | no NASDAQ + Crypto post by the Melbourne morning |
| Momentum | each completed morning_plays run (so the ladders) + GitHub `30 6`, `30 21`, `20 8` | GitHub `41 */3` | the Momentum page's stale dot (30 weekday hours stocks / 30 h crypto); no watchdog entry by decision |
| Best buys | each completed morning_plays run (so the ladders) + GitHub `47 5,6` (ASX) and `37 20,21` (NASDAQ) Mon–Fri, a few minutes after each bar-final in both halves of the DST year | GitHub `13 */6`; a push to main that changes `.github/best-buys-kick` (the file's one word, `asx` or `nasdaq`, screens that market with no due check; any other word, `auto` say, leaves it to the gate, which may find nothing due); a manual dispatch | the Best buys page says "OLD LIST" (its last run over 30 weekday hours ago); no watchdog entry by decision. A run that could not download says so in a warning on a green run and keeps the last list. A RED run with the daily list committed means the weekly list was not made that night (the screen's exit 4; its `::error::` line gives the reason). The weekly page keeps its last list until that market's next close: later wake-ups find the daily list fresh and stop, and so does "Re-run" on a run a timer started. To retry sooner, dispatch the market by name or push the kick file with its name (no due check) |
| Ignition crypto | GitHub `14 0` UTC | `14 1,2` (skip once today's file is on the branch) | the ⚡ pill shows STALE (run over 26h, or the newest bar older than UTC-yesterday after 06:00 UTC) |
| Ignition ASX | GitHub `24 6` UTC Mon–Fri | `24 7,9` (`scripts/ignition_due.py asx`, also re-runs on a lagging tape) | STALE after 50 weekday hours, or more than half the names behind the last close |
| Ignition NASDAQ | GitHub `34 21` UTC Mon–Fri | `34 22,23` (`ignition_due.py nasdaq`) | as for the ASX |
| Ignition weekly replays | GitHub Sunday `37 3` / `17 2` / `47 4` UTC | a manual dispatch with `backtest` or a kick push | the forward bucket stops growing; `<m>_backtest.json` older than a week |
| PhaseMap + Specs | each completed morning_plays run (so the ladders) wakes `phasemap_due.yml`, which starts `phasemap.yml` for the market whose bar has just become final: ASX 16:45 Sydney, NASDAQ 16:30 New York, crypto 08:00 UTC, weekdays | the next rung (one more try), then GitHub `phasemap.yml` `30 8` UTC, all three markets, every day; or dispatch "PhaseMap nightly scan" by hand | the PhaseMap page's "bars to" a session behind for that market; its after-close runs green with a `::warning::`, then a red nightly; watchdog WARNING at 34h (no successful run) / 2 days (`latest.json`, its oldest market) |
| Confluence ping | the pass inside every `scan.yml` run (hourly, all three markets) | `workflow_run` when the nightly PhaseMap completes (an after-close run does not wake it); GitHub `45 8` UTC | no new alignments on the ALERTS page after a PhaseMap run; watchdog WARNING at 34h |
| Edge pipeline | GitHub `alert_returns.yml` `20 22` UTC | `50 23` (skips when the ledgers are already updated) | `edge_summary.json` older than a day; watchdog WARNING at 34h |
| Evidence brief | GitHub `evidence_brief.yml` `0 21` UTC | none | no brief in that day's run summary (nothing else depends on it) |
| Clock check (are the cron-job.org jobs still on?) | GitHub `clock_check.yml` `33 1` UTC, hours late on most days; never cron-job.org, which is what it checks | none; dispatch "Clock check" by hand | no "Clock check" run that day (nothing else depends on it). Green runs that end `CLOCK CHECK: COULD NOT CHECK` for several days in a row: the key was revoked (HTTP 401 or 403 in the log) or the API changed, and nothing is watching the jobs until that is fixed |
| Nightly backup | the first `scan.yml` / `crypto_bot.yml` run to FINISH after 21:35 UTC wakes `backup_book.yml` (workflow_run; scan.yml is cron-job.org's hourly clock, so it lands ~21:36–22:30 UTC) | GitHub `35 21` and `35 23` UTC (5–23.5h late in Dec 2026); every automated run skips once a snapshot is stamped at/after that night's 21:35Z opening | newest `backups/<stamp>` over 26h → watchdog CRITICAL → a red "Watchdog CRITICAL" run in kill_switch.yml |
| Weekly lens backtest | GitHub `lens_backtest.yml` Sunday `0 8` UTC | none | Insights numbers a week stale; watchdog WARNING after 8 days. A run Yahoo throttled is green with a warning: that market keeps its last good numbers and the SYSTEM page's sample line names the run they came from |
| Monthly long-only backtest | GitHub `vivek_backtest.yml` 1st `0 8` UTC | none | watchdog WARNING after 32 days; a throttled market as for the weekly run |
| Chart parity probe | GitHub `chart_parity.yml` `47 22` UTC | none (a manual run) | one nightly table fewer; nothing depends on it. It rebuilds each level as the scan saw it, so a late run still works |

If GitHub's scheduler and cron-job.org are both down, `/api/health` is the
alarm: it goes 503 once the published book is 4h old. It only reaches anyone
if an uptime monitor is watching it. **Uptime monitor: an UptimeRobot monitor
on `/api/health` is on record from August 2026** (`functions/api/health.js`
notes on 2026-08-07 that it sends GET). **Not confirmed since:** nothing
records that it still exists, how often it checks or where its alerts go, and
a cloud session cannot see the UptimeRobot account. Owner step 3 below
confirms it (or sets it up again); then write here the service, how often it
checks and where its alerts go.

### Cloudflare Pages builds (measured 2026-12-22)

Every push to `main` is one Cloudflare Pages build, and the scans push about
50 times a day. From GitHub's activity feed (`gh api
"repos/FakeCurrency/googy-boys-scanner/activity?ref=refs/heads/main&time_period=month"`):

- **1,467 pushes to `main` in the 30 days to 22 Dec 2026** (1,442 by the
  Actions bot, 25 merges): 34 to 60 on a whole day, median 51 (48 to 60 on a
  weekday, 34 to 38 at a weekend). By calendar month:
  October 1,545, November 1,436, December 1,063 by the 22nd (about 1,540 at
  that pace). Pushes and commits are nearly the same number here (1,486
  commits carry a date in the same 30 days): a scan pushes one commit.
- **Cloudflare is building all of them today.** GitHub shows a "Cloudflare
  Pages" check on each built commit. Of 227 pushes sampled (all 147 of the
  last three days, and 80 picked at random from the rest of the 30 days)
  every one carries that check as a success, December's pushes past the
  1,000th included.
- **Against the plan: nothing is being refused, and the plan was not read.**
  Cloudflare's limits page gives 500 builds a month on the free plan and
  5,000 on Pro. 1,467 is about three times 500, so either the account is on a
  bigger plan or the allowance is not being enforced here. `ops.yml
  cf-deployments` (read-only) on 22 Dec, 12:30 UTC: the newest eight
  deployments all succeeded, each a few seconds after its push. The plan
  itself: Cloudflare dashboard → Manage Account → Billing.
- **If builds were ever refused, it would be quiet:** scans keep committing
  and GitHub stays green while the live site stops changing. `/api/health`
  reads the published book, so it goes 503 four hours later, which only
  reaches anyone through an uptime monitor (owner step 3). Runbook 5 is the
  response.

`commit_sentinel.yml` is not a push counter: it ran 25 times in those 30 days,
once per merge, because a push made with a workflow's own token starts no
workflow.

---

## Starting and stopping

No manual start is needed. The system is **paper only**: nothing places real
orders, and no live broker key is set (an Alpaca paper pair and a Bybit testnet
key are: "Kill switch" below).

- **Pause the paper book** (no scans, no new trades): disable `scan.yml` and
  `crypto_bot.yml` in GitHub → Actions → (workflow) → … → Disable workflow, and
  pause the six heartbeat jobs (`ops.yml cronjob-update` with `enabled: false`,
  then `cronjob-get` to confirm) so `/api/heartbeat` stops trying to dispatch a
  disabled workflow. While they are paused the daily "Clock check" run is red: that
  is expected, and it stops once they are back on.
- **Resume:** re-enable both workflows and the jobs; the next heal catches up.
- The kill switch never liquidates the paper book; it only flattens the broker
  account a market is mapped to, and the one that can be reached is Alpaca's
  PAPER account (NASDAQ).

---

## Kill switch

`kill_switch.yml` (job `check`; since 2026-12-21 it runs after every finished
scan, about 45 times on a weekday and 30 at a weekend, with the `15,45` cron as
the fallback: "Who triggers what") reads the BOT BOOK per market and
measures each market's session the same way the runner's guard does
(`vivek_guard.session_pnl` over the market-local day), with LIVE quotes where it
can get them and the last stamped mark otherwise. It fires when a market's
session loss reaches `VIVEK_BOT_MAX_DAILY_LOSS_PCT` (3%) of
`VIVEK_BOT_ACCOUNT_EQUITY` ($150,000) = **$4,500 per market**. Unlike the
runner's guard it does not value an unpriced position at its stop, and a limit
of 0 switches it off.

When it fires:
1. It flattens only the broker that holds that market
   (`VIVEK_KILL_SWITCH_BROKERS`: ASX paper-only, NASDAQ Alpaca, crypto Bybit) —
   and only if that broker's keys are set. Alpaca's PAPER pair is, so a NASDAQ
   fire tells that paper account to close everything and cancel its orders. The
   Bybit testnet key has no secret, so a crypto fire reaches nothing, though its
   message still says "attempted on: bybit". No live key is set anywhere.
2. It sends a `kill_switch` CRITICAL alert through the router (no channel is
   configured, so it is logged and annotated). Since the 22 Dec alarm change
   the watchdog step of the same run also raises it as CRITICAL
   `kill_switch_<market>`: one red run per episode, so GitHub's email
   carries it.
3. The paper book is NOT modified; the runner's own guard halts new entries for
   that market's session.

If the bot book cannot be read, nothing is checked: the run page says so with an
`::error::` line and a `scan_error` alert goes out. The run stays green. See
Runbook 2.

---

## Watchdog alerts

`scanner/watchdog.py` runs inside `kill_switch.yml` (after every finished scan
since 2026-12-21: while scans are landing a check comes every 3 to 51
minutes, 22 at the median, measured over its first 7 hours; when they are
not, 3 to 4 a day from GitHub's `15,45` cron) and `crypto_bot.yml`
(its hourly cron, which GitHub ran about 8 times a day in the week to 22 Dec,
longest gap 12.8h; annotations only). It
exists because of the 2026-07-20 staging incident:
runs can finish GREEN while committing nothing, and GitHub's cron can silently
skip runs for hours. It covers both with **content probes** (timestamps inside
committed files: the book, the crypto scan, PhaseMap, backups, universes) and
**run-history probes** (`WATCHDOG_RUNS` in config: each workflow's last run in
which its working job actually ran — a gate-skipped run does not count; scan.yml
is judged on market-session hours only).

**How a finding reaches you (2026-10-14).** No alert channel is switched on
yet (the phone alert is owner step 1), so:
- every due finding is annotated on the run page — `::error::` for CRITICAL,
  `::warning::` for WARNING, `::notice::` for a recovery;
- a CRITICAL finding is handed ONCE per episode to `kill_switch.yml`'s
  **`watchdog-alarm`** job, which fails (its name starts "Watchdog
  CRITICAL"), so GitHub's failure email carries it. The `check` job stays
  green. One exception: `unpriced_<market>` fires again for each further
  position that reaches its limit. With the phone alert on, a finding the phone took raises no red
  run; one whose push was refused still does, and the push is tried again on
  every check (`watchdog.raise_alarm`).

Noise contract: first detection, a reminder every 6h while unresolved, one
recovery notice. A file that is missing or cannot be read, or a question GitHub
does not answer, ends nothing: what was open stays open, named on the run page as
"still open, could not be checked this run", until an answer says otherwise. If a
workflow FAILED outright, GitHub's own email is the alert and the watchdog stays
quiet about it: an open "last successful run" alarm for it stays open, with no
reminders, until a run succeeds. Thresholds: `WATCHDOG_*` in config.

**What each finding means / what to do:**

- *"bot book updated_at is Nh old"* (CRITICAL) — no run has SAVED the track
  record recently. Runbook 1.
- *"book MISSING / unreadable"* (CRITICAL) — Runbook 2.
- *"<workflow>: last successful run Nh ago"* — the schedule is being skipped
  or the work is being skipped. Check "Who triggers what" for that job's
  primary clock (for scans: is cron-job.org firing? `ops.yml cronjob-history`)
  and dispatch it by hand.
- *"newest backup is Nh old"* (CRITICAL) — dispatch "Backup bot book" today
  (a manual run always snapshots), then investigate: the snapshot rides the
  first scan to finish after 21:35 UTC, so check that scans are landing (the
  cron-job.org heartbeat) and that the "Backup bot book" runs they woke did
  not fail. Before 2026-12-08 this fired on GitHub's late crons alone (2 and
  8 Dec).
- *A red "Backup bot book" run on (nearly) every scan* (GitHub's own email,
  not the watchdog) — the snapshot path itself is failing before its push,
  so every wake-up retries it: read the failing step. Fix the cause, then
  "Run workflow" once (it snapshots and verifies). Not "Re-run": that
  replays the red run's own copy of `backup_book.yml` from its old commit
  (only its checkout reads main), so it proves a fix to a script, never one
  to the workflow file. If the fix waits, disable the workflow meanwhile
  (Actions → "Backup bot book" → ⋯ → Disable workflow) and re-enable it
  after; the watchdog's backup_stale still counts the hours.
- *"PhaseMap latest.json is N days behind"* — that is its oldest market. Open
  that market's last runs ("PhaseMap after the close - <market>", then the
  nightly) for the reason, and dispatch "PhaseMap nightly scan" for it.
- *"<MARKET> book last saved by a scan ... hours of its own trading session
  ago"* (CRITICAL `scan_stale_asx` / `scan_stale_nasdaq`, NEXT100 #13) — that
  stock market's in-session scans stopped saving its book for more than 3
  session hours, so its stops and time stops are not being checked. Check
  cron-job.org first (`ops.yml cronjob-history` for that market's job ids),
  then the `scan.yml` runs, then tap SCAN for that market.
- *"the exchange-closure table runs out"* (CRITICAL `holiday_table`,
  2026-12-22) — the bot books nothing on a day listed in
  `config.MARKET_HOLIDAYS`, and the list ends (ASX 28 Dec 2027, NASDAQ 24 Dec
  2027). ONE finding for the whole table, from 45 days before the earlier
  market's last listed closure. Add the next year's full-day closures, the
  whole year and both markets together, to `MARKET_HOLIDAYS` in
  `scanner/config.py` (the one edit), from each exchange's own calendar;
  early closes are not listed. Until then nothing is wrong. Left alone, a
  second finding, *"the exchange-closure table has run out"* (CRITICAL
  `holiday_table_lapsed`), raises a second red run the day after a market's
  last listed closure: from then only the no-price-bar rule (next entry)
  keeps the bot from trading a holiday at the previous close. A ONE-OFF
  closure (a day of mourning: the ASX shut on 22 Sep 2022, the US markets on
  9 Jan 2025) is in no calendar until days before: when an exchange announces
  one, add the date to the same table before the day. Not added, the
  no-price-bar rule still books nothing that day, and says so as an alarm
  three hours into it. Add the same date to `EXTRA` in
  `tests/test_market_holidays.py` with its reason in the same commit: that
  test holds the table to the exchanges' standing rules, so the checks are red
  on the table edit alone.
- *"<MARKET>: N in-session bot run(s) in a row found no price bar for the
  day …"* (`no_bar_asx` / `no_bar_nasdaq`, 2026-12-22; a WARNING after 1 hour
  of that market's session, CRITICAL and one red run after 3, once a second
  run has found the same) — the scans are running, but none of that market's prices is dated today, so the bot
  treats the market as shut: it opens nothing there and tests no stop,
  target or time stop. Look at any other price source (your broker's app,
  the exchange's website) to see which of two things it is:
  - **The exchange is shut today**, on a day no calendar lists. The bot is
    right and nothing is wrong. Ask Claude to add the date to the closure
    table (the entry above), which also ends the alarm.
  - **Shares are trading.** Yahoo is not sending today's prices. Tap SCAN
    for that market; if the alarm is still there an hour later, ask Claude to
    look. Close nothing by hand: the first scan that finds a price for today
    clears the alarm and tests every stop again.

  A check that could not read that market's book leaves this alarm as it was.
  One early scan before any share has traded is normal and stays silent. *"1
  in-session bot run found no price bar ... and none has looked again"* is one
  skipped run and then no scan at all: the scan clock has stopped, and
  `scan_stale_<market>` (above) is the alarm to act on.
- *"<MARKET>: N held share(s) show no trade for 2 full sessions or more"*
  (`no_trade_asx` / `no_trade_nasdaq`, 2026-12-22; a WARNING, never a red run):
  a held share has stopped trading (a halt, a suspension, a takeover), or its
  price bars have simply ended ("last price bar <day>"). The bot still marks it
  at its last price, so its stop cannot be hit until it trades again, and its
  time stop would sell it at that price. Look up its announcements. A halt ends
  by itself, and the first run that sees a trade clears this. If it has stopped
  for good, ask Claude to close that one trade: the journal's Emergency close
  closes every trade at once, or the quiet ones you pick. The journal shows a
  halted row as "no trade since <day>".
- *"<MARKET>: N of M held names had no price from <day> at the latest run"*
  (`behind_asx` / `behind_nasdaq`, 2026-12-22; a WARNING from a quarter of that
  market's open rows, at least 3; CRITICAL and one red run once the watchdog has
  been seeing it for more than 3 hours of that market's session, so one odd run
  is only a warning): the scans are running and some names have the day's price,
  but the feed is leaving many held ones out, so that run tested their stops on
  an earlier day's price or not at all. It mostly passes by itself. Tap SCAN for
  that market; if it is red, ask Claude to look.
- *"<MARKET>: the cap of 6 positions per sector cannot see every name ..."*
  (`sector_cap_asx` / `sector_cap_nasdaq`, 2026-12-22; a WARNING after one
  in-session run, CRITICAL and one red run after two in a row): the run could
  not give its names a sector, and the cap does not count a name with no
  sector, so the bot can overfill one sector until it is fixed. Trades already
  open are managed as normal. The message says which of two causes it is:
  - **The step failed.** The newest scan run's log has a line "sector merge
    skipped" that names the error. Ask Claude to fix it.
  - **Most of the list came out with no sector.** NASDAQ:
    `data/sector_map.json`, the only place its sectors come from, is damaged or
    has shrunk; ask Claude to put the last good copy back from git. ASX: the
    exchange's own company list came back without its sectors; ask Claude to
    look (every scan rewrites `data/universe_cache/asx.json`, so restoring it
    does nothing).
- *"<MARKET>: N held position(s) have had no price ..."* (`unpriced_<market>`,
  2026-12-22; a WARNING after 3 runs without a price, CRITICAL and one red run
  after 10, and another each time a further position gets there): those
  positions' stops and time stops are not being tested. Look the name up
  anywhere else. If it still trades, the price feed is dropping it: tap SCAN
  for that market, and if it is still listed the next day ask Claude to look.
  If it has gone for good (taken over, renamed, delisted) no price will come
  back: ask Claude to close that one trade. (The journal page's "Emergency
  close" closes every trade at once, or the quiet ones you pick.)
- *"NASDAQ: the last N trades in a row were taken without knowing when the
  company reports ..."* (`earnings_blind_nasdaq`, 2026-12-22; a WARNING at 3
  trades in a row, CRITICAL and one red run once they cover 2 days): Yahoo did
  not answer the earnings lookup and the bot carries on when it does not, so
  its rule of staying out for 3 days before results was not applied to those
  trades. Nothing to do to the trades already open. The next trade whose lookup
  works clears it; if it goes on, ask Claude to check the yfinance version.
- *"<MARKET> loss guard has HALTED new entries …"* (CRITICAL
  `loss_guard_<market>`, 22 Dec alarm change) — the daily or weekly loss
  limit for that market was reached and the bot has stopped opening
  positions there; what is open is still managed. The safety net working,
  not a fault: nothing to fix. Runbook 3. It clears by itself when the
  window rolls (a recovery notice follows).
- *kill switch fired* (CRITICAL `kill_switch_<market>`, 22 Dec alarm change)
  — the kill-switch step of that same run measured the market's session
  loss past $4,500. Also the safety net working. Runbook 3.
- *"the GitHub key that starts the scans (GH_DISPATCH_TOKEN) expires in N
  day(s)"* / *"… has EXPIRED"* (CRITICAL `dispatch_token` /
  `dispatch_token_expired`, 22 Dec alarm change; from 30 days ahead, one red
  run a week) — renew the key, as in the Lamp entry below. Past the date
  cron-job.org's scans, SCAN, the digest ladders and the emergency close are
  all refused.
- *`queue_wait_scan.yml`* (WARNING, 22 Dec alarm change) — GitHub took more
  than 10 minutes to start a scan run. Nothing to do unless it keeps
  happening.
- Lamp: *"GitHub key expires in N days"* (NEXT100 #12) — regenerate the
  repo-scoped PAT (Actions: read and write) and replace `GH_DISPATCH_TOKEN` in
  Cloudflare (stored as Text). The next heal or scan records the new date on
  `/api/health`.

**Must-change gates.** Every workflow that commits data FAILS (red run → email)
when a scheduled run stages none of its must-change outputs
(`scripts/assert_staged.sh`). A red run with "ASSERT-STAGED FAILED" means output
was produced but LOST between the scan step and git — the 2026-07-20 staging
incident pattern. Manual dispatches only warn.

**External heartbeat.** `GET /api/health` returns 200 while the published bot
book is under 4h old, 503 otherwise — served by Cloudflare, no GitHub
involvement. It is an alarm only while a free uptime monitor is pointed at
it: one is on record from August 2026 and has not been confirmed since
("Who triggers what", under the table); owner step 3 below confirms it.

`?max_h=N` overrides the threshold. `?market=asx|nasdaq|crypto` is a **manual
probe only** ("did THIS market scan?" — it reads `<m>_prices.json`); nothing
automated calls it.

**Prove the alert channels deliver:** Actions → "Alert-path self-test", or
locally `python -m scanner.watchdog --test-alert` with `NTFY_TOPIC` /
`GBS_SMTP_*` / `TELEGRAM_*` exported. It prints, per severity, which channels
delivered and why the others did not (the phone is off until `NTFY_TOPIC` is
set; Telegram is muted by `config.TELEGRAM_ENABLED = False`; SMTP is unset).
Run it after any alert-secret change. Adding a channel: see CLAUDE.md "Alerts".

**Mark-sanity guard.** A mark that moves more than `VIVEK_MARK_SANITY_PCT`
(ASX/NASDAQ 35%, crypto 60%) against the last accepted mark does NOT manage the
position: stops/TPs pause, `suspect_price_runs` counts on the row, an `anomaly`
alert fires on the 2nd consecutive hit, and the price is ACCEPTED on the 3rd, so
a real crash is delayed at most two runs. A clean split ratio is restated into
the new basis (R unchanged, recorded under `splits`) rather than read as a crash.
A stock that really moved by a split-like amount late in the last session is not
a split: that day's own bar still holds the last mark, so the move is booked as
the loss or gain it is, and the log says "NOT restated as a split".
The kill switch drops such quotes the same way. Nothing to do if you see one.

---

## Environment variables and secrets

| Variable | Where | Purpose |
|---|---|---|
| `GH_DISPATCH_TOKEN` | Cloudflare Pages | fine-grained PAT, **this repo only**, "Actions: Read and write" — lets `/api/scan`, `/api/close`, `/api/heartbeat` and `/api/morning_plays` dispatch workflows |
| `MORNING_PLAYS_TRIGGER_SECRET` | Cloudflare Pages | the key the cron-job.org digest ladders pass to `/api/morning_plays` |
| `CLOSE_PASSWORD` | Cloudflare Pages | the password the journal's Close buttons ask for (`/api/close`, since 25 Dec 2026; Runbook 4 says how to change it). The owner's word: never in the repository, a log or a commit. With none set, nothing can be closed from the site |
| `DISCORD_MORNING_WEBHOOK_URL` | GitHub secret | the morning-plays digest's Discord webhook (absent = a green no-op) |
| `CRONJOB_API_KEY` | GitHub secret | read by `ops.yml` and, once a day, by `clock_check.yml` |
| `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | GitHub secrets | read only by `ops.yml` |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | GitHub secrets | alert channel — muted by `config.TELEGRAM_ENABLED = False` |
| `GBS_SMTP_HOST/PORT/USER/PASS`, `GBS_ALERT_TO`, `GBS_ALERT_FROM` | GitHub secrets | email alert channel — unset (an owner action, REFINE200 #78) |
| `BYBIT_API_KEY`/`SECRET`, `BYBIT_TESTNET`, `ALPACA_*` | GitHub secrets | only the kill switch's flatten path. Set: Alpaca's PAPER pair, the Bybit testnet key and its flag. Not set: the Bybit secret and any live key. The owner keeps the Bybit ones (22 Dec 2026) |
| `OFFSITE_BACKUP_PASSPHRASE`, `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET` | GitHub secrets | read only by `backup_book.yml`'s off-site step — unset until owner step 4; with none set the step does nothing |
| `SEC_USER_AGENT` | GitHub secret | read only by `sec_data_check.yml`: the line that tells the SEC who is asking. SET 24 Dec 2026 (owner step 5); with it unset that run asks the SEC for nothing |
| `NTFY_TOPIC` (and `NTFY_SERVER`, optional: blank means ntfy.sh) | GitHub secret | the phone alert's topic — unset until owner step 1, and with it unset nothing is ever sent (the channel was being built on 2026-12-22; that step's check says whether it is live) |

Orphaned (nothing reads them; safe to delete): the old Discord alert webhook,
`TICK_SECRET`, `GBS_SYNC_CODE`.

---

## Owner steps: switching the safety pieces on

Four things only the owner can switch on, each about ten minutes. They are
independent: do them in any order. (Step 5 at the end is not a safety piece:
it is one secret for a research run.) Each ends with a check that proves it
worked. Cloudflare, GitHub and the phone apps move their menus; the names
below were written on 2026-12-22 from memory, not read off the live screens
(a cloud session cannot open them). If a name is not where a step says, send
Claude a screenshot rather than guessing.

### Step 1 — A phone alert (ntfy)

What it gives you: the CRITICAL alarms buzz your phone. Today they reach you
only as a GitHub email you may not see for hours. You get one loud alert when
something goes wrong, an ordinary reminder every 6 hours while it lasts (once
a week for an alarm about a coming date), and a message when it clears. An
alarm your phone took sends no GitHub email any more; if the push fails, the
email still comes. The channel was being built on 2026-12-22; check 6 below
proves whether it is live.

1. On your phone, install the free app called **ntfy** (App Store or Google
   Play) and open it. Allow notifications when it asks.
2. Make up a topic name nobody could guess. **The topic name is the
   password:** anyone who knows it can read your alerts and send you fake
   ones. Use `vivek5-` followed by at least 20 random letters and digits from
   your password manager. No spaces.
3. In the app tap **+** (Subscribe to topic) and paste the topic name (paste
   it, do not type it: capitals count). Leave "Use another server" off, tap
   **Subscribe**.
4. On a computer open GitHub → the `googy-boys-scanner` repository →
   **Settings** → **Secrets and variables** → **Actions** → **New repository
   secret**. Name: `NTFY_TOPIC`. Secret: paste the same topic name (not a web
   address). **Add secret**.
5. Still on GitHub: **Actions** tab → **Alert-path self-test** in the left
   list → **Run workflow** → **Run workflow**.
6. **Check:** within a minute or two the phone shows a test message from
   Vivek 5.0 (there may be two, a loud one and an ordinary one). On GitHub,
   open that run and scroll to its summary: the lines start
   `watchdog: test-alert`, and the one for CRITICAL must name `ntfy` after
   "sent via". Telegram and email are listed after "NOT delivered" with the
   reason; that is expected, they are not set up.
7. If the phone stays silent: check the topic is spelt the same in the app
   and in the secret (make the secret again; GitHub never shows the old one),
   check the phone's settings allow notifications for ntfy, then repeat
   step 5. If `ntfy` is listed after "NOT delivered" instead, the words in
   brackets beside it say why. If no line mentions ntfy at all, the channel
   is not in this version of the code: stop and tell Claude.
8. Tell Claude it is on, so "Alert routing" below is updated to say so.
9. **From then on the phone is the alarm.** If you change phones, delete the
   app or mute it, those alarms reach nobody, because GitHub no longer emails
   them. Either set the app up again with the same topic (step 3) and repeat
   steps 5 and 6, or delete the `NTFY_TOPIC` secret on GitHub, which brings
   the emails back for anything that goes wrong after that.

### Step 2 — A login on the close and scan buttons (Cloudflare Access)

**Where it stands (seen 25 Dec 2026):** the login is ON for `/api/close` and not
for `/api/scan`. So closing trades from the site takes this login first and then
your password (Runbook 4), and you chose to keep both. To put it on SCAN too, add
the second address (step 5 below).

**To see that it lets you in** (it closes nothing): open
`https://googy-boys-scanner.pages.dev/api/close`, give your email address and type
the code it sends. You should land on a small dark page that begins "This is the
address behind the journal's Emergency close". If it does not know your address,
the policy in step 7 is the thing to change, or in an emergency use GitHub
(Runbook 4).

What it gives you: closing trades from the site has needed your password since
25 Dec 2026 (Runbook 4), so this step is the stronger lock on that, and the only
one on SCAN, which anyone who opens the site can press (rate-limited; it starts
an ordinary scan, in which the bot trades by its own rules as always). After
this, those two addresses ask for a code emailed to you, and closing asks for the
password as well.
**Only these two paths get the login:** `/api/close` and `/api/scan`.
Only the site's own buttons call them (SCAN, and the journal's emergency
close), so nothing automated breaks. Everything else must stay open, because
nobody is there to log in when it is called: `/api/heartbeat` and
`/api/morning_plays` (cron-job.org calls them; a login there stops the scans
and the Discord digest), and `/api/health`, `/api/price` and `/api/quote`
(the site, the charts and the uptime monitor call them).

**Know before you switch it on:** from then on SCAN and the emergency close
work only while you are logged in. When you are not, the button says so and
shows a **Log in** link: tap it, give your email address, type the code it
sends you, tap the link back to the site, and press the button again. Logging
in starts nothing and closes nothing. The installed home-screen app on a phone
may keep its own login, so expect to log in there once as well. That has not
been tried on your phone: after step 8, press SCAN once in the app. If the app
does not show the link, or the link does not work there, use the site in the
phone's browser for these two buttons. Everything else in the app is
unaffected.

1. Log in at dash.cloudflare.com and choose your account. In the left menu
   choose **Zero Trust**. The first time it asks for a team name (any short
   name, for example `vivek5`) and a plan: choose **Free**. It may ask for a
   card even though Free costs nothing.
2. **Access** → **Applications** → **Add an application** → **Self-hosted**.
3. Application name: `Vivek 5.0 close and scan`. Session duration: the
   longest on offer (for example 1 month), so the phone is asked rarely.
4. Under the application's addresses (called "Public hostname" or
   "Application domain"), add the first one: Subdomain `googy-boys-scanner`,
   Domain `pages.dev`, Path `api/close`.
5. Add a second address in the same application: Subdomain
   `googy-boys-scanner`, Domain `pages.dev`, Path `api/scan`. The
   application must list exactly these two addresses and nothing else. Do
   not leave a path blank and do not use `*`: a blank path covers the whole
   site.
6. **Only if `pages.dev` is not offered as a Domain** (otherwise go to step
   7): leave that form without saving. Go to **Workers & Pages** → the
   `googy-boys-scanner` project → **Settings** → **Enable access policy**.
   That makes an application for `*.googy-boys-scanner.pages.dev`, the extra
   addresses Cloudflare gives each update of the site; the main address is
   not touched yet. Open that application under Zero Trust → Access →
   Applications → **Edit** and do this in order: type the Path `api/close`
   FIRST, then delete the `*.` in front of the subdomain, then add the second
   address with the Path `api/scan`, and only then save. **Never save it with
   the `*.` gone and the Path empty:** that puts the login on the whole site
   and stops the scans.
7. Add a policy: name `Owner only`, Action **Allow**, Include → **Emails** →
   your own email address, spelt exactly (a code is only sent to an address
   on this list). If the application came with a policy of its own, change
   that one to say this. Leave the login method as the one-time PIN (a code
   by email). Save the application.
8. **Check, in a private (incognito) window, which has no login:**
   - `https://googy-boys-scanner.pages.dev/api/scan` shows a Cloudflare login
     page. So does `https://googy-boys-scanner.pages.dev/api/close`. (A small
     dark page that says "This is the address behind" the button means the
     login is NOT on that address.)
   - `https://googy-boys-scanner.pages.dev/api/health` still shows the text
     starting `{"ok":true`, with no login.
   - `https://googy-boys-scanner.pages.dev/api/heartbeat?market=crypto` shows
     a line of text starting `{"ok":`, with no login. This is the address the
     scan clock calls, so it is the one that matters most. (Opening it does
     no harm: at most it starts a crypto scan that was overdue.)
   - `https://googy-boys-scanner.pages.dev/` (the site itself) opens with no
     login.
   If any of the last three asks you to log in, the application covers too
   much: delete it straight away (the undo below) and start again from step 2.
   Left like that, the scans and the digest stop within the hour, and the
   first warning email can be many hours behind.
9. **Look again later** (step 8 is the real proof; this is the second look):
   two hours on, the dashboard's "Last scanned" for crypto is under about an
   hour old, and the next weekday's Discord digest arrives as usual.
10. **Using the buttons afterwards:** press SCAN, or in an emergency the
    journal's "Emergency close", as always. The first time, and again
    whenever the login runs out, it says it needs you to log in. Tap **Log
    in**, give your email address, type the code it sends you, and you land on
    a small page that says what the address is, with a link back to the site.
    Go back and press the button again: nothing is sent by itself. (Opening
    `https://googy-boys-scanner.pages.dev/api/scan` by hand does the same.)
11. Tell Claude it is on, so the README and CLAUDE.md stop listing it as
    pending.

To undo: Zero Trust → Access → Applications → the application → Delete. The
site is then exactly as it was before.

**What this login does not cover.** Cloudflare also gives every update of the
site an address of its own (`https://<8 characters>.googy-boys-scanner.pages.dev`),
and GitHub shows it beside each commit, which anyone can read. Cloudflare
keeps those addresses open for good, each running the site as it was that day,
and as far as is known the two buttons' addresses answer there too, without
this login (not tried from a cloud session, which cannot reach them). Since
25 Dec 2026 such a copy can still start a scan but not close a trade: the ones
from before that day leave out the word the close job on GitHub asks for, and the
ones made since refuse to close from any address but the main one. So this is a
gap to know about, not an emergency.

One more switch closes it, and it leaves the main address alone: **Workers &
Pages** → the `googy-boys-scanner` project → **Settings** → **Enable access
policy**. That makes an application for `*.googy-boys-scanner.pages.dev`;
leave its address and its path exactly as they are, and check that its policy
allows only your own email. (If step 6 already used that button for the main
address, press it again and leave the new one alone.) Nothing automated uses
those addresses. Then repeat the checks in step 8: they must read the same as
before. A fix in the site's own code would not do instead, because the old
addresses keep their old code.

### Step 3 — An uptime monitor on the health address

What it gives you: an email (and a phone alert if you install the monitor's
app) when the whole pipeline has stopped, even if GitHub and cron-job.org are
both down. Nothing else covers that case.

**You may already have one.** The code records an UptimeRobot monitor on
`/api/health` in August 2026, and an older one on `/api/heartbeat` (the scans'
first clock, before cron-job.org took over). Nothing records whether either
still exists or where its alerts go, so start by looking.

1. Go to uptimerobot.com and log in (make a free account with your email
   only if you never had one).
2. If a monitor on `…/api/health` is already listed: open it, check it shows
   "Up" and that its alert contact is an email you read, then go to step 4.
   A monitor on `…/api/heartbeat` can stay: all it can do is start a scan
   that is overdue.
3. If there is none: **New monitor**. Type: **HTTP(s)**. Name:
   `Vivek 5.0 health`. URL:
   `https://googy-boys-scanner.pages.dev/api/health`. Interval: 5 minutes.
   Tick your email under the alert contacts. Create it.
4. If the page offers "alert only after it has been down for N checks" (or N
   minutes), choose 2 to 3 checks (10 to 15 minutes): a new deploy can blip
   one check. If the free plan does not offer it, leave it; a blip is then
   one "down" and one "up" email a few minutes apart.
5. Make a second monitor the same way. Name: `Vivek 5.0 health (strict)`.
   URL: `https://googy-boys-scanner.pages.dev/api/health?strict=1`. The plain
   address only goes "down" when the whole book is 4 hours old, which crypto's
   hourly scan usually prevents. The strict one also goes "down" when one
   stock market has not been scanned for 3 hours of its own trading session,
   or when that market's price file cannot be read. Copy the address, do not
   type it, then open it in a browser once: the text must contain
   `"strict":true`. If it does not, either the address has a typo or the
   strict mode (built on 2026-12-22) is not live yet; until it is, that
   address answers exactly like the plain one, so the monitor does no harm.
6. **Check:** both monitors show "Up" within 5 minutes. Use the monitor's own
   "send test notification" button to see what an alert looks like. Do not
   test by stopping scans.
7. Tell Claude the service, the interval and where the alerts go, so the
   paragraph under "Who triggers what" records it.

When one fires: HEALTHCHECK.md, "When an email arrives".

### Step 4 — The off-site copy of the book (Cloudflare R2)

What it gives you: every copy of the book is on one GitHub account today. This
keeps an encrypted copy of each night's snapshot in a storage bucket on your
Cloudflare account, which survives the GitHub account being lost or damaged.
The copies are about 1.3 MB a night today and grow with the ledgers, by
about a quarter of a megabyte a month on December's figures: about 1 GB in
the first year. R2's free allowance is, as recalled, 10 GB.

1. dash.cloudflare.com → your account → **R2 Object Storage** in the left
   menu. The first time, it asks you to add a payment method to switch R2
   on. Usage inside the free allowance is not charged.
2. **Create bucket**. Name: `vivek5-book-backup` (lower-case letters, digits
   and dashes only). Location: Automatic. Create. Leave public access off
   (it is off by default).
3. Back on the R2 page: **Manage R2 API tokens** (it may sit under an "API"
   button) → **Create API token**. Name: `vivek5-backup-upload`. Permission:
   **Object Read & Write**. Apply to **specific buckets only** → pick
   `vivek5-book-backup`. Leave the expiry as "forever" (if you pick a date,
   put it in your calendar: the copies stop on that day). Create.
4. The next page shows, **once**, an Access Key ID, a Secret Access Key and
   an address like `https://<32 letters and digits>.r2.cloudflarestorage.com`
   (it also shows a "Token value", which is not needed). Keep the page open
   for step 6.
5. Make a passphrase in your password manager: at least 24 characters, plain
   letters, digits and dashes. **Save it in the password manager and write it
   down somewhere else as well.** Without it nobody can open the copies, you
   and Claude included. It is stored nowhere in the bucket.
6. GitHub → the repository → **Settings** → **Secrets and variables** →
   **Actions** → **New repository secret**, five times:

   | Name | Secret |
   |---|---|
   | `OFFSITE_BACKUP_PASSPHRASE` | the passphrase from step 5 |
   | `R2_ACCOUNT_ID` | the 32 letters and digits from the address in step 4 (pasting the whole address also works) |
   | `R2_ACCESS_KEY_ID` | the Access Key ID |
   | `R2_SECRET_ACCESS_KEY` | the Secret Access Key |
   | `R2_BUCKET` | `vivek5-book-backup` |

7. **Check:** GitHub → **Actions** → **Backup bot book** → **Run workflow** →
   **Run workflow**. After about a minute open the run and scroll to
   "Annotations". It must show a notice starting **"Off-site copy uploaded
   and read back: book-backups/…"**. A yellow **"Off-site copy NOT made: …"**
   says what is wrong, usually a secret pasted with a typo: make that secret
   again and repeat this step. (The upload itself could not be tried before
   you set the secrets: this run is its first real test. Each manual run
   takes one extra snapshot, and the oldest of the 30 kept is dropped for
   it, so a few repeats are fine and a dozen are not.)
8. **Check on Cloudflare:** R2 → `vivek5-book-backup` → the folder
   `book-backups/` holds a file named like `2026-12-23T22-25-10.tar.gz.enc`
   and a `README-RESTORE.txt`.
9. **Prove the passphrase opens it, once, on your computer.** Only you can do
   this: a cloud session has neither the passphrase nor the bucket. Never
   paste the passphrase into a chat.
   - Cloudflare: R2 → `vivek5-book-backup` → `book-backups/` → the newest
     file ending `.tar.gz.enc` → **Download**.
   - Copy the line that starts `openssl enc -d` from "Restore from the
     off-site copy" (further down this file) into Notepad, and change `<stamp>`
     in BOTH places to your file's date and time, like `2026-12-23T22-25-10`.
   - Windows Start menu → **Git Bash** (it comes with Git for Windows). Type
     `cd ~/Downloads` and press Enter. Paste the line from Notepad (in this
     window: right-click → Paste, not Ctrl+V) and press Enter.
   - It asks for a password: paste the passphrase from your password manager
     the same way and press Enter. Nothing shows while you do; that is normal.
   - No message means it opened. "bad decrypt" means the passphrase in your
     password manager is not the one GitHub has: set the
     `OFFSITE_BACKUP_PASSPHRASE` secret again from your password manager and
     go back to step 7. If it never asks for a password, press Ctrl+C and
     run the line again with `winpty ` in front of it.
   A copy that has never been opened is a hope, not a backup.
10. From then on every night's snapshot is copied by itself. A failed copy is
    a yellow warning on that night's "Backup bot book" run, not an email, so
    the weekly review looks for it.

### Step 5: the line that tells the SEC who is asking (for the data check)

Done 24 Dec 2026. The steps stay here in case the line ever has to be made again.

This one is not a safety piece. It lets one research run download the SEC's
free files: the data check for number 23 (a), `sec_data_check.yml`. The SEC
asks every program to say who is asking, and turns away one that does not.
The run reads no price and changes nothing.

1. Decide the line. It is a short name for the project, a space, and an email
   address you are happy for the SEC to see. Nothing else. The SEC's server
   sees it with each download and nobody else does. Any address that reaches
   you will do; it need not be your main one.
2. GitHub → the repository → **Settings** → **Secrets and variables** →
   **Actions** → **New repository secret**. Name: `SEC_USER_AGENT`. Secret:
   the line from step 1. **Add secret**.
3. **Never paste the line into a chat, and never put it in a file.** It lives
   in that secret and nowhere else. The run sends it to www.sec.gov only and
   never prints it, not in the log, the report or an error.
4. **Check:** GitHub → **Actions** → **SEC data check** → **Run workflow** →
   **Run workflow**. It is free and takes about ten minutes (a guess until
   the first run). Open the run. The report is on its Summary page, and the
   step "Download, count, report" ends in one of four lines:
   - `SEC DATA CHECK: OK` or `SEC DATA CHECK: PARTIAL (...)`: the SEC took
     the line. Tell Claude the run is done; a cloud session can read the
     run's log, never your secret.
   - `SEC DATA CHECK: COULD NOT CHECK (no SEC_USER_AGENT set)`: the secret is
     missing or blank. Repeat step 2.
   - `SEC DATA CHECK: COULD NOT CHECK (the SEC_USER_AGENT secret ...)`: the
     line is too short, or holds a line break or a character a web request
     cannot carry (a phone keyboard's curly quote, an accented letter). Make
     the secret again, typed plainly on one line.
   - `SEC DATA CHECK: COULD NOT FETCH (...)` with the words "undeclared
     automated tool": the SEC did not accept the line as written. Make the
     secret again as name, space, address.
   - `SEC DATA CHECK: COULD NOT FETCH (...)` with anything else: the SEC gave
     no file at all. It was not answering GitHub that day. Run it again later.
   A file that came but could not be counted (a renamed column, say) is a
   `PARTIAL`, never a `COULD NOT FETCH`: running it again will not change it.
   The run is green on all four. Only a red run is a fault in the script.

---

## What to do when things break (runbooks)

### Runbook 1 — Watchdog CRITICAL: "bot book updated_at is Nh old"
No run has SAVED the track record recently.
1. Actions: are `crypto_bot` / `scan` runs green but committing nothing (the
   run log's assert_staged line says why), or absent (scheduler outage)?
2. Is cron-job.org firing? `ops.yml cronjob-history` for 8587599 (crypto).
3. Dispatch "Crypto bot" manually. If it commits, the scheduler was skipping;
   it self-heals. If it stages nothing, read that run's log.
4. Never edit the book by hand to "fix" freshness.

### Runbook 2 — Book corrupt or missing
The runner ABORTS on an unreadable book (BookCorruptError) and touches nothing.
The alert and the log name the file.
1. `python -m scanner.broker.vivek_run --verify` — read-only; lists exactly
   what is wrong: an unparseable file, cross-market strays, duplicate opens, a
   stale combined view; an open row's money (entry / risk / units / notional
   not a finite number > 0, a long's stop below its original `entry - risk`,
   `booked_pct` not equal to its exits, a non-finite `realized_r`, a `risk_usd`
   that is not a finite number > 0); an open row's `entry_date` that does not read
   as a date, or is after the day the book was saved (its 28-day time stop would
   never fire, or fire late); and, against git HEAD (NEXT100 #7: the book only grows), a closed row `REWRITTEN` or
   `GONE`, an open row that `VANISHED` (neither open nor closed now), or the
   closed count falling. No git / no HEAD = one NOTICE and that leg is skipped.
2. Stale/missing COMBINED view only → `--rebuild-combined` (the canonical
   per-market files are the record; the combined file is derived).
3. A damaged CANONICAL file. First run `--verify` on a fresh copy of main.
   - It says OK: the failing run made the bad row itself and saved nothing. Main
     still holds the good book, so restore nothing and have the code fixed.
   - It fails there too: the damage arrived in a commit, and no run has saved the
     book since. The last good copy is that file in the commit before it:
     `git log -3 -- journal/vivek_bot_book.<market>.json`, then
     `git checkout <commit> -- journal/vivek_bot_book.<market>.json`, then
     `--rebuild-combined`. A plain `--verify` must say OK, and nothing is lost.
   - Only if git has no good copy: restore a nightly backup ("Backup and restore"
     below), then
   `--verify --no-head` (the restored files on their own: every check except
   the HEAD comparison) must say OK. A plain `--verify` then lists every row
   opened or closed after the snapshot as `GONE` / `VANISHED` (and the closed
   count falling): that is the track record the restore DROPS, not a fault.
   Read the list, accept it on purpose by committing the restore, and
   `--verify` is clean again against the new HEAD. Then let the next run
   proceed.
4. Never hand-edit position rows; never edit a closed row.

### Runbook 3 — Daily/weekly loss guard or the kill switch fired
How you hear of it: the status lamp goes amber and, since the 22 Dec alarm
change, one red "Kill-switch check" run (GitHub's email) per episode.
1. The finding names the market and the limit (`VIVEK_BOT_MAX_DAILY_LOSS_PCT`
   3% / `VIVEK_BOT_MAX_WEEKLY_LOSS_PCT` 6% of $150,000 = $4,500 / $9,000 per
   market; the week is the last 7 calendar days including today). The runner
   halts NEW entries for that market; open positions keep being managed.
2. Read the `guard` block in `journal/vivek_bot_book.<market>.json`. A guard
   that says `unmeasured` could not price part of the book (an unpriced
   position is valued at its stop) or could not read the week — fix the data,
   not the guard.
3. Do nothing to the book. The guard resets with the window. If one position
   gapped, check it for news/corporate action (mark-sanity covers splits).
4. No rule changes mid-cycle — the decision pack's checkpoints decide.

### Runbook 4 — Close one bot-book position by hand (emergencies only)
Since 2026-10-14 the owner does not close positions by hand, so that each
cycle is a clean test of the rules. For a genuine emergency: Actions → "Close
position (manual)"
→ `journal_type=bot`, symbol, direction, market, exit price (the live quote),
exit date blank for today; leave `attempt` at 1; choose CLOSE in the last box
(`confirm`): left on NO, the run ends grey ("skipped") and nothing is closed.
The journal page's buttons do the same through `/api/close`
(inside the collapsed "Emergency close" folds, with your password in the box
beside them; each trade closes at its last price in the book, however long the
page has been open; if one price on the page is more than 50% off, nothing is
closed: reload and press again; 60 closes per UTC day). `swing`/`scalp` edit the RETIRED legacy journals — never use them.

A close queues behind any running scan (the `scan` concurrency group; up to ~15
min). If a later arrival evicts it, it re-dispatches itself (up to 3 attempts;
a fresh run appears with `attempt=2`). Attempt 3 failing is loud — close it by
hand at a quieter time. A close that FAILED (red, not cancelled) is a real
error, usually no matching open position; it is never retried.

**The password** (since 25 Dec 2026) is asked for at every close from the site,
by "Close all" and by the small Close buttons under the quiet trades. It is typed
each time; the page never keeps it. It stands in one place, the secret
`CLOSE_PASSWORD` on Cloudflare.
- **To change it, or if it is forgotten:** tell Claude the new word (`ops.yml
  cf-set-var`, type `secret_text`), or do it yourself: Cloudflare → **Workers &
  Pages** → `googy-boys-scanner` → **Settings** → **Variables and secrets** →
  `CLOSE_PASSWORD`. The new word counts, and the old one stops, with the site's
  next update, which the next scan makes within the hour.
- **Do not try a new word on the buttons:** if it is right, the trades close. Ask
  Claude whether it is in place.
- Wrong tries are not counted, so the word keeps people out only as well as it is
  hard to guess. Step 2 of the Owner steps is the stronger lock.

### Runbook 5 — Frontend stale or site down
1. `https://googy-boys-scanner.pages.dev/api/health` — 200 = the published book
   is under 4h old (the pipeline is fine; a display problem); 503 = Runbook 1.
2. Check the last Actions run, then the Cloudflare Pages deploy
   (`ops.yml cf-deployments`; `site-probe` shows the asset versions live).
3. Hard-reload (Ctrl+Shift+R). The service worker is network-first for data
   and HTML.
4. Just deployed? For up to half a minute Cloudflare answers from the old site and
   the new one at once. A page that loaded in between puts itself right: it loads
   again by itself (three times at most), or shows the "new version" bar if you were
   already using it.

### Runbook 6 — Scan produced nothing / garbage
Yahoo outages happen. An empty scan does not touch open positions' management:
held names are refetched first, and a name with no fresh price is counted in
`unpriced_runs` (the watchdog warns from 3 runs and goes red at 10,
`unpriced_<market>`) instead of a silent stale mark. A market
whose download came back fully blocked publishes nothing and keeps yesterday's
file. Investigate after two consecutive empty scheduled runs: read the run
log's download errors before touching anything. A bot crash fails the run
after publishing — the log names the layer that failed.

Reading coverage in the scan log (22 Dec): the `priceable:` line is the real
figure ("N/M lines have data (P%); K of U left out (filed Not Applic or Class
Pend, no data)"); the older `coverage:` line counts every directory line, and
about 216 on the ASX have no price (208 of them codes no scan has priced since
18 Aug), so it reads about 90% on a perfect scan. Both count a reused cached
frame as data. Before 22 Dec about four ASX scans in five reused roughly 500
cached frames (the tail of the directory); since that day's sweep fix the
second pass reclaims them. Watch `from_cache` in `asx_vivek.json` and the
`recovery sweep:` log line: a count that climbs again means Yahoo is refusing
part of the list, and the closing scan's rows for those names usually show an
earlier price from the same day as the close (on the first scan of the day,
the last session's close).
A non-zero `fail_open` count in `bot_rules.json` is information, not an alarm:
the lasting record is on each row (`earnings.lookup`, a null `adv`, a blank
sector). Two exceptions are alarms under "Watchdog alerts". The sector cap:
`sector_merge_failed: true` (look for the "sector merge skipped" WARNING, which
names the error), or `sector_rows_blank` beside it, means the cap could not see
that run's names; `sector_cap_off_runs` and `sector_cap_off_since` count those
runs in a row (`sector_cap_<market>`). Earnings: three NASDAQ trades in a row
whose own row says `earnings.lookup: failed` (`earnings_blind_nasdaq`).

### Runbook 7 — Open-book resize (`resize_book.yml`)
The 2026-09-27 sizing change ($5,000 × 30 → $2,500 × 60) restated the open rows
through `resize_book.yml`, fired by a push that touches `.github/resize-kick`
(`target=2500`; the script refuses unless it equals config). It is a
restatement, not a trade: entry, stop, every R field and every CLOSED row stay
frozen. The resize commit carries the three per-market books, the combined
book, its public twin AND `public/data/bot_rules.json`.

- **Before a resize merge:** confirm no "Scheduled scan", "Crypto bot" or
  "Close position" run is queued or running — a run created before the merge
  runs the OLD workflow at its trigger SHA and can replay the pre-resize book.
  Time it outside both stock sessions and away from :15–:35 (crypto at :22).
- **No CI skip token** in the merge message (`[skip ci]` and friends) — it
  suppresses the push trigger. Confirm a "Resize open book" run exists for the
  merge SHA; if not, dispatch it from main with `apply` = true.
- **Never "Re-run" a scan/crypto/close run created before the merge** — it
  reuses the old SHA and YAML. Dispatch a fresh run instead.
- **1–2 hours after:** dispatch "Resize open book" with `apply` = false. It must
  read `CHECK: 0 open row(s) off the $2,500 target`, and main's
  `bot_rules.json` must show `position_notional` 2500, `max_open_total` 60,
  `max_per_sector` 6. Rows listed → run with `apply` = true (idempotent).
- **`--check` exit codes:** 0 at target; 3 rows to restate; 4 an off-target row
  it cannot restate (named; `--apply` refuses before writing); 2 refused; 1
  crash.
- **Red "NOT applied" run:** evicted, cancelled or timed out; it pushed
  nothing and does not re-dispatch itself — use the steps above.
- **Merged by an automation token** (a GITHUB_TOKEN push triggers nothing):
  dispatch `apply` = true from main by hand.

### Runbook 8 — The bot is unattended (nobody is watching)

The bot runs by itself. This is what looks after it when you are asleep or
away, what to look at from a phone, and how to stop it.

**Who is told what (as of 2026-12-22).** Once the phone alert is on (owner step
1), read "GitHub's email" for a "Kill-switch check" run as a push on your
phone; the email is then only the fallback.

| What happens | What tells you | How soon |
|---|---|---|
| A scan, the crypto run or the backup fails outright | GitHub's "Run failed" email | minutes |
| The watchdog finds something CRITICAL: the book not saved for 4h, a stock market not scanned for 3 hours of its session, or scanned with no price for the day for 3 hours of it, the sector cap unable to see its names for 2 runs in a row, a held position with no price for 10 runs, NASDAQ trades taken over 2 days with the earnings lookup failing, no backup for 26h, a missing or unreadable book, the holiday table running out | ONE red "Kill-switch check" run per episode, one more for each further position with no price (the red job's name starts "Watchdog CRITICAL") → GitHub's email | at the first check after the limit is passed. A check follows every scan run that finishes, working or not: 3 to 51 minutes apart in the first 7 hours measured, 22 at the median. If no scan run starts at all, only GitHub's own timer is left: 3 to 4 checks a day, the longest gap on record 26.4h |
| The kill switch fires (a market's session loss reaches $4,500) | since the 22 Dec alarm change: ONE red "Kill-switch check" run per episode → GitHub's email. (Before it: a red line on a green run and "NOBODY WAS TOLD" in the log) | at that same check |
| A loss guard halts new entries (−3% in a day or −6% in a week, per market) | since the 22 Dec alarm change: the same red run and email. Also the status lamp goes amber and the scan log says so | at the first check after the scan that halted |
| The whole pipeline stops (GitHub and cron-job.org both down, or the site frozen) | `/api/health` answers 503 after 4h | only through an uptime monitor. One is on record from August 2026 and has not been confirmed since: owner step 3 |
| The GitHub key that starts the scans is about to expire (17 Jun 2027 as read on 22 Dec; `/api/health` shows `token_days_left`) | since the 22 Dec alarm change: a red "Kill-switch check" run from 30 days ahead, repeated weekly → GitHub's email. The status lamp goes amber 14 days ahead | at the first check after the 30-day mark |
| One of the eight cron-job.org timers is switched off, gone, pointed somewhere else or silent | a red "Clock check" run → GitHub's email (never the phone alert) | at the next daily check, then once a day until it is fixed |
| The off-site copy fails | a yellow warning on that night's "Backup bot book" run | only when you look (weekly review) |
| The Discord digest cannot be delivered | GitHub's "Run failed" email for "Morning plays (Discord)" | minutes |

**What to check from a phone (one minute):**

1. Open the site. The status lamp is green and "Last scanned" is under about
   an hour for a market in its session (crypto: any hour, any day).
2. Open `googy-boys-scanner.pages.dev/api/health`: `"ok":true`, `age_h` under
   4, `"breached":[]`.
3. Mail: no "Run failed" from GitHub since you last looked.
4. JOURNAL page: the open count is what you expect. The "quiet trades" fold is
   never empty (14 to 33 names on every night from 23 November to 21 December)
   and is not a fault: it lists trades open for two weeks or more whose part
   still held is up or down by less than half an R, and nothing in it needs a tap.

All four good: nothing needs you.

**How to stop new paper trades:**

- **Do nothing, if a loss limit is the worry.** The guards halt NEW entries
  for a market by themselves at −3% of equity in a day or −6% in a week
  ($4,500 / $9,000), and keep managing what is open. Runbook 3.
- **There is no "halt entries only" switch yet.** The only manual stop is to
  stop the scans, and that stops everything: no new entries, and no stop,
  target or time stop is checked either. On a paper book that costs nothing
  but the record: prices keep moving, and the first scan after you resume
  marks every position again and books the stops, targets and time stops it
  finds then.
- **To stop the scans from a phone:** in the phone's browser (github.com; the
  GitHub app may not offer this) open the repository → **Actions** →
  **Scheduled scan** → **⋯** → **Disable workflow**, then the same for
  **Crypto bot (24/7 paper)**. Then log in at cron-job.org and switch off
  the six scan jobs (the two ASX close jobs, ASX hourly, crypto hourly,
  NASDAQ open, NASDAQ hourly), or they keep asking the site to start a
  workflow that is off. Leave the two digest jobs. If owner step 3 found an
  old UptimeRobot monitor on `/api/heartbeat`, pause it too: it asks the
  same way.
- **What you will then see, and it is expected:** `/api/health` goes 503
  after 4 hours, the status lamp goes red ("DOWN"), an uptime monitor (if you
  have one) reports it down, a "Watchdog CRITICAL" email arrives about the
  book not being saved, and "Run failed: Clock check" comes once a day while
  the six jobs are off.
- **To resume:** switch the six cron-job.org jobs back on and choose **Enable
  workflow** on both workflows. The next ping catches up within the hour.
- A real emergency on one position: Runbook 4.

**What the kill switch does and does not do here:** it checks each market
after every finished scan and never edits the paper book. A NASDAQ fire closes
whatever your Alpaca PAPER account holds (its keys are set); nothing else moves.
For the book a fire is an alarm (one red run, since the 22 Dec alarm change).
The loss guard is what halts new entries.

**A red run for a fired kill switch or a loss-guard halt needs no action.**
It is the bot telling you it stopped opening positions in that market.
Runbook 3 says what to read; the book is never edited to clear it.

---

## Key file locations

| File | Purpose |
|------|---------|
| `journal/vivek_bot_book.<market>.json` | CANONICAL per-market track record |
| `journal/vivek_bot_book.json` + `public/data/vivek_bot_book.json` | derived combined view (regenerable) |
| `public/data/bot_rules.json` | the bot's rules + live state (open/closed totals), published each scan and by the resize commit |
| `public/data/<m>_vivek.json` (+ `_detail`, `_prices`) | latest VIVEK scan per market |
| `public/data/phasemap/<m>/latest.json` (+ `narrations.json`, `confluence.json`) | latest PhaseMap per market |
| `public/data/<m>_spec.json` | latest Specs scan |
| `public/data/ignition/<m>.json` (+ `_charts`, `_backtest`) · `public/data/momentum/<m>.json` · `public/data/best_buys/<m>.json` (+ `_charts`, and the weekly list's `<m>_weekly.json` + `_weekly_charts`; ASX and NASDAQ) | the report-only lenses |
| `public/data/vivek_backtest.json` / `vivek_backtest_longonly.json` | weekly / monthly backtest evidence |
| `public/data/edge_summary.json` · `data/alert_forward_returns.json` · `data/edge_rosters/` | the edge ledgers and their summary |
| `data/sector_map.json` | sector cache — a SIGNAL path (it feeds the per-sector cap) |
| `data/sector_labels.json` | the one word beside each ticker (GOLD, COPPER, FINANCIALS), checked by hand and edited by hand: change the line, run `python -m scanner.sector_labels --format`, commit it with the public copy. Display only; the bot never reads it |
| `data/sector_labels_new.json` + `public/data/sector_labels.json` | new listings named by rule, and what the pages read: both written by `scan.yml`. `python -m scanner.sector_labels --check` lists the names to look at |
| `data/research/` | parity / OOS / C3 replays, fill sensitivity, confluence study, light-run study (research; not on the site) |
| `backups/<timestamp>/` | nightly snapshots (below) |
| `journal/journal.json`, `journal/scalp_journal.json` | FROZEN legacy history — never written |

---

## Backup and restore

**What runs:** `backup_book.yml`, once a night from 21:35 UTC. Every
completed scan (`scan.yml`, dispatched hourly by the cron-job.org heartbeat,
and `crypto_bot.yml`) wakes it, as do GitHub's 21:35 and 23:35 UTC crons; one
gate lets the first wake-up after 21:35 take the snapshot and makes every later
one skip (a manual dispatch or a re-run always snapshots). A snapshot stamped
before 21:35 (a catch-up for a missed night, a manual run) counts for the
night before, so that night's post-close snapshot is still taken. A run that
fails BEFORE its push leaves the slot open, so the next wake-up retries: a
passing fault heals within the hour, a lasting one is a red run on each
wake-up until fixed (see the watchdog list above). It
snapshots the canonical books, the legacy journals, the confluence state and
alert history, the sector map and the funnel history into `backups/<timestamp>/`
(keep 30); the big ledgers (`alert_forward_returns`, `edge_rosters`,
`funnel_history`) ride only the newest 7 snapshots. `scanner/config.py` is
copied for REFERENCE (the rules in force that night) and is never restored. It
commits only that directory and uploads the whole set as a 90-day artifact (the
off-tree copy). Once its secrets are set it then sends that night's snapshot,
encrypted, to a bucket outside GitHub ("Off-site copy" below). The watchdog
raises CRITICAL if the newest snapshot is over 26h old.

**How big a snapshot is, and why the listing steps (measured 2026-12-22).** A
snapshot is about 18 MB the night it is taken: 15.1 MB of ledgers (the five
monthly roster shards 11.0 MB, `alert_forward_returns.json` 3.9 MB,
`funnel_history.json` 0.2 MB) and 2.7 MB of everything else. After 7 nights
the ledger copies are thinned out of it, leaving about 2.5 MB. So the jump
from about 2.5 MB to about 17 MB in `backup_journal.py list` is the line
between the 23 thinned snapshots and the newest 7; nothing new started being
backed up in December. `backups/` is 179 MB in every checkout (7 × about 17.5
+ 23 × about 2.5), and it grows with the ledgers: 5.4 MB on 15 Oct, 8.5 MB on
1 Nov, 12.3 MB on 1 Dec, 15.1 MB on 22 Dec, so about +4 MB a month, which is
about +28 MB a month in `backups/`. Git stores a backup copy once (it is the
same blob as the live file's version), so the cost is the size of a checkout,
not of history.

Nothing was trimmed on 22 Dec, because every file in a snapshot is used: the
books, the sector map, the alert state and the ledgers are restored; each
snapshot's combined book is also the baseline `scripts/evidence_brief.py`
reads; the public twins keep the site agreeing with the engine after a
restore; `config.py` is the record of that night's rules. The one saving on
offer is the roster shards of months that have stopped changing (August,
September and October: 6.4 MB, byte-identical in all 7 copies, so about 39 MB
of the checkout is repeats). Keeping them once would need a restore to follow
a pointer from one snapshot into another, so it is not done; it is worth
revisiting when the ledgers pass about 30 MB.

**Restore (repo copy):**
```bash
python scripts/backup_journal.py list
python scripts/backup_journal.py restore <backup-dir>   # verifies, asks for "yes", data files only
python -m scanner.broker.vivek_run --rebuild-combined
python -m scanner.broker.vivek_run --verify --no-head   # the restored book on its own: must say OK
python -m scanner.broker.vivek_run --verify             # vs git HEAD: lists what the restore drops
```

The last command FAILS by design whenever a row was opened or closed after
the snapshot: `--verify` proves the book append-only against git HEAD
(NEXT100 #7), so each such row prints as `closed <id> is GONE` or `open <id>
VANISHED`, with `closed count fell`. That is the restore throwing away
track-record rows. Accept it on purpose, never by habit: check that every line
is a GONE / VANISHED / count line for a row the snapshot predates (a VANISHED
open row's id ends in its entry date, after the snapshot; a GONE closed row's
`exit_date` in `git show HEAD:journal/vivek_bot_book.<market>.json` is after
it, and the restored file may hold it as open again), then commit the restore,
and `--verify` is clean against the new HEAD. (Restoring
`2026-11-01T00-23-36` over the 3 Nov tip: closed JBH and BGD GONE, open BXB
and MM8 VANISHED, asx closed count 69 → 67; `--no-head` OK.) Any other line
is a fault in the snapshot itself. `--no-head` (a loud NOTICE,
and the OK line says what it did not check) is for a human checking a restore;
no workflow passes it (`tests/test_book_integrity.py`).

**Restore (artifact copy, if the tree itself is damaged):** download a
`book-backups-<run_id>` artifact → unzip into `backups/` → the same commands.
Only a run that TOOK a snapshot has one, about one "Backup bot book" run in 45
since 2026-12-08 (its gate logs "Running."; the skip-runs upload nothing), so
list them (newest first; the number in the name is the run id) rather than
clicking through runs:
```bash
gh api "repos/FakeCurrency/googy-boys-scanner/actions/artifacts?per_page=100" --jq '.artifacts[] | select(.name | startswith("book-backups-")) | [.name, .created_at] | @tsv'
```
then Actions → "Backup bot book" → that run → its artifact (or `gh run
download <run_id> -n book-backups-<run_id>` from a machine with the GitHub CLI).

### Off-site copy (outside GitHub)

**What runs (built 2026-12-22; it does nothing until owner step 4).** On the
run that took the night's snapshot, after its push and before the final
verify, `backup_book.yml` runs `python3 scripts/backup_journal.py offsite`. It
tars `backups/<stamp>/`, encrypts the tar with openssl (AES-256-CBC, the key
made from the passphrase by PBKDF2: SHA-256, 600,000 rounds), decrypts it
again in the job to prove it opens, uploads it to the R2 bucket as
`book-backups/<stamp>.tar.gz.enc` with the runner's aws CLI, and reads the
object's size back. `book-backups/README-RESTORE.txt` beside the copies
repeats the decrypt command, so the recipe survives the loss of this file.

- **Secrets:** `OFFSITE_BACKUP_PASSPHRASE`, `R2_ACCOUNT_ID`,
  `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET`. With none set the
  step logs one notice and does nothing. With only some set it logs a warning
  naming the missing ones.
- **It never fails the backup.** Any problem is a yellow warning on the run
  page starting "Off-site copy NOT made:", never a red run and never an
  email; the snapshot is committed by then. Success is a notice starting
  "Off-site copy uploaded and read back:".
- **The passphrase and the two keys never appear on a command line** (openssl
  and aws read them from the environment). The passphrase is used with spaces,
  line breaks and invisible characters trimmed from its ends, so a stray
  newline in the secret cannot lock the copies.
- **Nothing prunes the bucket.** A copy is about 1.3 MB today and grew by
  about 8 KB a night over the week to 21 Dec (the ledgers ride every copy),
  so about 1 GB in the first year. To cap it, add an object lifecycle rule
  on the bucket in the R2 dashboard (delete objects older than N days).
- **Lose the passphrase and the copies are unreadable.** The repository is
  public, so the snapshot itself is no secret; the encryption means the
  bucket never has to be trusted, at the price of one more thing to keep.
  Keep the passphrase in two places outside GitHub.
- **The keys are only ever handed to main's own code.** The job checks out
  `main`, runs `scripts/backup_journal.py` from it and reads nothing from the
  run that woke it (pinned), and its log never prints a key, the bucket name
  or the account id.
- **What has and has not been proven.** The encrypt, decrypt and unpack round
  trip runs in the tests on every code push, with the real openssl and the
  exact command below (`tests/test_backup_offsite.py`). On 2026-12-22 the
  whole step was also run on the real snapshot `2026-12-21T22-11-37` with a
  folder standing in for the bucket: 2.4 seconds, a 1,329,088-byte copy, and
  the command below gave back all 21 files byte for byte (a wrong passphrase:
  "bad decrypt"). The upload has NOT been run against a real bucket: a cloud
  session has no aws CLI and no bucket. Owner step 4.7 is its first real
  test.

**Restore from the off-site copy** (Git Bash on Windows has both `openssl` and
`tar`; if `openssl` sits there without asking for the passphrase, press Ctrl+C
and put `winpty ` in front of it):
```bash
# 1. Get the newest copy: Cloudflare dashboard -> R2 -> the bucket ->
#    book-backups/ -> the newest <stamp>.tar.gz.enc -> Download.
# 2. Decrypt it. It asks for the passphrase; a wrong one ends in "bad decrypt".
openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -md sha256 -in <stamp>.tar.gz.enc -out <stamp>.tar.gz
# 3. Unpack it into backups/ of a clone of the repository, then restore as usual.
tar -xzf <stamp>.tar.gz -C backups
python scripts/backup_journal.py restore <stamp>
python -m scanner.broker.vivek_run --rebuild-combined
python -m scanner.broker.vivek_run --verify --no-head
```
With no repository left at all, the unpacked folder is still the record:
`<stamp>/journal/vivek_bot_book.<market>.json` are the three canonical books.
To fetch a copy without the dashboard: `aws s3 cp
s3://<bucket>/book-backups/<stamp>.tar.gz.enc . --endpoint-url
https://<account id>.r2.cloudflarestorage.com`, with the two keys exported as
`AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`.

**Off-site drill (once when it is switched on, then with each restore
drill):** download the newest copy, decrypt it with the passphrase from the
password manager (not from memory of this session), unpack it and run
`python scripts/backup_journal.py verify backups/<stamp>`. It must print "all
present, non-empty, and parseable". Log it beside the drills below.

**Drill (every ~3 months):** in a scratch clone that reaches back past the
snapshot (a full `git clone`, or `git clone --shallow-since=<two days before
the stamp>`, which skips most of the ~2.4 GB; never `--depth 1`), copy the
snapshot out of `backups/` (it is committed AFTER the
commit it was taken from), then check the clone out at that commit, so HEAD's
book is the snapshot's and the append-only leg holds; the stamp is UTC
(`2026-11-03T03-01-36` → `2026-11-03T03:01:36Z`). A GONE / VANISHED line there
means a book commit landed in the seconds between the backup job's checkout
and its stamp: take the commit before it.
```bash
cp -r backups/<stamp> ../snap
git checkout -q $(git rev-list -1 --before=<YYYY-MM-DDTHH:MM:SSZ> main)
python scripts/backup_journal.py restore ../snap
python -m scanner.broker.vivek_run --rebuild-combined
python -m scanner.broker.vivek_run --verify
```
Confirm "book verify OK" with plausible counts, discard the clone. On the
current tip instead, the same restore lists every row opened or closed since
the snapshot as GONE / VANISHED: that is the gate working, not the backup
failing (`--verify --no-head` checks the snapshot alone). A backup never
restored is a hope, not a backup.

**Drill log:**

- 2026-07-21: drill on `2026-07-20T22-32-20` — OK, 24 open / 4 closed.
- 2026-12-22: drill on `2026-12-21T22-11-37` (the newest) — **OK, 60 open /
  238 closed**, at the snapshot's commit `756800a2`. **The five commands took
  1.4 seconds** (copy 0.0, checkout 0.7, restore of 19 files 0.2, rebuild
  0.2, verify 0.3). Repeated the same day while the machine was busy, from a
  `--shallow-since=2026-12-19` clone (155 commits, 30 seconds to make): 3.8
  seconds, the same counts. With the reading and the typed "yes", allow five
  minutes. Not measured: cloning from GitHub. A cloud session may not clone
  from there, so both clones were local ones from the session's own
  checkout (the first 60 commits deep).
  - The incident path ("Restore (repo copy)", the same snapshot over that
    day's tip `2058c09d`) took 1.0 second: `--verify --no-head` OK, 60 / 238;
    `--verify` listed exactly the rows of 22 Dec's ASX session, as the text
    above says it will: closed SHL, AMC and AUE GONE, open ACF, 360 and FBU
    VANISHED, closed count 101 → 98.
  - The rebuild changes only the combined view's `updated_at` and
    `updated_day`; every other restored file was byte-identical to the
    commit's.
  - The artifact copy was listed with the command above (94 artifacts back
    to 23 Sep, none expired; the newest is 17.3 MB zipped and holds all 30
    snapshots) but NOT drilled: a cloud session cannot reach the host GitHub
    serves artifact downloads from.
  - Next drill due by late March 2027.

---

## Alert routing

All scanner alerts go through `alert_router.smart_send()` / `alert_dispatch`,
routed by `ALERT_SEVERITY`, `ALERT_CHANNELS` and `ALERT_RATE_LIMITS` in
`scanner/config.py`:

| Severity | Channels (config) | Live today | Typical events |
|---|---|---|---|
| CRITICAL | telegram + email + ntfy (the phone) | none (Telegram muted, SMTP unset, the phone off until owner step 1) | `kill_switch`, `scan_error`, `vivek_guard` (a loss-guard breach), watchdog CRITICAL (also the red alarm run) |
| WARNING | telegram | none | `anomaly` (mark-sanity), watchdog staleness warnings |
| NOTICE | — | none | `trade_review`, `stale_position`, `scan_dry` |
| INFO | — | log only | `order_placed` |

Until a channel is switched on every routable event logs "NOBODY WAS TOLD"; the
alarms that reach you are GitHub's red-run emails (including the watchdog alarm
run) and the run-page annotations. The phone hears CRITICAL only, from two
places: the watchdog step of `kill_switch.yml` (every CRITICAL finding, its
reminders and its all-clear) and the scan itself (a loss-guard halt), so a halt
can buzz twice. Rate-limit state does not survive between runs
(per-run limiter); the watchdog's first/6h/recovery contract prevents storms.
The morning-plays digest is a separate daily post on its own webhook, not an
alert.

---

## Weekly review (~10 minutes)

1. JOURNAL page: open/closed counts, the table "How each set of rules did", and
   any open row whose price is underlined as an old one ("no trade since 16 Dec",
   "price from 21 Dec"; under the two totals the one is named, or several are
   counted: "3 with an old price").
   `unpriced_runs` and `suspect_price_runs` are on no page: the watchdog's notes
   in step 3 name a row with no price for 3 runs, and the run log has both.
2. `/api/health` returns 200; the uptime monitor, once owner step 3 has
   confirmed it, shows no incidents.
3. Actions: any red runs this week? Any watchdog annotations or "Watchdog
   CRITICAL" runs? Once the phone alert is on (owner step 1), run "Alert-path
   self-test" about once a month: the phone must buzz.
4. `backups/` has last night's snapshot; the artifact uploaded. Once the
   off-site copy is on (owner step 4): the newest "Backup bot book" run that
   took a snapshot shows the notice "Off-site copy uploaded and read back",
   not a yellow "NOT made".
5. `python scripts/decision_pack.py` — has a pre-registered checkpoint reached
   its read? Read it once, on its day. No rule changes otherwise.

---

## Retired (history)

- **The Bybit live executor, circuit breakers and pre-trade checks** were
  deleted with the AI BOT page on 2026-09-17. Live execution would have to
  rebuild them; only `kill_switch.py`'s flatten path (`bybit_client.py` /
  `alpaca_client.py`) survives. The paper book's protections are the loss
  guards, the 60-open / $150,000 / one-per-symbol / 6-per-sector caps, the
  7-day re-entry cooldown, the 28-day time stop, mark-sanity and the book
  integrity gates.
- `stop_watcher.yml` and `/api/tick` went with the manual journal (2026-09-21);
  the bot book's stops are checked by the scans, and only by them (the kill
  switch adds up a session's loss; it never looks at a stop).

---

## Architecture in one paragraph

cron-job.org pings and GitHub Actions crons run the Python lenses and write JSON
into `public/data/`, committed to `main`; Cloudflare Pages serves `public/` as a
static site plus a few Pages Functions (`/api/*`: scan/close dispatch, the
heartbeat healer, the digest trigger, price proxies and the GitHub-independent
`/api/health`). The paper-book runner (`vivek_run.py`) fills A/A+ three-cell long
plans at observed prices into per-market canonical book files — the system's
only track record — under windowed daily/weekly loss guards, slot / notional /
sector caps, mark-sanity and hard integrity gates (corrupt book → loud abort;
post-write `--verify`; must-change staging asserts). After every finished scan
a kill switch re-measures each market's session with live quotes, and the watchdog annotates
every stale or missing output and raises one red run per CRITICAL episode.
Nothing trades real money.
