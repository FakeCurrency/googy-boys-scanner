"""BEST BUYS is REPORT-ONLY, and these fences are what make that true.

The lens is a watchlist of the chart shapes the owner picks by eye
(docs/BEST_BUYS_BRIEF_2026-12-26.md). His two blind chart tests of 26 Dec
ended "a hint" and "no edge shown", so nothing that decides a trade, a grade,
an alignment or what the digest says may ever read it, and it may read none of
them back. Modelled on tests/test_ignition_fences.py, both directions, with
imports followed transitively:

    direction 1   the bot (scanner/broker), the VIVEK engine and scan, the
                  conviction table, confluence, the bot-rules publisher, the
                  plays digest, the decision pack and the other lenses cannot
                  import, reach or NAME the lens
    direction 2   the lens imports only an allowlist of shared modules, whose
                  own closure holds no trade-deciding module and no other lens

plus: its rules and its chart builder are pure (no clock, network, file), it
writes only its two files a list (daily and weekly: four a market), only
through output.write_json, and it only ever READS the saved sector labels (data/sector_map.json is a signal
path: the bot's sector cap reads it).

Everything here parses source. Nothing is imported from the bot, nothing is
written into the shared tree, and no published file is read.
"""
from __future__ import annotations

import ast
import pathlib
import re

import pytest

from scanner import config

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCANNER = ROOT / "scanner"
BROKER = SCANNER / "broker"
LENS = SCANNER / "best_buys"
LENS_PKG = "scanner.best_buys"
OTHER_LENSES = {"scanner/ignition": SCANNER / "ignition", "scanner/momentum": SCANNER / "momentum",
                "phasemap": ROOT / "phasemap"}

# The files the lens must never appear in. Each decides which trades are taken
# or how they are judged, is the confluence machinery a new voice would change
# the meaning of, publishes the bot's rules (scanner/run.py writes
# bot_rules.json), or speaks for the scanner (the digest, the decision pack).
PROTECTED = (
    SCANNER / "vivek.py",
    SCANNER / "scan.py",
    SCANNER / "conviction.py",
    SCANNER / "confluence_alert.py",
    SCANNER / "run.py",
    ROOT / "scripts" / "morning_plays.py",
    ROOT / "scripts" / "decision_pack.py",
)

# Modules the lens may NEVER reach, directly or transitively: dotted-name
# prefixes matched on whole components.
FORBIDDEN_FOR_LENS = (
    "scanner.broker",
    "scanner.conviction",
    "scanner.confluence_alert",
    "scanner.scan",
    "scanner.vivek",
    "scanner.run",             # the bot-rules publisher
    "scanner.plan_odds",       # the deck's win chance: another display, not this one's
    "scanner.spec",
    "scripts.morning_plays",
    "scripts.decision_pack",
    "scanner.ignition",        # the other lenses: lenses do not lean on each other
    "scanner.momentum",
    "phasemap",                # the owner-signed lens
)

# THE ONLY shared scanner modules the lens may import. An ALLOWLIST, so a new
# coupling has to be added here on purpose, with its reason:
#   scanner.config       every BEST_BUYS_* number, BAR_FINAL, the GICS table
#   scanner.data         the one fetch path, the frame cache, completed bars
#   scanner.output       write_json: atomic, non-finite values written as null
#   scanner.universe     the ticker lists (name and the ASX's own sector label)
#   scanner.scanerrors   the shared per-name error reporter
#   scanner.indicators   sma / rsi / atr: pure pandas, imports nothing of ours
#   scanner.time_stop    no_session: the one definition of a shut day
#   scanner.sectorcache  READ ONLY: sector_map_for, the saved labels that fill
#                        a blank one (pinned below: never refresh / save_cache)
ALLOWED_SCANNER_IMPORTS = frozenset({
    "scanner.config", "scanner.data", "scanner.output", "scanner.universe",
    "scanner.scanerrors", "scanner.indicators", "scanner.time_stop", "scanner.sectorcache",
})

# What a real reference to the lens looks like, as opposed to the two English
# words: its module path, config prefix, data directory, workflow, kick file,
# and file name.
_LENS_TOKEN = re.compile(
    r"scanner[./]best_buys|BEST_BUYS_|data/best_buys|best_buys\.yml|"
    r"best-buys-kick|best_buys\.json|best-buys-frames")
# The bare name in any of its spellings (best_buys, best-buys, bestbuys, "best buys").
_BARE = re.compile(r"best[ _-]?buys", re.IGNORECASE)


# ---------------------------------------------------------------------------
# import resolution (the Ignition fence's, word for word in what it does)
# ---------------------------------------------------------------------------

def _py(path: pathlib.Path):
    return sorted(path.glob("*.py"))


def _py_deep(path: pathlib.Path):
    return sorted(p for p in path.rglob("*.py") if "__pycache__" not in p.parts)


def _module_name(path: pathlib.Path) -> str:
    parts = list(path.relative_to(ROOT).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _package_of(path: pathlib.Path) -> str:
    name = _module_name(path)
    return name if path.name == "__init__.py" else name.rpartition(".")[0]


def _imports(path: pathlib.Path, pkg: str | None = None) -> list[str]:
    """Every module this file imports, as ABSOLUTE dotted names. Parsed, with
    relative imports resolved and function-level (lazy) imports included;
    `from a import b` yields both `a` and `a.b`."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    pkg = _package_of(path) if pkg is None else pkg
    out: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base_parts = pkg.split(".") if pkg else []
                if node.level > 1:
                    base_parts = base_parts[: len(base_parts) - (node.level - 1)]
                base = ".".join(base_parts + ([node.module] if node.module else []))
            else:
                base = node.module or ""
            if base:
                out.append(base)
            out += [f"{base}.{a.name}" if base else a.name for a in node.names]
    return out


def _file_for(module: str):
    parts = module.split(".")
    if parts[0] not in ("scanner", "scripts", "phasemap"):
        return None
    as_file = ROOT.joinpath(*parts).with_suffix(".py")
    if as_file.is_file():
        return as_file
    as_pkg = ROOT.joinpath(*parts) / "__init__.py"
    return as_pkg if as_pkg.is_file() else None


def _closure(start) -> set[str]:
    """Every repo module reachable from `start` by imports, transitively (each
    package prefix of an import is followed too)."""
    seen: set[str] = set()
    todo = list(start)
    visited: set[pathlib.Path] = set()
    while todo:
        f = todo.pop()
        if f in visited:
            continue
        visited.add(f)
        seen.add(_module_name(f))
        for mod in _imports(f):
            parts = mod.split(".")
            for i in range(1, len(parts) + 1):
                target = _file_for(".".join(parts[:i]))
                if target is not None and target not in visited:
                    todo.append(target)
    return seen


def _is_under(module: str, prefix: str) -> bool:
    return module == prefix or module.startswith(prefix + ".")


def _reaches_lens(mods) -> list[str]:
    return sorted(m for m in mods if _is_under(m, LENS_PKG))


def _code_lines(path: pathlib.Path):
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        yield i, line.split("#", 1)[0]


def _token_hits(path: pathlib.Path) -> list[str]:
    return [f"{path.relative_to(ROOT)}:{i}: {code.strip()}"
            for i, code in _code_lines(path) if _LENS_TOKEN.search(code)]


def _bare_hits(path: pathlib.Path) -> list[str]:
    """Comments and strings included: the whole line."""
    return [f"{path.relative_to(ROOT)}:{i}: {line.strip()}"
            for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
            if _BARE.search(line)]


def test_the_detectors_detect(tmp_path):
    """Guards every gate below: a fence is only as good as what it can see.
    Tried on throwaway modules in tmp_path (never written into the shared
    tree) told they live in scanner/broker, and on real files whose imports
    are known."""
    probe = tmp_path / "mod.py"
    probe.write_text(
        "from .. import best_buys\n"
        "from ..best_buys import engine as E\n"
        "from . import vivek_bot\n"
        "import scanner.best_buys.run\n"
        "def lazy():\n"
        "    from scanner.best_buys import thumbs\n",
        encoding="utf-8")
    mods = set(_imports(probe, pkg="scanner.broker"))
    assert {"scanner.best_buys", "scanner.best_buys.engine", "scanner.best_buys.run",
            "scanner.broker.vivek_bot"} <= mods
    assert "scanner.best_buys.thumbs" in mods, "a lazy import must be seen"
    assert _reaches_lens(mods)
    assert not _reaches_lens(["scanner.best_buys_helper", "scanner.best", "best_buys"])

    for line in ('x = config.BEST_BUYS_MARKETS',
                 'importlib.import_module("scanner.best_buys")',
                 'open("public/data/best_buys/asx.json")',
                 'p = ROOT / "best_buys.json"',
                 'run("best_buys.yml")', 'kick = ".github/best-buys-kick"',
                 'from scanner/best_buys import x'):
        assert _LENS_TOKEN.search(line), line
    for prose in ("the best buys of the week", "buy the best", "best_buy = 1"):
        assert not _LENS_TOKEN.search(prose), prose
    for spelt in ("best_buys", "Best buys", "BEST-BUYS", "bestbuys", "BEST_BUYS_MARKETS"):
        assert _BARE.search(spelt), spelt
    for prose in ("the best buy", "buys best", "best to buy"):
        assert not _BARE.search(prose), prose

    names = tmp_path / "names.py"
    names.write_text("a = 1  # scanner.best_buys in a comment\nb = 'data/best_buys/asx.json'\n",
                     encoding="utf-8")
    assert [h.split(": ", 1)[1] for h in (
        f"{names.name}:{i}: {code.strip()}" for i, code in _code_lines(names)
        if _LENS_TOKEN.search(code))] == ["b = 'data/best_buys/asx.json'"]

    real = set(_imports(BROKER / "vivek_run.py"))
    for expected in ("scanner.config", "scanner.broker.vivek_bot", "scanner.broker.alert_dispatch"):
        assert expected in real, expected
    reach = _closure([LENS / "run.py"])
    assert {"scanner.best_buys.engine", "scanner.best_buys.thumbs", "scanner.indicators",
            "scanner.sectorcache", "scanner.marketcaps", "scanner.journal_common"} <= reach, (
        "the closure no longer follows imports transitively")


def test_the_lens_package_and_the_fenced_files_are_where_the_fences_look():
    """A fence over an empty directory is green for ever."""
    assert {p.name for p in _py(LENS)} == {"__init__.py", "engine.py", "thumbs.py", "products.py", "run.py"}, (
        "a module was added to or taken from scanner/best_buys: decide whether it is "
        "ENGINE (pure, gated below) or runner, and say so in _NOT_ENGINE")
    assert not [p for p in LENS.iterdir() if p.is_dir() and p.name != "__pycache__"]
    assert _module_name(LENS / "engine.py") == "scanner.best_buys.engine"
    assert len(_py(BROKER)) >= 5, "scanner/broker has moved: the bot fence would be vacuous"
    for path in PROTECTED:
        assert path.is_file(), f"protected file moved: {path}"
    for name, path in OTHER_LENSES.items():
        assert len(_py_deep(path)) >= 4, f"{name} has moved"


# ---------------------------------------------------------------------------
# direction 1 -- nothing that decides or reports a trade can reach the lens
# ---------------------------------------------------------------------------

def test_nothing_under_broker_imports_the_lens():
    """If the bot cannot import it, the lens cannot change what gets traded."""
    hits = {p.name: _reaches_lens(_imports(p)) for p in _py_deep(BROKER)}
    assert {k: v for k, v in hits.items() if v} == {}


def test_nothing_under_broker_reaches_the_lens_even_transitively():
    offenders = {}
    for p in _py_deep(BROKER):
        reach = _reaches_lens(_closure([p]))
        if reach:
            offenders[p.name] = reach
    assert offenders == {}, offenders


def test_nothing_under_broker_names_the_lens_its_config_or_its_files():
    """Reading its JSON off disk, naming a BEST_BUYS_ constant or
    importlib.import_module("scanner.best_buys") is the same coupling."""
    offenders = [hit for p in _py_deep(BROKER) for hit in _token_hits(p)]
    assert offenders == [], "\n  ".join(offenders)


def test_the_protected_files_neither_reach_nor_name_the_lens():
    """The VIVEK engine and scan, the conviction table, confluence, the
    bot-rules publisher, the digest and the decision pack: none may know the
    lens exists. It is not a confluence voice and never a digest line."""
    offenders = []
    for path in PROTECTED:
        reach = _reaches_lens(_closure([path]))
        if reach:
            offenders.append(f"{path.relative_to(ROOT)}: reaches {reach}")
        offenders += _token_hits(path)
    assert offenders == [], "\n  ".join(offenders)


def test_the_bare_name_is_absent_from_the_fenced_files():
    """A tripwire for what the gates above are blind to: a reference written
    as a comment, a log line or a string built in pieces. The name appeared
    in none of these files when the lens landed. If a line of honest prose
    ever trips it, read the line before loosening anything."""
    offenders = [hit for p in (*_py_deep(BROKER), *PROTECTED) for hit in _bare_hits(p)]
    assert offenders == [], "\n  ".join(offenders)


def test_the_bot_rules_publisher_has_no_best_buys_read():
    """public/data/bot_rules.json is the bot's published ruleset (the journal,
    the deck and the status lamp read it as the rules the bot trades). A
    BEST_BUYS_ number in it would dress a watchlist threshold as a trade rule.
    Checked on the publisher's AST: no config.BEST_BUYS_* attribute, no
    getattr by that name, no dict key or string naming the lens."""
    src = (SCANNER / "run.py").read_text(encoding="utf-8")
    assert '"bot_rules.json"' in src, "the bot_rules publisher moved - re-point this fence"
    bad = []
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Attribute) and node.attr.startswith("BEST_BUYS"):
            bad.append(f"line {node.lineno}: {ast.unparse(node)}")
        if isinstance(node, ast.Name) and node.id.startswith("BEST_BUYS"):
            bad.append(f"line {node.lineno}: {node.id}")
        if isinstance(node, ast.Constant) and isinstance(node.value, str) \
                and (_BARE.search(node.value) or _LENS_TOKEN.search(node.value)):
            bad.append(f"line {node.lineno}: string {node.value[:60]!r}")
    assert bad == [], bad
    # and the same for every other module that writes or shapes that file
    for path in (SCANNER / "output.py", SCANNER / "broker" / "vivek_run.py"):
        assert _bare_hits(path) == [], path


def test_the_other_lenses_do_not_reach_or_name_the_lens():
    """Ignition, Momentum and PhaseMap (whose ruleset is owner-signed): tokens,
    direct imports and the transitive closure."""
    offenders = []
    for name, root in OTHER_LENSES.items():
        files = _py_deep(root)
        for p in files:
            if _reaches_lens(_imports(p)):
                offenders.append(f"{p.relative_to(ROOT)}: imports the lens")
            offenders += _token_hits(p)
        reach = _reaches_lens(_closure([p for p in files if "tests" not in p.parts]))
        if reach:
            offenders.append(f"{name}: reaches {reach}")
    assert offenders == [], "\n  ".join(offenders)


def test_no_trade_or_report_module_under_scanner_reads_a_BEST_BUYS_number():
    """The whole of scanner/ outside the lens and config itself: a BEST_BUYS_
    name anywhere else is a second reader nobody fenced."""
    offenders = []
    for p in _py_deep(SCANNER):
        if LENS in p.parents or p == SCANNER / "config.py":
            continue
        offenders += _token_hits(p)
        if _reaches_lens(_imports(p)):
            offenders.append(f"{p.relative_to(ROOT)}: imports the lens")
    assert offenders == [], "\n  ".join(offenders)


def test_config_reads_the_block_nowhere_but_in_the_block():
    """config.py is imported by the bot. The BEST_BUYS_ block may lean on
    itself only: no bot or scan constant is DEFINED from one of its names."""
    lines = (SCANNER / "config.py").read_text(encoding="utf-8").splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.startswith("BEST_BUYS_RULESET_VERSION"))
    assert not any("BEST_BUYS_" in ln.split("#", 1)[0] for ln in lines[:start]), (
        "something above the block reads a BEST_BUYS_ name")
    tree = ast.parse("\n".join(lines))
    for node in tree.body:
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        names = [t.id for t in targets if isinstance(t, ast.Name)]
        reads = {n.id for n in ast.walk(node.value) if isinstance(n, ast.Name)} if node.value else set()
        if any(r.startswith("BEST_BUYS_") for r in reads):
            assert all(n.startswith("BEST_BUYS_") for n in names), (
                f"line {node.lineno}: {names} is defined from a BEST_BUYS_ number")
        if any(n.startswith("BEST_BUYS_") for n in names):
            foreign = {r for r in reads if r.isupper() and not r.startswith("BEST_BUYS_")}
            assert foreign == set(), (
                f"line {node.lineno}: {names} borrows {foreign}: a retune of the bot "
                "would silently move a watchlist rule")


# ---------------------------------------------------------------------------
# direction 2 -- the lens cannot reach the bot
# ---------------------------------------------------------------------------

def test_the_lens_imports_only_the_allowlist():
    offenders, used = [], set()
    for p in _py(LENS):
        for mod in _imports(p):
            root = mod.split(".")[0]
            if root in ("phasemap", "scripts"):
                offenders.append(f"{p.name}: imports {mod}")
            elif root == "scanner":
                parts = mod.split(".")
                if len(parts) == 1:
                    continue                 # `from scanner import x` is checked as scanner.x
                top2 = ".".join(parts[:2])
                if top2 == LENS_PKG:
                    continue
                used.add(top2)
                if top2 not in ALLOWED_SCANNER_IMPORTS:
                    offenders.append(f"{p.name}: imports {mod} (not on the allowlist)")
    assert offenders == [], "\n  ".join(offenders)
    assert used == ALLOWED_SCANNER_IMPORTS, (
        f"on the allowlist and no longer imported (take it off): {ALLOWED_SCANNER_IMPORTS - used}")


@pytest.mark.parametrize("forbidden", FORBIDDEN_FOR_LENS)
def test_the_lens_cannot_reach_a_trade_deciding_module_even_transitively(forbidden):
    """Through the lens, the allowlisted modules and whatever THEY import.
    scanner.data growing an import of the bot would breach this fence without
    a lens file changing; only the closure sees that."""
    reach = _closure(_py(LENS))
    hits = sorted(m for m in reach if _is_under(m, forbidden))
    assert hits == [], f"scanner/best_buys reaches {forbidden}: {hits}"


def test_the_allowlists_own_closure_holds_no_bot_module():
    """The allowlist proved on its own, apart from what the lens imports today:
    every module on it, followed to the end, arrives at nothing forbidden and
    not at the lens. So an allowlisted import can never be the way round."""
    for name in sorted(ALLOWED_SCANNER_IMPORTS):
        for forbidden in FORBIDDEN_FOR_LENS:
            assert not _is_under(name, forbidden), (name, forbidden)
        assert not name.endswith((".vivek", ".scan", ".spec", ".conviction", ".run")), name
        target = _file_for(name)
        assert target is not None, f"{name} is not a module of this repo any more"
        reach = _closure([target])
        bad = sorted(m for m in reach for f in FORBIDDEN_FOR_LENS if _is_under(m, f))
        assert bad == [], f"{name} reaches {bad}"
        assert _reaches_lens(reach) == [], f"{name} reaches the lens: a loop"
    whole = _closure([_file_for(n) for n in ALLOWED_SCANNER_IMPORTS])
    assert whole <= {"scanner", "scanner.config", "scanner.data", "scanner.output",
                     "scanner.universe", "scanner.scanerrors", "scanner.indicators",
                     "scanner.time_stop", "scanner.sectorcache", "scanner.marketcaps",
                     "scanner.journal_common", "scanner.exchange_data"}, (
        f"the allowlist now pulls in more of the repo: {sorted(whole)}")


def test_the_lens_closure_is_the_allowlist_and_what_it_stands_on():
    reach = _closure(_py(LENS))
    assert {m for m in reach if _is_under(m, "scanner.broker")} == set()
    assert {m for m in reach if m.split(".")[0] in ("scripts", "phasemap")} == set()
    assert "scanner.best_buys.run" in reach and "scanner.config" in reach


# ---------------------------------------------------------------------------
# pure rules, one way out
# ---------------------------------------------------------------------------

# run.py is the RUNNER: it needs a clock (generated_at, which bar is forming),
# the network (the one fetch path) and the filesystem (the publish).
# __init__.py holds a docstring and the version. Everything else is ENGINE.
_NOT_ENGINE = ("run.py", "__init__.py")
_NETWORK = ("requests", "urllib", "urllib3", "http", "socket", "yfinance",
            "aiohttp", "httpx", "ccxt", "websocket")
_IO = ("time", "datetime", "zoneinfo", "random", "os", "sys", "pathlib", "io", "shutil",
       "pickle", "json", "gzip", "csv", "subprocess", "tempfile", "glob", "importlib")
_CLOCK_ATTRS = frozenset({"now", "utcnow", "today"})
_CLOCK_PATHS = frozenset({"time.time", "time.time_ns", "time.monotonic",
                          "time.perf_counter", "time.localtime", "time.gmtime"})
_FS_WRITERS = frozenset({
    "os.replace", "os.rename", "os.remove", "os.unlink", "os.makedirs",
    "os.mkdir", "os.open", "os.fdopen", "io.open", "gzip.open", "shutil.move",
    "shutil.copy", "shutil.copy2", "shutil.copyfile", "shutil.rmtree",
    "json.dump", "pickle.dump", "np.save", "np.savez", "numpy.save"})
_METHOD_WRITERS = frozenset({
    "write_text", "write_bytes", "to_csv", "to_json", "to_pickle", "to_parquet",
    "to_feather", "to_excel", "to_hdf", "mkdir", "unlink", "rmdir", "touch"})


def _engine_modules() -> list[pathlib.Path]:
    mods = [p for p in _py(LENS) if p.name not in _NOT_ENGINE]
    assert mods, "no engine modules - the purity gates are vacuous"
    return mods


def _clock_reads(tree: ast.AST) -> list[tuple[int, str]]:
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            path = ast.unparse(node)
            if node.attr in _CLOCK_ATTRS or path in _CLOCK_PATHS:
                out.append((node.lineno, path))
        elif isinstance(node, ast.Call):
            for a in node.args:
                if isinstance(a, ast.Constant) and isinstance(a.value, str) \
                        and a.value.strip().lower() in ("now", "today"):
                    out.append((node.lineno, ast.unparse(node)))
    return out


def _purity_offences(path: pathlib.Path, pkg: str | None = None) -> list[str]:
    offenders = []
    for mod in _imports(path, pkg=pkg):
        if mod.split(".")[0] in _NETWORK + _IO:
            offenders.append(f"{path.name}: imports {mod}")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for lineno, what in _clock_reads(tree):
        offenders.append(f"{path.name}:{lineno}: reads the clock via {what}")
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr == "random":
            offenders.append(f"{path.name}:{node.lineno}: {ast.unparse(node)}")
        if isinstance(node, ast.Attribute) and node.attr.startswith("read_"):
            offenders.append(f"{path.name}:{node.lineno}: file read {ast.unparse(node)}")
        if isinstance(node, ast.Call):
            f = node.func
            text = ast.unparse(f)
            name = getattr(f, "id", None) or getattr(f, "attr", None)
            if name in ("open", "print", "write_json", "input") or text in _FS_WRITERS or (
                    isinstance(f, ast.Attribute) and f.attr in _METHOD_WRITERS):
                offenders.append(f"{path.name}:{node.lineno}: {text}(...)")
    return offenders


def test_the_rules_and_the_chart_builder_are_pure():
    """engine.py and thumbs.py: same bars in, same answer out. No clock, no
    network, no file read or written, no random draw, not even a print. A rule
    that could read the date could not be replayed on yesterday's bars."""
    offenders = [o for p in _engine_modules() for o in _purity_offences(p)]
    assert offenders == [], "\n  ".join(offenders)
    # and what they do import is short enough to read
    for p in _engine_modules():
        roots = {m.split(".")[0] for m in _imports(p)}
        allowed = {"__future__", "typing", "numpy", "pandas", "scanner"}
        if p.name == "products.py":
            allowed = {"__future__", "re", "scanner"}       # it matches names, no bars
        assert roots <= allowed, (p.name, roots)
        ours = {".".join(m.split(".")[:2]) for m in _imports(p) if m.startswith("scanner.")}
        assert ours <= {"scanner.config", "scanner.indicators", LENS_PKG}, (p.name, ours)


def test_the_purity_gate_sees_each_thing_it_bans(tmp_path):
    for body in ("import datetime as dt\nx = dt.datetime.now()\n",
                 "import time\n", "import pandas as pd\nt = pd.Timestamp('now')\n",
                 "import pandas as pd\nd = pd.read_json('x')\n",
                 "import numpy as np\nr = np.random.default_rng()\n",
                 "f = open('x')\n", "import requests\n", "def f(p):\n    p.write_text('x')\n",
                 "print('x')\n", "from scanner import output\noutput.write_json('a', {})\n",
                 "import pathlib\n", "import yfinance\n"):
        probe = tmp_path / "probe.py"
        probe.write_text(body, encoding="utf-8")
        assert _purity_offences(probe, pkg=LENS_PKG), f"not caught: {body!r}"
    clean = tmp_path / "clean.py"
    clean.write_text("import numpy as np\nfrom scanner import config\nx = np.isfinite(1.0)\n",
                     encoding="utf-8")
    assert _purity_offences(clean, pkg=LENS_PKG) == []


def test_the_engine_set_is_what_the_gates_above_inspect():
    """`_NOT_ENGINE` is the only way out of the purity gates and holds exactly
    two files. A third name would exempt a real rule module."""
    assert _NOT_ENGINE == ("run.py", "__init__.py")
    assert {p.name for p in _engine_modules()} == {"engine.py", "thumbs.py", "products.py"}
    init = ast.parse((LENS / "__init__.py").read_text(encoding="utf-8"))
    kinds = {type(n).__name__ for n in init.body}
    assert kinds <= {"Expr", "ImportFrom", "Assign"}, f"__init__.py grew code: {kinds}"
    assert set(_imports(LENS / "__init__.py")) == {"scanner.config",
                                                   "scanner.config.BEST_BUYS_RULESET_VERSION"}


def test_the_lens_writes_only_through_output_write_json():
    """output.write_json is atomic and writes a non-finite number as null (a
    bare NaN token kills the whole file in the browser). No other write-shaped
    call exists in the package: two write_json calls, both in run.publish."""
    offenders, calls = [], []
    for p in _py(LENS):
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for fn in ast.walk(tree):
            if not isinstance(fn, ast.FunctionDef):
                continue
            for node in ast.walk(fn):
                if isinstance(node, ast.Call) and (
                        getattr(node.func, "id", None) or getattr(node.func, "attr", None)) == "write_json":
                    calls.append((p.name, fn.name, ast.unparse(node.func), ast.unparse(node.args[0])))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            f = node.func
            text = ast.unparse(f)
            name = getattr(f, "id", None) or getattr(f, "attr", None)
            if name == "open" or text in _FS_WRITERS or (
                    isinstance(f, ast.Attribute) and f.attr in _METHOD_WRITERS):
                offenders.append(f"{p.name}:{node.lineno}: {text}(...)")
    assert offenders == [], "\n  ".join(offenders)
    assert calls == [("run.py", "publish", "output.write_json", "out_path(market, timeframe)"),
                     ("run.py", "publish", "output.write_json", "charts_path(market, timeframe)")], calls
    src = (LENS / "run.py").read_text(encoding="utf-8")
    for banned in ("json.dump", "write_text(", "os.fdopen", "import json"):
        assert banned not in src, banned


def test_the_lens_publishes_only_into_its_own_directory():
    """public/data/best_buys/<market>.json and <market>_charts.json, read off
    the module's own declaration of where output goes."""
    from scanner.best_buys import run

    assert run.ROOT == ROOT
    assert run.OUT_DIR == ROOT / "public" / "data" / "best_buys"
    for market in config.BEST_BUYS_MARKETS:
        assert run.out_path(market).relative_to(ROOT).as_posix() \
            == f"public/data/best_buys/{market}.json"
        assert run.charts_path(market).relative_to(ROOT).as_posix() \
            == f"public/data/best_buys/{market}_charts.json"
    paths = {n for n in dir(run) if n.endswith("_path") and callable(getattr(run, n))}
    assert paths == {"out_path", "charts_path"}, paths
    # every path the runner builds hangs off OUT_DIR; ROOT is used for that and for a log line
    tree = ast.parse((LENS / "run.py").read_text(encoding="utf-8"))
    root_uses = [ast.unparse(n) for n in ast.walk(tree)
                 if isinstance(n, (ast.BinOp, ast.Call)) and "ROOT" in
                 {x.id for x in ast.walk(n) if isinstance(x, ast.Name)}
                 and (isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div))]
    assert root_uses and all(u.startswith("ROOT / 'public'") for u in root_uses), root_uses


def test_the_runner_names_no_other_published_file_and_no_signal_path():
    """Checked on string constants, so a docstring saying what the lens does
    NOT write cannot trip it while a path spelled in code can."""
    tree = ast.parse((LENS / "run.py").read_text(encoding="utf-8"))
    doc_ids = {id(n.body[0].value) for n in ast.walk(tree)
               if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef))
               and n.body and isinstance(n.body[0], ast.Expr)
               and isinstance(n.body[0].value, ast.Constant)}
    strings = [n.value for n in ast.walk(tree)
               if isinstance(n, ast.Constant) and isinstance(n.value, str)
               and id(n) not in doc_ids]
    code = " ".join(strings)
    for forbidden in ("_vivek.json", "_spec.json", "latest.json", "vivek_bot_book",
                      "bot_rules.json", "alert_history.json", "funnel_history.json",
                      "sector_map", "universe_cache", "edge_summary.json", "journal",
                      "phasemap", "momentum", "ignition", "backups", ".cache"):
        assert forbidden not in code, f"run.py names {forbidden}"
    for p in _py(LENS):
        src = p.read_text(encoding="utf-8")
        for bad in ('"journal', "'journal", '"data/', "'data/"):
            assert bad not in src, f"{p.name} names {bad}"


def test_the_runner_only_reads_the_sector_labels():
    """data/sector_map.json is a SIGNAL path: a sector-less row is exempt from
    the bot's sector cap, so a write there changes trades. The lens asks
    sectorcache for one market's labels and calls nothing else on it: never
    refresh (which asks Yahoo and saves), save_cache, enrich_rows (which
    writes into the rows it is handed) or main."""
    used = []
    for p in _py(LENS):
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and ast.unparse(node.value).endswith("sectorcache"):
                used.append((p.name, node.attr))
            if isinstance(node, ast.ImportFrom) and (node.module or "").endswith("sectorcache"):
                used += [(p.name, a.name) for a in node.names]
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("getattr", "setattr"):
                assert "sectorcache" not in ast.unparse(node), f"{p.name}:{node.lineno}"
    assert used == [("run.py", "sector_map_for")], used
    for p in _py(LENS):
        src = p.read_text(encoding="utf-8")
        for banned in ("save_cache", "refresh(", "enrich_rows", "CACHE_FILE", "PUBLIC_FILE",
                       "save_universe", "_save_cache"):
            assert banned not in src, f"{p.name} names {banned}"
    # the universe list is read through its one loader, and marketcaps not at all
    uni = {(p.name, n.attr) for p in _py(LENS)
           for n in ast.walk(ast.parse(p.read_text(encoding="utf-8")))
           if isinstance(n, ast.Attribute) and ast.unparse(n.value) == "suniverse"}
    assert uni == {("run.py", "load_universe")}, uni


def test_the_runner_prices_through_the_one_fetch_path_and_its_own_frame_cache():
    """data.fetch, never a second yfinance path; and the frame cache under the
    lens's own key, so it can never overwrite the scan's frames (which the bot
    marks its book on)."""
    src = (LENS / "run.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    sdata = sorted({n.attr for n in ast.walk(tree)
                    if isinstance(n, ast.Attribute) and ast.unparse(n.value) == "sdata"})
    assert sdata == ["_frame_age_days", "bar_is_forming", "completed_bars", "fetch",
                     "merge_with_cache"], sdata
    for p in _py(LENS):
        assert "yfinance" not in p.read_text(encoding="utf-8"), p.name
        assert "yfinance" not in _imports(p)
    merges = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
              and ast.unparse(n.func) == "sdata.merge_with_cache"]
    assert len(merges) == 1
    assert ast.unparse(merges[0].args[0]) == "f'best-buys-{market}'"
    for market in config.BEST_BUYS_MARKETS:
        assert f"best-buys-{market}" not in config.MARKETS


def test_every_print_in_the_lens_is_ascii_and_only_the_runner_prints():
    for p in _py(LENS):
        tree = ast.parse(p.read_text(encoding="utf-8"))
        prints = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
                  and getattr(n.func, "id", None) == "print"]
        if p.name != "run.py":
            assert prints == [], p.name
        for call in prints:
            for s in ast.walk(call):
                if isinstance(s, ast.Constant) and isinstance(s.value, str):
                    assert s.value.isascii(), f"{p.name}:{call.lineno}: {s.value!r}"
