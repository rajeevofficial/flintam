"""Tow: you cannot push crates, only pull them while gripping, and must drag every crate onto a target.
Written from a short brief by an author who never saw Flint's learning code.

Rules: "act" switches your grip on and off; you are colour 2 when not gripping and
colour 10 when gripping. Crates (colour 6) block you. While gripping, when you step
away from a crate right behind you, the crate follows into the cell you left.
A crate on a target (colour 11) turns colour 14. You win when every target has a crate.

Fewest moves (by the solver): level 1: 10, level 2: 18, level 3: 28.
"""

from __future__ import annotations

from flint.codegame import register_code_game
from flint.games.code.grid import FLOOR, PLAYER, WALL, GridCodeGame

GRIP = 10
CRATE = 6
TARGET = 11
CRATE_ON_TARGET = 14


@register_code_game("tow")
class Tow(GridCodeGame):
    name = "Tow"
    LEVELS = [
        [
            "#######",
            "#P....#",
            "#..#..#",
            "##..#.#",
            "#.T..C#",
            "#######",
        ],
        [
            "########",
            "#P.C...#",
            "#......#",
            "###C..##",
            "##.#TT.#",
            "#.#....#",
            "#...#.##",
            "########",
        ],
        [
            "##########",
            "##.#.#C..#",
            "##..#....#",
            "##....P..#",
            "###..##.##",
            "#...T....#",
            "##..#CT.##",
            "#...T...C#",
            "##########",
        ],
    ]

    def __init__(self):
        super().__init__()
        self._maps = [tuple(row.replace("P", ".").replace("C", ".") for row in rows)
                      for rows in self.LEVELS]

    def initial_state(self, level):
        r, c = self._start(level)
        crates = tuple(sorted((cr, cc) for cr, row in enumerate(self.LEVELS[level])
                              for cc, ch in enumerate(row) if ch == "C"))
        return (level, r, c, False, crates)

    def next_state(self, state, action):
        level, r, c, grip, crates = state
        if action == "act":
            return (level, r, c, not grip, crates)
        nr, nc = self._step(r, c, action)
        if self._tile(level, nr, nc) == "#" or (nr, nc) in crates:
            return state
        if grip:
            br, bc = r - (nr - r), c - (nc - c)
            if (br, bc) in crates:
                crates = tuple(sorted([x for x in crates if x != (br, bc)] + [(r, c)]))
        return (level, nr, nc, grip, crates)

    def _targets(self, level):
        return [(r, c) for r, row in enumerate(self._maps[level])
                for c, ch in enumerate(row) if ch == "T"]

    def status(self, state):
        level, _, _, _, crates = state
        return "won" if all(t in crates for t in self._targets(level)) else "playing"

    def render(self, state):
        level, r, c, grip, crates = state
        frame = self._base_frame(level, {".": FLOOR, "#": WALL, "T": TARGET})
        for cr, cc in crates:
            frame[cr, cc] = CRATE_ON_TARGET if self._tile(level, cr, cc) == "T" else CRATE
        frame[r, c] = GRIP if grip else PLAYER
        return frame
