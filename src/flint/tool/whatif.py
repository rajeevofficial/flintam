"""`flint what-if`: what else would change if a rule changed?

Model only: the old and the new rules run forward side by side, over every
recorded try and over every sequence of a few calls from the start state,
and every difference comes with the shortest sequence of calls that shows it.
Nothing is sent to the system.
"""

from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass

from flint.records.engine import broken, step
from flint.records.enumerate import state_key
from flint.records.experiment import Domain, _bindings, _choices, _make, _names, _used
from flint.records.lang import RecordsParseError, _parse_case, _scope, format_tests, format_world, parse
from flint.records.mind import _show, _word
from flint.records.rules import CallRules, World
from flint.records.schema import Call, Schema, State

MAX_STATES = 50_000  # states each world may reach in the search
KINDS = ("outcome", "reachable", "unreachable", "expect")


class Differences(list):
    """The differences found; `cut_short` says the search stopped at its
    state limit before every sequence was tried."""

    cut_short: bool = False


@dataclass(frozen=True)
class Difference:
    kind: str  # outcome | reachable | unreachable | expect
    call: str  # the call it is about ("" for reachable states and expects)
    text: str
    example: list[Call]


# ---------------------------------------------------------------- the change


def parse_change(text: str, world: World) -> World:
    """A copy of `world` with one change: a whole `call NAME(...)` block
    replaces that call's rules, or one case line prefixed with `NAME:` (or
    `NAME(...):`) replaces the case with the same condition (an `else` line
    replaces the else case) or, with a new condition, goes first."""
    text = text.strip()
    if text.startswith("call "):
        return _replace_block(text, world)
    m = re.fullmatch(r"([A-Za-z_]\w*)\s*(?:\([^)]*\))?\s*:\s*(.+)", text, re.S)
    if not m:
        raise ValueError("a change is a `call NAME(...)` block, or `NAME: case ... -> ...`")
    name = m[1]
    try:
        sig = world.schema.call(name)
    except KeyError:
        raise ValueError(f"no call named {name!r} in the rules") from None
    case = _parse_case(world.schema, _scope(world.schema, sig), " ".join(m[2].split()), 1)
    old = world.rules(name).cases
    if not case.tests:
        cases = old[:-1] + (case,)
    else:
        same = [i for i, c in enumerate(old) if set(c.tests) == set(case.tests)]
        cases = (old[:same[0]] + (case,) + old[same[0] + 1:]) if same else (case,) + old
    return _with(world, CallRules(sig, cases))


def _with(world: World, rules: CallRules) -> World:
    calls = tuple(rules if r.sig.name == rules.sig.name else r for r in world.calls)
    return World(world.schema, calls, world.expects)


def _replace_block(text: str, world: World) -> World:
    m = re.match(r"call\s+([A-Za-z_]\w*)", text)
    name = m[1]
    try:
        world.schema.call(name)
    except KeyError:
        raise ValueError(f"no call named {name!r} in the rules") from None
    blocks = format_world(world).rstrip("\n").split("\n\n")
    blocks = [text if b.startswith(f"call {name}(") else b for b in blocks]
    try:
        new = parse("\n\n".join(blocks) + "\n")
    except RecordsParseError as e:
        raise ValueError(f"the change: {e}") from None
    if new.schema != world.schema:
        raise ValueError(f"a change can't change the arguments of {name}; edit the rules only")
    return _with(world, new.rules(name))


# ------------------------------------------------------------------ the search


def _moves(old: World, new: World, state: State, dom: Domain):
    """Every call to try next: each choice of the arguments either world's
    rules use; the others take their first value."""
    for rules in old.calls:
        sig = rules.sig
        used = _used(rules) | _used(new.rules(sig.name))
        names = _names(sig)
        fixed = {}
        for n in names:
            if n not in used:
                options = _choices(sig, n, state, dom)
                if not options:
                    break
                fixed[n] = options[0]
        else:
            for bind in _bindings(sig, [n for n in names if n in used], state, dom):
                yield _make(sig, {**fixed, **bind})


def _situations(schema: Schema, before: State, after: State) -> list[tuple]:
    """What a call did to word and bool fields: each field that went from
    one value to another, and each record's word and bool fields after it."""
    out = set()
    for r in schema.records:
        shown = [f.name for f in r.fields if f.kind in ("word", "bool")]
        if not shown:
            continue
        for rid, rec in after.get(r.name, {}).items():
            old = before.get(r.name, {}).get(rid)
            if old is not rec and old != rec:
                out.add(("shape", r.name, tuple((n, rec.get(n)) for n in shown)))
            if old is not None:
                for n in shown:
                    if old.get(n) != rec.get(n):
                        out.add(("step", r.name, n, old.get(n), rec.get(n)))
    return sorted(out, key=repr)  # a fixed order, whatever the hash seed


def _situation_text(s: tuple, now: bool) -> str:
    if s[0] == "step":
        _, typ, name, a, b = s
        verb = "can now go" if now else "can no longer go"
        return f"{typ}.{name} {verb} from {_word(a)} to {_word(b)}"
    _, typ, fields = s
    shown = ", ".join(f"{n}={_word(v)}" for n, v in fields)
    a = "an" if typ[0] in "aeiou" else "a"
    return f"{a} {typ} with {shown} {'can now exist' if now else 'can no longer exist'}"


class _Search:
    def __init__(self, old: World, new: World, dom: Domain, max_states: int):
        self.old, self.new, self.dom, self.max_states = old, new, dom, max_states
        self.outcomes: dict[tuple, Difference] = {}
        self.seen = {"old": {}, "new": {}}  # world -> situation -> shortest example
        self.expects = {"old": {}, "new": {}}  # world -> broken expect -> shortest example
        self.cut_short = False  # a search stopped at max_states

    def compare(self, state: State, call: Call, seq: list[Call], note: str = "") -> bool:
        """Record an outcome difference for `call` in `state`; True if there is one."""
        o1, s1, c1 = step(self.old, state, call)
        o2, s2, c2 = step(self.new, state, call)
        if o1.code == o2.code and s1 == s2:
            return False
        key = (call.name, c1, c2, o1.code, o2.code)
        if key not in self.outcomes:
            shown = _show(call, state, self.old.schema)
            if o1.code != o2.code:
                what = f"{o1.code} before, {o2.code} now"
            else:
                what = f"{o1.code} both times, with other changes"
            self.outcomes[key] = Difference("outcome", call.name, f"{shown}: {what}{note}", seq + [call])
        return True

    def note(self, side: str, world: World, before: State, after: State, seq: list[Call]) -> None:
        for s in _situations(world.schema, before, after):
            self.seen[side].setdefault(s, seq)
        for ex, _ in broken(world, after):
            self.expects[side].setdefault(ex, seq)

    def tries(self, start: State, tries) -> None:
        """Each recorded try in both worlds, up to the first call they disagree
        on. Every state a try passes through is also tried with each changed
        call, so a change deep in a long sequence is found without the search."""
        changed = {r.sig.name for r in self.old.calls if r != self.new.rules(r.sig.name)}
        for t in tries:
            s_old = s_new = start
            for i in range(len(t.calls) + 1):
                prefix = list(t.calls[:i])
                for move in _moves(self.old, self.new, s_old, self.dom):
                    if move.name in changed:
                        self.compare(s_old, move, prefix, f" (after try {t.n})")
                if i == len(t.calls):
                    break
                call = t.calls[i]
                if self.compare(s_old, call, prefix, f" (as in try {t.n})"):
                    break
                _, a, _ = step(self.old, s_old, call)
                _, b, _ = step(self.new, s_new, call)
                self.note("old", self.old, s_old, a, list(t.calls[:i + 1]))
                self.note("new", self.new, s_new, b, list(t.calls[:i + 1]))
                s_old, s_new = a, b

    def explore(self, side: str, start: State, depth: int) -> None:
        """Breadth-first from `start` in one world; in the old world every
        call is also run in the new one to find outcome differences."""
        world = self.old if side == "old" else self.new
        self.note(side, world, {}, start, [])
        frontier = deque([(start, [])])
        keys = {state_key(start)}
        while frontier:
            state, seq = frontier.popleft()
            if len(seq) >= depth:
                continue
            for call in _moves(self.old, self.new, state, self.dom):
                if side == "old":
                    self.compare(state, call, seq)
                _, after, _ = step(world, state, call)
                if after is state:
                    continue
                self.note(side, world, state, after, seq + [call])  # a move may reach a known state
                key = state_key(after)
                if key in keys:
                    continue
                if len(keys) >= self.max_states:
                    self.cut_short = True
                    return
                keys.add(key)
                frontier.append((after, seq + [call]))


def what_if(old: World, new: World, start: State, tries, schema: Schema, dom: Domain,
            depth: int = 4, max_states: int | None = None) -> Differences:
    """What changes from `old` to `new`, in the model only: calls whose
    outcome changes (outcome), word and bool values and moves that become
    reachable or unreachable within `depth` calls (reachable, unreachable),
    and expects that now break or hold (expect). Each comes with the
    shortest example found. Searches every recorded try and every sequence
    of up to `depth` calls from `start`, at most `max_states` states in each
    world (MAX_STATES by default). The result's `cut_short` says a search
    stopped at that limit."""
    max_states = MAX_STATES if max_states is None else max_states
    if old.schema != schema or new.schema != schema:
        raise ValueError("what-if compares two sets of rules over the same schema")
    search = _Search(old, new, dom, max_states)
    search.tries(start, tries)
    search.explore("old", start, depth)
    search.explore("new", start, depth)
    out = Differences(search.outcomes.values())
    out.cut_short = search.cut_short
    old_seen, new_seen = search.seen["old"], search.seen["new"]
    for s, seq in new_seen.items():
        if s not in old_seen:
            out.append(Difference("reachable", "", _situation_text(s, True), seq))
    for s, seq in old_seen.items():
        if s not in new_seen:
            out.append(Difference("unreachable", "", _situation_text(s, False), seq))
    old_broken, new_broken = search.expects["old"], search.expects["new"]
    for ex in dict.fromkeys(old.expects + new.expects):
        text = f"expect {format_tests(ex.tests)}"
        if ex in new_broken and ex not in old_broken:
            out.append(Difference("expect", "", f"{text} now breaks", new_broken[ex]))
        elif ex in old_broken and ex not in new_broken:
            out.append(Difference("expect", "", f"{text} now holds", old_broken[ex]))
    return out
