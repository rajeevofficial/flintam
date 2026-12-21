import json

from mindhelp import experience

from flint.bench.runner import run_game
from flint.games import load_game
from flint.mind.agent import FlintAgent
from flint.mind.library import ROLES, Library, detect_roles, train_library


def test_detects_me_and_blocks_from_experience():
    pic = experience("walk", steps=150, actions=("up", "down", "left", "right"))
    roles = detect_roles(pic.transitions(), pic)
    assert roles[2] == "me" and roles[5] == "blocks"
    assert set(roles.values()) <= set(ROLES)


def test_detects_pushable_and_falls():
    pic = experience("rocks", level=2, steps=400)
    roles = detect_roles(pic.transitions(), pic)
    assert roles[2] == "me" and roles[8] in ("pushable", "falls")


def test_library_rules_transfer_across_color_shuffles():
    lib = train_library(0, ("walk", "push"))
    r_lib = run_game(FlintAgent(lib, 0), "push", seed=7)
    r_blank = run_game(FlintAgent(None, 0), "push", seed=7)
    assert r_lib.tries <= r_blank.tries
    assert lib.frozen and lib.rules_for({4: "me", 6: "pushable"})  # rules come back in new colors


def test_library_round_trips_json(tmp_path):
    lib = train_library(0, ("walk",))
    path = tmp_path / "lib.json"
    lib.save(path)
    again = Library.load(path)
    assert json.loads(path.read_text()) and again.to_dict() == lib.to_dict()


def test_frozen_library_is_not_changed_by_test_games():
    lib = train_library(0, ("walk",))
    before = lib.to_dict()
    run_game(FlintAgent(lib, 0), "miner", seed=0)
    assert lib.to_dict() == before


def test_honesty_games_finish_within_limits():
    for g in ("switchdoor", "portals"):
        agent = FlintAgent(None, 0)
        r = run_game(agent, g, seed=0, time_limit=60.0)
        # Flint is timed by its work, not the wall clock (a busy machine runs it longer).
        assert agent.work_seconds <= 61.0 and len(r.levels) == load_game(g).n_levels


def test_library_keeps_every_mark_of_a_rule():
    from flint.mind.library import _rename_rule, _rule_from_json, _rule_to_json
    from flint.model import Condition, Effect, Rule, Term
    rule = Rule("move", ">", ((Term("c2"),), (Term("solid", True),)), ((), ("c2",)),
                repeat=True, also=True, when=(Condition("some", "c4", None),),
                then=(Effect("one", "c5", "c6"),))
    assert _rule_from_json(_rule_to_json(rule)) == rule
    named = _rename_rule(rule, {"c2": "me", "c4": "key", "c5": "door", "c6": "open"})
    assert named.repeat and named.also
    assert named.when == (Condition("some", "key", None),)
    assert named.then == (Effect("one", "door", "open"),)
    # A rule naming a colour without a role is left out, marks included.
    assert _rename_rule(rule, {"c2": "me"}) is None
