"""Small variations of a state, for comparing two worlds by what they do."""

from __future__ import annotations

import copy
import itertools

from flint.records.schema import Schema, State, Value

INTS = range(5)  # int fields take 0..4


def _field_values(kind: str, words: tuple[str, ...]) -> list[Value]:
    if kind == "word":
        return list(words)
    if kind == "bool":
        return [False, True]
    if kind == "int":
        return list(INTS)
    return []  # references keep their value


def _variants(schema: Schema, typ: str, rec: dict[str, Value]) -> list[dict[str, Value]]:
    """Every combination of the record's word, bool and int fields; references kept."""
    fields = [f for f in schema.record(typ).fields if f.kind != "ref"]
    out = []
    for combo in itertools.product(*(_field_values(f.kind, f.words) for f in fields)):
        new = dict(rec)
        new.update(zip((f.name for f in fields), combo))
        if new != rec:
            out.append(new)
    return out


def state_key(state: State) -> tuple:
    """A hashable key equal for equal states."""
    return tuple((t, tuple((i, tuple(sorted(r.items()))) for i, r in sorted(recs.items())))
                 for t, recs in sorted(state.items()))


def small_states(schema: Schema, start: State, max_states: int = 5_000) -> list[State]:
    """`start`, then each record varied on its own (every combination of its
    word and bool values and ints 0..4), then pairs of records varied at
    once, until `max_states`. Fixed order: records by type in the schema, then
    by id."""
    refs = [(r.name, rid) for r in schema.records for rid in sorted(start.get(r.name, {}))]
    variants = {ref: _variants(schema, ref[0], start[ref[0]][ref[1]]) for ref in refs}
    out: list[State] = []
    seen: set[tuple] = set()

    def add(changes: list[tuple[tuple[str, int], dict]]) -> bool:
        state = copy.deepcopy(start)
        for (typ, rid), rec in changes:
            state[typ][rid] = dict(rec)
        k = state_key(state)
        if k not in seen:
            seen.add(k)
            out.append(state)
        return len(out) >= max_states

    if add([]):
        return out
    for ref in refs:
        for rec in variants[ref]:
            if add([(ref, rec)]):
                return out
    for a, b in itertools.combinations(refs, 2):
        for ra, rb in itertools.product(variants[a], variants[b]):
            if add([(a, ra), (b, rb)]):
                return out
    return out
