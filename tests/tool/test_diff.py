import pytest

from flint.adapters.memory import MemoryAdapter
from flint.records.lang import parse
from flint.records.mind import learn
from flint.records.rules import World
from flint.tool.diff import diff

from toolworlds import SHOP, START, WIDENED


@pytest.fixture(scope="module")
def learned():
    world = parse(SHOP)
    return world, learn(MemoryAdapter(world, START), world.schema, seed=0, max_calls=500)


def test_diff_same_system(learned):
    world, result = learned
    r = diff(MemoryAdapter(world, START), result.world, result.tries, world.schema)
    assert r.same and r.changed == [] and r.new_world == result.world


def test_diff_shows_changed_rule(learned):
    world, result = learned
    r = diff(MemoryAdapter(parse(WIDENED), START), result.world, result.tries, world.schema)
    assert not r.same
    assert {name for name, _, _, _ in r.changed} == {"cancel"}
    name, old_case, new_case, try_n = r.changed[0]
    assert old_case != new_case and try_n >= 1
    assert r.new_world.rules("pay") == result.world.rules("pay")


def test_diff_compares_behaviour_not_text():
    from flint.tool.diff import changed_cases, compare_states
    world = parse(SHOP)
    reworded = parse(SHOP.replace(
        "  case o.status in {paid, unpaid} -> 200, o.status = cancelled, o.product.stock += o.items\n"
        "  else                            -> 409\n",
        "  case o.status in {cancelled, refunded, shipped} -> 409\n"
        "  else -> 200, o.status = cancelled, o.product.stock += o.items\n"))
    assert reworded != world
    states = compare_states(world.schema, START)
    assert any(s["order"] for s in states)  # an order is made up to compare calls on
    names = {c.sig.name for c in world.calls}
    assert changed_cases(world, reworded, states, names) == []
    widened = changed_cases(world, parse(WIDENED), states, names)
    assert [name for name, _, _ in widened] == ["cancel"]


def test_diff_with_rules_from_another_seed(learned):
    """Rules and evidence from different seeds: diff compares, never crashes."""
    world, result = learned
    other = learn(MemoryAdapter(world, START), world.schema, seed=3, max_calls=300)
    r = diff(MemoryAdapter(parse(WIDENED), START), other.world, result.tries, world.schema, seed=1)
    assert not r.same
    assert "cancel" in {name for name, _, _, _ in r.changed}


def test_diff_reports_only_calls_whose_step_differs(monkeypatch):
    """A call relearned only because it sits in a mismatching try is not a change,
    and the try shown is one whose differing step is that call."""
    import types

    import flint.tool.diff as diffing
    from flint.records.schema import Call, Outcome
    from flint.tool.rulesfile import Try

    committed = parse(SHOP)
    widened = parse(WIDENED)
    create = Call("create_order", (("p", 1), ("qty", 1), ("coupon", False)), caller=1)
    tries = [
        Try(1, [create, Call("cancel", (("o", 1),), caller=1),
                Call("restock", (("p", 1), ("n", 1)), caller=2)],
            [Outcome(201, created=("order", 1)), Outcome(200), Outcome(500)]),  # restock differs
        Try(2, [create, Call("pay", (("o", 1),), caller=1), Call("ship", (("o", 1),), caller=2),
                Call("cancel", (("o", 1),), caller=1)],
            [Outcome(201, created=("order", 1)), Outcome(200), Outcome(200), Outcome(409)]),
    ]
    # the relearning got cancel right but create_order wrong (say, short of budget)
    broken_create = parse(WIDENED.replace("  case p.stock >= qty -> 201,", "  case p.stock >= 9 -> 201,"))
    relearned = World(widened.schema, tuple(
        broken_create.rules(r.sig.name) if r.sig.name == "create_order" else r
        for r in widened.calls), widened.expects)
    monkeypatch.setattr(diffing, "learn", lambda *a, **k: types.SimpleNamespace(
        world=relearned, start=START, stopped=None))
    r = diff(MemoryAdapter(widened, START), committed, tries, committed.schema)
    assert not r.same and r.mismatched == [1, 2]
    assert [(name, n) for name, _, _, n in r.changed] == [("cancel", 2)]
    assert r.new_world.rules("create_order") == committed.rules("create_order")
    assert r.new_world.rules("cancel") == widened.rules("cancel")


class FailingAfter(MemoryAdapter):
    """A memory adapter that stops answering after `at` calls and reads."""

    def __init__(self, world, start, at):
        super().__init__(world, start)
        self.at = at

    def _check(self):
        if self.calls_made + 1 > self.at:
            from flint.adapters.base import AdapterError
            raise AdapterError("no answer from the service")

    def call(self, c):
        self._check()
        return super().call(c)

    def read(self, ref):
        self._check()
        return super().read(ref)

    def list(self, type):
        self._check()
        return super().list(type)


def test_diff_reports_no_rules_when_the_service_stops_during_relearning(learned):
    world, result = learned
    replay_calls = sum(len(t.calls) for t in result.tries)
    adapter = FailingAfter(parse(WIDENED), START, at=replay_calls + 30)
    r = diff(adapter, result.world, result.tries, world.schema)
    assert not r.same and r.mismatched
    assert r.learned.stopped and "no answer" in r.learned.stopped
    assert r.changed == [] and r.new_world == result.world
