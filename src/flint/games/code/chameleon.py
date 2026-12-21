"""Chameleon: stepping on a coloured pad gives you its colour; gates let through only the matching colour.
Written from a short brief by an author who never saw Flint's learning code.

The player starts with no colour. Walking onto a pad takes on that pad's
colour, and the player is redrawn in a shade paired with that pad. Each gate
has a colour of its own, paired with one pad colour, and the player can walk
through a gate only while carrying the paired colour; otherwise the gate is a
wall. Reaching the goal wins. "act" does nothing.

Fewest moves per level: level 1: 9, level 2: 13, level 3: 17.
"""

from __future__ import annotations

from flint.codegame import register_code_game
from flint.games.code.grid import FLOOR, GOAL, PLAYER, WALL, GridCodeGame
from flint.model import DIRECTIONS

PADS = {"r": 12, "b": 9, "y": 4}
GATES = {"R": 13, "B": 1, "Y": 11}
PLAYER_HUES = {"": PLAYER, "r": 10, "b": 15, "y": 14}


@register_code_game("chameleon")
class Chameleon(GridCodeGame):
    name = "Chameleon"
    LEVELS = [
        [
            "#########",
            "#P..r...#",
            "#.......#",
            "####R####",
            "#G......#",
            "#########",
        ],
        [
            "##########",
            "#P.#.b.#.#",
            "#..R.y.B.#",
            "#r.#####G#",
            "##########",
        ],
        [
            "############",
            "#P.r#...y..#",
            "#...R.####.#",
            "#b..#.B.G#.#",
            "#####.##.Y.#",
            "############",
        ],
    ]

    def initial_state(self, level):
        r, c = self._start(level)
        return (level, r, c, "")

    def next_state(self, state, action):
        level, r, c, hue = state
        if action not in DIRECTIONS:
            return state
        nr, nc = self._step(r, c, action)
        tile = self._tile(level, nr, nc)
        if tile == "#" or (tile in GATES and tile.lower() != hue):
            return state
        if tile in PADS:
            hue = tile
        return (level, nr, nc, hue)

    def status(self, state):
        level, r, c, _ = state
        return "won" if self._tile(level, r, c) == "G" else "playing"

    def render(self, state):
        level, r, c, hue = state
        colors = {".": FLOOR, "#": WALL, "G": GOAL, **PADS, **GATES}
        frame = self._base_frame(level, colors)
        frame[r, c] = PLAYER_HUES[hue]
        return frame
