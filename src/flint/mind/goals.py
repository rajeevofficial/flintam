"""Learn what winning and losing look like.

The candidates are every condition the rule language has (`no X`, `some X`,
`all X on Y`, `some X on Y`) over the colors seen. A win needs a set that
holds on every state that won and on no state that didn't; losing is learned
the same way. Flint keeps the smallest set that fits: one condition if one
is enough, else two.
"""

from __future__ import annotations

import numpy as np

from flint.mind.perception import BG, SOLID, Picture
from flint.model import Condition


def _members(name: str, picture: Picture) -> list[int]:
    """The colours a name stands for: one colour, or the members of a kind."""
    kinds = picture.spec_kinds()
    if name in kinds:
        return [int(m[1:]) for m in kinds[name]]
    return [int(name[1:])]


def _is_background(name: str, picture: Picture) -> bool:
    return _members(name, picture)[0] in picture.background


def _candidates(colors: list[int], picture: Picture) -> list[Condition]:
    """Simplest first: `no`, `some`, then `some X on Y`, then `all X on Y`.

    Kinds come before single colours, so a goal about something that changes
    colour is said of the whole kind. Among the two-name forms, a solid
    standing on a background comes first, since that is how one thing can be
    "on" another.
    """
    kinds = [k for k, members in picture.spec_kinds().items()
             if members and any(int(m[1:]) in colors for m in members)]
    names = kinds + [Picture.obj(c) for c in colors]
    out = [Condition(kind, a) for kind in ("no", "some") for a in names]
    pairs = [(a, b) for a in names for b in names
             if a != b and not set(_members(a, picture)) & set(_members(b, picture))]
    pairs.sort(key=lambda ab: (_is_background(ab[0], picture), not _is_background(ab[1], picture)))
    out += [Condition(kind, a, b) for kind in ("some_on", "all_on") for a, b in pairs]
    return out


def _holds(cond: Condition, states: np.ndarray, picture: Picture) -> np.ndarray:
    """One truth value per state (states has shape (n, 2, h, w))."""
    def mask(name: str) -> np.ndarray:
        colors = _members(name, picture)
        layer = BG if colors[0] in picture.background else SOLID
        return np.isin(states[:, layer], colors)

    a = mask(cond.a)
    if cond.kind == "no":
        return ~a.any(axis=(1, 2))
    if cond.kind == "some":
        return a.any(axis=(1, 2))
    b = mask(cond.b)
    if cond.kind == "all_on":
        return (~a | b).all(axis=(1, 2))
    return (a & b).any(axis=(1, 2))


def _stack(states: list[np.ndarray]) -> dict[tuple, np.ndarray]:
    """Group states by shape, dropping repeats."""
    groups: dict[tuple, dict[bytes, np.ndarray]] = {}
    for s in states:
        groups.setdefault(s.shape, {}).setdefault(s.tobytes(), s)
    return {shape: np.stack(list(g.values())) for shape, g in groups.items()}


def _truth(cond: Condition, groups: dict[tuple, np.ndarray], picture: Picture) -> np.ndarray:
    parts = [_holds(cond, g, picture) for g in groups.values()]
    return np.concatenate(parts) if parts else np.zeros(0, dtype=bool)


def learn_conditions(positives: list[np.ndarray], negatives: list[np.ndarray], colors: set[int],
                     picture: Picture) -> tuple[Condition, ...] | None:
    if not positives:
        return None
    pos, neg = _stack(positives), _stack(negatives)
    holding: list[tuple[Condition, np.ndarray]] = []
    for cond in _candidates(sorted(colors), picture):
        if _truth(cond, pos, picture).all():
            truth = _truth(cond, neg, picture)
            if not truth.any():
                return (cond,)
            holding.append((cond, truth))
    if len(holding) < 2:
        return None
    matrix = np.array([t for _, t in holding], dtype=np.int32)
    both = matrix @ matrix.T  # how many negatives each pair would still accept
    for i in range(len(holding)):
        for j in range(i + 1, len(holding)):
            if both[i, j] == 0:
                return (holding[i][0], holding[j][0])
    return None


MAX_ANY = 4


def learn_any(positives: list[np.ndarray], negatives: list[np.ndarray], colors: set[int],
              picture: Picture) -> tuple[Condition, ...] | None:
    """Conditions of which any one is enough (as losing is checked): each holds
    on no negative, and together they hold on every positive. Chosen greedily,
    simplest first, at most MAX_ANY of them."""
    if not positives:
        return None
    pos, neg = _stack(positives), _stack(negatives)
    useful: list[tuple[Condition, np.ndarray]] = []
    for cond in _candidates(sorted(colors), picture):
        if _truth(cond, neg, picture).any():
            continue
        truth = _truth(cond, pos, picture)
        if truth.all():
            return (cond,)
        if truth.any():
            useful.append((cond, truth))
    covered = np.zeros(sum(len(g) for g in pos.values()), dtype=bool)
    chosen: list[Condition] = []
    while not covered.all() and len(chosen) < MAX_ANY:
        best = max(useful, key=lambda ct: (ct[1] & ~covered).sum(), default=None)
        if best is None or not (best[1] & ~covered).any():
            return None
        chosen.append(best[0])
        covered |= best[1]
    return tuple(chosen) if covered.all() else None
