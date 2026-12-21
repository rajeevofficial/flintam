"""Phase: red and blue barriers take turns being solid, and "act" swaps which colour is solid.
Written from a short brief by an author who never saw Flint's learning code.

Rules: a red barrier is solid when drawn in colour 4 and open when drawn in colour 12;
a blue barrier is solid in colour 1 and open in colour 9. Exactly one colour is solid
at a time. "act" swaps them, unless you are standing in a barrier that would become
solid. Walls block. You win on the goal.

Fewest moves (by the solver): level 1: 9, level 2: 14, level 3: 20.
"""

from __future__ import annotations

from flint.codegame import register_code_game
from flint.games.code.grid import FLOOR, GOAL, PLAYER, WALL, GridCodeGame

RED_SOLID, RED_OPEN = 4, 12
BLUE_SOLID, BLUE_OPEN = 1, 9


@register_code_game("phase")
class Phase(GridCodeGame):
    name = "Phase"
    LEVELS = [
        [
            "########",
            "#r#..###",
            "#P...#.#",
            "#b..r.b#",
            "#####bG#",
            "##rbb#r#",
            "########",
        ],
        [
            "#########",
            "##bb#.###",
            "#..b#.#.#",
            "#P.rr.###",
            "#r###b.##",
            "##r.r.b##",
            "#.#r##..#",
            "#.G.r.r##",
            "#########",
        ],
        [
            "###########",
            "#P.#rb#b#.#",
            "#r.#r.r####",
            "##r.#.#.###",
            "#bbbbr##..#",
            "###bb.#b#.#",
            "#rrr.r###.#",
            "#.#b##..###",
            "#..bGr#####",
            "###########",
        ],
    ]

    def initial_state(self, level):
        r, c = self._start(level)
        return (level, r, c, 0)  # mode 0: red solid; mode 1: blue solid

    @staticmethod
    def _solid(mode):
        return "r" if mode == 0 else "b"

    def next_state(self, state, action):
        level, r, c, mode = state
        if action == "act":
            new = 1 - mode
            if self._tile(level, r, c) == self._solid(new):
                return state
            return (level, r, c, new)
        nr, nc = self._step(r, c, action)
        tile = self._tile(level, nr, nc)
        if tile == "#" or tile == self._solid(mode):
            return state
        return (level, nr, nc, mode)

    def status(self, state):
        level, r, c, _ = state
        return "won" if self._tile(level, r, c) == "G" else "playing"

    def render(self, state):
        level, r, c, mode = state
        colors = {".": FLOOR, "#": WALL, "G": GOAL,
                  "r": RED_SOLID if mode == 0 else RED_OPEN,
                  "b": BLUE_SOLID if mode == 1 else BLUE_OPEN}
        frame = self._base_frame(level, colors)
        frame[r, c] = PLAYER
        return frame
