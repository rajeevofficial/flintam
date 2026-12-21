import pytest

from flint.games import list_games, load_game
from flint.solver import solve

RULE_GAMES = ["walk", "push", "keys", "paint", "rocks", "bridge", "balloons", "miner"]


def test_rule_games_are_listed():
    assert set(RULE_GAMES) <= set(list_games())


@pytest.mark.parametrize("name", RULE_GAMES)
def test_every_level_solvable_and_harder(name):
    model = load_game(name)
    results = [solve(model, i) for i in range(model.n_levels)]
    assert model.n_levels >= 3
    assert all(r.status == "solved" for r in results), [r.status for r in results]
    counts = [r.min_actions for r in results]
    assert counts == sorted(counts) and counts[-1] > counts[0], counts
    assert all(r.min_actions >= 2 for r in results)


@pytest.mark.parametrize("name", RULE_GAMES)
def test_levels_fit(name):
    model = load_game(name)
    for i in range(model.n_levels):
        h, w = model.render(model.initial_state(i)).shape
        assert 5 <= h <= 16 and 5 <= w <= 16
