"""Plan in Flint's own learned model.

Best-first search (weighted A*) over the learned game, from Flint's current
picture of the level, toward its learned win condition. The estimate of what
is left counts how far each win condition is from holding: objects that must
go, objects not yet on their place, or the distance between things that must
meet. Lost states are dead ends.
"""

from __future__ import annotations

import heapq
import itertools

import numpy as np

from flint.engine import RuleGame
from flint.mind.perception import EMPTY
from flint.mind.select import Work
from flint.model import MOVES, Condition

WEIGHT = 1.5


def _positions(game: RuleGame, s: np.ndarray, name: str) -> np.ndarray:
    return np.argwhere(game._mask(s, name))


def _removers(game: RuleGame, name: str) -> set[str]:
    """Objects that a rule needs next to `name` (or with it) to make it go away."""
    partners: set[str] = set()
    objects = {o.name for o in game.spec.objects}
    for rule in game.spec.rules:
        for i, cell in enumerate(rule.lhs):
            if any(t.name == name and not t.negated for t in cell) and name not in rule.rhs[i]:
                for other in rule.lhs:
                    partners |= {t.name for t in other
                                 if not t.negated and t.name != name and t.name in objects}
    return partners


def _distance(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """For each position in a, the grid distance to the nearest position in b."""
    return np.abs(a[:, None, :] - b[None, :, :]).sum(axis=2).min(axis=1)


def _removers_cached(game: RuleGame, name: str) -> set[str]:
    cache = game.__dict__.setdefault("_flint_removers", {})
    if name not in cache:
        cache[name] = _removers(game, name)
    return cache[name]


def estimate(game: RuleGame, s: np.ndarray, win: tuple[Condition, ...]) -> float:
    total = 0.0
    for cond in win:
        a = _positions(game, s, cond.a)
        if cond.kind == "no":
            total += len(a)
            partners = [p for p in _removers_cached(game, cond.a)]
            if len(a) and partners:
                spots = np.concatenate([_positions(game, s, p) for p in partners])
                if len(spots) == 1:
                    # one thing does the removing (it must travel): nearest first
                    total += float(_distance(a, spots).min())
                elif len(spots):
                    # each one has its own place to go
                    total += float(_distance(a, spots).sum())
        elif cond.kind == "some":
            total += 0 if len(a) else 1
        else:
            b = _positions(game, s, cond.b)
            if cond.kind == "all_on":
                bset = {tuple(x) for x in b.tolist()}
                off = np.array([x for x in a.tolist() if tuple(x) not in bset])
                total += len(off)
                if len(off) and len(b):
                    total += float(_distance(off, b).sum())
            elif not len(a) or not len(b):
                total += 1
            else:
                total += float(_distance(a, b).min())
    return total


def _outcome(game: RuleGame, s: np.ndarray, k: bytes, action: str, known: dict):
    """What follows `action` in state `s`: the model's prediction, unless reality differs.

    A real outcome overrides the model where the model claimed something else.
    Where the model knows nothing (what lies under a cell it never saw
    uncovered), reality's extra detail is left out, so the same position isn't
    searched twice in two forms.
    """
    nxt = game.next_state(s, action)
    status = game.status(nxt)
    seen = known.get((k, action))
    if seen is not None:
        real, real_status = seen
        claimed = nxt != EMPTY
        if real.shape != nxt.shape or (real[claimed] != nxt[claimed]).any():
            return real, real_status
        status = real_status
    return nxt, status


def plan(game: RuleGame, start: np.ndarray, max_states: int = 20_000,
         known: dict | None = None, report: dict | None = None) -> list[str] | None:
    """A winning sequence of actions in the learned model, or None.

    `known` maps (state key, action) to the state that really followed. What
    Flint has seen happen overrides what its rules predict. If `report` is
    given, report["exhausted"] says whether a failed search tried every state
    it could reach (so no plan exists in this model), rather than stopping at
    `max_states`.
    """
    known = known or {}
    if report is not None:
        report["exhausted"] = False
    if game.status(start) != "playing":
        return None
    parents: dict[bytes, tuple[bytes, str] | None] = {}
    try:
        return _search(game, start, max_states, known, report, parents)
    finally:
        Work.states += len(parents)


def _search(game, start, max_states, known, report, parents) -> list[str] | None:
    win = game.spec.win
    counter = itertools.count()
    start_key = game.key(start)
    parents[start_key] = None
    cost = {start_key: 0}
    heap = [(WEIGHT * estimate(game, start, win), next(counter), start)]
    while heap:
        _, _, s = heapq.heappop(heap)
        k = game.key(s)
        g = cost[k]
        for action in MOVES:
            nxt, status = _outcome(game, s, k, action, known)
            nk = game.key(nxt)
            if nk in parents:
                continue
            parents[nk] = (k, action)
            cost[nk] = g + 1
            if status == "won":
                return _path(parents, nk)
            if status == "playing":
                heapq.heappush(heap, (g + 1 + WEIGHT * estimate(game, nxt, win), next(counter), nxt))
            if len(parents) >= max_states:
                return None
    if report is not None:
        report["exhausted"] = True
    return None


def _path(parents, key) -> list[str]:
    out = []
    while parents[key] is not None:
        key, action = parents[key]
        out.append(action)
    return out[::-1]
