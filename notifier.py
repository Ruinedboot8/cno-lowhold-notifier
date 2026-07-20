"""Notifications, built to be swappable.

Every notifier implements the same tiny interface: `.send(signal)`. The rest of
the program never cares which one is active, so you can switch Telegram ->
Discord/desktop later by adding one class and one line in `build_notifier`.

Alerts are tagged by tool AND book, e.g. `[Free Bet | FanDuel] ...`, so at a
glance you know which CNO tool and sportsbook an opportunity came from.
"""
from __future__ import annotations

import logging

import requests

from config import Config
from models import Signal
from tools import BASE

log = logging.getLogger(__name__)

# Link each alert back to the tool's page.
TOOL_URLS = {
    "Low Hold": BASE + "low-hold.aspx",
    "Free Bet": BASE + "free-bet-converter.aspx",
    "Odds Boost": BASE + "odds-boost.aspx",
    "Risk-Free": BASE + "risk-free-bet.aspx",
}


def format_alert(sig: Signal) -> str:
    """A glance-readable alert. Kept plain-text so it works everywhere."""
    liq = f" (${sig.hedge_liquidity:,.0f})" if sig.hedge_liquidity else ""
    hit = f"\nEV Hit% {sig.ev_hit_pct:+.2f}" if sig.ev_hit_pct is not None else ""
    url = TOOL_URLS.get(sig.tool, BASE)
    return (
        f"🔔 [{sig.tool} | {sig.book}]\n"
        f"{sig.metric_name} {sig.metric_pct:+.2f}  |  {sig.ev_label} {sig.ev_pct:+.2f}{hit}\n"
        f"{sig.sport} · {sig.league}\n"
        f"{sig.event} — {sig.market}\n"
        f"{sig.event_datetime}\n"
        f"▸ {sig.primary_book}: {sig.primary_name} {sig.primary_odds}\n"
        f"▸ Hedge {sig.hedge_book}: {sig.hedge_name} {sig.hedge_odds}{liq}\n"
        f"{url}"
    )


class Notifier:
    """Base interface. Subclass and implement send()."""

    def send(self, sig: Signal) -> bool:
        raise NotImplementedError


class ConsoleNotifier(Notifier):
    """Prints alerts to the console. Used by --dry-run and as a safe fallback."""

    def send(self, sig: Signal) -> bool:
        print("\n" + format_alert(sig) + "\n")
        return True


class TelegramNotifier(Notifier):
    def __init__(self, bot_token: str, chat_id: str):
        if not bot_token or not chat_id:
            raise ValueError(
                "Telegram selected but TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID are not set in .env"
            )
        self.url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        self.chat_id = chat_id

    def send(self, sig: Signal) -> bool:
        try:
            r = requests.post(
                self.url,
                data={
                    "chat_id": self.chat_id,
                    "text": format_alert(sig),
                    "disable_web_page_preview": "true",
                },
                timeout=15,
            )
            if r.status_code != 200:
                log.error("Telegram send failed (%s): %s", r.status_code, r.text[:200])
                return False
            return True
        except requests.RequestException as e:
            log.error("Telegram send error: %s", e)
            return False


def build_notifier(cfg: Config, dry_run: bool) -> Notifier:
    """Pick the notifier from config. --dry-run always forces console output."""
    if dry_run or cfg.notifier == "console":
        return ConsoleNotifier()
    if cfg.notifier == "telegram":
        return TelegramNotifier(cfg.telegram_bot_token, cfg.telegram_chat_id)
    raise ValueError(f"Unknown NOTIFIER {cfg.notifier!r} (use 'telegram' or 'console')")
