"""Inklock: colour every floor cell by walking over it, without stepping on a coloured cell twice; keys open doors.
Written from a short brief by an author who never saw Flint's learning code.

Every cell the player enters changes colour, and a coloured cell can't be
entered again. Walking onto a key picks it up (and colours the cell). Walking
into a door while carrying a key uses the key, opens the door and colours
that cell too. Keys carried are shown as key-coloured cells along the top
wall, one per key. The level is won once every non-wall cell is coloured.
"act" does nothing.

Fewest moves per level: level 1: 13, level 2: 15, level 3: 21, level 4: 27, level 5: 35.
"""

from __future__ import annotations

from flint.codegame import register_code_game
from flint.games.code.grid import FLOOR, PLAYER, WALL, GridCodeGame
from flint.model import DIRECTIONS

INK = 7
KEY = 4
DOOR = 9


@register_code_game("inklock")
class Inklock(GridCodeGame):
    name = "Inklock"
    LEVELS = [
        [
            "########",
            "#P...k.#",
            "#.####.#",
            "#...D..#",
            "########",
        ],
        [
            "########",
            "#.##...#",
            "#.D#.P.#",
            "#..#.###",
            "#.k..###",
            "########",
        ],
        [
            "########",
            "#P.....#",
            "##...k.#",
            "##.###.#",
            "##...D.#",
            "##Dk#..#",
            "########",
        ],
        [
            "#########",
            "#...###.#",
            "#....P#.#",
            "#....#DD#",
            "#k#..#..#",
            "#......k#",
            "#########",
        ],
        [
            "##########",
            "##.....###",
            "#D.#...###",
            "#.##.P.###",
            "#.D....k##",
            "#.....#k.#",
            "#...Dk...#",
            "##########",
        ],
    ]

    def __init__(self):
        self.n_levels = len(self.LEVELS)
        self._maps = [
            tuple(row.replace("P", ".").replace("k", ".").replace("D", ".") for row in rows)
            for rows in self.LEVELS
        ]
        self._open = [
            frozenset((r, c) for r, row in enumerate(rows) for c, ch in enumerate(row) if ch != "#")
            for rows in self._maps
        ]

    def _all(self, level, ch):
        return tuple(sorted(
            (r, c) for r, row in enumerate(self.LEVELS[level]) for c, x in enumerate(row) if x == ch
        ))

    def initial_state(self, level):
        r, c = self._start(level)
        return (level, r, c, ((r, c),), self._all(level, "k"), self._all(level, "D"), 0)

    def next_state(self, state, action):
        level, r, c, inked, keys, doors, held = state
        if action not in DIRECTIONS:
            return state
        nr, nc = self._step(r, c, action)
        if self._tile(level, nr, nc) == "#" or (nr, nc) in inked:
            return state
        if (nr, nc) in doors:
            if held == 0:
                return state
            doors = tuple(d for d in doors if d != (nr, nc))
            held -= 1
        elif (nr, nc) in keys:
            keys = tuple(k for k in keys if k != (nr, nc))
            held += 1
        inked = tuple(sorted(inked + ((nr, nc),)))
        return (level, nr, nc, inked, keys, doors, held)

    def status(self, state):
        level, _, _, inked = state[:4]
        return "won" if len(inked) == len(self._open[level]) else "playing"

    def render(self, state):
        level, r, c, inked, keys, doors, held = state
        frame = self._base_frame(level, {".": FLOOR, "#": WALL})
        for pos in inked:
            frame[pos] = INK
        for pos in keys:
            frame[pos] = KEY
        for pos in doors:
            frame[pos] = DOOR
        for i in range(held):
            frame[0, 1 + i] = KEY
        frame[r, c] = PLAYER
        return frame
