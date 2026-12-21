import numpy as np

from flint.mind.perception import EMPTY, Picture
from flint.mind.plan import _outcome
from flint.engine import RuleGame
from flint.model import Condition, Rule, Term


def _game():
    pic = Picture()
    rules = (Rule("move", ">", ((Term("c2", False),), (Term("solid", True),)), ((), ("c2",))),)
    return RuleGame(pic.spec(rules, (Condition("no", "c3", None),), ()))


def _state():
    s = np.full((2, 1, 3), EMPTY, dtype=np.int16)
    s[0] = [[0, EMPTY, 0]]   # what lies under the mover is unknown
    s[1] = [[EMPTY, 2, EMPTY]]
    return s


def test_known_outcome_that_only_fills_in_unknowns_is_not_used():
    game, s = _game(), _state()
    model = game.next_state(s, "right")
    seen = model.copy()
    seen[0, 0, 1] = 0  # reality showed what lay under the mover
    known = {(game.key(s), "right"): (seen, "playing")}
    nxt, status = _outcome(game, s, game.key(s), "right", known)
    assert (nxt == model).all() and status == "playing"


def test_known_outcome_that_contradicts_the_model_is_used():
    game, s = _game(), _state()
    seen = s.copy()  # in reality the mover did not move
    known = {(game.key(s), "right"): (seen, "playing")}
    nxt, _ = _outcome(game, s, game.key(s), "right", known)
    assert (nxt == seen).all()


def test_known_status_overrides_the_model():
    game, s = _game(), _state()
    model = game.next_state(s, "right")
    known = {(game.key(s), "right"): (model.copy(), "lost")}
    _, status = _outcome(game, s, game.key(s), "right", known)
    assert status == "lost"


def _impossible():
    """A corridor where the goal (a 9 gone) can never be reached."""
    pic = Picture()
    rules = (Rule("move", ">", ((Term("c2", False),), (Term("solid", True),)), ((), ("c2",))),)
    game = RuleGame(pic.spec(rules, (Condition("no", "c9", None),), ()))
    s = np.full((2, 1, 5), EMPTY, dtype=np.int16)
    s[0] = [[0, 0, 0, 0, 0]]
    s[1] = [[2, EMPTY, EMPTY, EMPTY, 9]]
    return game, s


def test_a_search_that_tried_everything_says_so():
    from flint.mind.plan import plan
    game, s = _impossible()
    report = {}
    assert plan(game, s, report=report) is None
    assert report["exhausted"] is True


def test_a_search_cut_off_by_its_cap_does_not_claim_to_have_tried_everything():
    from flint.mind.plan import plan
    game, s = _impossible()
    report = {}
    assert plan(game, s, max_states=2, report=report) is None
    assert report["exhausted"] is False


def test_a_search_counts_the_states_it_looks_at():
    from flint.mind.plan import plan
    from flint.mind.select import Work
    before = Work.states
    plan(*_impossible())
    assert Work.states - before == 4  # the player can stand in 4 cells
