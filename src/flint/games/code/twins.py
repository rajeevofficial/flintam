"""Twins: two pieces move at once, the second one mirrored left to right.
Written from a short brief by an author who never saw Flint's learning code.

Up and down move both pieces the same way; left moves the first piece left
and the second piece right, and right does the opposite. A piece blocked by
a wall (or by the other piece) stays put while the other still moves. Both
pieces standing on goal cells at once wins. Stepping onto a spike with either
piece loses. "act" does nothing.

Fewest moves per level: level 1: 6, level 2: 11, level 3: 21.
"""

from __future__ import annotations

from flint.codegame import register_code_game
from flint.games.code.grid import FLOOR, GOAL, PLAYER, WALL, GridCodeGame
from flint.model import DIRECTIONS

TWIN = 10
SPIKE = 12
MIRROR = {"up": "up", "down": "down", "left": "right", "right": "left"}


@register_code_game("twins")
class Twins(GridCodeGame):
    name = "Twins"
    LEVELS = [
        [
            "########",
            "#.X...X#",
            "#.G.B###",
            "#....#.#",
            "#..A..##",
            "#..#..G#",
            "########",
        ],
        [
            "#########",
            "#....#.A#",
            "##.X....#",
            "#.X..#..#",
            "#G#.#...#",
            "#.B#..GX#",
            "#.#..#.X#",
            "#########",
        ],
        [
            "##########",
            "#G...A#.##",
            "##G..#...#",
            "#X......##",
            "#.#....XX#",
            "#.B.#...##",
            "#.##...#.#",
            "#...XXX.##",
            "##########",
        ],
    ]

    def __init__(self):
        self.n_levels = len(self.LEVELS)
        self._maps = [
            tuple(row.replace("A", ".").replace("B", ".") for row in rows)
            for rows in self.LEVELS
        ]

    def _find(self, level, ch):
        for r, row in enumerate(self.LEVELS[level]):
            if ch in row:
                return r, row.index(ch)
        raise ValueError(f"level {level} has no {ch}")

    def initial_state(self, level):
        return (level, self._find(level, "A"), self._find(level, "B"))

    def _move(self, level, pos, other, action):
        nr, nc = self._step(*pos, action)
        if self._tile(level, nr, nc) == "#" or (nr, nc) == other:
            return pos
        return (nr, nc)

    def next_state(self, state, action):
        level, a, b = state
        if action not in DIRECTIONS or self.status(state) != "playing":
            return state
        a = self._move(level, a, b, action)
        b = self._move(level, b, a, MIRROR[action])
        return (level, a, b)

    def status(self, state):
        level, a, b = state
        tiles = (self._tile(level, *a), self._tile(level, *b))
        if "X" in tiles:
            return "lost"
        if tiles == ("G", "G"):
            return "won"
        return "playing"

    def render(self, state):
        level, a, b = state
        frame = self._base_frame(level, {".": FLOOR, "#": WALL, "G": GOAL, "X": SPIKE})
        frame[a] = PLAYER
        frame[b] = TWIN
        return frame
