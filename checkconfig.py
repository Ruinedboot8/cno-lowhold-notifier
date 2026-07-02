"""Tiny diagnostic: prints which .env is being read and the values loaded from it.
Run with:  python checkconfig.py
"""
import os
from dotenv import find_dotenv
from config import load_config

print("current folder :", os.getcwd())
print("reading .env at:", find_dotenv() or "<<< NONE FOUND — using built-in defaults! >>>")
print("-" * 50)
c = load_config()
print("SPORTSBOOK     :", c.sportsbook)
print("MIN_VALUE_PCT  :", c.min_value_pct)
print("MIN_ROI_PCT    :", c.min_roi_pct)
print("MIN_ODDS       :", c.min_odds)
print("MAX_ODDS       :", c.max_odds)
print("POLL_INTERVAL  :", c.poll_interval)
