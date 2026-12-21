import pytest

from flint.engine import RuleGame
from flint.env import Env
from flint.rules import parse_game
from flint.solver import solve


def test_solves_push_level_0(push):
    r = solve(RuleGame(push), 0)
    assert r.status == "solved" and r.min_actions == 3 and r.path == ("right",) * 3


def test_solves_push_level_1(push):
    r = solve(RuleGame(push), 1)
    assert r.status == "solved" and r.min_actions == 8


def test_unsolvable(push):
    from flint.rules import format_game
    text = format_game(push).replace("#..C.T#\n#P.C.T#", "#C...T#\n#P...T#")
    r = solve(RuleGame(parse_game(text)), 1)
    assert r.status == "unsolvable" and r.min_actions is None


def test_too_big_stops(push):
    r = solve(RuleGame(push), 1, max_states=5)
    assert r.status == "too_big" and r.explored <= 5


def test_broken_level(push):
    from flint.rules import format_game
    text = format_game(push).replace("#P.C.T#\n#######\n", "#P...X#\n#######\n", 1)
    text = text.replace("legend\n", "legend\n  X = target crate\n")
    r = solve(RuleGame(parse_game(text)), 0)
    assert r.status == "broken"


def test_lost_states_are_dead_ends(both):
    r = solve(RuleGame(both), 0)
    assert r.status == "unsolvable"


@pytest.mark.parametrize("level", [0, 1])
def test_path_replays_to_win(push, level):
    r = solve(RuleGame(push), level)
    env = Env(RuleGame(push), level=level)
    statuses = [env.step(a)[1] for a in r.path]
    assert statuses[-1] in ("level_won", "game_won")
    assert all(s == "playing" for s in statuses[:-1])


def test_solver_gives_up_at_its_deadline():
    import time
    from flint.games import load_game
    r = solve(load_game("push"), 2, deadline=time.monotonic() - 1)
    assert r.status == "too_big" and r.min_actions is None


def test_solve_counts_its_work(push):
    from flint.effort import Effort, work_seconds
    states, before = Effort.states, work_seconds()
    r = solve(RuleGame(push), 1)
    assert Effort.states - states == r.explored > 0
    assert work_seconds() > before


def test_solver_can_be_timed_by_its_work(push):
    from flint.effort import work_seconds
    r = solve(RuleGame(push), 1, deadline=work_seconds() - 1, clock=work_seconds)
    assert r.status == "too_big"
