"""Run one agent through one game, the way the benchmark scores it.

Every frame the agent sees has its colors shuffled (0 stays the background),
so nothing can be learned from a color itself. Each level gets a try budget;
each try gets an action cap of `cap_factor` times the solver's fewest
actions. A level not won within its budget is failed and play moves on, so
every level is still played and scored. With `stop_when_decided`, play
stops as soon as the game can no longer count as learned (a level failed, or
the try budget for learning used up); the rest is left unplayed and the
result is marked `cut_short`. That saves an expensive agent's time and money
once its outcome is settled.
"""

from __future__ import annotations

import time
import zlib
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np

from flint.bench.agent import Agent
from flint.games import load_game
from flint.model import ACTIONS
from flint.solver import solve

LEARNED_TRIES = 10


def color_permutation(seed: int, game: str) -> np.ndarray:
    rng = np.random.default_rng([seed, zlib.crc32(game.encode())])
    perm = np.zeros(16, dtype=np.int8)
    perm[1:] = rng.permutation(np.arange(1, 16))
    return perm


@lru_cache(maxsize=None)
def fewest_actions(game: str, level: int) -> int:
    result = solve(load_game(game), level)
    if result.min_actions is None:
        raise ValueError(f"{game} level {level + 1} is not provably winnable ({result.status})")
    return result.min_actions


@dataclass
class LevelResult:
    won: bool
    tries: int
    actions: int
    h: int
    score: float


@dataclass
class GameResult:
    game: str
    agent: str
    seed: int
    levels: list[LevelResult]
    seconds: float
    incomplete: bool
    setting: str = "-"
    extra: dict = field(default_factory=dict)
    cut_short: bool = False

    @property
    def tries(self) -> int:
        return sum(lv.tries for lv in self.levels)

    @property
    def learned(self) -> bool:
        return (not self.incomplete and all(lv.won for lv in self.levels)
                and self.tries <= LEARNED_TRIES)

    @property
    def score(self) -> float:
        return sum(lv.score for lv in self.levels) / len(self.levels) if self.levels else 0.0


def level_score(h: int, actions: int) -> float:
    return min(1.0, h / actions) ** 2 if actions else 0.0


SAFETY = 4  # an agent timed by its work still stops after this many times the limit, by the wall clock


def _elapsed(agent: Agent, started: float, time_limit: float) -> float:
    """Time the agent has used: its own count of its work when it keeps one
    (so a busy machine doesn't cut it short), otherwise the wall clock. A
    working agent is still stopped once the wall clock passes SAFETY times
    the limit, so one that hangs can't run forever."""
    wall = time.monotonic() - started
    work = getattr(agent, "work_seconds", None)
    if work is None:
        return wall
    return time_limit if wall >= SAFETY * time_limit else work


def run_game(agent: Agent, game: str, seed: int, try_budget: int = 10, cap_factor: int = 5,
             time_limit: float = 120.0, stop_when_decided: bool = False) -> GameResult:
    model = load_game(game)
    perm = color_permutation(seed, game)
    shown = lambda state: perm[model.render(state)]  # noqa: E731
    # The fewest actions per level set the try cap and the score. Solving for
    # them is the benchmark's work, not the agent's, so it happens before the clock.
    fewest = [fewest_actions(game, level) for level in range(model.n_levels)]
    started = time.monotonic()
    levels: list[LevelResult] = []
    incomplete = False
    decided = False

    agent.start_game(model.n_levels)
    used = 0
    for level in range(model.n_levels):
        h = fewest[level]
        cap = cap_factor * h
        tries = actions = 0
        won = False
        state = model.initial_state(level)
        frame = shown(state)
        try_actions = 0
        lost = False
        while not incomplete:
            if _elapsed(agent, started, time_limit) >= time_limit or getattr(agent, "stopped", False):
                incomplete = True
                break
            action = agent.act(frame)
            if getattr(agent, "stopped", False):  # stopped during this turn: not a real move
                incomplete = True
                break
            if action not in ACTIONS:
                raise ValueError(f"agent {agent.name} chose unknown action '{action}'")
            actions += 1
            try_actions += 1
            if action == "reset":
                tries += 1
                status = "playing" if tries < try_budget else "level_failed"
                state, try_actions, lost = model.initial_state(level), 0, False
            elif lost:
                status = "lost"
            else:
                state = model.next_state(state, action)
                result = model.status(state)
                status = {"won": "level_won", "lost": "lost"}.get(result, "playing")
                lost = result == "lost"
            if status == "level_won":
                tries += 1
                won = True
                last = level == model.n_levels - 1
                won_frame = shown(state)
                if last:
                    agent.observe(won_frame, "game_won", won_frame)
                else:
                    agent.observe(shown(model.initial_state(level + 1)), "level_won", won_frame)
                break
            if status in ("playing", "lost") and try_actions >= cap:
                tries += 1
                status = "try_over" if tries < try_budget else "level_failed"
                state, try_actions, lost = model.initial_state(level), 0, False
            try_ended = action == "reset" or status == "try_over"
            if stop_when_decided and try_ended and status != "level_failed" \
                    and used + tries >= LEARNED_TRIES:  # a win now would need an 11th try
                decided = True
                break
            if status == "level_failed":
                nxt = level + 1 if level + 1 < model.n_levels else level
                agent.observe(shown(model.initial_state(nxt)), "level_failed", None)
                break
            frame = shown(state)
            agent.observe(frame, status, None)
        levels.append(LevelResult(won, tries, actions, h, level_score(h, actions) if won else 0.0))
        used += tries
        if stop_when_decided and not won and not incomplete:
            decided = True
        if incomplete or decided:
            for rest in range(level + 1, model.n_levels):
                levels.append(LevelResult(False, 0, 0, fewest_actions(game, rest), 0.0))
            break
    agent.end_game()
    return GameResult(game, agent.name, seed, levels, time.monotonic() - started, incomplete,
                      cut_short=decided)
