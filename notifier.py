"""Notifications (Milestone 4), built to be swappable (Milestone 5).

Every notifier implements the same tiny interface: `.send(opportunity)`. The rest
of the program never cares which one is active, so you can switch Telegram ->
Discord/desktop later by adding one class and one line in `build_notifier`.
"""
from __future__ import annotations

import logging

import requests

from config import Config
from models import Opportunity

log = logging.getLogger(__name__)

CNO_PAGE = "https://crazyninjaodds.com/site/tools/low-hold.aspx"


def format_alert(opp: Opportunity) -> str:
    """A glance-readable alert. Kept plain-text so it works everywhere."""
    liq = f" (${opp.hedge_liquidity:,.0f})" if opp.hedge_liquidity else ""
    return (
        f"🔔 +EV Low Hold\n"
        f"Value% {opp.value_pct:+.2f}  |  ROI% {opp.roi_pct:+.2f}\n"
        f"{opp.sport} · {opp.league}\n"
        f"{opp.event} — {opp.market}\n"
        f"{opp.event_datetime}\n"
        f"▸ {opp.low_hold_book}: {opp.low_hold_name} {opp.low_hold_odds}\n"
        f"▸ Hedge {opp.hedge_book}: {opp.hedge_name} {opp.hedge_odds}{liq}\n"
        f"{CNO_PAGE}"
    )


class Notifier:
    """Base interface. Subclass and implement send()."""

    def send(self, opp: Opportunity) -> bool:
        raise NotImplementedError


class ConsoleNotifier(Notifier):
    """Prints alerts to the console. Used by --dry-run and as a safe fallback."""

    def send(self, opp: Opportunity) -> bool:
        print("\n" + format_alert(opp) + "\n")
        return True


class TelegramNotifier(Notifier):
    def __init__(self, bot_token: str, chat_id: str):
        if not bot_token or not chat_id:
            raise ValueError(
                "Telegram selected but TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID are not set in .env"
            )
        self.url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        self.chat_id = chat_id

    def send(self, opp: Opportunity) -> bool:
        try:
            r = requests.post(
                self.url,
                data={
                    "chat_id": self.chat_id,
                    "text": format_alert(opp),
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
