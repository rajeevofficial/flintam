import numpy as np

from flint.mind.perception import Picture
from flint.mind.proposals import Transition, propose
from flint.rules.printer import format_rule
from mindhelp import experience

E = -1


def st(bg, solid):
    """Two-layer state from two rows-of-numbers strings ('.' is empty)."""
    def grid(text):
        return [[E if x == "." else int(x) for x in row.split()] for row in text.split("/")]
    return np.array([grid(bg), grid(solid)], dtype=np.int16)


PIC = Picture()


def rules(t):
    return {format_rule(r) for r in propose(t, PIC)}


def test_walk_step_proposes_the_movement_rule():
    t = Transition(st("0 0 0", "2 . ."), "right", st("0 0 0", ". 2 ."))
    assert "on move >: [ c2 | no solid ] -> [  | c2 ]" in rules(t)
    assert "on right >: [ c2 | no solid ] -> [  | c2 ]" in rules(t)


def test_push_proposes_three_cell_rule():
    t = Transition(st("0 0 0 0", "2 9 . ."), "right", st("0 0 0 0", ". 2 9 ."))
    assert "on move >: [ c2 | c9 | no solid ] -> [  | c2 | c9 ]" in rules(t)


def test_change_away_from_player_proposes_every_rule():
    t = Transition(st("0/0/0", "8/./."), "left", st("0/0/0", "./8/."))
    assert "every down: [ c8 | no solid ] -> [  | c8 ]" in rules(t)


def test_act_proposes_any_direction_rule():
    t = Transition(st("0 0 0", "2 1 ."), "act", st("0 0 0", "2 4 ."))
    assert "on act any: [ c2 | c1 ] -> [ c2 | c4 ]" in rules(t)


def test_background_change_is_bound_and_rewritten():
    t = Transition(st("0 0 0", "2 . ."), "right", st("4 0 0", ". 2 ."))
    assert "on move >: [ c2 c0 | no solid ] -> [ c4 | c2 ]" in rules(t)


def test_unchanged_transition_proposes_nothing():
    s = st("0 0", "2 .")
    assert propose(Transition(s, "up", s.copy()), PIC) == []


def test_proposals_are_capped():
    before = st("0 0 0 0/0 0 0 0/0 0 0 0", "1 2 3 4/5 6 7 8/9 1 2 3")
    after = st("1 1 1 1/1 1 1 1/1 1 1 1", ". . . ./. . . ./. . . .")
    out = propose(Transition(before, "right", after), PIC)
    assert 0 < len(out) <= 200 and len(set(out)) == len(out)


def test_every_turn_change_in_place_after_a_move_is_proposed_exactly():
    # a crate standing on a pad turns into a placed crate
    t = Transition(st("0 4", "2 9"), "left", st("0 4", "2 6"))
    assert "every any: [ c9 c4 ] -> [ c4 c6 ]" in rules(t)


TWINS = """game Twins
layers background solid
objects
  floor background 0
  wall solid 5
  player solid 2
  twin solid 4
legend
  . = floor
  # = floor wall
  P = floor player
  T = floor twin
rules
  on move >: [ player | no solid ] -> [ | player ]
  on left right also: [ twin | no solid ] -> [ | twin ]
  on right left also: [ twin | no solid ] -> [ | twin ]
  on up up also: [ twin | no solid ] -> [ | twin ]
  on down down also: [ twin | no solid ] -> [ | twin ]
win
  no player
levels
###########
#....#....#
#..P.#.T..#
#....#....#
###########
"""


def _twins(tmp_path):
    path = tmp_path / "twins.flint"
    path.write_text(TWINS)
    return str(path)


def test_proposes_a_mirrored_second_mover(tmp_path):
    from flint.mind.proposals import propose
    pic = experience(_twins(tmp_path), steps=1, actions=("left",))
    t = pic.transitions()[0]
    text = [format_rule(r) for r in propose(t, pic)]
    assert "on left right also: [ c4 | no solid ] -> [  | c4 ]" in text


def test_learns_a_mirrored_pair(tmp_path):
    from flint.mind.select import Learner, predicts
    pic = experience(_twins(tmp_path), steps=80)
    learner, seen = Learner(pic), []
    for t in pic.transitions():
        seen.append(t)
        if learner.surprised(t):
            learner.learn(seen, [t])
    assert all(predicts(learner.rules, t, pic) for t in pic.transitions())
    assert any(r.also for r in learner.rules)


def test_a_lone_mover_gets_no_also_rule():
    t = Transition(st("0 0 0", "2 . ."), "right", st("0 7 0", ". 2 ."))
    assert not any(" also" in r for r in rules(t))


def test_proposes_a_repeating_move_when_something_slid():
    t = Transition(st("0 0 0 0 0 0", "2 . . . . 5"), "right", st("0 0 0 0 0 0", ". . . . 2 5"))
    assert "on move > repeat: [ c2 | no solid ] -> [  | c2 ]" in rules(t)


def test_proposes_a_repeating_fall():
    t = Transition(st("0/0/0/0", "8/././."), "left", st("0/0/0/0", "./././8"))
    assert "every down repeat: [ c8 | no solid ] -> [  | c8 ]" in rules(t)


ICE = """game Ice
layers background solid
objects
  ice background 0
  wall solid 5
  player solid 2
legend
  . = ice
  # = ice wall
  P = ice player
rules
  on move > repeat: [ player | no solid ] -> [ | player ]
win
  no player
levels
##########
#P.......#
#....#...#
#.#......#
#......#.#
#...#....#
##########
"""


def test_learns_ice(tmp_path):
    from flint.mind.select import Learner, predicts
    path = tmp_path / "ice.flint"
    path.write_text(ICE)
    pic = experience(str(path), steps=40)
    learner, seen = Learner(pic), []
    for t in pic.transitions():
        seen.append(t)
        if learner.surprised(t):
            learner.learn(seen, [t])
    known = len(pic.transitions())
    experience(str(path), steps=40, seed=1, picture=pic)
    fresh = pic.transitions()[known:]
    assert any(abs(t.before - t.after).sum() and _slide_length(t) > 2 for t in fresh)
    assert all(predicts(learner.rules, t, pic) for t in fresh)


def _slide_length(t):
    import numpy as np
    moved = np.argwhere((t.before != t.after).any(axis=0))
    return int(np.abs(moved[0] - moved[-1]).sum()) if len(moved) else 0


def test_proposes_a_move_that_paints_its_cell():
    t = Transition(st("0 0 0", "2 . ."), "right", st("0 7 0", ". 2 ."))
    assert "on move >: [ c2 | no solid ] -> [  | c7 c2 ]" in rules(t)


TRAIL = """game Trail
layers background solid
objects
  floor background 0
  paint background 7
  wall solid 5
  player solid 2
legend
  . = floor
  # = floor wall
  P = paint player
rules
  on move >: [ player | no solid ] -> [ | paint player ]
win
  no floor
levels
#########
#.......#
#...P...#
#.......#
#.......#
#########
"""


def test_learns_a_painted_trail(tmp_path):
    from flint.mind.select import Learner, predicts
    path = tmp_path / "trail.flint"
    path.write_text(TRAIL)
    pic = experience(str(path), steps=60)
    learner, seen = Learner(pic), []
    for t in pic.transitions():
        seen.append(t)
        if learner.surprised(t):
            learner.learn(seen, [t])
    known = len(pic.transitions())
    experience(str(path), steps=60, seed=1, picture=pic)
    fresh = pic.transitions()[known:]
    assert all(predicts(learner.rules, t, pic) for t in fresh)
    assert len(learner.rules) == 1, [format_rule(r) for r in learner.rules]


def test_proposes_a_distant_effect():
    # Picking up the key turns the first wall in the top row into a mark, far away.
    t = Transition(st("0 0 0 0 0 0/0 0 0 0 0 0", "5 5 5 5 5 5/. . . 2 9 ."), "right",
                   st("0 0 0 0 0 0/0 0 0 0 0 0", "6 5 5 5 5 5/. . . . 2 ."))
    assert "on move >: [ c2 | c9 ] -> [  | c2 ] then one c5 -> c6" in rules(t)


def test_one_far_change_gives_no_all_effect():
    t = Transition(st("0 0 0 0 0 0/0 0 0 0 0 0", "5 5 5 5 5 5/. . . 2 9 ."), "right",
                   st("0 0 0 0 0 0/0 0 0 0 0 0", "6 5 5 5 5 5/. . . . 2 ."))
    assert not [r for r in rules(t) if " then all " in r]


def test_several_like_far_changes_give_an_all_effect():
    t = Transition(st("0 0 0 0 0 0/0 0 0 0 0 0", "5 5 5 5 5 5/. . . 2 9 ."), "right",
                   st("0 0 0 0 0 0/0 0 0 0 0 0", "6 6 5 5 5 5/. . . . 2 ."))
    assert "on move >: [ c2 | c9 ] -> [  | c2 ] then all c5 -> c6" in rules(t)


DOOR = """game Door
layers background solid
objects
  floor background 0
  wall solid 5
  player solid 2
  key solid 9
  mark solid 6
  door solid 4
legend
  . = floor
  # = floor wall
  P = floor player
  k = floor key
  D = floor door
rules
  on move >: [ player | key ] -> [ | player ] then one wall -> mark
  on move >: [ player | door ] -> [ | player ] when some mark then one mark -> wall
  on move >: [ player | no solid ] -> [ | player ]
win
  no player
levels
##############
##############
#k........PD.#
##############
"""


def test_learns_a_door_that_needs_a_mark(tmp_path):
    from flint.mind.select import Learner, predicts
    path = tmp_path / "door.flint"
    path.write_text(DOOR)
    # Two runs of play: a far effect is believed only once it has been seen twice.
    pic = experience(str(path), steps=400, actions=("left", "right"))
    experience(str(path), steps=400, seed=1, actions=("left", "right"), picture=pic)
    learner, seen = Learner(pic), []
    for t in pic.transitions():
        seen.append(t)
        if learner.surprised(t):
            learner.learn(seen, [t])
    known = len(pic.transitions())
    experience(str(path), steps=400, seed=2, actions=("left", "right"), picture=pic)
    fresh = pic.transitions()[known:]
    assert all(predicts(learner.rules, t, pic) for t in fresh), [format_rule(r) for r in learner.rules]
