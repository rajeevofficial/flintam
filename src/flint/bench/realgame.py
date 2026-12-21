"""Check an invented level against the real game (harness, outside Flint's mind).

Flint invents from what it learned and saw, in its own (shuffled) colors. To
keep the public claim honest, every level it keeps must also be one the real
game we wrote can't win. This module translates a level from the colors
Flint saw back to the real game's objects and asks the solver. Flint's mind
never sees the real game.
"""

from __future__ import annotations

import time
from collections.abc import Callable

import numpy as np

from flint.bench.runner import color_permutation
from flint.engine import RuleGame
from flint.games import load_game
from flint.mind.perception import EMPTY
from flint.mind.worlds import ArrayGame
from flint.solver import solve


def real_checker(game: str, seed: int, max_states: int = 50_000) -> Callable[[np.ndarray], str]:
    """A function from a level in shown colors (and an optional deadline on a clock) to "cannot",
    "can" or "unknown". A search that runs out of states or time is "unknown"."""
    model = load_game(game)
    if not isinstance(model, RuleGame):
        raise ValueError(f"'{game}' is a hidden-code game: its rules can't be rewritten or checked")
    perm = color_permutation(seed, game)
    real_of_shown = {int(perm[c]): c for c in range(16)}
    by_color: dict[int, list[int]] = {}
    for i, obj in enumerate(model.spec.objects):
        by_color.setdefault(obj.color, []).append(i)
    layer_of = [model.spec.layer_index(o.layer) for o in model.spec.objects]
    n_layers = len(model.spec.layers)

    def translate(level: np.ndarray) -> np.ndarray | None:
        state = np.full((n_layers,) + level.shape[1:], EMPTY, dtype=np.int16)
        for layer in range(level.shape[0]):
            for r, c in np.argwhere(level[layer] != EMPTY):
                objs = by_color.get(real_of_shown[int(level[layer, r, c])], [])
                if len(objs) != 1:
                    return None
                i = objs[0]
                if state[layer_of[i], r, c] != EMPTY:
                    return None
                state[layer_of[i], r, c] = i
        return state

    def check(level: np.ndarray, deadline: float | None = None,
              clock: Callable[[], float] = time.monotonic) -> str:
        state = translate(level)
        if state is None:
            return "unknown"
        world = ArrayGame(model.spec, [state])
        start = world.status(state)
        if start != "playing":
            return "can" if start == "won" else "cannot"
        result = solve(world, 0, max_states, deadline, clock)
        return {"solved": "can", "unsolvable": "cannot"}.get(result.status, "unknown")

    return check
