import numpy as np

from flint.mind.goals import learn_conditions
from flint.mind.perception import Picture
from flint.model import Condition

E = -1


def st(bg, solid):
    def grid(text):
        return [[E if x == "." else int(x) for x in row.split()] for row in text.split("/")]
    return np.array([grid(bg), grid(solid)], dtype=np.int16)


def pic(*background):
    p = Picture()
    p.background |= set(background)
    return p


def test_learns_reach_goal():
    p = pic(3)
    pos = [st("0 0 3", ". . 2")]
    neg = [st("0 0 3", "2 . ."), st("0 0 3", ". 2 .")]
    assert learn_conditions(pos, neg, {0, 2, 3}, p) == (Condition("some_on", "c2", "c3"),)


def test_learns_collect_all():
    p = pic()
    pos = [st("0 0 0", ". 2 .")]
    neg = [st("0 0 0", "2 4 ."), st("0 0 0", "4 . 2")]
    assert learn_conditions(pos, neg, {0, 2, 4}, p) == (Condition("no", "c4"),)


def test_learns_all_on():
    p = pic(3)
    pos = [st("3 0 3 0", "9 2 9 .")]
    neg = [st("3 0 3 0", "9 . 2 9"), st("3 0 3 0", ". 9 9 2")]
    assert learn_conditions(pos, neg, {0, 2, 3, 9}, p) == (Condition("all_on", "c9", "c3"),)


def test_learns_two_conditions_when_one_is_not_enough():
    p = pic(3)
    pos = [st("0 0 3", ". . 2")]                   # no gem left and on the exit
    neg = [st("0 0 3", ". 4 2"), st("0 0 3", ". 2 .")]
    out = learn_conditions(pos, neg, {0, 2, 3, 4}, p)
    assert out is not None and len(out) == 2
    assert set(out) == {Condition("no", "c4"), Condition("some_on", "c2", "c3")}


def test_returns_none_without_positives():
    assert learn_conditions([], [st("0", "2")], {0, 2}, pic()) is None


def test_returns_none_when_nothing_fits():
    s = st("0 0", "2 .")
    assert learn_conditions([s], [s.copy()], {0, 2}, pic()) is None


def test_lose_learned_the_same_way():
    p = pic()
    lost = [st("0 0", "9 8")]
    fine = [st("0 0", "2 8"), st("0 0", "2 .")]
    # both explain the data equally well
    assert learn_conditions(lost, fine, {0, 2, 8, 9}, p) in ((Condition("some", "c9"),),
                                                              (Condition("no", "c2"),))


def test_losing_is_learned_as_any_of_several_conditions():
    from flint.mind.goals import learn_any
    p = pic(12)
    pos = [st("0 12 0 12", ". 2 10 ."), st("0 12 0 12", "2 . . 10")]
    neg = [st("0 12 0 12", "2 . 10 ."), st("0 12 0 12", "10 . 2 .")]
    assert set(learn_any(pos, neg, {0, 2, 10, 12}, p)) == {
        Condition("some_on", "c2", "c12"), Condition("some_on", "c10", "c12")}


def test_a_goal_names_the_kind_when_the_mover_changes_colour():
    p = pic(3)
    p.kinds = {"k1": ("c2", "c10")}
    pos = [st("0 0 3", ". . 2"), st("0 0 3", ". . 10")]
    neg = [st("0 0 3", "2 . ."), st("0 0 3", ". 10 .")]
    assert learn_conditions(pos, neg, {0, 2, 3, 10}, p) == (Condition("some_on", "k1", "c3"),)


def test_a_kind_goal_is_preferred_even_from_one_colour_seen_winning():
    p = pic(3)
    p.kinds = {"k1": ("c2", "c10")}
    pos = [st("0 0 3", ". . 2")]
    neg = [st("0 0 3", "2 . ."), st("0 0 3", ". 10 .")]
    assert learn_conditions(pos, neg, {0, 2, 3, 10}, p) == (Condition("some_on", "k1", "c3"),)
