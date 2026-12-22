"""The confluence alert's state machine — counts that get burned without delivery.

WHY THIS FILE EXISTS (2026-07-29): `diff_new` used to record a bare +count for
EVERY current alignment, posted or not. With the push threshold at 3 lenses,
every 2-lens alignment had its count burned into journal/confluence_state.json
on the run it formed, so a later upgrade read `count > prev` as `3 > 3` and
could never fire. The webhook secret already had exactly this protection
("don't mark anything as seen"); state counts are now SIGNED so everything
gets it — +count means DELIVERED, -count means seen for the ALERTS-page log
but never posted. (The watchlist bypass these tests were originally written
around was removed 2026-09-21 with the manual journal; the signed state it
motivated is what stayed, and it is what the next channel inherits.)

These tests run the real module against a tmp filesystem (DATA/STATE_FILE/
HISTORY_FILE are monkeypatched module globals) — no re-typed logic.

DELIVERY REMOVED 2026-08-27 (owner ruling): there is no webhook post anymore.
"Pings" in these tests became "push-worthy (undelivered)" run-log lines plus
NEGATIVE state counts — the machine still decides exactly what a channel OWES
the owner, and the pin is that nothing is ever burned while no channel exists,
so the replacement channel's first run pings everything still current.
"""

from __future__ import annotations

import json

import pytest

from scanner import confluence_alert as ca


def _align(count=2, ticker="WES", market="asx", side="long"):
    return {"market": market, "ticker": ticker, "side": side, "count": count,
            "lenses": ["PHASEMAP", "VIVEK", "SPECS"][:count],
            "labels": ["PHASEMAP SWEPT", "VIVEK A+", "SPECS A"][:count]}


# ── diff_new: the history feed ───────────────────────────────────────────────

class TestDiffNew:
    def test_a_new_alignment_is_fresh(self):
        assert ca.diff_new([_align(2)], {}) == [_align(2)]

    def test_an_upgrade_is_fresh(self):
        assert ca.diff_new([_align(3)], {"asx:WES:long": 2}) == [_align(3)]

    def test_a_persisting_alignment_is_not_fresh_whether_posted_or_not(self):
        # THE point of signed state: |−2| == 2, so an unposted-but-seen
        # alignment does not re-log to the ALERTS page every run.
        assert ca.diff_new([_align(2)], {"asx:WES:long": 2}) == []
        assert ca.diff_new([_align(2)], {"asx:WES:long": -2}) == []

    def test_a_downgrade_is_not_fresh(self):
        assert ca.diff_new([_align(2)], {"asx:WES:long": 3}) == []


# ── build_state: the signs ───────────────────────────────────────────────────

class TestBuildState:
    def test_posted_records_positive(self):
        s = ca.build_state([_align(2)], {}, {"asx:WES:long"})
        assert s == {"asx:WES:long": 2}

    def test_unposted_records_negative(self):
        s = ca.build_state([_align(2)], {}, set())
        assert s == {"asx:WES:long": -2}

    def test_an_unchanged_count_keeps_its_sign(self):
        # +2 must NOT decay to -2 (that would re-arm a ping already delivered),
        # and -2 must not promote itself to +2 (that would burn the pending one).
        assert ca.build_state([_align(2)], {"asx:WES:long": 2}, set()) == {"asx:WES:long": 2}
        assert ca.build_state([_align(2)], {"asx:WES:long": -2}, set()) == {"asx:WES:long": -2}

    def test_lapsed_keys_are_pruned(self):
        s = ca.build_state([], {"asx:WES:long": 3}, set())
        assert s == {}

    def test_a_changed_unposted_count_goes_negative(self):
        # Posted at 3, later downgraded to 2 and not posted: the 2 was never
        # delivered, so a later star (or re-upgrade) must still be able to ping.
        assert ca.build_state([_align(2)], {"asx:WES:long": 3}, set()) == {"asx:WES:long": -2}


# ── main(): the flow end-to-end against a tmp filesystem ─────────────────────

@pytest.fixture()
def wired(tmp_path, monkeypatch):
    """Real main() with DATA/STATE/HISTORY on tmp."""
    data = tmp_path / "data"
    (data / "phasemap" / "asx").mkdir(parents=True)
    monkeypatch.setattr(ca, "DATA", data)
    monkeypatch.setattr(ca, "STATE_FILE", tmp_path / "confluence_state.json")
    monkeypatch.setattr(ca, "HISTORY_FILE", data / "phasemap" / "alert_history.json")
    monkeypatch.setattr(ca.config, "CONF_ALERT_MIN_LENSES", 3, raising=False)

    def scan(count=2):
        """Publish fixture artefacts that yield one WES alignment of `count` lenses."""
        vivek = {"results": [{"symbol": "WES", "dir": "LONG", "grade": "A+"}]}
        pm = {"results": [{"ticker": "WES", "direction": "bullish",
                           "state": "SWEPT", "tier": "T1"}] if count >= 2 else []}
        spec = {"results": [{"symbol": "WES", "grade": "A"}] if count >= 3 else []}
        (data / "asx_vivek.json").write_text(json.dumps(vivek), encoding="utf-8")
        (data / "phasemap" / "asx" / "latest.json").write_text(json.dumps(pm), encoding="utf-8")
        (data / "asx_spec.json").write_text(json.dumps(spec), encoding="utf-8")

    def state():
        return json.loads((tmp_path / "confluence_state.json").read_text(encoding="utf-8"))

    return type("W", (), {"scan": staticmethod(scan),
                          "state": staticmethod(state),
                          "run": staticmethod(lambda *a: ca.main(["--market", "asx", *a]))})


class TestOwedCounts:
    """The SIGNED state, which is what the future channel inherits.

    The star-later scenarios this class used to hold went with the watchlist
    bypass on 2026-09-21 (the stars and the synced journal they lived in were
    removed). What remains is the property that actually protects the next
    channel: an alignment logged but never delivered stays OWED, and one that
    really was delivered never re-pings.
    """

    def test_a_below_threshold_alignment_is_recorded_as_owed_not_burned(self, wired, capsys):
        wired.scan(count=2)
        assert wired.run() == 0
        assert "push-worthy" not in capsys.readouterr().out
        assert wired.state()["asx:WES:long"] == -2

    def test_an_upgrade_is_owed_over_a_negative(self, wired, capsys):
        wired.scan(count=2)
        wired.run()                                  # -2, below threshold
        capsys.readouterr()
        wired.scan(count=3)
        assert wired.run() == 0                      # 3 >= min_lenses, 3 > -2
        assert "push-worthy (undelivered)" in capsys.readouterr().out
        assert wired.state()["asx:WES:long"] == -3   # still owed, still signed

    def test_a_previously_delivered_count_never_re_pings(self, wired, capsys):
        # Rows delivered before the 2026-08-27 removal hold POSITIVE counts.
        # They must stay quiet: only counts ABOVE the signed prev are owed.
        wired.scan(count=3)
        ca.STATE_FILE.write_text(json.dumps({"asx:WES:long": 3}),
                                 encoding="utf-8")
        assert wired.run() == 0
        assert "push-worthy" not in capsys.readouterr().out

    def test_an_owed_triple_is_never_promoted_without_delivery(self, wired):
        # The failure that would silently strand the future channel: some code
        # path marking an alignment positive (delivered) when nothing sent it.
        wired.scan(count=3)
        for _ in range(3):
            assert wired.run() == 0
            assert wired.state()["asx:WES:long"] == -3


class TestByHand:
    """The two options only a person passes: neither may cost the next real run."""

    @pytest.mark.parametrize("count", [2, 3])
    def test_a_dry_run_writes_nothing(self, wired, count):
        # 2 lenses is the usual day: nothing push-worthy, still nothing written.
        wired.scan(count=count)
        assert wired.run("--dry-run") == 0
        assert not ca.STATE_FILE.exists() and not ca.HISTORY_FILE.exists()
        wired.run()
        assert len(json.loads(ca.HISTORY_FILE.read_text(encoding="utf-8"))["entries"]) == 1

    def test_a_one_market_run_keeps_the_other_markets_counts(self, wired):
        wired.scan(count=2)
        ca.STATE_FILE.write_text(json.dumps({"nasdaq:AXON:long": -2, "crypto:BTC:short": 3,
                                             "asx:OLD:long": -2}), encoding="utf-8")
        assert wired.run() == 0
        assert wired.state() == {"nasdaq:AXON:long": -2, "crypto:BTC:short": 3,
                                 "asx:WES:long": -2}, "asx's own lapsed key still goes"


# ── the history dedup day is the MARKET's day ────────────────────────────────

class TestSessionDay:
    def test_an_aedt_evening_utc_stamp_lands_on_the_next_sydney_day(self):
        # 2026-10-30T23:30Z is 2026-10-31 10:30 in Sydney (AEDT, UTC+11) — the
        # session the alignment actually belongs to. A UTC key would say the
        # 30th and let the same alignment log again after midnight UTC.
        e = {"date": "2026-10-30T23:30:00+00:00", "market": "asx"}
        assert ca._entry_session_day(e) == "2026-10-31"

    def test_a_us_market_stays_on_its_own_date(self):
        # 2026-07-29T01:00Z is still 2026-07-28 in New York.
        e = {"date": "2026-07-29T01:00:00+00:00", "market": "nasdaq"}
        assert ca._entry_session_day(e) == "2026-07-28"

    def test_crypto_and_unknown_markets_read_as_utc(self):
        e = {"date": "2026-07-29T01:00:00+00:00", "market": "crypto"}
        assert ca._entry_session_day(e) == "2026-07-29"
        assert ca._entry_session_day({"date": "2026-07-29T01:00:00+00:00",
                                      "market": "nope"}) == "2026-07-29"

    def test_a_naive_stamp_is_treated_as_utc(self):
        e = {"date": "2026-10-30T23:30:00", "market": "asx"}
        assert ca._entry_session_day(e) == "2026-10-31"

    def test_garbage_falls_back_to_the_old_prefix_slice(self):
        assert ca._entry_session_day({"date": "not-a-date", "market": "asx"}) == "not-a-date"

    def test_append_history_dedups_within_a_day(self, wired, monkeypatch):
        monkeypatch.setattr(ca.config, "CONF_ALERT_MIN_LENSES", 99, raising=False)
        wired.scan(count=2)
        wired.run()
        # Second run same day: state now knows the count, nothing fresh — and
        # even a forced re-log would hit the (day, market, ticker, side, count)
        # dedup. Either way: exactly one entry.
        wired.run()
        hist = json.loads(ca.HISTORY_FILE.read_text(encoding="utf-8"))
        assert len(hist["entries"]) == 1


# ── REFINE200 #139: the VIVEK context rides on the history entry ─────────────

def test_the_history_entry_carries_the_vivek_rows_context_at_alert_time(wired, monkeypatch):
    """The edge ledger copies grade_raw / score / is_product from the history
    entry. Stamped here, at the moment the alignment is seen, because the
    ledger's own later join only matched the one scan on disk on the alert's
    day and ~2/3 of ASX rows froze blank."""
    wired.scan(count=2)
    vk = ca.DATA / "asx_vivek.json"
    vk.write_text(json.dumps({"results": [{"symbol": "WES", "dir": "LONG", "grade": "A",
                                           "grade_raw": "A+", "score": 9,
                                           "is_product": False}]}), encoding="utf-8")
    wired.run()
    e = json.loads(ca.HISTORY_FILE.read_text(encoding="utf-8"))["entries"][0]
    assert (e["grade_raw"], e["score"], e["is_product"]) == ("A+", 9, False)
    assert e["lenses"] == ["PHASEMAP", "VIVEK"] and e["count"] == 2


def test_an_alignment_without_a_vivek_row_carries_no_invented_context(wired):
    wired.scan(count=2)
    (ca.DATA / "asx_vivek.json").write_text(json.dumps({"results": []}), encoding="utf-8")
    (ca.DATA / "asx_spec.json").write_text(json.dumps({"results": [{"symbol": "WES", "grade": "A"}]}),
                                           encoding="utf-8")
    wired.run()
    e = json.loads(ca.HISTORY_FILE.read_text(encoding="utf-8"))["entries"][0]
    assert e["lenses"] == ["PHASEMAP", "SPECS"]
    assert not {"grade_raw", "score", "is_product"} & set(e), "never a guessed grade"


# ── three markets, three days (22 Dec 2026: PhaseMap after each close) ───────

def test_markets_scanned_on_different_days_are_each_joined_on_their_own_file(wired):
    """PhaseMap lands a market at a time. The join carries no dates, so nothing
    waits for the slowest one, and the nightly's carried files (the same records
    under a new run_date) are not new alignments."""
    def publish(m, **header):
        (ca.DATA / "phasemap" / m).mkdir(exist_ok=True)
        (ca.DATA / f"{m}_vivek.json").write_text(json.dumps(
            {"results": [{"symbol": m.upper(), "dir": "LONG", "grade": "A"}]}), encoding="utf-8")
        (ca.DATA / "phasemap" / m / "latest.json").write_text(json.dumps(header | {"results": [
            {"ticker": m.upper(), "direction": "bullish", "state": "SWEPT", "tier": "A"}]}), encoding="utf-8")

    def logged():
        return [(e["market"], e["ticker"]) for e in
                json.loads(ca.HISTORY_FILE.read_text(encoding="utf-8"))["entries"]]
    publish("nasdaq", run_date="2026-12-22", as_of="2026-12-21")
    publish("crypto", run_date="2026-12-21", as_of="2026-12-20")
    assert ca.main([]) == 0
    assert sorted(logged()) == [("crypto", "CRYPTO"), ("nasdaq", "NASDAQ")]
    publish("asx", run_date="2026-12-22", as_of="2026-12-22")
    assert ca.main([]) == 0
    assert sorted(logged()) == [("asx", "ASX"), ("crypto", "CRYPTO"), ("nasdaq", "NASDAQ")]
    for m, day in (("asx", "2026-12-22"), ("nasdaq", "2026-12-21"), ("crypto", "2026-12-20")):
        publish(m, run_date="2026-12-23", as_of=day, carried_from="2026-12-22")
    assert ca.main([]) == 0 and len(logged()) == 3
