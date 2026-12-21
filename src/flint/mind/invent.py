"""Invent a game: rewrite one learned rule and build levels that need it.

Candidates (one change each) are tried in an order shuffled by the seed,
in rounds: a short scouting run each, then, while time is left, more
layouts for every unfinished candidate, the most promising first.
For each, small layouts are drawn until three levels pass every check with
three different fewest-move counts, or the candidate's layout allowance runs
out. The run stops at its time budget, counted in work (rule-engine and
solver work, see flint.effort), not seconds, so the same seed invents the
same game on any machine; a wall-clock cap of SAFETY times the budget stops
a run whose work the count misses. Survivors are ranked by depth (mean
fewest moves), then by how rarely random play wins, then by how many kinds
of objects their levels use. Every candidate that was tried and failed is
kept with the reason, so the report can show what Flint rejected.
"""

from __future__ import annotations

import math
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from flint.effort import work_seconds
from flint.engine import RuleGame
from flint.mind.levels import KINDS, LayoutMaker, check_level, pick_kind
from flint.mind.rewrite import Change, rewrites
from flint.mind.worlds import ArrayGame
from flint.model import GameSpec

NO_THREE = "no 3 levels found"
OUT_OF_TIME = "out of time"
SCOUT_SHARE = 0.5  # of the budget, split evenly for the scouting round
SAFETY = 4  # the run still stops after this many times its budget, by the wall clock
# A new lose condition only takes ways to win away, so the old game can win
# whatever the new one can: such a candidate never needs the new rule.
ONLY_HARDER = "a new lose condition only makes the old game harder"
RUNNERS_UP = 5


@dataclass
class Entry:
    change: Change
    levels: list[np.ndarray]
    fewest: list[int]
    random_wins: list[int]
    spec: GameSpec

    @property
    def depth(self) -> float:
        return sum(self.fewest) / len(self.fewest)

    @property
    def luck(self) -> float:
        return sum(self.random_wins) / len(self.random_wins)

    @property
    def variety(self) -> int:
        return len(set(np.unique(np.concatenate([lv.ravel() for lv in self.levels])).tolist()) - {-1})


@dataclass
class Invention:
    best: Entry | None
    runners_up: list[Entry]
    rejected: Counter = field(default_factory=Counter)
    rejected_list: list[tuple[Change, str]] = field(default_factory=list)
    tried: int = 0
    candidates: int = 0
    seconds: float = 0.0  # by the wall clock
    work_seconds: float = 0.0  # the work counted, which the budget limits
    cut_short: bool = False  # stopped by the wall-clock safety cap
    survivors: list[Entry] = field(default_factory=list)  # every candidate with 3 levels, ranked


class _WorkClock:
    """Seconds of work since the run began; past the wall-clock safety cap it
    reads as endless, so every deadline has passed."""

    def __init__(self, budget: float):
        self.work0, self.wall0 = work_seconds(), time.monotonic()
        self.limit = SAFETY * budget
        self.cut_short = False

    def __call__(self) -> float:
        if time.monotonic() - self.wall0 >= self.limit:
            self.cut_short = True
            return math.inf
        return work_seconds() - self.work0


class _Search:
    """One candidate's search for levels, which can pause and go on later."""

    def __init__(self, idx: int, cand, world: ArrayGame, background: frozenset[int], seed: int):
        self.idx, self.cand = idx, cand
        self.new = RuleGame(cand.spec)
        self.rng = np.random.default_rng([seed, idx])
        self.maker = LayoutMaker(world.levels)
        self.kinds = {k: [0, 0, 0.0] for k in KINDS}  # per kind: [winnable, tried, seconds]
        self.kept: dict[int, tuple[np.ndarray, int]] = {}
        self.reasons: Counter = Counter()
        self.used = 0
        self.winnable = 0  # layouts the new game can win, kept or not

    def run(self, old: RuleGame, until: int, real, deadline: float,
            share_end: float | None = None, clock: Callable[[], float] = time.monotonic) -> bool:
        """Try layouts until `until` have been used or 3 levels are kept, or
        this candidate's share of the time (`share_end`) is spent. False only
        if the whole budget (`deadline`) ran out."""
        stop = deadline if share_end is None else min(deadline, share_end)
        while self.used < until and len(self.kept) < 3:
            kind = pick_kind(self.kinds, self.rng)
            began = clock()
            level = self.maker.make(kind, self.rng)
            verdict = check_level(self.new, old, level, self.rng, real, deadline=stop, clock=clock)
            now = clock()
            if now >= deadline:
                return False
            if verdict.reason == OUT_OF_TIME or now >= stop:
                self.reasons[OUT_OF_TIME] += 1  # its share is spent; it may get more next round
                return True
            self.used += 1
            self.kinds[kind][1] += 1
            self.kinds[kind][2] += now - began
            if verdict.fewest is not None:
                self.winnable += 1
                self.kinds[kind][0] += 1
            if not verdict.kept:
                self.reasons[verdict.reason] += 1
            elif verdict.fewest not in self.kept:
                self.kept[verdict.fewest] = (level, verdict.random_wins)
        return True

    def entry(self) -> Entry:
        ordered = sorted(self.kept.items())
        return Entry(self.cand.change, [lv for _, (lv, _) in ordered], [f for f, _ in ordered],
                     [w for _, (_, w) in ordered], self.cand.spec)

    def reason(self) -> str:
        if self.kept or not self.reasons:
            return NO_THREE
        return self.reasons.most_common(1)[0][0]


def _rank(e: Entry):
    return (-e.depth, e.luck, -e.variety)


def merge(parts: list[Invention]) -> Invention:
    """One invention from the parts of a run split with `invent(part=...)`."""
    out = Invention(None, [], candidates=parts[0].candidates if parts else 0)
    survivors: list[Entry] = []
    for p in parts:
        out.rejected.update(p.rejected)
        out.rejected_list.extend(p.rejected_list)
        out.tried += p.tried
        out.seconds = max(out.seconds, p.seconds)
        out.work_seconds += p.work_seconds
        out.cut_short = out.cut_short or p.cut_short
        survivors.extend(p.survivors)
    survivors.sort(key=_rank)
    out.survivors = survivors
    out.best = survivors[0] if survivors else None
    out.runners_up = survivors[1:1 + RUNNERS_UP]
    return out


def invent(world: ArrayGame, colors: frozenset[int], background: frozenset[int], seed: int = 0,
           budget: float = 600.0, real: Callable[[np.ndarray], str] | None = None,
           layouts_per_candidate: int = 300, scout: int = 15,
           progress: Callable[[dict], None] | None = None,
           should_stop: Callable[[], bool] | None = None,
           part: tuple[int, int] | None = None) -> Invention:
    """In rounds: every candidate first gets a scouting run of `scout`
    layouts. While time is left, unfinished candidates get more, the
    allowance doubling each round up to `layouts_per_candidate`; those that
    kept more levels go first in each round, then those whose layouts were
    more often winnable at all. Each candidate gets at most an equal share of
    the time in a round, so a few slow ones can't starve the rest. Time here
    is seconds of counted work (see _WorkClock).

    `part=(k, n)` searches only every n-th candidate, starting at the k-th,
    so n workers can share one run; `merge` puts their results together.
    Give each part its share of the budget (budget / n), so a candidate gets
    about the time it would get in one run."""
    started = time.monotonic()
    clock = _WorkClock(budget)
    deadline = budget
    cands = rewrites(world.spec, colors)
    order = np.random.default_rng(seed).permutation(len(cands))
    old = RuleGame(world.spec)
    out = Invention(None, [], candidates=len(cands))
    searches: list[_Search] = []
    mine = [pos for pos in range(len(order)) if part is None or pos % part[1] == part[0]]
    searchable = sum(cands[int(order[pos])].change.kind != "lose" for pos in mine)
    scout_share = SCOUT_SHARE * budget / max(searchable, 1)
    stopped = False

    def tell(stage: str) -> None:
        if progress is not None:
            full = [x for x in searches if len(x.kept) == 3]
            best = None
            if full:
                c = min(full, key=lambda x: x.idx).cand.change
                best = f"{c.before} -> {c.after}"
            progress({"stage": stage, "tried": out.tried, "total": len(cands), "best": best})

    def stop_now() -> bool:
        return should_stop is not None and should_stop()

    for pos, idx in enumerate(order):
        if part is not None and pos % part[1] != part[0]:
            continue
        if cands[int(idx)].change.kind == "lose":
            out.tried += 1
            out.rejected[ONLY_HARDER] += 1
            out.rejected_list.append((cands[int(idx)].change, ONLY_HARDER))
            continue
        search = _Search(int(idx), cands[int(idx)], world, background, seed)
        share_end = clock() + scout_share
        if not search.run(old, min(scout, layouts_per_candidate), real, deadline, share_end, clock):
            break
        out.tried += 1
        searches.append(search)
        tell("trying changes")
        if stop_now():
            stopped = True
            break
    allowance = min(scout, layouts_per_candidate)
    while not stopped and allowance < layouts_per_candidate and clock() < deadline:
        allowance = min(2 * allowance, layouts_per_candidate)
        going = [x for x in searches if len(x.kept) < 3]
        going.sort(key=lambda x: (-len(x.kept), -x.winnable / max(x.used, 1), x.idx))
        share = (deadline - clock()) / max(len(going), 1)
        for search in going:
            if not search.run(old, allowance, real, deadline, clock() + share, clock):
                break
            tell("building levels")
            if stop_now():
                stopped = True
                break
    done = searches
    survivors = [x.entry() for x in done if len(x.kept) == 3]
    for x in sorted(done, key=lambda x: x.idx):
        if len(x.kept) < 3:
            out.rejected[x.reason()] += 1
            out.rejected_list.append((x.cand.change, x.reason()))
    survivors.sort(key=_rank)
    out.survivors = survivors
    out.best = survivors[0] if survivors else None
    out.runners_up = survivors[1:1 + RUNNERS_UP]
    out.seconds = time.monotonic() - started
    out.work_seconds = work_seconds() - clock.work0
    out.cut_short = clock.cut_short or stopped
    return out
