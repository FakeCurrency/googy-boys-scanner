"""The password on closing trades (owner, 2026-12-25), from GitHub's end.

The site is public, so anybody who opened the journal could press "Close all".
/api/close asks for a password since 25 Dec 2026 (the Cloudflare secret
CLOSE_PASSWORD; test/api_guards.test.js holds that half). One hole is left that
the site's own code cannot shut: Cloudflare keeps every past deploy at an
address of its own, for good, running the code of its day. The copies from
before that day never ask for a password, and they start the same workflow with
the same key.

So close_position.yml closes nothing unless its `confirm` list says CLOSE, and
only the code that asks for the password sends that. An older copy leaves it
out, GitHub fills in the default, NO, and no job runs. (It has a default on
purpose: without one GitHub refuses the dispatch, the old copy then gives back
its one-a-minute wait, and anybody could call GitHub with the site's key as fast
as he liked. A reviewer measured it: 1,000 posts, 1,000 calls.)
"""

import pathlib
import re

import yaml

from scanner import config

ROOT = pathlib.Path(__file__).resolve().parents[1]
WF = ROOT / ".github" / "workflows"
API = ROOT / "functions" / "api"


def _close():
    return yaml.safe_load((WF / "close_position.yml").read_text(encoding="utf-8"))


def _confirm():
    return _close()[True]["workflow_dispatch"]["inputs"]["confirm"]


def _gate(job):
    return " ".join(_close()["jobs"][job]["if"].split())


def test_an_older_copy_of_the_site_runs_no_job_at_all():
    box = _confirm()
    assert box.get("default") == "NO", (
        "without a default GitHub refuses an old copy's dispatch and its own brake comes off; "
        "with CLOSE as the default that copy closes the book")
    assert _gate("close") == "github.event.inputs.confirm == 'CLOSE'"
    # A close that was skipped is not one that was evicted, and the re-dispatch
    # sends CLOSE: it may only ever repeat a run that said so itself.
    assert _gate("redispatch").startswith("always() && github.event.inputs.confirm == 'CLOSE' && (needs.close.result == 'cancelled'")
    assert set(_close()["jobs"]) == {"close", "redispatch"}, "a job with no gate of its own"


def test_it_is_a_list_so_nobody_can_type_a_password_into_a_public_log():
    """GitHub writes what a box holds into logs anybody can read (a step's `env`,
    the conditions it worked out), and somebody who has just learnt of a password
    may type it there. A list also takes no typing mistakes."""
    box = _confirm()
    assert (box["type"], box["options"], box["required"]) == ("choice", ["NO", "CLOSE"], True)
    assert "CLOSE" in box["description"] and "password" not in box["description"].lower()


def test_the_word_is_the_one_the_site_sends_once_the_password_was_right():
    sent = re.findall(r'^\s*confirm: "(\w+)",', (API / "close.js").read_text(encoding="utf-8"), re.M)
    assert sent == ["CLOSE"]
    assert "-f confirm=CLOSE " in _close()["jobs"]["redispatch"]["steps"][0]["run"]


def test_closing_answers_at_the_sites_own_address_alone():
    """A copy made from now on carries the password check, and the word of its
    day: after he has changed the word it would still take the old one."""
    host = re.findall(r'^export const SITE_HOST = "([^"]+)";', (API / "_limits.js").read_text(encoding="utf-8"), re.M)
    assert [f"https://{h}" for h in host] == [config.SITE_URL]
    code = (API / "close.js").read_text(encoding="utf-8")
    assert code.index("if (new URL(request.url).host !== SITE_HOST)") < code.index("const locked = passwordRefusal(")


def test_nothing_in_the_repository_says_what_the_password_is():
    """The repository is public. The endpoint reads the secret and only the
    secret, and no page, workflow or script so much as names it."""
    code = "\n".join(line for line in (API / "close.js").read_text(encoding="utf-8").splitlines()
                     if not re.match(r"\s*(\*|/\*|//)", line))
    assert re.findall(r"env\.CLOSE_PASSWORD[^\n]*", code) == ["env.CLOSE_PASSWORD);"]
    pages = list((ROOT / "public").rglob("*.js")) + list((ROOT / "public").glob("*.html"))
    for path in pages + list(WF.glob("*.yml")) + list((ROOT / "scripts").rglob("*.py")):
        assert "CLOSE_PASSWORD" not in path.read_text(encoding="utf-8", errors="ignore"), path


def test_the_runbook_and_the_secrets_table_know_about_it():
    ops = (ROOT / "OPERATIONS.md").read_text(encoding="utf-8")
    assert "| `CLOSE_PASSWORD` | Cloudflare Pages |" in ops
    book4 = ops[ops.index("### Runbook 4"):ops.index("### Runbook 5")]
    assert "`confirm`" in book4 and "CLOSE" in book4, "Runbook 4 leaves out the box that decides"
