"""VIVEK-native paper-trade journal — realistic intraday forward test.

This measures the trigger-based system the way it would actually be traded:

  * Trades are only OPENED during the live (delayed) market session — ASX
    10:00–16:00 AEST shifted +15 min for the ~15-min feed delay, etc.
  * Entry is the DELAYED INTRADAY PRICE at the moment the setup is taken during
    the session — not the historical trigger-bar close. The structural stop and
    TP1/TP2/TP3 come from the same per-timeframe plan the row/chart/bot use.
  * Every market-hours scan then marks each open trade to the observed intraday
    price: it books a scale-out when price reaches a TP, moves the SL by the 5.0
    rules (BE at TP1, locked structure at TP2, never adverse), and closes at the
    observed price when the stop is hit. MAE/MFE and realized R are recorded.

So entries and exits both use the delayed intraday prices a manual trader would
actually see and act on — there is no look-ahead into a daily bar's full range.

Single source of truth: it consumes the SAME per-timeframe plans the row, chart
and bot use (row["plans"][tf]) — it never recomputes a level.
"""

import datetime as dt
import json
import logging
import pathlib
from zoneinfo import ZoneInfo

from . import config
from .broker.vivek_bot import manage_position, _is_fund_or_reit
from .journal_common import atomic_write
from .time_stop import time_stop_due  # noqa: F401  (re-exported; the one definition, stdlib-only)

log = logging.getLogger(__name__)

ROOT = pathlib.Path(__file__).resolve().parents[1]
JOURNAL_FILE = ROOT / "journal" / "vivek_journal.json"
PUBLIC_FILE = ROOT / "public" / "data" / "vivek_journal.json"

JOURNAL_VERSION = 2                 # v2 = intraday entry/exit pricing + market-hours gate
TIMEFRAMES = ("1D", "1W")          # 4H is browser-only (no server-side intraday)
MAX_CLOSED = 4000


# ── execution-cost model (fees + slippage) ───────────────────────────────────
# Costs are modelled as an R-drag derived from a trade's own fills, so prices
# (and therefore the gross R mechanics + their tests) are untouched and only the
# NET realized_r reflects the drag. Pass costs=None to run cost-free.

def costs_for(market: str | None) -> tuple[float, float] | None:
    """(slippage_frac, commission_frac) for a market, or None when costs are off."""
    if not config.VIVEK_COSTS_ENABLED:
        return None
    slip = config.VIVEK_SLIPPAGE_BPS.get(market, config.VIVEK_SLIPPAGE_BPS["default"])
    comm = config.VIVEK_COMMISSION_BPS.get(market, config.VIVEK_COMMISSION_BPS["default"])
    return (slip / 10_000.0, comm / 10_000.0)


#: Exit reasons that fill as a RESTING LIMIT and therefore pay no slippage.
#: This is the closed set the whole cost model turns on, so it is named here
#: rather than inlined — see `_cost_r` for why the test is written as "not in
#: this set" instead of "in the market set".
_LIMIT_EXIT_REASONS = ("tp1", "tp2", "tp3")


def _cost_r(trade: dict, slip_frac: float, comm_frac: float) -> float:
    """Round-trip cost of a trade expressed in R (risk multiples).

    Entry is a market fill → pays slippage + commission on the full position.
    Each exit pays commission on its booked fraction; only a market exit also
    pays slippage — a resting TP limit fills at its own level.

    TOP100 #74 — the test used to be
    ``startswith(("stop", "time", "manual"))``, an allow-list of the MARKET
    fills, and it was incomplete. Every ``"reason"`` ever written to an exit
    record, enumerated from the tree rather than remembered: ``stop``
    (``vivek_journal.py``, the ``_mark`` stop branch — note this covers TRAILED
    closes too, since only the trade-level ``exit_reason`` becomes ``"trail"``),
    ``tp1``/``tp2``/``tp3`` (``_mark``'s scale branch), ``time``
    (``vivek_run``'s time-stop), ``manual`` (``vivek_run``'s hand close), and
    ``eod`` (``vivek_backtest._force_close``). ``eod`` matched nothing, so the
    backtest's forced end-of-sample closes — a market exit if anything is —
    were priced as resting limits and paid commission only.

    The fix is to INVERT the test rather than append ``"eod"`` to the list,
    and the inversion is the point. An allow-list of market fills fails toward
    the CHEAP side: a reason string added later (a new exit path, a renamed
    one) silently under-charges, understating cost and overstating every R,
    win rate and expectancy computed from it — and it does so quietly, because
    nothing downstream can tell an under-charged trade from a good one. The
    resting-limit set is genuinely closed by contrast: a limit exit is a TP
    rung, all three are written by one branch of one function, and a fourth
    rung would be a deliberate change to the ladder. So the unknown case now
    lands on the EXPENSIVE side, where it shows up as a cost that is too high
    — visible, conservative, and the direction a loss guard should err in.

    ``startswith`` is kept over ``in`` because that is what the original did
    and the reasons are written bare; a future ``"tp1_partial"`` should still
    read as the limit it is.
    """
    entry, risk = trade.get("entry"), trade.get("risk")
    if not risk or risk <= 0 or not entry:
        return 0.0
    cost_price = entry * (slip_frac + comm_frac)                  # entry: full size, market
    for ex in trade.get("exits", []):
        frac = ex.get("pct", 0.0)
        px = ex.get("price", entry)
        is_market = not str(ex.get("reason", "")).startswith(_LIMIT_EXIT_REASONS)
        cost_price += frac * px * (comm_frac + (slip_frac if is_market else 0.0))
    return cost_price / risk


def _apply_costs(trade: dict, costs: tuple[float, float] | None) -> None:
    """Set gross_r / cost_r / net realized_r on the trade from its accumulated R."""
    gross = trade.get("gross_r", trade.get("realized_r", 0.0))
    trade["gross_r"] = round(gross, 4)
    trade["cost_r"] = round(_cost_r(trade, *costs), 4) if costs else 0.0
    trade["realized_r"] = round(trade["gross_r"] - trade["cost_r"], 4)


def _load() -> dict:
    if JOURNAL_FILE.exists():
        try:
            j = json.loads(JOURNAL_FILE.read_text(encoding="utf-8"))
            j.setdefault("open", [])
            j.setdefault("closed", [])
            return j
        except Exception as e:
            # A corrupt/half-written file must never crash the run or be silently
            # overwritten — park it for inspection and start from a clean book.
            #
            # BUT IT MUST NOT BE SILENT EITHER (2026-07-28). Parking + a WARNING
            # log line is a complete recovery on paper and a complete
            # disappearance in practice: the run goes green, the file it starts
            # from is empty, and the only notice is one line inside a finished
            # Actions run nobody opens because nothing looked wrong. Compare
            # vivek_run.py, which hits the same condition and fails LOUD. The
            # two paths reading corrupted state should not disagree about
            # whether that is worth telling somebody. `scan_error` is CRITICAL,
            # rate limit 0.
            bad = JOURNAL_FILE.with_suffix(".corrupt.json")
            try:
                JOURNAL_FILE.replace(bad)
                log.error("vivek journal CORRUPT - parked at %s, starting fresh "
                          "from an EMPTY book (%s)", bad.name, e)
            except Exception as move_err:
                log.error("vivek journal CORRUPT and could not be parked (%s) - "
                          "starting fresh from an EMPTY book (%s)", move_err, e)
            try:
                from scanner.broker.alert_router import smart_send as _smart
                _smart("scan_error",
                       "VIVEK journal file was corrupt — starting from empty",
                       f"{JOURNAL_FILE.name} would not parse ({e}). Parked as "
                       f"{bad.name}; this run began from an EMPTY book, so any "
                       f"state it held is not in play until the file is restored.")
            except Exception as alert_err:
                log.warning("could not send journal-corrupt alert: %s", alert_err)
    return {"version": JOURNAL_VERSION, "open": [], "closed": []}


def _save(j: dict) -> None:
    j["version"] = JOURNAL_VERSION
    j["updated_at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    if len(j["closed"]) > MAX_CLOSED:
        j["closed"] = j["closed"][-MAX_CLOSED:]
    j["expectancy"] = expectancy(j["closed"])
    payload = json.dumps(j, indent=2)
    atomic_write(JOURNAL_FILE, payload)
    atomic_write(PUBLIC_FILE, payload)


def _trade_id(symbol: str, direction: str, tf: str, entry_day: str) -> str:
    return f"{symbol}:{direction}:{tf}:{entry_day}"


def market_open(market_key: str, now: dt.datetime) -> bool:
    """Is `market_key` inside its delay-adjusted trading session at `now`?

    `now` must be timezone-aware in the market's own timezone. Crypto (session
    None) is always open; stock markets are closed on weekends and, with
    config.VIVEK_BOT_HOLIDAY_GATE (audit B4, 2026-12-02; hc4-3 candidate), on
    every date config.MARKET_HOLIDAYS lists for them (market-local date). Past
    MARKET_HOLIDAYS_COVERED_THROUGH the table is silent: fail OPEN, one WARNING.
    With the same gate, a config.MARKET_EARLY_CLOSES date ends the session at
    its scheduled early close + VIVEK_JOURNAL_FEED_DELAY_MIN (owner ruling,
    2026-12-02: ASX 14:10 -> 14:25 Sydney, US 13:00 -> 13:15 New York).
    """
    if not config.VIVEK_JOURNAL_MARKET_HOURS:
        return True
    sess = config.VIVEK_JOURNAL_SESSION.get(market_key)
    if sess is None:
        return True                                  # 24/7 (crypto)
    if now.weekday() >= 5:
        return False                                 # weekend
    if config.VIVEK_BOT_HOLIDAY_GATE:
        iso = now.date().isoformat()
        if iso > str(config.MARKET_HOLIDAYS_COVERED_THROUGH):
            warned = market_open.__dict__.setdefault("holiday_table_warned", set())
            if market_key not in warned:             # ONE warning per market per process
                warned.add(market_key)
                log.warning("market_open [%s]: %s is past the holiday table (covers to %s)"
                            " - holidays NOT checked; extend config.MARKET_HOLIDAYS",
                            market_key, iso, config.MARKET_HOLIDAYS_COVERED_THROUGH)
        elif iso in (config.MARKET_HOLIDAYS.get(market_key) or {}):
            return False                             # exchange holiday
    oh, om, ch, cm = sess
    if config.VIVEK_BOT_HOLIDAY_GATE:
        # Owner ruling 2026-12-02: on a MARKET_EARLY_CLOSES day the session
        # ends at the scheduled early close (+ the same feed delay below).
        from .market_calendar import early_close
        ch, cm = early_close(market_key, now.date()) or (ch, cm)
    delay = config.VIVEK_JOURNAL_FEED_DELAY_MIN
    open_min = oh * 60 + om + delay
    close_min = ch * 60 + cm + delay
    cur = now.hour * 60 + now.minute
    return open_min <= cur <= close_min


def _r_of(price, entry, risk, is_long):
    return (price - entry) / risk if is_long else (entry - price) / risk


def _excursion(trade: dict, price: float) -> None:
    """Fold one price the trade was actually marked or filled at into its
    running MAE/MFE, and re-derive mae_r/mfe_r from them.

    REFINE200 #144. `_mark` was the only writer, and it only runs in session, so
    two kinds of price the book really used never reached these fields: a mark
    ACCEPTED outside the session (the closing scan's close -- it becomes
    last_mark, unreal_r and the guard's day reference) and a hand close's exit
    fill. The live book showed both: closed rows whose exit sat beyond their
    own MFE (RHC 51.53 vs mfe 51.17) or MAE (WHI), and day_marks below the
    recorded MAE. mae_r/mfe_r feed the live-vs-backtest MAE comparison, so the
    gap biased it toward zero. Stored to 8 dp like every other price (the
    frames are float32-derived, so an unrounded copy reads 24.3799991607666).
    """
    px = float(price)
    is_long = trade.get("direction") == "long"
    mfe = trade.get("mfe", px)
    mae = trade.get("mae", px)
    trade["mfe"] = round(max(mfe, px) if is_long else min(mfe, px), 8)
    trade["mae"] = round(min(mae, px) if is_long else max(mae, px), 8)
    entry, risk = trade.get("entry"), trade.get("risk") or 0.0
    if entry is not None and risk > 0:
        trade["mae_r"] = round(_r_of(trade["mae"], entry, risk, is_long), 3)
        trade["mfe_r"] = round(_r_of(trade["mfe"], entry, risk, is_long), 3)


#: Fields that describe an OPEN position's live mark and nothing else. They are
#: dropped when a row closes (REFINE200 #24): left behind they froze at the
#: last pre-close run on every closed row (all 111 at the time), a second,
#: contradictory P&L beside realized_r. Nothing reads them off a closed row --
#: every reader (journal.js, app.js, recs.js, stalled.js, the tide script,
#: data.held_price_kwargs) walks the OPEN list.
#: `day_marks` is deliberately NOT here: the loss guard's closed leg
#: (vivek_guard.ref_price(..., closed=True), REFINE200 #14) measures the
#: closing day from the mark the trade carried INTO it. Dropping it at close
#: would fall back to last_mark -- the exit itself on a stop -- and the
#: closing day's loss would vanish from the daily guard.
_OPEN_ONLY_FIELDS = ("unreal_r", "unreal_usd")


def _close_remaining(trade: dict, price: float, day: str, reason: str,
                     costs: tuple[float, float] | None,
                     exit_reason: str | None = None) -> None:
    """Close `trade` at `price`: book the un-booked remainder, stamp exit_*, net costs.

    ONE WRITER (REFINE200 #92). The same accounting -- remaining -> exits ->
    gross_r -> booked_pct -> status/exit_* -> costs -> hold_days -- was typed
    out three times: the stop branch of `_mark` below, vivek_run's time stop
    and vivek_run's hand close. Three copies of a close are three chances for
    one path to book a trade differently from the others, and the track record
    cannot tell which path closed a row by reading its numbers.

    `reason` names the exit RECORD, i.e. what filled the remainder (a market
    fill: "stop" / "time" / "manual"); `exit_reason` is the trade-level verdict
    when it differs ("trail" / "target" on a stop fill, or a caller's label on a
    hand close). Both default to the same string.

    The exit fill is folded into MAE/MFE (#144) and the open-only mark fields
    are dropped (#24) -- for closes from now on; closed rows are never edited.
    """
    _excursion(trade, price)
    is_long = trade.get("direction") == "long"
    remaining = round(1.0 - (trade.get("booked_pct") or 0.0), 6)
    trade.setdefault("gross_r", trade.get("realized_r", 0.0))
    if remaining > 1e-9:
        trade.setdefault("exits", []).append(
            {"reason": reason, "price": round(price, 8), "pct": remaining, "date": day})
        trade["gross_r"] = round(
            trade["gross_r"] + remaining * _r_of(price, trade["entry"], trade["risk"], is_long), 4)
        trade["booked_pct"] = 1.0
    trade["status"] = "closed"
    trade["exit_price"] = round(price, 8)
    trade["exit_date"] = day
    trade["exit_reason"] = exit_reason or reason
    _apply_costs(trade, costs)
    try:
        trade["hold_days"] = (dt.date.fromisoformat(day)
                              - dt.date.fromisoformat(trade["entry_date"])).days
    except Exception:
        trade["hold_days"] = None
    for k in _OPEN_ONLY_FIELDS:
        trade.pop(k, None)


def _snapshot(row: dict, tf: str, plan: dict, market: str,
              entry_price: float, day: str) -> dict | None:
    """Open a paper trade at the current delayed intraday price.

    Returns None to "not chase" — when the move has already played out (price at
    or beyond TP1) or the entry would be on the wrong side of the stop.
    """
    direction = "short" if str(row.get("dir", "LONG")).upper() == "SHORT" else "long"
    is_long = direction == "long"
    stop = plan["stop"]
    tp1, tp2, tp3 = plan["tp1"], plan["tp2"], plan["tp3"]
    if is_long:
        if entry_price <= stop or entry_price >= tp1:
            return None
    else:
        if entry_price >= stop or entry_price <= tp1:
            return None
    risk = abs(entry_price - stop)
    if risk <= 0:
        return None
    entry_type = plan.get("entry_trigger") or (row.get("entry_types") or [None])[0]
    return {
        "id": _trade_id(row["symbol"], direction, tf, day),
        "symbol": row["symbol"], "name": row.get("name", row["symbol"]),
        "sector": row.get("sector", ""), "market": market,
        "direction": direction, "grade": row["grade"], "entry_type": entry_type,
        "timeframe": tf,
        "entry": round(entry_price, 8), "stop": stop,
        "tp1": tp1, "tp2": tp2, "tp3": tp3,
        "scale": plan["scale"], "risk": round(risk, 8),
        "rr": round(abs(tp2 - entry_price) / risk, 2),
        "trigger_bar": plan.get("trigger_bar"),       # the bar the trigger fired on (reference)
        "entry_date": day, "opened_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "status": "open",
        "tp1_hit": False, "tp2_hit": False, "tp3_hit": False,
        "booked_pct": 0.0, "realized_r": 0.0, "gross_r": 0.0, "cost_r": 0.0, "exits": [],
        "mae": round(entry_price, 8), "mfe": round(entry_price, 8),
        "mae_r": 0.0, "mfe_r": 0.0,
    }


def _mark(trade: dict, price: float, day: str, costs: tuple[float, float] | None = None,
          stop: float | None = None) -> None:
    """Mark an open trade to the observed intraday `price` for this scan.

    Single-price observation (no intrabar range), so there's no ambiguity: at
    most one of {stop, TP scale-outs} resolves per scan. Books TPs at the TP
    level (a resting limit), closes the stop at the observed price (so an
    overnight gap fills at the gapped price), and moves the SL by the 5.0 rules.

    `costs` = (slippage_frac, commission_frac) applies the execution-cost R-drag
    so realized_r is reported NET (gross_r/cost_r are kept alongside). None = off.

    `stop` (config.VIVEK_BOT_INTRABAR_MARKS only; None = the trade's own stop,
    the flag-off path, byte-identical): the stop that was live at the START of
    `day`'s bar (`bar_start_stop`). Owner ruling 2026-12-02 (b): a stop moved
    by a target or by a close mark on `day` takes effect from the NEXT date, so
    the close mark tests `day`'s close against the bar-start stop. Any stop
    move this mark makes still lands in trade["stop"] for the next date.
    """
    is_long = trade["direction"] == "long"
    entry, risk = trade["entry"], trade["risk"]
    if risk <= 0:
        return
    # Accumulate gross R here; costs are applied to derive the net realized_r.
    trade.setdefault("gross_r", trade.get("realized_r", 0.0))
    # running MAE/MFE (and their R) from the prices we actually observe
    _excursion(trade, price)

    pos = {"symbol": trade["symbol"], "direction": trade["direction"], "entry": entry,
           "stop": trade["stop"], "tp1": trade["tp1"], "tp2": trade["tp2"],
           "tp3": trade["tp3"], "scale": trade["scale"],
           "tp1_hit": trade["tp1_hit"], "tp2_hit": trade["tp2_hit"], "tp3_hit": trade["tp3_hit"]}

    stop_at = pos["stop"] if stop is None else stop
    stop_hit = price <= stop_at if is_long else price >= stop_at
    if stop_hit:
        _close_remaining(trade, price, day, "stop", costs,
                         exit_reason=("target" if pos["tp3_hit"]
                                      else "trail" if pos["tp1_hit"] else "stop"))
        # STOP SLIPPAGE, in R (REFINE200 #26): how far past the stop the fill
        # landed, per unit, as a multiple of the trade's own initial risk. 0 =
        # filled at the stop; positive = worse than the stop (the fill_slip_bps
        # sign convention). Stops fill at the OBSERVED price, so an overnight
        # gap shows up here instead of hiding inside a -1.2R average. Per unit,
        # not weighted by the remaining fraction: it measures the gap.
        gap = (stop_at - price) if is_long else (price - stop_at)
        trade["stop_slip_r"] = round(gap / risk, 4)
    else:
        _book_targets(trade, pos, price, day, costs)


def _book_targets(trade: dict, pos: dict, price: float, day: str,
                  costs: tuple[float, float] | None, fill: float | None = None) -> None:
    """Book every TP `price` reached at its TP LEVEL (a resting limit) and move
    the SL by the 5.0 rules (manage_position), then re-derive the net R.

    `pos` is the management view `_mark` builds from `trade`. Shared by the
    close mark (`_mark`) and the intrabar high (`_mark_intrabar`) so a target
    is booked one way whichever print reached it. `fill` (intrabar only, the
    owner ruling of 2026-12-02 (a)): an OPEN that gapped through the targets
    books them AT THE OPEN -- the better fill a resting limit gets on a gap --
    instead of at their levels. None = at the TP levels (every other caller).
    """
    is_long = trade["direction"] == "long"
    entry, risk = trade["entry"], trade["risk"]
    for a in manage_position(pos, price):              # books TPs reached + moves SL
        if a["action"] == "scale":
            name = a["tp"].lower()
            pct, px = a["book_pct"], (pos[name] if fill is None else fill)
            trade["exits"].append({"reason": name, "price": px, "pct": pct, "date": day})
            trade["gross_r"] = round(trade["gross_r"] + pct * _r_of(px, entry, risk, is_long), 4)
            trade["booked_pct"] = round(trade["booked_pct"] + pct, 6)
    trade["tp1_hit"], trade["tp2_hit"], trade["tp3_hit"] = pos["tp1_hit"], pos["tp2_hit"], pos["tp3_hit"]
    trade["stop"] = pos["stop"]
    # Derive the NET realized_r from accumulated gross R minus execution
    # costs (the stop branch's _close_remaining does the same itself).
    _apply_costs(trade, costs)


def _pos_view(trade: dict) -> dict:
    """The management view of `trade` that manage_position mutates (as `_mark`)."""
    return {"symbol": trade["symbol"], "direction": trade["direction"], "entry": trade["entry"],
            "stop": trade["stop"], "tp1": trade["tp1"], "tp2": trade["tp2"],
            "tp3": trade["tp3"], "scale": trade["scale"],
            "tp1_hit": trade["tp1_hit"], "tp2_hit": trade["tp2_hit"], "tp3_hit": trade["tp3_hit"]}


def _stop_exit_reason(trade: dict) -> str:
    """A stop fill's trade-level verdict, exactly as `_mark` labels it."""
    return "target" if trade.get("tp3_hit") else "trail" if trade.get("tp1_hit") else "stop"


# ── Intrabar High/Low marks (audit item 3 / S1, 2026-12-02; hc4-3 candidate,
#    owner approval required; config.VIVEK_BOT_INTRABAR_MARKS) ───────────────

def _pos_px(v) -> float | None:
    """`v` as a finite positive float, else None (NaN-safe: `not (x > 0)`)."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if not (f > 0) or f == float("inf"):
        return None
    return f


def intrabar_bar(frame, day: str) -> dict | None:
    """The frame's LAST daily row as {open, high, low, close}, but only when it
    is dated `day` (the market's own current date: a stock's forming session,
    crypto's forming UTC day) and every price is finite, positive and
    consistent (low <= open/close <= high). None otherwise -- then there are
    no intrabar extremes to read this run and the close-only mark stands."""
    try:
        if frame is None or not len(frame):
            return None
        if frame.index[-1].date().isoformat() != str(day):
            return None
        row = frame.iloc[-1]
        o, h, l, c = (_pos_px(row["Open"]), _pos_px(row["High"]),
                      _pos_px(row["Low"]), _pos_px(row["Close"]))
    except Exception:                                       # noqa: BLE001
        return None
    if None in (o, h, l, c) or not (l <= min(o, c) and max(o, c) <= h):
        return None
    return {"open": o, "high": h, "low": l, "close": c}


def intrabar_prior_bar(frame, day: str, prior_day: str) -> dict | None:
    """The frame's SECOND-TO-LAST daily row as {open, high, low, close}, but
    only when the last row is dated `day` and this one `prior_day` (the date
    `ohlc_seen` was last stamped for). That bar is COMPLETE by now, and the
    part of it printed after the last in-session look (the ASX close to its
    auction, NASDAQ's last hour after the last run, crypto's last ~40 minutes
    of the UTC day) was never tested; its extremes beyond the seen ones are
    what this exposes (audit S1 repair, 2026-12-02). None otherwise."""
    try:
        if frame is None or len(frame) < 2:
            return None
        if frame.index[-1].date().isoformat() != str(day):
            return None
        if frame.index[-2].date().isoformat() != str(prior_day):
            return None
        row = frame.iloc[-2]
        o, h, l, c = (_pos_px(row["Open"]), _pos_px(row["High"]),
                      _pos_px(row["Low"]), _pos_px(row["Close"]))
    except Exception:                                       # noqa: BLE001
        return None
    if None in (o, h, l, c) or not (l <= min(o, c) and max(o, c) <= h):
        return None
    return {"open": o, "high": h, "low": l, "close": c}


def _clip(x: float, lo: float, hi: float) -> float:
    return min(max(x, lo), hi)


def init_ohlc_seen(trade: dict, frame, day: str) -> None:
    """Stamp `ohlc_seen` {date, low, high, stop} at the FILL. `stop` is the
    bar-start stop for `day` (owner ruling 2026-12-02 (b)): the trade's stop
    at the fill.

    How much of the fill bar counts as already processed is
    config.VIVEK_BOT_INTRABAR_ENTRY_BAR (owner ruling (c)):
      "whole_bar" (default, conservative): the low is left UNSEEN below the
          fill price, so the NEXT look (a later run the same date, or the
          prior-bar leg on the next date) tests the fill bar's low -- prints
          from before the fill included -- against the stop: a daily-
          resolution model does not know the order, so the intraday-reversal
          stop-out is assumed. It is tested at the next look, never at the
          fill itself: the fill run books the fill and nothing else, and the
          stop-out is a separate, later event (causal in run order). The high
          counts as SEEN up to the bar's high: a print from before the fill
          can never book a target (no conservative model credits a gain the
          position did not hold). An open-gap entry (open >= entry) is the
          same case: its open cannot be at/through the stop (open >= entry >
          stop), so (a)'s open-first stop test has nothing to find, and its
          open-through-target leg is a pre-fill print, never booked.
      "post_fill": the fill bar's extremes all count as seen (the pre-
          2026-12-02-ruling behaviour): a pre-fill print never stops the trade.
    With no bar for `day` (the frame's last row is still an earlier date) the
    date is stamped with no extremes. Under "whole_bar" the stamp also carries
    `fill` (the fill price): the next look at the fill bar -- a later run that
    date, or the prior-bar leg on the next date -- seeds seen.low from the
    fill clipped to that bar's range and seen.high from the bar's high, then
    tests the bar's low below it against the bar-start stop, exactly as if
    the bar had been there at the fill (repair, 2026-12-02 review). Under
    "post_fill" there is no `fill` key: the next run on that date only
    initialises from its bar (tests nothing), a later date starts afresh from
    its open."""
    bar = intrabar_bar(frame, day)
    stop = trade.get("stop")
    if bar is None:
        trade["ohlc_seen"] = {"date": str(day), "low": None, "high": None, "stop": stop}
        if config.VIVEK_BOT_INTRABAR_ENTRY_BAR != "post_fill":
            fill = _pos_px(trade.get("entry"))
            if fill is not None:
                trade["ohlc_seen"]["fill"] = round(fill, 8)
        return
    lo = bar["low"]
    if config.VIVEK_BOT_INTRABAR_ENTRY_BAR != "post_fill":
        fill = _pos_px(trade.get("entry"))
        if fill is not None:
            lo = _clip(fill, bar["low"], bar["high"])
    trade["ohlc_seen"] = {"date": str(day), "low": round(lo, 8),
                          "high": round(bar["high"], 8), "stop": stop}


def bar_start_stop(trade: dict, day: str) -> float:
    """The stop live at the START of `day`'s bar (owner ruling 2026-12-02 (b)):
    `ohlc_seen.stop` when `ohlc_seen` is stamped for `day`, else the trade's
    current stop -- a stop is only ever moved on a date whose `ohlc_seen` is
    then stamped for it (the intrabar pass, the fill, or vivek_run's
    `_reset_seen_after_close_move` for a close-mark move), so a stop that moved
    on an EARLIER date is, correctly, today's bar-start stop. A row stamped
    before this rule (no `stop` key) falls back to the current stop."""
    seen = trade.get("ohlc_seen")
    if isinstance(seen, dict) and str(seen.get("date")) == str(day):
        s = _pos_px(seen.get("stop"))
        if s is not None:
            return s
    return trade["stop"]


def _mark_intrabar(trade: dict, bar: dict, day: str,
                   costs: tuple[float, float] | None = None) -> str | None:
    """Test `trade`'s stop and targets against the NEW extremes of `day`'s bar
    (audit S1; the owner's "conservative institutional ordering" ruling of
    2026-12-02). CAUSAL: `ohlc_seen` {date, low, high, stop} holds the
    extremes of `day`'s bar already processed (by an earlier run, or at the
    fill) and the stop live at the START of that bar; only a low below
    seen.low / a high above seen.high is a print that happened since -- so a
    TP booked at 11:10 is never undone at 12:10 by a low the bar set BEFORE
    11:10.

    Order (deterministic and conservative):
      0. no `ohlc_seen`, or one stamped for `day` without extremes (a row filled
         before this rule, a "post_fill" fill with no bar, a close-mark stop
         move without a current bar) -> initialise from the bar, test nothing
         (pre-existing prints are never charged). A "whole_bar" fill with no
         bar (a `fill` key) instead seeds seen.low = the fill clipped to the
         bar, seen.high = the bar's high, and goes on to step 2 (ruling (c)).
      1. first look at a NEW date: the bar-start stop is the trade's current
         stop (every move from an earlier date now applies) and is stamped in
         `ohlc_seen.stop`. The OPEN is the first print. At/through the stop ->
         the stop fills at the OPEN (a gap; stop_slip_r records it). At/through
         TP levels -> they fill AT THE OPEN (a resting limit's gap fill) and
         the stop moves -- for the NEXT date only (ruling (b)).
      2. else a new adverse extreme (a long's low) at/through the BAR-START
         stop -> the stop fills AT that stop (stop_slip_r 0). Stop before
         target on a same-bar tie.
      3. else a new favourable extreme (a long's high) at/through TP levels ->
         book them at the TP levels and move the stop by the rules. The MOVED
         stop takes effect from the next date: it is NOT tested against any
         later print of `day` (this increment, a later run's new low, or the
         close mark -- vivek_run passes `bar_start_stop` to `_mark`).
    The caller then runs the close mark (`_mark`) on anything still open.
    MAE/MFE fold the processed extremes (a stop fill folds the fill, never a
    print beyond it). Exit reasons are `_mark`'s (stop / trail / target: a
    fill at the bar-start stop after a same-date TP1 reads "trail");
    `_close_remaining` is the one close writer. Returns "gap_stop", "stop",
    "target", "init" or None (nothing new), for the log.
    """
    is_long = trade["direction"] == "long"
    entry, risk = trade.get("entry"), trade.get("risk")
    if not (_pos_px(risk) and _pos_px(entry)) or trade.get("status") != "open":
        return None
    trade.setdefault("gross_r", trade.get("realized_r", 0.0))
    o, h, l = bar["open"], bar["high"], bar["low"]
    seen = trade.get("ohlc_seen")
    if (isinstance(seen, dict) and seen.get("date") == day
            and (_pos_px(seen.get("low")) is None or _pos_px(seen.get("high")) is None)
            and _pos_px(seen.get("fill")) is not None):
        # 0b) a "whole_bar" fill stamped with no bar (init_ohlc_seen): the fill
        #     bar's low below the fill is still UNSEEN -- seed seen.low from the
        #     fill clipped to the bar, seen.high from the bar's high (a pre-
        #     fill high never books a target), and fall through to step 2.
        seen = {"date": day,
                "low": round(_clip(float(seen["fill"]), l, h), 8),
                "high": round(h, 8), "stop": bar_start_stop(trade, day)}
        trade["ohlc_seen"] = seen
    if (not isinstance(seen, dict) or (seen.get("date") == day
                                       and (_pos_px(seen.get("low")) is None
                                            or _pos_px(seen.get("high")) is None))):
        trade["ohlc_seen"] = {"date": day, "low": round(l, 8), "high": round(h, 8),
                              "stop": bar_start_stop(trade, day)}
        return "init"
    adverse = (lambda px, lvl: px <= lvl) if is_long else (lambda px, lvl: px >= lvl)
    event = None
    if seen.get("date") != day:
        # 1) a new date: the open is the first observation; the stop live now
        #    is this bar's bar-start stop.
        seen_lo = seen_hi = o
        stop_at = trade["stop"]
        if adverse(o, stop_at):
            _close_remaining(trade, o, day, "stop", costs,
                             exit_reason=_stop_exit_reason(trade))
            gap = (stop_at - o) if is_long else (o - stop_at)
            trade["stop_slip_r"] = round(gap / trade["risk"], 4)
            trade["ohlc_seen"] = {"date": day, "low": round(l, 8), "high": round(h, 8),
                                  "stop": stop_at}
            return "gap_stop"
        _excursion(trade, o)
        before = trade.get("booked_pct")
        _book_targets(trade, _pos_view(trade), o, day, costs, fill=o)
        if trade.get("booked_pct") != before:
            event = "target"
    else:
        seen_lo, seen_hi = float(seen["low"]), float(seen["high"])
        stop_at = bar_start_stop(trade, day)
    new_lo = l if l < seen_lo else None
    new_hi = h if h > seen_hi else None
    new_adv, new_fav = (new_lo, new_hi) if is_long else (new_hi, new_lo)
    trade["ohlc_seen"] = {"date": day, "low": round(min(seen_lo, l), 8),
                          "high": round(max(seen_hi, h), 8), "stop": stop_at}
    if new_adv is not None and adverse(new_adv, stop_at):
        # 2) the bar-start stop traded since the last look: it fills AT it.
        _close_remaining(trade, float(stop_at), day, "stop", costs,
                         exit_reason=_stop_exit_reason(trade))
        trade["stop_slip_r"] = 0.0
        return "stop"
    if new_adv is not None:
        _excursion(trade, new_adv)
    if new_fav is not None:
        _excursion(trade, new_fav)
        before = trade.get("booked_pct")
        # 3) targets the new high reached book at their levels; the moved stop
        #    applies from the next date (ruling (b)).
        _book_targets(trade, _pos_view(trade), new_fav, day, costs)
        if trade.get("booked_pct") != before:
            event = "target"
    return event


def _stats(trades: list[dict]) -> dict:
    n = len(trades)
    if not n:
        return {"n": 0, "win_rate": 0.0, "expectancy_r": 0.0, "total_r": 0.0,
                "avg_win_r": 0.0, "avg_loss_r": 0.0, "avg_hold_days": 0.0,
                "avg_mae_r": 0.0, "avg_mfe_r": 0.0,
                "gross_expectancy_r": 0.0, "avg_cost_r": 0.0}
    rs = [t.get("realized_r", 0.0) for t in trades]
    wins = [r for r in rs if r > 0]
    losses = [r for r in rs if r <= 0]
    holds = [t["hold_days"] for t in trades if t.get("hold_days") is not None]
    maes = [t["mae_r"] for t in trades if t.get("mae_r") is not None]
    mfes = [t["mfe_r"] for t in trades if t.get("mfe_r") is not None]
    # Net (realized_r) is the headline; gross/cost expose the execution-cost drag.
    gross = [t.get("gross_r", t.get("realized_r", 0.0)) for t in trades]
    cost = [t.get("cost_r", 0.0) for t in trades]
    return {
        "n": n,
        "win_rate": round(100 * len(wins) / n, 1),
        "expectancy_r": round(sum(rs) / n, 3),
        "total_r": round(sum(rs), 2),
        "avg_win_r": round(sum(wins) / len(wins), 3) if wins else 0.0,
        "avg_loss_r": round(sum(losses) / len(losses), 3) if losses else 0.0,
        "avg_hold_days": round(sum(holds) / len(holds), 1) if holds else 0.0,
        "avg_mae_r": round(sum(maes) / len(maes), 3) if maes else 0.0,
        "avg_mfe_r": round(sum(mfes) / len(mfes), 3) if mfes else 0.0,
        "gross_expectancy_r": round(sum(gross) / n, 3),
        "avg_cost_r": round(sum(cost) / n, 3),
    }


def expectancy(closed: list[dict]) -> dict:
    """Expectancy overall and split by grade, entry_type and timeframe."""
    def split(key, values):
        return {v: _stats([t for t in closed if t.get(key) == v]) for v in values}
    return {
        "overall": _stats(closed),
        "by_grade": split("grade", ["A+", "A"]),
        "by_entry_type": split("entry_type", config.VIVEK_TRIGGER_PRIORITY),
        "by_timeframe": split("timeframe", ["1D", "1W", "4H"]),
    }


def _current_price(frames: dict, yf_ticker: str | None):
    df = frames.get(yf_ticker) if yf_ticker else None
    if df is None or len(df) == 0:
        return None
    try:
        return float(df["Close"].iloc[-1])
    except Exception:
        return None


def update(market: str, results: list[dict], frames: dict, universe: list[dict],
           now: dt.datetime | None = None) -> dict:
    """Open newly-armed A/A+ setups at the current intraday price (market hours
    only), mark this market's open trades to the observed price, and save.

    `frames` is the deep daily history keyed by yfinance ticker — its last bar's
    close is the latest (delayed) price during the session. `now` is injectable
    for testing; it defaults to the market's local wall clock.
    """
    mkt = config.MARKETS[market]
    if now is None:
        now = dt.datetime.now(ZoneInfo(mkt.timezone))
    day = now.strftime("%Y-%m-%d")
    is_open = market_open(market, now)
    costs = costs_for(market)                         # fees + slippage R-drag (None = off)

    j = _load()
    known = {t["id"] for t in j["open"]} | {t["id"] for t in j["closed"]}
    open_keys = {(t["symbol"], t["direction"], t["timeframe"])
                 for t in j["open"] if t.get("market") == market}
    yf_map = {u["symbol"]: u["yf"] for u in universe}

    # 1) open new ARMED A/A+ setups at the current intraday price (session only).
    added = 0
    if is_open:
        for row in results:
            if row.get("grade") not in ("A+", "A"):
                continue
            # Keep the forward-test to the same tradeable universe as the bot —
            # don't let REIT/ETF/fund reactions pad the signal's expectancy.
            if config.VIVEK_BOT_EXCLUDE_FUNDS and _is_fund_or_reit(row):
                continue
            price = _current_price(frames, yf_map.get(row["symbol"]))
            if price is None:
                continue
            direction = "short" if str(row.get("dir", "LONG")).upper() == "SHORT" else "long"
            plans = row.get("plans") or {}
            for tf in TIMEFRAMES:
                plan = plans.get(tf)
                if not plan or not plan.get("armed"):
                    continue
                tid = _trade_id(row["symbol"], direction, tf, day)
                if tid in known or (row["symbol"], direction, tf) in open_keys:
                    continue
                snap = _snapshot(row, tf, plan, market, price, day)
                if snap is None:                       # don't chase / bad risk
                    continue
                j["open"].append(snap)
                known.add(tid)
                open_keys.add((row["symbol"], direction, tf))
                added += 1

    # 2) mark this market's open trades to the observed price (session only).
    still_open, closed_now = [], 0
    for t in j["open"]:
        if t.get("market") != market:
            still_open.append(t)
            continue
        price = _current_price(frames, yf_map.get(t["symbol"]))
        if is_open and price is not None:
            _mark(t, price, day, costs)
        if t["status"] == "closed":
            j["closed"].append(t)
            closed_now += 1
        else:
            still_open.append(t)
    j["open"] = still_open

    _save(j)
    log.info("vivek journal [%s]: %s | +%d new, %d closed this run (%d open, %d closed total)",
             market, "OPEN" if is_open else "closed-session",
             added, closed_now, len(j["open"]), len(j["closed"]))
    return j
