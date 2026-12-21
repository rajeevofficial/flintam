"""Each practice game written in the rule language plays exactly like its code version."""

from pathlib import Path

import numpy as np
import pytest

from flint.engine import RuleGame
from flint.games import load_game
from flint.model import MOVES
from flint.rules import parse_game
from flint.solver import solve

PRACTICE = Path(__file__).parent / "fixtures" / "practice"
WRITTEN = sorted(p.stem for p in PRACTICE.glob("*.flint"))
N_SEQUENCES = 200
LENGTH = 40


def _play_both(code, written, level, actions):
    a, b = code.initial_state(level), written.initial_state(level)
    for step, action in enumerate(actions):
        a, b = code.next_state(a, action), written.next_state(b, action)
        where = f"level {level}, step {step} ({action}) of {list(actions[:step + 1])}"
        np.testing.assert_array_equal(written.render(b), code.render(a), err_msg=where)
        status = code.status(a)
        assert written.status(b) == status, where
        if status != "playing":
            return


@pytest.mark.parametrize("name", WRITTEN)
def test_written_game_plays_like_the_code(name):
    code = load_game(name)
    written = RuleGame(parse_game((PRACTICE / f"{name}.flint").read_text()))
    assert written.n_levels == code.n_levels
    rng = np.random.default_rng(0)
    for level in range(code.n_levels):
        a, b = code.initial_state(level), written.initial_state(level)
        np.testing.assert_array_equal(written.render(b), code.render(a), err_msg=f"level {level}")
        assert written.status(b) == code.status(a)
        path = solve(code, level).path
        assert path, f"level {level} has no solution"
        _play_both(code, written, level, path)
        for _ in range(N_SEQUENCES):
            actions = tuple(MOVES[i] for i in rng.integers(len(MOVES), size=LENGTH))
            _play_both(code, written, level, actions)
