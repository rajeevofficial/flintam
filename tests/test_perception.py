import numpy as np

from flint.engine import RuleGame
from flint.mind.perception import Picture


def f(text):
    return np.array([[int(x) for x in row.split()] for row in text.split("/")], dtype=np.int8)


def test_color_revealed_after_covering_becomes_background():
    p = Picture()
    p.update(f("2 3 0"))
    p.update(f("0 2 0"), "right")
    p.update(f("0 3 2"), "right")
    assert 3 in p.background and 2 not in p.background
    assert p.state()[0, 0, 1] == 3


def test_walking_back_and_forth_does_not_make_the_walker_background():
    p = Picture()
    p.update(f("2 0 0"))
    p.update(f("0 2 0"), "right")
    p.update(f("2 0 0"), "left")
    p.update(f("0 2 0"), "right")
    assert p.background == {0}


def test_nothing_is_assumed_under_a_cell_never_seen_uncovered():
    p = Picture()
    p.background.add(3)
    p.update(f("3 3 0/3 2 3"))
    s = p.state()
    assert s[1, 1, 1] == 2 and s[0, 1, 1] == -1


def test_underneath_is_filled_from_a_later_reveal():
    # the walker paints the cell it leaves: 0 under it at first becomes 4 when revealed
    p = Picture()
    p.background.add(4)
    p.update(f("2 0 0"))
    p.update(f("4 2 0"), "right")
    p.update(f("4 4 2"), "right")
    assert p.state(1)[0, 0, 1] == 4  # hindsight: what was under the walker
    t = p.transitions()
    assert len(t) == 2 and t[0].action == "right"


def test_spec_renders_like_the_frame():
    p = Picture()
    p.update(f("5 5 5/5 2 0/5 4 3"))
    g = RuleGame(p.spec((), (), ()))
    assert (g.render(p.state()) == f("5 5 5/5 2 0/5 4 3")).all()
    assert p.obj(7) == "c7"


def test_new_level_keeps_background_knowledge():
    p = Picture()
    p.update(f("2 3 0"))
    p.update(f("0 2 0"), "right")
    p.update(f("0 3 2"), "right")
    p.new_level(f("3 2 0 0"))
    assert 3 in p.background and p.state().shape == (2, 1, 4)
    assert len(p.transitions()) == 2  # experience from earlier levels is kept


def test_color_left_behind_by_a_mover_is_background():
    p = Picture()
    p.update(f("2 0 0"))
    p.update(f("4 2 0"), "right")
    assert 4 in p.background


def test_thing_that_moves_into_a_vacated_cell_is_not_background():
    # 8 drops into the cell 2 left
    p = Picture()
    p.update(f("8 0/2 0"))
    p.update(f("0 0/8 2"), "right")
    assert 8 not in p.background


def test_a_colour_seen_taken_away_is_not_settled_underneath():
    import numpy as np
    from flint.mind.perception import Picture
    p = Picture()
    p.update(np.array([[2, 4, 0, 4]]))
    p.update(np.array([[0, 2, 0, 4]]), "right")   # covers a 4
    p.update(np.array([[0, 0, 2, 4]]), "right")   # leaves: the 4 is gone, taken
    p.update(np.array([[0, 0, 0, 2]]), "right")   # covers the other 4, level won
    p.settle_covers()
    assert 4 not in p.background


def test_a_covered_colour_is_settled_underneath_when_the_level_ends():
    import numpy as np
    from flint.mind.perception import Picture
    p = Picture()
    p.update(np.array([[2, 0, 0, 3]]))
    for frame in ([0, 2, 0, 3], [0, 0, 2, 3], [0, 0, 0, 2]):
        p.update(np.array([frame]), "right")
    p.settle_covers()
    assert 3 in p.background


def test_a_falling_rock_is_solid():
    # Two rocks stacked over the player drop together when it steps aside.
    import numpy as np
    from flint.mind.perception import Picture
    p = Picture()
    p.update(np.array([[0, 7, 0], [0, 7, 0], [0, 2, 0], [0, 0, 0]]))
    p.update(np.array([[0, 0, 0], [0, 7, 0], [0, 7, 2], [0, 0, 0]]), "right")
    assert 7 not in p.background


def test_a_colour_seen_moving_never_becomes_background():
    import numpy as np
    from flint.mind.perception import Picture
    p = Picture()
    p.update(np.array([[2, 7, 0, 0]]))
    p.update(np.array([[0, 2, 7, 0]]), "right")   # 7 is pushed: it moves
    p.update(np.array([[2, 0, 0, 0]]))            # a new try
    p.update(np.array([[7, 2, 0, 0]]), "right")   # 7 shows where the player was
    assert 7 not in p.background


def test_asking_whether_a_colour_moved_in_changes_nothing():
    import numpy as np
    from flint.mind.perception import Picture
    pic = Picture()
    before = np.array([[0, 3, 0]])
    after = np.array([[0, 0, 3]])
    assert pic._moved_in(before, after, 0, 2, 3)
    assert pic.moving == set()
