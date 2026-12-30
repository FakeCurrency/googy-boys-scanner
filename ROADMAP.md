# Vivek 5.0 — Roadmap

*(Repo: `googy-boys-scanner`. Brand/product name everywhere: **Vivek 5.0**.)*

This is an **honest** roadmap, not a feature wishlist. The goal is a
**profitable, maintainable** system, and the ordering principle is unchanged
from day one: **prove the edge before building on top of it.**

Last updated: 2026-11-03 (hc4-2 live, NEXT100 under way. Supersedes the
2026-08-07 version, written while cycle w3-1 was still running). One line
added 2026-12-22: the shut-day rule under P1.

---

## 1. Current state (the honest version)

| Area | Reality |
|------|---------|
| **Edge / profitability** | 🔴 **No edge shown, live or over ten years: do not scale.** The ONLY track record is the bot book (A/A+ longs in three entry cells, $2,500 x 60 open across all markets, one per symbol and, since hc4-2, one per company (crypto exempt) on each market, 6 per GICS-11 sector per market, daily/weekly loss guards; no hand closes since 2026-10-14). The n=30 read (2026-08-01, [`docs/archive/DECISION-PACK-N30.md`](docs/archive/DECISION-PACK-N30.md)) found the full rule-set negative (parity −0.033R/trade, n=613). Cycle **w3-1** (2026-08-02 → 2026-09-21, the weekly/3-day gate) ended a **KILL** at n=30 (−0.192R/trade). Cycle **hc4-1** (2026-09-21 → 2026-11-02, the four high-conviction cells) ended with **PR-0** (−0.271R/trade at 41 rules closes, line −0.25R), **PR-1** (3D reclaim −0.433R at 21, line −0.30R) and **PR-6** (the High-conviction badge) tripped, 27–28 Oct. PR-1 was held under the replay veto and read for the last time on 16 Nov: −0.264R over 42 closes, line −0.15R, tripped for good. Cycle **hc4-2** ran 2026-11-02 → 2026-12-22, **hc4-3** (no new 3D reclaims, listed products out) 2026-12-22 → 2026-12-24, and **hc4-4** (a buy after the bell waits for the next open; the share's own price bar needed to buy and to sell) is live from 2026-12-24. **The full replay of the hc4-3 rules (23 Dec 2026, every name, ten years): 2,865 trades at +0.032R, not clear of luck, level with another share about as jumpy bought the same day, and behind an index fund bought with the same dollars on the same days; none of 23 rule changes cleared the bar** ([`docs/DECISIONS_2026-10-14.md`](docs/DECISIONS_2026-10-14.md), "What it said"). **The four-way test (23 Dec 2026): PhaseMap, Momentum, Ignition and a plain strongest-shares rule took the same kind of exam over eight years; none was shown to beat a similar share bought the same day, and none was shown to beat the index fund.** Compare R, not dollars (restated rows carry `resized_at`). |
| Scanners | ✅ **Three lenses live.** VIVEK (200-SMA reaction, W/3D/D plans, A+/A/B+ grades), PhaseMap (sweep→displacement zones, after each close, spec doc is source of truth), Specs (3× volume-spike base breakouts, discovery-only per its own backtest). Multi-lens confluence banners + ALERTS log (labelled unproven — it added nothing in the study, and no overall edge over the index has been shown; the Discord alert channel was removed 2026-08-27). Report-only MOMENTUM, IGNITION and BEST BUYS (a sector-grouped watchlist, 26 Dec 2026, daily and weekly since 29 Dec; no edge shown for it) sit outside every signal path. |
| Universes | ✅ ASX full (~2,000) · NASDAQ Global Select (~1,430, expanded from 99 on 2026-07-10) · crypto top-200 (pegs out) + pinned extras, priced from exchange klines since 2026-09-28. |
| Backtests | ✅ Weekly walk-forward (lens_backtest.yml, owns `vivek_backtest.json`, feeds Insights) + monthly long-only evidence file (vivek_backtest.yml). PhaseMap + Specs replays weekly. `decision_replay.yml` replays the live bot rules for the decision pack (read-only). All still **survivor-biased on yfinance** — see priority 2. |
| Execution bot | 🟡 Paper mode per market via crypto_bot.yml + scan.yml. The Bybit execution path (bracket/reconcile) was **removed 2026-09-17** with the AI BOT page; only the kill switch's flatten clients remain. Live capital is **not enabled**: PAPER ONLY is the owner's ruling. |
| Tests / CI | ✅ pytest + the JS suites + e2e run on **every push** (test.yml); no test reaches the network. Dependencies pinned exactly (`requirements.txt` production, `requirements-dev.txt` tooling). |
| Data | 🟡 yfinance only: ~15 min delayed, no delisted history. Fine for operating; not fine for *publishable* backtest numbers. |
| Strategy identity | ✅ Resolved: this is a **swing/position system** (the old "scalp on a 30-min cron" incoherence is dead). |
| Site | 🟡 Public. Closing a trade needs the owner's password (25 Dec 2026); SCAN is only rate-limited, and anyone can read positions. Cloudflare's own login (Access) is on for closing (seen 25 Dec 2026), not for SCAN or the site (owner action). |

---

## 2. Priorities (ordered)

### P1 — Let the live cycle run untouched to its own checkpoints

**24 Dec 2026: hc4-4 is live** (owner: "Yes on all", "Start hc4-4 when
built"): a buy found after the bell waits for the next session's open, a buy
and a sale each need the share's own price bar for the day, a reclaim's reward
is measured again at the fill, and the name rules were corrected. The record
is `docs/DECISIONS_2026-10-14.md`, "24 Dec 2026: cycle hc4-4 starts". hc4-3
ran 22 to 24 Dec.
**22 Dec 2026: hc4-3 went live** (owner: "Do it all", "New cycle now"). hc4-2
ended that day; the record is `docs/DECISIONS_2026-10-14.md`, "second ruling".
The paragraphs below describe hc4-2 as it ran.
The discipline has not changed since the first read: **rules frozen for the
whole cycle**, read only at pre-registered checkpoints. w3-1 answered its
question with a KILL; hc4-1 tripped three of its lines, and the owner's
answer to them is hc4-2 (approved Mon 2 Nov; `docs/DECISIONS_2026-10-14.md`,
"Approved, Mon 2 Nov: hc4-2 starts"). hc4-2 now runs to its own frozen
register: PR-9..PR-15 each read their first n entries on the day the last of
them reaches its time-stop horizon, and PR-16 reads its 40th rules close
(`python scripts/decision_pack.py` prints the verdicts; the journal's
checkpoint strip mirrors it). Mid-cycle rule changes reset the clock
and throw away the only evidence this system produces, so anything
trade-affecting goes to the **hc4-3 candidates** ("Next-cycle candidates" in
the same pack) and lands together at the hc4-2 → hc4-3 boundary. Which trades
get taken is always the owner's call. Mirrored shorts, confluence C1 and
filter stacking were tested and **killed** (`docs/archive/RESEARCH-LEDGER.md`);
none of them gets proposed again.

**Under way: NEXT100 (the 3 Nov 2026 plan).** 100 items in
seven stages: 1 lock hc4-2's record · 2 the replay overhaul · 3 evidence
ledgers · 4 deck and chart, phone first · 5 journal, pages and digest · 6 data
and alarms · 7 the hc4-3 decision-pack write-ups with replay results.
Report-only work, integrity checks, docs and alarms ship as they are done;
every trade-affecting item goes to the hc4-3 decision pack, never into hc4-2.

**One exception, on the owner's direct order of Tue 22 Dec 2026:** the bot no
longer trades on a day the exchange is shut (NEXT100 #96), shipped inside
hc4-2. The record is `docs/DECISIONS_2026-10-14.md`, "Your ruling, Tue 22
Dec"; an hc4-2 read can be split on that date.

### P2 — Data provider decision (OWNER: EODHD ~US$20/mo or Norgate ~A$40/mo)
Unlocks delisted-aware (honest) backtests, better intraday data, and removes
the single-provider risk. Everything numeric on the Insights page carries a
survivorship warning until this happens.

### P3 — Execution: PAPER ONLY (owner ruling)
The Bybit order path (bracket/reconcile) was removed on 2026-09-17 with the AI
BOT page. `bybit_client.py` / `alpaca_client.py` survive only as the kill
switch's flatten path, and no live key is set (an Alpaca paper pair and a Bybit
testnet key are). There is no live-trading step on
this roadmap; reopening one is the owner's call, and only after a cycle shows
a real edge.

### P4 — Site privacy (OWNER: Cloudflare Access)
The journal and book are public reading today. One toggle in the Cloudflare
dashboard puts the whole site behind a login.

### P5 — IBKR for ASX (+ futures) — parked with P3
`ib_insync` + IB Gateway on a VPS would double the operational surface.
Nothing here starts while the book is PAPER ONLY, and not before a cycle shows
the edge is real (w3-1 ended a KILL; hc4-1 tripped PR-0).

---

## 3. Standing owner actions

- **Data provider** subscription (P2).
- **Cloudflare Access** (P4).
- **An alert channel** (an SMTP secret) — today the only alarms are GitHub's
  red-run emails and run-page annotations.
- **The decision pack** (`docs/DECISIONS_2026-10-14.md`): hc4-2's frozen
  register (PR-9..PR-16) decides what changes at cycle hc4-3; the hc4-3
  candidates wait for the owner's call at that boundary. hc4-4's five lines
  (PR-17..PR-21, the GO line among them) were frozen on 24 Dec 2026.
- **yfinance 1.4.1 → 1.7.0** (#84) and **widening Ignition NASDAQ past Global
  Select** are open owner decisions.
- (Orphaned, safe to delete: the old Discord alert webhook secret,
  `TICK_SECRET`, `GBS_SYNC_CODE`.)

---

## 4. What was deliberately retired

| Thing | When | Why |
|---|---|---|
| Track-record journal (every A+/A, uncapped) | 2026-07-09 | 203 open / 12 closed → headline expectancy was structural noise. Bot book is the only track record. |
| PULSE macro bar (+ its per-scan Yahoo fetches) | 2026-07-03 / 09 | Owner never used it. |
| Pullback / reversal / short / scalp as scheduled scans | 2026-06 | VIVEK-only pipeline; engines remain for Specs + backtests. |
| `core/` parallel engine, firebase relic, Grok build docs | 2026-07-09 | Dead weight. |
| "Scalp bot" identity | 2026-06 | Structurally impossible on cron + delayed data. |
| Discord ALERT router · AI BOT page + Bybit execution · TURTLE · HORIZON + REGIME · Reversals/Fib engine · RECS page | 2026-08-27 → 2026-10-20 | Owner calls; CLAUDE.md "Removed features stay removed" lists each, with write-ups in `docs/claude-history.md`. |

---

## 5. Development invariants (see CLAUDE.md for the full rules)

- Never change PhaseMap detection maths without the owner: the spec doc is
  the source of truth; bump `RULESET_VERSION` on any parameter change.
- Bot rule constants live in `scanner/config.py` and are published to
  `public/data/bot_rules.json` every scan — the dashboard reads them; the
  numbers must never be hardcoded twice.
- Every push runs the test gate. If it's red, nothing ships.
- **Python is the single source of truth** for rules and risk; the JS
  dashboard reads engine state, it never re-implements the numbers.
- **Real capital is the last step, not a milestone to rush.**
