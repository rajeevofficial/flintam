"""The question test: after learning a service, say what it will do.

A question is a short sequence of calls (1 to 4) from the service's start,
each with its caller. The answer is the status code of the last call and
every record field it changes, records it creates included. The truth is
what the running service does (its planted bugs left in); Flint answers
from its learned rules alone, without touching the service.

Questions are chosen with a fixed seed before anyone answers, spread evenly
over the calls asked about and, within a call, over the outcomes the
service's intended rules give, so no single easy outcome dominates.
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass

from flint.adapters.base import Adapter
from flint.records.engine import step
from flint.records.rules import World
from flint.records.schema import Call, CallSig, Schema, State

CANDIDATES = 3_000  # random sequences drawn before choosing the questions
INTS = (0, 1, 2, 3)


@dataclass(frozen=True)
class Question:
    id: int
    calls: tuple[Call, ...]


@dataclass(frozen=True)
class Answer:
    code: int
    changes: tuple[str, ...]  # sorted: "order 2 status \"shipped\"", "order 5 gone"


def _value(v) -> str:
    return json.dumps(v, sort_keys=True)


def changes(before: State, after: State) -> tuple[str, ...]:
    out = []
    for typ in sorted(set(before) | set(after)):
        old, new = before.get(typ, {}), after.get(typ, {})
        for rid in sorted(set(old) | set(new)):
            if rid not in new:
                out.append(f"{typ} {rid} gone")
                continue
            was = old.get(rid, {})
            for field in sorted(new[rid]):
                if field not in was or was[field] != new[rid][field] or \
                        type(was[field]) is not type(new[rid][field]):
                    out.append(f"{typ} {rid} {field} {_value(new[rid][field])}")
    return tuple(sorted(out))


def _random_call(rng: random.Random, sig: CallSig, state: State) -> Call | None:
    args = []
    for p in sig.params:
        if p.kind == "record":
            ids = sorted(state.get(p.type, {}))
            if not ids:
                return None
            args.append((p.name, rng.choice(ids)))
        elif p.kind == "int":
            args.append((p.name, rng.choice(INTS)))
        elif p.kind == "bool":
            args.append((p.name, rng.choice((False, True))))
        else:
            args.append((p.name, rng.choice(p.words)))
    caller = rng.choice(sorted(state.get("user", {}))) if sig.caller else None
    return Call(sig.name, tuple(args), caller)


def make_questions(world: World, start: State, n: int = 30, seed: int = 0) -> list[Question]:
    """`n` questions, fixed by `seed`: spread evenly over the calls asked
    about, and within a call over the outcomes `world` gives."""
    rng = random.Random(seed)
    sigs = list(world.schema.calls)
    buckets: dict[str, dict[int, list[tuple[Call, ...]]]] = {s.name: {} for s in sigs}
    seen: set[tuple[Call, ...]] = set()
    for _ in range(CANDIDATES):
        state, calls = start, []
        for _ in range(rng.randint(1, 4)):
            call = _random_call(rng, rng.choice(sigs), state)
            if call is None:
                break
            calls.append(call)
            out, state, _ = step(world, state, call)
        if not calls or tuple(calls) in seen:
            continue
        seen.add(tuple(calls))
        buckets[calls[-1].name].setdefault(out.code, []).append(tuple(calls))
    picked: list[tuple[Call, ...]] = []
    turn = {s.name: 0 for s in sigs}
    while len(picked) < n and any(any(b.values()) for b in buckets.values()):
        for s in sigs:
            codes = [c for c in sorted(buckets[s.name]) if buckets[s.name][c]]
            if not codes or len(picked) >= n:
                continue
            pool = buckets[s.name][codes[turn[s.name] % len(codes)]]
            turn[s.name] += 1
            picked.append(pool.pop(rng.randrange(len(pool))))
    return [Question(i + 1, calls) for i, calls in enumerate(picked)]


def _read_all(adapter: Adapter, schema: Schema) -> State:
    state: State = {}
    for r in schema.records:
        state[r.name] = {}
        for rid in adapter.list(r.name):
            rec = adapter.read((r.name, rid))
            if rec is not None:
                state[r.name][rid] = rec
    return state


def ask(adapter: Adapter, schema: Schema, questions: list[Question]) -> list[Answer]:
    """The truth: reset, make the calls, read every record before and after the last."""
    out = []
    for q in questions:
        adapter.reset()
        for c in q.calls[:-1]:
            adapter.call(c)
        before = _read_all(adapter, schema)
        got = adapter.call(q.calls[-1])
        out.append(Answer(got.code, changes(before, _read_all(adapter, schema))))
    return out


def answer(world: World, start: State, q: Question) -> Answer:
    """What `world` says the last call of `q` answers and changes."""
    state = start
    for c in q.calls[:-1]:
        _, state, _ = step(world, state, c)
    out, after, _ = step(world, state, q.calls[-1])
    return Answer(out.code, changes(state, after))


def score(answers: list[Answer], truth: list[Answer]) -> tuple[int, int]:
    """(status right, whole answer right)."""
    return (sum(a.code == t.code for a, t in zip(answers, truth)),
            sum(a == t for a, t in zip(answers, truth)))
