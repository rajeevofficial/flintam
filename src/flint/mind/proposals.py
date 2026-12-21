"""Propose rules from what changed.

After each action Flint looks at the cells that changed and writes candidate
rules around them, in the rule language. A candidate covers a line of 1 to 3
cells that includes a changed cell: along the direction of a move (as an
action rule), in every direction (as an every-turn rule), or in any direction
for `act`. Each line is written at three levels of generality:

1. exact: every object present, and `no` for empty layers;
2. solid: the solid object or `no solid`, plus the background only where it changed;
3. minimal: changed cells carry only what changed; the rest says solid or `no solid`.

After a move, every-turn rules are proposed at the exact level only for
single cells (such as "a crate standing on a pad turns into a placed crate"),
which keeps the number of candidates down.

A layer that changed and had an object before is always named on the left,
because a rule can only remove what it matched.

When a solid vanishes from one cell and turns up further along a straight,
empty line, it slid. Flint then proposes the one-step move marked `repeat`
(it keeps going until blocked), on the action and as an every-turn rule, both
on its own and as an `also` rule that follows a first step. The exact version
names the floor it slid over, so a different floor can stop it.

When two or more solids step one cell along the axis of a move action
(with it or against it), Flint also proposes, for each, that it moves `also`: alongside whatever the
action moves first, in that fixed direction (a second piece that steps with
or against the first, say). Steps across the axis are left to every-turn rules.

When a turn changes cells far apart (more than two steps from any other
change), the far change may be an effect of the near one: a key picked up
here lights a mark over there. Flint then writes the near change's candidate
rules again, each with the far change as an effect anywhere on the grid
(`then one X -> Y`, `then all X -> Y`, or `then one X ->` for a removal).
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from flint.mind.perception import BG, EMPTY, SOLID, Picture, Transition
from flint.model import DIRECTIONS, Effect, Rule, Term

__all__ = ["Transition", "propose", "MAX_PROPOSALS"]

MAX_PROPOSALS = 200
# How far apart (in steps) two changes may be and still count as one event.
NEAR = 2
# How many local candidates get a distant effect attached.
WITH_EFFECTS = 12
LAYER_NAMES = ("background", "solid")
_DIRS = ("up", "down", "left", "right")


def propose(t: Transition, picture: Picture) -> list[Rule]:
    before, after = t.before, t.after
    changed = (before != after).any(axis=0)
    if not changed.any():
        return []
    cells = [(int(r), int(c)) for r, c in np.argwhere(changed)]
    shapes: list[tuple[str, str, str, tuple[str, ...]]] = []  # (trigger, direction, scan dir, levels)
    if t.action in DIRECTIONS:
        shapes += [("move", ">", t.action, ("minimal", "solid", "exact")),
                   (t.action, ">", t.action, ("minimal", "solid", "exact"))]
        every_levels = ("minimal", "solid", "exact1")
    else:
        shapes += [("act", "any", d, ("minimal", "solid", "exact")) for d in _DIRS]
        every_levels = ("minimal", "solid", "exact")
    for d in _DIRS:
        shapes.append(("every", d, d, every_levels))
    for d in _DIRS:
        shapes.append(("every", "any", d, every_levels))

    out: list[Rule] = []
    seen: set[Rule] = set()
    if t.action in DIRECTIONS:
        for rule in _shifts(cells, t.action, before, after):
            if rule not in seen:
                seen.add(rule)
                out.append(rule)
    for rule in (_slides(before, after, t.action) + _alongside(before, after, t.action)
                 + _distant(t, picture, cells)):
        if rule not in seen:
            seen.add(rule)
            out.append(rule)
    for trigger, direction, scan, levels in shapes:
        for level in levels:
            for window in _windows(cells, scan, before.shape[1:]):
                if level == "exact1" and len(window) > 1:
                    continue
                rule = _rule(trigger, direction, window, before, after,
                             "exact" if level == "exact1" else level, changed)
                if rule is not None and rule not in seen:
                    seen.add(rule)
                    out.append(rule)
                    if len(out) >= MAX_PROPOSALS:
                        return out
    return out


def _shifts(cells, direction: str, before, after) -> list[Rule]:
    """Guess that a line of solids moved one step with the action.

    Things tend to persist and move rather than vanish. When a solid in a
    changed cell has a line of solids ahead of it ending in an empty cell,
    propose that the whole line shifts, even if something else (a fall, say)
    changed the end result in the same turn. Where the floor on the line
    changed too, a second version writes the new floor, without naming the
    old one, so one rule covers a trail painted over any floor.
    """
    dr, dc = DIRECTIONS[direction]
    h, w = before.shape[1:]
    out = []
    for r, c in cells:
        line = []
        for i in range(3):
            rr, cc = r + i * dr, c + i * dc
            if not (0 <= rr < h and 0 <= cc < w):
                break
            line.append(int(before[SOLID, rr, cc]))
            if line[-1] == EMPTY:
                break
        if len(line) < 2 or line[-1] != EMPTY or EMPTY in line[:-1]:
            continue
        movers = line[:-1]
        lhs = tuple((Term(Picture.obj(x)),) for x in movers) + ((Term("solid", True),),)
        rhs = ((),) + tuple((Picture.obj(x),) for x in movers)
        out.append(Rule("move", ">", lhs, rhs))
        # The same move, also leaving a new floor where the floor changed
        # (a painted trail), whatever floor was there before.
        cells_on_line = [(r + i * dr, c + i * dc) for i in range(len(line))]
        floors = [int(after[BG, rr, cc]) if before[BG, rr, cc] != after[BG, rr, cc]
                  and after[BG, rr, cc] != EMPTY else None for rr, cc in cells_on_line]
        if any(f is not None for f in floors):
            painted = tuple(((Picture.obj(f),) if f is not None else ()) + cell
                            for f, cell in zip(floors, rhs))
            out.append(Rule("move", ">", lhs, painted))
    return out


def _slides(before, after, action: str) -> list[Rule]:
    """Repeating one-step moves for solids that slid more than one cell."""
    h, w = before.shape[1:]
    gone = [(int(r), int(c)) for r, c in np.argwhere((before[SOLID] != EMPTY) & (after[SOLID] != before[SOLID]))]
    came = [(int(r), int(c)) for r, c in np.argwhere((after[SOLID] != EMPTY) & (after[SOLID] != before[SOLID]))]
    out: list[Rule] = []
    for r, c in gone:
        x = int(before[SOLID, r, c])
        for d, (dr, dc) in DIRECTIONS.items():
            for rr, cc in came:
                if int(after[SOLID, rr, cc]) != x:
                    continue
                steps = (rr - r) * dr + (cc - c) * dc
                if steps < 2 or (rr, cc) != (r + steps * dr, c + steps * dc):
                    continue
                path = [(r + i * dr, c + i * dc) for i in range(1, steps + 1)]
                if any(before[SOLID, pr, pc] != EMPTY for pr, pc in path):
                    continue
                name = Picture.obj(x)
                floors = {int(before[BG, pr, pc]) for pr, pc in path[:-1]}
                bodies = [((Term(name),), ())]
                if len(floors) == 1 and EMPTY not in floors:
                    f = Picture.obj(floors.pop())
                    bodies.append(((Term(name), Term(f)), (f,)))
                triggers = [("every", d)]
                if action == d:
                    triggers = [("move", ">"), (action, ">")] + triggers
                for trigger, direction in triggers:
                    for first, kept in bodies:
                        lhs = (first, (Term("solid", True),))
                        rhs = (kept, (name,))
                        for also in (False, True):
                            if also and trigger == "every":
                                continue
                            out.append(Rule(trigger, direction, lhs, rhs, repeat=True, also=also))
    return out


def _groups(cells) -> list[list[tuple[int, int]]]:
    """Changed cells, grouped: cells within NEAR steps of each other are one group."""
    groups: list[list[tuple[int, int]]] = []
    for cell in cells:
        joined = [g for g in groups
                  if any(abs(cell[0] - r) + abs(cell[1] - c) <= NEAR for r, c in g)]
        merged = [cell] + [x for g in joined for x in g]
        groups = [g for g in groups if g not in joined] + [merged]
    return groups


def _effects(far, before, after) -> list[Effect]:
    """What changed in far cells, written as effects: X became Y, or X went.

    "all" is proposed only when two or more far cells changed the same way.
    """
    changes: list[tuple[int, int | None]] = []
    for r, c in far:
        lost = [int(before[layer, r, c]) for layer in (BG, SOLID)
                if before[layer, r, c] != after[layer, r, c] and before[layer, r, c] != EMPTY]
        gained = [int(after[layer, r, c]) for layer in (BG, SOLID)
                  if before[layer, r, c] != after[layer, r, c] and after[layer, r, c] != EMPTY]
        changes += [(x, y) for x in lost for y in gained or [None]]
    out: list[Effect] = []
    for x, y in changes:
        b = None if y is None else Picture.obj(y)
        kinds = ("one", "all") if changes.count((x, y)) > 1 else ("one",)
        for kind in kinds:
            e = Effect(kind, Picture.obj(x), b)
            if e not in out:
                out.append(e)
    return out


def _distant(t: Transition, picture: Picture, cells) -> list[Rule]:
    """Near-change candidates carrying a far change as an effect."""
    groups = _groups(cells)
    if len(groups) < 2:
        return []
    out: list[Rule] = []
    for i, near in enumerate(groups):
        far = [cell for j, g in enumerate(groups) if j != i for cell in g]
        effects = _effects(far, t.before, t.after)
        if not effects:
            continue
        local_after = t.after.copy()
        for r, c in far:
            local_after[:, r, c] = t.before[:, r, c]
        local = [r for r in propose(Transition(t.before, t.action, local_after), picture)
                 if r.trigger != "every"][:WITH_EFFECTS]
        for rule in local:
            for effect in effects:
                out.append(replace(rule, then=(effect,)))
    return out


def _alongside(before, after, action: str) -> list[Rule]:
    """`also` rules for solids that stepped one cell on this action."""
    if action not in DIRECTIONS:
        return []
    axis = {"left": ("left", "right"), "right": ("left", "right"),
            "up": ("up", "down"), "down": ("up", "down")}[action]
    h, w = before.shape[1:]
    shifts: list[tuple[int, str]] = []
    for r, c in np.argwhere((before[SOLID] != EMPTY) & (after[SOLID] != before[SOLID])):
        r, c = int(r), int(c)
        x = int(before[SOLID, r, c])
        for d in axis:
            dr, dc = DIRECTIONS[d]
            rr, cc = r + dr, c + dc
            if not (0 <= rr < h and 0 <= cc < w):
                continue
            if before[SOLID, rr, cc] != EMPTY or after[SOLID, rr, cc] != x:
                continue
            shifts.append((x, d))
    if len(shifts) < 2:
        # One thing moved: that is the action's own move, not a second mover.
        return []
    out: list[Rule] = []
    for x, d in shifts:
        name = Picture.obj(x)
        lhs = ((Term(name),), (Term("solid", True),))
        rhs = ((), (name,))
        out.append(Rule(action, d, lhs, rhs, also=True))
        if action == d:
            out.append(Rule("move", ">", lhs, rhs, also=True))
    return out


def _windows(cells, direction: str, shape) -> list[tuple[tuple[int, int], ...]]:
    dr, dc = DIRECTIONS[direction]
    h, w = shape
    found: list[tuple[tuple[int, int], ...]] = []
    for length in (1, 2, 3):
        for r, c in cells:
            for k in range(length):
                start = (r - k * dr, c - k * dc)
                window = tuple((start[0] + i * dr, start[1] + i * dc) for i in range(length))
                if all(0 <= rr < h and 0 <= cc < w for rr, cc in window) and window not in found:
                    found.append(window)
    return found


def _rule(trigger, direction, window, before, after, level, changed) -> Rule | None:
    lhs, rhs = [], []
    for r, c in window:
        cell_changed = bool(changed[r, c])
        terms: list[Term] = []
        bound: set[int] = set()
        for layer in (SOLID, BG):
            was, now = int(before[layer, r, c]), int(after[layer, r, c])
            layer_changed = was != now
            if layer_changed and was != EMPTY:
                want = "positive"
            elif level == "exact":
                want = "positive" if was != EMPTY else "absent"
            elif layer == SOLID and not (level == "minimal" and cell_changed and was != EMPTY):
                want = "positive" if was != EMPTY else "absent"
            else:
                want = None
            if want == "positive":
                terms.append(Term(Picture.obj(was)))
                bound.add(layer)
            elif want == "absent":
                terms.append(Term(LAYER_NAMES[layer], negated=True))
        out_names = []
        for layer in (BG, SOLID):
            now = int(after[layer, r, c])
            was = int(before[layer, r, c])
            if (layer in bound or was != now) and now != EMPTY:
                out_names.append(Picture.obj(now))
        lhs.append(tuple(terms))
        rhs.append(tuple(out_names))
    if not lhs[0] or not lhs[-1]:
        return None
    return Rule(trigger, direction, tuple(lhs), tuple(rhs))
