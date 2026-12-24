"""Cycle hc4-3 (owner, 2026-12-22: "Do it all", then "New cycle now").

What changed for NEW entries and for the guards, each held to the shipped code:
no 3D reclaim, no preferred line / note / warrant / LIC, no loan-note or franc
peg in the crypto universe, no candle that has not opened yet, the loss guard
off the last accepted mark (tests/test_vivek_run.py), and the kill switch
never trading a newer mark for an older quote.
"""
import datetime as dt
from urllib.parse import parse_qs, urlparse

import pandas as pd
import pytest

from scanner import config, conviction, exchange_data as X, scan, universe
from scanner.broker import kill_switch as ks
from scanner.broker import vivek_bot as vb


def _plan(trigger="break"):
    return {"armed": True, "entry_trigger": trigger, "entry": 100.0, "stop": 96.0,
            "tp1": 106.0, "tp2": 112.0, "tp3": 120.0, "rr": 3.0, "scale": config.VIVEK_TP_SCALE_LONG}


def _row(name="Operating Co", plans=None, sector="Industrials"):
    return {"symbol": "X", "name": name, "sector": sector, "dir": "LONG", "grade": "A+",
            "plans": plans or {"1D": _plan()}}


def test_the_3d_reclaim_is_in_no_cell():
    assert config.VIVEK_BOT_CYCLE_TAG == "hc4-4"         # hc4-3 ran 22 to 24 Dec 2026; its cells stand
    assert config.VIVEK_BOT_ENTRY_CELLS == {"1W": ("reclaim", "break"), "1D": ("break",)}
    assert conviction.HC_CELLS == {tf: tuple(v) for tf, v in config.VIVEK_BOT_ENTRY_CELLS.items()}
    d = vb.evaluate_setup(_row(plans={"3D": _plan("reclaim")}))
    assert d["take"] is False and d["code"] == "no_cell_plan"
    assert vb.evaluate_setup(_row(plans={"1W": _plan("reclaim")}))["take"] is True


@pytest.mark.parametrize("name", [
    "Huntington Bancshares Inc - Depositary Shares 5.70% Series C Preferred Stock",
    "Hearts and Minds Investments Limited",
    "Navigator Global Investments Limited",
    "Some Co - 6.25% Notes due 2030",
    "Acme Acquisition Corp - Warrants",
])
def test_a_listed_product_is_refused_and_an_operating_company_is_not(name, monkeypatch):
    # hc4-4 (owner, 24 Dec 2026, item 3): an "Investments Limited" name is a
    # LIC only under a blank or financial sector label, which every real LIC
    # carries (HM1 "Not Applic" in the directory, NGI "Financial Services").
    sector = "Financial Services" if "Investments" in name else "Industrials"
    d = vb.evaluate_setup(_row(name=name, sector=sector))
    assert d["take"] is False and d["code"] == "listed_product"
    assert vb.evaluate_setup(_row(name="Preferred Networks Operating Co"))["take"] is True
    monkeypatch.setattr(config, "VIVEK_BOT_EXCLUDE_PRODUCTS", False)      # the switch is the only gate
    assert vb.evaluate_setup(_row(name=name, sector=sector))["take"] is True


def test_the_loan_notes_and_the_franc_peg_are_out_of_the_crypto_universe():
    for sym in ("PC0000015", "PC0000023", "PC0000033", "PC0000049", "PC0000077",
                "PC0000085", "PC0000097", "CHFAU"):
        assert universe._is_stable(sym), sym
    for sym in ("BTC", "PCX", "PC00000", "PAXG", "CHZ"):
        assert not universe._is_stable(sym), sym


def test_coinbase_drops_a_candle_that_has_not_opened_yet(monkeypatch):
    now = dt.datetime.now(dt.timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    t = int(now.timestamp())

    def get(url, timeout=None):
        start = dt.datetime.fromisoformat(parse_qs(urlparse(url).query)["start"][0])
        if start < now - dt.timedelta(days=400):
            return []
        return [[t + 86_400, 9.0, 13.0, 10.0, 99.0, 5.0],            # tomorrow's: not a bar yet
                [t, 9.0, 13.0, 10.0, 12.0, 5.0], [t - 86_400, 8.0, 11.0, 9.0, 10.0, 4.0]]

    monkeypatch.setattr(X, "_get_json", get)
    monkeypatch.setattr(X.time, "sleep", lambda s: None)
    df = X._coinbase("QNT", None, 5)
    assert df.index[-1] == pd.Timestamp(now.date()) and df["Close"].iloc[-1] == 12.0


def test_a_bar_dated_after_now_is_never_a_completed_bar():
    now = dt.datetime(2026, 12, 22, 3, 0, tzinfo=dt.timezone.utc)
    assert scan._bar_is_forming("crypto", dt.date(2026, 12, 23), now) is True
    assert scan._bar_is_forming("crypto", dt.date(2026, 12, 22), now) is True
    assert scan._bar_is_forming("crypto", dt.date(2026, 12, 21), now) is False
    assert scan._bar_is_forming("asx", dt.date(2026, 12, 23), now) is True


def test_the_kill_switch_keeps_the_mark_over_an_older_stock_quote(monkeypatch, caplog):
    import scanner.data as sdata

    def frame(px, end):
        return pd.DataFrame({"Close": [px] * 3}, index=pd.date_range(end=end, periods=3, freq="D"))

    def pos(sym, day):
        return {"symbol": sym, "market": "asx", "entry": 40.0, "last_mark": 41.0, "last_mark_day": day}

    monkeypatch.setattr(sdata, "download", lambda tickers, **kw: {
        "OLD.AX": frame(42.0, "2026-12-18"), "NEW.AX": frame(43.0, "2026-12-21")})
    book = {"open": [pos("OLD", "2026-12-21"), pos("NEW", "2026-12-21")], "closed": []}
    with caplog.at_level("INFO"):
        q = ks._live_marks(book)
    assert q == {("NEW", "asx"): 43.0}, "a quote older than the mark replaced it"
    assert any("1 stock quote(s) older than the book's mark" in m for m in caplog.messages)
    # nothing to compare against = the quote is used, as before
    assert ks._bar_older_than_mark(frame(42.0, "2026-12-18"), {"symbol": "X"}) is False
