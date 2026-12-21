from flint.bench.sets import HONESTY, OUTSIDE, OUTSIDE2, TEST, TRAIN, TRANSFER, TRANSFER2
from flint.games import list_games, load_game


def test_sets_are_disjoint_and_complete():
    sets = [TRAIN, TEST, HONESTY, OUTSIDE, TRANSFER, OUTSIDE2, TRANSFER2]
    every = [g for s in sets for g in s]
    assert len(every) == len(set(every))
    assert set(every) == {g for g in list_games() if not g.startswith("dummy")}


def test_each_test_game_has_a_new_rule():
    train_rules = {r for g in TRAIN for r in load_game(g).spec.rules}
    for g in TEST:
        assert any(r not in train_rules for r in load_game(g).spec.rules)
