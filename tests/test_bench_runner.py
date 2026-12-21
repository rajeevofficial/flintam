import time
import numpy as np
import pytest

from flint.bench.runner import color_permutation, run_game
from flint.games import load_game
from flint.solver import solve


class ScriptedAgent:
    """Replays the solver's path for each level; optionally resets first."""

    name = "scripted"

    def __init__(self, game, reset_first=False):
        self.model = load_game(game)
        self.reset_first = reset_first
        self.level = 0
        self.queue = []
        self.did_reset = False

    def start_game(self, n_levels):
        self.level = 0
        self._load()

    def _load(self):
        self.queue = list(solve(self.model, self.level).path)
        if self.reset_first and not self.did_reset:
            self.queue.insert(0, "reset")
            self.did_reset = True

    def act(self, frame):
        return self.queue.pop(0) if self.queue else "act"

    def observe(self, frame, status, won_frame):
        if status in ("level_won", "level_failed"):
            self.level += 1
            if self.level < self.model.n_levels:
                self._load()
        elif status == "try_over":
            self._load()

    def end_game(self):
        pass


class Constant:
    def __init__(self, action):
        self.name = "constant"
        self.action = action
        self.statuses = []

    def start_game(self, n_levels):
        pass

    def act(self, frame):
        return self.action

    def observe(self, frame, status, won_frame):
        self.statuses.append(status)

    def end_game(self):
        pass


class Recording:
    def __init__(self, inner):
        self.inner = inner
        self.name = inner.name
        self.first_frame = None
        self.won_frames = []

    def start_game(self, n):
        self.inner.start_game(n)

    def act(self, frame):
        if self.first_frame is None:
            self.first_frame = frame.copy()
        return self.inner.act(frame)

    def observe(self, frame, status, won_frame):
        if won_frame is not None:
            self.won_frames.append(won_frame.copy())
        self.inner.observe(frame, status, won_frame)

    def end_game(self):
        self.inner.end_game()


def _h(game, level):
    return solve(load_game(game), level).min_actions


def test_permutation_keeps_background_and_is_deterministic():
    p = color_permutation(3, "walk")
    assert p[0] == 0 and sorted(p.tolist()) == list(range(16))
    assert (p == color_permutation(3, "walk")).all()
    assert not (p == color_permutation(4, "walk")).all()


def test_scripted_agent_wins_walk_first_try():
    r = run_game(ScriptedAgent("walk"), "walk", seed=0)
    assert r.learned and r.tries == 3
    assert all(lv.score == 1.0 and lv.won for lv in r.levels)
    assert not r.incomplete


def test_frames_and_won_frame_are_shuffled():
    a = Recording(ScriptedAgent("walk"))
    run_game(a, "walk", seed=5)
    p = color_permutation(5, "walk")
    model = load_game("walk")
    assert (a.first_frame == p[model.render(model.initial_state(0))]).all()
    for level, won in enumerate(a.won_frames):
        s = model.initial_state(level)
        for action in solve(model, level).path:
            s = model.next_state(s, action)
        assert (won == p[model.render(s)]).all()


def test_per_try_cap_restarts_level():
    agent = Constant("left")
    r = run_game(agent, "walk", seed=0)
    h = _h("walk", 0)
    lv = r.levels[0]
    assert (lv.won, lv.tries, lv.actions, lv.score) == (False, 10, 10 * 5 * h, 0.0)
    assert agent.statuses.count("try_over") >= 9
    assert "level_failed" in agent.statuses
    assert not r.learned


def test_reset_ends_try_and_counts():
    r = run_game(ScriptedAgent("walk", reset_first=True), "walk", seed=0)
    h = _h("walk", 0)
    lv = r.levels[0]
    assert lv.won and lv.tries == 2 and lv.actions == h + 1
    assert lv.score == pytest.approx((h / (h + 1)) ** 2)


def test_failed_level_moves_on():
    class FailFirst(ScriptedAgent):
        def act(self, frame):
            return "left" if self.level == 0 else super().act(frame)

    r = run_game(FailFirst("walk"), "walk", seed=0)
    assert not r.levels[0].won and r.levels[1].won and r.levels[2].won
    assert len(r.levels) == 3


def test_invalid_action_raises():
    with pytest.raises(ValueError):
        run_game(Constant("jump"), "walk", seed=0)


def test_time_limit_marks_incomplete():
    r = run_game(ScriptedAgent("walk"), "walk", seed=0, time_limit=0.0)
    assert r.incomplete and len(r.levels) == 3 and not any(lv.won for lv in r.levels)


def test_stopped_agent_marks_incomplete():
    class Stopper(Constant):
        stopped = False

        def act(self, frame):
            self.stopped = True
            return "left"

    r = run_game(Stopper("left"), "walk", seed=0)
    assert r.incomplete and not r.learned


LAVA = """game Lava
layers background solid
objects
  floor  background 0
  goal   background 3
  lava   background 4
  wall   solid 5
  player solid 2
  dead   solid 1
legend
  . = floor
  # = floor wall
  P = floor player
  G = goal
  L = lava
rules
  on move >: [ player | lava ] -> [ | dead lava ]
  on move >: [ player | no solid ] -> [ | player ]
win
  some player on goal
lose
  some dead
levels
######
#LP.G#
######
"""


def test_lost_agent_that_never_resets_still_ends(tmp_path, monkeypatch):
    (tmp_path / "lava.flint").write_text(LAVA)
    monkeypatch.setenv("FLINT_GAMES_PATH", str(tmp_path))
    r = run_game(Constant("left"), "lava", seed=0, time_limit=5.0)
    assert not r.incomplete and r.levels[0].tries == 10


def test_stop_when_decided_ends_the_game_after_a_failed_level():
    class FailFirst(ScriptedAgent):
        def act(self, frame):
            return "left" if self.level == 0 else super().act(frame)

    r = run_game(FailFirst("walk"), "walk", seed=0, stop_when_decided=True)
    assert not r.levels[0].won and r.levels[0].tries == 10
    assert [lv.tries for lv in r.levels[1:]] == [0, 0] and len(r.levels) == 3
    assert r.cut_short and not r.incomplete and not r.learned


def test_stop_when_decided_stops_once_ten_tries_are_used():
    r = run_game(Constant("left"), "walk", seed=0, try_budget=15, stop_when_decided=True)
    assert r.levels[0].tries == 10 and r.cut_short


def test_games_play_every_level_by_default():
    r = run_game(Constant("left"), "walk", seed=0)
    assert all(lv.tries == 10 for lv in r.levels) and not r.cut_short


def test_solving_levels_for_the_score_is_not_counted_against_the_agent(monkeypatch):
    import time
    import flint.bench.runner as runner
    real = runner.fewest_actions

    def slow(game, level):
        time.sleep(0.3)
        return real(game, level)
    monkeypatch.setattr(runner, "fewest_actions", slow)
    r = run_game(ScriptedAgent("walk"), "walk", seed=0, time_limit=0.25)
    assert not r.incomplete and all(lv.won for lv in r.levels)


class Working(Constant):
    """An agent that says how much it has worked: one second per action."""

    def __init__(self, action, sleep=0.0):
        super().__init__(action)
        self.work_seconds = 0.0
        self.sleep = sleep

    def act(self, frame):
        self.work_seconds += 1.0
        time.sleep(self.sleep)
        return self.action


def test_an_agent_that_counts_its_work_is_timed_by_its_work():
    agent = Working("left")
    r = run_game(agent, "walk", seed=0, time_limit=5.0)
    assert r.incomplete and agent.work_seconds == 5.0


def test_an_agent_that_counts_its_work_still_stops_at_the_safety_cap():
    agent = Working("left", sleep=0.05)
    agent.act = lambda frame: (time.sleep(0.05), "left")[1]  # works without counting it
    started = time.monotonic()
    r = run_game(agent, "walk", seed=0, time_limit=0.1)
    assert r.incomplete and time.monotonic() - started < 2.0
