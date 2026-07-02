"""CNO Low-Hold +EV Notifier — entry point and polling loop (Milestones 3-5).

Usage:
    python main.py                # run forever, send real alerts via configured notifier
    python main.py --dry-run      # run forever, print alerts to console instead of sending
    python main.py --once         # one fetch+filter cycle, print qualifying rows, exit
    python main.py --once --show-all   # one cycle, print EVERY fetched row (eyeball vs CNO site)
    python main.py --interval 60  # override poll interval (seconds) for this run

Stop it with Ctrl+C.
"""
from __future__ import annotations

import argparse
import logging
import sys
import time

from config import load_config
from dedup import AlertTracker
from evfilter import apply_hedge_whitelist, find_positive_ev
from fetcher import CNOFetcher, FetchError
from notifier import build_notifier, format_alert


def force_utf8_console() -> None:
    """Windows consoles default to cp1252 and crash on emoji (🔔). Make output
    UTF-8 so alerts print everywhere; errors='replace' means it never crashes."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def setup_logging(log_file: str) -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(log_file, encoding="utf-8"),
        ],
    )


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="CNO Low-Hold +EV Notifier")
    p.add_argument("--dry-run", action="store_true",
                   help="print alerts to console instead of sending them")
    p.add_argument("--once", action="store_true",
                   help="run a single cycle and exit (good for testing)")
    p.add_argument("--show-all", action="store_true",
                   help="with --once, print every fetched row, not just qualifying ones")
    p.add_argument("--interval", type=int, default=None,
                   help="override poll interval in seconds for this run")
    p.add_argument("--test-notify", action="store_true",
                   help="send one fake alert through the configured notifier to verify it works, then exit")
    return p.parse_args()


def run_once(fetcher, cfg, log, show_all: bool):
    """Fetch + filter a single time. Returns the list of qualifying opportunities."""
    records = fetcher.fetch_opportunities()
    skipped = getattr(fetcher, "last_skipped", 0)
    if skipped:
        log.warning("Skipped %d malformed row(s)", skipped)

    if show_all:
        log.info("All %d fetched rows:", len(records))
        for o in records:
            print(f"  {o.value_pct:+6.2f}% v | {o.roi_pct:+6.2f}% roi | "
                  f"{o.sport}/{o.league} | {o.event} | {o.market} | "
                  f"{o.low_hold_name} {o.low_hold_odds} ({o.low_hold_book}) -> "
                  f"{o.hedge_name} {o.hedge_odds} ({o.hedge_book})")

    # Drop hedges you can't legally place in MA before checking EV.
    records = apply_hedge_whitelist(records, cfg)
    return find_positive_ev(records, cfg)


def main() -> int:
    args = parse_args()
    force_utf8_console()
    cfg = load_config()
    setup_logging(cfg.log_file)
    log = logging.getLogger("main")

    interval = args.interval if args.interval is not None else cfg.poll_interval

    # ---- notifier self-test (verify Telegram without waiting for a +EV row) ---
    if args.test_notify:
        from models import Opportunity
        sample = Opportunity(
            value_pct=1.23, roi_pct=0.87, event_datetime="test",
            sport="Test", league="Self-Test", event="Notifier @ Works",
            market="Moneyline", low_hold_name="Your Team", low_hold_odds="-150",
            low_hold_book=cfg.sportsbook, hedge_name="Other Team", hedge_odds="+140",
            hedge_book="SomeExchange", hedge_liquidity=1500.0,
        )
        try:
            notifier = build_notifier(cfg, dry_run=args.dry_run)
        except ValueError as e:
            log.error("%s", e)
            return 1
        ok = notifier.send(sample)
        log.info("Test alert %s via %s",
                 "SENT ✅" if ok else "FAILED ❌",
                 "console" if args.dry_run else cfg.notifier)
        return 0 if ok else 1

    fetcher = CNOFetcher(cfg)

    # ---- one-shot mode (Milestones 1 & 2) --------------------------------
    if args.once:
        try:
            qualifying = run_once(fetcher, cfg, log, args.show_all)
        except (FetchError, Exception) as e:
            log.error("Fetch failed: %s", e)
            return 1
        if not qualifying:
            log.info("No qualifying opportunities right now.")
        for o in qualifying:
            print(format_alert(o))
        return 0

    # ---- continuous loop (Milestones 3 & 4) ------------------------------
    notifier = build_notifier(cfg, dry_run=args.dry_run)
    tracker = AlertTracker(cfg)
    mode = "DRY-RUN (console)" if args.dry_run else f"notifier={cfg.notifier}"
    log.info("Starting loop: sportsbook=%s odds=[%d,%d] liq>=%d mainlines=%s "
             "floors(Value%%>=%.2f OR ROI%%>=%.2f) interval=%ds %s",
             cfg.sportsbook, cfg.min_odds, cfg.max_odds, cfg.min_liquidity,
             cfg.mainlines_only, cfg.min_value_pct, cfg.min_roi_pct, interval, mode)

    failures = 0
    try:
        while True:
            try:
                qualifying = run_once(fetcher, cfg, log, show_all=False)
                alerts = tracker.new_alerts(qualifying)
                log.info("Cycle: %d qualifying, %d new alert(s)", len(qualifying), len(alerts))
                for o in alerts:
                    ok = notifier.send(o)
                    log.info("  %s alert: %s %+.2f%%/%+.2f%%",
                             "sent" if ok else "FAILED to send",
                             o.event, o.value_pct, o.roi_pct)
                failures = 0
                sleep_for = interval
            except Exception as e:
                failures += 1
                sleep_for = min(interval * (2 ** failures), cfg.max_backoff)
                log.error("Poll failed (%d in a row): %s — backing off %ds",
                          failures, e, sleep_for)
            time.sleep(sleep_for)
    except KeyboardInterrupt:
        log.info("Stopped by user. Bye.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
