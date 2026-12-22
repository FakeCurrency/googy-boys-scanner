"""Shared pytest fixtures for the scanner test-suite.

Keeps the repo root on sys.path (so `import scanner...` works when pytest is
invoked from anywhere), keeps every test OFF the network and off the repo's
live caches (the autouse fixtures below), and provides small factory fixtures
for the journal P&L and kill-switch tests.
"""

import datetime as dt
import pathlib
import sys
import types
import urllib.parse
import urllib.request

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scanner import config as _config  # noqa: E402
from scanner import data as _data  # noqa: E402
from scanner import sectorcache as _sectorcache  # noqa: E402


# -- a test session leaves journal/ byte-clean: a hard check (NEXT100 #10) ------
#
# journal/ is the live bot book and the alert state. CLAUDE.md rule 1 reads a
# diff there after a test run as a REAL change (a scan wrote it), so a test that
# leaked into the live files would be committed as truth by the next session.
# Per-test redirects (test_vivek_run._enable, the STATE_FILE monkeypatches) and
# the autouse cache fixtures below point writers at tmp_path; this is the
# net under them. The session's CONTROLLER (a plain run, or xdist's controller
# -- never a worker, which would see its siblings' writes mid-run) hashes every
# file under journal/ at session start and again at session finish, after every
# worker is done. Any file changed, added or removed fails the session (exit 1)
# and names the files. It only reports: the files are left exactly as the
# session left them.

JOURNAL_DIR = ROOT / "journal"
_JOURNAL_AT_START = pytest.StashKey[dict]()


def _journal_digest() -> dict:
    """{repo-relative path: sha256} for every file under journal/."""
    import hashlib  # local: keeps this section one self-contained block
    out = {}
    if JOURNAL_DIR.is_dir():
        for p in sorted(JOURNAL_DIR.rglob("*")):
            if p.is_file():
                try:
                    out[p.relative_to(ROOT).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
                except OSError as e:
                    out[p.relative_to(ROOT).as_posix()] = f"unreadable: {type(e).__name__}"
    return out


def _journal_changes(before: dict, after: dict) -> list:
    """['changed  journal/x.json', 'added    journal/y.json', ...], sorted by path."""
    lines = []
    for path in sorted(before.keys() | after.keys()):
        if path not in after:
            lines.append(f"removed  {path}")
        elif path not in before:
            lines.append(f"added    {path}")
        elif before[path] != after[path]:
            lines.append(f"changed  {path}")
    return lines


def _is_xdist_worker(config) -> bool:
    return hasattr(config, "workerinput")


@pytest.hookimpl(tryfirst=True)
def pytest_sessionstart(session):
    if not _is_xdist_worker(session.config):
        session.config.stash[_JOURNAL_AT_START] = _journal_digest()


def pytest_sessionfinish(session, exitstatus):
    config = session.config
    if _is_xdist_worker(config) or _JOURNAL_AT_START not in config.stash:
        return
    changes = _journal_changes(config.stash[_JOURNAL_AT_START], _journal_digest())
    if not changes:
        return
    lines = [f"This test session changed {len(changes)} file(s) under journal/, the live bot "
             "book and alert state (CLAUDE.md rule 1):"]
    lines += [f"  {c}" for c in changes]
    lines += ["A test wrote the real journal: point it at tmp_path, as the autouse fixtures in "
              "tests/conftest.py do for the frame and sector caches.",
              "The files are left as the session left them. Read `git diff -- journal/` before "
              "restoring anything: if a real scan or a git pull ran in this checkout during the "
              "session, the change is real."]
    if session.exitstatus in (pytest.ExitCode.OK, pytest.ExitCode.NO_TESTS_COLLECTED):
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
        lines.append("Session exit status set to 1 (failed), whatever the tests above said.")
    tr = config.pluginmanager.get_plugin("terminalreporter")
    if tr is not None:
        tr.write_line("")                  # off the end of the progress dots
        tr.write_sep("=", "journal/ is NOT byte-clean after this test session", red=True, bold=True)
        for line in lines:
            tr.write_line(line, red=True)
    else:
        sys.stderr.write("journal/ is NOT byte-clean after this test session\n"
                         + "\n".join(lines) + "\n")


@pytest.fixture(autouse=True)
def _isolated_frame_cache(tmp_path, monkeypatch):
    """Every test gets its own empty last-good frame cache (2026-09-05).

    the since-removed turtle runner routed its download through
    `data.merge_with_cache`, the same last-good cache the VIVEK scan uses.
    Without this redirect a test that hands the runner full frames would SAVE
    them to the repo's real `.cache/frames`, and the next test expecting a
    gutted download to trip the coverage floor would find that download
    quietly refilled from the previous test's cache -- order-dependent
    results, and pytest writing the developer's live cache as a side effect.
    Tests that need a warm cache seed their own via `data.save_frame_cache`.
    """
    monkeypatch.setattr(_data, "_CACHE_DIR", tmp_path / "frames")


@pytest.fixture(autouse=True)
def _no_carried_skip_record():
    """vivek_run.LAST_SKIPS is per-PROCESS state (2026-11-03): the last
    in-session run's "not taken" record, which run.bot_rules_payload() merges
    into bot_rules.json. A test that drives run_market leaves it behind, and
    the next test in the same xdist worker that compares a published payload
    with a fresh subprocess's (test_resize_book_workflow) then sees a record
    the subprocess never had. Every test starts and ends with it empty.
    vivek_run.LAST_FAIL_OPEN (2026-12-22, bot_rules.json `fail_open`) is the
    same kind of state, merged the same way, so it is emptied with it."""
    from scanner.broker import vivek_run
    vivek_run.LAST_SKIPS.clear()
    vivek_run.LAST_FAIL_OPEN.clear()
    yield
    vivek_run.LAST_SKIPS.clear()
    vivek_run.LAST_FAIL_OPEN.clear()


@pytest.fixture(autouse=True)
def _no_exchange_network(monkeypatch):
    """No test may reach a real exchange (2026-09-28). The shipped default is
    config.CRYPTO_DATA_SOURCE = "exchange", so without this every crypto path
    under test would try Binance/Bybit/Coinbase for real -- slow, flaky, and
    live network from CI. Every venue refuses instead; data.fetch() then falls
    back to `download`, which the tests already stub, so they read exactly
    as before. A test that exercises the exchange path installs its own fake
    `_get_json` (tests/test_exchange_data.py), which replaces this one."""
    from scanner import exchange_data as _ex

    def _refuse(url, timeout):
        raise _ex.SourceDead("network disabled in tests")

    monkeypatch.setattr(_ex, "_get_json", _refuse)


class YahooRefused(ConnectionError):
    """What every Yahoo call raises under test (see `_no_yahoo`)."""


def _is_yahoo(url) -> bool:
    url = getattr(url, "full_url", url)          # a urllib Request or a str
    host = (urllib.parse.urlsplit(str(url)).hostname or "").lower()
    return host == "yahoo.com" or host.endswith(".yahoo.com")


@pytest.fixture(autouse=True)
def _no_yahoo(monkeypatch):
    """No test may reach Yahoo either (REFINE200, 2026-10-14) -- the twin of
    `_no_exchange_network`. Eleven tests used to call Yahoo for real on every
    run: scan_vivek_market always attaches the 4H plans (VIVEK_H4_PLANS), which
    download 1h bars for every result row, and run_market refetches an
    off-universe held name. With no network each one sat out data._fetch_batch's
    full back-off (DATA_RETRIES x DATA_BACKOFF, ~19s) -- 3.7 minutes of sleep a
    run -- and in CI, where the network is real, the pass rate and the runtime
    hung on how hard Yahoo was throttling GitHub's IPs that day.

    Every yfinance entry point refuses instead: `yf.download`, and the
    YfData.get/post choke point that Ticker.history / .calendar / .get_info and
    marketcaps' bulk quote all go through; plain urllib/requests calls to a
    *.yahoo.com host refuse too. DATA_BACKOFF is zeroed so the "degrades, never
    fails" path runs at once; the retry COUNT and the long cooldowns are left
    alone (tests/test_data_download.py asserts on them, with its own fakes).
    A test that exercises a download installs its own `data.yf.download` (or
    YfData) fake, which replaces this one, exactly like the exchange refusal."""
    import requests
    import yfinance as yf
    from yfinance.data import YfData

    def _refuse(*a, **k):
        raise YahooRefused("Yahoo disabled in tests")

    monkeypatch.setattr(yf, "download", _refuse)
    monkeypatch.setattr(YfData, "get", _refuse)
    monkeypatch.setattr(YfData, "post", _refuse)
    monkeypatch.setattr(_config, "DATA_BACKOFF", [0.0])

    real_urlopen = urllib.request.urlopen

    def _urlopen(url, *a, **k):
        if _is_yahoo(url):
            raise YahooRefused("Yahoo disabled in tests")
        return real_urlopen(url, *a, **k)

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)

    real_request = requests.sessions.Session.request

    def _request(self, method, url, *a, **k):
        if _is_yahoo(url):
            raise YahooRefused("Yahoo disabled in tests")
        return real_request(self, method, url, *a, **k)

    monkeypatch.setattr(requests.sessions.Session, "request", _request)


@pytest.fixture(autouse=True)
def _isolated_sector_cache(tmp_path, monkeypatch):
    """The sector cache is a SIGNAL PATH (data/sector_map.json feeds decide()'s
    per-sector cap), rewritten by every scan. Tests used to read the live file:
    39 of them merged whatever sectors the last scan had cached into their rows,
    so a scan commit could move a unit test. Every test now starts from an
    EMPTY cache in tmp_path (a missing file = an empty cache, sectorcache's own
    rule) and its writes land there too. A test that needs entries writes them
    via sectorcache.save / to sectorcache.CACHE_FILE, or patches the module
    itself, as before."""
    monkeypatch.setattr(_sectorcache, "CACHE_FILE", tmp_path / "sector_map.json")
    monkeypatch.setattr(_sectorcache, "PUBLIC_FILE",
                        tmp_path / "public_sector_map.json")


@pytest.fixture(autouse=True)
def _no_carried_no_bar_note():
    """vivek_run.LAST_NO_BAR is per-PROCESS state too (2026-12-22): the note a
    run leaves when it skipped for want of the day's price bar, which
    scanner.run prints on its bot line. A test whose last run skipped would
    leave it for the next test in the same xdist worker that drives
    scanner.run.main() with run_market stubbed out, and that test's bot line
    would grow a sentence. Every test starts and ends with it empty."""
    from scanner.broker import vivek_run
    vivek_run.LAST_NO_BAR.clear()
    yield
    vivek_run.LAST_NO_BAR.clear()


@pytest.fixture
def freeze_now(monkeypatch):
    """Pin ``<module>.dt.datetime.now(tz)`` to one aware instant, for ONE module.

    For modules that ``import datetime as dt`` and read the clock as
    ``dt.datetime.now(tz)``. The module gets its own ``dt`` whose ``datetime``
    answers ``now`` with the instant in the asked-for zone; every other
    attribute is the real one, and nothing outside that module moves.
    """
    def _freeze(module, instant):
        class _Frozen(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return instant.astimezone(tz)
        shim = types.SimpleNamespace(**{k: getattr(dt, k) for k in dir(dt)
                                        if not k.startswith("__")})
        shim.datetime = _Frozen
        monkeypatch.setattr(module, "dt", shim)
    return _freeze


@pytest.fixture
def make_journal():
    """Factory for a {"open": [...], "closed": [...]} journal dict."""
    def _factory(open_=None, closed=None):
        return {"open": list(open_ or []), "closed": list(closed or [])}
    return _factory


@pytest.fixture
def closed_trade():
    """Factory for a closed-trade record (the shape summarize() reads)."""
    from scanner.scalp_journal import _session_day

    def _factory(pnl=100.0, r=1.0, **kw):
        rec = {
            "symbol": "BTCUSDT",
            "direction": "long",
            "pnl": pnl,
            "r": r,
            "session_day": _session_day(),
            "opened_ts": "2026-06-27T00:00:00Z",
            "market_regime": "trending",
        }
        rec.update(kw)
        return rec
    return _factory


@pytest.fixture
def stub_alerts(monkeypatch):
    """Silence outbound alert side-effects so the kill-switch tests stay hermetic."""
    import scanner.broker.alert_dispatch as ad
    monkeypatch.setattr(ad, "send", lambda *a, **k: None, raising=False)
    try:
        import scanner.broker.alert_router as ar
        monkeypatch.setattr(ar, "smart_send", lambda *a, **k: None, raising=False)
    except Exception:
        pass
    return True


@pytest.fixture(autouse=True)
def _no_live_alert_channels(monkeypatch):
    """No test may deliver a real alert (REFINE200 #127, 2026-10-14). Telegram
    sends whenever its secrets are set and config.TELEGRAM_ENABLED is on, so a
    developer shell that exports them (with the mute lifted) would have pytest
    ping the owner's phone. Tests that exercise a channel set their own fake values.
    The ntfy phone push (2026-12-22) has no mute at all: NTFY_TOPIC in the
    environment IS the switch, so it is cleared here too, with NTFY_SERVER.
    And a test that sets a topic but forgets to fake the transport must not
    publish to the real service either: urlopen refuses the default ntfy host
    outright (a test's own urlopen fake replaces this one, as with Yahoo)."""
    for name in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "GBS_SMTP_HOST",
                 "GBS_SMTP_USER", "GBS_SMTP_PASS", "GBS_ALERT_TO",
                 "NTFY_TOPIC", "NTFY_SERVER"):
        monkeypatch.delenv(name, raising=False)

    ntfy_host = urllib.parse.urlsplit(_config.NTFY_DEFAULT_SERVER).hostname
    real_urlopen = urllib.request.urlopen

    def _urlopen(url, *a, **k):
        host = urllib.parse.urlsplit(str(getattr(url, "full_url", url))).hostname or ""
        if host.lower() == ntfy_host:
            raise ConnectionError("ntfy disabled in tests")
        return real_urlopen(url, *a, **k)

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
