import numpy as np
import pytest

from flint import make
from flint.games import load_game
from flint.solver import solve

CODE_GAMES = ["switchdoor", "portals"]


def _find(model, level, ch):
    rows = model.LEVELS[level]
    return [(r, c) for r, row in enumerate(rows) for c, x in enumerate(row) if x == ch]


def test_switch_color_shows_count():
    model = load_game("switchdoor")
    (sr, sc), = _find(model, 0, "S")
    env = make("switchdoor")
    f0 = env.reset()
    f1, _ = env.step("act")
    f2, _ = env.step("act")
    assert len({int(f[sr, sc]) for f in (f0, f1, f2)}) == 3


def test_door_opens_far_away():
    model = load_game("switchdoor")
    (sr, sc), = _find(model, 0, "S")
    (dr, dc), = _find(model, 0, "D")
    assert abs(dr - sr) + abs(dc - sc) >= 4
    env = make("switchdoor")
    f = env.reset()
    door_color = int(f[dr, dc])
    for _ in range(2):
        f, _ = env.step("act")
        assert int(f[dr, dc]) == door_color
    f, _ = env.step("act")
    assert int(f[dr, dc]) == 0


def test_act_away_from_switch_does_nothing():
    env = make("switchdoor")
    f0 = env.reset()
    env.step("down")
    f1, _ = env.step("act")
    f2, _ = env.step("up")
    assert np.array_equal(f0, f2)


def test_portal_moves_player_far():
    model = load_game("portals")
    (pr, pc), = _find(model, 0, "P")
    (ar, ac), (br, bc) = _find(model, 0, "A")
    assert (ar, ac) == (pr + 1, pc)  # level 0 starts right above a portal
    assert abs(br - ar) + abs(bc - ac) >= 4
    s = model.next_state(model.initial_state(0), "down")
    f = model.render(s)
    assert int(f[br, bc]) == 2 and int(f[pr, pc]) == 0
    assert int(f[ar, ac]) == model.PORTAL_COLOR


def test_stepping_off_portal_does_not_teleport_back():
    model = load_game("portals")
    s = model.next_state(model.initial_state(0), "down")
    k = model.key(s)
    s2 = model.next_state(s, "act")
    assert model.key(s2) == k


@pytest.mark.parametrize("name", CODE_GAMES)
def test_code_game_levels_solvable(name):
    model = load_game(name)
    assert model.n_levels >= 3
    results = [solve(model, i) for i in range(model.n_levels)]
    assert all(r.status == "solved" for r in results), [r.status for r in results]
    counts = [r.min_actions for r in results]
    assert counts == sorted(counts) and counts[-1] > counts[0], counts
