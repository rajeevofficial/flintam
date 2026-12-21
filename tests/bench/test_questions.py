from collections import Counter

from flint.adapters.memory import MemoryAdapter
from flint.bench.services.shop.app import seed
from flint.bench.software.questions import Answer, answer, ask, make_questions, score
from flint.bench.software.services import true_world
from flint.records.lang import parse

START = {typ: {row["id"]: {k.removesuffix("_id"): v for k, v in row.items() if k != "id"}
               for row in rows} for typ, rows in seed().items()}


def test_questions_are_fixed_by_the_seed_and_spread_over_calls():
    world = true_world("shop")
    a = make_questions(world, START, n=30, seed=0)
    b = make_questions(world, START, n=30, seed=0)
    assert a == b and len(a) == 30
    assert all(1 <= len(q.calls) <= 4 for q in a)
    last = Counter(q.calls[-1].name for q in a)
    assert len(last) == len(world.schema.calls)  # every call is asked about
    assert max(last.values()) - min(last.values()) <= 2
    assert make_questions(world, START, n=30, seed=1) != a


def test_the_truth_comes_from_the_system_and_the_true_rules_answer_all():
    world = true_world("shop")
    qs = make_questions(world, START, n=30, seed=0)
    truth = ask(MemoryAdapter(world, START), world.schema, qs)
    answers = [answer(world, START, q) for q in qs]
    assert answers == truth
    assert score(answers, truth) == (30, 30)
    assert any(t.changes for t in truth) and any(not t.changes for t in truth)


def test_changes_name_record_field_and_value():
    world = true_world("shop")
    qs = make_questions(world, START, n=30, seed=0)
    for t in ask(MemoryAdapter(world, START), world.schema, qs):
        for c in t.changes:
            typ, rid, rest = c.split(" ", 2)
            assert typ in {r.name for r in world.schema.records} and rid.isdigit() and rest


def test_a_wrong_rule_loses_answers_and_status_counts_apart():
    world = true_world("shop")
    text = (__import__("pathlib").Path(__file__).parents[2] / "src" / "flint" / "bench" / "services"
            / "shop" / "true.flint").read_text()
    wrong = parse(text.replace("case o.status = paid       -> 200, o.status = shipped",
                               "case o.status = paid       -> 200"))
    qs = make_questions(world, START, n=30, seed=0)
    truth = ask(MemoryAdapter(world, START), world.schema, qs)
    status, whole = score([answer(wrong, START, q) for q in qs], truth)
    assert status == 30 and whole < 30
    assert isinstance(truth[0], Answer)
