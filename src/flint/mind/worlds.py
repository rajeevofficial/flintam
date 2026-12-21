"""The world Flint learned, as a game it can run, check and rewrite.

A learned world is Flint's learned rules, win and lose conditions, with the
levels as Flint first saw them, in its own colors. What Flint never saw (the
background under something on the solid layer) stays unknown: nothing is
put there. Guessing floor would make goals like "no floor left" impossible
in Flint's own model.
"""

from __future__ import annotations

import numpy as np

from flint.effort import work_seconds
from flint.engine import RuleGame
from flint.model import GameSpec
from flint.solver import solve


class ArrayGame(RuleGame):
    """A rule game whose levels are given as states rather than as text."""

    def __init__(self, spec: GameSpec, levels: list[np.ndarray]):
        super().__init__(spec)
        self.levels = [np.asarray(lv, dtype=np.int16) for lv in levels]
        self.n_levels = len(self.levels)

    def initial_state(self, level: int) -> np.ndarray:
        return self.levels[level].copy()


def learned_world(agent) -> ArrayGame | None:
    """Flint's learned game with the levels it saw, or None if it found no win."""
    if agent.win is None:
        return None
    spec = agent.picture.spec(agent.rules, agent.win, agent.lose)
    levels = list(agent.level_starts)
    return ArrayGame(spec, levels)


def self_check(world: ArrayGame, max_states: int = 200_000, seconds: float = 60.0) -> list[int]:
    """The levels (0-based) that Flint's own model can't be shown to win
    within `seconds` of work in all (counted, so a busy machine gives the same answer)."""
    deadline = work_seconds() + seconds
    return [lv for lv in range(world.n_levels)
            if solve(world, lv, max_states, deadline, work_seconds).status != "solved"]
