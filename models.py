"""Data model for a single low-hold opportunity (Milestone 1).

One `Opportunity` = one row of the CNO Low Hold table, cleaned up into typed
Python fields so the rest of the program never has to touch raw HTML.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional


def _to_float_pct(text: str) -> float:
    """'-2.38%' -> -2.38 . Raises ValueError if there's no number in there."""
    m = re.search(r"-?\d+(?:\.\d+)?", text.replace(",", ""))
    if not m:
        raise ValueError(f"no number found in percent cell: {text!r}")
    return float(m.group(0))


def _parse_odds_and_liquidity(text: str) -> tuple[str, Optional[float]]:
    """The hedge-odds cell looks like '+239 ($1,572)' or sometimes just '+200'.

    Returns (odds_string, liquidity_or_None). We keep the odds as a string
    because American odds like '+239' / '-260' read better verbatim in alerts.
    """
    text = text.strip()
    odds_m = re.search(r"[+-]?\d+", text)
    odds = odds_m.group(0) if odds_m else text
    liq_m = re.search(r"\(\$([\d,]+)\)", text)
    liquidity = float(liq_m.group(1).replace(",", "")) if liq_m else None
    return odds, liquidity


@dataclass
class Opportunity:
    """A single low-hold row. Field order mirrors the CNO table columns."""

    value_pct: float          # e.g. -2.38  (positive is what we hunt for)
    roi_pct: float            # e.g. -1.69
    event_datetime: str       # raw UTC string from CNO, e.g. '7/5/2026 8:00:00 PM'
    sport: str
    league: str
    event: str                # 'Norway @ Brazil'
    market: str               # 'Moneyline'
    low_hold_name: str        # the DraftKings side, e.g. 'Brazil'
    low_hold_odds: str        # '-260'
    low_hold_book: str        # 'DraftKings'
    hedge_name: str           # 'Norway'
    hedge_odds: str           # '+239'
    hedge_book: str           # 'Novig'
    hedge_liquidity: Optional[float] = None  # 1572.0, or None if not shown

    def fingerprint(self) -> str:
        """A stable ID for this opportunity so we don't re-alert on it every cycle.

        Deliberately excludes odds/value so that small line wiggles on the *same*
        opportunity don't look like a brand-new one. Improvement in value is
        handled separately by the alert tracker.
        """
        parts = [
            self.event,
            self.market,
            self.low_hold_name,
            self.low_hold_book,
            self.hedge_name,
            self.hedge_book,
        ]
        return " | ".join(p.strip() for p in parts)

    @classmethod
    def from_cells(cls, cells: list[str]) -> "Opportunity":
        """Build an Opportunity from the 14 stripped <td> strings of one row.

        Column order (from the CNO table header):
        0 Value%  1 ROI%  2 Calc(button)  3 Date  4 Sport  5 League  6 Event
        7 Market  8 LowHoldName  9 LowHoldOdds  10 LowHoldBook
        11 HedgeName  12 HedgeOdds  13 HedgeBook
        """
        if len(cells) < 14:
            raise ValueError(f"expected 14 cells, got {len(cells)}: {cells!r}")
        hedge_odds, hedge_liq = _parse_odds_and_liquidity(cells[12])
        return cls(
            value_pct=_to_float_pct(cells[0]),
            roi_pct=_to_float_pct(cells[1]),
            event_datetime=cells[3].strip(),
            sport=cells[4].strip(),
            league=cells[5].strip(),
            event=cells[6].strip(),
            market=cells[7].strip(),
            low_hold_name=cells[8].strip(),
            low_hold_odds=cells[9].strip(),
            low_hold_book=cells[10].strip(),
            hedge_name=cells[11].strip(),
            hedge_odds=hedge_odds,
            hedge_book=cells[13].strip(),
            hedge_liquidity=hedge_liq,
        )
