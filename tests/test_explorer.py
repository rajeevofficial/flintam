from flint.agents.explorer import ExplorerAgent
from flint.agents.random_agent import RandomAgent
from flint.bench.runner import fewest_actions, run_game


def test_explorer_beats_random_on_walk():
    e = run_game(ExplorerAgent(0), "walk", seed=0)
    r = run_game(RandomAgent(0), "walk", seed=0)
    assert e.levels[0].won
    assert sum(lv.won for lv in e.levels) >= sum(lv.won for lv in r.levels)


def test_explorer_replays_known_win():
    agent = ExplorerAgent(0)
    run_game(agent, "walk", seed=0)
    again = run_game(agent, "walk", seed=0)
    first = again.levels[0]
    assert first.won and first.tries == 1 and first.actions == fewest_actions("walk", 0)


def test_explorer_is_deterministic():
    a = run_game(ExplorerAgent(3), "push", seed=1)
    b = run_game(ExplorerAgent(3), "push", seed=1)
    assert [(lv.tries, lv.actions) for lv in a.levels] == [(lv.tries, lv.actions) for lv in b.levels]


def test_agents_have_names():
    assert ExplorerAgent().name == "explorer" and RandomAgent().name == "random"
