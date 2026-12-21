"""Games written as plain Python code instead of in the rule language.

These are the honesty test: their rules use things the rule language cannot
say, such as an effect far from its cause. Everything that matters must still
be visible in the frame.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

import numpy as np

CODE_GAMES: dict[str, type["CodeGame"]] = {}


class CodeGame(ABC):
    """Base class for hidden-code games. Same interface as RuleGame."""

    name: str = ""
    n_levels: int = 0

    @abstractmethod
    def initial_state(self, level: int) -> object: ...

    @abstractmethod
    def next_state(self, state: object, action: str) -> object: ...

    @abstractmethod
    def status(self, state: object) -> str: ...

    @abstractmethod
    def render(self, state: object) -> np.ndarray: ...

    @abstractmethod
    def key(self, state: object) -> bytes: ...


def register_code_game(name: str):
    """Class decorator: make a CodeGame available by name."""

    def decorate(cls: type[CodeGame]) -> type[CodeGame]:
        CODE_GAMES[name] = cls
        return cls

    return decorate
