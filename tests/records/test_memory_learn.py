from dataclasses import replace
from pathlib import Path

import pytest

from flint.adapters.memory import MemoryAdapter
from flint.bench.services.shop.app import seed
from flint.records.lang import format_world, parse
from flint.records.memory import Memory, read_memory
from flint.records.mind import learn
from flint.records.schema import Call
from flint.records.enumerate import small_states
from flint.tool.rulesfile import write_evidence
from test_mind import bindings, same

SERVICES = Path(__file__).parents[2] / "src" / "flint" / "bench" / "services"
TRUE = (SERVICES / "shop" / "true.flint").read_text()
START = {typ: {row["id"]: {k.removesuffix("_id"): v for k, v in row.items() if k != "id"}
               for row in rows} for typ, rows in seed().items()}
CHANGED = TRUE.replace("case o.status = paid       -> 200, o.status = shipped",
                       "case o.status = unpaid     -> 200, o.status = shipped")


def _run(text, memory=None, max_calls=1000, start=START, say=lambda s: None):
    world = parse(text)
    return learn(MemoryAdapter(world, start), world.schema, seed=0, max_calls=max_calls,
                 memory=memory, say=say)


def _memory(result, tmp_path, name="e.jsonl") -> Memory:
    path = tmp_path / name
    write_evidence(result, path, schema=parse(TRUE).schema)
    return read_memory(path)


def match(world) -> float:
    """The share of small states and calls where `world` does what the true shop does."""
    true = parse(TRUE)
    ok = total = 0
    for state in small_states(true.schema, START, max_states=100):
        for sig in true.schema.calls:
            for call in bindings(sig, state, sorted(state["user"])):
                total += 1
                ok += same(true, world, state, call)
    return ok / total


@pytest.fixture(scope="module")
def first(tmp_path_factory):
    result = _run(TRUE)
    return result, _memory(result, tmp_path_factory.mktemp("m"))


def test_second_run_is_cheap(first):
    r1, mem = first
    r2 = _run(TRUE, memory=mem)
    assert r2.recalled == len([t for k, t in enumerate(r1.transitions) if k not in r1.cut])
    # the start and the check bring every remembered rule back in use; the calls after them
    # go to what run 1 left open
    assert 0 < r2.check_calls <= 0.2 * r1.calls, (r1.calls, r2.check_calls)
    assert match(r2.world) >= match(r1.world)
    assert r2.changed == frozenset()


def test_a_changed_rule_is_relearned(first):
    assert CHANGED != TRUE
    _, mem = first
    r2 = _run(CHANGED, memory=mem)
    assert "ship" in r2.changed
    ship = format_world(r2.world)
    assert "o.status = unpaid" in ship[ship.index("call ship"):ship.index("call ship") + 300]


def test_memory_is_deterministic(first):
    _, mem = first
    assert format_world(_run(TRUE, memory=mem).world) == format_world(_run(TRUE, memory=mem).world)


def test_tries_from_memory_come_first_and_are_kept(first, tmp_path):
    r1, mem = first
    r2 = _run(TRUE, memory=mem)
    learnable = [e for e in mem.episodes if e.learnable]
    assert [t.n for t in r2.tries] == list(range(1, len(r2.tries) + 1))
    assert [t.calls for t in r2.tries[:len(learnable)]] == [list(e.calls) for e in learnable]
    again = _memory(r2, tmp_path)
    assert len(again.episodes) == len(r2.tries)


def test_a_start_with_fewer_records_changes_nothing(first):
    _, mem = first
    fewer = {typ: dict(list(recs.items())[:1]) if typ != "user" else recs
             for typ, recs in START.items()}
    r2 = _run(TRUE, memory=mem, start=fewer)
    assert r2.stopped is None


def test_a_call_no_longer_in_the_schema_is_ignored(first):
    _, mem = first
    gone = [replace(e, calls=e.calls[:-1] + (Call("no_such_call", (), 1),))
            if e.calls and e.calls[-1].name == "restock" else e for e in mem.episodes]
    r2 = _run(TRUE, memory=replace(mem, episodes=tuple(gone)))
    assert all(t.call.name != "no_such_call" for t in r2.transitions)


def test_a_check_cut_short_keeps_the_remembered_rules(first):
    r1, mem = first
    lines = []
    r2 = _run(TRUE, memory=mem, max_calls=40, say=lines.append)
    assert match(r2.world) >= match(r1.world)
    assert any("check" in line and "cut short" in line for line in lines)


def test_a_fixed_broken_expect_is_seen_as_a_change(tmp_path):
    # create_order may take more than the stock: it breaks the expect; fixed, it doesn't
    buggy = TRUE.replace("case p.stock >= qty        ->", "case qty >= 1              ->")
    assert buggy != TRUE
    world = parse(buggy)
    r1 = learn(MemoryAdapter(world, START), world.schema, world.expects, seed=0, max_calls=1000)
    assert any(s.kind == "broken" for s in r1.surprises)
    mem = _memory(r1, tmp_path)
    assert any(e.broke for e in mem.episodes)
    fixed = parse(TRUE)
    r2 = learn(MemoryAdapter(fixed, START), fixed.schema, fixed.expects, seed=0, max_calls=300,
               memory=mem)
    assert "create_order" in r2.changed
