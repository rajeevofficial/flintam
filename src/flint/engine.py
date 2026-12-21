"""Run games written in the rule language, one turn at a time.

A state is a numpy array of shape (layers, height, width). Each entry holds
the index of the object on that layer in that cell, or -1 for nothing.

One turn:
1. Action phase. The `on` rules that fit the action are tried in file order.
   The first one that matches anywhere fires, and the action is used up.
   Then every fitting `on` rule marked `also` fires once, in file order.
2. Every-turn phase. Each `every` rule fires once, in file order.

A rule marked `repeat` fires again while it changes the grid, at most once
per cell of the grid, so a turn always ends.

Each rule reads the grid as the rules before it left it. When a rule fires
in a direction, it scans the grid starting from the far end in that
direction (for `down`, the bottom row first), so a column of rocks falls
together. A match is skipped if any of its cells already received an object
from the same rule this turn, so nothing moves twice in one turn.
"""

from __future__ import annotations

from typing import Protocol

import numpy as np

from flint.effort import Effort
from flint.model import DIRECTIONS, MOVES, GameSpec, Rule

EMPTY = -1
_ANY_ORDER = ("up", "down", "left", "right")
_FITS = {
    "move": ("up", "down", "left", "right"),
    "up": ("up",),
    "down": ("down",),
    "left": ("left",),
    "right": ("right",),
    "act": ("act",),
}


class GameModel(Protocol):
    """What the environment and the solver need from any game."""

    name: str
    n_levels: int

    def initial_state(self, level: int) -> object: ...
    def next_state(self, state: object, action: str) -> object: ...
    def status(self, state: object) -> str: ...
    def render(self, state: object) -> np.ndarray: ...
    def key(self, state: object) -> bytes: ...


class _Compiled:
    """A rule with names resolved to indices.

    A kind name stays a name (a string) in both sides: on the left it matches
    any of its members, and on the right it stands for the member it matched.
    """

    def __init__(self, rule: Rule, obj_index: dict[str, int], layer_index: dict[str, int],
                 obj_layer: list[int], kinds: dict[str, np.ndarray] | None = None):
        kinds = kinds or {}
        self.rule = rule
        self.kinds = kinds
        # Each left cell: list of (what, index, layer, negated), where `what`
        # is "obj", "layer" or "kind"; for a kind, `index` is its name.
        self.lhs: list[list[tuple[str, object, int, bool]]] = []
        for cell in rule.lhs:
            terms = []
            for t in cell:
                if t.name in obj_index:
                    i = obj_index[t.name]
                    terms.append(("obj", i, obj_layer[i], t.negated))
                elif t.name in kinds:
                    terms.append(("kind", t.name, obj_layer[int(kinds[t.name][0])], t.negated))
                else:
                    li = layer_index[t.name]
                    terms.append(("layer", li, li, t.negated))
            self.lhs.append(terms)
        self.rhs: list[list[object]] = [
            [n if n in kinds else obj_index[n] for n in cell] for cell in rule.rhs]
        self.length = len(rule.lhs)
        # Which way objects flow along the pattern: +1 toward its last cell,
        # -1 toward its first. Scanning starts where objects arrive, so a
        # rule moves a whole column at once however it is written.
        forward = backward = False
        for i, terms in enumerate(self.lhs):
            for what, index, _, negated in terms:
                if what == "layer" or negated or index in self.rhs[i]:
                    continue
                forward |= any(index in self.rhs[j] for j in range(i + 1, self.length))
                backward |= any(index in self.rhs[j] for j in range(i))
        self.flow = -1 if backward and not forward else 1


class RuleGame:
    """A GameModel built from a GameSpec."""

    def __init__(self, spec: GameSpec):
        self.spec = spec
        self.name = spec.name
        self.n_levels = len(spec.levels)
        self._obj_index = {o.name: i for i, o in enumerate(spec.objects)}
        self._layer_index = {name: i for i, name in enumerate(spec.layers)}
        self._obj_layer = [self._layer_index[o.layer] for o in spec.objects]
        self._colors = np.array([o.color for o in spec.objects], dtype=np.int8)
        self._kinds = {k: np.array([self._obj_index[m] for m in members])
                       for k, members in spec.kinds.items()}
        self._rules = [
            _Compiled(r, self._obj_index, self._layer_index, self._obj_layer, self._kinds)
            for r in spec.rules
        ]

    # -- GameModel --------------------------------------------------------

    def initial_state(self, level: int) -> np.ndarray:
        rows = self.spec.levels[level]
        state = np.full((len(self.spec.layers), len(rows), len(rows[0])), EMPTY, dtype=np.int16)
        for r, row in enumerate(rows):
            for c, ch in enumerate(row):
                for name in self.spec.legend[ch]:
                    i = self._obj_index[name]
                    state[self._obj_layer[i], r, c] = i
        return state

    def next_state(self, state: np.ndarray, action: str) -> np.ndarray:
        return self.step_trace(state, action)[0]

    def step_trace(self, state: np.ndarray, action: str) -> tuple[np.ndarray, list[int]]:
        """Run one turn; also return the indices of the rules that changed the grid."""
        if action not in MOVES:
            raise ValueError(f"unknown action '{action}'")
        s = state.copy()
        fired: list[int] = []
        for n, rule in enumerate(self._rules):
            r = rule.rule
            if r.trigger == "every" or r.also or action not in _FITS[r.trigger]:
                continue
            # Firing finds a match exactly when one exists on the grid as it is now.
            changed = self._run(s, rule, self._directions(rule, action))
            if self._matched:
                if changed:
                    fired.append(n)
                break
        for n, rule in enumerate(self._rules):
            r = rule.rule
            if r.also and r.trigger != "every" and action in _FITS[r.trigger]:
                if self._run(s, rule, self._directions(rule, action)):
                    fired.append(n)
        for n, rule in enumerate(self._rules):
            if rule.rule.trigger == "every" and self._run(s, rule, self._directions(rule, action)):
                fired.append(n)
        return s, fired

    def status(self, state: np.ndarray) -> str:
        if any(self._holds(state, c) for c in self.spec.lose):
            return "lost"
        if all(self._holds(state, c) for c in self.spec.win):
            return "won"
        return "playing"

    def render(self, state: np.ndarray) -> np.ndarray:
        frame = np.zeros(state.shape[1:], dtype=np.int8)
        for layer in state:
            present = layer >= 0
            frame[present] = self._colors[layer[present]]
        return frame

    def key(self, state: np.ndarray) -> bytes:
        return bytes(state.shape) + state.tobytes()

    # -- rules ------------------------------------------------------------

    def _directions(self, rule: _Compiled, action: str) -> tuple[str, ...]:
        d = rule.rule.direction
        if d == ">":
            return (action,)
        if d == "any":
            return _ANY_ORDER
        return (d,)

    @staticmethod
    def _anchors(s: np.ndarray, rule: _Compiled, direction: str) -> list[tuple[int, int]]:
        """Anchor cells in scan order: from the end where objects arrive first.

        For a rule whose objects flow toward its last cell, that is the far
        end of `direction`; for one whose objects flow back, the near end.

        Only anchors where the whole pattern fits on the grid and every
        positive term of every cell holds are returned. This changes nothing:
        a cell that starts to satisfy a positive term while the rule fires
        must have received an object from this rule, and such matches are
        skipped anyway. (Negative terms can become true when an object
        leaves, so they are checked at firing time.)
        """
        Effort.scans += 1
        dr, dc = DIRECTIONS[direction]
        h, w = s.shape[1:]
        span_r, span_c = (rule.length - 1) * dr, (rule.length - 1) * dc
        r0, r1 = max(0, -span_r), h - max(0, span_r)
        c0, c1 = max(0, -span_c), w - max(0, span_c)
        if r0 >= r1 or c0 >= c1:
            return []
        mask = np.ones((r1 - r0, c1 - c0), dtype=bool)
        for i, terms in enumerate(rule.lhs):
            for what, index, layer, negated in terms:
                if negated:
                    continue
                grid = s[layer, r0 + i * dr:r1 + i * dr, c0 + i * dc:c1 + i * dc]
                if what == "layer":
                    mask &= grid >= 0
                elif what == "kind":
                    mask &= np.isin(grid, rule.kinds[index])
                else:
                    mask &= grid == index
        found = np.argwhere(mask)
        Effort.anchors += len(found)
        if found.size == 0:
            return []
        rows, cols = found[:, 0] + r0, found[:, 1] + c0
        fr, fc = dr * rule.flow, dc * rule.flow
        keys = np.lexsort((-cols if fc > 0 else cols, -rows if fr > 0 else rows))
        return [(int(rows[k]), int(cols[k])) for k in keys]

    def _cells(self, s: np.ndarray, rule: _Compiled, direction: str, r: int, c: int):
        dr, dc = DIRECTIONS[direction]
        h, w = s.shape[1:]
        cells = []
        for i in range(rule.length):
            rr, cc = r + i * dr, c + i * dc
            if not (0 <= rr < h and 0 <= cc < w):
                return None
            cells.append((rr, cc))
        return cells

    def _match(self, s: np.ndarray, rule: _Compiled, cells):
        """Return, per cell, the (layer, object) pairs bound by positive terms,
        and the object each kind name bound to; None if no match."""
        bound: list[list[tuple[int, int]]] = []
        kinds: dict[str, int] = {}
        for (r, c), terms in zip(cells, rule.lhs):
            cell_bound = []
            for what, index, layer, negated in terms:
                here = int(s[layer, r, c])
                if what == "layer":
                    present = here >= 0
                elif what == "kind":
                    present = here in rule.kinds[index]
                else:
                    present = here == index
                if present == negated:
                    return None
                if not negated:
                    cell_bound.append((layer, here))
                    if what == "kind":
                        # A kind named more than once matches the same member each time.
                        if kinds.setdefault(index, here) != here:
                            return None
            bound.append(cell_bound)
        return bound, kinds

    def _first_match(self, s: np.ndarray, rule: _Compiled, direction: str) -> bool:
        for r, c in self._anchors(s, rule, direction):
            cells = self._cells(s, rule, direction, r, c)
            if cells is not None and self._match(s, rule, cells) is not None:
                return True
        return False

    def _run(self, s: np.ndarray, rule: _Compiled, directions: tuple[str, ...]) -> bool:
        """Fire the rule, and for a repeating rule fire again while it changes
        the grid, at most once per cell of the grid, so a turn always ends.
        `self._matched` tells whether the first firing found a match."""
        changed = self._fire(s, rule, directions)
        matched = self._matched
        if rule.rule.repeat and changed:
            for _ in range(s.shape[1] * s.shape[2] - 1):
                if not self._fire(s, rule, directions):
                    break
        self._matched = matched
        return changed

    def _fire(self, s: np.ndarray, rule: _Compiled, directions: tuple[str, ...]) -> bool:
        """Apply the rule; return whether the grid changed."""
        received: set[tuple[int, int]] = set()
        changed = False
        self._matched = False
        if rule.rule.when and not all(self._holds(s, c) for c in rule.rule.when):
            return False
        for direction in directions:
            for r, c in self._anchors(s, rule, direction):
                cells = self._cells(s, rule, direction, r, c)
                if cells is None or any(cell in received for cell in cells):
                    continue
                found = self._match(s, rule, cells)
                if found is None:
                    continue
                bound, kinds = found
                self._matched = True
                for (rr, cc), cell_bound, rhs_names in zip(cells, bound, rule.rhs):
                    rhs = [kinds[n] if isinstance(n, str) else n for n in rhs_names]
                    for layer, obj in cell_bound:
                        if obj not in rhs:
                            s[layer, rr, cc] = EMPTY
                            changed = True
                    for obj in rhs:
                        layer = self._obj_layer[obj]
                        if s[layer, rr, cc] != obj:
                            s[layer, rr, cc] = obj
                            received.add((rr, cc))
                            changed = True
        if self._matched:
            for effect in rule.rule.then:
                changed |= self._effect(s, effect)
        return changed

    def _effect(self, s: np.ndarray, effect) -> bool:
        """Apply one effect; return whether the grid changed."""
        mask = self._mask(s, effect.a)
        cells = np.argwhere(mask)  # reading order: row by row from the top-left
        if effect.kind == "one":
            cells = cells[:1]
        layer = self._layer_of_name(effect.a)
        for r, c in cells:
            s[layer, r, c] = EMPTY
            if effect.b is not None:
                obj = self._obj_index[effect.b]
                s[self._obj_layer[obj], r, c] = obj
        return len(cells) > 0

    def _layer_of_name(self, name: str) -> int:
        if name in self._kinds:
            return self._obj_layer[int(self._kinds[name][0])]
        return self._obj_layer[self._obj_index[name]]

    # -- conditions -------------------------------------------------------

    def _mask(self, s: np.ndarray, name: str) -> np.ndarray:
        if name in self._kinds:
            members = self._kinds[name]
            return np.isin(s[self._obj_layer[int(members[0])]], members)
        i = self._obj_index[name]
        return s[self._obj_layer[i]] == i

    def _holds(self, s: np.ndarray, cond) -> bool:
        a = self._mask(s, cond.a)
        if cond.kind == "no":
            return not a.any()
        if cond.kind == "some":
            return bool(a.any())
        b = self._mask(s, cond.b)
        if cond.kind == "all_on":
            return bool((~a | b).all())
        return bool((a & b).any())
