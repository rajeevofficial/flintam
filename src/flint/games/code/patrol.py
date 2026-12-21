"""Patrol: guards walk back and forth on their own; reach the goal without being caught.
Written from a short brief by an author who never saw Flint's learning code.

Every action is one turn. The player moves first ("act" waits in place), then
each guard takes one step the way it faces. A guard that would walk into a
wall or another guard turns around instead of stepping. A guard's colour shows
which way it faces. Sharing a cell with a guard loses; standing on the goal
wins.

Fewest moves per level: level 1: 9, level 2: 14, level 3: 16.
"""

from __future__ import annotations

from flint.codegame import register_code_game
from flint.games.code.grid import FLOOR, GOAL, PLAYER, WALL, GridCodeGame
from flint.model import DIRECTIONS

CAUGHT = 1
FACING = {">": "right", "<": "left", "v": "down", "^": "up"}
REVERSE = {"right": "left", "left": "right", "down": "up", "up": "down"}
GUARD_COLORS = {"right": 12, "left": 13, "down": 14, "up": 11}


@register_code_game("patrol")
class Patrol(GridCodeGame):
    name = "Patrol"
    LEVELS = [
        [
            "###########",
            "###.###^###",
            "###.###.###",
            "#P.....v.G#",
            "###.###.###",
            "###########",
        ],
        [
            "##########",
            "#P..>...##",
            "#.####^.##",
            "#.#..<..##",
            "#.#.###.##",
            "#.<.....G#",
            "##########",
        ],
        [
            "############",
            "#P.#....v..#",
            "#..#.......#",
            "#..#.###.###",
            "#...>....###",
            "#####.##.###",
            "#...^.#..###",
            "#.###.#..#.#",
            "#..G..#....#",
            "############",
        ],
    ]

    def __init__(self):
        self.n_levels = len(self.LEVELS)
        self._maps = []
        for rows in self.LEVELS:
            clean = rows
            for ch in "P><v^":
                clean = [row.replace(ch, ".") for row in clean]
            self._maps.append(tuple(clean))

    def initial_state(self, level):
        r, c = self._start(level)
        guards = []
        for gr, row in enumerate(self.LEVELS[level]):
            for gc, ch in enumerate(row):
                if ch in FACING:
                    guards.append((gr, gc, FACING[ch]))
        return (level, r, c, tuple(sorted(guards)), False)

    def next_state(self, state, action):
        level, r, c, guards, caught = state
        if self.status(state) != "playing":
            return state
        if action in DIRECTIONS:
            nr, nc = self._step(r, c, action)
            if self._tile(level, nr, nc) != "#":
                r, c = nr, nc
        if any((gr, gc) == (r, c) for gr, gc, _ in guards):
            return (level, r, c, guards, True)
        moved = []
        cells = {(gr, gc) for gr, gc, _ in guards}
        for gr, gc, facing in guards:
            nr, nc = self._step(gr, gc, facing)
            if self._tile(level, nr, nc) == "#" or (nr, nc) in cells:
                moved.append((gr, gc, REVERSE[facing]))
            else:
                cells.discard((gr, gc))
                cells.add((nr, nc))
                moved.append((nr, nc, facing))
        guards = tuple(sorted(moved))
        caught = any((gr, gc) == (r, c) for gr, gc, _ in guards)
        return (level, r, c, guards, caught)

    def status(self, state):
        level, r, c, _, caught = state
        if caught:
            return "lost"
        return "won" if self._tile(level, r, c) == "G" else "playing"

    def render(self, state):
        level, r, c, guards, caught = state
        frame = self._base_frame(level, {".": FLOOR, "#": WALL, "G": GOAL})
        for gr, gc, facing in guards:
            frame[gr, gc] = GUARD_COLORS[facing]
        frame[r, c] = CAUGHT if caught else PLAYER
        return frame
