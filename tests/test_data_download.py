"""Downloader resilience: a throttled batch (Yahoo 429 / empty result) must
recover via retry + back-off so coverage stays high, instead of discarding a
whole chunk of tickers at the first sign of throttling.
"""

import numpy as np
import pandas as pd

from scanner import data


def _multi_frame(tickers):
    """A yfinance-style group_by='ticker' MultiIndex OHLCV frame."""
    idx = pd.date_range("2024-01-01", periods=300, freq="D")
    cols = [(t, f) for t in tickers for f in ("Open", "High", "Low", "Close", "Volume")]
    arr = np.column_stack([np.linspace(10, 12, 300) for _ in cols])
    return pd.DataFrame(arr, index=idx, columns=pd.MultiIndex.from_tuples(cols))


def test_download_recovers_throttled_batches(monkeypatch):
    monkeypatch.setattr(data.time, "sleep", lambda *a: None)   # no real waits
    tickers = [f"T{i}.AX" for i in range(250)]                 # 3 chunks at chunk=120
    calls = {"n": 0}

    def fake_dl(batch, **kw):
        calls["n"] += 1
        if calls["n"] % 2 == 1:            # throttle the first attempt of each batch
            return pd.DataFrame()          # empty = throttled
        return _multi_frame(list(batch))   # retry succeeds

    monkeypatch.setattr(data.yf, "download", fake_dl)
    frames = data.download(tickers)
    assert len(frames) == len(tickers)     # every batch recovered on retry — full coverage


def test_recovery_sweep_reclaims_transiently_throttled(monkeypatch):
    """A batch that fails the whole main pass is re-tried on the recovery sweep —
    so transient throttling doesn't permanently cost coverage."""
    from scanner import config
    monkeypatch.setattr(data.time, "sleep", lambda *a: None)
    tickers = [f"T{i}.AX" for i in range(240)]                 # 2 chunks at 120
    calls = {"b1": 0}

    def fake_dl(batch, **kw):
        if "T0.AX" in batch:                                   # the first chunk
            calls["b1"] += 1
            if calls["b1"] <= config.DATA_RETRIES + 1:         # throttled for the entire main pass
                return pd.DataFrame()
        return _multi_frame(list(batch))

    monkeypatch.setattr(data.yf, "download", fake_dl)
    frames = data.download(tickers)
    assert len(frames) == len(tickers)                         # recovery sweep reclaimed the first chunk
    assert "T0.AX" in frames


# ── the second pass asks only for names Yahoo has carried (2026-12-21) ────────

def _yahoo(monkeypatch, never=(), late=()):
    """Yahoo answering every batch: a `never` name always comes back empty, a
    `late` one only the first time. Returns (batches asked for, waits)."""
    asked, waits, seen = [], [], set()

    def fake_dl(batch, **kw):
        asked.append(list(batch))
        df = _multi_frame(list(batch))
        for t in batch:
            if t in never or (t in late and t not in seen):
                df[t] = np.nan
        seen.update(batch)
        return df

    monkeypatch.setattr(data.yf, "download", fake_dl)
    monkeypatch.setattr(data.time, "sleep", waits.append)
    return asked, waits


def test_the_second_pass_asks_only_for_names_yahoo_has_carried(monkeypatch):
    # An ASX universe holds 216 names Yahoo has never listed (bonds, test codes).
    asked, _ = _yahoo(monkeypatch, never=["BOND.AX"], late=["CBA.AX"])
    frames = data.download(["BOND.AX", "BHP.AX", "CBA.AX"], sweep={"BHP.AX", "CBA.AX"})
    assert asked == [["BOND.AX", "BHP.AX", "CBA.AX"], ["CBA.AX"]]     # all of them in pass 1
    assert set(frames) == {"BHP.AX", "CBA.AX"}


def test_nothing_yahoo_carries_missing_means_no_second_pass_and_no_wait(monkeypatch):
    asked, waits = _yahoo(monkeypatch, never=["BOND.AX"])
    assert set(data.download(["BOND.AX", "BHP.AX"], sweep={"BHP.AX"})) == {"BHP.AX"}
    assert len(asked) == 1 and waits == []


def test_without_a_sweep_set_every_failure_is_asked_again(monkeypatch):
    asked, _ = _yahoo(monkeypatch, never=["BOND.AX"], late=["CBA.AX"])
    data.download(["BOND.AX", "BHP.AX", "CBA.AX"])
    assert asked[1] == ["BOND.AX", "CBA.AX"]


def test_the_sweep_set_is_every_name_yahoo_last_priced(tmp_path, monkeypatch):
    monkeypatch.setattr(data, "_CACHE_DIR", tmp_path / "frames")
    assert data.carried_by_yahoo("asx") is None          # no cache: sweep every failure
    data.save_frame_cache("asx", {"BHP.AX": _ohlc()})
    assert data.carried_by_yahoo("asx") == {"BHP.AX"}
    coins = {t: _ohlc() for t in ("RIF-USD", "MNT-USD")}
    coins["RIF-USD"].attrs["source"], coins["MNT-USD"].attrs["source"] = "yahoo", "bybit"
    data.save_frame_cache("crypto", coins)
    assert data.carried_by_yahoo("crypto") == {"RIF-USD"}


def test_the_scan_hands_the_sweep_set_to_the_download(monkeypatch):
    import inspect

    from scanner import run as run_mod
    assert "sweep=carried_by_yahoo(market_key)" in inspect.getsource(run_mod.main)
    asked, _ = _yahoo(monkeypatch, never=["BOND.AX"])
    data.fetch("asx", ["BOND.AX", "BHP.AX"], sweep={"BHP.AX"})
    assert len(asked) == 1                               # fetch() passed it through


def test_download_stays_fast_until_heavy_throttling(monkeypatch):
    """Healthy batches incur no long waits; a long cooldown only kicks in after a
    run of consecutive failures (clear heavy throttling)."""
    from scanner import config
    sleeps = []
    monkeypatch.setattr(data.time, "sleep", lambda s: sleeps.append(s))
    monkeypatch.setattr(data.yf, "download", lambda *a, **k: pd.DataFrame())  # everything throttled
    tickers = [f"T{i}.AX" for i in range(config.DATA_CHUNK * 5)]              # 5 dead batches
    assert data.download(tickers) == {}
    # The big recovery cooldown only appears after DATA_HEAVY_AFTER failures in a row.
    assert any(s >= config.DATA_HEAVY_COOLDOWN * 0.7 for s in sleeps)


def test_download_skips_dead_batch_but_keeps_the_rest(monkeypatch):
    monkeypatch.setattr(data.time, "sleep", lambda *a: None)
    tickers = [f"T{i}.AX" for i in range(240)]                 # 2 chunks at chunk=120

    def fake_dl(batch, **kw):
        if "T0.AX" in batch:               # first chunk is permanently throttled
            return pd.DataFrame()
        return _multi_frame(list(batch))

    monkeypatch.setattr(data.yf, "download", fake_dl)
    frames = data.download(tickers)
    assert 0 < len(frames) < len(tickers)  # dead chunk dropped, healthy chunk kept
    assert "T120.AX" in frames and "T0.AX" not in frames


# ── last-good per-ticker frame cache ────────────────────────────────────────────

def _ohlc(last_date=None, n=60):
    """A plain daily OHLCV frame ending `last_date` (DEFAULT: today).

    The default used to be a hard-coded "2024-06-01". Harmless while nothing
    read the frame's age; since TOP100 #24 `merge_with_cache` refuses a cached
    frame older than FRAME_CACHE_MAX_AGE_DAYS, so a fixed past date would make
    every reuse test silently exercise the FOSSIL path instead of the reuse
    path it is named for. Tests that care about age pass the date explicitly.
    """
    if last_date is None:
        last_date = pd.Timestamp.now().normalize()
    idx = pd.date_range(end=last_date, periods=n, freq="D")
    return pd.DataFrame({"Open": 10.0, "High": 10.5, "Low": 9.5, "Close": 10.0,
                         "Volume": 1e6}, index=idx)


def test_merge_with_cache_reuses_dropped_tickers(tmp_path, monkeypatch):
    """Tickers Yahoo drops this run are filled from the last-good cache."""
    monkeypatch.setattr(data, "_CACHE_DIR", tmp_path / "frames")
    uni = ["A.AX", "B.AX", "C.AX"]
    # First run: all three downloaded → cache primed.
    full = {t: _ohlc() for t in uni}
    merged, stats = data.merge_with_cache("asx", full, uni)
    assert stats == {"fresh": 3, "reused": 0, "merged": 3, "universe": 3,
                     "stale_dropped": 0, "refused": 0}
    # Second run: Yahoo only returns A; B and C must be reused from cache.
    partial = {"A.AX": _ohlc()}
    merged, stats = data.merge_with_cache("asx", partial, uni)
    assert set(merged) == {"A.AX", "B.AX", "C.AX"}
    assert stats["fresh"] == 1 and stats["reused"] == 2 and stats["merged"] == 3


def test_merge_with_cache_drops_out_of_universe(tmp_path, monkeypatch):
    """The cache shouldn't accumulate delisted names forever."""
    monkeypatch.setattr(data, "_CACHE_DIR", tmp_path / "frames")
    data.merge_with_cache("asx", {"OLD.AX": _ohlc(), "A.AX": _ohlc()}, ["OLD.AX", "A.AX"])
    # Next universe no longer contains OLD; a run that drops A reuses only A's slot.
    merged, stats = data.merge_with_cache("asx", {}, ["A.AX"])
    assert set(merged) == {"A.AX"}
    cached = data.load_frame_cache("asx")
    assert "OLD.AX" not in cached


def test_frame_age_days_counts_staleness():
    fresh = _ohlc(last_date=pd.Timestamp.now().normalize())
    assert data._frame_age_days(fresh) == 0
    old = _ohlc(last_date=pd.Timestamp.now().normalize() - pd.Timedelta(days=5))
    assert data._frame_age_days(old) == 5


# ── TOP100 #23: "today" belongs to the exchange, not to the runner ───────────
# `_frame_age_days` compared exchange-local bar dates against the RUNNER's naive
# date. Wrong by up to a day in both directions, and the ASX direction is the
# one that costs money: it understates staleness, and vivek_bot's `stale_data`
# gate is what stops the bot opening a position on a cache-reused frame
# describing a market that has since moved.

def _bar_dated(y, m, d):
    return _ohlc(last_date=pd.Timestamp(f"{y}-{m:02d}-{d:02d}"))


def test_the_asx_date_is_a_day_ahead_of_the_runner_and_the_age_follows(monkeypatch):
    """23:00 UTC Tuesday is already Wednesday in Sydney. Tuesday's bar is one
    ASX day old, and reading it as fresh is what let a stale frame through."""
    import datetime as dt_

    real = dt_.datetime

    class _Fixed(dt_.datetime):
        @classmethod
        def now(cls, tz=None):
            base = real(2026, 7, 21, 23, 0, tzinfo=dt_.timezone.utc)
            return base if tz is None else base.astimezone(tz)

    monkeypatch.setattr(data.dt, "datetime", _Fixed)
    tuesday = _bar_dated(2026, 7, 21)
    assert data._frame_age_days(tuesday) == 0                    # UTC calendar
    assert data._frame_age_days(tuesday, "Australia/Sydney") == 1  # the truth


def test_a_fresh_nasdaq_session_is_not_aged_out_by_the_utc_rollover(monkeypatch):
    """The mirror image. 01:00 UTC Thursday is 21:00 Wednesday in New York, so
    Wednesday's close is that session's own bar — refusing it as a day old would
    skip perfectly fresh setups."""
    import datetime as dt_

    real = dt_.datetime

    class _Fixed(dt_.datetime):
        @classmethod
        def now(cls, tz=None):
            base = real(2026, 7, 23, 1, 0, tzinfo=dt_.timezone.utc)
            return base if tz is None else base.astimezone(tz)

    monkeypatch.setattr(data.dt, "datetime", _Fixed)
    wednesday = _bar_dated(2026, 7, 22)
    assert data._frame_age_days(wednesday) == 1                  # UTC calendar
    assert data._frame_age_days(wednesday, "America/New_York") == 0


def test_an_unusable_timezone_falls_back_to_the_old_answer_not_to_fresh(caplog):
    """A bad zone must degrade to the RUNNER's date, never to 0.

    The tz resolution is deliberately outside the arithmetic's try/except: fold
    it in and an unknown zone returns 0, i.e. "perfectly fresh", which is the
    one answer a freshness check must never give by accident."""
    old = _ohlc(last_date=pd.Timestamp.now().normalize() - pd.Timedelta(days=5))
    with caplog.at_level("WARNING"):
        assert data._frame_age_days(old, "Mars/Olympus") == 5
    assert "timezone" in " ".join(r.getMessage() for r in caplog.records)


def test_the_scan_measures_in_the_market_s_own_zone():
    """The fix is only worth anything if the caller passes the zone. Pinned
    against the source so a later edit cannot quietly drop the argument."""
    import inspect

    from scanner import scan as scan_mod
    assert "_frame_age_days(df, market.timezone)" in inspect.getsource(
        scan_mod.scan_vivek_market)


# ── TOP100 #24: a cached frame stops being data eventually ──────────────────
# `merge_with_cache` back-fills tickers Yahoo dropped this run from the last-good
# cache. Right for the ordinary case (a name misses one batch and reappears) and
# it had NO ceiling — so a ticker Yahoo has not returned since March was handed
# to the scanner as if it were today's bars, its last close published as a live
# mark and used to mark held positions and test their stops.

def _cache_ceiling(monkeypatch, days):
    from scanner import config
    monkeypatch.setattr(config, "FRAME_CACHE_MAX_AGE_DAYS", days, raising=False)


def test_a_cached_frame_past_the_ceiling_leaves_the_scan(tmp_path, monkeypatch, caplog):
    """The whole point. A fossil is refused rather than priced off."""
    monkeypatch.setattr(data, "_CACHE_DIR", tmp_path / "frames")
    _cache_ceiling(monkeypatch, 10)
    uni = ["FRESH.AX", "FOSSIL.AX"]
    old = pd.Timestamp.now().normalize() - pd.Timedelta(days=60)
    data.merge_with_cache("asx", {"FRESH.AX": _ohlc(), "FOSSIL.AX": _ohlc(last_date=old)}, uni)
    with caplog.at_level("WARNING"):
        merged, stats = data.merge_with_cache("asx", {}, uni)
    assert set(merged) == {"FRESH.AX"}          # the fossil is gone, the rest is not
    assert stats["reused"] == 1 and stats["stale_dropped"] == 1
    # Named, not counted. "1 dropped" is not something anyone can act on.
    assert "FOSSIL.AX" in " ".join(r.getMessage() for r in caplog.records)


def test_a_refused_frame_is_forgotten_but_never_at_the_cost_of_the_whole_cache(
        tmp_path, monkeypatch):
    """A refused frame is not re-saved, so the run that stops serving it is also
    the run that drops it — UNLESS dropping it would leave nothing to save.

    Two guards meet here and the order matters. `save_frame_cache` has always
    refused to write an empty dict, so a run in which Yahoo returned nothing at
    all cannot wipe the cache; that guard wins, and the fossil survives on disk.
    It is refused at READ time on every subsequent run regardless, so nothing
    ever reaches the scanner off it — the only cost is disk. That is the right
    way round: the alternative is a total-outage run deleting a cache that would
    have been useful the moment Yahoo came back.
    """
    monkeypatch.setattr(data, "_CACHE_DIR", tmp_path / "frames")
    _cache_ceiling(monkeypatch, 10)
    old = pd.Timestamp.now().normalize() - pd.Timedelta(days=60)

    # NASDAQ: the fossil is the only thing there is, so the run has nothing to
    # save and the empty-write guard leaves the cache alone. Refused all the same.
    data.merge_with_cache("nasdaq", {"FOSSIL": _ohlc(last_date=old)}, ["FOSSIL"])
    merged, stats = data.merge_with_cache("nasdaq", {}, ["FOSSIL"])
    assert merged == {} and stats["stale_dropped"] == 1
    assert "FOSSIL" in data.load_frame_cache("nasdaq")         # kept on disk, unused

    # ASX: something survives, so the save runs and the fossil goes with it.
    uni = ["FOSSIL.AX", "LIVE.AX"]
    data.merge_with_cache("asx", {"FOSSIL.AX": _ohlc(last_date=old),
                                  "LIVE.AX": _ohlc()}, uni)
    assert "FOSSIL.AX" in data.load_frame_cache("asx")         # still there going in
    merged, _ = data.merge_with_cache("asx", {}, uni)
    assert set(merged) == {"LIVE.AX"}
    assert "FOSSIL.AX" not in data.load_frame_cache("asx")     # and gone coming out


def test_a_fresh_download_of_a_fossil_name_is_never_refused(tmp_path, monkeypatch):
    """The ceiling gates the CACHE, never the download. A name Yahoo returns today
    is today's data whatever the cache remembers about it."""
    monkeypatch.setattr(data, "_CACHE_DIR", tmp_path / "frames")
    _cache_ceiling(monkeypatch, 10)
    old = pd.Timestamp.now().normalize() - pd.Timedelta(days=60)
    data.merge_with_cache("asx", {"BACK.AX": _ohlc(last_date=old)}, ["BACK.AX"])
    merged, stats = data.merge_with_cache("asx", {"BACK.AX": _ohlc()}, ["BACK.AX"])
    assert set(merged) == {"BACK.AX"} and stats["stale_dropped"] == 0


def test_zero_restores_the_old_unbounded_reuse_exactly(tmp_path, monkeypatch):
    """The escape hatch has to actually work — an off switch nobody has tested is
    not an off switch, and this is the one knob to reach for if the ceiling ever
    turns out to be cutting into a real outage."""
    monkeypatch.setattr(data, "_CACHE_DIR", tmp_path / "frames")
    _cache_ceiling(monkeypatch, 0)
    ancient = pd.Timestamp.now().normalize() - pd.Timedelta(days=900)
    data.merge_with_cache("asx", {"OLD.AX": _ohlc(last_date=ancient)}, ["OLD.AX"])
    merged, stats = data.merge_with_cache("asx", {}, ["OLD.AX"])
    assert set(merged) == {"OLD.AX"} and stats["stale_dropped"] == 0


def test_the_ceiling_is_measured_in_the_markets_calendar_too(tmp_path, monkeypatch):
    """#23 and #24 are one mechanism: the ceiling is only as honest as the age it
    reads, so `merge_with_cache` must pass the market's zone through rather than
    fall back to the runner's date."""
    import inspect

    src = inspect.getsource(data.merge_with_cache)
    assert '_frame_age_days(cache[t], tz)' in src
    assert 'timezone' in src


def test_the_scan_publishes_how_old_each_mark_is(monkeypatch):
    """A refused frame removes a name from the scan; a REUSED one (inside the
    ceiling) is still a past close being published as a live mark, and the page
    marks every open position off that map. So the age travels with it.

    Sparse by construction: a healthy ASX run publishes ~2,200 marks and every
    one of them is 0. Absent means fresh.
    """
    import inspect

    from scanner import scan as scan_mod
    src = inspect.getsource(scan_mod.scan_vivek_market)
    assert '"price_age": price_age' in src
    assert "price_age[symbol] = age" in src
    # The age must be computed BEFORE the price snapshot, not inside the scoring
    # block below it: a name that fails `evaluate` still publishes a price, and a
    # held position that has dropped out of the setup list is precisely the row
    # that gets priced off cache for weeks.
    assert src.index("age = _frame_age_days(df, market.timezone)") < src.index(
        'prices[symbol] = round(')

    from scanner import run as run_mod
    assert '"price_age": vk.get("price_age")' in inspect.getsource(run_mod.main)


# ── the closes people saw (the insider rule's exam, 24 Dec 2026) ─────────────

def _unadjusted(tickers, n=6):
    """yfinance's answer with auto_adjust=False, actions=True: a 2-for-1 split on day 2 and a 1-for-10 on day 4."""
    idx, parts = pd.date_range("2024-01-01", periods=n, freq="D"), {}
    for t in tickers:
        f = pd.DataFrame({k: np.full(n, 30.0) for k in ("Open", "High", "Low", "Close", "Adj Close")}, index=idx)
        parts[t] = f.assign(Volume=1e6, Dividends=0.0, **{"Stock Splits": [0.0, 0.0, 2.0, 0.0, 0.1, 0.0][:n]})
    return pd.concat(parts, axis=1)


def test_the_closes_people_saw_have_every_later_split_undone(monkeypatch):
    seen = data.seen_closes(_unadjusted(["AAA"])["AAA"])
    # before both 30 x 2 x 0.1; from the 2-for-1 on 30 x 0.1; from the day of the 1-for-10 on, the price as it is
    assert seen.round(9).tolist() == [6.0, 6.0, 3.0, 3.0, 30.0, 30.0]
    flat = _unadjusted(["AAA"])["AAA"].assign(**{"Stock Splits": 0.0, "Adj Close": 1.0})
    assert data.seen_closes(flat).tolist() == [30.0] * 6, "the close as it was, not the one less dividends"


def test_a_split_on_a_row_without_a_price_is_undone_all_the_same(monkeypatch):
    """yfinance books a split on the day Yahoo gives it, also when that day's row is empty or lies after the last bar. Left out
    with its row, it would leave every close before it wrong by the whole split, and nothing would say so."""
    f = _unadjusted(["AAA"])
    f.loc[f.index[[2, 5]], [("AAA", k) for k in ("Open", "High", "Low", "Close", "Adj Close")]] = np.nan
    f.loc[f.index[5], ("AAA", "Stock Splits")] = 4.0
    monkeypatch.setattr(data.yf, "download", lambda batch, **kw: f)
    got = data.download_seen(["AAA"], "10y")["AAA"]
    # days 0 and 1: 30 x 2 x 0.1 x 4; day 3: 30 x 0.1 x 4; day 4: 30 x 4
    assert dict(zip(got.index, got.round(9))) == dict(zip(f.index[[0, 1, 3, 4]], [24.0, 24.0, 12.0, 120.0]))


def test_they_are_asked_for_apart_with_the_same_batches_retries_and_sweep(monkeypatch):
    from scanner import config
    waits, calls = [], []
    monkeypatch.setattr(data.time, "sleep", waits.append)

    def fake(batch, **kw):
        calls.append((list(batch), kw))
        if "T0" in batch and len(calls) <= config.DATA_RETRIES + 1:    # the first batch is throttled for the whole pass
            return pd.DataFrame()
        return _unadjusted(batch)

    monkeypatch.setattr(data.yf, "download", fake)
    tickers = [f"T{i}" for i in range(config.DATA_CHUNK + 5)]
    got = data.download_seen(tickers, "10y")
    assert set(got) == set(tickers) and got["T7"].round(9).iloc[0] == 6.0
    first = tickers[: config.DATA_CHUNK]
    assert [b for b, _ in calls] == [first] * (config.DATA_RETRIES + 1) + [tickers[config.DATA_CHUNK:], first]
    assert all(kw == {"period": "10y", "interval": "1d", "group_by": "ticker", "threads": True, "progress": False,
                      "auto_adjust": False, "actions": True} for _, kw in calls)
    # a wait before each retry, one between the batches, and the pause before the sweep
    assert len(waits) == config.DATA_RETRIES + 2 and max(waits) >= 0.8 * config.DATA_RECOVERY_COOLDOWN


def test_download_asks_yahoo_for_exactly_what_it_did_before(monkeypatch):
    """The scan, the bot and every replay price through download(): the new request may not move a word of theirs."""
    asked = []
    monkeypatch.setattr(data.time, "sleep", lambda *a: None)
    monkeypatch.setattr(data.yf, "download", lambda batch, **kw: asked.append((batch, kw)) or _multi_frame(batch))
    data.download(["AAA", "BBB"], period="2y")
    assert asked == [(["AAA", "BBB"], {"period": "2y", "interval": "1d", "group_by": "ticker", "auto_adjust": True,
                                       "threads": True, "progress": False})]
