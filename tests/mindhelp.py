"""Test helpers: play a real game and see it through Flint's perception."""

import random

from flint.games import load_game
from flint.mind.perception import Picture
from flint.model import MOVES


def experience(game, level=0, steps=200, seed=0, actions=MOVES, picture=None):
    model = load_game(game)
    rng = random.Random(seed)
    pic = picture or Picture()
    s = model.initial_state(level)
    pic.update(model.render(s))
    for _ in range(steps):
        a = rng.choice(actions)
        s = model.next_state(s, a)
        pic.update(model.render(s), a)
        if model.status(s) != "playing":
            s = model.initial_state(level)
            pic.update(model.render(s))
    return pic
