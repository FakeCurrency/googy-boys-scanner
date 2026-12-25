"""bot_rules.json's REFINE200 additions (run.bot_rules_payload).

* open_total / closed_total — the nav badge's "N / 60" and the SYSTEM page's
  closed-trade count, read off the canonical per-market books at publish time.
  open_total is the GLOBAL CAP's own count (vivek_run._book_elsewhere with no
  market excluded), so the badge can never disagree with what blocks a trade.
* not_enforced — PORTFOLIO_HEAT_LIMIT / CONSEC_LOSS_PAUSE are declared in
  config and read by no trade path, so they are no longer published as rules
  (#121). Enforcing them is a trade change, the owner's call.
"""

import json

from scanner import config, run
from scanner.broker import vivek_run


def _books(tmp_path, monkeypatch, books, unassigned=None):
    monkeypatch.setattr(vivek_run, "BOOK_DIR", tmp_path)
    monkeypatch.setattr(vivek_run, "UNASSIGNED_FILE", tmp_path / "vivek_bot_book.unassigned.json")
    for m, body in books.items():
        p = tmp_path / f"vivek_bot_book.{m}.json"
        p.write_text(body if isinstance(body, str) else json.dumps(body), encoding="utf-8")
    if unassigned is not None:
        (tmp_path / "vivek_bot_book.unassigned.json").write_text(json.dumps(unassigned), encoding="utf-8")


def _rows(n):
    return [{"symbol": f"S{i}", "notional": 2500} for i in range(n)]


def test_open_and_closed_totals_count_every_canonical_book(tmp_path, monkeypatch):
    _books(tmp_path, monkeypatch, {
        "asx": {"open": _rows(3), "closed": _rows(5)},
        "nasdaq": {"open": _rows(2), "closed": _rows(1)},
    }, unassigned={"entries": [{"status": "open"}, {"status": "closed"}]})
    p = run.bot_rules_payload()
    # crypto has no file (a fresh clone): 0, never an error
    assert p["open_total"] == 3 + 2 + 1, "the unassigned open row counts, as it does for the cap"
    assert p["closed_total"] == 5 + 1
    assert p["open_total"] == vivek_run._book_elsewhere(None)["count"]


def test_an_unreadable_book_publishes_null_never_a_guessed_zero(tmp_path, monkeypatch):
    _books(tmp_path, monkeypatch, {"asx": {"open": _rows(3), "closed": []}, "nasdaq": "{not json"})
    p = run.bot_rules_payload()
    assert p["open_total"] is None
    assert p["closed_total"] is None


def test_the_unenforced_limits_are_not_published_as_rules():
    p = run.bot_rules_payload()
    assert "consec_loss_pause" not in p and "portfolio_heat_limit_pct" not in p
    ne = p["not_enforced"]
    assert ne["consec_loss_pause"] == config.CONSEC_LOSS_PAUSE
    assert ne["portfolio_heat_limit_pct"] == round(config.PORTFOLIO_HEAT_LIMIT * 100, 4)
    assert "no trade path" in ne["why"]


def test_the_payload_is_json_serialisable():
    json.dumps(run.bot_rules_payload(), allow_nan=False)
