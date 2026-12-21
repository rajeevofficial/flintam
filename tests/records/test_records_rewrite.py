import re
from pathlib import Path

from flint.adapters.base import Counted
from flint.adapters.memory import MemoryAdapter
from flint.records.engine import step
from flint.records.experiment import domain
from flint.records.lang import format_tests, parse
from flint.records.mind import _Mind, learn
from flint.records.rewrite import expect_search, invented, rewrite_targets, rewrites
from flint.records.rules import Test
from flint.records.schema import Call

SHOP = (Path(__file__).parent / "fixtures" / "shop.flint").read_text()
START = {
    "user": {1: {"role": "customer"}, 2: {"role": "staff"}},
    "product": {1: {"stock": 3, "price": 10}},
    "order": {},
}
CANCEL = "  case o.status in {paid, unpaid} -> 200, o.status = cancelled, o.product.stock += o.items\n"
COUPON_EXCEPTION = SHOP.replace(
    CANCEL,
    CANCEL + "  case o.status = shipped and o.coupon = true -> 200, o.status = cancelled, "
    "o.product.stock += o.items\n")
RESTOCK = ("call restock(product p, int n) as user u\n"
           "  case u.role != staff -> 403\n"
           "  else                 -> 200, p.stock += n\n\n")
# No restock, so stock can only come back by cancelling or refunding, and the
# expect compares two fields of one record.
NO_RESTOCK = SHOP.replace(RESTOCK, "").replace("expect product.stock >= 0",
                                               "expect product.stock <= product.price")
DOUBLE_STOCK = NO_RESTOCK.replace("o.status in {paid, unpaid} -> 200",
                                  "o.status in {paid, unpaid, cancelled} -> 200")
TIGHT = {**START, "product": {1: {"stock": 3, "price": 3}}}


def members(t):
    if t.op == "in":
        return set(t.right)
    if t.op == "=" and isinstance(t.right, str):
        return {t.right}
    return None


def one_change(old, new) -> str | None:
    """The kind of the one change from `old` to `new`, or None."""
    if new.code != old.code:
        return "code" if (new.tests, new.effects) == (old.tests, old.effects) else None
    if new.effects != old.effects:
        if new.tests == old.tests and len(new.effects) == len(old.effects) - 1 \
                and all(e in old.effects for e in new.effects):
            return "effect"
        return None
    if len(new.tests) == len(old.tests) - 1:
        return "drop" if all(t in old.tests for t in new.tests) else None
    if len(new.tests) != len(old.tests):
        return None
    diffs = [(a, b) for a, b in zip(old.tests, new.tests) if a != b]
    if len(diffs) != 1 or diffs[0][0].left != diffs[0][1].left:
        return None
    a, b = diffs[0]
    if members(a) is not None and members(b) is not None:
        return "set" if len(members(a) ^ members(b)) == 1 else None
    if type(a.right) is int and a.op == b.op and abs(a.right - b.right) == 1:
        return "threshold"
    if a.right == b.right and {a.op, b.op} in ({"<", "<="}, {">", ">="}):
        return "threshold"
    if a.right == b.right and {a.op, b.op} in ({"=", "!="}, {"none", "notnone"}):
        return "flip"
    return None


def test_rewrites_are_one_change():
    world = parse(SHOP)
    kinds = set()
    for rules in world.calls:
        found = rewrites(rules, world.schema)
        assert found == rewrites(rules, world.schema)  # fixed order
        assert len({(i, case) for _, i, case in found}) == len(found)
        for desc, i, case in found:
            kind = one_change(rules.cases[i], case)
            assert kind, (desc, rules.cases[i], case)
            assert desc.startswith(rules.sig.name)
            kinds.add(kind)
    assert kinds == {"code", "effect", "drop", "set", "threshold", "flip"}


def test_rewrites_widen_and_narrow_sets():
    world = parse(SHOP)
    cancel = world.rules("cancel")
    changed = [case.tests for _, i, case in rewrites(cancel, world.schema) if i == 0]
    status = ("o", "status")
    assert (Test(status, "in", frozenset({"paid", "unpaid", "shipped"})),) in changed
    assert (Test(status, "=", "paid"),) in changed
    assert (Test(status, "=", "unpaid"),) in changed


def test_rewrite_targets_are_where_rewrite_and_rule_disagree():
    world = parse(SHOP)
    found = rewrite_targets(world, world.schema)
    assert all(t.reason == "rewrite" for t in found)
    keys = {(t.call, t.tests) for t in found}
    assert len(keys) == len(found)
    # widening cancel to shipped orders differs exactly on shipped orders
    assert ("cancel", (Test(("o", "status"), "=", "shipped"),)) in keys
    # moving qty < 1 to qty < 2 differs at qty = 1, where the stock case decides
    assert ("create_order", (Test(("qty",), "=", 1),)) in keys


def tries_by_reason(lines):
    out = {}
    for line in lines:
        m = re.match(r"Try (\d+) \((\w+)\)", line)
        if m:
            out[int(m[1])] = m[2]
    return out


def test_rewrite_target_finds_exception():
    world = parse(COUPON_EXCEPTION)
    # seeds 1 to 3 find it by a rewrite; on seed 0 at this budget Flint takes a
    # one-call coincidence (stock = 2) for the planted case (known, see test_mind)
    lines = []
    result = learn(MemoryAdapter(world, START), world.schema, seed=1, max_calls=500,
                   say=lines.append)
    reasons = tries_by_reason(lines)
    shipped_coupon = [t for t in result.transitions if t.call.name == "cancel"
                      and t.before["order"].get(dict(t.call.args)["o"], {}).get("status") == "shipped"
                      and t.before["order"][dict(t.call.args)["o"]]["coupon"]]
    assert shipped_coupon
    assert all(reasons[t.try_n] == "rewrite" for t in shipped_coupon)  # not seen while learning
    exceptions = [s for s in result.surprises if s.kind == "exception"]
    assert [s.call for s in exceptions] == ["cancel"]
    assert "o.coupon = true" in exceptions[0].text and "o.status = shipped" in exceptions[0].text
    assert reasons[exceptions[0].try_n] == "rewrite"


def test_matching_rewrite_becomes_test():
    world = parse(SHOP)
    lines = []
    result = learn(MemoryAdapter(world, START), world.schema, seed=0, max_calls=500,
                   say=lines.append)
    reasons = tries_by_reason(lines)
    assert result.tests
    assert result.tests == sorted(set(result.tests))
    for n in result.tests:
        assert reasons[n] == "rewrite"
        tr = result.tries[n - 1]
        assert tr.n == n
        state = result.start
        for call, out in zip(tr.calls, tr.outcomes):  # the learned rules give every outcome
            guess, state, _ = step(result.world, state, call)
            assert guess.code == out.code


def test_rewrite_the_same_as_the_rule_has_no_target():
    world = parse(SHOP.replace(
        "  case o.status != unpaid -> 409\n  else                    -> 200, o.status = paid\n",
        "  case o.status = paid    -> 409\n  case o.status = shipped -> 409\n"
        "  else                    -> 200, o.status = paid\n"))
    pay = [(d, tg) for d, tg, own in invented(world, world.schema, frozenset({"pay"})) if own]
    # case 1 taking shipped orders too changes nothing: case 2 gives them 409 already
    widened = "pay case 1: o.status = paid becomes o.status in {paid, shipped}"
    assert (widened, None) in pay
    assert all(tg is None or tg.call == "pay" for _, tg in pay)


# An order status no call ever gives, so rewrites that ask about it can't be planned.
LOST = SHOP.replace("status  {unpaid, paid, shipped, cancelled, refunded}",
                    "status  {unpaid, paid, shipped, cancelled, refunded, lost}")


def test_dropped_rewrites_have_reasons_and_no_repeats():
    world = parse(LOST)
    a = learn(MemoryAdapter(world, START), world.schema, seed=0, max_calls=500)
    b = learn(MemoryAdapter(world, START), world.schema, seed=0, max_calls=500)
    assert a.dropped == b.dropped
    assert len(a.dropped) == len(set(a.dropped))
    rewritten = [(d, why) for d, why in a.dropped if re.match(r"\w+ (case \d+|else): ", d)]
    assert any("lost" in d for d, _ in rewritten)
    assert {why for _, why in rewritten} <= {"same as the learned rule", "unreachable in 6 calls",
                                             "not found within 500 plan states"}
    # learning's own dropped targets come first
    first = next(k for k, (d, _) in enumerate(a.dropped) if (d, _) in rewritten)
    assert all(re.match(r"\w+ (case \d+|else): ", d) for d, _ in a.dropped[first:])


def test_expect_search_finds_double_stock():
    world = parse(DOUBLE_STOCK)
    found = expect_search(world, TIGHT, world.schema, domain(world.schema, [], world, start=TIGHT))
    assert [(ex, [c.name for c in calls]) for ex, calls in found] == \
        [(world.expects[0], ["create_order", "cancel", "cancel"])]

    lines = []
    result = learn(MemoryAdapter(world, TIGHT), world.schema, world.expects, seed=0,
                   max_calls=500, say=lines.append)
    broken = [s for s in result.surprises if s.kind == "broken"]
    assert len(broken) == 1
    s = broken[0]
    assert s.call == "cancel"
    assert s.text == "expect product.stock <= product.price: create_order, cancel, cancel"
    tr = result.tries[s.try_n - 1]
    assert [c.name for c in tr.calls] == ["create_order", "cancel", "cancel"]
    last = [t for t in result.transitions if t.try_n == s.try_n][2]
    assert s.at_call == last.at_call
    assert any(line.startswith("Broken: expect product.stock <= product.price") for line in lines)


def test_no_broken_expect_on_a_correct_system():
    world = parse(NO_RESTOCK)
    result = learn(MemoryAdapter(world, TIGHT), world.schema, world.expects, seed=0,
                   max_calls=500)
    assert not [s for s in result.surprises if s.kind == "broken"]
    assert expect_search(result.world, TIGHT, world.schema,
                         domain(world.schema, result.transitions, result.world, TIGHT)) == []


def test_system_search_when_the_model_finds_none():
    plain = parse(NO_RESTOCK)
    buggy = parse(DOUBLE_STOCK)
    lines = []
    mind = _Mind(MemoryAdapter(plain, TIGHT), plain.schema, plain.expects, 0, 5000, lines.append,
                 None, None, None)
    mind.read_start()
    mind.explore(5000)  # learned on the system without the bug
    mind.io = Counted(MemoryAdapter(buggy, TIGHT), 5000)
    dom = domain(plain.schema, mind.transitions, mind.world, start=mind.start)
    assert expect_search(mind.world, mind.start, plain.schema, dom) == []
    mind.check_expects()
    assert [s.kind for s in mind.found] == ["broken"]
    assert mind.found[0].text.endswith(": create_order, cancel, cancel")


def test_invent_does_nothing_on_a_spent_budget():
    world = parse(SHOP)
    lines = []
    # learning reads back less than it used to, so only a very small budget is spent before
    # inventing would start
    result = learn(MemoryAdapter(world, START), world.schema, seed=0, max_calls=10,
                   say=lines.append)
    assert result.budget_spent
    assert "rewrite" not in tries_by_reason(lines).values()
    assert result.tests == []


def test_invented_tries_are_normal_tries():
    world = parse(SHOP)
    result = learn(MemoryAdapter(world, START), world.schema, seed=0, max_calls=500)
    assert [t.n for t in result.tries] == list(range(1, len(result.tries) + 1))
    assert sum(len(t.calls) for t in result.tries) == len(result.transitions)
    assert all(isinstance(c, Call) for t in result.tries for c in t.calls)


SERVICES = Path(__file__).parents[2] / "src" / "flint" / "bench" / "services"


def test_expect_search_on_the_frozen_shop():
    from flint.bench.services.shop.app import seed

    start = {typ: {row["id"]: {k.removesuffix("_id"): v for k, v in row.items() if k != "id"}
                   for row in rows} for typ, rows in seed().items()}
    true = (SERVICES / "shop" / "true.flint").read_text()
    world = parse(true)
    dom = domain(world.schema, [], world, start=start)
    assert expect_search(world, start, world.schema, dom) == []  # the intended rules break none
    # with more items ordered than in stock accepted, one call breaks product.stock >= 0
    buggy = parse(true.replace("case p.stock >= qty        ->", "case p.stock >= 1          ->"))
    found = expect_search(buggy, start, buggy.schema, dom)
    assert [(format_tests(ex.tests), [c.name for c in calls]) for ex, calls in found] == \
        [("product.stock >= 0", ["create_order"])]


def test_a_read_back_cut_short_is_not_learned_from():
    world = parse(SHOP)
    cut = 0
    for max_calls in range(30, 60):
        lines = []
        result = learn(MemoryAdapter(world, START), world.schema, seed=0, max_calls=max_calls,
                       say=lines.append)
        if not lines[-2].endswith("the budget ran out while reading back."):
            continue
        cut += 1
        last = len(result.transitions) - 1
        assert all(last not in support for ld in result.learned.values()
                   for support in ld.support.values())
    assert cut


def test_a_broken_expect_ends_the_try():
    world = parse(DOUBLE_STOCK)
    mind = _Mind(MemoryAdapter(world, TIGHT), world.schema, world.expects, 0, 5000, lambda s: None,
                 None, None, None)
    mind.read_start()
    mind.explore(5000)  # the model knows cancelling twice adds stock
    order = (("o", 1),)
    calls = [Call("create_order", (("p", 1), ("qty", 1), ("coupon", False)), caller=1),
             Call("cancel", order, caller=1), Call("cancel", order, caller=1),
             Call("pay", order, caller=1)]
    tr, ok = mind.run_try(calls, watch=world.expects)
    assert not ok
    assert [c.name for c in tr.calls] == ["create_order", "cancel", "cancel"]  # nothing after
    assert [s.kind for s in mind.found] == ["broken"]


def test_trace_marks_a_broken_expect_as_a_surprise():
    from flint.mind.trace import Trace

    world = parse(DOUBLE_STOCK)
    trace = Trace()
    learn(MemoryAdapter(world, TIGHT), world.schema, world.expects, seed=0, max_calls=500,
          trace=trace)
    calls = [e for e in trace.events if e["kind"] == "call"]
    last = max(i for i, e in enumerate(calls) if e["surprise"])
    assert calls[last]["call"] == "cancel" and calls[last]["guess"] == calls[last]["got"] == 200


def test_expect_broken_at_the_start():
    world = parse(NO_RESTOCK)
    over = {**START, "product": {1: {"stock": 5, "price": 3}}}
    result = learn(MemoryAdapter(world, over), world.schema, world.expects, seed=0, max_calls=300)
    broken = [s for s in result.surprises if s.kind == "broken"]
    assert [(s.call, s.try_n, s.text) for s in broken] == \
        [("(start)", 0, "expect product.stock <= product.price: at the start")]


def test_invented_tests_run_within_500_calls():
    world = parse(SHOP)
    result = learn(MemoryAdapter(world, START), world.schema, seed=0, max_calls=500)
    assert result.tests


def test_expect_search_share_does_not_spend_the_budget():
    world = parse(NO_RESTOCK)
    lines = []
    result = learn(MemoryAdapter(world, TIGHT), world.schema, world.expects, seed=0,
                   max_calls=800, say=lines.append)
    assert "Nothing left to find out within reach." in lines
    assert not any(line.startswith("Invented tests stop") for line in lines)
    assert lines[-1] == "Budget of 800 calls spent."  # by the search on the system
    assert result.calls == 800
    assert not result.budget_spent


class _SkipsIds(MemoryAdapter):
    """A service that leaves gaps in its ids, as a database does after deletes."""

    def call(self, c):
        out = super().call(c)
        if out.created:
            t, i = out.created
            self.state[t][i + 10] = self.state[t].pop(i)
            out = type(out)(out.code, out.body, (t, i + 10))
        return out


def test_later_calls_name_the_record_the_service_made():
    world = parse(SHOP)
    mind = _Mind(_SkipsIds(world, START), world.schema, (), 0, 5000, lambda s: None,
                 None, None, None)
    mind.read_start()
    mind.explore(3000)
    made = [o.created[1] for t in mind.tries for o in t.outcomes if o.created and o.created[0] == "order"]
    assert made and all(i > 10 for i in made)
    calls = [Call("create_order", (("p", 1), ("qty", 1), ("coupon", False)), caller=1),
             Call("cancel", (("o", 1),), caller=1)]  # the plan imagines order 1
    tr, _ = mind.run_try(calls)
    assert tr.outcomes[0].created[0] == "order"
    assert tr.calls[1].args == (("o", tr.outcomes[0].created[1]),)
    assert tr.outcomes[1].code != 404
