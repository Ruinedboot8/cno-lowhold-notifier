"""All tunable settings live here, loaded from a `.env` file (Milestone 5).

Nothing in this project is hardcoded except sensible defaults. Change behaviour
by editing `.env`, never by editing code. See `.env.example` for every key.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

# Load .env from the project folder into environment variables (once, on import).
load_dotenv()

CNO_LOW_HOLD_URL = "https://crazyninjaodds.com/site/tools/low-hold.aspx"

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
class Config:
    # --- CNO filter (mirrors the boxes on the Low Hold page) ---
    cno_url: str
    sportsbook: str          # human name, e.g. "DraftKings" (resolved to a dropdown value at fetch time)
    min_odds: int            # e.g. -300
    max_odds: int            # e.g. 100
    min_liquidity: int       # e.g. 1000
    mainlines_only: bool     # ticks both the low-hold AND hedge "main line" boxes
    sort_by: str             # "Value%" or "ROI%"
    max_results: int         # cap on rows requested (list comes best-first, so the top is what matters)

    # --- the +EV trigger (Milestone 2) ---
    # A row qualifies if EITHER floor is cleared. Set either to a negative number
    # (e.g. -1.0) on quiet days to catch near-break-even holds; 0.0 = only real +EV.
    min_value_pct: float
    min_roi_pct: float

    # --- Massachusetts actionability filter ---
    # Drop any opportunity whose HEDGE book isn't one you can bet in MA.
    # Empty list = whitelist off (allow every hedge book).
    hedge_book_whitelist: list

    # --- dedup / re-alert (Milestone 3) ---
    improve_delta: float     # re-alert an already-seen opp only if its Value% climbs by >= this many points

    # --- polling ---
    poll_interval: int       # seconds between polls
    max_backoff: int         # cap on the politeness back-off after repeated network failures
    request_timeout: int
    user_agent: str

    # --- notifications (Milestone 4) ---
    notifier: str            # "telegram" or "console"
    telegram_bot_token: str
    telegram_chat_id: str

    # --- logging ---
    log_file: str


def load_config() -> Config:
    return Config(
        cno_url=_str("CNO_URL", CNO_LOW_HOLD_URL),
        sportsbook=_str("SPORTSBOOK", "DraftKings"),
        min_odds=_int("MIN_ODDS", -300),
        max_odds=_int("MAX_ODDS", 100),
        min_liquidity=_int("MIN_LIQUIDITY", 1000),
        mainlines_only=_bool("MAINLINES_ONLY", True),
        sort_by=_str("SORT_BY", "Value%"),
        max_results=_int("MAX_RESULTS", 100),
        min_value_pct=_float("MIN_VALUE_PCT", 0.0),
        min_roi_pct=_float("MIN_ROI_PCT", 0.0),
        hedge_book_whitelist=_list("HEDGE_BOOK_WHITELIST", DEFAULT_HEDGE_WHITELIST),
        improve_delta=_float("IMPROVE_DELTA", 0.5),
        poll_interval=_int("POLL_INTERVAL", 45),
        max_backoff=_int("MAX_BACKOFF", 600),
        request_timeout=_int("REQUEST_TIMEOUT", 45),
        user_agent=_str(
            "USER_AGENT",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) CNO-LowHold-Notifier/1.0",
        ),
        notifier=_str("NOTIFIER", "telegram").lower(),
        telegram_bot_token=_str("TELEGRAM_BOT_TOKEN", ""),
        telegram_chat_id=_str("TELEGRAM_CHAT_ID", ""),
        log_file=_str("LOG_FILE", "cno_notifier.log"),
    )
