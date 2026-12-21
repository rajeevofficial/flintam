"""Rule shapes: experience that carries from one system to the next.

A shape is one learned case with every name and value taken out. Each test
keeps only the kind of path it reads (the caller, an argument, a field of an
argument, a field one reference away) and the kind of value there, how it
compares, and what it compares with (a word, a bool, a number, none, or
another path, again by kind). The case keeps its status code and the kinds
of its effects. A shape holds no record, field, call or word names, and no
numbers except 0 and 1 and bools.

Flint takes the shapes of the rules it learned on earlier systems as a
library, counting how many systems each was seen in. On a new system it
fits each shape to the schema (every way the shape's paths match the new
system's calls) and makes the matches its first experiments, the shapes seen
in the most systems first. They are guesses, never beliefs: a rule is kept
only when the experiments show it, like any other.
"""

from __future__ import annotations

import itertools
import json
from collections import Counter
from dataclasses import dataclass

from flint.records.experiment import Target, _catalog
from flint.records.observe import PathInfo
from flint.records.rules import Case, Test, World
from flint.records.schema import CallSig, Schema

MAX_FITS = 8  # fits of one shape to one call, at most


@dataclass(frozen=True)
class Shape:
    tests: tuple[tuple, ...]  # sorted test shapes
    code: int
    effects: tuple[str, ...]  # sorted effect kinds

    def key(self) -> str:
        return json.dumps([list(map(list, self.tests)), self.code, list(self.effects)])


def _role(sig: CallSig, info: PathInfo) -> tuple:
    """(where the path starts, its length, the kind of value)."""
    root = "caller" if sig.caller and info.path[0] == sig.caller else "arg"
    return (root, len(info.path), info.kind)


def _right(sig: CallSig, right, by_path: dict) -> tuple | None:
    if isinstance(right, tuple):
        info = by_path.get(right)
        return ("path",) + _role(sig, info) if info else None
    if right is None:
        return ("none",)
    if isinstance(right, bool):
        return ("bool", right)
    if isinstance(right, int):
        return ("int", right) if right in (0, 1) else ("int",)
    if isinstance(right, frozenset):
        return ("words",)
    return ("word",)


def case_shape(sig: CallSig, case: Case, schema: Schema) -> Shape | None:
    if not case.tests:
        return None
    by_path = {pi.path: pi for pi in _catalog(sig, schema)}
    tests = []
    for t in case.tests:
        info = by_path.get(t.left)
        right = _right(sig, t.right, by_path)
        if info is None or right is None:
            return None
        tests.append((_role(sig, info), t.op, right))
    return Shape(tuple(sorted(tests, key=repr)), case.code, tuple(sorted(e.kind for e in case.effects)))


def shapes_of(world: World) -> set[Shape]:
    out = set()
    for rules in world.calls:
        for case in rules.cases:
            s = case_shape(rules.sig, case, world.schema)
            if s is not None:
                out.add(s)
    return out


def library(worlds: list[World]) -> Counter:
    """Each shape with the number of systems it was seen in."""
    count: Counter = Counter()
    for w in worlds:
        count.update(shapes_of(w))
    return count


def _values(sig: CallSig, right: tuple, info: PathInfo, by_role: dict) -> list:
    kind = right[0]
    if kind == "path":
        return [pi.path for pi in by_role.get(right[1:], []) if pi.path != info.path]
    if kind == "none":
        return [None]
    if kind == "bool":
        return [right[1]]
    if kind == "int":
        return [right[1]] if len(right) > 1 else [0, 1]
    if kind == "word" and info.kind == "word":
        return list(info.words)
    if kind == "words" and info.kind == "word":
        return [frozenset({w}) for w in info.words]
    return []


def fit(lib: Counter, schema: Schema) -> list[Target]:
    """Experiments from the library on a new system: each shape fitted to each
    call, the shapes seen in the most systems first, ties in a fixed order."""
    out: list[Target] = []
    seen = set()
    for shape, _ in sorted(lib.items(), key=lambda kv: (-kv[1], kv[0].key())):
        for sig in schema.calls:
            cat = _catalog(sig, schema)
            by_role: dict[tuple, list[PathInfo]] = {}
            for pi in cat:
                by_role.setdefault(_role(sig, pi), []).append(pi)
            options = []
            for role, op, right in shape.tests:
                tests = [Test(pi.path, op, v) for pi in by_role.get(role, [])
                         for v in _values(sig, right, pi, by_role)]
                if not tests:
                    break
                options.append(tests)
            else:
                distinct = (c for c in itertools.product(*options)
                            if len({t.left for t in c}) == len(c))  # each test on its own path
                for combo in itertools.islice(distinct, MAX_FITS):
                    tg = Target(sig.name, tuple(combo), "shape")
                    if (tg.call, tg.tests) not in seen:
                        seen.add((tg.call, tg.tests))
                        out.append(tg)
    return out
