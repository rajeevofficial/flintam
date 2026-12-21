"""What every agent in the benchmark looks like."""

from __future__ import annotations

from typing import Protocol

import numpy as np


class Agent(Protocol):
    """An agent sees only frames (grids of color numbers) and statuses.

    Statuses passed to `observe`: playing, lost, level_won, game_won,
    try_over (the try hit its action cap; the frame is the level's first
    frame again) and level_failed (the level's tries are used up; the frame
    is the next level's first frame).
    """

    name: str

    def start_game(self, n_levels: int) -> None: ...
    def act(self, frame: np.ndarray) -> str: ...
    def observe(self, frame: np.ndarray, status: str, won_frame: np.ndarray | None) -> None: ...
    def end_game(self) -> None: ...
