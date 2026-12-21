"""Build small levels for a rewritten game, and check them.

Layouts come from the levels Flint saw: either a fresh grid holding the
objects of one of those levels in new places, or a piece of one of them,
cropped, maybe mirrored, with a few objects moved. Every layout is 5x5 to
7x7 with a border.

A level is kept only if it can be won under the new rules, takes thought
(enough moves, and random play rarely wins it), and the old game can't win
it: not Flint's learned original, and, when a check is given, not the real
game either. The cheap checks run before random play, the costly one.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass

import time

import numpy as np

from flint.engine import RuleGame
from flint.mind.perception import BG, EMPTY, SOLID
from flint.mind.worlds import ArrayGame
from flint.model import MOVES
from flint.solver import solve

MIN_SIDE, MAX_SIDE = 5, 7
MIN_FEWEST = 8
RANDOM_TRIES = 100
RANDOM_MAX_WINS = 4
CAP_FACTOR = 5


# -- layouts -----------------------------------------------------------------

def _edges(s: np.ndarray) -> list[tuple[int, int]]:
    h, w = s.shape[1:]
    return [(int(s[BG, r, c]), int(s[SOLID, r, c])) for r in range(h) for c in range(w)
            if r in (0, h - 1) or c in (0, w - 1)]


def _style(originals: list[np.ndarray]):
    border = Counter(p for s in originals for p in _edges(s)).most_common(1)[0][0]
    inner = Counter(int(v) for s in originals for v in s[BG, 1:-1, 1:-1].ravel() if v != EMPTY)
    fill = inner.most_common(1)[0][0] if inner else border[0]
    return border, fill


def _frame(h: int, w: int, border, fill) -> np.ndarray:
    s = np.full((2, h, w), EMPTY, dtype=np.int16)
    s[BG] = fill
    s[BG, [0, -1], :] = border[0]
    s[BG, :, [0, -1]] = border[0]
    s[SOLID, [0, -1], :] = border[1]
    s[SOLID, :, [0, -1]] = border[1]
    return s


def _items(s: np.ndarray, fill: int) -> list[tuple[int, int]]:
    inner = s[:, 1:-1, 1:-1]
    return [(int(b), int(o)) for b, o in zip(inner[BG].ravel(), inner[SOLID].ravel())
            if (b, o) not in ((fill, EMPTY), (EMPTY, EMPTY))]  # floor and unseen cells aren't items


def _cap(src: np.ndarray) -> tuple[int, int]:
    """Largest sides for a level made from `src`: 7, or the original's own size if bigger."""
    return max(MAX_SIDE, src.shape[1]), max(MAX_SIDE, src.shape[2])


def _random_layout(originals, border, fill, rng) -> np.ndarray:
    """A fresh grid holding every object of one original, in new places."""
    src = originals[int(rng.integers(len(originals)))]
    cap_h, cap_w = _cap(src)
    h, w = int(rng.integers(MIN_SIDE, cap_h + 1)), int(rng.integers(MIN_SIDE, cap_w + 1))
    items = _items(src, fill)
    while (h - 2) * (w - 2) < 2 * len(items) and (h < cap_h or w < cap_w):
        if h < cap_h and (h <= w or w >= cap_w):
            h += 1
        else:
            w += 1
    if (h - 2) * (w - 2) < len(items):  # crowded original: only its own size fits it all
        h, w = src.shape[1], src.shape[2]
    s = _frame(h, w, border, fill)
    rng.shuffle(items)
    cells = [(r, c) for r in range(1, h - 1) for c in range(1, w - 1)]
    order = rng.permutation(len(cells))
    for k, (b, o) in enumerate(items):
        r, c = cells[order[k]]
        s[BG, r, c], s[SOLID, r, c] = b, o
    return s


def _changed_original(originals, border, fill, rng) -> np.ndarray:
    """A piece of one original, up to all of it, maybe mirrored, with a few objects moved."""
    whole = originals[int(rng.integers(len(originals)))]
    cap_h, cap_w = _cap(whole)
    src = whole[:, 1:-1, 1:-1]
    ih = min(src.shape[1], int(rng.integers(MIN_SIDE, cap_h + 1)) - 2)
    iw = min(src.shape[2], int(rng.integers(MIN_SIDE, cap_w + 1)) - 2)
    ih, iw = max(ih, MIN_SIDE - 2), max(iw, MIN_SIDE - 2)
    s = _frame(ih + 2, iw + 2, border, fill)
    r0 = int(rng.integers(max(1, src.shape[1] - ih + 1)))
    c0 = int(rng.integers(max(1, src.shape[2] - iw + 1)))
    piece = src[:, r0:r0 + ih, c0:c0 + iw]
    if rng.random() < 0.5:
        piece = piece[:, :, ::-1]
    if rng.random() < 0.5:
        piece = piece[:, ::-1, :]
    s[:, 1:1 + piece.shape[1], 1:1 + piece.shape[2]] = piece
    inner = s[:, 1:-1, 1:-1]
    for _ in range(int(rng.integers(1, 4))):
        full = np.argwhere(inner[SOLID] != EMPTY)
        free = np.argwhere(inner[SOLID] == EMPTY)
        if not len(full) or not len(free):
            break
        a = full[int(rng.integers(len(full)))]
        b = free[int(rng.integers(len(free)))]
        inner[SOLID, b[0], b[1]] = inner[SOLID, a[0], a[1]]
        inner[SOLID, a[0], a[1]] = EMPTY
    holes = (inner == EMPTY).all(axis=0)  # cells Flint never saw, or left by a floorless object
    inner[BG][holes] = fill
    return s


KINDS = ("random", "changed")
MIN_SHARE = 0.05  # every kind keeps being tried a little


class LayoutMaker:
    """Makes levels of either kind from the levels Flint saw."""

    def __init__(self, originals: list[np.ndarray]):
        self.originals = originals
        self.border, self.fill = _style(originals)

    def make(self, kind: str, rng: np.random.Generator) -> np.ndarray:
        build = _random_layout if kind == "random" else _changed_original
        return build(self.originals, self.border, self.fill, rng)


def pick_kind(stats: dict[str, list[int]], rng: np.random.Generator) -> str:
    """Choose a kind of level, more often the one that gives levels the new
    game can win for the least time: a level too big to prove costs seconds.
    `stats[kind]` is [levels the new game could win, levels tried, seconds spent]."""
    score = np.array([(stats[k][0] + 1) / (stats[k][2] + 1) for k in KINDS])
    p = score / score.sum()
    p = np.maximum(p, MIN_SHARE)
    return KINDS[int(rng.choice(len(KINDS), p=p / p.sum()))]


def layouts(originals: list[np.ndarray], background: frozenset[int],
            rng: np.random.Generator) -> Iterator[np.ndarray]:
    """An endless stream of levels, alternating the two ways of making one."""
    maker = LayoutMaker(originals)
    while True:
        yield maker.make("random", rng)
        yield maker.make("changed", rng)


# -- checks --------------------------------------------------------------------

@dataclass
class Verdict:
    kept: bool
    reason: str
    fewest: int | None = None
    random_wins: int | None = None


def _random_wins(game: ArrayGame, cap: int, rng: np.random.Generator,
                 deadline: float | None = None,
                 clock: Callable[[], float] = time.monotonic) -> int:
    wins = 0
    for _ in range(RANDOM_TRIES):
        if deadline is not None and clock() >= deadline:
            break
        s = game.initial_state(0)
        for _ in range(cap):
            s = game.next_state(s, MOVES[int(rng.integers(len(MOVES)))])
            status = game.status(s)
            if status != "playing":
                wins += status == "won"
                break
        if wins > RANDOM_MAX_WINS:
            break
    return wins


def check_level(new: RuleGame, old: RuleGame, level: np.ndarray, rng: np.random.Generator,
                real: Callable[[np.ndarray], str] | None = None,
                max_states: int = 50_000, deadline: float | None = None,
                clock: Callable[[], float] = time.monotonic) -> Verdict:
    """With a `deadline` (a value of `clock`, by default the wall clock), stop
    as "out of time" once it passes."""
    def late() -> bool:
        return deadline is not None and clock() >= deadline

    game = ArrayGame(new.spec, [level])
    start = game.status(game.initial_state(0))
    if start == "won":
        return Verdict(False, "won at start")
    if start == "lost":
        return Verdict(False, "can't be won")
    result = solve(game, 0, max_states, deadline, clock)
    if late():
        return Verdict(False, "out of time")
    if result.status == "too_big":
        return Verdict(False, "too big to prove")
    if result.status != "solved":
        return Verdict(False, "can't be won")
    fewest = result.min_actions
    if fewest < MIN_FEWEST:
        return Verdict(False, "too easy: fewest moves under 8", fewest)
    # The old game's check is cheap and random play is not, so the old game goes first.
    before = ArrayGame(old.spec, [level])
    old_start = before.status(before.initial_state(0))
    if old_start == "won":
        return Verdict(False, "old game wins it", fewest)
    if old_start != "lost":
        old_result = solve(before, 0, max_states, deadline, clock)
        if late():
            return Verdict(False, "out of time", fewest)
        if old_result.status == "solved":
            return Verdict(False, "old game wins it", fewest)
        if old_result.status == "too_big":
            return Verdict(False, "too big to prove", fewest)
    wins = _random_wins(game, CAP_FACTOR * fewest, rng, deadline, clock)
    if late():
        return Verdict(False, "out of time", fewest)
    if wins > RANDOM_MAX_WINS:
        return Verdict(False, "too easy: random play wins", fewest, wins)
    if real is not None:
        answer = real(level, deadline=deadline, clock=clock)
        if late():
            return Verdict(False, "out of time", fewest, wins)
        if answer == "can":
            return Verdict(False, "real game wins it", fewest, wins)
        if answer != "cannot":
            return Verdict(False, "can't check against the real game", fewest, wins)
    return Verdict(True, "kept", fewest, wins)
