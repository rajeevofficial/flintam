"""Work done by the rule engine and the solver, counted instead of timed.

Invention is budgeted in this count, not in seconds, so the same seed finds
the same game on a fast, slow or busy machine. `work_seconds()` turns the
count into seconds at the rates of the reference laptop, idle.
"""

from __future__ import annotations

# Each kind of work done in one second of computing on the reference laptop
# (fitted on seven invention runs of different worlds, 2026-12-09, to within
# 28% of the measured time). The places a rule could fire and the scans that
# find them grow with a game's rules; each solver state adds its own upkeep.
STATES_PER_SECOND = 14_000
SCANS_PER_SECOND = 2_000_000
ANCHORS_PER_SECOND = 800_000
CASES_PER_SECOND = 1_000_000  # cases the records engine evaluated


class Effort:
    states = 0  # states the solver has added to its search
    scans = 0  # the rule engine's scans for places a rule could fire
    anchors = 0  # places found by those scans, each then tried
    cases = 0  # cases the records engine evaluated


def work_seconds() -> float:
    """All the work counted so far, in seconds of the reference laptop."""
    return (Effort.states / STATES_PER_SECOND + Effort.scans / SCANS_PER_SECOND
            + Effort.anchors / ANCHORS_PER_SECOND
            + Effort.cases / CASES_PER_SECOND)
