"""Rockslide: colour every floor cell while rocks fall around you.
Written from a short brief by an author who never saw Flint's learning code.

Each action is one turn. The player moves first, colouring every cell it
enters; walking sideways into a rock pushes it one cell left or right into
an empty cell (one rock at a time). Then every rock with an empty cell
directly below drops one cell (lowest rocks first). Rocks rest on walls,
other rocks and the player. A rock colours each cell it moves into, and the
cells where rocks start are already coloured. The level is won once every
non-wall cell is coloured. "act" waits a turn.

Fewest moves per level: level 1: 9, level 2: 15, level 3: 18, level 4: 21, level 5: 24.
"""

from __future__ import annotations

from flint.codegame import register_code_game
from flint.games.code.grid import FLOOR, PLAYER, WALL, GridCodeGame
from flint.model import DIRECTIONS

ROCK = 8
INK = 7


@register_code_game("rockslide")
class Rockslide(GridCodeGame):
    name = "Rockslide"
    LEVELS = [
        [
            "#######",
            "#...o.#",
            "#..#oP#",
            "#..#o.#",
            "##.#o##",
            "#######",
        ],
        [
            "########",
            "#.#.####",
            "#.#..###",
            "#...o..#",
            "#.oooPo#",
            "########",
        ],
        [
            "########",
            "#..P.###",
            "#..#...#",
            "#...o###",
            "#oo.o..#",
            "##o##o##",
            "########",
        ],
        [
            "#########",
            "#......##",
            "###.##P.#",
            "##..o.#.#",
            "#o..#o#o#",
            "##o..o#o#",
            "#########",
        ],
        [
            "#########",
            "##oo.#.##",
            "#o##.#.##",
            "##.o....#",
            "##o#..#.#",
            "#o#....P#",
            "##..ooo##",
            "#########",
        ],
    ]

    def __init__(self):
        self.n_levels = len(self.LEVELS)
        self._maps = [
            tuple(row.replace("P", ".").replace("o", ".") for row in rows)
            for rows in self.LEVELS
        ]
        self._open = [
            sum(ch != "#" for row in rows for ch in row) for rows in self._maps
        ]

    def initial_state(self, level):
        r, c = self._start(level)
        rocks = tuple(sorted(
            (rr, rc) for rr, row in enumerate(self.LEVELS[level]) for rc, x in enumerate(row)
            if x == "o"
        ))
        return (level, r, c, rocks, tuple(sorted(rocks + ((r, c),))))

    def _empty(self, level, pos, rocks, player):
        return self._tile(level, *pos) != "#" and pos not in rocks and pos != player

    def next_state(self, state, action):
        level, r, c, rocks, inked = state
        inked = set(inked)
        if action in DIRECTIONS:
            nr, nc = self._step(r, c, action)
            if self._tile(level, nr, nc) == "#":
                pass
            elif (nr, nc) in rocks:
                beyond = self._step(nr, nc, action)
                if action in ("left", "right") and self._empty(level, beyond, rocks, (r, c)):
                    rocks = tuple(sorted([x for x in rocks if x != (nr, nc)] + [beyond]))
                    inked.add(beyond)
                    r, c = nr, nc
            else:
                r, c = nr, nc
            inked.add((r, c))
        fallen = set(rocks)
        for rr, rc in sorted(rocks, reverse=True):
            below = (rr + 1, rc)
            if self._empty(level, below, fallen, (r, c)):
                fallen.discard((rr, rc))
                fallen.add(below)
                inked.add(below)
        return (level, r, c, tuple(sorted(fallen)), tuple(sorted(inked)))

    def status(self, state):
        level, _, _, _, inked = state
        return "won" if len(inked) == self._open[level] else "playing"

    def render(self, state):
        level, r, c, rocks, inked = state
        frame = self._base_frame(level, {".": FLOOR, "#": WALL})
        for pos in inked:
            frame[pos] = INK
        for pos in rocks:
            frame[pos] = ROCK
        frame[r, c] = PLAYER
        return frame
