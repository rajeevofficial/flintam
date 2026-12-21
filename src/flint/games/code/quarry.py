"""Quarry: rocks fall when nothing holds them up; push crates and rocks to clear a way to the goal.
Written from a short brief by an author who never saw Flint's learning code.

Each action is one turn. First the player moves: walking into a crate pushes
it one cell in any direction, and walking sideways into a rock pushes it one
cell left or right, in both cases only into empty floor and only one object
at a time. Then every rock with empty floor directly below it drops one cell
(lowest rocks first). Rocks rest on walls, crates, other rocks, the goal and
the player. Reaching the goal wins. "act" waits a turn.

Fewest moves per level: level 1: 9, level 2: 10, level 3: 14, level 4: 16, level 5: 21.
"""

from __future__ import annotations

from flint.codegame import register_code_game
from flint.games.code.grid import FLOOR, GOAL, PLAYER, WALL, GridCodeGame
from flint.model import DIRECTIONS

ROCK = 7
CRATE = 8


@register_code_game("quarry")
class Quarry(GridCodeGame):
    name = "Quarry"
    LEVELS = [
        [
            "########",
            "#...oo.#",
            "##..oo##",
            "#.G.#P.#",
            "#o..#..#",
            "##.CC.##",
            "########",
        ],
        [
            "#########",
            "##..Co..#",
            "##.##P..#",
            "#.#....##",
            "#ooo..oG#",
            "#C#C#.o.#",
            "#########",
        ],
        [
            "##########",
            "##C#.....#",
            "##.C#.o#.#",
            "##o.C.#..#",
            "#.P#.o..C#",
            "#.o#oG.#.#",
            "#.o.#oo#.#",
            "##########",
        ],
        [
            "###########",
            "##.C....#.#",
            "#oPC#..#.##",
            "##C##C....#",
            "##o.#.#.o.#",
            "#.#...o.#.#",
            "#....##Coo#",
            "#.#Go.o.oo#",
            "###########",
        ],
        [
            "############",
            "#o.#..o.#C.#",
            "####..#....#",
            "#...o.#..#.#",
            "#.o###C....#",
            "#PC.#C#....#",
            "#...##.o.o.#",
            "##.oG..#.o##",
            "#.oC#o.ooC##",
            "############",
        ],
    ]

    def __init__(self):
        self.n_levels = len(self.LEVELS)
        self._maps = [
            tuple(row.replace("P", ".").replace("C", ".").replace("o", ".") for row in rows)
            for rows in self.LEVELS
        ]

    def _all(self, level, ch):
        return tuple(sorted(
            (r, c) for r, row in enumerate(self.LEVELS[level]) for c, x in enumerate(row) if x == ch
        ))

    def initial_state(self, level):
        r, c = self._start(level)
        return (level, r, c, self._all(level, "o"), self._all(level, "C"))

    def _empty(self, level, pos, rocks, crates, player):
        return (self._tile(level, *pos) == "." and pos not in rocks
                and pos not in crates and pos != player)

    def next_state(self, state, action):
        level, r, c, rocks, crates = state
        if self.status(state) != "playing":
            return state
        if action in DIRECTIONS:
            nr, nc = self._step(r, c, action)
            beyond = self._step(nr, nc, action)
            if self._tile(level, nr, nc) == "#":
                pass
            elif (nr, nc) in crates:
                if self._empty(level, beyond, rocks, crates, (r, c)):
                    crates = tuple(sorted([x for x in crates if x != (nr, nc)] + [beyond]))
                    r, c = nr, nc
            elif (nr, nc) in rocks:
                if action in ("left", "right") and self._empty(level, beyond, rocks, crates, (r, c)):
                    rocks = tuple(sorted([x for x in rocks if x != (nr, nc)] + [beyond]))
                    r, c = nr, nc
            else:
                r, c = nr, nc
        fallen = set(rocks)
        for rr, rc in sorted(rocks, reverse=True):
            below = (rr + 1, rc)
            if self._empty(level, below, fallen, crates, (r, c)):
                fallen.discard((rr, rc))
                fallen.add(below)
        return (level, r, c, tuple(sorted(fallen)), crates)

    def status(self, state):
        level, r, c = state[:3]
        return "won" if self._tile(level, r, c) == "G" else "playing"

    def render(self, state):
        level, r, c, rocks, crates = state
        frame = self._base_frame(level, {".": FLOOR, "#": WALL, "G": GOAL})
        for pos in rocks:
            frame[pos] = ROCK
        for pos in crates:
            frame[pos] = CRATE
        frame[r, c] = PLAYER
        return frame
