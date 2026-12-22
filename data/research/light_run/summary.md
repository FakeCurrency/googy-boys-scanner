# Light price run: would it have booked the same fills?

Report only: nothing reads this file. Written by `python3 scripts/research/light_run_study.py --write` from the book and the scan files as committed at `2058c09d` (2026-12-22 09:24 UTC). Every fill is in `summary.json` beside it.

## The question

The plan is one full **signal run** per market after the close, which lists the next session's armed candidates, and a light **price run** in the session that fetches only the held names and that list. Would that have booked the fills the paper book holds?

## The answer

Mostly yes. The book holds 187 fills from hc4-1 and hc4-2 (hc4-3 has none yet). 162 were booked in session, which is the light run's job, and 25 by the closing scan.
4 of the 162 fell on a day the exchange was shut (GLBE, GRFS, HSTM, WFRD on 2026-11-26): the bot has had a rule against that since 22 December 2026, and a light run would keep it.

- **157 of the 162 in-session fills (97%) are the same fill.** The previous close's scan already listed the name in the same cell, so a light run prices it at the same minute off the same feed and books it. For 154 of them the entry and stop were the same to within 0.1% in both scans.
- **5 (3%) would have been missed.** The previous close's scan did not list the name in that cell. A later full scan did, and the bot followed it. For 3 of the 5 that later reading was the wrong one.
- **On the strictest reading it is 113 of 120 (94%).** The list above is the last one before the open, some days an overnight or weekend re-scan that a single signal run would not have. The first scan stamped once the bar was final (16:40 Sydney; 16:30 New York) listed ASX 60 of 66, NASDAQ 53 of 54. 3 of the same fills were on a later re-scan only (NGI, PMT, SNL on 2026-09-21); that first scan still read an older price for all 3. The other 38 stock fills had no such scan to ask.
- **25 fills were booked by the closing scan itself**, minutes after it first read that day's bar. 23 of them were new at that close (22 not on the previous list, 1 on it with another plan): only a signal run that still books could have those. The other 2 were already on the previous list.
- **The whole list barely moves when the evening scan downloaded every name.** Names on one side only, that evening's list or the next session's, against the names it listed (a name counts once a session): ASX, every name downloaded: 3 against 113 listed (2.7%); ASX, some names filled from the cache: 91 against 628 listed (14.5%); NASDAQ, every name downloaded: 8 against 1,074 listed (0.7%).

## Counts per market

| Market | Fills | Booked in session | Same fill | Missed | Booked by the closing scan | Cannot say |
|---|---|---|---|---|---|---|
| ASX | 71 | 66 | 63 | 3 | 5 (5 new at that close) | 0 |
| NASDAQ | 111 | 92 | 91 | 1 | 19 (18 new at that close) | 0 |
| Crypto | 5 | 4 | 3 | 1 | 1 (0 new at that close) | 0 |
| All | 187 | 162 | 157 | 5 | 25 (23 new at that close) | 0 |

By cycle: hc4-1 108 fills (96 same, 4 missed, 8 by the closing scan); hc4-2 79 fills (61 same, 1 missed, 17 by the closing scan); hc4-3 none yet.

For scale, what those fills have made in the book so far (booked R plus open R at the last mark): the 157 same fills -13.25R in total, the 5 missed +0.47R, the 25 booked by the closing scan -1.35R.

## Terms

- **Cell**: a timeframe and trigger the bot may trade, for example 1W reclaim.
- **Previous close's scan**: the stand-in for the signal run. For a stock fill it is the last scan stamped from the previous session's close up to the open. For crypto it is the first scan of the fill's UTC day, because the daily bar closes at 00:00 UTC.
- **Closing scan**: a stock scan stamped from the close to the bot's cut-off 15 minutes later (16:15 Sydney; 16:15 New York), or crypto's first scan of the UTC day. It is the first scan to read that day's bar as complete, and the bot can still book.
- **Same fill**: same name, same cell and, run at the same minute, the same price. A price run that fires earlier or more often than today's scans would book the same name sooner, at that minute's price.
- **Different last close**: a later scan reads the last completed close differently while the closes before it are unchanged (to 5 significant figures). A row whose whole series moved, as after a dividend, or that gained or lost a bar is not counted.

## The fills a light run would have missed

| Fill | Cell | Booked (market time) | Previous close's scan showed | The scan the bot followed showed | What changed |
|---|---|---|---|---|---|
| ASX CEH | 1W reclaim | 13 Oct 13:17 Sydney | 12 Oct 16:45: short, A+, weekly reclaim, bar 2026-10-16, last close 0.475 | long, A+, weekly reclaim, bar 2026-10-09, last close 0.49 | The later scans had lost the previous session's bar (74% of that scan's rows had) and triggered on an older one. |
| ASX PPS | 1W reclaim | 13 Oct 13:17 Sydney | 12 Oct 16:45: long, A, weekly retest, bar 2026-10-16, last close 0.625 | long, A+, weekly reclaim, bar 2026-10-09, last close 0.62 | The later scans had lost the previous session's bar (74% of that scan's rows had) and triggered on an older one. |
| ASX OBL | 1W reclaim | 1 Dec 11:16 Sydney | 30 Nov 16:45: short, A+, weekly retest, bar 2026-12-04, last close 1.615 | long, A+, weekly reclaim, bar 2026-12-04, last close 1.62 | The last close read 1.615 at the previous close's scan and 1.62 in session. The first was the price the scan before it already had. |
| NASDAQ AEP | 3D reclaim | 28 Sep 13:26 New York | 28 Sep 08:12: long, A, 3d retest, bar 2026-09-25, last close 118.35 | long, A+, 3d reclaim, bar 2026-09-25, last close 118.35 | The last 30 closes were the same, but the 3D 200-bar average read 114.807 at the previous close's scan and 117.575 in the one the bot followed: that download carried different older prices. The next scan read 114.807 again. |
| Crypto GOMINING | 3D reclaim | 18 Oct 07:25 UTC | 18 Oct 00:24: short, A+, weekly reclaim, bar 2026-10-16, last close 0.370487 | long, A+, 3d reclaim, bar 2026-10-16, last close 0.374336 | The later scan had one more completed bar: it reached the feed late. |

A weekly bar carries its Friday's date and a 3-day bar the date it starts, so a weekly bar can be dated after the scan.

In all 5 the daily prices under the row were not the same in the two scans. Both read completed bars only, so the data itself changed in between. Repeated full scans pick such a change up; a single signal run does not, and the light run would trade the older list all session.

In 3 of them (CEH, PPS, AEP) the scan the bot followed was the one at fault: it was short of the previous session's bar, or read older prices that neither the previous close's scan nor the next one had. A miss like that is not the light run's loss.

## Booked by the closing scan

24 stock fills were booked between the bell and the bot's cut-off (16:15 Sydney; 16:15 New York), on a scan that had just read that day's bar. 23 of them were new at that close. A signal run placed after the bar is final (16:40 Sydney; 16:30 New York) is past the cut-off and would book none of them. 23 of the 24 were in the same cell on the last list written before the next open (for 16 that list is the booking scan itself: nothing ran after it), so a light run would have priced them a session later, at that day's price. Keeping the fills as they are means a signal run that still books inside the cut-off.

- ASX (5): ELD 2026-11-16, HCH 2026-11-18, AMC 2026-11-23, AUE 2026-11-23, EHL 2026-11-23.
- NASDAQ (19): HTLD 2026-10-27, LKFN 2026-10-27, DORM 2026-10-28, IMCR 2026-10-28, OCFC 2026-10-28, KMB 2026-10-29, LKFT 2026-10-29, MIDD 2026-10-29, REYN 2026-11-06, BMRN 2026-11-17, TWFG 2026-11-17, ALGN 2026-11-18, CALM 2026-11-18, GOOGL 2026-11-18, MGEE 2026-11-18, HON 2026-11-23, FTRE 2026-12-15 (already listed), SSRM 2026-12-15, EWBC 2026-12-17.
- Crypto (1): GOMINING 2026-12-01 (already listed).

How finished was the bar those fills were read from? Of all the rows an after-the-bell scan published, the share with a different last close a session later: ASX 72.7% (5,944 of 8,173, typically by 0.42%), NASDAQ 5.5% (954 of 17,367, typically by 0.061%).

## Where the two lists differ, and why

The fills are only the names the bot took. This sets the whole list from the previous close's scan (longs at A or A+ with an armed plan in a bot cell, the book's own gates not applied) against the lists of that session's in-session scans, and counts the published rows with a different last close a session later.

| Market | Previous close's scan was stamped | Sessions | Lists identical all session | Names on its list | On its list only | On in-session lists only | Rows with a different last close next session |
|---|---|---|---|---|---|---|---|
| ASX | that evening, after the bar was final; every name downloaded | 9 | 6 | 113 | 1 | 2 | 17 of 1,930 (0.9%) |
| ASX | that evening, after the bar was final; some names filled from the cache | 45 | 10 | 628 | 29 | 62 | 1,548 of 9,398 (16.5%) |
| ASX | on a later day (overnight, a weekend, before the open); some names filled from the cache | 13 | 9 | 142 | 4 | 3 | 25 of 2,871 (0.9%) |
| NASDAQ | that evening, before the bar was final; every name downloaded | 39 | 34 | 757 | 2 | 5 | 210 of 13,293 (1.6%) |
| NASDAQ | that evening, after the bar was final; every name downloaded | 14 | 13 | 317 | 0 | 1 | 42 of 4,419 (1.0%) |
| NASDAQ | on a later day (overnight, a weekend, before the open); every name downloaded | 12 | 10 | 237 | 0 | 2 | 1 of 3,860 (0.0%) |

A name on its list only is one a light run would have carried, and could have booked, while no full scan that session listed it. A name on in-session lists only is one a light run would not have had.

**ASX: the closing scan often reads an earlier price as the close.** When a download drops names the scan fills them from its frame cache, with whatever an earlier scan fetched, and after the bell that frame's last bar is read as the finished day. In 45 sessions the previous close's scan, stamped that evening, had filled names that way: typically 24% of them, at most 34%. 1,548 of the 9,398 rows both scans published (16.5%) then read a last close that the next session read differently (typically by 0.4%). Where a scan before it that evening had the name too, the value was exactly that scan's in 1,468 of 1,495, against 35% of the rows that did not change, and the next close's scan sided with the session's reading in 1,353 of 1,358. The more names came from the cache, the more rows changed (correlation 0.88 over 54 sessions).
In the 9 sessions where that scan downloaded every name, 17 of 1,930 rows (0.9%) differed.

Of the rows whose bot cell was not the same in the two scans (a cell in one and none in the other, or another cell), those whose completed closes also differed: ASX 98 of 104, NASDAQ 4 of 7.

## What a signal run needs, from the above

- Every listed name read off a frame fetched after the bar is final. A name the cache filled in carries an earlier price: fetch it again or leave it off the list. The bot already refuses to fill off a cached frame; the published list does not. It costs fills: NGI, PMT, SNL, OBL were not on the first list written once the bar was final because it read an older price for them.
- A ruling on the after-the-bell fills: a booking pass inside the cut-off, or those fills move to the next session.

## What the history cannot show

- The rows the bot read were in memory; the published rows are a copy.
- The book's own gates (free slots, the sector cap, the re-entry cooldown, the earnings buffer, the liquidity gates, the R:R re-check at the fill) are not replayed. A light run would run the same code on the same book, so they are taken as equal. For the same reason nobody can say whether a name that was only on the previous list would have been booked.
- The price a light run would have fetched is taken to be the full scan's, since both would read the same delayed feed at the same minute. A price run that fires earlier or more often would book sooner, at another price; that is not modelled.
- Which names a scan filled from its frame cache is not published, only how many. That a changed close was an earlier price rests on it matching the scan before.
- Why one download carried different older prices for a name from the next one. Only the result is published.
- What a signal run placed after the bar is final would have listed on the nights no scan was stamped then (before 39 of 65 NASDAQ sessions).
- A scan that ran but never committed is invisible.
- Exits are not tested: a stop, target or time stop needs only a price for a held name, which the light run fetches by design.
- The crypto lists were not compared scan by scan (2,476 scan commits for 5 fills); each crypto fill is judged on its own.

## How it was read

Each fill's own scan is the last one stamped before the fill. As a check on the method, that scan was found for 187 of 187 fills, its published row walks to the cell the fill was booked on for 187, and its plan's stop is the stop the book row was opened with for 187. Scan commits since 2026-09-07: ASX 797, NASDAQ 808, Crypto 2,476 (every stock scan was read; crypto scans were read around its fills).
