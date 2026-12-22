"""chart_parity.yml and its probe: the pins (finding #54, 2026-12-22).

The nightly workflow runs scripts/chart_parity_probe.js against the live
site. What the probe COMPUTES is tested offline by
test/chart_engine_parity.test.js; what is pinned here is the shape that keeps
it harmless and honest:

  * it reads and never writes: read-only token, no secrets, no git, no
    Python, GET-only against two kinds of URL, and none of the endpoints that
    start or change something is so much as named in the script;
  * it is warning-only through ONE constant, and the workflow adds no second
    way to go red or to stay green;
  * a manual run's inputs reach the script as environment, never as code;
  * the numbers the probe borrows from the engine are the engine's (the site
    address, the markets, the hourly pull, the published rounding).
"""
from __future__ import annotations

import inspect
import math
import pathlib
import re

import yaml

from scanner import config, vivek

ROOT = pathlib.Path(__file__).resolve().parents[1]
WF_PATH = ROOT / ".github" / "workflows" / "chart_parity.yml"
WF = WF_PATH.read_text(encoding="utf-8")
DOC = yaml.safe_load(WF)
ON = DOC.get("on") or DOC[True]            # PyYAML reads a bare `on:` key as True
PROBE = (ROOT / "scripts" / "chart_parity_probe.js").read_text(encoding="utf-8")
CODE = "\n".join(l for l in WF.splitlines() if not l.lstrip().startswith("#"))


def _const(name: str) -> str:
    """The right-hand side of the probe's one `const NAME = ...;` line."""
    hits = re.findall(rf"^const {name} = (.+?);(?:\s*//.*)?$", PROBE, flags=re.M)
    assert len(hits) == 1, f"{name} is declared {len(hits)} times in the probe"
    return hits[0]


def test_it_runs_nightly_after_the_us_close_and_by_hand():
    assert set(ON) == {"schedule", "workflow_dispatch"}, (
        "a push or workflow_run trigger would run a live probe on every scan commit")
    assert [c["cron"] for c in ON["schedule"]] == ["47 22 * * *"]
    # 22:47 UTC sits after the NASDAQ scan window closes in winter and summer
    # and before the ASX opens in either, so both stock files are closing scans.
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo
    for month in (1, 7):
        at = datetime(2027, month, 14, 22, 47, tzinfo=timezone.utc)
        ny = at.astimezone(ZoneInfo(config.MARKETS["nasdaq"].timezone))
        syd = at.astimezone(ZoneInfo(config.MARKETS["asx"].timezone))
        _tz, _start, end = config.MARKET_SCAN_WINDOWS["nasdaq"]
        assert ny.hour * 60 + ny.minute > end, f"month {month}: {ny} is inside the NASDAQ scan window"
        oh, om, _ch, _cm = config.VIVEK_JOURNAL_SESSION["asx"]
        assert (syd.hour, syd.minute) < (oh, om), f"month {month}: {syd} is after the ASX open"


def test_it_reads_and_never_writes():
    assert DOC["permissions"] == {"contents": "read"}
    for name, job in DOC["jobs"].items():
        assert "permissions" not in job, f"job {name} widens the workflow's read-only token"
    for banned in ("git ", "assert_staged", "gh ", "curl ", "python", "pip ", "npm ", "npx "):
        assert banned not in CODE, f"a read-only probe's workflow must not contain {banned!r}"


def test_it_holds_no_secret():
    assert "secrets." not in WF, "the probe reads public files; it needs no secret"
    assert "GITHUB_TOKEN" not in WF and "GH_TOKEN" not in WF


def test_it_is_outside_the_book_writers_mutex_and_cannot_queue_on_itself():
    assert DOC["concurrency"] == {"group": "chart-parity", "cancel-in-progress": False}
    for job in DOC["jobs"].values():
        assert "concurrency" not in job


def test_one_bounded_job_on_first_party_actions_only():
    assert list(DOC["jobs"]) == ["probe"]
    job = DOC["jobs"]["probe"]
    assert 0 < job["timeout-minutes"] <= 15
    # The probe ends itself first: a job killed at this limit would be a red
    # run from a warning-only probe. Its budget plus what is in hand when it is
    # spent (tested in the JS suite to end inside eleven minutes) leaves the
    # limit clear.
    budget_ms = math.prod(int(x) for x in _const("RUN_BUDGET_MS").split("*"))
    assert budget_ms == 6 * 60 * 1000
    assert job["timeout-minutes"] * 60 * 1000 >= budget_ms + 6 * 60 * 1000
    uses = [s["uses"] for s in job["steps"] if "uses" in s]
    assert uses == ["actions/checkout@v5", "actions/setup-node@v5"]
    runs = [s for s in job["steps"] if "run" in s]
    assert len(runs) == 1, "one step runs the probe; a second would be a second verdict"
    assert runs[0]["run"].strip() == "node scripts/chart_parity_probe.js"
    assert "continue-on-error" not in WF, (
        "the probe's own FAIL_ON_MISMATCH decides the colour; nothing here may overrule it")
    assert not any("if" in s for s in job["steps"]) and "if" not in job


def test_a_manual_runs_inputs_arrive_as_environment_never_as_code():
    inputs = ON["workflow_dispatch"]["inputs"]
    assert set(inputs) == {"rows", "symbols", "seed"}
    assert all(i.get("required") is False and i.get("default") == "" for i in inputs.values())
    step = [s for s in DOC["jobs"]["probe"]["steps"] if "run" in s][0]
    assert step["env"] == {"PROBE_ROWS": "${{ inputs.rows }}",
                           "PROBE_SYMBOLS": "${{ inputs.symbols }}",
                           "PROBE_SEED": "${{ inputs.seed }}"}
    assert "${{" not in step["run"], "an input interpolated into the script is a shell injection"
    # Every expression in the file is one of those three env lines.
    assert sorted(re.findall(r"\$\{\{\s*([^}]+?)\s*\}\}", WF)) == ["inputs.rows", "inputs.seed", "inputs.symbols"]
    # ... and the probe reads exactly those names from the environment.
    assert sorted(set(re.findall(r'"(PROBE_[A-Z]+)"', PROBE))) == ["PROBE_ROWS", "PROBE_SEED", "PROBE_SYMBOLS"]
    assert set(re.findall(r"env\.([A-Z_]+)", PROBE)) == {"GITHUB_STEP_SUMMARY"}


def test_the_probe_is_warning_only_through_one_constant():
    assert _const("FAIL_ON_MISMATCH") == "false", (
        "flipping the probe to red is a deliberate edit: change this pin with it")
    # The constant is what the exit code reads, in both places a run can end.
    # On: 1 for a mismatch, 2 for a run that compared nothing (a check that
    # checked nothing is not a pass) or that crashed.
    assert "failOnMismatch = FAIL_ON_MISMATCH) => (!failOnMismatch ? 0" in PROBE
    assert ": report.counts.mismatch > 0 ? 1 : report.counts.ok > 0 ? 0 : 2);" in PROBE
    assert "return FAIL_ON_MISMATCH ? 2 : 0;" in PROBE
    assert PROBE.count("process.exit") == 1 and "process.exitCode = code" in PROBE
    assert "::error" not in PROBE, "an error annotation on a green run reads as a failure"
    # Five things it can say, each a warning: a mismatch, a run that compared
    # nothing, a MARKET that compared nothing, a probe that did not run, a
    # summary it could not write.
    assert PROBE.count("::warning title=") == 5
    # The words the probe's last line can open with, all explained in the
    # workflow's header, which is where a reader of a green run looks first.
    for word in ("OK", "PARTIAL", "MISMATCH", "NOTHING COMPARED", "PROBE FAILED"):
        assert f'"{word}"' in PROBE or f"`{word} (" in PROBE or f"CHART PARITY: {word} (" in PROBE, word
        assert f"#   CHART PARITY: {word} " in WF, f"{word} is not explained in chart_parity.yml"


def test_the_probe_can_only_get_published_files_and_prices():
    # The allowlist itself (its behaviour is tested in the JS suite).
    assert _const("DATA_PATH") == r"/^\/data\/[a-z0-9_]+\.json$/"
    assert 'u.pathname === "/api/price"' in PROBE
    assert PROBE.count('method: "GET"') == 1 and "POST" not in PROBE
    # Not one endpoint that starts or changes something is even named.
    for path in ("/api/heartbeat", "/api/scan", "/api/close", "/api/morning_plays", "/api/health", "/api/quote"):
        assert path not in PROBE, f"the probe names {path}"
    # No exchange and no Yahoo host: history comes through the site's own proxy.
    hosts = set(re.findall(r"https?://([A-Za-z0-9.\-]+)", PROBE))
    assert hosts == {"googy-boys-scanner.pages.dev", "..."}, hosts
    assert not re.search(r"binance\.(com|vision)|coinbase|bybit|finance\.yahoo|coingecko", PROBE, flags=re.I)
    assert "require(" in PROBE and set(re.findall(r'require\("([^"]+)"\)', PROBE)) == {"fs", "path"}, (
        "the probe runs on a bare runner: Node's own modules only")
    assert "writeFileSync" in PROBE and PROBE.count("writeFileSync") == 1, "only --json writes a file"


def test_the_probes_numbers_are_the_engines():
    assert _const("DEFAULT_BASE") == f'"{config.SITE_URL}"'
    assert _const("MARKETS") == str(sorted(config.MARKETS, key=["asx", "nasdaq", "crypto"].index)).replace("'", '"')
    assert set(config.MARKETS) == {"asx", "nasdaq", "crypto"}, "a new market needs a place in the probe"
    # The hourly pull the engine builds its 4H plans from is the chart's.
    assert f'hourly: ["{config.VIVEK_H4_PERIOD}", "{config.VIVEK_H4_INTERVAL}"]' in PROBE
    # The window a level is averaged over. A plan on fewer bars than this was
    # measured on every bar the scan had (test_chart_engine_parity.py ties each
    # recorded window to a real plan's), which is what lets the probe tell a
    # short history from a cut-down one.
    assert int(_const("FULL_WINDOW")) == config.VIVEK_SMA
    # A level is published rounded to this many decimals, and so is the close
    # the scan read last (the probe's rounding allowance rests on both).
    decimals = int(_const("PUBLISHED_DECIMALS"))
    assert f'"level": round(level, {decimals})' in inspect.getsource(vivek.build_tf_plan)
    scan_src = (ROOT / "scanner" / "scan.py").read_text(encoding="utf-8")
    assert 'close = sig["close"]' in scan_src and f'"price": round(close, {decimals}),' in scan_src
    # The scan's own clock decides which bar was forming; the probe reads it
    # from the two fields the scan publishes.
    assert '"generated_at": now.isoformat(timespec="seconds")' in scan_src
    assert "data_age_days" in scan_src and "row.data_age_days" in PROBE
    assert config.VIVEK_DROP_FORMING_BAR is True, (
        "the probe's scanAsOf assumes the scan drops a forming daily bar")


def test_the_tolerance_is_small_and_the_run_is_bounded():
    assert 0 < float(_const("TOLERANCE_PCT")) <= 0.1
    assert int(_const("ROWS_PER_MARKET")) <= int(_const("MAX_ROWS_PER_MARKET")) <= 6
    assert int(_const("MAX_GETS")) <= 60
    assert int(_const("GET_SPACING_MS")) >= 250, "/api/price allows 120 requests a minute per address"


def test_it_is_not_watched_and_does_not_need_to_be():
    # WATCHDOG_RUNS binds workflows that COMMIT data. A missed probe night is
    # one table fewer; an entry here would page about a report.
    assert "chart_parity.yml" not in config.WATCHDOG_RUNS


def test_the_summary_is_where_the_table_goes():
    assert "GITHUB_STEP_SUMMARY" in PROBE
    assert "## Chart vs scan levels" in PROBE
