"""Rewrite a learned game: every way of changing exactly one thing.

Each candidate differs from the learned game in one rule, one win condition,
or one added lose condition. Only colors Flint has seen are brought in. Every
candidate is valid in the rule language and means something different from
the game it came from. The order is fixed, so a run can be repeated.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from flint.mind.perception import Picture
from flint.model import CONDITION_KINDS, Condition, GameSpec, Rule, Term
from flint.rules import ParseError, parse_game
from flint.rules.printer import format_condition, format_game, format_rule

ACTION_TRIGGERS = ("move", "up", "down", "left", "right", "act")
FIXED = ("up", "down", "left", "right", "any")
WITH_B = ("all_on", "some_on")


@dataclass(frozen=True)
class Change:
    kind: str
    before: str
    after: str


@dataclass(frozen=True)
class Candidate:
    spec: GameSpec
    change: Change


def _as_text(spec: GameSpec) -> str:
    """The game as rule-language text, with a one-cell placeholder level."""
    first = spec.objects[0].name
    return format_game(replace(spec, legend={".": (first,)}, levels=((".",),)))


def _valid(spec: GameSpec) -> bool:
    try:
        parsed = parse_game(_as_text(spec))
    except ParseError:
        return False
    return parsed.rules == spec.rules and parsed.win == spec.win and parsed.lose == spec.lose


def _rule_variants(rule: Rule, names: list[str], layers: tuple[str, ...]):
    """(kind, new rule) for every one-thing change to a rule."""
    objects = set(names)
    for i, cell in enumerate(rule.lhs):
        for j, term in enumerate(cell):
            if term.name in layers:
                continue
            for n in names:
                if n != term.name:
                    new = cell[:j] + (Term(n, term.negated),) + cell[j + 1:]
                    yield "swap", replace(rule, lhs=rule.lhs[:i] + (new,) + rule.lhs[i + 1:])
    for i, cell in enumerate(rule.rhs):
        for j, name in enumerate(cell):
            for n in names:
                if n != name:
                    new = cell[:j] + (n,) + cell[j + 1:]
                    yield "swap", replace(rule, rhs=rule.rhs[:i] + (new,) + rule.rhs[i + 1:])
    for d in (">",) + FIXED:
        if d != rule.direction:
            yield "direction", replace(rule, direction=d)
    if len(rule.lhs) > 1:
        yield "direction", replace(rule, lhs=rule.lhs[::-1], rhs=rule.rhs[::-1])
    for i, cell in enumerate(rule.lhs):
        for j, term in enumerate(cell):
            if term.negated:
                new = cell[:j] + cell[j + 1:]
                yield "negation", replace(rule, lhs=rule.lhs[:i] + (new,) + rule.lhs[i + 1:])
        present = {t.name for t in cell}
        for n in list(layers) + names:
            if n not in present and (n in objects or n in layers):
                new = cell + (Term(n, True),)
                yield "negation", replace(rule, lhs=rule.lhs[:i] + (new,) + rule.lhs[i + 1:])
    if rule.trigger != "every":
        for t in ACTION_TRIGGERS:
            if t != rule.trigger:
                yield "trigger", replace(rule, trigger=t)


def _condition_variants(cond: Condition, names: list[str]):
    for kind in CONDITION_KINDS:
        if kind == cond.kind:
            continue
        if kind in WITH_B:
            bs = [cond.b] if cond.b else [n for n in names if n != cond.a]
            for b in bs:
                yield Condition(kind, cond.a, b)
        else:
            yield Condition(kind, cond.a)
    for n in names:
        if n != cond.a:
            yield Condition(cond.kind, n, cond.b)
    if cond.b:
        for n in names:
            if n != cond.b:
                yield Condition(cond.kind, cond.a, n)


def _new_lose(names: list[str]):
    for kind in CONDITION_KINDS:
        if kind in WITH_B:
            for a in names:
                for b in names:
                    if a != b:
                        yield Condition(kind, a, b)
        else:
            for a in names:
                yield Condition(kind, a)


def rewrites(spec: GameSpec, colors: frozenset[int]) -> list[Candidate]:
    names = [Picture.obj(c) for c in sorted(colors)]
    out: list[Candidate] = []
    seen = {_as_text(spec)}

    def add(new: GameSpec, change: Change) -> None:
        if new.rules == spec.rules and new.win == spec.win and new.lose == spec.lose:
            return
        if not _valid(new):
            return
        text = _as_text(new)
        if text in seen:
            return
        seen.add(text)
        out.append(Candidate(new, change))

    for k, rule in enumerate(spec.rules):
        before = format_rule(rule)
        for kind, new_rule in _rule_variants(rule, names, spec.layers):
            rules = spec.rules[:k] + (new_rule,) + spec.rules[k + 1:]
            add(replace(spec, rules=rules), Change(kind, before, format_rule(new_rule)))
        if len(spec.rules) > 1:
            add(replace(spec, rules=spec.rules[:k] + spec.rules[k + 1:]), Change("remove", before, ""))
    for k, cond in enumerate(spec.win):
        before = format_condition(cond)
        for new_cond in _condition_variants(cond, names):
            win = spec.win[:k] + (new_cond,) + spec.win[k + 1:]
            add(replace(spec, win=win), Change("win", before, format_condition(new_cond)))
    for cond in _new_lose(names):
        if cond not in spec.lose:
            add(replace(spec, lose=spec.lose + (cond,)), Change("lose", "", format_condition(cond)))
    return out
