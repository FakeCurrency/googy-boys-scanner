"""The phone push (ntfy) -- game plan phase 2, 2026-12-22.

"A failure reaches your phone in minutes." The channel is built and wired but
INERT: nothing is sent until the owner sets the NTFY_TOPIC secret. These tests
hold four things:

  1. OFF MEANS OFF. With no NTFY_TOPIC no request is made anywhere, and every
     line the router and the watchdog write is, to the byte, what it was before
     the channel existed. (The self-test alone names the phone while it is off:
     that is where the owner looks when nothing arrived.)
  2. THE TOPIC IS A SECRET. It is the only thing protecting the feed, so it is
     never in a URL and never in a log line, whatever fails.
  3. A PUSH ONLY COUNTS IF IT LANDED. The watchdog's red run is the fallback
     for a CRITICAL no channel accepted, so a refused push must not read as a
     delivery, and a delivered one is remembered per finding (`told`).
  4. THE PHONE IS NOT SPAMMED. CRITICAL only; loud once, ordinary for reminders;
     a finding that stays open for weeks is re-sent weekly, not six-hourly; one
     host pushes; the all-clear names only what the phone was told.

No network: every test that sends goes through a fake urlopen, and
tests/conftest.py refuses the real ntfy host for any test that forgets one.
"""

import datetime as dt
import json
import os
import pathlib
import re
import urllib.error
import urllib.request

import pytest
import yaml

import scanner.broker.alert_dispatch as ad
from scanner import config
from scanner import watchdog as wd

pytestmark = pytest.mark.risk

ROOT = pathlib.Path(__file__).resolve().parents[1]
NOW = dt.datetime(2026, 7, 20, 12, 0, tzinfo=dt.timezone.utc)

# Distinctive on purpose: the leak tests search every log line for these.
TOPIC = "vivek5-Zq7_secret-topic"
SERVER_HOST = "push.owner-box.test"

OK_REPLY = json.dumps({"id": "hwQ2YpKdmg", "time": 1790000000, "event": "message",
                       "topic": "x", "message": "x"}).encode()


class _Reply:
    def __init__(self, body=OK_REPLY):
        self._body = body

    def read(self, n=-1):
        return self._body if n is None or n < 0 else self._body[:n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _Wire:
    """A fake urlopen: records every request, then answers or raises."""

    def __init__(self):
        self.calls = []
        self.reply = _Reply()
        self.raises = None

    def __call__(self, req, timeout=None):
        self.calls.append({
            "url": req.full_url, "method": req.get_method(), "timeout": timeout,
            "headers": {k.lower(): v for k, v in req.header_items()},
            "raw": req.data, "body": json.loads(req.data.decode("utf-8")),
        })
        if self.raises is not None:
            raise self.raises
        return self.reply


@pytest.fixture
def wire(monkeypatch):
    w = _Wire()
    monkeypatch.setattr(ad.urllib.request, "urlopen", w)
    for k in ("GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID"):
        monkeypatch.delenv(k, raising=False)
    return w


@pytest.fixture
def phone(wire, monkeypatch):
    """The channel switched ON: NTFY_TOPIC set, every request on the fake wire."""
    monkeypatch.setenv("NTFY_TOPIC", TOPIC)
    return wire


@pytest.fixture
def no_wire(monkeypatch):
    """Any request at all fails the test."""
    def _refuse(req, timeout=None):
        pytest.fail(f"a request was made with the channel off: {getattr(req, 'full_url', req)}")
    monkeypatch.setattr(ad.urllib.request, "urlopen", _refuse)


# ── 1. the sender ──────────────────────────────────────────────────────────────

def test_with_no_topic_nothing_is_sent_and_nothing_is_logged(no_wire, caplog):
    """The whole inert promise, at its source: unset, or set to the empty
    string a workflow exports for a secret nobody has created."""
    assert "NTFY_TOPIC" not in os.environ, "conftest clears it for every test"
    with caplog.at_level("DEBUG"):
        assert ad._ntfy("WATCHDOG CRITICAL - 1 problem(s)\n- book_stale", 5) is False
        assert ad.ntfy_target() == ("", "", "")
        assert ad.ntfy_target({"NTFY_TOPIC": "", "NTFY_SERVER": "https://x.test"}) == ("", "", "")
        assert ad.ntfy_target({"NTFY_TOPIC": " \n\ufeff"}) == ("", "", "")
        assert ad.ntfy_off() is True and ad.ntfy_off({"NTFY_TOPIC": "", "NTFY_SERVER": "https://x.test"}) is True
    assert caplog.records == []
    # set but unusable is NOT off: somebody meant to switch it on, so the lines must name it
    assert ad.ntfy_off({"NTFY_TOPIC": TOPIC}) is False
    assert ad.ntfy_off({"NTFY_TOPIC": "my topic"}) is False
    assert ad.ntfy_off({"NTFY_TOPIC": TOPIC, "NTFY_SERVER": "http://plain.test"}) is False


def test_a_push_is_one_json_post_to_the_servers_root(phone):
    assert ad._ntfy("\U0001F6A8 [Vivek 5.0] WATCHDOG CRITICAL - 1 problem(s)\n"
                    "- bot book updated_at is 9.0h old\n(host: kill_switch)", 5) is True
    (call,) = phone.calls
    assert call["url"] == "https://ntfy.sh/", "the default server, and its root: no topic in the address"
    assert call["method"] == "POST" and call["timeout"] == config.NTFY_TIMEOUT_S
    assert call["headers"]["content-type"] == "application/json"
    assert call["headers"]["user-agent"] == ad._UA and "vivek5" in ad._UA, "a named agent, never Python's default"
    assert call["body"] == {
        "topic": TOPIC,
        "title": "\U0001F6A8 [Vivek 5.0] WATCHDOG CRITICAL - 1 problem(s)",
        "message": "- bot book updated_at is 9.0h old\n(host: kill_switch)",
        "priority": 5}
    assert config.NTFY_DEFAULT_SERVER == "https://ntfy.sh" and config.NTFY_TIMEOUT_S <= 15


def test_a_one_line_message_gets_the_brand_as_its_title(phone):
    """ntfy shows an empty body as its own word "triggered"."""
    assert ad._ntfy("[Vivek 5.0] Watchdog TEST ALERT - this channel delivers.") is True
    body = phone.calls[0]["body"]
    assert body["title"] == "Vivek 5.0"
    assert body["message"] == "[Vivek 5.0] Watchdog TEST ALERT - this channel delivers."
    assert body["priority"] == 3, "no priority given: ntfy's own default, an ordinary notification"


def test_the_topic_is_never_in_the_address_and_never_in_a_log(phone, monkeypatch, caplog, capsys):
    """The topic name is the only lock on the feed. Whatever goes wrong, no
    line this module writes may carry it -- or the server, or any text an
    exception brought with it (that text is where an address would ride)."""
    monkeypatch.setenv("NTFY_SERVER", f"https://{SERVER_HOST}")
    leaky = f"https://{SERVER_HOST}/{TOPIC} refused"
    failures = [
        urllib.error.HTTPError(f"https://{SERVER_HOST}/{TOPIC}", 429, leaky, None, None),
        urllib.error.URLError(leaky),
        urllib.error.URLError(TimeoutError(leaky)),
        ValueError(f"unknown url type: {leaky}"),
        OSError(leaky),
        UnicodeError(leaky),
    ]
    with caplog.at_level("DEBUG"):
        for exc in failures:
            phone.raises = exc
            assert ad._ntfy(f"title\nbody {exc.__class__.__name__}", 5) is False
        phone.raises = None
        for body in (b"<html>sign in</html>", b"", b"[]", b'{"error":"no"}', b'{"id":""}', b"\xff\xfe"):
            phone.reply = _Reply(body)
            assert ad._ntfy("title\nbody", 5) is False, body
    out = capsys.readouterr()
    for text in (caplog.text, out.out, out.err):
        assert TOPIC not in text and SERVER_HOST not in text and "refused" not in text
    assert all(c["url"] == f"https://{SERVER_HOST}/" for c in phone.calls), "never in the address either"
    said = [r.getMessage() for r in caplog.records]
    assert said[:6] == ["ntfy alert failed: HTTP 429", "ntfy alert failed: URLError (str)",
                        "ntfy alert failed: URLError (TimeoutError)", "ntfy alert failed: ValueError",
                        "ntfy alert failed: OSError", "ntfy alert failed: UnicodeError"]
    assert all(r.levelname == "WARNING" for r in caplog.records), "a failed push is never silent"
    assert len(caplog.records) == 12


def test_only_a_stored_message_counts_as_delivered(phone):
    """The red run is the fallback for a push that did not land, so a reply
    that is not ntfy's own stored message must read as a failure: a sign-in
    page, a redirect that ended somewhere else, an empty 200."""
    assert ad._ntfy("t\nb", 5) is True
    for body in (b"<html>ok</html>", b"", b"null", b'"id"', b'{"event":"message"}', b'{"id":null}'):
        phone.reply = _Reply(body)
        assert ad._ntfy("t\nb", 5) is False, body
    phone.reply = _Reply(b'{"id":"a1"}')
    assert ad._ntfy("t\nb", 5) is True


def test_an_answer_that_never_ends_costs_one_small_read(phone):
    """A wrong NTFY_SERVER can point at anything, a page that streams for ever
    included, and the caller is a scan or the kill switch's watchdog. The
    timeout is per read, so it does not stop a body that keeps arriving: the
    sender asks once for a bounded amount and calls the rest no delivery."""
    asked = []

    class _Endless(_Reply):
        def read(self, n=-1):
            asked.append(n)                        # judged below: the sender swallows anything raised in here
            return b"x" * 1000

    phone.reply = _Endless()
    assert ad._ntfy("title\nbody", 5) is False
    (n,) = asked
    assert n is not None and 0 < n <= 1_000_000, "one read, and never an unbounded one"


@pytest.mark.parametrize("pasted, server, want", [
    (TOPIC, "", ("https://ntfy.sh/", TOPIC)),
    (f"\ufeff {TOPIC}\u200b\n", "", ("https://ntfy.sh/", TOPIC)),            # the BOM'd-secret incident
    (f"https://ntfy.sh/{TOPIC}", "", ("https://ntfy.sh/", TOPIC)),           # the app's own link
    (f"ntfy://ntfy.sh/{TOPIC}/", "", ("https://ntfy.sh/", TOPIC)),
    (f"ntfy.example.test/{TOPIC}", "", ("https://ntfy.example.test/", TOPIC)),
    (f"http://box.test:8443/{TOPIC}", "", ("https://box.test:8443/", TOPIC)),  # never plain http
    (TOPIC, f"https://{SERVER_HOST}", (f"https://{SERVER_HOST}/", TOPIC)),
    (TOPIC, f" {SERVER_HOST}/ ", (f"https://{SERVER_HOST}/", TOPIC)),
    (TOPIC, f"https://user:pw@{SERVER_HOST}/some/path", (f"https://{SERVER_HOST}/", TOPIC)),
    (f"https://ntfy.sh/{TOPIC}", f"https://{SERVER_HOST}", (f"https://{SERVER_HOST}/", TOPIC)),  # NTFY_SERVER wins
])
def test_the_two_secrets_are_read_tolerantly(pasted, server, want):
    assert ad.ntfy_target({"NTFY_TOPIC": pasted, "NTFY_SERVER": server}) == (*want, "")


@pytest.mark.parametrize("pasted, server, names", [
    ("my topic", "", "NTFY_TOPIC"),
    ("https://ntfy.sh", "", "NTFY_TOPIC"),                # the server with no topic after it
    ("topic.with.dots", "", "NTFY_TOPIC"),
    ("x" * 65, "", "NTFY_TOPIC"),
    ("//", "", "NTFY_TOPIC"),                             # set, to nothing usable: a fault, not "off"
    (TOPIC, "http://plain.test", "NTFY_SERVER"),          # the topic would cross in the clear
    (TOPIC, "ftp://files.test", "NTFY_SERVER"),
    (TOPIC, "https://bad host.test", "NTFY_SERVER"),
    (TOPIC, "https://h.test:99999", "NTFY_SERVER"),
    (TOPIC, "file:///etc/passwd", "NTFY_SERVER"),
])
def test_an_unusable_secret_sends_nothing_and_says_which_without_quoting_it(
        pasted, server, names, monkeypatch, no_wire, caplog):
    url, topic, problem = ad.ntfy_target({"NTFY_TOPIC": pasted, "NTFY_SERVER": server})
    assert (url, topic) == ("", "") and names in problem
    assert problem.isascii()
    for value in (pasted, server):
        assert not value or value not in problem
    monkeypatch.setenv("NTFY_TOPIC", pasted)
    monkeypatch.setenv("NTFY_SERVER", server)
    with caplog.at_level("WARNING"):
        assert ad._ntfy("title\nbody", 5) is False
    assert [r.getMessage() for r in caplog.records] == [f"ntfy alert not sent: {problem}"]
    # the watchdog reads the same verdict, so a secret can never be "off" to one and "on" to the other
    assert wd.channel_problem("ntfy") == problem and ad.ntfy_off() is False


def test_a_long_batch_is_cut_under_ntfys_limit_and_says_so(phone):
    """ntfy turns a message over 4,096 bytes into a file attachment and refuses
    a JSON body over 8,192, so a long batch would arrive as "attachment.txt"."""
    lines = [f"- finding {i}: \u2014 the book is stale \U0001F6A8" for i in range(400)]
    assert ad._ntfy("WATCHDOG CRITICAL - 400 problem(s)\n" + "\n".join(lines), 5) is True
    call = phone.calls[0]
    msg = call["body"]["message"]
    assert len(msg.encode("utf-8")) <= config.NTFY_MAX_MESSAGE_BYTES < 4096
    assert msg.endswith("(cut here - the run page has the rest)") and msg.startswith("- finding 0:")
    assert len(call["raw"]) < 4096, "the whole JSON document, for a server that caps the body at the message limit"
    msg.encode("utf-8").decode("utf-8")                                   # cut on a character, not inside one
    # a short one is untouched, and so is one exactly at the limit
    exact = "x" * config.NTFY_MAX_MESSAGE_BYTES
    assert ad._cut_utf8(exact, config.NTFY_MAX_MESSAGE_BYTES) == exact
    assert ad._cut_utf8("short", config.NTFY_MAX_MESSAGE_BYTES) == "short"
    assert len(ad._cut_utf8(exact + "y", config.NTFY_MAX_MESSAGE_BYTES).encode()) <= config.NTFY_MAX_MESSAGE_BYTES


def test_a_title_too_long_for_one_line_is_cut_but_leads_the_body_whole(phone):
    long_title = "Kill switch " + "x" * 200
    assert ad._ntfy(f"{long_title}\ndetails", 5) is True
    body = phone.calls[0]["body"]
    assert body["title"] == long_title[:config.NTFY_MAX_TITLE_CHARS]
    assert body["message"] == f"{long_title}\ndetails"


def test_text_no_encoder_likes_still_goes_out(phone):
    """A lone surrogate out of a broken data file must cost the message one
    character, never the alert."""
    assert ad._ntfy("title \ud83d\nbody \udc00 end", 5) is True
    assert phone.calls[0]["body"]["message"].startswith("body ")


def test_the_priority_is_configs_and_a_bad_one_is_ordinary(phone, monkeypatch):
    assert config.NTFY_PRIORITY == {"CRITICAL": 5, "CRITICAL_REMINDER": 3, "CRITICAL_RECOVERY": 3}
    assert (ad.ntfy_priority("CRITICAL"), ad.ntfy_priority("CRITICAL_REMINDER"),
            ad.ntfy_priority("CRITICAL_RECOVERY"), ad.ntfy_priority("WARNING")) == (5, 3, 3, 3)
    monkeypatch.setattr(config, "NTFY_PRIORITY", {"CRITICAL": "loud", "CRITICAL_REMINDER": 9})
    assert (ad.ntfy_priority("CRITICAL"), ad.ntfy_priority("CRITICAL_REMINDER")) == (3, 3)
    for given, sent in ((5, 5), (1, 1), (0, 3), (6, 3), ("4", 4), ("x", 3), (None, 3),
                        (float("nan"), 3), (float("inf"), 3)):
        assert ad._ntfy("t\nb", given) is True
        assert phone.calls[-1]["body"]["priority"] == sent, given


def test_every_number_the_sender_uses_is_configs(phone, monkeypatch):
    """Config first: the timeout, the two cuts, the default server and the
    priorities have one home. Move each one there and the sender follows."""
    monkeypatch.setattr(config, "NTFY_TIMEOUT_S", 4)
    monkeypatch.setattr(config, "NTFY_MAX_TITLE_CHARS", 9)
    monkeypatch.setattr(config, "NTFY_MAX_MESSAGE_BYTES", 80)
    monkeypatch.setattr(config, "NTFY_DEFAULT_SERVER", f"https://{SERVER_HOST}")
    monkeypatch.setattr(config, "NTFY_PRIORITY", {"CRITICAL": 4, "CRITICAL_REMINDER": 2})
    monkeypatch.setattr(config, "ALERT_SEVERITY", {"vivek_guard": "CRITICAL"})
    assert ad.deliver("vivek_guard", "T" * 30, "b" * 200, channels=["ntfy"]) == ["ntfy"]
    (call,) = phone.calls
    assert call["url"] == f"https://{SERVER_HOST}/" and call["timeout"] == 4
    body = call["body"]
    assert len(body["title"]) == 9 and body["priority"] == 4
    assert len(body["message"].encode("utf-8")) <= 80 and body["message"].endswith("has the rest)")
    assert (ad.ntfy_priority("CRITICAL_REMINDER"), ad.ntfy_priority("CRITICAL_RECOVERY")) == (2, 3)
    # an event the tables do not know is a WARNING to the router, so ordinary here
    assert ad.deliver("an_event_nobody_registered", "t", "b", channels=["ntfy"]) == ["ntfy"]
    assert phone.calls[-1]["body"]["priority"] == 3


def test_a_tier_that_cannot_be_read_costs_the_volume_never_the_push(phone, monkeypatch):
    """The priority is decoration; the message is the point. If the router's
    severity lookup ever raises, the push still goes, at ntfy's own default."""
    from scanner.broker import alert_router as ar

    def _broken(event_type):
        raise RuntimeError("severity table unreadable")
    monkeypatch.setattr(ar, "get_severity", _broken)
    assert ad.deliver("vivek_guard", "halted", "details", channels=["ntfy"]) == ["ntfy"]
    assert phone.calls[-1]["body"]["priority"] == 3


def test_a_tap_opens_the_run_page_on_a_runner_and_nothing_elsewhere(phone, monkeypatch):
    assert ad._ntfy("t\nb", 5) is True
    assert "click" not in phone.calls[-1]["body"]
    monkeypatch.setenv("GITHUB_SERVER_URL", "https://github.com")
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo")
    monkeypatch.setenv("GITHUB_RUN_ID", "51006490474")
    assert ad._ntfy("t\nb", 5) is True
    assert phone.calls[-1]["body"]["click"] == "https://github.com/owner/repo/actions/runs/51006490474"
    monkeypatch.setenv("GITHUB_RUN_ID", "not-a-number")
    assert ad._ntfy("t\nb", 5) is True
    assert "click" not in phone.calls[-1]["body"]


def test_the_sender_reads_its_secrets_through_the_cleaner_only():
    """The general rule of tests/test_alert_credentials.py, for the new names:
    a pasted credential is read through _cred (config.clean_secret), never raw."""
    src = (ROOT / "scanner" / "broker" / "alert_dispatch.py").read_text(encoding="utf-8")
    body = src.split("def _cred", 1)[1]
    for name in ("NTFY_TOPIC", "NTFY_SERVER"):
        assert f'_cred("{name}"' in body
        assert not re.search(r"environ[^\n]*%s|getenv[^\n]*%s" % (name, name), src), f"{name} is read raw"
    # and nowhere else in the scanner or the scripts reads them at all
    readers = [str(p.relative_to(ROOT)) for base in ("scanner", "scripts")
               for p in sorted((ROOT / base).rglob("*.py"))
               if re.search(r"(environ|getenv|_cred)[^\n]*NTFY_", p.read_text(encoding="utf-8"))]
    assert readers == ["scanner/broker/alert_dispatch.py"]


def test_the_suite_cannot_reach_the_real_service(monkeypatch):
    """tests/conftest.py: a test that sets a topic and forgets to fake the
    transport is refused before any socket opens. (The socket is disabled
    here as well, so this test cannot publish even with the guard gone.)"""
    import socket

    def _no_socket(*a, **k):
        raise AssertionError("the guard let a request through to the network")
    monkeypatch.setattr(socket, "create_connection", _no_socket)
    monkeypatch.setenv("NTFY_TOPIC", TOPIC)
    for target in ("https://ntfy.sh/", "https://NTFY.sh/some-topic"):
        with pytest.raises(ConnectionError, match="ntfy disabled in tests"):
            urllib.request.urlopen(urllib.request.Request(target, data=b"{}"))
    assert ad._ntfy("t\nb", 5) is False


@pytest.fixture(scope="class")
def shell_exports():
    """NTFY_* exported by the shell that started pytest. Class scope, so it is
    set BEFORE conftest's function-scoped autouse fixture runs for the test."""
    names = ("NTFY_TOPIC", "NTFY_SERVER")
    before = {k: os.environ.get(k) for k in names}
    os.environ["NTFY_TOPIC"] = "left-in-the-shell"
    os.environ["NTFY_SERVER"] = "https://left-in-the-shell.test"
    yield
    for k, v in before.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


class TestATopicLeftInTheShell:
    """The channel has no mute: NTFY_TOPIC in the environment IS the switch.
    A developer shell (or a CI job) that exports it must not have pytest push
    to the owner's phone, so tests/conftest.py clears it for every test."""

    def test_it_never_reaches_a_test(self, shell_exports, no_wire, caplog):
        assert "NTFY_TOPIC" not in os.environ and "NTFY_SERVER" not in os.environ
        assert ad.ntfy_target() == ("", "", "")
        assert ad._ntfy("title\nbody", 5) is False and caplog.records == []
        assert wd.channel_problem("ntfy") == "secret(s) not set: NTFY_TOPIC"


# ── 2. the router (alert_router.smart_send -> deliver) ─────────────────────────

@pytest.fixture
def router(tmp_path, monkeypatch):
    from scanner.broker import alert_router as ar
    monkeypatch.setattr(ar, "STATE_FILE", tmp_path / "alert_state.json")
    return ar


def test_the_tables_name_the_phone_for_critical_and_its_all_clear_only():
    ch = config.ALERT_CHANNELS
    assert ch["CRITICAL"] == ["telegram", "email", "ntfy"]
    assert ch["CRITICAL_RECOVERY"] == ["ntfy"]
    assert ch["WARNING"] == ["telegram"] and ch["NOTICE"] == [] and ch["INFO"] == []
    assert set(ch) == {"CRITICAL", "WARNING", "INFO", "NOTICE", "CRITICAL_RECOVERY"}
    # a channel hears the all-clear down ONE route: this list or the WARNING tier
    assert not set(ch["CRITICAL_RECOVERY"]) & set(ch["WARNING"])
    assert set(ch["CRITICAL_RECOVERY"]) <= set(ch["CRITICAL"])
    assert "CRITICAL_RECOVERY" not in config.ALERT_SEVERITY.values(), "a route, not a severity"
    for name in set().union(*ch.values()):
        assert name in wd._CHANNEL_SECRETS, f"{name} is routed to but has no sender"


def test_a_critical_event_reaches_the_phone_loud_and_spends_its_window(router, phone, monkeypatch):
    monkeypatch.setattr(config, "ALERT_RATE_LIMITS", {"vivek_guard": 3600, "DEFAULT": 300})
    assert router.smart_send("vivek_guard", "ASX loss guard: daily limit hit",
                             "Session P&L -$4,812 against -$4,500. New entries are halted.") is True
    (call,) = phone.calls
    assert call["body"] == {"topic": TOPIC, "priority": 5,
                            "title": "\u26d4 [Vivek 5.0] ASX loss guard: daily limit hit",
                            "message": "Session P&L -$4,812 against -$4,500. New entries are halted."}
    assert router.should_send("vivek_guard", commit=False) is False, "a delivered push opens the window"


def test_nothing_below_critical_reaches_the_phone(router, phone):
    for event in ("anomaly", "trade_review", "stale_position", "scan_dry", "order_placed",
                  "an_event_nobody_registered"):
        assert router.smart_send(event, "not for the phone") is False
    assert phone.calls == []


def test_a_refused_push_is_nobody_told_and_the_next_try_is_not_suppressed(router, phone, monkeypatch, caplog):
    monkeypatch.setattr(config, "ALERT_RATE_LIMITS", {"vivek_guard": 3600, "DEFAULT": 300})
    phone.raises = urllib.error.HTTPError("https://ntfy.sh/", 429, "Too Many Requests", None, None)
    with caplog.at_level("WARNING"):
        assert router.smart_send("vivek_guard", "halted") is False
    refused, nobody = [r.getMessage() for r in caplog.records]
    assert refused == "ntfy alert failed: HTTP 429", "the reason, on the line above"
    assert nobody.startswith(
        "smart_send: NOBODY WAS TOLD  event=vivek_guard  severity=CRITICAL  wanted=telegram,email,ntfy  ")
    assert "NTFY_*" in nobody and "no push channel is live" not in nobody
    assert TOPIC not in caplog.text
    assert router.should_send("vivek_guard", commit=False) is True


# The router's line as it stood before the phone push (main at 2058c09d).
NOBODY_BEFORE = ("smart_send: NOBODY WAS TOLD  event={event}  severity={sev}  wanted={wanted}  "
                 "(no channel accepted - check the workflow's env block for TELEGRAM_* / GBS_SMTP_*; "
                 "no push channel is live since the 2026-08-27 Discord removal)")


@pytest.mark.parametrize("secret", [None, "", " \ufeff\n"])
def test_with_no_topic_the_router_is_what_it_was_to_the_byte(router, no_wire, monkeypatch, caplog, secret):
    """Nobody is told, loudly, and no window is spent: the pre-channel
    behaviour, down to the line an Actions log is searched for. A workflow
    exports a secret nobody has made as "", which is the case that runs every
    hour until the owner sets one."""
    if secret is not None:
        monkeypatch.setenv("NTFY_TOPIC", secret)
        monkeypatch.setenv("NTFY_SERVER", "")
    with caplog.at_level("DEBUG"):
        assert router.smart_send("vivek_guard", "halted") is False
        assert router.smart_send("anomaly", "a suspect mark") is False
        assert router.smart_send("trade_review", "a NOTICE has no channel") is False
    assert [(r.levelname, r.getMessage()) for r in caplog.records] == [
        ("WARNING", NOBODY_BEFORE.format(event="vivek_guard", sev="CRITICAL", wanted="telegram,email")),
        ("WARNING", NOBODY_BEFORE.format(event="anomaly", sev="WARNING", wanted="telegram")),
        ("DEBUG", "alert suppressed (no channel for its tier)  event=trade_review  title=a NOTICE has no channel")]
    assert not router.STATE_FILE.exists()


def test_with_the_phone_on_a_warning_nobody_took_does_not_claim_there_is_no_push(router, phone, caplog):
    """WARNINGs do not go to the phone. The line must not say "no push channel
    is live" beside a channel that is, nor list the phone as asked."""
    with caplog.at_level("WARNING"):
        assert router.smart_send("anomaly", "a suspect mark") is False
    (rec,) = caplog.records
    line = rec.getMessage()
    assert "severity=WARNING  wanted=telegram  (" in line and "takes CRITICAL only" in line
    assert "no push channel is live" not in line and phone.calls == []


def test_an_unusable_topic_is_named_by_the_router(router, no_wire, monkeypatch, caplog):
    """Set, but not usable, is a fault: the line names the phone, and the line
    above it says what is wrong without quoting the value."""
    monkeypatch.setenv("NTFY_TOPIC", "my secret topic")
    with caplog.at_level("WARNING"):
        assert router.smart_send("vivek_guard", "halted") is False
    why, nobody = [r.getMessage() for r in caplog.records]
    assert why.startswith("ntfy alert not sent: NTFY_TOPIC is not a usable topic name")
    assert "wanted=telegram,email,ntfy  " in nobody and "my secret topic" not in caplog.text


def test_the_untiered_send_path_never_pushes(phone, caplog):
    """alert_dispatch.send has no tier, no rate limit and no memory between
    runs: the kill switch calls it on EVERY check while a breach lasts, about
    twice an hour until the market's day ends. The phone hears a fired switch
    from the watchdog step of the same job instead, once."""
    with caplog.at_level("WARNING"):
        for event in ("kill_switch", "scan_error", "anomaly", "order_placed"):
            ad.send(event, "fired", "details")
    assert phone.calls == []
    assert caplog.text.count("alert NOT DELIVERED (no channel configured)") == 4
    assert ad.deliver("kill_switch", "fired") == [], "deliver's default channels are the original two"
    assert phone.calls == []


# ── 3. the watchdog (watchdog._dispatch, the `told` stamp, the red-run fallback) ─

def _f(key, sev="CRITICAL"):
    return {"key": key, "severity": sev, "msg": f"{key} is wrong"}


def _iso(hours_ago: float) -> str:
    return (NOW - dt.timedelta(hours=hours_ago)).isoformat(timespec="seconds")


class _Phone:
    """Stands in for alert_dispatch._ntfy: records (text, priority), answers `ok`."""

    def __init__(self):
        self.got, self.ok = [], True

    def __call__(self, text, priority=None):
        self.got.append((text, priority))
        return self.ok


@pytest.fixture
def run(monkeypatch, tmp_path):
    """Drive the real watchdog.run with the real _dispatch: the probes are
    replaced by a list of findings, the phone by a recorder. Returns
    go(findings, now=..., state=...) -> (result, saved state, alarm output)."""
    monkeypatch.delenv("KILL_SWITCH_RESULT", raising=False)
    monkeypatch.delenv("WATCHDOG_SITE_HEALTH", raising=False)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setenv("WATCHDOG_RAISE", "1")
    monkeypatch.setenv("WATCHDOG_HOST", "kill_switch")
    st, out = tmp_path / "state.json", tmp_path / "gh_output"
    monkeypatch.setenv("WATCHDOG_STATE", str(st))
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setattr(wd, "probe_runs", lambda fetch, n, notes=None: [])
    # nothing is read off this checkout: its book changes with every scan
    monkeypatch.setattr(wd, "probe_held_prices", lambda *a: [])
    monkeypatch.setattr(wd, "unanswered_unread", lambda root: set())
    phone = _Phone()
    monkeypatch.setattr(ad, "_ntfy", phone)

    def go(findings, now=NOW, state=None, dry_run=False):
        if state is not None:
            st.write_text(json.dumps(state), encoding="utf-8")
        out.write_text("", encoding="utf-8")
        monkeypatch.setattr(wd, "probe_content", lambda root, n: list(findings))
        res = wd.run(dry_run=dry_run, now=now)
        saved = json.loads(st.read_text(encoding="utf-8")) if st.exists() else {}
        return res, saved, out.read_text(encoding="utf-8")

    go.phone = phone
    return go


@pytest.fixture
def topic(monkeypatch):
    """NTFY_TOPIC set, so channel_problem reads the phone as configured."""
    monkeypatch.setenv("NTFY_TOPIC", TOPIC)


def test_dispatch_sends_each_route_to_the_phone_at_its_own_priority(monkeypatch):
    phone = _Phone()
    monkeypatch.setattr(ad, "_ntfy", phone)
    assert wd._dispatch("CRITICAL", "first") == ["ntfy"]
    assert wd._dispatch(wd._REMINDER, "again") == ["ntfy"], "a reminder goes down the CRITICAL tier's own channels"
    assert wd._dispatch("CRITICAL_RECOVERY", "clear") == ["ntfy"]
    assert wd._dispatch("WARNING", "not for the phone") == []
    assert wd._dispatch("NOTICE", "nor this") == [] and wd._dispatch("NO_SUCH_ROUTE", "x") == []
    assert phone.got == [("first", 5), ("again", 3), ("clear", 3)]
    assert wd._REMINDER == "CRITICAL_REMINDER" and wd._REMINDER not in config.ALERT_CHANNELS
    phone.ok = False
    assert wd._dispatch("CRITICAL", "refused") == []


def test_the_reason_the_phone_did_not_deliver_is_named(monkeypatch):
    assert wd.channel_problem("ntfy", {}) == "secret(s) not set: NTFY_TOPIC"
    assert wd.channel_problem("ntfy", {"NTFY_TOPIC": " \ufeff"}) == "secret(s) not set: NTFY_TOPIC"
    assert wd.channel_problem("ntfy", {"NTFY_TOPIC": TOPIC}) == ""
    assert wd.channel_problem("ntfy", {"NTFY_TOPIC": TOPIC, "NTFY_SERVER": f"https://{SERVER_HOST}"}) == ""
    bad = wd.channel_problem("ntfy", {"NTFY_TOPIC": "my topic"})
    assert bad.startswith("NTFY_TOPIC is not a usable topic name") and "my topic" not in bad
    plain = wd.channel_problem("ntfy", {"NTFY_TOPIC": TOPIC, "NTFY_SERVER": "http://plain.test"})
    assert "https://" in plain and TOPIC not in plain and "plain.test" not in plain
    assert wd._CHANNEL_SECRETS["ntfy"] == ("NTFY_TOPIC",), "NTFY_SERVER is optional"


def test_a_critical_reaches_the_phone_once_and_no_red_run_follows(run, topic, capsys):
    res, state, out = run([_f("book_stale"), _f("pm", "WARNING")])
    ((text, prio),) = run.phone.got
    assert prio == 5, "said for the first time: loud"
    assert text.splitlines()[0] == "\U0001F6A8 [Vivek 5.0] WATCHDOG CRITICAL - 1 problem(s)"
    assert "- book_stale is wrong" in text and "pm is wrong" not in text, "a WARNING never reaches the phone"
    assert res["sent"]["CRITICAL"] == ["ntfy"]
    assert state["book_stale"]["told"] == NOW.isoformat(timespec="seconds")
    assert "told" not in state["pm"]
    assert res["alarm"] == [] and out == "alarm=\n" and "raised" not in state["book_stale"], (
        "the phone carried it, so no failure email for the same thing")
    log = capsys.readouterr().out
    assert "(note) CRITICAL alert delivered via ntfy; NOT delivered: telegram (muted by" in log, (
        "a run page must not read NOT delivered under a push that arrived")
    assert TOPIC not in log
    # the next check, half an hour on: nothing more is said
    res, state2, out = run([_f("book_stale"), _f("pm", "WARNING")], now=NOW + dt.timedelta(minutes=32))
    assert len(run.phone.got) == 1 and res["alarm"] == [] and state2 == state


def test_a_refused_push_still_ends_as_a_red_run_and_is_tried_again_every_check(run, topic, capsys):
    """THE fallback. ntfy is a free public service whose limits are per caller
    address, and a runner's address is shared: the day it answers 429, a rule
    of "a channel is configured, so no red run" would tell nobody at all. The
    next check runs from another address, so the push is tried again there
    rather than at the six-hour reminder."""
    crit = [_f("book_stale")]
    run.phone.ok = False
    res, state, out = run(crit)
    assert len(run.phone.got) == 1 and res["sent"]["CRITICAL"] == []
    assert [a["key"] for a in res["alarm"]] == ["book_stale"] and out == "alarm=book_stale is wrong\n"
    assert state["book_stale"]["raised"] == NOW.isoformat(timespec="seconds") and "told" not in state["book_stale"]
    assert ("(note) CRITICAL alert NOT delivered: telegram (muted by config.TELEGRAM_ENABLED = False; secret(s) not "
            "set: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID), email (secret(s) not set: GBS_SMTP_HOST, GBS_SMTP_USER, "
            "GBS_SMTP_PASS, GBS_ALERT_TO), ntfy (configured, but the send failed - see the log)"
            ) in capsys.readouterr().out
    # the next two checks: tried again each time; one red run per episode, as ever
    for i in (1, 2):
        res, state, out = run(crit, now=NOW + dt.timedelta(minutes=30 * i))
        assert len(run.phone.got) == 1 + i and res["alarm"] == [] and out == "alarm=\n"
        assert res["alerted"] == [], "not a reminder slot: the run page is not annotated again"
        assert "::error" not in capsys.readouterr().out
    # the service answers: the phone hears it for the first time, so it is loud
    run.phone.ok = True
    landed = NOW + dt.timedelta(minutes=90)
    res, state, out = run(crit, now=landed)
    assert run.phone.got[-1][1] == 5 and res["sent"]["CRITICAL"] == ["ntfy"] and res["alarm"] == []
    assert state["book_stale"]["told"] == landed.isoformat(timespec="seconds")
    # told: nothing more until the reminder slot, and that one is ordinary
    run(crit, now=landed + dt.timedelta(minutes=30))
    assert len(run.phone.got) == 4
    run(crit, now=NOW + dt.timedelta(hours=config.WATCHDOG_RENOTIFY_HOURS, minutes=5))
    assert len(run.phone.got) == 5 and run.phone.got[-1][1] == 3


def test_only_the_host_that_remembers_tries_again_between_slots(run, topic, monkeypatch):
    """crypto_bot.yml's copy saves no state, so it could never learn that a
    push landed: given a channel, "until one takes it" would be every run for
    ever. The retry belongs to the raising host alone."""
    monkeypatch.delenv("WATCHDOG_RAISE")
    run.phone.ok = False
    run([_f("book_stale")])
    run([_f("book_stale")], now=NOW + dt.timedelta(minutes=30))
    assert len(run.phone.got) == 1, "its alert slot only, as before"
    run([_f("book_stale")], now=NOW + dt.timedelta(hours=config.WATCHDOG_RENOTIFY_HOURS, minutes=1))
    assert len(run.phone.got) == 2


def test_switching_the_phone_on_tells_it_what_is_already_open_once(run, topic):
    """Open for a day, long since a red run, never pushed: the first check
    after NTFY_TOPIC is set says so (it is the phone's first word of it, so
    loud), and it doubles as proof that the channel works."""
    state = {"book_stale": {"first": _iso(30), "last_alert": _iso(1), "raised": _iso(30)},
             "pm": {"first": _iso(30), "last_alert": _iso(1)}}
    res, saved, out = run([_f("book_stale"), _f("pm", "WARNING")], state=state)
    ((text, prio),) = run.phone.got
    assert prio == 5 and "book_stale is wrong" in text and "pm is wrong" not in text
    assert saved["book_stale"]["told"] == NOW.isoformat(timespec="seconds")
    assert saved["book_stale"]["raised"] == state["book_stale"]["raised"] and res["alarm"] == [] and out == "alarm=\n"
    assert res["alerted"] == [], "no reminder slot was due: nothing new on the run page"
    run([_f("book_stale"), _f("pm", "WARNING")], now=NOW + dt.timedelta(minutes=30))
    assert len(run.phone.got) == 1


def test_reminders_are_ordinary_and_a_new_problem_beside_one_is_loud(run, topic):
    run([_f("book_stale")])
    later = NOW + dt.timedelta(hours=config.WATCHDOG_RENOTIFY_HOURS + 0.5)
    run([_f("book_stale")], now=later)
    assert [p for _, p in run.phone.got] == [5, 3]
    assert "reminders every 6h" in run.phone.got[-1][0]
    # a second problem appears between reminders: only IT is sent, loud
    res, state, _ = run([_f("book_stale"), _f("scan_stale_asx")], now=later + dt.timedelta(hours=1))
    text, prio = run.phone.got[-1]
    assert prio == 5 and "scan_stale_asx is wrong" in text and "book_stale" not in text
    assert state["scan_stale_asx"]["told"] > state["book_stale"]["told"]


def test_the_all_clear_names_only_what_the_phone_was_told(run, topic):
    told = {"first": _iso(9), "last_alert": _iso(1), "told": _iso(9)}
    state = {"book_stale": dict(told),
             "loss_guard_asx": dict(told),
             "backup_stale": {"first": _iso(9), "last_alert": _iso(1), "raised": _iso(9)},   # emailed, never pushed
             "pm": {"first": _iso(9), "last_alert": _iso(1)}}                                # a WARNING
    res, saved, _ = run([], state=state)
    assert res["recovered"] == ["backup_stale", "book_stale", "loss_guard_asx", "pm"]
    ((text, prio),) = run.phone.got
    assert prio == 3
    assert text == ("\u2705 [Vivek 5.0] Watchdog: recovered\nbook_stale, loss_guard_asx\n(host: kill_switch)")
    assert res["sent"]["RECOVERY"] == ["ntfy"] and saved == {}
    # nothing the phone was told about recovers: it hears nothing
    run([], state={"pm": state["pm"], "backup_stale": state["backup_stale"]})
    assert len(run.phone.got) == 1


def test_a_finding_that_stays_open_for_weeks_is_pushed_weekly_not_six_hourly(run, topic):
    """The closure table (45 days of warning) and the GitHub key (30): four
    pushes a day for a month would get the channel muted. Once the phone has
    one, it is re-sent on the cadence its red run keeps."""
    key = "dispatch_token"
    assert config.WATCHDOG_ALARM_REPEAT_DAYS[key] == 7
    both = [_f(key), _f("book_stale")]
    run(both)
    assert len(run.phone.got) == 1 and key in run.phone.got[0][0]
    pushes = []
    for h in range(1, 7 * 24 + 2):                           # a check every hour for a week
        before = len(run.phone.got)
        res, state, _ = run(both, now=NOW + dt.timedelta(hours=h))
        assert res["alarm"] == [], "the phone has it: no red run, this week or next"
        pushes += [(h, key in t, "book_stale" in t, p) for t, p in run.phone.got[before:]]
    weekly = [(h, p) for h, has_key, _, p in pushes if has_key]
    assert weekly == [(7 * 24, 3)], f"the key is re-sent once, at seven days, at ordinary priority: {weekly}"
    six_hourly = [h for h, _, has_book, _ in pushes if has_book]
    assert len(six_hourly) == 7 * 4, "an ordinary CRITICAL keeps its 6-hourly reminder"
    assert state[key]["told"] == (NOW + dt.timedelta(days=7)).isoformat(timespec="seconds")


def test_a_weekly_push_that_is_refused_falls_back_to_the_weekly_red_run(run, topic):
    key = "holiday_table"
    run([_f(key)])
    week = NOW + dt.timedelta(days=7)
    run.phone.ok = False
    res, state, _ = run([_f(key)], now=week)
    assert [a["key"] for a in res["alarm"]] == [key], "a week on, the push refused: the email goes instead"
    assert state[key]["raised"] == week.isoformat(timespec="seconds")
    res, _, _ = run([_f(key)], now=week + dt.timedelta(hours=1))
    assert res["alarm"] == [], "one red run a week, however many checks retry the push"
    run.phone.ok = True
    res, state, _ = run([_f(key)], now=week + dt.timedelta(hours=2))
    assert res["alarm"] == [] and state[key]["told"] == (week + dt.timedelta(hours=2)).isoformat(timespec="seconds")
    res, _, _ = run([_f(key)], now=week + dt.timedelta(days=6))
    assert res["alarm"] == [] and len(run.phone.got) == 4


def test_what_is_pushed_is_what_was_always_alerted_until_something_is_told():
    """_critical_push with no `told` stamp anywhere is exactly the CRITICALs
    of to_alert, in order: the list the dispatch has always been given."""
    findings = [_f("kill_switch_asx"), _f("pm", "WARNING"), _f("holiday_table"), _f("book_stale"),
                _f("dispatch_token")]
    state = {"holiday_table": {"first": _iso(400), "last_alert": _iso(1), "raised": _iso(400)},
             "book_stale": {"first": _iso(9), "last_alert": _iso(7)}}
    _, to_alert, _ = wd.reconcile(state, findings, NOW)
    assert [f["key"] for f in to_alert] == ["kill_switch_asx", "pm", "book_stale", "dispatch_token"]
    assert wd._critical_push(findings, to_alert, state, NOW) == [f for f in to_alert if f["severity"] == "CRITICAL"]
    # told: the repeating one leaves the 6-hourly slot and waits for its week
    state["dispatch_token"] = {"first": _iso(30), "last_alert": _iso(7), "told": _iso(30)}
    _, to_alert, _ = wd.reconcile(state, findings, NOW)
    assert "dispatch_token" in [f["key"] for f in to_alert], "still annotated on the run page every 6h"
    assert [f["key"] for f in wd._critical_push(findings, to_alert, state, NOW)] == ["kill_switch_asx", "book_stale"]
    state["dispatch_token"]["told"] = _iso(7 * 24)
    assert [f["key"] for f in wd._critical_push(findings, to_alert, state, NOW)] == [
        "kill_switch_asx", "book_stale", "dispatch_token"]
    # where a channel is on (retry), anything nobody has taken yet goes on every check
    untold = {"holiday_table": {"first": _iso(400), "last_alert": _iso(1), "raised": _iso(400)},
              "book_stale": {"first": _iso(9), "last_alert": _iso(1)},
              "dispatch_token": {"first": _iso(30), "last_alert": _iso(1), "told": _iso(30)}}
    _, to_alert, _ = wd.reconcile(untold, findings, NOW)
    assert [f["key"] for f in to_alert] == ["kill_switch_asx", "pm"]
    assert [f["key"] for f in wd._critical_push(findings, to_alert, untold, NOW)] == ["kill_switch_asx"]
    assert [f["key"] for f in wd._critical_push(findings, to_alert, untold, NOW, retry=True)] == [
        "kill_switch_asx", "holiday_table", "book_stale"], "never a WARNING, never one already told"
    # a junk stamp or a junk entry never crashes the list (and a junk stamp repeats: fail loud)
    state["dispatch_token"]["told"] = "soon"
    assert "dispatch_token" in [f["key"] for f in wd._critical_push(findings, to_alert, state, NOW)]
    assert wd._told(None) == "" and wd._told("x") == "" and wd._told({"told": None}) == ""


def test_the_message_says_which_findings_repeat_weekly_only_where_a_channel_is_on(run, topic, monkeypatch):
    """The footer promises a reminder every 6h. For a finding the phone will
    hear weekly that is not true, so its own line says so; with no channel on
    the text is byte for byte what it always was."""
    items = [_f("dispatch_token"), _f("book_stale")]
    plain = wd._alert_text("CRITICAL", items, "kill_switch")
    assert plain == ("\U0001F6A8 [Vivek 5.0] WATCHDOG CRITICAL - 2 problem(s)\n- dispatch_token is wrong\n"
                     "- book_stale is wrong\n(host: kill_switch; reminders every 6h until resolved; "
                     "see OPERATIONS.md 'Watchdog alerts')")
    assert wd._paced(items, channel=False) == {} and wd._paced(items, channel=True) == {"dispatch_token": 7}
    assert wd._alert_text("CRITICAL", items, "kill_switch", paced={}) == plain
    run(items)
    assert run.phone.got[0][0] == plain.replace(
        "- dispatch_token is wrong", "- dispatch_token is wrong [this one repeats every 7 days, not every 6h]")
    # no channel: the dispatched text is the plain one
    monkeypatch.delenv("NTFY_TOPIC")
    said = []
    monkeypatch.setattr(wd, "_dispatch", lambda sev, text: said.append((sev, text)) or [])
    run(items, state={})
    assert said == [("CRITICAL", plain)]


def test_carried_is_a_push_that_still_stands():
    week = config.WATCHDOG_ALARM_REPEAT_DAYS["holiday_table"] * 24
    assert wd._carried("book_stale", {"told": _iso(900)}, NOW) is True, "an ordinary finding: once per episode"
    assert wd._carried("book_stale", {"raised": _iso(1)}, NOW) is False
    assert wd._carried("book_stale", {}, NOW) is False and wd._carried("book_stale", None, NOW) is False
    assert wd._carried("holiday_table", {"told": _iso(week - 1)}, NOW) is True
    assert wd._carried("holiday_table", {"told": _iso(week)}, NOW) is False, "a repeating one: for its week"
    assert wd._carried("holiday_table", {"told": "garbage"}, NOW) is False


@pytest.mark.parametrize("host, raises", [("kill_switch", "1"), ("crypto_bot", "")])
def test_with_no_topic_the_watchdog_is_what_it_was_to_the_byte(monkeypatch, tmp_path, capsys, host, raises):
    """The same eight days of checks under the shipped tables and under the
    tables as they were before the phone existed, on both hosts: every alert,
    alarm, recovery, byte of saved state, log line and run-page line is the
    same. (The REAL sender runs here: with no topic it makes no request. The
    topic is exported as "", as a workflow exports a secret nobody has made.)"""
    script = [(0, [_f("book_stale"), _f("pm", "WARNING"), _f("holiday_table")]),
              (1, [_f("book_stale"), _f("pm", "WARNING"), _f("holiday_table")]),
              (7, [_f("book_stale"), _f("pm", "WARNING"), _f("holiday_table"), _f("kill_switch_asx")]),
              (8 * 24, [_f("book_stale"), _f("holiday_table")]),
              (8 * 24 + 1, [_f("pm", "WARNING")]),
              (8 * 24 + 2, [])]
    old_tables = {"CRITICAL": ["telegram", "email"], "WARNING": ["telegram"], "INFO": [], "NOTICE": []}
    for k in ("KILL_SWITCH_RESULT", "WATCHDOG_SITE_HEALTH"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("WATCHDOG_RAISE", raises)
    monkeypatch.setenv("WATCHDOG_HOST", host)
    monkeypatch.setenv("NTFY_TOPIC", "")
    monkeypatch.setenv("NTFY_SERVER", "")
    monkeypatch.setattr(wd, "probe_runs", lambda fetch, n, notes=None: [])
    # nothing is read off this checkout: its book changes with every scan
    monkeypatch.setattr(wd, "probe_held_prices", lambda *a: [])
    monkeypatch.setattr(wd, "unanswered_unread", lambda root: set())
    monkeypatch.setattr(ad.urllib.request, "urlopen",
                        lambda *a, **k: pytest.fail("a request was made with no topic set"))

    def eight_days(name, tables):
        st, out, page = (tmp_path / f"{name}.{x}" for x in ("json", "out", "md"))
        seen = []
        with pytest.MonkeyPatch.context() as mp:
            mp.setenv("WATCHDOG_STATE", str(st))
            mp.setenv("GITHUB_OUTPUT", str(out))
            mp.setenv("GITHUB_STEP_SUMMARY", str(page))
            if tables is not None:
                mp.setattr(config, "ALERT_CHANNELS", tables)
            for hours, findings in script:
                out.write_text("", encoding="utf-8")
                page.write_text("", encoding="utf-8")
                mp.setattr(wd, "probe_content", lambda root, n, f=findings: list(f))
                capsys.readouterr()
                res = wd.run(now=NOW + dt.timedelta(hours=hours))
                said = capsys.readouterr()
                seen.append({"res": res, "state": st.read_text(encoding="utf-8"),
                             "alarm": out.read_text(encoding="utf-8"), "page": page.read_text(encoding="utf-8"),
                             "log": said.out, "err": said.err})
        return seen

    now_, then = eight_days("new", None), eight_days("old", old_tables)
    assert now_ == then
    assert "NTFY" not in repr(now_) and "ntfy" not in repr(now_) and "phone" not in repr(now_)
    # and the eight days are not vacuous: the notes, the red runs and the recoveries are all in there
    assert [r["log"].count("(note) CRITICAL alert NOT delivered: telegram (muted by") for r in now_] == [1, 0, 1, 1, 0, 0]
    assert [r["alarm"] for r in now_] == ([
        "alarm=book_stale is wrong | holiday_table is wrong\n", "alarm=\n", "alarm=kill_switch_asx is wrong\n",
        "alarm=holiday_table is wrong\n", "alarm=\n", "alarm=\n"] if raises else ["alarm=\n"] * 6)
    assert all("told" not in r["state"] for r in now_), "nothing is ever told with no channel"
    assert [sorted(r["res"]["sent"]) for r in now_] == [
        ["CRITICAL", "WARNING"], [], ["CRITICAL", "WARNING"], ["CRITICAL", "RECOVERY"], ["RECOVERY", "WARNING"],
        ["RECOVERY"]]
    assert all(v == [] for r in now_ for v in r["res"]["sent"].values())


def test_a_host_without_the_topic_does_not_report_the_phone_as_a_fault(run, monkeypatch, capsys):
    """crypto_bot.yml's watchdog step is never given NTFY_TOPIC, on purpose, so
    with the phone switched on its run page must not say the secret is missing.
    A topic that IS exported but cannot be used is a fault, and is named."""
    run.phone.ok = False
    run([_f("book_stale")])
    assert "ntfy" not in capsys.readouterr().out
    monkeypatch.setenv("NTFY_TOPIC", "my topic")
    run([_f("book_stale")], state={})
    log = capsys.readouterr().out
    assert "ntfy (NTFY_TOPIC is not a usable topic name" in log and "my topic" not in log


def test_the_self_test_proves_both_phone_routes(monkeypatch, no_wire, capsys):
    monkeypatch.setenv("WATCHDOG_HOST", "self-test")
    # with no topic every route says why, by name (and the real sender makes no request):
    # OPERATIONS.md's owner step tells him to read the words beside "ntfy" when nothing arrived
    wd.test_alert()
    out = capsys.readouterr().out
    assert "test-alert CRITICAL_RECOVERY: sent via NONE - NOT delivered: ntfy (secret(s) not set: NTFY_TOPIC)" in out
    assert out.count("ntfy (secret(s) not set: NTFY_TOPIC)") == 2
    assert [ln.split(":")[1].strip() for ln in out.splitlines() if "test-alert" in ln] == [
        "test-alert WARNING", "test-alert CRITICAL", "test-alert CRITICAL_RECOVERY"]
    # switched on: two notifications, the loud route then the all-clear route
    phone = _Phone()
    monkeypatch.setattr(ad, "_ntfy", phone)
    wd.test_alert()
    out = capsys.readouterr().out
    assert ("watchdog: test-alert CRITICAL: sent via ntfy - NOT delivered: telegram (muted by "
            "config.TELEGRAM_ENABLED = False") in out
    assert "watchdog: test-alert CRITICAL_RECOVERY: sent via ntfy\n" in out
    assert "watchdog: test-alert WARNING: sent via NONE" in out
    assert [p for _, p in phone.got] == [5, 3]
    assert all("TEST ALERT (host: self-test)" in t for t, _ in phone.got)


def test_a_dry_run_pushes_nothing(run, topic):
    res, state, _ = run([_f("book_stale")], dry_run=True)
    assert run.phone.got == [] and state == {} and res["alarm"] == []


# ── 4. the workflows ───────────────────────────────────────────────────────────

NTFY_ENV = {"NTFY_TOPIC": "${{ secrets.NTFY_TOPIC }}", "NTFY_SERVER": "${{ secrets.NTFY_SERVER }}"}
SMTP = "GBS_SMTP_HOST"


def _alert_steps():
    """(workflow, job, step name, env) for every step that exports an alert secret."""
    out = []
    for wf in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        jobs = yaml.safe_load(wf.read_text(encoding="utf-8"))["jobs"]
        for job_name, job in jobs.items():
            for step in job.get("steps") or []:
                env = step.get("env") or {}
                if SMTP in env or any(k.startswith("NTFY_") for k in env):
                    out.append((wf.name, job_name, step.get("name"), env))
    return out


def test_the_phone_secrets_go_to_exactly_the_steps_that_push():
    """Four steps can push: the two scans (the loss guard's own alert goes by
    tier), the kill switch's watchdog (every finding) and the self-test."""
    pushing = {(wf, job, name) for wf, job, name, env in _alert_steps() if any(k.startswith("NTFY_") for k in env)}
    assert pushing == {
        ("scan.yml", "scan", "Run market scans (small markets first, then ASX uncontended)"),
        ("crypto_bot.yml", "crypto", "Run crypto scan + paper bot"),
        ("kill_switch.yml", "check", "Freshness watchdog"),
        ("test_alerts.yml", "self-test", "Send test alert through every configured channel"),
    }
    for wf, job, name, env in _alert_steps():
        got = {k: v for k, v in env.items() if k.startswith("NTFY_")}
        assert got in ({}, NTFY_ENV), f"{wf} / {name}: both names, each straight from its secret: {got}"


def test_one_host_pushes_watchdog_findings():
    """crypto_bot.yml's copy of the watchdog saves no memory (kill_switch.yml
    is the state's one writer), so it cannot know what it has sent: given the
    topic, every alert, reminder and all-clear it saw first would reach the
    phone twice, minutes apart. And the kill-switch CHECK step alerts through
    the untiered send(), which would push on every check of a lasting breach."""
    by_step = {(wf, name): env for wf, _, name, env in _alert_steps()}
    for quiet in (("crypto_bot.yml", "Freshness watchdog"), ("kill_switch.yml", "Run kill-switch check")):
        assert SMTP in by_step[quiet], "found the step"
        assert not any(k.startswith("NTFY_") for k in by_step[quiet]), f"{quiet} must not push"
    pusher = by_step[("kill_switch.yml", "Freshness watchdog")]
    assert pusher["WATCHDOG_RAISE"] == "1", "the host that pushes is the host that remembers and raises"
    crypto = by_step[("crypto_bot.yml", "Freshness watchdog")]
    assert "WATCHDOG_RAISE" not in crypto


def test_the_topic_never_meets_a_shell():
    """A secret reaches a step through env only, never interpolated into a
    run: block (where it would be in the script GitHub prints) or a `with:`."""
    for wf in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        text = wf.read_text(encoding="utf-8")
        uses = [ln.strip() for ln in text.splitlines() if "NTFY_" in ln and not ln.lstrip().startswith("#")]
        for ln in uses:
            assert re.fullmatch(r"NTFY_(TOPIC|SERVER):\s+\$\{\{ secrets\.NTFY_(TOPIC|SERVER) \}\}", ln), f"{wf.name}: {ln}"
            assert ln.split(":")[0] == re.search(r"secrets\.(\w+)", ln).group(1), f"{wf.name}: crossed names: {ln}"
        doc = yaml.safe_load(text)
        for job in doc["jobs"].values():
            for step in job.get("steps") or []:
                assert "NTFY" not in str(step.get("run") or "") and "NTFY" not in str(step.get("with") or "")


def test_the_self_test_workflow_can_prove_the_phone():
    doc = yaml.safe_load((ROOT / ".github" / "workflows" / "test_alerts.yml").read_text(encoding="utf-8"))
    (step,) = [s for s in doc["jobs"]["self-test"]["steps"] if "env" in s]
    assert {k: v for k, v in step["env"].items() if k.startswith("NTFY_")} == NTFY_ENV
    assert "python -m scanner.watchdog --test-alert" in step["run"]
    assert set(doc[True]) == {"workflow_dispatch"}, "it sends real messages: never on a schedule"
