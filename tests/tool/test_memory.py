import json
from pathlib import Path

import pytest

from flint.adapters.memory import MemoryAdapter
from flint.records.lang import parse
from flint.records.memory import fingerprint, read_memory, transitions
from flint.records.mind import learn
from flint.tool.rulesfile import write_evidence

SHOP = (Path(__file__).parents[1] / "records" / "fixtures" / "shop.flint").read_text()
START = {
    "user": {1: {"role": "customer"}, 2: {"role": "staff"}},
    "product": {1: {"stock": 3, "price": 10}},
    "order": {},
}


@pytest.fixture(scope="module")
def shop():
    world = parse(SHOP)
    return world, learn(MemoryAdapter(world, START), world.schema, seed=0, max_calls=300)


def test_memory_round_trip(shop, tmp_path):
    world, result = shop
    path = tmp_path / "behaviour.evidence.jsonl"
    write_evidence(result, path, schema=world.schema)
    mem = read_memory(path)
    assert mem.fingerprint == fingerprint(world.schema)
    assert mem.start == result.start
    assert [e.try_n for e in mem.episodes] == [t.n for t in result.tries]
    assert all(e.learnable for e in mem.episodes)


def test_rebuilt_transitions_equal_the_runs(shop, tmp_path):
    world, result = shop
    path = tmp_path / "behaviour.evidence.jsonl"
    write_evidence(result, path, schema=world.schema)
    rebuilt = transitions(read_memory(path))
    kept = [t for k, t in enumerate(result.transitions) if k not in result.cut]
    assert len(rebuilt) == len(kept)
    for a, b in zip(rebuilt, kept):
        assert (a.call, a.before, a.code, a.after, a.touched, a.try_n) == \
               (b.call, b.before, b.code, b.after, b.touched, b.try_n)


def test_old_evidence_loads_replay_only(shop, tmp_path):
    world, result = shop
    path = tmp_path / "behaviour.evidence.jsonl"
    write_evidence(result, path, schema=world.schema)
    old = []
    for line in path.read_text().splitlines():
        d = json.loads(line)
        d.pop("reads", None)
        d.pop("fingerprint", None)
        old.append(json.dumps(d))
    path.write_text("\n".join(old) + "\n")
    mem = read_memory(path)
    assert mem.fingerprint is None
    assert mem.episodes and not any(e.learnable for e in mem.episodes)
    assert transitions(mem) == []


def test_episode_ids_are_stable(shop, tmp_path):
    world, result = shop
    a, b = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    write_evidence(result, a, schema=world.schema)
    write_evidence(result, b, schema=world.schema)
    assert [e.id for e in read_memory(a).episodes] == [e.id for e in read_memory(b).episodes]
    assert len({e.id for e in read_memory(a).episodes}) == len(result.tries)


def test_fingerprint_ignores_rules_but_not_the_schema():
    a = parse(SHOP)
    b = parse(SHOP.replace("case qty < 1        -> 400", "case qty < 2        -> 400"))
    c = parse(SHOP.replace("bool coupon", "bool coupon, int note"))
    assert fingerprint(a.schema) == fingerprint(b.schema)
    assert fingerprint(a.schema) != fingerprint(c.schema)
