"""FlintAM: an artificial mind that learns the rules of its world."""

from flint.env import Env, GameOver
from flint.games import list_games, load_game


def make(name: str, level: int = 0, max_actions: int | None = None) -> Env:
    """Start a game by name."""
    return Env(load_game(name), level=level, max_actions=max_actions)


__all__ = ["Env", "GameOver", "list_games", "load_game", "make"]
