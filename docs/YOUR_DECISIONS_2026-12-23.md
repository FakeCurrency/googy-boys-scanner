# Waiting for you (updated Wed 23 Dec 2026, after the full replay)

Answer with numbers: "yes to 4, 8, 18". Nothing here happens until you do.
"My pick" is what I would do. The full reasoning is in
`docs/DECISIONS_2026-10-14.md` and `docs/GAMEPLAN_2026-12-22.md`.

## What the full replay said (numbers 1 and 2 are done)

Every name, ten years of prices, today's rules at the live limits: 2,865 trades.

- **No edge is shown.** The bot made $42,000 to $69,000 on its $150,000 in almost nine
  years, about 2% to 4% a year once broker minimums are paid. Another share that moves
  about as much, bought the same day, did just as well. With luck in it the true figure
  could be anything from a loss of $53,000 to a gain of $133,000.
- **An index fund did better.** The same dollars on the same days in STW and QQQ made
  $113,000, and its worst fall was smaller (15% against 17% to 21%).
- **Most of the gain came from six market rebounds** (the biggest: December 2018 and
  March 2020). 141 trades made about $34,500 of the $43,000 left after fees; the other
  2,724 made the rest.
- **By the letter of the test I wrote beforehand, the rules pass, and I am overruling
  that.** The yardstick I had picked, the same shares bought on random days, was too
  easy: half of those days fall while the price is still dropping towards the level.
  Against fair opponents nothing is shown. You should know that this is my judgement,
  made after seeing the figures.
- **A small edge could still be hiding,** worth a few thousand dollars a year at most.
  The nearest thing to one: on the trades most like the live ones, the days the bot
  bought beat later days by about $2,900 a year; luck alone would do that somewhere between
  2 and 8 times in 100. But one half of the list made four fifths of it, the last three
  years show very little, and an index fund bought on those same days did better.
- **None of the 23 rule changes earned its place,** and none of nine new ideas either.
- **The live losing run looks like a weak market, not a fault in the bot.** The same
  setups on the same days lost as much in the replay (0.09R to 0.13R a trade; live lost
  0.085R over all 302). The -0.281R you see quoted counts closed trades only, and that
  always reads low while the winners are still open.
- **My first two checkpoints were drawn too tight.** Harmless trades would trip them about
  half the time, so the trips in October and November told us very little.
- **So: no real money on these rules.** On paper they cost nothing and will show up
  faults, but not a small edge: that would take about 13 years of waiting.

## If you only do three things

- **Step 1 below: the phone alert.** Ten minutes, and you hear about trouble in
  minutes instead of from an email hours later.
- **Yes to 18 and 19: the checkpoints and the bar for real money.** They are what
  stops a rule that only looks good from ever reaching your account.
- **Nothing to do for 21.** You said yes on 23 Dec ("Test the other screens"). The test is
  built and runs next; the answer comes to this page.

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

## Done

| # | What | |
|---|---|---|
| 1 | The replay over every name, on ten years of prices | Run on your yes, 23 Dec; the answer is above |
| 2 | The share-split fix: a stock that really halves late in the day stays a loss in your record | Merged and live, 23 Dec |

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
| 12 | A trade booked in the 15 minutes after the bell pays a closing price nobody could still get (24 of 182 stock trades). Price those at the next day's open? The same early reading undid 30 of the 119 ASX alerts logged just after 4 pm in December; on a yes they wait for the 4:40 pm scan too | Yes |
| 13 | A buy needs that stock's own price for the day? One ASX trade (LFG, 26 Nov) was booked at the day before's close, about 0.28R kinder than real | Yes |
| 14 | And a sale? Peet (PPC, open) has not traded since 16 Dec, yet the bot will book it as sold at its last price, 1.85, on 11 January. NATH went the same way in October | Wait up to two sessions for a real price, then close at the last one and mark it |
| 15 | Check reward against risk again at the fill for reclaims, as breaks already are? Six open trades sit under the 1.5 minimum (MMSI is at 0.81). The full replay: no harm, and no gain that held in both halves of the list | Yes, as a stricter rule |
| 16 | Wait 7 days before re-buying after a time stop? Live, second tries did worse (-0.19R against +0.12R), but the full replay found no difference over nine years | No: harmless, and it does nothing |
| 17 | Bring the 3D reclaim back? Over every name it failed; off the ASX alone it looked better on the whole list and in neither half of it. The 159 taken live average -0.12R, open ones and all | No, closed |

## How we judge it

| # | Question | My pick |
|---|---|---|
| 18 | Freeze the five drafted checkpoints for hc4-3? A bad result then stops a setup without an argument. The replay showed the go line was drafted too loose: a worthless system would pass about one time in six. It needs 2.5 standard errors, not 1.645 | Yes, with the go line at 2.5 |
| 19 | Set the bar for real money? The evidence half is drafted. You add the account size, the size of a trade, the loss that pauses it, and the date we stop trying. The replay's part should be harder than I drafted it: beat a similar share bought the same day AND an index fund, not random days. No market does that today | Yes: it is what keeps real money out until something earns it |

## Next piece of work

| # | Question | My pick |
|---|---|---|
| 20 | Phase 5: a screen for watching a bot (health, today's trades, slots, loss room, money at risk on one phone screen)? | Yes |
| 21 | Put PhaseMap, Momentum and Ignition through the same test, in one free run with the pass mark written down first? Each must beat a similar share bought the same day AND an index fund held the same days, after fees, in the early years and in the late ones. I would enter one plain rule beside them: hold the past year's strongest shares, swapped once a month. Report only, no trade rule moves | **You said yes, 23 Dec** |
| 22 | PhaseMap's first-target hit rate is not an edge, but the site reads as if it were. Made-up prices with nothing in them reach the first target 42% to 44% of the time; the page shows 41% for NASDAQ and 30% for the ASX. Print the hit rate of random days beside it, and reword the "liquidity is the edge" card? | Yes, small |

What to expect from 21: not much. On their own replays none of the three looks better than
what just failed. If none passes, the honest thing to automate is a regular index-fund
purchase, and that needs no bot.

The figure on the Insights page is put right with it. PhaseMap's gain over the next 20
sessions (+2.0% on NASDAQ) was mostly how it was counted: made-up prices with nothing in
them printed +1.9%. The corrected figure shows after the next weekly replay (Sunday); until
then the page says beside the old one that it reads too high. No signal or grade was wrong.

One thing not to buy now: a month of price history with the dead companies in it (question
7 of the game plan). The kinder list already says no.
