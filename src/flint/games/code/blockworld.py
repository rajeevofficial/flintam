"""Shared pieces for the block-world games (storeroom, dustfall, cavern, tiler).
Written from a short brief by an author who never saw Flint's learning code.

Not a game by itself. Map characters: '#' wall, '.' floor, 'G' goal, 'o' a cell
to colour, 'K' key, 'D' door, 'C' crate, 'R' rock, 'P' the player.
"""

from __future__ import annotations

import numpy as np

from flint.games.code.grid import FLOOR, GOAL, PLAYER, WALL, GridCodeGame

CARRYING = 12
KEY = 14
DOOR = 9
CRATE = 6
ROCK = 8
BLANK = 1
PAINTED = 11

OBJECTS = "KDCR"


class BlockWorld(GridCodeGame):
    """Crates pushed into empty floor; keys picked up and used on doors; cells
    coloured by walking on them; rocks that fall while the floor below is empty."""

    def __init__(self):
        super().__init__()
        self._maps = [
            tuple("".join("." if ch in "P" + OBJECTS else ch for ch in row) for row in rows)
            for rows in self.LEVELS
        ]

    def _find(self, level, chars):
        return tuple(sorted((r, c) for r, row in enumerate(self.LEVELS[level])
                            for c, ch in enumerate(row) if ch in chars))

    def initial_state(self, level):
        r, c = self._start(level)
        state = (level, r, c, False, self._find(level, "C"), self._find(level, "R"),
                 self._find(level, "K"), self._find(level, "D"), ())
        return self._settle(state)

    def _empty_floor(self, state, r, c):
        level, pr, pc, _, crates, rocks, keys, doors, _ = state
        if self._tile(level, r, c) != ".":
            return False
        cell = (r, c)
        return cell != (pr, pc) and cell not in crates and cell not in rocks \
            and cell not in keys and cell not in doors

    def _settle(self, state):
        level, pr, pc, carry, crates, rocks, keys, doors, painted = state
        rocks = list(rocks)
        changed = True
        while changed:
            changed = False
            for i in sorted(range(len(rocks)), key=lambda j: -rocks[j][0]):
                rr, rc = rocks[i]
                probe = (level, pr, pc, carry, crates, tuple(rocks), keys, doors, painted)
                while self._empty_floor(probe, rr + 1, rc):
                    rr += 1
                    rocks[i] = (rr, rc)
                    probe = (level, pr, pc, carry, crates, tuple(rocks), keys, doors, painted)
                    changed = True
        return (level, pr, pc, carry, crates, tuple(sorted(rocks)), keys, doors, painted)

    def next_state(self, state, action):
        if action not in ("up", "down", "left", "right") or self.status(state) != "playing":
            return state
        level, r, c, carry, crates, rocks, keys, doors, painted = state
        nr, nc = self._step(r, c, action)
        br, bc = self._step(nr, nc, action)
        cell = (nr, nc)
        if self._tile(level, nr, nc) == "#":
            return state
        if cell in crates:
            if not self._empty_floor(state, br, bc):
                return state
            crates = tuple(sorted([x for x in crates if x != cell] + [(br, bc)]))
        elif cell in rocks:
            if action not in ("left", "right") or not self._empty_floor(state, br, bc):
                return state
            rocks = tuple(sorted([x for x in rocks if x != cell] + [(br, bc)]))
        elif cell in doors:
            if not carry:
                return state
            doors = tuple(x for x in doors if x != cell)
            carry = False
        elif cell in keys:
            if carry:
                return state
            keys = tuple(x for x in keys if x != cell)
            carry = True
        if self._tile(level, nr, nc) == "o" and cell not in painted:
            painted = tuple(sorted(painted + (cell,)))
        return self._settle((level, nr, nc, carry, crates, rocks, keys, doors, painted))

    def _cells(self, level, ch):
        return [(r, c) for r, row in enumerate(self._maps[level])
                for c, x in enumerate(row) if x == ch]

    def status(self, state):
        level, r, c, _, _, _, _, _, painted = state
        if len(painted) < len(self._cells(level, "o")):
            return "playing"
        if self._cells(level, "G") and self._tile(level, r, c) != "G":
            return "playing"
        return "won"

    def render(self, state):
        level, r, c, carry, crates, rocks, keys, doors, painted = state
        frame = self._base_frame(level, {".": FLOOR, "#": WALL, "G": GOAL, "o": BLANK})
        for pr, pc in painted:
            frame[pr, pc] = PAINTED
        for cells, color in ((crates, CRATE), (rocks, ROCK), (keys, KEY), (doors, DOOR)):
            for xr, xc in cells:
                frame[xr, xc] = color
        frame[r, c] = CARRYING if carry else PLAYER
        return np.asarray(frame, dtype=np.int8)
