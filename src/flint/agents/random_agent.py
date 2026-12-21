"""A baseline that presses random keys. Useful as the floor every agent must beat."""

from __future__ import annotations

import random

from flint.env import Env, GameOver
from flint.model import MOVES


def run_random(env: Env, max_actions: int = 1000, seed: int = 0) -> dict:
    rng = random.Random(seed)
    env.reset()
    levels_won = 0
    status = "playing"
    while env.action_count < max_actions:
        action = "reset" if status == "lost" else rng.choice(MOVES)
        try:
            _, status = env.step(action)
        except GameOver:
            break
        if status in ("level_won", "game_won"):
            levels_won += 1
        if status in ("game_won", "out_of_actions"):
            break
    return {"actions": env.action_count, "levels_won": levels_won, "status": status}


class RandomAgent:
    """The benchmark version: random moves, and reset after a loss."""

    name = "random"

    def __init__(self, seed: int = 0):
        self.rng = random.Random(seed)
        self.lost = False

    def start_game(self, n_levels: int) -> None:
        self.lost = False

    def act(self, frame) -> str:
        return "reset" if self.lost else self.rng.choice(MOVES)

    def observe(self, frame, status: str, won_frame) -> None:
        self.lost = status == "lost"

    def end_game(self) -> None:
        pass
