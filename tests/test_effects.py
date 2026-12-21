import pytest

from flint.engine import RuleGame
from flint.rules import ParseError, format_game, parse_game

HEAD = """game E
layers background solid
objects
  floor background 0
  wall solid 5
  player solid 2
  key solid 6
  door solid 9
  mark solid 11
legend
  . = floor
  # = floor wall
  P = floor player
  K = floor key
  D = floor door
rules
"""
KEYS = ("  on move >: [ player | door ] -> [ | player ] when some mark then one mark -> wall\n"
        "  on move >: [ player | key ] -> [ | player ] then one wall -> mark\n"
        "  on move >: [ player | no solid ] -> [ | player ]\n")


def _game(rules: str, level: str) -> RuleGame:
    return RuleGame(parse_game(HEAD + rules + "win\n  no player\nlevels\n" + level))


def test_held_key_shown_far_away():
    game = _game(KEYS, "#######\n#PKD..#\n#######\n")
    s = game.next_state(game.initial_state(0), "right")  # pick up the key
    frame = game.render(s)
    assert frame[0, 0] == 11 and frame[1, 2] == 2
    s = game.next_state(s, "right")  # walk through the door, using the mark up
    frame = game.render(s)
    assert frame[1, 3] == 2 and frame[0, 0] == 5


def test_rule_without_its_when_does_not_fire():
    game = _game(KEYS, "#######\n#PD...#\n#######\n")
    frame = game.render(game.next_state(game.initial_state(0), "right"))
    assert frame[1, 1] == 2 and frame[1, 2] == 9


def test_effect_with_nothing_to_change_does_nothing():
    rules = "  on move >: [ player | no solid ] -> [ | player ] then one mark -> wall\n"
    game = _game(rules, "#####\n#P..#\n#####\n")
    frame = game.render(game.next_state(game.initial_state(0), "right"))
    assert frame[1, 2] == 2 and (frame == 11).sum() == 0


def test_switch_opens_every_door():
    rules = ("  on act any: [ player | key ] -> [ player | key ] then all door ->\n"
             "  on move >: [ player | no solid ] -> [ | player ]\n")
    game = _game(rules, "#######\n#PK.D.#\n#D....#\n#######\n")
    s = game.next_state(game.initial_state(0), "act")
    assert (game.render(s) == 9).sum() == 0


def test_effects_round_trip():
    spec = parse_game(HEAD + KEYS + "  on act any: [ player ] -> [ player ] then all door -> floor "
                      "then one key ->\nwin\n  no player\nlevels\n###\n#P#\n###\n")
    assert spec.rules[0].when and spec.rules[0].then
    assert parse_game(format_game(spec)) == spec


def test_unknown_name_in_an_effect_is_an_error():
    with pytest.raises(ParseError, match="nothing"):
        parse_game(HEAD + "  on act any: [ player ] -> [ player ] then one nothing ->\n"
                   "win\n  no player\nlevels\n###\n#P#\n###\n")
