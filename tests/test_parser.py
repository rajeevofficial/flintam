from pathlib import Path

import pytest

from flint.model import Condition, Term
from flint.rules import ParseError, format_game, parse_game

FIXTURE = Path(__file__).parent / "fixtures" / "push.flint"


def test_parses_push_fixture():
    spec = parse_game(FIXTURE.read_text())
    assert spec.name == "Push" and spec.layers == ("background", "solid")
    assert [o.name for o in spec.objects] == ["floor", "target", "wall", "player", "crate"]
    r = spec.rules[0]
    assert (r.trigger, r.direction) == ("move", ">")
    assert r.lhs[2] == (Term("solid", True),) and r.rhs[0] == ()
    assert spec.win == (Condition("all_on", "target", "crate"),)
    assert len(spec.levels) == 2 and spec.levels[1][2] == "#P.C.T#"


def test_round_trip():
    spec = parse_game(FIXTURE.read_text())
    assert parse_game(format_game(spec)) == spec


@pytest.mark.parametrize(
    "old, new, needle",
    [
        ("  on move >: [ player | no solid ] -> [ | player ]",
         "  on move >: [ player | no rock ] -> [ | player ]", "rock"),
        ("#P.C.T#", "#P.C.Z#", "Z"),
        ("#P.C.T#\n#######\n\n", "#P.C.T##\n#######\n\n", "width"),
        ("  on move >: [ player | no solid ] -> [ | player ]",
         "  every >: [ player ] -> [ player ]", ">"),
        ("  wall    solid 5", "  wall    solid 16", "color"),
        ("  wall    solid 5", "  wall    roof 5", "roof"),
        ("  # = floor wall", "  # = floor wall player", "layer"),
        ("[ | player | crate ]", "[ | player ]", "length"),
        ("[ | player | crate ]", "[ | player | solid ]", "solid"),
        ("[ | player | crate ]", "[ | player | crate wall ]", "layer"),
        ("  on move >: [ player | no solid ] -> [ | player ]",
         "  on move: [ player | no solid ] -> [ | player ]", "direction"),
        ("  on move >: [ player | no solid ] -> [ | player ]",
         "  on act >: [ player ] -> [ player ]", ">"),
        ("  all target on crate\n", "", "win"),
        ("  T = target\n", "  T = target\n  T = floor\n", "T"),
        ("  crate   solid 9\n", "  crate   solid 9\n  crate   solid 9\n", "crate"),
        ("legend\n", "legned\n", "legned"),
    ],
)
def test_errors_have_line_numbers(old, new, needle):
    text = FIXTURE.read_text()
    assert old in text
    with pytest.raises(ParseError) as e:
        parse_game(text.replace(old, new, 1))
    assert e.value.line > 0 and needle in str(e.value)


def test_no_levels_is_an_error():
    text = FIXTURE.read_text()
    text = text[: text.index("\nlevels\n") + 1] + "levels\n"
    with pytest.raises(ParseError, match="level"):
        parse_game(text)


def test_level_too_big_is_an_error():
    text = FIXTURE.read_text()
    text = text[: text.index("\nlevels\n") + 1] + "levels\n" + ("." * 65 + "\n") * 2
    with pytest.raises(ParseError, match="64"):
        parse_game(text)
