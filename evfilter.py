"""The +EV trigger (Milestone 2).

A row "qualifies" if it clears EITHER floor:

    value_pct >= MIN_VALUE_PCT   OR   roi_pct >= MIN_ROI_PCT

Both floors default to 0.0 (only genuinely positive-EV rows). But either can be
set to a negative number in `.env` — e.g. MIN_ROI_PCT=-0.5 — so that on quiet
days, when nothing is truly +EV, you still get pinged on the least-bad holds
(anything with ROI% at or above -0.5%).
"""
from __future__ import annotations

import logging

from config import Config
from models import Opportunity

log = logging.getLogger(__name__)


def apply_hedge_whitelist(records: list[Opportunity], cfg: Config) -> list[Opportunity]:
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
        log.info("Whitelist: dropped %d of %d (hedge book not in MA list %s)",
                 dropped, len(records), cfg.hedge_book_whitelist)
    return kept


def qualifies(opp: Opportunity, cfg: Config) -> bool:
    return opp.value_pct >= cfg.min_value_pct or opp.roi_pct >= cfg.min_roi_pct


def find_positive_ev(records: list[Opportunity], cfg: Config) -> list[Opportunity]:
    """Return only the rows that clear a floor. Logs the total-vs-passed count."""
    passed = [o for o in records if qualifies(o, cfg)]
    log.info(
        "Filter: %d rows fetched, %d passed (Value%%>=%.2f OR ROI%%>=%.2f)",
        len(records), len(passed), cfg.min_value_pct, cfg.min_roi_pct,
    )
    return passed
