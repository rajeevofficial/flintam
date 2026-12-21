"""Each game must need the mechanic it exists to teach."""

import pytest

from flint.engine import RuleGame
from flint.games import list_games, load_game
from flint.model import MOVES
from flint.rules import format_game, parse_game
from flint.solver import solve


GAMES = ["walk", "push", "keys", "paint", "rocks", "bridge", "balloons", "miner", "switchdoor", "portals",
         "glide", "twins", "patrol", "chameleon", "flip", "herd",
         "vault", "quarry", "inklock", "rockslide",
         "skate", "ladder", "sentry", "mirror", "phase", "tow",
         "storeroom", "dustfall", "cavern", "tiler"]


def test_quality_checks_cover_every_shipped_game():
    assert set(GAMES) == {g for g in list_games() if not g.startswith("dummy")}


@pytest.mark.parametrize("name", GAMES)
def test_no_level_won_by_repeating_one_action(name):
    model = load_game(name)
    for level in range(model.n_levels):
        h, w = model.render(model.initial_state(level)).shape
        for action in MOVES:
            s = model.initial_state(level)
            for _ in range(2 * h * w):
                s = model.next_state(s, action)
                assert model.status(s) != "won", (level, action)
                if model.status(s) == "lost":
                    break


def _rule_index(spec, text):
    rule = parse_game(format_game(spec).replace("rules\n", f"rules\n  {text}\n", 1)).rules[0]
    return spec.rules.index(rule)


@pytest.mark.parametrize("level", [1, 2])
def test_rocks_solutions_need_a_rock_to_fall(level):
    model = load_game("rocks")
    fall = _rule_index(model.spec, "every down: [ rock | no solid ] -> [ | rock ]")
    s = model.initial_state(level)
    fired_fall = False
    for action in solve(model, level).path:
        s, fired = model.step_trace(s, action)
        fired_fall |= fall in fired
    assert fired_fall


def _without(model, name, replace_with):
    text = format_game(model.spec)
    for ch, names in model.spec.legend.items():
        if name in names:
            new = " ".join(replace_with)
            text = text.replace(f"  {ch} = {' '.join(names)}\n", f"  {ch} = {new}\n")
    return RuleGame(parse_game(text))


@pytest.mark.parametrize("level", [1, 2])
def test_keys_are_a_detour(level):
    model = load_game("keys")
    free = _without(model, "door", ["floor"])
    assert solve(free, level).min_actions < solve(model, level).min_actions


@pytest.mark.parametrize("level", [1, 2])
def test_portals_offer_a_wrong_choice(level):
    """At least one move onto a portal leads to a state that can't be won."""
    from flint.games.code.portals import PORTAL_COLORS
    model = load_game("portals")
    lvl, r, c = model.initial_state(level)
    rows = model._maps[level]
    dead_ends = 0
    for pr, row in enumerate(rows):
        for pc, ch in enumerate(row):
            if ch in PORTAL_COLORS:
                tr, tc = model._twins[level][(pr, pc)]
                from collections import deque
                start = (level, tr, tc)
                seen, q, won = {start}, deque([start]), False
                while q and not won:
                    st = q.popleft()
                    for a in MOVES:
                        nx = model.next_state(st, a)
                        if model.status(nx) == "won":
                            won = True
                            break
                        if nx not in seen:
                            seen.add(nx)
                            q.append(nx)
                dead_ends += not won
    assert dead_ends >= 1


def _drop_rule(model, text):
    spec = model.spec
    i = _rule_index(spec, text)
    lines = format_game(spec).split("\n")
    from flint.rules.printer import format_rule
    lines.remove("  " + format_rule(spec.rules[i]))
    return RuleGame(parse_game("\n".join(lines)))


@pytest.mark.parametrize("game, rule", [
    ("bridge", "on move >: [ player | crate | water ] -> [ | player | ]"),
    ("miner", "on act any: [ player | crack ] -> [ player | ]"),
])
@pytest.mark.parametrize("level", [0, 1, 2])
def test_test_games_need_their_new_rule(game, rule, level):
    model = load_game(game)
    assert solve(_drop_rule(model, rule), level).status == "unsolvable"


@pytest.mark.parametrize("level", [0, 1, 2])
def test_balloons_floating_changes_the_solution(level):
    model = load_game("balloons")
    still = _drop_rule(model, "every up: [ balloon | no solid ] -> [ | balloon ]")
    assert solve(still, level).min_actions != solve(model, level).min_actions
