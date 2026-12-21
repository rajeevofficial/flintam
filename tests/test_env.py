import shutil
from pathlib import Path

import numpy as np
import pytest

from flint import GameOver, list_games, make
from flint.codegame import CodeGame, register_code_game
from flint.engine import RuleGame
from flint.env import Env
from flint.games import load_game

FIXTURES = Path(__file__).parent / "fixtures"


def test_level_progression(push):
    env = Env(RuleGame(push))
    env.reset()
    for _ in range(2):
        assert env.step("right")[1] == "playing"
    frame, status = env.step("right")
    assert status == "level_won" and env.level == 1 and frame.shape == (4, 7)
    assert env.level_actions == 0 and env.action_count == 3


def test_game_won_then_game_over(push):
    env = Env(RuleGame(push), level=1)
    for a in ["up", "right", "right", "right", "left", "left", "down", "right", "right"]:
        frame, status = env.step(a)
    assert status == "game_won"
    with pytest.raises(GameOver):
        env.step("up")


def test_lost_waits_for_reset(both):
    env = Env(RuleGame(both))
    first = env.reset()
    assert env.step("right")[1] == "lost"
    frame, status = env.step("right")
    assert status == "lost" and env.action_count == 2
    frame, status = env.step("reset")
    assert status == "playing" and np.array_equal(frame, first)


def test_reset_counts_as_action(push):
    env = Env(RuleGame(push))
    env.reset()
    env.step("reset")
    assert env.action_count == 1 and env.level_actions == 1


def test_reset_method_restarts_game(push):
    env = Env(RuleGame(push))
    for _ in range(3):
        env.step("right")
    env.reset()
    assert env.level == 0 and env.action_count == 0


def test_cap_ends_game(push):
    env = Env(RuleGame(push), max_actions=2)
    env.reset()
    assert env.step("left")[1] == "playing"
    assert env.step("left")[1] == "out_of_actions"
    with pytest.raises(GameOver):
        env.step("right")


def test_unknown_action(push):
    env = Env(RuleGame(push))
    with pytest.raises(ValueError):
        env.step("jump")


def test_env_surface(push):
    env = Env(RuleGame(push))
    assert env.actions == ("up", "down", "left", "right", "act", "reset")
    assert env.levels == 2


@register_code_game("dummy-test-game")
class Dummy(CodeGame):
    name = "Dummy"
    n_levels = 1

    def initial_state(self, level):
        return 0

    def next_state(self, state, action):
        return state + 1

    def status(self, state):
        return "won" if state >= 2 else "playing"

    def render(self, state):
        return np.full((5, 5), state, dtype=np.int8)

    def key(self, state):
        return bytes([state])


def test_registry_lists_files_and_code_games(tmp_path, monkeypatch):
    shutil.copy(FIXTURES / "push.flint", tmp_path / "pushtest.flint")
    monkeypatch.setenv("FLINT_GAMES_PATH", str(tmp_path))
    names = list_games()
    assert "pushtest" in names and "dummy-test-game" in names and names == sorted(names)
    assert load_game("pushtest").name == "Push"
    env = make("dummy-test-game")
    env.reset()
    env.step("act")
    assert env.step("act")[1] == "game_won"


def test_unknown_game():
    with pytest.raises(KeyError):
        load_game("no-such-game")


def test_won_frame_shows_the_winning_move(push):
    env = Env(RuleGame(push))
    for _ in range(3):
        frame, status = env.step("right")
    assert status == "level_won" and env.won_frame is not None
    assert env.won_frame.shape == (3, 7) and env.won_frame[1].tolist() == [5, 0, 0, 0, 2, 9, 5]


def test_cap_can_differ_per_level(push):
    env = Env(RuleGame(push), max_actions=[3, 1])
    for _ in range(3):
        _, status = env.step("right")
    assert status == "level_won"
    assert env.step("left")[1] == "out_of_actions"


def test_cap_list_must_cover_levels(push):
    with pytest.raises(ValueError):
        Env(RuleGame(push), max_actions=[3])
