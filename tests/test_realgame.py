import numpy as np
import pytest

from flint.bench.realgame import real_checker
from flint.bench.runner import color_permutation
from flint.games import load_game
from flint.mind.perception import EMPTY


def _shown_state(game="push", seed=0, level=0):
    model = load_game(game)
    perm = color_permutation(seed, game)
    real = model.initial_state(level)
    s = np.full((2,) + real.shape[1:], EMPTY, dtype=np.int16)
    for layer in range(real.shape[0]):
        for r, c in np.argwhere(real[layer] != EMPTY):
            obj = model.spec.objects[real[layer, r, c]]
            flint_layer = 0 if obj.layer == "background" else 1
            s[flint_layer, r, c] = perm[obj.color]
    return s, model, perm


def test_real_game_wins_its_own_level():
    s, _, _ = _shown_state()
    assert real_checker("push", 0)(s) == "can"


def test_real_game_cannot_win_without_a_player():
    s, model, perm = _shown_state()
    player = perm[model.spec.object("player").color]
    s[1][s[1] == player] = EMPTY
    assert real_checker("push", 0)(s) == "cannot"


def test_unknown_color_is_unknown():
    s, model, perm = _shown_state()
    used = {o.color for o in model.spec.objects}
    spare = next(c for c in range(1, 16) if c not in used)
    s[1, 1, 1] = perm[spare]
    assert real_checker("push", 0)(s) == "unknown"


def test_code_games_are_refused():
    with pytest.raises(ValueError):
        real_checker("portals", 0)


def test_real_check_past_its_deadline_is_unknown():
    s, _, _ = _shown_state()
    assert real_checker("push", 0)(s, deadline=0.0) == "unknown"
