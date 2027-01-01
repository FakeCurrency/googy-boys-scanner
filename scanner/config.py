"""Central configuration for the scanner.

Every threshold and constant the engines, the bot, the lenses and the
workflows read lives here (project rule: config first, never a magic number
twice), along with the per-market settings (MARKETS). PhaseMap keeps its own
in phasemap/config.py.

NOT "tune freely": many values here are OWNER-RULED (the bot's grades, cells,
sizing, slots, sector cap and loss guards; the $3M crypto liquidity floor),
and changing one changes which trades the paper bot takes. Change those only
on the owner's say-so.
"""

from dataclasses import dataclass


# ---------------------------------------------------------------------------
# Helpers — the one function in this module; it has no dependencies, so it
# lives above every constant. Callers import it as `config.clean_secret`.
# ---------------------------------------------------------------------------

def clean_secret(value) -> str:
    """Strip the invisible baggage a hand-pasted secret can carry.

    Found live 2026-08-01: the stored DISCORD_WEBHOOK_URL began with U+FEFF —
    a byte-order mark, invisible in the GitHub secrets box — which urllib
    rejects as `unknown url type: \\ufeffhttps`. Every sender wraps its post
    in try/log-warning, so the entire Discord channel (stale probes, trade
    reviews, sector alarms, kill-switch notices) failed SILENTLY for as long
    as that paste was in place; the evidence brief's first delivery was
    simply the first caller that let the exception fail a run out loud.

    Every consumer of a pasted credential routes through here, so the next
    stray BOM, zero-width character or trailing newline dies at the boundary
    instead of inside a swallowed exception. Interior characters are never
    touched — this trims ends only.
    """
    return str(value or "").strip(
        " \t\r\n\ufeff\u200b\u200c\u200d\u200e\u200f")


# ---------------------------------------------------------------------------
# Grades
# ---------------------------------------------------------------------------

# Grades considered "tradeable" vs "watch only" (drives counters / tabs)
TRADEABLE_GRADES = {"A+", "A"}


# Reward-to-risk below this is flagged with a red "LOW R:R" chip.
LOW_RR_THRESHOLD = 1.5

# Tuning toward R:R: when True, a tradeable grade (A+/A) must also offer at least
# MIN_TRADEABLE_RR reward-to-risk; weaker setups are demoted to the watch list (B).
# Backtesting showed this materially improves the strategy (fewer, better trades).
# Set DEMOTE_LOW_RR = False to revert to signal-only grading (flag, don't demote).
DEMOTE_LOW_RR = True
MIN_TRADEABLE_RR = 1.5

# ---------------------------------------------------------------------------
# Signal thresholds
# ---------------------------------------------------------------------------
LIQUIDITY_LOOKBACK = 20        # bars used for the average-turnover liquidity test


# ---------------------------------------------------------------------------
# Entry / stop / target levels (Specs' compute_levels). ATR_PERIOD and
# SUPERTREND_MULT serve only the legacy swing journal's trailing stop.
# ---------------------------------------------------------------------------
STOP_BUFFER = 0.01            # place stop 1% below the swing low
RESIST_LOOKBACK = 120         # bars to search for the nearest resistance above
PIVOT_WINDOW = 3              # bars each side that define a pivot high
ATR_PERIOD = 14
SUPERTREND_MULT = 3.0         # ATR multiplier for the Phase-2 trailing stop


# Per-row sparkline: how many recent daily closes to send to the UI
SPARK_BARS = 30
# Significant figures each sparkline close is published at (REFINE200 #66).
# Yahoo serves float32-derived closes (23.55999947); 5 figures is far finer
# than a 30-point thumbnail can draw and keeps a sub-cent coin's shape.
SPARK_SIG_FIGS = 5
# Most market caps scanner/marketcaps.py refreshes per run (REFINE200 #157):
# every published ASX/NASDAQ row whose cached cap is missing or older than
# marketcaps.MAX_AGE_DAYS, best grades first. 300 = three 100-symbol bulk
# quote requests in one batched fetch -- the deck's ~600 rows refresh within
# a day of scans without widening Yahoo's per-run call budget much.
MARKETCAP_REFRESH_MAX = 300

# ---------------------------------------------------------------------------
# Position sizing
# ---------------------------------------------------------------------------
POSITION_SIZE_USD = 1_000    # target dollar amount invested per trade (AUD for ASX, USD for NASDAQ/Crypto)
BROKERAGE_EACH_WAY = 5       # brokerage cost per leg (buy + sell = 2x this)
MAX_POSITIONS_LONG = 10      # maximum concurrent open long positions across all markets
MAX_POSITIONS_SHORT = 10     # maximum concurrent open short positions across all markets

# PULSE constant removed 2026-07-20 — the module was deleted (feature retired
# 2026-07-03/09).

# The REVERSALS and Fib-pullback scanners were retired long ago; their engine
# code and the constants only it read (GRADE_CUTOFFS, REV_POINTS,
# REV_GRADE_CUTOFFS, 11 more REV_* thresholds, VOLUME_MULT, SWING_LOOKBACK) were
# deleted 2026-10-14 (REFINE200 #119). The five REV_* values Specs still read
# moved into the SPECS block below, unchanged: REV_RSI_PERIOD, REV_RSI_MA,
# REV_BREAKOUT_TOL, REV_STOP_LOOKBACK and REV_STOP_FALLBACK_PCT are now
# SPEC_RSI_PERIOD, SPEC_RSI_MA, SPEC_BREAKOUT_TOL, SPEC_STOP_LOOKBACK and
# SPEC_STOP_FALLBACK_PCT.

# ---------------------------------------------------------------------------
# SPECS scanner — speculative volume-spike breakouts from a base (ASX-style).
# The setup Vivek circled: a beaten-down/basing small-cap that suddenly trades
# on a big VOLUME SPIKE and breaks out of its base while the short SMAs turn up.
# Volume spike + base + breakout are MANDATORY gates; the grade then reflects
# how strong the spike and breakout are. Reuses the SMA 9/26/43/200 + RSI 14.
# ---------------------------------------------------------------------------
SPEC_VOL_LOOKBACK = 20         # Vol-20 average baseline
SPEC_VOL_RECENT = 5           # the spike must have happened within this many bars
SPEC_VOL_SPIKE = 3.0          # mandatory: a recent day >= 3x the 20-day avg volume
SPEC_OFF_HIGH = 0.40          # mandatory base: >=40% below the 1-year high (room to run)
SPEC_BASE_HIGH_LOOKBACK = 252 # window for the "1-year high"
SPEC_BELOW200_LOOKBACK = 60   # recently traded below the 200 SMA => beaten down
SPEC_BREAKOUT_BASE = (40, 3)  # base = highs from bar -40 to -3; breakout = close above it
SPEC_NEWHIGH_LONG = 63        # bonus if it's also at or above its previous ~3-month high
SPEC_CROSS_LOOKBACK = 12      # the 9-over-26 bonus needs the cross inside this many bars (owner, 2026-12-22)
SPEC_SLOPE_BARS = 5           # bars used to judge the 9-SMA is curling up
SPEC_RSI_PERIOD = 14
SPEC_RSI_MA = 14              # SMA of RSI (the yellow RSI line on the charts)
SPEC_RSI_BAND = (45, 85)      # specs can run hot — a wide band
SPEC_BREAKOUT_TOL = 0.999     # price >= base_high * this => breakout (0.1% tolerance)
SPEC_MAX_EXT = 0.60           # skip if already >60% above the 9-SMA (too late / chased)
SPEC_MIN_HISTORY = 230        # warm-up for SMA200 + base lookbacks
SPEC_STOP_LOOKBACK = 12       # recent swing low for the stop
SPEC_STOP_FALLBACK_PCT = 0.95 # fallback stop = entry * this when swing low is above entry

SPEC_GRADE_CUTOFFS = [("A+", 8), ("A", 6), ("B", 4), ("C", 2)]
SPEC_SCORE_MAX = 11           # see spec.score_and_grade for the breakdown

SPEC_MAX_PRICE = 0.50         # specs only: skip anything pricier than this (market currency;
                              # disabled for crypto, where per-coin price is meaningless)
# The Specs nightly's data floors (scanner/spec_run.py, REFINE200 #179/#180).
# A frame whose last bar is older than this many calendar days (market
# calendar) is skipped, not screened: a suspended name whose last five bars
# hold the spike stayed a "fresh" setup every night. 5 = Ignition's stock
# ceiling (a long weekend; Easter's Thu -> Tue).
SPEC_MAX_DATA_AGE_DAYS = 5
# A market whose download covers less than this share of its universe keeps
# its LAST GOOD file (exit 3) instead of publishing a partial list over it:
# on a Yahoo blackout the nightly wrote `"results": []` and deleted every spec
# chart, so the page said "the gates are strict" when the truth was "we could
# not look". The ASX download ran from 10% to 90% over 66 nights to 22 Dec 2026
# and was under this floor on 31 of them. Over it, the names a night lacks are
# filled from the last-good frame cache, which does not count toward the floor.
SPEC_MIN_COVERAGE = 0.5
# PhaseMap's nightly and weekly jobs download the stock lists once and leave the
# bars for Specs in the job's temp folder. Bars older than this many hours are
# not used, and Specs downloads its own, as when PhaseMap left none.
SPEC_FRAMES_MAX_AGE_H = 2.0

# ---------------------------------------------------------------------------
# EXCHANGE KLINES -- scanner/exchange_data.py (2026-09-28)
# ---------------------------------------------------------------------------
# Public, KEYLESS daily candles, tried in this order per coin. Binance and
# Bybit geo-block US IPs and GitHub's runners are US-based, so Binance's
# market-data mirror leads and US-hosted Coinbase closes. Which answer from a
# runner is measured and published every run, never assumed. Only the
# order is Binance first because it is what the owner charts on.
# THE SWITCH (owner, 2026-09-28: "make the VIVEK crypto scan and paper bot go
# to the binance or bybit ... so it's all in SYNC"). "exchange" = every crypto
# price the scan, the paper bot, the kill switch and the IGNITION lens use
# comes from these klines via data.fetch(); "yahoo" = the old path, restored
# in one line. Stocks are untouched either way.
CRYPTO_DATA_SOURCE = "exchange"
CRYPTO_YAHOO_FALLBACK = True     # a coin no exchange lists still gets priced
EXCHANGE_KLINE_SOURCES = ("binance_vision", "binance", "bybit", "coinbase")
# IDENTITY CHECK. The first side-by-side run (2026-09-28) found Yahoo pricing
# a DIFFERENT token under the same ticker for AERO (+2,623,839% vs Binance),
# JUP (+96,729%), ARB (+35,210%), PRL, SKY, XCN... -- so a ticker is not an
# identity. Every source's latest close must sit within this band of
# CoinGecko's current price for the coin (universe `cg_price`), or that source
# is rejected for that coin and the next is tried; a coin no source confirms is
# dropped for the run rather than scanned as the wrong instrument. 0.40 =
# [0.71x, 1.40x]: wide enough for minutes of drift in a squeeze, far inside
# every collision measured (the smallest, MET, was -43%).
CRYPTO_IDENTITY_TOL = 0.40
# There is deliberately NO wider "stale" band. One shipped for a few hours on
# 2026-09-28 ([0.2x, 5x] when CoinGecko was down) and the pre-merge review
# proved it let MET-class strangers (-43%, measured above) price a HELD coin and
# fire its stop on a coin that never moved. Venue PINS replaced it and a second
# review broke those too (an unchecked frame became a pin; a pinned venue had
# no check at all; a pinned venue's outage froze the mark). What stands:
# HISTORY ANCHORS. When no fresh CoinGecko price exists -- the universe is the
# snapshot, or the caller prices HELD positions (kill switch, off-universe
# fetch) -- a venue's frame must reproduce a price the system already RECORDED
# for this coin on a past date: its close on that date within this band. The
# recorded price is a real COMPLETED close -- for the universe, the last
# identity-checked cached frame's (data.identity_kwargs); for a held position,
# its stored `anchor` [date, close] (data.held_price_kwargs, stamped by
# vivek_run._stamp_identity). A real move since cannot fail it; a same-ticker
# stranger does; a venue outage falls through to the next venue. 0.15 covers
# two venues disagreeing on one completed close (the measured median gap is
# 0.07%, 90th pct 1.27%) with wide headroom while staying far inside every
# collision (MET, -43%). It was first sized for the LEGACY fallback still used
# by rows stamped before `anchor` existed: day_marks[D], the last mark taken
# before day D's first run, which can sit a few hours before the D-1 close.
CRYPTO_ANCHOR_TOL = 0.15
# A venue whose newest daily bar is older than this does NOT list the coin any
# more (Binance's market-data mirror keeps serving a delisted pair's frozen
# klines -- XMR/BTT/LIT on 2026-09-28): the next venue is asked instead, and the
# report names it under `stale_rejected`. 0 = off. ONE day, not three: crypto
# trades 24/7 and every venue opens today's candle at 00:00 UTC, so a live
# pair's newest bar is today; at 3 a pair frozen two days ago still beat a live
# venue and froze a held coin's mark (fourth pre-merge review). A thin coin with
# no trade today or yesterday falls through to the next venue / Yahoo.
EXCHANGE_MAX_BAR_AGE_DAYS = 1
EXCHANGE_HTTP_TIMEOUT = 20       # seconds per request
EXCHANGE_MAX_PAGES = 6           # 6 x 1000 daily bars (Coinbase: x4 of 300) -- a hard stop
EXCHANGE_THREADS = 4             # polite: well under every venue's public rate limit
EXCHANGE_DEAD_AFTER_ERRORS = 8   # a venue erroring this often is dropped for the run
# PRECISION CHECK (REFINE200 #135). Yahoo stores crypto at 6 decimals, so a
# coin under a millionth of a dollar (BTT, HTX) arrives as one or two repeated
# ticks with a full-precision newest close that passes the identity check, and
# every plan built on it is nonsense (zero risk, negative stop). data.fetch
# refuses a crypto Yahoo frame whose last CRYPTO_QUANTISED_BARS closes before
# the newest take CRYPTO_QUANTISED_MAX_DISTINCT or fewer values -- like a
# stranger: not scanned, not refilled from the cache. Only removes coins.
CRYPTO_QUANTISED_BARS = 30
CRYPTO_QUANTISED_MAX_DISTINCT = 2
# The pair every fetch probes first, serially, to learn which venues are dead
# before fanning out: listed on every venue, so an error on it is the venue,
# never the coin (REFINE200 #21 -- the probe used to be whichever coin was
# asked for first, i.e. the first HELD coin in the kill switch).
EXCHANGE_PROBE_SYMBOL = "BTC"
EXCHANGE_COINBASE_PAUSE_S = 0.15 # Coinbase public limit is ~10 req/s

# ---------------------------------------------------------------------------
# IGNITION -- the coil -> ignition lens (2026-09-28, owner: "build it"). REPORT-ONLY.
# ---------------------------------------------------------------------------
# Thesis (the QNT move of 24-27 Sep 2026, 71 -> 373 intraday): a coin that
# has gone QUIET for months -- every moving average stacked on top of each
# other, volatility and volume at a 1-year low, far below its old highs --
# then closes out of its base on a multiple of normal volume. The edge, if
# there is one, lives in the few that run 10R+, so the lens is judged on a
# TRAILING exit, never a fixed TP ladder (the Specs replay's ladder averaged
# a 1.03R win: it cut every runner). The engine is scanner/ignition/; it
# publishes public/data/ignition/<market>.json and writes nothing else.
#
# PRE-REGISTERED 2026-09-28, BEFORE the first backtest ran. These values are
# the hypothesis, not a fit. The backtest publishes a sensitivity grid around
# them as a ROBUSTNESS read -- picking the best cell off that grid and calling
# it the rule is exactly the overfit this block exists to prevent. Any change
# bumps IGNITION_RULESET_VERSION and says why.
#
# NOT TRADED, NOT CONFLUENCE: nothing under scanner/broker/ can import the
# lens and the lens cannot import the bot (tests/test_ignition_fences.py).
IGNITION_RULESET_VERSION = "1.0.0"
IGNITION_MARKETS = ("crypto", "asx", "nasdaq")   # ASX 2026-09-29, NASDAQ 2026-10-08; see below.
IGNITION_DATA_PERIOD = "5y"      # live screen: enough for a 3y drawdown window + warm-up
IGNITION_MIN_BARS = 400          # 200-SMA + a year of percentile warm-up (+ margin)
IGNITION_MAX_DATA_AGE_DAYS = 3   # a frame whose last bar is older is SKIPPED, not screened:
                                 # a fresh-looking signal off a stale bar is the worst output

# ASX (2026-09-29, owner ruling after the DTR miss: "Yes and factor in the
# converting windows from calendar days to trading days"). PRE-REGISTERED
# BEFORE THE FIRST ASX REPLAY RAN -- the same rule, re-expressed for a market
# that trades ~252 days a year instead of 365:
#   * Windows that stand for CALENDAR TIME ("2 years", "3 years", "a year of
#     warm-up", "half a year" of holding) are written below in CRYPTO bars and
#     rescaled per market by scanner/ignition/engine.py bars():
#     round(n x IGNITION_BARS_PER_YEAR[market] / 365). Crypto is x1 exactly,
#     so ruleset 1.0.0 is byte-unchanged there. ASX: rank window 730 -> 504,
#     rank / drawdown warm-up 365 -> 252, drawdown lookback 1095 -> 756,
#     minimum history 400 -> 276, replay max hold 180 -> 124, random-timing
#     window 182 -> 126.
#   * Windows that are CHART CONVENTIONS stay in bars on every market: the
#     9/26/43/200 SMAs (the owner reads a 200-SMA as 200 trading days on an
#     ASX chart, like VIVEK does), ATR 14, the 20-bar volume average and
#     RVOL, the 60-bar base, the 10-bar coil lookback, the 20-bar rearm /
#     keep, the 9-SMA trail. A "60-bar base" is ~3 months on the ASX vs ~2 on
#     crypto -- a LONGER base to clear, i.e. stricter, never looser.
#   * Floors, costs, staleness, the regime index and the forward date are per
#     market (the *_BY_MARKET dicts; engine.mkt() reads them, crypto falls
#     through to the scalar).
# DTR (Dateline Resources, +100% 28-29 Sep 2026) prompted the port and is a
# DESIGN CASE: never scored, reported as a case study (see below).
#
# NASDAQ (2026-10-08, owner: "build both"). PRE-REGISTERED BEFORE THE FIRST
# NASDAQ REPLAY RAN, by the ASX port's recipe: the same rule, ~252 trading
# days a year, so every calendar window is the ASX's exactly (504/252/756/
# 252/276/124/126). Universe = NASDAQ Global Select (~1,430 names, the VIVEK
# scan's own list); widening to the smaller tiers is the owner's call. No
# chart informed this port, so it has NO design case. EVERY non-crypto market
# has an explicit key in every per-market dict below: a missing key would
# silently fall through to crypto's values (QNT as a design case, 0.30 cost,
# a 3-day age, a BTC regime), so tests/test_ignition_fences.py fails on one.
IGNITION_BARS_PER_YEAR = {"crypto": 365, "asx": 252, "nasdaq": 252}
IGNITION_MAX_DATA_AGE_DAYS_BY_MARKET = {"asx": 5,    # Easter: Thu bar read on Tue
                                        "nasdaq": 5}  # Good Friday / a Monday holiday peak
                                        # at 4; 5 also clears a 2-day closure (Sandy, 2012)

# THE COIL -- all four at once, on one bar. Measured on the bar, causally.
IGNITION_RIBBON_SMAS = (9, 26, 43, 200)   # the owner's own chart set
IGNITION_RIBBON_MAX = 0.12       # highest/lowest of those SMAs - 1. QNT on 23 Sep:
                                 # 9/26/43 ~64-66 vs 200 ~70 => ~9%.
IGNITION_ATR_LEN = 14
IGNITION_RANK_WINDOW = 730       # "quiet" = percentile rank inside the last TWO years.
                                 # 365 was drafted first and failed on a synthetic flat
                                 # base before any real data was seen: a base that lasts
                                 # ~a year becomes its OWN reference, so its volatility
                                 # stops ranking low exactly when the base is longest.
                                 # QNT's base ran for years; 2y keeps the pre-base
                                 # history in the comparison.
IGNITION_RANK_MIN_PERIODS = 365  # a rank over less than a year is not context
IGNITION_ATR_PCTL_MAX = 0.25     # ATR%-of-price in the quietest quarter of 2 years
IGNITION_VOL_AVG_LEN = 20
IGNITION_VOL_PCTL_MAX = 0.35     # 20d avg volume in the quietest ~third of 2 years
IGNITION_DD_LOOKBACK = 1095      # "far below its old highs": max High over 3y...
IGNITION_DD_MIN_PERIODS = 365
IGNITION_MIN_DRAWDOWN = 0.50     # ...and price at least 50% under it. QNT ~-60% vs
                                 # its Dec-2024 high; 60% would have been a near-miss.

# THE TRIGGER -- on a completed daily bar.
IGNITION_COIL_LOOKBACK = 10      # coiled on ANY of the 10 bars before the trigger:
                                 # the pre-break poke (QNT 23 Sep) can un-coil a bar
IGNITION_BASE_BARS = 60          # the base = the 60 bars before the trigger bar
IGNITION_BREAKOUT_TOL = 0.0      # close strictly above the base's highest high
IGNITION_RVOL_LEN = 20
IGNITION_RVOL_MIN = 3.0          # trigger-day volume >= 3x its prior 20-day average
IGNITION_EXT_SMA = 9
IGNITION_MAX_EXT = 0.60          # not already >60% over the 9-SMA (Specs' latecomer cap)
IGNITION_MIN_BASE_TURNOVER = {"crypto": 1_000_000, "asx": 100_000,      # 20d avg $ before the trigger
                              "nasdaq": 1_000_000}
IGNITION_MIN_TRIGGER_TURNOVER = {"crypto": 3_000_000, "asx": 300_000,   # trigger-day $ (= crypto floor)
                                 "nasdaq": 3_000_000}
# ASX (A$, Close x Volume): a crypto-sized $1M/$3M would drop nearly every
# small cap, which is where these bases live. A$100k is config.MARKETS["asx"]
# .liquidity_min (the VIVEK scan's own floor); the trigger day asks 3x that.
# NASDAQ (US$, Close x Volume): the same recipe -- US$1M is MARKETS["nasdaq"]
# .liquidity_min, the trigger day 3x it. Equal to crypto's numbers by
# coincidence; explicit because the fallback would make the trigger $1M.
IGNITION_REARM_BARS = 20         # one trigger per move, not one per day of it

# THE PLAN -- what the page shows and the backtest trades.
IGNITION_STOP_ATR_MULT = 1.0     # stop = max(base low, base high - 1 x pre-trigger ATR):
                                 # a close back inside the base is a failed breakout
IGNITION_TRAIL_SMA = 9           # exit at the next open after a daily close < 9-SMA
IGNITION_WIDE_STOP_PCT = 35.0    # flag (never skip) a plan risking more than this %

# THE PAGE
IGNITION_FRESH_BARS = 2          # IGNITING = fired on one of the last 2 completed bars
IGNITION_KEEP_BARS = 20          # then RUNNING / CLOSED stays visible for 20 bars --
                                 # a setup that works must not vanish (QNT's A row
                                 # left the deck the day it started to run)
# THE PAGE'S MINI CHARTS -- display only; nothing the rule or the replay reads.
IGNITION_CHART_BARS = 120        # completed bars per row (+ the forming bar): a CLOSED trigger up
                                 # to KEEP_BARS-1 back + its 60-bar base + ~40 bars before it. A
                                 # chart convention in BARS like the base, never rescaled by
                                 # engine.bars(): ~6 months on the ASX, ~4 on crypto
IGNITION_CHART_SMAS = IGNITION_RIBBON_SMAS   # the lines drawn (the coil reads RIBBON_SMAS);
                                 # chart.html draws 10/20/43/200 -- one line to match it
IGNITION_CHART_SIG_FIGS = 5      # significant figures on chart prices, never fixed decimals
                                 # (round(4.08e-06, 4) == 0.0); lossless for ASX ticks under $1,000
IGNITION_CHART_VOL_SCALE = 100   # volume as 0..100 of the window's loudest bar. 100, not 99/999:
                                 # the engine's retyped-number fence exempts exactly 100, and
                                 # engine.py already uses a bare 99

# THE BACKTEST (scanner/ignition/backtest.py, dispatched via ignition.yml)
IGNITION_BT_PERIOD = "max"       # every bar Yahoo has; the regimes are the point
IGNITION_BT_COST_PCT = 0.30      # round trip: 2 x 0.10% taker + slippage on thin alts
IGNITION_BT_COST_PCT_BY_MARKET = {"asx": 1.0,   # ASX small caps: retail brokerage
                                 # both ways + the spread -- under 10c a tick is 0.1c,
                                 # ~1% of a 9c price (DTR), so 0.30 would flatter it
                                  "nasdaq": 0.5}  # a flat fee each way (~0.05-0.2% of a
                                 # ~US$2,500 ticket) + the spread: a 1c tick is 0.1-0.5%
                                 # of the $2-10 prices beaten-down names trade at
IGNITION_BT_MAX_HOLD = 180       # bars; open trades past it exit at the close
IGNITION_BT_SPLIT_DATE = "2024-01-01"   # in-sample before, out-of-sample from
IGNITION_BT_RANDOM_DRAWS = 5     # random-timing baseline: draws per real trade
IGNITION_BT_SEED = 20260928      # every random choice is seeded -> reproducible
IGNITION_BT_BOOTSTRAP = 2000     # resamples for the expectancy confidence band
IGNITION_BT_CASES = ("QNT",)     # named case studies, reported trade by trade
IGNITION_BT_CASES_BY_MARKET = {"asx": ("DTR",), "nasdaq": ()}
# THE DESIGN CASES ARE NEVER SCORED. QNT's Sep-2026 chart is the one piece of
# market data that informed the thresholds above (the ribbon, drawdown and
# coil-lookback comments quote it), so its triggers from this date on are
# excluded from EVERY scored number -- primary, splits, baselines, grid -- and
# reported only under `cases`. Scoring the example a rule was drawn from as
# evidence for the rule is look-ahead at the research-design level (audit,
# 2026-09-28). Symbol -> first excluded trigger date.
IGNITION_BT_DESIGN_CASES = {"QNT": "2026-09-01"}
# DTR's Sep-2026 move is why the ASX port exists (no threshold was drawn from
# it, but "the lens would have caught the stock that prompted it" is exactly
# the claim that must not score itself), so it is excluded the same way.
# NASDAQ has none: no chart informed its port, so every trigger is scored.
IGNITION_BT_DESIGN_CASES_BY_MARKET = {"asx": {"DTR": "2026-09-01"}, "nasdaq": {}}
IGNITION_BT_REGISTERED_DATE = "2026-09-28"   # triggers from here are the FORWARD bucket
IGNITION_BT_REGISTERED_DATE_BY_MARKET = {"asx": "2026-09-29", "nasdaq": "2026-10-08"}
# THE FORWARD EXIT COMPARISON, pre-registered 2026-10-14 (REFINE200 #49).
# The replay's exit table had the 26-SMA trail ahead of the primary 9-SMA
# trail on the ASX (+0.37R vs +0.24R) and NASDAQ (+0.15R vs -0.02R), and
# behind on crypto (+1.12R vs +1.19R) -- an in-sample read, which is exactly
# why it is NOT adopted. Registered instead: the backtest reports this exit
# beside the primary over the FORWARD bucket only (entries from the later of
# the market's registration date and IGNITION_FORWARD_COMPARE_FROM), on the
# primary's own entries, as `forward_compare`. The primary exit does not move;
# a switch, if the forward data ever supports one, is the owner's call. A
# backtest.EXIT_SPECS name (pinned).
IGNITION_FORWARD_COMPARE_EXIT = "trail26"
IGNITION_FORWARD_COMPARE_FROM = "2026-10-14"
# The regime line (CONTEXT, never a filter): the market's own benchmark vs its
# 200-SMA. Crypto's is BTC (in the universe); the ASX's is the S&P/ASX 200 and
# NASDAQ's the NASDAQ Composite (every NASDAQ-listed common stock, history to
# 1971 -- ^NDX is 100 mega-caps, where coils do not live), each fetched beside
# the universe and never screened.
IGNITION_REGIME_INDEX = {"crypto": ("BTC-USD", "BTC"), "asx": ("^AXJO", "ASX 200"),
                         "nasdaq": ("^IXIC", "NASDAQ Composite")}
# The time a session market's daily bar is FINAL for the backstop gate
# (scripts/ignition_due.py) is IGNITION_BAR_FINAL (= BAR_FINAL), defined
# beside MORNING_PLAYS_SLOT_GATE.
IGNITION_BT_RANDOM_WINDOW = 182  # random-timing draws: within +/- this many bars of the
                                 # real trigger -- same coin, same SEASON, random day.
                                 # Crypto regime is the biggest driver of a long's R;
                                 # an unmatched draw would test the regime, not the signal.
IGNITION_BT_GRID_MIN_N = 10      # a grid cell with fewer trades is reported, not counted

# ---------------------------------------------------------------------------
# VIVEK — 5.0Trading.Bull style: reactions at the 200 SMA on higher timeframes
# ---------------------------------------------------------------------------
# Core idea: price reacting (bounce / reject / break+retest) at the 200 SMA on
# the Weekly (and a higher-TF daily proxy for H4). Low leverage, tiny risk,
# pre-defined TP1/TP2/TP3 with structured scale-outs and SL that only ever moves
# in the trade's favour.
# Schema version stamped into every *_vivek.json. Bump when the row/payload
# shape the frontend depends on changes (e.g. a new per-row field). The UI reads
# this to tell "old data, missing fields" apart from "no setups", instead of
# silently hiding features. v2 = adds entry_types + freshness/version stamping.
# v4 (2026-07-20, reviews H1+H2) = adds grade_raw (unsmoothed grade the bot
# buys off) + headline_tf, and the row's headline entry/stop/TP/R:R now come
# from the TRADED plan (gated TF when armed, 1D fallback) instead of always 1D.
# v5 (2026-07-31, owner-ruled payload diet) = the PAYLOAD SPLIT: the summary
# file keeps every first-paint field with rows' `plans` pruned to
# VIVEK_SUMMARY_PLAN_FIELDS, and the four heavy row groups
# (VIVEK_DETAIL_ROW_FIELDS) move to `<market>_vivek_detail.json`, keyed by
# symbol, fetched by the deck on first row-expand. The scheduled bot path is
# untouched by construction (run_market receives the in-memory FULL rows,
# which the split never touches); the standalone vivek_run CLI re-joins the
# sidecar.
VIVEK_SCHEMA_VERSION   = 5

# THE LITE-PLAN DRIFT-PIN (owner clarification, 2026-07-31 ruling): the exact
# per-timeframe plan fields the SUMMARY keeps, named so they cannot drift.
# Every list-path consumer reads ONLY these:
#   app.js  convictionCells()   -> armed, entry_trigger (every TF the rule reads)
#   app.js  tfDots()            -> plan presence per TF + armed
#   app.js  star-watch alerts   -> armed, entry_trigger (via headline_tf)
#   (level_tf + direction ride along: cheap, and chart/hero fall back to them)
# journal.js, phasemap-shared.js, confluence_alert.py,
# marketcaps/sectorcache read ROW-level fields only — no plans.
# chart.js, the expanded row and the CSV/copy paths read FULL plans from the
# detail sidecar. tests/test_payload_split.py pins this tuple's contents and
# test/staleview.test.js proves isHighConviction passes on a lite-only plan.
# (structural_tps stays in the tuple for the row chips; the conviction rule
# stopped reading it on 2026-09-20 — see scanner/conviction.py.)
VIVEK_SUMMARY_PLAN_FIELDS = ("armed", "entry_trigger", "structural_tps",
                             "level_tf", "direction")
VIVEK_DETAIL_ROW_FIELDS   = ("plans", "detail", "analysis", "markers")
VIVEK_SMA              = 200       # the moving average everything keys off
VIVEK_AT_LEVEL_TOL     = 0.02      # within 2% of the 200 SMA = "at the level"
VIVEK_NEAR_TOL         = 0.04      # within 4% = "in play" (tightened from 6% for selectivity)
# How many tradeable coins the crypto universe holds, by market-cap rank
# (owner, 2026-09-21: "see if you can branch into the top 200 coins rather
# than the current selection"). Expect far fewer than 200 scanned rows: the
# real floor is MARKETS["crypto"].liquidity_min ($3,000,000 of 20-day dollar
# volume, owner-ruled "Keep"), read on single-venue exchange volume since
# 2026-09-28 (63 of the top 100 cleared it at the switch), and the identity
# check drops a coin no venue can confirm. The bottom of the top 200 is thin
# alt territory where a paper fill is the most fictional, and the liquidity
# gate is what keeps it honest. (The old "$100M floor" named here was
# LIQUID_TIER, a display tag no reader used, removed 2026-10-14, REFINE200 #123.)
# NOT DELIVERED UNTIL 2026-09-28: the one-page CoinGecko request asked for
# per_page=260, above CoinGecko's 250 cap, which silently serves its default
# 100 -- the universe SHRANK 101 -> 86. universe._fetch_crypto now pages at
# the cap (tests/test_crypto_universe.py).
CRYPTO_UNIVERSE_SIZE   = 200
# Coins pinned into the crypto universe regardless of market-cap rank
# (2026-07-02, the FLASH gap: not in CoinGecko's top-100 -> invisible to
# every scanner). Add symbols here to guarantee coverage; Yahoo-less coins
# drop out at scan time harmlessly.
CRYPTO_EXTRA_SYMBOLS   = ["XMR", "FLASH"]
# BEHAVIOURAL peg check (REFINE200 #136), the net under universe._is_stable's
# ticker/name rules: a coin whose last CRYPTO_PEG_BARS completed daily closes
# all sat within CRYPTO_PEG_BAND of $1.00 is a dollar peg whatever it is
# called, and the VIVEK scan skips it (counted as no_setup). Only ever
# REMOVES a name -- the owner's peg rule; no free-floating coin holds +-2% of
# a dollar for 90 days.
CRYPTO_PEG_BARS        = 90
CRYPTO_PEG_BAND        = 0.02

VIVEK_INCLUDE_3D_LEVEL = True      # 2026-07-02: also treat the 3-Day 200 SMA as an in-play
                                   # level (W > 3D > D). Found via XMR: price sat AT the 3D-200
                                   # (the level the community was watching) but was -23% from
                                   # the Daily and +10% from the Weekly -> invisible to the scan
VIVEK_DATA_PERIOD      = "5y"      # long history so a Weekly SMA200 is meaningful

# $0 forward-only adjusted daily archive (owner order 2026-08-15) — STORAGE
# ONLY; nothing in the scan/grade/bot path reads it. See scanner/history_archive.py.
HISTORY_ARCHIVE_MARKETS = ("asx",)   # ASX first — the market whose free history is weakest
HISTORY_ARCHIVE_MAX_BARS = 2600      # ~10y per symbol; oldest trimmed beyond this
HISTORY_ARCHIVE_MAX_FILES = 1500     # cap on distinct archived names per market
HISTORY_ARCHIVE_SPLICE_MAX_DRIFT = 0.25  # join-ratio drift beyond this flags splice_suspect
VIVEK_MIN_WEEKLY_BARS  = 60        # need at least this many weekly bars to use Weekly SMA
VIVEK_MIN_HISTORY      = 220       # min daily bars to compute a Daily SMA200 (~H4 proxy)
VIVEK_ATR_STOP_MULT    = 1.0       # stop sits ATR×this beyond the reaction extreme
VIVEK_PIVOT_WINDOW     = 4         # swing pivot lookback for structure + stops
VIVEK_SCORE_MAX        = 10
# Grade ladder (note: B+ and WATCH, not B/C, per 5.0 grading)
VIVEK_GRADE_CUTOFFS    = [("A+", 8), ("A", 6), ("B+", 4), ("WATCH", 2)]
# Grade hysteresis: a setup holds its PREVIOUS (higher) grade unless its score
# falls more than this many points below that grade's cutoff. Stops borderline
# names flip-flopping (e.g. A+↔A) on tiny scan-to-scan data differences. 0 = off.
VIVEK_GRADE_HYSTERESIS = 1
# ...but a hold may not RENEW itself forever: the previous grade came from the
# published (already-held) output, so a 7-scorer could stay A+ indefinitely and
# quietly lower the bot's A+ bar. After this many consecutive held scans the raw
# grade is published. A hold also never survives a LONG<->SHORT direction flip —
# the old badge belonged to the opposite trade.
VIVEK_GRADE_HYSTERESIS_MAX_RUNS = 3
# Drop a still-forming trailing daily bar (the current session's incomplete bar)
# so grades/plans key off COMPLETED bars only — removes partial-bar variance.
VIVEK_DROP_FORMING_BAR = True

# Structural take-profits — TP1/TP2/TP3 land on REAL prior structure (resistance
# above for longs, support below for shorts), so R:R varies and means something.
# R-multiples are only a fallback when there isn't enough structure to fill 3 TPs.
VIVEK_TARGET_LOOKBACK  = 180       # daily bars searched for prior swing structure
VIVEK_TP_MIN_R         = 0.8       # a target must sit at least this many R beyond entry
VIVEK_TP_MAX_R         = 10.0      # ignore structure further than this (unrealistic target)
VIVEK_TP_CLUSTER_R     = 0.6       # merge structural levels within this many R of each other
VIVEK_TP_R             = [1.5, 3.0, 5.0]   # fallback TP1/TP2/TP3 when structure is thin
VIVEK_MIN_TRADEABLE_RR = 1.5       # A/A+ need at least this R:R to TP2, else demote to B+
VIVEK_SHORT_TP_FLOOR   = 0.05      # a short's targets can't fall below 5% of entry (price→0 floor)

# Trigger model — a setup is ARMED only when one of three mechanical triggers has
# fired on the latest completed bar; otherwise it is merely WATCHING (caps at B+).
# This replaces "entry = last close" with condition -> trigger -> armed.
VIVEK_TRIGGER_LOOKBACK = 5         # bars to look back for the pierce that precedes a reclaim
VIVEK_RETEST_VOL_MULT  = 1.0       # a retest should come on <= average volume (calm test)
VIVEK_BREAK_VOL_MULT   = 1.5       # a structure break needs >= this x average volume to count
VIVEK_TRIGGER_PRIORITY = ["reclaim", "retest", "break"]   # first match wins
VIVEK_MIN_TF_BARS      = 30        # min bars to build a per-timeframe plan (e.g. Weekly)

# ── 4H PLANS (owner, 2026-09-19) ─────────────────────────────────────────────
# "I need to see genuine set ups forming on d and weekly 3d and then if i toggle
# down i want to see a genuine set up on the 4hr."
#
# Until now the chart's 4H toggle borrowed the DAILY plan and said so in a
# tooltip, because the scan downloads daily bars only and never built a 4H plan.
# The engine still uses the Daily 200 SMA as its "h4" LEVEL in evaluate() -- that
# one is signal path (it feeds scoring and grading) and is deliberately NOT
# touched here. This block is the DISPLAY half: a real 4H plan, from real 4H
# bars, published as its own timeframe like 3D and 1W.
#
# Measured 2026-09-19 on a runner before building it: Yahoo serves 2 full years
# of 1h bars (~3,500), which buckets to ~1,200 4H bars -- six times the 200 a
# 200-period average needs -- at 0.18s a symbol, so the whole published row set
# costs about a minute of scan time.
VIVEK_H4_PLANS         = True      # build a real 4H plan for published rows
VIVEK_H4_PERIOD        = "2y"      # Yahoo's intraday ceiling is ~730 days
VIVEK_H4_INTERVAL      = "1h"      # bucketed to 4H locally (Yahoo has no 4h)
# (The 4-hour bucket itself is NOT a setting: vivek._resample_4h_ohlc must cut
# exactly where chart.js bucketBars(intraday, 4*3600) does. The unread
# VIVEK_H4_BUCKET_HOURS that suggested otherwise went 2026-10-14, REFINE200 #91.)
# Cap the extra download so a huge result set cannot stretch a scheduled scan.
# Rows beyond this simply keep today's behaviour (the chart falls back to the
# Daily plan and labels it), which is a degrade, never a failure.
VIVEK_H4_MAX_SYMBOLS   = 400

VIVEK_RISK_PCT_MAX     = 0.5
VIVEK_MAX_LEVERAGE     = 5         # hard cap; 2.5–3× preferred
VIVEK_TP_SCALE_LONG    = [0.25, 0.50, 0.15]   # book at TP1 / TP2 / TP3 (10% runner left)
VIVEK_TP_SCALE_SHORT   = [0.50, 0.25, 0.15]   # shorts bank more, sooner

# VIVEK paper journal — realistic intraday execution. Trades are only OPENED
# during the (delayed) market session and entered at the delayed intraday price
# at that moment; they then mark-to-market against the observed intraday price on
# every market-hours scan — mirroring manual trading off a ~15-min-delayed feed.
VIVEK_JOURNAL_MARKET_HOURS   = True    # gate new entries to the live session
VIVEK_JOURNAL_FEED_DELAY_MIN = 15      # ~15-min delayed feed → action window shifts +15m

# Execution-cost realism (fees + slippage). Modelled as an R-drag computed from
# each trade's own fills so the forward-test expectancy is NET, not gross:
#   • commission is paid on the entry and on every exit (a fraction of notional);
#   • slippage is paid only on MARKET-style fills — the entry and a stop/trail
#     close — never on a resting TP limit, which fills at its level.
# Values are in basis points (1 bp = 0.01%). Stocks are cheap/liquid; crypto
# perps carry a wider spread + taker fee, so they cost more. "default" backstops
# any market key not listed.
VIVEK_COSTS_ENABLED   = True
VIVEK_COMMISSION_BPS  = {"asx": 2.0, "nasdaq": 1.0, "crypto": 6.0, "default": 2.0}
VIVEK_SLIPPAGE_BPS    = {"asx": 5.0, "nasdaq": 4.0, "crypto": 8.0, "default": 5.0}
# Base local session per market (pre-delay), as (open_h, open_m, close_h, close_m).
# None = 24/7 (crypto). The feed delay is added to both ends at runtime.
VIVEK_JOURNAL_SESSION = {
    "asx":    (10, 0, 16, 0),
    "nasdaq": (9, 30, 16, 0),
    "crypto": None,
}
# Deck freshness, session + N hours (2026-09-23): the 5.0 deck marks a payload
# stale once a session has been open this long with no scan from inside it, or
# closed this long with no scan from after the close. DISPLAY ONLY -- nothing
# in scanner/ or broker/ reads it. app.js mirrors it and the table above as
# SESSION_STALE; tests/test_deck_session_stale.py holds the two in step.
VIVEK_DECK_SESSION_GRACE_H = 2

# Lens backtests (2026-09-23): every lens replay reports its R alongside the
# dollars a flat position of this size would have made -- the owner's reading
# ("assume every position was 1k"). Dollars only: R never depends on it.
LENS_BACKTEST_NOTIONAL = 1000.0
# A lens replay whose prices came back for a smaller share of a market's names
# than this keeps that market's last good result. Yahoo throttles a CI runner:
# on 8 of the 10 Sundays to 20 Dec 2026 the Specs replay got 11-50% of the ASX,
# and that slice became the page's figures.
LENS_BACKTEST_MIN_COVERAGE = 0.75

# Autonomous bot — strict VIVEK 5.0 rules (see scanner/broker/vivek_bot.py).
# GRADES (owner ruling 2026-09-21: "the paper bot should only take the highest
# R and conviction plays so it needs to take what we're changing the high
# conviction list [to]"). A+ AND A, matching the deck's HIGH CONVICTION rule.
# Evidence (600-name long-only replay): HC cells at A/A+ +0.212R n=2403 PF 1.47
# vs A+ only +0.216R n=1423 — the same edge per trade, on 70% more trades.
# Compare the rule it replaces: A+ / 1W>3D>1D / no retest = +0.094R n=2718.
# Read against grade_raw (unsmoothed), never the displayed grade.
VIVEK_BOT_GRADES       = ("A+", "A")
VIVEK_BOT_MIN_RR       = 1.5       # skip setups whose R:R (to TP2) is below this
# Skip non-operating vehicles (REITs / ETFs / LICs / managed funds) — they hug
# their 200 SMA so they over-produce reactions, but aren't what we want the bot
# trading. Affects the bot's selection only; the scanner still displays them.
VIVEK_BOT_EXCLUDE_FUNDS = True
# hc4-3 (owner, 2026-12-22): also skip a row whose NAME matches
# PRODUCT_NAME_PATTERNS (preferred lines, notes, warrants, LICs). The book held
# HBANP, STRF twice, HM1 and NGI; rows already taken stay as taken.
VIVEK_BOT_EXCLUDE_PRODUCTS = True
# A stock market's run with frames but not one bar dated today is treated as a
# shut market (owner, 2026-12-22, after the count). Catches a one-off closure
# no calendar lists. The count, over the bot's own in-session window: in 1,066
# scans across 178 ordinary sessions (18 Aug to 22 Dec 2026) the rule would
# have fired once, on the ASX at 10:18 on Fri 25 Sep before any name had
# traded, and nothing was booked on that scan; every weekend and listed-closure
# scan in the window had no bar. A skip is counted on the market's book
# (`no_bar`) and watched: WATCHDOG_NO_BAR_WARN_SESSION_H, further down.
VIVEK_BOT_SKIP_NO_BAR_TODAY = True

# ── hc4-4 (owner, 2026-12-24: "Yes on all", then "Start hc4-4 when built") ───
# The numbers are the owner's list of 24 Dec; the measured "smallest change"
# for each naming item is docs/archive/PRODUCT_RULE_NAMES_2026-12-22.md.
#
# 3. The two "investment company" name patterns refuse a row only when its
#    sector is one of VIVEK_BOT_LIC_SECTORS (lower case; "" = blank). Measured
#    on the directories of 24 Dec: frees Premier Investments (PMV, a retailer)
#    and NZ King Salmon (NZK) and nothing else; every LIC stays out. Both
#    patterns must be members of PRODUCT_NAME_PATTERNS (test-pinned).
VIVEK_BOT_LIC_NEEDS_SECTOR = True
VIVEK_BOT_LIC_PATTERNS = (r"\bINVESTMENTS (LIMITED|LTD)\b", r"\bINVESTMENT (COMPANY|CO)\b")
VIVEK_BOT_LIC_SECTORS = ("", "financial services", "not applic", "class pend")
# 4. The fund words (vivek_bot._FUND_NAME_KEYWORDS) are matched as WHOLE
#    WORDS: "ETF" no longer sits inside NETFLIX, "TRUST" inside Wintrust.
#    Measured: frees NFLX, WTFC, TRMK, TRST, ARC, ITS and refuses nothing new
#    (WTFCN, a Wintrust preferred line, is still refused, by the product
#    rule). Northern Trust and the like stay refused: "Trust" is a word there.
VIVEK_BOT_FUND_WHOLE_WORDS = True
# 5. Listing classes that are products, matched on the NAME as the exchange
#    lists it (upper case): a business development company (hits GAIN only)
#    and a class that is exactly "Depositary Shares" (hits WAFDP only; an
#    "American Depositary Shares" line is a company and does not match).
#    Bot only: the deck's display tag (PRODUCT_NAME_PATTERNS) is untouched.
VIVEK_BOT_EXCLUDE_LISTING_CLASSES = True
VIVEK_BOT_PRODUCT_CLASS_PATTERNS = (r" - BUSINESS DEVELOPMENT COMPANY\s*$",
                                    r" - DEPOSITARY SHARES\s*$")
# 5 and 6. Names the two rules above cannot see, refused BY SYMBOL, per market
# (a symbol is not an identity across markets: REG is Regis Healthcare on the
# ASX). {market: {symbol: skip code}}. Business development companies listed as
# common stock (listed_product) and the eight NASDAQ property trusts listed as
# common stock with no REIT or Trust in the name (fund_reit). A row already in
# the book stays as taken (GAIN; never closed to fix a gate). The replay and
# both backtests leave the same names out (vivek_backtest.refused_as_product).
VIVEK_BOT_REFUSE_LISTED = True
VIVEK_BOT_REFUSE_SYMBOLS = {
    "nasdaq": {
        "CSWC": "listed_product", "NMFC": "listed_product",
        "HRZN": "listed_product", "RWAY": "listed_product",
        "AGNC": "fund_reit", "EQIX": "fund_reit", "GLPI": "fund_reit",
        "LAMR": "fund_reit", "LINE": "fund_reit", "PECO": "fund_reit",
        "REG": "fund_reit", "SBAC": "fund_reit",
    },
}
# 12a. A STOCK fill is never booked at a close nobody could still get. When the
#    regular session is already shut at the fill (vivek_run._post_bell: in
#    practice the 16:00-16:15 runs, 24 of the 182 hc4-1/hc4-2 stock fills), the
#    bot records the INTENT on the market's canonical book (top-level
#    `pending`, never a row, never in the combined book or its public twin)
#    and fills it on that market's NEXT session at that day's OPEN, read from
#    the name's own daily bar, on the first in-session run that has it. Every
#    fill-time gate is read again from that open and every book rule (caps,
#    sector, company, cooldown, loss guard, earnings) at that run: an intent
#    reserves no slot. One not filled in that session lapses, with its reason.
VIVEK_BOT_POST_BELL_NEXT_OPEN = True
# 13. A buy needs the share's OWN price bar for the day: no fill for a name
#    whose frame has no bar dated today, even when other names have one
#    (VIVEK_BOT_SKIP_NO_BAR_TODAY above is all-or-nothing). Stock markets only.
#    Skip `no_own_bar`; the next run tries again.
VIVEK_BOT_FILL_NEEDS_OWN_BAR = True
# 14. A sale (stop, target, trail, time stop) needs the share's own bar for
#    the day too. The escape: once the share has gone
#    VIVEK_BOT_STALE_SALE_SESSIONS full sessions without a trade, a sale that
#    is due (the stop is hit at the last traded price, or the time stop is
#    due) is booked at that price and the row says so (`stale_close`). Applies
#    to EVERY open row, whatever its cycle; a hand close is never held back.
VIVEK_BOT_SALE_NEEDS_OWN_BAR = True
VIVEK_BOT_STALE_SALE_SESSIONS = 2

# ── PRODUCT flag — DISPLAY-ONLY, published as `is_product` (2026-08-19) ──────
# Name patterns for the non-operating instrument classes the fund keyword list
# (vivek_bot._FUND_NAME_KEYWORDS) structurally misses. Measured on the live
# scans before writing: 4 ASX LICs graded A+ (AFI, BTI, HM1, RG8 — none carry
# FUND/TRUST/ETF in the name) and 4 NASDAQ preferred lines (STRF, STRD, STRC,
# MCHPP) were dressing as operating-company opportunities on the deck.
#
# THE FENCE, stated where the patterns live: scan.py publishes the flag for the
# UI to dim/mark/rank with. NOTHING in scanner/broker/ may read `is_product` or
# this constant — the bot's fund test is _is_fund_or_reit and it stays
# byte-untouched, because changing what the bot may take mid-cycle is a rule
# change by stealth. tests/test_product_flag.py greps the broker tree and goes
# red on the first reference.
#
# Pattern notes, each learned from a live near-miss:
#   * preferreds match on "preferred" plus the word for the line itself
#     (stock, share, unit, class), which also nets depositary-preferred lines
#     (HBANP-class); "Preferred Bank" (PFBC) is a real company, and bare
#     "Depositary Shares" is deliberately NOT a pattern — Sanofi/JD/Ryanair ADS
#     are real companies.
#   * equity units (VSECU, NOVTU, BTSGU) are a stock-purchase contract sold
#     with a note, listed beside the company's ordinary shares.
#   * the LIC form is "InvestmentS Limited/Ltd" (PLURAL only) plus
#     "Investment Company/Co": the plural rule is what keeps Australian
#     Ethical Investment Ltd — an operating fund MANAGER — off the list.
#     Known borderline it does catch: NGI (Navigator Global Investments),
#     an asset-management holding co. Accepted: display-only, B+ today.
#   * notes-due / debentures / warrants / rights: zero hits on today's tape,
#     kept because these listing classes appear on NASDAQ routinely and each
#     would otherwise dress as a stock the moment one grades.
PRODUCT_NAME_PATTERNS = (
    r"\bPREFERRED (STOCK|STOCKS|SHARES?|UNITS?|CLASS)\b",
    r"\bPREFERENCE SHARES?\b",
    r"\bEQUITY UNITS?\b",
    r"\bINVESTMENTS (LIMITED|LTD)\b",
    r"\bINVESTMENT (COMPANY|CO)\b",
    r"\bNOTES DUE\b",
    r"\bDEBENTURES?\b",
    r"\bWARRANTS?\b",
    r"\bRIGHTS? \(",       # listing-class "Rights (…)" lines, not names containing Rights
)
# ENTRY CELLS (owner ruling 2026-09-21): the bot trades a plan ONLY when its
# (timeframe, trigger) is one of the deck's four HIGH CONVICTION cells, walked
# in this order and taking the FIRST armed, complete plan that sits in a cell:
#   1W reclaim +0.299R n=691 · 1W break +0.161R n=122 ·
#   3D reclaim +0.196R n=1309 · 1D break +0.091R n=281   (long-only replay)
# A 1W plan whose trigger is a retest no longer blocks the row — the walk
# falls through to the 3D / 1D plan. Retest is in no cell (worst trigger on
# every timeframe). This table MUST equal scanner/conviction.py HC_CELLS —
# tests/test_bot_alignment.py pins it — so the bot and the badge agree about
# what is worth taking; the bot deliberately does NOT import that module
# (its ruleset stays its own, and the fence in test_conviction.py stays).
# The level gate below (VIVEK_BOT_LEVEL_TF_ALLOW) still applies on top.
# 2026-12-22 (hc4-3, owner: "Do it all"): the 3D reclaim is OUT. Its checkpoint
# PR-1 was read for the last time on 16 Nov and TRIPPED (-0.264R a trade over
# 42 rules closes, line -0.15R); the agreed response was to stop opening it.
VIVEK_BOT_ENTRY_CELLS = {"1W": ("reclaim", "break"), "1D": ("break",)}
# W3-ONLY LEVEL GATE (owner-signed 2026-08-02, pre-registered cycle "w3-1").
# The bot considers only candidate rows whose headline plan level_tf is in this
# tuple. Evidence: three disjoint pre-registered samples (IS / OOS / C3) each
# passed gates W-1/W-2/W-3 - weekly+3d is the program's only thrice-replicated
# positive cohort (+0.056R/trade, +0.031 R/slot-month pooled over 918 trades,
# survives 2x cost; survivorship caveat applies - see RESEARCH ledger and
# reviews/2026-08-02-c3-verdict in the project). Empty tuple = gate OFF (all
# levels, prior behaviour byte-identical). FAIL-CLOSED in vivek_run: a row with
# a missing/blank level_tf is dropped and counted, never waved through.
# Candidate ENTRIES only - held positions, exits, time-stops and loss guards
# are untouched by this gate.
VIVEK_BOT_LEVEL_TF_ALLOW = ("weekly", "3d")
# Audit-only cycle tag stamped on new book rows while a pre-registered live
# cycle runs (the sizing_mode precedent: nothing reads it to decide anything;
# it exists so pre-gate and in-cycle cohorts never blur in later reads).
# Empty string = no active cycle, no stamp.
# 2026-09-21: cycle "w3-1" (A+ only, 1W>3D>1D, no retest) ENDED when the
# entry rules were aligned to the four conviction cells; rows it opened keep
# their tag (the journal's w3-1 evidence strip still reads them). New rows
# carry "hc4-1": grades A/A+, VIVEK_BOT_ENTRY_CELLS, same level gate.
# 2026-11-02: cycle "hc4-1" ENDED (PR-0 / PR-1 / PR-6 tripped; the owner
# approved hc4-2 items 2, 3, 4, 6 and 7 -- docs/DECISIONS_2026-10-14.md,
# "hc4-2 proposal"). Its open rows keep their tag and run to their exits
# under the rules they were opened with. New rows carry "hc4-2": the same
# grades, cells and level gate, plus the fill re-check (#152), one position
# per company (#12), GICS sector buckets (#13/#143), grading on the bot's own
# plan (#7) and the W+H4 point fix (#148).
# 2026-12-22: cycle "hc4-2" ENDED by the owner's ruling ("Do it all", then "New
# cycle now"). Its open rows keep their tag and run to their exits. New rows
# carry "hc4-3": no 3D reclaim, no fund/LIC/preferred product row
# (VIVEK_BOT_EXCLUDE_PRODUCTS), the loss guard reads the last accepted mark
# for a price the run refused, and the crypto feed drops unfinished candles.
# 2026-12-24: cycle "hc4-3" ENDED by the owner's ruling ("Yes on all", then
# "Start hc4-4 when built"); it ran 22 to 24 Dec. Its open rows keep their tag
# and run to their exits under the rules they were opened with, but for the
# sale rule (VIVEK_BOT_SALE_NEEDS_OWN_BAR), which prices every open row's sale.
# New rows carry "hc4-4": the hc4-3 rules plus the block headed "hc4-4" above
# (name rules, the next-open fill, the own-bar rules) and the fill re-check on
# reclaims too.
VIVEK_BOT_CYCLE_TAG = "hc4-4"
# EVERY CYCLE TAG IN ORDER, with the day its rules started (owner, 2026-12-25:
# "These terms don't make sense to me. What is Hc4"). A tag is a filing code: it
# belongs in the book, the docs and the tests, never in front of a reader. The
# pages print the START DAY instead: "the 24 Dec rules" (a number would put
# hc4-3 fourth and hc4-4 fifth). DISPLAY ONLY: nothing that trades reads it.
# public/js/util.js RULE_SETS carries the one browser copy, with a sentence on
# what changed in each, held to this table by tests/test_js_config_mirrors.py,
# which also fails when the live tag above is not its last row -- so a new cycle
# cannot ship without its line. APPEND-ONLY, and no two may start on one day: a
# name once printed must go on meaning the same rules.
VIVEK_BOT_CYCLES = (
    ("w3-1", "2026-08-02"),
    ("hc4-1", "2026-09-21"),
    ("hc4-2", "2026-11-02"),
    ("hc4-3", "2026-12-22"),
    ("hc4-4", "2026-12-24"),
)
# THE FILL RE-CHECK (#152, hc4-2). A break plan's entry is the level that was
# broken, but the trigger bar has already closed above it, so the book fills
# higher (median 3.96% above the plan entry live; WBC filled 0.03R below its
# own TP1). For a plan whose trigger is listed here, R:R is measured again
# from the ACTUAL fill (to TP2, the plan convention) and the entry is skipped
# below VIVEK_BOT_MIN_RR (`fill_rr`). A fill at or past TP1 was already
# refused for every trigger by the journal's don't-chase guard. It only ever
# refuses entries; the refused slot goes to the next-ranked row (the refill).
# Empty = off.
# hc4-4 (owner, 2026-12-24, item 15): reclaims too. A weekly reclaim fills
# away from its plan entry as a break does, and its reward is owed the same
# second look.
VIVEK_BOT_FILL_RECHECK_TRIGGERS = ("break", "reclaim")
# ONE POSITION PER COMPANY (#12, hc4-2). Two listed lines of one issuer
# (FWONA + FWONK, GOOG + GOOGL, FOX + FOXA) are one bet. The company is the
# issuer part of the listing name -- NASDAQ names read "Issuer - Class X
# Stock" -- compared within a market; crypto is exempt. Only tightens.
VIVEK_BOT_ONE_PER_COMPANY = True
# THE DAY-14 STAMP (hc4-2 item 4, REPORT ONLY). On the first in-session run at
# or past this many days held, each open row records its best R so far, its R
# at that mark and whether TP1 had been hit (`d14`), so the decision pack can
# set "cut at day 14 if it never reached +0.5R" beside what the rules did.
# Nothing reads it to decide anything. 0 = off.
VIVEK_BOT_D14_STAMP_DAYS = 14
# Per-market leverage: stocks 5× (positions sit smaller), crypto 3×.
VIVEK_BOT_LEVERAGE     = {"asx": 5, "nasdaq": 5, "crypto": 3}
# LONG-ONLY: the walk-forward backtest showed the short side loses ~0.5R per
# trade on every market tested (ASX/NASDAQ/Crypto) while longs carry the edge,
# so the bot is long-only for now — shorts disabled and no short slots reserved.
# The short machinery is retained behind the flag in case it's reworked later.
VIVEK_BOT_ALLOW_SHORTS   = False   # False → bot never opens a short
# Book size (owner, 2026-07-28; raised 30 -> 60 by the owner on 2026-09-27):
# 60 open positions TOTAL across every market, free to distribute wherever the
# A/A+ cell setups actually are. The per-market number below is therefore NOT
# the binding constraint -- it is set equal to the global cap so one market CAN
# hold the whole book, and the ceiling that really bites is
# VIVEK_BOT_MAX_OPEN_TOTAL. The per-sector cap (6) still stops the book becoming
# one macro bet. Sizing is fixed-notional -- see VIVEK_BOT_POSITION_NOTIONAL
# below -- so 60 slots x $2,500 = the $150,000 portfolio ceiling exactly (30 x
# $5,000 = $150,000 from 2026-07-28 until 2026-09-27).
VIVEK_BOT_MAX_POSITIONS  = 60      # max concurrent open positions PER MARKET
# Global ceiling across ALL markets, enforced in vivek_run by counting the other
# markets' canonical book files before deciding. This is race-free by
# construction: scan.yml and crypto_bot.yml share `concurrency: group: scan`
# with cancel-in-progress false, so no two market runs are ever live at once and
# a run's read of the other books cannot be stale. 0 = off (per-market only).
VIVEK_BOT_MAX_OPEN_TOTAL = 60
VIVEK_BOT_MIN_SHORTS     = 0       # reserved short slots (0 while long-only)
# ---------------------------------------------------------------------------
# SIZING — FIXED NOTIONAL (owner decision, 2026-07-28):
#   "5k position moving forward on each 30 stocks and a cap of 150k"
# RESIZED 2026-09-27 (owner): $2,500 a position on 60 slots. Same $150,000
#   ceiling, same equity, same loss guards -- half the size, twice the slots.
#   The open $5,000 rows are restated to $2,500 at merge by
#   scripts/resize_book_notional.py (the 2026-07-28 RESIZE precedent); closed
#   rows keep the size they were really held at.
#
# THE NOTIONAL IS IN EACH MARKET'S OWN CURRENCY (owner decision, 2026-07-29,
# made at 5,000: "It's fine make the US 5k USD and the AUS 5k AUD"; it carries
# to 2,500 unchanged). The constant is currency-less and `notional / entry`
# prices entry in the market's local currency, so an ASX position buys A$2,500
# of stock and a NASDAQ one US$2,500 — that asymmetry (~US$1,750 vs US$2,500 at
# 0.70) was flagged as #61's live half and the owner EXPLICITLY KEPT IT. Do not "fix" it by converting the
# notional through FX before sizing; that exact one-liner was offered and
# declined. Cross-market AGGREGATES (report dollars, drawdown) still convert
# to REPORT_CURRENCY — that half shipped in the backtest and stays.
#
# Every entry now buys a FIXED dollar amount, not a risk-derived one. Set
# VIVEK_BOT_POSITION_NOTIONAL = 0 to fall back to the old risk-% sizing path
# (VIVEK_BOT_RISK_PCT below), which is retained intact for exactly that reason.
#
# WHAT THIS CHANGES, stated plainly because it is a real trade-off:
#   * Risk per trade is no longer constant. Under risk-% sizing every loss was
#     the same dollar amount and the STOP DISTANCE moved the share count. Under
#     fixed notional the share count is constant and the STOP DISTANCE moves the
#     loss: risk_usd = 2,500 x (stop distance / entry). The stop-distance gates
#     bound it -- MIN_STOP_PCT 1% and MAX_STOP_PCT 25% -- so a 1R loss lands
#     between $25 and $625, typically $125-$250 on a 5-10% structural stop
#     ($50-$1,250 / $250-$500 at the 2026-07-28 $5,000).
#   * Position count, not position size, is now the risk dial.
#
# WHY ACCOUNT_EQUITY MOVED WITH IT (see below): vivek_guard's daily/weekly
# circuit breakers are equity x pct. A $5,000-notional book measured against the
# old $10,000 paper equity would have tripped the 3% ($300) daily stop on the
# FIRST ordinary stop-out and halted the bot more or less permanently. Equity is
# therefore set to the owner's stated book size, which also makes the numbers
# self-consistent: 60 x $2,500 = $150,000 = 1.0x equity (30 x $5,000 until
# 2026-09-27), no margin implied.
VIVEK_BOT_POSITION_NOTIONAL = 2_500     # target $ invested per position (0 = risk-% mode)
# Ceiling on TOTAL open notional across every market, enforced in decide() the
# same way the position ceiling is: the runner sums the sibling books and passes
# what the other markets already hold. Redundant with 60 x $2,500 (30 x $5,000
# until 2026-09-27) by construction -- deliberately so. It is the backstop that
# keeps the dollar exposure honest if the slot count or the per-position size is
# ever changed independently, and it is what actually binds if a future sizing
# mode makes positions unequal -- or in the window after a size cut before the
# open book is restated: on 2026-09-27 the 30 open $5,000 rows filled the whole
# $150,000 by themselves and would have blocked every $2,500 entry. 0 = off.
VIVEK_BOT_MAX_PORTFOLIO_NOTIONAL = 150_000
VIVEK_BOT_RISK_PCT       = 0.35    # % equity risked per trade — ONLY used when
                                   # VIVEK_BOT_POSITION_NOTIONAL is 0 (0.25–0.5 band)
# Tradeability gates — quality-of-fill filters, NOT strategy changes. They only
# block pathological entries the paper model can't price honestly:
#  • MIN_PRICE: sub-5c ASX names (e.g. a $0.021 micro-cap) trade with spreads
#    worth multiple R — a paper fill at "the price" is fiction. Per-market floor.
#  • MAX_STOP_PCT: a very wide structural stop (seen: −95% on a weekly crypto
#    plan) is a lottery ticket, not a managed trade. Under FIXED NOTIONAL
#    (since 2026-07-28) the units never shrink with the stop -- the dollar loss
#    grows with it instead: at 25% a 1R loss is $625 of a $2,500 position,
#    already 13.9% of the daily loss guard. (Written for risk-% sizing, where
#    the units went microscopic; the cap itself did not move.)
VIVEK_BOT_MIN_PRICE      = {"asx": 0.05, "nasdaq": 1.0, "crypto": 0.0, "default": 0.0}
VIVEK_BOT_MAX_STOP_PCT   = 25.0    # skip if |entry−stop| > this % of entry (0 = off).
                                   # Was 50 — which waved through 1D tickets whose stop
                                   # anchored to a distant higher-frame SMA (AXON: a 37%
                                   # stop, TP1 +62%, on a "daily" trade).
#  • MIN_STOP_PCT: the inverse pathology — a stop <1% from entry usually means a
#    dead/pegged instrument (stablecoin-likes, defensives glued to the SMA). A
#    fixed $2,500 then sits in something that doesn't move, squatting in a
#    scarce slot for months. (Under the old risk-% path such a stop also
#    bought a leverage-capped MAX position.) 0 = off.
VIVEK_BOT_MIN_STOP_PCT   = 1.0
#  • MIN_ADV / MAX_NOTIONAL_PCT_ADV: liquidity honesty. Values are 20-day average
#    dollar volume in the market's QUOTE currency (A$ for ASX, US$ elsewhere).
#    Below MIN_ADV a real fill would eat multiple R in spread/impact, so the
#    paper edge is fiction exactly where it looks best. On top of the floor the
#    position's notional may not exceed MAX_NOTIONAL_PCT_ADV % of ADV. The
#    crypto floor is 0 here because the scan already drops any coin under
#    MARKETS["crypto"].liquidity_min ($3M of 20-day single-venue dollar volume)
#    before the bot sees it (the % of ADV cap -- $125k ADV for a $2,500
#    position -- sits far below that). Unknown ADV = exempt (fail-open, same
#    as unknown sectors). 0 = off.
VIVEK_BOT_MIN_ADV        = {"asx": 250_000, "nasdaq": 2_000_000, "crypto": 0, "default": 0}
VIVEK_BOT_MAX_NOTIONAL_PCT_ADV = 2.0
# Slot hygiene — positions are capital even when flat:
#  • MAX_HOLD_DAYS: a position that hasn't reached TP1 after this many calendar
#    days is going nowhere — close it (exit_reason "time") and free the slot.
#    Runners past TP1 are exempt: they're already risk-free. 0 = off.
VIVEK_BOT_MAX_HOLD_DAYS  = 28
#  • HORIZON_STAMP_DAYS (NEXT100, REPORT ONLY): DERIVED, never typed. The time
#    stop fires on the first in-session run with held > MAX_HOLD_DAYS (day 29),
#    so a row still open at MAX_HOLD_DAYS + 1 is a runner past TP1. On that
#    first run vivek_run._stamp_horizon records its R (`horizon`) for the
#    decision pack's fixed-horizon what-if. Nothing reads it to decide; it
#    moves with the time stop (0 = off with it).
VIVEK_BOT_HORIZON_STAMP_DAYS = (VIVEK_BOT_MAX_HOLD_DAYS + 1) if VIVEK_BOT_MAX_HOLD_DAYS else 0
#  • RESTING_STOP_BASIS_TOL (2026-12-22, REPORT ONLY): the `resting_stop`
#    close stamp reads daily lows off the frame the run holds, and a stock
#    frame is dividend-adjusted (data.py auto_adjust): every bar before an
#    ex-date reads lower than it traded. The row's `fill_bar` open is the
#    check -- the frame's open for that bar within this fraction of the open
#    stamped at the fill = the same prices the row was booked in. 1 bp: far
#    over float noise, under any dividend worth a touch (a smaller one moves a
#    low by less than this). Nothing reads it to decide anything.
VIVEK_BOT_RESTING_STOP_BASIS_TOL = 0.0001
#  • REENTRY_COOLDOWN_DAYS: after a full stop-out, don't re-enter the same
#    symbol for this many days — stops the bot churning the same level and
#    re-donating 1R per scan cycle while a setup keeps re-arming. 0 = off.
VIVEK_BOT_REENTRY_COOLDOWN_DAYS = 7
# A RULES exit (NEXT100 #9): the trade-level `exit_reason` values the bot's
# own rules write -- the stop, the 28-day time stop, the trail after TP1 and
# the final target. Anything else -- "manual", a caller's label on a hand
# close, or no exit_reason at all -- is a human act. A CLASSIFICATION for
# readers, never a gate (no trade path reads it): every "rules close" figure
# counts with it -- scripts/decision_pack.py, bot_vs_cells.py, run.py's
# evidence card, live_vs_replay -- and the site reads it from bot_rules.json
# `rules_exits` (the MECHANICAL_EXITS literals in app.js / journal.js /
# status.js are offline fallbacks, pinned to this by test_js_config_mirrors).
# APPEND-ONLY, lowercase: closed rows keep their reason forever and the
# decision pack's frozen checkpoints count them, so a reason never leaves; a
# new close path adds its reason here in the commit that first writes it.
# tests/test_rules_exits.py fails until it does for a reason stamped through
# the one close writer (vivek_journal._close_remaining) or an `exit_reason`
# assignment in vivek_journal.py / vivek_run.py; a writer elsewhere is
# outside that sweep.
VIVEK_BOT_RULES_EXITS = ("stop", "time", "trail", "target")
# DECISION-PACK READOUTS (2026-12-22, REPORT ONLY). scripts/decision_pack.py is
# the one reader, but for ASSUMED_BROKER_MIN_FEE, which the four-way test's
# pass mark also charges (scanner/lens_trial_score.py, a simulation). No trade,
# grade, gate, exit or size depends on any of these
# (tests/test_decision_pack_scoreboard.py fences the names). Money values are in
# each market's own currency.
#  * PACK_MIN_N: a cut with fewer rows than this prints "too few to read".
#  * PACK_EQUAL_RISK_PCT: the "dollars at equal risk" figure prices every trade
#    as risking this % of VIVEK_BOT_POSITION_NOTIONAL (10% of $2,500 = $250),
#    beside the dollars as sized (R x the row's own risk_usd).
#  * ASSUMED_BROKER_MIN_FEE: an ASSUMED minimum commission per fill. NO BROKER
#    IS CHOSEN and the figures are UNVERIFIED (a reviewer's recollection of a
#    retail schedule: A$6 on the ASX, US$1 on NASDAQ); crypto venues charge a
#    percentage with no minimum. 0 = none assumed. The pack prints R net of it
#    beside the booked R, whose own cost model is VIVEK_COMMISSION_BPS.
#  * ASSUMED_TICK_SIZE: an ASSUMED price-step schedule per market, as ascending
#    (price below, tick) steps with None for "and above". ASX: 0.1c under 10c,
#    0.5c under $2, 1c above; US: 1c. UNVERIFIED. A market left out (crypto) is
#    not modelled.
#  * PACK_COARSE_TICK_R: a row whose one tick is worth at least this many R is
#    counted as one whose stop and targets cannot be placed as written.
VIVEK_PACK_MIN_N = 20
VIVEK_PACK_EQUAL_RISK_PCT = 10.0
VIVEK_ASSUMED_BROKER_MIN_FEE = {"asx": 6.0, "nasdaq": 1.0, "crypto": 0.0}
VIVEK_ASSUMED_TICK_SIZE = {
    "asx": ((0.10, 0.001), (2.00, 0.005), (None, 0.01)),
    "nasdaq": ((None, 0.01),),
}
VIVEK_PACK_COARSE_TICK_R = 0.10
# WHERE THE STOP IS FILLED (2026-12-29, REPORT ONLY; the decision doc, "Where
# a stop gets filled"). The numbers of the pack's one read of the
# `resting_stop` close stamp, frozen there before any figure: every rules
# close of a row opened on or after PACK_RESTING_FROM that carries `fill_bar`
# and the stamp, the resting-order R less the R booked. One read: on the
# PACK_RESTING_READ_N-th such close, or on PACK_RESTING_DEADLINE if sooner
# (under PACK_RESTING_MIN_N by then is NO READ). SHOWS A SAVING when the
# average is above zero by PACK_RESTING_ERRORS errors or more (errors taken
# by exit ISO week) and above zero in both halves of the closes by exit date.
# scripts/decision_pack.py is the one reader; nothing decides on them.
VIVEK_PACK_RESTING_FROM = "2026-12-22"
VIVEK_PACK_RESTING_READ_N = 150
VIVEK_PACK_RESTING_DEADLINE = "2027-09-30"
VIVEK_PACK_RESTING_MIN_N = 80
VIVEK_PACK_RESTING_ERRORS = 2.5

# ── Parity backtest + n≥30 decision pack (simulation-only; live bot UNTOUCHED)
# These knobs exist so the parity replay and its variant grid read ONE place
# instead of scattering magic numbers through vivek_backtest / vivek_parity.
# Changing them does NOT change the live bot — vivek_bot.py / vivek_run.py never
# import the VIVEK_PARITY_* names. The live time-stop remains VIVEK_BOT_MAX_HOLD_DAYS.
# Research output, NOT a site file (REFINE200 #63): nothing on the site reads
# the parity report, so it lives in data/research/ beside the earlier studies
# (OOS / C3 samples, fill sensitivity, confluence study) and never ships to
# Cloudflare. Its FX rate still comes from the scan's public/data/fx.json.
VIVEK_PARITY_OUT_FILE = "data/research/vivek_backtest_parity.json"
VIVEK_PARITY_OOS_OUT_FILE = "data/research/vivek_backtest_parity_oos.json"
VIVEK_PARITY_DEFAULT_PERIOD = "5y"
# MFE checkpoints stamped on every parity trade (calendar days from entry).
# Used by the V2 early-momentum variants and the decision pack.
VIVEK_PARITY_MFE_DAYS = (5, 10, 14, 21)
# V1 time-stop grid (calendar days, pre-TP1 only — same shape as live).
# 0 / None in a variant means "off". Baseline uses VIVEK_BOT_MAX_HOLD_DAYS.
VIVEK_PARITY_V1_HOLD_DAYS = (42, 56, 0)
# V2 early-momentum cut grid: (hold_day, mfe_r_floor). Cut if held >= day,
# still pre-TP1, and peak mfe_r is still below the floor.
VIVEK_PARITY_V2_CUTS = (
    (10, 0.25), (10, 0.50),
    (14, 0.25), (14, 0.50),
)
# V11 adverse cut (2 Nov, the owner's "20 more" #5): close a pre-TP1 trade the
# first bar its adverse move reaches this many R. Live, 54 closes went -0.5R
# or worse and 3 of them won; this is the replay's read of cutting there.
VIVEK_PARITY_MAE_CUTS = (0.5,)
# V13 (22 Dec 2026): sell the WHOLE position, before or after its first target,
# at the first close on or after this many calendar days (entry day = 0, the
# count the 28-day stop uses). Live sells on the clock only before TP1, once
# MORE than VIVEK_BOT_MAX_HOLD_DAYS have gone by, and lets a runner run.
VIVEK_PARITY_EXIT_ALL_DAYS = (14,)
# V16 (22 Dec 2026): the shares banked at TP1 / TP2 / TP3. Live is
# VIVEK_TP_SCALE_LONG (25% / 50% / 15%, 10% left to run). This moves 25 points
# from the second target to the first; TP3 and the 10% runner stay as live.
VIVEK_PARITY_HALF_AT_TP1_SCALE = (0.50, 0.25, 0.15)
# The report's full-200-bars / short-history table (22 Dec 2026): a name whose
# bars begin no later than this many days after the download does is taken to
# have been listed before it, so a short average there is the download's doing
# and not the company's age.
VIVEK_PARITY_DOWNLOAD_START_DAYS = 30
# A variant only PASSES if its R/slot-month improvement holds in BOTH ASX and
# NASDAQ and in BOTH time halves of the sample (crypto is reported but not a
# pass gate — thin N).
VIVEK_PARITY_PASS_MARKETS = ("asx", "nasdaq")
# NEXT100 #15 (3 Nov): the live book is always full (60/60 since early Oct)
# and a 300-name replay almost never is, so its slot competition is far
# weaker than live. "universe" scales the replay's book cap and per-market
# sector cap to the sample's share of the live universe (sampled / universe,
# all markets pooled), never below VIVEK_PARITY_SLOT_SCALE_MIN slots; "none"
# runs the live caps as they are (the old behaviour). The unscaled baseline
# is still run once so both book_full counts print side by side.
VIVEK_PARITY_SLOT_SCALE = "universe"
VIVEK_PARITY_SLOT_SCALE_MIN = 3
# The live-mix R per trade reweights the replay's per-market average R to the
# live book's market mix at entry, read from these cycles' rows in
# journal/vivek_bot_book.json at run time (equal weights, with a note, when
# the book is unreadable).
VIVEK_PARITY_LIVE_CYCLES = ("hc4-1", "hc4-2", "hc4-3", "hc4-4")
# NEXT100 #18: every variant that passes the grid is re-run (baseline + that
# variant only) on a second sample that shares no name with the first -- the
# even stride over the names the first draw left -- before its verdict reads
# "PASS (replicated)". At most one extra sample per market per run.
VIVEK_PARITY_REPLICATE = True
# A second sample that replays fewer names than this share of the first
# draw's (over the markets it re-drew) is marked THIN in the replication
# block: the verdict wording is unchanged, the note says a refusal there is
# weaker evidence than one on a full draw. A whole-universe run (--limit 0)
# has no disjoint names and is not replicated at all (the label stays PASS).
VIVEK_PARITY_REPLICATE_MIN_SHARE = 0.5
# NEXT100 #16/#17 (3 Nov): the replay's own statistics -- a random-timing
# baseline (same names, same exit model, random entry days), month-block
# bootstrap bands, P(no gain) per variant and a dropout-placebo pass rate.
# Read by scanner/replay_noise.py alone; no trade path reads them.
VIVEK_PARITY_RANDOM_WINDOW_BARS = 182   # a draw lands within +/- this many bars of the real signal
VIVEK_PARITY_RANDOM_DRAWS = 20          # random entries per taken trade
VIVEK_PARITY_RANDOM_SEED = 20261103     # one seed: the same data gives the same draws
VIVEK_PARITY_BOOTSTRAP_N = 1000         # entry-month block-bootstrap resamples
VIVEK_PARITY_PLACEBO_N = 200            # dropout placebos scored with the real pass gate
# The two fairer opponents (scanner/replay_fair.py, 23 Dec 2026): another share of
# the same market bought the SAME day, and the same share bought LATER.
VIVEK_PARITY_FAIR_ALIKE_SHARE = 1 / 3   # "about as jumpy" = this share of that day's names, the nearest
VIVEK_PARITY_FAIR_MIN_NAMES = 5         # fewer other names than this that day: the trade is left out
VIVEK_PARITY_FAIR_LATER_FROM = 3        # "later" starts this many bars after the signal ...
VIVEK_PARITY_FAIR_LATER_STEP = 3        # ... and goes on in steps of this many, to the window above (60 books)
VIVEK_PARITY_MIN_MONTHS = 12            # no band and no P on trades from fewer entry months than this
# NEXT100 #14 (3 Nov 2026): every decision replay also writes a SLIM summary
# (schema 1, documented in scripts/decision_pack.py: the live-rules arm's
# taken trades, each variant's verdict and R/slot-month, the run's commit SHA
# and params) plus its pinned INPUTS (per sampled name: first/last bar, bar
# count, a digest of the close series and one per full calendar year), and
# decision_replay.yml's commit-summary job commits both here. Written only
# when the replay is run with --summary-dir (scanner/replay_summary.py);
# simulation-only, no trade path reads it. A digest is sha1 over the closes
# rounded to _DP decimals, its first _HEX hex chars; the closed years are what
# tell a yfinance re-base from the same tape a week longer.
VIVEK_PARITY_SUMMARY_DIR = "data/research/decision_replay"
VIVEK_PARITY_SUMMARY_SCHEMA = 1
VIVEK_PARITY_INPUT_DIGEST_DP = 6
VIVEK_PARITY_INPUT_DIGEST_HEX = 12
# The FULL-SIZE replay (22 Dec 2026): every name instead of 300 a market, cut
# into pieces that run at the same time on free runners
# (scanner/replay_pieces.py, .github/workflows/full_replay.yml). Read by
# nothing else. {period: {markets asked for: pieces}}. The sum: names x engine
# calls a name x time a call / 4 cores a runner. At the figures the replay's
# header has carried (400 calls a name over 5 years, 55 ms each) the 3,256
# names the 22 Dec run counted are 298 minutes of one runner, so 8 pieces are
# 37 minutes each; 10 years doubles the calls and so the pieces. That run's own
# log measured it five times faster (159 calls a name, 27 ms each): see the
# workflow's header.
VIVEK_PARITY_PIECES = {
    "5y": {"all": 8, "asx": 4, "nasdaq": 4, "crypto": 1},
    "10y": {"all": 16, "asx": 8, "nasdaq": 8, "crypto": 1},
}
VIVEK_PARITY_PIECE_CHOICES = (4, 8, 16)   # what a manual run may ask for instead of the table
# A piece that got prices for a smaller share of the names it asked for is
# called out at the top of the report. Normal is 99-100% on the ASX and NASDAQ
# and 84% in crypto, where some coins trade on no venue a runner can reach
# (22 Dec 2026: 297 of 300, 300 of 300, 168 of 200). The coin line sits well
# under its normal because a piece of 16 holds only 12 or 13 coins: at 0.60 an
# ordinary list would trip it in 15 to 40% of runs, at 0.40 in under 0.5%.
VIVEK_PARITY_PIECE_MIN_PRICED = {"asx": 0.90, "nasdaq": 0.90, "crypto": 0.40}
# No price at all, out of at least this many names of one market, is an outage:
# the piece fails, so that re-running it asks again. Under it the piece may
# simply hold a coin nobody lists, which no re-run can price; it is called out
# as LOW PRICES and the run goes on.
VIVEK_PARITY_PIECE_DEAD_FROM = 5
# The halves table's plain words (scanner/replay_halves.py): the live rules
# "beat random days by more than luck" only with a better average AND both Ps at
# or under this: the share of the random books doing as well (2 of the 20), and
# the same question with each entry month's trades kept together.
VIVEK_PARITY_HALVES_MAX_P = 0.10
# THE FOUR-WAY TEST (23 Dec 2026, the owner's number 21: "Test the other screens").
# PhaseMap, Momentum and Ignition, and one plain rule, against a similar share
# bought the same day and an index fund held the same days (scanner/lens_trial.py
# and its two halves, .github/workflows/lens_trial.yml). SIMULATION ONLY: nothing
# else reads these. Every number here was written down and pushed before a price
# was run: docs/DECISIONS_2026-10-14.md, "the other three screens take the same
# exam", and tests/test_lens_trial_score.py holds the two together. Which shares
# may be bought, the size and the stop limits are the bot's own (VIVEK_BOT_*).
LENS_TRIAL_MARKETS = ("asx", "nasdaq")
LENS_TRIAL_PERIOD = "10y"
LENS_TRIAL_FROM = "2019-01-01"          # the first day a buy counts
LENS_TRIAL_LATE_FROM = "2023-01-01"     # the late years begin; the early years end the day before
LENS_TRIAL_MIN_SESSIONS = 250           # a share needs this many bars before it can be bought at all
LENS_TRIAL_SESSION_SHARE = 0.25         # a day counts as a session when at least this share of the names listed
                                        # then traded: a stray bar on a holiday must not make one
LENS_TRIAL_FUND = {"asx": "STW.AX", "nasdaq": "QQQ"}
LENS_TRIAL_ALIKE_N = 20                 # a similar share = the average of this many nearest ...
LENS_TRIAL_ALIKE_MAX_SHARE = 1 / 3      # ... never more than this share of that day's names ...
LENS_TRIAL_ALIKE_MIN = 10               # ... and with fewer than this the trade is left out
LENS_TRIAL_JUMPY_SESSIONS = 250         # how much a share moves in a day, over this many sessions
LENS_TRIAL_JUMPY_MIN = 200              # ... of which at least this many must have a bar; under it nobody can say
LENS_TRIAL_DOLLAR_SESSIONS = 20         # dollars traded a day, over this many
LENS_TRIAL_STRONGEST_N = 30             # the plain rule: hold this many a market ...
LENS_TRIAL_STRONGEST_FROM = 252         # ... ranked by the change from this many sessions ago ...
LENS_TRIAL_STRONGEST_TO = 21            # ... to this many
LENS_TRIAL_YEAR_SESSIONS = 252          # check 4: "over the past year" is the change over this many sessions
LENS_TRIAL_DAY_LIMIT = 4.0              # a one-day move beyond x4 or 1/4 is a wrong price: counted as that
LENS_TRIAL_WRONG_SESSIONS = 250         # a share with a wrong price this recently is not picked by the plain rule
                                        # and is nobody's similar share
LENS_TRIAL_MIN_MONTHS = 24              # a contestant that held something in fewer months than this in a place is
                                        # too few to judge there: it cannot pass and has no say in the bar
LENS_TRIAL_MIN_ERRORS = 2.5             # a pass leads by at least this many of its own errors ...
LENS_TRIAL_LUCK_SHARE = 0.05            # ... and by more than the luckiest of the twelve gets this often
LENS_TRIAL_LUCK_DRAWS = 10_000
# Printed beside the answer, never judged: a lead is shown with this many of its errors either side; the
# smallest true lead the test would have caught 8 times in 10 is (the bar + CATCH_ERRORS) x its error,
# 0.84 being where 8 in 10 of a bell curve lies; and it is shown again without its best trades.
LENS_TRIAL_RANGE_ERRORS = 2.0
LENS_TRIAL_CATCH_ERRORS = 0.84
LENS_TRIAL_BEST_TRADES = 5
LENS_TRIAL_SEED = 20261223
LENS_TRIAL_BLIND_RUNS = 40              # contestants that pick names blindly, marked before any answer is read
LENS_TRIAL_BLIND_MAX_PASSES = 5         # more of them passing than this = the marking is wrong
# The small end of the ASX (28 Dec 2026; the decision doc, "the small end of the ASX
# takes the same exam"): the same marking on one market, among shares whose 20-session
# average turnover is from the first figure to under the second (the bot's own floor).
LENS_TRIAL_SMALL_MARKETS = ("asx",)
LENS_TRIAL_SMALL_DOLLARS = (50_000, 250_000)
LENS_TRIAL_SMALL_SPECS_HOLD = 40        # Specs with no target hit: out after this many daily prices held
LENS_TRIAL_SMALL_SPECS_STREAK = 5       # a Specs card within this many bars of the last one is the same run of days
# The ASSUMED price steps. Printed beside every small-shares report; charged in ONE place only, the
# section "With one price step charged" of the exams small and early (28 Dec 2026, evening; the
# decision doc, "Specs again, with the price step charged"): report only, no verdict reads it.
LENS_TRIAL_SMALL_TICKS = VIVEK_ASSUMED_TICK_SIZE["asx"]
# ... and there "a sale price is never taken below one step: a share at one step is sold at half
# its price": a sale never gets less than this share of its price.
LENS_TRIAL_SMALL_STEP_FLOOR = 0.5
# 28 Dec 2026, later that day (the decision doc, "the checks on the small-shares pass,
# a lower bar, and one left-field rule"; pushed before any of it was built, and
# tests/test_small_trial_more.py holds every number here to its sentences). Five more
# exams of the same family, each started by its own word in the kick file.
# Which years an exam reads: the first day a buy counts, the first day of its late
# years, the last day of prices, the first day of prices kept (None = all the
# download gives) and what the download is asked for. "late" is the morning's own
# window; "early" is the years before 2019. BOTH have a last day of prices: the law
# gives the later exams "2019 to 2026" ("four lines, on 2019 to 2026", "2019 to 2026
# by month") and calls the morning's own years "eight years and 96 months". The
# morning's prices ended on 24 Dec 2026, so nothing was cut then; a run whose download
# reaches 2027 has every later price cut off before anything is looked for, exactly as
# the years before 2019 end on 31 Dec 2018, and marks the same 96 months.
LENS_TRIAL_SMALL_WINDOWS = {
    "late": {"from": LENS_TRIAL_FROM, "late_from": LENS_TRIAL_LATE_FROM, "to": "2026-12-31", "bars_from": None,
             "period": LENS_TRIAL_PERIOD},
    "early": {"from": "2011-01-01", "late_from": "2015-01-01", "to": "2018-12-31", "bars_from": "2008-01-01",
              "period": "max"},
}
# The kick file's word -> (who sits it, which years). "small" is the morning's exam;
# "bands" cuts its ground in two at LENS_TRIAL_SMALL_SPLIT; "halt" is the one
# left-field rule, back from the halt. No other word runs anything of this family.
LENS_TRIAL_SMALL_EXAMS = {
    "small": ("small", "late"), "early": ("small", "early"),
    "bands": ("bands", "late"), "bands-early": ("bands", "early"),
    "halt": ("halt", "late"), "halt-early": ("halt", "early"),
}
LENS_TRIAL_SMALL_SPLIT = 100_000        # the lower bar: under it the smallest half, from it the larger one
LENS_TRIAL_SMALL_HALT_MIN = 2           # back from the halt: this many sessions in a row without a trade ...
LENS_TRIAL_SMALL_HALT_MAX = 5           # ... up to this many (a week); longer is a rebuild of the company
LENS_TRIAL_SMALL_HALT_CLEAN = LENS_TRIAL_DOLLAR_SESSIONS  # it traded on each of this many sessions before the halt
# Its hold is INSIDER_TRIAL_HOLD (below), the project's one other news rule; a return
# more than LENS_TRIAL_DAY_LIMIT times its last close is a wrong price, as everywhere.
LENS_TRIAL_PIECES = 16
LENS_TRIAL_PIECE_MIN_PRICED = 0.90      # a piece priced under this share of its names opens the report
LENS_TRIAL_PIECE_CHOICES = (8, 16)      # what the button may ask for instead of LENS_TRIAL_PIECES
LENS_TRIAL_PIECE_MAX_FAILED = 0.02      # the screens' own code breaking on more of a piece's shares than
                                        # this is a fault in the code, not in a share: the piece fails
# THE INDEX DIP RULE, PART ONE (29 Dec 2026, his "Yes to all"; the decision record,
# "29 Dec 2026: the wide search, and the three things he said yes to", section D).
# One read-only check of a published rule (Connors, 2008) on SPY over 2008 to 2018,
# years that are in print: it can fail there and can do nothing else
# (scanner/dip_rule.py, scripts/dip_rule_check.py, .github/workflows/dip_rule_check.yml).
# REPORT ONLY: nothing that trades, grades or publishes reads any of these. The
# numbers are the record's own, fixed, no grid; tests/test_dip_rule.py holds each to
# its words there. Part two (forward from 1 Jan 2027) has no code and no number yet.
DIP_RULE_SYMBOL = "SPY"                 # the fund, daily bars adjusted for dividends throughout
DIP_RULE_PERIOD = "max"                 # what the download asks for; everything outside the two days below is cut
DIP_RULE_BARS_FROM = "2007-01-01"       # prices from here, for the averages
DIP_RULE_SIGNALS_FROM = "2008-01-02"    # the first close that may be a signal
DIP_RULE_CUT_OFF = "2018-12-31"         # every bar after this is cut off before anything is looked for
DIP_RULE_TREND_CLOSES = 200             # a signal's close is above the average of this many closes ...
DIP_RULE_RSI_SESSIONS = 2               # ... with Wilder's RSI over this many sessions (indicators.rsi) ...
DIP_RULE_RSI_UNDER = 10                 # ... under this
DIP_RULE_EXIT_CLOSES = 5                # sold at the open after the first close above the average of this many
DIP_RULE_MAX_SESSIONS = 10              # ... or at the open after this many sessions held, whichever is first
DIP_RULE_COST_SIDE = 0.001              # 0.1% a side
DIP_RULE_MOVES = 60                     # the opponent: the same trades moved later by 1 to this many sessions
DIP_RULE_MAX_P = 0.05                   # FAILED when more than this share of the 61 books average at least the real one
DIP_RULE_STAKE_USD = 10_000             # printed beside, never judged: what this much ends as, against the fund held
DIP_RULE_EDGE_DAYS = 10                 # the bars must begin within this many days of BARS_FROM and reach to within
                                        # as many of CUT_OFF, or the download is not the one asked for
# THE SEC DATA CHECK (23 Dec 2026, the owner's number 23 (a): "do both"). Before a
# rule built on US company news sits the four-way exam, one read-only run counts
# whether the SEC's free files are good enough (scripts/sec_data_check.py,
# .github/workflows/sec_data_check.yml). It reads NO price and NO return, and
# nothing that trades, grades or publishes reads any of these. The go / no-go
# lines at the end were written in docs/DECISIONS_2026-10-14.md ("Number 23 (a):
# the data check, and the lines written before it") before the check was run, and
# tests/test_sec_data_check.py holds the two together.
#
# Fair access: one request at a time, never closer together than the gap, a long
# wait after a refusal, and after a few refused files nothing more is asked.
SEC_CHECK_HOSTS = ("www.sec.gov",)      # the only host the declared User-Agent is ever sent to
SEC_CHECK_MIN_GAP_S = 1.0               # seconds between two requests (the SEC allows ten a second)
SEC_CHECK_BACKOFF_S = (20, 90, 300)     # waits before the 2nd, 3rd and 4th try of one file
SEC_CHECK_MAX_REFUSALS = 2              # files refused after every try; then the run asks for nothing more
SEC_CHECK_TIMEOUT_S = 120               # one socket read
SEC_CHECK_ERROR_PAGE_BYTES = 65536      # how much of a refusal page is read, to see whether it is the SEC's
                                        # "undeclared automated tool" page (unpacked first if it came zipped)
SEC_CHECK_UA_MIN_LENGTH = 8             # a User-Agent shorter than this says nothing about who is asking
SEC_CHECK_BIG_DOWNLOAD_MAX_S = 1500     # the filing-history file (well over 1 GB) may take this long, no
                                        # longer, and is asked for ONCE: never a second try, whatever went wrong
SEC_CHECK_BIG_FREE_GB = 4               # ... and is not asked for with less free disk than this
SEC_CHECK_INSIDER_URL = ("https://www.sec.gov/files/structureddata/data/"
                         "insider-transactions-data-sets/{quarter}_form345.zip")
SEC_CHECK_INSIDER_PAGE = ("https://www.sec.gov/data-research/sec-markets-data/"
                          "insider-transactions-data-sets")      # the SEC's own list of those files: read once a
                                        # run, and only when a quarter that is over is not at the address above
SEC_CHECK_FSDS_URL = "https://www.sec.gov/files/dera/data/financial-statement-data-sets/{quarter}.zip"
SEC_CHECK_TICKERS_URL = "https://www.sec.gov/files/company_tickers_exchange.json"
SEC_CHECK_SUBMISSIONS_URL = "https://www.sec.gov/Archives/edgar/daily-index/bulkdata/submissions.zip"
SEC_CHECK_FROM = "2019-01-01"           # signals and 10-Qs count from here: the exam's first buy day
SEC_CHECK_LATE_FROM = "2023-01-01"      # the late years begin, as in the exam
# A. Insiders' purchases, the cluster rule IN DRAFT. The quarter before the first
# counted day is read too, so a signal late in 2018 keeps its quiet period.
SEC_CHECK_INSIDER_FIRST = "2018q4"
SEC_CHECK_RECENT_QUARTERS = 3           # a file this close to today that answers HTTP 404 is "not published
                                        # yet", not a fault. Only a 404 says so: a refusal is still a refusal
SEC_CHECK_OUT_BY_DAYS = 100             # a quarter that ended longer ago than this is never "not published yet":
                                        # its file is missing, and its address may have changed
SEC_CHECK_MAX_MISSING_IN_A_ROW = 3      # this many 404s before any file was read: the address has changed
SEC_CHECK_MAX_FILING_LAG_DAYS = 5       # bought 0 to this many calendar days before the form was filed
SEC_CHECK_YEAR_TYPO_BEFORE = 1990       # a trade dated before this year is a typing slip (counted, not used)
SEC_CHECK_CLUSTER_PEOPLE = 2            # different officers or directors ...
SEC_CHECK_CLUSTER_WINDOW_DAYS = 7       # ... filing on the day or this many calendar days before (5 sessions)
SEC_CHECK_CLUSTER_MIN_USD = 100_000     # ... who together paid at least this
SEC_CHECK_CLUSTER_QUIET_DAYS = 87       # no second signal for a company this many calendar days (60 sessions)
SEC_CHECK_COMMON_WORDS = ("common", "ordinary")
SEC_CHECK_NOT_COMMON_WORDS = ("preferred", "preference", "warrant", "warrants", "option", "options", "unit",
                              "units", "note", "notes", "debenture", "debentures", "convertible", "right",
                              "rights")
# B. Quarterly results, the 10-Q profit jump rule IN DRAFT.
SEC_CHECK_FSDS_EARLY = "2019q3"         # one early quarter ...
SEC_CHECK_FSDS_NEWEST_FLOOR = "2025q2"  # ... and the newest that exists, never older than this. A first
                                        # quarter is passed over: it holds annual reports, few 10-Qs
SEC_CHECK_PERCENTILE = 80               # the cutoff: this percentile of the profit jump over every filer
SEC_CHECK_MAX_JUMP = 1.0                # a jump bigger than the company's assets is taken as an error
SEC_CHECK_10Q_SHARE = 0.75              # three of a company's four reports a year are 10-Qs
# C. Was the news already out? A results press release (form 8-K, item 2.02).
SEC_CHECK_RELEASE_ITEM = "2.02"
SEC_CHECK_RELEASE_WINDOW_DAYS = 45      # looked for this many calendar days before the 10-Q
SEC_CHECK_FRESH_MAX_GAP_DAYS = 1        # filed the same day or the day before: the 10-Q still counts as fresh
# D. The go / no-go lines.
SEC_CHECK_MIN_SIGNALS = 300             # cluster signals on the scanner's NASDAQ names, 2019 to now
SEC_CHECK_MIN_SIGNAL_MONTHS = 24        # calendar months with at least one (the exam's "too few" line)
SEC_CHECK_MIN_RESULT_EVENTS = 3000      # fresh 10-Qs at or above the cutoff, 2019 to now, estimated
SEC_CHECK_MIN_MATCHED = 0.70            # of the list's names, with a 10-Q in the newest quarter read
SEC_CHECK_MIN_CLEAN_PAIR = 0.85         # of all 10-Qs, with this year's and last year's profit in one filing
# THE ASX ANNOUNCEMENTS COUNT (29 Dec 2026, "Yes to all"; the wide search's B).
# Can the ASX's lists of announcement headlines be had at all, and are there
# enough headlines that say guidance or a forecast was raised? A COUNT: NO PRICE
# IS SCORED AND NO RETURN IS WORKED OUT (the one thing read off prices is which
# names trade A$300,000 a day, close x volume). Nothing that trades, grades or
# publishes reads these. The words and the three go lines were written and pushed
# before a single headline was read: docs/DECISIONS_2026-10-14.md, "B. ASX company
# announcements: a count first, with no price in it"; tests/test_asx_announcements_check.py
# holds the two together. scripts/asx_announcements_check.py is the only reader.
ASX_ANN_CHECK_HOSTS = ("www.asx.com.au",)            # the only host ever asked; a redirect elsewhere is refused
ASX_ANN_CHECK_URL = ("https://www.asx.com.au/asx/v2/statistics/announcements.do"
                     "?by=asxCode&asxCode={code}&timeframe=Y&year={year}")
ASX_ANN_CHECK_ACCEPT = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"   # a page, not the csv
ASX_ANN_CHECK_GAP_S = 1.0               # at least this long between two requests, one at a time
ASX_ANN_CHECK_TIMEOUT_S = 30            # one request
ASX_ANN_CHECK_BACKOFF_S = (5, 20)       # waits before the 2 further tries of a page: HTTP 5xx and timeouts only
                                        # (an answer cut off part-way counts as a timeout)
ASX_ANN_CHECK_REFUSALS_STOP = 10        # this many answers in a row that are a refusal (HTTP 403 or 429) or no
                                        # list at all: the whole run stops asking
ASX_ANN_CHECK_MAX_PAGE_BYTES = 8_000_000     # a longer answer is not a list of headlines
ASX_ANN_CHECK_MAX_RUN_MIN = 300         # no new request after this long: the job's own limit is 330 (GitHub's is 360).
                                        # About 470 names x 8 years is 3,800 pages; at 1 s + the answer that is 2 to 4 hours
ASX_ANN_CHECK_PROGRESS_EVERY = 100      # one progress line for this many requests
ASX_ANN_CHECK_RAW_PAGES = 3             # the first pages fetched are kept whole, for whoever must mend the reader
ASX_ANN_CHECK_LOG_RAW_CHARS = 6000      # of the first page of each kind, shown in the log from its first table on
ASX_ANN_CHECK_MAX_UNREAD_ROW_SHARE = 0.02    # a list with more of its rows unread than this is not readable
ASX_ANN_CHECK_EMPTY_WORDS = ("no announcements", "no results found", "no records found")   # a page with no
                                        # table that says one of these (small letters) is a list with no rows
ASX_ANN_CHECK_MARK_SHARE = (0.01, 0.90)      # over the probe's rows, the share carrying the price-sensitive mark
                                             # must sit in here, or the mark is not being read (never guessed)
# The probe: twenty names fixed BEFORE the first request, each with the year it
# listed (from memory of the ASX's own listing dates, 29 Dec 2026; this machine
# cannot reach the ASX to check them, and the code of each has not changed since).
ASX_ANN_CHECK_PROBE_OLD = (             # ten listed before 2015
    ("BHP", 1885), ("CBA", 1991), ("CSL", 1994), ("WES", 1984), ("WOW", 1993),
    ("TLS", 1997), ("QAN", 1995), ("COH", 1995), ("JBH", 2003), ("REA", 1999))
ASX_ANN_CHECK_PROBE_NEW = (             # ten listed since 2020
    ("ABB", 2020), ("NXL", 2020), ("DBI", 2020), ("TUA", 2020), ("MGH", 2020),
    ("PXA", 2021), ("JDO", 2021), ("GQG", 2021), ("VNT", 2021), ("SDR", 2021))
ASX_ANN_CHECK_PROBE_YEARS = (2016, 2020, 2025)
ASX_ANN_CHECK_PROBE_MIN_NAMES = 18      # GO LINE 1: of the twenty, a readable list for every year asked
# Two years that MUST be empty, asked with the probe: neither had listed by 2016. Both must read as an
# empty list, or the reader does not know what an empty year looks like and the run stops at the probe
# (COULD NOT CHECK). They do not count toward the 18 of 20.
ASX_ANN_CHECK_PROBE_EMPTY = (("PXA", 2016), ("JDO", 2016))
# Whose headlines: today's names at this turnover, funds and trusts out.
ASX_ANN_CHECK_TURNOVER_SESSIONS = 20
ASX_ANN_CHECK_MIN_TURNOVER = 300_000.0  # A$ a day, the average of close x volume
ASX_ANN_CHECK_PRICE_PERIOD = "3mo"      # enough daily bars for the 20 sessions, and no more
ASX_ANN_CHECK_MIN_PRICED_SHARE = 0.75   # under this share of the list priced, the names cannot be chosen
ASX_ANN_CHECK_YEARS = (2019, 2020, 2021, 2022, 2023, 2024, 2025, 2026)
ASX_ANN_CHECK_MIN_COVERAGE = 0.95       # GO LINE 2: in each year, of the names, a readable list
ASX_ANN_CHECK_FROM = "2019-01-01"       # events count from here to the day of the run
ASX_ANN_CHECK_MIN_EVENTS = 600          # GO LINE 3 ...
ASX_ANN_CHECK_MIN_MONTHS = 60           # ... in this many different calendar months
ASX_ANN_CHECK_QUIET_DAYS = 60           # one event a company: a second inside this many days is not counted
# THE WORDS, FROZEN. Each is matched as a whole word, capitals ignored.
ASX_ANN_CHECK_WORDS_A = ("upgrade", "upgrades", "upgraded", "raises", "raised", "lifts", "lifted",
                         "increases", "increased")
ASX_ANN_CHECK_WORDS_B = ("guidance", "earnings", "profit", "forecast", "outlook", "EBITDA", "NPAT")
ASX_ANN_CHECK_WORDS_NOT = ("downgrade", "resource", "reserve", "rating", "facility", "placement", "offer",
                           "buy-back", "buyback")
ASX_ANN_CHECK_NOT_STARTING = ("Appendix 4D", "Appendix 4E", "Half Year", "Half-Year", "Full Year",
                              "Preliminary Final", "Annual Report")
# Description only: these counts can start nothing.
ASX_ANN_CHECK_DESCRIBE = ("guidance", "trading update", "market update", "outlook")
# THE INSIDER RULE'S EXAM (24 Dec 2026, number 23 (a)). Buy a US share after two
# or more of its company's bosses reported buying it, and hold it for a month:
# does that beat a similar share bought the same day, and an index fund?
# SIMULATION ONLY: nothing that trades, grades or publishes reads these. Every
# number was written down and pushed before the rule met a price:
# docs/DECISIONS_2026-10-14.md, "the insider rule takes the same exam";
# tests/test_insider_trial.py holds the two together. Everything the rule shares
# with the exam of 23 December is LENS_TRIAL_* above; which lines of a form are
# a purchase at all is SEC_CHECK_* (the words of a title, the days to the filing).
INSIDER_TRIAL_BUYERS = 2                # different buyers (forms that share a filer are one) ...
INSIDER_TRIAL_USD = 100_000             # ... who together paid at least this ...
INSIDER_TRIAL_BEFORE_SESSIONS = 5       # ... on forms of one session and of this many before it
INSIDER_TRIAL_QUIET_SESSIONS = 60       # no second signal for a company in this many sessions after one
INSIDER_TRIAL_HOLD = 21                 # sold at the first open after this many daily prices
INSIDER_TRIAL_PRICE_AWAY = 0.20         # a purchase this far from the close people saw that day is no purchase
INSIDER_TRIAL_PRICE_DAYS = 5            # no price that day: the last close in this many calendar days before
INSIDER_TRIAL_TO = "2026-09-30"         # the last filing day that counts: where the SEC's newest file ends
INSIDER_TRIAL_FUND = {"scanner": "QQQ", "us": "SPY"}    # the two lists, each with its index fund
INSIDER_TRIAL_OLD_LINES = 12            # the lines of 23 December that share the bar with these two
INSIDER_TRIAL_BLIND_RUNS = 200          # half with names from all the shares, half from the 20 most like the real one
INSIDER_TRIAL_BLIND_MAX_PASSES = 8      # more of them passing than this on either list = the marking is wrong
INSIDER_TRIAL_BLIND_MAX_LEAN = 0.5      # ... and so it is when their average lead is this many errors from zero
# Printed beside the answer, never judged.
INSIDER_TRIAL_OTHER_HOLDS = (60, 120)
INSIDER_TRIAL_SMALL_SECOND_USD = 10_000 # signals with fewer than two buyers who paid this much are counted
# Not in the pass mark: they can only stop a run whose lists came back cut short, never change an answer.
INSIDER_TRIAL_LISTED_MIN = {"nasdaq": 2_000, "other": 1_200}    # shares in each of Nasdaq Trader's two files
INSIDER_TRIAL_MATCHED_MIN = 0.50        # of the long list's names, with a company number in the SEC's ticker file
#  • STALE PROBE (owner ask, 2026-07-29: "no rotation rule. maybe a PROBE that
#    position has been open for 2 weeks with minimal movement for me then to
#    manually make a decision"). REPORT-ONLY — it closes nothing, changes
#    nothing, takes nothing; it pings so the OWNER decides. It fills the gap
#    the two automatic rules leave: MAX_HOLD_DAYS (28) auto-closes pre-TP1
#    stalls but says nothing at the half-way mark, and runners past TP1 are
#    exempt from it FOREVER — a +0.1R runner can squat a scarce slot for
#    months with nothing ever asking whether it should. "Minimal movement" is
#    |unreal_r| below the threshold; a row further red than that is the stop's
#    business, not this probe's. Re-pings while still stale every REPEAT days;
#    a row that starts moving drops its stamp, so a LATER re-stall is a fresh
#    episode. 0 days = probe off.
VIVEK_BOT_STALE_PROBE_DAYS       = 14
VIVEK_BOT_STALE_PROBE_MAX_ABS_R  = 0.5
VIVEK_BOT_STALE_PROBE_REPEAT_DAYS = 7
VIVEK_BOT_STALE_PROBE_PUSH       = True
#  • MAX_DATA_AGE_DAYS (2026-07-20): rows built from the last-good frame cache
#    carry data_age_days > 0 when Yahoo dropped the ticker this run. A trigger
#    "armed" on multi-day-old data is fiction — the real market has moved —
#    so the bot skips rows older than this. 0 = off. The scan still DISPLAYS
#    stale rows (age-badged); this gates the bot's entries only.
VIVEK_BOT_MAX_DATA_AGE_DAYS = 3
#  • MAX_MARK_AGE_H (2026-09-28, owner: "Fix it"): the last-good frame cache
#    back-fills a ticker the source skipped this run, and until now the bot
#    MANAGED held positions off that frame's last close as if it were live:
#    stops and time stops tested, mae/mfe and the loss guard updated, and
#    `unpriced_runs` reset to 0 -- so a coin a venue skipped for days froze at
#    its old price with nothing counting the freeze. Now `merge_with_cache`
#    stamps every fresh frame with its fetch time and tags a reused one, and a
#    held position whose frame was fetched more than this many hours ago is
#    UNPRICED for the run: not marked, no stop/target/time-stop test, counted
#    by `unpriced_runs` (a log line at 3/10/30, and the watchdog's
#    `unpriced_<market>` from 3), and the loss guard values it at
#    its own stop (fail closed, TOP100 #15). 2h tolerates ONE missed fetch
#    after an on-time run (crypto runs hourly, stock scans ~every 45-60 min),
#    and no more: a coin missing after a dropped-schedule gap, or a stock
#    reusing yesterday's frame at the open, is unpriced. A reused frame with no
#    fetch stamp (a cache written before this) counts as too old. NEW ENTRIES
#    are stricter -- a fill needs a price fetched THIS run, because a skipped
#    fill is simply re-tried next run while a stale fill books a price nobody
#    traded at. 0 = off (reused frames price everything, the old behaviour).
VIVEK_BOT_MAX_MARK_AGE_H = 2.0
# Earnings gap-avoidance (best-effort, fail-open): skip NEW entries when the
# name reports within the buffer. Gapping through a stop is the one tail the
# stop can't manage. Lookup is one yfinance call per candidate FILL (a handful
# per run, not the universe) and any lookup failure lets the trade through.
VIVEK_BOT_EARNINGS_BUFFER_DAYS = 3
VIVEK_BOT_EARNINGS_MARKETS     = ("nasdaq",)   # ASX earnings data on yfinance is too patchy to trust
# Capacity release (REFINE200 #6): decide() reserves a slot / notional / sector
# place for every plan it returns, and a plan the FILL then refuses (stale
# frame, no price, earnings, don't-chase, stop too wide at the fill) used to
# hold that place empty for the run. The runner re-asks decide() over the rows
# it has not refused, against the book as filled -- same rows, order and caps
# -- at most this many extra times per run, and only when a cap turned a row
# away. 0 = off (the old single pass).
VIVEK_BOT_REFILL_PASSES = 2
# Crypto correlation: coins have no GICS sector, so the per-sector cap never
# bound them — 4 alts are usually ONE beta-to-BTC bet. Synthetic sectors:
# majors below get "crypto-major", everything else "crypto-alt", then the
# normal VIVEK_BOT_MAX_PER_SECTOR cap applies.
VIVEK_BOT_CRYPTO_MAJORS  = ("BTC", "ETH")
# Correlation control: cap open positions per GICS sector per market so the book
# can't quietly become one macro bet (a book of ASX materials names is one
# iron-ore trade). 6 since 2026-09-27 (was 3; owner, 2026-09-27): he kept the
# DOLLARS, not the count -- 6 x $2,500 = 3 x $5,000 = $15,000 of one sector per
# market. Empty/unknown stock sectors are exempt (crypto is bucketed above).
# 0 = off.
VIVEK_BOT_MAX_PER_SECTOR = 6
# THE SECTOR BUCKETS ARE THE 11 GICS SECTORS (#13 / #143, hc4-2). The ASX
# universe labels a name by its GICS INDUSTRY GROUP (27 labels: Banks,
# Insurance and Financial Services are one sector split three ways), NASDAQ by
# Yahoo's sector names ("Financial Services", "Healthcare"), so the cap above
# meant different things in each market. Every known label maps to its GICS
# sector here (lower-case keys, as the cap compares); "not applic" and "class
# pend" carry no operating sector and map to blank, which the cap exempts (the
# bot's fund test still reads the RAW label, so a "Not Applic" ETF stays
# excluded). A label missing from the table is kept as it is. Published in
# bot_rules.json so the deck's SECTOR n/6 marker buckets the same way.
VIVEK_BOT_SECTOR_GICS = {
    # ASX GICS industry groups
    "energy": "energy",
    "materials": "materials",
    "capital goods": "industrials",
    "commercial & professional services": "industrials",
    "transportation": "industrials",
    "automobiles & components": "consumer discretionary",
    "consumer durables & apparel": "consumer discretionary",
    "consumer services": "consumer discretionary",
    "consumer discretionary distribution & retail": "consumer discretionary",
    "retailing": "consumer discretionary",
    "consumer staples distribution & retail": "consumer staples",
    "food & staples retailing": "consumer staples",
    "food, beverage & tobacco": "consumer staples",
    "household & personal products": "consumer staples",
    "health care equipment & services": "health care",
    "pharmaceuticals, biotechnology & life sciences": "health care",
    "banks": "financials",
    "financial services": "financials",
    "diversified financials": "financials",
    "insurance": "financials",
    "software & services": "information technology",
    "technology hardware & equipment": "information technology",
    "semiconductors & semiconductor equipment": "information technology",
    "telecommunication services": "communication services",
    "media & entertainment": "communication services",
    "utilities": "utilities",
    "equity real estate investment trusts (reits)": "real estate",
    "real estate management & development": "real estate",
    "not applic": "",
    "class pend": "",
    # Yahoo sector names (NASDAQ, and the cache's fallback for ASX names)
    "basic materials": "materials",
    "industrials": "industrials",
    "consumer cyclical": "consumer discretionary",
    "consumer defensive": "consumer staples",
    "healthcare": "health care",
    "technology": "information technology",
    "communication services": "communication services",
    "real estate": "real estate",
}

# HORIZON (sector breadth) and REGIME (relative strength) were REMOVED ENTIRELY
# on 2026-09-20 (owner: "get rid of it entirely, rip out the guts of it"). The
# SECTOR_BREADTH_* / REGIME_* blocks that lived here are gone with the engines;
# the bot's per-sector correlation cap above is unrelated and stays.

# Push a digest of the bot's opens/closes through alert_dispatch each run.
# OFF by default: the scan workflow exports SMTP creds, and alert_dispatch fires
# EVERY configured channel — enabling this without wanting it means an email per
# bot trade event (hourly-ish in session).
VIVEK_BOT_NOTIFY_TRADES = False
# Daily-loss guardrail (per market). Once today's realised + open-unrealised P&L
# falls to -this% of equity, the runner HALTS new entries for the rest of the
# session (it still manages/closes open positions). In a future live phase this
# is also where a flatten would fire; in paper it just stops adding risk.
VIVEK_BOT_MAX_DAILY_LOSS_PCT = 3.0
# Weekly circuit breaker (per market): the daily guard resets at midnight, so
# five max-loss days in a row were previously allowed. Once realised P&L over
# the trailing 7 calendar days + open unrealised falls to -this% of equity,
# new entries halt until the window rolls off. 0 = off.
VIVEK_BOT_MAX_WEEKLY_LOSS_PCT = 6.0
# ...and "trailing 7 calendar days" means [day-6 .. day], today included
# (vivek_guard.week_pnl; it was day-7, an 8-day window, until 2026-10-14 --
# REFINE200 #18). The definition the weekly limit is written against, not a
# dial: vivek_run._DAY_MARK_KEEP (9) must keep covering it.
VIVEK_BOT_WEEKLY_WINDOW_DAYS = 7
# REVIEW threshold (2026-07-28, owner's instruction; 15.0 -> 7.5 with the
# notional on 2026-09-27, owner). NOT a gate — nothing is ever skipped for
# crossing it. When a plan the bot has already decided to take would risk this %
# or more of the daily loss guard above, the ticket carries a `review` flag so
# the owner can decide whether to let the bot take it or take it himself, sized
# his own way. The two numbers it sits between: the hard MAX_STOP_PCT gate caps
# any new position at 25% x $2,500 = $625 of risk, which is 13.9% of the $4,500
# guard, so a threshold at or above ~14 could never fire; a typical A+ plan
# runs a 5-12% stop, i.e. $125-$300, i.e. 3-7% of the guard. 7.5 is $337.50 =
# a 13.5% stop on $2,500 -- the SAME stop width 15.0 flagged on $5,000 ($675),
# so what gets flagged did not move. Left at 15.0 beside $2,500 it would have
# needed a 27% stop, which the 25% gate never admits: dead code. 0 = off.
VIVEK_BOT_REVIEW_DAILY_LOSS_PCT = 7.5

# Push the review flag through the NOTICE tier when a flagged position is opened
# (`vivek_run._notify_reviews`). ON, unlike VIVEK_BOT_NOTIFY_TRADES next to it,
# and the difference is the point: that one digests EVERY open and close through
# alert_dispatch, which fires every configured channel including email, so it is
# off to avoid emailing routine trades. This one fires only on the flagged
# minority, at NOTICE. A flag nobody sees on the day is not a
# flag -- the whole instruction was so the owner could decide before the trade
# has moved. Set False to keep the flag on the row and the page but stop the
# push.
VIVEK_BOT_REVIEW_PUSH = True

# ── Autonomous runner (scanner/broker/vivek_run.py) — Phase 1-2: dry-run + paper
# book. NO live execution is wired yet. Live trading requires, all together:
# VIVEK_BOT_ENABLED + per-market MODE "live" + VIVEK_LIVE_CONFIRMED + a real
# broker (only crypto/Bybit exists) + BYBIT_TESTNET=false. Until then the runner
# only ever builds a paper book.
VIVEK_BOT_ENABLED        = True    # master switch — runner maintains the PAPER book each scan
VIVEK_BOT_DRY_RUN        = False   # False = write the paper book so trades persist + show in the journal
                                   #   (paper only — places NO real order; live needs MODE=live +
                                   #    VIVEK_LIVE_CONFIRMED + a wired broker, none of which exist yet)
VIVEK_BOT_MODE           = {"asx": "paper", "nasdaq": "paper", "crypto": "paper"}  # "live" not wired yet
# Equity does NOT compound by deliberate decision (2026-07-16): realised P&L is
# never fed back into sizing, so per-trade figures stay comparable across the
# whole forward test — the point of the paper phase is measuring edge, not
# growth. Revisit when the book goes live (real accounts compound whether you
# like it or not). Values are in the market's quote currency (A$ ASX, US$ else).
#
# RAISED 10,000 -> 150,000 on 2026-07-28 with the fixed-notional switch. Since
# sizing is now VIVEK_BOT_POSITION_NOTIONAL, this number no longer sets position
# size at all — its ONE remaining job is scaling the loss guards, which are
# equity x pct (vivek_guard.check, kill_switch). Leaving it at 10,000 beside a
# $150,000 book would have made the 3% daily stop $300 — less than a single
# ordinary 1R loss — and the bot would have sat halted. At 150,000 the guard
# keeps roughly the same headroom in R that it had before: $4,500/day against a
# typical $250–$500 loss is ~9–18R, versus $300 against $35 (8.6R) before.
# UNCHANGED on 2026-09-27 when the notional halved to $2,500: the book is still
# $150,000 of exposure, so the guards stay $4,500/day and $9,000/week; per trade
# the headroom doubled (a typical $125–$250 loss is ~18–36R of the daily guard).
VIVEK_BOT_ACCOUNT_EQUITY = 150_000  # book size; scales the loss guards, NOT position size
VIVEK_LIVE_CONFIRMED     = False   # extra hard lock for any future live order

# WHICH BROKER ACTUALLY HOLDS EACH MARKET'S POSITIONS (2026-07-28).
# kill_switch.run_standalone checks the bot book PER MARKET — three separate
# limits, three separate verdicts — but a broker flatten is ACCOUNT-WIDE:
# bybit_client.close_all_positions() reduce-only-closes every position on the
# account and cancel_all_orders() kills every resting order. Without this map an
# ASX paper-book breach called cancel-all + close-all on Bybit, i.e. liquidated
# a live crypto book that was inside its own limit, in response to a loss that
# happened somewhere Bybit cannot see. Losing money on the ASX is not a reason
# to sell your crypto.
#
#   ()          — no broker holds this market. A breach still alerts, logs and
#                 counts as triggered; it just does not reach for an account
#                 that holds none of the positions that lost the money.
#   ("bybit",)  — flatten via bybit_client, and ONLY if BYBIT_API_KEY is set.
#   ("alpaca",) — flatten via alpaca_client, and ONLY if ALPACA_API_KEY is set.
#
# A market MISSING from this dict falls back to the legacy try-Bybit-then-Alpaca
# flatten and logs a WARNING. That default is deliberately the over-protective
# one: a new market added without a line here is noisy, never quietly unguarded.
VIVEK_KILL_SWITCH_BROKERS = {
    "asx":    (),             # paper only — IBKR is not built
    "nasdaq": ("alpaca",),    # legacy Alpaca path
    "crypto": ("bybit",),     # Bybit USDT perps
}


# ---------------------------------------------------------------------------
# MOVERS — biggest winners/losers on the NEWS page, split by company size so
# you can read big-money rotation (mega) AND discovery (small caps) separately.
# ---------------------------------------------------------------------------
MOVER_PER_TIER = 5            # up to this many MEGA + this many SMALL per side
MOVER_MEGA_CAP_USD = 10e9     # market cap >= 10B counts as a "mega" company. Compared
                              # with marketcaps' cache in the market's OWN currency, so
                              # despite the name the ASX line is A$10B (~US$7B).
# Fallback when a name's market cap isn't cached: tier by 20-day average dollar
# volume (mega names trade vastly more $ than small caps). Per-market floors.
MOVER_MEGA_DVOL = {"asx": 30_000_000, "us": 300_000_000}
# The session the movers are ranked on: the newest bar date that at least this
# share of the liquid names have. Low, because an hour into the ASX day most
# names have no bar yet; not zero, so one name with a stray date cannot be it.
MOVER_SESSION_MIN_SHARE = 0.05

# ---------------------------------------------------------------------------
# SCALP — intraday scanner (1h bars, cross-asset)
# ---------------------------------------------------------------------------
SCALP_BROKERAGE_EACH_WAY = 20   # per-leg brokerage (CFD style)
SCALP_POSITION_SIZE = 1_000     # margin per trade
SCALP_LEVERAGE = 5              # 5× leverage → $5,000 notional per trade
SCALP_MAX_TRADES_PER_DAY = 5    # max A-grade alerts shown per scan
SCALP_MAX_DAILY_LOSS = 500      # daily stop-loss limit (for display)
# Pessimistic fill model: slippage applied on top of brokerage (one-way, as fraction of price).
# Captures the gap between the last 1h close (scan price) and the next bar open.
SCALP_FILL_SLIPPAGE_PCT = 0.0003  # 0.03% one-way — $1.50 on a $5,000 notional trade

# Trading-day boundary. Daily trade count / loss limit reset at calendar-day
# rollover in AEST (Australia/Sydney). Midnight AEST = 14:00 UTC standard /
# 13:00 UTC daylight — falls in the quiet window before the Sydney open (23:00 UTC).
SCALP_DAY_TZ = "Australia/Sydney"
SCALP_DAY_ANCHOR_UTC = 8  # kept for backward-compat; ignored when SCALP_DAY_TZ is set

# Portfolio risk — correlation caps. Highly-correlated instruments (e.g. Gold +
# Silver + Gold ETFs + a gold miner) are ONE bet, not five. Cap how many open
# scalp positions may share a correlation group at once. Symbols not listed fall
# back to a "<asset_type>:<sector>" bucket built from the universe CSV.
SCALP_MAX_PER_GROUP = 2
SCALP_CORRELATION_GROUPS = {
    # Precious metals — futures, ETFs and a gold miner all move together
    "GOLD": "metals", "SILVER": "metals", "GLD": "metals", "SLV": "metals", "NST": "metals",
    # Energy complex — crude/gas futures + energy producers
    "OIL": "energy", "BRENT": "energy", "NATGAS": "energy",
    "WDS": "energy", "STO": "energy", "ORG": "energy",
    # Base metals / diversified miners (iron ore tracks the broad materials bid)
    "COPPER": "materials_au", "BHP": "materials_au", "RIO": "materials_au", "FMG": "materials_au",
    # Soft commodities
    "WHEAT": "ags", "COFFEE": "ags",
    # Australian banks / financials
    "CBA": "au_financials", "NAB": "au_financials", "WBC": "au_financials",
    "ANZ": "au_financials", "MQG": "au_financials", "QBE": "au_financials", "SUN": "au_financials",
    # US mega-cap tech & semis (incl. index ETFs — one big beta bet)
    "AAPL": "us_tech", "MSFT": "us_tech", "NVDA": "us_tech", "META": "us_tech",
    "GOOGL": "us_tech", "AMZN": "us_tech", "TSLA": "us_tech", "AMD": "us_tech",
    "AVGO": "us_tech", "NFLX": "us_tech", "PLTR": "us_tech", "CRM": "us_tech",
    "ORCL": "us_tech", "ADBE": "us_tech", "MU": "us_tech", "QCOM": "us_tech",
    "SPY": "us_tech", "QQQ": "us_tech",
    # US index futures (NAS100 = NQ, US30 = YM). They ARE broad US-equity beta —
    # grouped with us_tech so NAS100 + QQQ + a megacap can't stack as one giant bet.
    "NAS100": "us_tech", "US30": "us_tech",
}

# ---------------------------------------------------------------------------
# Phase 5: Risk Management — portfolio-level limits
# ---------------------------------------------------------------------------

# NOT ENFORCED (REFINE200 #121): no trade path reads either of these two; the
# browser risk engine that mirrored them went 2026-09-17. bot_rules.json
# publishes them under "not_enforced", never as rules. Enforcing = owner call.
PORTFOLIO_HEAT_LIMIT      = 0.07    # max 7% of account at risk at any time across all open positions

# Phase 5: Circuit Breakers
CONSEC_LOSS_PAUSE         = 3       # pause after 3 consecutive losing trades


# ---------------------------------------------------------------------------
# Alert routing (scanner/broker/alert_router.py, alert_dispatch.py)
# ---------------------------------------------------------------------------

# Map event_type → severity level (CRITICAL / WARNING / NOTICE / INFO).
# EVERY key here has an emitter (tests/test_alert_blackout.py fails on an
# orphan): the scalp-era types with none -- daily_loss, order_failed,
# order_rejected, circuit_breaker, daily_report, weekly_report, health,
# orphan_position, info -- were dropped 2026-10-14 (REFINE200 #90). An unknown
# type still routes as WARNING (alert_router.get_severity).
ALERT_SEVERITY = {
    "kill_switch":     "CRITICAL",
    "scan_error":      "CRITICAL",
    "order_placed":    "INFO",
    "anomaly":         "WARNING",
    # A position was opened carrying a review flag (2026-07-28, owner: "Flag
    # this in the future so i can verify whether claude or I should take the
    # position or not"). NOTICE, because the trade passed every rule and was
    # taken correctly, so nothing is broken -- but it is heavy
    # enough that the owner may want it as HIS position rather than the bot's,
    # and that decision has a shelf life measured in hours.
    "trade_review":    "NOTICE",
    # A position has sat ≥2 weeks with minimal movement (2026-07-29, owner:
    # "maybe a PROBE ... for me then to manually make a decision"). Same tier
    # as its siblings for the same reason: nothing is broken, a decision is
    # due — and it is explicitly the owner's, the probe takes none itself.
    "stale_position":  "NOTICE",
    # A market's scan came back EMPTY N runs in a row (2026-07-29, owner said
    # yes to the build after the 2026-07-29 outage: Yahoo throttled every ASX
    # scan of the morning session and the "no data - keeping existing JSON"
    # exit is deliberately GREEN, so nothing said the dashboard had quietly
    # stopped updating). One dry run is weather; several in a row is an
    # outage. NOTICE, not WARNING: the pipeline is healthy, the DATA SOURCE
    # is refusing, and the fix (wait / press SCAN later) is the owner's.
    "scan_dry":        "NOTICE",
    # The paper book's daily/weekly loss guard tripped and new entries are
    # halted for the session (2026-07-28, scanner/broker/vivek_run). CRITICAL
    # beside `kill_switch` because it is the same kind of event: a real risk
    # limit was hit and the system has changed what it will do. It used to
    # fire through alert_dispatch.send directly, which meant no severity at all.
    "vivek_guard":     "CRITICAL",
}

# Telegram mute (2026-07 scalp era; kept OFF in REFINE200, 2026-10-14). This
# flag is a deliberate mute set when the scalp bot was paused ("flip back to
# True when the bot is ready to go live again"). REFINE200 #127 found it acts
# as a hidden second off-switch: setting the TELEGRAM_* secrets alone delivers
# nothing. Flipping it would start pushing CRITICAL/WARNING alerts to whatever
# chat the secrets name, so that is left to the owner. What changed instead:
# the watchdog's self-test and alert summary now NAME this mute as the reason
# Telegram did not deliver (watchdog.channel_problem), so it is no longer hidden.
TELEGRAM_ENABLED = False

# Map severity → alert channels (telegram / email / ntfy; discord REMOVED
# 2026-08-27 by owner ruling — "get rid of the discord aspect, I will work on
# implementing something new in the future". The router, tiers and rate
# limits all stay: a channel plugs in here by adding its name to the tiers
# below and a sender to alert_dispatch. telegram is muted and email has no
# SMTP secrets, and "ntfy" (the phone push, 2026-12-22, below) is INERT until
# the owner sets the NTFY_TOPIC secret, so until then delivery is the router's
# "NOBODY WAS TOLD" log line plus GitHub's own red-run emails.)
ALERT_CHANNELS = {
    "CRITICAL": ["telegram", "email", "ntfy"],
    "WARNING":  ["telegram"],
    "INFO":     [],  # log only — no push notification for routine events
    # NOTICE was Discord-only by the 2026-07-28 ruling (market observations,
    # nothing broken). With that channel removed it pushes nowhere; the
    # events are still computed, logged and deduped by their owners, so the
    # future channel inherits them by adding itself to this list.
    "NOTICE":   [],
    # NOT a severity: the watchdog's all-clear for a CRITICAL finding
    # ("... recovered"). The recovery notice has always gone down the WARNING
    # tier, whose channels hear every finding. A channel that hears CRITICAL
    # ONLY is listed here instead and is sent the all-clear for exactly the
    # findings it was told about, never for a WARNING it never carried. A
    # channel belongs to this list or to the WARNING tier, never both (it
    # would get two notices) -- tests/test_ntfy_channel.py holds that.
    "CRITICAL_RECOVERY": ["ntfy"],
}

# ── Phone push: ntfy (2026-12-22, game plan phase 2: "a failure reaches your
# phone in minutes") ──────────────────────────────────────────────────────────
# OFF UNTIL THE OWNER SETS A SECRET. alert_dispatch._ntfy publishes to the
# topic named by the NTFY_TOPIC secret on the server named by NTFY_SERVER
# (optional; the default below). No NTFY_TOPIC = no request is ever made and
# everything behaves as it did before the channel existed. The topic name is
# the only thing protecting the feed (anyone who knows it can read and post),
# so it is a secret: it is never logged, and it travels in the request body,
# never in a URL.
NTFY_DEFAULT_SERVER = "https://ntfy.sh"
NTFY_TIMEOUT_S = 10
# ntfy's own scale, 1 (min) .. 5 (max: long vibration, pops over the screen);
# its default, an ordinary notification, is 3, and that is what a tier not
# listed here gets. A CRITICAL is 5 the first time it reaches the phone. Its
# 6-hourly reminders, its weekly repeats and the all-clear are ordinary: the
# phone should shout once per problem, not every six hours through a weekend.
# (A loss-guard halt rings twice: the scan that halted says so itself through
# the router, once a day per kind, and the watchdog's alert follows minutes
# later. The second is the one the reminders and the all-clear belong to.)
NTFY_PRIORITY = {"CRITICAL": 5, "CRITICAL_REMINDER": 3, "CRITICAL_RECOVERY": 3}
# ntfy turns a message over 4,096 bytes into a file attachment and refuses a
# JSON body over twice that, so a long batch is cut here with a note saying
# so. The title is one line of the notification.
NTFY_MAX_MESSAGE_BYTES = 3000
NTFY_MAX_TITLE_CHARS = 120

# Per-event-type rate limit in seconds (0 = no limit; prevents alert storms)
ALERT_RATE_LIMITS = {
    "kill_switch":     0,        # always send — life-safety critical
    "scan_error":      0,        # always send
    "order_placed":    300,      # max 1 per 5 min
    "anomaly":         1800,     # max 1 per 30 min (prevents storm on recurring anomaly)
    # 0 = the router never suppresses this one (per-EVENT-TYPE limits would let
    # the first market to fire silence the second — scan.yml runs the markets
    # sequentially inside a single job). Plus a sharper reason: this fires only
    # when a flagged position was actually OPENED, which is inherently one-shot
    # -- a position is opened once and never again -- so there is no storm to
    # limit. What a limit WOULD do is silently drop the second flagged open of a
    # sequential multi-market run, i.e. lose a decision the owner asked to be
    # given. Missing one of these is the failure mode; repeating one is not.
    "trade_review":    0,
    # 0 — the probe owns its dedupe (per-position stale_pinged stamp in the
    # book, REPEAT_DAYS between reminders); a per-EVENT-TYPE limit here would
    # drop the second market's stale list in a sequential full cycle.
    "stale_position":  0,
    # 0 — same per-EVENT-TYPE reason as its neighbours (a full cycle scans
    # three markets sequentially in one job; a limit would drop the second
    # market's outage), and the dedupe is structural anyway: the counter in
    # data/scan_health.json fires only at EXACTLY the threshold, once per
    # outage episode, and resets on the first successful publish.
    "scan_dry":        0,
    # 0 for the third time, for the third variation of the same reason: the
    # limit is per EVENT TYPE and the markets run sequentially inside one job,
    # so any nonzero value here could only ever drop the SECOND market's breach.
    # vivek_run owns the dedupe instead, keyed on day + breach kind and stored
    # in the per-market book — tighter than a global timer everywhere it
    # differs, and it cannot disagree with itself about what day it is because
    # the same commit writes both.
    "vivek_guard":     0,
    "DEFAULT":         300,
}

# ── Mark-sanity guard (2026-07-21, Phase 6 P1 — vivek_run + kill_switch) ─────
# Reject a position mark whose one-interval move vs the LAST ACCEPTED mark
# exceeds this fraction: splits (auto_adjust rewrites the price basis while
# stored entry/stop stay in the old one) and vendor bad prints would otherwise
# book fake catastrophic exits into the only track record. Alert fires on the
# 2nd consecutive suspect run; the price is ACCEPTED on the Nth so a real
# crash is delayed at most (N-1) runs, never ignored. Crypto gets more head-
# room (real 40%+ days happen).
VIVEK_MARK_SANITY_PCT = {"asx": 0.35, "nasdaq": 0.35, "crypto": 0.60}
VIVEK_MARK_SANITY_ACCEPT_RUNS = 3
# SPLITS (REFINE200 #8). When a suspect price is accepted on that Nth run,
# vivek_run first asks whether the vendor REWROTE the price history by a clean
# split ratio: the frame's close for the session of the last accepted mark is
# compared with that mark. A split (auto_adjust back-adjusts the whole series)
# puts the two a clean ratio apart; a crash leaves history alone, so they agree
# (ratio ~1). On a match the position is restated into the new basis (prices
# / ratio, units x ratio, R and notional unchanged) instead of being stopped
# out against a stop in the old basis. Ratio = old price / new price (2 = a
# 2-for-1 split, 1/10 = a 1-for-10 consolidation); only moves past the sanity
# band above are ever challenged, so a 3-for-2 split (-33%) never reaches this.
VIVEK_SPLIT_RATIOS = (2, 3, 4, 5, 8, 10, 15, 20, 25, 50, 100, 3 / 2,
                      1 / 2, 1 / 3, 1 / 4, 1 / 5, 1 / 8, 1 / 10, 1 / 15,
                      1 / 20, 1 / 25, 1 / 50, 1 / 100, 2 / 3)
# How close (fraction) the mark-vs-history ratio must sit to a clean ratio.
# Both numbers describe the SAME session close, so a real split lands within
# rounding of the ratio; 3% leaves room for a mark taken shortly before that
# close, and stays far from a crash's ~1.0.
VIVEK_SPLIT_RATIO_TOL = 0.03
# A REAL MOVE IS NOT A SPLIT (2026-12-22). The comparison above holds only when
# the mark WAS that session's close. A mark taken in session, then a real
# halving before the close, left the close a clean 2.0 from the mark with no
# history rewritten; accepted on a later day, the row was restated as a
# 2-for-1 and the loss left the book and the loss guard. So a ratio is a split
# only when the vendor's bar for the mark's own session NO LONGER CONTAINS the
# mark (mark_sanity._own_bar_still_holds), i.e. the mark is outside
#   Low x (1 - VIVEK_SPLIT_RATIO_TOL) .. High x (1 + VIVEK_SPLIT_REBASE_TOL).
# A real move leaves that bar alone; a split moves it a whole ratio away.
# The High side is wider because a DIVIDEND going ex after the mark re-bases
# history DOWN (auto_adjust), never up. Measured, ASX: of the 4,969 marks the
# book took from 15 Oct to 21 Dec 2026 that have a stored bar, 4,134 sit on a
# bar not re-based since (its close is still the book's own closing mark): 0
# above its High, 2 below its Low (by 0.1%). The 30 that sit more than 3%
# outside are all ABOVE the High and all PPM, re-based x0.9591 by its dividend
# (furthest: 4.3%). Of 29 re-bases seen on ASX names (7 Aug - 21 Dec 2026) the
# median is 1.5%, five are 3.1% to 4.6% (past what 3% holds with the mark at
# the day's High; 6% holds all five) and one is 49% (EZL), ratio-sized and
# restated exactly as before.
# How often the old reading could bite: on 21 of the 630,792 ASX bars the bot
# could hold, some price of the day sat past the 35% band and a listed ratio
# from that day's own close.
# What the band costs: a TRUE split is taken for a move only if the eve's own
# bar spans the ratio. Of the same 630,792 bars, with the close as the last
# mark: 2-for-1 needs a High 1.89x the close (1 bar), 3-for-2 a High 1.42x
# (32), 2-for-3 a close 1.46x the Low (11); no bar is wide enough for any
# other listed ratio.
VIVEK_SPLIT_REBASE_TOL = 0.06

# ── Freshness watchdog (2026-07-20, Phase 5 — scanner/watchdog.py) ────────────
# Runs inside kill_switch.yml (after every finished scan; its :15/:45 cron is
# the fallback) and crypto_bot.yml (when that one scans). The thresholds were
# set at >= 2x a 48-minute cron drift, the worst seen when they were written
# (2026-07). GitHub has since run crons 2-5 HOURS late and dropped most
# scheduled scans outright (week to 2026-10-05: 5/35 ASX, 8/35 NASDAQ,
# 41/~168 crypto), which is why cron-job.org's heartbeat pings are the primary
# scan clock since 2026-10-06. So a WATCHDOG_RUNS entry below that measures a
# GitHub-cron workflow's own runs can fire on a late cron rather than an
# outage; the content probes (book, crypto scan, backups) measure the outcome.
# Harmless only while no alert channel is live. CRITICAL routes per
# ALERT_CHANNELS (incl. email); WARNING skips email. One alert on first
# detection, one reminder every WATCHDOG_RENOTIFY_HOURS, one recovery notice —
# never more. (One exception, only where a channel is switched on: a CRITICAL
# no channel has accepted is tried again on every check until one takes it --
# watchdog._critical_push.)
WATCHDOG_RENOTIFY_HOURS = 6.0
WATCHDOG_BOOK_MAX_AGE_H = 4.0          # combined book updated_at (money path)
WATCHDOG_CRYPTO_SCAN_MAX_AGE_H = 4.0   # crypto_vivek.json generated_at
# The oldest market counts. This is the probe that sees a starved one: since
# 2026-12-22 an after-close run is green even then, so phasemap.yml's 34 h entry
# in WATCHDOG_RUNS only says the workflow is alive.
WATCHDOG_PHASEMAP_MAX_LAG_DAYS = 2     # latest.json run_date lag
WATCHDOG_BACKUP_MAX_AGE_H = 26.0       # newest backups/ snapshot dir
# Ticker-roster freshness (data/universe_cache/<market>.json saved_at). The ASX
# directory fetch died silently for three days in 2026-07 because a dead source
# and a merely flaky one look identical from outside: the cache fallback covers
# both. These make a dead source say so.
# ASX/NASDAQ scan weekdays only, so their age is measured in WEEKDAY hours --
# a flat wall-clock limit would have to exceed the 65h Fri-close/Mon-open gap
# and would then take three days to notice anything. 40 weekday-hours lets one
# fully missed session pass in silence and fires on the second.
WATCHDOG_UNIVERSE_MAX_AGE_H = 40.0
# Crypto scans hourly 24/7, so its roster is judged on plain wall-clock.
WATCHDOG_UNIVERSE_CRYPTO_MAX_AGE_H = 12.0
# Each STOCK market on its own clock (NEXT100 #13, 2026-11-03). The book probe's
# min() age across books is satisfied by crypto's hourly run 24/7, so a dead
# ASX or NASDAQ scan was invisible to it -- while 57 of 60 open rows are stocks
# whose stops and time stops fire only in an in-session scan. CRITICAL once a
# stock market's canonical book (journal/vivek_bot_book.<market>.json, saved by
# every non-dry run of that market) is older than this many SESSION hours: time
# inside MARKET_SCAN_WINDOWS, on the market's own weekdays and clock, so a
# night or a weekend never counts. Scans land hourly in session, so it takes
# three missed (or late) scans in a row to pass 3. functions/api/health.js mirrors it as
# STOCK_STALE_SESSION_H (pinned, tests/test_js_config_mirrors.py).
WATCHDOG_STOCK_SCAN_MAX_SESSION_H = 3.0
# NO PRICE BAR FOR THE DAY, said out loud (2026-12-22). The bot treats an
# in-session run with no bar dated today as a shut market
# (VIVEK_BOT_SKIP_NO_BAR_TODAY) and counts each one on the market's book
# (`no_bar`: runs in a row, first and latest, UTC). A closure nobody listed and
# a price feed that has stopped returning the day's bar look the same from
# there, and under the second every stop sits untested behind green runs. The
# watchdog reads the record: `no_bar_<market>` is silent while the skipping has
# lasted under this many SESSION hours since its first run (one early scan
# before any name has traded passes in silence, as on 25 Sep), a WARNING from
# there, and CRITICAL -- a red run -- once it has lasted more than
# WATCHDOG_STOCK_SCAN_MAX_SESSION_H and a second run has found the same: one
# skipped run with no run after it is a scan clock that stopped, which is
# scan_stale_<market>'s to say. Hours are the market's own scan window, so a
# second day counts and a night, a weekend or a listed closure does not.
WATCHDOG_NO_BAR_WARN_SESSION_H = 1.0
# HELD SHARES WHOSE PRICE HAS QUIETLY STOPPED COMING (2026-12-22, REPORT ONLY,
# watchdog.probe_held_prices). Both are read off the market's canonical book and
# counted to its latest run, never to now, so a dead scan clock, a night, a
# weekend or a listed closure adds nothing.
#   no_trade_<market>: a held share has gone this many of the market's own full
#     sessions without a trade (`last_trade_day` on its row, vivek_run
#     _stamp_last_trade), or without any price bar at all (`last_mark_day`). A
#     WARNING and never more: it needs a look, not an alarm at night. An ordinary
#     ASX trading halt lasts two at most, and the run that sees the share trade
#     again clears it. PPC last traded on 16 Dec 2026 and every run since marked
#     it at that day's price. Rare before it: one session without a trade in the
#     1,935 the stored bars hold of the bot's own ASX names (PMT, 1 Oct).
WATCHDOG_NO_TRADE_SESSIONS = 2
#   behind_<market>: at least this share of a market's held names, and at least
#     this many of them, had no price from the day of the latest run: marked on
#     an earlier day's bar, or not at all. One fresh name anywhere is enough to
#     keep no_bar_<market> quiet, so nothing else says it. A WARNING, CRITICAL
#     once the watchdog has been seeing it for more than
#     WATCHDOG_STOCK_SCAN_MAX_SESSION_H, so never off one odd run. Measured
#     22 Dec 2026 on every in-session run since 14 Oct (655): never more than two
#     names behind at once, 8.7% of the book at worst. At their worst runs the
#     throttled 5 and 6 Oct had 10 and 9 of 24 ASX names with no price.
WATCHDOG_BEHIND_MIN_SHARE = 0.25
WATCHDOG_BEHIND_MIN_NAMES = 3
# A CHECK THAT GOT NO ANSWER, said out loud (2026-12-22). Some of the bot's
# checks carry on when their answer cannot be had, behind a green run. The
# watchdog reads what the runs already record about three of them
# (watchdog.probe_unanswered). It counts RUNS and TRADES, never hours: a night,
# a weekend or a late clock adds nothing, and no new run at all is
# scan_stale_<market>'s to say. None of these moves a trade.
#   sector_cap_<market> (stock markets): the last in-session run could not give
#     its rows a sector -- the step raised, or most of the list came out blank
#     -- and a row with no sector is outside VIVEK_BOT_MAX_PER_SECTOR. A
#     WARNING on one run, CRITICAL (a red run) from this many in a row. The
#     cause is code, a committed file or an exchange list that lost its sector
#     column, never one dropped request (a failed list fetch falls back to a
#     copy that has them), so a second run that fails the same way is a
#     standing fault, not a hiccup.
WATCHDOG_SECTOR_CAP_MAX_RUNS = 2
#     "Most of the list": under this share of the rows carrying a sector, on a
#     list of at least this many rows. The share is the line vivek_bot logs its
#     own "the cap cannot bind" at. Measured 22 Dec 2026 on the rows the bot
#     was given: NASDAQ 100% of 219, ASX 79% of 111; NASDAQ is 0% without
#     data/sector_map.json, its only source.
WATCHDOG_SECTOR_MIN_SHARE = 0.5
WATCHDOG_SECTOR_MIN_ROWS = 20
#   unpriced_<market>: a held position has had no price for this many runs in a
#     row (`unpriced_runs` on its book row), so neither its stop nor its time
#     stop is tested. A WARNING from the first line, CRITICAL from the second:
#     the 3 and 10 the run's own log line has always used. Ten runs is a little
#     over a day of stock scans (7 to 9 a weekday) and ten hours of crypto's.
WATCHDOG_UNPRICED_WARN_RUNS = 3
WATCHDOG_UNPRICED_MAX_RUNS = 10
#   earnings_blind_<market>: the newest trades, this many or more in a row, were
#     taken with the earnings lookup failed (the `earnings` stamp on each row),
#     so VIVEK_BOT_EARNINGS_BUFFER_DAYS was not applied to any of them. One bad
#     run can take several trades, so it is a WARNING until the row of failures
#     covers this many days, then CRITICAL.
WATCHDOG_EARNINGS_BLIND_FILLS = 3
WATCHDOG_EARNINGS_BLIND_DAYS = 2
# The exchange-closure table must not lapse quietly (2026-12-22). The bot books
# nothing on a closure listed in MARKET_HOLIDAYS (further down); past a
# market's last listed day every weekday reads as a session, so a table nobody
# extended brings back trading on shut days with no failure anywhere. CRITICAL
# `holiday_table` -- ONE red run for the whole table -- once any stock market's
# LAST listed closure is this many days ahead or fewer: the cue to add the next
# year's dates for every market. 45 days before the late-December closures is
# early November (Tue 9 Nov 2027 for the table as it stands), weeks ahead of
# the first January closure that would be missed.
# Left alone, a second key, `holiday_table_lapsed`, raises a second red run the
# day after a market's last listed closure (or at once for an unreadable table).
WATCHDOG_HOLIDAY_TABLE_MIN_DAYS = 45
# A FIRED KILL SWITCH OR A LOSS-GUARD HALT IS A RED RUN (2026-12-22, game plan
# phase 2: "Turn a kill-switch fire or loss-guard halt into a red run now, so
# GitHub's email carries it"). Both were green runs that reached nobody, since
# every channel in ALERT_CHANNELS is unconfigured. The watchdog reports each as
# a finding, per market, at the severity the router gives the event itself
# (ALERT_SEVERITY "kill_switch" / "vivek_guard", both CRITICAL), so
# kill_switch.yml's watchdog-alarm job goes red once per episode:
#   loss_guard_<market>   the market's canonical book carries a guard stamp
#                         that reads breached (the stamp the status lamp shows
#                         AMBER; the lamp is unchanged)
#   kill_switch_<market>  the kill-switch step of the SAME job fired for it
# Neither changes what the guard or the switch does. The kill switch commits
# nothing, so it leaves its verdict for the watchdog step as a small JSON file
# named by the KILL_SWITCH_RESULT env var (set once, on kill_switch.yml's
# `check` job). The watchdog believes a verdict only while it is younger than
# this many minutes -- twice that job's 15-minute timeout -- so a file left by
# an earlier run can never be read as this run's answer. No verdict
# (crypto_bot.yml's copy of the watchdog, a stale or unreadable file) means
# "not judged": an open finding rides through unchanged and is never announced
# as recovered.
WATCHDOG_KILL_SWITCH_RESULT_MAX_AGE_MIN = 30
# GH_DISPATCH_TOKEN'S EXPIRY AS AN ALARM, NOT ONLY A LAMP (2026-12-22, phase 2).
# One token starts almost every scan (cron-job.org -> /api/heartbeat), the SCAN
# button, both digest ladders and the emergency close, and its expiry showed
# only on the site lamp, inside health.js's own 14-day TOKEN_WARN_DAYS. On the
# host that sets WATCHDOG_SITE_HEALTH=1 (kill_switch.yml) the watchdog reads
# token_days_left off SITE_URL + WATCHDOG_HEALTH_PATH (one GET a run; a network
# or parse failure is "not judged", never a finding) and raises CRITICAL
# `dispatch_token` once this many whole days or fewer are left, then
# `dispatch_token_expired` (its own episode, so its own red run) once the date
# has passed. Both repeat weekly (WATCHDOG_ALARM_REPEAT_DAYS below).
# NOT a mirror of health.js TOKEN_WARN_DAYS: that is the lamp's line, this is
# the email's, and it is earlier on purpose.
WATCHDOG_DISPATCH_TOKEN_MIN_DAYS = 30
WATCHDOG_HEALTH_PATH = "/api/health"       # on SITE_URL; a GET, read-only
WATCHDOG_HEALTH_TIMEOUT_S = 15
# HOW LONG A SCAN RUN WAITED FOR GITHUB TO START IT (2026-12-22, phase 2). Run
# 50688006593 was created 20 Dec 22:22:17Z and its first job started
# 23:00:28Z: 38 minutes against the usual 6-8 seconds, with every component
# green. WARNING `queue_wait_<workflow>` when a run the run-history probe has
# already read the jobs of (no extra API call) started its WATCHDOG_RUNS
# `queue_job` more than this many minutes after the run was created. The
# newest measured wait is noted on every watchdog run, so the frequency can be
# counted from the logs.
WATCHDOG_QUEUE_WAIT_MAX_MIN = 10.0
# CRITICAL findings whose red run REPEATS while they stay open, every this many
# days (owner, 2026-12-22: "Do it all" to a weekly reminder for the closure
# table; the GitHub key's expiry joined it the same day, phase 2). Every other
# CRITICAL keeps one red run per episode (unpriced_<market>: one for each
# position that reaches its line). Once a channel has accepted one of
# these (the phone push), the channel re-sends it on this cadence too, in
# place of the 6-hourly reminder every other CRITICAL gets: they stay open
# for weeks by design (watchdog._critical_push).
WATCHDOG_ALARM_REPEAT_DAYS = {"holiday_table": 7, "holiday_table_lapsed": 7,
                              "dispatch_token": 7, "dispatch_token_expired": 7}

# ── Confluence forward-return ledger (scripts/alert_returns.py, 2026-08-20) ──
# Research artefact only: measures whether multi-lens alignment predicts
# anything. Horizons are TRADING SESSIONS after the alert's own session close;
# the ledger (data/alert_forward_returns.json) is durable precisely because the
# public alert_history.json is a rolling 800-cap window that evicts entries at
# ~14 days on current volume - a 20-session return can never mature there.
ALERT_RETURNS_HORIZONS = (1, 5, 10, 20)   # 1-session added 2026-08-20: the
# fast-maturing curve — with a 14-day eviction upstream and 20-session answers
# a month out, the 1-session point is what makes the maturity curve readable
# while the batch's edge questions are still warm. Legacy rows' fwd dicts are
# padded (missing horizon = unstamped, filled on the next run), never wiped.
# Ledger cap: only FULLY-stamped entries are ever trimmed (dropping a waiting
# entry would silently un-measure the feature). ~57 alignments/day today, so
# 20,000 is roughly a year of memory.
ALERT_RETURNS_CAP = 20000
# FORWARD-RETURN BAR FINALITY (2026-10-05). A return is FROZEN at first
# measurement, so stamp() may only read a daily bar whose close is final.
# Yahoo's daily series carries the session's still-forming bar while it trades,
# and the ledger runs land late (00:00-03:00 UTC), inside the ASX session in
# AEST and AEDT alike, so ASX horizons were frozen at a late-morning price.
# Market-local (hour, minute) from which TODAY's bar counts as final: the
# closing print (ASX auction ~16:10-16:12, the NASDAQ closing cross by 16:00:xx)
# plus the ~15-20 min delayed feed, rounded up. Read in MARKETS[m].timezone, so
# DST on either side needs no handling. A market with no entry trades 24/7
# (crypto, UTC daily bars): its today's bar is NEVER final. Later is always
# safe; the only cost is a stamp waiting for the next daily run.
#
# BAR_FINAL (REFINE200 #128, 2026-10-14) is THE "today's daily bar is final in
# the free feed" table, {market: (timezone, hour, minute)}, read in the
# market's own calendar. ASX 16:40 Sydney is MEASURED (a 2026-10-05 scan whose
# download began 16:28:52 still held pre-auction prices on 19% of names; see
# MORNING_PLAYS_SLOT_GATE's asx note); NASDAQ 16:30 New York is the closing
# cross plus the delayed feed. IGNITION_BAR_FINAL and the digest's ASX close
# gate are DERIVED from it. Two deliberate exceptions, each beside its own
# table: the ledger's ASX 16:45 just below, and the NASDAQ digest's 16:05.
# tests/test_bar_final.py pins every derivation and both exceptions.
BAR_FINAL = {"asx": ("Australia/Sydney", 16, 40),
             "nasdaq": ("America/New_York", 16, 30)}
# MARKET_HOLIDAYS (NEXT100 #4, 3 Nov 2026): every FULL-DAY exchange closure
# from 2026-09-01 through 2027-12-31, {market: {ISO date: what it is}}, in the
# market's own calendar. Checked on 3 Nov 2026 against the ASX Trade cash-market
# calendar and the NYSE Group 2026/2027 holiday calendar, which the US equity
# markets (Nasdaq included) share; Nasdaq's own 2027 page could not be fetched.
# Early closes (ASX 24 and 31 Dec, US 27 Nov 2026 / 24 Dec 2026 / 26 Nov 2027)
# are NOT closures and are not listed; nor is Mon 26 Apr 2027 (the Anzac Day
# substitute is a NSW holiday the ASX trades through, as it did on Mon 27 Apr
# 2026). Crypto never closes. Re-checked 22 Dec 2026, no date wrong or missing:
# the ASX's closure rules run against the ASX price archive (16 Aug 2021 on:
# every rule day was a no-trade day, it traded Mon 27 Apr 2026 and shut 27 and
# 28 Dec 2021; the only other no-trade weekday was the one-off 22 Sep 2022),
# a calendar library for both exchanges (exchange_calendars 4.13.4: the same 9
# and 13 days, and Mon 26 Apr 2021 and 2027 as ASX sessions), and the
# exchanges' notices as relayed by search. A ONE-OFF closure (a day
# of mourning: the ASX shut 22 Sep 2022, the US markets 9 Jan 2025) is in no
# calendar until days before: add it here by hand when it is announced, and
# the same date to EXTRA in tests/test_market_holidays.py with its reason
# (that test holds this table to the exchanges' standing rules, so CI is red
# on the first edit alone).
# A TRADE GATE since 2026-12-22 (owner: "stop the bot trading on days the
# market's shut"): scanner/time_stop.py no_session reads it, and through that
# vivek_journal.market_open -- so on a listed day the bot opens nothing and
# books no stop, target, trail or time stop -- and time_stop_due, which rolls
# a time stop past it. Until then a scan on a holiday traded at the last
# session's close: on Thanksgiving 2026 it opened four NASDAQ rows and
# time-stopped four more. So an edit here is a TRADE change: a day wrongly
# listed costs that market one session of management (stops untested for a
# day); a closure left out brings the stale-price trades back for that day.
# Adding a year is ONE edit, here: the whole year, both markets together
# (tests/test_market_holidays.py holds that shape; the shared case table's
# `holidays` block is a checked subset and needs no new line). The watchdog's
# holiday_table alarm (WATCHDOG_HOLIDAY_TABLE_MIN_DAYS) says when.
# bot_rules.json publishes the table as `market_holidays` for the journal's
# countdown. Three lenses ask the same no_session which finished session is the
# newest: PhaseMap's nightly carries its last scan over a closure instead of
# scanning the same bars again (phasemap/data/session.py
# latest_trading_session), Momentum never calls a bar from that day too old
# (scanner/momentum/run.py newest_session), and Specs' nightly keeps a list that
# already reads to it (scanner/spec_run.py newest_session).
# Nothing else DECIDES on it: the VIVEK scans, Ignition,
# the digest's send gate and the freshness probes treat a holiday weekday as a
# session; the DISPLAYED time-stop days (the digest's capacity line, bot_rules
# `capacity`, the journal and its stalled strip) follow time_stop_due, and the
# watchdog reads only the table's last dates. The Discord digest reads it as
# well, only to SAY a market was shut and which session its prices are from
# (morning_plays.shut_note, through the same no_session), and sectors.json
# carries it as each market's `shut`, for the NEWS page's headings (sectors.py).
# tests/test_market_holidays.py pins the shape and the certain dates;
# tests/test_shut_days.py pins the gate.
MARKET_HOLIDAYS = {
    "asx": {
        "2026-12-25": "Christmas Day",
        "2026-12-28": "Boxing Day (observed; 26 Dec is a Saturday)",
        "2027-01-01": "New Year's Day",
        "2027-01-26": "Australia Day",
        "2027-03-26": "Good Friday",
        "2027-03-29": "Easter Monday",
        "2027-06-14": "King's Birthday",
        "2027-12-27": "Christmas Day (observed; 25 Dec is a Saturday)",
        "2027-12-28": "Boxing Day (observed; 26 Dec is a Sunday)",
    },
    "nasdaq": {
        "2026-09-07": "Labor Day",
        "2026-11-26": "Thanksgiving Day",
        "2026-12-25": "Christmas Day",
        "2027-01-01": "New Year's Day",
        "2027-01-18": "Martin Luther King Jr. Day",
        "2027-02-15": "Washington's Birthday",
        "2027-03-26": "Good Friday",
        "2027-05-31": "Memorial Day",
        "2027-06-18": "Juneteenth (observed; 19 Jun is a Saturday)",
        "2027-07-05": "Independence Day (observed; 4 Jul is a Sunday)",
        "2027-09-06": "Labor Day",
        "2027-11-25": "Thanksgiving Day",
        "2027-12-24": "Christmas Day (observed; 25 Dec is a Saturday)",
    },
}
# The ledger's ASX 16:45 is five minutes PAST BAR_FINAL on purpose, not a stale
# copy: a ledger return is FROZEN at its first stamp (no later run corrects a
# pre-auction read), and stamp() compares the clock when its fetch STARTS,
# where BAR_FINAL is compared with a scan's generated_at, stamped after a ~4-5
# min download. The runs land hours after the close, so the margin costs
# nothing in practice. Never EARLIER than BAR_FINAL (pinned).
ALERT_RETURNS_BAR_FINAL = {"asx": (16, 45), "nasdaq": BAR_FINAL["nasdaq"][1:]}
# EXCESS RETURNS (REFINE200 #28, 2026-10-14): every NEW forward-return stamp in
# both edge ledgers also stamps this benchmark's return between the SAME two
# bar dates (`bench`), so the edge summary publishes signal minus market beside the
# raw move. Fetch keys, spelled as IGNITION_REGIME_INDEX spells them (crypto
# prices through data.fetch like every crypto path). Going forward only.
ALERT_RETURNS_BENCHMARK = {"asx": "^AXJO", "nasdaq": "^IXIC", "crypto": "BTC-USD"}
# A row's base bar must sit within this many CALENDAR days of its base_day
# (REFINE200, 2026-10-14). A weekend alert waits 2 days for Monday's bar, Easter
# 4; anything longer is a suspension, or a download that did not reach back to
# base_day, and stamp() used to take the window's FIRST bar as the base and
# freeze every horizon off it. Such a row stays unstamped and is retried.
ALERT_RETURNS_BASE_MAX_GAP_DAYS = 5
# The frames alert_returns.py hands edge_rosters.py in the same job (one Yahoo
# walk for both ledgers) are refused once older than this: a stale hand-off is
# a fresh download, never a stale price.
ALERT_RETURNS_FRAMES_MAX_AGE_H = 3.0
# Daily A+ roster ledger (scripts/edge_rosters.py, batch-100 WS-B): the
# single-lens BASELINE cohort, stamped with the same forward returns on the
# same plumbing as the alerts — so "does alignment beat plain A+" keeps
# answering itself without git archaeology. NO CAP since 2026-10-14
# (REFINE200 #62): the 20k cap would have started deleting MEASURED rows in
# ~December, so the ledger is sharded by base_day month under
# data/edge_rosters/<YYYY-MM>.json and nothing is ever trimmed.
# Each session's roster is the scan in force at its CLOSE (stocks: the newest
# scan stamped at/after MORNING_PLAYS_SLOT_GATE, the digest's own "post-close"
# line; crypto: the last scan of the finished UTC day), read from git history
# that alert_returns.yml fetches for this many calendar days back. A missed
# session inside the window is backfilled the same way.
ALERT_ROSTER_LOOKBACK_DAYS = 5
# ANALYSIS ONLY (REFINE200 #40): sector label variants folded to the 11 GICS
# sectors for the edge report/summary splits. The scan rows carry GICS
# industry groups and Yahoo labels side by side ("Financial Services",
# "Banks", "Insurance" are one sector). NEVER read by scanner/ or broker/ --
# the bot's sector cap keeps its own labels (REFINEMENTS #112 is the owner's);
# the edge-report tests pin the fence.
EDGE_SECTOR_ALIASES = {
    "Technology": "Information Technology",
    "Software & Services": "Information Technology",
    "Technology Hardware & Equipment": "Information Technology",
    "Semiconductors & Semiconductor Equipment": "Information Technology",
    "Healthcare": "Health Care",
    "Health Care Equipment & Services": "Health Care",
    "Pharmaceuticals, Biotechnology & Life Sciences": "Health Care",
    "Financial Services": "Financials",
    "Banks": "Financials",
    "Insurance": "Financials",
    "Diversified Financials": "Financials",
    "Consumer Cyclical": "Consumer Discretionary",
    "Consumer Discretionary Distribution & Retail": "Consumer Discretionary",
    "Consumer Services": "Consumer Discretionary",
    "Consumer Durables & Apparel": "Consumer Discretionary",
    "Automobiles & Components": "Consumer Discretionary",
    "Retailing": "Consumer Discretionary",
    "Consumer Defensive": "Consumer Staples",
    "Consumer Staples Distribution & Retail": "Consumer Staples",
    "Food, Beverage & Tobacco": "Consumer Staples",
    "Food & Staples Retailing": "Consumer Staples",
    "Household & Personal Products": "Consumer Staples",
    "Basic Materials": "Materials",
    "Capital Goods": "Industrials",
    "Commercial & Professional Services": "Industrials",
    "Transportation": "Industrials",
    "Telecommunication Services": "Communication Services",
    "Media & Entertainment": "Communication Services",
    "Equity Real Estate Investment Trusts (REITs)": "Real Estate",
    "Real Estate Management & Development": "Real Estate",
    "Unclassified": "(no sector)",
    "Not Applic": "(no sector)",
    "Class Pend": "(no sector)",
}
# ANALYSIS ONLY: a legacy crypto ledger row (stamped from Yahoo <SYM>-USD
# before the edge ledgers priced crypto through data.fetch, so no
# `price_source`) whose base_close is more than this factor away from the
# coin's current scan price is a different token (JUP: 0.000327 vs 0.335) and
# is left out of summary statistics, counted. The rows stay in the ledger.
EDGE_CRYPTO_WRONG_TOKEN_FACTOR = 20.0
# Book tide-stress shocks (scripts/book_stress.py, batch-100 WS-D): uniform
# beta-1 mark drawdowns tested against every long's REAL stop. -3% is roughly
# a reversion of breadth to its 6-month mean as measured 2026-08-20; -10% is
# the February trough revisited.
BOOK_STRESS_SHOCKS = (0.03, 0.05, 0.08, 0.10)
# MARKET SCAN WINDOWS (owner, 2026-09-21) — the canonical session table.
# (market -> (tz, first-scan minute-of-day, last-scan minute-of-day), market-local,
# weekdays only.) First scan is one hour after the open; the tail runs past the
# close so the closing auction is captured and the Discord plays digest has a
# post-close scan to gate on.
#
# ONE TABLE, NO MIRROR: scan.yml's gate job sparse-checks out scanner/config.py
# beside scripts/scan_gate.py, which imports this table directly (stdlib only).
# tests/test_scan_windows.py fails if an inline copy of the windows ever comes
# back to the workflow.
MARKET_SCAN_WINDOWS = {
    "asx":    ("Australia/Sydney",  11 * 60,      16 * 60 + 45),
    "nasdaq": ("America/New_York",  10 * 60 + 30, 16 * 60 + 45),
}

# Run-history probes (GitHub Actions API): workflow file -> threshold on the
# LAST SUCCESSFUL run. A latest-run FAILURE is deliberately not alerted here —
# GitHub already emails failures; the watchdog only covers SILENT problems.
# `job` (REFINE200 #80, 2026-10-14): judge a run by THAT job's conclusion, not
# the run's. scan.yml's gate skips most superset crons (the `scan` job is
# skipped, the run still concludes success), so "last successful run" was
# satisfied by runs that scanned nothing. A run whose job was skipped is passed
# over; a jobs-API error falls back to the run's own conclusion (fail-quiet, as
# for the runs API).
# kill_switch.yml is NOT watched (owner, 2026-10-14: "drop it"). GitHub runs
# its :15/:45 cron every 4-7 hours, so a 2h limit raised a CRITICAL -- and a
# red "Kill-switch check" email -- on nearly every run, from the kill switch's
# own run, about a scheduler drop and not an outage. Paper only: the broker
# keys it holds are Alpaca's paper pair and a Bybit testnet key with no secret,
# so a late kill switch can cost no real money. The content probes (book,
# crypto scan, backups) still catch a real stall.
# crypto_bot.yml is NOT watched either (2026-12-21), for the same reason. The
# hourly crypto scan is cron-job.org's ping running scan.yml; crypto_bot.yml is
# GitHub's late backup and mostly skips, so a 3h limit on its own runs warned
# on most days about a market scanned every hour. Crypto itself is measured by
# WATCHDOG_CRYPTO_SCAN_MAX_AGE_H and WATCHDOG_BOOK_MAX_AGE_H.
WATCHDOG_RUNS = {
    # SESSION-AWARE (2026-09-21). scan.yml stopped running outside market
    # hours, so wall-clock age alarms every weekend: Friday's last scan to
    # Monday's first is ~52h, and a long weekend is ~75h. Raising the limit
    # past that would make a genuine weekday outage invisible for three days.
    # `session_aware` measures only the hours a market was actually OPEN, which
    # accrue at ~11h/day on weekdays and not at all at the weekend — so 12h is
    # about one missed session, and a quiet Sunday is correctly silent.
    # `queue_job` (2026-12-22): the run's FIRST job, whose start says how long
    # the run waited for GitHub to start it (WATCHDOG_QUEUE_WAIT_MAX_MIN). It
    # must need no other job and sit outside every concurrency group, or a wait
    # for the `scan` mutex would read as a wait for a runner (pinned,
    # tests/test_watchdog.py).
    "scan.yml":        {"max_age_h": 12.0, "severity": "WARNING", "session_aware": True,
                        "job": "scan", "queue_job": "gate"},
    # THE THREE NIGHTLY JOBS GET 34 h (2026-12-22; they had 26). GitHub starts
    # their crons hours late, so at 26 h a night that had only started late was
    # called "skipped". Over each one's last 100 good runs, to 22 Dec 2026, the
    # gap between two starts passed 26 h 19 times for PhaseMap, 13 for confluence
    # and 7 for the edge pipeline. The age read here runs on until the next run
    # has FINISHED: at most 32.5, 32.4 and 30.5 h. A missed night still shows the
    # next day: any one night taken out of that record leaves 35.4 h or more for
    # PhaseMap and confluence. For the edge pipeline two nights of the 50 would
    # have slipped under 34 (29.3 and 33.4 h).
    "phasemap.yml":    {"max_age_h": 34.0, "severity": "WARNING"},
    # Since 2026-12-08 every finished scan wakes backup_book.yml and most of
    # those runs skip (tonight's snapshot already taken), so this probe only
    # says the workflow is alive. The snapshot itself is measured by the
    # content probe, backup_stale (WATCHDOG_BACKUP_MAX_AGE_H).
    "backup_book.yml": {"max_age_h": 26.0, "severity": "CRITICAL"},
    "confluence.yml":  {"max_age_h": 34.0, "severity": "WARNING"},
    "alert_returns.yml": {"max_age_h": 34.0, "severity": "WARNING"},  # confluence forward returns (2026-08-20)
    # The evidence files (REFINE200 #79): a weekly cron (Sunday 08:00 UTC, up to
    # ~6h) gets a week plus a day; a monthly one (the 1st, 08:00 UTC; months
    # run 28-31 days) gets 32 days. Either alarms about a day after a dropped run.
    "lens_backtest.yml":  {"max_age_h": 8 * 24.0,  "severity": "WARNING"},
    "vivek_backtest.yml": {"max_age_h": 32 * 24.0, "severity": "WARNING"},
}
# How far back a `job`-judged probe looks: one page of this many runs, reading
# the jobs of at most WATCHDOG_JOB_LOOKUPS of them (newest first, stopping at
# the first that did the work). scan.yml fires ~20 times a weekday and its gate
# skips about half, so 30 runs is more than a day. Past the window with no real
# run, the probe can still alarm on the window's OWN age (a lower bound).
WATCHDOG_JOB_RUNS_PAGE = 30
WATCHDOG_JOB_LOOKUPS = 12

# THE CLOUD STOP/TARGET WATCHER IS GONE (2026-09-21). functions/api/tick.js
# and stop_watcher.yml existed solely to close MANUAL paper positions inside
# Cloudflare KV; the manual journal was removed with the rest of the "Me" side,
# so there was nothing left for them to watch. The bot book has never used them
# — it is marked and stop-checked by the scans, and only by them: the kill
# switch adds up each market's loss and never looks at a stop.


# Confluence push policy (scanner/confluence_alert.py) and the site URL alerts
# link to. (config.clean_secret, which used to sit here, is at the top of the
# module.)
CONF_ALERT_MIN_LENSES  = 3           # only PUSH alignments with at least this many lenses
                                     # (3 = triples only — owner's call 2026-07-02; the site
                                     # still shows every 2-lens alignment visually. Channel-
                                     # independent POLICY, kept through the 2026-08-27 Discord
                                     # removal: confluence_alert still computes what deserves a
                                     # push and records it as undelivered, so the next channel
                                     # pings everything current on its first run.)
# hc4-4 (owner, 2026-12-24, item 12b): a market named here logs no alignment
# off a VIVEK scan stamped after its bell (VIVEK_JOURNAL_SESSION's close) and
# before its daily bar is final (BAR_FINAL: ASX 16:40 Sydney). At the 16:00 to
# 16:15 scan 72.7% of ASX rows read a different last close a session later, so
# an alert logged there is an alert on a price that did not stand. The pass
# inside the 16:40 closing scan logs what still aligns. Report path only: no
# trade reads the ALERTS log. Empty = off.
CONF_ALERT_WAIT_BAR_FINAL = ("asx",)
# THE site's address (REFINE200 #129): chart links in alerts, the digest's app
# link and ops.py's site-probe all read this one constant. Two copies cannot
# import it: crypto_bot.yml's freshness curl (commented to point here) and the
# example URLs in functions/api/morning_plays.js's header comment.
SITE_URL               = "https://googy-boys-scanner.pages.dev"

# THE EIGHT CRON-JOB.ORG JOBS -- the real clock (game plan phase 2, 2026-12-23).
# Each one starts scans or the digest. cron-job.org switches a job off by itself
# after a run of failed calls; GitHub's own crons then fill in late and thin, and
# nothing says why. scripts/cronjob_check.py (clock_check.yml, once a day) reads
# the account's job list and goes red when a job below is missing, off, has no
# next run, calls something else or has been quiet for too long.
#   title  what cron-job.org lists the job as, so a person can find it there
#   calls  (path on SITE_URL, parameter, its value). The digest jobs' address also
#          carries a secret key=: never written here, compared or printed.
#   tz     the job's own time zone, as set on cron-job.org
#   days   "weekdays" (Monday to Friday in that zone) or "daily"
#   quiet_max_h  hours without a call before that is wrong. For a weekday job
#          these are WEEKDAY hours: it is rightly silent for up to 73 hours over
#          a weekend, and a limit that allowed for that would need three days to
#          notice a job that stopped on a Tuesday (as WATCHDOG_UNIVERSE_MAX_AGE_H).
#             6  hourly round the clock: the normal gap is 1 hour
#            25  several calls a weekday: the normal gap is a night, at most
#                20.5 hours, so it takes a whole day without a call
#            50  one call a weekday: the normal gap is 24 hours, so one missed
#                call is let go and two in a row are not
# CLAUDE.md's "Scheduling" table names the same eight, both ways, as do
# OPERATIONS.md and the check-in skill (tests/test_cronjob_check.py). A job that is
# created again gets a NEW id: change it in all four.
CLOCK_JOBS = {
    8587588: {"name": "ASX hourly scans", "title": "scan ASX hourly (Sydney)",
              "calls": ("/api/heartbeat", "market", "asx"),
              "tz": "Australia/Sydney", "days": "weekdays", "quiet_max_h": 25},
    8587590: {"name": "ASX closing scan", "title": "scan ASX close (Sydney)",
              "calls": ("/api/heartbeat", "market", "asx"),
              "tz": "Australia/Sydney", "days": "weekdays", "quiet_max_h": 50},
    8587683: {"name": "ASX closing scan double-check", "title": "scan ASX close probe (Sydney)",
              "calls": ("/api/heartbeat", "market", "asx"),
              "tz": "Australia/Sydney", "days": "weekdays", "quiet_max_h": 50},
    8587599: {"name": "crypto hourly scans", "title": "scan crypto hourly (UTC)",
              "calls": ("/api/heartbeat", "market", "crypto"),
              "tz": "UTC", "days": "daily", "quiet_max_h": 6},
    8587591: {"name": "NASDAQ first scan of the day", "title": "scan NASDAQ open (New York)",
              "calls": ("/api/heartbeat", "market", "nasdaq"),
              "tz": "America/New_York", "days": "weekdays", "quiet_max_h": 50},
    8587598: {"name": "NASDAQ hourly scans", "title": "scan NASDAQ hourly (New York)",
              "calls": ("/api/heartbeat", "market", "nasdaq"),
              "tz": "America/New_York", "days": "weekdays", "quiet_max_h": 25},
    8424425: {"name": "ASX digest", "title": "slot=asx (post-close ladder, UTC)",
              "calls": ("/api/morning_plays", "slot", "asx"),
              "tz": "UTC", "days": "weekdays", "quiet_max_h": 25},
    8424432: {"name": "US digest", "title": "slot=us (post-close ladder, UTC)",
              "calls": ("/api/morning_plays", "slot", "us"),
              "tz": "UTC", "days": "weekdays", "quiet_max_h": 25},
}

# ---------------------------------------------------------------------------
# Data quality
# ---------------------------------------------------------------------------
DATA_PERIOD = "1y"            # default history window for data.download/fetch when the caller
                              # names none (VIVEK passes VIVEK_DATA_PERIOD, 5y)
DATA_DAILY_BARS = 252         # bars the daily scanners see (tail-slice of VIVEK's deep download = 1y, unchanged behaviour)
SCALP_DATA_MIN_BARS  = 65     # INERT (kept by the SCALP_* ruling): its one reader, data.validate_bars,
                              # went 2026-10-14 with DATA_STALENESS_HOURS (REFINE200 #120)
# HOW OLD A CACHED FRAME MAY BE AND STILL COUNT AS DATA (2026-07-28, TOP100 #24).
# `data.merge_with_cache` back-fills tickers Yahoo dropped this run from the
# last-good cache, which is exactly right for the ordinary case: a name misses
# one batch and reappears. It had NO ceiling, so a ticker Yahoo has not returned
# since March was still handed to the scanner as if it were today's bars — its
# last close published as a live mark and used to mark held positions and test
# their stops. That is not last-good data, it is a fossil, and a fossil price
# can fabricate a stop-out as easily as it can hide one.
# Generous on purpose. The cache exists to ride out outages, so the ceiling must
# clear a multi-day Yahoo gap plus a long weekend without ever biting; only a
# suspension or a delisting should reach it. Refusing a frame can only ever
# REMOVE a name from the scan, never add one, and a held position that loses its
# frame this way is re-fetched directly by vivek_run's off-universe path or
# counted by `unpriced_runs` — visibly unpriced beats silently wrong.
# 0 = off (unbounded reuse, the pre-2026-07-28 behaviour).
FRAME_CACHE_MAX_AGE_DAYS = 10

# Yahoo download throttling control. Yahoo rate-limits bursty/concurrent
# requests (HTTP 429). The downloader stays FAST when Yahoo is healthy (short
# retry waits, no penalty on success) and only gets patient when it's clearly
# being throttled hard (a run of consecutive failed batches triggers a longer
# cooldown). This keeps coverage high without the old fixed 5→75s crawl.
DATA_CHUNK         = 120      # tickers per yfinance request (smaller = lighter, less likely to be throttled)
DATA_BATCH_PAUSE   = 0.4      # base seconds to pause between successive batches (+ jitter)
DATA_RETRIES       = 3        # retries after the first attempt before giving up on a batch
DATA_BACKOFF       = [2, 5, 12]        # short, escalating waits within a single batch's retries
DATA_HEAVY_AFTER   = 3        # consecutive failed batches => treat as heavy throttling
DATA_HEAVY_COOLDOWN = 25      # seconds to let Yahoo recover once heavy throttling is detected
DATA_RECOVERY_COOLDOWN = 20   # cooldown before the single recovery sweep re-tries failed tickers

# ---------------------------------------------------------------------------
# Execution robustness
# ---------------------------------------------------------------------------
ORDER_RETRY_ATTEMPTS     = 3    # retry Bybit API calls this many times on failure
ORDER_RETRY_BACKOFF_BASE = 2    # base seconds for exponential backoff (2s, 4s, 8s…)

# ---------------------------------------------------------------------------
# Scan error visibility (TOP100 #60/#66/#67)
# ---------------------------------------------------------------------------
# Per-ticker exceptions used to be swallowed behind `if progress:` (production
# passes progress=False) or a bare `pass`, so a name that threw EVERY session
# was indistinguishable from a name that simply never set up. These bound how
# much of that now travels in the published payload.
SCAN_ERROR_SAMPLE_MAX    = 12   # error rows published per market (0 = count only)
SCAN_ERROR_MSG_MAX       = 160  # chars kept per error message before truncation
SCAN_ERROR_KINDS_MAX     = 4    # distinct exception types named in the summary line
SCAN_ERROR_LOUD_PCT      = 5.0  # >= this % of names failing prints the '!!' marker
                                # (0 = never loud)

# ---------------------------------------------------------------------------
# Deliberate-skip marker (TOP100 #67 follow-up, 2026-07-28 incident)
# ---------------------------------------------------------------------------
# `run.py` has ONE path where a market publishes nothing and that is CORRECT:
# the download came back fully empty AND the frame cache had nothing to fall
# back on, so the market keeps yesterday's JSON rather than clobbering it with
# an empty scan. That path exits 0 on purpose — it is a reported decision, not
# a fault, and failing on it would turn every upstream Yahoo outage red.
#
# `scan.yml`'s per-market `assert_staged` gate cannot see that decision. All it
# sees is "<market>_vivek.json has no staged diff", which is byte-identical to
# the silent-staging bug the gate was built to catch (2026-07-20). It therefore
# failed the whole cycle for an outage nobody can fix — the failure-email
# problem this repo has now talked itself out of three times.
#
# This file is the discriminator between the two. run.py appends a market key
# here when (and only when) it takes that deliberate skip; scan.yml reads it and
# downgrades exactly those markets' asserts to a loud warning, leaving the gate
# hard for every market that claimed to scan. Untracked and per-workspace: CI
# checks out fresh each run, and the three sequential market processes share one
# checkout, hence append rather than overwrite. crypto_bot.yml reads it the
# same way since 2026-12-22.
SCAN_SKIP_MARKER = ".scan-skipped"

# Consecutive-dry-run alarm (2026-07-29, owner-approved threshold 3). A "dry"
# run is run.py's deliberate "no data - keeping existing JSON" exit: the source
# returned nothing and yesterday's artefact was kept rather than clobbered.
# That exit is GREEN by design, which the 2026-07-29 Yahoo throttling showed
# cuts both ways: every ASX scan of the morning session ran dry and nothing
# said so anywhere. The counter lives in SCAN_HEALTH_FILE (committed by
# scan.yml's SHARED staging list, so it survives the Actions container — the
# same container-death lesson as scan_health), resets on the first successful
# publish, and pushes a NOTICE ONCE per episode, exactly at the threshold.
SCAN_DRY_ALERT_RUNS = 3
SCAN_HEALTH_FILE = "data/scan_health.json"

# Funnel detail (2026-07-29, owner's strategy-audit ask): of the names that HAD
# a setup and were dropped by the liquidity floor, publish the few where volume
# is ARRIVING — today's volume as a multiple of the name's own 20-day average.
# A sleepy average with a big today-multiple is the "breakout being born in a
# thin name" the owner is worried the floor is killing; a low multiple is just
# a thin name. REPORT-ONLY: the floor still drops every one of them — this is
# the evidence for whether the floor needs an owner-ruled exception, not the
# exception itself. Sample is capped (same reasoning as SCAN_ERROR_SAMPLE_MAX)
# and sorted by that multiple, so the payload cost stays ~1KB.
SCAN_FUNNEL_ILLIQUID_SAMPLE_MAX = 12

# ---------------------------------------------------------------------------
# The "liquidity arriving" list (owner-ruled 2026-07-30: "Green-light, narrow
# implementation only.") — public/data/<market>_arriving.json
# ---------------------------------------------------------------------------
# TWO-LEG entry rule, exactly as ruled, applied only to names the floor KILLED:
#   leg A: today's turnover ALONE clears the market's existing floor
#          (market.liquidity_min — the floor itself is BYTE-UNTOUCHED), and
#   leg B: today's volume >= SCAN_ARRIVING_MIN_RVOL x the name's own 20d avg.
# Leg A is load-bearing: rvol alone is the pump signature (an 18x day on A$500
# of dust). REPORT-ONLY and structurally fenced: the list lives in its own
# file, which nothing in scanner/broker/ opens (test-pinned); rows carry no
# grade/plan/entry fields; qualifying names are still DROPPED from the scan
# exactly as before. Never fed to Specs/VIVEK/PhaseMap, never re-graded.
SCAN_ARRIVING_MIN_RVOL = 3.0
SCAN_ARRIVING_MAX      = 12    # cap, sorted by today's turnover (participation,
                               # not multiple — the multiple is the pump smell)

# Funnel history (2026-07-30, owner-ruled Task 2) — an APPEND-ONLY record of
# each scan's funnel counts (scanned / with-data / published / floor-killed /
# arriving) so the one-scan snapshot ("299 killed today") becomes a trend
# ("does the floor tighten into rallies?"). Written by scanner/funnelhistory.py
# from run.py's publish loop; REPORT-ONLY — nothing in scanner/broker/ reads it
# back (test-pinned, same fence as the arriving list). Columnar per market to
# keep the committed artefact small.
SCAN_FUNNEL_HISTORY_FILE = "funnel_history.json"   # under the publish root
SCAN_FUNNEL_HISTORY_MAX  = 2000   # rows kept PER MARKET (measured 2026-10:
                                  # crypto ~80 days at ~25 scans/day, ASX and
                                  # NASDAQ ~a year of weekdays at ~7-8/day --
                                  # uneven on purpose: the cap is a size
                                  # guard, the chart buckets by day anyway)

# Specs -> VIVEK graduation watch (2026-07-31, owner-ruled) — the tally of
# names the Specs lens surfaced (sub-$0.50 discoveries) that LATER appeared in
# the published <m>_vivek.json, i.e. crossed the 50c line and/or the liquidity
# floor into VIVEK eligibility and set up there. Written by scanner/specgrad.py
# from spec_run's nightly publish path alone; REPORT-ONLY, same fence as the
# arriving list and the funnel history — nothing in scanner/broker/ reads
# spec_graduation.json back (test-pinned). public/js/specs.js displays it and
# scripts/evidence_brief.py prints it.
SPEC_GRAD_FILE     = "spec_graduation.json"   # under the publish root
SPEC_GRAD_SEEN_MAX = 2000   # per-market watch cap (oldest first_seen trimmed;
                            # Specs publishes ~0-10 names a night, so this is
                            # years of headroom, not a number that will bind)
SPEC_GRAD_MAX      = 400    # per-market graduations kept (newest tail); the
                            # lifetime tally survives trims in graduated_total


@dataclass(frozen=True)
class MarketConfig:
    key: str
    label: str
    suffix: str            # yfinance ticker suffix (".AX" ASX, "" NASDAQ, "-USD" crypto)
    currency: str
    currency_symbol: str
    timezone: str          # IANA tz for the "scanned at" timestamp. The scan
                           # publishes its abbreviation AT THAT INSTANT as
                           # tz_label (AEDT/AEST, EDT/EST, UTC) -- never a
                           # fixed string: "AEST" was wrong half the year.
    liquidity_min: float   # minimum average daily turnover, in local currency
    volume_is_usd: bool = False   # crypto: Volume is already US$ dollar-volume (exchange quote
                                  # volume since 2026-09-28; Yahoo's USD volume for fallback coins)


MARKETS = {
    "asx": MarketConfig(
        key="asx", label="ASX", suffix=".AX",
        currency="AUD", currency_symbol="A$",
        timezone="Australia/Sydney",
        liquidity_min=100_000,
    ),
    "nasdaq": MarketConfig(
        key="nasdaq", label="NASDAQ", suffix="",
        currency="USD", currency_symbol="$",
        timezone="America/New_York",
        liquidity_min=1_000_000,
    ),
    "crypto": MarketConfig(
        key="crypto", label="CRYPTO", suffix="-USD",
        currency="USD", currency_symbol="$",
        timezone="UTC",
        # $3M/20d turnover. Since the exchange-klines switch (2026-09-28) this
        # reads ONE venue's volume, not Yahoo's aggregate, so fewer thin alts
        # clear it (65/108 vs 91/108 measured). Put to the owner the same day:
        # "Keep". Do not lower it, or re-raise it, without his ask.
        liquidity_min=3_000_000, volume_is_usd=True,
    ),
}

# Reporting currency for any figure that SUMS across markets, and the AUD/USD
# rate to use when the published `public/data/fx.json` cannot be read.
#
# TOP100 #61: an ASX position's dollars are A$ (it is sized off an A$ entry
# price) and NASDAQ/crypto dollars are US$, so a combined total added them at
# face value and overstated the AUD leg by ~1/rate — roughly 43% at 0.70. R is
# immune (it divides by the position's own risk, so the currency cancels), which
# is exactly why the R figures looked sane while the dollar ones did not.
#
# The fallback is deliberately the SAME number `public/js/journal.js` falls back
# to, so an offline page and an offline report cannot disagree about the rate
# while both claim US$. It is a fallback, not an estimate: anything that uses it
# must record that it did.
REPORT_CURRENCY   = "USD"
FX_AUDUSD_FALLBACK = 0.66

# Sanity band for the LIVE AUD/USD fetch (run.py) — a rate outside this range
# is a bad tick or the wrong instrument, and publishing it would poison every
# US$ conversion on the site until the next scan. AUD/USD has spent recent
# decades roughly between 0.48 (2001) and 1.10 (2011); the band is deliberately
# wider than any plausible print, so it only ever rejects garbage.
FX_AUDUSD_SANITY_MIN = 0.4
FX_AUDUSD_SANITY_MAX = 1.2

# DISPLAY ONLY (audit S5, owner ruling 2026-12-02): the site's FX reader
# (public/js/fx.js) captions a published AUD/USD rate older than this many days
# as "stale" -- and still uses it (last-known-good). fx.json is rewritten by
# the scan runs (several an hour on market days), so 3 days clears a weekend
# and means the writes have stopped. Nothing ever blocks on FX; no trade, size
# or gate reads it.
FX_AUDUSD_STALE_DAYS = 3

# ---------------------------------------------------------------------------
# Scan pipeline thresholds (run.py) — moved from inline literals 2026-07-29
# ---------------------------------------------------------------------------
# Coverage below this prints a "!! LOW" marker on the scan log line. Reporting
# only — the publish decision stays "did we get ANYTHING at all".
SCAN_COVERAGE_LOW_PCT = 80
# ...unless the universe is tiny (curated lists, --limit runs), where a couple
# of misses swing the percentage and the marker would be noise.
SCAN_COVERAGE_MIN_UNIVERSE = 50
# The DECK's coverage reading (owner, 2026-12-24, his number 10). For a market
# named here the deck shows `coverage_priceable_pct` (coverage over the lines a
# feed can price: the ASX directory lists about 208 debt lines nothing prices,
# so `coverage_pct` reads 90 on a perfect download) and turns its coverage pill
# amber under this figure. A market NOT named keeps the old reading,
# `coverage_pct` under SCAN_COVERAGE_LOW_PCT: crypto sits near 88 every day and
# would be amber for good. Display only. run.py's "!! LOW" and `coverage_pct`
# itself are unchanged, and nothing in the trade path reads this. app.js
# carries all three numbers as literals (tests/test_js_config_mirrors.py).
SCAN_COVERAGE_PRICEABLE_AMBER_PCT = {"asx": 95}

# THE WIN CHANCE BESIDE A PLAN (owner, 2026-12-25: "really highlight statistically
# which trades pay best or have the best probability"). DISPLAY ONLY:
# scanner/plan_odds.py reads these and nothing in the trade path may
# (tests/test_plan_odds.py). They say which rows the tests in
# docs/DECISIONS_2026-10-14.md judged ("which setups pay best?", then "the win
# number on coins", which also took the plans with a stop past 25%), so a row
# outside them gets no odds rather than a guess. They are the bot's floors AS THEY
# STOOD at the tests: moving a bot floor does not move these.
# ODDS_SHOWN: which of the three chances passed its test, per market, for a plan
# whose stop is near (ODDS_STOP_PCT) or far (up to ODDS_FAR_STOP_PCT). One that
# failed is left out; a market not named gets none.
ODDS_SHOWN = {
    "asx": {"near": ("win", "t1", "stop"), "far": ("win",)},
    "nasdaq": {"near": ("win", "t1", "stop"), "far": ("win", "t1", "stop")},
    "crypto": {"near": ("win", "stop"), "far": ("win", "t1", "stop")},
}
ODDS_PLAN_TFS = ("1W", "3D", "1D")
ODDS_MIN_SESSIONS_BEFORE = 250                # a year of prices before the day it is judged on
ODDS_MIN_PRICE = {"asx": 0.05, "nasdaq": 1.0, "crypto": 0.0}
ODDS_MIN_TURNOVER = {"asx": 250_000, "nasdaq": 2_000_000, "crypto": 3_000_000}    # average of 20 sessions
ODDS_STOP_PCT = (1.0, 25.0)                   # how far under the close a near stop sits
ODDS_FAR_STOP_PCT = 80.0                      # ...and a far one, at most
ODDS_T1_MIN_PCT = 1.0                         # target 1 nearer than this is at the door...
ODDS_T1_MIN_R = 0.25                          # ...and so is one under a quarter of the risk
ODDS_MAX_DAY_FACTOR = 4.0                     # a one-day move past four times in that year: not judged
ODDS_MIN_DAY_RANGE = 0.01                     # under 1% a day a price is being held still (a takeover bid)

# Minimum average daily dollar-volume for a name to qualify as a sector-page
# "mover" (sectors.enrich) — per PAGE market key. Movers are trade candidates
# in the owner's eye, so illiquid names that spike on nothing are excluded.
SECTOR_MOVER_MIN_DVOL = {"asx": 1_000_000, "us": 10_000_000}
SECTOR_MOVER_MIN_DVOL_DEFAULT = 1_000_000

# ---------------------------------------------------------------------------
# MORNING PLAYS — the daily Discord digest of HIGH-CONVICTION VIVEK 5.0 setups
# (owner ask, 2026-09-08; scheduling reworked 2026-09-09). scripts/morning_plays
# reads the COMMITTED scan JSON (no scan, no Yahoo, no scan mutex) and posts to
# Discord. The name is historical -- ASX now goes out in the AFTERNOON.
#
# TWO MARKET-SPECIFIC SLOTS (owner, 2026-09-09), each sent once its market's
# closing scan is in: ASX from 16:30 Melbourne, NASDAQ + Crypto from 06:30.
# Crypto trades 24/7 but rides the US slot so both sides land in one message.
#
# DELAY-PROOF SCHEDULING (rebuilt 2026-09-10 after the first design missed a
# whole day). GitHub batches free-tier crons and delayed them 2-5 HOURS on
# 2026-09-09, so an hour-EQUALITY gate ("send only when it is exactly hour 16")
# no-op'd every delayed run and nothing was delivered. Instead: morning_plays.yml
# maps each cron to a slot NAME, and the run sends that slot when Melbourne is AT
# OR PAST the slot's target time today AND the slot has not already gone out today
# (a per-day marker in the sent-list cache). "at or past" tolerates any delay;
# the marker stops the slot's second DST superset cron -- and any repeat run in
# the window -- from double-sending. Net effect: each slot delivers exactly once
# per day, on the first run at/after its target, however late GitHub is.
#
# THE CHANNEL IS DELIBERATELY NEW, NOT A REVIVAL. Discord as an ALERT channel
# was ruled out 2026-08-27 ("get rid of the discord aspect, I will work on
# implementing something new in the future"), and tests/test_alert_credentials
# pins that the removed alert webhook (DISCORD_WEBHOOK_URL) never creeps back
# into a workflow or scanner/scripts. That pin's own docstring names the
# sanctioned path for the "something new": its OWN secret name. So this digest
# uses a SEPARATE secret and is a standalone content push, NOT routed through
# the severity/rate-limit alert router (a once-a-day digest is not an alert).
MORNING_PLAYS_WEBHOOK_ENV = "DISCORD_MORNING_WEBHOOK_URL"   # owner sets this secret
MORNING_PLAYS_TZ = "Australia/Melbourne"
# The named send slots. Each cron in morning_plays.yml maps to a slot NAME (not
# to a wall-clock hour), so GitHub delaying a cron by hours can no longer make it
# miss: the run sends its slot as long as Melbourne is AT OR PAST the slot's
# target time today and the slot has not already gone out today (a per-day marker
# in the sent-list). "at or past" (not "==") is the whole delay fix; the marker
# is what stops the slot's OTHER DST superset cron from double-sending. The
# floor is `hour`:`minute` together (morning_plays._slot_floor), so 16:30 and
# 06:30 Melbourne are the real floors; no message prints the time.
MORNING_PLAYS_SLOTS = {
    "asx": {"hour": 16, "minute": 30, "markets": ("asx",)},           # FLOOR: never before 16:30 Melbourne
    "us":  {"hour": 6,  "minute": 30, "markets": ("nasdaq", "crypto")},  # FLOOR: never before 06:30 Melbourne
}
# THE POST-CLOSE DATA GATE (2026-09-11). The slot floor above is a wall-clock
# floor; this is the gate that actually decides. A slot sends only once the scan
# it reads was GENERATED at/after the gating market's most recent weekday session
# close -- the 2026-09-11 06:35 US digest ran on time and read a 1:43pm New York
# MID-SESSION scan (the post-close scan committed at 07:06 Melbourne), so it
# missed the three names that set up in the last hours of trade and posted
# "nothing new". Keyed on the payload's own `generated_at` and the clock, both
# read in the market's own zone (never a fixed UTC offset -- the two sides
# change DST on different dates). Before the gate passes the run is a
# silent no-op that MARKS NOTHING, so the next trigger attempt retries -- the
# cron-job.org jobs are a ladder of attempts every 30 min after the close, and
# the first post-close one sends (the per-day marker silences the rest).
#   asx    16:40 Sydney   -- NOT the auction time. The closing auction prints
#                            ~16:10-16:12, but Yahoo's ASX feed runs ~20 min
#                            behind and `generated_at` is stamped AFTER a ~4-5
#                            min download. Measured 2026-10-05: the scan stamped
#                            16:32 (download from 16:28:52) still held the
#                            pre-auction price on 332 of 1,739 names (19%) and
#                            one digest name changed; 25 Sep (download from
#                            16:31) was final; 21 Sep (stamp 16:36) still had
#                            ~11% pre-final. Until 2026-10-06 this was 16:12,
#                            harmless only while evening heals rescanned the
#                            ASX; since scan_gate.py (2026-10-05) the first scan
#                            past this time IS the day's close and nothing
#                            rescans it, so it must mean "the data is final".
#                            16:40 = download from ~16:35, still inside the
#                            16:45 scan window. The on-time closing scan is
#                            cron-job.org's 16:40 Sydney 'scan ASX close' ping
#                            of /api/heartbeat (GitHub has not delivered
#                            scan.yml's closing crons since 18 Sep), backed by a
#                            17:20 Sydney heal probe, scan.yml's "41 5,6" and
#                            "57 5,6" crons and heals.
#   nasdaq 16:05 New York -- the bell is 16:00 and the closing cross is done by
#                            16:00:xx. NOT 16:15: scan.yml's only post-close
#                            NASDAQ scan is its hourly at 16:07 New York (20:07
#                            UTC under EDT, 21:07 UTC under EST -- the 16:45
#                            window shuts the next hourly out), so a later gate
#                            would refuse every session's one post-close scan
#                            and the US digest would never send.
# SESSION IN PROGRESS (2026-10-05). Before today's close the "latest close" is
# YESTERDAY's, so any scan from earlier in today's session used to pass. Under
# AEDT+EST the US slot's 06:30 Melbourne floor is 14:30 New York and the
# ladder's 20:15/20:45 UTC rungs are 15:15/15:45 New York -- the digest went out
# mid-session and marked itself done. So the gate also refuses while the session
# the slot OWES is running: a weekday between the gated market's OPEN
# (VIVEK_JOURNAL_SESSION, the canonical session table: ASX 10:00 Sydney, NASDAQ
# 09:30 New York) and the close above, for a session that opened at/before the
# slot's floor on that Melbourne date. One that opened after the floor is the
# NEXT slot's: under AEST+EDT, 23:30-23:59 Melbourne is 09:30-09:59 New York on
# the same date, and that evening's US slot still owes the previous session.
# The ASX slot's 16:30 floor sits before the 16:40 Sydney close (Melbourne and
# Sydney share their DST dates), so a rung between 16:30 and 16:40 is refused
# as "session running" and the next rung retries -- harmless.
# crypto trades 24/7 and rides the US slot ungated. `market` is the payload the
# gate reads (`<market>_vivek.json`'s generated_at) and the session it waits on.
# The ASX gate IS BAR_FINAL["asx"] (derived, REFINE200 #128); the US gate's
# 16:05 is the one deliberate exception to BAR_FINAL (reason above).
MORNING_PLAYS_SLOT_GATE = {
    "asx": {"market": "asx", "tz": BAR_FINAL["asx"][0],
            "hour": BAR_FINAL["asx"][1], "minute": BAR_FINAL["asx"][2]},
    "us":  {"market": "nasdaq", "tz": "America/New_York", "hour": 16, "minute": 5},
}
# IGNITION's backstop gate (scripts/ignition_due.py, stdlib only): {market:
# (timezone, hour, minute)} at which that market's daily bar is FINAL in the
# free feed, read in the market's own calendar so DST cannot move it. A
# backstop cron is skipped once the file on the branch was generated at/after
# the latest weekday instance of it. DERIVED, never retyped: it IS BAR_FINAL
# (ASX 16:40 Sydney, NASDAQ 16:30 New York). Crypto has no entry: its bar is
# final at 00:00 UTC and ignition.yml gates on the UTC date instead.
IGNITION_BAR_FINAL = dict(BAR_FINAL)
# The same table under a lens-neutral name, for a reader that is fenced off the
# Ignition lens's own tokens (tests/test_ignition_fences.py): the MOMENTUM due
# gate and forming-bar drop (REFINE200 #133/#173). It is BAR_FINAL -- one table,
# never retyped.
DAILY_BAR_FINAL = BAR_FINAL
# The IGNITION markets whose screen calls today's stock bar FORMING until its
# IGNITION_BAR_FINAL above, not until the VIVEK_JOURNAL_SESSION close: the
# closing cross and the delayed feed's volume land after the bell, so a run
# reading its clock between 16:00 and 16:30 New York (a GitHub cron hours late,
# a manual dispatch, a kick) would otherwise screen a not-final bar as
# COMPLETED -- a break on partial volume published as confirmed. NASDAQ only:
# moving the ASX to its 16:40 moves pinned ASX tests and its 06:24 UTC primary
# (16:24 AEST precedes that close) -- a separate change.
IGNITION_FORMING_UNTIL_BAR_FINAL = ("nasdaq",)
# A STALE TAPE (REFINE200 #134): a stock market's screen stamped after the
# close is still not "done" for scripts/ignition_due.py when more than this
# share of its screened names sit a bar behind the newest one any name has
# (`summary.bars.lagging` / `screened`), so its backstop crons re-screen. The
# page flags the same file STALE at the same share (ignition.js
# LAG_STALE_SHARE, pinned to this). Measured: a 20:30 New York NASDAQ screen
# had 1,302 of 1,427 names (91%) on the previous session's bar and read as
# done. Below the share, lagging names are context (Yahoo serves thin names
# late), not a re-run.
IGNITION_LAG_RERUN_SHARE = 0.5
# THE EVIDENCE VERDICT the panel prints beside the decision number (REFINE200
# #46), read off the replay's own versus.random_timing: P(no edge) over this,
# or a difference at or under zero, reads "no edge shown"; a 90% band that
# still reaches zero reads "not proven". DISPLAY ONLY -- nothing filters on it;
# ignition.js NO_EDGE_P mirrors it (pinned by tests/test_ignition_frontend.py).
# At the 2026-10 replays: NASDAQ P 0.236 -> no edge shown; crypto P 0.062 with
# a band from -0.06R -> not proven; the ASX P 0.009, band above zero -> neither.
IGNITION_NO_EDGE_P = 0.2
# {Melbourne local HOUR -> markets} for the legacy hour-gate fallback used only
# by a bare local run (no --slot, no --force); the scheduled path uses --slot.
MORNING_PLAYS_SCHEDULE = {v["hour"]: v["markets"] for v in MORNING_PLAYS_SLOTS.values()}
# Every market any slot sends, in printed order, de-duplicated. Derived so the
# slots stay the single source of truth (a manual --force test sends this union;
# build_messages labels the empty case from the live slot's keys).
MORNING_PLAYS_MARKETS = tuple(dict.fromkeys(
    m for v in MORNING_PLAYS_SLOTS.values() for m in v["markets"]))
# Don't repeat a ticker the digest already SENT within this many days -- the
# reader charts each name, so a name should not be re-shared while its weekly
# setup persists (weekly setups stay valid for days/weeks, so without this the
# same names recur morning after morning). Counted from when it was SENT, not
# from when it went high-conviction: a name reappears once the gap passes, if
# still qualifying. State is a small actions/cache file (below) -- the same
# ephemeral cross-run pattern as the watchdog state -- so the JOB STAYS
# READ-ONLY to the repo. Only ACTUALLY-DELIVERED tickers are recorded, so a
# failed post never silently buries a name. 0 = no dedup (repeat freely).
MORNING_PLAYS_DEDUP_DAYS = 7
MORNING_PLAYS_SEEN_FILE = ".cache/morning_plays_sent.json"
# False = LONG high-conviction plays only (a tight, focused list, ~7/day).
# True = ALSO every plain LONG A+ play (~100/day across ASX+NASDAQ) -- a much
# longer watchlist, chunked across several Discord posts. Shorts and
# funds/REITs (is_product) are excluded either way.
MORNING_PLAYS_INCLUDE_ALL_APLUS = False
MORNING_PLAYS_UA = "vivek5-morning/1.0"   # named UA — Discord 403s Python's default
# A stale scan (weekend / dropped cron) still sends, but says so: flag a market
# whose newest scan is older than this many hours.
MORNING_PLAYS_STALE_H = 20.0
# Absolute URL of the deployed app, for a "open the SCAN page" link in the
# digest. Empty = omit the link (a dead link is worse than none). It IS
# SITE_URL (REFINE200 #129): it sat empty for a month while SITE_URL held the
# address, so the digest never carried its link. A custom domain is then a
# one-line change to SITE_URL.
MORNING_PLAYS_APP_URL = SITE_URL


# ----------------------------------------------------------------------------
# BEST BUYS -- a watchlist of the chart shapes the owner picks by eye
# (2026-12-26, docs/BEST_BUYS_BRIEF_2026-12-26.md). REPORT-ONLY: nothing in the
# trade path, the grades, confluence or the digest reads a name below
# (tests/test_best_buys_fences.py, both ways). It is NOT an edge: his two blind
# chart tests of 26 Dec ended "a hint" and "no edge shown", so the page never
# ranks, colours or words a row as better than another. The numbers are his
# own picks measured (420 test charts), then the draft he marked on 34 live
# charts (still coiled 10 of 10, broke and retesting 13 of 24); the retest
# half carries no "too extended" cap because no single number separated his
# yes from his no. A change to any rule number bumps BEST_BUYS_RULESET_VERSION
# (1.2.0: the weekly list, below; the daily rules and numbers did not move).
BEST_BUYS_RULESET_VERSION = "1.2.0"
BEST_BUYS_MARKETS = ("asx", "nasdaq")     # the two he asked for; no crypto
# THE TWO TIMEFRAMES (owner, 2026-12-29: "Cant we make this scanner on the best
# buys page toggle between a weekly and daily"; ruleset 1.2.0). The first is the
# list the lens was built on and the one a run must publish; the weekly list is
# THE SAME RULES AND THE SAME NUMBERS READ IN WEEKS (a 50-week average, a
# 60-week range, a closing high 1 to 10 weeks ago), on weekly bars made from
# the SAME completed daily bars: one download a run, never a second one. Three
# things about the weekly list are decisions, written here once:
#   * its last bar is THE WEEK SO FAR (Monday to the last completed daily bar),
#     as on any weekly chart, so both lists read the same latest close;
#   * liquidity is NOT read in weeks: the turnover floor and the untraded-day
#     count stay the daily ones (a share either trades enough or it does not);
#   * no number was re-tuned for weeks. Over the last 200 sessions of the
#     stored ASX prices the same numbers listed about as many names a day on
#     weekly bars (12.4% of the liquid ones) as on daily bars (12.6%); over
#     the last 500, a few more (16.9% against 14.6%). Funds counted in both.
# He has marked no weekly chart: like the daily list it is a watchlist, never
# an edge. The names are yfinance's interval names; the page's table of what
# each is called is held to this tuple by tests/test_best_buys_weekly.py.
BEST_BUYS_TIMEFRAMES = ("1d", "1wk")
BEST_BUYS_DATA_PERIOD = "5y"     # daily bars asked for: about 260 weeks, which the weekly
                                 # list's 200-week ATR history and its warm-up need (the
                                 # daily list reads the same frames; it needed 2y)
BEST_BUYS_MIN_BARS = 120         # fewer completed bars OF THE LIST'S OWN TIMEFRAME = not
                                 # screened (60-bar range, 50-bar average, RSI/ATR warm-up,
                                 # and a history for the ATR rank): 120 days, or 120 weeks
BEST_BUYS_MAX_DATA_AGE_DAYS = 3  # a frame whose last bar is older, and older than the newest
                                 # finished session, is skipped: no fresh-looking row off old bars

# LIQUIDITY (each market's own currency). ALWAYS read on daily bars, on both timeframes.
BEST_BUYS_TURNOVER_LEN = 20                      # days in the average turnover
BEST_BUYS_MIN_TURNOVER = {"asx": 300_000.0,      # A$ a day
                          "nasdaq": 3_000_000.0}   # US$ a day
BEST_BUYS_ZERO_VOL_LEN = 20                      # days looked at for untraded days
BEST_BUYS_MAX_ZERO_VOL_DAYS = 1                  # at most this many of them with no volume

# STRONG -- both halves need all of these. From here down every length is in BARS of the
# list's own timeframe: days on the daily list (as the comments word it), weeks on the weekly.
BEST_BUYS_SMA_FAST = 20
BEST_BUYS_SMA_SLOW = 50                          # close above the 50-day simple average
BEST_BUYS_MIN_CLOSE_VS_FAST = 0.99               # close at or above 0.99 x the 20-day
BEST_BUYS_RANGE_LEN = 60                         # the high-low range, and the closing high
BEST_BUYS_MIN_RANGE_POS = 0.55                   # (close - low) / (high - low) of that range
BEST_BUYS_RSI_LEN = 14
BEST_BUYS_RSI_MIN = 48.0
BEST_BUYS_RSI_MAX = 72.0

# STILL COILED -- strong, quiet, and not at its high
BEST_BUYS_COIL_MIN_CHANGE_PCT = -1.0             # change over CHANGE_LEN days must be ABOVE this
BEST_BUYS_CHANGE_LEN = 5                         # (and the close above the 20-day, not just 0.99 x)
BEST_BUYS_COIL_MIN_BARS_SINCE_HIGH = 10          # the closing high is MORE than this many bars ago
BEST_BUYS_COIL_MIN_BELOW_HIGH_PCT = 2.0          # close at least this far under it
BEST_BUYS_ATR_LEN = 14
BEST_BUYS_ATR_RANK_WINDOW = 200                  # "its own history": the ATR% of the last 200 bars
BEST_BUYS_ATR_RANK_MIN_PERIODS = 100             # (the draft he marked ran on about 220 bars a name)
BEST_BUYS_COIL_MAX_ATR_RANK = 0.50               # ATR% in the lower half of that history
BEST_BUYS_EMAS = (9, 26, 43)
BEST_BUYS_COIL_MAX_EMA_SPREAD_PCT = 6.0          # the three within this % of the price of each other

# BROKE AND RETESTING -- strong, a fresh closing high, now a little under it
BEST_BUYS_RETEST_MIN_BARS_SINCE_HIGH = 1         # the closing high is 1..10 bars ago
BEST_BUYS_RETEST_MAX_BARS_SINCE_HIGH = 10
BEST_BUYS_RETEST_MIN_BELOW_HIGH_PCT = 1.0        # close now 1% to 9% under it
BEST_BUYS_RETEST_MAX_BELOW_HIGH_PCT = 9.0

# THE PAGE'S MINI CHARTS -- display only (candles, the 20- and 50-day averages, volume:
# what he judged the test charts on). Same contract as the Ignition sidecar. On the weekly
# list the same counts are weeks: 90 weekly candles, the 20- and 50-week averages.
BEST_BUYS_CHART_BARS = 90        # the 60-bar range and half as much again before it
BEST_BUYS_CHART_SMAS = (BEST_BUYS_SMA_FAST, BEST_BUYS_SMA_SLOW)
BEST_BUYS_CHART_SIG_FIGS = 5     # significant figures, never fixed decimals (sub-cent ASX prices)
BEST_BUYS_CHART_VOL_SCALE = 100  # volume as 0..100 of the window's loudest bar
# Display names of the GICS-11 buckets the sector groups use (VIVEK_BOT_SECTOR_GICS's
# values; a blank bucket is shown as BEST_BUYS_NO_SECTOR). Held to that table by test.
BEST_BUYS_SECTOR_NAMES = {
    "communication services": "Communication services",
    "consumer discretionary": "Consumer discretionary",
    "consumer staples": "Consumer staples",
    "energy": "Energy",
    "financials": "Financials",
    "health care": "Health care",
    "industrials": "Industrials",
    "information technology": "Information technology",
    "materials": "Materials",
    "real estate": "Real estate",
    "utilities": "Utilities",
}
BEST_BUYS_NO_SECTOR = "No sector listed"

# Funds and trusts are left out of the list (owner, 2026-12-26: "Leave funds
# and trusts out"; ruleset 1.1.0). A row is a product when its sector label
# holds a REIT hint, is one of the no-operating-sector labels (the ASX files
# its ETFs, LICs and income trusts there), or its name holds one of the fund
# words as a WHOLE word or matches PRODUCT_NAME_PATTERNS above. The three word
# lists are the bot's own, COPIED: this lens must not import scanner/broker, so
# tests/test_best_buys_products.py reads vivek_bot.py as source and fails when
# they drift. A blank sector is NOT a product (about 300 NASDAQ names have
# none). Report only: nothing in the trade path reads these.
BEST_BUYS_EXCLUDE_PRODUCTS = True
BEST_BUYS_FUND_NAME_KEYWORDS = ("REIT", "TRUST", "FUND", "ETF", "SPDR", "ISHARES",
                                "VANGUARD", "BETASHARES", "VANECK", "GLOBAL X")
BEST_BUYS_FUND_SECTOR_HINTS = ("reit", "real estate investment trust")
BEST_BUYS_NON_OPERATING_SECTORS = frozenset({"not applicable", "not applic", "n/a"})


# ---------------------------------------------------------------------------
# SECTOR LABELS -- the one word on the small grey pill beside a ticker: GOLD,
# COPPER, FINANCIALS (owner, 2027-01-01: "We need each ticker to state which
# SECTOR it belongs to"). DISPLAY ONLY: scanner/sector_labels.py is the one
# module that reads a name below, and nothing that decides, sizes, grades or
# caps a trade may (tests/test_sector_labels.py, both ways). The bot's
# 6-per-sector cap keeps its own words: VIVEK_BOT_SECTOR_GICS over
# data/sector_map.json, which this block never reads, writes or moves.
# Who carries which label is data/sector_labels.json, checked by hand. These
# tables only name a listing that is not in it yet.
# ---------------------------------------------------------------------------
SECTOR_LABEL_MARKETS = ("asx", "nasdaq")       # no label on a coin (his answer)
# The only words a pill may carry: what it digs or pumps, then one broad word for everybody else.
SECTOR_LABELS = (
    "GOLD", "SILVER", "COPPER", "ZINC", "NICKEL", "COBALT", "IRON ORE", "LITHIUM", "RARE EARTHS",
    "URANIUM", "TIN", "TUNGSTEN", "ANTIMONY", "NIOBIUM", "TANTALUM", "MANGANESE", "VANADIUM",
    "TITANIUM", "PLATINUM", "ALUMINIUM", "MINERAL SANDS", "GRAPHITE", "POTASH", "PHOSPHATE",
    "SILICA", "KAOLIN", "FLUORSPAR", "DIAMONDS",
    "MINING",                   # something too rare for a word of its own, or no main one: `also` says what
    "MINING SERVICES", "STEEL", "OIL & GAS", "COAL", "HELIUM", "HYDROGEN", "CLEAN ENERGY",
    "ENERGY",                   # only for a listing nobody has looked at yet: see "energy" below
    "FINANCIALS", "CRYPTO", "TECH", "HEALTH CARE", "RETAIL", "CONSUMER", "FOOD & DRINK",
    "FARMING", "LEISURE", "EDUCATION", "MEDIA", "TELCO", "PROPERTY", "BUILDING",
    "INDUSTRIALS", "TRANSPORT", "AUTOS", "UTILITIES", "MATERIALS", "ETF", "FUND",
)
# The exchange's own group (lower case; the ASX's industry groups, then Yahoo's
# sector names for NASDAQ) -> the broad word, for a name nobody has labelled
# yet. "" = the group says nothing, so no pill. Every key of VIVEK_BOT_SECTOR_GICS
# is here, held by test and never read from it; a key only the words need goes here
# alone, because that table decides which shares count together for the bot's limit.
SECTOR_LABEL_GROUPS = {
    "energy": "ENERGY",         # 70 of its 123 ASX names are oil and gas, 19 uranium, the rest a dozen other things
    "materials": "MINING",      # 717 of its 774 ASX names dig something
    "capital goods": "INDUSTRIALS",
    "commercial & professional services": "INDUSTRIALS",
    "transportation": "TRANSPORT",
    "automobiles & components": "AUTOS",
    "consumer durables & apparel": "CONSUMER",
    "consumer services": "LEISURE",
    "consumer discretionary distribution & retail": "RETAIL",
    "retailing": "RETAIL",
    "consumer staples distribution & retail": "RETAIL",
    "food & staples retailing": "RETAIL",
    "food, beverage & tobacco": "FOOD & DRINK",
    "household & personal products": "CONSUMER",
    "health care equipment & services": "HEALTH CARE",
    "pharmaceuticals, biotechnology & life sciences": "HEALTH CARE",
    "banks": "FINANCIALS",
    "financial services": "FINANCIALS",
    "diversified financials": "FINANCIALS",
    "insurance": "FINANCIALS",
    "software & services": "TECH",
    "technology hardware & equipment": "TECH",
    "semiconductors & semiconductor equipment": "TECH",
    "telecommunication services": "TELCO",
    "media & entertainment": "MEDIA",
    "utilities": "UTILITIES",
    "equity real estate investment trusts (reits)": "PROPERTY",
    "real estate management & development": "PROPERTY",
    "not applic": "FUND",
    "class pend": "",
    "basic materials": "MATERIALS",
    "industrials": "INDUSTRIALS",
    "consumer cyclical": "CONSUMER",
    "consumer defensive": "FOOD & DRINK",
    "healthcare": "HEALTH CARE",
    "technology": "TECH",
    "communication services": "MEDIA",
    "real estate": "PROPERTY",
}
# The word -> the exchange sector it belongs under, as BEST_BUYS_SECTOR_NAMES keys them
# (held by test). The Best buys page files a card under it when the list has no sector for
# the name, about one NASDAQ name in five. "" = a fund, which has none.
SECTOR_LABEL_HOMES = {
    **dict.fromkeys(("GOLD", "SILVER", "COPPER", "ZINC", "NICKEL", "COBALT", "IRON ORE", "LITHIUM", "RARE EARTHS",
                     "TIN", "TUNGSTEN", "ANTIMONY", "NIOBIUM", "TANTALUM", "MANGANESE", "VANADIUM", "TITANIUM",
                     "PLATINUM", "ALUMINIUM", "MINERAL SANDS", "GRAPHITE", "POTASH", "PHOSPHATE", "SILICA", "KAOLIN",
                     "FLUORSPAR", "DIAMONDS", "MINING", "STEEL", "MATERIALS"), "materials"),
    **dict.fromkeys(("URANIUM", "OIL & GAS", "COAL", "HELIUM", "HYDROGEN", "ENERGY"), "energy"),
    **dict.fromkeys(("MINING SERVICES", "CLEAN ENERGY", "BUILDING", "INDUSTRIALS", "TRANSPORT"), "industrials"),
    **dict.fromkeys(("FINANCIALS", "CRYPTO"), "financials"),
    **dict.fromkeys(("RETAIL", "CONSUMER", "LEISURE", "EDUCATION", "AUTOS"), "consumer discretionary"),
    **dict.fromkeys(("FOOD & DRINK", "FARMING"), "consumer staples"),
    **dict.fromkeys(("MEDIA", "TELCO"), "communication services"),
    "TECH": "information technology", "HEALTH CARE": "health care", "PROPERTY": "real estate",
    "UTILITIES": "utilities", "ETF": "", "FUND": "",
}
# The groups whose names dig or pump something, so a word in the company's name
# or in its description says which (a listing still waiting for its group too).
# Anywhere else a word proves nothing: Platinum Asset Management is a fund
# manager and Gold Coast is a place.
SECTOR_LABEL_DIG_GROUPS = ("materials", "energy", "class pend", "basic materials")
# Yahoo's industry, where it says more than the group does. NASDAQ's own list has
# no groups, so there it decides the broad words too: of the names Yahoo knows, a
# listing is named as a person named it 89 times in 100 (73 on Yahoo's sector alone). Yahoo writes
# the others with " - " in them and yfinance's own list with a long dash: none of
# those is needed here, and none may be added without folding the dash.
SECTOR_LABEL_INDUSTRIES = {
    "gold": "GOLD", "silver": "SILVER", "copper": "COPPER", "aluminum": "ALUMINIUM",
    "steel": "STEEL", "coking coal": "COAL", "thermal coal": "COAL", "uranium": "URANIUM",
    "oil & gas drilling": "OIL & GAS", "oil & gas e&p": "OIL & GAS",
    "oil & gas equipment & services": "OIL & GAS", "oil & gas integrated": "OIL & GAS",
    "oil & gas midstream": "OIL & GAS", "oil & gas refining & marketing": "OIL & GAS",
    "other industrial metals & mining": "MINING", "other precious metals & mining": "MINING",
    "solar": "CLEAN ENERGY", "telecom services": "TELCO", "internet content & information": "TECH",
    "restaurants": "FOOD & DRINK", "farm products": "FARMING", "education & training services": "EDUCATION",
    "household & personal products": "CONSUMER",
    **dict.fromkeys(("specialty retail", "internet retail", "apparel retail", "discount stores", "grocery stores",
                     "pharmaceutical retailers"), "RETAIL"),
    **dict.fromkeys(("auto manufacturers", "auto parts", "auto & truck dealerships", "recreational vehicles"), "AUTOS"),
    **dict.fromkeys(("airlines", "airports & air services", "trucking", "railroads", "marine shipping",
                     "integrated freight & logistics"), "TRANSPORT"),
    **dict.fromkeys(("travel services", "lodging", "resorts & casinos", "gambling"), "LEISURE"),
    **dict.fromkeys(("residential construction", "building products & equipment", "building materials"), "BUILDING"),
}
# What names the metal, whole words, any case. The one met FIRST in a text wins.
SECTOR_LABEL_WORDS = (
    ("IRON ORE", r"iron ore|magnetite|hematite"),
    ("RARE EARTHS", r"rare[- ]earths?|scandium|neodymium|praseodymium"),
    ("MINERAL SANDS", r"mineral sands?|zircon|rutile|ilmenite"),
    ("GOLD", r"gold(?:fields?)?"),
    ("SILVER", r"silver"),
    ("COPPER", r"copper"),
    ("URANIUM", r"uranium"),
    ("LITHIUM", r"lithium|spodumene"),
    ("NICKEL", r"nickel"),
    ("COBALT", r"cobalt"),
    ("TUNGSTEN", r"tungsten"),
    ("ANTIMONY", r"antimony"),
    ("GRAPHITE", r"graphite"),
    ("ZINC", r"zinc|lead"),
    ("TIN", r"tin"),
    ("MANGANESE", r"manganese"),
    ("VANADIUM", r"vanadium"),
    ("PLATINUM", r"platinum|palladium"),
    ("ALUMINIUM", r"bauxite|alumina|alumini?um"),
    ("NIOBIUM", r"niobium"),
    ("TANTALUM", r"tantalum"),
    ("TITANIUM", r"titanium"),
    ("POTASH", r"potash"),
    ("PHOSPHATE", r"phosphate"),
    ("SILICA", r"silica"),
    ("KAOLIN", r"kaolin|halloysite"),
    ("FLUORSPAR", r"fluorspar|fluorite"),
    ("DIAMONDS", r"diamonds?"),
    ("COAL", r"coal"),
    ("HELIUM", r"helium"),
    ("HYDROGEN", r"natural hydrogen"),
    ("OIL & GAS", r"oil|gas|petroleum"),
)
# Yahoo is asked for at most this many company profiles a run, one at a time.
# About 5 codes a week are new on the ASX and 2 on NASDAQ (Oct to Dec 2026);
# 3,462 profiles read on 1 Jan 2027 at this kind of pace, none refused.
SECTOR_LABEL_ASK_MAX = 5
SECTOR_LABEL_ASK_PACE_S = 1.2
SECTOR_LABEL_ASK_BUDGET_S = 20   # no new question after this long: one that hangs takes yfinance 30 s to give up,
#                                  and the scan's step is cut off at 60, before anything it learned is kept
SECTOR_LABEL_REASK_DAYS = 7      # a profile with nothing in it yet is asked for again after this
