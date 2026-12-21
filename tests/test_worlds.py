import numpy as np

from flint.bench.runner import run_game
from flint.games import load_game
from flint.mind.agent import FlintAgent
from flint.mind.perception import EMPTY
from flint.mind.worlds import ArrayGame, learned_world, self_check

_AGENT = None


def _walk_agent():
    global _AGENT
    if _AGENT is None:
        _AGENT = FlintAgent(None, 0)
        run_game(_AGENT, "walk", 0)
    return _AGENT


def test_agent_records_one_start_per_level():
    agent = _walk_agent()
    model = load_game("walk")
    assert len(agent.level_starts) == model.n_levels == 3
    for level, start in enumerate(agent.level_starts):
        h, w = model.render(model.initial_state(level)).shape
        assert start.shape == (2, h, w)


def test_learned_world_keeps_unseen_cells_unknown():
    agent = _walk_agent()
    world = learned_world(agent)
    for start, lv in zip(agent.level_starts, world.levels):
        assert ((lv == EMPTY) == (start == EMPTY)).all()
    assert any((lv[0] == EMPTY).any() for lv in world.levels)  # walk hides floor under walls


def test_learned_world_of_walk_passes_self_check():
    world = learned_world(_walk_agent())
    assert isinstance(world, ArrayGame) and world.n_levels == 3
    assert self_check(world) == []


def test_learned_world_is_none_without_win():
    agent = FlintAgent(None, 0)
    agent.win = None
    assert learned_world(agent) is None


def test_self_check_has_a_time_limit():
    world = learned_world(_walk_agent())
    assert self_check(world, seconds=0.0) == [0, 1, 2]
