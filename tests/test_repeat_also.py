from pathlib import Path

import pytest

from flint.engine import RuleGame
from flint.games import load_game
from flint.rules import format_game, parse_game
from flint.solver import solve

HEAD = """game T
layers background solid
objects
  floor background 0
  wall solid 5
  player solid 2
  twin solid 4
  a solid 7
  b solid 8
legend
  . = floor
  # = floor wall
  P = floor player
  T = floor twin
  A = floor a
rules
"""


def _game(rules: str, level: str) -> RuleGame:
    return RuleGame(parse_game(HEAD + rules + "\nwin\n  no player\nlevels\n" + level))


def test_repeat_slides_until_blocked():
    game = _game("  on move > repeat: [ player | no solid ] -> [ | player ]\n",
                 "#######\n#P....#\n#######\n")
    frame = game.render(game.next_state(game.initial_state(0), "right"))
    assert frame[1, 5] == 2 and (frame[1, 1:5] == 0).all()


def test_repeat_that_never_settles_still_ends_the_turn():
    game = _game("  every any repeat: [ a ] -> [ b ]\n  every any repeat: [ b ] -> [ a ]\n"
                 "  on move >: [ player | no solid ] -> [ | player ]\n",
                 "#####\n#PA.#\n#####\n")
    game.next_state(game.initial_state(0), "left")  # returns


def test_also_moves_a_second_piece_the_other_way():
    rules = ("  on move >: [ player | no solid ] -> [ | player ]\n"
             "  on left right also: [ twin | no solid ] -> [ | twin ]\n")
    game = _game(rules, "#######\n#P.T..#\n#######\n")
    s = game.next_state(game.initial_state(0), "left")  # player blocked by the wall
    frame = game.render(s)
    assert frame[1, 1] == 2 and frame[1, 4] == 4


def test_also_rules_do_not_steal_the_first_match():
    rules = ("  on left right also: [ twin | no solid ] -> [ | twin ]\n"
             "  on move >: [ player | no solid ] -> [ | player ]\n")
    game = _game(rules, "#######\n#.P.T.#\n#######\n")
    frame = game.render(game.next_state(game.initial_state(0), "left"))
    assert frame[1, 1] == 2 and frame[1, 5] == 4


FEWEST = {"balloons": [7, 18, 26], "bridge": [6, 20, 24], "keys": [10, 12, 21],
          "miner": [5, 21, 22], "paint": [8, 14, 22], "push": [3, 15, 33], "rocks": [3, 4, 8],
          "walk": [4, 13, 30]}


@pytest.mark.parametrize("name", sorted(FEWEST))
def test_shipped_games_keep_their_fewest_moves(name):
    assert {f.stem for f in Path("src/flint/games").glob("*.flint")} == set(FEWEST)
    game = load_game(name)
    assert [solve(game, lv).min_actions for lv in range(game.n_levels)] == FEWEST[name]


def test_marks_round_trip():
    rules = ("  on move > repeat: [ player | no solid ] -> [ | player ]\n"
             "  on left right also: [ twin | no solid ] -> [ | twin ]\n"
             "  every down repeat: [ a | no solid ] -> [ | a ]\n")
    spec = parse_game(HEAD + rules + "\nwin\n  no player\nlevels\n#####\n#P.T#\n#####\n")
    assert spec.rules[0].repeat and spec.rules[1].also
    assert parse_game(format_game(spec)) == spec
