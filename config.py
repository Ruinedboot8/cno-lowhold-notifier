"""All tunable settings live here, loaded from a `.env` file.

Nothing in this project is hardcoded except sensible defaults. Change behaviour
by editing `.env`, never by editing code. See `.env.example` for every key.

Settings are grouped: shared keys (sportsbook, notifier, polling) apply to every
tool; per-tool keys are namespaced by prefix — LOWHOLD_*, FREEBET_*, BOOST_*,
RISKFREE_* — so the flat .env file stays readable as tools were added.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

# Load .env from the project folder into environment variables (once, on import).
load_dotenv()

# Hedge books you can actually bet in Massachusetts. Any opportunity whose HEDGE
# book isn't on this list gets dropped before alerting, so you're never pinged for
# a hedge you can't place. Edit via HEDGE_BOOK_WHITELIST in .env. Verify each book's
# current MA status yourself — this changes over time.
DEFAULT_HEDGE_WHITELIST = ["DraftKings", "FanDuel", "BetMGM", "Caesars", "Fanatics"]


# ---- small typed readers so a bad .env value fails loudly, not silently -------
def _str(key: str, default: str) -> str:
    return os.getenv(key, default)


def _int(key: str, default: int) -> int:
    raw = os.getenv(key)
    return default if raw is None or raw == "" else int(raw)


def _opt_int(key: str, default):
    """Like _int, but a key that's PRESENT-but-BLANK means 'no filter' (None).
    Key absent -> default. Use for filters CNO treats as optional (odds, liquidity)."""
    raw = os.getenv(key)
    if raw is None:
        return default          # key not in .env at all -> keep the default
    # tolerate a stray inline "# comment" that dotenv leaves on a blank value
    raw = raw.split("#", 1)[0].strip()
    if raw == "":
        return None             # key present but blank -> no filter
    return int(raw)


def _float(key: str, default: float) -> float:
    raw = os.getenv(key)
    return default if raw is None or raw == "" else float(raw)


def _bool(key: str, default: bool) -> bool:
    raw = os.getenv(key)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on", "y")


def _list(key: str, default: list) -> list:
    """Comma-separated env value -> list of trimmed names.
    Key absent -> use default. Key present but empty -> [] (means 'allow all')."""
    raw = os.getenv(key)
    if raw is None:
        return list(default)
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass
class LowHoldCfg:
    enabled: bool
    min_odds: "int | None"       # None = no minimum-odds filter (blank in .env)
    max_odds: "int | None"       # None = no maximum-odds filter
    min_liquidity: "int | None"  # None = no liquidity filter
    mainlines_only: bool
    sort_by: str            # "Value%" or "ROI%"
    max_results: int
    min_value_pct: float    # a row alerts if Value% >= this OR ROI% >= min_roi_pct
    min_roi_pct: float


@dataclass
class FreeBetCfg:
    enabled: bool
    mainlines_only: bool
    max_results: int
    min_conversion_pct: float   # alert if Conversion% (column 0) >= this


@dataclass
class OddsBoostCfg:
    enabled: bool
    boost_pct: float        # size of YOUR profit-boost promo, e.g. 50 for +50%
    boost_type: str         # "profit" (also "full" / "surge" exist)
    mainlines_only: bool
    max_results: int
    min_hv_pct: float       # alert if HV% (column 0 — Odds Boost's conversion metric) >= this


@dataclass
class RiskFreeCfg:
    enabled: bool
    reward: str             # e.g. "100%" — MUST carry a % or $ or CNO returns nothing
    conversion: str         # "freebet" (70%), "sitecredit" (100%), or "custom"
    mainlines_only: bool
    max_results: int
    min_conversion_pct: float   # alert if Conversion% (column 0) >= this


@dataclass
class Config:
    # --- shared: which single sportsbook, one book at a time ---
    sportsbook: str          # human name, e.g. "FanDuel" (resolved to a value at fetch time)

    # --- shared: which single tool to watch (one tool at a time) ---
    # Name/tag of the one tool to poll: "Low Hold", "Free Bet", "Odds Boost",
    # "Risk-Free". Blank = advanced mode: poll every tool whose *_ENABLED is true.
    active_tool: str

    # --- shared: Massachusetts actionability filter (applies to every tool) ---
    hedge_book_whitelist: list

    # --- shared: dedup / re-alert ---
    improve_delta: float     # re-alert a seen opp only if its metric climbs by >= this

    # --- shared: polling ---
    poll_interval: int       # seconds to sleep between full round-robin cycles
    stagger_seconds: int     # gentle gap between tools within one cycle
    max_backoff: int
    request_timeout: int
    user_agent: str

    # --- shared: notifications ---
    notifier: str
    telegram_bot_token: str
    telegram_chat_id: str

    # --- shared: logging ---
    log_file: str

    # --- per-tool ---
    lowhold: LowHoldCfg
    freebet: FreeBetCfg
    oddsboost: OddsBoostCfg
    riskfree: RiskFreeCfg


def load_config() -> Config:
    return Config(
        sportsbook=_str("SPORTSBOOK", "FanDuel"),
        active_tool=_str("ACTIVE_TOOL", "Low Hold"),
        hedge_book_whitelist=_list("HEDGE_BOOK_WHITELIST", DEFAULT_HEDGE_WHITELIST),
        improve_delta=_float("IMPROVE_DELTA", 0.5),
        poll_interval=_int("POLL_INTERVAL", 45),
        stagger_seconds=_int("STAGGER_SECONDS", 3),
        max_backoff=_int("MAX_BACKOFF", 600),
        request_timeout=_int("REQUEST_TIMEOUT", 45),
        user_agent=_str(
            "USER_AGENT",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) CNO-Notifier/2.0",
        ),
        notifier=_str("NOTIFIER", "telegram").lower(),
        telegram_bot_token=_str("TELEGRAM_BOT_TOKEN", ""),
        telegram_chat_id=_str("TELEGRAM_CHAT_ID", ""),
        log_file=_str("LOG_FILE", "cno_notifier.log"),
        lowhold=LowHoldCfg(
            enabled=_bool("LOWHOLD_ENABLED", True),
            min_odds=_opt_int("MIN_ODDS", -300),
            max_odds=_opt_int("MAX_ODDS", 100),
            min_liquidity=_opt_int("MIN_LIQUIDITY", 1000),
            mainlines_only=_bool("MAINLINES_ONLY", True),
            sort_by=_str("SORT_BY", "Value%"),
            max_results=_int("MAX_RESULTS", 100),
            min_value_pct=_float("MIN_VALUE_PCT", 0.0),
            min_roi_pct=_float("MIN_ROI_PCT", 0.0),
        ),
        freebet=FreeBetCfg(
            enabled=_bool("FREEBET_ENABLED", True),
            mainlines_only=_bool("FREEBET_MAINLINES_ONLY", True),
            max_results=_int("FREEBET_MAX_RESULTS", 25),
            min_conversion_pct=_float("FREEBET_MIN_CONVERSION_PCT", 0.0),
        ),
        oddsboost=OddsBoostCfg(
            enabled=_bool("BOOST_ENABLED", True),
            boost_pct=_float("BOOST_PCT", 50.0),
            boost_type=_str("BOOST_TYPE", "profit").strip().lower(),
            mainlines_only=_bool("BOOST_MAINLINES_ONLY", True),
            max_results=_int("BOOST_MAX_RESULTS", 25),
            min_hv_pct=_float("BOOST_MIN_HV_PCT", 0.0),
        ),
        riskfree=RiskFreeCfg(
            enabled=_bool("RISKFREE_ENABLED", True),
            reward=_str("RISKFREE_REWARD", "100%"),
            conversion=_str("RISKFREE_CONVERSION", "freebet").strip().lower(),
            mainlines_only=_bool("RISKFREE_MAINLINES_ONLY", True),
            max_results=_int("RISKFREE_MAX_RESULTS", 25),
            min_conversion_pct=_float("RISKFREE_MIN_CONVERSION_PCT", 0.0),
        ),
    )
