"""ops.py -- Claude's standing-access hands for the two dashboards it cannot
reach: cron-job.org and Cloudflare Pages.

WHY THIS EXISTS (2026-09-10, owner: "you should be able to set up jobs and all
to make this hands off"). The plays-digest trigger took the owner a night of
screenshots because the only two things it needed -- a Cloudflare env var and a
cron-job.org job -- live behind dashboards a cloud Claude session cannot log
into, and the session's egress proxy refuses api.cron-job.org and
api.cloudflare.com outright (HTTP 000). A GitHub Actions runner has neither
limit. So this script runs INSIDE ops.yml: Claude dispatches the workflow with
an `action` + JSON `args`, the runner calls the API with a secret only it can
read, and Claude reads the result back off the job log / step summary.

Stdlib only (urllib + json). One scanner import, the stdlib-only config, for
SITE_URL (REFINE200 #129). No repo writes, no git.

ACTIONS
    cronjob-list                       every job on the account
    cronjob-get      {"id": N}         ("job_id" / "jobId" accepted too)
    cronjob-history  {"id": N}         recent executions + predictions
    cronjob-create   {"title","url","minutes":[35],"hours":[6],"wdays":[-1],
                      "timezone":"Australia/Melbourne","enabled":true,
                      "saveResponses":true}
    cronjob-update   {"id": N, ...any of the create fields; a schedule field
                      is merged into the job's CURRENT schedule (read first)}
    cronjob-delete   {"id": N}
    cf-list-vars                       production env var NAMES + types only
    cf-set-var       {"name","value","type":"secret_text"|"plain_text"}
    cf-delete-var    {"name"}
    cf-redeploy                        new production deployment (picks up vars)
    cf-deployments                     the last 8 production deployments (read-only)
    site-probe       {"paths":["/api/health"],"base":URL}   what the live site
                                       serves; both optional (read-only)

SECRETS (GitHub Actions secrets, read from env -- never printed)
    CRONJOB_API_KEY          cron-job.org -> Settings -> API -> Create key
    CLOUDFLARE_API_TOKEN     Cloudflare -> My Profile -> API Tokens ->
                             custom token, permission "Cloudflare Pages: Edit"
    CLOUDFLARE_ACCOUNT_ID    the 32-hex id in every dash.cloudflare.com URL

REDACTION IS THE ONLY SECURITY PROPERTY HERE and it is pinned in
tests/test_ops.py: any secret value present in the environment or passed in the
args is masked out of everything printed (from six characters up, since masking
a shorter one would blank half of an ordinary text; the value of a cf-set-var
that did not go through at any length), `key=...` query values in job URLs are
masked, and cf-list-vars prints names and types but NEVER values -- Cloudflare
returns plain_text values in the clear, and a run log is a public artefact on a
public repo. `GH_DISPATCH_TOKEN` was stored as plain Text at the time of
writing; this is exactly the leak that rule prevents. The args are read here,
from the run's event file: in the step's env the runner would print them in the
log before this script starts.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import sys
import urllib.error
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from scanner import config  # noqa: E402  (stdlib-only module)

CRONJOB_API = "https://api.cron-job.org"
CF_API = "https://api.cloudflare.com/client/v4"
CF_PAGES_PROJECT = os.environ.get("CF_PAGES_PROJECT", "googy-boys-scanner")
UA = "vivek5-ops/1.0"
TIMEOUT_S = 30

SECRET_ENV = ("CRONJOB_API_KEY", "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID")

ACTIONS = (
    "cronjob-list", "cronjob-get", "cronjob-history", "cronjob-create",
    "cronjob-update", "cronjob-delete",
    "cf-list-vars", "cf-set-var", "cf-delete-var", "cf-redeploy",
    "cf-deployments", "site-probe",
)
SITE = config.SITE_URL


class OpsError(Exception):
    pass


# --------------------------------------------------------------------------
# redaction
# --------------------------------------------------------------------------

def _secret_values(env=None):
    env = os.environ if env is None else env
    vals = []
    for k in SECRET_ENV:
        v = (env.get(k) or "").strip()
        if len(v) >= 6:
            vals.append(v)
    return vals


def redact(text, env=None, extra=(), always=()):
    """Mask every secret value and every `key=<value>` query parameter. A value
    in `extra` is masked from six characters up, one in `always` at any length."""
    out = str(text)
    for v in list(_secret_values(env)) + [e for e in extra if e and len(str(e)) >= 6] + [e for e in always if e]:
        for form in (str(v), json.dumps(str(v))[1:-1]):      # as it is, and as JSON prints it
            out = out.replace(form, "***")
    out = re.sub(r"([?&](?:key|token|secret)=)[^&\s\"']+", r"\1***", out)
    return out


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------

def call(method, url, headers=None, body=None, raw_body=None):
    """One request. Returns (status, parsed_json_or_text). Never raises on an
    HTTP status -- the caller decides what a 4xx means."""
    data = None
    hdrs = {"User-Agent": UA, "Accept": "application/json"}
    hdrs.update(headers or {})
    if raw_body is not None:
        data = raw_body
    elif body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            status = resp.status
            payload = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        status = e.code
        payload = e.read().decode("utf-8", "replace")
    try:
        return status, json.loads(payload) if payload.strip() else {}
    except ValueError:
        return status, payload


# --------------------------------------------------------------------------
# cron-job.org
# --------------------------------------------------------------------------

def _cj_headers(env):
    key = (env.get("CRONJOB_API_KEY") or "").strip()
    if not key:
        raise OpsError("CRONJOB_API_KEY is not set (GitHub Actions secret)")
    return {"Authorization": f"Bearer {key}"}


_JOB_FIELDS = ("title", "url", "enabled", "saveResponses", "requestMethod")
_SCHED_FIELDS = ("timezone", "minutes", "hours", "mdays", "months", "wdays", "expiresAt")


_EVERY_AXES = ("mdays", "months", "wdays")


def cronjob_body(args, current_schedule=None):
    """Translate the flat args dict into cron-job.org's {"job": {...}} shape.
    Only fields present in args are sent, so an update touches nothing else.

    A schedule is sent WHOLE, so its unstated axes need values. For a create
    they default to -1 ("every"). For an update pass the job's CURRENT schedule
    (`current_schedule`) and the given fields are merged over it: until
    2026-10-14 an update defaulted them too, so a one-field retime of a Mon-Fri
    job ({"id": N, "minutes": [12]}) silently made it fire seven days a week
    (REFINE200)."""
    job = {k: args[k] for k in _JOB_FIELDS if k in args}
    sched = {k: args[k] for k in _SCHED_FIELDS if k in args}
    if sched:
        base = {k: [-1] for k in _EVERY_AXES}      # -1 = "every" on cron-job.org
        base.update({k: v for k, v in (current_schedule or {}).items()
                     if k in _SCHED_FIELDS})
        base.update(sched)
        job["schedule"] = base
    return {"job": job}


# "job_id" and "jobId" (the name cron-job.org's own responses use) are read
# as "id" too: ops run #32 (2026-10-06) failed on exactly that slip.
_ID_KEYS = ("id", "job_id", "jobId")


def _need_id(args):
    key = next((k for k in _ID_KEYS if k in args), "id")
    try:
        return int(args[key])
    except (KeyError, TypeError, ValueError):
        raise OpsError('args needs an integer "id" (or "job_id" / "jobId")')


def do_cronjob(action, args, env):
    h = _cj_headers(env)
    if action == "cronjob-list":
        return call("GET", f"{CRONJOB_API}/jobs", h)
    if action == "cronjob-get":
        return call("GET", f"{CRONJOB_API}/jobs/{_need_id(args)}", h)
    if action == "cronjob-history":
        return call("GET", f"{CRONJOB_API}/jobs/{_need_id(args)}/history", h)
    if action == "cronjob-create":
        if not args.get("url"):
            raise OpsError('cronjob-create needs a "url"')
        body = cronjob_body(args)
        body["job"].setdefault("enabled", True)
        body["job"].setdefault("saveResponses", True)
        body["job"].setdefault("requestMethod", 0)
        return call("PUT", f"{CRONJOB_API}/jobs", h, body)
    if action == "cronjob-update":
        jid = _need_id(args)
        current = None
        if any(k in args for k in _SCHED_FIELDS):
            # Read the live schedule first and merge into it; if it cannot be
            # read, PATCH nothing rather than guess the axes not given.
            status, js = call("GET", f"{CRONJOB_API}/jobs/{jid}", h)
            if status != 200 or not isinstance(js, dict):
                return status, js
            current = (js.get("jobDetails") or {}).get("schedule") or {}
        return call("PATCH", f"{CRONJOB_API}/jobs/{jid}", h,
                    cronjob_body(args, current_schedule=current))
    if action == "cronjob-delete":
        return call("DELETE", f"{CRONJOB_API}/jobs/{_need_id(args)}", h)
    raise OpsError(f"unknown cronjob action {action}")


# --------------------------------------------------------------------------
# Cloudflare Pages
# --------------------------------------------------------------------------

def _cf(env):
    tok = (env.get("CLOUDFLARE_API_TOKEN") or "").strip()
    acct = (env.get("CLOUDFLARE_ACCOUNT_ID") or "").strip()
    if not tok:
        raise OpsError("CLOUDFLARE_API_TOKEN is not set (GitHub Actions secret)")
    if not acct:
        raise OpsError("CLOUDFLARE_ACCOUNT_ID is not set (GitHub Actions secret)")
    base = f"{CF_API}/accounts/{acct}/pages/projects/{CF_PAGES_PROJECT}"
    return {"Authorization": f"Bearer {tok}"}, base


def cf_vars_summary(project_json):
    """Names + types only. NEVER values -- see the module docstring."""
    try:
        env_vars = project_json["result"]["deployment_configs"]["production"]["env_vars"] or {}
    except (KeyError, TypeError):
        return {}
    return {name: (spec or {}).get("type", "?") for name, spec in env_vars.items()}


def do_cloudflare(action, args, env):
    h, base = _cf(env)
    if action == "cf-list-vars":
        status, js = call("GET", base, h)
        if status == 200 and isinstance(js, dict):
            return status, {"env_vars": cf_vars_summary(js)}
        return status, js
    if action == "cf-set-var":
        name, value = args.get("name"), args.get("value")
        if not name or value is None:
            raise OpsError('cf-set-var needs "name" and "value"')
        vtype = args.get("type", "secret_text")
        if vtype not in ("secret_text", "plain_text"):
            raise OpsError('type must be secret_text or plain_text')
        body = {"deployment_configs": {"production": {"env_vars": {name: {"type": vtype, "value": value}}}}}
        status, js = call("PATCH", base, h, body)
        if status == 200 and isinstance(js, dict):
            return status, {"set": name, "type": vtype, "env_vars": cf_vars_summary(js)}
        return status, js
    if action == "cf-delete-var":
        name = args.get("name")
        if not name:
            raise OpsError('cf-delete-var needs "name"')
        body = {"deployment_configs": {"production": {"env_vars": {name: None}}}}
        status, js = call("PATCH", base, h, body)
        if status == 200 and isinstance(js, dict):
            return status, {"deleted": name, "env_vars": cf_vars_summary(js)}
        return status, js
    if action == "cf-redeploy":
        boundary = "----vivek5ops"
        raw = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"branch\"\r\n\r\nmain\r\n"
               f"--{boundary}--\r\n").encode()
        hdrs = dict(h)
        hdrs["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        status, js = call("POST", f"{base}/deployments", hdrs, raw_body=raw)
        if status in (200, 201) and isinstance(js, dict):
            r = js.get("result") or {}
            return status, {"deployment_id": r.get("id"), "url": r.get("url"),
                            "stage": (r.get("latest_stage") or {}).get("name")}
        return status, js
    if action == "cf-deployments":
        # READ-ONLY: which commit is each recent production deploy built from,
        # and did it finish? ("merged" is not "live" -- this answers the gap.)
        status, js = call("GET", f"{base}/deployments?env=production&per_page=8", h)
        if status == 200 and isinstance(js, dict):
            rows = []
            for d in js.get("result") or []:
                meta = ((d.get("deployment_trigger") or {}).get("metadata") or {})
                stage = d.get("latest_stage") or {}
                rows.append({"created_on": d.get("created_on"), "branch": meta.get("branch"),
                             "commit": (meta.get("commit_hash") or "")[:10],
                             "message": (meta.get("commit_message") or "")[:70],
                             "stage": stage.get("name"), "status": stage.get("status"),
                             "url": d.get("url")})
            return status, {"deployments": rows}
        return status, js
    raise OpsError(f"unknown cloudflare action {action}")


def do_site_probe(args):
    """READ-ONLY, no credentials: what the LIVE site serves right now --
    the versioned asset tags in index.html, version.json, and the Ignition
    file's stamp. `args.base` overrides the production URL."""
    base = str(args.get("base") or SITE).rstrip("/")
    out = {"base": base}
    st, html = call("GET", f"{base}/?probe=1", {"Accept": "text/html"})
    out["index_status"] = st
    if isinstance(html, str):
        out["assets"] = sorted(set(re.findall(r'(?:js|css)/[\w.-]+\?v=\d+', html)))
        out["has_ignition_panel"] = 'id="ignition-panel"' in html
    st, ver = call("GET", f"{base}/version.json?probe=1")
    out["version_status"], out["version"] = st, ver
    st, ig = call("GET", f"{base}/data/ignition/crypto.json?probe=1")
    out["ignition_status"] = st
    if isinstance(ig, dict):
        out["ignition"] = {"generated_at": ig.get("generated_at"),
                           "rows": len(ig.get("results") or [])}
    # `args.paths` (2026-09-28): GET a few SITE-RELATIVE paths -- e.g. the
    # /api/price proxy -- and summarise each answer, so "the chart says no
    # data" can be measured on the live Functions instead of guessed at.
    # Same host only (a path must start with "/"), GET only, at most 10.
    probes = []
    for path in list(args.get("paths") or [])[:10]:
        path = str(path)
        if not path.startswith("/") or path.startswith("//"):
            probes.append({"path": path, "error": "refused: must be a site-relative path"})
            continue
        st, body = call("GET", base + path)
        row = {"path": path, "status": st}
        if isinstance(body, dict):
            for k in ("ok", "source", "bars", "price", "error", "symbol", "delayed"):
                if k in body:
                    row[k] = body[k]
            c = body.get("candles")
            if isinstance(c, list) and c:
                row["first_close"], row["last_close"] = c[0].get("close"), c[-1].get("close")
        elif isinstance(body, str):
            row["text"] = body[:200]
        probes.append(row)
    if probes:
        out["probes"] = probes
    return 200, out


# --------------------------------------------------------------------------
# entry
# --------------------------------------------------------------------------

def run(action, args, env=None):
    env = os.environ if env is None else env
    if action not in ACTIONS:
        raise OpsError(f"unknown action {action!r}; one of {', '.join(ACTIONS)}")
    if action.startswith("cronjob-"):
        return do_cronjob(action, args, env)
    if action == "site-probe":
        return do_site_probe(args)
    return do_cloudflare(action, args, env)


# The arguments that are never a secret. Masking them blanks the read-back that
# confirms a change (`"set": "***"`); any other name stays masked.
_PLAIN_ARGS = (*_ID_KEYS, "name", "type", "title", "timezone", "base")


def _args_text(argv):
    """The JSON args: the second argument when there is one (a local run), else
    the dispatch's own `args` input, from the event file GitHub writes."""
    if len(argv) > 1:
        return argv[1]
    path = os.environ.get("GITHUB_EVENT_PATH")
    if not path:
        return ""
    event = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    return (event.get("inputs") or {}).get("args") or ""


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print("usage: ops.py <action> [json-args]")
        return 2
    action = argv[0]
    try:
        raw = _args_text(argv)
        args = json.loads(raw) if raw.strip() else {}
    except ValueError as e:
        print(f"ops: args is not valid JSON: {e}")
        return 2
    if not isinstance(args, dict):
        print("ops: args must be a JSON object")
        return 2
    # Values the caller passed in (a var value, a job URL with a key) are
    # secrets too, whatever the env says.
    extra = [v for k, v in args.items() if isinstance(v, str) and k not in _PLAIN_ARGS]
    # A refusal or an error may quote the value being set, and redact() leaves the
    # shortest alone unless told. A 200 prints names and types only.
    always = [str(args["value"])] if action == "cf-set-var" and args.get("value") else []
    try:
        status, result = run(action, args)
    except OpsError as e:
        print(f"ops: {redact(e, extra=extra)}")
        return 2
    except urllib.error.URLError as e:
        print(f"ops: network error: {redact(e, extra=extra, always=always)}")
        return 3
    except Exception as e:  # noqa: BLE001 -- a raw traceback would skip redact()
        # e.g. http.client.InvalidURL quotes the whole path, key= and all.
        print(f"ops: {type(e).__name__}: {redact(e, extra=extra, always=always)}")
        return 4
    text = json.dumps(result, indent=2, sort_keys=True) if not isinstance(result, str) else result
    print(f"ops: {action} -> HTTP {status}")
    done = 200 <= int(status) < 300
    print(redact(text, extra=extra, always=() if done else always))
    return 0 if done else 1


if __name__ == "__main__":
    sys.exit(main())
