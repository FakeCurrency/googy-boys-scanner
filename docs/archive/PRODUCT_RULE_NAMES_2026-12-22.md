# Vivek 5.0 - the product rule: names that need your ruling

22 Dec 2026. Nothing below was changed. The bot refuses and takes exactly what it
did this morning; `tests/test_product_rule_universe.py` now pins all of it (145
real names), so any change from here is a decision, not an accident.
"A+ days" are days on the daily A+ list since 20 Aug. Bot floors: US$2M a day on
NASDAQ, A$250k on the ASX.

## 1. Refused, but they are ordinary companies (new rule, "Investments Limited")

- **PMV Premier Investments** - the Peter Alexander / Smiggle retailer. Liquid (about A$4.8M a day when last scanned). In the book once: weekly break 29 Jun, time stop, -0.24R. No A+ day since 20 Aug; last a scan row 19 Oct.
- **NZK NZ King Salmon** - a salmon farmer. Not one scan row since the scan archive began on 17 Aug, so never a candidate; never in the book.

Smallest change: apply the two "investment company" name patterns only when the sector is blank, Financial Services, Not Applic or Class Pend. Measured: that frees PMV and NZK and nothing else; every LIC stays out.

## 2. Refused, your call (asset managers' ordinary shares, same pattern)

- **PAX Patria Investments** - Latin American asset manager. 8 A+ days, none as a long. Never in the book.
- **VINP Vinci Compass** - Brazilian asset manager. HIGH CONVICTION A+ long on 27 Nov, 7 Dec and 8 Dec. Never in the book.
- **NGI Navigator Global** (ASX) - asset-manager holding company; your ruling names it. About A$1.3M a day. In the book once: 3D reclaim 21 Sep, time stop, -0.67R.

Smallest change if asset managers may trade: a short "these are companies" list in config (PAX, VINP, and NGI if you want it back). If not: leave as is.

## 3. Taken, but products or product-like

- **GAIN Gladstone Investment** - a business development company (a listed fund that lends to private firms). **Open in the book now**: 3D reclaim 25 Nov, about -0.4R. US$2.1M a day, just over the floor.
- **WAFDP WaFd preferred** - a preferred line NASDAQ lists only as "Depositary Shares". HIGH CONVICTION A+ long on 3 Dec. US$1.6M a day (20-day average), under the floor, so the liquidity gate should stop it today. Never in the book.
- **CSWC Capital Southwest** (US$10M a day; 7 A+ days, 2 long), **HRZN Horizon Technology Finance** (16 long A+ days, last 12 Oct), **RWAY Runway Growth** (13 long A+ days, last 8 Oct), **NMFC New Mountain Finance** (no A+ day) - business development companies listed as common stock. None was ever HIGH CONVICTION or in the book.
- For scale: 12 sister companies (ARCC, GLAD, PSEC, OCSL ...) are refused only because NASDAQ happens to label them "Closed End Fund".

One question: are business development companies funds? If yes, the smallest change is two listing-class rules, "Business Development Company" (hits GAIN only) and a class that is exactly "Depositary Shares" (hits WAFDP only; Sanofi, JD and Ryanair are "American Depositary Shares" and stay), plus a four-symbol refuse list (CSWC, NMFC, HRZN, RWAY). GAIN's open row stays as taken either way.

## 4. Refused by the older fund rule because a word sits inside a name

- **NFLX Netflix** - "ETF" inside NETFLIX. HIGH CONVICTION A+ long on 21 Sep, refused.
- **WTFC Wintrust** (8 long A+ days, last 9 Dec), **TRMK Trustmark** (4, last 10 Nov), **TRST TrustCo** (1 A+ day, not a long) - banks. Never in the book.
- **ARC ARC Funds**, **ITS Infotrust** (ASX) - no scan row since 17 Aug.
- Not in the review, same fault: **NTRS Northern Trust** (4 long A+ days, last 26 Nov), **CTBI Community Trust Bancorp** (US$6.7M a day; 1 long A+ day), **WASH Washington Trust** (1 A+ day) - banks; **RCT Reef Casino Trust** (ASX, no scan row since 17 Aug); **TWT Trust Wallet** (crypto, never a candidate).

Smallest change: match the fund words as whole words. Measured: frees NFLX, WTFC, TRMK, TRST, ARC and ITS, refuses nothing new. Northern Trust, Community Trust, Washington Trust, Reef Casino Trust and Trust Wallet stay refused ("Trust" is a whole word there) unless you add them to the "these are companies" list from section 2.

## 5. Found while pinning - two more for the same sitting

- **Eight NASDAQ REITs are taken, not refused**: AGNC, EQIX, GLPI, LAMR, LINE, PECO, REG, SBAC. They list as common stock with no REIT or Trust in the name. LINE was in the book in July (3D reclaim, closed by hand, -0.26R). SBAC and PECO are A+ longs today, at a 4H level, so not bot trades today. If REITs are out on NASDAQ too, it needs a symbol list: Yahoo's "Real Estate" sector also holds CoStar, Opendoor and FirstService.
- **18 small ASX names** the exchange files under "Not Applic" read like ordinary companies (Piche Resources, Laishi Liquor, Gladiator Metals ...). None has been a scan row since 17 Aug. No change needed.

## The replay

The decision replay and both backtests now leave out the products the bot refuses, so the next replay is like for like with the live rule. Its header says how many names went: on today's lists, 5 on the ASX, 105 on NASDAQ (20 of the 300 drawn), 1 on crypto. A ruling built into the bot's two name rules carries into the replay by itself; a separate symbol list would need the replay taught the same list.
