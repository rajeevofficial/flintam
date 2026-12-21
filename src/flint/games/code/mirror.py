"""Mirror: you steer two walkers at once, the second one mirrored left to right, and both must stand on goals.
Written from a short brief by an author who never saw Flint's learning code.

Rules: the walker of colour 2 moves as pressed. The walker of colour 13 moves the
same way up and down but the opposite way left and right. Each is stopped by walls
on its own, and they cannot step into each other. Either walker falling into a hole
(colour 1) loses. You win when every goal (colour 3) has a walker on it.
"act" does nothing.

Fewest moves (by the solver): level 1: 9, level 2: 14, level 3: 20.
"""

from __future__ import annotations

from flint.codegame import register_code_game
from flint.games.code.grid import FLOOR, GOAL, PLAYER, WALL, GridCodeGame

TWIN = 13
HOLE = 1
MIRROR = {"left": "right", "right": "left", "up": "up", "down": "down"}


@register_code_game("mirror")
class Mirror(GridCodeGame):
    name = "Mirror"
    LEVELS = [
        [
            "#########",
            "#Q...#..#",
            "##..#..##",
            "#O...P#.#",
            "#O.....G#",
            "##.#G.#.#",
            "#########",
        ],
        [
            "#########",
            "#.##..OG#",
            "###.O#..#",
            "#P.#.Q..#",
            "#...##.##",
            "#G...#..#",
            "#..#....#",
            "#OO....##",
            "#########",
        ],
        [
            "###########",
            "##.#.O#.#.#",
            "#..##....##",
            "#.P.....G.#",
            "#.#.##.O..#",
            "#O.Q#.#.O.#",
            "#.#..##.#.#",
            "#.O...#..G#",
            "#..#.O....#",
            "###########",
        ],
    ]

    def __init__(self):
        super().__init__()
        self._maps = [tuple(row.replace("P", ".").replace("Q", ".") for row in rows)
                      for rows in self.LEVELS]

    def initial_state(self, level):
        r, c = self._start(level)
        for qr, row in enumerate(self.LEVELS[level]):
            if "Q" in row:
                return (level, r, c, qr, row.index("Q"))
        raise ValueError("no twin")

    def next_state(self, state, action):
        level, r, c, qr, qc = state
        if action not in MIRROR or self.status(state) != "playing":
            return state
        ar, ac = self._step(r, c, action)
        br, bc = self._step(qr, qc, MIRROR[action])
        if self._tile(level, ar, ac) == "#":
            ar, ac = r, c
        if self._tile(level, br, bc) == "#":
            br, bc = qr, qc
        if (ar, ac) == (br, bc):
            return state
        if (ar, ac) == (qr, qc) and (br, bc) == (r, c):
            return state
        return (level, ar, ac, br, bc)

    def _goals(self, level):
        return [(r, c) for r, row in enumerate(self._maps[level])
                for c, ch in enumerate(row) if ch == "G"]

    def status(self, state):
        level, r, c, qr, qc = state
        if self._tile(level, r, c) == "O" or self._tile(level, qr, qc) == "O":
            return "lost"
        on = {(r, c), (qr, qc)}
        return "won" if all(g in on for g in self._goals(level)) else "playing"

    def render(self, state):
        level, r, c, qr, qc = state
        frame = self._base_frame(level, {".": FLOOR, "#": WALL, "G": GOAL, "O": HOLE})
        frame[r, c] = PLAYER
        frame[qr, qc] = TWIN
        return frame
