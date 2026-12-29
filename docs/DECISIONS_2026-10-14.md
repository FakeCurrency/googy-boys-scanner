# Decisions for Viv - 14 Oct 2026

> **Update, Mon 2 Nov.** PR-0 (the whole cycle) and PR-1 (3D reclaim) have been
> read and both tripped, and PR-6 (the High-conviction badge) tripped at its
> 27 Oct read. The **hc4-2 proposal** that answers them is the last section of
> this pack ("hc4-2 proposal (2 Nov 2026)"). Everything above it is the 14 Oct
> record, left as written.
>
> **Update, Tue 22 Dec.** You ordered one rule changed inside hc4-2: the bot no
> longer trades on a day the exchange is shut. The record is the section
> "Your ruling, Tue 22 Dec" near the end.
>
> **Update, Wed 23 Dec.** The replay over every name and ten years has run: no
> edge is shown for the rules, and none of 23 changes to them earned its place.
> It also shows that the lines for PR-0 and PR-1 below were drawn too tight (a
> count of closed trades alone always reads low on a young book). The record is
> the section "23 Dec 2026: the full replay".
>
> **Update, Fri 25 Dec.** You asked which setups pay best or are likeliest to win.
> No kind of setup showed that it pays best, so nothing is coloured. How often a
> trade wins can be told, and the deck now prints it, on coins and on plans with a
> far stop too, with a key over the list that says what the number means. The records
> are the last two sections, "25 Dec 2026: which setups pay best?" and "25 Dec 2026:
> the win number on coins".

REFINE200 found 200 things to fix, and most of them are fixed in this batch.
The 20 below would change which trades the paper bot takes, how big they are, or when
they close, or they touch the PhaseMap spec. Those are yours to decide. This
pack gives each one: what it is, the evidence, the options, Claude's
recommendation, and what would change that recommendation.

On 14 Oct you decided to stop closing positions by hand. That makes the
current cycle, **hc4-1**, the first clean test of the bot's rules on their
own. So the main recommendation is the same throughout: **don't change the
entry rules in the middle of hc4-1**. Each question gets a checkpoint instead,
written down now with exact numbers, so the answer comes from the data and
the line can't be moved after the data arrives.

- **R** is a trade's result divided by what it risked at entry. -1R is a full
  stop-out; +1R made back the amount risked.
- **hc4-1** is the bot's current rule set (since Mon 21 Sep). It takes A and
  A+ longs in four "cells" (1W reclaim, 1W break, 3D reclaim, 1D break). The
  row must be reacting at a weekly or 3-day 200-SMA. Positions are $2,500, up
  to 60 open, with a 28-day time stop.
- **Rules closes** are the bot's own exits: stop, time stop, trail or target.
  **Hand closes** are everything you closed yourself.
- The numbers come from the committed files as of the 14 Oct 18:26 Melbourne
  scan (commit `5e6091d`). Run `python scripts/decision_pack.py` to recompute
  every live-book figure on any later day.

---

## One-screen summary

| # | Decision | Claude's recommendation | Decided by |
|---|---|---|---|
| 1 | Keep trading the ASX? | **Keep.** ASX is clearly worse in only one of five sources. | PR-2 at 15 ASX closes |
| 2 | Drop the 3D-reclaim cell? | **Keep for now.** Drop at hc4-2 if it averages -0.30R or worse at 20 hc4-1 closes. On today's marks that read (~26 Oct) comes in at about -0.44R, so it would trip. | PR-1 (~26 Oct) |
| 3 | Keep taking A grades? | **Keep.** In stocks, A and A+ do the same. | PR-3 |
| 4 | Weekly-level only? | **No change.** The evidence goes both ways. | Replay (PR-4) |
| 7 | Grade rows on the plan the bot will actually trade | **Fix at the next cycle (hc4-2).** Rare: 0 rows on today's scans. | hc4-2 |
| 11 | Sector cap per market or across markets | **Keep per market.** Count it on proper sectors (see 13 / 143). | hc4-2 |
| 12 | Cap of one position per company | **Add at hc4-2.** FWONA + FWONK are one company. | hc4-2 |
| 13 / 143 | Sector names don't match (ASX uses industry groups) | **Map both markets to the 11 GICS sectors at hc4-2.** | hc4-2 |
| 30 | Re-stamp old ASX forward returns | **Don't.** All 10,777 that can be checked are already right. | Closed |
| 42 | Retire Specs | **Retire it** if you don't use the page. Otherwise keep the page and take it out of confluence. | You |
| 43 | PhaseMap A+ does worst | **Show each tier's measured result on the page.** Revisit the grading in the spec. | You (spec) |
| 44 | PhaseMap crypto stats are corrupt | **Move PhaseMap crypto onto the exchange data feed.** | You (spec provider) |
| 47 | Ignition's 3x volume rule adds little | **Keep it.** The forward test decides. | PR-8 |
| 84 | Upgrade yfinance 1.4.1 to 1.7.0 | **Upgrade on a weekend after a dry-run check.** | You |
| 137 / 153 | 1W/3D triggers fire on candles that haven't finished | **No change mid-cycle.** Publish a "candle complete?" flag and let the replay decide. | Replay (PR-5) |
| 145 | Confluence counts B+/WATCH rows | **Keep counting them.** Their results are no worse. | Closed |
| 148 | The "W+H4 confluence" point is checked wrongly | **Fix at hc4-2.** Changes 0 bot trades today. | hc4-2 |
| 152 | Break entries fill above the planned price | **At hc4-2, re-check R:R and TP1 from the actual fill.** | hc4-2 |

Reports (no decision needed, unless you want one):

| # | Report | One line |
|---|---|---|
| 32 | 28-day time stop | +2.55R over 16 exits. It is the rules' only positive exit. Keep it. |
| 33 | Trail and target readout (P12) | 4 trades hit TP1, all came back to breakeven, and the breakeven move saved about 1R on 2 of the 3 we can check. Nothing to tune. |
| 34 | Live drawdowns vs the backtest | The 10-year backtest has no time stop. That one difference explains most of the gap. |
| 35 | Review flags | They mark 53% of the book and don't predict worse R, only bigger dollar swings. |
| 36 | High-conviction 20-session check | First stock results land Tue 20 Oct. Read on 27 Oct. |
| 39 | Breadth (P15) | Closed. The engine was removed and the data that exists can't answer it. |

**The one thing to know.** On today's prices, hc4-1 is on course to fail its
own first checkpoints in the last week of October. The whole cycle would read
-0.25R at 40 closes, right on its line, and 3D reclaim -0.44R at 22 closes,
past its line. The lines were set before that projection was run. See "Where
they are heading" below.

**hc4-2** is the next cycle. Every change you approve lands together at its
start, so hc4-1 stays a clean test to the end. The earliest sensible start is
the PR-0 read, around Tue 27 Oct.

---

## Replay results (decision_replay run 1, 2026-10-14)

`decision_replay.yml` run 38537806354 (artifact `decision-replay-38537806354`):
300 names per market, 5 years, the live hc4-1 rules (A/A+, four cells, weekly/3d
level gate, 28-day time stop, 7-day cooldown, $2,500 x 60), crypto on exchange
klines. Each variant re-runs the whole book.

| Run | Trades | R per slot-month | vs live |
|---|---|---|---|
| **Live hc4-1 (baseline)** | 1,177 | 0.0318 | -- |
| V5 A+ only (#3) | 948 | 0.0244 | worse |
| V6 no 3D reclaim (#2) | 671 | 0.0390 | better, fails gate |
| V7 no ASX (#1) | 974 | 0.0324 | same |
| V8 ASX without 3D reclaim (#1/#2) | 1,104 | 0.0351 | better, fails gate |
| V3 weekly level only (#4) | 638 | 0.0253 | worse |
| V1 time stop 42d / 56d / off (#32) | | 0.0321 / 0.0178 / 0.0281 | 28d holds up |
| V2 cut at day 14 if MFE < 0.5R | | 0.0535 | best, fails gate |

Baseline expectancy +0.058R a trade at the worst-print stop fill (+0.104R with
the stop filled at the stop or the gapped open), 51.6% winners. Exits: stops
172 trades -221R, time 751 +26R, targets 63 +152R, trails 174 +112R.

**No variant passed the pre-registered gate** (better in ASX and NASDAQ
separately and in both halves). So: no rule change now, which is what every
recommendation below already says. Read with them: A+ only is worse (keep A);
dropping ASX changes nothing (keep ASX); weekly-only is worse; dropping 3D reclaim
and the day-14 early cut look better but are not robust -- both are left to the
live checkpoints (PR-1 ~26 Oct for 3D reclaim). The per-section "pending" notes
below are answered by this table.

## The headline: why the clean sample matters

The whole closed book is **112 closes, -15.16R** (38% won). Split by who
closed them:

| Closed by | Closes | Total R | Avg R | Won |
|---|---|---|---|---|
| The rules (stop, time, trail, target) | 40 | **-21.28R** | -0.53R | 28% |
| You, by hand | 72 | **+6.12R** | +0.09R | 44% |

(PMT stopped out today for -1.11R. Before that, the rules column read 39
closes, -20.17R.)

It looks as though the rules lose and your hand closes win. Neither is proven:

1. **The split picks the losers for the rules column.** Your hand closes
   mostly cut trades early, close to flat. The trades left to the rules are
   the ones you didn't touch, and the rules only close a trade at its stop
   (-1R), at 28 days, or after TP1. So the rules column is full of stop-outs
   by construction, and the hand column is full of scratches.
2. **On the ASX, letting the rules run would not have done worse.** The
   completed-bar archive can replay 24 of your ASX hand closes. Those 24
   finished at **-1.02R** by hand. Left to the rules they would have made
   **+0.24R** (17 time stops, 2 stops, 5 still open at the end of the
   archive). That is a gap of +1.26R over 24 trades, about +0.05R a trade,
   which is within noise. NASDAQ and crypto can't be replayed because the
   archive holds only ASX bars.
3. **By cycle**, the hand closes and the rules closes have been mixed together
   from the start:

| Cycle | Rules closes | Hand closes |
|---|---|---|
| Before the cycles (opened 28 Jun - 1 Aug) | 20, -6.97R | 28, +8.82R |
| w3-1 (opened 3 Aug - 18 Sep) | 14, -8.91R | 44, -2.70R |
| **hc4-1 (opened from 21 Sep)** | **6, -5.40R** | **0** |

**hc4-1 has had no hand closes at all**, and from today it never will. It is
the first sample that measures the rules alone. It has 58 rows: 6 closed by
the rules and 52 still open. The book is full (60 of 60). The 8 w3-1 rows
reach their time stops on Thu 15 and Fri 16 Oct. The 46 open hc4-1 rows that
haven't reached TP1 hit 28 days on these dates:

| Time stop due | Rows | hc4-1 closes by then, if nothing stops out first |
|---|---|---|
| Mon 19 Oct | 5 | 11 |
| Tue 20 Oct | 10 | 21 |
| Mon 26 Oct | 10 | 31 |
| **Tue 27 Oct** | **9** | **40** |
| 28-30 Oct | 7 | 47 |
| 4-11 Nov | 5 | 52 |

So hc4-1 will have about **40 rules closes by Tue 27 Oct**, and more if stops
hit first. That date is when most of the checkpoints below come due.

**One caution about the sample.** Almost every hc4-1 row was opened between 21
Sep and 2 Oct, all in the same market conditions. Forty trades from one
fortnight carry less information than forty trades spread over a year. That
is why each live checkpoint below is paired with the replay.

---

## How the checkpoints work

- **Cohort.** Only hc4-1 rows closed by the rules count. Any row you close by
  hand, any w3-1 row and any older row is left out.
- **Lines.** Each line is set so that a cell that really earns what the
  backtest says (about 0 to +0.1R a trade) would cross it by chance less than
  about 1 time in 20. Live results spread about 0.8R per trade, so after 20
  closes the average is uncertain by roughly +/-0.2R.
- **Replay veto.** If a live line trips but the decision_replay shows the same
  cohort at +0.05R a trade or better (stocks, with the time stop), hold and
  read again at twice the number of closes. One fortnight of live data
  shouldn't overrule ten years on its own, and ten years shouldn't overrule a
  live result that is clearly bad. PR-1's veto was read on 3 Nov; its re-read
  is at 40 closes and final (see "Set 3 Nov 2026" below).
- **One boundary.** Approved changes all land together as the next cycle,
  **hc4-2**, with its own cycle tag. Nothing changes row by row in the middle
  of hc4-1. The earliest sensible boundary is the PR-0 read, around 27 Oct.
- **Read once, not every day.** Each checkpoint is read once, on the day its
  n-th close lands, over every rules close up to that day. If that read
  lands between the lines, there is one more read at the second n. A number
  checked every day until it happens to cross a line would make the line
  meaningless.
- **Reading them.** `python scripts/decision_pack.py` prints every checkpoint
  with its current n and average, the day it was read, and NOT DUE, HOLD,
  CLEAR or TRIPPED. Because each read is tied to the day it happened, the
  verdict stays the same whenever the script is run.

### Pre-registration register (frozen 14 Oct 2026)

| ID | Item | Measure | Read when | Line | If it trips |
|---|---|---|---|---|---|
| PR-0 | cycle | avg R of all hc4-1 rules closes | n >= 40 (~27 Oct) | trips at -0.25R or worse; passes at 0.00R or better; in between, read again at n >= 80 | owner review of the whole rule set before anything else changes |
| PR-1 | #2 | avg R of hc4-1 3D-reclaim rules closes | n >= 20 (~26 Oct) | -0.30R or worse; if between -0.30R and 0, second read at n >= 40 with the line at -0.15R. **Replay veto read 3 Nov:** the first read tripped (-0.433R over 21) and the 3 Nov decision replay has the cohort at +0.054R a trade over 689, so the trip holds for one final re-read at n >= 40 with the line at -0.15R (no second veto) | drop 3D reclaim from the entry cells (new entries only) |
| PR-2 | #1 | avg R of hc4-1 ASX rules closes vs NASDAQ over the same days | n >= 15 ASX closes; if it doesn't trip, second read at n >= 30 | ASX at -0.30R or worse AND at least 0.30R below NASDAQ (same line at both reads) | stop new ASX entries; open ASX positions run to their exits |
| PR-3 | #3 | avg R of hc4-1 A vs A+ rules closes, rows opened from 24 Sep | n >= 15 A closes; if it doesn't trip, second read at n >= 30 | A at -0.30R or worse AND at least 0.30R below A+ (same line at both reads) | bot back to A+ only |
| PR-4 | #4 | replay: weekly-level only vs weekly + 3-day | the decision_replay run | weekly-only better by +0.05R/trade or more, in ASX and NASDAQ separately and in both halves of the sample | weekly-level only |
| PR-5 | #137/#153 | replay: 1W/3D triggers on completed vs still-forming candles | the decision_replay run, n >= 200 trades in each group | completed better by +0.10R/trade or more | arm 1W/3D on completed candles only |
| PR-6 | #36 | rosters: High-conviction vs other A+ longs, 20 sessions, first sighting per name, base days from 21 Sep | first read Tue 27 Oct, n >= 40 HC names | HC at least 1.0pp below the others: demote the badge. 1.0pp above: keep. In between: read again Tue 17 Nov | demote the badge to a plain tag (display only) |
| PR-7 | #32 | replay: time stop at 21 / 42 days / off vs 28 | the decision_replay run | an alternative better by +0.03R/trade or more, in ASX and NASDAQ separately | change the time stop |
| PR-8 | #47 | Ignition forward bucket: as-is vs no volume rule | n >= 30 forward trades in a market | the no-volume version does at least as well | drop the 3x volume rule in that market |

**Where they stand today:** PR-0 has 6 of 40 closes (avg -0.90R). PR-1 has 6
of 20 (avg -0.90R). PR-2 has 4 of 15 ASX closes (avg -1.08R). PR-3 has 0 A
closes. All are NOT DUE. The replay and forward checkpoints wait on their
data.

**Where they are heading.** The what-if below assumes every open hc4-1 row
closes at today's price on its time-stop day. It ignores stops and new
entries, so it shows which way each checkpoint is leaning, not the result.
The lines above were set before this what-if was run.

| Checkpoint | Likely read | On today's marks |
|---|---|---|
| PR-0, whole cycle | Tue 27 Oct, 40 closes | **-0.253R: trips** (line -0.25R) |
| PR-1, 3D reclaim | Mon 26 Oct, 22 closes | **-0.438R: trips** (line -0.30R) |
| PR-2, ASX vs NASDAQ | Thu 29 Oct, 15 ASX closes | -0.287R: hold for the second read |
| PR-3, A vs A+ | not before November | 12 A rows in total |

So at the end of October the rules may well fail their own test. The
reason to write the lines down today is that the result then decides,
instead of being explained away afterwards.

---

## #1 - Keep trading the ASX?

**What it is.** The ASX looked weakest in several places. The question is
whether to stop opening new ASX positions, or keep the ASX to a single cell.
24 of the 60 open positions are ASX, 18 of them hc4-1.

**Evidence.** These are hc4-1-style long trades unless noted:

| Source | ASX | NASDAQ | Crypto |
|---|---|---|---|
| 10-year replay, 60 names per market, no time stop | **-0.30R** (n=94) | +0.04R (258) | +0.31R (137) |
| 5-year replay | +0.03R (35) | +0.14R (58) | -0.13R (58) |
| Parity replays: A+ only, w3 rules incl. the time stop (in-sample / out-of-sample / C3) | -0.11 / +0.09 / +0.13 (61 / 78 / 86) | +0.12 / +0.03 / +0.03 (210 / 215 / 258) | - |
| Live, all closes | -0.21R (50) | -0.20R (55) | +0.88R (7) |
| Live, rules closes only | -0.53R (21) | -0.73R (14) | +0.02R (5) |
| hc4-1 so far | 4 closed -4.33R; 18 open +2.80R | 2 closed -1.07R; 34 open -1.53R | - |
| A+ longs, 20-session return (first sighting) | -3.69% (310) | -3.82% (291) | +9.57% (25) |

**What it says.** Only the 10-year replay shows the ASX clearly behind
NASDAQ. In the live book and the rosters, NASDAQ did just as badly over the
same weeks. That points to the market as a whole: A+ longs lost about 3.7% in
20 sessions in both markets. Two of the three parity samples have the ASX
positive. "ASX loses everywhere" doesn't hold up once every source is in one
table. Keeping the ASX to one cell doesn't help either: in the 10-year replay
every ASX cell is negative (3D reclaim -0.35R n=44, 1W reclaim -0.26R n=30,
1D break -0.27R n=16).

**Options.** (a) Keep the ASX as it is. (b) Stop new ASX entries. (c) ASX in
one cell only.

**Recommendation: (a) keep the ASX for hc4-1, with PR-2 as the exit.**

**What would change it.** PR-2 trips: after at least 15 ASX rules closes the
ASX averages -0.30R or worse and sits 0.30R or more below NASDAQ. The replay
would also need to show the ASX at 0 or below.

**Replay results (pending the decision_replay run).** Variants: hc4-1 with no
ASX; hc4-1 with ASX in 3D reclaim only. Report R per trade and R per
slot-month for each market, with the time stop on.

---

## #2 - Drop the 3D-reclaim cell?

**What it is.** A 3D reclaim is a close back above the 3-day 200-SMA. It is
the cell with the biggest live losses. The task was to set, in advance, the
line at which it gets dropped.

**Evidence.**

| Source | 3D reclaim |
|---|---|
| Live, all cycles, all closes | 41 closes, **-16.16R** (avg -0.39R, 27% won) |
| Live, rules closes | 18, -14.46R (avg -0.80R), 12 of them stops |
| hc4-1 | 6 closes, all by the rules, -5.40R (5 stops, 1 breakeven trail); 29 open at +0.36R; 6 of the 29 are past -0.5R |
| 10-year replay | +0.06R (266). Stocks only -0.09R (193); ASX -0.35R (44); NASDAQ -0.01R (149) |
| 5-year replay | +0.09R (69) |
| Parity, weekly/3d rows (in-sample / out-of-sample / C3) | +0.16R (139) / +0.06R (274) / -0.03R (235) |
| The 600-name replay behind the four-cell rule (not committed; item 5) | +0.20R (1,309) |

**What it says.** History ranges from slightly negative (stocks, 10-year) to
clearly positive (the 600-name run). The live result is clearly negative, but
23 of the 41 live closes were hand closes in earlier cycles. hc4-1 has only 6
so far.

**Where PR-1 is heading.** The first read comes when the 20th 3D-reclaim
close lands, around Mon 26 Oct, once 16 more rows reach their time stop. Those
16 are the early entries (21-22 and 28-29 Sep). Between them they are
**-4.23R** under water today, and all 6 rows past -0.5R are among them. The
13 rows due later are **+4.59R** up. On today's marks the read is 22 closes
at about **-0.44R**, so it would trip. The replay veto then decides between
dropping the cell at hc4-2 and holding for the second read at 40 closes
(line -0.15R), which the later, healthier entries would reach.

**Options.** (a) Keep it, with PR-1 as the exit. (b) Drop it now.

**Recommendation: (a).** Dropping it now would end hc4-1 on 6 trades.

**What would change it.** PR-1 trips at -0.30R or worse after 20 closes, or
at -0.15R or worse after 40.

**Replay results (pending the decision_replay run).** Variants: hc4-1 without
3D reclaim; 3D reclaim alone, by market, with the time stop.

---

## #3 - Keep taking A grades?

**What it is.** Since 21 Sep the bot takes A grades as well as A+. 12 of the
60 open positions are labelled A. There were more A takes, but rows opened
before 24 Sep were recorded as A+ by mistake.

**Evidence.**

| Source | A+ | A |
|---|---|---|
| 10-year replay, all markets | +0.14R (283) | -0.06R (206) |
| 10-year replay, **stocks only** | **-0.04R (216)** | **-0.06R (136)** |
| 5-year replay | +0.14R (82) | -0.15R (69) |
| 600-name replay (config notes) | A+ only +0.216R (1,423) | A and A+ together +0.212R (2,403), so A alone is about +0.21R (about 980) |
| Confluence ledger, longs, 20 sessions | -3.68% (82) | -2.91% (87) |
| hc4-1 open | 40 rows, +1.24R | 12 rows, +0.03R |

**What it says.** A+ leads A only once crypto is mixed in. In stocks, where
59 of the 60 positions are, the two are the same. The bigger replay found no
gap at all.

**Recommendation: keep A, with PR-3 as the exit.** With only about 12 A rows,
PR-3 probably won't have 15 A closes until November. Until then the replay
answers it.

**What would change it.** PR-3 trips, or the decision_replay shows stock A
trades at least 0.10R below A+ on 300 or more trades.

**Replay results (pending the decision_replay run).** Variant: hc4-1 with A+
only. Report it for stocks and crypto separately.

---

## #4 - Only trade rows at the weekly level?

**What it is.** The bot only takes rows reacting at a weekly or 3-day 200-SMA.
In August's parity replay, "weekly only" was the best variant. The question is
whether to narrow to weekly.

**Evidence.**

| Source | Weekly | 3-day |
|---|---|---|
| Parity in-sample, weekly-only variant vs all levels | **+0.105R (197)**. It failed the pass test because the ASX got slightly worse. | baseline -0.033R (613) |
| Parity by level (in-sample / out-of-sample / C3) | +0.06 / +0.04 / +0.07 | +0.07 / +0.05 / +0.04 |
| 10-year replay | -0.02R (206) | +0.11R (283) |
| Live, all closes | -0.06R (34) | -0.29R (52) |
| hc4-1 | 23 open +0.44R, 0 closed | 29 open +0.83R, 6 closed -5.40R |

**What it says.** Head to head, the 3-day level beats weekly in three of the
four historical reads (by 0.005R to 0.12R a trade), and weekly wins the
fourth (C3). The +0.105R weekly-only figure was measured against *all*
levels, including the daily ("h4") level (-0.11R) that the current gate
already excludes. Most of that advantage came from dropping the daily level,
and the bot already does that. The live 3-day losses are the same rows as #2.

**Recommendation: no change. PR-4 decides on the replay.**

**What would change it.** Weekly-only beats weekly + 3-day by +0.05R a trade
or more, in the ASX and NASDAQ separately and in both halves of the sample.

**Replay results (pending the decision_replay run).** Variant: hc4-1 with the
level gate set to weekly only.

---

## #7 - Grade the row on the plan the bot will actually trade

**What it is.** The scanner grades a row on the first armed plan it finds,
checking 1W, then 3D, then 1D. Suppose that plan is a 1W retest, which isn't
a cell, with a poor R:R. The row is marked down to B+, and the bot never sees
the valid 3D reclaim underneath it. It also works the other way: a row can be
graded A+ on a 1W retest while the bot trades its 3D plan.

**Evidence.** On today's three scans, 2 long rows have a headline plan that
isn't a cell with an armed cell plan underneath. Neither was marked down. The
problem is real but rare.

**Options.** (a) Grade on the first armed cell plan, the one the bot walks
to. (b) Leave it.

**Recommendation: (a), at hc4-2.** It can only add takes, and only rarely.
The next boundary is about two weeks away.

**What would change it.** Nothing urgent. If a counter showed it costing more
than one take a week, it would still wait for the boundary.

**Replay results (pending the decision_replay run).** How many rows are
marked down, and the R of the takes they would have added.

---

## #11, #13, #143 - Sector caps and sector names

**What it is.** The bot allows at most 6 positions per sector in each market.
Three problems sit underneath that:

- **#11:** the cap is counted per market, so 6 ASX financials plus 6 NASDAQ
  financials is allowed.
- **#13:** the names don't match. NASDAQ uses Yahoo's names ("Financial
  Services", "Healthcare"), while other sources say "Financials" and "Health
  Care".
- **#143:** the ASX "sector" is really a GICS *industry group*, giving 27
  labels where there should be 11 sectors. Banks, Insurance and Financial
  Services are one sector split into three buckets. 285 ASX names labelled
  "Not Applic" share a single bucket, and all 704 Materials names share
  another.

**Evidence (open book today).**

- **ASX financials:** NAB (Banks); ASX, CCP, NGI and PPM (Financial
  Services); AUB and NHF (Insurance). That is **7 positions, $17,500**. Counted
  as one sector it is over the cap of 6. Counted as three buckets it is under.
- **NASDAQ Financial Services:** 4 more (BHF, HBAN, INTR, LKFN). Across both
  markets that is **11 financials, $27,500, 18% of the book**.
- **NASDAQ Healthcare:** 6, at the cap.

**Options.**

- (a) Leave it as it is.
- (b) Map the ASX industry groups to the 11 GICS sectors and NASDAQ's Yahoo
  names to the same 11, and keep 6 per market. "Not Applic" and "Class Pend"
  become blank, and blank rows are exempt from the cap, which loosens it for
  those 306 names.
- (c) As (b), plus a cap across markets (for example 9 per sector, $22,500).

**Recommendation: (b), at hc4-2.** The cap would then mean the same thing in
both markets. Mostly it tightens. The cap across markets (c) stays your call:
you ruled per-market in REFINEMENTS #113, and nothing new argues against it.

**What would change it.** A correlated hit: 4 or more positions in one GICS
sector stopping out in the same week would argue for (c).

**Replay results (pending the decision_replay run).** Variants: the
normalised sector cap; the normalised cap plus a 9-per-sector cap across
markets. Report how many takes each would have refused and their R.

---

## #12 - Cap of one position per company

**What it is.** Nothing stops the bot holding two share classes of the same
company. **FWONA and FWONK are both open**. They are two lines of Liberty
Media (Formula One): $5,000 and 2 slots on one company. In the NASDAQ
universe, 85 companies have more than one listed line. Most are preferreds or
warrants, but there are ordinary pairs too: GOOG/GOOGL, FOX/FOXA, FWONA/FWONK,
BATRA/BATRK.

**Options.** (a) Allow one position per company. (b) Leave it.

**Recommendation: (a), at hc4-2.** It only tightens, and it would have
refused 1 of the 58 hc4-1 entries.

**What would change it.** You decide a dual-class double is a bet you want.

**Replay results (pending the decision_replay run).** Not a replay question.
The count above is the evidence.

---

## #30 - Re-stamp the old ASX forward returns?

**What it is.** Before 5 Oct, the edge pipeline was thought to have recorded
some ASX forward returns from still-forming intraday bars. The estimate was
about 1,900 alert stamps and 7,700 roster stamps. The question was whether to
clear or re-stamp them.

**Evidence (new, measured for this pack).** The history archive
(`data/history/asx`) keeps completed bars only, and each scan that lists a
name rebuilds that name's file from Yahoo's latest data. So it is an
independent record of final closes.
**Every pre-5-Oct ASX stamp it can check matches the final close to 6 decimal
places: 7,851 roster stamps and 2,926 alert stamps, with 0 differences.**
About 3,300 roster stamps and 800 alert stamps can't be checked, because
the archive stops updating a name once it leaves the scan.

The check can find bad stamps. It found 64 roster stamps and 3 alert stamps
that differ, all made after the fix and all reading the **13 Oct** bar. The
likely cause is that Yahoo revised that day's ASX bar after the stamp was
taken. It is worth a look on its own.

**Recommendation: don't re-stamp.** There is nothing to fix in the stamps
that can be checked. The `stamped_at` field shipped in this batch covers the
future.

**What would change it.** Finding a pre-5-Oct stamp that disagrees with the
archive.

**Replay results (pending the decision_replay run).** Not a replay question.

---

## #42 - Retire Specs?

**What it is.** Specs flags names under $0.50 that break out of a base on 3x
or more volume. Its own documentation calls it a shortlist, not an entry
system, and its backtest agrees.

**Evidence (5-year replay).**

| | ASX |
|---|---|
| All trades | 9,068 trades, **-0.077R** each (profit factor 0.84). With stops filled at the bar's worst price, -0.141R |
| By grade | A+ -0.062R (6,500); A -0.112R (2,323); B -0.125R (245) |
| 20-session return | -1.07%, against +2.36% on random dates for the same names |
| NASDAQ | 10 trades, too few to say anything |
| In confluence | a leg in 51 of 3,357 alignment rows (1.5%) |

**Options.** (a) Retire it completely: page, nightly step and confluence leg.
(b) Keep the page as a shortlist and take it out of confluence. (c) Keep
everything.

**Recommendation: (a) if you don't open the Specs page; (b) if you do.** The
bot never reads Specs, so no trade changes either way.

**What would change it.** You use the list to find names you then trade.

**Replay results (pending the decision_replay run).** Not a replay question.

---

## #43 - PhaseMap's A+ tier does worst

**What it is.** PhaseMap grades its setups A+, A or Watch. In its own
backtest the order comes out upside down.

**Evidence (5-year PhaseMap backtest, R per trade).**

| | A+ | A | Watch |
|---|---|---|---|
| ASX bullish | **-0.18R** (885) | -0.13R (4,058) | -0.11R (2,281) |
| ASX bearish | **-0.15R** (1,000) | -0.12R (4,138) | -0.07R (2,267) |
| NASDAQ bullish | **-0.02R** (689) | +0.03R (3,309) | +0.05R (1,806) |
| NASDAQ bearish | **-0.15R** (778) | -0.08R (3,581) | -0.07R (2,210) |

20-session returns tell the same story. ASX: A+ +0.38%, A +0.74%, random
dates +1.89%. NASDAQ: A+ +1.31%, A +2.14%, random dates +2.32%. Every tier
trails random dates, and A+ trails the most. PhaseMap is a leg in 99.4% of
all confluence alignments (3,338 of 3,357), so this matters for the
multi-lens pill too.

**Options.** (a) You revise the grade ladder in the spec. (b) Show each
tier's measured result on the page and stop ranking A+ first. (c) Nothing.

**Recommendation: (b) now, as a display change. Put (a) on your spec list.**
Claude won't touch the detection maths.

**What would change it.** A rerun after this batch's PhaseMap fixes (no more
weekend reruns, no more mid-session NASDAQ bars) shows A+ at least level with
A.

**Replay results (pending the decision_replay run).** Not part of the VIVEK
replay. The weekly lens backtest reruns it.

---

## #44 - PhaseMap's crypto statistics are corrupt

**What it is.** PhaseMap still reads Yahoo's `<SYM>-USD` prices. For some
tickers that is a different coin from the one the scanner trades; the same
problem was found and fixed for VIVEK on 28 Sep.

**Evidence.** The crypto stats are impossible. Random dates show a 5-day
return of **+1,770%**. The A tier shows **-136%** at 20 sessions. Bullish
Watch shows **+10.9R a trade**, with a profit factor of 25.

**Options.** (a) Move PhaseMap crypto onto the exchange feed with its
identity check. Only the price bars change, not the detection maths. (b) Hide
the crypto stats. (c) Leave the data as it is and keep the crypto stats
labelled unreliable on the page.

**Recommendation: (a).** The spec governs the data provider, so it needs your
OK.

**What would change it.** You want PhaseMap kept on Yahoo for spec reasons.
In that case, (b).

**Replay results (pending the decision_replay run).** Not a replay question.

---

## #47 - Ignition's 3x volume rule

**What it is.** Ignition only counts a breakout if the day's volume is at
least 3 times its 20-day average. Its replay can drop that rule and keep
everything else the same.

**Evidence.**

| Market | As is | Without the volume rule | Difference (90% range), chance of no real gain |
|---|---|---|---|
| Crypto | +1.19R (94) | +0.99R (145) | +0.20R (-1.39 to +1.89), 0.44 |
| ASX | +0.24R (203) | +0.20R (363) | +0.04R (-0.34 to +0.43), 0.43 |
| NASDAQ | -0.02R (390) | -0.09R (1,018) | +0.08R (-0.08 to +0.23), 0.21 |

Setting the threshold at 2x / 3x / 5x gives: crypto +0.99 / +1.19 / +2.31R;
ASX +0.11 / +0.24 / +0.18R; NASDAQ +0.04 / -0.02 / -0.06R. The forward
bucket, the only truly unseen data, has **0 trades** in every market.

**What it says.** The volume rule makes the list shorter. It doesn't
measurably make it better.

**Recommendation: keep 3x.** It was set before the first run, and changing it
now would restart the forward test. Ignition is report-only, so no trades are
affected. PR-8 decides.

**What would change it.** PR-8: over 30 or more forward trades in a market,
the no-volume version does at least as well.

**Replay results (pending the decision_replay run).** Not part of the VIVEK
replay. Ignition's own weekly replay (item 48) fills the forward bucket.

---

## #84 - Upgrade yfinance 1.4.1 to 1.7.0?

**What it is.** Every stock price the scanner and the bot read comes through
yfinance, pinned at 1.4.1. Version 1.7.0 is out.

**Evidence.** Nothing is broken on 1.4.1 today. The risk of upgrading is a
quiet change in adjusted prices, timestamps or columns, which would move
every mark at once.

**Options.** (a) Upgrade now. (b) Upgrade on a weekend after a dry-run check:
run all three scans on the new version without publishing, and compare row
counts, grades and last closes (within 0.5%) against the live scans. (c) Hold
until something breaks.

**Recommendation: (b), on a Saturday.** If the comparison is clean, hc4-1
isn't disturbed. If Yahoo breaks 1.4.1 first, that forces the upgrade anyway.

**What would change it.** The comparison shows differences. Stay on 1.4.1
and investigate.

**Replay results (pending the decision_replay run).** Not a replay question.

---

## #137 and #153 - Weekly and 3-day candles that haven't finished

**What it is.** A 1W or 3D trigger can fire on a candle that is still
forming. Tuesday's scan sees a week that so far holds only Monday's session.

- **#137 (price):** a "weekly reclaim" can arm on Tuesday and be gone by the
  Friday close.
- **#153 (volume):** the volume test compares that part-week's volume with
  full weeks. A 1W break, which needs high volume, almost only arms late in
  the week. A retest, which needs quiet volume, arms easily early in the week.

**Evidence.**

- **Archive replay, 120 liquid ASX names:** 824 weeks armed a 1W reclaim on
  some day, and **241 of them (29%) were not a reclaim at the Friday close**.
  Where a week armed on several days, the entry moved by up to 7.2% (the 90th
  percentile).
- **Volume:** 1W break arms by day: Mon 40, Tue 115, Wed 253, Thu 490, Fri
  775, a 19x difference.
- **Live:** a Monday scan sees a *completed* week, because the forming day is
  dropped. 1W closes from Monday entries (completed week) average -0.09R
  (n=14). Tue-Fri entries (week still forming) average -0.01R (n=27). Open
  rows: Monday entries are at -1.27R across 6 rows, Tue-Fri at +1.44R across
  20. **So far the live book shows no penalty for entering on a forming
  week**, though the samples are small.
- **hc4-1 has 0 1W-break entries.** In practice the cell only arms on
  Fridays.

**Options.** (a) Leave it. (b) Arm 1W/3D only on completed candles. (c) Freeze
the entry on the first day a plan arms. (d) Scale the volume test by how much
of the candle has formed.

**Recommendation: no change mid-cycle.** Publish an "is the trigger candle
complete?" field on 1W/3D plans and in the backtest trades. That is a label,
not a rule, so it is safe mid-cycle, and it lets the question be measured.
PR-5 decides (b) on the replay. Do (d) at hc4-2 if PR-5 shows the 1W-break cell
behaving differently once volume is scaled.

**What would change it.** PR-5: completed-candle triggers beat forming ones
by +0.10R a trade or more, over 200 or more trades in each group.

**Replay results (pending the decision_replay run).** Split 1W/3D trades by
whether the trigger candle was complete. Run a variant that arms on completed
candles only, and one with the volume test scaled.

---

## #145 - Confluence counts B+ and WATCH rows

**What it is.** A VIVEK row counts as a confluence leg whatever its grade,
including B+ and WATCH rows that haven't triggered.

**Evidence.** 669 of the 1,688 graded alignment rows (40%) have a B+ (600)
or WATCH (69) VIVEK leg, as do 29 of the 77 live alignments. Signed 20-session
returns, all rows: A+ +0.20% (233), A -0.98% (216), **B+ +0.75% (270)**, WATCH
-0.03% (21). Longs only, first sighting: A+ -3.68% (82), A -2.91% (87), B+
-2.75% (113).

**What it says.** B+ legs do no worse than A+ legs. Removing them would shrink
the evidence without improving it.

**Recommendation: keep counting them.** From this batch every alignment
records the VIVEK grade at alert time (#139), so the split can be read on
any day. No trades are affected: the bot never
reads confluence.

**What would change it.** At 20 sessions, B+ legs end up clearly behind A+
on 200 or more rows each.

**Replay results (pending the decision_replay run).** Not a replay question.

---

## #148 - The "W+H4 confluence" point

**What it is.** One scoring point is meant for "the weekly and the daily
200-SMA are both near the price". The code only checks that the two averages
are near *each other*, and both can be far from the price.

**Evidence (today's scans).** 49 rows score the point. In 29 of them one of
the two averages is more than 4% from the price, and in 9 both are. On 9 rows
the point decides the grade: 7 are A+ at exactly 8 (DEV, WERN, DNLI and STNE
long; ACF, AGIO and SAIA short), and 2 are A at exactly 6 (DXI and LF1, both
short). The bot takes A as well as A+, so the point only changes what the bot
can take at the A/B+ line (a score of 6). **Today that is 0 long rows.**

**Options.** Fix it now, fix it at hc4-2, or leave it.

**Recommendation: fix it at hc4-2.** It is a bug, but today it costs the bot
nothing, so there is no reason to break the cycle for it.

**What would change it.** A long row the bot would take sitting at score 6
because of the point. The fix would then still wait for hc4-2, but it moves
to the top of the list.

**Replay results (pending the decision_replay run).** Variant: the point
requires both averages within 4% of the price. Report the grade changes and
their R.

---

## #152 - Break entries fill above the planned price

**What it is.** A break plan's entry is the level that was broken. But the
trigger candle has already closed above it, so the real fill is higher, and
the plan's R:R overstates what you actually get.

**Evidence.**

- **Live:** 8 break fills. The median fill was **3.96% above the plan entry**
  (the most was 6.7%).
- **WBC** filled at $38.36 with TP1 at $38.46, only 0.03R away. It hit TP1 at
  once, the stop moved to breakeven, and it closed at -0.06R.
- **Archive (40 ASX names):** 40% of 1D break arms with a plan R:R of 1.5 or
  more are below 1.5 at the trigger close. 15% close at or above TP1 and are
  still marked armed.
- **hc4-1:** 2 open 1D breaks (CVLT and ZS) and no 1W breaks.

**Options.** (a) Re-measure R:R and TP1 from the actual fill, and skip the
trade if R:R is below 1.5 or the fill is past TP1. (b) Disarm plans whose
close is already past TP1. (c) Leave it.

**Recommendation: (a), at hc4-2.** It only tightens, and affects few trades.

**What would change it.** Break cells becoming a large share of entries
would make this more urgent.

**Replay results (pending the decision_replay run).** Variant: re-check R:R
and TP1 at the fill. Report how many takes it refuses and their R.

---

# Reports

## #32 - The 28-day time stop

**Live.** 16 time-stop exits: **+2.55R**, 8 of them winners, averaging
+0.16R. On 4 Sep, P11 recorded +2.14R over 11. The time stop is still the
rules' only positive exit.

**What happened after (8 ASX exits the archive covers).** In the next 28
sessions (19 for the September exits), 3 went on to touch TP1 and none
touched the original stop. At the end of that window they averaged **+0.36R**,
against the +0.12R the time stop took. KLS touched TP1 the next day but ended
at -0.66R. Eight trades suggest the stop might cut slightly early. They don't
show it is wrong.

**Parity replays (with the time stop).** Time exits are about two-thirds of
all exits and average +0.04R, +0.04R and +0.08R (in-sample, out-of-sample, C3). In the
in-sample test of hold lengths, 28 days was best: -0.033R a trade, against
-0.055R at 42 days, -0.059R at 56 and -0.061R with no time stop.

**The 10-year replay has no time stop.** Its trades are held a median of 151
days, so it can't answer this question (see #34).

**Verdict: keep 28 days.** P11 stands. PR-7 runs 21 days, 42 days and no
time stop under the hc4-1 rules.

## #33 - Trail and target readout (P12, due at 30 rules closes; now 40)

| P12 question | Answer |
|---|---|
| (a) What does taking 25% at TP1 leave on the table? | 4 rules closes hit TP1 (WBC, IGL, HM1, GLBE). On average they peaked at +0.72R and **realised 0.00R**. All four gave the rest back to the breakeven stop. |
| (b) How often does a winner turn into a scratch (peak +1R or more, exit +0.2R or less)? | 4 of the 40 peaked at +1R or more. **One** (IGL: peak +1.36R, exit 0.00R) became a scratch. KHC (+1.11R), BTC (+1.23R) and VVA (+0.29R) were time exits. |
| (c) How often does moving the stop to breakeven save money? | 3 of the 4 are ASX and can be checked. **WBC and IGL fell through their original stop within 3-4 sessions of the breakeven exit** (12 Aug and 1 Sep), so the move saved about 1R each. HM1 drifted to -0.65R over 24 sessions without touching it. That is 2 clear saves out of 3. |

TP1 sits a median 1.03R from entry (10th percentile 0.68R). Only 7 of 172
rows had a TP1 closer than 0.5R. WBC's was 0.03R, but that is the
break-fill problem (#152), not the ladder. 6 open rows are past TP1 and
protected at breakeven.

**Verdict: nothing to tune.** Four TP1 trades is too few to judge the ladder,
and the breakeven move is earning its keep. Read again at 20 TP1 hits.

## #34 - Live drawdowns vs the backtest (report only)

**Live.** 29 closes went to -0.5R or worse at some point, and **none of them
won** (20 stops, 8 hand closes, 1 time stop). **Backtest** (10-year,
hc4-1-style): 310 of 489 trades went to -0.5R or worse, and **75 (24%) still
won**.

Why they disagree, in order of size:

1. **The 10-year backtest has no time stop.** 74 of those 75 winners were held
   more than 28 days, a median of **395 days**. The live bot would have
   closed most of them at 28 days, before they recovered. Parity replays that
   do include the time stop show 13-20% of deep-drawdown trades still winning,
   mostly as small positive time exits (in-sample 20 of 101, out-of-sample 21
   of 119, C3 19 of 143).
2. **Hand closes cut the recoveries short.** 8 of the 29 were closed by hand
   at between -0.31R and -0.88R, before they could either recover or stop
   out.
3. **The recoveries are still open.** A trade that dips and comes back takes
   longer, so it is still in the book. 14 open rows have been at -0.5R or
   worse, and 2 of them are now positive. Closed rows over-represent the fast
   losers.
4. **Different measurement.** Live MAE is the worst price seen at a scan, a
   few snapshots a day. The backtest uses each bar's low, so the same price
   path reads deeper in the backtest.

Even against parity, live is worse than history would suggest. If about 17%
of deep-drawdown trades should win, 0 out of 21 rules closes would happen
about 2% of the time. Part of that is the market: A+ longs lost about 3.2% in
20 sessions across all markets.

**Verdict: don't tighten stops on this.** The comparison mostly measured the
missing time stop. The decision_replay, with the time stop on, is the fair
comparison.

## #35 - Review flags

The flag marks a plan when a full stop-out would cost 7.5% or more of the
$4,500 daily loss guard ($337.50, which is a stop about 13.5% wide on
$2,500).

| | Flagged | Not flagged | Before flags existed |
|---|---|---|---|
| Closed rows | 46: -8.24R (avg -0.18R) | 30: -4.05R (avg -0.135R) | 36: -2.87R |
| Median stop width | 19% | 10% | 15% |
| Closed P&L, at the size held | **-$5,705** | -$95 | +$1,334 |
| Open rows | **32 of 60 (53%)**, $14,639 at risk | 28, $6,334 at risk | - |
| hc4-1 entries | 29 of 58 (50%) | 29 | - |

**What it says.** The flag doesn't predict worse R; flagged and unflagged
trades lose about the same per trade. What it does predict is bigger dollar
swings: about twice the risk per trade, and 70% of the open book's dollars at
risk. It was built to ask "should Claude take this, or should I?" From today
you don't close by hand, so nobody acts on it.

**Verdict: no change for hc4-1.** It is a label, and it describes size
accurately. If amber on half the rows is just noise to you, the clean option
is to retire it at hc4-2. That would be a display-only change.

## #36 - High-conviction 20-session checkpoint (~20 Oct)

**The test (PR-6).** Take A+ long roster rows from Mon 21 Sep, when the
four-cell High-conviction rule started. Keep the first sighting per name.
Compare the 20-session return of High-conviction names against the other A+
names.

| Horizon | High conviction | Other A+ |
|---|---|---|
| 5 sessions | -0.92% (n=131, SE 0.65) | -1.64% (n=290, SE 0.36) |
| 10 sessions | -2.01% (n=87, SE 1.12) | -1.97% (n=200, SE 0.58) |
| 20 sessions | 1 crypto name | 1 crypto name |

No difference so far. **The first 20-session results for stocks land on Tue
20 Oct**: 21 Sep plus 20 ASX sessions is the Mon 19 Oct close, recorded the
next morning. The first real read is **Tue 27 Oct**, when more than 40 HC
names will have matured. The badge is display-only. But the bot's cells *are*
the HC cells, so a bad result here is also an early signal for PR-0 to PR-3.

## #39 - Breadth (P15): closed

P15 proposed recording each market's breadth (the share of stocks above their
200-day average) on every entry, to test whether entries in stretched markets
do worse. The breadth engine was removed on 20 Sep at your request, and
ledger rows since 19 Sep carry no breadth. The stamps that do exist (20 Aug to
18 Sep) cover one narrow stretch (ASX 47-53%, NASDAQ 57-67%), which is too
narrow to test anything. The last read: NASDAQ A+ longs after 20 sessions,
split into breadth thirds, returned -2.86%, -3.93% and -4.69% from low to
high. That is the direction P15 expected, but within noise (SE about 1.0-1.4pp
each).

**Verdict: close P15.** If you want it back, the minimum is a single number
per market per scan (the share above the 200-SMA), recorded on new book rows,
with no page.

---

# hc4-2 proposal (2 Nov 2026)

## Why now

Two of the live checkpoints frozen on 14 Oct have been read, and both
tripped:

- **PR-0, the whole cycle.** Read Wed 28 Oct at 41 rules closes: **-0.271R**
  a trade, against a line of -0.25R. The response written down on 14 Oct is
  that you review the whole rule set before anything else changes. This
  section is that review.
- **PR-1, 3D reclaim.** Read Tue 27 Oct at 21 closes: **-0.433R** a trade,
  against a line of -0.30R. The response is to drop 3D reclaim from the entry
  cells, for new entries only.

The other two live checkpoints have not tripped. **PR-2** (ASX vs NASDAQ) was
read on Fri 30 Oct: the ASX averaged -0.399R against NASDAQ's -0.215R. That
gap of 0.18R is short of the 0.30R the line needs, so PR-2 holds for its
second read at 30 ASX closes (17 so far). **PR-3** (A vs A+) is not due yet:
12 of 15 A closes.

Of the checkpoints decided off the book, one has been read. **PR-6** (the
High-conviction badge) was due Tue 27 Oct. Over 20 sessions, High-conviction
names averaged **-6.58%** (83 names) and the other A+ longs **-2.49%** (186).
High conviction did 4.1 points worse, past the 1.0-point line, so the register
says demote the badge to a plain tag. The rest are still waiting:

- **PR-8:** Ignition's forward test has 2 trades of the 30 it needs (both in
  crypto).
- **PR-5:** the "trigger candle complete?" label it needs has not been built.
- **PR-4 and PR-7:** the 14 Oct replay passed neither (weekly-only and the
  42 / 56-day / no time stops all did worse than the live rules; 21 days was
  not run).

The journal now shows the live checkpoints on a strip in Claude's book card,
worked out the same way as `scripts/decision_pack.py`. (The 27 Oct PR-6
figures above count only 20-session returns stamped by 27 Oct. The decision
pack prints today's numbers, which are 116 against 252 names and a 1.7-point
gap, still past the line.)

**How to answer.** Reply with the numbers you approve, for example "approve 1,
2, 3, 4, 6, 7; reject 5". Everything approved lands on one day as the new
cycle **hc4-2**, with its own tag. Open positions keep their hc4-1 tag and run
to their exits under the rules they were opened with, and PR-2 and PR-3 keep
reading hc4-1's closes as they come in. Nothing below is live until you
approve it.

## The review PR-0 asks for

hc4-1's rules closes (48 of them; there have been no hand closes since 14 Oct):

| Cut | Closes | Avg R | Total R | Won |
|---|---|---|---|---|
| All of hc4-1 | 48 | -0.279R | -13.41R | 35% |
| 3D reclaim | 30 | -0.359R | -10.78R | 30% |
| 1W reclaim | 17 | -0.163R | -2.78R | 41% |
| 1D break | 1 | +0.144R | +0.14R | 100% |
| 1W break | 0 | - | - | - |
| ASX | 17 | -0.398R | -6.76R | 35% |
| NASDAQ | 31 | -0.215R | -6.65R | 35% |
| Crypto | 0 | - | - | - |
| Graded A | 12 | -0.075R | -0.90R | 42% |
| Graded A+ | 36 | -0.348R | -12.51R | 33% |

The 60 open positions are **+10.3R** unrealised (ASX +4.04R, NASDAQ +7.00R,
crypto -0.70R). 40 of them are 3D reclaims, at +8.23R between them.

What the review finds:

1. **Most of the loss is one cell.** 3D reclaim is 30 of the 48 closes and
   -10.78R of the -13.41R. The other 18 closes average -0.15R.
2. **The stops carry the loss, not the time stop.** Across every cycle, the
   rules' 28 stop exits total -32.64R. The 57 time stops total +1.67R and the
   5 trail exits +1.15R. Of the 54 closes that ever went to -0.5R or worse,
   3 ended as winners. Most of these trades were wrong from entry. They did
   not give back profits.
3. **Some of the loss is the market, not the rules.** Every A+ long did badly
   in this window, taken or not. Over 20 sessions the A+ long rosters averaged
   -4.5% on the ASX (367 names) and -3.8% on NASDAQ (404). Almost every hc4-1
   row was opened in the same few weeks, so this sample can't separate the
   rules from the period.
4. **The edge was always going to be thin.** The 14 Oct replay of these exact
   rules made +0.058R a trade (+0.104R with stops filled at the stop), with
   51.6% winners. An edge that size has losing months even when it is real.
5. **The High-conviction label is not earning its name** (PR-6 above). The
   bot's cells are the High-conviction cells, so this is the same warning
   from a second source.

**Recommendation.** Make the targeted changes below rather than pause the
bot. A pause would stop the measurement as well, and nothing here says the 1W
cells are broken: 1W reclaim is -0.16R on 17 closes, which is within noise of
zero. Then write hc4-2's own checkpoints before it starts (item 7).

## The changes

| # | Change | Trades affected | Recommendation |
|---|---|---|---|
| 1 | Stop opening 3D reclaims (PR-1) | yes: 3D reclaims were 70 of hc4-1's 108 entries | Approve, unless the replay veto applies |
| 2 | Re-check R:R and TP1 at a break's actual fill (#152) | a few; only tightens | Approve |
| 3 | The 14 Oct pack's other hc4-2 fixes (#7, #12, #13/#143, #148) | a few | Approve |
| 4 | Record every position's best R at day 14 (report only) | none | Approve |
| 5 | Keep slots free for crypto | some, in future | Not yet: count first |
| 6 | Demote the High-conviction badge (PR-6) | none (display) | Approve |
| 7 | Write hc4-2's checkpoints before it starts | none | Approve |

### 1. Stop opening 3D reclaims (PR-1)

**What changes.** `VIVEK_BOT_ENTRY_CELLS` loses 3D reclaim, so new entries
walk 1W reclaim, 1W break and 1D break. The 40 open 3D reclaims run to their
exits.

**Evidence.**

- **Live:** read on 27 Oct at -0.433R over 21 closes; -0.359R over 30 today.
- **The 14 Oct replay:** hc4-1 without 3D reclaim made 0.0390R per
  slot-month, against the live rules' 0.0318R. That is better, but it failed
  the robustness gate, which needs it better in the ASX and NASDAQ separately
  and in both halves of the sample.
- **The older research replays** (A+ only, the w3-era cells, with the time
  stop; `data/research/`): stock 3D reclaims averaged -0.01R, -0.10R and
  -0.05R on trades that closed. Counting the trades still open when the data
  ran out (a few large runners), they averaged +0.11R, +0.12R and +0.08R.

**The replay veto decides this one.** Under the frozen rules, a live trip is
overruled when the decision replay shows the same cohort at +0.05R a trade or
better (stocks, with the time stop). That figure is in the 14 Oct replay's
report, which this session could not download. You can read it on the run's
Summary page: Actions, then Decision replay, then run #5 (14 Oct, 09:55 UTC),
the by-cell table, the 3D reclaim row for stocks. The report expires on Fri
13 Nov.

- **Below +0.05R:** drop the cell at hc4-2.
- **+0.05R or better:** the register says hold and read again at twice the
  closes, 40. If nothing stops out first, the 40th 3D-reclaim close lands
  around Thu 19 Nov. The register doesn't say which line that read uses, so
  you would need to choose before the read:
  - at PR-1's second-read line (-0.15R), the next 10 closes must average
    +0.48R or better to clear it;
  - at the line that tripped (-0.30R), they must average -0.12R or better.

  The 40 open 3D reclaims average +0.21R unrealised today, and the 10 oldest
  average +0.50R.

**The badge question this raises.** The four High-conviction cells are your
20 Sep ruling, and the bot trades the same four (21 Sep;
`tests/test_bot_alignment.py` pins the two lists equal). Dropping 3D reclaim
from the bot needs one more answer:

- (a) drop it from the badge as well, so the badge keeps meaning "the cells
  the bot trades"; or
- (b) keep the badge at four cells and let the bot trade three. The
  alignment test would then pin the bot's cells as a subset of the badge's.

Recommendation: (a). It also overlaps with item 6.

**Recommendation: approve, unless the replay's stock 3D-reclaim figure is
+0.05R or better.** If it is, the frozen rules hold the drop until the second
read.

### 2. Re-check R:R and TP1 at a break's actual fill (#152)

This is unchanged from the 14 Oct pack, where #152 was already recommended for
hc4-2. Re-measure R:R and TP1 from the actual fill price, and skip the trade
if R:R is below 1.5 or the fill is already past TP1. Live break fills have
landed a median 3.96% above the plan entry. With 3D reclaim gone (item 1), two
of the three remaining cells are breaks. The pack named a larger break share
as the thing that would make this more urgent. **Recommendation: approve.** It
only ever tightens.

### 3. The 14 Oct pack's other hc4-2 fixes

These were recommended for hc4-2 on 14 Oct and are unchanged. You can
approve them one at a time as 3a to 3d:

- **3a, #7:** grade the row on the plan the bot will actually trade. This can
  only add takes, and rarely.
- **3b, #12:** allow one position per company (FWONA and FWONK are the same
  company). This only tightens.
- **3c, #13 / #143:** map the ASX industry groups and NASDAQ's Yahoo sector
  names onto the 11 GICS sectors, and keep 6 per sector per market. Mostly
  this tightens.
- **3d, #148:** the "W+H4 confluence" scoring point must check both averages
  against the price. It is a bug, and it affected 0 bot trades on 14 Oct.

**Recommendation: approve all four.**

### 4. Record every position's best R at day 14 (report only)

**What it is.** The 14 Oct replay's best variant cut a trade at day 14 if it
had never reached +0.5R. That made 0.0535R per slot-month against 0.0318R,
the biggest gain of any variant, but it failed the robustness gate. In the
live book, 54 closes went to -0.5R or worse at some point and only 3 won. The
older research replays, measured per trade rather than per slot, move both
ways (-0.087R to -0.062R in one sample, +0.002R to -0.010R in the other).

**What changes.** Nothing about trading. On the first scan at or after day 14,
each open position records its best R so far and its R at that moment. The
decision pack then prints what the cut would have done to each closed hc4-2
trade beside what the rules actually did. This touches the paper book's
writer (`scanner/broker/vivek_run.py`), not the rules (`vivek_bot.py`).

**Recommendation: approve.** It turns the replay's best idea into live
evidence without changing a single trade. Actually cutting trades would be a
later decision, with its own checkpoint.

### 5. Keep slots free for crypto

**What it is.** The book has been full (60 of 60) since at least 14 Oct, with
3 crypto positions, because stock setups take the slots first.

**Evidence, both ways.**

- **For:** the 10-year long-only backtest of these cells (no time stop) has
  crypto at +0.63R a trade over 115 trades. Live crypto closes are +0.75R a
  trade over 8 closes, but only 6 of those were closed by the rules, at -0.02R.
- **Against:** the 5-year replay had crypto at -0.13R (58 trades). Supply is
  also thin. After the $3M liquidity floor (your ruling: "Keep"), today's
  crypto scan has 20 rows and 2 setups the bot could take (BAT, a 3D reclaim,
  and GT, a 1W reclaim). With 3D reclaim gone that would be one.

**Options.** (a) Keep a few of the 60 slots (say 5) for crypto. (b) Leave it.
(c) Count first: record every crypto setup refused because the book was full,
report only, and decide at hc4-2's first checkpoint.

**Recommendation: (c).** The case rests on one backtest and 6 live rules
closes, and the floor already keeps supply small. A count shows whether the
cap is really what keeps crypto out.

### 6. Demote the High-conviction badge (PR-6)

PR-6 tripped at its 27 Oct read (see "Why now"). The register's response is
to demote the gold "🎯 High conviction" badge to a plain tag, for example
"Bot cell", in the same place. This is a display change only. Since 2 Nov the
badge and the expanded row also show each cell's live record ("3D reclaim ·
hc4-1 -0.36R · n=30"), and that would stay on the plain tag. **Recommendation:
approve.**

### 7. Write hc4-2's checkpoints before it starts

hc4-2 gets its own frozen register, written before its first entry, the way
PR-0 to PR-8 were. A first draft:

- the whole cycle, read at 40 rules closes; trips at -0.25R or worse;
- each cell, read at 20 rules closes; trips at -0.30R or worse;
- ASX vs NASDAQ and A vs A+, carried over from PR-2 and PR-3;
- the day-14 what-if from item 4, read at 40 closes. A cut is proposed only if
  it beats the rules by +0.05R a trade or more, in the ASX and NASDAQ
  separately.

The lines go into `scripts/decision_pack.py` and this doc together, pinned by
the same test. **Recommendation: approve.** The exact lines come to you for
sign-off with the hc4-2 change itself.

## When you approve

Everything you approve goes into one pull request, merged on a weekday before
the ASX session opens, so no rule changes mid-session. `VIVEK_BOT_CYCLE_TAG`
becomes hc4-2 and `bot_rules.json` publishes the new cells. hc4-1's open
positions run to their exits. The journal's checkpoint strip keeps showing
hc4-1's reads.

## Approved, Mon 2 Nov: hc4-2 starts

You approved **2, 3, 4, 6 and 7** ("approve 2, 3, 4, 6, 7").

- **Item 1 is not approved.** The bot keeps all four cells, 3D reclaim
  included. The replay-veto figure is still unread (the 14 Oct replay's
  Summary page; the report expires Fri 13 Nov). hc4-2's own 3D-reclaim
  checkpoint (PR-12) now watches the cell.
- **Item 5 is not approved.** No crypto slots are kept free and no refusal
  count was added.

**What changed for new entries** (hc4-2 tag from the first scan after the
merge):

- **2, #152:** a break's R:R is measured again from its actual fill, and the
  entry is skipped when it is under 1.5 (skip code `fill_rr`). A fill at or
  past TP1 was already refused for every trigger by the journal's don't-chase
  guard. A refused fill frees its slot for the next row.
- **3a, #7:** a row is graded and headlined on the first armed plan in an
  entry cell, the one the bot walks to. Without one it falls back to the
  first armed plan, as before. The 10-year backtest grades the same way.
- **3b, #12:** one position per company. The issuer is the listing name
  before " - "; crypto is exempt. New skip code `dup_company`.
- **3c, #13 / #143:** the 6-per-sector cap counts the 11 GICS sectors in both
  markets (`VIVEK_BOT_SECTOR_GICS`). "Not Applic" and "Class Pend" are exempt
  from the cap, and the bot still excludes the funds behind them. The deck's
  SECTOR n/6 marker buckets the same way.
- **3d, #148:** the W+H4 point needs both the weekly and the daily 200-SMA
  within 4% of the price.
- **4:** each open position records its best R and its R on the first scan
  at or after day 14 (`d14`). This is report only. The decision pack prints
  the cut's what-if beside the rules' result.
- **6, PR-6:** the gold "🎯 High conviction" badge is now a plain "Bot cell"
  tag (deck row, deck filter and chart page). The Discord digest's wording is
  unchanged.
- **7:** the register below, frozen before hc4-2's first entry.

### hc4-2 register (frozen 2 Nov 2026)

Each live line is read once. Since 3 Nov (below) hc4-2's live lines read the
cycle's first n entries at their time-stop horizon, not the first n closes.
The replay veto applies as it does for hc4-1. PR-16 is read once at 40 closes.

| ID | Item | Measure | Read when | Read | Line | If it trips |
|---|---|---|---|---|---|---|
| PR-9 | hc4-2 | avg R of all hc4-2 entries at their horizon | n >= 40 | entry cohort at the time-stop horizon | trips at -0.25R or worse; passes at 0.00R or better; in between, read again at n >= 80 at -0.25R | owner review of the whole rule set before anything else changes |
| PR-10 | hc4-2 | avg R of hc4-2 1W-reclaim entries at their horizon | n >= 20 | entry cohort at the time-stop horizon | -0.30R or worse; if between -0.30R and 0, second read at n >= 40 with the line at -0.15R | drop 1W reclaim from the entry cells (new entries only) |
| PR-11 | hc4-2 | avg R of hc4-2 1W-break entries at their horizon | n >= 20 | entry cohort at the time-stop horizon | -0.30R or worse; if between -0.30R and 0, second read at n >= 40 with the line at -0.15R | drop 1W break from the entry cells (new entries only) |
| PR-12 | hc4-2 | avg R of hc4-2 3D-reclaim entries at their horizon | n >= 20 | entry cohort at the time-stop horizon | -0.30R or worse; if between -0.30R and 0, second read at n >= 40 with the line at -0.15R | drop 3D reclaim from the entry cells (new entries only) |
| PR-13 | hc4-2 | avg R of hc4-2 1D-break entries at their horizon | n >= 20 | entry cohort at the time-stop horizon | -0.30R or worse; if between -0.30R and 0, second read at n >= 40 with the line at -0.15R | drop 1D break from the entry cells (new entries only) |
| PR-14 | hc4-2 | avg R of hc4-2 ASX entries at their horizon vs NASDAQ entries up to the last of them | n >= 15 ASX entries; if it doesn't trip, second read at n >= 30 | entry cohort at the time-stop horizon | ASX at -0.30R or worse AND at least 0.30R below NASDAQ (same line at both reads) | stop new ASX entries; open ASX positions run to their exits |
| PR-15 | hc4-2 | avg R of hc4-2 A vs A+ entries at their horizon | n >= 15 A entries; if it doesn't trip, second read at n >= 30 | entry cohort at the time-stop horizon | A at -0.30R or worse AND at least 0.30R below A+ (same line at both reads) | bot back to A+ only |
| PR-16 | #4 | day-14 what-if vs the rules, per market, on hc4-2 rules closes | n >= 40 | close order (unchanged) | the cut (exit a pre-TP1 trade whose best R by day 14 is under +0.5R, at its day-14 R less costs) beats the rules by +0.05R/trade or more in the ASX and NASDAQ separately | propose the day-14 cut for the next cycle |

`scripts/decision_pack.py` (`PREREG`, `HC42`) and the journal's strip carry the
same lines, and `tests/test_decision_pack.py` /
`tests/test_checkpoint_mirror.py` pin all three together.

### Set 3 Nov 2026 (NEXT100 #5, owner-approved)

You approved both on 3 Nov ("Do it all please"). Each was written down before
the data it judges arrives.

- **PR-1's replay veto, and its re-read.** PR-1 tripped at its first read
  (20 closes, -0.433R over 21 on 27 Oct). The 3 Nov decision replay, on the
  hc4-2 code, has stock 3D reclaims at **+0.054R a trade over 689**, just
  over the veto's +0.05R line, so the veto applies: the trip **holds**. The
  register had not said what the re-read's line is; now it does. PR-1 is read
  once more at **40** hc4-1 3D-reclaim rules closes, against its own second
  line, **-0.15R**, and that read is **final**: TRIPPED or CLEAR, with no
  second veto. Until the 40th close the pack and the journal say HOLD and
  name the veto. (The replay figure is recorded on PR-1 itself, as data.)
- **hc4-2's lines are read by entry, not by close.** Read in close order, the
  quick losers land first: hc4-1's first 20 closes averaged -0.509R while
  its 108 entries stand near +0.07R. So PR-9 to PR-15 now read the line's
  **first n hc4-2 entries** (by entry date), each at its **time-stop
  horizon**: a trade the rules closed before then counts its realised R; a
  runner still open on its time-stop day counts the R the book stamps on it
  that day (`horizon`); a trade you closed by hand before its horizon leaves
  the cohort and the next entry takes its place. The read happens once, on
  the day the last of those n entries reaches its horizon. A line with a
  `versus` cohort also waits for every versus entry dated up to the cohort's
  last entry. The lines, the second reads and the veto are unchanged; hc4-1's
  lines (PR-0 to PR-8) keep the close-order read, and PR-16 is unchanged.

Beside every read the pack now also prints its standard error, the ISO weeks
its entries span, and the decision replay's figure for the same cohort in the
same weeks (NEXT100 #6) - whether a trip could be noise, and whether the
replay lost the same weeks. The lines themselves stay where they are.

### Read 16 and 20 Nov 2026: hc4-1's last reads

- **PR-1, 3D reclaim: tripped, and final.** Read once more on Mon 16 Nov at 42
  closes: **-0.264R** a trade, past the second line of -0.15R. There is no
  second veto. The response written down on 14 Oct is to drop 3D reclaim from
  the entry cells, for new entries only. **That is your call.** hc4-2 still
  opens them: 49 of its first 76 entries are 3D reclaims.
- **PR-2, ASX vs NASDAQ: clear.** Second read on Fri 20 Nov at 31 ASX closes:
  -0.235R, inside the -0.30R line.
- **PR-3, A vs A+: on hold for good.** Read on Mon 16 Nov at 15 A closes:
  -0.115R, inside the -0.30R line. Its second read needs 30 A closes and hc4-1
  can only ever have 27.

## Next-cycle candidates (written Tue 3 Nov; nothing here is live)

From the owner's "20 more" list (2 Nov), items 9-12. hc4-2 runs untouched to
its own checkpoints; anything approved here lands together at the hc4-2 ->
hc4-3 boundary, and which trades get taken stays your call. Each one has its
test written down before the evidence for it arrives: the decision replay now
runs it as a variant (or prints it beside the baseline), and its log carries
every table, so a session can read the figures after the artifact expires.

| ID | Change | Evidence on 3 Nov | What would have to be true before it goes to you |
|---|---|---|---|
| H1 (#9) | Record a stop the way a resting stop order fills: at the stop, or at the open when the bar gapped through it (today the book fills at the next hourly scan's price). | Live stops average -1.17R (28 stops), 0.16R past the stop each. On the 6 ASX stops with an archived bar, 0.90R of that was the overnight gap and 0.71R the scan's lag. The 14 Oct replay made +0.059R a trade at the worst print, +0.105R at a resting fill. | A recording rule, not a selection rule: no trade changes, the R booked on a stop does. The replay now prints R per slot-month at both fills; the question for you is only whether the paper book should model a resting stop. |
| H2 (#10) | Drop the 1W break cell. | The one cell that loses across all markets in the 10-year long-only replay: -0.22R a trade over 27 (-0.25R over 17 on stocks). Live: 1 rules close. | `V9_no_1w_break` passes the replay's gate: better R per slot-month overall, on the ASX and on NASDAQ, and in both halves. |
| H3 (#11) | Keep the 1D break cell on crypto only. | 10-year replay: stocks -0.05R a trade over 61, crypto +0.51R over 24. Live: 2 rules closes. | `V10_1d_break_crypto_only` passes the same gate (it changes only the stock markets, which the gate reads). |
| H4 (#12) | Settle in advance what a PR-16 trip means. | The 14 Oct replay's best variant was this cut (0.0328 -> 0.0532 R per slot-month) and it failed the gate. hc4-2 stamps every row at day 14 (report only). | Already settled by PR-16's own line: if the cut beats the rules by +0.05R a trade in the ASX and NASDAQ separately at 40 hc4-2 rules closes, it is proposed for the next cycle; if not, the idea is retired. Nothing else reopens it. |

Also measured, not proposed: a cut at -0.5R adverse (#5). Of hc4-1's 48 rules
closes, 26 reached -0.5R and 2 of those went on to win; booking all 26 at
-0.5R less costs would have made -8.87R instead of -13.41R (all cycles:
-15.07R instead of -29.82R), before the slippage a cut fills with (stops
average 0.16R). The replay runs it as `V11_cut_mae0.5`; the decision pack
prints the live what-if every day.

### What the 3 Nov replay said

The decision replay on the hc4-2 code: 5 years, 300 names a market, the live
scan's order within a day (Actions run 41551046515; every table is in its log).
The live rules made **+0.059R a trade over 1,251 trades** (+0.107R at a
resting stop), **0.0345R per slot-month** (0.0627 at a resting stop).

| Variant | R per slot-month | The gate (overall, ASX, NASDAQ, both halves) |
|---|---|---|
| V7 no ASX | 0.0345 -> 0.0437 | **PASS**, the first variant to pass it; the ASX's own figure is -0.0096 |
| V6 no 3D reclaim | -> 0.0420 | fail |
| V9 no 1W break (H2) | -> 0.0391 | fail; the cell is 2 of the 1,251 trades |
| V10 1D break on crypto only (H3) | -> 0.0376 | fail |
| V2 the day-14 cut, best under +0.5R (H4) | -> 0.0267 | fail, and now WORSE than the rules (it was the 14 Oct run's best) |
| V11 a cut at -0.5R adverse | -> 0.0175 | fail, the worst of all: it closes the trades that recover |

- **H1:** a resting stop nearly doubles R per slot-month (0.0345 -> 0.0627),
  by recording the same exits at the stop instead of at the scan's later
  price. Still your call whether the paper book should model one.
- **H2 and H3 failed the gate.** Neither is worth proposing; they stay here
  as a record, not as items.
- **H4:** on the hc4-2 code the day-14 cut loses to the rules. PR-16 still
  reads it live at 40 hc4-2 rules closes, unchanged.
- **The -0.5R cut:** the live what-if above (90 trades, one bad window) and
  the replay (1,381 trades, five years) disagree, and the replay is the
  larger sample: it says no.
- **The 3D-reclaim cohort the replay veto reads** (stocks, with the time
  stop): **+0.054R a trade over 689** (+0.113R at a resting stop), just over
  the +0.05R line, where the register says hold and read again at 40
  closes. This is the 3 Nov run on the hc4-2 code; the 14 Oct report that
  item 1 named is still unread and expires Fri 13 Nov.
- **Is the ranking any good?** On the 42 days a slot filled while another
  signal was refused for want of one, the taken averaged +0.086R (63) and the
  refused +0.059R (75). The bot's order picks slightly better, not worse.
- **Live vs replay, trade by trade (hc4-1):** on the 23 rules closes both
  took, the replay lost about what the live book lost (-13.80R against
  -14.81R; -12.69R at a resting stop), and the live entry cost 0.02R a trade
  against the replay's next-open fill. The hc4-1 loss was the window, not the
  execution. The live bot also took 46 trades the replay never took (it reads
  the forming bar intraday; the replay, completed bars); those stand at
  +8.85R, open ones at today's marks.
- **V7 (no ASX) is evidence, not an item.** Whether the ASX keeps its slots is
  your call; PR-14 reads the ASX live in hc4-2.

### The 3 Nov replay at live slots: PR-4 and PR-7

Later that day the replay ran again with the book's slots cut to the share of
the market it samples (15 open, 1 per sector), so a signal has to compete for a
slot the way it does live. The live rules made **-0.020R a trade over 396
trades**, no better than random days on the same names (P 0.40). R a trade,
with the number of trades:

| Rule | ASX | NASDAQ | R per slot-month | The gate |
|---|---|---|---|---|
| The live rules | -0.119 (110) | +0.010 (269) | -0.012 | |
| Weekly level only (PR-4) | +0.060 (88) | +0.107 (213) | +0.059 | PASS, twice |
| 42 days (PR-7) | -0.088 (76) | +0.070 (174) | +0.011 | fail, first half |
| No time stop (PR-7) | +0.109 (19) | +0.653 (53) | +0.067 | PASS, twice |

"Twice" means it passed again on a second sample with no name in common.

- **PR-4** asks for +0.05R a trade in both markets and in both halves. It is
  +0.18R ahead on the ASX and +0.10R on NASDAQ. By half the run prints R per
  slot-month only, and it is ahead in both.
- **PR-7** asks for +0.03R a trade in both markets. 42 days just clears it
  (+0.03R and +0.06R), but one resample in four shows no gain. No time stop
  clears it easily, on 74 trades in all. 21 days was not run.
- The 14 Oct replay passed neither. **Whether either now counts as tripped is
  your call.**

(Actions run 41723121676. `data/research/decision_replay/summary.json` is the
twin run of the same code, and its verdicts agree.)

---

## Your ruling, Tue 22 Dec: no trades on a day the market is shut

> "stop the bot trading on days the market's shut"

This is the one rule changed inside hc4-2, on your direct order rather than at
a checkpoint. It is written down here so any hc4-2 read can be split on it.

**What was happening.** The scans run every weekday. On a public holiday the
exchange is shut, so the price feed still shows the last session's closing
price, and the bot treated that as a live price. It bought at it, and it
booked stops, targets and time stops at it.

**What it did.** Thanksgiving, Thu 26 Nov (NASDAQ shut), is the one holiday
since 1 Sep on which the book traded:

| | Rows | At |
|---|---|---|
| Opened (hc4-2) | HSTM, WFRD, GLBE, GRFS | Wednesday's close: 26.61, 77.45, 38.01, 8.25 |
| Time-stopped (hc4-1) | TYRA +0.14R, DORM +0.32R, IMCR -0.46R, OCFC -0.01R | Wednesday's close |

HSTM, WFRD and GLBE were still open at the 21 Dec close; GRFS was stopped
on 10 Dec at -1.04R. The R shown is each trade's whole result, not what the
holiday cost. That was not measured in full: at Friday's close the four it
bought all stood above the price paid (HSTM 26.90, WFRD 80.63, GLBE 38.18,
GRFS 8.52, the book's own marks), OCFC opened on Friday at the 17.67 it was
time-stopped at, and the other three sales (TYRA, DORM, IMCR) were not
checked against Friday's prices. On Labor Day (Mon 7 Sep) the bot ran but
booked nothing. No ASX holiday has fallen since 1 Sep; the next are Fri 25
Dec and Mon 28 Dec.

**What changes.** On a full-day closure in the table
(`scanner.config.MARKET_HOLIDAYS`: the ASX and NASDAQ, to the end of 2027) the
bot opens nothing and books no stop, target, trail or time stop. The scan
still runs, and the book is still priced and saved, so the site and the
"is it alive" alarms behave as on any other day. The journal says when a
scan ran on a shut day, and so does the Discord digest (one line under its
header); the dashboard's deck does not say it yet.

- **Rows already booked on a shut day are kept as taken.** Nothing is edited
  or re-priced. The decision pack lists them under "Market holidays" and
  marks anything the bot itself booked after 22 Dec as a FAULT (your own
  emergency close is listed, never as a fault). The pack is run by hand
  (nothing runs it on a schedule), so that line is a check to read, not an
  alarm.
- **A time stop that falls on a shut day now fires at the next session.**
  For the rows open at the 21 Dec close: LFG (ASX) moves from Fri 25 Dec to
  Tue 29 Dec; HSTM, WFRD and GLBE (NASDAQ) from Fri 25 Dec to Mon 28 Dec;
  HBANP (NASDAQ) from Fri 1 Jan to Mon 4 Jan. The journal's countdown shows the new day and names the
  closure.
- **A stop that would have been hit on the holiday's stale price** is tested
  at the next session's real price instead, which can be better or worse.
- **Your emergency close still works on a shut day.** The rule holds the bot
  back, not you. The slot it frees is filled at the next session.
- **The checkpoints are untouched.** PR-9 to PR-15 read each entry at the day
  the engine itself stamps, which now waits for a session; the four
  Thanksgiving entries stay in their cohorts as taken.
- **The table has to be extended once a year.** The last closures listed are
  24 Dec 2027 (NASDAQ) and 28 Dec 2027 (ASX). From 45 days before the first
  of them (Tue 9 Nov 2027) the watchdog raises one red run saying so, and a
  second if the list is ever left to run out.

**Not covered, and yours to decide.**

1. **Half days.** The ASX closes at 14:10 Sydney on 24 and 31 Dec, and NASDAQ
   at 13:00 New York on Thu 24 Dec 2026 and on the Friday after Thanksgiving
   (next: 26 Nov 2027). On those afternoons the bot keeps booking
   until 16:15 local time, about two hours after the ASX's early close and
   three after NASDAQ's, at that day's closing price. (On an ordinary day
   that window is 15 minutes.) It is a real price from the same day, not a
   day-old one, so the recommendation is to leave it; the fix, if you want
   one, is a second table of early-close times. On the one half day so far,
   Fri 27 Nov, nothing was booked in the afternoon.
2. **A one-off closure.** An exchange sometimes shuts for a single day at
   short notice (the ASX on 22 Sep 2022, the US markets on 9 Jan 2025). No
   calendar lists such a day in advance, so the bot would trade it at the
   previous close unless the date is added by hand first. The fix that needs
   no person, "skip a market whose newest price bar is not today's", is a
   rule of its own. It is not on the next-cycle list above; if you want it
   there it goes in as H5, with its test written first (a count of the
   ordinary sessions it would have skipped: the replay cannot judge it,
   because stored history has no bar on a shut day).

**The dates were re-checked on 22 Dec** three ways: the ASX's closure rules
run against the stored ASX price history (every rule day since Aug 2021 was
a real no-trade day; the only other one was the one-off 22 Sep 2022), an
independent calendar library for both exchanges (the same 9 ASX and 13
NASDAQ days), and the exchanges' own notices as relayed by search. No date
is wrong or missing. The two that had been in doubt are settled: the ASX
trades on Mon 26 Apr 2027 (the Anzac Day Monday is a state holiday, in NSW
and some other states, not a national one; the ASX traded on the Monday
after Anzac Day in 2026 and in 2021) and is shut on Tue 28 Dec 2027 (as on
28 Dec 2021). The ASX's own
web page could not be opened from a cloud session, so one look at its 2027
calendar is still worth a minute before April.

## 22 Dec 2026, second ruling: "Do it all"

Viv was shown 21 open decisions with their numbers and answered "Do it all.
Keep bybit keys we need it for accurate findings", then three choices: the
trade-rule changes start a NEW cycle now (hc4-3), the NASDAQ Specs tab is
dropped, and the two untested ideas (a 7-day wait after a time stop; skip a
market whose newest bar is not today's) are replayed first and switched on
only if the numbers hold up. Half days stay ordinary sessions.

Shipped first, because none of it decides a bot trade:

- **Specs is ASX only.** The NASDAQ half listed nothing on 100 published
  nights. Its last empty file stays so the deck, chart and confluence readers
  still load.
- **The Specs 9-over-26 bonus is for a fresh cross** (inside 12 bars). It used
  to pay any name whose 9 sat above its 26. Specs grades can drop by this.
- **The holiday-list alarm repeats weekly** while it stays open.
- **The stale probe is quiet on a weekend or a shut day.**
- **Broker keys stay.** The documents now say what is set (a Bybit testnet
  key, an Alpaca paper pair, no live key).

**PhaseMap, ruleset 1.4.0** (one bump for all four; his spec, his yes):

- **HALT RISK** also tags a name with no trade at all on its newest 6 bars.
  Yahoo fills a suspension with flat zero-volume days, so 13 ASX names and
  two on NASDAQ went untagged.
- **A target price gaps clean over is reached** once a daily close sits
  beyond its far edge. Before, such a setup could never complete (21 targets
  on 15 live records).
- **The range ends with the setup.** A later sweep with no fresh quiet range
  takes the current 40-bar range, not one that ended weeks earlier (60 of 298
  checked targets).
- **A zone is always a band**: never at or under zero, never narrower than
  one published price step.
- **Card wording:** "closed through its first target zone", which is what the
  figure counts. The hit-rate sentence is silent until the next Sunday replay
  regenerates the statistics at 1.4.0. A trap cluster quoted as one price
  twice ("1.040–1.040") is text about resting orders, not a zone, and is
  unchanged.

**Cycle hc4-3, live from 22 Dec 2026.** hc4-2 ended the same day; its open
rows keep their tag and run to their exits. For NEW entries and the guards:

1. **No 3D reclaim.** PR-1's final read was -0.264R a trade over 42 rules
   closes against a -0.15R line. The bot trades three cells: 1W reclaim, 1W
   break, 1D break. The deck's Bot-cell tag and the Discord digest follow.
   A row is graded on its 1W or 1D cell plan, so some rows that were graded
   on a 3D reclaim now show the grade of their first armed plan.
2. **No preferred lines, notes, warrants or listed investment companies.**
   The book held HBANP, STRF twice, HM1 and NGI. Rows already taken stay.
3. **Crypto universe:** CHFAU (a franc peg) and the seven tokenised loan
   notes are out.
4. **A candle that has not opened yet is not a bar** (Coinbase could answer
   tomorrow's).
5. **The loss guard reads the last accepted price** for a position whose
   print was refused as a bad tick or split on that run. Before, a 10:1
   split read as a large session loss and could halt new entries.
6. **The kill switch keeps the book's mark** over a stock quote that is
   older than it.
7. **Half days** stay ordinary sessions.

**Switched on later the same day ("Switch on the skip rule for stale
markets"):** a stock market's in-session run with no price bar dated today
is treated as a shut market. The count, corrected the same night to the
bot's own trading window: across 1,066 in-session scans on 178 ordinary
sessions (ASX 496 over 90 days, NASDAQ 570 over 88, Aug to Dec 2026) it would
have skipped one, the ASX at 10:18 on Fri 25 Sep, before any share had
traded, and nothing was booked on that scan. On every shut day in that
history (weekends, Labor Day, Thanksgiving) every scan had no bar for the
day. This covers a one-off closure that no calendar lists. A price feed that
stops sending today's bar looks the same to the bot, so each skip is counted
on the book and becomes an alarm if it lasts: a warning after 1 hour of that
market's session, a red run after 3.

Not in: a 7-day wait after a time stop. It was replayed the same day (V12)
and did nothing, so it is not proposed (the figures are below).

hc4-2's lines are not read early: five of them have every entry in and are
read on their dates (the correction below). hc4-3 has no pre-registered
lines yet; draft lines are below for his ruling, and they are frozen before
any hc4-3 row closes.

The replay's 3D-reclaim variants are read the other way round from here
(`V6_with_3d_reclaim`, `V8_3d_reclaim_off_asx_only`): they put the cell back.

### What the 22 Dec replay said (hc4-3 code)

The decision replay on today's code: 5 years, 300 names a market (200 crypto),
books run at live slot pressure (Actions run 51006490474; every table is in
its log, and `data/research/decision_replay/summary.json` is now this run).

- **Today's rules lost in it.** 346 trades, **-0.100R a trade** (-0.069R at a
  resting stop), -0.075R per slot-month, 90% band -0.143 to -0.023. Random
  entry days on the same names did better (-0.018R); the share of random
  books that matched or beat the real one was 100%.
- **The weekly reclaim, the one setup hc4-3 really trades:** 300 trades at
  -0.092R. With no slot cap: 602 signals at -0.026R.
- **The 7-day wait after a time stop does nothing.** V12: -0.0754 to -0.0749R
  per slot-month, fail, band -0.041 to +0.039. It is not proposed.
- **Putting the 3D reclaim back scored better.** V6 (all markets): -0.008R per
  slot-month, PASS and repeated on a second set of names. V8 (NASDAQ and
  crypto only): +0.007, PASS and repeated; its 3D reclaims made +0.238R over
  95 trades. Even so the best book is about break-even: +0.015R a trade over
  310.
- **No time stop** made +0.266R a trade over 75 trades but did not repeat on
  the second set of names.
- **Listed products were still in this draw.** It drew 26 NASDAQ names the bot
  refuses since hc4-3 (21 had prices). None of the 346 trades is in one, so the
  figures for today's rules stand; the committed summary lists only those
  trades, so the variants and the no-slot-cap rows were not checked. The next
  run leaves such names out and its header says how many.

**Why none of this can carry a rule decision yet.** The replay draws 300
names a market, and each run draws different ones: this run and the 3 Nov run
share 33 names and 15 trades. On those 15 trades the two runs agree to the
last decimal, so the code is steady. The answers are not:

| Setup | 3 Nov draw | 22 Dec draw |
|---|---|---|
| 1W reclaim, every signal (no slot cap) | +0.053R over 505 | -0.026R over 602 |
| 1W reclaim, in the slot-limited book | +0.106R over 203 | -0.092R over 300 |
| 3D reclaim, every signal (no slot cap) | +0.065R over 798 | not traded |
| 3D reclaim, in the slot-limited book | -0.139R over 185 | +0.116R over 130 (V6) |

The weekly reclaim changed sign between the two draws, and so did the 3D
reclaim inside the slot-limited book. Part of the gap is which names were
drawn; part is which trades win a contested slot once 3D reclaims stop
competing for it. Either way a 300-name sample moves the answer by more than
the edge being looked for (about 0.05R to 0.10R).

**On the 3D reclaim, plainly:** the replay has leaned its way in three of
its four views, and live it lost -0.264R a trade over 42 rules closes, which
is what the register's final read acted on. On the trades both saw, the
replay lost what live lost. So the live loss is real for those weeks; what
is not known is whether those weeks were typical. That is a question for the
next cycle's pack, not a reason to change hc4-3 mid-cycle.

**What its weekly trades stood on.** 305 of the 346 trades were weekly setups.
A replay reads each name from its first downloaded price, so for the first 200
weeks every "200-week average" is shorter than that, however old the company.
The live scan reads five years back from every day and mostly does not have
that gap. Worked out from the committed `summary.json` and `inputs.json`:

| Weekly setups, by what the level stood on | Trades | Average R | R per slot-month | Entries |
|---|---|---|---|---|
| a full 200 weeks | 54 | -0.100 | -0.108 | 16 Oct 2025 to 3 Dec 2026 |
| short, because the download starts in Dec 2021 | 244 | -0.086 | -0.062 | 8 Feb 2023 to 23 Sep 2025 |
| short, because the name is young | 7 | -0.319 | -0.360 | 5 Dec 2023 to 22 Nov 2026 |

Four in five of its weekly trades were judged on an average the live scan would
mostly not have used. Both big groups lost about the same, so this does not
explain the loss. It does mean the weekly reclaim has hardly been tested yet as
it is really traded. The report now prints this table on every run. The
full-size run is better read on ten years of prices than five (his call; about
2.6 times the computing).

**In the grid for the next replay: V13 to V17** (simulation only, nothing here
is live):

| Variant | The question it answers | Where the live rule stands |
|---|---|---|
| `V13_exit_all_day14` | Is it better to sell everything on day 14, before or after the first target? | The time stop acts only before TP1, after more than 28 days; a runner is left to its stop and targets. The day-14 stamp (PR-16) is report only. |
| `V14_min_rr_every_fill` | Should every setup, not only a break, be refused when its fill leaves under 1.5 reward to risk? | Breaks only (`VIVEK_BOT_FILL_RECHECK_TRIGGERS`). Six open trades sat under 1.5 at their fill on 22 Dec: five are 3D reclaims, which hc4-3 no longer opens, and one (MMSI, 0.81) is a weekly reclaim, which it does. |
| `V15_full_history_level` | Should a plan be refused when its level stands on fewer than 200 of its own bars? | No. The scan's `sma_proxy` flag is never used to refuse a trade. |
| `V16_half_at_tp1` | Bank half at the first target (50/25/15) rather than a quarter? | 25/50/15 at the three targets, 10% runs on. |
| `V17_stop_holds_to_tp2` | Leave the stop where the entry set it until the second target? | Break-even at TP1, the TP1 price at TP2. |

V13, V16 and V17 change how a trade is sold, so read their 90% band; the placebo
column is built for entry filters (and since 23 Dec it says so itself where it has
nothing to say). The grid now tries 23 variants, so some will
pass by luck: only a pass that repeats counts, on other names or, when the run
holds every name, in both halves of the list. V15's verdict mixes its rule with
the calendar: what it would refuse live is the "name is young" row above. The
replay buys at the next session's open, so it cannot say what a fill booked in
the 15 minutes after the bell is worth, nor a fill on a day the name did not
trade: it never makes either. It has one bar a day, so it cannot compare the
open with the first scan's price.

**The next step that would settle it** (run on his yes on 23 Dec; the last section
of this pack has the answer) is the same replay over every listed
name instead of a sample (about 3,150 names; about 25 minutes on the free
runners over five years by the last run's speed, about an hour over ten; under
an hour and about two and a half at the older, slower figure). The button is
ready: Actions, Full replay, Run workflow. It is the first item of the game
plan's phase 4 and waits for his go. Until it has run, no replay figure should move a rule.

### hc4-2's lines keep their dates (a correction, 22 Dec)

The note above said hc4-2's lines "stopped short of their counts". That was
wrong for five of them. They read the first n hc4-2 ENTRIES at their day-29
horizon, those entries are all in the book, and the pack reads each line once
on its date whether or not the cycle has ended:

- PR-9 (all, 40 entries), PR-14 (ASX, 15) and PR-15 (grade A, 15): the last
  entry reaches its horizon on 24 Dec 2026.
- PR-10 (1W reclaim, 20): 30 Dec 2026.
- PR-12 (3D reclaim, 40): 11 Jan 2027. Its first read on 22 Dec was -0.162R
  over 20, HOLD.
- PR-11 (1W break) and PR-13 (1D break) got 0 of their 20 entries and cannot
  be read. PR-16 (the day-14 shadow) stands at 29 of 40 rules closes.

### Proposed for hc4-3: checkpoint lines (FROZEN 24 Dec 2026, for hc4-4)

**He said yes on 24 Dec (his number 18), with the tighter go line: line E
clears 2.5 standard errors, not 1.645.** The five lines are now PR-17 to
PR-21 in "hc4-4 register (frozen 24 Dec 2026)" below, and they read hc4-4,
not hc4-3. The draft and its reasoning are kept here as they were written.

Drafted 22 Dec from the research review; nothing below was in the register,
the pack or the journal until he said yes. Every line reads hc4-3 ENTRIES at
their day-29 horizon, as PR-9 does, with the error taken from entry weeks.

| Draft line | Reads | First read | Trips at | Second read |
|---|---|---|---|---|
| A, the cycle | every hc4-3 entry | 40 entries | -0.25R or worse | 80 entries at -0.15R |
| B, the weekly reclaim | 1W reclaim entries | 30 entries | -0.30R or worse | 60 entries at -0.15R |
| C, the two break setups | 1W break + 1D break, pooled | 15 entries, or 31 Mar 2027 if sooner | -0.30R or worse | under 10 entries by then reads "cannot be read live, decide from the replay" |
| D, ASX against NASDAQ | as PR-14, paired by entry week | 15 ASX entries | ASX 0.30R or more behind | none |
| E, the GO line | every hc4-3 entry | 150 entries over 20 or more entry weeks | PASS when the average R, less 1.645 standard errors, is above 0 at the book's own fills and no market with 40 or more entries is under -0.10R | not passed by 300 entries: the rule set is replaced, not tuned |

What the numbers behind it say (187 hc4-1 and hc4-2 entries, one trade's R
varies by about 0.71R): at 40 entries a truly losing system (-0.10R) trips
line A only about 1 time in 8, and reads at or above zero about 1 time in 4.
A truly good one (+0.10R) clears line E 42% of the time at 150 entries and
81% at 450. At hc4-3's rate of about 5 entries a week, 150 entries is over
half a year. The live book alone is a slow judge; that is the case for
settling the replay first.

**Those chances were too kind (corrected 23 Dec).** They treat every trade as
its own throw of the dice. In the full replay the trades of one stretch win and
lose together, so the average of 40 trades in a row swings more than twice as
wide (0.30R, not 0.13R). Reworked on the replay's own trades, stitched together
in stretches of 120:

- **Line A** trips 24% of the time on a losing system (-0.10R), 16% on a harmless
  one (0R) and 10% on a good one (+0.10R). It stops a bad one a little more often
  than a good one, and no more than that.
- **Line E as drafted would wave a worthless system through about one time in
  six**, not one in twenty, at 150 entries or at 450. To make it one in twenty it
  has to clear 2.5 standard errors, not 1.645. A truly good system (+0.10R) then
  passes 23% of the time at 150 entries, 37% at 450 and 47% at 900, which is
  about three years.

If he freezes the lines (his number 18), line E should read 2.5 errors.

### hc4-4 register (frozen 24 Dec 2026)

He approved the five lines above on 24 Dec ("Yes on all"), with line E at 2.5
standard errors. They were drafted for hc4-3 and moved to hc4-4 because hc4-3
ended on his order before it had entries to read. Frozen before hc4-4's first
entry. Nothing here changes a trade: the lines only read the book.

Every line reads hc4-4 ENTRIES at their day-29 horizon, as PR-9 does: the
line's first n entries by entry date, a rules close at its realised R, a
runner still open on its time-stop day at the R the book stamps that day, a
hand close before the horizon out of the count. Each is read once, on the day
the last of its entries gets there, never as a rolling number. The error
printed beside every read is the one taken from entry weeks (the trades of
one week win and lose together, so the weeks are the draws). hc4-4's lines
are never pooled with hc4-2's or hc4-3's.

| ID | Item | Measure | Read when | Read | Line | If it trips |
|---|---|---|---|---|---|---|
| PR-17 | hc4-4, line A | avg R of all hc4-4 entries at their horizon | n >= 40 | entry cohort at the time-stop horizon | trips at -0.25R or worse; if it does not trip, read again at n >= 80 with the line at -0.15R | owner review of the whole rule set before anything else changes |
| PR-18 | hc4-4, line B | avg R of hc4-4 1W-reclaim entries at their horizon | n >= 30 | entry cohort at the time-stop horizon | -0.30R or worse; if it does not trip, second read at n >= 60 with the line at -0.15R | drop 1W reclaim from the entry cells (new entries only) |
| PR-19 | hc4-4, line C | avg R of hc4-4 1W-break and 1D-break entries, pooled, at their horizon | n >= 15 entries, or the entries taken by 31 Mar 2027 if that comes sooner; no second read | entry cohort at the time-stop horizon | -0.30R or worse; under 10 entries by 31 Mar 2027 reads "cannot be read live, decide from the replay" | drop 1W break and 1D break from the entry cells (new entries only) |
| PR-20 | hc4-4, line D | avg R of hc4-4 ASX entries at their horizon vs the NASDAQ entries of the same entry weeks | n >= 15 ASX entries; no second read | entry cohort at the time-stop horizon, paired by entry week | ASX 0.30R or more behind NASDAQ (the gap alone; no line on the ASX average itself) | stop new ASX entries; open ASX positions run to their exits |
| PR-21 | hc4-4, line E, the GO line | avg R of all hc4-4 entries at their horizon, at the book's own fills | n >= 150 entries over 20 or more entry weeks; if it does not pass, once more at n >= 300 | entry cohort at the time-stop horizon | PASS when the average R, less 2.5 standard errors (taken from entry weeks), is above 0 and no market with 40 or more entries is under -0.10R | not passed by 300 entries: the rule set is replaced, not tuned |

How the two new shapes are read, so nobody has to decide it later:

- **PR-19 (line C).** If 15 break entries are in the book dated on or before
  31 Mar 2027, the read is those 15, on the day the last reaches its horizon
  (that day can fall after 31 Mar). If fewer than 15 are in by then, the read
  is the entries dated up to 31 Mar, once the last of them is at its horizon,
  provided there are 10 or more. Under 10 gives no verdict: the line reads
  "cannot be read live, decide from the replay" from 1 Apr 2027 (UTC date).
- **PR-20 (line D).** NASDAQ's side is every NASDAQ entry taken in the ISO
  weeks the 15 ASX entries were taken in, so both sides saw the same market.
  The read waits for those too. With no NASDAQ entry in those weeks it cannot
  trip.
- **PR-21 (line E).** Two reads at most. The first is the smallest count from
  150 up at which the entries span 20 entry weeks (so 150 entries taken in 18
  weeks wait for the 20th week). A pass needs all three: the average less 2.5
  errors above 0 (rounded to three places), 20 entry weeks, and no market with
  40 or more of those entries under -0.10R. Not passed, it holds for one final
  read at 300 entries. Not passed there: the rule set is replaced, not tuned.
  A pass is line E only; the go-live bar below still needs his other numbers.
- **PR-17 and PR-18** have no pass line: a first read that does not trip,
  however good, is read once more at the second count. That is the draft as
  written.
- The "If it trips" column for PR-17 to PR-20 was not in the draft table. It
  carries the responses the same lines had in hc4-2 (PR-9, PR-10, PR-11 and
  PR-13, PR-14).

`scripts/decision_pack.py` (`PREREG`) and the journal's strip carry the same
lines, `tests/test_decision_pack.py` / `tests/test_checkpoint_mirror.py` pin
all three together, and `tests/fixtures/checkpoint_cases.json` holds both
evaluators to the same answers on every shape above.

### Proposed: a go-live bar (NOT set, his ruling)

No document says what result would let real money in, or stop it. The draft:

1. **The evidence bar, per market:** line E passed for that market's own
   entries, AND the full-universe replay positive after real broker fees,
   above random entry days, in both halves of its history.
2. **The account:** his numbers. Starting capital in A$, and the size of one
   position.
3. **The pause:** the loss, in R and in dollars, that halts a live bot until
   he restarts it by hand.
4. **The shelf date:** the day a still-unproven system is put away rather
   than tuned again.

Today no market passes item 1.

**Item 1 needs a harder opponent (23 Dec).** "Above random entry days" proved too easy:
today's rules clear it, and still do no better than a share about as jumpy bought the
same day, or than an index fund. If he sets the bar (his number 19), the replay's half of
it should read: positive after real broker fees, ahead of a share about as jumpy bought
the same day, and ahead of an index fund held on the same days, in both halves.

---

*Regenerate the live-book figures with `python scripts/decision_pack.py`. It
is read-only and stdlib-only, and `tests/test_decision_pack.py` checks that the
register above matches its frozen thresholds.*

## 22 Dec 2026, overnight: the live changes were reviewed again

After the four rule changes of 22 Dec went live (hc4-3, the guard reading,
the no-bar rule, PhaseMap 1.4.0), four independent reviewers read them on
main and a second reviewer tried to knock down each finding. No wrong trade
was found and none is waiting to happen this week. What they did find is in
three groups.

### Fixed the same night (no trade rule moved)

- **The no-bar rule was silent.** A run it skipped left one log line; the
  book was still saved, so every "is it running" lamp stayed green. If the
  price feed ever stopped returning the day's bar on a real session, stops
  would have gone untested with nothing saying so. A skipped run is now
  recorded, the scan says so in words, and the watchdog raises
  `no_bar_<market>`: a warning after one session hour of skipping, a red run
  after three.
- **The rule was judged too early.** It looked at the scan's frames before
  the held names were re-fetched, so on a morning when the big download
  returned only yesterday's copies it threw away the live prices the
  re-fetch then got, and a held name through its stop would not have closed.
  It is now judged on the frames the run ends up with. This puts back, in
  that one corner, what the bot did before 22 Dec.
- **A price of zero is no price.** A 0 or not-a-number close on a held name
  was being treated as a refused print (valued at its last good mark, and
  accepted as real on the third run: a stop-out at 0). It is now an unpriced
  row, valued at its stop by the loss guard, as the guard's own rule says.
  Never seen in the data.
- **The count beside the switch was on the wrong window.** It is 1,066 scans
  inside the bot's own hours over 178 ordinary sessions, and the rule would
  have fired once: the ASX at 10:18 on Fri 25 Sep, before any name had
  traded. Nothing was booked on that scan, so the skip would have been
  right. Every weekend and listed-closure scan had no bar.
- **Wording.** The deck, the chart, the system page and the status sheet
  still described four cells and said a preferred share could get through.
- **The replay still traded listed products.** It now drops them when the
  live switch is on, so the replay and the bot follow one rulebook.

### Merged on his yes, Wed 23 Dec (PR 125)

- **A real late-session halving is booked as a share split.** The split
  check compares the last accepted mark with the close of the mark's own
  day. If the mark was taken at 2 pm and the stock really halved by the
  close, that looks like a 2-for-1 split: the row is restated (entry and
  stop halved, units doubled) and a loss of about 5R vanishes from the
  record and from the loss guards. It needs a move of more than 35% in the
  last two hours of a session that lands within 3% of a split ratio, and it
  has never happened in the book. The fix: call it a split only when the
  vendor's bar for that day no longer contains the mark (history was
  rewritten); if the stock really traded at the mark that day, the move is
  real. It changes what the book records in that case, so it waited for him.

### His rulings (nothing changed)

- **The product rule refuses two ordinary companies.** "Investments Limited"
  in the name catches Premier Investments (PMV, the retailer; the book has
  traded it) and NZ King Salmon (NZK). It also catches two NASDAQ asset
  managers' ordinary shares (PAX, VINP), which are a judgement call.
  Smallest change: apply that name pattern only when the sector is blank or
  financial. That frees PMV and NZK and keeps every listed investment
  company out.
- **Two kinds of product still get through.** WAFDP (WaFd's preferred line,
  which NASDAQ names only "Depositary Shares") and the business development
  companies NASDAQ does not label as funds: GAIN (open in the book now, as
  taken), CSWC, NMFC, HRZN, RWAY. Twelve sister companies are already out
  through NASDAQ's "Closed End Fund" label. Whether these count as listed
  investment companies is his call.
- **A tokenised S&P 500 fund is in the crypto list** (SPYX). It was a
  High-conviction A+ long on 18 Dec; the book was full. Tokenised shares
  were kept on purpose because they trend with the share; a fund token was
  never ruled on.
- **A fill can still be booked at yesterday's close for one name.** The
  no-bar rule is all-or-nothing: if any name has a bar for the day, a name
  that has not traded yet is still filled at its previous close. Since
  7 Oct that was 1 of 52 ASX fills (LFG, 26 Nov, entered at 3.17 when the
  stock never traded under 3.22 that day: about 0.28R kinder than real) and
  none on NASDAQ outside Thanksgiving. A per-name rule (a fill needs the
  name's own bar for the day) is a new trade rule: a next-cycle candidate.
  The same holds for exits: a stop or time stop can close a name at an earlier
  day's close when that one name has no bar for the day. Of 124 dated rules
  closes in the stock books, 5 were, all time stops: 4 on Thanksgiving (TYRA,
  DORM, IMCR, OCFC), which the closure rule now stops, and NATH on 27 Oct, which
  had stopped trading. PPC is next: no
  trade since 16 Dec, and its time stop falls on Mon 11 Jan. A plain "only on
  the name's own bar" rule would leave such a share open for good (tested: PPC
  still open on 26 Feb 2027), so it needs an escape, such as waiting at most two
  sessions for the name's own bar, then closing at the last traded price and
  marking the row. Nothing changed.
- **Both refused prints on record were real moves.** INTR (26 Oct, -38%) and
  PCVX (5 Oct, +41%). Under the 22 Dec guard ruling a refused print is
  valued at its last accepted mark for up to two runs, so the guard would
  have read INTR about $345 kinder twice before charging it in full. No
  breach would have been missed. The split it protects against has not
  happened yet. Recorded for the next review of that ruling.
- **PhaseMap, three small things for a 1.4.1** (each needs his yes and a
  ruleset bump): a quiet range that ends without a setup is still kept, so
  about one sweep in five of the old "stale range" problem remains (330
  cases over 848 ASX names; one live card, PNN, with no visible difference);
  a band one price wide still prints as "0.110-0.110" and a floored edge as
  "0.0000000100" (display); and the new zero-volume halt tag fires on STRK,
  a coin Yahoo carries no volume for (one wrong label).

Every name in question, with the smallest change for each, is in
`docs/archive/PRODUCT_RULE_NAMES_2026-12-22.md`.

**24 Dec 2026: PhaseMap 1.4.1 (his number 11, his yes).** The three small
things above went in under one bump, 1.4.0 to 1.4.1:

- **A quiet range that ends with no sweep is dropped**, as one already was on
  reset. A later sweep takes the 40 bars before it. A sweep on the very bar
  the range ends keeps that range. On the 850 stored ASX histories: no sweep
  and no displacement candle moved; 560 of 7,944 displaced setups got
  different targets (698 targets), and one history's later states moved with
  its targets. On the newest bar, 9 of the 850 cards differ, each only in
  where the range edge sits among its targets.
- **A band one price wide is printed as that one price**, and an edge floored
  at the smallest price step as that price with no trailing zeros ("ran the
  0.0180 lows", "the 0.00000001-0.00150 zone"). Two edges that printed alike
  while the prices differ get more decimals ("26.237-26.240"). Printing only:
  the data is still a band. The equal lows or highs quoted on a trap card
  ("resting at 1.300-1.300") are text about resting orders, not a zone, and
  stay as 1.4.0 left them.
- **No HALT RISK from zero volume when the feed has no volume for the name on
  any bar.** A gap in the dates still tags it.

The hit-rate sentence is silent until the next Sunday replay writes the
statistics at 1.4.1.

---

## 23 Dec 2026: the full replay (every name, ten years)

Started on his yes at 06:37 Melbourne: Actions run 51151111047, 3,145 names
(1,702 ASX, 1,244 NASDAQ, 199 coins), ten years of prices, today's hc4-3
rules at the live caps (60 open, 6 a sector per market), on commit 523860a.

### How it will be read (written while it ran, before any figure was in)

A run this size prints several hundred numbers, and some will look good by
luck. So the questions and the bar for each are fixed here first.

1. **Are today's rules any good?** Read on the "whole list" row. Yes needs
   all three: the average trade is above 0R, it beats buying the same names on
   random days with P at or under 0.10, and both of those hold in each half of
   the list. Above 0R but no better than random days means the market made the
   money, not the rules, and counts as no.
2. **On a fair history.** The live scan reads five years back, so a weekly
   level nearly always has its 200 weeks. The trades that stand on a full 200
   are the ones like the live ones. If they and the whole book disagree on the
   sign, the full-200 rows win and the answer says so.
3. **A change of rule** (23 are tried, so about one pass every second run is
   luck) is put forward for hc4-4 only if it reads PASS (both halves), its 90%
   band clears zero, P(no gain) is at or under 0.05 and the placebo passes
   less than one time in ten. One of those missing: evidence, not an item.
   (Found afterwards: the placebo part was empty for 18 of the 23. No verdict
   hung on it; see answer 3.)
4. **The 3D reclaim (his number 17)** comes back only if V6 or V8 clears
   number 3 AND the 3D reclaim's own trades average above 0R. If not, the
   question closes as no: live it has lost over every cycle.
5. **How long to hold, and how to sell** (V1, V2, V11, V13, V16, V17): number 3.
6. **The ASX (V7):** number 3, and the ASX's own row in both halves.
7. **The reward check at every fill (V14, his number 15) and the wait after a
   time stop (V12, his number 16)** make the bot stricter, so they need not
   prove a gain: they are fine unless they cost R per slot-month with a 90%
   band wholly under zero.
8. **Real money.** The replay's part of the bar is number 1. If the answer
   there is no, no market passes, whatever any variant shows.

What it cannot say, whatever comes out: it knows only companies still listed
today, so every average is kinder than life was (the random days share that,
which is why number 1 asks for both); it buys at the next open, not at the
scan's price; and ten good years would not promise an eleventh.

### What it said (23 Dec)

Green in about 40 minutes: 16 pieces, prices for 3,099 of the 3,145 names (98.5%),
2,982 replayed (ASX 1,639, NASDAQ 1,191, crypto 152). The first year and a bit of
each download only warms up the averages, so the trades run from Feb 2018 to
21 Dec 2026. Seven checkers and a sceptic then recounted it with their own code.

**In one line: over nine years today's rules made a little money, and it is not shown
that the rules are what made it.**

| List | Trades | Average R (house) | Same names, random days | P as printed | P by month |
|---|---|---|---|---|---|
| whole list | 2,865 | +0.032 (+0.060) | +0.006 | 0.00 | 0.20 |
| half A | 1,193 | +0.064 (+0.093) | +0.007 | 0.00 | 0.04 |
| half B | 1,561 | +0.041 (+0.065) | +0.002 | 0.00 | 0.11 |
| ASX | 983 | +0.040 (+0.067) | -0.003 | 0.05 | 0.10 |
| NASDAQ | 1,845 | +0.025 (+0.053) | +0.010 | 0.30 | 0.36 |
| crypto | 37 | +0.166 (+0.217) | +0.011 | 0.20 | 0.18 |

**By the letter of the test written beforehand, the rules pass. I am calling it a no
all the same, and that is a judgement made after seeing the figures, so here is all of
it.**

- The bar in question 1 was: above 0R, and better than the same names bought on random
  days with a P at or under 0.10, on the whole list and in each half. The report printed
  0.00 three times.
- That P was too kind. Its 20 random books spread their days out one trade at a time,
  while real trades win and lose in bunches. My first correction, whole months kept
  together (the last column), was too harsh. Two checkers then sized it on made-up
  histories with no edge in them, and by sliding the whole calendar along the years:
  luck has about one chance in 12 to 18 on the whole list, and one in 20 to 50 in the
  halves. That still passes.
- **The opponent I had picked was too easy.** Half of those random days fall before the
  signal, while the price was still on its way down to the level: the same trades bought
  15 to 63 trading days early made -0.07R. That alone hands the rules 0.02R of their
  0.026R lead, and it would flatter any rule that buys a dip. So the question is asked
  again below against opponents that hand them nothing.

**Two fairer opponents** (now in every replay report, "The pick and the day"; run
51175605953 printed them from the stored trades; in brackets, with stops filled at the
stop, as an order resting with a broker would be):

| The question | Beside | All 2,865 trades | 90% band | P | The 1,672 on a full 200 bars | 90% band | P |
|---|---|---|---|---|---|---|---|
| the pick | another share about as jumpy, same day | +0.006R (-0.006R) | -0.015 to +0.028 | 0.30 | +0.019R (+0.008R) | -0.014 to +0.051 | 0.17 |
| the pick | any other share, same day | +0.034R (+0.002R) | +0.009 to +0.057 | 0.01 | +0.051R (+0.017R) | +0.015 to +0.084 | 0.02 |
| the day | the same book, bought later | +0.011R (+0.011R) | -0.019 to +0.043 | 0.30 | +0.036R (+0.036R) | +0.005 to +0.067 | 0.02 |

On the whole list nothing is shown, for the pick or for the day: 18 of the 60 books
bought later did as well. The "any other share" row is the yardstick and not the rules:
the picks are calmer than the average share, and the replay fills a stop at the day's
worst price, which costs a jumpy share most. With stops filled at the stop most of that
lead goes.

**One group does show something: the day, on the trades most like the live ones** (a
level on a full 200 bars, the last three columns). Only 1 of the 60 later books did as
well. It is worth about $2,900 a year, and it is the nearest thing to an edge in here.

- For it: the lead is the same at both stop fills, and taking away its two best and its
  two worst months leaves it where it was.
- Against it: four fifths of it comes from half B of the list (half A: +0.015R, and 17 of
  60 later books did as well), and only an eighth from the last three years (+0.010R, 18
  of 60).
- It is one of a dozen cuts looked at, by a test found to be a little kind. The sceptic's
  stricter count of the same trades says luck would do it 6 to 8 times in 100.
- It is the day and not the pick. A share about as jumpy did nearly as well on those
  days, and an index fund bought on them did better (the money, below).

So it is worth remembering, not worth money yet.

**"Not shown" is not "shown to be nothing".** A real edge of +0.05R a trade would have been
seen about nine times in ten, a smaller one often missed. The figures still leave room
for one worth some $4,000 to $6,000 a year. It is for the rules to show they are worth
having, and the money is where they fall short.

**The money**, at $2,500 a trade, 60 slots and $150,000 (A$ and US$ added one for one):

| | Stops filled at the day's worst price | At stops like the live book's | Stops filled at the stop |
|---|---|---|---|
| made in 8.9 years, before broker fees | +$42,303 | about +$58,000 | +$68,629 |
| after the ASSUMED minimum fees | +$27,223 | about +$43,000 | +$53,549 |
| a year on $150,000, after those fees | 2.0% | 3.2% | 4.0% |
| worst fall of the account | 21% (Aug 2018 to Mar 2020) | | 17% |
| the same dollars, days and portions in index funds (STW, QQQ) | +$113,251 | +$113,251 | +$113,251 |
| what the bot trailed the funds by, of the position a trade (error 0.4) | 1.0% | 0.8% | 0.6% |

- The live book's own stops land a third to a half of the way from the stop to the worst
  price, hence the middle column. The error on the total is about $47,000 either way
  (whole calendar months of profit redrawn: 95% of them end between -$53,000 and
  +$133,000), so rules that make nothing would show this much about one time in five.
  Without its best 26 trades (of 2,865) the first column is nil.
- Of the +$42,303, $18,751 was banked and $23,552 is the mark on 58 positions still
  open when the prices ended.
- **The funds did better in eight of the nine years, and their worst fall was smaller
  (15%).** It is the firmest result here: at stops like the live book's, luck alone would
  do it about 2 times in 100 (9 in 100 on the trades most like the live ones). Most
  of it is NASDAQ against QQQ, in a very good decade for the biggest companies. On the
  ASX alone it is inside the error, and so it is with STW bought for every trade (0.4%).
  $150,000 left in STW the whole time became about $310,000; the bot's account $192,000
  to $219,000.
- 77% of trades end on the 28-day clock.
- **A leftover tenth holds a whole slot.** After the third target the last tenth can
  run for years and still counts as one of the 60. Since 2024 about 32 of the 58
  open rows were such tenths, so on average only $79,509 of the $150,000 was in the
  market. It is not a hidden edge: the signals refused for a full book averaged
  -0.003R on the days they competed.

**Where the gain came from: six market rebounds.** 141 of the 2,865 trades were shares
bought while fewer than one in five shares of their market stood above its 200-day
average (Dec 2018 to Jan 2019, Mar to Apr 2020, May to Jul 2022, Sep to Oct 2022, Apr
2025, Nov 2026). They averaged +0.62R and made about $34,500 of the $43,000 left after
fees at stops like the live book's. The other 2,724 averaged +0.002R to +0.03R and made
the other $8,700 between them, in almost nine years. In those weeks nearly everything
bounced: a share about as jumpy did about as well (+0.52R), and the index funds made as
much as the bot ($34,800 against $35,200, before fees). So this is the market's rebound
and not the bot's choosing.

**The eight questions, by the rules written beforehand:**

1. **Are today's rules any good? Not shown, so no.** By the letter of the question, yes;
   against opponents that hand them nothing, and against an index fund, no (above).
2. **On a fair history: the same answer.** The 1,672 trades on a full 200 bars averaged
   +0.040R and the 1,193 on a short history +0.020R. Same sign, so the whole list stands.
3. **A change of rule: none of the 23 is shown to help.** Eight passed on the whole
   list; seven of them in neither half, one (no weekly break, V9) in one half only.

   | The nearest | R per slot-month (live +0.016) | 90% band of the gain | P(no gain) | Half A (live +0.026) | Half B (live +0.022) |
   |---|---|---|---|---|---|
   | reward check at every fill (V14) | +0.026 | +0.004 to +0.016 | 0.00 | +0.021 | +0.023 |
   | 3D reclaim back, off the ASX (V8) | +0.027 | -0.003 to +0.026 | 0.09 | +0.029 | +0.021 |
   | no weekly break (V9) | +0.020 | -0.000 to +0.010 | 0.07 | +0.028 | +0.022 |
   | A+ only (V5) | +0.022 | -0.001 to +0.013 | 0.08 | +0.018 | +0.020 |
   | no time stop (V1) | +0.026 | -0.010 to +0.034 | 0.24 | +0.027 | +0.014 |

   **V14's gain is luck of the slots, not its rule.** It refused 103 live trades worth
   -3.7R. The rest of its +57.8R came from other names landing in the freed slots, trades
   its rule says nothing about. Asked directly, the 235 weekly reclaims it would refuse
   made -0.021R and the others +0.025R, a gap inside the error.
4. **The 3D reclaim (number 17): closed, no.** Everywhere (V6) it failed; off the ASX
   only (V8) it passed the whole list and neither half, with a band that touches zero.
   With no cap on slots its 9,591 trades averaged +0.009R.
5. **How long to hold, how to sell: nothing changes,** because nothing is shown to be
   better, not because 28 days is shown to be best. Holding 42 or 56 days is a draw,
   selling half at the first target makes no difference at all, and cutting at -0.5R
   (V11) costs money at the worst-price stop fill and is a wash at the live one.
6. **The ASX stays in the paper book.** Leaving it out (V7) passed in neither half, and
   its own row is above zero in both. After broker minimums little of it would be left.
7. **The reward check at every fill (V14, number 15) and the wait after a time stop (V12,
   number 16) are both harmless,** and neither should be expected to gain anything.
8. **Real money: no market passes.** This one hangs on number 1, so by the letter the
   replay's half of the bar is met, and I am overruling it for the same reasons: nothing is
   shown against a fair opponent, and an index fund did better. The ASX comes nearest. Its
   three rows (the whole list and each half) clear the bar even by month, by a hair: 0.10,
   0.08 and 0.09. But it leads a share about as jumpy by only +0.024R (P 0.17) and its own
   trades bought later by +0.022R (P 0.10), and it trails its index fund by 0.2% to 0.5%
   (error 0.35).

**What the replay cannot see.** It could be relied on to notice a change worth about
+0.02 to +0.03R per slot-month, which is more than the live rules make in all. And which
names happen to get a slot moves the whole book by about 15R in ten years, by itself; the
live rules' own book was a slightly unlucky draw, which is why 19 of the 23 changes look
better than it. So a small gain in one run is not a reason to change anything.

**Waiting will not settle it either.** Judged against zero, the paper book needs about 13
years before a true +0.05R a trade stands two errors clear. Judged against a similar
share bought the same day it needs about 3.

**The live book beside it: the bot does what its rules say, at the prices they see.**

| | Every trade (302) | Only the ones the rules have closed (170) |
|---|---|---|
| the live book, 28 June to 22 Dec | -0.085R (-25.8R in all) | -0.281R |
| the same setups on the same days in the replay (two ways of matching them) | -0.09R to -0.13R | -0.26R to -0.29R |

- About one five-month stretch in four or five was as bad or worse. The market the bot
  buys from fell over these months, and that explains most of it.
- Rebuilt scan by scan from the published prices, 193 of 199 stock trades land within
  0.03R of the book. The price paid is the replay's, once later dividends are put back
  (+0.01% apart). Looking once an hour instead of leaving orders with a broker costs
  about 0.02R a trade.
- **A count of closed trades only makes any young book look 0.1R to 0.2R worse than it
  is.** Stops and the 28-day clock close the losers inside a month; the winners stay
  open. Start the replay's own book fresh in any month and look six months later: closed
  trades average -0.09R, the same purchases run to their end +0.03R. So about two thirds
  of the -0.281R is how it is counted. Read the "closes + open" figure beside it.
- **That fault was in the first checkpoints too, and I drew them.** They were described as
  lines a harmless setup would cross less than one time in 20. On ten years of the same
  setups, bought at the live pace and ending at 0R, the whole-cycle line (PR-0: 40 closes
  at -0.25R or worse) is crossed four or five times in ten and the 3D-reclaim line (PR-1:
  40 closes at -0.15R or worse) about six. So those two trips told us next to nothing.
  hc4-2's lines and the draft ones for hc4-3 read every purchase at day 29 and do not have
  the fault.
- **Leaving the 3D reclaim out still stands.** The replay finds no gain in it, and counted
  in full, open rows and all, the 159 taken live average -0.12R (error 0.06).

### Looking for a better rule (the test was written before the locked part was opened)

The run stored every trade each of nine setups would have taken with no cap on
the number held: 43,775 trades. Hunting through all of them for a rule that
"works" would always find one, so most of them were locked away first.

- **To search in:** half the names, bought before 1 Jan 2023: 11,185 trades.
- **Locked:** the other half in the same years (11,903), the same names in later
  years (10,391), and the other names in later years (10,296).
- Four separate searches (which names, when, how to sell, the whole book) may
  hand in at most three ideas each. Each idea is run on the locked part ONCE and
  never adjusted afterwards.

An idea passes only if all five hold on the locked part:

1. its trades average above 0R in each of the three pieces;
2. over the whole locked part that is not luck: P at or under 0.05 divided by
   the number of ideas, with whole months resampled;
3. it beats the same names bought on random days, P at or under 0.05 (another
   way to sell must beat the average name of its market over the same days);
4. its trades do better than the ones it leaves out (or than the same trades
   sold the live way);
5. through the 60 slots it earns more R per slot-month than the live rules, on
   60 or more trades a year.

A pass is a candidate for hc4-4 and his ruling, to be watched on paper first. A
fail is dropped for good: the same idea is not adjusted and tried again here.

### What the search found (one run each, 23 Dec)

**All nine ideas failed, and all nine are dropped.** A checker re-ran every one with
its own code and got the same answer nine times.

- **The nearest miss:** buy a reclaim only while fewer than one in five shares
  of the market are above their 200-day average. 361 locked trades at +0.34R, above
  zero in all three pieces, but P 0.008 against the 0.0056 it needed, and about 10
  trades a year since 2023 against 60. It is not worth watching either: the average
  share bought on the same days gained more (7.6% in 20 sessions against 5.8%).
- The same idea held for 56 days made +0.55R, and the average share on the same days
  about half an R more than that.
- The other seven averaged from +0.00R to +0.12R on the locked trades. Every one of the
  nine failed at least two of the five checks.
- **How far to trust the "no".** A true gain of +0.20R a trade would have been caught
  about nine times in ten, +0.10R less than half the time. So no big gain was missed; a
  small one could have been.
- **A lesson for the next search.** The lock held back other NAMES in the same years. An
  idea about the state of the market reads the same weeks twice that way, so 314 of the
  361 trades above were no real test. The next one must lock away whole months.

### Found on the way: PhaseMap's published gain is mostly how it is counted

The Insights page says PhaseMap's signals on NASDAQ gain +2.0% in the next 20 sessions
against -0.3% for random days (+0.8% against 0.0% on the ASX). **Prices with nothing in
them print the same.** 3,000 made-up shares, each a fair coin every step, put through
PhaseMap's own replay code gave 48,000 signals and +1.9%.

- The cause is how it books the purchase (`_finalize` in `phasemap/backtest/harness.py`).
  If the price comes back to the entry level within 20 sessions, that level is the price
  paid. If it never comes back, the signal day's close is. But a price that never comes
  back is one that ran away, and nobody knew on the day that it would. That fifth of the
  signals printed +11.6% on the made-up prices, the rest -0.7%.
- PhaseMap's own trade model (`r_model`) buys every signal at its close and is not
  flattered: on the made-up prices it printed +0.02R, near enough nothing. Read that one.
  On five years of real prices it says -0.15R a trade on ASX longs and +0.03R on NASDAQ
  longs.
- No signal, zone or grade is touched by this, and the bot does not trade PhaseMap. Only
  the figure on the page is wrong.

**Fixed on 23 Dec, with number 21.** A signal whose price never came back is no purchase
now: no price, no gain, no drawdown. It still counts as a signal for the first-target hits
and the stalls. A bar that opens beyond the level fills at its open.

- On made-up prices with nothing in them the 20-session gain is zero now, within its error.
- The -0.7% above was the script's own doing (it looked at each price six times a day and
  paid the level, not the price it saw). On better made-up prices 14% to 16% of the signals
  never come back; on the stored ASX prices 12% do not.
- The random line beside the gains was too easy as well. It is now the signals' own orders
  put down again on random later days of the same shares.
- **The new figures** (the weekly replay, started by hand on 23 Dec; also the first under
  ruleset 1.4.0, so not every change in it comes from this). At 20 sessions:

  | | Signals, before | now | The same orders on random days, before | now | Lead, before | now |
  |---|---|---|---|---|---|---|
  | ASX | +0.79% | +0.96% | +0.04% | +0.79% | +0.75% | +0.17% |
  | NASDAQ | +2.01% | +0.78% | -0.29% | +0.08% | +2.30% | +0.70% |

  What counts is the lead, and most of it is gone: 77% on the ASX, 70% on NASDAQ. The ASX gain
  itself came out a little higher, which I had not expected. An order waiting at a price gets the
  low side of a cheap share's price step, which can be several percent wide, and the next close is
  often a step higher: five sessions on, the signals under $1 show +1.2%, the others +0.3%. The
  random orders gain by it just as much.
- **What is left of the lead is no sign of good picks.** Measured on the four-way run's own
  prices (run 51265046176, five years, 21,761 purchases with 20 sessions behind them), beside a
  second opponent: the same order, the same day, on the 20 shares about as jumpy.

  | | Signals | Random days: lead (error) | Other shares, same day: lead (error) |
  |---|---|---|---|
  | ASX | +0.97% | +0.20% (0.37) | -0.02% (0.23) |
  | NASDAQ | +0.81% | +0.80% (0.48) | -0.01% (0.21) |

  The 0.8% on NASDAQ is under two errors, so it may be luck. And the shares beside PhaseMap's
  gained about as much, give or take 0.4%: picks worth the whole 0.8% would have stood out by more
  than three errors. An edge under about 0.4%, before fees, could still hide. Two reviewers tried
  to break this. One rebuilt the sum with their own code and got the same figures on the stored ASX
  prices; the other planted a 1% edge, and the measurement found 0.9% of it. The card on the page
  now says so in words.
- A second pair of eyes tried to prove the correction wrong on fresh made-up prices: 237,294
  signals gained +0.05% at 20 sessions (error 0.04), and a planted gain of 2.02% was found as
  2.00%.
- **One for him, not changed (number 22 on his list):** the first-target hit rate looks like
  an edge and is not one. Prices with nothing in them reach the first target 42% to 44% of
  the time; the page shows 41% for NASDAQ and 30% for the ASX. It also counts signals nobody
  could buy: on the stored ASX prices it is 35.7% of all signals, 29.8% of those that could be
  bought and 78.4% of those that never came back. The card on the page that calls liquidity
  the edge, and the sentence on PhaseMap's cards, both rest on it.

## 23 Dec 2026: the other three screens take the same exam

His yes to number 21 ("Test the other screens", 23 Dec, about noon Melbourne). One free
run on GitHub puts PhaseMap, Momentum and Ignition, and one plain rule beside them,
against two opponents. **Report only: no trade rule, grade, gate or book row moves.**

### The pass mark, written before any price was run

Written, committed and pushed before the test was built. It may be changed only before
the first real price goes through it, and any change is logged at the end of this part.

**Who sits it.** Four contestants, longs only, each judged whole:

1. **PhaseMap:** every card graded A+ or A on the day of its signal (the grade that day's
   card showed). Stop at the setup's hard floor; out when the first target is done or the
   engine drops the setup.
2. **Momentum:** every long its page lists (rule A, the RSI divergence). The page's own
   box: its stop, its three targets, sold 25 / 50 / 15 with 10 left to run.
3. **Ignition:** every trigger. Its own stop and its own exit (a close under the 9-day
   average). DTR from 1 September 2026 stays out: the rule was drawn from that chart.
4. **The plain rule:** on the last session of each month, on each market, rank the shares
   by their change from 252 to 21 sessions ago and hold the top 30. A name that stays on
   the list is kept; the others are sold. No stop.

**Where.** ASX and NASDAQ together, ASX alone, NASDAQ alone. Four contestants in three
places is twelve chances to be lucky, and the bar below allows for that. Crypto is left
out: only the coins that survived are on today's list, and their old prices are too poor.

**The rules everyone plays by**

- Ten years of daily prices. Buys count from 1 January 2019, once each screen has the
  history it needs. **Early years** are 2019 to 2022, **late years** 2023 to now.
- Only shares the bot could buy that day: its own price and turnover floors, no funds and
  no listed products, at least 250 sessions of prices, and a stop 1% to 25% below the
  price paid (the plain rule has no stop).
- Decided at one close, bought at the next session's open. No trade if the share does not
  trade that session, or if it opens at or under the stop, or at or past the first target.
- Whatever a rule decides at a close is done at the next open the share trades. A stop is
  a resting order: filled at its level, or at the open if the price jumped past it. If a
  bar touches both the stop and a target, the stop comes first.
- $2,500 a trade, one open trade per share per contestant, no limit on slots, so no result
  hangs on which name got the last slot. A trade still open at the end counts at its last
  price.

**Opponent 1, a similar share.** The average of the 50 shares nearest to it that day (20
since change 4 below), on the same market and also buyable that day, ranked by how much
they move in a day (over 250 sessions) and by dollars traded (over 20). Never more than a third of that day's names; a
trade with fewer than 10 to compare with is left out and counted. They are bought at the
same open and sold in the same portions on the same days (at the open if the trade sold at
an open, else at that day's close). Both sides pay the same fees, so fees drop out.

**Opponent 2, an index fund.** The same dollars on the same days in the same portions in
STW (ASX) or QQQ (NASDAQ), dividends in. The contestant pays its fees: slippage, plus the
larger of the commission and an assumed broker minimum of A$6 or US$1 a fill. The fund
pays nothing.

**The score.** Each day's lead over the opponent is added up by calendar month, 96 of them,
both markets in one month together. The lead is the average month; its error comes from how
much the months differ. So one lucky month cannot pass for a rule that works.

**A contestant PASSES in a place only if all four hold there** (six since changes 5 and 7
below):

1. its lead over the similar share is at least **2.5 times its own error**, or more if the
   months ask for more: the run takes every real lead out, redraws whole months 10,000
   times (the same months for all twelve) and finds how far the luckiest of the twelve
   gets in 1 history out of 20. If that is above 2.5, that is the bar;
2. that lead is above zero in the early years AND in the late years;
3. after its fees it is ahead of the index fund in the early years AND in the late years;
4. (the three screens only) its lead is still above zero against similar shares that had
   also risen or fallen about as much over the past year. Today's list holds only
   companies that survived, which is kind to anything that buys after a fall.

Anything else is **NOT SHOWN**, with the range the true figure could still be in.

**Why this bar.** On made-up months with nothing in them, a flat 2.5 let one of the twelve
through 6 times in 100 when the months were alike, and up to 32 in 100 when a few bad
months did the damage (a strongest-shares rule has such months). With the second half of
rule 1 it was 0 to 6 in 100 in all 18 shapes tried.

**Printed beside it, never judged:** each year; PhaseMap's Watch cards and Momentum's rule
B; Ignition on its own turnover floors; stops filled at the day's worst price; the fund
paying fees too; whether the days themselves were good ones; how much of the result came
from the five best trades; money in the market and the yearly gain on it.

**What it cannot do**

- The list holds today's companies only. The similar shares carry the same kindness, so
  opponent 1 is fair. The fund does not, so being ahead of it here is easier than in life.
- Prices are adjusted for later splits and dividends, so a price floor years ago is read
  off an adjusted price. That is the same for both sides.
- Eight years cannot settle the plain rule: its months swing so much that it could pass
  only by being far better than its long public record. It is there as a yardstick. How
  small an edge the test can see for each of the four is worked out on made-up prices and
  added below before the run (it is there now, after the changes).
- I am not blind. I have seen each screen's own older replay (all three are published on
  the site). No setting above was chosen from them.

**What happens afterwards**

- One run, no re-tuning, no second try with a kinder setting. If the test itself turns out
  to be wrong somewhere, it is fixed and run again, and both answers are printed.
- The years before 2019 stay unopened. They are the second exam for anything that passes.
- **A pass is not real money.** It earns a place on paper, with a similar share and the
  fund written down beside every buy, and that is his ruling.
- **If nothing passes,** I stop looking for a share-picking rule in these screens, and the
  honest thing to automate is a regular index-fund purchase.

**Changes to the pass mark after it was first written** (it was pushed on 23 Dec at 01:22
UTC, commit `d723564dc`; no price has been run):

1. *Wrong prices.* A one-day move bigger than four times up or down is taken as a wrong
   price and counted as four times, on both sides. A share with one in its last 250
   sessions is neither picked by the plain rule nor used as a similar share. Trades that
   hold such a day are counted and listed.
2. *The marking is marked first.* Before any answer is read, 40 blind runs go through the
   same marking: the same days and holding times as the four contestants, but every name
   drawn at random from the shares buyable that day. If more than 5 of the 40 pass
   anywhere, the marking is wrong and no answer counts.
3. *Blind runs are marked on the first condition alone,* the lead over the similar shares.
   The other conditions only make a pass harder, so counting them in would have let a wrong
   marking through. The average and the spread of their leads are printed too (about zero,
   and about one error, if the marking is right), so a lean in it would show.

Changes 4 to 12 were written on 23 Dec after the test had been built and tried on made-up
prices, and before any real price was run. Changes 5, 7 and 12 can only turn a pass down. Change
4 makes the comparison closer and change 6 keeps false prices out, whichever way they point.
Change 8 is the one that can help a contestant: it takes a meaningless bar out of its way.

4. *Closer similar shares:* the average of the **20** nearest shares, not 50. Nobody is
   jumpier than the jumpiest shares, so their 50 nearest were clearly calmer (15%), and
   where jumpy shares earn more, that alone looks like skill. Survivors do earn more, and
   today's list holds only survivors. On made-up prices like that, a contestant that bought
   from the jumpiest tenth blindly led by 1.8 errors against 50 and by 1.1 against 20. The
   error itself did not grow.
5. *Condition 5, the same jumpiness.* For what is left of that gap, condition 1 has to hold
   twice: once as written, and once with the money in the similar shares scaled so that
   they move as much as the share bought (its usual move in a day over theirs, both known
   on the day of the signal). With it the same blind contestant led by 0.3.
6. *A wrong price fills nothing.* When a share opens more than four times away from its
   close before, up or down, nothing is bought or sold in it that day. A buy planned for
   that open is no trade (the plain rule: not this month), and every sale waits for the
   next day it trades. If only the day's high or low is that far away, the higher or the
   lower of its open and close stands in for it. (One false day had turned a lead of -$14
   into +$6,901.) A share that opens at a wrong price on the day of the buy is not a
   similar share for that trade.
7. *Condition 6, without the wrong prices.* A pass has to stand, by all the other
   conditions, with every trade that held a wrong price left out.
8. *Too few to judge.* A contestant that held something in fewer than **24 of the 96
   months** in a place cannot pass there, and has no say in the bar. One with four trades
   had pushed everybody's bar from 2.6 to 45.
9. *Words spelled out,* so that two people building this get the same trades:
   - PhaseMap's first target is done when a day closes above the far edge of its first
     target zone; that is sold at the next open. The engine lets a setup go 20 sessions
     after it stalls, or when its floor breaks. The hard floor is a resting stop here,
     which is stricter than the screen: that waits for a close below it. A+ can only come
     from the day after the signal, so in practice every card judged is an A.
   - Momentum's stop moves to the price paid after the first target and to the first
     target after the second. Its first 260 daily prices give no signal.
   - A target is a resting order too: sold at its level, or at the open if the price opens
     above it.
   - A session is a day on which at least a quarter of the market's listed shares trade.
     Buyable that day also means that the share traded that day.
   - The third of that day's names counts the other shares, not the one bought. Condition
     4's past year is 252 sessions. The range printed beside an answer is two errors either
     way.
   - A blind name is drawn from the shares its trade is compared with: never the real name,
     and never one with a recent wrong price.
   - A trade still open at the end pays its selling fee as if it had been sold there.
10. *Three more things it cannot do.*
   - The bar cannot see a bad month that has not come yet. A rule that earns a little most
     months and loses a lot once in four years looks good in the stretches that miss it. On
     made-up months like that one of the twelve got through 14 times in 100, not 0 to 6.
   - A share's price moves in steps, and nothing here charges for them. One step on a 5 cent
     share is 2%. So whatever buys the cheapest shares looks better against the fund than it
     would be.
   - A false price less than four times away is not seen: a missed 1-for-2 split looks like a
     halving. It happens to both sides alike.
11. *What a wrong price is, and a few last words.* Settled when two separately written copies
    of the test were laid side by side:
   - A wrong price is any of a day's four prices (open, high, low, close) more than four times
     away from the close before. One such day keeps a share out of the test for 250 sessions:
     off the plain rule's list, out of the similar shares, and a trade that a screen signals in
     it is left out and counted, because nobody can say how much that share really moves.
     Condition 6 leaves out every trade that held one.
   - The day after a wrong close usually opens more than four times away from it. That is a
     wrong open too, so nothing fills on that day either.
   - Only the trade itself waits. A similar share with a wrong price on the day of a sale is
     sold that day, and its move counts as four times at most (change 1).
   - Condition 5 scales by the usual move of the share bought over the average of its similar
     shares' usual moves. Conditions 5 and 6 are held to condition 1's bar.
   - No trade if a share opens "at or past the first target": for PhaseMap that is the far edge
     of its first target zone, the same edge that makes the target done.
   - Condition 4 leaves out a share with fewer than 252 sessions of prices before the signal,
     as a similar share and as the one bought: it has no past year yet.
   - How much a share moves in a day takes at least 200 daily moves in its last 250 sessions.
     With fewer nobody can say, so it is no similar share, and a trade in it is left out and
     counted.
   - A price on a day the market was shut fills nothing, but it stays one of the share's prices.
     A missing open, high or low reads as that day's close. Dollars traded are over the share's
     own last 20 prices.
   - Ignition also sells after 124 daily prices, the longest hold in its own replay.
   - The 24 months are counted once, on all the trades.
12. *Condition 5 keeps the money the same too.* Found by sending the four through made-up
    markets in which everything rises, as a list of survivors does. A trade that has gone up
    has more money at work than its similar shares, so it earns more in the same rise, and a
    rule that keeps its winners leads by that alone. It gave Momentum a false lead of 0.3% a
    trade (1.3 to 1.9 errors) and the plain rule one of 1.8% (1.7 errors), and condition 5 as
    it stood let both through. So in condition 5 the money in the similar shares is also kept,
    every morning, as large as what the trade is worth then. With that, between -0.2 and +0.2
    errors of those false leads are left. How much it matters: in such markets a contestant
    with no skill met all six somewhere in 13 to 26 of 100 redrawn histories, against 3 in a
    flat market. A lead counted on the same money reaches the bar in 3 to 7 of 100.

**How small an edge it can see,** worked out before the run on made-up prices of the real
run's size (four histories, 400 exams with the names redrawn). The true lead over similar
shares, a trade, that is caught 8 times in 10; half as large, it is caught about 2 times in 10:

| | condition 1 sees, both markets | all six need, both | ASX alone | NASDAQ alone |
|---|---|---|---|---|
| PhaseMap | 0.35% ($9) | 0.6% ($15) | 0.9% ($23) | 0.7% ($18) |
| Momentum | 0.27% ($7) | 0.6% ($15) | 1.0% ($25) | 0.5% ($13) |
| Ignition | 1.6% ($40) | 1.7% ($43) | 3.1% ($78) | 2.1% ($53) |
| The plain rule | 3.1% ($78) | 3.0% ($75) | 3.8% ($95) | 4.4% ($110) |

- For PhaseMap and Momentum the fees decide. A buy and its sale cost 0.6% on the ASX (0.8% for
  Momentum, which sells in parts) and 0.2% on NASDAQ, and the lead has to pay that before it
  can beat the index fund.
- Ignition trades too rarely and the plain rule swings too much. NOT SHOWN will say little
  about either.
- Real prices are rougher: expect all of these to be about 1.3 times as large (1.2 to 1.5),
  going by how far the repo's stored ASX closes scatter.
- With nothing planted, one of the twelve met condition 1 in 18 of the 400 exams and all six
  in 11 of them.

**Tried before the run, and nothing changed by it.** The blind runs sell at the close, so they
cannot see whether selling at a stop or a target inside the day flatters a contestant. So that
was tried apart, with random buys on the repo's stored ASX prices: real prices, but no screen
and no contestant. Over 40,694 buys sold by Momentum's own box, its levels fetched 0.10% a trade
**less** than the same days' closes (error 0.02); a plain stop 3%, 6% or 10% under the price
paid fetched 0.03% to 0.07% less. Prices bounce a little after a stop is touched. It does not
flatter anyone, so no correction is made.

The missing companies were tried too, in two made-up markets from which the third of the shares
that ended worst had been taken off the list. Nobody got a false lead out of that. **PhaseMap
came out too LOW,** by 2.4 and 2.9 errors. Such a list is unkind to a rule that sells after a
fall: a share that fell and is still listed has mostly come back. So if PhaseMap reads clearly
below zero in the real run, that is not proof that it does harm.

**So, as it stands, a contestant passes in a place only if all six hold there:** (1) it leads
its similar shares by the bar or more; (2) in the early years and in the late ones; (3) after
its fees it leads the index fund in both; (4) it still leads similar shares with the same past
year (the three screens only); (5) condition 1 holds again at the same jumpiness and with the
same money at work; (6) all of that holds without the trades that held a wrong price. With
something held in fewer than 24 months it is too few to judge, and with more than 5 of the 40
blind runs passing nobody gets an answer.

### What it said (23 Dec, started 4:46 pm Melbourne)

One run, five minutes on GitHub (Actions run 51259261754, commit dd36659): 2,944 names, prices
for 2,928 of them, no crypto, buys from January 2019 to December 2026. A second copy of the test, written
apart from the first, then went through the same prices (run 51260069578). All 19,021 trades and
all twelve verdicts came out the same.

**Nobody passed anywhere, and nobody came close.** The marking passed its own check first: 4 of
the 40 blind runs got through somewhere, and up to 5 is luck. An error is how far luck alone
usually moves a figure. To pass, a lead had to be 2.53 errors or more. The best of the twelve,
the plain rule on NASDAQ, reached 0.51.

| Both markets, $2,500 a trade | Trades | Lead over a similar share, a trade | After fees, against the index fund | In dollars, eight years |
|---|---|---|---|---|
| PhaseMap | 4,503 | -0.13% (error 0.17) | -0.61% (error 0.28) | -$69,000 |
| Momentum | 12,301 | -0.06% (error 0.13) | -0.67% (error 0.27) | -$207,000 |
| Ignition | 213 | -0.65% (error 0.72) | -1.46% (error 0.72) | -$7,800 |
| The plain rule | 1,951 | +0.49% (error 1.49) | -0.01% (error 2.38) | -$500 |

(The dollars are what each made after its fees, less what the same dollars made in STW or QQQ on
the same days, with A$ and US$ added one for one. One market at a time says the same: none of the
eight lines comes near the bar.)

- **Momentum picks no better than a similar share bought the same day,** and it trades often
  enough for that to be an answer. With the same money at work on both sides (check 5, the
  cleanest reading) its true lead is most likely between -0.39% and +0.08% a trade. A buy and its
  sale cost about 0.4%. Even the top of that range would not pay the fees, on either market.
- **For PhaseMap it is nearly an answer.** Its true lead is most likely between -0.45% and +0.22%,
  and its fees are about 0.3%. Two things leave the door open a crack. On each market alone the
  top of the range just clears the fees (0.68% against 0.58% on the ASX, 0.22% against 0.17% on
  NASDAQ). And the list has no companies that went under. In the trials on made-up prices, leaving
  them out made PhaseMap look about 0.25% a trade worse. Add that and it leads by about 0.1%, or
  0.4% on the ASX: still well under the bar, and less than the fees.
- **What was judged of PhaseMap:** its A+ and A cards, bought at the next open and not at the
  entry band drawn on the card, and only shares the bot could buy. That is about 1 card in 5 on
  the ASX and 7 in 10 on NASDAQ. Waiting for the band was not tested.
- **Both were behind the index fund, by 2.2 and 2.5 errors.** About half of the gap is their own
  fees; before fees they were about 1.2 errors behind, which luck can do. The money they had in
  the market made 13% and 8% a year. In the fund, on the same days, it would have made 26% and
  18%. Those were very good years for QQQ, not a promise.
- **Ignition trades too rarely to be judged:** 213 trades in eight years. Its true lead could be
  anything from -2.1% to +0.7%. Both markets read below zero. With thinly traded shares let in, as
  its own page does, it reads +0.8% (error 1.4), and its older ASX replay beat random days, which
  is an easy opponent. None of that is enough either way.
- **The plain rule ended level with the index fund** and swung wildly on the way: $34,000 ahead of
  it in the early years, $35,000 behind in the late ones. With swings like that eight years cannot
  tell: the true figure could be 4.8% a trade behind or 4.7% ahead. The list holds only companies
  that are still listed, which helps it against the fund, so in life it would probably have done
  worse.
- **One note on the prices:** for 15 of the 16 pieces NASDAQ ended on 21 December, for one on the
  22nd. That touches the last day only.
- **What happens now:** as written beforehand, I stop looking for a share-picking rule in these
  screens, and nothing is tuned and tried again. What comes next is his number 23.

Five reviewers read this part before it was merged. The figures were right. Several sentences
claimed more than the figures did, among them that PhaseMap's result was as firm as Momentum's,
and were rewritten.

### Number 23 (a): what is known before he picks (looked up 23 Dec, nothing downloaded)

- **US insiders' purchases:** free, from the SEC, one file a quarter since 2006, as filed
  ([Insider Transactions Data Sets](https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets)).
- **US company results:** free, from the SEC, one file a quarter since 2009, as filed
  ([Financial Statement Data Sets](https://www.sec.gov/data/financial-statement-data-sets)).
  That gives a result against the same quarter a year before. It does not give what was forecast:
  I know of no free record of past forecasts that can be trusted.
- **ASX directors' purchases:** each notice is a separate PDF. I found no free file of them all.
- **What others found:** insiders' own purchases gained about 0.4% a month more than they should
  have in 1975 to 1996, before costs
  ([Jeng, Metrick and Zeckhauser, 1999](https://www.nber.org/papers/w6913); the version printed in
  2003 says more than 6% a year). Someone copying them buys days later, once the notice is out,
  when part of that is gone. It is also well known, so the pass mark must be written first, and a
  no is the likely answer.
- **Still missing either way:** prices of the companies that have gone under.

### Number 23 (a): the data check, and the lines written before it (23 Dec)

His answer to number 23 was "do both". Part (a) starts with one free run on GitHub that only
counts (`sec_data_check.yml`, `scripts/sec_data_check.py`). **It reads no price and no return.**
So it cannot say whether either rule below makes money. It says whether there is enough clean
data to ask. No trade rule, grade, gate or book row moves.

**What it reads,** all from the SEC and all free:

- The insiders' files, one a quarter, from the last quarter of 2018 to the newest that is out.
- The results files for two quarters: July to September 2019, and the newest one from 2025 or
  2026.
- The SEC's own list of tickers and company numbers, to match its companies to the scanner's
  NASDAQ list.
- One large file of every company's filing history, to see whether a results press release was
  out before the quarterly report. If this part fails, the other parts stand.

The SEC asks a program to say who is asking. That line is his to set, as the GitHub secret
`SEC_USER_AGENT`. It is in no file of the repository, it is sent to the SEC and to nobody else,
and the run never prints it. Until it is set the run asks the SEC for nothing and says so.

**Rule 1 in draft: the cluster buy.** A draft: nothing is final until its pass mark is written.

- A company signals on the day a Form 4 is filed, when at least 2 different officers or
  directors have reported buying its shares on that day or in the 5 sessions before, and
  together they paid US$100,000 or more.
- A purchase counts when the form is a Form 4 and not a correction of one, the line is a
  purchase of common or ordinary shares with a number of shares and a price, the trade was
  0 to 5 days before the filing, and the form is not marked as a planned purchase (a 10b5-1
  plan). That mark is on the forms from 2023 only.
- No second signal for the same company for 60 sessions.
- The real rule will also drop a line whose price is more than 20% away from that day's close.
  The check has no prices, so it cannot.
- For the same reason it has no list of sessions. It counts 7 calendar days for the 5 sessions
  and 87 calendar days for the 60.

**Rule 2 in draft: the 10-Q profit jump.**

- Every quarterly report: form 10-Q exactly, no annual reports and no corrections.
- The jump is this quarter's profit less the same quarter's a year before, over total assets.
  All three figures come from the one filing, so nothing restated later can get in. A report
  without exactly one of each is left out and counted.
- The share is bought when the jump is at or above the 80th percentile of every filer's jump
  over the four quarters before. The check has only two quarters, so it takes each filing's
  own quarter in place of the four before.
- Only when the report is fresh: no results press release from that company in the 45 days
  before, or one filed the same day or the day before.

**The go / no-go lines,** written here before the check was run. The numbers are in
`scanner/config.py` (`SEC_CHECK_*`) and `tests/test_sec_data_check.py` holds the two together.

1. The cluster buy goes on with at least 300 signals on the scanner's NASDAQ names from
   1 January 2019. With fewer, the fallback named now is the same rule with no dollar floor,
   if that gives at least 300. With fewer again, the insider rule stops here.
2. It also needs a signal in at least 24 calendar months. That is the exam's own line for
   "too few to judge".
3. The profit jump goes on with an estimated 3,000 or more fresh reports at or above the cutoff
   from the list's companies, 2019 to now. The estimate is the average of the two quarters
   read, times the number of quarters since 2019, times three quarters (one report in four is
   an annual report), times the fresh share.
4. It also needs at least 70% of the list's names to have filed a 10-Q in the newest quarter
   read.
5. And at least 85% of all 10-Qs must carry the three figures cleanly, in each quarter read.

A rule that misses a line is not loosened to get its numbers up. A go says only that the
question can be asked. **The pass mark for the exam itself is written and pushed after the
check and before any price is run.** Each rule that goes on is one more chance to be lucky, and
its bar will allow for that.

### Number 23 (b): two pages, and which one is current (24 Dec)

Two chats answered him a day apart. The first wrote a page in this repository from search
results (taken out on 24 Dec on his word: it named where he holds his accounts). The second wrote a shorter page, private to him ("Buying an index fund regularly"), with
the past worked out from prices. **The private one is current.** They pick differently for one
reason: the first keeps him buying by hand at a broker he has, with two funds and no fee; the
second lets a broker do it by itself, with one fund. Both are sound.

What was worked out, so that nobody has to do it again. One-off job on GitHub, never merged (run
51481536800): Yahoo's daily prices and the US Federal Reserve's A$ rate from January 2000,
dividends in, no tax, no inflation.

- **The shares DHHF holds today, in A$:** 6.5% a year. Made of EWA (Australia, 37%), SPY (the US,
  41%) and VGTSX (the rest, 22%), put back to those weights each quarter, less 0.91% a year. That
  makes them match DHHF since its present mix began on 15 December 2020 (11.48% a year against the
  11.46% it reports).
- **Their falls:** 39% (November 2000 to March 2003, 5.1 years to come back), 44% (December 2007
  to March 2009, 5.7 years), 28% (February to March 2020, 1.1 years).
- **$1,000 a month for ten years,** every start from February 2000 to January 2017 (204 of them,
  overlapping): $111,360 at worst, $196,000 in the middle, $234,448 at best. Ten ended under the
  $120,000 put in, all by January 2012.
- **How often:** monthly ended 0.2% behind weekly over ten years. At $6.50 a buy weekly ended 2.8%
  behind and monthly 0.9%. A lump sum put in at once was ahead of twelve monthly parts 71% of the
  time.
- **Not fit for this:** Yahoo's STW.AX starts in January 2008, after the fall had begun, and lacks
  early dividends; its IVV.AX has a broken split.

## 24 Dec 2026: the insider rule takes the same exam

### What the data check said (24 Dec)

He saved the SEC line and the check ran in under two minutes (Actions run 51486281882). It read
the insiders' forms of 30 quarters, the results of two quarters and the filing history of every
company on the list. No price and no return.

| Line written on 23 Dec | Asked for | Found | |
|---|---|---|---|
| 1. Cluster buys on the scanner's NASDAQ names since 2019 | 300 | 1,287 | GO |
| 2. Calendar months with a signal | 24 | 87 of 87 | GO |
| 3. Fresh quarterly reports at or above the cutoff | 3,000 | about 2,117 | **STOP** |
| 4. Names with a quarterly report in the newest quarter | 70% | 80.9% | GO |
| 5. Reports that carry the three figures cleanly | 85% | 89.2% and 90.6% | GO |

- **The insider rule goes on.**
- **The profit rule stops here.** It missed a line written before the check, so I do not loosen
  it. That says nothing about whether it makes money: nobody has tested that. The two lines were
  uneven, ten times apart, and no reason was written down. 300 was too low for a firm answer,
  which is why the exam below also gets a longer list.
- The insiders' forms from April to September 2026 are out in a new folder on the SEC's site, and
  the check missed them. They are read before the exam.

### The pass mark, written before the rule has met a price

Written, committed and pushed before the exam was built. It may be changed only before the first
real price goes through it, and any change is logged at the end of this part. **Report only: no
trade rule, grade, gate or book row moves.**

**The rule.** When at least two bosses of a US company (officers or board members) have reported
buying its shares within about a week, and together they paid US$100,000 or more, buy at the next
open and sell a month later (21 daily prices). No stop, no target.

**Two lists, judged apart**

- **The scanner's list:** the NASDAQ names the bot scans, about 1,240 without funds and listed
  products. Its index fund is QQQ.
- **All US shares:** NASDAQ, NYSE and NYSE American, a few thousand names, with the same kinds of
  names left out. Its index fund is SPY, the 500 biggest US companies.

The long list contains the short one, so a pass on both is not two proofs.

*Why a month.* That is the stretch in which others measured the gain: about 2% after groups of
buying bosses ([Alldredge and Blank, 2019](https://ideas.repec.org/a/bla/jfnres/v42y2019i2p331-360.html),
the summary only). A shorter hold also swings less, so a gain of the same size is easier to see. And
a month is about when the bot's own clock closes a trade that has not reached its first target.

*Why the second list.* The scanner's list should give roughly 1,000 trades (the 1,287, plus two more
quarters, less the shares the bot could not buy). Going by the errors of 23 December, condition 1
would catch a true lead of about 2% a trade there 8 times in 10, and one half as large about 2
times in 10. The long list may give two or three times as many trades; there it is about 1% to
1.5%. Passing all six takes more. What is left to earn once a form is public is my guess, not a
measurement: about 1% or less. So I expect **NOT SHOWN,** and it can mean "too small to see". I
added the long list on 24 December, after seeing the counts and before any price. The insider rule
did not need it to get in; the profit rule would have, so it does not get it.

**It PASSES on a list only if all six hold there.** They are the six of 23 December. An error,
below, is not a mistake: it is how far luck alone usually moves a figure.

1. It leads its similar shares (the average of the 20 most like it, bought and sold on the same
   days) by the bar or more, counted in errors.
2. That lead is above zero in the early years (2019 to 2022) AND in the late years (2023 on).
3. After its fees it is ahead of that list's index fund in the early years AND in the late years.
4. It still leads similar shares that had also risen or fallen about as much over the past year.
5. It still leads by the bar when the similar shares are scaled to swing as much as the share
   bought, with as much money in them each day.
6. All of that holds without the trades that held a wrong price.

Anything else is **NOT SHOWN,** with the range the true figure could still be in.

**The bar.** These are the 13th and 14th lines to sit this exam. So the bar is what the luckiest
of all fourteen, the twelve of 23 December and these two, reaches in 1 redrawn history out of 20,
and never under 2.5 errors. The old twelve are as run 51259261754 printed them: 96 months, January
2019 to December 2026.

**What happens afterwards**

- **One run.** Nothing in the rule or the lists is changed and tried again. Only a plain mistake,
  where the test does not do what is written here, is fixed and run again, and both answers are
  printed.
- **If it passes on a list,** it must also pass two more checks: the years before 2019, which this
  exam does not touch, and similar shares in the same kind of business. Their pass marks are
  written and pushed before either is run. They will be written knowing this answer, so they may
  not be kinder than the six above. Missing one turns it down. (Others have studied those older
  years and found a gain, so a yes there proves less than it sounds.) Only then does it earn a
  place on paper, and that is his ruling. A pass is not real money.
- **A pass on the long list alone** is nothing the bot can trade today: it does not scan NYSE.
- **If it passes on neither,** I stop looking for a rule in US company news. The profit rule will
  then have been dropped untested, not shown to fail. The honest thing to automate stays a regular
  index-fund purchase.

**What it cannot do**

- **Both lists hold only companies that are listed today.** That may be kinder to the rule than to
  its similar shares: bosses often buy after a fall, and the fallen that went under are gone. The
  missing takeovers pull the other way. Nobody has measured which is bigger here. Condition 4
  should take out part of it.
- **A pass can still be false.** Luck does that up to 1 time in 20, and trading costs higher than
  charged here would make a gain that nobody could have had.
- Some purchases are no opinion: a director's fund taking part in a share sale, a board's regular
  buying plan, a second boss who bought for a few dollars. The forms do not mark them, so they
  stay in.
- Thin shares cost more to trade than the slippage charged here.
- Most foreign companies did not have to file these forms before March 2026, and many still do
  not. They are on the lists as similar shares and hardly ever give a signal.
- The SEC's files come out weeks after a quarter ends. Trading this would need the daily forms.
  They are free too, but that is not tested here.
- I am not blind. Studies have found for decades that insiders' purchases gain a little, and I took
  the month from what they measured. The other numbers are round ones of the usual size, chosen by
  judgement. I have run no price or return through any of them.

**Small print, so that two people building this get the same trades**

1. *Forms.* A form counts when it is a Form 4 and not a correction of one, at least one of its
   filers is ticked as an officer or a director, and it is not marked as a planned purchase (a
   10b5-1 plan; that box is on the forms from 2023 only). It belongs to the company whose SEC
   number it carries, and the SEC's ticker file, read the day the forms are read, says which shares
   are that company's. The ticker typed on the form is not used.
2. *Lines.* A line on it counts when it is in the form's first table (shares, not options), is
   marked as bought (code P) and as acquired, has a number of shares and a price above zero, has a
   title with the word common or ordinary and none of the data check's shut-out words (preferred,
   warrant, option, unit and so on), was traded 0 to 5 calendar days before the filing day, and
   has a price no more than 20% away from the close of that day of any share of the company on the
   long list. That close is the one people saw then: without dividends taken off, and with every
   later split undone. With no price for that day it is the last close in the 5 calendar days
   before; with none there either it does not fit.
3. *Copies.* A line with the same trade day, number of shares and price as a line that counts, on
   an earlier form that counts, for the same company, is left out. Earlier is the earlier filing
   day, then the lower form number. Mostly that is one purchase reported twice; two bosses who
   bought the same number at the same price are lost too. A form with no line left is no form: no
   dollars, no buyer.
4. *Buyers.* Among the forms being counted, forms that share any filer (a person, a trust, a fund)
   are one buyer, also through a third form. So is one form that several file together.
5. *The signal.* A form belongs to the session of its filing day, or to the last one before it. A
   session to which a form belongs gives a signal when the forms of that session and of the 5
   before it show 2 buyers or more and US$100,000 or more in all.
6. *Quiet time.* After a signal the company gives none in the next 60 sessions, whether or not the
   share could be bought. The first session after that to which a form belongs can signal again,
   and forms filed in the quiet time still count in its 6 sessions.
7. *Dates.* Signals, not buys, count from 1 January 2019 to 30 September 2026, where the SEC's
   newest file ends. The forms from October 2018 are read too, so that a signal late in 2018 keeps
   its quiet time.
8. *Which share.* On each list, the company's share with the most dollars traded a day over its
   own last 20 prices, up to the close of the signal's session. One with fewer than 20 prices is
   passed over; a tie goes to the first ticker. If that share cannot be bought there is no trade.
9. *Buying and selling.* Bought at the open of the next session. A form sent by 10 pm in New York
   carries that day's date, so that is the first open everybody could use. Sold at the first open
   after 21 daily prices, volume or none, the day of the buy counted as the first.
10. *The lists.* The scanner's list is the one the bot loads on the day of the run. The long one is
    Nasdaq Trader's two files on NASDAQ (all tiers), NYSE and NYSE American, read the same day,
    without ETFs, test names, companies marked as in trouble, tickers that are not only letters and
    digits, and names the bot's two name tests refuse (funds, listed products; no sector is used).
    The long list is one market: similar shares come from all of it, and floors and fees are the
    bot's NASDAQ ones. Both lists use one calendar of sessions, made from every share on the long
    one.
11. *Everything else* is the exam of 23 December with its twelve changes: which shares can be
    bought on a day, $2,500 a trade, one open trade a share, fees, similar shares, the score by
    month, wrong prices, too few to judge under 24 months. What it says about targets does not
    apply here, and what it says about stops only to the order in 14. Condition 4 does apply. All
    fourteen lines cover the same 96 months.
12. *The marking is marked first.* 200 blind runs go through it before any answer is read: the same
    days and holding times on both lists, but other names. In 100 of them each name is drawn from
    all the shares the 20 similar ones were picked from; in the other 100 from the 20 most like the
    real one, which is the harder check. Each blind name is then compared with its own 20 similar
    shares, picked afresh; for a name drawn from the 20, the real share is never among them
    (change 1). They are marked on condition 1. Each run gets its own bar, made the same
    way from the twelve lines of 23 December and that run's own two. No answer counts if more than
    8 of the 200 pass on either list (luck gives 1 or 2), or if the 100 leads of either kind on
    either list, each counted in its own errors, average more than 0.5 above or below zero. The
    result is then NO ANSWER, and it stands. It is run again only if a plain mistake is found, as
    above, and both answers are printed.
13. *Two copies.* The exam is written twice, the second time from this text alone. On the same
    prices every trade, both verdicts and what the blind runs say of the marking must agree, or no
    answer counts.
14. *Printed beside it, never judged:* each year; the same signals sold after 60 and after 120 daily
    prices (a share still held is not bought again); the same trades with an order resting 25%
    under the price paid, the widest stop the bot allows; how many signals had fewer than two
    buyers who paid US$10,000; how much came from the five best trades; money in the market and the
    yearly gain on it.

Six reviewers went through the drafts before this was pushed. Among other things they found that
dividends would have thrown honest bank purchases out of the early years, that two people could not
have built the same thing from it, and that with the 60 sessions it had then the exam could hardly
have seen an edge of the size others measured. The month came in then.

**Changes to the pass mark after it was first pushed.** One, made on 24 December before any real
price was run, on made-up prices only:

1. *A blind name out of the 20 is never compared with the real share* (point 12). As first written,
   a name drawn from the real share's 20 similar ones was compared with its own 20, and in about
   nine cases in ten the real share was one of those. If the rule works, the blind names then trail
   the real shares, the average falls below zero, and the check reads NO ANSWER although nothing is
   wrong with the marking: the better the rule, the surer it was thrown out. Counted on 14 made-up
   markets with a gain of 3% a trade put into the prices: all 14 passed the six conditions, and 7
   of them read NO ANSWER. With the real share kept out, none did. Where the rule earns nothing the
   check reads as before (a needless NO ANSWER about once in 100 runs, either way). This makes it
   easier for a rule that works to get an answer, and no easier to pass: the six conditions and the
   bar did not move.

*Read the same way by both copies.* The exam was built twice, apart, and the two were laid side by
side on 32 made-up markets before a real price was run. They differed in five places. Each was
settled by a sentence that was already there, and none was a choice between a kind and a strict
reading:

- A company whose share is on the list but has no price at all counts as "fewer than 20 prices" (8).
- Dollars are added up exactly: US$99,999.99999 is not US$100,000 (5).
- A trade still open when its share's prices stop counts at the last of them, also when that price
  is from a day the market was shut (change 11 of 23 December).
- What a share moved on such a day is part of its next daily move, so it still counts when the
  similar shares are picked (change 11).
- A wrong price beside a price from such a day is still found, and the shut-day price still counts
  when the money is followed (change 11).

### What it said (run 51529206070, 24 Dec 2026): NOT SHOWN on both lists

One run, on real prices, 24 Dec at 5:44 pm Melbourne. The second copy recounted it from the same
prices (run 51530189106): the same 3,738 signals, the same trades, the same figures and both
verdicts, so by point 13 the answer counts. Prices came for 1,242 of 1,242 names on the scanner's
list and 5,411 of 5,414 on the long one, every piece priced to the same day.

| list | verdict | trades | lead a trade over similar shares | most likely between | errors (bar 2.62) | failed |
|---|---|---|---|---|---|---|
| The scanner's NASDAQ list | NOT SHOWN | 716 | +1.64% | +0.46% to +2.81% | +2.79 | 3 |
| All US shares | NOT SHOWN | 2,300 | +0.52% | -0.58% to +1.62% | +0.94 | 1, 3, 5 |

- **The marking passed its own check.** Of 200 blind runs none passed on either list in the first
  copy (one in the second), and the furthest average lay 0.44 errors from zero where 0.5 is
  allowed (0.26 in the second copy).
- **The scanner's list missed by one condition.** It cleared the bar against similar shares, in
  both halves of the years, against shares with the same past year (+1.40%) and with the money
  made the same (2.81 errors). It failed condition 3: after fees it was US$400 BEHIND the index
  fund over the early years (2019 to 2022), and US$8,200 ahead over the late ones. Year by year
  against QQQ it was ahead in 2019, 2021 and 2025 and behind in the other five.
- **It leans on a few trades and one year.** Without its best 5 trades of 716 the lead is +0.88%
  (53% of it left), and 2025 alone gave +6.17% a trade over 115 trades.
- **All US shares:** a lead of +0.52% with an error of 0.55, which luck gives easily.
- **Never judged, printed beside it:** sold after 60 daily prices +2.18% a trade (1.98 errors) and
  after 120 +2.62% (1.20) on the scanner's list; with an order resting 25% under the price paid
  +1.30%.
- **One oddity, not chased:** 8.0% of the purchases typed on 2026's forms lay more than 20% from the
  close that day (1.0% to 3.8% in the other years). Those purchases count for nothing, so it can
  only have cost the rule signals.

**What follows, as written before the run.** It passed on neither list, so I stop looking for a
rule in US company news. Nothing in the rule or the lists is changed and tried again: a near miss
is what one of fourteen lines is expected to give now and then, and a second try with the fund
condition loosened would be a pass mark written after the answer. The profit rule was dropped
untested, not shown to fail. The honest thing to automate stays a regular index-fund purchase.
The years before 2019 stay unopened.

## 24 Dec 2026: his rulings on numbers 3 to 20 and 22 ("Yes on all")

He was walked through the list in `docs/YOUR_DECISIONS_2026-12-23.md` with a pick beside each
number and answered "Yes on all": every pick stands as written there.

**Done at once (no trade rule moves):**

- **9.** A reused cached frame is judged at its own fetch time, so an earlier price is never
  published as the close.
- **10.** ASX coverage is shown over the lines a feed can price, amber under 95%.
- **11.** PhaseMap 1.4.1: the leftover quiet range, one-price bands, no halt tag without a volume
  feed.
- **18.** The five checkpoint lines are frozen, with line E at 2.5 standard errors. They were
  drafted for hc4-3 and read hc4-4's entries, because hc4-3 ended within days on his order.
- **22.** The first-target hit rate and Ignition's ASX replay are said not to be an edge, and the
  "Liquidity is the edge" card is reworded.

**Approved for the next cycle, hc4-4 (no rule changes mid-cycle; they land together):**

- **3.** Premier Investments (PMV) and NZ King Salmon (NZK) may be traded again.
- **4.** The fund words are matched as whole words (Netflix, Wintrust, Trustmark, TrustCo back in).
- **5.** GAIN, CSWC, NMFC, HRZN, RWAY and WAFDP are kept out. The open GAIN trade stays as taken.
- **6.** The eight NASDAQ property trusts are kept out (AGNC, EQIX, GLPI, LAMR, LINE, PECO, REG,
  SBAC).
- **7.** Asset managers' ordinary shares (PAX, VINP, NGI): no ruling given; they stay out.
- **8.** SPYX and QQQX leave the crypto list.
- **12.** A fill booked after the bell is priced at the next day's open, and ASX alerts wait for the
  4:40 pm scan.
- **13.** A buy needs that share's own price for the day.
- **14.** A sale waits up to two sessions for the share's own price, then closes at the last one
  and marks the row.
- **15.** Reward against risk is checked again at the fill for reclaims too, as a stricter rule.

**Turned down:** 16 (a 7-day wait after a time stop) and 17 (the 3D reclaim stays out).
**Not now:** 20 (a phone screen for watching the bot).

**19, the bar for real money: yes, and it waits for his four figures** (account size, the size of
a trade, the loss that pauses it, the date we stop trying). The evidence half is set as corrected
on 23 Dec: positive after real broker fees, ahead of a share about as jumpy bought the same day,
and ahead of an index fund held on the same days, in both halves, with line E passed for that
market's own entries.

**His figures for 19 (24 Dec, later the same day):** the account is A$100,000 and one trade is
A$2,000. Still to come from him: the loss that pauses a live bot until he restarts it by hand, and
the date an unproven system is put away. The bar is not set until all four are in.

## The bar for real money (set by him, 24 Dec 2026; his number 19)

All four of his figures are in ("Acc size 100k, 1 trade is 2k", then "Yes, set both as proposed").
Nothing below switches anything on: no live key is set and the bot stays on paper. It says what
has to be true first, and what stops it afterwards.

1. **The evidence, market by market.** Both halves must hold for a market before a dollar goes in:
   - *Live:* the GO line (line E of the checkpoint register) is passed on that market's own
     entries: the average R, less 2.5 standard errors, is above zero.
   - *Replay:* over every name and ten years the rules are positive after real broker fees, ahead
     of a share about as jumpy bought the same day, and ahead of an index fund held on the same
     days, in both halves of the history. Beating random days does not count.
   - Today no market passes either half.
2. **The account.** A$100,000, and A$2,000 a trade. That is at most 50 trades open at once (the
   paper book runs 60 at $2,500); the paper settings do not change.
3. **The pause.** When the account is A$10,000 below its starting balance (10%), a live bot opens
   nothing new until he restarts it by hand. The daily and weekly loss guards stay underneath it.
   Open trades run to their own exits; the pause never sells.
4. **The stop date: 31 December 2027.** If no market has passed item 1 by then, the bot is put
   away. It is not tuned and tried again.

Changing any of the four is his ruling, written here with its date.

## 24 Dec 2026: cycle hc4-4 starts

Viv was walked through items 3 to 20 and 22 of the overnight review and said
"Yes on all", then "Start hc4-4 when built". hc4-3 ended that day (it ran 22
to 24 Dec). Its open rows keep their tag and run to their exits under the
rules they were opened with, but for the one rule below that covers every
open row (the sale rule, item 14). Each rule has its own switch in
`scanner/config.py`. The tests are `tests/test_hc44_rules.py` and
`tests/test_product_rule_universe.py`.

**Which names the bot buys**

- **3. PMV and NZK are ordinary companies.** A name with "Investments
  Limited" or "Investment Company" in it counts as a listed investment
  company only when its sector is blank, "Financial Services", "Not Applic"
  or "Class Pend". Every real one keeps its refusal.
- **4. The fund words are whole words.** "ETF" no longer matches inside
  "Netflix", "TRUST" inside "Wintrust" or "Trustmark". Free to trade: NFLX,
  WTFC, TRMK, TRST, ARC, ITS. Nothing new is refused by this.
- **5. More listed products are refused:** any listing whose class is
  "Business Development Company" or exactly "Depositary Shares" (GAIN,
  WAFDP), and by ticker CSWC, NMFC, HRZN and RWAY. The GAIN row already open
  stays.
- **6. Eight NASDAQ REITs that are listed as common stock are refused by
  ticker:** AGNC, EQIX, GLPI, LAMR, LINE, PECO, REG, SBAC. The list is
  NASDAQ's only: the ASX has its own REG.
- **7. No ruling.** PAX, VINP and NGI stay refused. Nothing was done.
- **8. SPYX and QQQX are out of the crypto universe** (tokens that track an
  index fund).

Twenty-two names changed in the test's list of 145, and no other.

**When the bot buys and sells**

- **12a. A buy found after the bell waits for the next open.** A stock scan
  that lands after the closing bell (16:00 to 16:15) reads the day's close,
  a price no order sent then could get. How it was built:
  - The plan goes through every check a fill goes through at that close. If
    it passes, nothing is bought. The buy is noted on that market's own book
    file, in a list called `pending`: the name, the day, the day it is due
    (the market's next session), the close that was not taken, and the one
    plan the bot had walked to.
  - A noted buy holds no slot and is not a position. It is not in the
    combined book or on the site.
  - On the due day the buy is decided ONCE: by the first scan in the
    regular session that has the share's own price bar for that day, freshly
    downloaded. Until that scan (no bar of its own yet, or only a saved
    copy of its prices) it waits.
  - That scan reads everything again as it stands then: the name rules, the
    loss guard, the caps (60 open, the dollar cap, six a sector), one per
    company, the cooldown and earnings. Then it fills at that day's OPEN,
    read from the share's own daily bar, through the same code every fill
    uses. So the stop must be 1% to 25% from the open, and the reward from
    the open must still be 1.5 or more.
  - If any of those says no, the noted buy ends there, with the reason. A
    full book or a halted book ends it too: it does not wait for room,
    because a later scan could not get the open.
  - An open at or under the stop, or at or past the first target, is
    refused, and the noted buy ends.
  - Once the regular session has shut it is never filled. Not filled by the
    end of that session: it is dropped ("lapsed").
  - While a buy is noted the bot does not buy that name any other way. And
    when a noted buy ends on its due day without a fill, the bot does not
    buy that name at all for the rest of that market day, on that scan or a
    later one. The next day is a new day.
  - The two dates on a noted buy must be plain dates, and the due day must
    be the market's first session after the day it was noted. One that is
    not is dropped by the next scan, and `--verify` fails on it.
  - What became of each noted buy is kept on the book (`pending_done`, the
    newest 200). `--verify` checks the `pending` list on every scan.
  - The filled row carries `intent` (the day it was noted and the close
    that was not taken) and never the after-the-bell flag.
- **12b. ASX alerts wait for the final bar.** The alert pass skips the ASX
  when its scan is stamped from 16:00 and before 16:40 Sydney, that stamp
  is from today (Sydney), and it is not yet 16:40 Sydney. A stamp from an
  earlier day never waits. The closing scan's pass logs what still lines
  up.
- **13. A buy needs the share's own bar for the day.** If the share has no
  price bar dated today, the price on hand is an earlier day's close, and
  nothing is bought. The next scan tries again. Stocks only.
- **14. A sale needs it too, on every open row.** No stop, target, trail or
  time stop is booked for a share with no price bar of its own for the day.
  One way out, so a halted share is not held for good: once the share has
  gone two full sessions without a trade, a sale that is DUE is booked at
  the last traded price. Due means the stop is hit at that price, or the
  28-day time stop has come. That price is the close of the last bar the
  share traded in, never a later filler bar's (a halted share's empty days
  can sit under a stop no trade ever reached). The row keeps its real
  reason (stop or time) and carries a mark, `stale_close`, with the date of
  that last trade and the sessions counted. No target is banked that way.
  Hand closes are never held back.
  - The wait has an end. The first market day a due sale is held is
    written on the row (`sale_hold`). Two full sessions after that day the
    way out opens whatever the volume figures say. That covers a feed that
    runs one session behind, a volume that cannot be read, and prices with
    no volume at all. The mark is taken off when the share's own bar turns
    up or the sale is booked.
- **15. A reclaim's reward is measured again at the fill,** as a break's
  has been since hc4-2. Under 1.5 from the real fill, no buy.
- **16 and 17 were turned down** (a 7-day wait after a time stop; the 3D
  reclaim stays out). Nothing was built.

**What the replay can and cannot say about these.** The replay leaves out
the same names the bot refuses, the ticker lists included, and re-checks a
reclaim's reward at the fill. It cannot test 12a, 13 or 14: it already buys
at the next open and only ever trades on a share's own bars. Item 4 changes
which names are in the replay's list before its draw, so its sample is not
the 23 Dec one.

**Limits, said plainly**

- A noted buy is priced at the open even when the first scan with the
  share's bar runs an hour later, or late in the session. The replay prices
  its buys the same way.
- The lowest price and the two turnover checks are not read again at the
  open. They were read when the buy was noted, the evening before.
- If the due day turns out to have no price bars at all (a closure nobody
  listed, or a dead feed), the noted buy lapses.
- If a closure is added to the table between the day a buy is noted and its
  due day, the next scan drops the noted buy (its due day is no longer the
  next session).
- The fund words match whole words, so the plurals ("Funds", "REITs") are
  caught only by the sector label. RFF and C2F are refused today, as
  before.
- The test for a listed investment company's sector is an exact match on
  four labels (blank, "Financial Services", "Not Applic", "Class Pend").
- A share whose feed stays a session behind can have a due stop held for up
  to two full sessions before the way out opens.
- "Own bar" means any bar dated today, even one with no volume.
- hc4-4's checkpoint lines are PR-17 to PR-21 ("hc4-4 register (frozen 24
  Dec 2026)" above). They were frozen before these rules were built.

## 25 Dec 2026: which setups pay best? ("perhaps make them a rainbow color")

Viv, 25 Dec: "Lets see if there's anything else we can do on the googy scanner to really highlight
statistically which trades pay best or have the best probability.. perhaps make them a rainbow
color or something im not sure". **Display only: no trade rule, grade, gate, order or book row
moves, and the bot never reads any of it.**

### The test, written before the later years were opened

Written and pushed on 25 Dec, before any result of a signal after 30 June 2022 was looked at in
this work. A statistician and a trader drafted it apart; it is what the two agreed on, and my own
choices are marked (*). It may be changed only before the later years are opened, and any change is
logged at the end of this part.

**What was known before.** Chance and pay are two different lists. On made-up prices with nothing
in them, plans shaped like the deck's reach target 1 anywhere from 2 to 65 times in 100, by
distance alone, and every group averages nothing. A colour by chance would mark near targets, not
good trades. So the colour has to be about money, and the chance is printed beside it.

**The trades.**

1. The bars of the four-way test (run 51259261754): 2,928 ASX and NASDAQ shares still listed today,
   ten years of days to 22 Dec 2026. No crypto, no shorts, no 4H plans.
2. Every LONG row the engine makes of them, on its headline plan (1W, 3D or 1D), graded A+ or A at
   that close (the raw grade after the reward check, nothing held over). Kept only if: the share has
   250 sessions of prices and traded that day; its turnover and price clear the bot's own floors;
   target 1 is at least 1% away and at least a quarter of the risk; the next open is above the stop
   and below target 1; the stop is 1% to 25% under the price paid. Left out: a plan whose average is
   short only because the download starts late, and a share with a move past four times in a day in
   the 250 sessions before or while held.
3. One setup counts once: a share's first such row, then nothing from that share until that trade's
   day-29 close.

**How a trade is read.** Bought at the next open and run by the live rules, read at its DAY-29
CLOSE, the first session more than 28 days after the buy: what was banked by then plus the rest at
that close, after the replay's fees (stops filled at the stop, or at the open when jumped). In R,
and in % of the money put in. "Reached target 1" means before the stop and by that close. So no
winner is left out for being open.

**The years.** Open for searching: signals to 30 June 2022 (13,211 setups). July 2022 is dropped as
a gap. **Locked: 1 Aug 2022 to 31 Oct 2026, 51 months.** First half to Aug 2024, second from Sep 2024.

**What goes in.** Any number of ideas may be tried on the open years, and how many is written down.
ONE forecast of pay and ONE forecast of chance go to the locked years, once, their files frozen
first (their fingerprints are added below). A forecast may use the plan's own levels and the share's
own prices and volume up to that close, 12 facts at most, and the share's place in its market that
day. Not allowed: anything that is the same for every share on a day (that is the breadth idea,
dropped on 23 Dec), anything that counts the calendar, the sector, the name. It is refitted each 1
January on setups finished before that day (first on those finished by 31 July 2022). It cuts each
market into five bands at the fifths of the forecasts it gives to the setups of the 12 months before
the fit, so the deck could have done exactly the same on the day.

**The gap** is the top band's average less the bottom band's, both markets together, each setup
first measured against the average of all setups of its market and month (so a good month is no
credit). Its error comes from how much the 51 months differ.

**Pay: what earns a colour.**

| | Full rainbow | On trial (*) |
|---|---|---|
| Gap in R | 3 errors or more | 2 errors or more |
| Gap in % of the money | 2 errors or more | 1 error or more |
| Above zero in R and in % on the ASX, on NASDAQ, in the first half and in the second | all | all |
| The top band's own average is above that of all setups, and above zero in % after the assumed broker minimum | yes | yes |
| The marks as he would see them (at most three rows a market a day from the top band) did better than that day's other rows, in R and in % | yes | yes |

Anything less: no colour. On the open setups with their results shuffled inside each month, luck
earned the full rainbow 2 times in 1,000 and a mark on trial 17 to 18 times in 1,000; a true gap of
0.10R earned one or the other 95 times in 100, one of 0.05R 50 to 57 times.

A market whose own top band averages under zero after the broker minimum shows no colour (*).

**Beside a similar share.** The same top band beside the 20 shares most alike in daily movement and
turnover, bought the same day and sold on the same days, and beside an index fund. Neither decides
the colour (*): the question here is which rows of the deck pay best, not whether the deck beats the
market, and that answer stays the one of 23 Dec. Both are said in the words under it.

**Chance: what earns a number.** The forecast chance of reaching target 1 is printed only if, on the
locked years, said and was agree within 4 in 100 together, within 6 in each market and each half and
within 7 in each band, and the top band reached target 1 at least 15 in 100 more often than the
bottom one. It is printed with the plain distance chance beside it, never as a colour, and with what
the chance bands paid.

**The marking is marked first.** 200 shuffles of the locked results inside each month: no more than
3 may earn the full rainbow and no more than 10 a mark on trial, or there is no answer. A planted
gap of 0.20R must earn a mark in at least 18 of 20. 500 forecasts made again from prices cut at the
signal day must come out the same.

**Two copies.** A second copy is built from this text alone, by someone who has not read the first.
No answer counts until both find the same setups and the same verdicts.

**What the site shows.** Full rainbow: a rainbow edge on the marked rows, with their average and how
many made money. On trial: the same edge, thinner, and the words "on trial". No colour earned: no
row is coloured, and the page says so in one sentence. In every case the old green, amber and red
dots on Reclaim, Retest and Break go: they come from another, smaller replay without the 28-day clock
and could contradict it on the same screen.

**Marking it forward.** From its first day every marked and unmarked setup is written down once, on
the day it is first seen, and read at its own day-29 close. Read after 6, 12 and 24 whole months of
signals, not every day. The colour comes off if at 12 or 24 months the marked rows are behind the
rest.

**What I am not blind to.** The full replay by year and by setup, 23 rule changes, nine ideas and
the live book since June are known. Half of these names were searched up to December 2022 on 23 Dec,
so the gap from January 2023 on is printed apart. Only shares still listed today are in it, which is
kind to jumpy, cheap and fallen shares.

**Changes to the test after it was first written** (it was pushed on 25 Dec at 00:22 UTC; no
later year has been opened):

1. *Finished* means that the trade's day-29 close lies before the day of the fit, whatever became
   of the trade earlier. Counting a stopped trade as finished sooner would teach the forecast from
   the losers first.
2. *The fifths* are cut from the finished setups signalled in the 396 days before the fit, which is
   twelve months of them.
3. *The next setup* of a share may come on the day of the last one's day-29 close, not before.
4. *That day's other rows*, for the marks as he would see them, are the judged rows of the same
   market and day that carry no mark. A share's marked row counts once until its day-29 close.
5. **The yardstick was wrong, and is replaced (25 Dec, 01:15 UTC).** A setup was to be measured
   against the average of its market's MONTH. That average holds days after the signal, so any score
   that only knows "the market has just fallen" looks good by arithmetic. Six of the eleven agents
   searching the open years found it by themselves and showed it on made-up prices with nothing in
   them (3 to 6 errors, where the truth is zero). Each setup is now measured against the average of
   THAT DAY's judged rows of its market, itself included: the list he would have been looking at.
   On the same made-up prices that reads zero. The errors still come from the months.
6. *July 2022* does not exist for the exam: its rows are neither judged, nor hold a share's place,
   nor teach a forecast.
7. *A share already marked keeps its place* among the day's three, and is not counted again.
8. *An exact touch counts.* Bars and levels sit on one grid (steps of 0.005%), so a low equal to the
   stop, or a high equal to a target, is a touch. The price floor is asked at the close and again at
   the price paid.
9. *The shuffles* hand the setups' results, each already measured against its own day, to other
   setups of the same market and month.
10. **The yardstick again (25 Dec, 01:20 UTC): every row, on every evening.** With point 5 the
    exam's own self-check still failed: with the results shuffled, 9 in 100 earned a mark on trial
    where 2 should. A share's FIRST day on the list does a little better or worse than its later
    days, by month, and that alone gave some scores a head start of up to one error. So the gap is
    now read on every judged row of the period, not on first days only: each row against the average
    of that evening's judged rows of its market, itself included. A score that is the same for the
    whole list then reads exactly zero. The errors still come from the months, which also covers a
    share that sits on the list for days. The shuffles hand each row's results to another row of the
    same market and evening. In 200 shuffles the average is now zero, one earned the full rainbow and
    four a mark on trial. Setups counted once (point 3) stay the count for every average, for the
    chance and for the marks as he would see them.
11. *Luck and power, worked out again for the final yardstick* (the figures under the table above
    belong to the first one). Made-up scores that stay with a share for a quarter, put on the real
    open results, 51 months: luck earns the full rainbow 1 time in 1,000 and a mark on trial 22
    times in 1,000. A true gap of 0.05R earns the full rainbow 40 times in 100 and a mark on trial
    another 27; one of 0.10R earns one or the other 96 times in 100.
12. **After an audit of the table (25 Dec, 01:30 UTC; an agent rebuilt all 131,146 lines from the
    prices with its own code: 99.7% agree, and every difference has a name).** Still nothing later
    than July 2022 has been opened.
    - *The error was 10% to 20% too small.* A trade runs 29 days, so a month and the next share
      market days. Twice the sum of each month's part times the next month's is now added to the
      squared error, which never falls below the plain sum.
    - *A crash while held counts.* A share is left out for a move past four times in the 250
      sessions BEFORE the signal, not while held: that is known only afterwards, and the three
      cases in the open years were real company news.
    - The share must have traded on the day of the buy as well as on the day of the signal.
    - *Every line of the table above must hold,* the broker minimum and the marks included. (Copy A
      printed those two and did not apply them; copy B caught it.)
13. **The chance: one formula, three numbers, nothing fitted.** It takes the plan's two distances
    and the share's usual day and works out how often a price with no skill in it makes money,
    reaches target 1 before the stop, or is stopped first, inside 28 days. It is therefore its own
    "plain distance chance". Each of the three is printed only if it passes: said and was within 6 in
    100 together, within 8 in each market and within 10 in each half; within 7 in each band once the
    overall miss is taken off; the top fifth ahead of the bottom one by at least 15 in 100 (target 1,
    stopped) or 10 (makes money). The first limits (4, 6 and 6) would have failed a right forecast
    about one time in three: in the open years the whole list did up to 12 in 100 better or worse
    than said in single half-years, because the market rose or fell, and no forecast can know that.
14. **One test per market, and the forecast is a place on the evening's own list (25 Dec, 01:50
    UTC; still nothing later than July 2022 opened).** An audit of luck read 94 facts on the open
    years against 1,000 made-up tables. On the ASX one thing stands above luck: calm shares. On
    NASDAQ nothing does. One verdict for both would hide the first or colour the second on borrowed
    proof, so from here each market earns its own colour or none.
    - *The forecast of pay, frozen.* **ASX: calm.** The usual daily range: Wilder's 14-day average
      true range on the last close (the scan's own `indicators.atr`), divided by that close; the
      smaller the better. **NASDAQ: the crowd's price.** The last close against the average price of
      the share's ten busiest days (most shares traded) of the last 250 sessions, the signal day
      among them, at least 200 needed; a day's price is (high + low + close) / 3, the average is
      geometric, and of two days with the same volume the earlier counts first; the further above the
      better. Nothing in either is fitted, so there is nothing to refit in January.
    - *The place.* Each evening the judged rows of a market are ranked on that number, the best last:
      place = (rank - 0.5) / how many, equal numbers sharing their average rank. The band is the whole
      part of five times the place, so the top band is a place of 0.8 or more. This replaces the edges
      cut from the past year's setups: the top band is simply the best fifth of tonight's list.
      A setup counted once keeps the band of its first day. Marks: the top band, best first, at most
      three.
    - *A price held at a bid is not calm.* On the ASX a share whose usual daily range is under 1% of its
      price is left out of the ranking: no band, no mark, and it is not counted among the evening's
      rows. A takeover target sits still at the offer, and the test cannot see that trap, because
      finished takeovers have left the list. No judged row of the open years was under 1.03%.
    - *Each market alone,* over the whole period and in each half. Full rainbow: the gap 3 errors or
      more in R and 2 or more in %. On trial: 2.25 errors or more in R (it was 2: there are two chances
      now) and 1 or more in %. Above zero in R and in % in both halves. Then that market's own rows
      must meet the rest of the table: its top band's average (setups counted once) above that of all
      its setups in R and in %, and above zero in % after the broker minimum; its marks ahead of that
      day's other rows in R and in %.
    - *The self-check,* in each market, on the gap's own lines (its errors, and its signs in both halves;
      made-up results say nothing about a broker): 1,000 shuffles, no more than 10 earning the full
      rainbow and no more than 40 a mark on trial; a planted 0.20R earning one at least 18 times in 20.
      If it fails, that market has no answer. (The two copies read this line differently; that is all
      they differed on. On 51 open months they found the same 53,691 judged rows and 12,793 setups, the
      same band for every one, and results within 0.0002R of each other.)
    - *Luck and power* (made-up numbers that stay with a share for a quarter, on the real open results
      of 51 months, every line of the table applied): luck earns a mark 3 times in 1,000 on the ASX and
      15 in 1,000 on NASDAQ. A true gap of 0.15R earns one 46 times in 100 on the ASX, where the broker
      minimum is the hard line, and always on NASDAQ; one of 0.05R, once in 100 and 45 times.
    - *What the open years said of it* (April 2018 to June 2022, 51 months, so these are flattered):
      ASX +0.23R and +2.5% between the bands, 5.5 and 4.4 errors, above zero in every year; the calmest
      fifth made money 59 times in 100, the jumpiest 44. Inside one sector and month it is still
      +0.15R and +1.5% (4.8 and 4.2 errors), without miners and energy +0.24R, and it is above zero in
      months the market fell, stood still and rose. NASDAQ +0.04R and +0.8%, 1.6 and 2.6 errors: no
      colour there. The ASX band is the big steady companies (Suncorp, Transurban, Brambles, CSL), 138
      different shares; no fund among them.
    - *How many tries.* The eleven searchers add up to about 4,600 tried forms, so an open-year figure
      proves nothing by itself. That is what the locked years are for.

**Frozen, 25 Dec, 01:54 UTC, before a single later result was looked at.** The rules above, the two
copies' programs (first 16 signs of each file's sha256) and the site's own `scanner/plan_odds.py`, which
must give the same numbers as the exam on 500 rows whose prices are cut at the signal day.
Copy A: exam14.py 5c3b435fc3b276a7, exam.py 72d8c144d4a383e8, lib3.py 9457155c30e81b61,
make_table3.py 5f646f400648301d, chance_three.py f0b2d4662f9c3f0b.
Copy B: b_exam14.py 56291242e00fa439, b_market.py 41981837d1b75f44, b_pay.py d4ad7ac56e1f4f2e,
b_judge.py 34862f3565297d09, b_mark.py 356f3cdeed8168fb, b_trades.py ad231c12993145fa, b_bars.py
71740801613d4114, chance_formula.py 5852718ee876e7d9.

### What it said (opened once, 25 Dec 2026, 01:55 UTC)

Both copies found the same 91,903 judged rows and 18,812 setups (ASX 5,413, NASDAQ 13,399), the same
band for every one, and the same answers to the last printed figure. Every self-check held in both.

**Which setups pay best: nothing earned a colour, in either market.**

| Best fifth of the evening's list less the worst | ASX, calm shares | NASDAQ, above the crowd's price |
|---|---|---|
| In R (error) | +0.058 (0.059): 1.0 errors, 2.25 needed | +0.015 (0.024): 0.6 errors |
| In % of the money (error) | +0.63 (0.82): 0.8 errors | +0.28 (0.31): 0.9 errors |
| First half, second half, in R | +0.02, +0.09 | +0.02, +0.01 |
| The best fifth by itself, after the broker minimum | -0.2% | +0.6% |
| Three marks an evening against the rest, in R (error) | +0.03 (0.04) | -0.02 (0.03) |
| Made money, worst fifth to best, in 100 | 49, 49, 52, 56, 56 | 51, 51, 54, 54, 53 |

On the ASX the open years had said +0.23R at 5.5 errors, above zero in every year, with the sector held
and in every kind of market. A quarter of it was left, no bigger than its own error: +0.35R in 2026,
-0.14R in 2025, and 0.00R to +0.06R in the three years before. That is what the locked years were for.
Before fees, a trade of the best fifth made 0.1% less than similar shares bought the same day on the
ASX and 0.1% more on NASDAQ (error 0.2 on both), and 0.2% and 0.3% less than an index fund held the same
days (errors 0.2 and 0.5).

**How often a plan wins: all three chances passed, far inside their limits.**

| It said, in 100 | 40 | 45 | 50 | 55 | 60 | 65 | 70 |
|---|---|---|---|---|---|---|---|
| Made money | 40 | 46 | 51 | 53 | 61 | 64 | 67 |
| Setups | 447 | 1,532 | 9,122 | 4,511 | 1,595 | 1,150 | 253 |
| Average a trade after fees | +0.1% | 0.0% | +0.4% | +0.2% | +0.2% | +0.1% | -0.5% |

- *Makes money:* said 52.5, was 52.4. ASX 52.3 and 51.4, NASDAQ 52.6 and 52.8. The worst half-year was
  3 apart (up to 13 in the open years, when the market fell or ran).
- *Reaches target 1:* said 33.8, was 33.5; by fifth 9, 21, 32, 45, 63 and 8, 21, 30, 45, 64.
- *Stopped first:* said 24.0, was 23.8; by fifth 6, 15, 23, 31, 45 and 7, 15, 23, 31, 43.

**A high chance did not pay more.** The 2,998 setups it put at 60 or more won 63 times in 100, but the
wins were small: +3.6% against losses of 5.8%, +0.1% a trade. The rest won 50 in 100, +8.6% against
8.2%, +0.3% a trade. The two are level inside their errors. A high chance means a near target.

**And a broker's minimum eats a small win.** "Made money" is after the replay's fees, about 0.1% there and
back. At the assumed minimum of A$6 a deal on A$2,500, the ASX setups it put at 60 or more made money 45
times in 100, not 65, and the rest 47. On NASDAQ, at US$1 a deal, 62 becomes 60. The chance is also for a
buy at the last close: on the lists of 22 December all 22 rows at 60 or more would have read under 60
from their plan's own IN price, because the price had already run towards target 1.

**So the deck prints the chance and colours nothing.** Every armed A+ or A long on the ASX and NASDAQ
that the test would have judged carries "55% win" under its price, to the nearest 5, in one plain style
whatever the number; the sort button has ODDS after SCORE; the opened row says all three chances and
what a high one means. Section 8 of the system page carries the table above, the broker's minimum and
that no kind of setup earned a colour. The old green, amber and red dots are gone. Not built, because
nothing earned it: the rainbow edge and the ledger that was to follow it.

One guard was added after the exam, for the reason in point 14: a share whose usual daily range is under
1% of its price gets no chance either. That is a price held at a bid: the formula put one at 65 in 100
with its target 1 32% away. The test had one such setup in 18,812, so no figure above moves.

**Settled by it.** No more looking among the deck's own facts, prices and volumes for which A+ or A
setups pay best: about 4,600 forms were tried, the best for each market was tested once, and neither is
re-tuned and tried again. A near miss is not shown as a finding. The years after July 2022 are used up:
a next idea needs new data or new years. The chance is never worded, coloured or ranked as if a high
one paid more. **His call, whenever he likes:** a rainbow on the 60-and-over rows that says "most
likely to win" and no more than that.

## 25 Dec 2026: the win number on coins, and a key that says what it means

Viv, 25 Dec: "There needs to be a key somewhere to indicate what 45% win acutally means / I want the
nubmers to run on crypto nasdaq asap so if that means you trigger a fresh scan for them now do it".
**Display only, as before: no trade rule, grade, gate, order or book row moves, and the bot never reads
the number.**

NASDAQ's near stops needed no change, only a scan: started 25 Dec 03:31 UTC at his word, on Thursday's
closing prices (checked first: 36 of 36 names still read them). 71 of its 112 armed A+ and A longs carried a
number then. The exchange was shut, so the book did not move. Its far stops came with the rest of this section.

### The test on coins, written before the later years were opened

Written and pushed on 25 Dec, before any result of a coin signal after 30 June 2022 was looked at in this
work. The shares' test had no coin in it, so a number on a coin would have been a guess.

1. **The formula is the shares' own.** Two things in it change, because they must: a coin trades every
   day, so 28 calendar days are 28 days of prices and not 21, and fees there and back are the replay's for
   coins, 0.28%. A coin's own daily move (0.65 of its range, not 0.68) and its own two speeds (1.6 apart,
   not 1.4), measured on prices to June 2022, were tried on the open years and not taken: they moved no
   average by more than 3 in 100.
2. **The trades.** The full replay's stored coins (23 Dec: 152 coins still traded today, less SPYX and
   QQQX, which the scan has since dropped), daily bars in UTC days. Every LONG row graded A+ or A with an
   armed plan, on its headline plan (the bot's walk, 1W reclaim or break and then 1D break, else the first
   armed of 1W, 3D, 1D). Kept if: 250 days of prices come before it; its average turnover over 20 days is US$3,000,000
   or more; the stop is 1% to 25% under the close, and again under the price paid; target 1 is at least 1%
   away and at least a quarter of the risk; its usual daily range (Wilder's 14-day average true range over
   the close) is 1% or more; no day moved past four times in the 250 before; the next open is above the stop and
   below target 1. One coin counts once, until that trade's day-29 close.
3. **How a trade is read.** As for shares: bought at the next open, run by the live rules, read at the
   first close that is 29 days or more after the buy, after the replay's fees (stops filled at the stop, or
   at the open when jumped).
4. **The years.** Open: signals to 30 June 2022 (219 setups). July 2022 is dropped. **Locked: 1 Aug 2022
   to 31 Oct 2026, 51 months** (first half to Aug 2024, second from Sep 2024). The locked setups were
   counted, 687 of them, and their dates and plan shapes were used to work out the limits. No result was read.
5. **What passes.** Each of the three chances (makes money, reaches target 1 before the stop, stopped
   first) is printed on coins only if, on the locked setups: said and was are within 8 in 100 together and
   within 13 in each half; within 12 in each fifth of the forecast once the overall miss is taken off; and the
   top fifth is ahead of the bottom one by at least 15 in 100 (target 1, stopped) or 5 (makes money).
6. **These limits are wider than the shares',** because coins rise and fall together (two coins' daily
   moves agree at 0.53) and there are 687 setups, not 18,812. On made-up coin prices that move together
   like that, a right forecast passes all three 89 times in 100, and one 9 in 100 too high is caught two
   times in three. So a pass on coins is weaker proof than the shares' and the site says so.
7. **What the site shows.** Passed: the number on coins as on shares, and the key and the system page say
   how many coins and setups stand behind it and how far out it was. If "makes money" fails, coins get no
   number and the key says why. If one of the other two fails, a coin's opened row leaves that one out.
8. **Two copies.** A second one is built from this text by someone who has not read the first. No answer
   counts until both find the same setups and the same verdicts.
9. **What I am not blind to.** The full replay's crypto figures of 23 Dec. And only coins still traded today
   are in it: coins that died are missing, which flatters coins more than it does shares.
10. **Stops further away than 25%: a second test, written after I had read the answer to points 1 to 9 and
    before any result of such a plan in the locked years was looked at.** Neither test judged them, because
    the bot never buys them, but the deck lists them: 2,672 of the 5,327 armed A+ and A coin days of the
    locked years, and on the lists of 25 Dec 11 of 72 on the ASX, 20 of 112 on NASDAQ and the only armed
    long among the coins. Same formula, same rows, same reading, with two changes: the stop is more than
    25% and up to 80% under the close, and at the price paid it is only asked that the next open is above
    the stop and below target 1. Each market alone; a share or coin counts once within this group.
    - *Passes:* said and was within 8 in 100 together; within 10 in each half (coins 13); within 7 in each
      fifth once the overall miss is taken off (coins 12); for target 1 and stopped first, the top fifth
      ahead of the bottom one by at least half of the lead that was said.
    - *Of "makes money" no lead is asked:* for such a plan the formula says 45 to 52 almost whatever its
      shape. That is its message: inside 28 days it is about a coin flip.
    - *Setups:* 1,448 on the ASX, 3,546 on NASDAQ, 705 coins. A right forecast passes "makes money" 97, 91
      and 82 times in 100 (made-up prices that move together as much as each market's do).
    - *The open years:* makes money, said and was: ASX 48.6 and 47.6, NASDAQ 48.9 and 53.9, coins 46.9 and
      45.8. Stopped first was said about twice too often on shares (8.8 and 4.5, 7.7 and 4.2), so I expect
      it to fail there. Then it is left out, as in point 7.

### What it said on coins and on far stops (each opened once, 25 Dec 2026, 03:39 and 03:43 UTC)

**The win number passed on coins and on every market's far stops, so they get it.** It ran too high on
coins and on the ASX's far stops, inside the limits, and the site says so beside the number.

| Makes money | Setups | It said | It was (error) | First half, second half | Worst fifth, less the miss |
|---|---|---|---|---|---|
| Coins, stop within 25% | 687 | 50.3 | 46.4 (4.7) | -0.8, -6.2 | 7.1 |
| Coins, stop over 25% away | 705 | 47.7 | 43.1 (5.2) | -4.0, -5.0 | 6.1 |
| ASX, stop over 25% away | 1,448 | 48.7 | 43.0 (2.5) | -8.8, -3.8 | 4.2 |
| NASDAQ, stop over 25% away | 3,546 | 49.0 | 49.3 (2.8) | -3.1, +3.3 | 2.8 |

- *Coins, together:* 1,392 setups on 113 coins, said 49.0, was 44.8. It said 45 and 39 did, 50 and 47, 55 and
  55, 60 and 55. Single half-years were up to 23 in 100 out (first half of 2026; +16 in the second half of 2023):
  one coin's plan is mostly a bet on which way all coins go. A trade averaged +0.8% after fees (error
  2.7), so no edge is shown either way.
- *Reaches target 1:* coins with a near stop said 40.3, was 38.6, and **failed**: in the fifth it thought least
  likely 26 in 100 got there, not 16 (12.1 out once the overall miss is off, 12 allowed). Coins jump further
  than the formula thinks. Far stops: coins said 20.2, was 21.4, passed; NASDAQ said 10.8, was 10.3, passed; ASX
  said 13.6, was 11.3, **failed** in its top fifth (8.3 out, 7 allowed).
- *Stopped first:* coins near said 34.8, was 39.9, passed; coins far 13.0 and 8.9, passed; NASDAQ far 5.6 and 4.1,
  passed; ASX far 7.0 and 3.7, **failed** (a share that has just been wild calms down before it falls that far).
- *A high number on coins* paid no more either: the 83 at 60 or more made +0.2% a trade, the rest +0.8%.

**Both copies agree** on every setup (687, 705, 1,448 and 3,546), on the result of each one to 0.0002R, and on all
twelve verdicts. What the second copy added:

- *Two fails are narrow.* Target 1 on coins breaks its limit by 0.1 however the fifths are cut. Target 1 on the ASX's
  far stops fails when the fifths are cut from the locked setups themselves, as both copies did (the text did not say),
  and would pass (6.6 against 7) with the first exam's cut from the past year's setups. Both stay failed.
- *28 days is two short for a coin.* From the buy to the day-29 close is 30 daily bars. With 30 in the formula target 1
  on coins would have passed (10.4). That is another formula, picked after seeing the answer, so it is not used.
- *The formula checks out against fine-step random walks,* but for "makes money" on coins, where it reads 0.9 in 100 under
  them: it allows for target 1 hits that still lose, and on coins only 3 in 687 did. No verdict turns on it.
- *Two loose words in point 10.* Its count left out coins with under 250 days of prices (2,683 in all, not 2,672), and
  140 of those have a stop past 80% and still get no number. "45 to 52" holds for nine in ten far stops on shares and
  seven in ten on coins (31 to 68).
- 16 of the 687 near setups are tokenised shares or gold (NVDAX, CRCLX, MSTRX, PAXG).
- This write-up was committed to the branch before the second copy had reported. Nothing was merged before it had.

**So the site shows** the win number on every armed A+ or A long of the three markets that a test judged, with a
stop up to 80% away. A chance that failed is left out of the opened row: target 1 on coins with a near stop, target 1
and the stop on the ASX with a far one. A coin's opened row says that the win number has run about 4 too high there,
an ASX plan with a far stop that it has run about 6 too high.

**The key.** Over the deck's list, one line: "45% win = 45 of 100 trades like it make money in 28 days". A tap opens
what is behind it, in words a stranger can read (his other wish of the day), with what past trades did: the 18,812
share setups of the first test by the number on the row, then the shares' far stops and the coins, whatever their number:

| On the row | Setups | Made money | Average win | Average loss | Average trade |
|---|---|---|---|---|---|
| 45% or less | 2,181 | 44 | +11.9% | -9.2% | 0.0% |
| 50% or 55% | 13,633 | 51 | +8.1% | -8.0% | +0.3% |
| 60% or more | 2,998 | 63 | +3.6% | -5.8% | +0.1% |
| Stop over 25% | 4,994 | 47 | +14.6% | -12.2% | +0.5% |
| Coins | 1,392 | 45 | +20.5% | -15.2% | +0.8% |

**A review before it went live** (four reviewers, each checked by a second) found nothing broken in the page and one
fault in the coin code: Yahoo serves a coin's closed UTC day about 7 hours late, and a coin read from it (35 of 171)
lost its number from about 11 am to 6 pm Melbourne whenever an exchange coin on the list had one. A coin is now held to
the scan's clock (its last closed day, or the one before). It also had the key say what it had left out: a broker's
minimum, how much wider coins and far stops swing, that the ASX's far stops ran higher than coins did, and that an A
held over from an earlier scan gets no number.

## 25 Dec 2026: the blind chart test (does his eye beat the list?)

Viv, 25 Dec: "There must be an edge ... These charts "collectively" most of them that are flagged as A
and A+ are beautiful charts to trade from", and to a blind test of his own eye: "Yeah build it". **It tests him
and not the scanner: no trade rule, grade, gate, order, book row or page of the site moves.** It is a private page
of his on claude.ai ("Blind chart test"), not part of the site.

**The question.** Of charts the scanner called A+ or A, do the ones he likes do better than the ones he does not, by
more than a simple rule could explain? Every test so far picked by rule or at random. None asked him.

### The rules, written before he saw a chart

Four critics (a statistician, a chart trader, a phone designer and one told to break it) took a first draft apart, and four
reviewers the finished page. These rules are what is left. They may be changed only before his first counted answer, and any
change is logged at the end.

1. **What he sees.** One old chart at a time, with no name, date, market or price: two years of weekly candles above six
   months of daily ones (a tap swaps the two), the last close at zero and everything in % from it. On it are volume, the 20- and 43-day
   averages, the average the setup itself stands on (200 weeks, 200 three-day bars or 200 days; for the 8 charts of a share with fewer
   than 200 weeks, all its weeks so far), the stop, target 1 and target 2. Every bar is cut at the signal day before a week is
   built. The question above the buttons is "Buy tomorrow, out in 4 weeks?", the answers No (1), Maybe (2), Buy (3) and Beautiful (4).
   Four practice charts come first, never count and show no result.
2. **Which charts.** 340 evenings a share was on the A+ or A list, half ASX and half NASDAQ, drawn by the random number 20261225
   from 26,709 (7,502 and 19,207; 2 January 2019 to 30 April 2026, so before he had the scanner; July 2022 is a gap in the stored
   tests). Month by month in turn, so the years count alike; a share comes once, at most one chart a market and evening; the
   evening's list held 8 rows or more, and two years of prices come before it. Twenty of them come up a second time, in rounds 5 and 6. That
   makes six rounds of 60. A second set of 340 other charts, twenty of them twice, is drawn and sealed the same day, and opens only after a hint. The 76 shares
   looked at while the pictures were designed are left out of both.
   *The evening's list*, here and in rules 3 and 6, is its A+ and A rows that can be marked: the bot's price and money-traded floors
   passed, a stop 1% to 25% from the next open, target 1 at least 1% above the close, at least a quarter as far as the stop and still
   above the next open, a usual daily range of 1% or more, stored prices long enough and sound. That is 64 in 100 of all A+ and A rows.
3. **How a chart is marked.** Bought at the next open, run by the scanner's live rules, read at the close 29 days later, after the
   replay's fees, in R, less the average of that evening's list of its market. Then what a simple rule could read off the picture is taken
   out: in each market of a set, a straight line on eleven facts' places. Done once, before anything is sealed. The facts, exactly:
   the usual daily range (Wilder's 14-day average range over the close); the close against the close 21, 125 and 250 sessions before; the close against the
   highest high of the last 126 and of the last 504 sessions; how smooth six months were (r squared of the log close over the last 126
   closes, minus when it fell); the day's volume over the average of the 20 sessions before; the stop and target 1 in % from
   the close; target 2 against the stop. A place is the rank among that market's 170 charts of the set.
4. **The one number, "luck".** For every chart, his answer less his average in that market and round, times the result less that
   group's average, added up. Luck = (1 + how many of 100,000 shuffles of his answers inside each market and round add up to as much or
   more) / 100,001, seed 20261225. The last answer he gives at a chart's first showing counts; the second showing never does. A chart
   he marks "I know this share" is left out, both showings.
5. **What it means.**

   | At the end of a set | Then |
   |---|---|
   | **YES:** luck of 1 in 100 or less, and the same sum on the results in % is above zero | his eye sees something |
   | **HINT:** luck above 1 and up to 20 in 100; or 1 or less with the % sum not above zero; or line 6 | the second set, then both sets marked together, once, as for YES. Until then he is told "a hint" and nothing else, and the page's own record says no more |
   | **NO EDGE SHOWN:** anything else, and anything but a YES after the second set | said plainly, with how big an edge could have been missed |

6. **"I would hold for months."** The same answers are also marked on a plain hold: 100 x ln(close of the 63rd session / the next
   open), the day of the buy being session 1, less the same for the evening's list, the eleven facts taken out. It can never pass the first set. If its luck is 1 in
   100 or less there, that is a hint; if it is 1 in 100 or less again on the second set alone, the answer is YES, AT THREE MONTHS.
7. **One go, by him alone.** It is marked once: after the last chart, or, in the first set only, after round 3, 4 or 5 when he
   taps "Finish here" (full rounds only). The second set is marked after its sixth round, or the answer stays a hint. Then it is locked,
   on every device. Picking worse than the list is NO EDGE SHOWN and is never turned round into a rule. Every other reading (in %, by market, by button, an index fund, the
   repeats, taps under a second) is printed beside the answer and cannot change it. After the marking has been seen nothing is marked
   again; only code that does not do what this text says may be corrected. A second program, written from this text and not from the
   page's code (`scripts/research/blind_test_marker.py`, run after the result and never before), must give the same answer, and the
   same luck to within the shuffles' own noise. If the two part only because a luck stands within that noise of a line, the page's
   answer stands.
8. **What it can catch** (made-up eyes that see the result in R, on the real results; "his best quarter" is the 25 in 100 he likes most):

   | His best quarter beats the list, a trade, by | 0 | 0.5% | 1.0% | 1.5% | 2.1% |
   |---|---|---|---|---|---|
   | YES at the first look | 1 in 100 | 6 | 23 | 53 | 84 |
   | YES in the end | 1.7 in 100 | 13 | 50 | 86 | 98 |

   An eye that sees only the % is caught less often: 5, 13, 30 and 57 at the first look, 10, 29, 59 and 87 in the end. With no eye, 19
   in 100 are asked for the second half hour. A plain liking for one kind of chart, ten kinds tried, never passed. After a broker's
   fees the list needs about 1% a trade to catch an index fund (0.8% on NASDAQ, 1.1% on the ASX, at 2,500 a trade).
9. **Silence.** Until the marking is printed nobody, Claude included, opens his saved answers except to count them, or tells him how
   he is doing, how a chart ended or which kinds of chart did better. No chart of either set goes into a chat or a picture.
10. **A YES changes nothing by itself,** in the bot, the deck or the bar for real money. The next step is live charts, on paper, with
    its own pass mark written before the first one.

**Known limits.** Only shares still listed today. About one chart in four shows the crash of 2020 in its weekly picture. A share that
stays on the list is counted at most once in 29 days, so a chart is not always its first evening. It tests picking from the list, not
finding what the scanner misses, and the chart alone, not news or size.

**Sealed before his first counted answer** (sha256):

- sealed-a.json, the first set's answers: `761aa68d4f98767366a7e8b44df0870b5b763b4a3bf972d3b8da74be5dd0f555`
- sealed-b.json, the second set's: `652875046c43d637a4f9efdeddc83b1690b215d117f647b89d47aa45b7a281d9`
- mark.js, the page's marking: `55c5d81b8f6098bad8c78677fa6948e40ed04825a02a3af64d72ce1e692902be`
- the 13 chart files as one (practice.json, then r1.json to r12.json): `656981c0bce3d82666a69adc5a0a849ec4ffc92e8faba1992a1d266adcfac34e`

### 26 Dec 2026: three rounds, and a hint

He tapped "Finish here" after round 3. Marked once by the page: **HINT**, luck 0.0567 over 180 charts (none known, two taps under a
second), the % sum above zero, three months 0.72. The second program: HINT, 0.0567. A YES needed 0.01 or less.

| He said | Charts | Beside that evening's list, a trade |
|---|---|---|
| Beautiful | 39 | +2.6% |
| Buy | 46 | +1.0% |
| Maybe | 14 | -2.8% |
| No | 81 | -1.4% |

After a broker's minimum fee the 85 he would buy made +1.5% a trade, an index fund over the same days +0.5%, the 95 others -1.7%. Looked at
afterwards, and deciding nothing: his buys led the rest by 9.0% a trade in round 1 (2.7 seconds a chart), 1.8% in round 2 (1.7) and -0.7% in round 3 (1.6).

Then he said "I did 3 rounds, i want to stop here and get teh result to be honest". **Two things changed on that, after his first counted
answer. Neither touches the pass mark, the marking code or a sealed file:**

- He was told the totals above in the chat (rule 5 says "a hint" and nothing else). They say nothing about any one chart, and they
  cannot make a false YES likelier: both sets together still need luck of 1 in 100 or less, as written, and stopping only gives chances away.
- The page has a button at a hint, "Stop here and show me everything". It ends the test for good: the answer on record stays HINT, the first set's
  charts are shown with names and outcomes, and the second set stays sealed and unmarked.

**He tapped it the same morning (22:57 UTC, 25 Dec), so the test is over: HINT, for good.** The silence is lifted for the 180 charts he
judged. The second set was never opened or shown. It cannot finish this test any more; used again, it is a new test with a pass mark
of its own, written first, and it counts as his second try.

### 26 Dec 2026: test two (his second try), with the results shown round by round

Viv, 26 Dec: "I want to do the test again / Re design it / Then we learn from it too". He chose: the results after each round, 8 short
rounds of 30, and three buttons. A new private page, "Blind chart test 2". **No trade rule, grade, gate, order, book row or page of
the site moves.** Written before his first answer:

1. **Charts.** 240 of the 340 charts of the first test's second set, which nobody was shown: 120 ASX and 120 NASDAQ, drawn by the random
   number 20261226, 15 of each a round, 8 rounds of 30. Their pictures and their marks are the ones sealed on 25 Dec (rules 2 and 3
   above, the eleven facts taken out), unchanged. No chart comes twice.
2. **Answers.** Pass (1), Buy (2), Best (3). The buttons light two seconds after a chart is shown (he was sharper when he looked longer).
   "I know this share" leaves a chart out.
3. **Round by round.** A round is answered blind. Its answers are saved and locked, and only then does the page fetch that round's
   outcomes and show every chart with its name and what came next. So each answer is given before its own outcome is seen, and what
   he learns from one round he may use in the next: that is the point of this test.
4. **Marked once, after round 8.** Luck as in rule 4 above: his answers dealt out again 100,000 times inside each market and round.
   **YES:** luck of 1 in 100 or less and the % sum above zero. **HINT:** luck up to 20 in 100. **NO EDGE SHOWN:** anything else. No
   second half and no early verdict: stopped before round 8, the test has no answer. Three months is printed beside it and decides nothing.
5. **What it can catch** (worked out from the count of charts, not simulated): with no eye a YES comes 1 time in 100; an eye whose
   best quarter beats the list by 1.0% a trade gets one about 2 times in 10, at 1.5% about 5 in 10, at 2.1% about 8 in 10.
6. **What it is.** His second try: with the first, a YES by luck alone comes about 2 times in 100 over the two together. A YES still
   changes nothing in the bot, the deck or the bar for real money: next come live charts, on paper, with their own pass mark.
   `scripts/research/blind_test_marker.py --test2` is the second program; it is run after the result.

**Sealed before his first answer** (sha256): the eight outcome files as one (s1.json to s8.json) `b82e8b7c1f6944d18497ab449e689efb27ec1c3b41e7a8c7df0e2c4ec1f0a752`; the eight chart files as one (t1.json to t8.json) `471439126f0dcbf7ccc384434193076854c38f2d3ac7ba2de3c1e18548652d7e`; mark.js as on 25 Dec.

**Test two's answer (26 Dec, all 8 rounds, marked once by the page): NO EDGE SHOWN.** Luck 0.60 over 240 charts (none known); the
second program: 0.60. Three months 0.23; with the simple rules left in 0.28. In plain %, deciding nothing: his 118 buys made +0.8% a
trade beside the list and +0.7% after a broker's minimum fee (an index fund over the same days +0.6%); the 122 he passed, -0.4% and
-1.2%. His buys were stopped out less often (21 in 100 against 37) but hit target 1 no more often (29 against 33). Buys less passes,
round by round: -0.2, -2.6, +1.6, +3.9, +1.7, +1.3, +1.1, +3.5; NASDAQ +3.2, ASX -1.2; slow looks +0.5, quick ones +1.9, so the first
test's "slower was sharper" did not repeat. Two tests, a hint and a no: no edge shown in his eye on the chart alone. Both sets of
charts are now used up; a third test needs charts nobody has seen and a pass mark written first.

## 28 Dec 2026: the small end of the ASX takes the same exam

Viv, 28 Dec: "How ... do we not have an edge?", then, of the three places an edge could still
be, "Judge number 2": shares too small for big money. One free run on GitHub. **Report only:
no trade rule, grade, gate, page or book row moves.**

### The pass mark, written before any price was run

Written, committed and pushed before the test was built. It is the exam of 23 December ("the
other three screens take the same exam", with its twelve changes) and its marking, unchanged
but for what is written here.

**Where.** The ASX alone, and only its **small shares**: on the day of the signal, an average
of A$50,000 to under A$250,000 traded a day over the last 20 sessions. A$250,000 is the bot's
own floor, so none of these shares could be bought in the exam of 23 December or the full
replay: this is ground no judged figure has covered. Under A$50,000 a A$2,500 order is more
than a twentieth of a usual day. No price floor. As before: no funds, no listed products, 250
sessions of prices, traded that day.

**Who sits it.** Three contestants, longs only, each judged whole:

1. **Specs:** every A+ or A the Specs page would have listed (the page's own grade, and the
   first day of a run of days on which it fires, as its replay counts them). Its own stop.
   All of it sold at its own one target; else sold at the open after 40 daily prices held,
   the longest its own replay waits.
2. **Ignition:** every trigger, with its own stop and its own exit, as on 23 December.
3. **The plain rule:** on the last session of each month hold the 30 small shares that rose
   most from 252 to 21 sessions ago. No stop.

Three contestants in one place is three chances to be lucky. The bar allows for it in the
same way: 2.5 errors, or more if the redrawn months ask for more.

**Everything else is as on 23 December:** ten years of prices, buys from 1 January 2019,
early years 2019 to 2022 and late years 2023 on; decided at a close and bought at the next
open; a stop 1% to 25% under the price paid; stops and targets as resting orders; A$2,500 a
trade; the similar share is the average of the 20 nearest **small** shares that day; the fund
is STW; the same six conditions; too few to judge under 24 months with something held; 40
blind runs marked first, and more than 5 passing means no answer counts; a wrong price fills
nothing.

**Printed beside it, never judged:** Specs' B cards; Specs' A+ and A on every share trading
A$50,000 a day or more, however large; the usual size of one price step at Specs' buys; and
everything the report of 23 December printed.

**What I have already seen.** I am not blind, and none of this chose a setting above:

- Specs' own replay is published on the site. Five years, 9,760 signals: its A+ and A were up
  0.8% and 0.9% after 20 days, and random days in the same shares 1.0%. Traded with its own
  stop and target it made about nothing (-0.02R and +0.02R). So I expect NOT SHOWN.
- Ignition with thinly traded shares let in was printed on 23 December for both markets
  together: +0.8% a trade over similar shares, error 1.4. Its older ASX replay beat random
  days, which is an easy opponent.

**What it cannot do**

- **The companies that went under are missing, and small shares go under most.** The similar
  shares are survivors too, and condition 4 holds a share that fell against others that fell.
  The fund is not a survivor, so being ahead of it here is easier than in life.
- **Price steps.** A 2 cent share moves in steps of 5%. A buy at the opening auction and a sale
  at a target can be had at the printed price; a stop cannot. Nothing here charges for it, so
  the step's usual size is printed, and a small lead on the cheapest shares means little.
- **A$2,500 moves a thin share's opening price.** Not modelled.
- Prices are adjusted for later consolidations, so "under 50 cents" is read off an adjusted
  price. That is the same for both sides.
- How small an edge it can see was not worked out beforehand. The report prints, for each
  contestant, the smallest lead it would have caught 8 times in 10.

**What happens afterwards**

- One run. No re-tuning, no second try with a kinder setting. If the test itself turns out to
  be wrong somewhere, it is fixed and run again, and both answers are printed.
- **A pass is not real money.** It earns a place on paper, with a similar share and the fund
  written down beside every buy, and that is his ruling.
- **If nothing passes,** I stop looking for a rule in small ASX shares with these screens, and
  none of them is shown or worded as an edge.

### What it said (run 52202714503, 28 Dec 2026, 12:30 pm Melbourne)

One run, four minutes on GitHub (commit b99bb06): prices for 1,690 of 1,706 ASX names to 24
December (the ASX was shut on the 28th, so every last bar was final), buys from January 2019.
The marking passed its own check first: 0 of the 40 blind runs got through, and their leads
averaged -0.06 errors.

**By the pass mark written beforehand, Specs PASSED and the plain rule PASSED. Ignition is NOT
SHOWN** (37 trades; too few to say anything). The bar was 2.50 errors.

| Small ASX shares, A$2,500 a trade | Trades | Lead over a similar small share, a trade | Errors | After fees, against STW | The six conditions |
|---|---|---|---|---|---|
| Specs, A+ and A | 473 | +3.96% (error 1.34) | 2.94 | +4.34% | all met |
| The plain rule | 1,571 | +2.89% (error 1.09) | 2.66 | +3.01% | all met (condition 5 by 2.51 against 2.50) |
| Ignition | 37 | +9.13% (error 8.30) | 1.10 | +8.20% | failed 1, 2, 3 and 5 |

- **This is the first thing in the whole project to clear a bar that was written down first,**
  and I expected it to fail. I recounted both verdicts from the monthly figures in the log:
  they stand.
- **Specs, in dollars:** A$47,000 ahead of similar small shares over the eight years (about
  A$100 a trade), A$51,000 ahead of the index fund after fees. Ahead of its similar shares in
  seven of the eight years (2026 is the one behind, -4.3% over 44 trades), in 52 of 96 months,
  and 79% of the lead is left without its five best trades. Trades from 2024 on, where few
  companies have had time to go under, still lead by about 3.6%.
- **Why its own published replay said nothing:** four in five of its cards were in shares that
  trade under A$50,000 a day, or had a stop over 25% away. This exam left those out. Its B
  cards, judged the same way, led by nothing (-0.04% over 546 trades).

**Why this is not yet an edge, in the order that matters**

1. **It is a narrow pass and nobody has checked it.** 2.94 against 2.50, and for the plain rule
   2.51 against 2.50. Both earlier exams were run through a second copy written apart from the
   first before their answer counted. This one has not been.
2. **Stops.** With every stop filled at the day's worst price, Specs leads by 2.85% and 2.09
   errors: under the bar. In shares this thin the truth is nearer that end.
3. **Price steps.** One step at Specs' buys was 1.8% of the price for the middle trade (1.3%
   to 2.8% for the middle half). A buy and a sale that each give up one step cost about as
   much as the whole lead. Against the similar shares that washes out only if they are as
   cheap, which was not checked. Against the fund it does not wash out at all.
4. **The companies that went under.** A share that spiked and then collapsed is more likely
   gone from today's list than its neighbours are. That flatters Specs by an amount nobody
   can measure here. The lead from 2024 on argues that it is not the whole story.
5. **Three chances.** The bar allowed for three contestants. It does not allow for this being
   the sixth exam of the month.

**What happens now.** By the pass mark a pass earns a place on paper, and that is his ruling.
Before that I would do two things, both free: a second copy of the exam over the same prices,
and the same exam on the years before 2019, which nothing has opened (the law of 23 December
keeps them as the second exam for anything that passes). Until both agree, Specs and the plain
rule are not shown or worded as an edge anywhere on the site, and nothing in the bot moves.


## 28 Dec 2026: the checks on the small-shares pass, a lower bar, and one left-field rule

Viv, 28 Dec, after the small-shares run: "Yes run the checks. Then lower bar to 100k volume and
run it again. Then surprise me by twisting the rules or something left field than run the test
again". Five things, each written here and pushed before it was built or met a price.
**Report only: no trade rule, grade, gate, page or book row moves.**

Counting honestly: with these the month has had ten exams. No bar allows for that. Each one
below says what a pass would and would not be worth.

### Check one: a second copy over the same prices

A second program marks the run of this morning again, from the prices that run saved (run
52202714503; GitHub keeps them seven days). It is written by someone who has not read the
first program, from the words in this file: the pass mark of 23 December with its twelve
changes, the pass mark of this morning, and the list under "The words the earlier text left
out" below, which says in words what the first text did not. The screens themselves (Specs'
and Ignition's own code) are not written twice: they are what is being examined, not the exam.

**What must agree:** every buy and every sale of Specs and of Ignition (share, day, price);
every buy of the plain rule; each contestant's lead for each of the 96 months; the errors, the
bar and the three verdicts. The blind runs cannot be matched draw for draw by a program that
has not read the first, so there only what they say of the marking must agree (no more than 5
of 40 passing).

**If they differ,** each difference is settled by a sentence in this file. Where no sentence
settles it, both readings are printed and the stricter verdict stands. Code that does not do
what the text says is corrected, in whichever copy it is, and that is said.

The second copy is run from the branch and is not merged, as with the insider exam.

### Check two: the same exam on the years before 2019

The law of 23 December kept those years for this. The exam of this morning, word for word,
with only the dates moved:

- **Buys from 1 January 2011 to 31 December 2018**: eight years and 96 months, as before.
  Early years 2011 to 2014, late years 2015 to 2018.
- **The prices end on 31 December 2018.** Everything after that day is cut off before
  anything is looked for, so a trade still open then counts at its last price and nothing
  can see past it. Prices before 1 January 2008 are cut off too: nothing needs them.
- The same three contestants, the same band (A$50,000 to under A$250,000 a day), the same
  similar shares, STW as the fund, A$2,500 a trade, the same six conditions, the same bar
  (2.5 errors or more, three chances), too few under 24 of the 96 months, 40 blind runs first.

**What agreeing means.** Specs agrees if it passes all six conditions here too. So does the
plain rule. Either one that does not is turned down: its pass of this morning then stands as
luck or as something that came and went, it is never shown or worded as an edge, and I stop
looking at it. Ignition is judged again only because it sits in the same run.

A second copy goes through this run's prices as well, before its answer counts.

**What I have already seen:** nothing of these years for any of the three. I know both passed
on 2019 to 2026, narrowly. My guess is no better than a coin toss for Specs and less for the
plain rule.

**What it cannot do, beyond this morning's list**

- **Survivors, more so.** A small share of 2012 that is still listed in 2026 is a rarer and
  luckier thing than one of 2022. The similar shares are survivors too; the fund is not.
- **Adjusted prices.** A share that has since consolidated ten for one reads ten times its
  real price in 2012, so Specs, which lists shares under 50 cents, will miss cards it would
  have shown then and can show none it would not have. Dollars traded are not changed by it.
- Yahoo's old volumes for small ASX shares may be thinner or patchier than today's. The run
  prints how many names had prices in each year.
- If Yahoo's history of STW or of the list does not reach back far enough for 250 sessions
  before 2011, the run says so and stops: it is not moved to later dates afterwards.

### The lower bar: A$100,000

I read "lower bar to 100k" as the A$250,000 line at the top of this morning's ground coming
down to A$100,000, and so that no reading of it goes unanswered the ground is cut in two at
A$100,000 and both halves are judged:

- **A$50,000 to under A$100,000 a day** (the smallest), and
- **A$100,000 to under A$250,000 a day**,

each for Specs and for the plain rule: four lines, on 2019 to 2026, everything else as this
morning. The similar shares of a trade come from its own half. Ignition is left out (37 trades
this morning). Printed beside them, never judged: Specs on every share trading A$100,000 a
day or more.

**This is not a new exam and a pass in it is not new evidence.** These are this morning's
trades sorted into two piles, on prices I have seen the answer to. What it can say is where
the lead sits. Written first, so I cannot dress it up afterwards:

- Each half has about half the trades, so its error is about 1.4 times this morning's. A half
  can fall under the bar while the lead in it is as real as it was. "NOT SHOWN" for a half
  means only that.
- If the lead sits in the smallest half, that is the half where one price step and a thin
  open cost most. If it sits in the larger half, it is nearer to something that could be
  bought.
- The bar is drawn over the four lines (2.5 errors or more).
- A half that passes all six conditions has the years before 2019 as its second exam (same
  dates as check two), run once, and a second copy.

### The left-field rule: back from the halt

Eight programs were set to it: five each proposed one rule from a different corner (something
abroad leading, neighbours, the Australian calendar, the opposite of a momentum screen, a
change in attention), two judged them, and this one had the highest marks together. It reads
the volume column as news: when the exchange stops a share for a few days and it comes back
**up**, the news was good. The question is whether small shares go on rising after that, because
nobody big is there to price it in on the day.

**The rule** (longs only, ASX only, one contestant)

1. **Where:** this morning's ground. At the signal day's close the share averaged A$50,000 to
   under A$250,000 traded a day over its last 20 bars, has 250 bars of prices, is no fund or
   listed product. No price floor.
2. **A day without a trade:** a market session (the exam's own: a day on which at least a
   quarter of the listed names traded) between the share's first and last bar, on which the
   share has no bar, or a bar with no volume.
3. **A halt:** 2 to 5 such sessions in a row. 2 because a trading halt on the ASX runs to
   the open of the second trading day after it is given; 5 because a week takes in a short
   suspension, and longer ones are rebuilds of the company.
4. **Unusual for that share:** it traded on each of the 20 sessions that end with its last
   trade before the halt.
5. **A halt and not a hole in the data:** every bar inside it is flat (its high equals its
   low). A bar with no volume and a range is a missing volume: no signal.
6. **The signal day** is the first session it trades again, and it closes **above** its last
   close before the halt, by no more than 4 times (more is a wrong price).
7. **Buy** A$2,500 at the next session's open, if it trades then and the open is not a wrong
   price. One open trade a share.
8. **No stop and no target.**
9. **Sell** at the first open it trades after 21 of its daily prices held, the buy day being
   the first: one month, the hold the insider exam used for the project's one other news rule.

Every number is an exchange rule, a week, a month, or a number the exam already had. None
was fitted to a return.

**The marking** is this morning's, with one contestant: the similar share is the average of
the 20 nearest small shares bought the same morning; STW after fees; 2019 to 2026 by month;
all six conditions; the bar 2.5 errors or more if its own redrawn months ask for more; too few
under 24 months; 40 blind runs first.

**Printed beside it, never judged, never adopted:** returns that closed down or flat, bought
the same way (the control); one-session gaps; the same rule on every share trading A$50,000
a day or more; the judged trades without the days Specs also gave an A+ or A; the usual size
of one price step at its buys; signals and trades by year.

**Reading rules, written first**

- If the returns that closed down or flat lead by as much as the judged ones, the story is
  wrong (it would be "shares bounce after a halt", not "good news is slow"), and that is said
  even on a pass.
- A pass that falls under the bar without the Specs days is "not apart from Specs".
- If the early years show next to no signals, Yahoo was not filling halted days then and the
  answer covers only the years that have them.
- A pass earns what Specs' pass earned and no more: a second copy over the same prices, and
  the years before 2019 (same dates as check two), each run once. Until both agree it is not
  shown or worded as an edge and nothing in the bot moves.
- If it reads NOT SHOWN or TOO FEW, the idea is dropped. No second try with another number.

**What was seen beforehand.** The proposer and one judge each counted signals on the 850 ASX
names stored in the repo (August 2021 on), reading nothing after a signal day: 924 halts of 2
to 5 sessions, 295 in the band, 113 of them back up, 110 buyable the next morning. The
proposer also saw that two-session gaps came back on about five times usual volume with a
middle move of +9%, and one-session gaps on less than usual volume. That look agreed with the
2 the exchange's rule gives; it is one look. No return after a signal day was read by anybody.
Not done: checking a handful of these halts against the ASX's own notices (this session
cannot reach the ASX's site).

**What it cannot do:** the companies that went under are missing; one price step at the
middle buy is near 2.7%, so a buy and a sale that each give up a step cost more than any
drift I would expect, and against the fund that does not wash out; the buy is the open after
a heavy day up; many of these returns are news with a placement, whose new shares arrive a
week later; a halt called in the middle of a day reads one session short; with 300 to 500
trades only a lead of about 3% a trade can be seen. **I expect NOT SHOWN.**

### How they are run

One free run each on GitHub, started by a word in the kick file: `early` (check two), `bands`
(the lower bar), `halt` (the left-field rule), and, only if their first run passes,
`bands-early` and `halt-early`. `small` stays this morning's exam. Each is run once. If a
test itself turns out wrong it is fixed and run again, and both answers are printed.

### The words the earlier text left out

Written down from the first program so that the second can be built from words. Where one of
these is not what the pass marks above it say, the pass mark wins and the first program is
wrong.

A. Data and calendar

1. Prices are Yahoo auto_adjust=True (dividends too), rows with any NaN dropped, a still-forming bar dropped, non-finite or <= 0 values treated as missing, missing volume = 0 (doc only: adjusted 2406, missing O/H/L = close 2516). Use the saved pieces, not a new download.

2. "Session" (2478): the code counts "listed" as shares whose first bar <= day <= last bar among PRICED shares, "trade" as volume > 0, threshold >= 0.25; fund excluded. Not in the text.

3. Trades are found per PIECE on that piece's own calendar (1/16 of the shares), then the pool drops those not bought on the pooled calendar's next session ("not the next session"). A copy working from pooled bars only can find a few trades the first copy never made near odd days (report line "the pieces' own calendars ... differ N times"). Not in the text.

4. Day counting is in the share's OWN bars for: 250 "sessions of prices" (bar number >= 250, non-session bars count), the 20-bar turnover (stated 2516-2517), Specs' history/volume windows, Specs' 40-bar hold, Ignition's 124. It is in MARKET sessions for: jumpiness window (250), the 252/21 change, the past year, the 250-session wrong-price memory.


B. Buyable, small exam (rules.buyable / can_buy_of)

5. Turnover = mean over the share's last 20 own bars of ADJUSTED close x volume, >= 50,000 and < 250,000, read at the signal bar; needs the bar to have volume > 0 (2479) and a bar on that session. The bot's "2% of a day's turnover" ceiling is NOT applied (it would need A$125,000). Row any_turnover: >= 50,000, no ceiling; its similar shares come from that wider set.


C. Order of refusals and blocking (rules.trades_of)

6. Order: not a session -> design case -> not buyable -> trade open -> no next session -> share has no bar with volume on the next session -> wrong-price open -> open <= stop -> open >= target -> stop under 1% -> stop over 25% (both ends inclusive; measured (open - stop)/open).

7. "Buys from 1 January 2019" is tested on the BUY session (the signal may be the last session of 2018). Signals before that are skipped entirely and leave NO open trade behind.

8. "One open trade per share per contestant" is per ROW (Specs judged and Specs any_turnover block separately). A new signal is allowed on the very day the last leg was sold (signal day >= last sale day). Trades later left out by the marking (recent wrong price, too few similar shares, off-calendar) still blocked later signals.


D. Specs (rules.specs_signals; text 3788-3791 only says "the page's own")

9. The screen is scanner/spec.py called on adjusted bars cut at the signal bar: evaluate(df[:i+1], max_price=0.50) from own bar 230 on, after two cheap pre-gates (0 < close <= 0.50; max volume of last 5 bars / mean volume of the 20 bars before >= 3).

10. "First day of a run": a firing is fresh only if more than 5 own bars after the PREVIOUS FIRING of evaluate, whatever that firing's grade, buyability or date; every firing resets the counter. If the first day of a run is a B, not buyable or refused, the whole run gives nothing.

11. Grade = spec.published_grade(score_and_grade, rr) (A+/A with R:R under 1.5 is shown as B); needs compute_levels rr > 0. Stop and target are the card's (computed from the signal close); the buy is the next open; "past target" = open >= target.

12. Hold: after the close of the 40th own bar held (buy bar = 1, non-session and no-volume bars count) the trade is due and sold at the next open that can fill; on that bar the rule sale comes before stop and target.

13. Sales loop on every own bar from the buy bar on, the buy bar included: only a bar on a session with volume > 0 and no wrong open can fill (the volume condition for SALES is not in the text); open <= stop -> sold at the open; else low <= stop -> at the stop; then target if max(open, high) >= target -> at max(open, target); stop before target in one bar (2355-2356). Wrong high/low replaced by max/min(open, close) (2459-2460). End of data = close of the share's last bar that lies on a session.


E. Ignition: ignition.base_features/apply_rules on the screen's own code; triggers before bar 399 skipped; out when a close is under its 9-day trail (a close equal to it within 1e-9 is not under) or after 124 own bars (2518); the exit flag is read from the buy bar on.


F. Plain rule (score.strongest_trades; text 2337-2339, 3793-3794)

14. Lists are made at each session followed by a session of another month; the month the prices END in makes no list. Needs session index >= 252 and the buy session >= first 2019 session.

15. Change = K[d-21]/K[d-252]-1 on market sessions with closes carried forward and capped moves. Eligible: in the band at that close (so it traded that day), no wrong price in 250 sessions, MORE than 252 own bars. Top 30 by change, ties to the earlier ticker (alphabetical); fewer if fewer are eligible.

16. A held name stays only while it is in the new top 30, so a name that leaves the band or did not trade on the month-end day is SOLD. Sold at the first later session it trades without a wrong open, else valued at its last bar's close. A new name is bought at the next open only if it fills then, else not this month.


G. Similar shares (score.Market.compared / _similar; text 2361-2366, 2446-2451, 2480, 2497-2517)

17. Candidates on signal session d: buyable by the row's rule at d, no wrong price in (d-250, d], a bar with volume on d+1, no wrong open on d+1, jumpiness and turnover both known.

18. NEAREST IS BY RANK, not value: each candidate gets a place by jumpiness and a place by turnover among that day's candidates (ties share the average place); distance = sum of squared place differences; the trade's own share is excluded; distance ties go to the earlier ticker. Count = min(20, floor(others/3)), and 0 if that is under 10.

19. Jumpiness = sample standard deviation (n-1) of the share's capped daily moves on the last 250 sessions, a move being from its previous on-session bar; at least 200 moves (2512). Turnover as in 5.

20. The basket: equal money in each at its open on d+1; valued at closes (carried forward when a share has no bar); sold in the trade's portions, at that session's open if the leg was at an open, else at the close; every move capped at x4 / x0.25.


H. Following the money and the months (score._read, _by_month, _errors)

21. A gain is booked to the calendar month of each session: month-end close marks, buys and each sale leg. Months run from Jan 2019 to the month of the last session (96); months with no trade count as 0 and stay in.

22. errors = mean(month) / (std(months, ddof=1) / sqrt(M)); lead a trade = sum/trades. The text says only "its error comes from how much the months differ" (2373-2375).

23. Early/late (conditions 2, 3) = sum of months before / from Jan 2023, each strictly > 0.

24. Fees (2368-2371 gives no rates): ASX slippage 5 bps, commission 2 bps, minimum A$6 on A$2,500 = 0.0024. Buy = 0.0005 + max(0.0002, 0.0024). EACH sale leg is a fill: 0.0005*w + max(0.0002*w, 0.0024) with w = share sold x its worth; booked to the month of the fill; an open trade pays the last one (2485). Fund: bought at the fund's open on the buy session, sold at its open or close like the leg, last close carried over a gap, no fees.

25. Condition 4: similar shares re-picked with a THIRD place (the 252-session change); a trade or candidate with 252 or fewer own bars has none; the test is the sum over ALL months > 0, not by halves.

26. Condition 5: every session held, the basket's move that day times what the TRADE was worth at the previous close (1 on the buy day, from the basket's opens); the whole thing times (the share's jumpiness / the mean jumpiness of its 20), both on the signal day; errors as in 22, same bar.

27. Condition 6: drop every judged trade whose own share had any of four prices more than x4 from the previous close between the buy bar and the last sale bar (not that last bar if sold at its open); redo 1-5 with the SAME bar.

28. Too few: months in which at least one trade was held (buy month to last-sale month) < 24.


I. The bar (score.luck_bar; text 2380-2383)

29. Lines = each judged contestant in each place. With one market the code still makes "both" and "asx" (identical; 6 lines) and prints one. Only lines with >= 24 months held and non-constant months count. Each line has its own mean taken out; 10,000 redraws of M months with replacement, the same draw for every line; statistic as in 22; the 95th percentile (numpy default interpolation) of the luckiest line; floor 2.5.

30. Random numbers: np.random.default_rng(20261223), first call integers(0, M, (10000, M)). The seed is in config only (the test's NOT_IN_IT), not in the text. Another generator gives another bar when luck is above 2.5; on 28 Dec the bar was the 2.50 floor, and the report file's answer.luck says how near.


J. Blind runs (text 2432-2439, 2483-2484)

31. Run k uses default_rng([20261223, k]); each judged, marked trade gets a name drawn uniformly from its candidate list minus itself; legs sold inside a day are sold at that day's CLOSE; the blind name gets its own 20; marked on condition 1 with a bar made from that run's own lines; fails "too few" like the real one; "ok" = at most 5 of 40 runs with any pass. A second copy cannot match draw for draw without this order, only in what it says of the marking.


K. Left out before marking: a trade whose share had a wrong price in the 250 sessions up to its signal; one with no similar shares. A trade whose prices do not fit the bars stops the run.


### What was settled while it was built, before any of these runs

Written on 28 Dec after the programs were built and reviewed on made-up prices, and before any of
the runs above was started. No real price had been looked at. Each line is a reading taken where the
text above did not settle something, or a correction; where there was a choice the stricter one was
taken.

1. **One calendar: the market's (a correction to the first program, item A.3 above).** The first
   program found Specs' and Ignition's trades on the calendar of each piece of the list (a sixteenth
   of the names) and dropped the misfits later. The pass mark knows one calendar ("a session is a
   day on which at least a quarter of the market's listed shares trade"), and the second copy, which
   followed it, differed by 1 to 3 trades in about 200 on made-up markets cut into pieces. The first
   program was wrong. Its pool now finds the trades of any piece whose calendar is not the market's
   again on the market's, and the report prints both answers; the corrected one stands. It holds for
   every exam of 28 Dec, the morning's included, and not for the four-way test of 23 Dec, which is
   left as it was run. The morning's report (run 52202714503) has no line saying its pieces'
   calendars differed from the market's, so this correction should move nothing in it; the second
   copy over its prices is what says so.
2. **The years 2019 to 2026 end on 31 Dec 2026.** Every price after that day is cut off for `small`,
   `bands` and `halt`, as the early years end on 31 Dec 2018. A run made today is not touched by it.
3. **Item E above is wrong in one figure.** "Triggers before bar 399 skipped" is the crypto figure;
   on the ASX Ignition starts at its own minimum history, bar 275. Both programs do that, and the
   pass mark ("every trigger, with its own stop and its own exit") wins over the item.
4. **The lower bar.** The trades are the morning's own, each put in the half its share's 20-session
   turnover was in on the day it was picked. No second list of 30 strongest shares is built inside a
   half.
5. **Back from the halt.**
   - "The days Specs also gave an A+ or A" is every day Specs would show the share as A+ or A, in
     any turnover band: the widest reading, which takes the most trades out of that row.
   - The control row (back down or flat) also refuses a return at under a quarter of the last close,
     as a wrong price.
   - "Every bar inside it is flat" covers every bar of the share between its last trade and its
     return, a bar on a day the market was shut included.
   - The 21 daily prices are the share's own bars, the buy day first; a bar with no volume counts,
     and the sale is at the first open it trades after that.
   - The halt's own no-volume days are inside the 20-session turnover average, as the words say. So
     a long halt makes the band harder to reach.
   - "The story is wrong" is said when the down-or-flat row's lead a trade is equal to the judged
     row's or more. No margin was written, so none is given.
6. **Two things no sentence settles, left as the first program has them.** (a) Whether a share
   whose very first price falls on a shut day has a move on its first session. (b) Two shares
   equally jumpy but for the fifteenth digit: which is ranked first. The second copy marks both
   readings of each and prints both verdicts; where they differ the stricter stands. On 19 made-up
   markets no verdict differed.
7. **The second copy knows `small` and `early` only.** Given another exam's run it marks nothing and
   ends red. A second copy of the lower bar or the halt is owed only after a pass.
8. **The kick file.** A push runs the exam the file names and no other; a file taken out, left empty
   or mistyped runs nothing. It no longer falls back to the four-way test, whose pass mark allows
   one run.

On 19 made-up markets (holidays, part days, halts, wrong prices, late listings, the fund missing for
25 sessions) the two programs then agreed on every trade, every month to 12 decimal places, the bar
and every verdict.


### What they said (28 Dec 2026, 5:40 pm to 6:15 pm Melbourne)

Each was run once, on the ASX's final prices to 24 Dec (the market was shut on 28 Dec). In every
run the blind runs passed their own check (0 or 1 of 40 passed somewhere; up to 5 is luck).

**Check one, the second copy over the morning's prices (run 52241513408): AGREES.** The second
program, written from the words alone, found the same 1,687 Specs and Ignition trades and the same
1,571 plain-rule buys, the same 96 monthly figures for every line (largest difference in the
fourteenth decimal place), the same bar and the same verdicts. The morning's figures are what the
rules give on those prices. No piece's calendar differed from the market's in that run, so the
calendar correction moved nothing in it.

**Check two, buys 2011 to 2018 (run 52241513245; second copy, run 52242332789: AGREES). Nobody
passed. Specs and the plain rule are both TURNED DOWN.**

| who | trades | lead a trade | errors (bar 2.50) | check 5 | failed |
|---|---|---|---|---|---|
| Specs A+ and A | 199 | +4.21% | 2.24 | 2.20 | 1, 5 |
| Plain rule | 1,492 | +2.16% | 2.88 | 3.00 | 3 |
| Ignition | 24 | -3.76% | -1.48 | -1.49 | 1 to 5 |

- Specs led by about as much as on 2019 to 2026 (+4.21% against +3.96%), on fewer than half the
  trades, so luck could not be ruled out: 2.24 errors against a bar of 2.50.
- The plain rule cleared the bar against similar shares (2.88) and failed on the index fund: after
  fees it was A$28,800 behind STW over 2011 to 2014 (A$19,300 ahead over 2015 to 2018).
- By the rule written first: each one's pass of the morning "stands as luck or as something that
  came and went", it is never shown or worded as an edge, and it is looked at no more. That rule
  stands. What the figures are is also written here as it is: Specs' lead was above zero in both
  periods, and never by enough.
- 1,182 of the 1,706 names have prices that far back; the companies that went under are missing,
  more so in the older years.

**The lower bar, the band cut at A$100,000 (run 52242332811). One of four lines passed, by a
hair. Not new evidence: it sorts the morning's trades into two piles.**

| who | half | trades | lead a trade | errors (bar 2.50) | verdict |
|---|---|---|---|---|---|
| Specs | A$50,000 to under A$100,000 | 285 | +4.04% | 2.53 | PASS |
| Specs | A$100,000 to under A$250,000 | 190 | +3.78% | 1.93 | NOT SHOWN (1, 5) |
| Plain rule | A$50,000 to under A$100,000 | 599 | +3.38% | 2.01 | NOT SHOWN (1, 5) |
| Plain rule | A$100,000 to under A$250,000 | 970 | +2.43% | 1.89 | NOT SHOWN (1, 3, 5) |

- The lead does not sit in one half: Specs' is about 4% a trade in both, and each half alone has
  too few trades to clear the bar. With stops sold at the day's low the passing half reads 1.74
  errors.
- Printed, never judged: Specs on every share trading A$100,000 a day or more (the other reading
  of "lower the bar to 100k"): 353 trades, +2.87%, 2.15 errors.
- One price step is 1.8% of the price at the smaller half's buys and 1.7% at the larger half's.

**The passing half on the years before 2019 (run 52243788465, the word `bands-early`). Nobody
passed.** Specs in A$50,000 to under A$100,000: 123 trades, +2.89%, 1.20 errors. So that half has
not passed its second exam. Beside it: Specs in the larger half +6.66% over 77 trades (2.45
errors); the plain rule +1.77% and +2.39%, both behind the fund over 2011 to 2014. No second copy
of the lower bar was written: one was owed only after a pass.

**Back from the halt (run 52243097339). NOT SHOWN: the idea is dropped.** 495 trades, -0.53% a
trade against similar shares (-0.33 errors), failed conditions 1 to 5. As expected.

- The control row, returns that closed down or flat: 864 trades, -5.20% a trade (-5.62 errors). It
  did not lead, so the rule "the story is wrong" was not met; the story was simply not there on the
  up side. That row is printed only, and nothing is long-only about it: it is not a rule to trade.
- One-session gaps that closed up: 767 trades, -0.32%. Any share from A$50,000 a day: 850 trades,
  -0.69%. Without the Specs days: 451 trades, -1.64%.
- One price step at its buys was 1.6% of the price.

**What is settled by these runs.**

1. The morning's Specs and plain-rule passes were real arithmetic (check one) and did not hold on
   the years before 2019 (check two). Neither is an edge. Neither is shown or worded as one, on any
   page, and nothing in the bot moves. Neither is re-tuned and tried again.
2. Cutting the band at A$100,000 found no better ground. No ruling is asked of him on a paper
   place: there is nothing that earned one.
3. Back from the halt is dropped for good.
4. Counting the morning's, eleven exams have now been sat in December. One pass in eleven that
   does not repeat is what luck gives.
5. Not tested, and the plainest reason to stop here: no run charges for the price step. At about
   1.8% of the price a side, buying and selling one step worse costs about as much as Specs' whole
   lead.


## 28 Dec 2026, evening: Specs again, with the price step charged

He: "Run Specs again with the price step charged." Written and pushed before anything is built or
run. Report only: no trade rule, grade, gate, page or book row moves.

**What this is, and what it is not.** Specs was turned down this afternoon by the years before
2019, and that stands whatever this says: nothing here can pass, and no verdict word is printed.
It is not a second try with a kinder setting, because a cost can only take away. It answers one
question: how much of Specs' lead over similar small shares is left once somebody really has to
buy and sell them.

**The prices.** No new download. The same saved prices and the same trades as the two runs of
today: run 52202714503 (buys 2019 to 2026) and run 52241513245 (buys 2011 to 2018). GitHub keeps
those files until about 4 Jan 2027. Each is marked once.

**The trades.** Specs' judged row only (A+ and A cards, A$50,000 to under A$250,000 a day), the
473 and 199 trades already marked. No trade is added, dropped or moved to another day: every
refusal (the stop 1% to 25% below the price paid, the open past the target, and the rest) was
decided on the prices as they were, and stays decided.

**The charge.** One price step against the trade on every fill.

1. The steps are the ASX's, as already assumed in `config.LENS_TRIAL_SMALL_TICKS`: 0.1c under
   10c, 0.5c from 10c to under A$2, 1c from A$2. The step is read off the fill's own price.
2. A buy is paid one step above its price. So A$2,500 buys fewer shares.
3. Every sale gets one step less than its price: at the stop, at a target, at the open after the
   signal to leave, and at the last price of a trade still open when the prices end (it has to be
   sold one day). A sale price is never taken below one step: a share at one step is sold at half
   its price.
4. The broker's fees are as before (A$6 a fill where the fund is the opponent).
5. The stored prices are adjusted for later splits and dividends, so a step read off an old price
   is not always the step of the day. Nothing corrects for that. It is said in the report.

**Three readings, all printed.**

- **A, Specs pays, similar shares do not.** The lead a trade, its error and its errors, as
  condition 1 has them, with only Specs charged. The harshest: it sets a share really bought
  against shares nobody had to buy.
- **B, both pay.** Each of the 20 similar shares is also bought one step up and sold one step
  down, each at its own price's step, on the same days. This asks whether the pick is better than
  another small share that also had to be bought.
- **C, against the index fund.** Specs after its fees and the step, against the fund held the
  same days with no step charged (one cent on STW is about a seventieth of 1%).

Beside them, for each period: the average cost of the step a trade in % of the money put in, the
middle trade's, and how many steps a side would take reading A to zero (the lead before the
charge divided by the cost of one step a side).

**What a full step is.** A harsh but fair guess, not a measurement. A buy at the opening auction
and a sale resting at a target can fill without paying a step; a stop usually pays one and
sometimes more; A$2,500 at the open of a share that trades A$50,000 a day can move the price by
itself. The truth is between the report without the charge and this one, and for stops it can be
worse than this one.

**How it is read.**

- If reading A is at zero or under in either period, the lead is not money anybody could have
  taken out, and that is the end of Specs as a thing to trade.
- If reading A is above zero in both periods and reading B is too, Specs is still turned down
  (too few trades in the early years to rule out luck). It would say only that the cost alone did
  not kill it, and that the next honest test is new trades on paper, which is his ruling.
- Reading C under zero in either period: it did worse than an index fund there once costs are
  paid.

**Checked the same way as today's runs.** The first program gains the charge as one more printed
section, and a second program, written from these words, marks the same saved prices. Their
figures are laid side by side; no figure counts until they agree.

**What I expect.** The middle trade's step is 1.8% of the price, so about 3.6% for the buy and the
sale together, against a lead of about 4%. Cheap shares pay far more than the middle one, so the
average cost is probably above 4%. I expect reading A at or under zero in both periods, and
reading B still above zero but smaller, because the similar shares are matched on how much they
move and trade, not on price, and many cost more than 50c.

### What was settled while it was built, before either run

1. **Which month a step falls in.** The buy's step is booked in the month of the buy (fewer
   shares from then on) and each sale's step in the month of that sale; the same for the similar
   shares in reading B. The totals a trade are the same whichever way; only the error moves.
2. **The fees in reading C** are the very same figures as without the charge (worked out on the
   uncharged sale). Working them out again on the smaller sale would be kinder by about 0.001%.
3. **A price exactly on a line** is in the band that starts there: 10c pays 0.5c, A$2.00 pays 1c.
4. **A sale between one step and two** (only an adjusted old price can be there). The sentence
   above fits three readings. The first program takes "never less than half its price"; the
   second prints all three. Neither run had such a sale (0 of 473, 0 of 199), so it decided
   nothing.
5. **The saved pieces were made by an earlier commit**, which the pool refuses. A command of
   its own, `remark`, marks them again and says so on the report's first screen. It was held to
   reproducing each run's own figures first: 473 trades, +3.96%, 2.9442 errors, and 199 trades,
   +4.21%, 2.2399 errors. Both did.

### What it said (28 Dec 2026, evening)

Runs 52285210240 (the 2019 to 2026 prices of run 52202714503) and 52285275724 (the 2011 to 2018
prices of run 52241513245). In both the second program's last line is AGREES, with 323 figures of
the charge laid side by side.

| | 2019 to 2026 (473 trades) | 2011 to 2018 (199 trades) |
|---|---|---|
| lead before the charge | +3.96% (error 1.34) | +4.21% (error 1.88) |
| A, Specs pays, similar shares do not | **-0.60%** (error 1.20) | **+0.12%** (error 1.82) |
| B, both pay | +2.81% (error 1.26, 2.23 errors) | +2.66% (error 1.82, 1.46 errors) |
| against the index fund, before the charge | +4.34% a trade | +2.28% a trade |
| C, Specs pays, the fund does not | -0.22% a trade (+A$6,700 to 2022, -A$9,300 after) | -1.81% a trade (-A$3,700, -A$5,300) |
| what the step cost a trade, average | 4.56% | 4.09% |
| the middle trade's | 3.68% | 3.68% |
| reading A is at zero at | 0.87 steps a side | 1.03 steps a side |

**By the reading rules written first:** reading A is under zero in 2019 to 2026 and level with
zero in 2011 to 2018 (+0.12% with an error of 1.82). The lead is not money anybody could have
taken out. That is the end of Specs as a thing to trade. Reading C is under zero in both
periods: once the step and the fees are paid it did worse than the index fund.

**What is left of it.** Reading B is above zero in both periods (about +2.7% a trade), so the
pick itself still looks better than another small share that also had to be bought, though
neither period alone clears 2.5 errors. That says something about which small shares move, not
about money: nobody can buy the similar shares for nothing either. The whole lead is about one
price step a side. Anybody who could buy and sell these shares for well under a step would keep
part of it; A$2,500 at a time in shares that trade A$50,000 a day cannot count on that.

**What I expected, and what came.** Reading A at or under zero in both periods: yes in the later
years, and in the early years it came out a hair above, which no error band tells from zero.
Reading B above zero but smaller: yes. The average cost above 4%: yes.

**Settled by it.** Specs stays a shortlist and nothing more, never shown or worded as an edge.
No paper trades of it are proposed. It is not re-tuned and tried again with a kinder charge
(half a step, limit orders): that would be a second try. Nothing in the bot, the deck or the
Specs page moved.


## 29 Dec 2026: the wide search, and the three things he said yes to

Viv, 28 Dec: "Find me an edge attack this from many different angles ... a giant swarm ... find a
strategy that's actually working". Sixteen groups put up 61 ideas, a second group attacked each,
four judges ranked what was left. **No return was run for any of them.** Eight were left standing
and none is a strategy that is working. He was shown five and asked four questions; his answer,
29 Dec: "Yes to all". This section is written and pushed before anything below is built or meets
a price. **Report only: no trade rule, grade, gate, page or book row moves.**

Counting honestly: December has had eleven exams and one pass that did not repeat. Nothing below
is an exam yet. A is a cost read on the book's own trades, B is a count of headlines with no
price in it, D is a check that can only fail. Whatever goes on from B to an exam has its pass
mark written here first, at a bar raised for one more line.

### A. Where a stop gets filled (a cost read, not a pick)

The book learns of a stop at the next scan and books that scan's price. An order resting at the
stop would have filled at the stop, or at the open on a gap, and would also have filled on a
quick dip the book sometimes lives through. The `resting_stop` stamp of 22 Dec is written only on
closes that never reached target 1, which leaves out the trades a resting order hurts most (under
the stop between scans, lived, then ran). So the stamp is widened first, report only:

- **A close that reached target 1 gets the stamp too.** For such a row the resting-order result
  is -1R if a daily low touched the stop AS TAKEN on a bar after the fill bar and before the bar
  on which target 1 was booked (a gap under the stop fills at the open, as the stamp already
  has it); otherwise it is the R the book booked. A touch on the target-1 bar itself cannot be
  put in order from daily bars: it counts as not touched and is counted apart on the report.
- Rows that never reached target 1 keep the stamp exactly as it is. No key still means "not
  known", never "not reached".

**The read, written now.** Every close the bot's rules made of a row opened on or after
22 Dec 2026 that carries `fill_bar` and the stamp. Difference = the resting-order R less the R
booked, both before costs. The average of the differences, with its error taken by exit week.
The markets are pooled for the answer and printed apart as description only.

- **One read**, on the day the 150th such close lands or on 30 Sep 2027, whichever is first.
  Under 80 by then is NO READ.
- **SHOWS A SAVING** if the average is above zero by 2.5 errors or more and above zero in both
  halves of the closes by exit date. Anything else is NOT SHOWN.
- It is worded as "R saved a trade by where the stop is filled". It says nothing about which
  shares to buy and cannot make rules that do not pay into rules that do. Acting on it is a
  rule change for a later cycle and his call.
- What I expect: the replays put it at 0.03R to 0.05R a trade, and this read can see about
  0.09R. More likely than not it reads NOT SHOWN.

### B. ASX company announcements: a count first, with no price in it

The one idea left that reads something the price searches never saw: buy an ASX share the day
after a price-sensitive announcement whose headline says guidance or a profit forecast was
raised. Before any of that, whether the headlines can be had at all, and whether there are
enough. The ASX site refuses this session, so the count is one read-only run on GitHub.

**The words, frozen now, before a single headline has been read.** An event is an announcement
that carries the ASX's price-sensitive mark and whose headline, with capitals ignored,

- holds one of: upgrade, upgrades, upgraded, raises, raised, lifts, lifted, increases, increased;
- AND one of: guidance, earnings, profit, forecast, outlook, EBITDA, NPAT;
- and holds none of: downgrade, resource, reserve, rating, facility, placement, offer, buy-back,
  buyback;
- and does not start with: Appendix 4D, Appendix 4E, Half Year, Half-Year, Full Year,
  Preliminary Final, Annual Report (the result itself is not guidance).

Each word is matched as a whole word. One event a company in any 60 days: a second inside 60
days of a counted one is not counted.

**Whose headlines.** ASX names whose 20-session average turnover is A$300,000 or more on the day
of the check, funds and trusts left out by the bot's own name rules. That is today's list of
today's survivors; an exam would ask for the turnover on the day before each event, which can
only take events away. So the count leans generous, and a miss is a clear miss.

**The run.** One request at a time, a second apart, the browser-shaped reader the scanner already
uses for the ASX's company list. No announcement itself is opened, only the lists of headlines:
the documents sit behind the ASX's terms page. It first asks for 20 names fixed in config
beforehand (ten listed before 2015, ten since 2020) for 2016, 2020 and 2025. If the site refuses,
it stops there: nothing is retried through anybody else's servers.

**The go lines.**

1. **It answers:** at least 18 of the 20 names give a readable list (date, time, the
   price-sensitive mark, headline) for every year asked since they listed.
2. **It covers:** for each year from 2019 to 2026, a readable list for at least 95% of the names.
3. **There are enough:** at least 600 events from 1 Jan 2019 to the day of the run, falling in
   at least 60 different calendar months.

All three: GO, and the exam's pass mark is written here and pushed before any price is run (the
four-way test's own exam: 20 similar ASX shares bought the same morning, STW after A$6 a side,
both halves, blind runs first, one run, the years before 2019 kept shut). Any one missed: NO GO.
The idea is dropped, and the words are not loosened and tried again.

The run also prints, as description only, how many price-sensitive headlines hold "guidance",
"trading update", "market update" or "outlook" at all. Those figures can start nothing.

**What I expect.** That the site answers a GitHub runner: about even. That the count reaches 600:
less than even, because companies mostly write "Trading Update", which does not say which way.
If it goes on to an exam, a pass there: 3 to 12 in 100.

### C. Fully franked dividends over the ex-date

He said yes to pursuing it. It cannot start: no free history of franking percentages was found,
and the paid one is his open data-provider decision. Nothing is built. When a history exists its
first step is a count (at least 3,000 fully franked events of 2.5% or more on liquid shares since
2019), then a pass mark here, marked twice: with the tax credit counted, and on price alone.

### D. The index fund on a sharp dip in an uptrend (a rule for spare cash)

It buys a fund. He was asked whether he wants it at all, given "leave funds and trusts out", and
said yes. It is never worded as beating the fund: it sits in cash about four days in five and is
expected to finish behind the fund in dollars.

**The rule, the published numbers (Connors, 2008), fixed, no grid.** SPY, daily bars, adjusted
for dividends throughout. A signal is a close above the average of the last 200 closes with the
2-session RSI (Wilder's, the house RSI) under 10. Buy at the next session's open. Sell at the
open after the first close above the average of the last 5 closes, or at the open after the 10th
session held, whichever comes first. One position, nothing added, no new signal while one is
open. 0.1% a side. Cash earns nothing.

**Part one, 2008 to 2018: it can fail here and cannot pass.** How this rule did in those years is
in print and I have read it, so a good figure there proves nothing. One run on GitHub, every
price after 31 Dec 2018 cut off before anything is looked for (prices from 2007 for the
averages; signals from 2 Jan 2008).

- The opponent is the same trades moved later: every trade moved by the same number of sessions,
  for 1 to 60 sessions, each trade keeping its own length; 60 books. P = the share of the 61
  books (the real one counted) that average at least what the real one does.
- **FAILED** if the real book's average trade after costs is not above zero, or P is over 0.05.
  Then it is dropped, and not tried again with other numbers or on another fund.
- **NOT FAILED** otherwise. That starts part two and says nothing else.
- Printed beside it, never judged: dollars against SPY held throughout, and the share of days
  in the market.

**Settled while it was built, before the run (29 Dec).** Where the words above were silent:

- The day a trade is bought counts as its first session held; its own close can be the first
  close above the 5-close average. The close that sets off a sale is no new signal.
- A moved trade that runs on past the last bar is sold at the last close. One whose buy day
  falls after the last bar cannot be bought and is left out of that book; the report counts
  them. It touches only the last trades of December 2018.
- A moved book that cannot be averaged counts against the rule. P 0.05 or under therefore
  means at most two of the 60 moved books did as well as the real one.
- There are two answers on the rule and no third: a book with no trade in it has no average
  above zero and reads FAILED. If the prices are not usable (not in order, not
  reaching from the first days of 2007 to the last days of 2018), nothing of the rule is
  worked out and the run says so: that is no answer on the rule.
- Beside the answer, US$10,000: in the rule, every trade made with all of it; in the fund,
  bought at the first open of 2008 and sold at the last close of 2018, each at 0.1% a side.
- The run is its own push after the code is on main, so the code can be read first.

**Part two, the only one that counts: forward, on paper, from 1 Jan 2027.** Nothing has to be
recorded: SPY's bars give the trades back exactly. One read on the day the 100th trade closes
(about seven years at 14 trades a year). PASSED if the average trade after costs is ahead of
the moved books' average by 2.5 errors or more, errors taken by entry month, and above zero in
both halves of the trades. Until then it is not shown or worded as anything.

**What I expect.** Part one: more likely not failed than failed, which is why it cannot pass
there. Part two: about 1 in 10.


### Settled while A and B were built, before any run (29 Dec)

Each piece was built by one group and attacked by a second. What the words above left open, and
how it was closed:

**A, the stamp.**

- Only closes the bot's rules made get the wider stamp, and only rows that carry `fill_bar`.
- **A row never goes missing because of how it came out.** The first build kept a target-1 row
  whose bars no longer matched its fill (a dividend since) when it had not touched the stop and
  dropped it when it had, which would have thrown out exactly the costly rows. Now such a row
  gets no stamp either way.
- A row with no single readable date for target 1 gets no stamp.
- The two halves are the first half of the closes by exit date and the rest. With closes in one
  exit week only, no error can be taken and it reads NOT SHOWN.
- The read is of the first 150 closes by exit date, worked out each time the pack is run. On
  the date it is read once 30 Sep 2027 is over.
- A touch counts only when every bar from the fill to the target-1 bar can be read; with a
  hole in them the row gets no stamp, touched or not.

**B, the count.** Nobody had seen the ASX's page when the reader was written, and a NO GO drops
the idea for good. So:

- **A NO GO is said only on a clear miss.** A line missed because pages did not come is COULD
  NOT FETCH; one missed because the reader could not read what came, or because a list is known
  to be cut short (it links to a further page, which is not followed), is COULD NOT CHECK.
  Neither is an answer on the idea. The reader is then mended from the pages it saved and the
  count is run again: that is the first whole run, not a second try. A GO or a NO GO is final.
- Line 3 missed with every line-2 list in hand is NO GO unless the lists not had could hold the
  shortfall, at seven events at most for a company in a year.
- In the probe a readable list has at least one row. A page of another year's rows than the one
  asked is the reader's trouble, not the site's. A probe in which no page gave a single row
  has shown nothing about the site: COULD NOT CHECK.
- **The probe also asks for two years that must be empty** (PXA and JDO for 2016, before
  either listed). Both must read as an empty list. If either does not, the reader does not
  know what an empty year looks like and the run stops there, COULD NOT CHECK, before the
  long count. They do not count toward the 18 of 20.
- A list counts as cut short on any link that says next, more or older, or is marked as the
  next page. The headline of a list row is not such a link ("More gold at ..."): a row
  whose date cell holds a date and nothing else is a row of the list.
- The price-sensitive mark is believed only while 1% to 90% of the probe's rows carry it.
- A list is still readable with up to 2% of its rows unread; they are counted.
- Whole words are taken to the letter: "Resources", "Reserves", "profits" and "forecasts" are
  not the listed words. Exactly 60 days after a counted event counts again.
- Today's bar is left out of the turnover until the ASX day is final. Under three quarters of
  the names priced is COULD NOT CHECK.
- A page is tried again only after a server error, a timeout or an answer cut short; a refusal
  never. Ten answers in a row that are no list stop the run. It stops asking after 300 minutes.
- The 20 probe names: BHP, CBA, CSL, WES, WOW, TLS, QAN, COH, JBH, REA; ABB, NXL, DBI, TUA, MGH,
  PXA, JDO, GQG, VNT, SDR.
- The merge that brings the code to main is the first run.


### What D said (run 52390392365, 29 Dec 2026, 8:35 am Melbourne)

One run, under a minute: 3,020 daily bars of SPY from 3 Jan 2007 to 31 Dec 2018, every later bar
cut off first.

**FAILED. The index dip rule is dropped.**

| | |
|---|---|
| trades, 2008 to 2018 | 80 |
| average trade after costs | +0.160% |
| P against the same trades moved later | 0.164 (9 of the 60 moved books did at least as well; 0.05 or under was needed) |
| trades above zero | 67.5% |
| days in the market | 10.3% |
| US$10,000 in the rule | US$11,144 |
| US$10,000 in SPY, held throughout | US$21,379 |

- The average trade was above zero, and buying on those days was not shown to be better than
  buying a few weeks later: the moved books ran from -0.448% to +0.380% a trade, and nine of
  them matched or beat the real one.
- **What I expected, and what came.** I wrote "more likely not failed than failed". It failed.
  I also guessed about 150 trades; there were 80.
- By the rule written first it is not tried again with other numbers or on another fund. Part
  two, the forward paper test from 1 Jan 2027, does not start.


### What B said (run 52388811238, 29 Dec 2026, 8:25 to 10:10 am Melbourne)

One run, one hour 45 minutes, 3,068 pages asked of www.asx.com.au one at a time. No price was
scored and no announcement was opened.

**NO GO. ASX guidance-upgrade headlines are dropped.**

| go line | | numbers |
|---|---|---|
| 1. It answers | MET | 20 of 20 probe names gave a readable list for every year asked (18 needed) |
| 2. It covers | MET | every year from 2019 to 2026 readable for 100.0% of the 382 names (95% needed) |
| 3. There are enough | MISSED | 107 events in 52 calendar months (600 in 60 needed) |

- The names: 382 ASX companies trading A$300,000 a day or more, of 1,706 left once 357 funds and
  trusts were out. They are today's survivors, so the count leans generous.
- How 228,570 headlines since 1 Jan 2019 became 107: 180,257 did not carry the price-sensitive
  mark, 47,759 held no word of the first list, 439 no word of the second, 1 a word that rules it
  out, and 7 fell inside another event's 60 days. By year: 9, 8, 15, 16, 17, 12, 11, 19.
- **The reader read the real page.** Nobody had seen it when the reader was written, so this was
  checked before the answer was taken: the raw page in the log is a three-column table (date,
  price-sensitive mark, headline), the shape the reader expects. Rows read 232,051, rows it
  could not read 0, rows dated in another year 0, pages that link on to a further page 0, most
  rows on one page 734. The mark sat on 11.9% of the probe's rows, inside the 1% to 90% it is
  believed at, and the two years that had to be empty (PXA and JDO, 2016) read empty. So this is
  a clear miss and an answer, by a factor of more than five.
- Description only, it starts nothing: 764 price-sensitive headlines hold "guidance" at all,
  whichever way it points, and 815 "trading update". Companies mostly do not put the word
  "upgrade" in a headline. By the rule written first the words are not loosened to reach 600.
- **What I expected, and what came.** I wrote that reaching 600 was less likely than not. It
  came nowhere near.
- Settled by it: no exam is written, no price is run, and the idea is not put up again with
  other words. `asx_announcements_check.yml` stays for the record; another run is his call.
