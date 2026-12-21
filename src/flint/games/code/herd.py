"""Herd: every box copies your moves; steer them all onto the targets using walls.
Written from a short brief by an author who never saw Flint's learning code.

When the player moves, every box first tries to move one cell the same way.
A box stops if a wall, another box that cannot move, or the player is in the
way. Then the player moves, unless a wall or a box is in the way. The player
never pushes. When every target is covered by a box, the level is won.
"act" does nothing.

Fewest moves per level: level 1: 8, level 2: 12, level 3: 18.
"""

from __future__ import annotations

from flint.codegame import register_code_game
from flint.games.code.grid import FLOOR, GOAL, PLAYER, WALL, GridCodeGame
from flint.model import DIRECTIONS

BOX = 4
BOX_ON_TARGET = 6


@register_code_game("herd")
class Herd(GridCodeGame):
    name = "Herd"
    LEVELS = [
        [
            "########",
            "#.T...P#",
            "#....###",
            "#....#.#",
            "#.....B#",
            "#..#...#",
            "########",
        ],
        [
            "#########",
            "#....#..#",
            "##.B....#",
            "#.T..#..#",
            "#.#.#...#",
            "#..#...P#",
            "#.B..#.T#",
            "#########",
        ],
        [
            "#########",
            "#...T#.B#",
            "#...P#..#",
            "#...T..B#",
            "#T..##..#",
            "##.#..B##",
            "#..##...#",
            "#########",
        ],
    ]

    def __init__(self):
        self.n_levels = len(self.LEVELS)
        self._maps = [
            tuple(row.replace("P", ".").replace("B", ".").replace("*", "T") for row in rows)
            for rows in self.LEVELS
        ]

    def initial_state(self, level):
        r, c = self._start(level)
        boxes = [
            (br, bc)
            for br, row in enumerate(self.LEVELS[level])
            for bc, ch in enumerate(row)
            if ch in "B*"
        ]
        return (level, r, c, tuple(sorted(boxes)))

    def next_state(self, state, action):
        level, r, c, boxes = state
        if action not in DIRECTIONS:
            return state
        dr, dc = DIRECTIONS[action]
        # Boxes furthest along the move go first, so a line of boxes moves together.
        order = sorted(boxes, key=lambda b: -(b[0] * dr + b[1] * dc))
        occupied = set(boxes)
        for br, bc in order:
            nr, nc = br + dr, bc + dc
            if self._tile(level, nr, nc) == "#" or (nr, nc) in occupied or (nr, nc) == (r, c):
                continue
            occupied.discard((br, bc))
            occupied.add((nr, nc))
        nr, nc = r + dr, c + dc
        if self._tile(level, nr, nc) != "#" and (nr, nc) not in occupied:
            r, c = nr, nc
        return (level, r, c, tuple(sorted(occupied)))

    def status(self, state):
        level, _, _, boxes = state
        targets = [
            (tr, tc)
            for tr, row in enumerate(self._maps[level])
            for tc, ch in enumerate(row)
            if ch == "T"
        ]
        return "won" if all(t in boxes for t in targets) else "playing"

    def render(self, state):
        level, r, c, boxes = state
        frame = self._base_frame(level, {".": FLOOR, "#": WALL, "T": GOAL})
        for br, bc in boxes:
            frame[br, bc] = BOX_ON_TARGET if self._tile(level, br, bc) == "T" else BOX
        frame[r, c] = PLAYER
        return frame
