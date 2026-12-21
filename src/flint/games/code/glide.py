"""Glide: the floor is ice, so each move slides you until something stops you.
Written from a short brief by an author who never saw Flint's learning code.

A move carries the player in that direction until the next cell is a wall,
or until the player lands on a rough patch, which stops the slide. The goal
counts only if the player comes to rest on it; sliding over it does nothing.
"act" does nothing.

Fewest moves per level: level 1: 7, level 2: 10, level 3: 12.
"""

from __future__ import annotations

from flint.codegame import register_code_game
from flint.games.code.grid import FLOOR, GOAL, PLAYER, WALL, GridCodeGame
from flint.model import DIRECTIONS

ROUGH = 7


@register_code_game("glide")
class Glide(GridCodeGame):
    name = "Glide"
    LEVELS = [
        [
            "#########",
            "#.......#",
            "#.....P.#",
            "##...#..#",
            "#.#....##",
            "###.#...#",
            "#..G....#",
            "#########",
        ],
        [
            "##########",
            "#...###..#",
            "#........#",
            "#R#......#",
            "#....#...#",
            "##...#.G##",
            "#.R...##.#",
            "#......P.#",
            "##########",
        ],
        [
            "###########",
            "#...#.R.G.#",
            "#.........#",
            "#.#.##...##",
            "#...#.#...#",
            "#...#R#.#.#",
            "##.RP..#..#",
            "#...#.....#",
            "#.......#.#",
            "###########",
        ],
    ]

    def initial_state(self, level):
        r, c = self._start(level)
        return (level, r, c)

    def next_state(self, state, action):
        level, r, c = state
        if action not in DIRECTIONS:
            return state
        while True:
            nr, nc = self._step(r, c, action)
            if self._tile(level, nr, nc) == "#":
                break
            r, c = nr, nc
            if self._tile(level, r, c) == "R":
                break
        return (level, r, c)

    def status(self, state):
        level, r, c = state
        return "won" if self._tile(level, r, c) == "G" else "playing"

    def render(self, state):
        level, r, c = state
        frame = self._base_frame(level, {".": FLOOR, "#": WALL, "G": GOAL, "R": ROUGH})
        frame[r, c] = PLAYER
        return frame
