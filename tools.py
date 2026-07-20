"""One `ToolSpec` per CNO tool: everything that differs between the four tools,
in one place. The generic fetcher (`fetcher.py`) reads a ToolSpec and knows how
to poll that tool — so adding/adjusting a tool means editing data here, not code.

All four tools share the same ASP.NET page mechanics (GET -> set fields -> press
Update -> POST -> parse GridView1) and the same result columns; a ToolSpec just
says which URL, which sportsbook dropdown, which extra filter fields to set, and
what counts as a qualifying (alert-worthy) row.

Fixed choices baked in as constants below (they match the settings you use and
rarely change): Devig = Liquidity-Weighted Worst-case, Profit Strategy = Hedge.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from config import Config
from models import Signal

BASE = "https://crazyninjaodds.com/site/tools/"

# --- ASP.NET control-name fragments (matched by substring, robust to prefixes) --
F_SB_LOWHOLD = "DropDownListSportsbookSite_All"     # low-hold's sportsbook dropdown
F_SB_PROMO = "DropDownListSportsbookSite_NonDFS"    # the other tools' dropdown
F_DEVIG = "DropDownListDevigMethod"
F_PROFIT = "DropDownListProfitStrategy"
F_SORTBY = "DropDownListSortBy"
F_MAX_RESULTS = "TextBoxMaximumResultCount"
F_MIN_ODDS = "TextBoxMinimumOdds"
F_MAX_ODDS = "TextBoxMaximumOdds"
F_MIN_LIQ = "TextBoxMinimumLiquidity"
F_MAIN = "CheckBoxIsMain"                # the "Mainlines Only" toggle
F_HEDGE_MAIN = "CheckBoxHedgeBook_IsMain"
F_BOOST_TYPE = "RadioButtonListOddsBoostType"           # profit / full / surge
F_BOOST_PCT = "TextBoxBoostPercentage"
F_REWARD = "TextBoxReward"
F_CONVERSION = "RadioButtonListFreeCreditConversionRate"  # freebet / sitecredit / custom

# Fixed dropdown values (verified against the live pages during recon).
DEVIG_LIQ_WORSTCASE = "0"
PROFIT_HEDGE = "0"
SORT_VALUE_PRIMARY = "1"   # Value% / Conversion% / HV% (column 0)
SORT_VALUE_EV = "2"        # EV% / ROI% (column 1)

# Low-hold's own Sort-By mapping (it labels column 0 "Value%", column 1 "ROI%").
_LOWHOLD_SORT = {"value%": "1", "value": "1", "roi%": "2", "roi": "2"}


@dataclass
class ToolSpec:
    name: str                       # human name, e.g. "Free Bet Converter"
    tag: str                        # short alert tag, e.g. "Free Bet"
    url: str
    sportsbook_fragment: str        # which sportsbook dropdown this page uses
    metric_name: str                # column 0 label: "Value%" / "Conversion%" / "HV%"
    ev_label: str                   # column 1 label: "ROI%" or "EV%"
    static_filters: dict            # fragment -> value to set every poll
    mainline_fragments: list        # checkboxes to tick when mainlines_only is on
    mainlines_only: bool
    max_results: int
    qualifies: Callable[[Signal], bool]  # does this row deserve an alert?
    extra_note: str = ""            # optional line shown in the startup log
    _warnings: list = field(default_factory=list)


def _blank_if_none(x) -> str:
    """Config value -> form value. None means 'no filter', which for CNO's
    optional boxes is just an empty string (same as leaving the box blank)."""
    return "" if x is None else str(x)


def _lowhold_spec(cfg: Config) -> ToolSpec:
    c = cfg.lowhold
    return ToolSpec(
        name="Low Hold",
        tag="Low Hold",
        url=BASE + "low-hold.aspx",
        sportsbook_fragment=F_SB_LOWHOLD,
        metric_name="Value%",
        ev_label="ROI%",
        static_filters={
            F_MIN_ODDS: _blank_if_none(c.min_odds),
            F_MAX_ODDS: _blank_if_none(c.max_odds),
            F_MIN_LIQ: _blank_if_none(c.min_liquidity),
            F_MAX_RESULTS: str(c.max_results),
            F_SORTBY: _LOWHOLD_SORT.get(c.sort_by.strip().lower(), "1"),
        },
        mainline_fragments=[F_MAIN, F_HEDGE_MAIN],
        mainlines_only=c.mainlines_only,
        max_results=c.max_results,
        # Low Hold keeps its original rule: alert if EITHER floor is cleared.
        qualifies=lambda s: (s.metric_pct >= c.min_value_pct
                             or s.ev_pct >= c.min_roi_pct),
        extra_note=f"floors Value%>={c.min_value_pct:g} OR ROI%>={c.min_roi_pct:g}",
    )


def _freebet_spec(cfg: Config) -> ToolSpec:
    c = cfg.freebet
    return ToolSpec(
        name="Free Bet Converter",
        tag="Free Bet",
        url=BASE + "free-bet-converter.aspx",
        sportsbook_fragment=F_SB_PROMO,
        metric_name="Conversion%",
        ev_label="EV%",
        static_filters={
            F_DEVIG: DEVIG_LIQ_WORSTCASE,
            F_PROFIT: PROFIT_HEDGE,
            F_SORTBY: SORT_VALUE_PRIMARY,   # sort by Conversion% (best conversions first)
            F_MAX_RESULTS: str(c.max_results),
        },
        mainline_fragments=[F_MAIN],
        mainlines_only=c.mainlines_only,
        max_results=c.max_results,
        # You care about Conversion% (column 0), not EV%.
        qualifies=lambda s: s.metric_pct >= c.min_conversion_pct,
        extra_note=f"floor Conversion%>={c.min_conversion_pct:g}",
    )


def _oddsboost_spec(cfg: Config) -> ToolSpec:
    c = cfg.oddsboost
    spec = ToolSpec(
        name="Odds Boost",
        tag="Odds Boost",
        url=BASE + "odds-boost.aspx",
        sportsbook_fragment=F_SB_PROMO,
        metric_name="HV%",
        ev_label="EV%",
        static_filters={
            F_DEVIG: DEVIG_LIQ_WORSTCASE,
            F_PROFIT: PROFIT_HEDGE,
            F_SORTBY: SORT_VALUE_PRIMARY,   # sort by HV% (Odds Boost's conversion metric)
            F_MAX_RESULTS: str(c.max_results),
            F_BOOST_TYPE: c.boost_type,     # "profit"
            F_BOOST_PCT: f"{c.boost_pct:g}",  # REQUIRED: your promo's boost size
        },
        mainline_fragments=[F_MAIN],
        mainlines_only=c.mainlines_only,
        max_results=c.max_results,
        # Odds Boost has no Conversion% column; HV% (column 0) is its equivalent.
        qualifies=lambda s: s.metric_pct >= c.min_hv_pct,
        extra_note=f"{c.boost_type} boost {c.boost_pct:g}%, floor HV%>={c.min_hv_pct:g}",
    )
    if c.boost_pct <= 0:
        spec._warnings.append(
            "BOOST_PCT is 0 — Odds Boost needs your promo's boost size (e.g. BOOST_PCT=50) "
            "or CNO returns no results.")
    return spec


def _riskfree_spec(cfg: Config) -> ToolSpec:
    c = cfg.riskfree
    spec = ToolSpec(
        name="Risk-Free Bet",
        tag="Risk-Free",
        url=BASE + "risk-free-bet.aspx",
        sportsbook_fragment=F_SB_PROMO,
        metric_name="Conversion%",
        ev_label="EV%",
        static_filters={
            F_DEVIG: DEVIG_LIQ_WORSTCASE,
            F_PROFIT: PROFIT_HEDGE,
            F_SORTBY: SORT_VALUE_PRIMARY,   # sort by Conversion% (best conversions first)
            F_MAX_RESULTS: str(c.max_results),
            F_CONVERSION: c.conversion,     # "freebet" (70%)
            F_REWARD: c.reward,             # REQUIRED: must carry % or $, e.g. "100%"
        },
        mainline_fragments=[F_MAIN],
        mainlines_only=c.mainlines_only,
        max_results=c.max_results,
        # You care about Conversion% (column 0), not EV%.
        qualifies=lambda s: s.metric_pct >= c.min_conversion_pct,
        extra_note=f"{c.conversion} reward {c.reward}, floor Conversion%>={c.min_conversion_pct:g}",
    )
    if not any(ch in c.reward for ch in "%$"):
        spec._warnings.append(
            f"RISKFREE_REWARD={c.reward!r} has no % or $ — CNO returns no results "
            "unless it does (e.g. RISKFREE_REWARD=100%).")
    return spec


# Registry: (config-enabled-flag getter, spec builder). Order = polling order.
_BUILDERS = [
    (lambda cfg: cfg.lowhold.enabled, _lowhold_spec),
    (lambda cfg: cfg.freebet.enabled, _freebet_spec),
    (lambda cfg: cfg.oddsboost.enabled, _oddsboost_spec),
    (lambda cfg: cfg.riskfree.enabled, _riskfree_spec),
]


def all_specs(cfg: Config) -> list[ToolSpec]:
    """Build every tool's spec, regardless of enabled/active settings."""
    return [build(cfg) for _enabled, build in _BUILDERS]


def match_specs(specs: list[ToolSpec], query: str) -> list[ToolSpec]:
    """Specs matching the query (case/space-insensitive). An exact tag/name match
    wins outright (so 'Free Bet' doesn't also match 'Risk-Free Bet'); otherwise
    fall back to a partial (substring) match."""
    q = " ".join(query.split()).lower()
    exact = [s for s in specs if q == s.tag.lower() or q == s.name.lower()]
    if exact:
        return exact
    return [s for s in specs if q in s.tag.lower() or q in s.name.lower()]


def build_specs(cfg: Config) -> list[ToolSpec]:
    """Which tools to poll.

    Normal mode: watch exactly ONE tool — the one named in ACTIVE_TOOL. Switch
    tools by changing that single .env value, just like SPORTSBOOK.

    Advanced mode: leave ACTIVE_TOOL blank to poll every tool whose *_ENABLED flag
    is true (the round-robin loop).
    """
    specs = all_specs(cfg)
    if cfg.active_tool.strip():
        matches = match_specs(specs, cfg.active_tool)
        if len(matches) == 1:
            return matches
        names = ", ".join(s.tag for s in specs)
        if not matches:
            raise ValueError(
                f"ACTIVE_TOOL={cfg.active_tool!r} matches no tool. Options: {names}")
        raise ValueError(
            f"ACTIVE_TOOL={cfg.active_tool!r} is ambiguous "
            f"({', '.join(s.tag for s in matches)}). Use one exact name.")
    # blank -> advanced multi-tool mode via the *_ENABLED flags
    return [build(cfg) for enabled, build in _BUILDERS if enabled(cfg)]
