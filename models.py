"""Data model for one opportunity row, shared by every CNO tool.

Reconnaissance showed all four tools (Low Hold, Free Bet Converter, Odds Boost,
Risk-Free Bet) return the SAME table shape:

    0 metric%   1 EV/ROI%   2 Calc(button)   3 Date   4 Sport   5 League
    6 Event     7 Market    8 PrimaryName    9 PrimaryOdds  10 PrimaryBook
    11 HedgeName 12 HedgeOdds 13 HedgeBook   [14 EV Hit%]   <- col 14 only on
                                                              the 3 promo tools

Low Hold is the 14-column variant (no EV-Hit% column); the promo tools add it.
Because the layout is identical we use ONE `Signal` record for all of them, with
`metric_name` / `ev_label` telling us what columns 0 and 1 mean for that tool
(e.g. Low Hold -> Value% / ROI% ; Free Bet -> Conversion% / EV%).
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
class Signal:
    """One opportunity row from any CNO tool, cleaned into typed fields.

    `tool` and `book` tag which tool and sportsbook it came from so alerts read
    like `[Free Bet | FanDuel] ...`. `metric_pct`/`ev_pct` are columns 0/1, and
    `metric_name`/`ev_label` say what they are for this tool.
    """

    tool: str                 # tag, e.g. "Low Hold", "Free Bet", "Odds Boost"
    book: str                 # the configured sportsbook, e.g. "FanDuel"
    metric_name: str          # what column 0 is: "Value%" / "Conversion%" / "HV%"
    ev_label: str             # what column 1 is: "ROI%" or "EV%"

    metric_pct: float         # column 0 value (positive is good)
    ev_pct: float             # column 1 value
    event_datetime: str       # raw UTC string from CNO
    sport: str
    league: str
    event: str                # 'Norway @ Brazil'
    market: str               # 'Moneyline'
    primary_name: str         # the side you bet on YOUR book, e.g. 'Brazil'
    primary_odds: str         # '-260'
    primary_book: str         # 'FanDuel'
    hedge_name: str           # 'Norway'
    hedge_odds: str           # '+239'
    hedge_book: str           # 'Novig'
    hedge_liquidity: Optional[float] = None   # 1572.0, or None if not shown
    ev_hit_pct: Optional[float] = None        # col 14 on promo tools, else None

    def fingerprint(self) -> str:
        """A stable ID so we don't re-alert on the same opportunity every cycle.

        Includes the tool tag so the same game showing up on two different tools
        counts as two separate opportunities. Deliberately excludes odds/value so
        small line wiggles on the *same* opportunity don't look brand-new;
        improvement is handled separately by the alert tracker.
        """
        parts = [
            self.tool,
            self.event,
            self.market,
            self.primary_name,
            self.primary_book,
            self.hedge_name,
            self.hedge_book,
        ]
        return " | ".join(p.strip() for p in parts)

    @classmethod
    def from_cells(cls, cells: list[str], *, tool: str, book: str,
                   metric_name: str, ev_label: str) -> "Signal":
        """Build a Signal from the stripped <td> strings of one results row.

        Works for both the 14-column (Low Hold) and 15-column (promo tools)
        layouts — columns 0-13 are identical; column 14 (EV Hit%) is optional.
        """
        if len(cells) < 14:
            raise ValueError(f"expected >=14 cells, got {len(cells)}: {cells!r}")
        hedge_odds, hedge_liq = _parse_odds_and_liquidity(cells[12])
        ev_hit = None
        if len(cells) >= 15 and cells[14].strip():
            try:
                ev_hit = _to_float_pct(cells[14])
            except ValueError:
                ev_hit = None
        return cls(
            tool=tool,
            book=book,
            metric_name=metric_name,
            ev_label=ev_label,
            metric_pct=_to_float_pct(cells[0]),
            ev_pct=_to_float_pct(cells[1]),
            event_datetime=cells[3].strip(),
            sport=cells[4].strip(),
            league=cells[5].strip(),
            event=cells[6].strip(),
            market=cells[7].strip(),
            primary_name=cells[8].strip(),
            primary_odds=cells[9].strip(),
            primary_book=cells[10].strip(),
            hedge_name=cells[11].strip(),
            hedge_odds=hedge_odds,
            hedge_book=cells[13].strip(),
            hedge_liquidity=hedge_liq,
            ev_hit_pct=ev_hit,
        )
