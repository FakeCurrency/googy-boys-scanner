"""THE CHART AND THE ENGINE BUILD THE SAME BARS -- the engine's half of the proof
(finding #54, 2026-12-22).

A VIVEK chart draws its 3-Day and Weekly candles, and the 200 SMA under them,
from bars the BROWSER resamples (public/js/chart.js bucketBars /
resampleWeekly, after toExchangeDates has put each daily bar on its exchange
date). The level, the stop and the markers drawn over those candles come from
the ENGINE, which resamples the same daily bars in pandas
(scanner/vivek.py _resample_3day_ohlc / _resample_weekly_ohlc). The two agreed
when measured by hand (0 price differences over 7,293 3-Day and 3,189 weekly
bars; live 200-SMA levels within 0.0003%), and nothing kept it that way: a
changed week boundary on either side would put a plan's level under candles
built from other sessions, and no test would say so.

Two suites now hold it, joined by ONE file, tests/fixtures/chart_engine_parity.json:

  * THIS file regenerates that file from tests/fixtures/history through the
    engine's own functions and fails when the committed copy differs. So the
    file is always "what the engine says", never a number someone typed.
  * test/chart_engine_parity.test.js runs the SHIPPED chart.js over the same
    history and must reproduce the file: bar for bar, and every level.

An engine change therefore shows up here (regenerate), and the regenerated file
then turns the JS suite red if the chart no longer agrees. Neither side can
move alone.

WHAT IS IN THE FILE, AND WHY NOT THE BARS THEMSELVES. 10,000 resampled bars
written out are ~700 KB. Every bar is covered instead by a digest per price
field (the first 16 hex of SHA-256 over each value's big-endian float64 --
exact, because a resampled open/high/low/close is one of the input doubles and
a volume sum of whole shares is exact), and the SHAPE is written out in full so
a failure can name the bar: each bar's stamp (`first` + `step`) and how many
daily bars it holds (`counts`). The first and last two bars of every series are
there in plain numbers for a reader.

THE WEEKLY STAMP IS DELIBERATELY NOT COMPARED FOR EQUALITY. The engine labels
a week by its FRIDAY (pandas W-FRI); the chart stamps a weekly candle with the
week's LAST SESSION. They are the same day unless Friday was a holiday or the
week is still forming: 108 of the 3,189 weekly bars here (11 of them the
forming week at the end of a file) carry a different stamp with identical
prices. That is not drift, so demanding equal stamps would be wrong, and
ignoring stamps would let a real change through. What is pinned instead, per
week: the same sessions (`counts`), the same prices (digests), the distance
from the engine's Friday back to the chart's stamp (`back`, 0-6 days), and that
the chart's own marker lookup (barAtDate) lands an engine date on that candle.

Also in the file: the level the engine publishes at several as-of points (the
last five sessions of each name, so every position of a forming week and of a
forming 3-Day bar is covered, plus three early cuts where the average is the
short-history stand-in, `sma_proxy`); two names replayed on a 7-DAY calendar
(crypto's: a Mon-Fri history cannot tell a Saturday-to-Friday week from a
Monday-to-Sunday one, and crypto is where the chart once disagreed with the
engine); the session-open stamps the price proxy serves, computed here
with zoneinfo, so the chart's re-stamp is checked against a second
implementation of the Sydney and New York calendars in both DST regimes; and
a 4H leg, one name's last 300 sessions spread over hourly bars on Sydney's
clock (the zone yfinance hands intraday bars in) through _resample_4h_ohlc,
because the engine once cut its 4H bars on local midnight while the chart cut
on UTC and only a DST-crossing series shows that.

Regenerate (only after an engine change you meant to make):
    python3 tests/test_chart_engine_parity.py --write
then run `node test/chart_engine_parity.test.js`.
"""
from __future__ import annotations

import datetime as dt
import functools
import hashlib
import json
import os
import pathlib
import struct
import sys
import tempfile
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:        # the --write entry point runs without conftest
    sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import pytest  # noqa: E402

from scanner import config, vivek  # noqa: E402
from scanner.indicators import sma  # noqa: E402

HIST = ROOT / "tests" / "fixtures" / "history" / "asx"
EXPECTED = ROOT / "tests" / "fixtures" / "chart_engine_parity.json"
REGEN = "python3 tests/test_chart_engine_parity.py --write"
SCHEMA = 1

# The as-of points the level is recorded at, as a count of daily bars. Early:
# 100 leaves the weekly frame under VIVEK_MIN_TF_BARS (no plan), 150 puts all
# three timeframes on a short-history average, 450 has a real daily and 3-Day
# 200 and a weekly stand-in. Then the last TAIL_CUTS sessions of the file.
EARLY_CUTS = (100, 150, 450)
TAIL_CUTS = 5
# Names replayed with their bars re-dated onto consecutive calendar days.
SEVEN_DAY = ("CBA", "ELS")
SEVEN_DAY_START = dt.date(2022, 1, 5)      # a Wednesday: the first week is partial
# The name whose dates double as New York sessions for the re-stamp check.
NEW_YORK_LEG = "CBA"
# The 4H leg: this name's last FOUR_HOUR_SESSIONS sessions, each spread over
# one flat hourly bar per entry of FOUR_HOUR_PATTERN (the day's own open,
# high, low or close), from the session open. Real prices, a synthetic clock:
# the history holds no hourly bars. The JS suite reads the pattern from the
# file, so the two sides build the same bars from one definition.
FOUR_HOUR_LEG = "CBA"
FOUR_HOUR_SESSIONS = 300
FOUR_HOUR_PATTERN = ("open", "high", "low", "close", "open", "close")
DAY = dt.timedelta(days=1)
FIELDS = ("open", "high", "low", "close", "volume")

ABOUT = [
    "What the ENGINE (scanner/vivek.py) makes of tests/fixtures/history/asx: its 3-Day and",
    "weekly bars and the level it publishes. Written by tests/test_chart_engine_parity.py,",
    "which fails when this copy differs from the engine; test/chart_engine_parity.test.js",
    "must reproduce it with the shipped public/js/chart.js. Never edit by hand:",
    REGEN,
    "first + step: the stamp of every bar (3D: the bar's first calendar day, steps of 3 days;",
    "1W: the engine's Friday label, steps of 7 days). counts: daily bars in each bar.",
    "back (1W): days from the engine's Friday back to the week's last session, which is the",
    "stamp the chart puts on that candle. The two stamps differ on purpose; see the test.",
    "ohlcv: first 16 hex of SHA-256 over each bar's open / high / low / close / volume as",
    "big-endian float64, one digest per field. daily: the same over (epoch seconds, o,h,l,c,v)",
    "of the input bars. head / tail: the first and last two bars in plain numbers.",
    "sma: for each cut (a count of daily bars) [bars in the frame, level]; the level is",
    "sma(close, min(200, bars)), null under 30 bars where the engine builds no plan.",
    "open_utc: [first daily index, UTC offset in minutes] runs of the session open, the",
    "stamp the price proxy serves a daily bar with.",
    "four_hour: the last `sessions` sessions of `symbol` as one flat hourly bar per `pattern`",
    "entry from the session open; times is the digest of the 4H bars' epoch seconds.",
]


def _epoch(day: dt.date) -> int:
    return int(dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc).timestamp())


def _sha16(fmt: str, rows) -> str:
    h = hashlib.sha256()
    for r in rows:
        h.update(struct.pack(fmt, *r))
    return h.hexdigest()[:16]


def _digits(values, what: str) -> str:
    """One character per bar. A value over 9 needs another encoding, not a
    silent two-character entry that shifts every bar after it."""
    bad = [v for v in values if not (isinstance(v, int) and 0 <= v <= 9)]
    assert not bad, f"{what}: {bad[:5]} do not fit one digit; change the encoding in both suites"
    return "".join(str(v) for v in values)


def _history() -> dict:
    """{symbol: [(date, open, high, low, close, volume)]} from the frozen files."""
    out = {}
    for p in sorted(HIST.glob("*.json")):
        doc = json.loads(p.read_text(encoding="utf-8"))
        out[doc["symbol"]] = [
            (dt.date.fromisoformat(b[0]), float(b[1]), float(b[2]), float(b[3]), float(b[4]), float(b[5]))
            for b in doc["bars"]]
    assert out, f"no history under {HIST}"
    return out


def _frame(rows) -> pd.DataFrame:
    """The engine's daily frame: OHLCV indexed by the session date, the shape
    yfinance and the exchange path both hand scan.py."""
    return pd.DataFrame(
        {"Open": [r[1] for r in rows], "High": [r[2] for r in rows], "Low": [r[3] for r in rows],
         "Close": [r[4] for r in rows], "Volume": [r[5] for r in rows]},
        index=pd.DatetimeIndex([pd.Timestamp(r[0]) for r in rows]))


def _resampled(frame: pd.DataFrame, tf: str) -> pd.DataFrame:
    out = vivek._resample_3day_ohlc(frame) if tf == "3D" else vivek._resample_weekly_ohlc(frame)
    assert out is not None and len(out), f"the engine's {tf} resampler returned nothing"
    return out


def _engine_bars(frame: pd.DataFrame, tf: str) -> list:
    """[(label date, open, high, low, close, volume)] from the engine's resampler."""
    out = _resampled(frame, tf)
    assert all(ts == ts.normalize() for ts in out.index), f"{tf} labels carry a time of day"
    return [(ts.date(), float(o), float(h), float(lo), float(c), float(v))
            for ts, o, h, lo, c, v in zip(out.index, out["Open"], out["High"], out["Low"],
                                          out["Close"], out["Volume"])]


def _span(tf: str, name: str):
    """label -> (first, last) key a bar of that label holds, with the grid the
    label must sit on. A 3-Day bar is its label day and the two after it,
    counted from the epoch; a weekly bar the seven days ENDING on its Friday
    label; a 4H bar the four hours from its label, counted from the epoch in
    UTC (keys are epoch seconds there, dates elsewhere)."""
    def three_day(label):
        assert (_epoch(label) // 86400) % 3 == 0, f"{name} 3D label {label} is not on the epoch's 3-day grid"
        return label, label + 2 * DAY

    def weekly(label):
        assert label.weekday() == 4, f"{name} weekly label {label} is not a Friday"
        return label - 6 * DAY, label

    def four_hour(label):
        assert label % (4 * 3600) == 0, f"{name} 4H label {label} is not on the epoch's 4-hour grid"
        return label, label + 4 * 3600 - 1

    return {"3D": three_day, "1W": weekly, "4H": four_hour}[tf]


def _members(rows, bars, tf: str, name: str) -> list:
    """The input rows inside each engine bar, read off the LABEL alone, and
    the claim that makes the label mean something: every bar is first open /
    max high / min low / last close / summed volume of exactly those rows,
    with no row left over. If a resampler change breaks that reading this
    raises, rather than writing a file that describes something else."""
    span, groups, i = _span(tf, name), [], 0
    for bar in bars:
        lo, hi = span(bar[0])
        group = []
        while i < len(rows) and rows[i][0] <= hi:
            assert rows[i][0] >= lo, f"{name} {tf}: input bar {rows[i][0]} sits in no engine bar"
            group.append(rows[i])
            i += 1
        assert group, f"{name} {tf}: the engine has a bar at {bar[0]} with no input bar in it"
        want = (group[0][1], max(r[2] for r in group), min(r[3] for r in group), group[-1][4],
                sum(r[5] for r in group))
        assert want == bar[1:], f"{name} {tf} {bar[0]}: engine {bar[1:]} is not first/max/min/last/sum {want}"
        groups.append(group)
    assert i == len(rows), f"{name} {tf}: {len(rows) - i} input bars after the last engine bar"
    return groups


def _plain(bar) -> list:
    return [bar[0].isoformat(), bar[1], bar[2], bar[3], bar[4], bar[5]]


def _section(rows, tf: str, name: str) -> dict:
    bars = _engine_bars(_frame(rows), tf)
    groups = _members(rows, bars, tf, name)
    unit = 3 if tf == "3D" else 7
    gaps = [(b[0] - a[0]).days for a, b in zip(bars, bars[1:])]
    assert all(g > 0 and g % unit == 0 for g in gaps), f"{name} {tf}: labels off the {unit}-day grid"
    sec = {
        "n": len(bars),
        "first": bars[0][0].isoformat(),
        "step": _digits([g // unit for g in gaps], f"{name} {tf} step"),
        "counts": _digits([len(g) for g in groups], f"{name} {tf} counts"),
    }
    if tf == "1W":
        sec["back"] = _digits([(bar[0] - g[-1][0]).days for bar, g in zip(bars, groups)],
                              f"{name} 1W back")
    sec["ohlcv"] = [_sha16(">d", [(bar[k],) for bar in bars]) for k in range(1, 6)]
    sec["head"] = [_plain(b) for b in bars[:2]]
    sec["tail"] = [_plain(b) for b in bars[-2:]]
    return sec


def _cuts(n: int) -> list:
    return [c for c in EARLY_CUTS if c < n - TAIL_CUTS] + list(range(n - TAIL_CUTS + 1, n + 1))


def _level(frame: pd.DataFrame):
    """[bars, level] exactly as build_tf_plan takes it: no plan under
    VIVEK_MIN_TF_BARS, else sma(close, min(VIVEK_SMA, bars)) on the last bar."""
    n = len(frame)
    if n < config.VIVEK_MIN_TF_BARS:
        return [n, None]
    return [n, float(sma(frame["Close"], min(config.VIVEK_SMA, n)).iloc[-1])]


def _levels(rows) -> dict:
    cuts = _cuts(len(rows))
    out = {"cuts": cuts, "1D": [], "3D": [], "1W": []}
    for n in cuts:
        frame = _frame(rows[:n])
        out["1D"].append(_level(frame))
        out["3D"].append(_level(_resampled(frame, "3D")))
        out["1W"].append(_level(_resampled(frame, "1W")))
    return out


def _hourly(rows, tz: str, open_min: int):
    """(bars, frame): the 4H leg's hourly bars, [(timestamp, o, h, l, c, v)],
    and the same as the frame yfinance would hand scan.py, indexed on the
    EXCHANGE's clock."""
    zone, hourly = ZoneInfo(tz), []
    for r in rows:
        d = r[0]
        start = pd.Timestamp(dt.datetime(d.year, d.month, d.day, open_min // 60, open_min % 60, tzinfo=zone))
        for k, field in enumerate(FOUR_HOUR_PATTERN):
            px = r[1 + FIELDS.index(field)]
            hourly.append((start + pd.Timedelta(hours=k), px, px, px, px, r[5]))
    frame = pd.DataFrame(
        {"Open": [h[1] for h in hourly], "High": [h[2] for h in hourly], "Low": [h[3] for h in hourly],
         "Close": [h[4] for h in hourly], "Volume": [h[5] for h in hourly]},
        index=pd.DatetimeIndex([h[0] for h in hourly]))
    assert str(frame.index.tz) == tz, "the hourly frame must be in the exchange's zone, as yfinance hands it"
    return hourly, frame


def _four_hour_rows() -> tuple:
    session = _session_table()["asx"]
    return _history()[FOUR_HOUR_LEG][-FOUR_HOUR_SESSIONS:], session["tz"], session["open"]


def _four_hour(rows, tz: str, open_min: int) -> dict:
    """The engine's 4H bars for hourly bars on the exchange's clock."""
    hourly, frame = _hourly(rows, tz, open_min)
    out = vivek._resample_4h_ohlc(frame)
    assert out is not None and len(out), "the engine's 4H resampler returned nothing"
    bars = [(int(ts.timestamp()), float(o), float(h), float(lo), float(c), float(v))
            for ts, o, h, lo, c, v in zip(out.index, out["Open"], out["High"], out["Low"],
                                          out["Close"], out["Volume"])]
    groups = _members([(int(h[0].timestamp()),) + h[1:] for h in hourly], bars, "4H", "4H leg")
    iso = lambda b: [dt.datetime.fromtimestamp(b[0], dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),  # noqa: E731
                     b[1], b[2], b[3], b[4], b[5]]
    return {
        "symbol": FOUR_HOUR_LEG,
        "sessions": len(rows),
        "pattern": list(FOUR_HOUR_PATTERN),
        "4H": {"n": len(bars),
               "times": _sha16(">q", [(b[0],) for b in bars]),
               "counts": _digits([len(g) for g in groups], "4H counts"),
               "ohlcv": [_sha16(">d", [(b[k],) for b in bars]) for k in range(1, 6)],
               "head": [iso(b) for b in bars[:2]],
               "tail": [iso(b) for b in bars[-2:]]},
        "level": _level(out),
    }


def _open_runs(dates, tz: str, hour: int, minute: int) -> list:
    """[[index, UTC offset in minutes]] wherever the session open's offset
    changes: 10:00 Sydney is UTC+10 or +11, 09:30 New York UTC-5 or -4."""
    zone, runs = ZoneInfo(tz), []
    for i, d in enumerate(dates):
        off = dt.datetime(d.year, d.month, d.day, hour, minute, tzinfo=zone).utcoffset()
        minutes = int(off.total_seconds() // 60)
        if not runs or runs[-1][1] != minutes:
            runs.append([i, minutes])
    return runs


def _session_table() -> dict:
    """The engine's session clocks, in the chart's MOM_SESSION shape (minutes
    of the exchange's day). The nightly probe reads the close off the chart's
    table to tell a forming bar from a final one, so the two must be equal."""
    out = {}
    for market in ("asx", "nasdaq"):
        oh, om, ch, cm = config.VIVEK_JOURNAL_SESSION[market]
        out[market] = {"tz": config.MARKETS[market].timezone, "open": oh * 60 + om, "close": ch * 60 + cm}
    return out


def _redated(rows) -> list:
    """The same bars on consecutive calendar days: a 7-day market's calendar."""
    return [(SEVEN_DAY_START + i * DAY,) + r[1:] for i, r in enumerate(rows)]


@functools.lru_cache(maxsize=1)
def build() -> dict:
    hist = _history()
    session = _session_table()
    symbols, totals = {}, {"names": len(hist), "daily": 0, "3D": 0, "1W": 0,
                           "weekly_stamp_differs": 0, "weekly_stamp_differs_forming": 0,
                           "levels": 0, "levels_proxy": 0, "levels_none": 0}
    for name, rows in hist.items():
        dates = [r[0] for r in rows]
        assert dates == sorted(set(dates)), f"{name}: dates are not strictly ascending"
        d3, wk, lv = _section(rows, "3D", name), _section(rows, "1W", name), _levels(rows)
        symbols[name] = {
            "yf": name + config.MARKETS["asx"].suffix,
            "bars": len(rows),
            "first": dates[0].isoformat(),
            "last": dates[-1].isoformat(),
            "daily": _sha16(">q5d", [(_epoch(r[0]),) + r[1:] for r in rows]),
            "open_utc": _open_runs(dates, session["asx"]["tz"], *divmod(session["asx"]["open"], 60)),
            "3D": d3,
            "1W": wk,
            "sma": lv,
        }
        totals["daily"] += len(rows)
        totals["3D"] += d3["n"]
        totals["1W"] += wk["n"]
        totals["weekly_stamp_differs"] += sum(1 for c in wk["back"] if c != "0")
        totals["weekly_stamp_differs_forming"] += 1 if wk["back"][-1] != "0" else 0
        for tf in ("1D", "3D", "1W"):
            for bars, level in lv[tf]:
                key = "levels_none" if level is None else ("levels_proxy" if bars < config.VIVEK_SMA else "levels")
                totals[key] += 1
    seven = {}
    for name in SEVEN_DAY:
        rows = _redated(hist[name])
        seven[name] = {"3D": _section(rows, "3D", name + " 7-day"), "1W": _section(rows, "1W", name + " 7-day"),
                       "sma": _levels(rows)}
    ny_dates = [r[0] for r in hist[NEW_YORK_LEG]]
    four = _four_hour(*_four_hour_rows())
    return {
        "schema": SCHEMA,
        "about": ABOUT,
        "engine": {"sma": config.VIVEK_SMA, "min_tf_bars": config.VIVEK_MIN_TF_BARS,
                   "weekly": "weeks ending Friday (W-FRI), labelled by the Friday",
                   "three_day": "3 calendar days counted from the epoch (72h), labelled by the first",
                   "four_hour": "4 hours counted from the epoch in UTC, labelled by the first"},
        "session": session,
        "totals": totals,
        "symbols": symbols,
        "seven_day": {"start": SEVEN_DAY_START.isoformat(), "symbols": seven},
        "four_hour": four,
        "new_york": {"symbol": NEW_YORK_LEG,
                     "open_utc": _open_runs(ny_dates, session["nasdaq"]["tz"],
                                            *divmod(session["nasdaq"]["open"], 60))},
    }


def dumps(doc, depth: int = 0) -> str:
    """The file's layout: one line per section of a name, so a diff names the
    symbol and the section that moved, and nothing wraps a 600-character run."""
    if isinstance(doc, dict) and doc and depth < 4:
        pad = " " * (depth + 1)
        body = ",\n".join(f"{pad}{json.dumps(k)}: {dumps(v, depth + 1)}" for k, v in doc.items())
        return "{\n" + body + "\n" + " " * depth + "}"
    if isinstance(doc, list) and doc and depth < 2 and all(isinstance(x, str) for x in doc):
        pad = " " * (depth + 1)
        return "[\n" + ",\n".join(pad + json.dumps(x) for x in doc) + "\n" + " " * depth + "]"
    return json.dumps(doc, separators=(", ", ": "), allow_nan=False)


def write() -> None:
    text = dumps(build()) + "\n"
    fd, tmp = tempfile.mkstemp(prefix=".chart_engine_parity.", dir=str(EXPECTED.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.chmod(tmp, 0o644)                      # mkstemp makes it owner-only
        os.replace(tmp, EXPECTED)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    print(f"wrote {EXPECTED.relative_to(ROOT)} ({len(text)} bytes)")


# --------------------------------------------------------------------------- #
# the gate
# --------------------------------------------------------------------------- #

def _committed() -> dict:
    assert EXPECTED.exists(), f"{EXPECTED.relative_to(ROOT)} is missing: {REGEN}"
    return json.loads(EXPECTED.read_text(encoding="utf-8"))


def _diff(want, got, path: str = "") -> list:
    """Every place the committed file and the engine disagree. Levels are
    floats out of a rolling mean, compared to 1e-10 (a pandas build or another
    CPU may round the last bits differently; one changed close moves a 200-bar
    average by 1e-7 or more); everything else is exact."""
    if isinstance(want, dict) and isinstance(got, dict):
        out = [f"{path}/{k}: only in the {'file' if k in got else 'engine'}"
               for k in sorted(set(want) ^ set(got))]
        for k in want:
            if k in got:
                out += _diff(want[k], got[k], f"{path}/{k}")
        return out
    if isinstance(want, list) and isinstance(got, list):
        if len(want) != len(got):
            return [f"{path}: {len(got)} entries in the file, {len(want)} from the engine"]
        out = []
        for i, (w, g) in enumerate(zip(want, got)):
            out += _diff(w, g, f"{path}[{i}]")
        return out
    if isinstance(want, float) and isinstance(got, (int, float)) and not isinstance(got, bool):
        return [] if got == pytest.approx(want, rel=1e-10, abs=0) else [f"{path}: file {got!r}, engine {want!r}"]
    return [] if (want == got and type(want) is type(got)) else [f"{path}: file {got!r}, engine {want!r}"]


def test_the_expected_file_is_what_the_engine_says():
    """The committed file equals a fresh run of the engine over the frozen
    history. Red here means the ENGINE's bars or levels moved (or the history
    did): regenerate, then let the JS suite say whether the chart still agrees."""
    diffs = _diff(build(), _committed())
    assert not diffs, (
        f"tests/fixtures/chart_engine_parity.json no longer matches the engine in {len(diffs)} place(s):\n  "
        + "\n  ".join(diffs[:12])
        + f"\nIf the engine change was meant: {REGEN}, then run node test/chart_engine_parity.test.js. "
          "A red JS suite after that means the chart draws other bars than the engine grades.")


def test_the_file_is_in_the_generators_layout():
    """A hand edit, a reformat or a merge that reorders keys shows up here."""
    text = EXPECTED.read_text(encoding="utf-8")
    assert text == dumps(json.loads(text)) + "\n", (
        f"tests/fixtures/chart_engine_parity.json was not written by the generator: {REGEN}")
    assert len(text) < 90_000, f"the expected file grew to {len(text)} bytes; it is meant to stay small"


def test_the_counts_are_the_ones_measured_by_hand():
    """The reviewer's figures (finding #54), so the proof is known to cover the
    same ground: 7,293 3-Day and 3,189 weekly bars on twelve names, 108 weekly
    bars whose engine label is not the chart's stamp."""
    t = _committed()["totals"]
    assert (t["names"], t["3D"], t["1W"]) == (12, 7293, 3189), t
    assert t["weekly_stamp_differs"] == 108 and t["weekly_stamp_differs_forming"] == 11, t
    assert t["levels"] > 100 and t["levels_proxy"] > 50 and t["levels_none"] >= 12, t


def _plans():
    """Every recorded level beside a real plan on the same frame."""
    for name, rows in _history().items():
        lv = build()["symbols"][name]["sma"]
        for i, n in enumerate(lv["cuts"]):
            frame = _frame(rows[:n])
            frames = {"1D": frame, "3D": _resampled(frame, "3D"), "1W": _resampled(frame, "1W")}
            for tf, f in frames.items():
                yield name, n, tf, f, lv[tf][i]


def test_the_recorded_level_is_the_level_a_plan_publishes():
    """The file's level is tied to build_tf_plan itself, not to this file's
    reading of it: wherever the engine builds a plan its `level` is the
    recorded number rounded to 8 places, its `sma_window` the recorded window,
    and under VIVEK_MIN_TF_BARS it builds none."""
    checked = short = 0
    for name, n, tf, frame, (bars, level) in _plans():
        plan = vivek.build_tf_plan(frame, "long") or vivek.build_tf_plan(frame, "short")
        assert bars == len(frame)
        if level is None:
            assert plan is None, f"{name} {tf} @{n}: a plan on {bars} bars"
            short += 1
            continue
        if plan is None:
            continue                              # a degenerate plan (no usable stop): no level to tie
        window = min(config.VIVEK_SMA, bars)
        assert plan["level"] == round(level, 8), f"{name} {tf} @{n}: plan {plan['level']} vs {level}"
        assert plan["sma_window"] == window and plan["sma_proxy"] == (window < config.VIVEK_SMA)
        checked += 1
    assert checked >= 250 and short >= 12, (checked, short)


def test_the_4h_leg_is_the_plan_the_4h_toggle_draws():
    """The same tie for 4H: build_h4_plan on the leg's hourly frame publishes
    the recorded level, on a full 200-bar window."""
    _hourly_bars, frame = _hourly(*_four_hour_rows())
    bars, level = build()["four_hour"]["level"]
    plan = vivek.build_h4_plan(frame, "long") or vivek.build_h4_plan(frame, "short")
    assert plan is not None, "no 4H plan on the leg's hourly frame"
    assert plan["level"] == round(level, 8)
    assert plan["sma_window"] == config.VIVEK_SMA and bars > 2 * config.VIVEK_SMA
    # Both Sydney offsets are in the slice, or the leg proves nothing about DST.
    offsets = {ts.utcoffset() for ts in frame.index}
    assert offsets == {dt.timedelta(hours=10), dt.timedelta(hours=11)}, offsets


def test_a_moved_engine_bar_is_caught(monkeypatch):
    """Mutation check kept as a test: shift the engine's week to end on
    Thursday, its 3-Day grid by a day, or cut its 4H bars on the exchange's
    midnight (the REFINE200 #106 defect), and the comparison names it."""
    def shifted_week(df):
        return df.resample("W-THU").agg(vivek._OHLCV_AGG).dropna()

    def shifted_3d(df):
        return df.resample("72h", origin=pd.Timestamp("1970-01-02")).agg(vivek._OHLCV_AGG).dropna()

    def local_midnight_4h(df):
        return df.resample("4h").agg(vivek._OHLCV_AGG).dropna()

    for attr, fake in (("_resample_weekly_ohlc", shifted_week), ("_resample_3day_ohlc", shifted_3d),
                       ("_resample_4h_ohlc", local_midnight_4h)):
        with monkeypatch.context() as m:
            m.setattr(vivek, attr, fake)
            build.cache_clear()
            try:
                with pytest.raises(AssertionError):
                    _diff_or_raise()
            finally:
                build.cache_clear()


def _diff_or_raise():
    diffs = _diff(build(), _committed())
    assert not diffs, diffs[:3]


if __name__ == "__main__":
    if sys.argv[1:] == ["--write"]:
        write()
    else:
        raise SystemExit(f"usage: {REGEN}")
