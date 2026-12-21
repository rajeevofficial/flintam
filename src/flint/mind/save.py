"""Turn an invented game into a game spec that can be written out and played."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace

import numpy as np

from flint.mind.perception import EMPTY
from flint.model import GameSpec

OPEN_CHARS = ".o+%&$abcdefghijklmnopqrstuvwxyz"   # cells with nothing on the solid layer
SOLID_CHARS = "#@*ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def to_spec(spec: GameSpec, levels: list[np.ndarray], name: str) -> GameSpec:
    """`spec` with `levels` written as text, one legend character per kind of cell.

    Only objects that appear in a level, or that a rule or condition names,
    are kept.
    """
    names = {o.name: o for o in spec.objects}
    by_index = [o.name for o in spec.objects]
    counts: Counter = Counter()
    for lv in levels:
        counts.update(tuple(int(v) for v in lv[:, r, c])
                      for r in range(lv.shape[1]) for c in range(lv.shape[2]))
    # The most common open cell is ".", the most common solid one "#".
    pairs: dict[tuple[int, ...], str] = {}
    open_k = solid_k = 0
    for key, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        if key[-1] == EMPTY:
            pairs[key], open_k = OPEN_CHARS[open_k], open_k + 1
        else:
            pairs[key], solid_k = SOLID_CHARS[solid_k], solid_k + 1
    rows_out = [tuple("".join(pairs[tuple(int(v) for v in lv[:, r, c])]
                              for c in range(lv.shape[2])) for r in range(lv.shape[1]))
                for lv in levels]
    legend = {ch: tuple(by_index[v] for v in key if v != EMPTY) for key, ch in pairs.items()}
    used = {n for names_ in legend.values() for n in names_}
    for rule in spec.rules:
        used |= {t.name for cell in rule.lhs for t in cell} | {n for cell in rule.rhs for n in cell}
    for cond in spec.win + spec.lose:
        used |= {cond.a} | ({cond.b} if cond.b else set())
    for rule in spec.rules:
        used |= {c.a for c in rule.when} | {c.b for c in rule.when if c.b}
        used |= {e.a for e in rule.then} | {e.b for e in rule.then if e.b}
    kinds = {k: m for k, m in spec.kinds.items() if k in used}
    for members in kinds.values():
        used |= set(members)
    objects = tuple(o for o in spec.objects if o.name in used and o.name in names)
    return replace(spec, name=name, objects=objects, legend=legend, levels=tuple(rows_out),
                   kinds=kinds)
