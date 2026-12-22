"""Morning Discord high-conviction digest (scripts/morning_plays.py).

Owner spec (2026-09-08): LONG plays only, no SHORTs, no FUNDS/REITs, clean
text `SYMBOL -> label`. Default = high-conviction longs; an opt-in widens to
every long A+. 2026-09-09: added CRYPTO as a third market and a 7-day de-dup
so a ticker shared once is not re-sent inside the window.

Pins the definition (imported from scanner/conviction.py — the four-cell
rule of 2026-09-20, one target mark per cell), the filter, the
label, the message shape/chunking, the de-dup memory, and the exit codes.
"""

import datetime as dt
import json
import pathlib
import re
from zoneinfo import ZoneInfo

import pytest

from scripts import morning_plays as mp
from scanner import config

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _scan_gate():
    """scan.yml's gate script: it owns the closing-cron list the digest follows."""
    from scripts import scan_gate
    return scan_gate

pytestmark = pytest.mark.risk


def _row(symbol="AAA", grade="A+", direction="LONG", trigger="reclaim",
         armed=True, structural=0, score=100, **kw):
    r = {"symbol": symbol, "name": f"{symbol} Ltd", "grade": grade,
         "dir": direction, "score": score,
         "plans": {"1W": {"armed": armed, "entry_trigger": trigger,
                          "structural_tps": structural}}}
    r.update(kw)
    return r


# ── the definition — IMPORTED from scanner/conviction.py (2026-09-20) ────────
# The four-cell rule and its browser parity are pinned in tests/test_conviction.py;
# here we pin that the digest USES that rule and nothing of its own.

def test_high_conviction_is_the_shared_four_cell_rule():
    from scanner import conviction
    assert mp.is_high_conviction is conviction.is_high_conviction
    assert mp.conviction_count is conviction.conviction_count
    assert mp.is_high_conviction(_row(grade="A+"))                    # 1W reclaim
    assert mp.is_high_conviction(_row(grade="A", trigger="break"))    # 1W break
    assert not mp.is_high_conviction(_row(grade="B+", structural=2)), \
        "the structure branch was dropped (owner: 'Drop it')"
    assert not mp.is_high_conviction(_row(trigger="retest"))
    assert not mp.is_high_conviction(_row(armed=False))
    assert not mp.is_high_conviction({"grade": "A+", "plans": {}})


def test_the_ticker_list_is_clean_and_the_target_marks_ride_the_header():
    """Owner 2026-09-21: a copy of the plays must be pure symbols. The tickers
    carry NO marks (mp.sym), and the \U0001F3AF cell count moves to the group
    HEADER instead -- one header per (label, cell-count), fewer marks first."""
    two = {"1W": {"armed": True, "entry_trigger": "reclaim"},
           "1D": {"armed": True, "entry_trigger": "break"}}     # 2 cells
    assert mp.sym(_row("XRF")) == "XRF"
    assert mp.sym(_row("ENR", plans=two)) == "ENR", "the ticker itself never wears a mark"
    msgs = mp.build_messages(
        {"asx": [_row("NIC", score=9), _row("PPT", score=8),
                 _row("ENR", score=10, plans=two)]},
        {"asx": 1.0}, "Mon 1 Jan")
    text = "\n".join(msgs)
    M = mp.MARK
    # the 1-cell names group under a one-target header, the 2-cell name under two
    assert f"High conviction A+ {M}\nNIC\nPPT" in text
    assert f"High conviction A+ {M}{M}\nENR" in text
    # a mark only ever appears on a HEADER line, never glued to a ticker: every
    # line carrying the mark also carries the conviction label or is the "A+"
    # header, and no single-token ticker line contains it.
    for line in text.splitlines():
        if M in line:
            assert ("conviction" in line.lower() or line.startswith("A+")
                    or "VIVEK 5.0" in line), \
                f"a non-header line carries a mark: {line!r}"
        elif line and " " not in line and line.isupper():
            pass  # a clean ticker line -- exactly what we want

def test_qualifies_is_long_high_conviction_and_never_a_short_or_fund():
    assert mp.qualifies(_row("HC", grade="A+"))                       # long, HC
    assert not mp.qualifies(_row("S", grade="A+", direction="SHORT")), "no shorts"
    assert not mp.qualifies(_row("F", grade="A+", is_product=True)), "no funds/REITs"


def test_a_plain_long_A_plus_needs_the_opt_in(monkeypatch):
    plain = _row("PLAIN", grade="A+", trigger="retest")              # A+ but not HC
    monkeypatch.setattr(config, "MORNING_PLAYS_INCLUDE_ALL_APLUS", False)
    assert not mp.qualifies(plain), "focused default excludes plain long A+"
    monkeypatch.setattr(config, "MORNING_PLAYS_INCLUDE_ALL_APLUS", True)
    assert mp.qualifies(plain), "opt-in includes plain long A+"
    # a plain long A+ short is STILL excluded even with the opt-in on
    assert not mp.qualifies(_row(grade="A+", trigger="retest", direction="SHORT"))


def test_the_label_says_why_a_play_made_the_cut():
    assert mp.play_label(_row(grade="A+")) == "A+ High conviction"
    assert mp.play_label(_row(grade="A")) == "High conviction"        # HC but not A+
    assert mp.play_label(_row(grade="A+", trigger="retest")) == "A+"  # A+ but not HC


def test_select_filters_and_sorts_by_cells_then_score():
    two = _row("TWO", score=5); two["plans"]["1D"] = {"armed": True, "entry_trigger": "break"}
    rows = [_row("LOW", score=1), _row("HI", score=99), two,
            _row("SHORT_HC", direction="SHORT", score=50),           # dropped: short
            _row("FUND", is_product=True, score=50)]                 # dropped: product
    assert [r["symbol"] for r in mp.select(rows)] == ["TWO", "HI", "LOW"], \
        "most cells fired first, then score"


# ── the clean text message ───────────────────────────────────────────────────

def test_empty_morning_sends_a_none_message_not_silence():
    msgs = mp.build_messages({"asx": [], "nasdaq": [], "crypto": []},
                             {"asx": 1.0, "nasdaq": 1.0, "crypto": 1.0}, "Mon 1 Jan")
    assert len(msgs) == 1 and "No high-conviction" in msgs[0]


def test_all_suppressed_reads_differently_from_no_plays():
    # empty picks, but there WERE qualifying names (all sent inside the window)
    msgs = mp.build_messages({"asx": [], "nasdaq": [], "crypto": []},
                             {"asx": 1.0, "nasdaq": 1.0, "crypto": 1.0},
                             "Mon 1 Jan", {"asx": 3, "nasdaq": 1, "crypto": 0})
    assert len(msgs) == 1
    assert "No new plays" in msgs[0] and "already shared" in msgs[0]


def test_the_message_groups_by_label_and_cell_count_with_clean_tickers():
    """Owner, 2026-09-21: `**ASX PLAYS**` / `High conviction A+ \U0001F3AF` / NIC / PPT,
    tickers CLEAN (no per-row mark, no arrow), the \U0001F3AF count on the header."""
    two = {"1W": {"armed": True, "entry_trigger": "reclaim"},
           "1D": {"armed": True, "entry_trigger": "break"}}
    picks = {"asx": [_row("NIC", grade="A+", score=9), _row("PPT", grade="A+", score=8),
                     _row("ENR", grade="A+", score=10, plans=two),
                     _row("TLS", grade="A", score=7)],
             "nasdaq": [_row("CRWV", grade="A")],
             "crypto": [_row("LINK", grade="A+")]}
    msgs = mp.build_messages(picks, {"asx": 1.0, "nasdaq": 1.0, "crypto": 1.0},
                             "Mon 1 Jan")
    text = "\n".join(msgs)
    M = mp.MARK
    assert f"**ASX PLAYS**\nHigh conviction A+ {M}\nNIC\nPPT\n\nHigh conviction A+ {M}{M}\nENR" in text
    assert f"High conviction {M}\nTLS" in text                 # grade-A HC, no "A+"
    assert f"**CRYPTO PLAYS**\nHigh conviction A+ {M}\nLINK" in text
    assert "\u2192" not in text and "->" not in text, "no per-row arrows"
    # clean: none of the old entry/stop/RR clutter, no company names
    assert "entry" not in text and "stop" not in text and "R:R" not in text
    assert "\u25b2" not in text and "\u25bc" not in text and "Ltd" not in text

def test_a_market_with_no_plays_still_shows_a_header():
    msgs = mp.build_messages({"asx": [_row("JHX")], "nasdaq": [], "crypto": []},
                             {"asx": 1.0, "nasdaq": 1.0, "crypto": 1.0}, "Mon 1 Jan")
    text = "\n".join(msgs)
    assert "**NASDAQ PLAYS**" in text and "(none today)" in text
    # Slot-neutral wording: the ASX digest posts in the AFTERNOON.
    assert "morning" not in text.lower()


def test_a_market_whose_plays_were_all_sent_says_so_not_none():
    """The de-dup can empty one market (crypto often has a single name) while
    another still lists plays: "(none today)" said it had no play at all."""
    msgs = mp.build_messages({"nasdaq": [_row("CRWV")], "crypto": []},
                             {"nasdaq": 1.0, "crypto": 1.0}, "Mon 1 Jan",
                             {"nasdaq": 2, "crypto": 1})
    assert "**CRYPTO PLAYS**\n(nothing new: 1 already shared in the last 7 days)" in msgs[0]
    assert "(none today)" not in msgs[0]


def test_a_long_list_is_chunked_under_the_discord_limit():
    big = {"asx": [_row(f"S{i:03d}", score=i) for i in range(400)], "nasdaq": []}
    msgs = mp.build_messages(big, {"asx": None, "nasdaq": None}, "Mon 1 Jan")
    assert len(msgs) > 1, "a 400-row list must split into several messages"
    assert all(len(m) <= mp.CONTENT_LIMIT for m in msgs)
    listed = "\n".join(msgs).splitlines()
    assert all(f"S{i:03d}" in listed for i in range(400)), "and lose no name on the way"


def test_a_stale_scan_is_noted():
    picks = {"asx": [_row("AAA")]}
    fresh = "\n".join(mp.build_messages(picks, {"asx": 2.0}, "Mon 1 Jan"))
    stale = "\n".join(mp.build_messages(picks, {"asx": 48.0}, "Mon 1 Jan"))
    assert "old" not in fresh and "old" in stale
    # an empty market says it too: "none today" off a two-day-old scan is no news
    both = "\n".join(mp.build_messages({**picks, "crypto": []},
                                       {"asx": 2.0, "crypto": 48.0}, "Mon 1 Jan"))
    assert "**CRYPTO PLAYS**\n(none today)\n_(scan 48h old)_" in both


# ── the de-dup memory ────────────────────────────────────────────────────────

def test_state_file_roundtrips_sent_and_slots(tmp_path):
    p = tmp_path / "nested" / "seen.json"                # parent made on save
    mp.save_state(p, {"sent": {"asx:JHX": "2026-09-09"}, "slots": {"asx": "2026-09-09"}})
    got = mp.load_state(p)
    assert got["sent"] == {"asx:JHX": "2026-09-09"}
    assert got["slots"] == {"asx": "2026-09-09"}


def test_load_state_is_empty_on_a_missing_or_corrupt_file(tmp_path):
    assert mp.load_state(tmp_path / "nope.json") == {"sent": {}, "slots": {}}
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert mp.load_state(bad) == {"sent": {}, "slots": {}}


def test_filter_unseen_skips_a_ticker_sent_inside_the_window():
    today = dt.date(2026, 9, 9)
    sent = {"asx:RECENT": (today - dt.timedelta(days=3)).isoformat(),   # inside 7d
            "asx:OLD": (today - dt.timedelta(days=8)).isoformat()}      # outside 7d
    picks = {"asx": [_row("RECENT"), _row("OLD"), _row("FRESH")]}
    out = mp.filter_unseen(picks, sent, today, window=7)
    assert [r["symbol"] for r in out["asx"]] == ["OLD", "FRESH"], \
        "sent 3 days ago is suppressed; 8 days ago and never-sent pass"


def test_filter_unseen_is_market_scoped():
    today = dt.date(2026, 9, 9)
    sent = {"asx:LINK": today.isoformat()}               # an ASX LINK, not the coin
    picks = {"asx": [_row("LINK")], "crypto": [_row("LINK")]}
    out = mp.filter_unseen(picks, sent, today, window=7)
    assert out["asx"] == [] and [r["symbol"] for r in out["crypto"]] == ["LINK"]


def test_a_zero_window_disables_dedup_entirely():
    today = dt.date(2026, 9, 9)
    sent = {"asx:JHX": today.isoformat()}
    picks = {"asx": [_row("JHX")]}
    out = mp.filter_unseen(picks, sent, today, window=0)
    assert [r["symbol"] for r in out["asx"]] == ["JHX"]


def test_record_sent_stamps_today_and_prunes_the_expired():
    today = dt.date(2026, 9, 9)
    sent = {"asx:GONE": (today - dt.timedelta(days=20)).isoformat()}   # will prune
    delivered = {"asx": [_row("JHX")], "crypto": [_row("LINK")]}
    out = mp.record_sent(sent, delivered, today, window=7)
    assert out["asx:JHX"] == today.isoformat()
    assert out["crypto:LINK"] == today.isoformat()
    assert "asx:GONE" not in out, "a stamp past the window can no longer suppress"


# ── the delay-proof slot gate (slot_due) ─────────────────────────────────────

def _melb(h, m=30):
    return dt.datetime(2026, 9, 9, h, m)                  # a naive Melbourne wall-clock


def test_slot_due_sends_at_or_past_target_however_late():
    # ASX target 16:30. Before it -> skip; at it -> due; HOURS late -> STILL due.
    assert mp.slot_due("asx", _melb(15), {}) == (False, "before")
    assert mp.slot_due("asx", _melb(16), {}) == (True, "due")
    assert mp.slot_due("asx", _melb(21), {})[0] is True, "a 5h-late cron must still send"
    # US target 06:30.
    assert mp.slot_due("us", _melb(5), {}) == (False, "before")
    assert mp.slot_due("us", _melb(7), {})[0] is True, "a 1h-late US cron still sends"


def test_slot_due_marks_once_per_day_so_the_second_dst_cron_cannot_double():
    marks = {"asx": dt.date(2026, 9, 9).isoformat()}
    assert mp.slot_due("asx", _melb(16), marks) == (False, "done")
    assert mp.slot_due("asx", _melb(17), marks) == (False, "done")   # the other DST cron
    # yesterday's marker does not block today
    assert mp.slot_due("asx", _melb(16), {"asx": "2026-09-08"})[0] is True


def test_slot_markets_is_the_legacy_local_fallback(monkeypatch):
    # kept only for a bare `python morning_plays.py` on a laptop.
    monkeypatch.setattr(config, "MORNING_PLAYS_SCHEDULE",
                        {16: ("asx",), 6: ("nasdaq", "crypto")})
    monkeypatch.setattr(config, "MORNING_PLAYS_MARKETS", ("asx", "nasdaq", "crypto"))
    assert mp.slot_markets(dt.datetime(2026, 9, 9, 16, 33), force=False) == ("asx",)
    assert mp.slot_markets(dt.datetime(2026, 9, 9, 11, 0), force=False) is None
    assert mp.slot_markets(dt.datetime(2026, 9, 9, 11, 0), force=True) == \
        ("asx", "nasdaq", "crypto")


# ── posting ──────────────────────────────────────────────────────────────────

class _Resp:
    def __init__(self, status): self.status = status
    def __enter__(self): return self
    def __exit__(self, *a): return False


def test_post_sends_json_with_a_named_ua_and_returns_status():
    seen = {}

    def fake_urlopen(req, timeout=0):
        seen["ua"] = req.get_header("User-agent")
        seen["ct"] = req.get_header("Content-type")
        seen["body"] = json.loads(req.data.decode("utf-8"))
        return _Resp(204)

    status = mp.post("https://discord.test/wh", {"content": "hi"},
                     "vivek5-morning/1.0", urlopen=fake_urlopen)
    assert status == 204
    assert seen["ua"] == "vivek5-morning/1.0" and seen["ct"] == "application/json"
    assert seen["body"] == {"content": "hi"}


# ── main() end to end ────────────────────────────────────────────────────────

def _fixtures(tmp_path):
    d = tmp_path / "public" / "data"
    d.mkdir(parents=True)
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    (d / "asx_vivek.json").write_text(json.dumps({"generated_at": now, "results": [
        _row("JHX", grade="A+"),
        _row("SHORTY", grade="A+", direction="SHORT"),     # dropped: short
        _row("FUNDY", grade="A+", is_product=True)]}))     # dropped: product
    (d / "nasdaq_vivek.json").write_text(json.dumps({"generated_at": now, "results": [
        _row("HLIT", grade="A")]}))
    (d / "crypto_vivek.json").write_text(json.dumps({"generated_at": now, "results": [
        _row("LINK", grade="A+")]}))
    return d


def _seen(tmp_path):
    """A per-test seen-file so main() never touches the real repo .cache."""
    return str(tmp_path / "seen.json")


# a UTC clock at a slot's :30 -- tests pin TZ to UTC so the hour maps directly.
ASX_SLOT = dt.datetime(2026, 9, 9, 16, 30, tzinfo=dt.timezone.utc)      # ASX
US_SLOT = dt.datetime(2026, 9, 9, 6, 30, tzinfo=dt.timezone.utc)        # NASDAQ+crypto


def _utc_tz(monkeypatch):
    monkeypatch.setattr(config, "MORNING_PLAYS_TZ", "UTC")


def test_main_missing_webhook_warns_and_exits_zero_without_posting(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv(config.MORNING_PLAYS_WEBHOOK_ENV, raising=False)
    called = []
    monkeypatch.setattr(mp, "post", lambda *a, **k: called.append(a) or 204)
    rc = mp.main(["--force", "--data-dir", str(_fixtures(tmp_path)),
                  "--seen-file", _seen(tmp_path)])
    assert rc == 0 and not called
    assert "::warning::" in capsys.readouterr().out


def test_main_delivers_with_a_cleaned_webhook_and_only_longs(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setenv(config.MORNING_PLAYS_WEBHOOK_ENV,
                       "﻿https://discord.test/wh \n")       # BOM + trailing ws
    monkeypatch.setattr(mp, "post",
                        lambda url, payload, ua, **k: seen.update(url=url, body=payload) or 204)
    # --force sends the whole union, so every market's names appear
    rc = mp.main(["--force", "--data-dir", str(_fixtures(tmp_path)),
                  "--seen-file", _seen(tmp_path)])
    assert rc == 0
    assert seen["url"] == "https://discord.test/wh", "clean_secret trims BOM + ws"
    content = seen["body"]["content"]
    assert "JHX" in content and "HLIT" in content and "LINK" in content
    assert "SHORTY" not in content and "FUNDY" not in content, "no shorts, no funds"


def test_a_scheduled_slot_sends_only_its_own_markets(tmp_path, monkeypatch):
    _utc_tz(monkeypatch)
    monkeypatch.setenv(config.MORNING_PLAYS_WEBHOOK_ENV, "https://discord.test/wh")
    posts = []
    monkeypatch.setattr(mp, "post",
                        lambda url, payload, ua, **k: posts.append(payload["content"]) or 204)
    # --slot asx posts JHX (ASX) and NOT HLIT/LINK (the US slot's markets)
    assert mp.main(["--slot", "asx", "--data-dir", str(_fixtures(tmp_path)),
                    "--seen-file", _seen(tmp_path)], now=ASX_SLOT) == 0
    assert posts and "JHX" in posts[0]
    assert "HLIT" not in posts[0] and "LINK" not in posts[0]


def test_a_slot_delivers_even_when_the_cron_is_hours_late(tmp_path, monkeypatch):
    # THE 2026-09-09 REGRESSION: GitHub delivered the crons 2-5h late and the old
    # hour-exact gate no-op'd them all. A late run must still deliver its slot.
    _utc_tz(monkeypatch)
    monkeypatch.setenv(config.MORNING_PLAYS_WEBHOOK_ENV, "https://discord.test/wh")
    posts = []
    monkeypatch.setattr(mp, "post",
                        lambda url, payload, ua, **k: posts.append(payload["content"]) or 204)
    late = dt.datetime(2026, 9, 9, 12, 0, tzinfo=dt.timezone.utc)   # US target 06:30, 5.5h late
    assert mp.main(["--slot", "us", "--data-dir", str(_fixtures(tmp_path)),
                    "--seen-file", _seen(tmp_path)], now=late) == 0
    assert posts and "HLIT" in posts[0] and "LINK" in posts[0], "a late cron must still send"


def test_a_slot_before_its_target_posts_nothing(tmp_path, monkeypatch):
    _utc_tz(monkeypatch)
    monkeypatch.setenv(config.MORNING_PLAYS_WEBHOOK_ENV, "https://discord.test/wh")
    called = []
    monkeypatch.setattr(mp, "post", lambda *a, **k: called.append(1) or 204)
    early = dt.datetime(2026, 9, 9, 5, 0, tzinfo=dt.timezone.utc)   # before US 06:30 target
    assert mp.main(["--slot", "us", "--data-dir", str(_fixtures(tmp_path)),
                    "--seen-file", _seen(tmp_path)], now=early) == 0
    assert not called, "the wrong-DST early cron is a silent no-op"


def test_the_per_day_marker_makes_the_second_dst_cron_a_silent_noop(tmp_path, monkeypatch):
    _utc_tz(monkeypatch)
    seen_path, data_dir = _seen(tmp_path), str(_fixtures(tmp_path))
    monkeypatch.setenv(config.MORNING_PLAYS_WEBHOOK_ENV, "https://discord.test/wh")
    posts = []
    monkeypatch.setattr(mp, "post",
                        lambda url, payload, ua, **k: posts.append(payload["content"]) or 204)
    # first US cron of the day delivers and marks the slot done + records tickers
    assert mp.main(["--slot", "us", "--data-dir", data_dir, "--seen-file", seen_path],
                   now=US_SLOT) == 0
    assert posts and "HLIT" in posts[0] and "LINK" in posts[0]
    state = mp.load_state(seen_path)
    assert state["slots"].get("us") == "2026-09-09"
    assert state["sent"].get("nasdaq:HLIT") and state["sent"].get("crypto:LINK")
    # the OTHER DST cron fires an hour later, same day -> hard no-op, NOT a "no new" post
    posts.clear()
    later = dt.datetime(2026, 9, 9, 7, 30, tzinfo=dt.timezone.utc)
    assert mp.main(["--slot", "us", "--data-dir", data_dir, "--seen-file", seen_path],
                   now=later) == 0
    assert not posts, "the marker suppresses the second cron with no message at all"


def test_tickers_stay_suppressed_on_the_next_days_slot(tmp_path, monkeypatch):
    _utc_tz(monkeypatch)
    seen_path, data_dir = _seen(tmp_path), str(_fixtures(tmp_path))
    monkeypatch.setenv(config.MORNING_PLAYS_WEBHOOK_ENV, "https://discord.test/wh")
    posts = []
    monkeypatch.setattr(mp, "post",
                        lambda url, payload, ua, **k: posts.append(payload["content"]) or 204)
    assert mp.main(["--slot", "us", "--data-dir", data_dir, "--seen-file", seen_path],
                   now=US_SLOT) == 0
    assert "HLIT" in posts[0]
    # next day's US slot (marker is yesterday, so due) -> same names still inside
    # the 7-day window -> "no new plays", never a duplicate ticker for the reader
    posts.clear()
    tomorrow = dt.datetime(2026, 9, 10, 6, 30, tzinfo=dt.timezone.utc)
    assert mp.main(["--slot", "us", "--data-dir", data_dir, "--seen-file", seen_path],
                   now=tomorrow) == 0
    assert len(posts) == 1 and "No new plays" in posts[0]


def test_a_force_test_never_touches_the_real_state(tmp_path, monkeypatch):
    # a --force send must not record tickers OR mark a slot done
    _utc_tz(monkeypatch)
    seen_path = _seen(tmp_path)
    monkeypatch.setenv(config.MORNING_PLAYS_WEBHOOK_ENV, "https://discord.test/wh")
    monkeypatch.setattr(mp, "post", lambda url, payload, ua, **k: 204)
    assert mp.main(["--force", "--data-dir", str(_fixtures(tmp_path)),
                    "--seen-file", seen_path]) == 0
    assert mp.load_state(seen_path) == {"sent": {}, "slots": {}}, "a forced test records nothing"


def test_main_does_not_record_when_the_post_fails(tmp_path, monkeypatch, capsys):
    _utc_tz(monkeypatch)
    seen_path = _seen(tmp_path)
    monkeypatch.setenv(config.MORNING_PLAYS_WEBHOOK_ENV, "https://discord.test/wh")
    monkeypatch.setattr(mp, "post", lambda *a, **k: (_ for _ in ()).throw(OSError("reset")))
    rc = mp.main(["--slot", "us", "--data-dir", str(_fixtures(tmp_path)),
                  "--seen-file", seen_path], now=US_SLOT)
    assert rc == 1 and "::error::" in capsys.readouterr().out
    state = mp.load_state(seen_path)
    assert state == {"sent": {}, "slots": {}}, "a failed send buries nothing and marks nothing"


def test_main_returns_1_on_a_non_2xx_status(tmp_path, monkeypatch):
    _utc_tz(monkeypatch)
    seen_path = _seen(tmp_path)
    monkeypatch.setenv(config.MORNING_PLAYS_WEBHOOK_ENV, "https://discord.test/wh")
    monkeypatch.setattr(mp, "post", lambda *a, **k: 500)
    assert mp.main(["--slot", "us", "--data-dir", str(_fixtures(tmp_path)),
                    "--seen-file", seen_path], now=US_SLOT) == 1
    assert mp.load_state(seen_path)["slots"] == {}, "a rejected send marks no slot done"


def test_a_dry_run_never_posts_and_records_nothing(tmp_path, monkeypatch):
    _utc_tz(monkeypatch)
    seen_path = _seen(tmp_path)
    monkeypatch.setenv(config.MORNING_PLAYS_WEBHOOK_ENV, "https://discord.test/wh")
    called = []
    monkeypatch.setattr(mp, "post", lambda *a, **k: called.append(1) or 204)
    assert mp.main(["--slot", "us", "--dry-run", "--data-dir", str(_fixtures(tmp_path)),
                    "--seen-file", seen_path], now=US_SLOT) == 0
    assert not called
    assert mp.load_state(seen_path) == {"sent": {}, "slots": {}}, "a dry run buries nothing"


# ── the post-close data gate (2026-09-11) ───────────────────────────────────
# On-time was not enough: the first on-time 06:35 US digest read a 1:43pm New
# York MID-SESSION scan and missed MDLZ/ASO/SWKS, which only set up in the last
# hours of trade. A slot now waits for a scan GENERATED after the session close.


def test_latest_close_is_the_most_recent_weekday_close():
    gate = config.MORNING_PLAYS_SLOT_GATE["us"]
    ny = ZoneInfo(gate["tz"])
    # Thursday 16:35 NY (after the bell) -> Thursday's close
    c = mp.latest_close(gate, dt.datetime(2026, 9, 10, 20, 35, tzinfo=dt.timezone.utc))
    assert (c.astimezone(ny).strftime("%a %H:%M")) == "Thu 16:05"
    # Friday 08:00 NY (before the bell) -> Thursday's close
    c = mp.latest_close(gate, dt.datetime(2026, 9, 11, 12, 0, tzinfo=dt.timezone.utc))
    assert c.astimezone(ny).strftime("%a %d %H:%M") == "Thu 10 16:05"
    # Sunday and Monday-before-the-bell both walk back to FRIDAY's close
    for when in (dt.datetime(2026, 9, 13, 12, 0, tzinfo=dt.timezone.utc),
                 dt.datetime(2026, 9, 14, 12, 0, tzinfo=dt.timezone.utc)):
        c = mp.latest_close(gate, when)
        assert c.astimezone(ny).strftime("%a %d") == "Fri 11"


def test_the_real_2026_09_10_scans_mid_session_fails_post_close_passes():
    """The actual stamps from the incident: what the 06:35 run read vs what
    landed at 07:06 Melbourne."""
    at_0635 = dt.datetime(2026, 9, 10, 20, 35, tzinfo=dt.timezone.utc)
    ok, why = mp.scan_is_post_close("us", "2026-09-10T13:43:20-04:00", at_0635)
    assert ok is False and "predates" in why
    at_0715 = dt.datetime(2026, 9, 10, 21, 15, tzinfo=dt.timezone.utc)
    ok, why = mp.scan_is_post_close("us", "2026-09-10T17:01:14-04:00", at_0715)
    assert ok is True and "past" in why


def test_the_asx_gate_refuses_a_scan_before_yahoo_shows_the_auction():
    """ASX's closing auction prints ~16:10-16:12, but Yahoo's ASX feed shows it
    ~20 min late and generated_at is stamped after a ~4-5 min download. So a
    scan only carries the close once it is stamped at/after 16:40 Sydney.
    Real stamps: 2026-09-08 16:09:58 / 17:54:01 and 2026-09-07 16:14:13 (AEST),
    and 2026-10-05 16:32:36 (AEDT) -- whose prices were still pre-auction on
    332 of 1,739 names when compared with that evening's 18:14 scan."""
    now = dt.datetime(2026, 9, 8, 7, 0, tzinfo=dt.timezone.utc)          # 17:00 AEST Tue
    assert mp.scan_is_post_close("asx", "2026-09-08T16:09:58+10:00", now)[0] is False
    assert mp.scan_is_post_close("asx", "2026-09-08T17:54:01+10:00", now)[0] is True
    now = dt.datetime(2026, 9, 7, 7, 0, tzinfo=dt.timezone.utc)
    assert mp.scan_is_post_close("asx", "2026-09-07T16:14:13+10:00", now)[0] is False
    now = dt.datetime(2026, 10, 5, 7, 15, tzinfo=dt.timezone.utc)        # 18:15 AEDT Mon
    assert mp.scan_is_post_close("asx", "2026-10-05T16:32:36+11:00", now)[0] is False
    assert mp.scan_is_post_close("asx", "2026-10-05T18:14:00+11:00", now)[0] is True
    g = config.MORNING_PLAYS_SLOT_GATE["asx"]
    lo, hi = config.MARKET_SCAN_WINDOWS["asx"][1:]
    assert (16, 33) <= (g["hour"], g["minute"]), "a 16:32 stamp was measured pre-auction"
    assert g["hour"] * 60 + g["minute"] < hi, "the close must fall inside the scan window"


def test_the_us_gate_accepts_the_winter_21_07_scan_or_the_digest_never_sends():
    """Under EST scan.yml's LAST NASDAQ cron (21:07 UTC) is 16:07 New York, and it
    is the only post-close scan of the day. The gate must let it through."""
    now = dt.datetime(2026, 12, 10, 21, 45, tzinfo=dt.timezone.utc)
    assert mp.scan_is_post_close("us", "2026-12-10T16:07:30-05:00", now)[0] is True
    assert mp.scan_is_post_close("us", "2026-12-10T15:07:30-05:00", now)[0] is False
    assert config.MORNING_PLAYS_SLOT_GATE["us"]["hour"] == 16
    assert config.MORNING_PLAYS_SLOT_GATE["us"]["minute"] <= 7, \
        "a gate later than 16:07 NY refuses every winter session's only post-close scan"


def test_a_missing_or_unreadable_stamp_fails_closed():
    now = dt.datetime(2026, 9, 10, 21, 15, tzinfo=dt.timezone.utc)
    assert mp.scan_is_post_close("us", None, now)[0] is False
    assert mp.scan_is_post_close("us", "yesterday-ish", now)[0] is False
    assert mp.scan_is_post_close("nonexistent-slot", None, now) == (True, "ungated")


def _fixtures_stamped(tmp_path, nasdaq_generated_at):
    d = tmp_path / "public" / "data"
    if not d.exists():
        _fixtures(tmp_path)
    (d / "nasdaq_vivek.json").write_text(json.dumps({
        "generated_at": nasdaq_generated_at, "results": [_row("MDLZ", grade="A+")]}))
    return d


def test_the_us_slot_waits_for_a_post_close_scan_and_marks_nothing(tmp_path, monkeypatch):
    """The incident replayed end to end: on time, mid-session data -> silent
    no-op with NO marker; the next attempt after the post-close scan sends."""
    _utc_tz(monkeypatch)
    seen_path = _seen(tmp_path)
    monkeypatch.setenv(config.MORNING_PLAYS_WEBHOOK_ENV, "https://discord.test/wh")
    posts = []
    monkeypatch.setattr(mp, "post",
                        lambda url, payload, ua, **k: posts.append(payload["content"]) or 204)
    at_0635 = dt.datetime(2026, 9, 10, 20, 35, tzinfo=dt.timezone.utc)   # past the 06:30 floor
    data_dir = str(_fixtures_stamped(tmp_path, "2026-09-10T13:43:20-04:00"))
    assert mp.main(["--slot", "us", "--data-dir", data_dir, "--seen-file", seen_path],
                   now=at_0635) == 0
    assert not posts, "a mid-session scan must not be sent as the morning list"
    assert mp.load_state(seen_path)["slots"].get("us") is None, "nothing marked -> retried"
    # the next attempt in the ladder finds the post-close scan
    data_dir = str(_fixtures_stamped(tmp_path, "2026-09-10T17:01:14-04:00"))
    at_0715 = dt.datetime(2026, 9, 10, 21, 15, tzinfo=dt.timezone.utc)
    assert mp.main(["--slot", "us", "--data-dir", data_dir, "--seen-file", seen_path],
                   now=at_0715) == 0
    assert posts and "MDLZ" in posts[0]
    assert mp.load_state(seen_path)["slots"].get("us") == "2026-09-10"


def test_force_and_dry_run_ignore_the_gate(tmp_path, monkeypatch):
    _utc_tz(monkeypatch)
    monkeypatch.setenv(config.MORNING_PLAYS_WEBHOOK_ENV, "https://discord.test/wh")
    posts = []
    monkeypatch.setattr(mp, "post",
                        lambda url, payload, ua, **k: posts.append(payload["content"]) or 204)
    data_dir = str(_fixtures_stamped(tmp_path, "2026-09-10T13:43:20-04:00"))
    at_0635 = dt.datetime(2026, 9, 10, 20, 35, tzinfo=dt.timezone.utc)
    assert mp.main(["--force", "--data-dir", data_dir, "--seen-file", _seen(tmp_path)],
                   now=at_0635) == 0
    assert posts and "MDLZ" in posts[0], "--force is a manual test and sends what is there"


# ── session in progress (2026-10-05) ────────────────────────────────────────
# Before today's close, latest_close() is YESTERDAY's close, so a scan from
# earlier in today's session passed the gate. Under AEDT+EST (2026-11-02 ..
# 2027-03-12) the ladder's 20:15/20:45 UTC rungs are 07:15/07:45 Melbourne --
# past the 06:30 floor -- but 15:15/15:45 New York, still trading: the US digest
# went out on a mid-session list and marked itself done before the post-close
# scan landed. These run on the REAL Melbourne clock (no _utc_tz), and every
# local instant is built with zoneinfo, never a fixed offset.

NEW_YORK = ZoneInfo(config.MORNING_PLAYS_SLOT_GATE["us"]["tz"])
SYDNEY = ZoneInfo(config.MORNING_PLAYS_SLOT_GATE["asx"]["tz"])
MELBOURNE = ZoneInfo(config.MORNING_PLAYS_TZ)


def _at(tz, *when):
    return dt.datetime(*when, tzinfo=tz)


def _utc(*when):
    return dt.datetime(*when, tzinfo=dt.timezone.utc)


def _fake_discord(monkeypatch):
    monkeypatch.setenv(config.MORNING_PLAYS_WEBHOOK_ENV, "https://discord.test/wh")
    posts = []
    monkeypatch.setattr(mp, "post",
                        lambda url, payload, ua, **k: posts.append(payload["content"]) or 204)
    return posts


def _run_slot(tmp_path, slot, now, market, stamp, symbols):
    """main() --slot <slot> at `now`, with <market>'s scan stamped `stamp`."""
    d = tmp_path / "public" / "data"
    if not d.exists():
        _fixtures(tmp_path)
    (d / f"{market}_vivek.json").write_text(json.dumps({
        "generated_at": stamp.isoformat(),
        "results": [_row(s, grade="A+") for s in symbols]}))
    return mp.main(["--slot", slot, "--data-dir", str(d), "--seen-file", _seen(tmp_path)],
                   now=now)


def test_the_winter_ladder_waits_out_the_session_then_sends_the_post_close_list(
        tmp_path, monkeypatch, capsys):
    """2026-11-02, the first AEDT+EST weekday: the 20:15Z and 20:45Z rungs find a
    Mon 14:48 EST scan; both must post nothing and mark nothing, so the 21:45Z
    rung delivers the 16:07 EST post-close list, late setups included."""
    posts = _fake_discord(monkeypatch)
    mid = _at(NEW_YORK, 2026, 11, 2, 14, 48)
    for rung in (_utc(2026, 11, 2, 20, 15), _utc(2026, 11, 2, 20, 45)):
        assert rung.astimezone(MELBOURNE) >= _at(MELBOURNE, 2026, 11, 3, 6, 30), \
            "the rung is past the US floor, so only the data gate can hold it"
        assert _run_slot(tmp_path, "us", rung, "nasdaq", mid, ["EARLY"]) == 0
    assert not posts, "a mid-session NASDAQ list must not go out as the digest"
    assert mp.load_state(_seen(tmp_path))["slots"].get("us") is None, "nothing marked -> retried"
    assert "session in progress" in capsys.readouterr().out

    post_close = _at(NEW_YORK, 2026, 11, 2, 16, 7, 30)
    assert _run_slot(tmp_path, "us", _utc(2026, 11, 2, 21, 45), "nasdaq", post_close,
                     ["EARLY", "LATEBREAK"]) == 0
    assert len(posts) == 1 and "EARLY" in posts[0] and "LATEBREAK" in posts[0]
    assert mp.load_state(_seen(tmp_path))["slots"].get("us") == "2026-11-03"


def test_the_winter_20_15z_rung_does_not_resend_fridays_list_on_a_monday(
        tmp_path, monkeypatch, capsys):
    """With no Monday scan committed yet, Friday's post-close stamp is past the
    'latest close' (Friday's) -- it used to re-post Friday and bury Monday."""
    posts = _fake_discord(monkeypatch)
    friday = _at(NEW_YORK, 2026, 10, 30, 16, 7, 30)               # still EDT that day
    assert _run_slot(tmp_path, "us", _utc(2026, 11, 2, 20, 15), "nasdaq", friday,
                     ["FRI"]) == 0
    assert not posts
    assert mp.load_state(_seen(tmp_path))["slots"].get("us") is None
    assert "session in progress" in capsys.readouterr().out


def test_the_gate_refuses_while_new_york_trades_in_either_regime():
    # AEDT+EST: the 20:15 / 20:45 UTC rungs, and the bell-to-gate gap at 16:02
    for now in (_utc(2026, 11, 2, 20, 15), _utc(2026, 11, 2, 20, 45),
                _utc(2026, 11, 2, 21, 2)):
        for stamp in (_at(NEW_YORK, 2026, 11, 2, 14, 48), _at(NEW_YORK, 2026, 10, 30, 16, 7)):
            ok, why = mp.scan_is_post_close("us", stamp.isoformat(), now)
            assert ok is False and "session in progress" in why, (now, stamp)
    # AEDT+EDT (live today): 06:45 Melbourne is 15:45 New York -- the latent window
    now = _utc(2026, 10, 5, 19, 45)
    assert now.astimezone(MELBOURNE).strftime("%a %H:%M") == "Tue 06:45"
    ok, why = mp.scan_is_post_close("us", _at(NEW_YORK, 2026, 10, 5, 14, 48).isoformat(), now)
    assert ok is False and "session in progress" in why
    # the winter post-close scan still passes once the session is over
    ok, _ = mp.scan_is_post_close("us", _at(NEW_YORK, 2026, 11, 2, 16, 7, 30).isoformat(),
                                  _utc(2026, 11, 2, 21, 45))
    assert ok is True


@pytest.mark.parametrize("day", [dt.date(2026, 10, 5),       # AEDT+EDT
                                 dt.date(2026, 11, 2),       # AEDT+EST, first day
                                 dt.date(2026, 12, 18),      # AEDT+EST, a Friday
                                 dt.date(2027, 4, 7)])       # AEST+EDT
def test_a_mid_session_scan_never_passes_the_gate_for_its_own_session(day):
    """Property: a NASDAQ scan stamped an hour after the open can never be the
    digest, at any minute from its stamp to the next day's open."""
    open_h, open_m = config.VIVEK_JOURNAL_SESSION["nasdaq"][:2]
    stamp = _at(NEW_YORK, day.year, day.month, day.day, open_h, open_m) + dt.timedelta(hours=1)
    now = stamp.astimezone(dt.timezone.utc)
    while now < stamp + dt.timedelta(hours=23):
        ok, why = mp.scan_is_post_close("us", stamp.isoformat(), now)
        assert ok is False, f"{now.astimezone(NEW_YORK):%a %H:%M %Z}: {why}"
        now += dt.timedelta(minutes=5)


def test_the_session_open_comes_from_the_canonical_session_table(monkeypatch):
    now = _utc(2026, 11, 2, 20, 15)                                # 15:15 EST
    friday = _at(NEW_YORK, 2026, 10, 30, 16, 7).isoformat()
    assert mp.scan_is_post_close("us", friday, now)[0] is False
    monkeypatch.setitem(config.VIVEK_JOURNAL_SESSION, "nasdaq", (15, 30, 16, 0))
    assert mp.scan_is_post_close("us", friday, now)[0] is True, \
        "before a (patched) 15:30 open the previous close is the one owed"


def test_a_session_that_opens_after_the_floor_is_the_next_slots(tmp_path, monkeypatch):
    """AEST+EDT: 23:30-23:59 Melbourne is 09:30-09:59 New York on the SAME date.
    That session is TOMORROW's digest; tonight's US slot still owes Monday's,
    which is closed and has its 16:07 post-close scan committed. A late run
    (manual slot=us, a ping, a very late cron) must send it -- no later trigger
    exists that Melbourne day."""
    monday_post_close = _at(NEW_YORK, 2027, 4, 12, 16, 7, 30)
    now = _at(MELBOURNE, 2027, 4, 13, 23, 30)                        # Tue AEST
    while now.date() == dt.date(2027, 4, 13):
        utc = now.astimezone(dt.timezone.utc)
        ny = now.astimezone(NEW_YORK)
        assert ny.date() == now.date() and ny.strftime("%H:%M") >= "09:30", \
            "premise: New York's next session is already trading"
        assert mp.session_in_progress("us", utc) is False, now
        ok, why = mp.scan_is_post_close("us", monday_post_close.isoformat(), utc)
        assert ok is True and "past the Mon 16:05 close" in why, (now, why)
        ok, why = mp.scan_is_post_close(
            "us", _at(NEW_YORK, 2027, 4, 12, 14, 48).isoformat(), utc)
        assert ok is False and "predates" in why, "a Monday mid-session scan still waits"
        now += dt.timedelta(minutes=1)
    # ...and Tuesday's session is the one Wednesday's slot owes
    assert mp.session_in_progress("us", _utc(2027, 4, 13, 14, 30)) is True   # Wed 00:30 AEST

    posts = _fake_discord(monkeypatch)
    late = _utc(2027, 4, 13, 13, 40)                                 # Tue 23:40 AEST
    assert _run_slot(tmp_path, "us", late, "nasdaq", monday_post_close, ["MONNAME"]) == 0
    assert len(posts) == 1 and "MONNAME" in posts[0]
    assert mp.load_state(_seen(tmp_path))["slots"].get("us") == "2027-04-13"


def test_a_new_york_weekend_is_never_a_session_in_progress():
    """Saturday / Sunday daytime in New York is not trading. Sunday 15:00 EST is
    Monday 07:00 AEDT, past the US floor, so a manual slot=us there reaches the
    gate -- it is gated on Friday's close, not refused as 'in progress'."""
    friday = _at(NEW_YORK, 2026, 10, 30, 16, 7, 30).isoformat()
    for when in (_at(NEW_YORK, 2026, 10, 31, 14, 0),                 # Sat EDT
                 _at(NEW_YORK, 2026, 11, 1, 15, 0)):                 # Sun EST
        utc = when.astimezone(dt.timezone.utc)
        assert mp.session_in_progress("us", utc) is False, when
        ok, why = mp.scan_is_post_close("us", friday, utc)
        assert ok is True and "past the Fri 16:05 close" in why, (when, why)


def test_edt_on_time_delivery_is_unchanged(tmp_path, monkeypatch):
    """AEDT+EDT: the first US rung (20:15Z = 16:15 EDT) is after the close and
    after the 16:07 post-close scan -- it still delivers on time."""
    posts = _fake_discord(monkeypatch)
    now = _utc(2026, 10, 5, 20, 15)
    assert mp.scan_is_post_close("us", _at(NEW_YORK, 2026, 10, 5, 14, 48).isoformat(),
                                 now)[1].startswith("nasdaq scan Mon 14:48 predates")
    assert _run_slot(tmp_path, "us", now, "nasdaq", _at(NEW_YORK, 2026, 10, 5, 16, 7, 30),
                     ["EDTNAME"]) == 0
    assert len(posts) == 1 and "EDTNAME" in posts[0]
    assert mp.load_state(_seen(tmp_path))["slots"].get("us") == "2026-10-06"


@pytest.mark.parametrize("day", [dt.date(2026, 9, 16), dt.date(2026, 10, 5)])   # AEST, AEDT
def test_the_asx_slot_waits_for_the_16_40_close_then_sends_the_closing_scan(
        day, tmp_path, monkeypatch):
    """The ASX slot's 16:30 Melbourne floor sits before the 16:40 Sydney close
    (the two zones share DST dates): a rung from 16:30 to 16:39 is refused as
    'session in progress', every minute from 16:40 is not, a scan stamped
    16:32 (pre-auction on Yahoo) is refused, and the closing scan dispatched at
    16:40 -- stamped ~16:52 -- sends."""
    floor = _at(MELBOURNE, day.year, day.month, day.day, config.MORNING_PLAYS_SLOTS["asx"]["hour"],
                config.MORNING_PLAYS_SLOTS["asx"]["minute"])
    close = _at(SYDNEY, day.year, day.month, day.day, 16, 40)
    now = floor
    while now.date() == day:
        held = mp.session_in_progress("asx", now.astimezone(dt.timezone.utc))
        assert held is (now < close), now
        now += dt.timedelta(minutes=5)
    after = (floor + dt.timedelta(minutes=45)).astimezone(dt.timezone.utc)
    for pre in ((16, 7, 30), (16, 32, 36)):
        ok, why = mp.scan_is_post_close(
            "asx", _at(SYDNEY, day.year, day.month, day.day, *pre).isoformat(), after)
        assert ok is False and "predates" in why, pre
    posts = _fake_discord(monkeypatch)
    closing = _at(SYDNEY, day.year, day.month, day.day, 16, 52, 10)
    assert _run_slot(tmp_path, "asx", after, "asx", closing, ["ASXNAME"]) == 0
    assert len(posts) == 1 and "ASXNAME" in posts[0]
    assert mp.load_state(_seen(tmp_path))["slots"].get("asx") == day.isoformat()


def test_the_workflow_crons_fire_after_the_close_scans_and_each_maps_to_a_slot():
    """morning_plays.yml's crons are GitHub's backstop behind the cron-job.org
    ladder; every one must be AFTER scan.yml's closing-scan cron for its market
    and must map to a slot in the run block.

    The ASX closing scan moved to 16:30 market-local on 2026-09-21 (05:30 UTC
    under AEDT, 06:30 under AEST), so :50 in hours 5 and 6 are now the ~20-min
    on-time slots and 7/8 are the late backstops. The wrong-regime one of the
    pair is a harmless no-op: the post-close data gate refuses a scan stamped
    before the close."""
    import re
    wf = (ROOT / ".github" / "workflows" / "morning_plays.yml").read_text()
    crons = re.findall(r'- cron: "([^"]+)"', wf)
    assert len(crons) == 6
    asx_scan_hours = {5, 6}          # scan.yml's "41 5,6 * * 1-5" closing scan
    assert asx_scan_hours <= {int(c.split()[1]) for c in crons}, \
        "no ASX digest cron fires in the hour the closing scan lands"
    for c in crons:
        minute, hour = c.split()[:2]
        h = int(hour)
        assert f'"{c}"' in wf.split("case \"$SCHEDULE\" in")[1], f"{c} is not mapped to a slot"
        assert h in (5, 6, 7, 8, 21, 22), c
        if h in (5, 6):
            # the on-time ASX pair: after the closing scan COMMITS (~11 min
            # after its cron; scan_gate.CLOSING_CRONS[0] is that cron)
            closing_min = int(_scan_gate().CLOSING_CRONS[0].split()[0])
            assert int(minute) >= closing_min + 12, \
                f"{c} must land after the {closing_min}-past closing scan commits"
        else:
            assert int(minute) == 50, f"{c} must land after the closing scan commits, not with it"
        if h in (5, 6, 7, 8):
            assert f'"{c}"' in wf.split('ARGS="--slot asx"')[0].split("case")[-1]
        else:
            assert f'"{c}"' in wf.split('ARGS="--slot us"')[0].split("case")[-1]
    assert '"30 5 * * *"' not in wf and '"30 19 * * *"' not in wf, \
        "the pre-close wall-clock crons must not come back"


def test_redeliver_skips_only_the_per_day_marker_and_still_records(tmp_path, monkeypatch):
    """2026-09-11: the 06:35 run marked the US slot done off mid-session data; the
    owner wanted the three post-close names sent the same day. --redeliver ignores
    the marker ONLY -- dedup, the data gate and state recording all still apply."""
    _utc_tz(monkeypatch)
    seen_path = _seen(tmp_path)
    monkeypatch.setenv(config.MORNING_PLAYS_WEBHOOK_ENV, "https://discord.test/wh")
    posts = []
    monkeypatch.setattr(mp, "post",
                        lambda url, payload, ua, **k: posts.append(payload["content"]) or 204)
    data_dir = str(_fixtures_stamped(tmp_path, "2026-09-10T17:01:14-04:00"))
    at = dt.datetime(2026, 9, 10, 21, 15, tzinfo=dt.timezone.utc)
    assert mp.main(["--slot", "us", "--data-dir", data_dir, "--seen-file", seen_path], now=at) == 0
    assert len(posts) == 1 and "MDLZ" in posts[0]
    # same day, plain re-run: marker no-ops it
    assert mp.main(["--slot", "us", "--data-dir", data_dir, "--seen-file", seen_path], now=at) == 0
    assert len(posts) == 1
    # a new name lands in the scan; --redeliver sends it, dedup holds MDLZ back
    (pathlib.Path(data_dir) / "nasdaq_vivek.json").write_text(json.dumps({
        "generated_at": "2026-09-10T17:01:14-04:00",
        "results": [_row("MDLZ", grade="A+"), _row("ASO", grade="A")]}))
    assert mp.main(["--slot", "us", "--redeliver", "--data-dir", data_dir,
                    "--seen-file", seen_path], now=at) == 0
    assert len(posts) == 2 and "ASO" in posts[1] and "MDLZ" not in posts[1]
    assert mp.load_state(seen_path)["sent"].get("nasdaq:ASO"), "redelivered names are recorded"
    wf = (ROOT / ".github" / "workflows" / "morning_plays.yml").read_text()
    assert 'REDELIVER: ${{ github.event.inputs.redeliver }}' in wf
    assert '--redeliver' in wf


# ── REFINE200 folded fixes (2026-10-14) ──────────────────────────────────────

def test_a_busy_market_lists_and_records_every_name(tmp_path, monkeypatch):
    """NEXT100 #68: 27 NASDAQ names on 27 Nov 2026 were cut to 20 and "+7 more",
    though the whole list is a quarter of one Discord message."""
    names = [f"T{i:02d}X" for i in range(48)]
    posts = _fake_discord(monkeypatch)
    assert _run_slot(tmp_path, "us", _utc(2026, 11, 27, 21, 15), "nasdaq",
                     _at(NEW_YORK, 2026, 11, 27, 16, 13), names) == 0
    assert len(posts) == 1 and "more" not in posts[0]
    assert set(names) <= set(posts[0].splitlines())
    sent = mp.load_state(_seen(tmp_path))["sent"]
    assert {f"nasdaq:{n}" for n in names} <= set(sent), "every listed name is on the 7-day clock"


def test_the_header_date_uses_no_platform_specific_strftime_flag(tmp_path, monkeypatch):
    """`%-d` is a glibc extension: Windows' strftime raises on it, which broke
    the documented local `--force --dry-run` on the owner's machine."""
    src = (ROOT / "scripts" / "morning_plays.py").read_text(encoding="utf-8")
    assert not re.search(r"%-[a-zA-Z]", src), "use a portable day format"
    _utc_tz(monkeypatch)
    printed = []
    monkeypatch.setattr(mp, "deliver",
                        lambda msgs, dry: printed.extend(msgs) or (0, False))
    mp.main(["--force", "--dry-run", "--data-dir", str(_fixtures(tmp_path)),
             "--seen-file", _seen(tmp_path)],
            now=dt.datetime(2026, 9, 9, 6, 30, tzinfo=dt.timezone.utc))
    assert "Wed 9 Sep, 06:30 Melbourne" in printed[0]


def test_the_digest_carries_the_site_link_from_site_url():
    """REFINE200 #129: the link sat empty while config.SITE_URL held it."""
    assert config.MORNING_PLAYS_APP_URL == config.SITE_URL
    msgs = mp.build_messages({"asx": [_row("JHX")]}, {"asx": 1.0}, "Mon 1 Jan")
    assert msgs[-1].endswith(config.SITE_URL)


def test_the_docstring_describes_the_rule_the_code_imports():
    """It names every entry cell the code imports as one that qualifies, and
    the one hc4-3 took out only as gone."""
    from scanner import conviction
    doc = " ".join(mp.__doc__.split())
    assert "conviction.HC_CELLS" in doc
    said = doc.split("with an ARMED plan in a ")[1].split(" (")[0]
    named = {tuple(c.split()) for c in said.replace(" or ", ", ").split(", ")}
    assert named == {(tf.upper(), trig) for tf, trigs in conviction.HC_CELLS.items() for trig in trigs}
    assert ">= 2 structural" not in doc, "the structure branch was dropped 2026-09-20"


# ── a day the exchange was shut (2026-12-22) ────────────────────────────────
# Scans run on every weekday, shut or not, so the post-close gate passes and the
# digest goes out on the session before's prices. The Thanksgiving digest (Fri
# 27 Nov 2026) did, and said nothing of it.

CLOSING_SCAN = {"asx": (SYDNEY, 16, 44), "nasdaq": (NEW_YORK, 16, 13)}
LADDER = {"asx": ("asx", (6, 15)), "us": ("nasdaq", (20, 15))}   # first cron-job.org rung, UTC


def _notes(text):
    return [ln for ln in text.splitlines() if " was shut " in ln]


def _digests(tmp_path, monkeypatch, slot, first, last):
    """{Melbourne send time: shut-day lines} for `slot` over the UTC days
    first..last: every rung of its Mon-Fri ladder goes through main(), each on
    the newest closing scan of its market landed by then."""
    market, (hour, minute) = LADDER[slot]
    tz, close_h, close_m = CLOSING_SCAN[market]
    posts, out = _fake_discord(monkeypatch), {}
    for n in range((last - first).days + 1):
        day = first + dt.timedelta(days=n)
        for rung in range(10 if slot == "asx" else 8) if day.weekday() < 5 else ():
            now = _utc(day.year, day.month, day.day, hour, minute) + dt.timedelta(minutes=30 * rung)
            scan = mp.clock.latest_weekday_at(now, str(tz), close_h, close_m)
            assert _run_slot(tmp_path, slot, now, market, scan, [f"N{scan:%m%d}"]) == 0
            if posts:
                assert f"N{scan:%m%d}" in posts[0], "a fresh name each day, so this is a list"
                out[f"{now.astimezone(MELBOURNE):%a %d %b %H:%M}"] = _notes(posts.pop())
    return out


def test_every_digest_over_christmas_and_new_year_says_when_its_market_was_shut(
        tmp_path, monkeypatch):
    """24 Dec to 4 Jan, both slots, in each market's own calendar. 24 and 31 Dec
    are short sessions, not shut days."""
    asx = _digests(tmp_path, monkeypatch, "asx", dt.date(2026, 12, 24), dt.date(2027, 1, 4))
    assert asx == {
        "Thu 24 Dec 17:15": [],
        "Fri 25 Dec 17:15": ["_ASX was shut Fri 25 Dec (Christmas Day): prices are from Thu 24 Dec._"],
        "Mon 28 Dec 17:15": ["_ASX was shut Mon 28 Dec (Boxing Day): prices are from Thu 24 Dec._"],
        "Tue 29 Dec 17:15": [], "Wed 30 Dec 17:15": [], "Thu 31 Dec 17:15": [],
        "Fri 01 Jan 17:15": ["_ASX was shut Fri 1 Jan (New Year's Day): prices are from Thu 31 Dec._"],
        "Mon 04 Jan 17:15": [],
    }
    us = _digests(tmp_path, monkeypatch, "us", dt.date(2026, 12, 23), dt.date(2027, 1, 4))
    assert us == {
        "Thu 24 Dec 08:15": [], "Fri 25 Dec 08:15": [],
        "Sat 26 Dec 08:15": ["_NASDAQ was shut Fri 25 Dec (Christmas Day): prices are from Thu 24 Dec._"],
        "Tue 29 Dec 08:15": [], "Wed 30 Dec 08:15": [], "Thu 31 Dec 08:15": [],
        "Fri 01 Jan 08:15": [],
        "Sat 02 Jan 08:15": ["_NASDAQ was shut Fri 1 Jan (New Year's Day): prices are from Thu 31 Dec._"],
        "Tue 05 Jan 08:15": [],
    }


def test_thanksgiving_is_named_and_an_ordinary_weekend_is_not(tmp_path, monkeypatch):
    assert _digests(tmp_path, monkeypatch, "us", dt.date(2026, 11, 25), dt.date(2026, 11, 30)) == {
        "Thu 26 Nov 08:15": [],
        "Fri 27 Nov 08:15": ["_NASDAQ was shut Thu 26 Nov (Thanksgiving Day): prices are from Wed 25 Nov._"],
        "Sat 28 Nov 08:15": [],                                 # a short session
        "Tue 01 Dec 08:15": [],
    }
    week = dt.date(2026, 12, 11), dt.date(2026, 12, 14)          # Friday to Monday
    assert _digests(tmp_path, monkeypatch, "asx", *week) == {"Fri 11 Dec 17:15": [], "Mon 14 Dec 17:15": []}
    assert _digests(tmp_path, monkeypatch, "us", *week) == {"Sat 12 Dec 08:15": [], "Tue 15 Dec 08:15": []}


def test_the_shut_line_is_there_when_there_is_nothing_to_list(tmp_path, monkeypatch):
    """Christmas Day's likeliest message: every name went out the day before."""
    posts = _fake_discord(monkeypatch)
    for day, names in ((24, ["XMAS"]), (25, ["XMAS"]), (28, [])):
        assert _run_slot(tmp_path, "asx", _utc(2026, 12, day, 6, 15), "asx",
                         _at(SYDNEY, 2026, 12, day, 16, 44), names) == 0
    assert "XMAS" in posts[0] and not _notes(posts[0])
    header, note, line = posts[1].splitlines()
    assert header.endswith("Fri 25 Dec, 17:15 Melbourne**") and line.startswith("No new plays today")
    assert note == "_ASX was shut Fri 25 Dec (Christmas Day): prices are from Thu 24 Dec._"
    header, note, line = posts[2].splitlines()
    assert note.startswith("_ASX was shut Mon 28 Dec") and line.startswith("No high-conviction plays")


def test_the_shut_line_follows_the_scan_not_the_clock(tmp_path):
    """A forced send mid-session on the first day back lists that day's prices;
    one over the weekend still lists the prices from before the shut Friday."""
    assert mp.shut_note("asx", _at(SYDNEY, 2026, 12, 29, 10, 50).isoformat()) is None
    assert mp.shut_note("asx", _at(SYDNEY, 2026, 12, 29, 9, 40).isoformat()).startswith(
        "_ASX was shut Mon 28 Dec (Boxing Day)")                  # before the first bell
    assert mp.shut_note("nasdaq", "2026-12-26T06:00:00+00:00").startswith(
        "_NASDAQ was shut Fri 25 Dec")
    assert mp.shut_note("asx", "2026-12-28T23:30:00") is None     # no zone = UTC: Tuesday 10:30
    assert mp.shut_note("crypto", "2026-12-25T12:00:00+00:00") is None
    assert mp.shut_note("asx", None) is None and mp.shut_note("asx", "soon") is None
    # Tuesday lunchtime, and the newest scan is still Boxing Day's
    (tmp_path / "asx_vivek.json").write_text(json.dumps({
        "generated_at": _at(SYDNEY, 2026, 12, 28, 16, 44).isoformat(), "results": []}))
    (note,) = mp.gather(("asx",), tmp_path, _at(SYDNEY, 2026, 12, 29, 12, 0))[2]
    assert note.startswith("_ASX was shut Mon 28 Dec")


def test_every_listed_closure_is_named_in_plain_words():
    """The table's own remarks ("observed; ...") stay out of the message, and the
    prices are always from the last day the market traded."""
    for market, shut in config.MARKET_HOLIDAYS.items():
        tz, hour, minute = CLOSING_SCAN[market]
        for iso, name in shut.items():
            day = dt.date.fromisoformat(iso)
            note = mp.shut_note(market, _at(tz, day.year, day.month, day.day, hour, minute).isoformat())
            last = next(d for d in (day - dt.timedelta(days=n) for n in range(1, 8))
                        if d.weekday() < 5 and d.isoformat() not in shut)
            assert note == (f"_{market.upper()} was shut {day:%a} {day.day} {day:%b} "
                            f"({name.split(' (')[0]}): prices are from {last:%a} {last.day} {last:%b}._")
            assert "observed" not in note
