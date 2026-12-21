import re

from flint.mind.perception import Picture
from flint.mind.rewrite import rewrites
from flint.model import Condition, Rule, Term
from flint.rules import parse_game
from flint.rules.printer import format_condition, format_rule

o = Picture.obj
P, X, B = o(2), o(9), o(3)


def _spec():
    rules = (
        Rule("move", ">", ((Term(P),), (Term("solid", True),)), ((), (P,))),
        Rule("every", "any", ((Term(X), Term(B)),), ((B,),)),
    )
    return Picture().spec(rules, (Condition("no", X),), ())


COLORS = frozenset({0, 2, 9, 3})


def _diff(a, b):
    if len(a) != len(b):
        return abs(len(a) - len(b))
    return sum(x != y for x, y in zip(a, b))


def test_every_candidate_changes_exactly_one_thing():
    spec = _spec()
    for c in rewrites(spec, COLORS):
        n = _diff(spec.rules, c.spec.rules) + _diff(spec.win, c.spec.win) + _diff(spec.lose, c.spec.lose)
        assert n == 1, c.change


def test_kinds_cover_the_spec():
    kinds = {c.change.kind for c in rewrites(_spec(), COLORS)}
    assert kinds == {"swap", "direction", "negation", "trigger", "remove", "win", "lose"}


def test_only_seen_colors_are_brought_in():
    for c in rewrites(_spec(), frozenset({0, 2, 9})):
        text = " ".join([format_rule(r) for r in c.spec.rules]
                        + [format_condition(x) for x in c.spec.win + c.spec.lose])
        assert set(re.findall(r"\bc(\d+)\b", text)) <= {"0", "2", "9", "3"}  # 3 was already there
        assert "c3" not in c.change.after or "c3" in c.change.before


def test_no_candidate_breaks_the_language():
    from flint.mind.rewrite import _as_text
    for c in rewrites(_spec(), COLORS):
        assert parse_game(_as_text(c.spec)).rules == c.spec.rules


def test_no_duplicates_and_no_noop():
    from flint.mind.rewrite import _as_text
    spec = _spec()
    texts = [_as_text(c.spec) for c in rewrites(spec, COLORS)]
    assert len(texts) == len(set(texts)) and _as_text(spec) not in texts


def test_order_is_deterministic():
    assert rewrites(_spec(), COLORS) == rewrites(_spec(), COLORS)


def test_changes_are_printed_before_and_after():
    cands = rewrites(_spec(), COLORS)
    removed = [c for c in cands if c.change.kind == "remove"]
    added = [c for c in cands if c.change.kind == "lose"]
    assert removed and all(c.change.after == "" and c.change.before for c in removed)
    assert added and all(c.change.before == "" and c.change.after for c in added)
