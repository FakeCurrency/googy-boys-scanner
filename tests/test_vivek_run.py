"""VIVEK execution/runner layer (Phase 1–2: dry-run + paper book).

Verifies the safety gates (disabled → no-op; dry-run → no book write; "live"
mode treated as paper), the persistent book (caps/short-bias hold across runs),
intraday fills carrying the entry-type label, and mark-to-market resolution.
"""

import datetime as dt
import json
import sys
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from scanner import config
from scanner.broker import vivek_run as vr

pytestmark = pytest.mark.risk


def _plan(**kw):
    p = {"armed": True, "entry_trigger": "break", "trigger_bar": "2024-01-01",
         "entry": 100.0, "stop": 96.0, "tp1": 106.0, "tp2": 112.0, "tp3": 120.0,
         "rr": 3.0, "scale": config.VIVEK_TP_SCALE_LONG}
    p.update(kw)
    return p


def _short_plan(**kw):
    p = {"armed": True, "entry_trigger": "break", "trigger_bar": "2024-01-01",
         "entry": 100.0, "stop": 104.0, "tp1": 94.0, "tp2": 88.0, "tp3": 80.0,
         "rr": 3.0, "scale": config.VIVEK_TP_SCALE_SHORT}
    p.update(kw)
    return p


def _row(symbol="BHP", direction="long", **kw):
    plans = kw.pop("plans", None) or ({"1D": _plan()} if direction == "long" else {"1D": _short_plan()})
    r = {"symbol": symbol, "name": symbol, "sector": "", "grade": "A+",
         "dir": "SHORT" if direction == "short" else "LONG",
         # level_tf mirrors the live scan rows (every published row carries the
         # headline plan's level). Without it the 2026-08-02 W3 level gate
         # (fail-closed by design) would drop every fixture row before
         # decide() and these tests would stop testing what they claim to.
         "entry_types": ["break"], "level_tf": "weekly", "plans": plans}
    r.update(kw)
    return r


@pytest.fixture(autouse=True)
def _fixture_frames_end_on_one_fixed_day(monkeypatch):
    """This file's frames all end on 2024-01-02 whatever `now` a test passes,
    so the no-bar-today rule (owner, 2026-12-22) would shut every later run.
    It is switched off here and held by its own tests in test_shut_days.py."""
    monkeypatch.setattr(config, "VIVEK_BOT_SKIP_NO_BAR_TODAY", False)
    # hc4-4 (2026-12-24): the same goes for the two own-bar rules, which ask
    # each name for a bar dated today. Held by tests/test_hc44_rules.py.
    monkeypatch.setattr(config, "VIVEK_BOT_FILL_NEEDS_OWN_BAR", False)
    monkeypatch.setattr(config, "VIVEK_BOT_SALE_NEEDS_OWN_BAR", False)


def _frame(last_close):
    idx = pd.date_range(end="2024-01-02", periods=5, freq="D")
    return pd.DataFrame({"Open": last_close, "High": last_close, "Low": last_close,
                         "Close": last_close, "Volume": 1e6}, index=idx)


def _aest(y, m, d, hh, mm):
    return dt.datetime(y, m, d, hh, mm, tzinfo=ZoneInfo("Australia/Sydney"))


def _enable(monkeypatch, tmp_path, dry_run=False, mode=None):
    # Book layout v2 (Phase 3): canonical per-market files under BOOK_DIR +
    # the derived combined view at BOOK_FILE (+ public twin).
    monkeypatch.setattr(vr, "BOOK_DIR", tmp_path)
    monkeypatch.setattr(vr, "BOOK_FILE", tmp_path / "vivek_bot_book.json")
    monkeypatch.setattr(vr, "UNASSIGNED_FILE", tmp_path / "vivek_bot_book.unassigned.json")
    monkeypatch.setattr(vr, "PUBLIC_FILE", tmp_path / "public_book.json")
    monkeypatch.setattr(config, "VIVEK_BOT_ENABLED", True)
    monkeypatch.setattr(config, "VIVEK_BOT_DRY_RUN", dry_run)
    if mode is not None:
        monkeypatch.setattr(config, "VIVEK_BOT_MODE", mode)


def _mfile(tmp_path, market):
    return tmp_path / f"vivek_bot_book.{market}.json"


def _write_market_book(tmp_path, market, open_=None, closed=None):
    import json
    (_mfile(tmp_path, market)).write_text(json.dumps(
        {"version": 2, "mode": "paper", "market": market,
         "open": list(open_ or []), "closed": list(closed or [])}), encoding="utf-8")


# ── safety gates ────────────────────────────────────────────────────────────────

def test_disabled_runner_is_a_noop(tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path)
    monkeypatch.setattr(config, "VIVEK_BOT_ENABLED", False)
    uni = [{"symbol": "BHP", "yf": "BHP.AX"}]
    bk = vr.run_market("asx", [_row()], {"BHP.AX": _frame(101.0)}, uni,
                       now=_aest(2024, 1, 2, 11, 0))
    assert bk["open"] == [] and bk["closed"] == []
    assert not (tmp_path / "vivek_bot_book.json").exists()   # nothing written
    assert not _mfile(tmp_path, "asx").exists()


def test_dry_run_decides_but_never_writes_the_book(tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path, dry_run=True)
    uni = [{"symbol": "BHP", "yf": "BHP.AX"}]
    bk = vr.run_market("asx", [_row()], {"BHP.AX": _frame(101.0)}, uni,
                       now=_aest(2024, 1, 2, 11, 0))
    # The returned book reflects the would-be fill in memory, but nothing persists.
    assert [p["symbol"] for p in bk["open"]] == ["BHP"]
    assert not (tmp_path / "vivek_bot_book.json").exists()
    assert not (tmp_path / "public_book.json").exists()
    assert not _mfile(tmp_path, "asx").exists()


def test_live_mode_is_treated_as_paper_in_this_phase(tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path, dry_run=False,
            mode={"asx": "live", "nasdaq": "paper", "crypto": "paper"})
    monkeypatch.setattr(config, "VIVEK_LIVE_CONFIRMED", False)
    uni = [{"symbol": "BHP", "yf": "BHP.AX"}]
    bk = vr.run_market("asx", [_row()], {"BHP.AX": _frame(101.0)}, uni,
                       now=_aest(2024, 1, 2, 11, 0))
    assert bk["mode"] == "paper"                          # never escalates to live here
    assert len(bk["open"]) == 1


# ── paper fills + entry-type label end-to-end ───────────────────────────────────

def test_fills_at_intraday_price_and_carries_entry_type_label(tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path)
    uni = [{"symbol": "BHP", "yf": "BHP.AX"}]
    bk = vr.run_market("asx", [_row()], {"BHP.AX": _frame(101.0)}, uni,
                       now=_aest(2024, 1, 2, 11, 0))
    assert len(bk["open"]) == 1
    pos = bk["open"][0]
    assert pos["entry"] == 101.0                          # the live intraday price
    assert pos["entry_type"] == "break"
    from scanner.broker.vivek_bot import ENTRY_TYPE_LABEL
    assert pos["entry_type_label"] == ENTRY_TYPE_LABEL["break"]
    assert pos["timeframe"] == "1D" and pos["grade"] == "A+"
    assert pos["units"] > 0 and pos["leverage_target"] == 5
    assert _mfile(tmp_path, "asx").exists()               # canonical persisted
    assert (tmp_path / "vivek_bot_book.json").exists()    # derived combined too


def test_closed_session_opens_nothing(tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path)
    uni = [{"symbol": "BHP", "yf": "BHP.AX"}]
    bk = vr.run_market("asx", [_row()], {"BHP.AX": _frame(101.0)}, uni,
                       now=_aest(2024, 1, 2, 9, 0))       # before the 10:15 open
    assert len(bk["open"]) == 0


# ── persistent book (caps hold across runs) ─────────────────────────────────────

def test_book_caps_hold_across_runs(tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path)
    # Pin a small book so this stays about the MECHANISM (a cap survives a
    # restart because it is re-derived from the persisted book) rather than
    # about the live number — which is now a 60-position ceiling shared across
    # markets, covered in tests/test_vivek_bot_global_cap.py.
    monkeypatch.setattr(config, "VIVEK_BOT_MAX_POSITIONS", 10)
    monkeypatch.setattr(config, "VIVEK_BOT_MIN_SHORTS", 4)   # exercise the 6-long reservation cap
    uni = [{"symbol": f"L{i}", "yf": f"L{i}.AX"} for i in range(8)]
    frames = {f"L{i}.AX": _frame(101.0) for i in range(8)}
    rows = [_row(symbol=f"L{i}") for i in range(6)]
    when = _aest(2024, 1, 2, 11, 0)
    bk = vr.run_market("asx", rows, frames, uni, now=when)
    assert len(bk["open"]) == 6                            # 6-long cap reached

    # A later run offering two MORE longs must not exceed the long cap.
    rows2 = [_row(symbol="L6"), _row(symbol="L7")]
    uni2 = uni + [{"symbol": "L6", "yf": "L6.AX"}, {"symbol": "L7", "yf": "L7.AX"}]
    frames2 = {**frames, "L6.AX": _frame(101.0), "L7.AX": _frame(101.0)}
    bk = vr.run_market("asx", rows2, frames2, uni2, now=_aest(2024, 1, 3, 11, 0))
    longs = [p for p in bk["open"] if p["direction"] == "long"]
    assert len(longs) == 6                                # still capped at 6 across runs


def test_open_position_marks_to_market_and_closes_on_stop(tmp_path, monkeypatch, caplog):
    _enable(monkeypatch, tmp_path)
    caplog.set_level("INFO", logger="vivek_run")
    uni = [{"symbol": "BHP", "yf": "BHP.AX"}]
    vr.run_market("asx", [_row()], {"BHP.AX": _frame(101.0)}, uni,
                  now=_aest(2024, 1, 2, 11, 0))
    # next session price falls through the 96 stop → position closes
    bk = vr.run_market("asx", [], {"BHP.AX": _frame(95.0)}, uni,
                       now=_aest(2024, 1, 3, 11, 0))
    assert len(bk["open"]) == 0 and len(bk["closed"]) == 1
    assert bk["closed"][0]["status"] == "closed" and bk["closed"][0]["realized_r"] < 0
    # each run names what it opened and what it closed, not only how many
    r = bk["closed"][0]["realized_r"]
    assert "vivek_run [asx]: OPEN  BHP long @ 101 (1D break)" in caplog.messages
    assert f"vivek_run [asx]: CLOSE BHP stop @ 95 -> {r:+.2f}R" in caplog.messages


# ── daily-loss guardrail + book hardening (Phase 3) ─────────────────────────────

def test_daily_loss_guard_halts_new_entries(tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path)
    # Tiny limit, easy to breach: 0.05% of $150k = $75 against the ~$123 the
    # BHP stop-out below realises on a $2,500 position (it was 0.1% = $150
    # against ~$245 at the pre-2026-09-27 $5,000 -- the same ~1.6x ratio).
    monkeypatch.setattr(config, "VIVEK_BOT_MAX_DAILY_LOSS_PCT", 0.05)
    uni = [{"symbol": "BHP", "yf": "BHP.AX"}, {"symbol": "CBA", "yf": "CBA.AX"}]
    frames_ok = {"BHP.AX": _frame(101.0), "CBA.AX": _frame(101.0)}
    # open BHP, then stop it out the SAME day → a realised loss on the books
    vr.run_market("asx", [_row("BHP")], frames_ok, uni, now=_aest(2024, 1, 2, 11, 0))
    vr.run_market("asx", [], {"BHP.AX": _frame(95.0), "CBA.AX": _frame(101.0)}, uni,
                  now=_aest(2024, 1, 2, 14, 0))
    # later the same day a fresh A+ (CBA) is offered — the guard must refuse it
    bk = vr.run_market("asx", [_row("CBA")], {"BHP.AX": _frame(95.0), "CBA.AX": _frame(101.0)}, uni,
                       now=_aest(2024, 1, 2, 15, 0))
    assert bk["guard"]["asx"]["breached"] is True
    assert all(p["symbol"] != "CBA" for p in bk["open"])   # no new risk added


def _two_breached_runs(tmp_path, monkeypatch):
    """BHP stops out past a $75 daily limit, then one more run the same day.
    Returns the guard each of the two breached runs saved."""
    _enable(monkeypatch, tmp_path)
    monkeypatch.setattr(config, "VIVEK_BOT_MAX_DAILY_LOSS_PCT", 0.05)
    uni = [{"symbol": "BHP", "yf": "BHP.AX"}]
    vr.run_market("asx", [_row("BHP")], {"BHP.AX": _frame(101.0)}, uni,
                  now=_aest(2024, 1, 2, 11, 0))
    guards = [vr.run_market("asx", [], {"BHP.AX": _frame(95.0)}, uni,
                            now=_aest(2024, 1, 2, hour, 0))["guard"]["asx"]
              for hour in (14, 15)]
    assert all(g["breached"] for g in guards)
    return guards


def test_a_breach_nobody_heard_is_tried_again_on_the_next_run(
        tmp_path, monkeypatch, caplog):
    """`notified` is what keeps the next run quiet, so it may only be written
    once a channel has taken the message. No channel is configured here."""
    guards = _two_breached_runs(tmp_path, monkeypatch)
    assert [g["notified"] for g in guards] == ["", ""]
    assert caplog.text.count("NOBODY WAS TOLD  event=vivek_guard") == 2


def test_a_breach_somebody_heard_is_announced_once(tmp_path, monkeypatch):
    import scanner.broker.alert_router as ar
    sent: list = []
    monkeypatch.setattr(ar, "smart_send", lambda *a, **k: sent.append(a[0]) or True)
    guards = _two_breached_runs(tmp_path, monkeypatch)
    assert [g["notified"] for g in guards] == ["2024-01-02:daily"] * 2
    assert sent.count("vivek_guard") == 1


def test_an_unmeasured_week_is_announced_with_the_weeks_figures(
        tmp_path, monkeypatch, caplog):
    """The day is nowhere near its $4,500 limit. It is the week, $250 lost plus
    $250 more if CBA (no price) is at its stop, that passes a $450 limit, so
    the log and the alert must name those two numbers."""
    import scanner.data
    import scanner.broker.alert_router as ar
    from scanner.vivek_journal import _close_remaining
    _enable(monkeypatch, tmp_path)
    monkeypatch.setattr(config, "VIVEK_BOT_MAX_WEEKLY_LOSS_PCT", 0.3)
    monkeypatch.setattr(scanner.data, "download", lambda *a, **k: {})
    sent: list = []
    monkeypatch.setattr(ar, "smart_send", lambda *a, **k: sent.append(a) or True)
    held, lost = _open_position("CBA", "asx"), _open_position("BHP", "asx")
    held.update(risk_usd=250.0, last_mark=100.0)
    lost["risk_usd"] = 250.0
    _close_remaining(lost, 96.0, "2024-01-02", "stop", None)
    _write_market_book(tmp_path, "asx", [held], [lost])
    bk = vr.run_market("asx", [], {}, [{"symbol": "CBA", "yf": "CBA.AX"}],
                       now=_aest(2024, 1, 3, 11, 0))
    assert bk["guard"]["asx"]["breach_kind"] == "unmeasured"
    assert "UNMEASURED-LOSS GUARD - P&L $-500.00 <= -$450.00" in caplog.text
    ((_event, subject, body),) = sent
    assert "($-500.00)" in subject
    assert "P&L today $0.00 vs limit -$4500.00" in body
    assert "$-250.00 today / $-500.00 this week (weekly limit -$450.00)" in body


def test_corrupt_book_aborts_loudly_and_leaves_the_file_untouched(tmp_path, monkeypatch):
    """THE track record must never be silently replaced (2026-07-20, review C2):
    an unreadable book aborts the run with a non-zero exit, the file is left
    byte-for-byte as it was (no .corrupt.json parking — a rename made the NEXT
    run start empty), and nothing is written."""
    _enable(monkeypatch, tmp_path)
    bad = "{ this is not valid json"
    (tmp_path / "vivek_bot_book.json").write_text(bad)
    uni = [{"symbol": "BHP", "yf": "BHP.AX"}]
    with pytest.raises(vr.BookCorruptError):
        vr.run_market("asx", [_row()], {"BHP.AX": _frame(101.0)}, uni,
                      now=_aest(2024, 1, 2, 11, 0))
    assert (tmp_path / "vivek_bot_book.json").read_text() == bad   # untouched
    assert not (tmp_path / "vivek_bot_book.corrupt.json").exists() # no parking
    assert not (tmp_path / "public_book.json").exists()            # nothing written


def test_corrupt_market_file_aborts_loudly_too(tmp_path, monkeypatch):
    """Layout v2: a corrupt CANONICAL per-market file must abort the same way,
    and the alert has to send the reader to THAT file."""
    import scanner.broker.alert_dispatch as ad
    _enable(monkeypatch, tmp_path)
    sent: list = []
    monkeypatch.setattr(ad, "send", lambda *a, **k: sent.append(a), raising=False)
    bad = "{ not json"
    _mfile(tmp_path, "asx").write_text(bad)
    uni = [{"symbol": "BHP", "yf": "BHP.AX"}]
    with pytest.raises(vr.BookCorruptError):
        vr.run_market("asx", [_row()], {"BHP.AX": _frame(101.0)}, uni,
                      now=_aest(2024, 1, 2, 11, 0))
    assert _mfile(tmp_path, "asx").read_text() == bad              # untouched
    assert [str(_mfile(tmp_path, "asx")) in a[2] for a in sent] == [True]


# ── book layout v2: per-market canonical files (2026-07-20, Phase 3) ───────────

def test_market_isolation_by_construction(tmp_path, monkeypatch):
    """The structural guarantee: running ASX can not touch the other markets'
    canonical files, byte for byte — even though it rewrites the combined view."""
    import json
    _enable(monkeypatch, tmp_path)
    _write_market_book(tmp_path, "nasdaq",
                       open_=[{"symbol": "MDB", "market": "nasdaq", "direction": "long",
                               "status": "open", "entry": 1, "risk": 1}])
    _write_market_book(tmp_path, "crypto",
                       closed=[{"symbol": "BTC", "market": "crypto", "status": "closed",
                                "realized_r": 2.0}])
    before = {m: _mfile(tmp_path, m).read_bytes() for m in ("nasdaq", "crypto")}

    uni = [{"symbol": "BHP", "yf": "BHP.AX"}]
    bk = vr.run_market("asx", [_row()], {"BHP.AX": _frame(101.0)}, uni,
                       now=_aest(2024, 1, 2, 11, 0))

    for m in ("nasdaq", "crypto"):
        assert _mfile(tmp_path, m).read_bytes() == before[m]       # UNTOUCHED
    # …while the combined view sees all three markets
    assert {p["market"] for p in bk["open"]} == {"asx", "nasdaq"}
    assert any(t["market"] == "crypto" for t in bk["closed"])
    combined = json.loads((tmp_path / "vivek_bot_book.json").read_text())
    assert len(combined["open"]) == 2 and len(combined["closed"]) == 1


def test_one_per_symbol_and_company_read_one_markets_book_and_the_manual_says_so(
        tmp_path, monkeypatch):
    """decide() is shown THIS market's open rows (`_open_book_view`); the other
    markets' books reach it only as a count and a notional. So "one per symbol"
    and "one per company" hold inside one market's book: a name listed on both
    stock markets can be held on each. CLAUDE.md said the symbol rule was
    cross-market. This holds the manual's two sentences to what a run does, so
    a change to either side has to change the other."""
    _enable(monkeypatch, tmp_path)
    _write_market_book(tmp_path, "nasdaq", open_=[
        _held("NWS", market="nasdaq", name="News Corporation - Class B Common Stock"),
        _held("MESO", market="nasdaq",
              name="Mesoblast Limited - American Depositary Shares")])
    uni = [{"symbol": "NWS", "yf": "NWS.AX"}, {"symbol": "MSB", "yf": "MSB.AX"}]
    rows = [_row("NWS", name="News Corporation"), _row("MSB", name="Mesoblast Limited")]
    frames = {"NWS.AX": _frame(101.0), "MSB.AX": _frame(101.0)}
    def asx_open(view):          # run_market hands back the combined view
        return sorted(p["symbol"] for p in view["open"] if p["market"] == "asx")

    bk = vr.run_market("asx", rows, frames, uni, now=_aest(2024, 1, 2, 11, 0))
    assert asx_open(bk) == ["MSB", "NWS"], "a row in NASDAQ's book blocked an ASX entry"
    assert len(bk["open"]) == 4          # NASDAQ's two are untouched beside them
    # inside its own market's book both rules bite: the same symbol, and a
    # second line of a held company
    rows.append(_row("MSBN", name="Mesoblast Limited - Notes"))
    uni.append({"symbol": "MSBN", "yf": "MSBN.AX"})
    frames["MSBN.AX"] = _frame(101.0)
    again = vr.run_market("asx", rows, frames, uni, now=_aest(2024, 1, 2, 12, 0))
    assert asx_open(again) == ["MSB", "NWS"]

    import pathlib
    manual = " ".join((pathlib.Path(__file__).resolve().parents[1] / "CLAUDE.md")
                      .read_text(encoding="utf-8").split())
    assert "one per symbol PER MARKET" in manual
    assert "one per symbol cross-market" not in manual
    assert "one position per company on a market" in manual


def test_migration_splits_legacy_and_preserves_unknown_markets(tmp_path, monkeypatch):
    import json
    _enable(monkeypatch, tmp_path)
    legacy = {"version": 1, "mode": "paper",
              "open": [{"symbol": "BHP", "market": "asx", "status": "open",
                        "entry": 100.0, "stop": 96.0, "tp1": 106.0, "tp2": 112.0,
                        "tp3": 120.0, "risk": 4.0, "direction": "long",
                        "scale": [0.25, 0.5, 0.15], "booked_pct": 0.0,
                        "entry_date": "2024-01-01",
                        "tp1_hit": False, "tp2_hit": False, "tp3_hit": False,
                        "realized_r": 0.0, "gross_r": 0.0, "exits": [],
                        "mae": 100.0, "mfe": 100.0},
                       {"symbol": "OLD", "market": "retired_mkt", "status": "open"}],
              "closed": [{"symbol": "CBA", "market": "asx", "status": "closed",
                          "realized_r": 1.0}],
              "guard": {"asx": {"breached": False}}}
    (tmp_path / "vivek_bot_book.json").write_text(json.dumps(legacy), encoding="utf-8")

    uni = [{"symbol": "BHP", "yf": "BHP.AX"}]
    bk = vr.run_market("asx", [], {"BHP.AX": _frame(101.0)}, uni,
                       now=_aest(2024, 1, 2, 11, 0))

    m = json.loads(_mfile(tmp_path, "asx").read_text())
    assert [p["symbol"] for p in m["open"]] == ["BHP"]             # asx slice only
    assert [t["symbol"] for t in m["closed"]] == ["CBA"]
    stray = json.loads((tmp_path / "vivek_bot_book.unassigned.json").read_text())
    assert [e["symbol"] for e in stray["entries"]] == ["OLD"]      # never dropped
    assert any(p["symbol"] == "OLD" for p in bk["open"])           # still visible combined


def test_book_corrupt_error_escapes_generic_exception_handlers():
    """run.py wraps run_market in best-effort `except Exception` blocks; the
    abort only works because BookCorruptError is a SystemExit (a BaseException),
    which those wrappers cannot swallow. Pin that contract."""
    assert issubclass(vr.BookCorruptError, SystemExit)
    assert not issubclass(vr.BookCorruptError, Exception)


# ── off-universe positions must still price (the MDB freeze, 2026-07) ──────────

def _ny(y, m, d, hh, mm):
    return dt.datetime(y, m, d, hh, mm, tzinfo=ZoneInfo("America/New_York"))


def _open_position(symbol="MDB", market="nasdaq"):
    from scanner.vivek_journal import _snapshot
    row = {"symbol": symbol, "name": symbol, "sector": "", "grade": "A+",
           "dir": "LONG", "entry_types": ["break"]}
    plan = {"stop": 96.0, "tp1": 106.0, "tp2": 112.0, "tp3": 120.0,
            "scale": config.VIVEK_TP_SCALE_LONG, "entry_trigger": "break",
            "armed": True, "trigger_bar": None}
    pos = _snapshot(row, "1D", plan, market, 100.0, "2024-01-01")
    pos["market"] = market
    pos["risk_usd"] = 35.0
    return pos


def test_off_universe_position_is_fetched_and_can_stop_out(tmp_path, monkeypatch):
    """A held symbol that fell out of the universe (delist/tier change/list swap)
    must STILL be priced — otherwise its stop can never fire and it squats a
    slot forever (the frozen-MDB bug)."""
    import json
    _enable(monkeypatch, tmp_path)
    book = {"version": 1, "mode": "paper", "open": [_open_position()], "closed": []}
    (tmp_path / "vivek_bot_book.json").write_text(json.dumps(book), encoding="utf-8")

    calls = {}
    def fake_download(tickers, period="6mo"):
        calls["tickers"] = list(tickers)
        return {t: _frame(90.0) for t in tickers}      # below the 96 stop
    import scanner.data
    monkeypatch.setattr(scanner.data, "download", fake_download)

    bk = vr.run_market("nasdaq", [], {}, [], now=_ny(2024, 1, 2, 12, 0))
    assert calls["tickers"] == ["MDB"]                 # fetched directly
    assert bk["open"] == []                            # no longer frozen open
    (closed,) = [t for t in bk["closed"] if t["symbol"] == "MDB"]
    assert closed["status"] == "closed" and closed["exit_reason"] == "stop"


## ── manual bot-book close (2026-07-20, review C4) ───────────────────────────────

def test_close_bot_position_closes_and_persists(tmp_path, monkeypatch):
    import json
    _enable(monkeypatch, tmp_path)
    book = {"version": 1, "mode": "paper",
            "open": [_open_position("MDB", "nasdaq")], "closed": []}
    (tmp_path / "vivek_bot_book.json").write_text(json.dumps(book), encoding="utf-8")
    closed = vr.close_bot_position("MDB", "nasdaq", 98.0, day="2024-01-05")
    assert closed is not None and closed["status"] == "closed"
    assert closed["exit_reason"] == "manual" and closed["exit_price"] == 98.0
    # entry 100 / stop 96 -> risk 4; close @98 -> -0.5R gross on full size
    assert closed["gross_r"] == pytest.approx(-0.5)
    saved = json.loads((tmp_path / "vivek_bot_book.json").read_text(encoding="utf-8"))
    assert saved["open"] == [] and len(saved["closed"]) == 1
    assert (tmp_path / "public_book.json").exists()        # public twin updated too


def test_close_bot_position_books_only_the_remaining_fraction(tmp_path, monkeypatch):
    import json
    _enable(monkeypatch, tmp_path)
    pos = _open_position("MDB", "nasdaq")
    pos["booked_pct"] = 0.25            # TP1 already banked 25% at 106 (+0.375R)
    pos["realized_r"] = 0.375
    pos["gross_r"] = 0.375
    book = {"version": 1, "mode": "paper", "open": [pos], "closed": []}
    (tmp_path / "vivek_bot_book.json").write_text(json.dumps(book), encoding="utf-8")
    closed = vr.close_bot_position("MDB", "nasdaq", 104.0, day="2024-01-05")
    # remaining 75% exits @104 (+1R per unit): 0.375 + 0.75 = 1.125R gross
    assert closed["gross_r"] == pytest.approx(1.125)
    assert closed["booked_pct"] == 1.0


def test_close_bot_position_without_match_leaves_book_unwritten(tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path)
    assert vr.close_bot_position("XYZ", "asx", 10.0) is None
    assert not (tmp_path / "vivek_bot_book.json").exists()  # nothing created/saved


@pytest.mark.parametrize("px", [float("nan"), float("inf"), float("-inf"), 0.0, -1.0])
def test_a_hand_close_refuses_a_price_that_is_not_a_positive_number(px, tmp_path, monkeypatch):
    """`price <= 0` is False for NaN and for +inf, so both used to pass the
    guard: the row left the open book with an exit price and an R that are not
    numbers (written as null), a closed row nothing can repair. Refused before
    the book is even read, and the file stays byte for byte as it was."""
    _enable(monkeypatch, tmp_path)
    _write_market_book(tmp_path, "nasdaq", open_=[
        dict(_open_position("AAA", "nasdaq"), entry_date="2026-12-10")])
    before = _mfile(tmp_path, "nasdaq").read_bytes()
    with pytest.raises(ValueError, match="close price must be positive"):
        vr.close_bot_position("AAA", "nasdaq", px, day="2026-12-22")
    assert _mfile(tmp_path, "nasdaq").read_bytes() == before


# ── a saved book has to agree with itself (#21) ───────────────────────────────
#
# close_bot_position moved a row from open to closed and persisted, leaving
# `summary` counting the closed position as open and `guard` describing a
# session whose realised total had just changed. The window was meant to be
# brief -- the next scan recomputes both -- but nothing guarantees a next scan:
# close the last position of the day on a Friday and the file contradicts its
# own rows all weekend, which is exactly what the dashboard and the health check
# read. Not a trade change: run_market recomputes the guard before decide() is
# ever called, so no entry has ever been made against the stale copy.

def _seed_book(tmp_path, market, open_, summary=None, guard=None):
    """Write the CANONICAL per-market book — the file `close_bot_position` both
    loads and saves. `vivek_bot_book.json` is the DERIVED combined view and
    re-stamps its own `summary.updated_day` from the wall clock, so asserting
    the restamp against it would test `_combined_view` and never `_restamp`."""
    import json
    book = {"version": 2, "mode": "paper", "market": market,
            "open": list(open_), "closed": []}
    if summary is not None:
        book["summary"] = summary
    if guard is not None:
        book["guard"] = guard
    _mfile(tmp_path, market).write_text(json.dumps(book), encoding="utf-8")
    return lambda: json.loads(_mfile(tmp_path, market).read_text(encoding="utf-8"))


def _closeable(tmp_path, monkeypatch, market="nasdaq", **over):
    """One open position on disk, with a stale summary/guard already stamped."""
    _enable(monkeypatch, tmp_path)
    pos = _open_position("MDB", market)
    pos.update(over)
    return _seed_book(
        tmp_path, market, [pos],
        summary={"open": 1, "unreal_usd": -12.5, "updated_day": "2024-01-04"},
        guard={market: {"breached": False, "session_usd": 0.0,
                        "notified": "2024-01-04:daily"}})


def test_a_manual_close_restamps_the_summary_it_just_invalidated(tmp_path, monkeypatch):
    read = _closeable(tmp_path, monkeypatch)
    vr.close_bot_position("MDB", "nasdaq", 98.0, day="2024-01-05")
    saved = read()
    assert saved["summary"]["open"] == 0                  # was 1, and the row is gone
    assert saved["summary"]["unreal_usd"] == 0.0          # no open rows left to carry it
    assert saved["summary"]["updated_day"] == "2024-01-05"


def test_the_summary_counts_the_rows_that_are_actually_left(tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path)
    a = _open_position("MDB", "nasdaq")
    b = _open_position("AXON", "nasdaq")
    b["unreal_usd"] = -40.0
    read = _seed_book(tmp_path, "nasdaq", [a, b],
                      summary={"open": 2, "unreal_usd": -40.0,
                               "updated_day": "2024-01-04"})
    vr.close_bot_position("MDB", "nasdaq", 98.0, day="2024-01-05")
    saved = read()
    assert saved["summary"]["open"] == 1
    assert saved["summary"]["unreal_usd"] == pytest.approx(-40.0)   # AXON's, still open


def test_a_manual_close_moves_the_guard_it_just_changed(tmp_path, monkeypatch):
    """Closing at 98 realises a loss on $35 of risk. The saved session P&L has to
    show it, not the zero it was carrying before the close.

    Bracketed by the row's OWN numbers rather than a hard-coded figure:
    `_apply_costs` runs on close, so the realised figure is net of slippage
    and fees, and re-deriving the cost model here would make the test a second,
    silently diverging implementation of it. Since REFINE200 #14 the closing
    day is a WINDOW: it charges the move from the mark the trade carried into
    the day (no stamp and no last_mark here, so its 100 entry) plus the
    exit's share of costs -- the entry's share belongs to the entry day. So it
    sits strictly between the gross move and the whole-life net R."""
    read = _closeable(tmp_path, monkeypatch)
    vr.close_bot_position("MDB", "nasdaq", 98.0, day="2024-01-05")
    saved = read()
    row = saved["closed"][0]
    realized = row["realized_r"]
    assert realized < -0.5                                 # net of costs, so WORSE
    assert "day_marks" not in row and not row.get("last_mark")
    gross_today = (98.0 - row["entry"]) / row["risk"]      # -0.5R
    g = saved["guard"]["nasdaq"]
    assert realized * 35.0 < g["session_usd"] < gross_today * 35.0
    assert g["session_usd"] < 0                            # moved off the stale 0.0
    assert g["breached"] is False                          # nowhere near the limit


def test_a_close_before_the_days_first_run_books_only_its_own_loss(
        tmp_path, monkeypatch):
    """No run has stamped a reference for the 5th yet. AXON slid from 100 to 97
    on the days before, and none of that is the 5th's P&L."""
    _enable(monkeypatch, tmp_path)
    axon = _open_position("AXON", "nasdaq")
    axon.update(last_mark=97.0, day_marks={"2024-01-02": 100.0})
    read = _seed_book(tmp_path, "nasdaq", [_open_position("MDB", "nasdaq"), axon])
    vr.close_bot_position("MDB", "nasdaq", 98.0, day="2024-01-05")
    saved = read()
    g = saved["guard"]["nasdaq"]
    assert g["unrealised_usd"] == 0.0
    assert g["session_usd"] == g["realised_usd"] < 0
    assert g["week_usd"] < g["session_usd"]                # the slide is the WEEK's
    assert saved["open"][0]["day_marks"] == {"2024-01-02": 100.0}   # not stamped here


def test_the_restamped_guard_does_not_re_announce_an_old_breach(tmp_path, monkeypatch):
    """`notified` is the next scan's dedupe memory. A recompute that dropped it
    would make the following run re-announce a breach already announced."""
    read = _closeable(tmp_path, monkeypatch)
    vr.close_bot_position("MDB", "nasdaq", 98.0, day="2024-01-05")
    assert read()["guard"]["nasdaq"]["notified"] == "2024-01-04:daily"


def test_the_restamp_prices_off_the_books_own_marks_not_nothing(tmp_path, monkeypatch):
    """A price_of returning None for everything would mark the whole book
    unpriced and manufacture an `unmeasured` fail-closed breach out of a routine
    close. The remaining position carries a last_mark and must be counted."""
    _enable(monkeypatch, tmp_path)
    a = _open_position("MDB", "nasdaq")
    b = _open_position("AXON", "nasdaq")
    b["last_mark"] = 99.0                       # priceable from the book alone
    read = _seed_book(tmp_path, "nasdaq", [a, b])
    vr.close_bot_position("MDB", "nasdaq", 98.0, day="2024-01-05")
    g = read()["guard"]["nasdaq"]
    assert g.get("unpriced") == []
    assert g.get("breach_kind") != "unmeasured"


def test_a_restamp_failure_never_costs_the_close(tmp_path, monkeypatch):
    """A stale guard is worse than a fresh one; a close that failed to persist is
    worse than both. The restamp must not be able to swallow the write."""
    read = _closeable(tmp_path, monkeypatch)
    monkeypatch.setattr(vr.vivek_guard, "check",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    closed = vr.close_bot_position("MDB", "nasdaq", 98.0, day="2024-01-05")
    saved = read()
    assert closed is not None and saved["open"] == [] and len(saved["closed"]) == 1
    assert saved["summary"]["open"] == 0            # summary still restamped


def test_a_close_that_matches_nothing_restamps_nothing(tmp_path, monkeypatch):
    """No match means the book is untouched AND unsaved -- including its stale
    summary. Restamping here would write a file the caller was told not to."""
    read = _closeable(tmp_path, monkeypatch)
    assert vr.close_bot_position("NOPE", "nasdaq", 98.0, day="2024-01-05") is None
    assert read()["summary"]["updated_day"] == "2024-01-04"   # untouched


def test_a_time_stop_needs_no_restamp_because_run_market_recomputes(tmp_path, monkeypatch):
    """The other close path runs INSIDE run_market, which recomputes summary and
    guard further down the same call. Pinned so the asymmetry stays deliberate
    rather than looking like an oversight."""
    _enable(monkeypatch, tmp_path)
    pos = _open_position("MDB", "nasdaq")
    pos["entry_date"] = "2023-11-01"                       # long past MAX_HOLD_DAYS
    read = _seed_book(tmp_path, "nasdaq", [pos],
                      summary={"open": 1, "unreal_usd": -12.5,
                               "updated_day": "2023-11-01"})
    import scanner.data
    monkeypatch.setattr(scanner.data, "download",
                        lambda tickers, period="6mo": {t: _frame(101.0) for t in tickers})
    bk = vr.run_market("nasdaq", [], {}, [], now=_ny(2024, 1, 2, 12, 0))
    assert bk["open"] == [] and bk["summary"]["open"] == 0
    saved = read()
    assert saved["summary"]["open"] == 0 and saved["summary"]["updated_day"] == "2024-01-02"


def test_unpriceable_position_gets_auditable_counter(tmp_path, monkeypatch):
    """If a symbol truly has no data anywhere, the freeze must be VISIBLE:
    unpriced_runs counts up on the position instead of a silent stale mark."""
    import json
    _enable(monkeypatch, tmp_path)
    book = {"version": 1, "mode": "paper", "open": [_open_position()], "closed": []}
    (tmp_path / "vivek_bot_book.json").write_text(json.dumps(book), encoding="utf-8")
    import scanner.data
    monkeypatch.setattr(scanner.data, "download", lambda tickers, period="6mo": {})

    bk = vr.run_market("nasdaq", [], {}, [], now=_ny(2024, 1, 2, 12, 0))
    (pos,) = bk["open"]
    assert pos["unpriced_runs"] == 1                   # visible, not silent

    # a second run keeps counting
    bk = vr.run_market("nasdaq", [], {}, [], now=_ny(2024, 1, 3, 12, 0))
    (pos,) = bk["open"]
    assert pos["unpriced_runs"] == 2


# ── verify_books: the Phase 4 track-record integrity gate ──────────────────────

def _vpos(symbol="BHP", market="asx", **kw):
    import copy
    # A complete open row: verify_books also checks units, notional, booked_pct
    # against the exits, the stop against entry - risk (NEXT100 #7) and the date
    # the time stop counts from.
    p = {"symbol": symbol, "market": market, "direction": "long", "status": "open",
         "entry_date": "2024-01-01",
         "entry": 100.0, "stop": 96.0, "risk": 4.0, "risk_usd": 100.0,
         "units": 25.0, "notional": 2500.0, "booked_pct": 0.0, "exits": [],
         "unreal_usd": 0.0, "realized_r": 0.0}
    p.update(kw)
    return copy.deepcopy(p)


def test_verify_books_healthy(monkeypatch, tmp_path):
    _enable(monkeypatch, tmp_path)
    _write_market_book(tmp_path, "asx", open_=[_vpos()])
    _write_market_book(tmp_path, "crypto", open_=[_vpos("BTC", "crypto")])
    vr._write_combined()
    assert vr.verify_books() == []


def test_verify_books_empty_layout_is_ok(monkeypatch, tmp_path):
    _enable(monkeypatch, tmp_path)                 # nothing on disk at all
    assert vr.verify_books() == []


def test_verify_books_flags_cross_market_contamination(monkeypatch, tmp_path):
    _enable(monkeypatch, tmp_path)
    # post-migration layout: all three market files exist; a crypto entry has
    # somehow landed inside the ASX canonical file
    _write_market_book(tmp_path, "asx", open_=[_vpos(), _vpos("BTC", "crypto")])
    _write_market_book(tmp_path, "nasdaq")
    _write_market_book(tmp_path, "crypto")
    vr._write_combined()
    probs = vr.verify_books()
    assert len(probs) == 1 and "DIFFERENT market" in probs[0] and "BTC" in probs[0]


def test_verify_books_flags_duplicate_open_symbol(monkeypatch, tmp_path):
    _enable(monkeypatch, tmp_path)
    _write_market_book(tmp_path, "asx", open_=[_vpos(), _vpos()])
    vr._write_combined()
    probs = vr.verify_books()
    assert any("duplicate open symbols" in p and "BHP" in p for p in probs)


def test_verify_books_flags_stale_combined_and_public(monkeypatch, tmp_path):
    _enable(monkeypatch, tmp_path)
    _write_market_book(tmp_path, "asx", open_=[_vpos()])
    vr._write_combined()
    # a later canonical write that somehow skipped the combined refresh
    _write_market_book(tmp_path, "asx", open_=[_vpos(), _vpos("CBA", "asx")])
    probs = vr.verify_books()
    assert sum("STALE" in p for p in probs) == 2   # combined + public twin


def test_verify_books_flags_missing_combined(monkeypatch, tmp_path):
    _enable(monkeypatch, tmp_path)
    _write_market_book(tmp_path, "asx", open_=[_vpos()])
    probs = vr.verify_books()
    assert sum("MISSING" in p for p in probs) == 2


def test_verify_books_corrupt_market_file_reported_not_raised(monkeypatch, tmp_path):
    _enable(monkeypatch, tmp_path)
    _mfile(tmp_path, "asx").write_text("{not json", encoding="utf-8")
    probs = vr.verify_books()                      # must NOT raise/abort
    assert any("UNPARSEABLE" in p for p in probs)


# ── mark-sanity guard (2026-07-21, Phase 6 P1) ─────────────────────────────────

def _sane_pos(**kw):
    p = {"symbol": "BHP", "market": "asx", "direction": "long", "status": "open",
         "entry": 100.0, "stop": 96.0, "risk": 4.0, "risk_usd": 100.0,
         "last_mark": 100.0}
    p.update(kw)
    return p


def test_sanity_normal_move_accepted_and_tracked():
    pos = _sane_pos()
    assert vr._mark_sanity(pos, 110.0, "asx") == 110.0
    assert pos["last_mark"] == 110.0 and "suspect_price_runs" not in pos


def test_sanity_split_price_rejected_not_managed():
    """A 10:1 split reads as -90% vs the last mark: must NOT manage on it."""
    pos = _sane_pos()
    assert vr._mark_sanity(pos, 10.0, "asx") is None
    assert pos["suspect_price_runs"] == 1 and pos["suspect_price"] == 10.0
    assert pos["last_mark"] == 100.0                     # reference unchanged


def test_sanity_second_hit_alerts_third_accepts(monkeypatch, caplog):
    import scanner.broker.alert_dispatch as ad
    sent: list = []
    monkeypatch.setattr(ad, "send", lambda *a, **k: sent.append(a), raising=False)
    pos = _sane_pos()
    assert vr._mark_sanity(pos, 10.0, "asx") is None     # 1st: silent freeze
    assert sent == []
    assert vr._mark_sanity(pos, 10.1, "asx") is None     # 2nd: alert
    assert pos["suspect_price_runs"] == 2
    assert vr._mark_sanity(pos, 10.05, "asx") == 10.05   # 3rd: accepted as real
    assert pos["last_mark"] == 10.05
    assert "suspect_price_runs" not in pos and "suspect_price" not in pos
    # A fall is reported as a fall, in the alert and on all three log lines.
    assert len(sent) == 1 and "(-90%; limit 35%)" in sent[0][2]
    assert caplog.text.count("-90%") == 3 and "+90%" not in caplog.text
    assert "3 runs in a row - ACCEPTING as real" in caplog.text


def test_sanity_recovery_clears_counter():
    pos = _sane_pos()
    assert vr._mark_sanity(pos, 10.0, "asx") is None
    assert vr._mark_sanity(pos, 101.0, "asx") == 101.0   # sane price returns
    assert "suspect_price_runs" not in pos and pos["last_mark"] == 101.0


def test_sanity_seeds_legacy_position_without_false_positive():
    """Rollout: an old runner +80% from entry has no last_mark — first guarded
    observation must be accepted and become the reference."""
    pos = _sane_pos()
    del pos["last_mark"]
    assert vr._mark_sanity(pos, 180.0, "asx") == 180.0
    assert pos["last_mark"] == 180.0


def test_sanity_crypto_headroom():
    pos = _sane_pos(symbol="BTC", market="crypto")
    assert vr._mark_sanity(pos, 155.0, "crypto") == 155.0    # +55% < 60% limit
    assert vr._mark_sanity(pos, 260.0, "crypto") is None     # +68% > limit


# ── the budget is only spendable by a run that could have used it (#18) ───────
#
# scan.yml walks all three markets in EVERY window, so while ASX is in session
# NASDAQ is scanned closed. The 3-run challenge budget was being consumed by
# runs that could not manage anything, so an overnight split was auto-accepted
# before the market it belongs to had opened once.

def test_a_closed_market_run_does_not_spend_the_challenge_budget(stub_alerts):
    pos = _sane_pos()
    for _ in range(5):                                   # five ASX-window scans
        assert vr._mark_sanity(pos, 10.0, "asx", session_open=False) is None
    assert "suspect_price_runs" not in pos               # nothing was spent
    assert pos["last_mark"] == 100.0                     # basis NOT rebased


def test_the_position_opens_its_next_session_with_the_full_budget(stub_alerts):
    """THE BUG: three closed-market scans used to auto-accept a split price.

    `last_mark` was rebased to the post-split price while `stop` stayed in the
    pre-split basis, so the guard passed the very first in-session tick and the
    runner booked a fake catastrophic exit into the one and only track record.
    """
    pos = _sane_pos()
    for _ in range(3):
        vr._mark_sanity(pos, 10.0, "asx", session_open=False)

    # market opens: the challenge must start from ONE, not from "already spent"
    assert vr._mark_sanity(pos, 10.0, "asx", session_open=True) is None
    assert pos["suspect_price_runs"] == 1
    assert vr._mark_sanity(pos, 10.0, "asx", session_open=True) is None
    assert pos["suspect_price_runs"] == 2
    assert vr._mark_sanity(pos, 10.0, "asx", session_open=True) == 10.0   # 3rd
    assert pos["last_mark"] == 10.0


def test_a_closed_market_suspect_price_still_freezes():
    """Freezing is not the part being suppressed — only the counting is.

    `price` is used after the is_open block to stamp unreal_r/unreal_usd, so a
    closed-market bad print must still be withheld or the loss guard reads a
    lie it can act on.
    """
    pos = _sane_pos()
    assert vr._mark_sanity(pos, 10.0, "asx", session_open=False) is None
    assert pos["suspect_price"] == 10.0
    assert pos["last_mark"] == 100.0


def test_a_closed_market_suspect_alerts_exactly_once(monkeypatch):
    """A split showing up before the open is worth knowing about before the
    open — but scan.yml runs every 15 minutes and the market is shut for 16
    hours, so alerting per run is 60+ pings about one unchanged fact."""
    import scanner.broker.alert_dispatch as ad
    sent: list = []
    monkeypatch.setattr(ad, "send", lambda *a, **k: sent.append(a), raising=False)

    pos = _sane_pos()
    for _ in range(8):
        vr._mark_sanity(pos, 10.0, "asx", session_open=False)
    assert len(sent) == 1
    assert "closed" in sent[0][1] and "(-90%; limit 35%)" in sent[0][2]


def test_a_sane_closed_market_price_clears_the_closed_flag(stub_alerts):
    pos = _sane_pos()
    vr._mark_sanity(pos, 10.0, "asx", session_open=False)
    assert pos["suspect_closed"] is True
    assert vr._mark_sanity(pos, 101.0, "asx", session_open=False) == 101.0
    assert "suspect_closed" not in pos and "suspect_price" not in pos


def test_session_open_defaults_to_true_so_every_existing_caller_is_unchanged(
        stub_alerts):
    """The pre-existing tests above call _mark_sanity positionally. This pins
    that the new kwarg cannot have quietly changed what they assert."""
    pos = _sane_pos()
    assert vr._mark_sanity(pos, 10.0, "asx") is None
    assert pos["suspect_price_runs"] == 1                # counted, as before


def test_a_closed_run_between_two_open_runs_does_not_break_the_streak(stub_alerts):
    """Interleaving is the normal case, not the edge case: crypto is scanned in
    every window and stocks are closed for most of them."""
    pos = _sane_pos()
    assert vr._mark_sanity(pos, 10.0, "asx", session_open=True) is None    # 1
    assert vr._mark_sanity(pos, 10.0, "asx", session_open=False) is None   # skip
    assert pos["suspect_price_runs"] == 1                                  # held
    assert vr._mark_sanity(pos, 10.0, "asx", session_open=True) is None    # 2
    assert vr._mark_sanity(pos, 10.0, "asx", session_open=True) == 10.0    # 3


def test_a_closed_market_seed_still_seeds(stub_alerts):
    """A position with no last_mark has no reference to be suspicious of, so
    the closed-market branch must not be reachable before the guard is armed."""
    pos = _sane_pos()
    del pos["last_mark"]
    assert vr._mark_sanity(pos, 180.0, "asx", session_open=False) == 180.0
    assert pos["last_mark"] == 180.0 and "suspect_closed" not in pos


def test_run_market_passes_the_real_session_state_not_a_constant(
        tmp_path, monkeypatch, stub_alerts):
    """End to end: the wiring, which is the half a unit test cannot see.

    Opens a position in-session, then serves a split price on a CLOSED-session
    run. The position must survive with its budget untouched.
    """
    _enable(monkeypatch, tmp_path)
    uni = [{"symbol": "BHP", "yf": "BHP.AX"}]
    bk = vr.run_market("asx", [_row()], {"BHP.AX": _frame(101.0)}, uni,
                       now=_aest(2024, 1, 2, 11, 0))          # 11:00 = open
    assert len(bk["open"]) == 1

    bk = vr.run_market("asx", [], {"BHP.AX": _frame(10.1)}, uni,
                       now=_aest(2024, 1, 3, 20, 0))          # 20:00 = closed
    assert len(bk["open"]) == 1 and len(bk["closed"]) == 0
    assert "suspect_price_runs" not in bk["open"][0]          # budget intact
    assert bk["open"][0]["suspect_closed"] is True


def test_sanity_guard_prevents_fake_stop_out_in_run_market(tmp_path, monkeypatch):
    """End to end: a split price must NOT close the position via run_market."""
    _enable(monkeypatch, tmp_path)
    uni = [{"symbol": "BHP", "yf": "BHP.AX"}]
    bk = vr.run_market("asx", [_row()], {"BHP.AX": _frame(101.0)}, uni,
                       now=_aest(2024, 1, 2, 11, 0))
    assert len(bk["open"]) == 1
    # next run the feed serves a 10:1-split price: 10.1 (would be a "stop hit")
    bk = vr.run_market("asx", [], {"BHP.AX": _frame(10.1)}, uni,
                       now=_aest(2024, 1, 3, 11, 0))
    assert len(bk["open"]) == 1 and len(bk["closed"]) == 0   # NOT closed
    assert bk["open"][0]["suspect_price_runs"] == 1


def test_a_refused_price_never_reaches_the_loss_guard_and_the_docstring_says_so(
        tmp_path, monkeypatch):
    """A refused price freezes the ROW (no mark, no unrealised figure) and,
    since hc4-3 (owner, 2026-12-22), the loss guard: it reads the last accepted
    mark for that position, as the kill switch does. Before, a 10:1 split read
    as a -$2,272 session and halted new entries on a print the run had just
    refused. This holds the docstring to what the run does."""
    _enable(monkeypatch, tmp_path)
    uni = [{"symbol": "BHP", "yf": "BHP.AX"}]
    vr.run_market("asx", [_row()], {"BHP.AX": _frame(101.0)}, uni,
                  now=_aest(2024, 1, 2, 11, 0))
    bk = vr.run_market("asx", [], {"BHP.AX": _frame(10.1)}, uni,
                       now=_aest(2024, 1, 3, 11, 0))
    pos = bk["open"][0]
    assert pos["suspect_price_runs"] == 1 and pos["last_mark"] == 101.0
    assert pos.get("unreal_r") is None, "the refused print was stamped on the row"
    # ...and the guard measured the last accepted mark, not units x (10.1 - 101)
    g = bk["guard"]["asx"]
    assert g["session_usd"] == 0.0 and not g["breached"] and not g.get("unpriced")
    doc = " ".join((vr._mark_sanity.__doc__ or "").split())
    assert "The freeze reaches the loss guard too" in doc


# ── sector back-fill sources on the OPEN BOOK (2026-07-28) ─────────────────────


def _held(symbol, sector="", notional=5_000.0, entry=100.0, **kw):
    """A schema-complete OPEN position, as run_market's mark-to-market expects
    to find one (``_vpos`` above is the thinner shape verify_books works on)."""
    p = {"id": f"{symbol}-1", "symbol": symbol, "name": symbol, "sector": sector,
         "market": "asx", "direction": "long", "grade": "A+",
         "entry_type": "break", "timeframe": "1D",
         "entry": entry, "stop": entry - 4.0,
         "tp1": entry + 6.0, "tp2": entry + 12.0, "tp3": entry + 20.0,
         "scale": list(config.VIVEK_TP_SCALE_LONG), "risk": 4.0, "rr": 3.0,
         "trigger_bar": None, "entry_date": "2024-01-01",
         "opened_at": "2024-01-01T00:00:00+00:00", "status": "open",
         "tp1_hit": False, "tp2_hit": False, "tp3_hit": False, "booked_pct": 0.0,
         "realized_r": 0.0, "gross_r": 0.0, "cost_r": 0.0, "exits": [],
         "mae": entry, "mfe": entry, "mae_r": 0.0, "mfe_r": 0.0,
         "entry_type_label": "reclaim", "units": notional / entry,
         "notional": notional, "risk_usd": 100.0, "last_mark": entry}
    p.update(kw)
    return p


#
# The per-sector correlation cap exempts a row with no sector, so a HELD
# position that carries none occupies a slot while being invisible to the cap
# it should be filling. Back-fill originally read this scan's rows and then the
# Yahoo cache; neither can reach a holding that has dropped out of the scan and
# was never fetched — which is exactly the row that matters most. The market's
# universe file is the third source and the only one with full coverage.

def test_the_universe_backfills_sectors_the_scan_no_longer_lists(tmp_path, monkeypatch):
    from scanner import sectorcache
    monkeypatch.setattr(sectorcache, "load_cache", lambda: {})   # isolate: universe only
    _enable(monkeypatch, tmp_path)
    _write_market_book(tmp_path, "asx", open_=[
        _held("RIO"),        # in the universe
        _held("ZZZ"),        # in neither
    ])
    uni = [{"symbol": "RIO", "yf": "RIO.AX", "sector": "Materials"}]

    # An EMPTY scan: nothing to match on, so only the universe can fill this.
    bk = vr.run_market("asx", [], {"RIO.AX": _frame(101.0)}, uni,
                       now=_aest(2024, 1, 2, 11, 0))

    held = {p["symbol"]: p for p in bk["open"]}
    assert held["RIO"]["sector"] == "Materials"     # cap can now count it
    assert held["ZZZ"]["sector"] == ""              # unknown stays honestly blank
    # ...and it PERSISTS, so the next run's cap sees it too.
    import json
    on_disk = {p["symbol"]: p for p in
               json.loads(_mfile(tmp_path, "asx").read_text())["open"]}
    assert on_disk["RIO"]["sector"] == "Materials"


def test_a_sector_already_on_the_position_is_never_overwritten(tmp_path, monkeypatch):
    """Back-fill fills holes; it does not re-taxonomise. Overwriting a non-blank
    sector changes which trades get taken (REFINEMENTS #112, owner's call)."""
    from scanner import sectorcache
    monkeypatch.setattr(sectorcache, "load_cache", lambda: {})
    _enable(monkeypatch, tmp_path)
    _write_market_book(tmp_path, "asx", open_=[
        _held("RIO", sector="Metals & Mining")])
    uni = [{"symbol": "RIO", "yf": "RIO.AX", "sector": "Materials"}]
    bk = vr.run_market("asx", [], {"RIO.AX": _frame(101.0)}, uni,
                       now=_aest(2024, 1, 2, 11, 0))
    assert bk["open"][0]["sector"] == "Metals & Mining"


# ── the portfolio ceiling must count THIS market's own exposure ───────────────

def _notional_setup(tmp_path, monkeypatch, cap):
    _enable(monkeypatch, tmp_path)
    monkeypatch.setattr(config, "VIVEK_BOT_MAX_PORTFOLIO_NOTIONAL", float(cap))
    monkeypatch.setattr(config, "VIVEK_BOT_POSITION_NOTIONAL", 5_000.0)
    # $5,000 already committed in THIS market, and nothing anywhere else.
    _write_market_book(tmp_path, "asx", open_=[
        _held("RIO", sector="Materials")])
    return [{"symbol": "BHP", "yf": "BHP.AX", "sector": "Materials"},
            {"symbol": "RIO", "yf": "RIO.AX", "sector": "Materials"}]


def test_this_markets_own_notional_counts_against_the_portfolio_ceiling(tmp_path, monkeypatch):
    """decide() seeds `open_notional` from the runner's `open_book` projection.
    That projection dropped the `notional` field, so the ceiling counted every
    market's exposure EXCEPT the one it was deciding for — an effective ceiling
    of the configured one PLUS whatever this market already held."""
    uni = _notional_setup(tmp_path, monkeypatch, cap=6_000)
    bk = vr.run_market("asx", [_row(sector="Materials")],
                       {"BHP.AX": _frame(101.0), "RIO.AX": _frame(101.0)},
                       uni, now=_aest(2024, 1, 2, 11, 0))
    # $5,000 held + $5,000 for BHP = $10,000 > the $6,000 ceiling -> declined.
    # Unfixed, this market's $5,000 read as $0 and $5,000 <= $6,000 let it in.
    assert [p["symbol"] for p in bk["open"]] == ["RIO"]


def test_the_ceiling_still_admits_an_entry_that_genuinely_fits(tmp_path, monkeypatch):
    """Control for the test above: the block must come from the arithmetic, not
    from the seeded book blocking entries for some unrelated reason."""
    uni = _notional_setup(tmp_path, monkeypatch, cap=11_000)
    bk = vr.run_market("asx", [_row(sector="Materials")],
                       {"BHP.AX": _frame(101.0), "RIO.AX": _frame(101.0)},
                       uni, now=_aest(2024, 1, 2, 11, 0))
    assert sorted(p["symbol"] for p in bk["open"]) == ["BHP", "RIO"]


# ══ DAY REFERENCE MARKS (2026-07-28, TOP100 #13) ══════════════════════════════
# `vivek_guard` measures a session's P&L from the mark the position CARRIED INTO
# that session. Nothing wrote that number; these pin the writer. See
# `_stamp_day_ref` — the ordering against `_mark_sanity` is the load-bearing bit.


def test_day_ref_records_the_previous_runs_mark_not_todays_price():
    pos = _sane_pos(last_mark=100.0)
    vr._stamp_day_ref(pos, "2026-07-28", 108.0)
    assert pos["day_marks"] == {"2026-07-28": 100.0}


def test_day_ref_is_written_once_a_day_and_never_overwritten():
    """Crypto runs 48 scans a day. The second one must not move the reference
    forward, or the session's P&L shrinks toward zero every half hour."""
    pos = _sane_pos(last_mark=100.0)
    vr._stamp_day_ref(pos, "2026-07-28", 100.0)
    pos["last_mark"] = 108.0                      # a later scan marked it up
    vr._stamp_day_ref(pos, "2026-07-28", 108.0)
    assert pos["day_marks"] == {"2026-07-28": 100.0}


def test_day_ref_is_stamped_on_unpriced_runs_too():
    """A position nobody could price still carried a value into the session,
    and the guard's fail-closed branch values exactly those."""
    pos = _sane_pos(last_mark=100.0)
    vr._stamp_day_ref(pos, "2026-07-28", None)
    assert pos["day_marks"] == {"2026-07-28": 100.0}


def test_day_ref_falls_back_to_the_observed_price_for_a_never_marked_row():
    pos = _sane_pos()
    del pos["last_mark"]
    vr._stamp_day_ref(pos, "2026-07-28", 108.0)
    assert pos["day_marks"] == {"2026-07-28": 108.0}


def test_day_ref_writes_nothing_when_there_is_nothing_honest_to_write():
    """No prior mark AND no price: a fabricated reference would silently
    mis-scope every window that reads it. An absent key degrades to `last_mark`
    then `entry` in `ref_price`, which is the documented legacy floor."""
    pos = _sane_pos()
    del pos["last_mark"]
    vr._stamp_day_ref(pos, "2026-07-28", None)
    assert "day_marks" not in pos
    vr._stamp_day_ref(_sane_pos(), "", 108.0)          # no day -> no stamp


def test_day_ref_ignores_a_junk_last_mark():
    pos = _sane_pos(last_mark="oops")
    vr._stamp_day_ref(pos, "2026-07-28", 108.0)
    assert pos["day_marks"] == {"2026-07-28": 108.0}
    neg = _sane_pos(last_mark=-4.0)
    vr._stamp_day_ref(neg, "2026-07-28", 108.0)
    assert neg["day_marks"] == {"2026-07-28": 108.0}


def test_day_ref_prunes_oldest_first_and_keeps_the_weekly_window():
    """The widest window the guard measures is 7 CALENDAR days. Pruning below
    that would silently fall back to the oldest surviving mark and charge more
    of a position's life to the week than belongs to it."""
    pos = _sane_pos(last_mark=100.0)
    for n in range(1, 22):                         # 21 consecutive days
        pos["last_mark"] = 100.0 + n
        vr._stamp_day_ref(pos, f"2026-07-{n:02d}", None)
    assert len(pos["day_marks"]) == vr._DAY_MARK_KEEP
    kept = sorted(pos["day_marks"])
    assert kept[0] == "2026-07-13" and kept[-1] == "2026-07-21"   # oldest dropped
    assert vr._DAY_MARK_KEEP >= 8, "must span a 7-calendar-day window on crypto"


def test_day_ref_beats_mark_sanity_to_the_punch_in_run_market(tmp_path, monkeypatch):
    """THE ORDERING, END TO END. `_mark_sanity` overwrites `last_mark` with
    today's observation. Stamp after it and an overnight gap sits between the
    two references and is charged to NO session at all — it escapes the daily
    guard entirely, which is the exact move the guard exists to catch."""
    _enable(monkeypatch, tmp_path)
    uni = [{"symbol": "BHP", "yf": "BHP.AX"}]
    bk = vr.run_market("asx", [_row()], {"BHP.AX": _frame(101.0)}, uni,
                       now=_aest(2024, 1, 2, 11, 0))
    assert bk["open"][0]["last_mark"] == pytest.approx(101.0)
    # Next session gaps up to 103. The reference for 01-03 must be 101 — where
    # it CLOSED — so the gap counts as that session's P&L.
    bk = vr.run_market("asx", [], {"BHP.AX": _frame(103.0)}, uni,
                       now=_aest(2024, 1, 3, 11, 0))
    pos = bk["open"][0]
    assert pos["day_marks"]["2024-01-03"] == pytest.approx(101.0)
    assert pos["last_mark"] == pytest.approx(103.0)         # marked after


# ── close_bot_batch (2026-08-13): N closes, one process, per-entry tolerance ──
# Born from the stalled strip's real use: nine closes as nine workflow runs is
# nine mutex round trips; as one batch it is one commit. The batch must be
# tolerant per entry (a symbol whose time-stop landed first is skipped, not
# fatal) and loud overall (nothing closed -> the CLI exits non-zero, so the
# workflow never commits a no-op "success").

def _batch_book(tmp_path, market="asx"):
    _write_market_book(tmp_path, market, open_=[
        dict(symbol="AAA", market=market, direction="long", status="open",
             entry=10.0, stop=9.0, risk=1.0, risk_usd=100, booked_pct=0,
             gross_r=0, exits=[], entry_date="2026-08-01"),
        dict(symbol="BBB", market=market, direction="long", status="open",
             entry=5.0, stop=4.5, risk=0.5, risk_usd=100, booked_pct=0,
             gross_r=0, exits=[], entry_date="2026-08-01"),
    ])


class TestCloseBatch:
    def test_batch_closes_every_valid_entry_in_one_call(self, tmp_path, monkeypatch):
        _enable(monkeypatch, tmp_path)
        _batch_book(tmp_path)
        closed, failed = vr.close_bot_batch([
            {"symbol": "AAA", "market": "asx", "price": 11.0},
            {"symbol": "BBB", "market": "asx", "price": 4.75},
        ])
        assert [c["symbol"] for c in closed] == ["AAA", "BBB"]
        assert failed == []
        book = json.loads(_mfile(tmp_path, "asx").read_text())
        assert book["open"] == [] and len(book["closed"]) == 2

    def test_one_bad_entry_does_not_kill_the_rest(self, tmp_path, monkeypatch):
        # THE reason the batch is not a bash loop under `bash -e`: a symbol
        # whose time-stop landed between the strip rendering and the batch
        # arriving must be SKIPPED, not allowed to abort eight good closes.
        _enable(monkeypatch, tmp_path)
        _batch_book(tmp_path)
        closed, failed = vr.close_bot_batch([
            {"symbol": "GONE", "market": "asx", "price": 1.0},    # no match
            {"symbol": "AAA", "market": "asx", "price": 11.0},    # fine
            {"symbol": "BAD", "market": "nope", "price": 1.0},    # bad market
            {"symbol": "NEG", "market": "asx", "price": -1},      # bad price
        ])
        assert [c["symbol"] for c in closed] == ["AAA"]
        assert len(failed) == 3
        assert all("why" in f for f in failed)
        book = json.loads(_mfile(tmp_path, "asx").read_text())
        assert [p["symbol"] for p in book["open"]] == ["BBB"], \
            "the batch closed something it was never asked to touch"

    def test_batch_spans_markets(self, tmp_path, monkeypatch):
        _enable(monkeypatch, tmp_path)
        _batch_book(tmp_path, "asx")
        _batch_book(tmp_path, "nasdaq")
        closed, failed = vr.close_bot_batch([
            {"symbol": "AAA", "market": "asx", "price": 11.0},
            {"symbol": "AAA", "market": "nasdaq", "price": 11.0},
        ])
        assert len(closed) == 2 and failed == []
        assert {c["market"] for c in closed} == {"asx", "nasdaq"}

    def test_a_batch_closes_at_the_books_own_price_not_the_one_that_was_sent(self, tmp_path, monkeypatch):
        # The site sends the mark of the moment the button was pressed; the run
        # can then wait 15 minutes behind a scan, and it is that scan's book it
        # edits: a newer mark (AAA), or a split it restated (BBB, 2:1). A row
        # with no usable mark closes at the price sent.
        _enable(monkeypatch, tmp_path)
        _batch_book(tmp_path)
        path = _mfile(tmp_path, "asx")
        for marks, want in (({"AAA": 9.4, "BBB": 2.6}, {"AAA": 9.4, "BBB": 2.6}),
                            ({"AAA": None, "BBB": 0.0}, {"AAA": 11.0, "BBB": 5.2})):
            _batch_book(tmp_path)
            book = json.loads(path.read_text())
            for row in book["open"]:
                row["last_mark"] = marks[row["symbol"]]
            path.write_text(json.dumps(book))
            closed, failed = vr.close_bot_batch([
                {"symbol": "AAA", "market": "asx", "price": 11.0}, {"symbol": "BBB", "market": "asx", "price": 5.2}])
            assert failed == [] and {c["symbol"]: c["exit_price"] for c in closed} == want
            for c in closed:       # ... and the R is that price's
                assert c["exits"][-1]["price"] == want[c["symbol"]]

    def test_a_price_typed_into_the_single_form_is_booked_as_typed(self, tmp_path, monkeypatch):
        _enable(monkeypatch, tmp_path)
        _batch_book(tmp_path)
        path = _mfile(tmp_path, "asx")
        book = json.loads(path.read_text())
        book["open"][0]["last_mark"] = 9.4
        path.write_text(json.dumps(book))
        assert vr.close_bot_position("AAA", "asx", 10.5)["exit_price"] == 10.5

    def test_all_failed_batch_closes_nothing_and_reports_it(self, tmp_path, monkeypatch):
        _enable(monkeypatch, tmp_path)
        _batch_book(tmp_path)
        closed, failed = vr.close_bot_batch([
            {"symbol": "GONE", "market": "asx", "price": 1.0},
        ])
        assert closed == [] and len(failed) == 1
        book = json.loads(_mfile(tmp_path, "asx").read_text())
        assert len(book["open"]) == 2, "an all-failed batch must leave the book untouched"

    def test_a_price_that_is_not_a_number_is_a_bad_entry_not_a_close(self, tmp_path, monkeypatch):
        # NaN and inf are not <= 0, so the pre-check passed them on; the JSON
        # the workflow hands over can spell either (NaN, "nan", "inf").
        _enable(monkeypatch, tmp_path)
        _batch_book(tmp_path)
        closed, failed = vr.close_bot_batch([
            {"symbol": "AAA", "market": "asx", "price": float("nan")},
            {"symbol": "AAA", "market": "asx", "price": "inf"},
            {"symbol": "AAA", "market": "asx", "price": "nan"},
            {"symbol": "BBB", "market": "asx", "price": 4.75},      # fine
        ])
        assert [c["symbol"] for c in closed] == ["BBB"]
        assert [f["why"] for f in failed] == ["invalid entry (symbol/market/price)"] * 3
        book = json.loads(_mfile(tmp_path, "asx").read_text())
        assert [p["symbol"] for p in book["open"]] == ["AAA"]
        assert book["open"][0].get("exit_price") is None and book["open"][0]["status"] == "open"


class TestCloseBatchCLI:
    """The CLI wrapper itself — because on 2026-08-13 it shipped broken while
    every function-level test stayed green.

    `main()`'s --close-batch branch reads os.environ, and `os` was never
    imported in this module; the suite called close_bot_batch() directly, so
    the NameError's first-ever execution was the owner's real close (run #22,
    26 seconds, PRIORITY INTERRUPT). A CLI feature needs at least one test
    that enters through the CLI. These do, so an unimported name in that
    branch can never reach production again.

    (The meta-cause is worth recording too: the import was "guarded" by
    `grep ^import os file | head -1 || add-it` — and a pipeline's exit status
    is the LAST command's, so `head` returned 0 on an empty match and the
    fallback never ran. CLAUDE.md already documents that exact trap.)
    """

    def _cli(self, monkeypatch, tmp_path, batch_json, argv=("--close-batch",)):
        _enable(monkeypatch, tmp_path)
        monkeypatch.setattr(sys, "argv", ["vivek_run", *argv])
        if batch_json is None:
            monkeypatch.delenv("VIVEK_CLOSE_BATCH", raising=False)
        else:
            monkeypatch.setenv("VIVEK_CLOSE_BATCH", batch_json)
        return vr.main

    def test_cli_batch_closes_and_returns_zero(self, tmp_path, monkeypatch, capsys):
        _batch_book(tmp_path)
        main = self._cli(monkeypatch, tmp_path, json.dumps([
            {"symbol": "AAA", "market": "asx", "price": 11.0},
            {"symbol": "GONE", "market": "asx", "price": 1.0},
        ]))
        main()   # must not raise — one close landed
        out = capsys.readouterr().out
        assert "closed AAA" in out and "SKIPPED GONE" in out
        assert "batch: 1 closed, 1 skipped" in out
        book = json.loads(_mfile(tmp_path, "asx").read_text())
        assert [p["symbol"] for p in book["open"]] == ["BBB"]

    def test_cli_nothing_closed_exits_2_and_leaves_the_book_alone(
            self, tmp_path, monkeypatch):
        _batch_book(tmp_path)
        before = _mfile(tmp_path, "asx").read_text()
        main = self._cli(monkeypatch, tmp_path, json.dumps(
            [{"symbol": "GONE", "market": "asx", "price": 1.0}]))
        with pytest.raises(SystemExit) as e:
            main()
        assert e.value.code == 2
        assert _mfile(tmp_path, "asx").read_text() == before

    @pytest.mark.parametrize("raw", ['[{"symbol":"AAA","market":"asx","price":NaN}]',
                                     '[{"symbol":"AAA","market":"asx","price":Infinity}]',
                                     '[{"symbol":"AAA","market":"asx","price":"inf"}]',
                                     '[{"symbol":"AAA","market":"asx","price":"nan"}]'])
    def test_cli_refuses_a_close_at_a_price_that_is_not_a_number(
            self, raw, tmp_path, monkeypatch, capsys):
        _batch_book(tmp_path)
        before = _mfile(tmp_path, "asx").read_bytes()
        main = self._cli(monkeypatch, tmp_path, raw)
        with pytest.raises(SystemExit) as e:
            main()
        assert e.value.code == 2, "nothing closed, so the run must not read as a success"
        assert "SKIPPED AAA [asx]: invalid entry (symbol/market/price)" in capsys.readouterr().out
        assert _mfile(tmp_path, "asx").read_bytes() == before

    def test_cli_missing_or_bad_env_is_a_usage_error(self, tmp_path, monkeypatch):
        for raw in (None, "", "not json", "{}", "[]"):
            main = self._cli(monkeypatch, tmp_path, raw)
            with pytest.raises(SystemExit) as e:
                main()
            assert e.value.code == 2   # argparse usage error

    def test_the_batch_ceiling_is_the_book_cap_not_a_literal(self):
        # 2026-09-27: the ceiling was a literal 30 that happened to equal the
        # book cap; the book went to 60 and the literal would have refused a
        # close-all of a full book. It now derives from config, so it cannot lag.
        assert vr.CLOSE_BATCH_MAX == config.VIVEK_BOT_MAX_OPEN_TOTAL == 60

    def test_cli_caps_the_batch_at_the_book_cap(self, tmp_path, monkeypatch, capsys):
        _batch_book(tmp_path)
        entries = [{"symbol": f"S{i}", "market": "asx", "price": 1.0}
                   for i in range(vr.CLOSE_BATCH_MAX + 1)]              # 61
        main = self._cli(monkeypatch, tmp_path, json.dumps(entries))
        with pytest.raises(SystemExit) as e:
            main()
        assert e.value.code == 2                                         # usage error
        assert f"capped at {vr.CLOSE_BATCH_MAX} entries, got 61" in capsys.readouterr().err
        book = json.loads(_mfile(tmp_path, "asx").read_text())
        assert len(book["open"]) == 2, "an over-cap batch must not touch the book"

    def test_cli_accepts_a_batch_exactly_at_the_book_cap(self, tmp_path, monkeypatch, capsys):
        # A full 60-slot book must close in ONE run. Two real rows + 58 misses:
        # the ceiling lets it through, the two land, the rest are skipped.
        _batch_book(tmp_path)
        entries = ([{"symbol": "AAA", "market": "asx", "price": 11.0},
                    {"symbol": "BBB", "market": "asx", "price": 11.0}]
                   + [{"symbol": f"S{i}", "market": "asx", "price": 1.0}
                      for i in range(vr.CLOSE_BATCH_MAX - 2)])           # 60 total
        assert len(entries) == 60
        main = self._cli(monkeypatch, tmp_path, json.dumps(entries))
        main()                                                            # must not raise
        out = capsys.readouterr().out
        assert "batch: 2 closed, 58 skipped" in out
        book = json.loads(_mfile(tmp_path, "asx").read_text())
        assert book["open"] == []


# ── REFINE200 #144: a mark accepted OUTSIDE the session is in MAE/MFE ─────────

def test_a_closed_session_accepted_mark_reaches_mae_and_mfe(tmp_path, monkeypatch):
    """The closing scan runs after the session window, so `_mark` never sees
    the close it accepts as last_mark -- the day_marks below the recorded MAE
    on the live book (CBO 2.72 vs 2.725). Every accepted mark is folded."""
    _enable(monkeypatch, tmp_path)
    uni = [{"symbol": "BHP", "yf": "BHP.AX"}]
    bk = vr.run_market("asx", [_row()], {"BHP.AX": _frame(101.0)}, uni,
                       now=_aest(2024, 1, 2, 11, 0))            # in session: fill
    pos = bk["open"][0]
    assert pos["mae"] == pos["mfe"] == 101.0
    bk = vr.run_market("asx", [], {"BHP.AX": _frame(99.0)}, uni,
                       now=_aest(2024, 1, 2, 16, 41))           # closing scan
    pos = bk["open"][0]
    assert pos["last_mark"] == 99.0
    assert pos["mae"] == 99.0 and pos["mae_r"] == pytest.approx(-0.4)   # (99-101)/5
    bk = vr.run_market("asx", [], {"BHP.AX": _frame(103.5)}, uni,
                       now=_aest(2024, 1, 2, 20, 0))            # evening re-scan
    pos = bk["open"][0]
    assert pos["mfe"] == 103.5 and pos["mfe_r"] == pytest.approx(0.5)


def test_a_suspect_price_never_reaches_mae(tmp_path, monkeypatch, stub_alerts):
    """Only ACCEPTED marks are folded: a frozen split print is not a price the
    book used."""
    _enable(monkeypatch, tmp_path)
    uni = [{"symbol": "BHP", "yf": "BHP.AX"}]
    vr.run_market("asx", [_row()], {"BHP.AX": _frame(101.0)}, uni,
                  now=_aest(2024, 1, 2, 11, 0))
    bk = vr.run_market("asx", [], {"BHP.AX": _frame(10.1)}, uni,
                       now=_aest(2024, 1, 3, 11, 0))
    assert bk["open"][0]["mae"] == 101.0


# ── REFINE200 #23: the trade digest names the exit price ─────────────────────

def test_the_trade_digest_prints_the_exit_price_not_none(tmp_path, monkeypatch):
    import scanner.broker.alert_dispatch as ad
    _enable(monkeypatch, tmp_path)
    monkeypatch.setattr(config, "VIVEK_BOT_NOTIFY_TRADES", True)
    sent = []
    monkeypatch.setattr(ad, "send", lambda *a, **k: sent.append(a), raising=False)
    uni = [{"symbol": "BHP", "yf": "BHP.AX"}]
    vr.run_market("asx", [_row()], {"BHP.AX": _frame(101.0)}, uni,
                  now=_aest(2024, 1, 2, 11, 0))
    sent.clear()
    bk = vr.run_market("asx", [], {"BHP.AX": _frame(95.5)}, uni,     # through the 96 stop
                       now=_aest(2024, 1, 3, 11, 0))
    assert bk["closed"] and bk["closed"][0]["exit_price"] == 95.5
    (digest,) = [a for a in sent if a[0] == "order_placed"]
    body = digest[2]
    assert "CLOSE BHP stop @ 95.5" in body and "None" not in body


def test_the_trade_lines_never_raise_on_a_row_without_a_price():
    """The lines are written after the book is saved, so a row with a missing
    or junk number prints "?" there instead of raising; an ordinary row reads
    exactly as it always has."""
    assert vr._trade_lines(
        [{"symbol": "BHP", "direction": "long", "entry": 101.0, "timeframe": "1D", "entry_type": "break"}],
        [{"symbol": "BHP", "exit_reason": "stop", "exit_price": 95.5, "realized_r": -1.1}],
    ) == ["OPEN  BHP long @ 101 (1D break)", "CLOSE BHP stop @ 95.5 -> -1.10R"]
    assert vr._trade_lines(
        [{"symbol": "AAA", "direction": "long", "entry": None, "timeframe": "3D", "entry_type": "reclaim"}, {}],
        [{"symbol": "BBB", "exit_reason": "stop", "exit_price": None, "realized_r": None},
         {"symbol": "CCC", "exit_reason": "time", "realized_r": "n/a"}],
    ) == ["OPEN  AAA long @ ? (3D reclaim)", "OPEN  ? ? @ ? (? ?)",
          "CLOSE BBB stop @ ? -> +0.00R", "CLOSE CCC time @ ? -> ?R"]


def test_a_damaged_row_cannot_fail_the_run_after_the_book_is_saved(tmp_path, monkeypatch, caplog):
    """A row that reads closed but still sits in the open list, with no exit
    price: the run files it under closed and saves the book. Naming it in the
    log must not then raise, or the scan run fails with its book already
    written and the review and stale checks never run."""
    _enable(monkeypatch, tmp_path)
    pos = _open_position("BHP", "asx")
    pos["status"] = "closed"
    _write_market_book(tmp_path, "asx", open_=[pos])
    probed = []
    monkeypatch.setattr(vr, "_stale_probe", lambda *a, **k: probed.append(a[0]) or [])
    with caplog.at_level("INFO", logger="vivek_run"):
        vr.run_market("asx", [], {}, [{"symbol": "BHP", "yf": "BHP.AX"}],
                      now=_aest(2024, 1, 3, 11, 0))
    assert "vivek_run [asx]: CLOSE BHP ? @ ? -> +0.00R" in caplog.messages
    assert probed == ["asx"], "the checks after the save must still run"


# ── REFINE200 #10: the earnings window is the MARKET's day, looked up once ────

def _fake_yf(monkeypatch, dates, calls):
    import types
    mod = types.ModuleType("yfinance")

    class T:
        def __init__(self, sym):
            calls.append(sym)

        @property
        def calendar(self):
            if dates is RuntimeError:
                raise RuntimeError("throttled")
            return {"Earnings Date": dates}
    mod.Ticker = T
    monkeypatch.setitem(sys.modules, "yfinance", mod)


def test_earnings_window_counts_from_the_market_date():
    """Same report, same buffer: in the window from 2024-01-03 (Sydney), out of
    it from 2024-01-02 (UTC at 10:30 Sydney) -- the day the runner used."""
    import types
    mod = types.ModuleType("yfinance")
    mod.Ticker = lambda s: types.SimpleNamespace(calendar={"Earnings Date": [dt.date(2024, 1, 6)]})
    sys.modules["yfinance"], old = mod, sys.modules.get("yfinance")
    try:
        assert vr._earnings_within("BHP.AX", 3, today=dt.date(2024, 1, 3)) is True
        assert vr._earnings_within("BHP.AX", 3, today=dt.date(2024, 1, 2)) is False
    finally:
        if old is None:
            sys.modules.pop("yfinance", None)
        else:
            sys.modules["yfinance"] = old


def test_run_market_asks_with_its_own_local_date(tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path)
    monkeypatch.setattr(config, "VIVEK_BOT_EARNINGS_MARKETS", ("asx",))
    seen = []

    def spy(sym, buf, today=None, cache=None):
        seen.append((sym, today, cache is vr._EARNINGS_CACHE))
        return False
    monkeypatch.setattr(vr, "_earnings_within", spy)
    now = _aest(2024, 1, 3, 10, 30)                         # = 2024-01-02 23:30 UTC
    vr.run_market("asx", [_row()], {"BHP.AX": _frame(101.0)},
                  [{"symbol": "BHP", "yf": "BHP.AX"}], now=now)
    assert seen == [("BHP.AX", dt.date(2024, 1, 3), True)]
    assert now.astimezone(dt.timezone.utc).date() == dt.date(2024, 1, 2)


def test_a_report_in_the_market_window_blocks_the_fill(tmp_path, monkeypatch):
    _enable(monkeypatch, tmp_path)
    monkeypatch.setattr(config, "VIVEK_BOT_EARNINGS_MARKETS", ("asx",))
    monkeypatch.setattr(vr, "_EARNINGS_CACHE", {})
    calls = []
    _fake_yf(monkeypatch, [dt.date(2024, 1, 6)], calls)
    bk = vr.run_market("asx", [_row()], {"BHP.AX": _frame(101.0)},
                       [{"symbol": "BHP", "yf": "BHP.AX"}], now=_aest(2024, 1, 3, 10, 30))
    assert bk["open"] == [] and calls == ["BHP.AX"]


def test_the_calendar_is_looked_up_once_per_symbol_per_day(monkeypatch):
    calls = []
    _fake_yf(monkeypatch, [dt.date(2024, 1, 20)], calls)
    cache = {}
    d = dt.date(2024, 1, 3)
    for _ in range(3):
        assert vr._earnings_within("AAPL", 3, today=d, cache=cache) is False
    assert calls == ["AAPL"]
    vr._earnings_within("MSFT", 3, today=d, cache=cache)
    assert calls == ["AAPL", "MSFT"]
    # a new day asks again, and forgets yesterday's answers
    assert vr._earnings_within("AAPL", 3, today=dt.date(2024, 1, 18), cache=cache) is True
    assert calls == ["AAPL", "MSFT", "AAPL"]
    assert set(cache) == {("AAPL", "2024-01-18")}


def test_a_failed_lookup_fails_open_and_is_not_retried_that_day(monkeypatch):
    calls = []
    _fake_yf(monkeypatch, RuntimeError, calls)
    cache = {}
    d = dt.date(2024, 1, 3)
    assert vr._earnings_within("AAPL", 3, today=d, cache=cache) is False
    assert vr._earnings_within("AAPL", 3, today=d, cache=cache) is False
    assert calls == ["AAPL"]


# ── REFINE200 #6: a plan refused at the fill releases its capacity ────────────

def _one_slot_left(tmp_path, monkeypatch, symbols, blocked):
    """Book one slot short of the global cap; `blocked` report earnings at
    the fill. Returns (universe, frames, decide-call counter)."""
    from scanner.broker import vivek_bot
    _enable(monkeypatch, tmp_path)
    monkeypatch.setattr(config, "VIVEK_BOT_MAX_OPEN_TOTAL", 3)
    monkeypatch.setattr(config, "VIVEK_BOT_EARNINGS_MARKETS", ("asx",))
    _write_market_book(tmp_path, "asx", open_=[_held("XXX"), _held("YYY")])
    monkeypatch.setattr(vr, "_earnings_within",
                        lambda yf, buf, today=None, cache=None: yf in blocked)
    calls = []
    real = vivek_bot.decide

    def counting(rows, *a, **k):
        calls.append([r["symbol"] for r in rows])
        return real(rows, *a, **k)
    monkeypatch.setattr(vivek_bot, "decide", counting)
    uni = [{"symbol": s, "yf": f"{s}.AX"} for s in symbols + ["XXX", "YYY"]]
    frames = {u["yf"]: _frame(101.0) for u in uni}
    return uni, frames, calls


def test_the_next_ranked_plan_fills_when_the_top_one_is_refused_at_the_fill(
        tmp_path, monkeypatch):
    uni, frames, calls = _one_slot_left(tmp_path, monkeypatch, ["AAA", "BBB"], {"AAA.AX"})
    bk = vr.run_market("asx", [_row("AAA"), _row("BBB")], frames, uni,
                       now=_aest(2024, 1, 2, 11, 0))
    held = sorted(p["symbol"] for p in bk["open"])
    assert held == ["BBB", "XXX", "YYY"]                    # BBB took the freed slot
    assert calls == [["AAA", "BBB"], ["BBB"]]               # AAA sat out the refill


def test_the_refill_keeps_the_caps(tmp_path, monkeypatch):
    """Same caps: two candidates, one slot -- the refill fills ONE, never two."""
    uni, frames, calls = _one_slot_left(tmp_path, monkeypatch,
                                        ["AAA", "BBB", "CCC"], {"AAA.AX"})
    bk = vr.run_market("asx", [_row("AAA"), _row("BBB"), _row("CCC")], frames, uni,
                       now=_aest(2024, 1, 2, 11, 0))
    assert sorted(p["symbol"] for p in bk["open"]) == ["BBB", "XXX", "YYY"]


def test_no_refill_when_no_cap_turned_anyone_away(tmp_path, monkeypatch):
    """With room to spare every eligible row was already planned, so asking
    again could add nothing."""
    uni, frames, calls = _one_slot_left(tmp_path, monkeypatch, ["AAA", "BBB"], {"AAA.AX"})
    monkeypatch.setattr(config, "VIVEK_BOT_MAX_OPEN_TOTAL", 10)
    bk = vr.run_market("asx", [_row("AAA"), _row("BBB")], frames, uni,
                       now=_aest(2024, 1, 2, 11, 0))
    assert "BBB" in {p["symbol"] for p in bk["open"]} and len(calls) == 1


def test_the_refill_is_bounded(tmp_path, monkeypatch):
    """Every replacement refused too: VIVEK_BOT_REFILL_PASSES (2) extra asks,
    then stop -- DDD never gets looked at this run."""
    uni, frames, calls = _one_slot_left(
        tmp_path, monkeypatch, ["AAA", "BBB", "CCC", "DDD"], {"AAA.AX", "BBB.AX", "CCC.AX"})
    rows = [_row(s) for s in ("AAA", "BBB", "CCC", "DDD")]
    bk = vr.run_market("asx", rows, frames, uni, now=_aest(2024, 1, 2, 11, 0))
    assert sorted(p["symbol"] for p in bk["open"]) == ["XXX", "YYY"]
    assert calls == [["AAA", "BBB", "CCC", "DDD"], ["BBB", "CCC", "DDD"], ["CCC", "DDD"]]


def test_refill_off_is_the_old_single_pass(tmp_path, monkeypatch):
    uni, frames, calls = _one_slot_left(tmp_path, monkeypatch, ["AAA", "BBB"], {"AAA.AX"})
    monkeypatch.setattr(config, "VIVEK_BOT_REFILL_PASSES", 0)
    bk = vr.run_market("asx", [_row("AAA"), _row("BBB")], frames, uni,
                       now=_aest(2024, 1, 2, 11, 0))
    assert sorted(p["symbol"] for p in bk["open"]) == ["XXX", "YYY"] and len(calls) == 1


def test_a_chased_and_an_unpriced_plan_say_why_in_the_log(tmp_path, monkeypatch, caplog):
    """Every plan refused at the fill leaves a SKIP line with its reason."""
    uni, frames, calls = _one_slot_left(tmp_path, monkeypatch, ["AAA", "BBB", "CCC"], set())
    monkeypatch.setattr(config, "VIVEK_BOT_MAX_OPEN_TOTAL", 10)
    frames["AAA.AX"] = _frame(130.0)                        # beyond TP1 (106)
    del frames["BBB.AX"]
    with caplog.at_level("INFO", logger="vivek_run"):
        bk = vr.run_market("asx", [_row("AAA"), _row("BBB"), _row("CCC")], frames, uni,
                           now=_aest(2024, 1, 2, 11, 0))
    said = [m for m in caplog.messages if m.startswith("SKIP")]
    assert [m.split()[1:3] for m in said] == [["AAA", "[no_chase]"], ["BBB", "[no_price]"]]
    assert "fill 130 is not between the stop 96 and TP1 106" in said[0]
    assert sorted(p["symbol"] for p in bk["open"]) == ["CCC", "XXX", "YYY"]


def test_a_wide_stop_at_the_fill_releases_its_slot_too(tmp_path, monkeypatch):
    """The don't-chase / stop-cap refusals inside _ticket_to_position count."""
    uni, frames, calls = _one_slot_left(tmp_path, monkeypatch, ["AAA", "BBB"], set())
    frames["AAA.AX"] = _frame(130.0)                        # beyond TP1: don't chase
    bk = vr.run_market("asx", [_row("AAA"), _row("BBB")], frames, uni,
                       now=_aest(2024, 1, 2, 11, 0))
    assert sorted(p["symbol"] for p in bk["open"]) == ["BBB", "XXX", "YYY"]


def test_the_not_taken_record_reads_the_rows_the_refill_was_given(tmp_path, monkeypatch):
    """The refill asks decide() over a SHORTER list, so the record must pair
    its answers with that list. AAA is refused at the fill, BBB takes the slot,
    and the refusals around them still name their own rows."""
    uni, frames, calls = _one_slot_left(
        tmp_path, monkeypatch, ["AAA", "WID", "BBB", "CCC", "LVL"], {"AAA.AX"})
    rows = [_row("AAA"), _row("WID", plans={"1D": _plan(stop=50.0)}), _row("BBB"),
            _row("CCC"), _row("LVL", level_tf="h4")]
    bk = vr.run_market("asx", rows, frames, uni, now=_aest(2024, 1, 2, 11, 0))
    assert sorted(p["symbol"] for p in bk["open"]) == ["BBB", "XXX", "YYY"]
    assert calls == [["AAA", "WID", "BBB", "CCC"], ["WID", "BBB", "CCC"]]
    assert vr.LAST_SKIPS["asx"]["reasons"] == {
        "AAA": "earnings", "CCC": "global_cap", "LVL": "level_gate", "WID": "wide_stop"}


def test_a_not_taken_record_that_fails_never_costs_the_fill_or_the_save(
        tmp_path, monkeypatch, caplog):
    _enable(monkeypatch, tmp_path)

    def boom(*a, **k):
        raise RuntimeError("no record")
    monkeypatch.setattr(vr, "_record_skips", boom)
    with caplog.at_level("WARNING", logger="vivek_run"):
        vr.run_market("asx", [_row()], {"BHP.AX": _frame(101.0)},
                      [{"symbol": "BHP", "yf": "BHP.AX"}], now=_aest(2024, 1, 2, 11, 0))
    saved = json.loads(_mfile(tmp_path, "asx").read_text(encoding="utf-8"))
    assert [p["symbol"] for p in saved["open"]] == ["BHP"]
    assert any("not-taken record" in r.getMessage() for r in caplog.records)


# ── REFINE200 #8: a split is restated, not booked as a crash ──────────────────

def _dated(closes: dict):
    """A daily frame from {iso_date: close}."""
    idx = pd.DatetimeIndex([pd.Timestamp(d) for d in closes])
    c = list(closes.values())
    return pd.DataFrame({"Open": c, "High": c, "Low": c, "Close": c, "Volume": 1e6},
                        index=idx)


def _split_pos(**kw):
    p = _held("BHP", entry=100.0)
    p.update({"stop": 90.0, "risk": 10.0, "tp1": 120.0, "tp2": 140.0, "tp3": 160.0,
              "units": 25.0, "notional": 2500.0, "risk_usd": 250.0,
              "mae": 95.0, "mfe": 105.0, "mae_r": -0.5, "mfe_r": 0.5,
              "signal_entry": 100.5, "last_mark": 104.0, "last_mark_day": "2024-01-02",
              "day_marks": {"2024-01-02": 103.0, "2024-01-03": 104.0}})
    p.update(kw)
    return p


ADJUSTED = {"2023-12-29": 50.0, "2024-01-01": 51.0, "2024-01-02": 52.0, "2024-01-03": 51.0}
UNADJUSTED = {"2023-12-29": 100.0, "2024-01-01": 102.0, "2024-01-02": 104.0, "2024-01-03": 52.0}


def _challenge(pos, price, frame, runs=3):
    out = None
    for _ in range(runs):
        out = vr._mark_sanity(pos, price, "asx", frame=frame, day="2024-01-03")
    return out


def test_a_two_for_one_split_restates_the_position(stub_alerts):
    pos = _split_pos()
    assert _challenge(pos, 51.0, _dated(ADJUSTED), runs=2) is None   # still challenged
    assert pos["entry"] == 100.0
    assert vr._mark_sanity(pos, 51.0, "asx", frame=_dated(ADJUSTED), day="2024-01-03") == 51.0
    assert (pos["entry"], pos["stop"], pos["risk"]) == (50.0, 45.0, 5.0)
    assert (pos["tp1"], pos["tp2"], pos["tp3"]) == (60.0, 70.0, 80.0)
    assert (pos["mae"], pos["mfe"], pos["signal_entry"]) == (47.5, 52.5, 50.25)
    assert pos["units"] == 50.0
    assert pos["day_marks"] == {"2024-01-02": 51.5, "2024-01-03": 52.0}
    # basis-free fields do not move
    assert (pos["notional"], pos["risk_usd"], pos["mae_r"], pos["mfe_r"]) == (2500.0, 250.0, -0.5, 0.5)
    assert pos["units"] * pos["entry"] == pos["notional"]
    (sp,) = pos["splits"]
    assert sp == {"date": "2024-01-03", "ratio": 2.0, "mark_before": 104.0, "mark_after": 51.0}
    assert pos["last_mark"] == 51.0 and pos["last_mark_day"] == "2024-01-03"
    # ...and the same run's mark is an ordinary one, not a fake stop
    vj = __import__("scanner.vivek_journal", fromlist=["_mark"])
    vj._mark(pos, 51.0, "2024-01-03", vj.costs_for("asx"))
    assert pos["status"] == "open"


def test_a_genuine_fifty_percent_crash_is_not_a_split(stub_alerts):
    """Same -50% move, but the vendor's history is untouched: a real gap."""
    pos = _split_pos()
    assert _challenge(pos, 52.0, _dated(UNADJUSTED)) == 52.0
    assert pos["entry"] == 100.0 and "splits" not in pos and pos["units"] == 25.0
    vj = __import__("scanner.vivek_journal", fromlist=["_mark"])
    vj._mark(pos, 52.0, "2024-01-03", None)
    assert pos["status"] == "closed" and pos["exit_reason"] == "stop"


def test_a_one_for_ten_consolidation_restates_upward(stub_alerts):
    pos = _split_pos(entry=0.5, stop=0.45, risk=0.05, tp1=0.6, tp2=0.7, tp3=0.8,
                     units=5000.0, mae=0.48, mfe=0.53, signal_entry=0.5,
                     last_mark=0.52, day_marks={"2024-01-02": 0.52})
    frame = _dated({"2024-01-01": 5.1, "2024-01-02": 5.2, "2024-01-03": 5.1})
    assert _challenge(pos, 5.1, frame) == 5.1
    assert pos["splits"][0]["ratio"] == 0.1
    assert (pos["entry"], pos["stop"], pos["units"]) == (5.0, 4.5, 500.0)


def test_no_clean_ratio_in_history_means_no_split(stub_alerts):
    """History moved, but by 1.7x -- not a split ratio: accepted as a move."""
    pos = _split_pos()
    frame = _dated({"2024-01-02": 104.0 / 1.7, "2024-01-03": 52.0})
    assert _challenge(pos, 52.0, frame) == 52.0 and "splits" not in pos


@pytest.mark.parametrize("why", ["no_mark_day", "same_session", "no_frame"])
def test_a_split_that_cannot_be_checked_is_accepted_as_before(why, stub_alerts):
    pos = _split_pos()
    frame = _dated(ADJUSTED)
    if why == "no_mark_day":
        pos.pop("last_mark_day")                 # a row written before #8
    elif why == "same_session":
        pos["last_mark_day"] = "2024-01-03"      # marked off today's own bar
    else:
        frame = None
    assert _challenge(pos, 51.0, frame) == 51.0
    assert "splits" not in pos and pos["entry"] == 100.0


def test_a_split_keeps_every_r_figure_with_a_banked_partial(stub_alerts):
    from scanner import vivek_journal as vj
    costs = vj.costs_for("asx")
    pos = _split_pos(tp1_hit=True, booked_pct=0.25, stop=100.0,
                     exits=[{"reason": "tp1", "price": 120.0, "pct": 0.25, "date": "2023-12-29"}],
                     gross_r=0.5)
    vj._apply_costs(pos, costs)
    before = {k: pos[k] for k in ("gross_r", "cost_r", "realized_r", "mae_r", "mfe_r")}
    assert _challenge(pos, 52.0, _dated(ADJUSTED)) == 52.0   # inside the old MAE..MFE
    assert pos["exits"][0]["price"] == 60.0 and pos["stop"] == 50.0
    vj._mark(pos, 52.0, "2024-01-03", costs)               # re-derives costs + excursions
    assert pos["status"] == "open"
    for k, v in before.items():
        assert pos[k] == pytest.approx(v, abs=1e-3), k


def test_run_market_restates_a_split_instead_of_stopping_out(tmp_path, monkeypatch, stub_alerts):
    """End to end: fill on day 1; day 2 the vendor serves the split-adjusted
    series. Three in-session runs later the position is restated and open."""
    _enable(monkeypatch, tmp_path)
    uni = [{"symbol": "BHP", "yf": "BHP.AX"}]
    bk = vr.run_market("asx", [_row()], {"BHP.AX": _frame(101.0)}, uni,
                       now=_aest(2024, 1, 2, 11, 0))
    assert bk["open"][0]["last_mark_day"] == "2024-01-02"
    adjusted = _dated({"2023-12-29": 50.5, "2024-01-01": 50.5, "2024-01-02": 50.5,
                       "2024-01-03": 51.0})
    for hh in (11, 12, 13):
        bk = vr.run_market("asx", [], {"BHP.AX": adjusted}, uni, now=_aest(2024, 1, 3, hh, 0))
    assert bk["closed"] == []
    (pos,) = bk["open"]
    assert pos["splits"][0]["ratio"] == 2.0
    assert pos["entry"] == 50.5 and pos["stop"] == 48.0           # 96 / 2
    assert pos["day_marks"]["2024-01-03"] == 50.5
