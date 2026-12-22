"""Paper-trade primitives: the fill, the mark and the one close writer.

The bot book (broker/vivek_run.py) opens, marks and closes every position with
these, and the backtest and the parity replay price their trades with the same
fill and cost model:

  * market_open: is the market in session, on the delayed feed's clock.
  * _snapshot: the fill is the DELAYED INTRADAY PRICE at the moment the setup is
    taken, not the trigger bar's close. The stop and TP1/TP2/TP3 come from the
    row's own per-timeframe plan (row["plans"][tf]); no level is recomputed.
  * _mark: marks an open trade to the observed intraday price: books a scale-out
    when price reaches a TP, moves the SL by the 5.0 rules (BE at TP1, locked
    structure at TP2, never adverse), and closes at the observed price when the
    stop is hit. MAE/MFE and realized R are recorded.
  * _close_remaining: the one writer of a close.

So entries and exits both use the delayed intraday prices a manual trader would
actually see and act on — there is no look-ahead into a daily bar's full range.

Nothing here keeps a file or any state. The journal of every armed A+/A that
this module was written for was retired on 2026-07-09 (owner); the bot book is
the only track record.
"""

import datetime as dt

from . import config
from .broker.vivek_bot import manage_position
from .time_stop import no_session, time_stop_due  # noqa: F401  (time_stop_due re-exported; the one definition, stdlib-only)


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


def _trade_id(symbol: str, direction: str, tf: str, entry_day: str) -> str:
    return f"{symbol}:{direction}:{tf}:{entry_day}"


def market_open(market_key: str, now: dt.datetime) -> bool:
    """Is `market_key` inside its delay-adjusted trading session at `now`?

    `now` must be timezone-aware in the market's own timezone. Crypto (session
    None) is always open; a stock market is shut ALL DAY on a weekend and on a
    full-day exchange closure in config.MARKET_HOLIDAYS (time_stop.no_session,
    the one definition; owner, 2026-12-22: "stop the bot trading on days the
    market's shut"). Every fill, stop, target, trail and time stop of the bot
    book is gated on this answer (vivek_run.run_market), so on a shut day a
    run still prices the book, runs the loss guard and saves, and books no
    trade: the price it would book at is the last session's close.
    """
    if not config.VIVEK_JOURNAL_MARKET_HOURS:
        return True
    sess = config.VIVEK_JOURNAL_SESSION.get(market_key)
    if sess is None:
        return True                                  # 24/7 (crypto)
    if no_session(market_key, now.date()):
        return False                                 # weekend, or the exchange is shut all day
    oh, om, ch, cm = sess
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
#: every reader (journal.js, app.js, stalled.js, the evidence scripts) walks
#: the OPEN list.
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

    `closed_at` (2026-12-22, REPORT ONLY) is the UTC instant this writer ran,
    in `opened_at`'s own format: `exit_date` is the market's calendar day and
    says nothing of when in it the close was booked. Wall clock, like
    `opened_at`; written on every close from now on and never back-filled
    (a row closed before it has none). Nothing reads it to decide anything.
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
    trade["closed_at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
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


def _mark(trade: dict, price: float, day: str, costs: tuple[float, float] | None = None) -> None:
    """Mark an open trade to the observed intraday `price` for this scan.

    Single-price observation (no intrabar range), so there's no ambiguity: at
    most one of {stop, TP scale-outs} resolves per scan. Books TPs at the TP
    level (a resting limit), closes the stop at the observed price (so an
    overnight gap fills at the gapped price), and moves the SL by the 5.0 rules.

    `costs` = (slippage_frac, commission_frac) applies the execution-cost R-drag
    so realized_r is reported NET (gross_r/cost_r are kept alongside). None = off.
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

    stop_hit = price <= pos["stop"] if is_long else price >= pos["stop"]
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
        gap = (pos["stop"] - price) if is_long else (price - pos["stop"])
        trade["stop_slip_r"] = round(gap / risk, 4)
    else:
        for a in manage_position(pos, price):          # books TPs reached + moves SL
            if a["action"] == "scale":
                name = a["tp"].lower()
                pct, px = a["book_pct"], pos[name]
                trade["exits"].append({"reason": name, "price": px, "pct": pct, "date": day})
                trade["gross_r"] = round(trade["gross_r"] + pct * _r_of(px, entry, risk, is_long), 4)
                trade["booked_pct"] = round(trade["booked_pct"] + pct, 6)
        trade["tp1_hit"], trade["tp2_hit"], trade["tp3_hit"] = pos["tp1_hit"], pos["tp2_hit"], pos["tp3_hit"]
        trade["stop"] = pos["stop"]
        # Derive the NET realized_r from accumulated gross R minus execution
        # costs (the stop branch's _close_remaining does the same itself).
        _apply_costs(trade, costs)


def _current_price(frames: dict, yf_ticker: str | None):
    df = frames.get(yf_ticker) if yf_ticker else None
    if df is None or len(df) == 0:
        return None
    try:
        return float(df["Close"].iloc[-1])
    except Exception:
        return None
