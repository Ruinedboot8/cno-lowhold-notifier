"""Deduplication / re-alert logic.

Alert once when an opportunity appears, then stay quiet about it — UNLESS its
metric (column 0: Value% / Conversion% / HV%) climbs meaningfully (by >=
improve_delta), or it disappears and later comes back (then it's fair game again).

Each tool gets its OWN AlertTracker instance, so their dedup states never mix.
We track the metric we last alerted at, per opportunity fingerprint. Fingerprints
not seen this cycle are forgotten, so a returning opportunity re-alerts.
"""
from __future__ import annotations

import logging

from config import Config
from models import Signal

log = logging.getLogger(__name__)


class AlertTracker:
    def __init__(self, cfg: Config):
        self.improve_delta = cfg.improve_delta
        # fingerprint -> metric% at the moment we last alerted on it
        self._alerted_value: dict[str, float] = {}

    def new_alerts(self, current: list[Signal]) -> list[Signal]:
        alerts: list[Signal] = []
        next_state: dict[str, float] = {}

        for opp in current:
            fp = opp.fingerprint()
            prev = self._alerted_value.get(fp)

            if prev is None:
                # newly appeared this cycle
                alerts.append(opp)
                next_state[fp] = opp.metric_pct
            elif opp.metric_pct >= prev + self.improve_delta:
                # same opportunity, but the edge got meaningfully better
                log.info("Improved %s: %.2f -> %.2f", fp, prev, opp.metric_pct)
                alerts.append(opp)
                next_state[fp] = opp.metric_pct
            else:
                # still around, not improved enough — stay quiet, keep old baseline
                next_state[fp] = prev

        # Replacing the whole dict expires opportunities that dropped off the
        # board: their fingerprints simply aren't carried forward.
        self._alerted_value = next_state
        return alerts
