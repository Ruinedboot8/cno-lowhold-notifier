"""Filtering: the Massachusetts hedge whitelist, and the per-tool alert trigger.

Each tool defines its own "qualifies" rule in its ToolSpec (see tools.py):
  - Low Hold alerts if Value% >= floor OR ROI% >= floor.
  - The promo tools (Free Bet / Odds Boost / Risk-Free) alert if EV% >= floor.

Both floors default to 0.0 (only genuinely positive rows); either can be set to a
negative number in `.env` on quiet days to catch the least-bad opportunities.
"""
from __future__ import annotations

import logging

from config import Config
from models import Signal
from tools import ToolSpec

log = logging.getLogger(__name__)


def apply_hedge_whitelist(records: list[Signal], cfg: Config) -> list[Signal]:
    """Drop opportunities whose HEDGE book isn't one you can bet in MA.

    An empty whitelist means 'allow all' (filter off). Matching is case-insensitive
    but otherwise exact, so use CNO's exact book names (e.g. 'BetMGM', not 'MGM').
    """
    if not cfg.hedge_book_whitelist:
        return records  # whitelist off
    allowed = {b.strip().lower() for b in cfg.hedge_book_whitelist}
    kept = [o for o in records if o.hedge_book.strip().lower() in allowed]
    dropped = len(records) - len(kept)
    if dropped:
        log.info("[%s] Whitelist: dropped %d of %d (hedge book not in MA list)",
                 records[0].tool if records else "?", dropped, len(records))
    return kept


def find_qualifying(records: list[Signal], spec: ToolSpec) -> list[Signal]:
    """Return only the rows that clear this tool's alert floor."""
    passed = [o for o in records if spec.qualifies(o)]
    log.info("[%s] Filter: %d rows fetched, %d passed (%s)",
             spec.tag, len(records), len(passed), spec.extra_note)
    return passed
