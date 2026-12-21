"""The environment an agent plays in, shaped like ARC-AGI-3's.

Every step counts as one action, `reset` included. `reset` restarts the
current level. After a loss, nothing but `reset` changes anything. Winning a
level moves on to the next one.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from flint.engine import GameModel
from flint.model import ACTIONS


class GameOver(Exception):
    """Raised by step() once the game is won or out of actions."""


class Env:
    actions = ACTIONS

    def __init__(self, model: GameModel, level: int = 0,
                 max_actions: int | Sequence[int] | None = None):
        if not 0 <= level < model.n_levels:
            raise ValueError(f"level must be 0 to {model.n_levels - 1}")
        if max_actions is not None and not isinstance(max_actions, int):
            max_actions = tuple(max_actions)
            if len(max_actions) != model.n_levels:
                raise ValueError(f"max_actions needs one cap per level ({model.n_levels})")
        self.model = model
        self.start_level = level
        self.max_actions = max_actions
        self.reset()

    @property
    def level(self) -> int:
        return self._level

    @property
    def levels(self) -> int:
        return self.model.n_levels

    @property
    def frame(self) -> np.ndarray:
        return self.model.render(self._state)

    def reset(self) -> np.ndarray:
        """Start the game over from the starting level, with counters at 0."""
        self._level = self.start_level
        self._state = self.model.initial_state(self._level)
        self.action_count = 0
        self.level_actions = 0
        self._lost = False
        self._over = False
        self.won_frame: np.ndarray | None = None
        return self.frame

    def _cap(self) -> int | None:
        if self.max_actions is None or isinstance(self.max_actions, int):
            return self.max_actions
        return self.max_actions[self._level]

    def step(self, action: str) -> tuple[np.ndarray, str]:
        if action not in ACTIONS:
            raise ValueError(f"unknown action '{action}'")
        if self._over:
            raise GameOver("the game is over; call reset()")
        self.action_count += 1
        self.level_actions += 1
        if action == "reset":
            self._state = self.model.initial_state(self._level)
            self._lost = False
            status = "playing"
        elif self._lost:
            status = "lost"
        else:
            self._state = self.model.next_state(self._state, action)
            result = self.model.status(self._state)
            if result == "won":
                # The frame that shows the winning move; step() itself returns
                # the next level's first frame, which the agent acts on.
                self.won_frame = self.model.render(self._state)
                if self._level + 1 < self.model.n_levels:
                    self._level += 1
                    self._state = self.model.initial_state(self._level)
                    self.level_actions = 0
                    return self.frame, "level_won"
                self._over = True
                return self.frame, "game_won"
            self._lost = result == "lost"
            status = result
        cap = self._cap()
        if cap is not None and self.level_actions >= cap:
            self._over = True
            status = "out_of_actions"
        return self.frame, status
