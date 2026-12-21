"""Vault: push crates aside and collect keys to unlock doors on the way to the goal.
Written from a short brief by an author who never saw Flint's learning code.

Walking into a crate pushes it one cell if the cell beyond is empty floor;
only one crate moves at a time. Walking onto a key picks it up. Walking into
a door while carrying a key uses the key: the door vanishes and the player
steps in. Keys carried are shown as key-coloured cells along the top wall,
one per key. Reaching the goal wins. "act" does nothing.

Fewest moves per level: level 1: 10, level 2: 11, level 3: 17, level 4: 20, level 5: 20.
"""

from __future__ import annotations

from flint.codegame import register_code_game
from flint.games.code.grid import FLOOR, GOAL, PLAYER, WALL, GridCodeGame
from flint.model import DIRECTIONS

CRATE = 8
KEY = 4
DOOR = 9


@register_code_game("vault")
class Vault(GridCodeGame):
    name = "Vault"
    LEVELS = [
        [
            "##########",
            "#P.C..#..#",
            "#..k.CD.G#",
            "#.....#..#",
            "##########",
        ],
        [
            "###########",
            "#k.C...#..#",
            "#.C.#C.D.G#",
            "#P..#..#..#",
            "#.C.#C.####",
            "#...D..#k.#",
            "#####..C..#",
            "#####..D..#",
            "###########",
        ],
        [
            "############",
            "#P..C..#...#",
            "#.CC.C.D.k.#",
            "#.C.#..#.C.#",
            "#.k.#C.##D##",
            "##D##..#..G#",
            "#..C...D...#",
            "#.k.C..#.C.#",
            "############",
        ],
        [
            "###########",
            "#P..C..#k.#",
            "#.###C.#..#",
            "#.k#...D..#",
            "#..#.C.##D#",
            "#.......#G#",
            "###########",
        ],
        [
            "############",
            "#P.C.#k..C.#",
            "#.C..#.CC..#",
            "#..C.D..#..#",
            "#.k..#..#D##",
            "#C.C.#..#..#",
            "######.C#.G#",
            "#k.....C#..#",
            "############",
        ],
    ]

    def __init__(self):
        self.n_levels = len(self.LEVELS)
        self._maps = [
            tuple(row.replace("P", ".").replace("C", ".").replace("k", ".").replace("D", ".")
                  for row in rows)
            for rows in self.LEVELS
        ]

    def _all(self, level, ch):
        return tuple(sorted(
            (r, c) for r, row in enumerate(self.LEVELS[level]) for c, x in enumerate(row) if x == ch
        ))

    def initial_state(self, level):
        r, c = self._start(level)
        return (level, r, c, self._all(level, "C"), self._all(level, "k"), self._all(level, "D"), 0)

    def next_state(self, state, action):
        level, r, c, crates, keys, doors, held = state
        if action not in DIRECTIONS:
            return state
        nr, nc = self._step(r, c, action)
        if self._tile(level, nr, nc) == "#":
            return state
        if (nr, nc) in doors:
            if held == 0:
                return state
            doors = tuple(d for d in doors if d != (nr, nc))
            held -= 1
        elif (nr, nc) in crates:
            br, bc = self._step(nr, nc, action)
            if (self._tile(level, br, bc) != "." or (br, bc) in crates
                    or (br, bc) in keys or (br, bc) in doors):
                return state
            crates = tuple(sorted([x for x in crates if x != (nr, nc)] + [(br, bc)]))
        elif (nr, nc) in keys:
            keys = tuple(k for k in keys if k != (nr, nc))
            held += 1
        return (level, nr, nc, crates, keys, doors, held)

    def status(self, state):
        level, r, c = state[:3]
        return "won" if self._tile(level, r, c) == "G" else "playing"

    def render(self, state):
        level, r, c, crates, keys, doors, held = state
        frame = self._base_frame(level, {".": FLOOR, "#": WALL, "G": GOAL})
        for pos in crates:
            frame[pos] = CRATE
        for pos in keys:
            frame[pos] = KEY
        for pos in doors:
            frame[pos] = DOOR
        for i in range(held):
            frame[0, 1 + i] = KEY
        frame[r, c] = PLAYER
        return frame
