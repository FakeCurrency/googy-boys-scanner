# Waiting for you (written overnight, 22 to 23 Dec 2026)

Answer with numbers: "yes to 1, 2, 4, 8". Nothing here happens until you do.
"My pick" is what I would do. The full reasoning is in
`docs/DECISIONS_2026-10-14.md` and `docs/GAMEPLAN_2026-12-22.md`.

## If you only do three things

- **Step 1 below: the phone alert.** Ten minutes, and you hear about trouble in
  minutes instead of from an email hours later.
- **Number 1: the full replay.** It answers the profit questions the small one cannot.
- **Number 2: yes or no** on the finished share-split fix.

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

## Answers that need no new building

| # | Question | My pick |
|---|---|---|
| 1 | **Run the replay over every name** (about 3,150, not a draw of 300), on ten years of prices? The two small runs shared 33 names and disagreed: the weekly reclaim changed sign. And their prices start in Dec 2021, so 244 of the 305 weekly trades were judged on an average shorter than 200 weeks, which the live scan rarely does. Free, about an hour on GitHub; the button is built (Actions, Full replay). It would settle the 3D reclaim, the exits and how long to hold | Yes, ten years |
| 2 | **Merge the split fix?** A stock that really halves late in the day is booked as a share split, and the loss vanishes from your record and the loss guards. Never happened yet; at most about once in two years | Yes |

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

Nothing changes while hc4-3 runs. These are for hc4-4, decided together after number 1.

| # | Question | My pick |
|---|---|---|
| 12 | A trade booked in the 15 minutes after the bell pays a closing price nobody could still get (24 of 182 stock trades). Price those at the next day's open? The same early reading undid 30 of the 119 ASX alerts logged just after 4 pm in December; on a yes they wait for the 4:40 pm scan too | Yes |
| 13 | A buy needs that stock's own price for the day? One ASX trade (LFG, 26 Nov) was booked at the day before's close, about 0.28R kinder than real | Yes |
| 14 | And a sale? Peet (PPC, open) has not traded since 16 Dec, yet the bot will book it as sold at its last price, 1.85, on 11 January. NATH went the same way in October | Wait up to two sessions for a real price, then close at the last one and mark it |
| 15 | Check reward against risk again at the fill for reclaims, as breaks already are? Six open trades sit under the 1.5 minimum (MMSI is at 0.81) | Yes |
| 16 | Wait 7 days before re-buying after a time stop? Live, second tries did worse (-0.19R against +0.12R), but in the replay the wait changed nothing | Not yet |
| 17 | Bring the 3D reclaim back? The replay liked it (+0.24R over 95 trades off the ASX); live it lost (-0.26R over 42) | Wait for number 1 |

## How we judge it

| # | Question | My pick |
|---|---|---|
| 18 | Freeze the five drafted checkpoints for hc4-3? A bad result then stops a setup without an argument | Yes |
| 19 | Set the bar for real money? The evidence half is drafted. You add the account size, the size of a trade, the loss that pauses it, and the date we stop trying. No market passes today | Yes |

## Next piece of work

| # | Question | My pick |
|---|---|---|
| 20 | Phase 5: a screen for watching a bot (health, today's trades, slots, loss room, money at risk on one phone screen)? | Yes |
