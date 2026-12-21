import json

import numpy as np

from flint.bench.runner import run_game
from flint.mind.agent import FlintAgent
from flint.model import Rule, Term
from flint.rules.printer import format_rule


def test_flint_learns_walk_blank_slate():
    r = run_game(FlintAgent(None, seed=0), "walk", seed=0)
    assert r.learned and r.tries <= 10


def test_learned_rules_are_printable_and_include_movement():
    a = FlintAgent(None, 0)
    run_game(a, "walk", 0)
    assert any(format_rule(x).startswith("on move >: [ c") for x in a.rules)
    assert a.win  # it learned what winning looks like


def test_wrong_rule_is_corrected_after_surprise():
    a = FlintAgent(None, 0)
    a.start_game(1)
    bad = Rule("move", ">", ((Term("solid", True),),), (("c1",),))  # "every move makes color 1 appear"
    a.believe((bad,))
    frame = np.array([[5, 5, 5], [5, 2, 0], [5, 5, 5]], dtype=np.int8)
    a.act(frame)
    a.last = "right"
    a.observe(np.array([[5, 5, 5], [5, 0, 2], [5, 5, 5]], dtype=np.int8), "playing", None)
    assert any(e["kind"] == "surprise" for e in a.trace.events)
    assert bad not in a.rules


def test_trace_records_try_ends():
    a = FlintAgent(None, 0)
    run_game(a, "walk", 0)
    kinds = [e["kind"] for e in a.trace.events]
    assert "try_end" in kinds and "rules" in kinds
    json.loads(a.trace.to_json())


def test_later_levels_are_planned_in_one_try():
    r = run_game(FlintAgent(None, seed=0), "walk", seed=3)
    assert r.levels[1].tries == 1 and r.levels[2].tries == 1


def test_trace_says_when_learning_budget_is_spent():
    from flint.bench.runner import run_game
    from flint.mind.agent import FlintAgent
    agent = FlintAgent(None, 0, learn_budget=0.0)
    run_game(agent, "walk", 0, try_budget=1)
    kinds = [e["kind"] for e in agent.trace.events]
    assert kinds.count("learning_stopped") == 1


def test_a_wrong_prediction_that_is_never_fixed_counts_once_per_step_it_happens(monkeypatch):
    # One transition is always "wrong" and learning never fixes it. It is
    # re-checked on the next few steps, but only the step whose own move it
    # was counts as a surprise.
    from flint.mind.select import Learner
    bad = {}
    own_steps = []

    def surprised(self, t, visible_only=False):
        key = (t.before.tobytes(), t.action, t.after.tobytes())
        if not bad:
            bad["key"] = key
        hit = key == bad["key"]
        if hit and visible_only:
            own_steps.append(1)
        return hit

    monkeypatch.setattr(Learner, "surprised", surprised)
    monkeypatch.setattr(Learner, "learn", lambda self, transitions, focus: self.rules)
    agent = FlintAgent(seed=0)
    run_game(agent, "walk", 0, try_budget=1, time_limit=3)
    assert own_steps
    assert agent.surprises == len(own_steps)


def test_learning_budget_counts_cpu_time_not_waiting(monkeypatch):
    # Time spent waiting for the machine (other programs running) doesn't use up the budget.
    import flint.mind.agent as agent_module
    clock = {"cpu": 0.0, "wall": 0.0}

    def cpu():
        clock["cpu"] += 0.001
        return clock["cpu"]

    def wall():
        clock["wall"] += 10.0
        return clock["wall"]

    monkeypatch.setattr(agent_module.time, "process_time", cpu)
    monkeypatch.setattr(agent_module.time, "monotonic", wall)
    agent = FlintAgent(None, 0)
    run_game(agent, "walk", 0)
    assert 0 < agent.learn_seconds < 1  # reported, in CPU seconds


def test_learning_stops_at_the_same_step_however_busy_the_machine_is(monkeypatch):
    # The budget counts learning work, so a slow or busy machine changes nothing.
    import flint.mind.agent as agent_module

    def stopped_at():
        agent = FlintAgent(None, 0, learn_budget=0.05)
        run_game(agent, "bridge", 0, try_budget=2)
        return [e["step"] for e in agent.trace.events if e["kind"] == "learning_stopped"]

    calm = stopped_at()
    clock = {"t": 0.0}

    def slow():
        clock["t"] += 5.0
        return clock["t"]

    monkeypatch.setattr(agent_module.time, "process_time", slow)
    assert calm and stopped_at() == calm


def test_agent_relearns_in_hindsight(tmp_path):
    # What a painting player leaves under itself shows only once it moves on.
    from flint.mind.select import _total_error
    from test_proposals import TRAIL
    path = tmp_path / "trail.flint"
    level = "#######\n#..P..#\n#.#...#\n#.....#\n#######\n"
    path.write_text(TRAIL.replace("# = floor wall", "# = paint wall").split("levels")[0] + "levels\n" + level)
    agent = FlintAgent(None, 0)
    run_game(agent, str(path), 0, try_budget=3)
    assert _total_error(agent.rules, agent.picture.transitions(), agent.picture) == 0
    assert any(e["kind"] == "relearned" for e in agent.trace.events)


REACH = """game Reach
layers background solid
objects
  floor background 0
  goal background 3
  wall solid 5
  player solid 2
  pit background 12
legend
  . = floor
  G = goal
  X = pit
  # = floor wall
  P = floor player
rules
  on move >: [ player | no solid ] -> [ | player ]
win
  {win}
lose
  some player on pit
levels
{level}"""


def _reach(tmp_path, level, win="some player on goal"):
    path = tmp_path / "reach.flint"
    path.write_text(REACH.format(win=win, level=level))
    return str(path)


ROOM = """###############
#P............#
#.............#
#.............#
#.............#
#.............#
#............G#
###############
"""


SLIDE_LEVEL = """#########
#.......#
#.....P.#
##...#..#
#.#....##
###.#...#
#..G....#
#########
"""


def test_blank_flint_guesses_reaching_a_rare_colour(tmp_path):
    # The player slides until blocked, so wandering rarely stops it on the goal.
    path = _reach(tmp_path, SLIDE_LEVEL).replace("reach.flint", "slide.flint")
    text = REACH.format(win="some player on goal", level=SLIDE_LEVEL).replace(
        "  on move >: [ player | no solid ] -> [ | player ]",
        "  on move > repeat: [ player | no solid ] -> [ | player ]")
    open(path, "w").write(text)
    result = run_game(FlintAgent(None, seed=0), path, 0, try_budget=3)
    assert result.levels[0].won and result.levels[0].tries <= 2, result.levels[0]


def test_a_covered_goal_is_learned_as_standing_on_it(tmp_path):
    agent = FlintAgent(None, seed=0)
    run_game(agent, _reach(tmp_path, ROOM + "\n" + ROOM), 0, try_budget=3)
    assert agent.win and [c.kind for c in agent.win] == ["some_on"], agent._conditions(agent.win)


def test_two_goals_need_both_covered(tmp_path):
    # Both players move together; the top one reaches its goal first and waits there.
    level = "#######\n#P.G###\n#P...G#\n#######\n"
    agent = FlintAgent(None, seed=0)
    result = run_game(agent, _reach(tmp_path, level + "\n" + level, win="all player on goal"), 0, try_budget=5)
    assert result.levels[0].won
    assert agent.win and [c.kind for c in agent.win] == ["all_on"], agent._conditions(agent.win)


def test_a_rare_tile_that_loses_is_not_guessed_again(tmp_path):
    level = "#########\n#P.X..GG#\n#.......#\n#########\n"
    agent = FlintAgent(None, seed=0)
    result = run_game(agent, _reach(tmp_path, level + "\n" + level), 0, try_budget=5)
    assert all(lv.won for lv in result.levels), result.levels
    assert [c.kind for c in agent.lose] == ["some_on"], agent._conditions(agent.lose)


def test_with_two_movers_flint_also_guesses_both_on_the_goal():
    from collections import Counter
    from flint.model import Condition
    agent = FlintAgent(None, seed=0)
    agent.picture.update(np.array([[5, 5, 5, 5, 5], [5, 2, 0, 3, 5], [5, 10, 0, 3, 5], [5, 5, 5, 5, 5]]))
    agent.picture.background.add(3)
    agent.moved = Counter({2: 10, 10: 9})
    guesses = agent._screen_guesses()
    both = (Condition("some_on", "c2", "c3"), Condition("some_on", "c10", "c3"))
    assert both in guesses
    assert guesses.index(((Condition("some_on", "c2", "c3")),)) < guesses.index(both)
    assert not [g for g in guesses if any(c.b == "c10" or c.a == "c10" and c.kind == "no" for c in g)]


def test_a_mover_that_changes_colour_is_guessed_by_its_kind():
    from flint.model import Condition
    agent = FlintAgent(None, seed=0)
    agent.picture.update(np.array([[5, 5, 5, 5], [5, 2, 0, 3], [5, 5, 5, 5]]))
    agent.picture.background.add(3)
    agent.picture.kinds = {"k1": ("c2", "c10")}
    agent.moved[2] = 5
    assert agent._screen_guesses()[0] == (Condition("some_on", "k1", "c3"),)


def test_after_searches_cut_off_by_their_cap_flint_waits_longer_each_time():
    from flint.mind.agent import PLAN_COOLDOWN, MAX_BACKOFF, capped_wait
    assert capped_wait(0) == 0
    assert [capped_wait(n) for n in (1, 2, 3)] == [PLAN_COOLDOWN, 2 * PLAN_COOLDOWN, 4 * PLAN_COOLDOWN]
    assert capped_wait(MAX_BACKOFF + 5) == capped_wait(MAX_BACKOFF + 1)


def test_flint_still_finds_long_plans_after_searches_cut_off_by_their_cap():
    # Push level 3 needs a 33-move plan; repeat searches must stay full size.
    result = run_game(FlintAgent(None, seed=0), "push", 0)
    assert result.learned, [lv.won for lv in result.levels]


def test_a_search_for_something_new_that_failed_is_not_repeated(monkeypatch):
    from flint.engine import RuleGame
    agent = FlintAgent(None, seed=0)
    run_game(agent, "walk", 0, try_budget=1, time_limit=5)
    agent._new_run(agent.picture.frame(-1))
    monkeypatch.setattr(agent, "_is_novel", lambda frame, action: False)
    steps = []
    real = RuleGame.next_state
    monkeypatch.setattr(RuleGame, "next_state", lambda self, s, a: steps.append(1) or real(self, s, a))
    assert agent._path_to_novelty(agent.belief) is None
    first = len(steps)
    assert first > 0
    assert agent._path_to_novelty(agent.belief) is None
    assert len(steps) == first


def test_flints_work_is_the_same_however_busy_the_machine_is(monkeypatch):
    import time as _time
    fast = FlintAgent(None, seed=0)
    first = run_game(fast, "walk", 0)
    slow = FlintAgent(None, seed=0)
    act = FlintAgent.act
    monkeypatch.setattr(FlintAgent, "act", lambda self, frame: (_time.sleep(0.002), act(self, frame))[1])
    second = run_game(slow, "walk", 0)
    assert fast.work_seconds > 0
    assert fast.work_seconds == slow.work_seconds and first.levels == second.levels


def test_flints_work_counts_the_states_its_searches_look_at(monkeypatch):
    import flint.mind.agent as agent_module
    agent = FlintAgent(None, seed=0)
    run_game(agent, "walk", 0)
    counted = agent.work_seconds
    monkeypatch.setattr(agent_module, "STATES_PER_SECOND", agent_module.STATES_PER_SECOND / 2)
    assert agent.work_seconds > counted
