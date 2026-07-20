"""CNO Notifier — entry point and round-robin polling loop.

Polls one sportsbook (SPORTSBOOK in .env, default FanDuel) across every enabled
CNO tool — Low Hold, Free Bet Converter, Odds Boost, Risk-Free Bet — in a single
gentle loop, and alerts (Telegram) on qualifying opportunities, tagged by tool.

Usage:
    python main.py                # run forever, send real alerts
    python main.py --dry-run      # run forever, print alerts to console (no send)
    python main.py --once         # one pass over all enabled tools, print, exit
    python main.py --once --show-all   # one pass, print EVERY fetched row
    python main.py --tool "Free Bet"   # limit to one tool (matches name/tag)
    python main.py --interval 60  # override seconds between full cycles
    python main.py --list-books   # print the sportsbook names CNO offers, then exit
    python main.py --test-notify  # send one fake alert to verify the notifier, then exit

Any book CNO lists works in SPORTSBOOK= (FanDuel is only the default).
Stop it with Ctrl+C.
"""
from __future__ import annotations

import argparse
import logging
import sys
import time

from config import load_config
from dedup import AlertTracker
from evfilter import apply_hedge_whitelist, find_qualifying
from fetcher import CNOFetcher, FetchError
from models import Signal
from notifier import build_notifier, format_alert
from tools import build_specs, all_specs, match_specs, _lowhold_spec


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
    p = argparse.ArgumentParser(description="CNO Notifier")
    p.add_argument("--dry-run", action="store_true",
                   help="print alerts to console instead of sending them")
    p.add_argument("--once", action="store_true",
                   help="run a single pass over all enabled tools and exit")
    p.add_argument("--show-all", action="store_true",
                   help="with --once, print every fetched row, not just qualifying ones")
    p.add_argument("--tool", default=None,
                   help="limit to one tool by name or tag (e.g. 'Free Bet', 'Odds Boost')")
    p.add_argument("--interval", type=int, default=None,
                   help="override seconds between full cycles for this run")
    p.add_argument("--test-notify", action="store_true",
                   help="send one fake alert through the configured notifier, then exit")
    p.add_argument("--list-books", action="store_true",
                   help="print the sportsbook names CNO offers (exact SPORTSBOOK values), then exit")
    return p.parse_args()


def select_specs(cfg, only: str | None):
    """--tool (if given) picks from all tools for this run; otherwise honor the
    ACTIVE_TOOL / *_ENABLED config. May raise ValueError on a bad ACTIVE_TOOL."""
    if only:
        return match_specs(all_specs(cfg), only)
    return build_specs(cfg)


def print_row(sig: Signal) -> None:
    hit = f" | {sig.ev_hit_pct:+.2f}% hit" if sig.ev_hit_pct is not None else ""
    print(f"  [{sig.tool}] {sig.metric_pct:+6.2f}% {sig.metric_name:<11} "
          f"{sig.ev_pct:+6.2f}% {sig.ev_label}{hit} | "
          f"{sig.sport}/{sig.league} | {sig.event} | {sig.market} | "
          f"{sig.primary_name} {sig.primary_odds} ({sig.primary_book}) -> "
          f"{sig.hedge_name} {sig.hedge_odds} ({sig.hedge_book})")


def run_tool_once(fetcher: CNOFetcher, spec, cfg, log, show_all: bool) -> list[Signal]:
    """Fetch + filter one tool a single time. Returns qualifying opportunities."""
    records = fetcher.fetch()
    if fetcher.last_skipped:
        log.warning("[%s] skipped %d malformed row(s)", spec.tag, fetcher.last_skipped)
    if show_all:
        log.info("[%s] all %d fetched rows:", spec.tag, len(records))
        for s in records:
            print_row(s)
    records = apply_hedge_whitelist(records, cfg)
    return find_qualifying(records, spec)


def main() -> int:
    args = parse_args()
    force_utf8_console()
    cfg = load_config()
    setup_logging(cfg.log_file)
    log = logging.getLogger("main")

    interval = args.interval if args.interval is not None else cfg.poll_interval

    # ---- list the sportsbooks CNO offers (find the exact SPORTSBOOK name) -----
    if args.list_books:
        try:
            books = CNOFetcher(cfg, _lowhold_spec(cfg)).list_sportsbooks()
        except Exception as e:
            log.error("Could not fetch sportsbook list: %s", e)
            return 1
        current = cfg.sportsbook.strip().lower()
        print("Sportsbooks CNO currently offers (put the exact name in SPORTSBOOK=):")
        for b in books:
            marker = "   <- your current SPORTSBOOK" if b.strip().lower() == current else ""
            print(f"  {b}{marker}")
        return 0

    # ---- notifier self-test --------------------------------------------------
    if args.test_notify:
        sample = Signal(
            tool="Low Hold", book=cfg.sportsbook, metric_name="Value%", ev_label="ROI%",
            metric_pct=1.23, ev_pct=0.87, event_datetime="test",
            sport="Test", league="Self-Test", event="Notifier @ Works",
            market="Moneyline", primary_name="Your Team", primary_odds="-150",
            primary_book=cfg.sportsbook, hedge_name="Other Team", hedge_odds="+140",
            hedge_book="SomeExchange", hedge_liquidity=1500.0,
        )
        try:
            notifier = build_notifier(cfg, dry_run=args.dry_run)
        except ValueError as e:
            log.error("%s", e)
            return 1
        ok = notifier.send(sample)
        log.info("Test alert %s via %s", "SENT ✅" if ok else "FAILED ❌",
                 "console" if args.dry_run else cfg.notifier)
        return 0 if ok else 1

    try:
        specs = select_specs(cfg, args.tool)
    except ValueError as e:
        log.error("%s", e)
        return 1
    if not specs:
        log.error("No tool selected. Set ACTIVE_TOOL in .env, or use --tool.")
        return 1
    for spec in specs:
        for w in spec._warnings:
            log.warning("[%s] %s", spec.tag, w)

    fetchers = {spec.tag: CNOFetcher(cfg, spec) for spec in specs}

    # ---- one-shot mode -------------------------------------------------------
    if args.once:
        any_found = False
        for spec in specs:
            try:
                qualifying = run_tool_once(fetchers[spec.tag], spec, cfg, log, args.show_all)
            except Exception as e:
                log.error("[%s] fetch failed: %s", spec.tag, e)
                continue
            for s in qualifying:
                any_found = True
                print(format_alert(s))
        if not any_found:
            log.info("No qualifying opportunities right now across %d tool(s).", len(specs))
        return 0

    # ---- continuous round-robin loop -----------------------------------------
    notifier = build_notifier(cfg, dry_run=args.dry_run)
    trackers = {spec.tag: AlertTracker(cfg) for spec in specs}   # own dedup per tool
    failures = {spec.tag: 0 for spec in specs}
    mode = "DRY-RUN (console)" if args.dry_run else f"notifier={cfg.notifier}"
    log.info("Starting: book=%s tools=[%s] cycle=%ds stagger=%ds %s",
             cfg.sportsbook, ", ".join(s.tag for s in specs),
             interval, cfg.stagger_seconds, mode)

    try:
        while True:
            for spec in specs:
                fetcher = fetchers[spec.tag]
                try:
                    qualifying = run_tool_once(fetcher, spec, cfg, log, show_all=False)
                    alerts = trackers[spec.tag].new_alerts(qualifying)
                    log.info("[%s] cycle: %d qualifying, %d new alert(s)",
                             spec.tag, len(qualifying), len(alerts))
                    for s in alerts:
                        ok = notifier.send(s)
                        log.info("  [%s] %s: %s %+.2f/%+.2f", spec.tag,
                                 "sent" if ok else "FAILED to send",
                                 s.event, s.metric_pct, s.ev_pct)
                    failures[spec.tag] = 0
                except Exception as e:
                    failures[spec.tag] += 1
                    log.error("[%s] poll failed (%d in a row): %s",
                              spec.tag, failures[spec.tag], e)
                # gentle gap between tools so we never burst all tools at once
                time.sleep(cfg.stagger_seconds)

            # if every tool is failing, back off the whole cycle politely
            worst = max(failures.values())
            sleep_for = interval
            if worst:
                sleep_for = min(interval * (2 ** worst), cfg.max_backoff)
                log.warning("Backing off %ds (worst failure streak=%d)", sleep_for, worst)
            time.sleep(sleep_for)
    except KeyboardInterrupt:
        log.info("Stopped by user. Bye.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
