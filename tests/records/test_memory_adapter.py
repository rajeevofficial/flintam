from pathlib import Path

import pytest

from flint.adapters.base import BudgetSpent, Counted
from flint.adapters.memory import MemoryAdapter
from flint.records.lang import parse
from flint.records.schema import Call

SHOP = (Path(__file__).parent / "fixtures" / "shop.flint").read_text()
START = {
    "user": {1: {"role": "customer"}, 2: {"role": "staff"}},
    "product": {1: {"stock": 3, "price": 10}, 2: {"stock": 0, "price": 5}},
    "order": {1: {"status": "unpaid", "coupon": False, "items": 2, "product": 1}},
}


def make():
    return MemoryAdapter(parse(SHOP), START)


def test_call_read_list_and_reset():
    a = make()
    assert a.call(Call("cancel", (("o", 1),), 1)).code == 200
    assert a.read(("order", 1))["status"] == "cancelled"
    assert a.read(("order", 9)) is None
    assert a.list("order") == [1]
    assert a.calls_made == 4
    a.reset()
    assert a.resets == 1 and a.calls_made == 4
    assert a.read(("order", 1))["status"] == "unpaid"


def test_read_returns_a_copy():
    a = make()
    a.read(("product", 1))["stock"] = 99
    assert a.read(("product", 1))["stock"] == 3


def test_crash_code_is_returned_as_is():
    w = parse("world w\nrecord user\n  role {a, b}\ncall boom() as user u\n  else -> 500\n")
    a = MemoryAdapter(w, {"user": {1: {"role": "a"}}})
    assert a.call(Call("boom", (), 1)).code == 500


def test_budget_spent_raises_and_counts_reads():
    c = Counted(make(), 3)
    c.call(Call("cancel", (("o", 1),), 1))
    c.read(("order", 1))
    c.list("order")
    assert c.calls_made == 3
    with pytest.raises(BudgetSpent):
        c.read(("order", 1))
    assert c.calls_made == 3
    c.reset()  # resets do not count against the budget
    assert c.resets == 1 and c.calls_made == 3
    with pytest.raises(BudgetSpent):
        c.call(Call("cancel", (("o", 1),), 1))


def test_budget_counts_from_the_wrappers_own_start():
    inner = make()
    for _ in range(5):
        inner.read(("order", 1))
    c = Counted(inner, 2)
    c.read(("order", 1))
    c.list("order")
    assert c.used == 2 and c.calls_made == 7
    with pytest.raises(BudgetSpent):
        c.read(("order", 1))
