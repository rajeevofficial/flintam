"""Flip: a side view where "act" turns gravity upside down.
Written from a short brief by an author who never saw Flint's learning code.

After every action the player falls in the direction of gravity until it
lands on a wall. Left and right step one cell sideways (then the player
falls); up and down do nothing; "act" flips gravity between down and up. The
player's colour shows which way gravity pulls. Touching a spike loses;
reaching the goal wins, and the goal catches a falling player.

Fewest moves per level: level 1: 7, level 2: 10, level 3: 14.
"""

from __future__ import annotations

from flint.codegame import register_code_game
from flint.games.code.grid import FLOOR, GOAL, PLAYER, WALL, GridCodeGame

PLAYER_FLIPPED = 10
SPIKE = 12
SIDEWAYS = {"left": (0, -1), "right": (0, 1)}


@register_code_game("flip")
class Flip(GridCodeGame):
    name = "Flip"
    LEVELS = [
        [
            "#########",
            "#G#.....#",
            "#.....#.#",
            "#.X...#.#",
            "#.#.#P#X#",
            "#...##X.#",
            "#########",
        ],
        [
            "##########",
            "#....#.#X#",
            "#.#.....##",
            "#..X.X##.#",
            "##PX..#..#",
            "#.###.X..#",
            "#.G.....##",
            "##########",
        ],
        [
            "###########",
            "#X....#...#",
            "###.X.#.#.#",
            "##........#",
            "##...#.XG##",
            "#...X##..##",
            "#..X##X.#X#",
            "##..PX....#",
            "###########",
        ],
    ]

    def initial_state(self, level):
        r, c = self._start(level)
        return self._fall((level, r, c, False))

    def _fall(self, state):
        level, r, c, up = state
        dr = -1 if up else 1
        while self._tile(level, r, c) not in "GX" and self._tile(level, r + dr, c) != "#":
            r += dr
        return (level, r, c, up)

    def next_state(self, state, action):
        if self.status(state) != "playing":
            return state
        level, r, c, up = state
        if action == "act":
            up = not up
        elif action in SIDEWAYS:
            nc = c + SIDEWAYS[action][1]
            if self._tile(level, r, nc) != "#":
                c = nc
        else:
            return state
        return self._fall((level, r, c, up))

    def status(self, state):
        level, r, c, _ = state
        tile = self._tile(level, r, c)
        if tile == "X":
            return "lost"
        return "won" if tile == "G" else "playing"

    def render(self, state):
        level, r, c, up = state
        frame = self._base_frame(level, {".": FLOOR, "#": WALL, "G": GOAL, "X": SPIKE})
        frame[r, c] = PLAYER_FLIPPED if up else PLAYER
        return frame
