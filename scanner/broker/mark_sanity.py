"""Can this price be trusted? The checks a held row passes before it is managed.

vivek_run.run_market calls these on every open position, in this order:

  * _stamp_day_ref: the mark the row carried into the day (the loss guard's
    reference), taken before today's price touches it.
  * _mark_sanity: accept the observed price, or freeze the row when it is too
    far from the last accepted mark. A clean split is restated into the new
    basis (_split_ratio, _apply_split), never booked as a crash.
  * _stamp_identity: once a crypto price is accepted, the venue that gave it and
    a real past close to check the next one against.

Each works on one row in memory: no file is read or written, no trade closed.
"""

import logging
import math

from .. import config

log = logging.getLogger("vivek_run")       # the runner's own log lines

# How many daily reference marks to keep per position (vivek_guard windows).
# The widest window the guard measures is the trailing SEVEN CALENDAR days, so
# 9 stored sessions covers it on crypto (7 sessions a week) with slack, and
# covers it nearly twice over on ASX/NASDAQ (5 a week ~= 13 calendar days).
_DAY_MARK_KEEP = 9


def _stamp_identity(pos: dict, frame, src: str | None, anchor_of) -> None:
    """After a crypto mark is ACCEPTED (or a position opened): record the
    venue that priced it (`data_source`; the chart draws that venue) and the
    frame's own last COMPLETED close as `anchor` [date, close] -- the evidence
    the kill switch and the off-universe fetch check every later price
    against (data.held_price_kwargs). A real past close, not a mark: a mark
    only moves when a price is accepted, so an anchor built from marks
    lagged the market after an outage and then refused the real coin for
    ever (third pre-merge review, 2026-09-28). Only an identity-checked frame
    may write it (anchor_of enforces that)."""
    if src:
        pos["data_source"] = src
    a = anchor_of(frame)
    if a:
        pos["anchor"] = [a[0], round(float(a[1]), 10)]


def _stamp_day_ref(pos: dict, day: str, price: float | None) -> None:
    """Record the mark this position CARRIED INTO `day` (vivek_guard reference).

    WHY (2026-07-28, TOP100 #13). A daily loss guard has to measure a day. To
    do that it needs to know what each open position was worth when the day
    began — otherwise the only reference it has is the ENTRY price, and it
    charges a position's whole life to every session until it closes. So the
    runner leaves a breadcrumb: `day_marks[day]` = the price the position was
    last marked at BEFORE this day's first run touched it.

    THE ORDERING IS LOAD-BEARING — this must be called BEFORE `_mark_sanity`,
    which overwrites `last_mark` with today's observation. The reference has to
    be the PREVIOUS run's mark, so that an overnight gap is charged to the
    session it gapped INTO. Stamp it after the mark and the gap lands in no
    session at all: it would sit between the two references and escape the
    daily guard entirely, which is precisely the move the guard exists to catch.

    Written once per day and never overwritten (crypto runs 48 scans a day), on
    priced AND unpriced runs alike — a position nobody could price still
    carried a value into the session, and `vivek_guard` fails closed against
    exactly those. Falls back to the observed price only when there is no prior
    mark at all (a book row that has never been through a stamping run).
    """
    if not day:
        return
    try:
        ref = float(pos.get("last_mark") or 0.0)
    except (TypeError, ValueError):
        ref = 0.0
    if ref != ref or ref <= 0:                       # missing, NaN or nonsense
        ref = float(price) if price is not None else 0.0
    if ref <= 0:
        return
    marks = pos.get("day_marks")
    if not isinstance(marks, dict):
        marks = {}
    marks.setdefault(str(day), round(ref, 8))
    if len(marks) > _DAY_MARK_KEEP:
        for stale in sorted(marks)[:-_DAY_MARK_KEEP]:
            marks.pop(stale, None)
    pos["day_marks"] = marks


def _mark_sanity(pos: dict, price: float, market: str,
                 session_open: bool = True, frame=None,
                 day: str | None = None) -> float | None:
    """Gate an observed price before it may manage `pos`. Returns the price to
    use, or None to SKIP managing this run (freeze, like an unpriced run).

    WHY (2026-07-21, Phase 6 P1): the data layer runs auto_adjust=True, so a
    stock SPLIT rewrites the whole price basis overnight while the position's
    stored entry/stop stay in the OLD basis — the next observed price reads as
    an impossible collapse/spike against a stale stop and would book a fake
    catastrophic exit into the ONLY track record. Same for a vendor bad print.

    Discipline (all constants in config, per-market):
      * move vs the LAST ACCEPTED mark <= VIVEK_MARK_SANITY_PCT -> accept.
      * beyond it -> reject; count suspect_price_runs on the position (visible
        in the book, like unpriced_runs); ALERT on the 2nd consecutive hit.
      * on the VIVEK_MARK_SANITY_ACCEPT_RUNS-th consecutive hit -> ACCEPT the
        price and resume managing: a REAL crash is delayed a couple of runs,
        never ignored (and nothing else watches it meanwhile: the kill switch
        drops the same print and keeps the last accepted mark, as the loss
        guard does, below).
    Seeding: the first guarded observation of a position (no last_mark yet)
    is accepted unconditionally — legacy runners far from entry must not
    false-positive on rollout.

    `session_open=False` FREEZES BUT DOES NOT SPEND (2026-07-28, TOP100 #18).
    The accept-run budget is a promise that a real crash is delayed "a couple of
    runs, never ignored" — and a run is only worth spending if it could have
    acted. Managing is gated on `is_open` at the call site, so a closed-market
    run never fills a stop no matter what this returns. Left counting, the three
    runs of grace were consumed by scans that could not have used them: scan.yml
    walks all three markets in every window, so while ASX is in session NASDAQ
    gets scanned CLOSED. A split on a NASDAQ name overnight was therefore
    auto-accepted after three ASX-window scans, `last_mark` was rebased to the
    post-split price, and the guard passed the very first in-session tick — into
    a stop still stored in the pre-split basis, which books a fake catastrophic
    exit into the one and only track record. That is precisely the sequence this
    function exists to prevent, arriving through its own escape hatch.

    A closed-market suspect price still freezes (so `unreal_r`/`unreal_usd` are
    not stamped from a bad print) and still
    alerts ONCE on the transition into suspect, because a split showing up
    before the open is worth knowing about before the open. It just does not
    advance the counter, so the position enters its next session with the full
    budget it was promised.

    The freeze reaches the loss guard too (hc4-3, owner, 2026-12-22). On a run
    that refuses a print, run_market hands `vivek_guard.check` the row's last
    ACCEPTED mark for that position (no mark at all = valued at its stop, the
    guard's own rule), so a refused collapse is not counted as a loss and a
    refused spike is not counted as a gain. The kill switch already did this.

    SPLITS ARE RESTATED, NOT ACCEPTED AS MOVES (REFINE200 #8). Accepting used to
    rebase only `last_mark`: entry/stop/risk/TPs/units stayed in the old basis,
    so the same run's `_mark` read a 2-for-1 split as a -50% gap through the
    stop. On the accepting run `_split_ratio` checks whether the vendor rewrote
    history by a clean ratio (needs `frame`, which run_market passes, and the
    session of the last accepted mark, `last_mark_day`, stamped on every
    accept); if so `_apply_split` restates the position into the new basis
    first. Anything that does not match cleanly is accepted as a real move,
    exactly as before. `day` only dates the audit entry.
    """
    bar_day = _last_bar_day(frame) or day
    limit = (config.VIVEK_MARK_SANITY_PCT or {}).get(market, 0.0)
    ref = pos.get("last_mark") or 0.0
    if limit <= 0 or ref <= 0:
        pos["last_mark"] = round(price, 8)               # seed; guard from next run
        _stamp_mark_day(pos, bar_day)
        return price
    change = price / ref - 1.0
    move = abs(change)
    if move <= limit:
        pos["last_mark"] = round(price, 8)
        _stamp_mark_day(pos, bar_day)
        pos.pop("suspect_price_runs", None)
        pos.pop("suspect_price", None)
        pos.pop("suspect_closed", None)
        return price

    if not session_open:
        # Freeze without spending the budget. `suspect_closed` is the dedupe for
        # the announcement, not a counter — there is nothing to count, because
        # every one of these runs is worth the same zero.
        first = not pos.get("suspect_closed")
        pos["suspect_price"]  = round(price, 8)
        pos["suspect_closed"] = True
        log.warning("vivek_run: SUSPECT price for %s [%s] while the market is "
                    "CLOSED: %.6g is %+.0f%% vs last mark %.6g (limit %.0f%%) - "
                    "frozen, accept-run budget NOT spent",
                    pos.get("symbol"), market, price, change * 100, ref, limit * 100)
        if first:
            try:
                from .alert_dispatch import send as _alert
                _alert("anomaly",
                       f"SUSPECT price on {pos.get('symbol')} [{market}] - "
                       f"appeared while the market was closed",
                       f"Observed {price:.6g} vs last mark {ref:.6g} "
                       f"({change * 100:+.0f}%; limit {limit * 100:.0f}%). Likely a "
                       f"split/bad print. Marking is frozen and the position will "
                       f"start its next session with the full "
                       f"{int(config.VIVEK_MARK_SANITY_ACCEPT_RUNS or 3)}"
                       f"-run challenge budget - check the stop basis before then.")
            except Exception as e:
                log.warning("could not send suspect-price alert: %s", e)
        return None

    pos.pop("suspect_closed", None)
    n = int(pos.get("suspect_price_runs") or 0) + 1
    pos["suspect_price_runs"] = n
    pos["suspect_price"] = round(price, 8)
    accept_n = int(config.VIVEK_MARK_SANITY_ACCEPT_RUNS or 3)
    if n >= accept_n:
        ratio = _split_ratio(pos, price, ref, frame, limit)
        if ratio is not None:
            _apply_split(pos, ratio, day, ref, price, market)
        else:
            log.warning("vivek_run: %s [%s] price %.6g is %+.0f%% vs last mark %.6g, "
                        "%d runs in a row - ACCEPTING as real",
                        pos.get("symbol"), market, price, change * 100, ref, n)
        pos["last_mark"] = round(price, 8)
        _stamp_mark_day(pos, bar_day)
        pos.pop("suspect_price_runs", None)
        pos.pop("suspect_price", None)
        return price
    log.warning("vivek_run: SUSPECT price for %s [%s]: %.6g is %+.0f%% vs last "
                "mark %.6g (limit %.0f%%) - managing SUSPENDED (%d/%d)",
                pos.get("symbol"), market, price, change * 100, ref,
                limit * 100, n, accept_n)
    if n == 2:                       # second consecutive hit -> tell the owner
        try:
            from .alert_dispatch import send as _alert
            _alert("anomaly",
                   f"SUSPECT price on {pos.get('symbol')} [{market}] - "
                   f"managing suspended",
                   f"Observed {price:.6g} vs last mark {ref:.6g} "
                   f"({change * 100:+.0f}%; limit {limit * 100:.0f}%). Likely a "
                   f"split/bad print. Auto-accepts on run {accept_n} if it "
                   f"persists; stop/TP handling is paused until then.")
        except Exception as e:
            log.warning("could not send suspect-price alert: %s", e)
    return None


def _stamp_mark_day(pos: dict, day: str | None) -> None:
    """Record the session an ACCEPTED mark belongs to (`last_mark_day`): the
    date of the frame bar the price was read from -- the session whose close
    `_split_ratio` later looks up in the vendor's history. A pre-market run
    reads yesterday's bar, so its mark is dated yesterday, not today."""
    if day:
        pos["last_mark_day"] = str(day)


def _last_bar_day(frame) -> str | None:
    """ISO date of the frame's last bar (the session its last Close belongs to)."""
    try:
        return frame.index[-1].date().isoformat() if frame is not None and len(frame) else None
    except Exception:                                       # noqa: BLE001
        return None


def _close_on_or_before(frame, last_day: str):
    """The frame's last Close dated on/before `last_day` (ISO), or None."""
    try:
        closes = frame["Close"].tolist()
        for ts, c in zip(reversed(list(frame.index)), reversed(closes)):
            if ts.date().isoformat() <= last_day:
                c = float(c)
                return c if c == c and c > 0 else None
    except Exception:                                       # noqa: BLE001
        return None
    return None


def _own_bar_still_holds(frame, last_day: str, ref: float):
    """(Low, High) of the vendor's bar for the mark's OWN session when that bar
    still contains the mark `ref`, else None.

    A real move later in the mark's session leaves that session's bar alone,
    so the mark is still a price of its day: Low <= mark <= High. A split
    rewrites the bar a whole ratio away from the mark. The Low side allows
    VIVEK_SPLIT_RATIO_TOL; the High side allows VIVEK_SPLIT_REBASE_TOL, because
    a dividend going ex after the mark re-bases history DOWN (config has the
    measurements).

    None means "does not hold" AND every "cannot tell", so that an input this
    cannot read never changes what `_split_ratio` did before it existed:
      * no bar dated exactly `last_day` (the session is missing from the frame
        and the close on/before it is another day's: a later mark need not sit
        inside an earlier day's range);
      * no High or Low column, or a High, Low or Close that is NaN, infinite or
        not above zero, or a High below its Low;
      * a bar whose own Close sits outside its Low..High (it contradicts
        itself, so it is no witness: one field re-based and another not).
    The row read is the one `_close_on_or_before` reads its Close from.
    """
    try:
        highs, lows = frame["High"].tolist(), frame["Low"].tolist()
        closes = frame["Close"].tolist()
        for i in range(len(closes) - 1, -1, -1):
            day = frame.index[i].date().isoformat()
            if day > last_day:
                continue
            if day != last_day:
                return None
            lo, hi, close = float(lows[i]), float(highs[i]), float(closes[i])
            break
        else:
            return None
    except Exception:                                       # noqa: BLE001
        return None
    if not (math.isfinite(lo) and math.isfinite(hi) and math.isfinite(close)):
        return None
    if not (lo > 0) or not (close > 0) or not (hi >= lo):
        return None
    tol = float(config.VIVEK_SPLIT_RATIO_TOL)
    up = float(config.VIVEK_SPLIT_REBASE_TOL)
    if not (lo * (1.0 - tol) <= close <= hi * (1.0 + tol)):
        return None
    if lo * (1.0 - tol) <= ref <= hi * (1.0 + up):
        return (lo, hi)
    return None


def _split_ratio(pos: dict, price: float, ref: float, frame,
                 limit: float) -> float | None:
    """The clean split ratio (old price / new price) behind a suspect move, or
    None when the move should be accepted as a real one.

    The test is the vendor's own HISTORY, not the size of the move. With
    auto_adjust a split rewrites every past bar, so the frame's close for the
    session of the last accepted mark sits a clean ratio away from that mark
    (the same close, in two bases). Four conditions, all required:
      1. the last accepted mark belongs to an EARLIER session than the price
         being judged (`last_mark_day` < the frame's last bar; splits happen
         between sessions);
      2. mark / that session's close is within VIVEK_SPLIT_RATIO_TOL of a ratio
         in VIVEK_SPLIT_RATIOS;
      3. the new price is an ordinary move from the restated mark (inside the
         same sanity band), i.e. the position is consistent in the new basis;
      4. that session's bar NO LONGER CONTAINS the mark
         (`_own_bar_still_holds`). 1 to 3 alone read a REAL move as a split
         whenever the mark was taken in session and the stock then really
         moved by a clean ratio before the close: the close sat a ratio from
         the mark with no history rewritten, and when the move was accepted on
         a later day the row was restated (a real -50% became a 2-for-1, the
         loss gone from the book and from the loss guard). A mark still
         inside its own day's Low..High was really traded that day, so
         history was not rewritten and the move is real.

    RESIDUAL AMBIGUITY, stated rather than hidden: (a) a vendor that does NOT
    back-adjust (or adjusts later than it quotes) makes a split look like a
    crash -- it is then accepted as a move, the pre-#8 behaviour; (b) a history
    adjustment that is not a split but lands on a clean ratio (a very large
    spin-off or special-dividend factor near 1/2) is restated as one, which is
    still the right basis to hold the row in; (c) a split whose move stays
    inside the sanity band (3-for-2 is -33%) is never challenged at all, so it
    never reaches this; (d) a row whose last accepted mark came from the SAME
    session's bar (or that predates `last_mark_day`) cannot be checked and is
    accepted as a move; (e) condition 4 misses a TRUE split only when the
    rewritten bar still contains the mark, which needs the mark day's own
    range to span the ratio on the very eve of the split (a 2-for-1 needs the
    eve's High 1.89x its close: 1 of the 630,792 ASX bars the bot could hold;
    3-for-2 a High 1.42x the close and 2-for-3 a close 1.46x the Low: 43 bars;
    no other listed ratio has any), or a vendor that rewrote that bar's Close
    and not its High or Low (never seen): it is then accepted as a move, i.e.
    booked as a stop-out or a target that never was; (f) a real move is still
    restated when 1 to 3 hold and the mark is NOT inside its own day's bar for
    another reason (a re-base past VIVEK_SPLIT_REBASE_TOL, a bad accepted
    mark, a row filled before its name traded that day, a bar this cannot
    read): the behaviour before condition 4, unchanged.
    """
    last_day = str(pos.get("last_mark_day") or "")
    cur_day = _last_bar_day(frame)
    if not cur_day or not last_day or last_day >= cur_day or ref <= 0:
        return None
    hist = _close_on_or_before(frame, last_day)
    if not hist:
        return None
    seen = ref / hist
    tol = float(config.VIVEK_SPLIT_RATIO_TOL)
    for r in config.VIVEK_SPLIT_RATIOS:
        r = float(r)
        if abs(seen / r - 1.0) <= tol and abs(price * r / ref - 1.0) <= limit:
            held = _own_bar_still_holds(frame, last_day, ref)
            if held is not None:
                log.warning("vivek_run: %s move %.6g -> %.6g sits a clean %g:1 from "
                            "the %s close, but that session's own bar still holds the "
                            "mark (Low %.6g, High %.6g): history was not rewritten - a "
                            "REAL move in that session, NOT restated as a split",
                            pos.get("symbol"), ref, price, r, last_day, held[0], held[1])
                return None
            return r
    return None


#: The fields of an open row that are PRICES (or a price distance) and so move
#: with the share basis. Everything denominated in R or dollars -- realized_r,
#: gross_r, cost_r, mae_r/mfe_r, risk_usd, notional, review -- is basis-free and
#: must not move; units moves the other way.
_SPLIT_PRICE_FIELDS = ("entry", "stop", "risk", "tp1", "tp2", "tp3",
                       "mae", "mfe", "signal_entry")


def _apply_split(pos: dict, ratio: float, day: str | None, ref: float,
                 price: float, market: str) -> None:
    """Restate an open position into the post-split basis (REFINE200 #8).

    Prices / ratio, units x ratio, so R, notional and risk_usd are unchanged.
    The booked exits and the guard's day references are restated too: the
    cost model re-derives cost_r from entry + exit prices + risk on every mark,
    and the loss guard measures windows from day_marks, so leaving either in
    the old basis would move realised R or fake a day's loss. Audited in
    `splits` [{date, ratio, mark_before, mark_after}]. `units_before` (the
    2026-09-27 resize's audit) is history in the old basis and is left alone.
    """
    k = 1.0 / ratio
    num = (int, float)
    for f in _SPLIT_PRICE_FIELDS:
        v = pos.get(f)
        if isinstance(v, num) and not isinstance(v, bool):
            pos[f] = round(float(v) * k, 8)
    if isinstance(pos.get("units"), num):
        pos["units"] = round(float(pos["units"]) * ratio, 8)
    marks = pos.get("day_marks")
    if isinstance(marks, dict):
        pos["day_marks"] = {d: (round(float(v) * k, 8) if isinstance(v, num) else v)
                            for d, v in marks.items()}
    a = pos.get("anchor")
    if isinstance(a, list) and len(a) == 2 and isinstance(a[1], num):
        pos["anchor"] = [a[0], round(float(a[1]) * k, 10)]
    for e in pos.get("exits") or []:
        if isinstance(e, dict) and isinstance(e.get("price"), num):
            e["price"] = round(float(e["price"]) * k, 8)
    pos.setdefault("splits", []).append(
        {"date": day, "ratio": round(ratio, 6),
         "mark_before": round(ref, 8), "mark_after": round(price, 8)})
    log.warning("vivek_run: %s [%s] SPLIT %g:1 detected (last mark %.6g, vendor "
                "history rewritten; now %.6g) - position restated into the new "
                "basis: entry %.6g stop %.6g units %.6g",
                pos.get("symbol"), market, ratio, ref, price,
                pos.get("entry") or 0.0, pos.get("stop") or 0.0, pos.get("units") or 0.0)
    try:
        from .alert_dispatch import send as _alert
        _alert("anomaly",
               f"SPLIT restated on {pos.get('symbol')} [{market}]",
               f"Last mark {ref:.6g} -> {price:.6g}, and the vendor's history moved "
               f"by the same clean ratio ({ratio:g}:1), so this was read as a split, "
               f"not a crash. Prices / {ratio:g}, units x {ratio:g}; R, notional "
               f"and risk_usd unchanged. Check the new stop "
               f"({pos.get('stop')}) against the chart.")
    except Exception as e:                                  # noqa: BLE001
        log.warning("could not send split alert: %s", e)
