import re

from flint.adapters.memory import MemoryAdapter
from flint.bench.services.booking.app import seed as booking_seed
from flint.bench.software.services import true_world
from flint.records.lang import format_world
from flint.records.mind import learn
from flint.records.shapes import fit, library, shapes_of


def start_of(seed):
    return {typ: {row["id"]: {k.removesuffix("_id"): v for k, v in row.items() if k != "id"}
                  for row in rows} for typ, rows in seed().items()}


def test_shapes_hold_no_names_and_no_numbers_but_0_and_1():
    shop = true_world("shop")
    text = " ".join(s.key() for s in shapes_of(shop))
    names = {r.name for r in shop.schema.records} | {c.name for c in shop.schema.calls}
    names |= {f.name for r in shop.schema.records for f in r.fields}
    names |= {w for r in shop.schema.records for f in r.fields for w in f.words}
    for name in names:
        assert not re.search(rf'"{name}"', text), name
    assert set(re.findall(r"\b\d+\b", text)) - {"0", "1", "2", "3"} <= {
        str(c) for s in shapes_of(shop) for c in [s.code]}


def test_a_shape_seen_in_two_systems_counts_two():
    shop, workspace = true_world("shop"), true_world("workspace")
    lib = library([shop, workspace])
    assert max(lib.values()) == 2
    assert set(lib) == shapes_of(shop) | shapes_of(workspace)


def test_shapes_fit_a_new_system():
    lib = library([true_world("shop"), true_world("workspace")])
    booking = true_world("booking")
    targets = fit(lib, booking.schema)
    assert targets and all(t.reason == "shape" for t in targets)
    assert {t.call for t in targets} <= {c.name for c in booking.schema.calls}
    assert len({t.call for t in targets}) >= len(booking.schema.calls) // 2


def test_learning_with_a_library_is_deterministic_and_starts_with_shapes():
    lib = library([true_world("shop"), true_world("workspace")])
    booking = true_world("booking")
    start = start_of(booking_seed)
    runs = []
    for _ in range(2):
        lines = []
        r = learn(MemoryAdapter(booking, start), booking.schema, seed=0, max_calls=300,
                  library=lib, say=lines.append)
        runs.append(format_world(r.world))
    assert runs[0] == runs[1]
    assert any("(shape)" in line for line in lines)


def test_a_shape_with_two_tests_of_one_role_reaches_more_than_one_path():
    """Two word tests on one argument's fields must land on two different
    fields; the cap on fits counts only fits that do."""
    from collections import Counter

    from flint.records.lang import parse
    world = parse("""world paints

record user
  role {member, admin}
record item
  colour {c1, c2, c3, c4, c5, c6, c7, c8, c9}
  size {s1, s2, s3}
  kind {k1, k2}

call paint(item i) as user u
  case i.colour = c1 and i.size = s1 -> 409
  else -> 200
""")
    lib = Counter({s: 3 for s in shapes_of(world)})
    got = [g for g in fit(lib, world.schema) if len(g.tests) == 2]
    assert got, "the two-test shape gives no fits"
    assert {frozenset(t.left for t in g.tests) for g in got} >= {
        frozenset({("i", "colour"), ("i", "size")})}
