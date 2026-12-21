from flint.engine import RuleGame


def test_walk_and_wall(push):
    g = RuleGame(push)
    s = g.initial_state(0)
    s = g.next_state(s, "left")  # wall to the left: no rule matches
    assert g.render(s)[1].tolist() == [5, 2, 0, 9, 0, 3, 5]
    s = g.next_state(s, "right")
    assert g.render(s)[1].tolist() == [5, 0, 2, 9, 0, 3, 5]


def test_push_then_win(push):
    g = RuleGame(push)
    s = g.initial_state(0)
    assert g.status(s) == "playing"
    for a in ["right", "right", "right"]:
        s = g.next_state(s, a)
    assert g.status(s) == "won"


def test_one_press_moves_once(push):
    g = RuleGame(push)
    s = g.next_state(g.initial_state(0), "right")
    row = g.render(s)[1].tolist()
    assert row.count(2) == 1 and row.index(2) == 2


def test_state_not_mutated(push):
    g = RuleGame(push)
    s = g.initial_state(0)
    before = s.copy()
    g.next_state(s, "right")
    assert (s == before).all()


def test_every_rule_runs_when_action_blocked(rocks):
    g = RuleGame(rocks)
    s = g.initial_state(0)
    before = g.render(s)
    s = g.next_state(s, "left")  # player boxed in by the wall on its left
    after = g.render(s)
    assert before[1, 1] == 8 and after[1, 1] == 0 and after[2, 1] == 8
    assert after[3, 3] == 2


def test_falling_column_moves_one_cell_per_turn(rocks):
    g = RuleGame(rocks)
    s = g.next_state(g.initial_state(1), "act")
    assert g.render(s)[:, 1].tolist() == [5, 0, 8, 8, 0, 5]
    s = g.next_state(s, "act")
    assert g.render(s)[:, 1].tolist() == [5, 0, 0, 8, 8, 5]
    s = g.next_state(s, "act")  # resting on the floor wall
    assert g.render(s)[:, 1].tolist() == [5, 0, 0, 8, 8, 5]


def test_act_and_any_direction(lamps):
    g = RuleGame(lamps)
    f = g.render(g.next_state(g.initial_state(0), "act"))
    assert [f[1, 1], f[1, 3], f[2, 2]] == [4, 4, 4]
    assert [f[0, 0], f[3, 0]] == [1, 1]


def test_move_does_not_fire_act_rule(lamps):
    g = RuleGame(lamps)
    s = g.initial_state(0)
    assert (g.render(g.next_state(s, "up")) == g.render(s)).all()


def test_lose_checked_before_win(both):
    g = RuleGame(both)
    s = g.next_state(g.initial_state(0), "right")
    assert g.status(s) == "lost"


def test_key_is_stable(push):
    g = RuleGame(push)
    s = g.initial_state(0)
    assert g.key(s) == g.key(g.initial_state(0))
    assert g.key(s) != g.key(g.next_state(s, "right"))


def test_render_dtype_and_shape(push):
    g = RuleGame(push)
    f = g.render(g.initial_state(1))
    assert f.dtype.name == "int8" and f.shape == (4, 7)
    assert g.n_levels == 2 and g.name == "Push"


MIRRORED = """game Mirror
layers background solid
objects
  floor background 0
  wall solid 5
  rock solid 8
legend
  . = floor
  # = floor wall
  R = floor rock
rules
  every up: [ no solid | rock ] -> [ rock | ]
win
  no rock
levels
###
#R#
#R#
#.#
#.#
###
"""


def test_mirrored_rule_drops_column_together():
    from flint.rules import parse_game
    g = RuleGame(parse_game(MIRRORED))
    s = g.next_state(g.initial_state(0), "act")
    assert g.render(s)[:, 1].tolist() == [5, 0, 8, 8, 0, 5]


def test_step_trace_reports_rules_that_changed_something(rocks):
    g = RuleGame(rocks)
    s, fired = g.step_trace(g.initial_state(0), "left")
    assert fired == [1]  # move blocked; only the falling rule changed the grid
    s, fired = g.step_trace(s, "up")
    assert 0 in fired
