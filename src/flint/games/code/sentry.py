"""Sentry: guards march back and forth on their own each turn; reach the goal without meeting one.
Written from a short brief by an author who never saw Flint's learning code.

Rules: you move first, then every guard takes one step in its direction. A guard's
colour shows its direction (right 4, left 8, down 11, up 14). A guard facing a wall
or another guard turns around instead of stepping. Sharing a cell with a guard loses.
"act" waits a turn. You win on the goal.

Fewest moves (by the solver): level 1: 11, level 2: 18, level 3: 26.
"""

from __future__ import annotations

from flint.codegame import register_code_game
from flint.games.code.grid import FLOOR, GOAL, PLAYER, WALL, GridCodeGame

GUARD_DIRS = {">": (0, 1), "<": (0, -1), "v": (1, 0), "^": (-1, 0)}
GUARD_COLORS = {">": 4, "<": 8, "v": 11, "^": 14}
REVERSE = {">": "<", "<": ">", "v": "^", "^": "v"}


@register_code_game("sentry")
class Sentry(GridCodeGame):
    name = "Sentry"
    LEVELS = [
        [
            "#########",
            "#P.....##",
            "###.#####",
            "#<......#",
            "###.#.###",
            "#...#..G#",
            "#########",
        ],
        [
            "###########",
            "#P.#..v...#",
            "#..#......#",
            "#..>......#",
            "#..#..#...#",
            "#.##..#^..#",
            "#.....#..G#",
            "###########",
        ],
        [
            "###########",
            "#P..#.....#",
            "#.#.#.#v#.#",
            "#.#<......#",
            "#..^#.#.#.#",
            "###.#>....#",
            "#.....#.#^#",
            "#.#.#....<#",
            "#.....#.#G#",
            "###########",
        ],
    ]

    def __init__(self):
        super().__init__()
        self._maps = [
            tuple("".join("." if ch in "P<>v^" else ch for ch in row) for row in rows)
            for rows in self.LEVELS
        ]

    def initial_state(self, level):
        r, c = self._start(level)
        guards = []
        for gr, row in enumerate(self.LEVELS[level]):
            for gc, ch in enumerate(row):
                if ch in GUARD_DIRS:
                    guards.append((gr, gc, ch))
        return (level, r, c, tuple(sorted(guards)))

    def next_state(self, state, action):
        level, r, c, guards = state
        if self.status(state) != "playing":
            return state
        if action in ("up", "down", "left", "right"):
            nr, nc = self._step(r, c, action)
            if self._tile(level, nr, nc) != "#":
                r, c = nr, nc
        if any((gr, gc) == (r, c) for gr, gc, _ in guards):
            return (level, r, c, guards)
        occupied = {(gr, gc) for gr, gc, _ in guards}
        moved = []
        for gr, gc, d in guards:
            dr, dc = GUARD_DIRS[d]
            nr, nc = gr + dr, gc + dc
            if self._tile(level, nr, nc) == "#" or (nr, nc) in occupied:
                moved.append((gr, gc, REVERSE[d]))
                continue
            occupied.discard((gr, gc))
            occupied.add((nr, nc))
            moved.append((nr, nc, d))
        return (level, r, c, tuple(sorted(moved)))

    def status(self, state):
        level, r, c, guards = state
        if any((gr, gc) == (r, c) for gr, gc, _ in guards):
            return "lost"
        return "won" if self._tile(level, r, c) == "G" else "playing"

    def render(self, state):
        level, r, c, guards = state
        frame = self._base_frame(level, {".": FLOOR, "#": WALL, "G": GOAL})
        frame[r, c] = PLAYER
        for gr, gc, d in guards:
            frame[gr, gc] = GUARD_COLORS[d]
        return frame
