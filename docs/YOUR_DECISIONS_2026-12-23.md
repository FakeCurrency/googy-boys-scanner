# Waiting for you (updated Thu 24 Dec 2026, after the company-news data check)

**Answered on 24 Dec: "Yes on all".** Every pick below stands. 9 is live; 10, 11, 18 and 22 are
being built; 3 to 6, 8 and 12 to 15 start with the new cycle hc4-4; 7 stays as it is; 16 and 17
are turned down; 20 is shelved. **19 is set:** A$100,000 account, A$2,000 a trade, a pause at
A$10,000 down, and a stop date of 31 December 2027. The record is at the end of
`docs/DECISIONS_2026-10-14.md`. Still yours to click: the four switch-ons below.

**In short.** Your bot, the three screens and one plain rule have now been tested. None has shown
an edge. So no real money on any of them; the bot carries on with paper.

**How to answer:** "your pick on 4, 8, 18", or "your pick on all", or say what you want instead.
Nothing here happens until you do. The full reasoning is in `docs/DECISIONS_2026-10-14.md` and
`docs/GAMEPLAN_2026-12-22.md`.

## If you only do three things

- **Read the index-fund page:** the private one of 24 Dec, "Buying an index fund regularly"
  (number 23, answered).
- **Step 1 below: the phone alert.** Ten minutes, and you hear about trouble in minutes instead
  of from an email hours later.
- **Yes to 18 and 19: the dates we check the bot, and the bar for real money.** They stop a rule
  that only looks good from ever reaching your account. For 19 I need your account size, the size
  of a trade, the loss that pauses it, and an end date.

## Number 23: what next? Answered: both

You said "do both" (23 Dec).

- **(b) The page is written.** The current one is private to you: "Buying an index fund
  regularly", 24 Dec. The first version has been taken out of the repository.
- **(a) The data check is done (24 Dec), and half of it goes on.** You saved the SEC line, so there
  is nothing more for you to do here.
  - **Bosses buying their own company's shares: goes on.** 1,287 signals on the NASDAQ list since
    2019, where I had asked for 300. The rule and its pass mark are written down and pushed before
    any price is run: buy after two or more bosses bought, hold a month.
  - **Profits up or down on a year ago: stops here.** About 2,100 usable reports, where I had
    asked for 3,000. I do not loosen a line after the fact.
  - Expect a no. What is left to earn once such a form is public is probably about 1% or less, and
    the exam would miss most leads under 1% to 2%.
- **(a) The exam is done (24 Dec): no, but closer than anything else.**
  - On your NASDAQ list the rule made 1.64% a trade more than similar shares bought the same day,
    over 716 trades in eight years. That cleared the bar for luck.
  - It still failed, on one of the six conditions: after fees it was US$400 behind the index fund
    over 2019 to 2022 (and US$8,200 ahead from 2023). The pass mark asked for both.
  - Over all US shares it led by 0.52% a trade, which luck gives easily.
  - Half of the lead came from 5 trades of 716, and most of the rest from 2025.
  - The exam was built twice and both copies found the same trades and the same answer.
  - As written before the run: I stop looking for a rule in US company news, and I do not change
    the rule and try again. Regular index-fund buying stays the honest thing to automate.

## What the four-way test said (number 21 is done)

PhaseMap, Momentum, Ignition and one plain rule (hold the past year's strongest shares), each
against a similar share bought the same day and against an index fund held the same days. Every
ASX and NASDAQ name on your lists (no crypto), eight years, the pass mark written down first. Two
separate programs counted it and agree on every trade.

- **Nobody passed, and nobody came close.**
- **Momentum picks no better than a similar share bought the same day.** Any lead it has is most
  likely less than its fees.
- **PhaseMap did not beat a similar share either.** It could still have a small lead, but most
  likely one too small to pay its fees.
- **After fees both fell behind an index fund,** by about $15 to $17 on every $2,500 trade. About
  half of that is the fees; the rest can be luck.
- **Ignition trades too rarely to judge** (213 trades in eight years). The test says nothing for
  it and little against it.
- **The plain rule ended level with the index fund:** $34,000 ahead up to 2022, $35,000 behind
  since. That is 1,951 trades for nothing extra.
- **What I take from it:** none of these screens showed a rule for picking shares, so I stop
  looking in them. They still show you what is moving; they do not tell you what to buy.
- **If you want money on autopilot,** a regular index-fund purchase is the honest choice: that is
  23 (b). These were very good years for the US fund, so do not expect the same again.
- **The test is now a tool.** Once a new price rule is written and its pass mark is set, running
  it takes five minutes and is free.

## Switch-ons only you can click (about ten minutes each)

Steps are in `OPERATIONS.md`, "Owner steps".

- **Step 1.** Phone alert (ntfy, free). An alarm that stays open buzzes quietly every
  6 hours; say so if you would rather have it once a day.
- **Step 2.** A login on the close and scan buttons (Cloudflare Access). Follow the
  order: out of order it can lock the whole site and stop the scans. The buttons
  already know how to say "Log in"; press SCAN once in the phone app afterwards,
  the one place nobody could test.
- **Step 3.** An uptime monitor. You may already have one from August; if so it
  only needs a second address.
- **Step 4.** An encrypted copy of the book in your own Cloudflare storage. Keep
  its password in your password manager and never paste it into a chat.

## Which names may the bot trade?

Measured on real names; every one is in `docs/archive/PRODUCT_RULE_NAMES_2026-12-22.md`.

| # | Question | My pick |
|---|---|---|
| 3 | Let Premier Investments (PMV) and NZ King Salmon (NZK) back in? They are ordinary companies the new product rule caught by name | Yes |
| 4 | Match the fund words as whole words? "ETF" inside NETFLIX keeps Netflix out; Wintrust, Trustmark and TrustCo are out the same way | Yes |
| 5 | Keep out the lenders NASDAQ does not label as funds (GAIN, CSWC, NMFC, HRZN, RWAY) and the preferred line WAFDP? Twelve like them are already out. The open GAIN trade stays as taken | Yes |
| 6 | Keep out the eight NASDAQ property trusts that get through (AGNC, EQIX, GLPI, LAMR, LINE, PECO, REG, SBAC)? | Yes, REITs are out elsewhere |
| 7 | Asset managers' ordinary shares (PAX, VINP, NGI): in or out? | Your call; out today |
| 8 | Take the two fund tokens out of crypto (SPYX the S&P 500, QQQX the Nasdaq)? | Yes |

## Small corrections that change published rows

| # | Question | My pick |
|---|---|---|
| 9 | When Yahoo refuses some names, the ASX closing list can show an earlier price from that day as the close (one row in six after such a scan, against one in a hundred normally). It has not happened since the 22 Dec download fix. Close the gap anyway? | Yes, no hurry |
| 10 | Show ASX coverage as 99.6% of what can be priced, and turn its dot amber under 95%? Today it says 90% because 208 debt lines have no price feed | Yes |
| 11 | PhaseMap 1.4.1: drop a leftover quiet range, print one-price bands properly, no halt tag on a coin with no volume feed? | Yes |

## Trade rules for the next cycle

Nothing changes while hc4-3 runs. These are for hc4-4. The replay settled 16 and 17;
12 to 15 make the record more honest or the bot a little stricter, and none of them
is a promise of profit.

| # | Question | My pick |
|---|---|---|
| 12 | A trade booked in the 15 minutes after the bell pays a closing price nobody could still get (24 of 182 stock trades). Price those at the next day's open, and hold ASX alerts for the 4:40 pm scan? (That early reading undid 30 of the 119 ASX alerts logged just after 4 pm in December) | Yes to both |
| 13 | A buy needs that stock's own price for the day? One ASX trade (LFG, 26 Nov) was booked at the day before's close, about 0.28R kinder than real | Yes |
| 14 | And a sale? Peet (PPC, open) has not traded since 16 Dec, yet the bot will book it as sold at its last price, 1.85, on 11 January. NATH went the same way in October | Wait up to two sessions for a real price, then close at the last one and mark it |
| 15 | Check reward against risk again at the fill for reclaims, as breaks already are? Six open trades sit under the 1.5 minimum (MMSI is at 0.81). The full replay: no harm, and no gain that held in both halves of the list | Yes, as a stricter rule |
| 16 | Wait 7 days before re-buying after a time stop? Live, second tries did worse (-0.19R against +0.12R), but the full replay found no difference over nine years | No: harmless, and it does nothing |
| 17 | Bring the 3D reclaim back? Over every name it failed; off the ASX alone it looked better on the whole list and in neither half of it. The 159 taken live average -0.12R, open ones and all | No, closed |

## How we judge it

| # | Question | My pick |
|---|---|---|
| 18 | Freeze the five drafted checkpoints for hc4-3? A bad result then stops a setup without an argument. I drafted the line for "go" too loose: a worthless system would pass about one time in six. I would tighten it to one time in twenty | Yes, with the tighter go line |
| 19 | Set the bar for real money? The evidence half is drafted. You add the account size, the size of a trade, the loss that pauses it, and the date we stop trying. The replay's part should be harder than I drafted it: beat a similar share bought the same day AND an index fund, not random days. No market does that today | Yes: it is what keeps real money out until something earns it |

## Next piece of work

| # | Question | My pick |
|---|---|---|
| 20 | Phase 5: a screen for watching a bot (health, today's trades, slots, loss room, money at risk on one phone screen)? | Not now (I had said yes). The bot trades on paper only, and the journal page already shows its trades |
| 22 | Two figures on the site read like an edge and are not one. PhaseMap's first-target hit rate: prices made up by coin flips reach the first target 42% to 44% of the time; the page shows 41% for NASDAQ and 30% for the ASX. And Ignition's ASX replay beat random days, which is easy; the four-way test did not confirm it. Say so beside both, and reword the "Liquidity is the edge" card? | Yes, a small job |

PhaseMap's gain on the Insights page is put right (part of 21): it had counted signals nobody
could have bought. What counts there is the lead over the same orders placed on random days. After
20 sessions it is now 0.7% on NASDAQ (it said 2.3%) and 0.2% on the ASX (it said 0.75%). Even that
is no sign of good picks: it is small enough to be luck, and other shares bought the same day the
same way gained about as much. No signal or grade was wrong.

One thing not to buy now: price history that includes the companies that have gone under. The
tests use only companies still listed today. That flatters most rules, and still nothing passed.
(PhaseMap is the exception. Even with that put right its lead would not pay its fees.)

## Already done: what the full replay said (number 1)

Every name, ten years of prices, today's rules at the live limits: 2,865 trades.

- **No edge is shown.** The bot made about $27,000 to $54,000 after fees on its $150,000 in
  almost nine years, about 2% to 4% a year. Another share that moves about as much, bought
  the same day, did just as well. With luck in it the true figure could be anything from a
  loss of $53,000 to a gain of $133,000.
- **An index fund did better.** The same dollars on the same days in the ASX fund STW and the
  US fund QQQ made $113,000, mostly thanks to QQQ. The bot's figure to hold beside it, before
  broker fees, is $42,000 to $69,000. The funds' worst fall was smaller too (15% against 17% to
  21%).
- **Most of the gain came from six market rebounds** (the biggest: December 2018 and
  March 2020). 141 trades made about $34,500 of the $43,000 left after fees; the other
  2,724 made the rest.
- **By the letter of the test I wrote beforehand, the rules pass, and I am overruling
  that.** The yardstick I had picked, the same shares bought on random days, was too
  easy: half of those days come while the price is still dropping towards the level.
  Against fair opponents nothing is shown. You should know that this is my judgement,
  made after seeing the figures.
- **A small edge could still be hiding,** worth a few thousand dollars a year at most. The
  nearest thing to one is the days the bot buys on: about $2,900 a year, on the trades most
  like the live ones. But most of it came from one half of the names, very little from the last
  three years, and an index fund bought on those days did better.
- **None of the 23 rule changes earned its place,** and none of nine new ideas either.
- **The live losing run looks like a weak market, not a fault in the bot.** The same
  setups on the same days lost as much in the replay (0.09R to 0.13R a trade; live lost
  0.085R over all 302). The -0.281R you see quoted counts closed trades only, and that
  always reads low while the winners are still open.
- **My first two checkpoints were drawn too tight.** Harmless trades would trip them about
  half the time, so the trips in October and November told us very little.
- **So: no real money on these rules.** On paper they cost nothing and will show up
  faults, but not a small edge: that would take about 13 years of waiting.

Number 2, the share-split fix, went live on 23 Dec: a stock that really halves late in the day
stays a loss in your record.
