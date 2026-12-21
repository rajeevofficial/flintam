import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from invent_helpers import PUSH, PUSH_LEVEL, WALK, level, o, spec  # noqa: E402

from flint.mind.invent import Invention, invent  # noqa: E402
from flint.mind.worlds import ArrayGame  # noqa: E402
from flint.model import Rule, Term  # noqa: E402

COLORS = frozenset({0, 2, 3, 5, 9})
BG = frozenset({0, 3})
SECOND = level([
    "#######",
    "#P.#..#",
    "#..C..#",
    "#.#.#o#",
    "#..C..#",
    "#o....#",
    "#######",
])


def _world():
    return ArrayGame(spec([PUSH, WALK]), [PUSH_LEVEL, SECOND])


class _Clock:
    """A stand-in for the `time` module whose clock moves only when a test
    moves it, or by `tick` each time it is read, so a busy machine can't
    change what a test sees."""

    def __init__(self, tick=0.0):
        self.now = 0.0
        self.tick = tick

    def monotonic(self):
        self.now += self.tick
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def _freeze_clock(monkeypatch, *modules, tick=0.0):
    clock = _Clock(tick)
    for m in modules:
        monkeypatch.setattr(m, "time", clock)
    return clock


def test_invent_finds_an_invention_for_a_simple_world():
    # The budget is counted in work, so a busy machine finds the same.
    inv = invent(_world(), COLORS, BG, seed=0, budget=60)
    assert isinstance(inv, Invention) and inv.best is not None
    f = inv.best.fewest
    assert len(set(f)) == 3 and f == sorted(f) and min(f) >= 8


def _result(inv):
    return ((inv.best and inv.best.change), [e.change for e in inv.runners_up], inv.tried,
            sorted(inv.rejected_list, key=repr))


def test_a_busy_machine_does_not_change_the_invention(monkeypatch):
    # The budget is counted in work, so a machine twice as slow (its clock
    # moving twice as fast per step of the search) finds exactly the same.
    import flint.mind.invent as inv_mod
    import flint.mind.levels as levels_mod
    import flint.solver as solver_mod
    results = []
    for tick in (1 / 20_000, 1 / 10_000):
        for m in (inv_mod, levels_mod, solver_mod):
            monkeypatch.setattr(m, "time", _Clock(tick), raising=False)
        results.append(_result(invent(_world(), COLORS, BG, seed=0, budget=2)))
    assert results[0] == results[1]


def test_a_hung_search_is_stopped_by_the_wall_clock(monkeypatch):
    # Work the count misses can't keep a run going forever: past 4 times its
    # budget by the wall clock, the run stops and says so.
    import flint.mind.invent as inv_mod
    monkeypatch.setattr(inv_mod, "time", _Clock(tick=1.0))
    t = time.monotonic()
    inv = invent(_world(), COLORS, BG, seed=0, budget=60)
    assert inv.cut_short and time.monotonic() - t < 10


def test_budget_is_respected():
    # counted in work: one level's check may run a little past the budget
    t = time.monotonic()
    inv = invent(_world(), COLORS, BG, seed=0, budget=0.5)
    assert inv.work_seconds < 1.0 and time.monotonic() - t < 4 * 0.5 + 2


def test_rejections_are_counted():
    inv = invent(_world(), COLORS, BG, seed=0, budget=20)
    survivors = (1 if inv.best else 0) + len(inv.runners_up)
    assert sum(inv.rejected.values()) + survivors <= inv.tried <= inv.candidates
    assert len(inv.rejected_list) == sum(inv.rejected.values())


def test_invent_is_repeatable():
    # Small enough to finish inside the budget, so every candidate is tried.
    a = invent(_world(), COLORS, BG, seed=1, budget=600, scout=4, layouts_per_candidate=8)
    b = invent(_world(), COLORS, BG, seed=1, budget=600, scout=4, layouts_per_candidate=8)
    assert a.tried == a.candidates
    assert (a.best and a.best.change) == (b.best and b.best.change)
    assert a.tried == b.tried


def test_runaway_rules_stay_bounded():
    spawn = Rule("every", "any", ((Term(o(2)),), (Term("solid", True),)), ((o(2),), (o(2),)))
    world = ArrayGame(spec([WALK, spawn]), [PUSH_LEVEL])
    t = time.monotonic()
    inv = invent(world, COLORS, BG, seed=0, budget=5)
    assert inv.work_seconds < 6 and time.monotonic() - t < 4 * 5 + 5


def test_every_candidate_is_scouted_before_any_gets_more(monkeypatch):
    import flint.mind.invent as inv_mod
    from collections import Counter
    from flint.mind.levels import Verdict
    calls = []

    def never(new, old, level, rng, real=None, max_states=50_000, deadline=None, clock=None):
        calls.append(id(new))
        return Verdict(False, "can't be won")

    monkeypatch.setattr(inv_mod, "check_level", never)
    inv = invent(_world(), COLORS, BG, seed=0, budget=60, scout=30, layouts_per_candidate=300)
    lose = sum(c.change.kind == "lose" for c in inv_mod.rewrites(_world().spec, COLORS))
    searched = inv.candidates - lose
    assert set(Counter(calls[: 30 * searched]).values()) == {30}  # a scouting run each first
    assert set(Counter(calls).values()) == {300}  # time left over: each got its full allowance
    assert inv.tried == inv.candidates
    assert inv.rejected == Counter({"can't be won": searched, inv_mod.ONLY_HARDER: lose})


def test_promising_candidates_go_first_in_later_rounds(monkeypatch):
    import flint.mind.invent as inv_mod
    from flint.mind.levels import Verdict
    seen = []
    lucky = set()

    def one_good(new, old, level, rng, real=None, max_states=50_000, deadline=None, clock=None):
        seen.append(id(new))
        first = seen.count(id(new)) == 1 and len(lucky) < 2
        if first:
            lucky.add(id(new))
        return Verdict(True, "kept", 9, 0) if first else Verdict(False, "can't be won")

    monkeypatch.setattr(inv_mod, "check_level", one_good)
    lose = sum(c.change.kind == "lose" for c in inv_mod.rewrites(_world().spec, COLORS))
    invent(_world(), COLORS, BG, seed=0, budget=60, scout=5, layouts_per_candidate=20)
    searched = len(set(seen))
    assert searched == len(inv_mod.rewrites(_world().spec, COLORS)) - lose
    second_round = seen[5 * searched:]
    assert set(second_round[:10]) == lucky  # the two that kept a level go on first


def test_candidates_with_winnable_levels_go_before_unwinnable_ones(monkeypatch):
    import flint.mind.invent as inv_mod
    from flint.mind.levels import Verdict
    seen = []
    near = set()

    def some_winnable(new, old, level, rng, real=None, max_states=50_000, deadline=None, clock=None):
        seen.append(id(new))
        if len(set(seen)) % 7 == 0:
            near.add(id(new))
        if id(new) in near:
            return Verdict(False, "too easy: fewest moves under 8", 5, 0)
        return Verdict(False, "can't be won")

    monkeypatch.setattr(inv_mod, "check_level", some_winnable)
    invent(_world(), COLORS, BG, seed=0, budget=60, scout=5, layouts_per_candidate=20)
    searched = len(set(seen))
    second_round = seen[5 * searched:]
    first_ids = list(dict.fromkeys(second_round))[: len(near)]
    assert near and set(first_ids) == near  # winnable-but-not-kept go on before never-winnable


def test_a_search_makes_more_of_the_kind_whose_levels_can_be_won(monkeypatch):
    import numpy as np
    import flint.mind.invent as inv_mod
    from flint.engine import RuleGame
    from flint.mind.levels import LayoutMaker, Verdict
    made = []

    def tagged(self, kind, rng):
        made.append(kind)
        return np.zeros((2, 5, 5) if kind == "random" else (2, 6, 6), dtype=np.int16)

    def winnable_if_changed(new, old, level, rng, real=None, max_states=50_000, deadline=None, clock=None):
        if level.shape[1] == 6:
            return Verdict(False, "too easy: fewest moves under 8", 5)
        return Verdict(False, "can't be won")

    monkeypatch.setattr(LayoutMaker, "make", tagged)
    monkeypatch.setattr(inv_mod, "check_level", winnable_if_changed)
    world = _world()
    cand = inv_mod.rewrites(world.spec, COLORS)[0]
    search = inv_mod._Search(0, cand, world, BG, 0)
    search.run(RuleGame(world.spec), 300, None, time.monotonic() + 60)
    assert made.count("changed") > 0.8 * len(made)


def test_a_slow_candidate_cannot_starve_the_others(monkeypatch):
    import flint.mind.invent as inv_mod
    from flint.effort import Effort
    from collections import Counter
    from flint.mind.levels import Verdict
    calls = Counter()
    slow = []

    def one_slow(new, old, level, rng, real=None, max_states=50_000, deadline=None, clock=None):
        if not slow:
            slow.append(id(new))
        calls[id(new)] += 1
        if id(new) == slow[0]:  # every level of the first candidate works until its deadline
            while clock() < deadline:
                Effort.states += 1000
            return Verdict(False, "out of time")
        return Verdict(False, "can't be won")  # the others do no work at all

    monkeypatch.setattr(inv_mod, "check_level", one_slow)
    lose = sum(c.change.kind == "lose" for c in inv_mod.rewrites(_world().spec, COLORS))
    inv = invent(_world(), COLORS, BG, seed=0, budget=6, scout=10, layouts_per_candidate=10)
    others = [n for k, n in calls.items() if k != slow[0]]
    assert len(others) == inv.candidates - lose - 1 and set(others) == {10}  # all scouted in full
    assert inv.tried == inv.candidates


def test_new_lose_conditions_are_rejected_without_building_levels(monkeypatch):
    import flint.mind.invent as inv_mod
    from flint.mind.levels import Verdict
    from flint.mind.rewrite import rewrites
    checked = []

    def never(new, old, level, rng, real=None, max_states=50_000, deadline=None, clock=None):
        checked.append(new.spec)
        return Verdict(False, "can't be won")

    monkeypatch.setattr(inv_mod, "check_level", never)
    inv = invent(_world(), COLORS, BG, seed=0, budget=60, scout=2, layouts_per_candidate=2)
    lose = [c for c in rewrites(_world().spec, COLORS) if c.change.kind == "lose"]
    assert lose and not any(c.spec in checked for c in lose)
    assert inv.rejected[inv_mod.ONLY_HARDER] == len(lose)


def _entry():
    from flint.mind.invent import Entry
    from flint.mind.rewrite import Change
    from flint.solver import solve
    sp = spec([PUSH, WALK])
    levels = [PUSH_LEVEL, SECOND]
    fewest = [solve(ArrayGame(sp, [lv]), 0).min_actions for lv in levels]
    return Entry(Change("swap", "on move >: [ a ] -> [ b ]", "on move >: [ a ] -> [ c ]"),
                 levels, fewest, [0, 0], sp)


def test_saved_invention_round_trips():
    from flint.mind.save import to_spec
    from flint.rules import parse_game
    from flint.rules.printer import format_game
    from flint.engine import RuleGame
    from flint.solver import solve
    e = _entry()
    game = RuleGame(parse_game(format_game(to_spec(e.spec, e.levels, "InventedTest"))))
    assert game.n_levels == 2 and game.name == "InventedTest"
    assert [solve(game, i).min_actions for i in range(2)] == e.fewest


def test_saved_levels_use_dots_for_empty_floor_and_hashes_for_walls():
    from flint.mind.save import to_spec
    e = _entry()
    rows = to_spec(e.spec, e.levels, "InventedTest").levels[0]
    assert rows[0] == "#######" and rows[1][2] == "."


def test_parts_merged_give_the_same_invention_as_one_run():
    # The browser splits the candidates over several workers; merged, the parts
    # must agree with one run whenever no time share binds (a part shares its
    # time among fewer candidates, so it never gets less than a whole run).
    from flint.mind.invent import merge
    kw = dict(seed=1, budget=60000, scout=4, layouts_per_candidate=8)
    whole = invent(_world(), COLORS, BG, **kw)
    parts = [invent(_world(), COLORS, BG, part=(k, 3), **kw) for k in range(3)]
    assert sum(p.tried for p in parts) == whole.tried == whole.candidates
    merged = merge(parts)
    assert _result(merged) == _result(whole)
    assert merged.candidates == whole.candidates
    assert merged.rejected == whole.rejected
