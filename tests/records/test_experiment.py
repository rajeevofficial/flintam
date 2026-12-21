import random
from pathlib import Path

from flint.effort import Effort
from flint.records.engine import holds, step
from flint.records.enumerate import small_states
from flint.records.experiment import (
    Domain,
    Target,
    domain,
    plan_search,
    plan_to,
    targets,
)
from flint.records.lang import parse
from flint.records.learn import learn_world
from flint.records.observe import binding
from flint.records.rules import Test
from flint.records.schema import Call

SHOP = (Path(__file__).parent / "fixtures" / "shop.flint").read_text()
START = {
    "user": {1: {"role": "customer"}, 2: {"role": "staff"}},
    "product": {1: {"stock": 3, "price": 10}},
    "order": {},
}


def run(world, state, calls):
    for c in calls:
        _, state, _ = step(world, state, c)
    return state


def test_plan_reaches_shipped_order():
    world = parse(SHOP)
    dom = domain(world.schema, [], world, start=START)
    target = Target("cancel", (Test(("o", "status"), "=", "shipped"),), "value")
    plan = plan_to(world, START, target, world.schema, dom, random.Random(0))
    assert plan is not None
    assert [c.name for c in plan] == ["create_order", "pay", "ship", "cancel"]
    before = run(world, START, plan[:-1])
    last = plan[-1]
    sig = world.schema.call("cancel")
    assert holds(target.tests[0], binding(sig, last), before, sig, world.schema)
    out, _, _ = step(world, before, last)
    assert out.code == 409


def test_unreachable_target_is_none():
    world = parse(SHOP)
    dom = domain(world.schema, [], world, start=START)
    # stock grows by at most 3 a call, so 99 is out of reach in 3 calls
    target = Target("restock", (Test(("p", "stock"), "=", 99),), "value")
    before = Effort.states
    assert plan_to(world, START, target, world.schema, dom, random.Random(0), max_depth=3) is None
    assert 0 < Effort.states - before <= 20_000


def test_target_no_call_can_change_is_none_without_search():
    world = parse(SHOP)
    dom = domain(world.schema, [], world, start=START)
    # no call ever changes a product's price or makes a product
    target = Target("restock", (Test(("p", "price"), "=", 99),), "value")
    before = Effort.states
    assert plan_to(world, START, target, world.schema, dom, random.Random(0)) is None
    assert Effort.states == before


def test_contradictory_target_is_none_without_search():
    world = parse(SHOP)
    dom = domain(world.schema, [], world, start=START)
    target = Target("cancel", (Test(("o", "status"), "=", "paid"),
                               Test(("o", "status"), "in", frozenset({"unpaid", "shipped"}))), "disagree")
    before = Effort.states
    assert plan_to(world, START, target, world.schema, dom, random.Random(0)) is None
    assert Effort.states == before


def test_domain_varies_ints_and_thresholds():
    world = parse(SHOP)
    dom = domain(world.schema, [], world, start=START)
    assert isinstance(dom, Domain)
    assert {0, 1, 2, 3} <= set(dom.ints["qty"])
    assert {0, 1, 2, 3} <= set(dom.ints["n"])
    assert dom.ints["qty"] == sorted(set(dom.ints["qty"]))
    assert dom.users == [1, 2]


def test_targets_start_with_untried_calls():
    world = parse(SHOP)
    blank, learned = learn_world(world.schema, [])
    ts = targets(blank, learned, [], world.schema)
    untried = [t for t in ts if t.reason == "untried"]
    assert [t.call for t in untried] == [c.name for c in world.schema.calls]
    assert ts[:len(untried)] == untried
    assert all(t.reason in ("untried", "value", "disagree", "boundary") for t in ts)


def test_targets_list_word_values_not_yet_seen():
    world = parse(SHOP)
    blank, learned = learn_world(world.schema, [])
    ts = targets(blank, learned, [], world.schema)
    values = {(t.call, t.tests) for t in ts if t.reason == "value"}
    assert ("cancel", (Test(("o", "status"), "=", "shipped"),)) in values
    assert ("ship", (Test(("u", "role"), "=", "staff"),)) in values


def test_small_states_vary_one_record_then_pairs():
    world = parse(SHOP)
    start = {"user": {1: {"role": "customer"}},
             "product": {1: {"stock": 3, "price": 10}},
             "order": {1: {"status": "unpaid", "coupon": False, "items": 1, "product": 1}}}
    states = small_states(world.schema, start)
    assert states[0] == start
    assert len(states) == len({repr(s) for s in states})
    statuses = {s["order"][1]["status"] for s in states}
    assert statuses == {"unpaid", "paid", "shipped", "cancelled", "refunded"}
    assert {s["product"][1]["stock"] for s in states} == {0, 1, 2, 3, 4}
    # a pair: both the order and the product changed at once
    assert any(s["order"][1]["status"] == "shipped" and s["product"][1]["stock"] == 0 for s in states)
    assert all(s["order"][1]["product"] == 1 for s in states)  # references are kept
    assert len(small_states(world.schema, start, max_states=30)) == 30


def test_plan_prefers_argument_values_not_yet_tried():
    world = parse(SHOP)
    dom = domain(world.schema, [], world, start=START)
    target = Target("restock", (), "untried")
    seen = set()
    for _ in range(4):
        plan = plan_to(world, START, target, world.schema, dom, random.Random(0))
        call = plan[-1]
        seen.add(dict(call.args)["n"])
        dom.note(call, START, world.schema)
    assert len(seen) == 4
    assert isinstance(call, Call)


def test_plan_search_tells_cap_from_exhausted():
    world = parse(SHOP)
    dom = domain(world.schema, [], world, start=START)
    target = Target("restock", (Test(("p", "stock"), "=", 99),), "value")
    plan, why = plan_search(world, START, target, world.schema, dom, random.Random(0), max_depth=2)
    assert plan is None and why == "exhausted"
    plan, why = plan_search(world, START, target, world.schema, dom, random.Random(0),
                            max_depth=6, max_states=50)
    assert plan is None and why == "cap"
    target = Target("cancel", (Test(("o", "status"), "=", "shipped"),), "value")
    plan, why = plan_search(world, START, target, world.schema, dom, random.Random(0))
    assert plan is not None and why == "found"


def test_value_targets_get_past_earlier_refusals():
    """A refusal like 'not yours -> 403' hides what the call does with each
    value; Flint also tries each value as the caller the refusal lets through."""
    from flint.bench.software.services import true_world
    from flint.records.learn import Learned
    from flint.records.rules import CallRules, Case
    ws = true_world("workspace")
    sig = ws.schema.call("accept")
    gate = Test(("i", "user"), "!=", ("u",))
    learned = {c.sig.name: Learned(c, {}, {}, [], []) for c in ws.calls}
    learned["accept"] = Learned(CallRules(sig, (
        Case((gate,), 403),
        Case((Test(("i", "status"), "=", "pending"),), 201),
        Case((), 409))), {}, {}, [], [])
    got = {tg.tests for tg in targets(ws, learned, [], ws.schema) if tg.call == "accept"}
    assert (Test(("i", "status"), "=", "revoked"), Test(("i", "user"), "=", ("u",))) in got


def test_number_and_flag_values_again_inside_each_case():
    """A staff-only call hides what it does with zero, with a quantity above the
    stock, or with a flag set to what the record already has: Flint tries each
    of these again inside the case that lets the call through."""
    from flint.bench.software.services import true_world
    from flint.records.learn import Learned
    from flint.records.rules import CallRules, Case
    shop = true_world("shop")
    staff = Test(("u", "role"), "=", "staff")
    learned = {c.sig.name: Learned(c, {}, {}, [], []) for c in shop.calls}
    for name in ("restock", "set_active"):
        learned[name] = Learned(CallRules(shop.schema.call(name), (Case((staff,), 200), Case((), 403))),
                                {}, {}, [], [])
    live = (Test(("p", "active"), "=", True), Test(("qty",), ">=", 1))
    learned["create_order"] = Learned(CallRules(shop.schema.call("create_order"), (
        Case(live, 201), Case((), 400))), {}, {}, [], [])
    got = {(tg.call, tg.tests) for tg in targets(shop, learned, [], shop.schema)}
    assert ("restock", (staff, Test(("n",), "=", 0))) in got
    assert ("set_active", (staff, Test(("active",), "!=", ("p", "active")))) in got
    assert ("create_order", live + (Test(("qty",), ">", ("p", "stock")),)) in got
    assert ("create_order", live + (Test(("p", "stock"), "=", 0),)) in got  # a field at zero too


def test_targets_met_once_come_back_for_a_second_pass():
    """With budget left after every target was met, Flint meets each again in
    another state: one call is a thin basis for a rule."""
    from flint.adapters.memory import MemoryAdapter
    from flint.records.mind import learn
    world = parse(SHOP)
    r = learn(MemoryAdapter(world, START), world.schema, seed=0, max_calls=120, say=lambda *_: None)
    once = {(t.call, t.tests) for t in targets(r.world, r.learned, r.transitions, world.schema)}
    twice = {(t.call, t.tests) for t in targets(r.world, r.learned, r.transitions, world.schema, need=2)}
    assert once < twice  # targets met once are back, the unmet ones stay
