"""Ladder: a side view with gravity, where you climb ladders, fall when unsupported and avoid spikes on the way to the goal.
Written from a short brief by an author who never saw Flint's learning code.

Rules: left and right walk. Up climbs only while you are on a ladder (colour 10);
down climbs onto or along a ladder. After every move, if you are not on a ladder and
nothing solid (wall or ladder) is below you, you fall until something stops you.
Touching spikes (colour 4) loses. You win when you come to rest on the goal.
"act" does nothing.

Fewest moves (by the solver): level 1: 9, level 2: 14, level 3: 18.
"""

from __future__ import annotations

from flint.codegame import register_code_game
from flint.games.code.grid import FLOOR, GOAL, PLAYER, WALL, GridCodeGame

LADDER = 10
SPIKES = 4


@register_code_game("ladder")
class Ladder(GridCodeGame):
    name = "Ladder"
    LEVELS = [
        [
            "########",
            "###.P..#",
            "#..H##.#",
            "#H#H^###",
            "#H##H..#",
            "#H.G####",
            "########",
        ],
        [
            "#########",
            "#.G.#PHH#",
            "##HH#...#",
            "##H^#.H##",
            "##H.##.H#",
            "#H#HH##.#",
            "##H#H...#",
            "#####H###",
            "#########",
        ],
        [
            "###########",
            "#P##.#.#^##",
            "#.......###",
            "#HHH##.#.##",
            "#H..###.#.#",
            "#^^H#...HH#",
            "#.#..H###H#",
            "#^#####^#.#",
            "##.#.##H.H#",
            "####H.^G.##",
            "###########",
        ],
    ]

    def initial_state(self, level):
        r, c = self._start(level)
        return self._fall((level, r, c))

    def _fall(self, state):
        level, r, c = state
        while self._tile(level, r, c) not in "H^":
            below = self._tile(level, r + 1, c)
            if below in "#H":
                break
            r += 1
        return (level, r, c)

    def next_state(self, state, action):
        level, r, c = state
        if self._tile(level, r, c) == "^":
            return state
        here = self._tile(level, r, c)
        nr, nc = r, c
        if action in ("left", "right"):
            nr, nc = self._step(r, c, action)
        elif action == "up" and here == "H":
            nr, nc = r - 1, c
        elif action == "down":
            if here == "H" or self._tile(level, r + 1, c) == "H":
                nr, nc = r + 1, c
        else:
            return state
        if self._tile(level, nr, nc) == "#":
            nr, nc = r, c
        return self._fall((level, nr, nc))

    def status(self, state):
        level, r, c = state
        tile = self._tile(level, r, c)
        if tile == "^":
            return "lost"
        return "won" if tile == "G" else "playing"

    def render(self, state):
        level, r, c = state
        frame = self._base_frame(
            level, {".": FLOOR, "#": WALL, "G": GOAL, "H": LADDER, "^": SPIKES})
        frame[r, c] = PLAYER
        return frame
