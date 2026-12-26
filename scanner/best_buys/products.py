"""Which names are funds and trusts (owner, 2026-12-26: "Leave funds and trusts
out"). Kept apart from engine.py: the engine reads bars, this reads a name and
a sector label. Pure: no clock, no file, no network. The word lists are in
scanner/config.py (BEST_BUYS_FUND_*, copies of the bot's, held to it by
tests/test_best_buys_products.py); the patterns are config.PRODUCT_NAME_PATTERNS.
"""
from __future__ import annotations

import re

from scanner import config

_FUND_WORD_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(k) for k in config.BEST_BUYS_FUND_NAME_KEYWORDS) + r")\b")
# "... Investments Limited" is a listed investment company only under a blank or
# financial sector label (Premier Investments is a retailer): the bot's own split.
_LIC_RES = tuple(re.compile(p) for p in config.VIVEK_BOT_LIC_PATTERNS)
_LIC_SECTORS = frozenset(config.VIVEK_BOT_LIC_SECTORS)
_PRODUCT_RES = tuple(re.compile(p) for p in config.PRODUCT_NAME_PATTERNS
                     if p not in config.VIVEK_BOT_LIC_PATTERNS)
# Listing classes said at the end of the name ("... - Business Development Company").
_CLASS_RES = tuple(re.compile(p) for p in config.VIVEK_BOT_PRODUCT_CLASS_PATTERNS)


def is_product(name, sector="", symbol=None, market=None) -> bool:
    """A fund, trust, REIT, ETF, LIC, preferred line, note or warrant: left out
    of the list (config.BEST_BUYS_EXCLUDE_PRODUCTS). Read off the name (whole
    words) and the sector label; a blank sector is not one. With a symbol and
    a market, also the property trusts and lending funds listed as plain
    shares that no name or label gives away (config.VIVEK_BOT_REFUSE_SYMBOLS).
    Anything that cannot be read is not a product: a missed fund is a row he
    can hide, a false hit hides a real share."""
    try:
        nm = str(name or "").upper()
        sec = str(sector or "").strip().lower()
        if any(h in sec for h in config.BEST_BUYS_FUND_SECTOR_HINTS):
            return True
        if sec in config.BEST_BUYS_NON_OPERATING_SECTORS:
            return True
        if _FUND_WORD_RE.search(nm):
            return True
        if any(rx.search(nm) for rx in _PRODUCT_RES) or any(rx.search(nm) for rx in _CLASS_RES):
            return True
        if sec in _LIC_SECTORS and any(rx.search(nm) for rx in _LIC_RES):
            return True
        table = (config.VIVEK_BOT_REFUSE_SYMBOLS or {}).get(market) or {}
        return str(symbol or "").strip().upper() in table
    except Exception:                                  # noqa: BLE001
        return False
