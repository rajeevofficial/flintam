"""Portals: stepping onto a portal moves you to its twin, far away. Moving
something across the board is beyond what local pattern rules can say."""

from __future__ import annotations

from flint.codegame import register_code_game
from flint.games.code.grid import FLOOR, GOAL, PLAYER, WALL, GridCodeGame

PORTAL_COLORS = {"A": 7, "B": 10, "C": 12}


@register_code_game("portals")
class Portals(GridCodeGame):
    name = "Portals"
    PORTAL_COLOR = PORTAL_COLORS["A"]
    LEVELS = [
        [
            "#########",
            "#P......#",
            "#A#######",
            "#.....AG#",
            "#########",
        ],
        [
            "###########",
            "#P......B.#",
            "#.#########",
            "#......A#B#",
            "###########",
            "#A.......G#",
            "###########",
        ],
        [
            "#############",
            "#P.......A###",
            "#####C#######",
            "#A#...#...#C#",
            "#...#...#B###",
            "#############",
            "#B.......G###",
            "#############",
        ],
    ]

    def __init__(self):
        super().__init__()
        self._twins = []
        for rows in self._maps:
            twins = {}
            for letter in PORTAL_COLORS:
                spots = [(r, c) for r, row in enumerate(rows) for c, ch in enumerate(row) if ch == letter]
                if spots:
                    if len(spots) != 2:
                        raise ValueError(f"portal {letter} needs exactly two spots")
                    twins[spots[0]], twins[spots[1]] = spots[1], spots[0]
            self._twins.append(twins)

    def initial_state(self, level):
        r, c = self._start(level)
        return (level, r, c)

    def next_state(self, state, action):
        level, r, c = state
        if action == "act":
            return state
        nr, nc = self._step(r, c, action)
        tile = self._tile(level, nr, nc)
        if tile in PORTAL_COLORS:
            nr, nc = self._twins[level][(nr, nc)]
        elif tile not in ".G":
            return state
        return (level, nr, nc)

    def status(self, state):
        level, r, c = state
        return "won" if self._tile(level, r, c) == "G" else "playing"

    def render(self, state):
        level, r, c = state
        colors = {".": FLOOR, "#": WALL, "G": GOAL, **PORTAL_COLORS}
        frame = self._base_frame(level, colors)
        frame[r, c] = PLAYER
        return frame
