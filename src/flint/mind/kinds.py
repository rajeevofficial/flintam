"""Kinds: colours that behave alike, held as one name.

When two or more colours on the same layer follow the same rule (the same
rule once the colour is renamed), Flint names them together as a kind, such
as `k1 = <colour> <colour>`, and keeps one rule over the kind instead of one per colour.
A group of colours that already lies inside a known kind uses that kind, so
a rule seen for some members is believed for all of them. That is how what
Flint learned about two shades of the player carries over to a third.

The learner keeps the result only if it predicts what it has seen at least
as well (see `select.Learner`).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from flint.model import Rule, Term

HOLE = "*"


def is_colour(name: str) -> bool:
    return name.startswith("c") and name[1:].isdigit()


def is_kind(name: str | None) -> bool:
    return bool(name) and name.startswith("k") and name[1:].isdigit()


def names_known(rule: Rule, kinds: dict[str, tuple[str, ...]]) -> bool:
    """Does every kind the rule names exist? A rule kept from earlier can name
    a kind that was since merged away, or one formed only while relearning."""
    names = [t.name for cell in rule.lhs for t in cell]
    names += [n for cell in rule.rhs for n in cell]
    names += [x for c in rule.when for x in (c.a, c.b)]
    names += [x for e in rule.then for x in (e.a, e.b)]
    return all(n in kinds for n in names if is_kind(n))


def _rename(rule: Rule, old: str, new: str) -> Rule:
    lhs = tuple(tuple(Term(new if t.name == old else t.name, t.negated) for t in cell)
                for cell in rule.lhs)
    rhs = tuple(tuple(new if n == old else n for n in cell) for cell in rule.rhs)
    return replace(rule, lhs=lhs, rhs=rhs)


def _open_names(rule: Rule, kinds: dict[str, tuple[str, ...]]) -> list[str]:
    """Colours and kinds that may be replaced by a (wider) kind: matched on the
    left (so a kind on the right is bound), never under `no`."""
    positive, negated = [], set()
    for cell in rule.lhs:
        for t in cell:
            if t.negated:
                negated.add(t.name)
            elif (is_colour(t.name) or t.name in kinds) and t.name not in positive:
                positive.append(t.name)
    return [c for c in positive if c not in negated]


def _open_colours(rule: Rule) -> list[str]:
    return _open_names(rule, {})


def over_kinds(rule: Rule, kinds: dict[str, tuple[str, ...]]) -> list[Rule]:
    """The rule written over each kind that one of its colours belongs to."""
    out = []
    for colour in _open_colours(rule):
        for kind, members in kinds.items():
            if colour in members:
                out.append(_rename(rule, colour, kind))
    return out


def generalise(rules: tuple[Rule, ...], kinds: dict[str, tuple[str, ...]],
               layer: Callable[[str], str] | None = None,
               accept: Callable[[tuple[Rule, ...], dict[str, tuple[str, ...]]], bool] | None = None,
               used: set[str] | None = None,
               ) -> tuple[tuple[Rule, ...], dict[str, tuple[str, ...]]]:
    """Replace rules that differ only in one colour (or kind) by one rule over
    a kind. A colour that behaves like a known kind joins it, and two kinds
    that behave alike become one. With `accept`, each grouping is kept only
    if `accept(rules, kinds)` says the result is still good. A new kind takes
    the first name `k1`, `k2`, ... that is neither in `kinds` nor in `used`,
    and is added to `used`."""
    kinds = dict(kinds)
    base_layer = layer or (lambda name: "")

    def layer_of(name: str) -> str:
        return base_layer(kinds[name][0]) if name in kinds else base_layer(name)

    groups: dict[tuple[Rule, str], list[tuple[str, Rule]]] = {}
    for rule in rules:
        for name in _open_names(rule, kinds):
            key = (_rename(rule, name, HOLE), layer_of(name))
            groups.setdefault(key, []).append((name, rule))
    merged: dict[str, str] = {}
    replaced: dict[Rule, Rule | None] = {}
    found = [(key, members) for key, members in groups.items()
             if len({c for c, _ in members}) >= 2]
    found.sort(key=lambda kv: -len(kv[1]))
    def result() -> tuple[Rule, ...]:
        out = []
        for rule in rules:
            new = replaced.get(rule, rule)
            if new is None:
                continue
            for old, kind in merged.items():
                new = _rename(new, old, kind)
            if new not in out:
                out.append(new)
        return tuple(out)

    for (template, _), members in found:
        if any(r in replaced for _, r in members):
            continue
        saved = (dict(kinds), dict(merged), dict(replaced))
        names = list(dict.fromkeys(merged.get(c, c) for c, _ in members))
        if len(names) < 2:
            continue
        colours = list(dict.fromkeys(m for n in names for m in kinds.get(n, (n,))))
        known = [n for n in names if n in kinds]
        if known:
            kind = known[0]
            kinds[kind] = tuple(dict.fromkeys(kinds[kind] + tuple(colours)))
            for other in known[1:]:
                merged[other] = kind
                for old, new in list(merged.items()):
                    if new == other:
                        merged[old] = kind
                del kinds[other]
        else:
            kind = next((k for k, m in kinds.items() if set(colours) <= set(m)), None)
            if kind is None:
                n = 1
                while f"k{n}" in kinds or (used is not None and f"k{n}" in used):
                    n += 1
                kind = f"k{n}"
                if used is not None:
                    used.add(kind)
                kinds[kind] = tuple(colours)
        general = _rename(template, HOLE, kind)
        for i, (_, r) in enumerate(members):
            replaced[r] = general if i == 0 else None
        if accept is not None and not accept(result(), kinds):
            kinds, merged, replaced = saved
    return result(), kinds
