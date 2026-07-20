"""Tiny diagnostic: prints which .env is being read and the values loaded from it.
Run with:  python checkconfig.py
"""
import os
from dotenv import find_dotenv
from config import load_config
from tools import build_specs

print("current folder :", os.getcwd())
print("reading .env at:", find_dotenv() or "<<< NONE FOUND — using built-in defaults! >>>")
print("-" * 55)
c = load_config()
print("SPORTSBOOK       :", c.sportsbook)
print("ACTIVE_TOOL      :", c.active_tool or "(blank — advanced multi-tool mode)")
print("HEDGE_WHITELIST  :", c.hedge_book_whitelist or "(off — allow all)")
print("POLL_INTERVAL    :", c.poll_interval, "s   STAGGER:", c.stagger_seconds, "s")
print("NOTIFIER         :", c.notifier)
print("-" * 55)
_any = lambda x: "any" if x is None else x
print("Low Hold  enabled:", c.lowhold.enabled,
      "| floors Value%%>=%s ROI%%>=%s | odds[%s,%s] liq>=%s mainlines=%s"
      % (c.lowhold.min_value_pct, c.lowhold.min_roi_pct, _any(c.lowhold.min_odds),
         _any(c.lowhold.max_odds), _any(c.lowhold.min_liquidity), c.lowhold.mainlines_only))
print("Free Bet  enabled:", c.freebet.enabled,
      "| Conversion%%>=%s mainlines=%s"
      % (c.freebet.min_conversion_pct, c.freebet.mainlines_only))
print("Odds Boost enabled:", c.oddsboost.enabled,
      "| %s boost %s%% | HV%%>=%s mainlines=%s"
      % (c.oddsboost.boost_type, c.oddsboost.boost_pct, c.oddsboost.min_hv_pct,
         c.oddsboost.mainlines_only))
print("Risk-Free enabled:", c.riskfree.enabled,
      "| %s reward %s | Conversion%%>=%s mainlines=%s"
      % (c.riskfree.conversion, c.riskfree.reward, c.riskfree.min_conversion_pct,
         c.riskfree.mainlines_only))
print("-" * 55)
try:
    specs = build_specs(c)
    print("Tool(s) that will poll:", ", ".join(s.tag for s in specs) or "(none!)")
    for s in specs:
        for w in s._warnings:
            print("  WARNING [%s]: %s" % (s.tag, w))
except ValueError as e:
    print("Tool selection ERROR:", e)
