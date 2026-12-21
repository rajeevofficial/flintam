"""Prove a level can be won, and find the fewest actions it takes.

Breadth-first search over the five moves (never `reset`). Lost states are
dead ends. The fewest-actions count stands in for ARC-AGI-3's human action
count when agents are scored.
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from flint.effort import Effort
from flint.engine import GameModel
from flint.model import MOVES


@dataclass(frozen=True)
class SolveResult:
    status: str  # "solved" | "unsolvable" | "too_big" | "broken"
    min_actions: int | None
    path: tuple[str, ...]
    explored: int


def solve(model: GameModel, level: int, max_states: int = 200_000,
          deadline: float | None = None,
          clock: Callable[[], float] = time.monotonic) -> SolveResult:
    """With a `deadline` (a value of `clock`, by default the wall clock), give
    up as "too_big" once it passes. Every state added is counted in Effort."""
    start = model.initial_state(level)
    if model.status(start) != "playing":
        return SolveResult("broken", None, (), 1)
    seen = {model.key(start): None}  # key -> (parent key, action)
    Effort.states += 1
    queue = deque([start])
    while queue:
        if deadline is not None and clock() >= deadline:
            return SolveResult("too_big", None, (), len(seen))
        state = queue.popleft()
        here = model.key(state)
        for action in MOVES:
            nxt = model.next_state(state, action)
            k = model.key(nxt)
            if k in seen:
                continue
            seen[k] = (here, action)
            Effort.states += 1
            result = model.status(nxt)
            if result == "won":
                path = _path(seen, k)
                return SolveResult("solved", len(path), path, len(seen))
            if result == "playing":
                queue.append(nxt)
            if len(seen) >= max_states:
                return SolveResult("too_big", None, (), len(seen))
    return SolveResult("unsolvable", None, (), len(seen))


def _path(seen: dict, key: bytes) -> tuple[str, ...]:
    actions = []
    while seen[key] is not None:
        key, action = seen[key]
        actions.append(action)
    return tuple(reversed(actions))
