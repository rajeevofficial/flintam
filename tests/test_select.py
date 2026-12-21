
from mindhelp import experience

from flint.mind.perception import Transition
from flint.mind.proposals import propose
from flint.mind.select import predicts, select_rules
from flint.model import Rule, Term
from flint.rules.printer import format_rule


def pool(pic):
    out = []
    for t in pic.transitions():
        for r in propose(t, pic):
            if r not in out:
                out.append(r)
    return out


def test_selects_movement_and_blocking_from_walk_experience():
    pic = experience("walk", steps=120, actions=("up", "down", "left", "right"))
    ts = pic.transitions()
    rules = select_rules(pool(pic), ts, pic)
    assert all(predicts(rules, t, pic) for t in ts)
    assert len(rules) <= 2
    assert any(format_rule(r).endswith(": [ c2 | no solid ] -> [  | c2 ]") for r in rules)


def test_prefers_general_rule_when_it_explains_more():
    pic = experience("walk", steps=120, actions=("up", "down", "left", "right"))
    rules = select_rules(pool(pic), pic.transitions(), pic)
    # one rule for all four moves, not one per direction
    assert not [r for r in rules if r.trigger in ("up", "down", "left", "right")]


def test_push_rule_ordered_before_move_rule():
    pic = experience("push", level=1, steps=300, actions=("up", "down", "left", "right"))
    ts = pic.transitions()
    rules = select_rules(pool(pic), ts, pic)
    assert all(predicts(rules, t, pic) for t in ts)
    lengths = [len(r.lhs) for r in rules if r.trigger != "every"]
    assert lengths == sorted(lengths, reverse=True) and lengths[0] == 3


def test_wrong_kept_rule_is_dropped():
    pic = experience("walk", steps=80, actions=("up", "down", "left", "right"))
    wrong = Rule("move", ">", ((Term("c2"),), (Term("solid", True),)), (("c2",), ("c2",)))
    rules = select_rules(pool(pic), pic.transitions(), pic, keep=(wrong,))
    assert wrong not in rules


def test_selection_is_fast():
    # Counted in work, not seconds, so a busy machine can't fail it: choosing
    # among 200 rules must cost well under judging every rule on every move.
    from flint.mind.select import Work
    pic = experience("rocks", level=2, steps=300)
    ts = pic.transitions()
    cands = pool(pic)[:200]
    Work.done = 0
    select_rules(cands, ts, pic)
    assert Work.done < 0.75 * len(cands) * len(ts)


def test_predicts_is_exact():
    pic = experience("walk", steps=10, actions=("right",))
    t = pic.transitions()[0]
    assert predicts((), Transition(t.before, t.action, t.before), pic)


def _learn_incrementally(pic):
    from flint.mind.select import Learner
    learner, seen = Learner(pic), []
    for t in pic.transitions():
        seen.append(t)
        if learner.surprised(t):
            learner.learn(seen, [t])
    return learner.rules


def test_two_effects_in_one_turn_are_learned_as_two_rules():
    # a push followed by a fall in the same turn
    pic = experience("rocks", level=2, steps=400)
    rules = _learn_incrementally(pic)
    assert all(predicts(rules, t, pic) for t in pic.transitions())
    text = [format_rule(r) for r in rules]
    assert "on move >: [ c2 | c8 | no solid ] -> [  | c2 | c8 ]" in text
    assert any(r.trigger == "every" and "c8" in format_rule(r) for r in rules)


def test_every_turn_effect_is_learned():
    pic = experience("balloons", level=1, steps=300)
    rules = _learn_incrementally(pic)
    assert "every up: [ c13 | no solid ] -> [  | c13 ]" in [format_rule(r) for r in rules]


def test_junk_rules_that_only_prop_each_other_up_are_dropped_together(tmp_path):
    import sys
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
    from mindhelp import experience
    from test_proposals import TWINS
    from flint.mind.select import select_rules
    from flint.rules.parser import parse_game
    from flint.rules.printer import format_rule
    path = tmp_path / "twins.flint"
    path.write_text(TWINS)
    pic = experience(str(path), steps=80)
    def rule(text):
        head = "game G\nlayers background solid\nobjects\n  c0 background 0\n  c2 solid 2\n  c4 solid 4\n  c5 solid 5\nlegend\n  . = c0\nrules\n"
        return parse_game(head + "  " + text + "\nwin\n  no c2\nlevels\n.\n").rules[0]
    true = [rule("on move >: [ c2 | no solid ] -> [ | c2 ]"),
            rule("on up up also: [ c4 | no solid ] -> [ | c4 ]"),
            rule("on left right also: [ c4 | no solid ] -> [ | c4 ]"),
            rule("on down down also: [ c4 | no solid ] -> [ | c4 ]"),
            rule("on right left also: [ c4 | no solid ] -> [ | c4 ]")]
    junk = [rule("every left: [ c4 | no solid ] -> [ | c4 ]"),
            rule("every left: [ c4 | c5 | no solid ] -> [ | c5 | ]"),
            rule("every left: [ no solid | c4 | no solid ] -> [ c4 | | ]")]
    kept = select_rules([], pic.transitions(), pic, keep=tuple(true + junk))
    assert not any(r.trigger == "every" for r in kept), [format_rule(r) for r in kept]


def _trail_picture(tmp_path):
    from mindhelp import experience
    from test_proposals import TRAIL
    path = tmp_path / "trail.flint"
    path.write_text(TRAIL)
    return experience(str(path), steps=60)


def test_relearn_replaces_rules_learned_from_guesses(tmp_path):
    from flint.mind.select import Learner, _total_error
    from flint.model import Rule, Term
    pic = _trail_picture(tmp_path)
    ts = pic.transitions()
    guess = (Rule("move", ">", ((Term("c2"),), (Term("solid", True),)), ((), ("c2",))),)
    learner = Learner(pic, guess)
    assert _total_error(learner.rules, ts, pic) > 0
    relearned, kinds = learner.relearn(ts, work_cap=200_000)
    pic.kinds = kinds
    assert _total_error(relearned, ts, pic) == 0


def test_relearn_keeps_the_picture_kinds(tmp_path):
    from flint.mind.select import Learner
    pic = _trail_picture(tmp_path)
    pic.kinds = {"k1": ("c2",)}
    Learner(pic).relearn(pic.transitions(), work_cap=200_000)
    assert pic.kinds == {"k1": ("c2",)}


def _keys():
    """Two moves where taking a key turns the first wall into a mark, far away."""
    import numpy as np
    from flint.mind.perception import EMPTY

    def st(solid):
        rows = [[EMPTY if x == "." else int(x) for x in r.split()] for r in solid.split("/")]
        return np.array([[[0] * 6] * 2, rows], dtype=np.int16)
    t1 = Transition(st("5 5 5 5 5 5/. . . 2 9 ."), "right", st("6 5 5 5 5 5/. . . . 2 ."))
    t2 = Transition(st("6 5 5 5 5 5/. . . 2 9 ."), "right", st("6 6 5 5 5 5/. . . . 2 ."))
    return t1, t2


def _distant(rules):
    return [format_rule(r) for r in rules if r.then]


def test_a_distant_effect_seen_once_is_not_adopted():
    from flint.mind.perception import Picture
    from flint.mind.select import Learner
    t1, t2 = _keys()
    learner = Learner(Picture())
    assert _distant(learner.learn([t1], [t1])) == []
    adopted = _distant(learner.learn([t1, t2], [t2]))
    assert any(r.startswith("on move >: [ c2 | c9") and r.endswith("then one c5 -> c6")
               for r in adopted), adopted


def test_relearn_does_not_bring_back_a_dropped_distant_effect():
    from flint.mind.perception import Picture
    from flint.mind.select import Learner
    t1, t2 = _keys()
    learner = Learner(Picture())
    learner.learn([t1], [t1])
    rule = next(r for r in learner.learn([t1, t2], [t2]) if r.then)
    learner.dropped.add(rule)
    relearned, _ = learner.relearn([t1, t2], work_cap=200_000)
    assert rule not in relearned


def test_a_rule_that_only_adds_errors_is_dropped():
    from flint.mind.select import Learner, _total_error
    pic = experience("walk", steps=120, actions=("up", "down", "left", "right"))
    ts = pic.transitions()
    learner = Learner(pic)
    for i, t in enumerate(ts):
        if learner.surprised(t):
            learner.learn(ts[:i + 1], [t])
    good = learner.rules
    junk = Rule("every", "right", ((Term("c2"),),), (("c0",),))
    learner.rules = good + (junk,)
    learner.learn(ts, [ts[-1]])
    assert junk not in learner.rules
    assert _total_error(learner.rules, ts, pic) <= _total_error(good, ts, pic)


def test_learn_call_cost_does_not_grow_with_history():
    from flint.mind.select import Learner, Work
    pic = experience("rocks", level=2, steps=2000)
    ts = pic.transitions()
    cost = {}
    for n in (200, 2000):
        learner = Learner(pic)
        start = Work.done
        learner.learn(ts[:n], [ts[n - 1]])
        cost[n] = Work.done - start
    assert cost[2000] < 2 * cost[200], cost


def test_a_rule_the_sample_cannot_test_is_kept():
    from flint.mind.select import Learner
    pic = experience("walk", steps=600, actions=("up", "down", "left", "right"))
    ts = pic.transitions()
    learner = Learner(pic)
    for i, t in enumerate(ts[:150]):
        if learner.surprised(t):
            learner.learn(ts[:i + 1], [t])
    rare = Rule("act", "any", ((Term("c2"),),), (("c9",),))   # never seen tested here
    learner.rules = learner.rules + (rare,)
    learner.learn(ts, [ts[-1]])
    assert len(ts) > Learner.SAMPLE_REST + 1
    assert rare in learner.rules


def test_relearning_also_chooses_again_from_every_rule_proposed(monkeypatch):
    # Learning one surprise at a time can get stuck on early guesses; at the
    # end of a try, a choice from scratch among every rule proposed gets out.
    from flint.mind.select import Learner, _total_error
    pic = experience("walk", steps=120, actions=("up", "down", "left", "right"))
    ts = pic.transitions()
    learner = Learner(pic)
    learner.pool = pool(pic)
    monkeypatch.setattr(Learner, "learn", lambda self, seen, focus: self.rules)
    rules, _ = learner.relearn(ts, work_cap=10**9)
    assert _total_error(rules, ts, pic) == 0


def test_flint_learns_balloons_where_its_first_guesses_mislead_it():
    from flint.bench.runner import run_game
    from flint.mind.agent import FlintAgent
    assert run_game(FlintAgent(None, seed=1), "balloons", 1).learned


def test_one_move_proposed_twice_is_still_one_sighting():
    # The agent re-checks recent moves, so the same unexplained move can reach
    # the learner twice; a far effect still needs two different moves.
    from flint.mind.perception import Picture
    from flint.mind.select import Learner
    t1, _ = _keys()
    learner = Learner(Picture())
    learner.learn([t1], [t1])
    assert not _distant(learner.learn([t1], [t1]))
