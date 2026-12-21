import pytest

from flint.engine import RuleGame
from flint.rules import ParseError, format_game, parse_game

GAME = """game Shades
layers background solid
objects
  floor background 0
  wall solid 5
  red solid 2
  blue solid 4
kinds
  shade = red blue
legend
  . = floor
  # = floor wall
  R = floor red
  B = floor blue
rules
  on move >: [ shade | no solid ] -> [ | shade ]
win
  no shade
levels
#####
#R..#
#B..#
#####
"""


def _colors(game, state):
    return game.render(state)


def test_a_kind_matches_any_member():
    game = RuleGame(parse_game(GAME))
    s = game.next_state(game.initial_state(0), "right")
    frame = game.render(s)
    assert frame[1, 2] == 2 and frame[1, 1] == 0  # red moved right, still red
    assert frame[2, 2] == 4 and frame[2, 1] == 0  # blue moved right, still blue


def test_win_condition_over_a_kind():
    spec = parse_game(GAME)
    game = RuleGame(spec)
    s = game.initial_state(0)
    assert game.status(s) == "playing"
    s[s == spec.objects.index(spec.object("red"))] = -1
    assert game.status(s) == "playing"
    s[s == spec.objects.index(spec.object("blue"))] = -1
    assert game.status(s) == "won"


def test_kind_on_the_right_must_be_bound_on_the_left():
    bad = GAME.replace("on move >: [ shade | no solid ] -> [ | shade ]",
                       "on move >: [ red | no solid ] -> [ | shade ]")
    with pytest.raises(ParseError, match="shade"):
        parse_game(bad)


def test_kind_members_share_a_layer():
    bad = GAME.replace("shade = red blue", "shade = red floor")
    with pytest.raises(ParseError, match="layer"):
        parse_game(bad)


def test_kinds_round_trip():
    spec = parse_game(GAME)
    assert spec.kinds == {"shade": ("red", "blue")}
    assert parse_game(format_game(spec)) == spec


def test_games_without_kinds_print_no_kinds_section():
    spec = parse_game(GAME.replace("kinds\n  shade = red blue\n", "").replace("shade", "red"))
    assert "kinds" not in format_game(spec)


PAIR = """game Pair
layers background solid
objects
  floor background 0
  wall solid 5
  player solid 3
  red solid 7
  blue solid 8
kinds
  shade = red blue
legend
  . = floor
  # = floor wall
  P = floor player
  R = floor red
  B = floor blue
rules
  on move >: [ player | shade | shade ] -> [ player | shade | shade ]
  on move >: [ player | no solid ] -> [ | player ]
win
  no player
levels
#######
#PRB..#
#######
"""


def test_a_kind_named_twice_on_the_left_must_match_the_same_member_each_time():
    game = RuleGame(parse_game(PAIR))
    start = game.initial_state(0)
    # Red then blue is not "shade, shade": the rule doesn't match, nothing is repainted.
    after = game.render(game.next_state(start, "right"))[1]
    assert list(after[:4]) == [5, 3, 7, 8]
    # Red then red matches.
    same = parse_game(PAIR.replace("#PRB..#", "#PRR..#"))
    game = RuleGame(same)
    assert list(game.render(game.next_state(game.initial_state(0), "right"))[1][:4]) == [5, 3, 7, 7]


def _line_of(text, needle):
    return next(i for i, line in enumerate(text.splitlines(), 1) if needle in line)


def test_kind_errors_name_the_line():
    bad = GAME.replace("on move >: [ shade | no solid ] -> [ | shade ]",
                       "on move >: [ red | no solid ] -> [ | shade ]")
    with pytest.raises(ParseError) as err:
        parse_game(bad)
    assert err.value.line == _line_of(bad, "[ red | no solid ] -> [ | shade ]")
    bad = GAME.replace("shade = red blue", "shade = red floor")
    with pytest.raises(ParseError) as err:
        parse_game(bad)
    assert err.value.line == _line_of(bad, "shade = red floor")


@pytest.mark.parametrize("word", ["when", "then", "one", "repeat", "also", "and"])
def test_rule_words_cant_name_an_object_or_a_kind(word):
    bad = GAME.replace("  blue solid 4", f"  blue solid 4\n  {word} solid 6")
    with pytest.raises(ParseError, match="reserved"):
        parse_game(bad)
    bad = GAME.replace("shade = red blue", f"{word} = red blue")
    with pytest.raises(ParseError, match="reserved"):
        parse_game(bad)
