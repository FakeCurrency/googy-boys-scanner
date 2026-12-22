"""Sector dashboard carry-forward (2026-07-28).

sectors.fetch() rebuilds public/data/sectors.json from scratch on EVERY run,
but enrich() only runs for the markets that run actually scanned. So the
hourly crypto-only job was republishing the ASX and US blocks with their
movers and rotation line deleted, and the sectors page lost them until the
next equity scan rebuilt them. Observed in the history as a daily
oscillation: scan +337/-99, crypto bot +6/-244.

These pin the carry-forward that stops it, and pin that a market this run DID
enrich is never overwritten by the older file.

2026-12-21: the index and sector cards carry too. Yahoo takes back daily closes
it has already served, and the cards went back a session (US, every evening) or
measured one day's move over two (ASX). The published pair of closes is what the
next read is checked against.

2026-09-27: the "Explain like I'm 5" box and the biggest-volume list came off
the NEWS page (owner: "I don't need it"), so enrich() stopped computing
``eli5`` / ``top_volume`` and they left ENRICHED_KEYS. The last test below pins
that a file published BEFORE the removal cannot carry them back in.

2026-12-22: each market's block says whether its exchange is shut (`shut`), for
the page's headings: their clock knew no holidays, and on Thanksgiving read "US
session in progress" over Wednesday's numbers. It is the stamp's own answer and
is never carried.
"""

import datetime as dt
import json
import pathlib
import urllib.error

import pandas as pd
import pytest

from scanner import sectors


def _published(detail="Materials led the session", movers=None):
    return {"markets": {
        "asx": {"label": "ASX", "rotation": "Materials led",
                "top_movers": movers or {"winners": [{"symbol": "WTC"}], "losers": []},
                "rotation_detail": detail,
                "enriched_at": "2026-07-27T06:40:00+00:00"},
        "us": {"label": "US", "rotation": "Tech led"}}}


def _rebuilt():
    """What fetch() hands back on a crypto-only run: indices/sectors only."""
    return {"markets": {"asx": {"label": "ASX", "rotation": "Materials led"},
                        "us": {"label": "US", "rotation": "Tech led"}}}


def test_unenriched_market_keeps_the_last_published_depth():
    sec = _rebuilt()
    moved = sectors.carry_forward(sec, _published())
    assert moved == len(sectors.ENRICHED_KEYS)
    asx = sec["markets"]["asx"]
    assert asx["top_movers"]["winners"][0]["symbol"] == "WTC"
    assert asx["rotation_detail"] == "Materials led the session"
    # The age must ride along or a carried block would masquerade as fresh.
    assert asx["enriched_at"] == "2026-07-27T06:40:00+00:00"


def test_freshly_enriched_market_is_never_overwritten():
    sec = _rebuilt()
    sec["markets"]["asx"]["top_movers"] = {"winners": [{"symbol": "CBA"}], "losers": []}
    sectors.carry_forward(sec, _published())
    assert sec["markets"]["asx"]["top_movers"]["winners"][0]["symbol"] == "CBA"
    # ...while the keys this run genuinely could not compute still come across.
    assert sec["markets"]["asx"]["rotation_detail"] == "Materials led the session"


def test_market_absent_from_the_old_file_is_left_alone():
    sec = _rebuilt()
    sectors.carry_forward(sec, {"markets": {}})
    assert "top_movers" not in sec["markets"]["asx"]
    assert sectors.carry_forward(sec, {}) == 0


def test_garbage_previous_file_cannot_crash_the_publish():
    sec = _rebuilt()
    assert sectors.carry_forward(sec, {"markets": None}) == 0
    assert sectors.carry_forward(sec, {"markets": {"asx": None}}) == 0
    assert sec == _rebuilt()


def test_enrich_stamps_enriched_at():
    # enrich() sets the stamp on its own output; carry_forward relies on it
    # existing to make a carried block auditable.
    assert "enriched_at" in sectors.ENRICHED_KEYS
    m = {}
    sectors.enrich(m, {}, [], 1_000_000, market_key="asx")
    assert m.get("enriched_at", "").startswith("20")


def test_round_trips_through_json():
    # The real path writes and re-reads JSON; nothing carried may be non-serialisable.
    sec = _rebuilt()
    sectors.carry_forward(sec, json.loads(json.dumps(_published())))
    assert (json.loads(json.dumps(sec))["markets"]["asx"]["rotation_detail"]
            == "Materials led the session")


def test_removed_keys_are_neither_computed_nor_carried_back_in():
    # A sectors.json published before 2026-09-27 still carries eli5 and
    # top_volume. If they were still in ENRICHED_KEYS, carry_forward would
    # copy them into every new file forever, long after enrich() stopped
    # writing them.
    assert "eli5" not in sectors.ENRICHED_KEYS
    assert "top_volume" not in sectors.ENRICHED_KEYS
    old = _published()
    old["markets"]["asx"]["eli5"] = "stale read"
    old["markets"]["asx"]["top_volume"] = [{"symbol": "BHP"}]
    sec = _rebuilt()
    sectors.carry_forward(sec, old)
    assert "eli5" not in sec["markets"]["asx"]
    assert "top_volume" not in sec["markets"]["asx"]
    m = {}
    sectors.enrich(m, {}, [], 1_000_000, market_key="asx")
    assert "eli5" not in m and "top_volume" not in m


@pytest.mark.parametrize("instant, label, offset", [
    ("2027-01-20T00:07:00+00:00", "AEDT", "+11:00"),     # January: daylight time
    ("2026-07-15T00:07:00+00:00", "AEST", "+10:00"),     # July: standard time
])
def test_the_published_tz_label_is_sydneys_abbreviation_at_that_instant(
        monkeypatch, freeze_now, instant, label, offset):
    # 2026-10-05: fetch() wrote a literal "AEST" all year, beside a +11:00
    # generated_at every summer.
    monkeypatch.setattr(sectors, "_calendar", lambda: {"us": [], "asx": []})
    monkeypatch.setattr(sectors, "_fetch", lambda rows: [])
    monkeypatch.setattr(sectors, "_read", lambda label, secs, idx: ("", ""))
    freeze_now(sectors, dt.datetime.fromisoformat(instant))
    out = sectors.fetch()
    assert out["tz_label"] == label
    assert out["generated_at"].endswith(offset)


# ── a shut exchange (2026-12-22) ──────────────────────────────────────────────

HEADINGS = json.loads((pathlib.Path(__file__).parent / "fixtures" / "news_heading_cases.json")
                      .read_text(encoding="utf-8"))["cases"]


@pytest.mark.parametrize("case", HEADINGS, ids=[c["stamp"] for c in HEADINGS])
def test_each_block_says_whether_its_exchange_is_shut_at_the_stamp(monkeypatch, freeze_now, case):
    # test/staleview.test.js runs the page on the same table.
    monkeypatch.setattr(sectors, "_calendar", lambda: {"us": [], "asx": []})
    monkeypatch.setattr(sectors, "_fetch", lambda rows: [])
    stamp = dt.datetime.fromisoformat(case["stamp"].replace("Z", "+00:00"))
    freeze_now(sectors, stamp)
    sec = sectors.fetch()
    assert dt.datetime.fromisoformat(sec["generated_at"]) == stamp
    want = {key: case[key]["shut"] for key in ("asx", "us")}
    assert {key: m["shut"] for key, m in sec["markets"].items()} == want, case["at"]
    # The last file is from a day that said the opposite: its answer stays there.
    sectors.carry_forward(sec, {"markets": {key: {"shut": not shut} for key, shut in want.items()}})
    assert {key: m["shut"] for key, m in sec["markets"].items()} == want, case["at"]


# ── the cards: a close Yahoo has served is not forgotten (2026-12-21) ─────────

TUE, WED, THU, FRI = "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18"


def _publish(monkeypatch, closes, prev):
    """One run's sectors.json: Yahoo serves ``closes`` for every ticker, the
    file already published is ``prev``. Returns (file, cards and fields carried)."""
    bars = pd.DataFrame({"Close": list(closes.values())}, index=pd.to_datetime(list(closes)))
    monkeypatch.setattr(sectors.yf, "download",
                        lambda tickers, **k: pd.concat({t: bars for t in tickers}, axis=1))
    monkeypatch.setattr(sectors, "_calendar", lambda: {"us": [], "asx": []})
    sec = sectors.fetch()
    carried = sectors.carry_forward(sec, json.loads(json.dumps(prev)))
    return json.loads(json.dumps(sec)), carried


def _moves(sec):
    return {c["chg_pct"] for m in sec["markets"].values() for c in m["indices"] + m["sectors"]}


def test_the_cards_never_go_back_to_the_session_before(monkeypatch):
    # US cards, Thu 17 Dec 2026: published at the close (+2.99 on the day),
    # then republished from Wednesday's session once Yahoo dropped the bar.
    first, _ = _publish(monkeypatch, {TUE: 100.0, WED: 98.0, THU: 101.0}, {})
    again, carried = _publish(monkeypatch, {TUE: 100.0, WED: 98.0}, first)
    for key in ("asx", "us"):
        for part in ("indices", "sectors", "summary", "rotation"):
            assert again["markets"][key][part] == first["markets"][key][part], (key, part)
    assert _moves(again) == {3.06}
    assert carried == len(sectors.ASX_INDICES + sectors.ASX_SECTORS
                          + sectors.US_INDICES + sectors.US_SECTORS)


def test_a_day_is_never_measured_over_two_sessions(monkeypatch):
    # The ASX index series lost YESTERDAY's close for most of the next session:
    # today against the day before yesterday read -1.0% on a day that was up.
    thu, _ = _publish(monkeypatch, {WED: 100.0, THU: 90.0}, {})
    fri, _ = _publish(monkeypatch, {WED: 100.0, FRI: 90.9}, thu)
    assert _moves(fri) == {1.0}
    # Later that day: the price has moved and Thursday is still missing.
    later, _ = _publish(monkeypatch, {WED: 100.0, FRI: 91.8}, fri)
    assert _moves(later) == {2.0}
    assert "+2.0%" in later["markets"]["asx"]["summary"]


def test_a_complete_read_is_published_as_it_came(monkeypatch):
    thu, _ = _publish(monkeypatch, {WED: 100.0, THU: 90.0}, {})
    # Friday is new and Thursday's close was corrected: this read wins on both.
    fri, carried = _publish(monkeypatch, {WED: 100.0, THU: 95.0, FRI: 96.9}, thu)
    assert carried == 0 and _moves(fri) == {2.0}


def test_a_file_from_before_the_closes_were_published_changes_nothing(monkeypatch):
    old, _ = _publish(monkeypatch, {WED: 100.0, THU: 90.0}, {})
    for m in old["markets"].values():
        for card in m["indices"] + m["sectors"]:
            del card["closes"]
    new, carried = _publish(monkeypatch, {TUE: 100.0, WED: 98.0}, old)
    assert carried == 0 and _moves(new) == {-2.0}


# ── the movers: one session only (2026-12-21) ─────────────────────────────────

def _movers(names):
    """enrich()'s picks for {symbol: (its last bar's day, that day's % move)}."""
    frames, universe = {}, []
    for sym, (day, pct) in names.items():
        days = pd.bdate_range(end=day, periods=3)
        frames[sym] = pd.DataFrame({"Close": [100.0, 100.0, 100.0 + pct], "Volume": [1e6] * 3}, index=days)
        universe.append({"symbol": sym, "name": sym, "yf": sym, "sector": "Materials"})
    m = sectors.enrich({}, frames, universe, 1_000_000, market_key="asx")
    return m, {r["symbol"] for side in m["top_movers"].values() for r in side}


def test_a_name_with_no_bar_today_is_not_one_of_todays_movers():
    # 15 Dec 2026, 11:14 Sydney: 1,156 of 1,848 names had no bar yet, and 11 of
    # the 20 movers under "Today so far" were the day before's.
    names = {f"T{i}": (FRI, i / 10) for i in range(1, 9)}
    names |= {f"Y{i}": (THU, 20.0) for i in range(12)}
    m, shown = _movers(names)
    assert shown == {f"T{i}" for i in range(1, 9)}
    assert "Y" not in m["rotation_detail"], m["rotation_detail"]


def test_one_name_with_a_stray_date_is_not_a_session():
    names = {f"T{i}": (THU, i / 10) for i in range(1, 31)}
    _, shown = _movers(names | {"STRAY": (FRI, 20.0)})
    assert shown and "STRAY" not in shown


# ── the calendar: one week, and a failed read says so (2026-12-21) ────────────

def _feed(monkeypatch, freeze_now, events):
    """_calendar() at 17 Dec 2026 00:00 UTC over ForexFactory rows
    (country, impact, date, time, title); an exception = the read fails."""
    asked = []

    def urlopen(req, timeout):
        asked.append(req.full_url)
        if isinstance(events, Exception):
            raise events
        rows = "".join(
            f"<event><title>{title}</title><country>{country}</country><date>{date}</date>"
            f"<time>{time}</time><impact>{impact}</impact><forecast>1%</forecast><previous/></event>"
            for country, impact, date, time, title in events)
        return type("R", (), {"read": lambda self: f"<weeklyevents>{rows}</weeklyevents>".encode()})()

    monkeypatch.setattr(sectors.urllib.request, "urlopen", urlopen)
    freeze_now(sectors, dt.datetime(2026, 12, 17, tzinfo=dt.timezone.utc))
    return sectors._calendar(), asked


def test_the_calendar_lists_what_is_still_to_come_this_week(monkeypatch, freeze_now):
    cal, asked = _feed(monkeypatch, freeze_now, [
        ("USD", "Medium", "12-18-2026", "3:00pm", "LATER"),
        ("USD", "High", "12-17-2026", "1:30pm", "NEXT"),
        ("USD", "High", "12-16-2026", "1:30pm", "PAST"),
        ("USD", "Low", "12-18-2026", "1:30pm", "MINOR"),
        ("GBP", "High", "12-18-2026", "1:30pm", "ELSEWHERE"),
        ("AUD", "High", "12-17-2026", "12:30am", "JOBS"),
    ])
    assert [e["title"] for e in cal["us"]] == ["NEXT", "LATER"]
    assert cal["asx"] == [{"date": "Thu 17 Dec", "time": "11:30am", "title": "JOBS", "impact": "High",
                           "forecast": "1%", "previous": "", "when": "2026-12-17T00:30:00+00:00"}]
    assert len(asked) == 1 and "thisweek" in asked[0]


def test_a_calendar_that_could_not_be_read_is_not_a_quiet_week(monkeypatch, freeze_now, capsys):
    cal, _ = _feed(monkeypatch, freeze_now, urllib.error.URLError("timed out"))
    assert cal == {"us": None, "asx": None}      # the page draws a dash for null
    out = capsys.readouterr().out
    assert "economic calendar not read" in out and out.isascii()
