"""Shared pieces for hidden-code games drawn as character maps."""

from __future__ import annotations

import numpy as np

from flint.codegame import CodeGame
from flint.model import DIRECTIONS

FLOOR, WALL, GOAL, PLAYER = 0, 5, 3, 2


class GridCodeGame(CodeGame):
    """A code game on a fixed map. The state starts with the player's row and column."""

    LEVELS: list[list[str]] = []

    def __init__(self):
        self.n_levels = len(self.LEVELS)
        self._maps = [tuple(row.replace("P", ".") for row in rows) for rows in self.LEVELS]

    def _start(self, level: int) -> tuple[int, int]:
        for r, row in enumerate(self.LEVELS[level]):
            if "P" in row:
                return r, row.index("P")
        raise ValueError(f"level {level} has no player")

    def _tile(self, level: int, r: int, c: int) -> str:
        rows = self._maps[level]
        if 0 <= r < len(rows) and 0 <= c < len(rows[0]):
            return rows[r][c]
        return "#"

    @staticmethod
    def _step(r: int, c: int, action: str) -> tuple[int, int]:
        dr, dc = DIRECTIONS[action]
        return r + dr, c + dc

    def _base_frame(self, level: int, colors: dict[str, int]) -> np.ndarray:
        rows = self._maps[level]
        return np.array([[colors[ch] for ch in row] for row in rows], dtype=np.int8)

    def key(self, state) -> bytes:
        return repr(state).encode()
