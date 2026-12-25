# Vivek 5.0 — Owner's Health Check (runbook)

Step-by-step checks to confirm the whole system is healthy, plus what to do
when an email arrives. Written 2026-07-26 after the scheduler-ghosting +
CI-flake week; updated 2026-10-14 (REFINE200 #100) for the cron-job.org clock
and the watchdog's red alarm run, and 2026-12-22 for the kill switch's real
clock and the owner's switch-on steps. Times are Melbourne unless marked UTC. Or
just ask Claude "how's the scanner going?" — the check-in skill runs all of
this and answers in plain English.

---

## The 60-second daily check

1. **Open the dashboard** → deck header: green dot + "Last scanned: …".
   - During a stock market's session: under ~1 h (cron-job.org pings every
     hour and heals a late scan).
   - Stock markets outside their session (nights/weekends): "hours ago" is
     NORMAL — they scan only while open, plus one closing scan (ASX ~16:45
     Sydney, NASDAQ just after 16:05 New York).
   - Crypto scans every hour, every day: never older than ~1–2 h.
   - On a day the exchange is shut the stock scans still run, at the last
     session's prices; the paper bot opens and closes nothing on that market
     that day.
2. **Open `/api/health`** (bookmark `googy-boys-scanner.pages.dev/api/health`).
   - `"ok": true` and `age_h` under 4 → the whole pipeline heartbeat is good.
   - It reads the PUBLISHED bot book off the live site — scanner, commit and
     deploy all have to work for it to stay fresh.
3. **Glance at the status lamp** (top bar) and the bot strip ("Bot: N open ·
   …"). Amber for a loss-guard breach is the machine protecting itself, not a
   fault. Amber naming a market ("ASX not scanned for Nh of its trading
   session") means that market's scans stopped; amber saying "GitHub key
   expires in N days" means the scan key needs renewing (OPERATIONS.md).

All three good → everything is moving. Done.

**Away, asleep or just not looking?** OPERATIONS.md, Runbook 8 ("The bot is
unattended"): who is told what and how soon, the same check from a phone, and
how to stop the scans.

## The 5-minute weekly check

4. **GitHub → repo → Actions**: recent runs green? GitHub's own crons run
   late or not at all — that is normal and is why cron-job.org drives the
   scans (OPERATIONS.md "Who triggers what"). A gap only matters if the
   dashboard's "Last scanned" shows it.
5. **Actions search: `is:failure`** — an empty week = clean. Any red run: open
   it; the failed STEP name tells the story (and the email already did).
6. **Journal page** — P&L headline present, marks fresh after the latest
   scan, the newest rules' line in "How each set of rules did" filling; the
   ALERTS page keeps filling.
7. **End-to-end probe**: tap **SCAN** on the dashboard → within ~10–20 min
   "Last scanned" resets (the button waits up to 25 min). That one tap proves
   the whole loop: dispatch → Actions run → data commit → Cloudflare deploy →
   fresh site. If it says it needs you to log in (only once the login in
   OPERATIONS.md "Owner steps", step 2, is on), tap **Log in**, come back and
   tap SCAN again.

## When an email arrives — triage by subject

- **"…/api/health is down"** (from the uptime monitor; one was set up in
  August 2026 and has not been confirmed since: OPERATIONS.md "Owner steps",
  step 3): open `/api/health` yourself.
  `ok:true` → a seconds-long blip (usually mid-deploy) — ignore; the "up
  again" mail follows. `ok:false` with `age_h` > 4 → tap SCAN; if a manual scan
  doesn't land either, check Actions for red runs. If it was the strict
  monitor and the plain address says `ok:true`, open the strict address
  (`/api/health?strict=1`): `stale_markets` names a stock market whose scans
  stopped in its session, `unjudged_markets` one whose price file could not
  be read. Pick that market on the dashboard and tap SCAN; if it is still
  named an hour later, ask Claude.
- **"Run failed: Kill-switch check"** with a red job whose name starts
  "Watchdog CRITICAL": read the run's error line first, it names the
  finding. One of five kinds:
  - something stale or missing (the book, the backups, a workflow not
    running): tap SCAN for a stale book; ask Claude for anything else;
  - **"… found no price bar for the day"**: the scans of that stock market
    run, but none of its prices is dated today, so the bot is leaving that
    market alone. Check whether the exchange is open (your broker's app).
    Shut today: nothing is wrong; ask Claude to add the date to the list of
    market holidays. Open: the price feed is behind and no stop in that market
    is being checked; tap SCAN for it, and ask Claude if the alarm is still
    there an hour later. Close nothing by hand. It clears by itself on the
    first scan that finds a price for today;
  - **a check that protects the book got no answer** (2026-12-22): "... held
    position(s) have had no price", "the cap of 6 positions per sector cannot
    see every name" or "... trades in a row were taken without knowing when the
    company reports". The line says what to do. Only the first may need your
    hand: look the name up, and if it has gone for good ask Claude to close that
    one trade (the journal's Emergency close closes every trade at once, or
    the quiet ones you pick);
  - since the 22 Dec alarm change, the safety net working: a loss guard has
    halted new entries in a market, or the kill switch fired. Nothing to
    fix and nothing to click (OPERATIONS.md, Runbook 3);
  - a date coming up: the GitHub key that starts the scans expires within 30
    days (renew it: OPERATIONS.md "Watchdog alerts"), or, once a year in
    November, the list of market holidays is about to run out (ask Claude to
    add next year's).
  The red job is the alarm, not a broken kill switch: the check itself ran.
  It fires once per episode (the two dated ones repeat weekly; each further
  position with no price is one more), and
  reminders are annotations on later runs. With the phone alert on, the same
  alarm comes as a push whose title says "WATCHDOG CRITICAL" instead: same
  words, same meaning. A loss-guard halt can buzz twice, minutes apart.
- **"Run failed: Clock check"**: one of the eight free cron-job.org timers that
  start the scans and the digest is switched off, gone, pointed somewhere else or
  silent. The run's error line names it and says what to do. For one that is off,
  two clicks at cron-job.org: (1) open that job to edit it, (2) switch it back on
  and save. Or just tell Claude "switch it back on". The email comes once a day
  until it is fixed; meanwhile GitHub's own clock fills in, late and thin, so
  scans can be hours apart. (A green Clock check that says COULD NOT CHECK is
  cron-job.org not answering: nothing to do unless it says so for days.)
- **"Run failed: Code checks (CI)"**: a quality gate on a CODE push — the live
  site is unaffected and keeps deploying. If the failed step is e2e tooling
  (screenshot-diff, lighthouse), it's plumbing, not the scanner.
- **Any other "Run failed"** (a scan, PhaseMap, backups): the run usually says
  ASSERT-STAGED FAILED (output produced but not committed) or a download
  error. The next scheduled run or heal often fixes it; two in a row → ask
  Claude to look.
- **"succeeded" / "fixed"**: good news in the same envelope — archive it.

**Universal remedy: tap SCAN.** It is the manual override for nearly every
freshness problem.

## One-time settings (owner side)

- **Four switch-on steps wait in OPERATIONS.md, "Owner steps"**, about ten
  minutes each: a phone alert (ntfy), a stronger login on the close and scan
  buttons (Cloudflare Access; closing already asks for your password), the uptime monitor on `/api/health` (confirm the one
  from August 2026 or set it up again), and the off-site copy of the book.
- Uptime monitor: alert only after **2–3 consecutive failed checks** if the
  service offers it (deploy blips last one check; real outages last many).
- GitHub → Settings → Notifications → Actions: email on **failed workflows
  only** (the "succeeded/fixed" mails read like alarms at a glance).

## What's already automatic (no action needed)

- **cron-job.org heals**: hourly pings per market (plus a 16:40 Sydney ASX
  closing ping and a 17:20 probe) dispatch a scan whenever a market's data is
  stale; GitHub's crons stay as backups.
- **Clock check** (once a day): reads cron-job.org's own list and turns red when
  one of its eight timers is off, so one that switches itself off is noticed at
  the next daily check.
- **Watchdog** (in the kill switch, which since 21 Dec 2026 runs after every
  finished scan: a check every 3 to 51 minutes in the first 7 hours measured,
  22 at the median, while scans are landing. When no scan runs at all, only
  GitHub's own timer is left, 3 to 4 runs a day with gaps up to a day. The
  crypto bot's copy, about 8 runs a day, only annotates):
  annotates every stale output on the run page (first / 6-hour reminder /
  recovery) and turns a CRITICAL into ONE red run per episode — that red run
  is the email. No other alert channel is switched on yet (the phone alert is
  owner step 1 in OPERATIONS.md; once it is on, the push comes instead and
  the email only if the push fails).
- **Kill switch**: after every finished scan it re-measures each market's
  session loss. Since the 22 Dec alarm change a fire, like a loss-guard
  halt, is one red run and GitHub's email (OPERATIONS.md, Runbook 8); the
  loss guards are what halt new entries.
- **Nightly backup** of the book, kept 30 nights in the repository and 90
  days as a GitHub artifact; restored in a timed drill on 2026-12-22
  (OPERATIONS.md "Backup and restore"). The encrypted copy outside GitHub
  starts once owner step 4 is done.
- **assert_staged** makes a scheduled run that commits nothing FAIL loudly —
  silent-green is impossible.
- **Tests** gate every code push (pytest, the JS suites, an e2e smoke,
  Lighthouse + screenshot-diff tripwires).
