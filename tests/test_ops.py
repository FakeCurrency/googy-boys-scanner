"""scripts/ops.py -- the redaction is the only security property, so most of
this file tests what the script refuses to print."""
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import uuid

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("ops", ROOT / "scripts" / "ops.py")
ops = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ops)

ENV = {
    "CRONJOB_API_KEY": "cronjob-key-FAKE-000001",
    "CLOUDFLARE_API_TOKEN": "cloudflare-tok-FAKE-000002",
    "CLOUDFLARE_ACCOUNT_ID": "0123456789abcdef0123456789abcdef",
}


# --------------------------------------------------------------------------
# redaction
# --------------------------------------------------------------------------

def test_every_secret_value_is_masked_out_of_printed_text():
    text = "bearer cronjob-key-FAKE-000001 / cloudflare-tok-FAKE-000002 / 0123456789abcdef0123456789abcdef"
    out = ops.redact(text, env=ENV)
    for v in ENV.values():
        assert v not in out
    assert out.count("***") == 3


def test_key_query_params_in_job_urls_are_masked():
    url = "https://x.pages.dev/api/morning_plays?slot=us&key=1234567891011121314151617181920"
    out = ops.redact(url, env={})
    assert "1234567891011121314151617181920" not in out
    assert "slot=us" in out and "key=***" in out


def test_caller_supplied_values_are_masked_too():
    out = ops.redact("value was callervalue-FAKE-000003", env={}, extra=["callervalue-FAKE-000003"])
    assert "callervalue-FAKE-000003" not in out


def test_a_secret_is_masked_as_json_prints_it_too(monkeypatch, capsys):
    """The result is printed as JSON, where a quote, a backslash or an accent is
    escaped: masking only the plain form left the escaped one in the log."""
    secret = 'fa"ke\\s\u00e9cret-000007'
    monkeypatch.setattr(ops, "call", lambda *a, **k: (400, {"error": f"bad value {secret}"}))
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    assert ops.main(["cf-set-var", json.dumps({"name": "NEW_VAR", "value": secret})]) == 1
    out = capsys.readouterr().out
    assert '"error": "bad value ***"' in out, out


def test_the_read_back_names_the_variable_and_still_hides_every_value(monkeypatch, capsys):
    """Masking every argument printed `"set": "***"` and blanked the type of every
    variable of the same type, so a change could not be confirmed."""
    secret = "callervalue-FAKE-000008"
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(ops, "call", lambda *a, **k: (200, {"result": {
        "deployment_configs": {"production": {"env_vars": {
            "PRICES_TRY_BINANCE": {"type": "plain_text", "value": secret},
            "OTHER_NAME": {"type": "plain_text"}}}}}}))
    assert ops.main(["cf-set-var", json.dumps(
        {"name": "PRICES_TRY_BINANCE", "value": secret, "type": "plain_text"})]) == 0
    out = capsys.readouterr().out
    assert '"set": "PRICES_TRY_BINANCE"' in out and '"OTHER_NAME": "plain_text"' in out
    assert "***" not in out and secret not in out
    # a name nobody listed stays masked: a job URL, or a mistyped "value"
    monkeypatch.setattr(ops, "call", lambda *a, **k: (400, f"bad field {secret}"))
    for name in ("url", "vlaue"):
        assert ops.main(["cronjob-update", json.dumps({"id": 5, name: secret})]) == 1
        assert secret not in capsys.readouterr().out


def test_cf_list_vars_prints_names_and_types_but_never_values():
    """Cloudflare returns plain_text values in the clear; a run log on a public
    repo must never carry them (GH_DISPATCH_TOKEN was stored as Text)."""
    project = {"result": {"deployment_configs": {"production": {"env_vars": {
        "GH_DISPATCH_TOKEN": {"type": "plain_text", "value": "PLAINVALUE-MUST-NOT-PRINT"},
        "TICK_SECRET": {"type": "secret_text"},
    }}}}}
    summary = ops.cf_vars_summary(project)
    assert summary == {"GH_DISPATCH_TOKEN": "plain_text", "TICK_SECRET": "secret_text"}
    assert "PLAINVALUE-MUST-NOT-PRINT" not in json.dumps(summary)


def test_cf_list_vars_action_returns_only_the_summary(monkeypatch):
    seen = {}

    def fake_call(method, url, headers=None, body=None, raw_body=None):
        seen.update(method=method, url=url, headers=headers)
        return 200, {"result": {"deployment_configs": {"production": {"env_vars": {
            "GH_DISPATCH_TOKEN": {"type": "plain_text", "value": "PLAINVALUE-MUST-NOT-PRINT"}}}}}}

    monkeypatch.setattr(ops, "call", fake_call)
    status, result = ops.run("cf-list-vars", {}, env=ENV)
    assert status == 200
    assert "PLAINVALUE-MUST-NOT-PRINT" not in json.dumps(result)
    assert seen["method"] == "GET"
    assert seen["url"].endswith("/pages/projects/googy-boys-scanner")
    assert seen["headers"]["Authorization"] == "Bearer " + ENV["CLOUDFLARE_API_TOKEN"]


# --------------------------------------------------------------------------
# request shapes
# --------------------------------------------------------------------------

def test_cronjob_create_builds_the_documented_job_shape(monkeypatch):
    seen = {}

    def fake_call(method, url, headers=None, body=None, raw_body=None):
        seen.update(method=method, url=url, body=body, headers=headers)
        return 200, {"jobId": 42}

    monkeypatch.setattr(ops, "call", fake_call)
    args = {"title": "slot=us", "url": "https://x/api?slot=us&key=k",
            "minutes": [35], "hours": [6], "timezone": "Australia/Melbourne"}
    status, result = ops.run("cronjob-create", args, env=ENV)
    assert (status, result) == (200, {"jobId": 42})
    assert seen["method"] == "PUT" and seen["url"] == ops.CRONJOB_API + "/jobs"
    assert seen["headers"]["Authorization"] == "Bearer " + ENV["CRONJOB_API_KEY"]
    job = seen["body"]["job"]
    assert job["title"] == "slot=us" and job["url"].endswith("key=k")
    assert job["enabled"] is True and job["saveResponses"] is True and job["requestMethod"] == 0
    assert job["schedule"] == {"timezone": "Australia/Melbourne", "minutes": [35], "hours": [6],
                               "mdays": [-1], "months": [-1], "wdays": [-1]}


def test_cronjob_update_sends_only_the_fields_given(monkeypatch):
    seen = {}

    def fake_call(method, url, headers=None, body=None, raw_body=None):
        seen.update(method=method, url=url, body=body)
        return 200, {}

    monkeypatch.setattr(ops, "call", fake_call)
    ops.run("cronjob-update", {"id": 7, "enabled": False}, env=ENV)
    assert seen["method"] == "PATCH" and seen["url"] == ops.CRONJOB_API + "/jobs/7"
    assert seen["body"] == {"job": {"enabled": False}}


def test_a_partial_schedule_update_keeps_the_jobs_weekdays(monkeypatch):
    """REFINE200 (2026-10-14): a one-field retime of a Mon-Fri job used to send
    wdays [-1] and make it fire seven days a week. The update now reads the
    job's live schedule and merges the given fields over it."""
    calls = []
    live = {"timezone": "Australia/Sydney", "minutes": [10], "hours": [11, 12],
            "mdays": [-1], "months": [-1], "wdays": [1, 2, 3, 4, 5], "expiresAt": 0}

    def fake_call(method, url, headers=None, body=None, raw_body=None):
        calls.append((method, url, body))
        if method == "GET":
            return 200, {"jobDetails": {"jobId": 8587588, "schedule": dict(live)}}
        return 200, {}

    monkeypatch.setattr(ops, "call", fake_call)
    ops.run("cronjob-update", {"id": 8587588, "minutes": [12]}, env=ENV)
    assert [c[0] for c in calls] == ["GET", "PATCH"]
    assert calls[1][1] == ops.CRONJOB_API + "/jobs/8587588"
    assert calls[1][2] == {"job": {"schedule": dict(live, minutes=[12])}}


def test_a_schedule_update_patches_nothing_when_the_job_cannot_be_read(monkeypatch):
    calls = []

    def fake_call(method, url, headers=None, body=None, raw_body=None):
        calls.append(method)
        return 404, {"error": "not found"}

    monkeypatch.setattr(ops, "call", fake_call)
    status, _ = ops.run("cronjob-update", {"id": 9, "hours": [6]}, env=ENV)
    assert status == 404 and calls == ["GET"], "never PATCH a guessed schedule"


def test_a_create_still_states_every_axis():
    body = ops.cronjob_body({"minutes": [5]})
    assert body["job"]["schedule"] == {"minutes": [5], "mdays": [-1],
                                       "months": [-1], "wdays": [-1]}


def test_the_site_url_is_configs():
    from scanner import config
    assert ops.SITE == config.SITE_URL


def test_cf_set_var_patches_the_production_config(monkeypatch):
    seen = {}

    def fake_call(method, url, headers=None, body=None, raw_body=None):
        seen.update(method=method, url=url, body=body)
        return 200, {"result": {"deployment_configs": {"production": {"env_vars": {
            "NEW": {"type": "secret_text"}}}}}}

    monkeypatch.setattr(ops, "call", fake_call)
    status, result = ops.run("cf-set-var", {"name": "NEW", "value": "v"}, env=ENV)
    assert seen["method"] == "PATCH"
    assert seen["body"] == {"deployment_configs": {"production": {"env_vars": {
        "NEW": {"type": "secret_text", "value": "v"}}}}}
    assert result == {"set": "NEW", "type": "secret_text", "env_vars": {"NEW": "secret_text"}}


def test_a_short_value_is_masked_when_cf_set_var_does_not_go_through(monkeypatch, capsys):
    """redact() leaves a value under six characters alone (masking it would blank
    half of an ordinary text), and a refusal or an error may quote the request."""
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)

    def boom(*a, **k):
        raise ValueError("cannot send abc")

    args = '{"name":"NEW_VAR","value":"abc"}'
    for answer in ((400, {"errors": [{"message": "bad value: abc"}]}), (400, "bad value: abc"), boom):
        monkeypatch.setattr(ops, "call", answer if callable(answer) else lambda *a, _r=answer, **k: _r)
        assert ops.main(["cf-set-var", args]) in (1, 4)
        out = capsys.readouterr().out
        assert "abc" not in out and "***" in out, out
    # A good answer names what was set, whatever the word is.
    monkeypatch.setattr(ops, "call", lambda *a, **k: (200, {"result": {"deployment_configs": {"production": {
        "env_vars": {"NEW_VAR": {"type": "secret_text"}}}}}}))
    assert ops.main(["cf-set-var", '{"name":"NEW_VAR","value":"NEW"}']) == 0
    assert '"set": "NEW_VAR"' in capsys.readouterr().out


def test_cf_delete_var_sends_null(monkeypatch):
    seen = {}

    def fake_call(method, url, headers=None, body=None, raw_body=None):
        seen.update(body=body)
        return 200, {"result": {}}

    monkeypatch.setattr(ops, "call", fake_call)
    ops.run("cf-delete-var", {"name": "OLD"}, env=ENV)
    assert seen["body"] == {"deployment_configs": {"production": {"env_vars": {"OLD": None}}}}


def test_cf_redeploy_posts_a_production_deployment(monkeypatch):
    seen = {}

    def fake_call(method, url, headers=None, body=None, raw_body=None):
        seen.update(method=method, url=url, raw=raw_body, headers=headers)
        return 200, {"result": {"id": "dep1", "url": "https://dep1.x.pages.dev",
                                "latest_stage": {"name": "queued"}}}

    monkeypatch.setattr(ops, "call", fake_call)
    status, result = ops.run("cf-redeploy", {}, env=ENV)
    assert seen["method"] == "POST" and seen["url"].endswith("/deployments")
    assert b'name="branch"' in seen["raw"] and b"main" in seen["raw"]
    assert seen["headers"]["Content-Type"].startswith("multipart/form-data")
    assert result["deployment_id"] == "dep1" and result["stage"] == "queued"


# --------------------------------------------------------------------------
# refusals
# --------------------------------------------------------------------------

@pytest.mark.parametrize("action,missing", [
    ("cronjob-list", "CRONJOB_API_KEY"),
    ("cf-list-vars", "CLOUDFLARE_API_TOKEN"),
])
def test_a_missing_secret_names_itself_and_never_calls_out(monkeypatch, action, missing):
    monkeypatch.setattr(ops, "call", lambda *a, **k: pytest.fail("must not call out"))
    env = {k: v for k, v in ENV.items() if k != missing}
    with pytest.raises(ops.OpsError, match=missing):
        ops.run(action, {}, env=env)


def test_an_unknown_action_is_refused_before_any_secret_is_read(monkeypatch):
    monkeypatch.setattr(ops, "call", lambda *a, **k: pytest.fail("must not call out"))
    with pytest.raises(ops.OpsError, match="unknown action"):
        ops.run("cronjob-nuke", {}, env=ENV)


def test_main_exit_codes_and_redacted_output(monkeypatch, capsys):
    monkeypatch.setattr(ops, "call", lambda *a, **k: (401, {"error": "bad key cronjob-key-FAKE-000001"}))
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    rc = ops.main(["cronjob-list", "{}"])
    out = capsys.readouterr().out
    assert rc == 1 and "HTTP 401" in out
    assert "cronjob-key-FAKE-000001" not in out
    assert ops.main(["cronjob-list", "not json"]) == 2
    assert ops.main([]) == 2


def test_the_workflow_uses_the_script_through_env_and_declares_the_three_secrets():
    wf = (ROOT / ".github" / "workflows" / "ops.yml").read_text()
    for s in ("CRONJOB_API_KEY", "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID"):
        assert f"{s}: ${{{{ secrets.{s} }}}}" in wf
    assert 'python3 scripts/ops.py "$ACTION" 2>&1' in wf
    assert "permissions:\n  contents: read" in wf
    assert "git " not in wf.split("jobs:")[1], "ops.yml must never touch git"
    for a in ops.ACTIONS:
        assert f"- {a}\n" in wf, f"{a} missing from the dispatch choice list"


# --------------------------------------------------------------------------
# the two READ-ONLY checks (2026-09-28: "merged" is not "live")
# --------------------------------------------------------------------------

def test_cf_deployments_is_a_get_that_names_the_commit_each_deploy_built(monkeypatch):
    seen = []

    def fake(method, url, headers=None, body=None, raw_body=None):
        seen.append((method, url, body, raw_body))
        return 200, {"result": [{
            "created_on": "2026-09-28T05:35:36Z", "url": "https://x.pages.dev",
            "latest_stage": {"name": "deploy", "status": "success"},
            "deployment_trigger": {"metadata": {"branch": "main", "commit_hash": "94c795f91b631de0",
                                                "commit_message": "Ignition lens + pill"}}}]}
    monkeypatch.setattr(ops, "call", fake)
    status, out = ops.run("cf-deployments", {}, env=ENV)
    (method, url, body, raw), = seen
    assert method == "GET" and body is None and raw is None          # never a write
    assert "/deployments?env=production" in url
    assert out["deployments"][0]["commit"] == "94c795f91b"
    assert out["deployments"][0]["status"] == "success"


def test_site_probe_is_get_only_needs_no_credentials_and_reads_the_asset_tags(monkeypatch):
    seen = []

    def fake(method, url, headers=None, body=None, raw_body=None):
        seen.append((method, url, headers, body))
        if "version.json" in url:
            return 200, {"version": "2026.09.28-x"}
        if "ignition" in url:
            return 200, {"generated_at": "t", "results": [{}, {}]}
        return 200, '<script src="js/app.js?v=140"></script><div id="ignition-panel"></div>'
    monkeypatch.setattr(ops, "call", fake)
    status, out = ops.run("site-probe", {}, env={})                   # no secrets at all
    assert status == 200 and all(m == "GET" and b is None for m, _, _, b in seen)
    assert not any("Authorization" in (h or {}) for _, _, h, _ in seen)
    assert out["assets"] == ["js/app.js?v=140"] and out["has_ignition_panel"] is True
    assert out["ignition"] == {"generated_at": "t", "rows": 2}


def test_site_probe_paths_are_get_only_same_host_and_summarised(monkeypatch):
    seen = []

    def fake(method, url, headers=None, body=None, raw_body=None):
        seen.append((method, url, body))
        if "/api/price" in url:
            return 200, {"ok": True, "source": "binance", "bars": 900, "price": 304.2,
                         "candles": [{"close": 1.0}, {"close": 304.2}]}
        return 200, {}
    monkeypatch.setattr(ops, "call", fake)
    status, out = ops.run("site-probe", {"paths": [
        "/api/price?symbol=TAO-USD&type=crypto&range=5y&interval=1d&src=binance",
        "https://evil.example/x", "//evil.example/x"]}, env={})
    assert all(m == "GET" and b is None for m, _, b in seen)
    assert not any("evil" in u for _, u, _ in seen), "only site-relative paths are fetched"
    ok, bad1, bad2 = out["probes"]
    assert ok["source"] == "binance" and ok["bars"] == 900 and ok["last_close"] == 304.2
    assert "candles" not in ok, "the summary never dumps the series"
    assert bad1["error"].startswith("refused") and bad2["error"].startswith("refused")


# --------------------------------------------------------------------------
# a failed action is a GREEN run that says so (2026-10-06)
# --------------------------------------------------------------------------
# Only Claude dispatches ops.yml and Claude reads the log either way, so a red
# run did nothing but mail the owner "Run failed: Ops" about Claude's own slip
# (run #32: "job_id" for "id"). These run the workflow's REAL step bodies
# under `bash -e` -- GitHub's default shell -- rather than grepping for them.


def _step(name):
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "ops.yml").read_text())
    (step,) = [s for s in wf["jobs"]["ops"]["steps"] if s.get("name") == name]
    return step


def _run_step(tmp_path, *, rc=None, env_extra=None, cwd=None):
    """Run "Run the action" under bash -e. rc=None runs the real ops.py; an int
    puts a stub python3 first on PATH that prints a line to stdout and one to
    stderr -- each carrying a marker unique to this call, so a stale ops.txt
    from any earlier run can never satisfy an assertion -- and exits with it.
    Returns (exit code, combined output, marker)."""
    marker = uuid.uuid4().hex
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path),
           "RUNNER_TEMP": str(tmp_path), "ACTION": "cronjob-get"}
    if rc is not None:
        stub = tmp_path / "bin"
        stub.mkdir()
        (stub / "python3").write_text(
            "#!/usr/bin/env bash\n"
            f'echo "ops: stub said {rc} {marker}"\n'
            f'echo "stub stderr {marker}" >&2\n'
            f"exit {rc}\n")
        (stub / "python3").chmod(0o755)
        env["PATH"] = f"{stub}:{env['PATH']}"
    env.update(env_extra or {})
    body = _step("Run the action")["run"]
    p = subprocess.run(["bash", "-e", "-c", body], cwd=cwd or tmp_path, env=env,
                       capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr, marker


def _summary(tmp_path):
    summary = tmp_path / "summary.md"
    env = {"PATH": os.environ["PATH"], "RUNNER_TEMP": str(tmp_path),
           "GITHUB_STEP_SUMMARY": str(summary)}
    p = subprocess.run(["bash", "-e", "-c", _step("Step summary")["run"]], env=env,
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    return summary.read_text()


@pytest.mark.parametrize("rc", [1, 2, 3, 4, 127])
def test_a_failed_action_exits_green_and_says_failed_where_claude_reads(tmp_path, rc):
    code, out, marker = _run_step(tmp_path, rc=rc)
    assert code == 0, out                                   # no red run, no email
    assert f"OPS RESULT: FAILED (exit {rc})" in out          # the log
    assert "::error title=ops cronjob-get failed::" in out   # the run page
    saved = (tmp_path / "ops.txt").read_text()
    assert f"ops: stub said {rc} {marker}" in saved
    assert f"stub stderr {marker}" in saved                  # 2>&1: tracebacks reach the summary
    assert saved.rstrip().endswith(f"OPS RESULT: FAILED (exit {rc})")


def test_a_good_action_says_ok_and_raises_no_annotation(tmp_path):
    code, out, marker = _run_step(tmp_path, rc=0)
    assert code == 0 and "OPS RESULT: OK" in out
    assert "::error" not in out and "FAILED" not in out
    saved = (tmp_path / "ops.txt").read_text()
    assert f"ops: stub said 0 {marker}" in saved             # the result is kept, not overwritten
    assert saved.rstrip().endswith("OPS RESULT: OK")


@pytest.mark.parametrize("rc,result", [(0, "OPS RESULT: OK"), (2, "OPS RESULT: FAILED (exit 2)")])
def test_the_step_summary_shows_the_output_and_the_result_line(tmp_path, rc, result):
    _, _, marker = _run_step(tmp_path, rc=rc)
    text = _summary(tmp_path)
    assert f"ops: stub said {rc} {marker}" in text
    assert text.rstrip().rstrip("`").rstrip().endswith(result)
    assert _step("Step summary").get("if") == "always()"


def test_the_real_script_failing_is_still_a_green_run(tmp_path):
    """The real ops.py with no CRONJOB_API_KEY: refused before any network
    call, exit 2 -- the shape of run #32's failure."""
    code, out, _ = _run_step(tmp_path, cwd=ROOT)
    assert code == 0, out
    assert "CRONJOB_API_KEY is not set" in out
    assert "OPS RESULT: FAILED (exit 2)" in out


# --------------------------------------------------------------------------
# the args: read off the event file, never through the step's env (2026-12-22)
# --------------------------------------------------------------------------
# The runner prints a step's `env:` block in the PUBLIC log before the step
# starts, so an ARGS entry there showed cf-set-var's value and a job URL's key=
# whatever ops.py masked afterwards.

ECHO_API = """
import importlib.util, sys
spec = importlib.util.spec_from_file_location("ops", {path!r})
ops = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ops)
ops.call = lambda method, url, headers=None, body=None, raw_body=None: (400, {{"sent": [url, body]}})
sys.exit(ops.main())
"""


def _event(tmp_path, payload):
    path = tmp_path / "event.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return str(path)


def test_a_secret_in_the_args_shows_nowhere_in_the_run(tmp_path):
    """The real step and script against an API that echoes all it was sent."""
    workflow = (ROOT / ".github" / "workflows" / "ops.yml").read_text(encoding="utf-8")
    code = "\n".join(ln for ln in workflow.splitlines() if not ln.lstrip().startswith("#"))
    assert set(re.findall(r"\$\{\{ *(.*?) *\}\}", code)) == {
        "github.event.inputs.action", *(f"secrets.{s}" for s in ops.SECRET_ENV)}, (
        "whatever ops.yml puts in a step's env is printed: nothing there may hold the args")
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "ops.py").write_text(
        ECHO_API.format(path=str(ROOT / "scripts" / "ops.py")), encoding="utf-8")
    secret = 'fake"value\\-000009'
    args = {"name": "NEW_VAR", "value": secret, "type": "plain_text"}
    code, out, _ = _run_step(tmp_path, env_extra={
        **ENV, "ACTION": "cf-set-var",
        "GITHUB_EVENT_PATH": _event(tmp_path, {"inputs": {"action": "cf-set-var",
                                                          "args": json.dumps(args)}})})
    assert code == 0 and "ops: cf-set-var -> HTTP 400" in out, out
    assert '"NEW_VAR"' in out and '"value": "***"' in out, "the args did reach the call"
    for text in (out, (tmp_path / "ops.txt").read_text(), _summary(tmp_path)):
        assert "000009" not in text


@pytest.mark.parametrize("action", ops.ACTIONS)
def test_every_action_gets_its_args_exactly_as_dispatched(tmp_path, monkeypatch, action):
    got = []
    monkeypatch.setattr(ops, "run", lambda a, args, env=None: got.append((a, args)) or (200, {}))
    for args in ({"value": 'it\'s "quoted" $HOME `id` \\ back\nnext line\ttab'},
                 {"title": "Caf\u00e9 \u2014 \u65e5\u672c \U0001f3af", "hours": [6]},
                 {"id": 7, "deep": {"a": [None, True, 1.5, {"b": "{}"}]}, "empty": ""}):
        for text in (json.dumps(args), json.dumps(args, ensure_ascii=False, indent=2)):
            monkeypatch.setenv("GITHUB_EVENT_PATH", _event(tmp_path, {"inputs": {"args": text}}))
            assert ops.main([action]) == 0
            assert got.pop() == (action, args)
    for payload in ({"inputs": {"args": "{}"}}, {"inputs": {"args": ""}}, {"inputs": {}},
                    {"inputs": None}, {}):
        monkeypatch.setenv("GITHUB_EVENT_PATH", _event(tmp_path, payload))
        assert ops.main([action]) == 0 and got.pop() == (action, {}), payload
    # on a laptop there is no event file: the second argument, or nothing
    monkeypatch.delenv("GITHUB_EVENT_PATH")
    assert ops.main([action, '{"id": 9}']) == 0 and got.pop() == (action, {"id": 9})
    assert ops.main([action]) == 0 and got.pop() == (action, {})


def test_args_that_are_not_json_are_refused_without_being_quoted(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(ops, "run", lambda *a, **k: pytest.fail("must not run"))
    for bad in ('{"value": "callervalue-FAKE-000010"', '["callervalue-FAKE-000010"]'):
        monkeypatch.setenv("GITHUB_EVENT_PATH", _event(tmp_path, {"inputs": {"args": bad}}))
        assert ops.main(["cf-set-var"]) == 2
        out = capsys.readouterr().out
        assert out.startswith("ops: args ") and "000010" not in out


def test_an_odd_action_name_cannot_become_a_workflow_command(tmp_path):
    """GitHub enforces the choice list today; this holds even if it stops."""
    evil = "cronjob-get\n::add-mask::x\n::error title=x,file=y::z"
    code, out, _ = _run_step(tmp_path, rc=2, env_extra={"ACTION": evil})
    assert code == 0
    commands = [l for l in out.splitlines() if l.startswith("::")]
    assert len(commands) == 1, commands                      # nothing injected
    name = re.match(r"::error title=ops (\S*) failed::", commands[0]).group(1)
    assert re.fullmatch(r"[a-z-]+", name) and name.startswith("cronjob-get")


def test_an_unexpected_exception_is_redacted_not_a_raw_traceback(monkeypatch, capsys):
    """A traceback goes out raw, past redact(): http.client.InvalidURL quotes
    the whole path, key= included."""
    def boom(action, args, env=None):
        raise ValueError("URL can't contain control characters. '/api/x?key=TRIGGER-SECRET-123 x' "
                         + args["value"])
    monkeypatch.setattr(ops, "run", boom)
    rc = ops.main(["site-probe", json.dumps({"value": "callervalue-FAKE-000004"})])
    out = capsys.readouterr()
    assert rc == 4
    assert "ops: ValueError:" in out.out and "key=***" in out.out
    assert "TRIGGER-SECRET-123" not in out.out + out.err
    assert "callervalue-FAKE-000004" not in out.out + out.err
    assert "Traceback" not in out.out + out.err


@pytest.mark.parametrize("key", ["id", "job_id", "jobId"])
def test_a_job_id_is_read_under_any_of_its_names(monkeypatch, key):
    seen = {}

    def fake_call(method, url, headers=None, body=None, raw_body=None):
        seen.update(method=method, url=url)
        return 200, {}

    monkeypatch.setattr(ops, "call", fake_call)
    ops.run("cronjob-history", {key: 8587588}, env=ENV)
    assert seen["url"] == ops.CRONJOB_API + "/jobs/8587588/history"


def test_id_wins_over_its_aliases_and_a_missing_id_is_still_refused(monkeypatch):
    seen = {}
    monkeypatch.setattr(ops, "call", lambda m, u, *a, **k: (seen.update(url=u), (200, {}))[1])
    ops.run("cronjob-delete", {"id": 1, "job_id": 2}, env=ENV)
    assert seen["url"].endswith("/jobs/1")
    monkeypatch.setattr(ops, "call", lambda *a, **k: pytest.fail("must not call out"))
    for bad in ({}, {"job_id": "x"}, {"jobid": 3}):
        with pytest.raises(ops.OpsError, match='integer "id"'):
            ops.run("cronjob-get", bad, env=ENV)
