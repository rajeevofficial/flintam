"""Skate: an ice rink where you slide until something stops you, and must come to rest on the goal.
Written from a short brief by an author who never saw Flint's learning code.

Rules: a move sends you sliding in that direction until the next cell is a wall.
Snow (colour 7) stops you on the snow cell. Sliding over the goal does not count:
you win only when you come to rest on it. "act" does nothing.

Fewest moves (by the solver): level 1: 7, level 2: 12, level 3: 14.
"""

from __future__ import annotations

from flint.codegame import register_code_game
from flint.games.code.grid import FLOOR, GOAL, PLAYER, WALL, GridCodeGame

SNOW = 7


@register_code_game("skate")
class Skate(GridCodeGame):
    name = "Skate"
    LEVELS = [
        [
            "#######",
            "#...P##",
            "#..#..#",
            "##....#",
            "#....G#",
            "#..#..#",
            "#######",
        ],
        [
            "#########",
            "#.......#",
            "#...#...#",
            "#......##",
            "#......##",
            "#..###.G#",
            "#...#P###",
            "###.....#",
            "#########",
        ],
        [
            "##########",
            "#.....#..#",
            "#.....S..#",
            "###.#.##.#",
            "####..S.G#",
            "#..#...#.#",
            "##......S#",
            "#P.......#",
            "#..#....##",
            "##########",
        ],
    ]

    def initial_state(self, level):
        r, c = self._start(level)
        return (level, r, c)

    def next_state(self, state, action):
        level, r, c = state
        if action not in ("up", "down", "left", "right"):
            return state
        while True:
            nr, nc = self._step(r, c, action)
            if self._tile(level, nr, nc) == "#":
                break
            r, c = nr, nc
            if self._tile(level, r, c) == "S":
                break
        return (level, r, c)

    def status(self, state):
        level, r, c = state
        return "won" if self._tile(level, r, c) == "G" else "playing"

    def render(self, state):
        level, r, c = state
        frame = self._base_frame(level, {".": FLOOR, "#": WALL, "G": GOAL, "S": SNOW})
        frame[r, c] = PLAYER
        return frame
