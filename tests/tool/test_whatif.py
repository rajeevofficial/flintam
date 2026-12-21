import pytest

from flint.records.experiment import domain
from flint.records.lang import format_case, parse
from flint.records.schema import Call
from flint.tool.whatif import parse_change, what_if

from toolworlds import SHOP, START

CANCEL_SHIPPED = ("cancel(order o): case o.status in {unpaid, paid, shipped} -> 200, "
                  "o.status = cancelled, o.product.stock += o.items")


def run(old, new, tries=()):
    dom = domain(old.schema, [], old, start=START)
    return what_if(old, new, START, list(tries), old.schema, dom)


def test_parse_change_inserts_a_case_first():
    old = parse(SHOP)
    new = parse_change(CANCEL_SHIPPED, old)
    cases = new.rules("cancel").cases
    assert format_case(cases[0]).startswith("case o.status in {paid, shipped, unpaid} -> 200")
    assert cases[1:] == old.rules("cancel").cases
    assert new.rules("pay") == old.rules("pay") and new.expects == old.expects
    assert old.rules("cancel").cases[0] == cases[1]  # the old world is untouched


def test_parse_change_replaces_same_condition_and_else():
    old = parse(SHOP)
    new = parse_change("pay: else -> 201, o.status = paid", old)
    assert new.rules("pay").cases[-1].code == 201
    assert len(new.rules("pay").cases) == len(old.rules("pay").cases)
    new = parse_change("ship: case u.role != staff -> 401", old)
    assert new.rules("ship").cases[0].code == 401
    assert len(new.rules("ship").cases) == len(old.rules("ship").cases)


def test_parse_change_takes_a_whole_block():
    old = parse(SHOP)
    new = parse_change("call pay(order o) as user u\n  case o.status = unpaid -> 200, o.status = paid\n"
                       "  else -> 422\n", old)
    assert [c.code for c in new.rules("pay").cases] == [200, 422]
    with pytest.raises(ValueError, match="arguments"):
        parse_change("call pay(order o, int n) as user u\n  else -> 200\n", old)
    with pytest.raises(ValueError, match="nothing"):
        parse_change("pay: case o.nothing = 1 -> 200", old)
    with pytest.raises(ValueError, match="no call named"):
        parse_change("fly: else -> 200", old)


def test_what_if_cancel_after_shipping():
    old = parse(SHOP)
    diffs = run(old, parse_change(CANCEL_SHIPPED, old))
    outcome = [d for d in diffs if d.kind == "outcome" and d.call == "cancel"]
    assert outcome and "status=shipped" in outcome[0].text
    assert "409" in outcome[0].text and "200" in outcome[0].text
    assert [c.name for c in outcome[0].example] == ["create_order", "pay", "ship", "cancel"]
    reach = [d for d in diffs if d.kind == "reachable"]
    assert any("shipped" in d.text and "cancelled" in d.text for d in reach)
    assert all(d.example for d in reach)
    assert not [d for d in diffs if d.kind == "outcome" and d.call != "cancel"]


def test_what_if_same_rules_no_difference():
    old = parse(SHOP)
    assert run(old, parse(SHOP)) == []


def test_what_if_reports_broken_expect():
    old = parse(SHOP)
    new = parse_change("create_order: case qty >= 1 -> 201, new order(status=unpaid, coupon=coupon, "
                       "items=qty, product=p), p.stock -= qty", old)
    diffs = run(old, new)
    broken = [d for d in diffs if d.kind == "expect"]
    assert len(broken) == 1
    assert "product.stock >= 0" in broken[0].text and "breaks" in broken[0].text
    assert [c.name for c in broken[0].example] == ["create_order", "create_order"]


def test_what_if_uses_the_evidence_tries():
    from flint.tool.rulesfile import Try
    old = parse(SHOP)
    new = parse_change("restock: case n > 3 -> 422", old)  # n = 7 is outside the searched values
    t = Try(1, [Call("restock", (("p", 1), ("n", 7)), caller=2)], [])
    diffs = run(old, new, [t])
    assert [(d.kind, d.call) for d in diffs] == [("outcome", "restock")]
    assert "try 1" in diffs[0].text
    assert diffs[0].example == t.calls


def test_what_if_flags_a_search_cut_off():
    old = parse(SHOP)
    dom = domain(old.schema, [], old, start=START)
    diffs = what_if(old, parse(SHOP), START, [], old.schema, dom, max_states=5)
    assert diffs == [] and diffs.cut_short
    assert not run(old, parse(SHOP)).cut_short


def test_what_if_tries_changed_calls_along_recorded_tries():
    """A cut-off search still finds a change reachable from a recorded try:
    every state a try passes through is tried with the changed calls."""
    from flint.tool.rulesfile import Try
    old = parse(SHOP)
    new = parse_change(CANCEL_SHIPPED, old)
    calls = [Call("create_order", (("p", 1), ("qty", 1)), caller=1),
             Call("pay", (("o", 1),), caller=1),
             Call("ship", (("o", 1),), caller=2)]
    t = Try(7, calls, [])
    dom = domain(old.schema, [], old, start=START)
    diffs = what_if(old, new, START, [t], old.schema, dom, max_states=5)
    outcome = [d for d in diffs if d.kind == "outcome" and d.call == "cancel"]
    assert outcome and "status=shipped" in outcome[0].text
    assert "after try 7" in outcome[0].text
    assert [c.name for c in outcome[0].example] == ["create_order", "pay", "ship", "cancel"]
