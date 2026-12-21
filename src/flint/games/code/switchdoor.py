"""Switch and door: a switch changes color with each press; on the third
press a door far away opens. The rule language can show the switch's count,
but it cannot open a door that far from its cause."""

from __future__ import annotations

from flint.codegame import register_code_game
from flint.games.code.grid import FLOOR, GOAL, PLAYER, WALL, GridCodeGame

SWITCH_COLORS = (1, 8, 6, 14)  # 0, 1, 2 and 3 presses
DOOR = 9
PRESSES_TO_OPEN = 3


@register_code_game("switchdoor")
class SwitchDoor(GridCodeGame):
    name = "SwitchDoor"
    LEVELS = [
        [
            "#########",
            "#PS.....#",
            "#.......#",
            "#######D#",
            "#G......#",
            "#########",
        ],
        [
            "#########",
            "#P....S.#",
            "#.#######",
            "#.......#",
            "#####D###",
            "#G......#",
            "#########",
        ],
        [
            "###########",
            "#P.......S#",
            "#.#######.#",
            "#.#G....#.#",
            "#.#####D#.#",
            "#.........#",
            "###########",
        ],
    ]

    def initial_state(self, level):
        r, c = self._start(level)
        return (level, r, c, 0)

    def _passable(self, level, presses, r, c):
        tile = self._tile(level, r, c)
        if tile == "D":
            return presses >= PRESSES_TO_OPEN
        return tile in ".G"

    def next_state(self, state, action):
        level, r, c, presses = state
        if action == "act":
            near = any(
                self._tile(level, *self._step(r, c, d)) == "S"
                for d in ("up", "down", "left", "right")
            )
            if near and presses < PRESSES_TO_OPEN:
                presses += 1
            return (level, r, c, presses)
        nr, nc = self._step(r, c, action)
        if self._passable(level, presses, nr, nc):
            r, c = nr, nc
        return (level, r, c, presses)

    def status(self, state):
        level, r, c, _ = state
        return "won" if self._tile(level, r, c) == "G" else "playing"

    def render(self, state):
        level, r, c, presses = state
        door = FLOOR if presses >= PRESSES_TO_OPEN else DOOR
        colors = {".": FLOOR, "#": WALL, "G": GOAL, "S": SWITCH_COLORS[presses], "D": door}
        frame = self._base_frame(level, colors)
        frame[r, c] = PLAYER
        return frame
