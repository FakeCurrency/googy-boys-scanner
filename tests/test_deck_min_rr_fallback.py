"""The deck's offline min-R:R fallback is pinned to config (audit H1, 2026-12-02).

public/js/app.js reads `min_rr` from bot_rules.json (scanner/run.py publishes
config.VIVEK_BOT_MIN_RR) for the detail panel's "R:R >= N" checklist chip.
MIN_RR_FALLBACK is what it shows before / without the rules file, so it is
parsed out of the SHIPPED file and held to config here, the same contract as
tests/test_js_config_mirrors.py.
"""

import pathlib
import re

from scanner import config

APP = pathlib.Path(__file__).resolve().parents[1] / "public" / "js" / "app.js"


def test_the_min_rr_fallback_is_the_bot_gate():
    src = APP.read_text(encoding="utf-8")
    m = re.search(r"const MIN_RR_FALLBACK = ([0-9.]+);", src)
    assert m, "app.js lost MIN_RR_FALLBACK -- re-point this test"
    assert float(m.group(1)) == float(config.VIVEK_BOT_MIN_RR), (
        f"app.js MIN_RR_FALLBACK {m.group(1)} != config.VIVEK_BOT_MIN_RR {config.VIVEK_BOT_MIN_RR}"
    )


def test_the_checklist_reads_the_published_value():
    src = APP.read_text(encoding="utf-8")
    assert "const rrOk = (r.rr || 0) >= minRR;" in src
    assert "state.pubMinRR = mr" in src, "min_rr from bot_rules.json is no longer adopted"
    assert '"min_rr": config.VIVEK_BOT_MIN_RR' in (
        pathlib.Path(__file__).resolve().parents[1] / "scanner" / "run.py"
    ).read_text(encoding="utf-8")
