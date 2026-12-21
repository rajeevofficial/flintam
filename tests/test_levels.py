import sys
from pathlib import Path

from collections import Counter

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from invent_helpers import PUSH_LEVEL, WALK, level, push_world, spec, walk_world  # noqa: E402

from flint.mind.levels import LayoutMaker, Verdict, check_level, layouts, pick_kind  # noqa: E402
from flint.mind.worlds import ArrayGame  # noqa: E402

BG = frozenset({0, 3})


def _border(s):
    return [tuple(s[:, r, c]) for r in range(s.shape[1]) for c in range(s.shape[2])
            if r in (0, s.shape[1] - 1) or c in (0, s.shape[2] - 1)]


def test_layouts_have_allowed_sizes_and_a_border():
    stream = layouts([PUSH_LEVEL], BG, np.random.default_rng(0))
    for _ in range(200):
        s = next(stream)
        assert s.shape[0] == 2 and 5 <= s.shape[1] <= 7 and 5 <= s.shape[2] <= 7
        assert set(_border(s)) == {(0, 5)}


def test_layouts_keep_object_kinds():
    colors = set(np.unique(PUSH_LEVEL).tolist())
    stream = layouts([PUSH_LEVEL], BG, np.random.default_rng(1))
    for _ in range(100):
        assert set(np.unique(next(stream)).tolist()) <= colors


def test_layouts_have_no_empty_cells_even_when_an_original_has_unseen_ones():
    holey = PUSH_LEVEL.copy()
    holey[:, 1:3, 1:3] = -1  # cells Flint never saw: nothing on any layer
    holey[0, 3:5, 2:5] = -1  # inner walls and crates with no floor under them, which can be moved
    stream = layouts([holey], BG, np.random.default_rng(2))
    for _ in range(200):
        s = next(stream)
        assert ((s != -1).any(axis=0)).all()  # every cell holds some object, so it can be saved


BIG_LEVEL = level([
    "#########",
    "#P..C..o#",
    "#.C.#.C.#",
    "#o.C.o..#",
    "#.#.C.#.#",
    "#C..o.C.#",
    "#..o.#..#",
    "#o.C..o.#",
    "#########",
])


def _item_counts(s):
    inner = s[:, 1:-1, 1:-1]
    return Counter((int(b), int(o)) for b, o in zip(inner[0].ravel(), inner[1].ravel())
                   if (int(b), int(o)) not in ((0, -1), (-1, -1)))


def test_random_layouts_keep_every_object_of_their_original():
    maker = LayoutMaker([BIG_LEVEL])
    rng = np.random.default_rng(4)
    for _ in range(100):
        s = maker.make("random", rng)
        assert _item_counts(s) == _item_counts(BIG_LEVEL)
        assert 5 <= s.shape[1] <= 9 and 5 <= s.shape[2] <= 9


def test_changed_originals_can_be_as_big_as_their_original():
    maker = LayoutMaker([BIG_LEVEL])
    rng = np.random.default_rng(5)
    shapes = {maker.make("changed", rng).shape[1:] for _ in range(200)}
    assert (9, 9) in shapes and all(5 <= h <= 9 and 5 <= w <= 9 for h, w in shapes)


def test_pick_kind_favours_the_kind_that_gives_winnable_levels():
    rng = np.random.default_rng(6)
    stats = {"random": [0, 20, 10.0], "changed": [10, 20, 10.0]}  # [winnable, tried, seconds]
    picks = Counter(pick_kind(stats, rng) for _ in range(1000))
    assert picks["changed"] > 800 and picks["random"] > 30  # still explores


def test_pick_kind_favours_winnable_levels_per_second_not_per_try():
    rng = np.random.default_rng(8)
    stats = {"random": [90, 100, 40.0], "changed": [30, 100, 200.0]}  # slow levels cost the budget
    picks = Counter(pick_kind(stats, rng) for _ in range(1000))
    assert picks["random"] > 800


def test_pick_kind_without_data_tries_both():
    rng = np.random.default_rng(7)
    picks = Counter(pick_kind({"random": [0, 0, 0.0], "changed": [0, 0, 0.0]}, rng) for _ in range(200))
    assert 70 < picks["random"] < 130


def test_layouts_are_seeded():
    a = layouts([PUSH_LEVEL], BG, np.random.default_rng(3))
    b = layouts([PUSH_LEVEL], BG, np.random.default_rng(3))
    assert all((next(a) == next(b)).all() for _ in range(20))


def _check(new, old, lv, **kw):
    return check_level(new, old, lv, np.random.default_rng(0), **kw)


def test_level_won_at_start_is_rejected():
    lv = level(["#####", "#P..#", "#.X.#", "#...#", "#####"])
    assert _check(push_world(), walk_world(), lv).reason == "won at start"


def test_short_level_is_too_easy():
    lv = level(["#####", "#PCo#", "#...#", "#...#", "#####"])
    assert _check(push_world(), walk_world(), lv).reason == "too easy: fewest moves under 8"


def test_level_the_old_game_can_win_is_rejected():
    assert _check(push_world(), push_world(), PUSH_LEVEL).reason == "old game wins it"


def test_level_needing_the_new_rule_is_kept():
    v = _check(push_world(), walk_world(), PUSH_LEVEL)
    assert isinstance(v, Verdict) and v.kept and v.reason == "kept"
    assert v.fewest >= 8 and v.random_wins <= 4


def test_real_game_veto():
    assert _check(push_world(), walk_world(), PUSH_LEVEL,
                  real=lambda s, deadline=None, clock=None: "can").reason == "real game wins it"
    assert _check(push_world(), walk_world(), PUSH_LEVEL,
                  real=lambda s, deadline=None, clock=None: "unknown").reason == "can't check against the real game"
    assert _check(push_world(), walk_world(), PUSH_LEVEL, real=lambda s, deadline=None, clock=None: "cannot").kept


def test_solver_giving_up_rejects():
    assert _check(push_world(), walk_world(), PUSH_LEVEL,
                  max_states=5).reason == "too big to prove"


def test_level_the_new_game_cannot_win_is_rejected():
    new = ArrayGame(spec([WALK]), [PUSH_LEVEL])
    assert _check(new, walk_world(), PUSH_LEVEL).reason == "can't be won"


def test_check_stops_at_its_deadline():
    import time
    v = _check(push_world(), walk_world(), PUSH_LEVEL, deadline=time.monotonic() - 1)
    assert not v.kept and v.reason == "out of time"


def test_old_game_check_comes_before_random_play(monkeypatch):
    import flint.mind.levels as lv_mod
    monkeypatch.setattr(lv_mod, "_random_wins", lambda *a, **k: 100)
    assert _check(push_world(), push_world(), PUSH_LEVEL).reason == "old game wins it"


def test_real_check_is_given_the_deadline():
    got = []
    _check(push_world(), walk_world(), PUSH_LEVEL, deadline=10**12,
           real=lambda s, deadline=None, clock=None: got.append(deadline) or "cannot")
    assert got == [10**12]
