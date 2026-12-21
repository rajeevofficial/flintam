"""Small hand-made learned-style games for the invention tests."""

import numpy as np

from flint.mind.perception import EMPTY, Picture
from flint.mind.worlds import ArrayGame
from flint.model import Condition, Rule, Term

o = Picture.obj
FLOOR, PAD, WALL, PLAYER, CRATE = 0, 3, 5, 2, 9
CHARS = {".": (FLOOR, EMPTY), "#": (FLOOR, WALL), "P": (FLOOR, PLAYER),
         "C": (FLOOR, CRATE), "o": (PAD, EMPTY), "X": (PAD, CRATE)}

WALK = Rule("move", ">", ((Term(o(PLAYER)),), (Term("solid", True),)), ((), (o(PLAYER),)))
PUSH = Rule("move", ">", ((Term(o(PLAYER)),), (Term(o(CRATE)),), (Term("solid", True),)),
            ((), (o(PLAYER),), (o(CRATE),)))
WIN = (Condition("all_on", o(CRATE), o(PAD)),)


def spec(rules, win=WIN, lose=()):
    pic = Picture()
    pic.background = {FLOOR, PAD}
    return pic.spec(tuple(rules), tuple(win), tuple(lose))


def level(rows):
    s = np.full((2, len(rows), len(rows[0])), EMPTY, dtype=np.int16)
    for r, row in enumerate(rows):
        for c, ch in enumerate(row):
            s[0, r, c], s[1, r, c] = CHARS[ch]
    return s


PUSH_LEVEL = level([
    "#######",
    "#P....#",
    "#.C...#",
    "#.#.C.#",
    "#...#o#",
    "#o....#",
    "#######",
])


def push_world():
    """The new game: crates can be pushed. Levels are small and varied."""
    return ArrayGame(spec([PUSH, WALK]), [PUSH_LEVEL])


def walk_world():
    """The old game: the player walks, nothing can be pushed."""
    return ArrayGame(spec([WALK]), [PUSH_LEVEL])
