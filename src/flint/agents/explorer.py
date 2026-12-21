"""The explorer: the simple comparison agent.

It has no model of the rules. It remembers every frame it has seen and what
each action did from there, prefers actions it hasn't tried, walks back to
the nearest frame that still has untried actions, resets when lost or when
nothing nearby is left to try, and replays a way it already knows to win.
It learns by trial and memory, not by understanding.
"""

from __future__ import annotations

import random
from collections import deque

import numpy as np

from flint.model import MOVES


def _key(frame: np.ndarray) -> bytes:
    return bytes(frame.shape) + frame.tobytes()


class ExplorerAgent:
    name = "explorer"

    def __init__(self, seed: int = 0):
        self.rng = random.Random(seed)
        self.edges: dict[bytes, dict[str, bytes]] = {}
        self.wins: dict[bytes, str] = {}  # node -> action that won from it
        self.dead: set[bytes] = set()
        self.here: bytes | None = None
        self.last: str | None = None
        self.lost = False

    def start_game(self, n_levels: int) -> None:
        self.here, self.last, self.lost = None, None, False

    def act(self, frame: np.ndarray) -> str:
        self.here = _key(frame)
        if self.lost:
            self.last = "reset"
            return "reset"
        self.edges.setdefault(self.here, {})
        action = self._choose()
        self.last = action
        return action

    def _choose(self) -> str:
        if self.here in self.wins:
            return self.wins[self.here]
        if self.wins:
            step = self._toward(lambda n: n in self.wins)
            if step:
                return step
        untried = [a for a in MOVES if a not in self.edges[self.here]]
        if untried:
            return self.rng.choice(untried)
        step = self._toward(lambda n: n in self.wins or len(self.edges.get(n, ())) < len(MOVES))
        return step or "reset"

    def _toward(self, goal) -> str | None:
        """First action on a shortest known path from here to a node meeting `goal`."""
        seen = {self.here}
        queue = deque([(self.here, None)])
        while queue:
            node, first = queue.popleft()
            if first is not None and goal(node):
                return first
            for action, nxt in self.edges.get(node, {}).items():
                if nxt not in seen and nxt not in self.dead and nxt != node:
                    seen.add(nxt)
                    queue.append((nxt, first or action))
        return None

    def observe(self, frame: np.ndarray, status: str, won_frame: np.ndarray | None) -> None:
        if self.last is None or self.here is None:
            return
        if status in ("level_won", "game_won"):
            self.wins[self.here] = self.last
        elif self.last != "reset" and not self.lost and status in ("playing", "lost"):
            self.edges[self.here][self.last] = _key(frame)
            if status == "lost":
                self.dead.add(_key(frame))
        self.lost = status == "lost"
        self.last = None

    def end_game(self) -> None:
        pass
