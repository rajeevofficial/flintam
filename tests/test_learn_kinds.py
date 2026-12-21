from flint.mind.kinds import generalise
from flint.model import Rule, Term
from flint.rules.printer import format_rule

from mindhelp import experience


def _move(c):
    return Rule("move", ">", ((Term(c),), (Term("solid", True),)), ((), (c,)))


def _push(c):
    return Rule("move", ">", ((Term("c2"),), (Term(c),), (Term("solid", True),)),
                ((), ("c2",), (c,)))


def _fall(c):
    return Rule("every", "down", ((Term(c),), (Term("solid", True),)), ((), (c,)))


def test_two_colours_that_move_alike_become_one_kind():
    rules, kinds = generalise((_move("c4"), _move("c7")), {})
    assert kinds == {"k1": ("c4", "c7")}
    assert [format_rule(r) for r in rules] == ["on move >: [ k1 | no solid ] -> [  | k1 ]"]


def test_a_colour_with_a_rule_of_its_own_keeps_it():
    extra = Rule("every", "any", ((Term("c7"),),), (("c3",),))
    rules, kinds = generalise((_move("c4"), _move("c7"), extra), {})
    assert extra in rules and len(rules) == 2


def test_a_rule_seen_for_some_members_covers_the_whole_kind():
    rules, kinds = generalise(
        (_push("c4"), _push("c7"), _push("c9"), _fall("c4"), _fall("c7")), {})
    assert kinds == {"k1": ("c4", "c7", "c9")}
    assert "every down: [ k1 | no solid ] -> [  | k1 ]" in [format_rule(r) for r in rules]


def test_rules_naming_no_colour_twice_are_left_alone():
    rules, kinds = generalise((_move("c4"),), {})
    assert rules == (_move("c4"),) and kinds == {}


GAME = """game Fall
layers background solid
objects
  floor background 0
  wall solid 5
  player solid 2
  a solid 4
  b solid 7
legend
  . = floor
  # = floor wall
  P = floor player
  A = floor a
  B = floor b
rules
  on move >: [ player | no solid ] -> [ | player ]
  every down: [ a | no solid ] -> [ | a ]
  every down: [ b | no solid ] -> [ | b ]
win
  no player
levels
#########
#A.....B#
#.......#
#...P...#
#.......#
#########
"""


def test_flint_learns_two_falling_colours_as_one_kind(tmp_path):
    from flint.mind.select import Learner, predicts
    path = tmp_path / "fall.flint"
    path.write_text(GAME)
    pic = experience(str(path), steps=60)
    learner, seen = Learner(pic), []
    for t in pic.transitions():
        seen.append(t)
        if learner.surprised(t):
            learner.learn(seen, [t])
    assert all(predicts(learner.rules, t, pic) for t in pic.transitions())
    assert pic.kinds and any("k1" in format_rule(r) for r in learner.rules)


def test_a_new_colour_joins_the_kind_that_already_behaves_that_way():
    rules, kinds = generalise((_move("k1"), _move("c9")), {"k1": ("c4", "c7")})
    assert kinds == {"k1": ("c4", "c7", "c9")}
    assert [format_rule(r) for r in rules] == ["on move >: [ k1 | no solid ] -> [  | k1 ]"]


def test_two_kinds_that_behave_alike_merge_everywhere():
    other = Rule("every", "down", ((Term("k2"),), (Term("solid", True),)), ((), ("k2",)))
    rules, kinds = generalise((_move("k1"), _move("k2"), other),
                              {"k1": ("c4", "c7"), "k2": ("c9", "c11")})
    assert kinds == {"k1": ("c4", "c7", "c9", "c11")}
    text = [format_rule(r) for r in rules]
    assert text == ["on move >: [ k1 | no solid ] -> [  | k1 ]",
                    "every down: [ k1 | no solid ] -> [  | k1 ]"]


def test_relearning_never_judges_a_rule_over_a_kind_the_picture_lacks(tmp_path):
    # Relearning forms kinds as it goes and then puts the picture's kinds back;
    # its choice from scratch must not meet a rule over a kind that is gone.
    from flint.mind.select import Learner
    path = tmp_path / "fall.flint"
    path.write_text(GAME)
    pic = experience(str(path), steps=60)
    learner = Learner(pic)
    rules, kinds = learner.relearn(pic.transitions(), work_cap=10**9)
    assert rules


def test_rules_over_kinds_the_picture_lacks_are_not_candidates():
    from flint.mind.kinds import names_known
    from flint.model import Rule, Term
    rule = Rule("move", ">", ((Term("k1"),), (Term("solid", True),)), ((), ("k1",)))
    assert names_known(rule, {"k1": ("c2", "c3")})
    assert not names_known(rule, {})


def test_a_kind_never_takes_a_name_used_before():
    # A kind merged away leaves rules in the pool that still name it; a new
    # kind with other members must not take that name.
    from flint.mind.kinds import is_kind
    used = {"k1", "k2"}
    rules, kinds = generalise((_move("c4"), _move("c7")), {"k1": ("c2", "c3")}, used=used)
    new = [k for k in kinds if k != "k1"]
    assert new == ["k3"] and is_kind("k3")
    assert "k3" in used


def test_the_picture_remembers_every_kind_name_given():
    from flint.mind.perception import Picture
    assert Picture().kind_names == set()
