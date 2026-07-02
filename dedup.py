"""Deduplication / re-alert logic (Milestone 3).

Goal: alert once when an opportunity appears, then stay quiet about it — UNLESS
its Value% climbs meaningfully (by >= improve_delta), or it disappears and later
comes back (in which case it's fair game to alert again).

We track the Value% we last alerted at, per opportunity fingerprint. Every cycle
we're handed the *current* qualifying opportunities and we decide which deserve a
fresh alert. Fingerprints not seen this cycle are forgotten, so a returning
opportunity re-alerts.
"""
from __future__ import annotations

import logging

from config import Config
from models import Opportunity

log = logging.getLogger(__name__)


class AlertTracker:
    def __init__(self, cfg: Config):
        self.improve_delta = cfg.improve_delta
        # fingerprint -> Value% at the moment we last alerted on it
        self._alerted_value: dict[str, float] = {}

    def new_alerts(self, current: list[Opportunity]) -> list[Opportunity]:
        alerts: list[Opportunity] = []
        next_state: dict[str, float] = {}

        for opp in current:
            fp = opp.fingerprint()
            prev = self._alerted_value.get(fp)

            if prev is None:
                # newly appeared this cycle
                alerts.append(opp)
                next_state[fp] = opp.value_pct
            elif opp.value_pct >= prev + self.improve_delta:
                # same opportunity, but the edge got meaningfully better
                log.info("Improved %s: %.2f%% -> %.2f%%", fp, prev, opp.value_pct)
                alerts.append(opp)
                next_state[fp] = opp.value_pct
            else:
                # still around, not improved enough — stay quiet, keep old baseline
                next_state[fp] = prev

        # Replacing the whole dict is what expires opportunities that dropped off
        # the board: their fingerprints simply aren't carried forward.
        self._alerted_value = next_state
        return alerts
