"""The whole benchmark: every agent, setting and seed on the test games.

Flint plays in two settings: "library" (it first learns the training games
and keeps what it learned, then plays the test games) and "blank" (it plays
the test games with nothing learned before). The comparison agents have no
library; their setting is "-". Every agent plays the same shuffled games.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from flint.bench.runner import GameResult, run_game
from flint.bench.sets import HONESTY, TEST, TRAIN

AGENTS = ("flint", "explorer", "random", "llm")
SETTINGS = ("library", "blank")
LLM_JOBS = 5  # language-model games played at the same time


def _sdk_installed(model: str = "claude-sonnet-5-5") -> bool:
    from flint.agents.connections import sdk_installed
    return sdk_installed(model)


def make_agent(name: str, seed: int, library=None, llm: dict | None = None):
    if name == "flint":
        from flint.mind.agent import FlintAgent
        return FlintAgent(library, seed)
    if name == "explorer":
        from flint.agents.explorer import ExplorerAgent
        return ExplorerAgent(seed)
    if name == "random":
        from flint.agents.random_agent import RandomAgent
        return RandomAgent(seed)
    if name == "llm":
        from flint.agents.llm import LLMAgent
        llm = llm or {}
        return LLMAgent(model=llm.get("model", "claude-sonnet-5-5"), seed=seed,
                        spending=llm.get("spending"), thinking=llm.get("thinking", "on"))
    if ":" in name:
        return _outside_agent(name)(seed)
    raise ValueError(f"unknown agent '{name}' (choose from {', '.join(AGENTS)})")


def _outside_agent(name: str):
    """An agent from outside Flint, named `module:Class`: the class takes a seed
    and has the methods of flint.bench.agent.Agent."""
    import importlib
    module, _, cls = name.partition(":")
    try:
        found = getattr(importlib.import_module(module), cls)
    except (ImportError, AttributeError) as e:
        raise ValueError(f"can't load the agent {name!r}: {e}") from None
    missing = [m for m in ("start_game", "act", "observe", "end_game")
               if not callable(getattr(found, m, None))]
    if missing:
        raise ValueError(f"the agent {name!r} lacks {', '.join(missing)} "
                         f"(see flint.bench.agent.Agent)")
    return found


def run_suite(agents: tuple[str, ...], seeds: tuple[int, ...] = (0, 1, 2, 3, 4),
              settings: tuple[str, ...] = SETTINGS, games: tuple[str, ...] = TEST + HONESTY,
              progress: Callable[[GameResult], None] | None = None,
              llm_model: str = "claude-sonnet-5-5", llm_budget: float = 25.0,
              skip: set[tuple[str, str, str, int]] = frozenset(),
              llm_jobs: int = LLM_JOBS, llm_thinking: str = "on",
              llm_spent: float = 0.0) -> list[GameResult]:
    """Play every game, leaving out the runs in `skip` (game, agent, setting, seed).

    The language-model agent has one spending cap for the whole run (all seeds
    and games) and no wall-clock limit, since its time goes to waiting on the
    model rather than thinking on this machine. Its games are played
    `llm_jobs` at a time, and each stops as soon as it can no longer count as
    learned. `llm_spent` is what earlier runs of the same comparison already
    spent (a resumed run), so the cap covers them too."""
    for name in agents:
        if ":" in name:
            _outside_agent(name)
        elif name not in AGENTS:
            raise ValueError(f"unknown agent '{name}' (choose from {', '.join(AGENTS)})")
    for s in settings:
        if s not in SETTINGS:
            raise ValueError(f"unknown setting '{s}' (choose from {', '.join(SETTINGS)})")
    if "llm" in agents:
        from flint.agents.connections import (
            PRICES, THINKING, has_credentials, missing_credentials_message, provider, sdk_hint,
        )
        provider(llm_model)  # an unknown model is an error before any game is played
        if llm_model not in PRICES:
            raise ValueError(f"no known price for model '{llm_model}', so spending can't be "
                             f"capped (known: {', '.join(PRICES)})")
        if llm_thinking not in THINKING:
            raise ValueError(f"unknown thinking setting '{llm_thinking}' "
                             f"(choose from {', '.join(THINKING)})")
        why = None
        if not has_credentials(llm_model):
            why = missing_credentials_message(llm_model)
        elif not _sdk_installed(llm_model):
            why = sdk_hint(llm_model)
        if why:
            print(f"skipping the language-model agent: {why}")
            agents = tuple(a for a in agents if a != "llm")
    llm = None
    if "llm" in agents:
        from flint.agents.llm import Spending
        spending = Spending(llm_budget)
        spending.charge(llm_spent)
        llm = {"model": llm_model, "spending": spending, "thinking": llm_thinking}
    lock = threading.Lock()
    slots: list[GameResult | None] = []

    def finish(i: int, result: GameResult) -> None:
        with lock:
            slots[i] = result
            if progress is not None:
                progress(result)

    llm_runs: list[tuple[int, str, int]] = []
    for seed in seeds:
        for name in agents:
            runs = settings if name == "flint" else ("-",)
            for setting in runs:
                todo = [g for g in games if (g, name, setting, seed) not in skip]
                if not todo:
                    continue
                library = None
                if setting == "library":
                    from flint.mind.library import train_library
                    library = train_library(seed, TRAIN)
                for game in todo:
                    slots.append(None)
                    if name == "llm":
                        llm_runs.append((len(slots) - 1, game, seed))
                        continue
                    agent = make_agent(name, seed, library)
                    result = run_game(agent, game, seed)
                    result.setting = setting
                    if name == "flint":
                        result.extra["learn_seconds"] = round(agent.learn_seconds, 2)
                        result.extra["surprises"] = agent.surprises
                    finish(len(slots) - 1, result)

    def play_llm(job: tuple[int, str, int]) -> None:
        i, game, seed = job
        agent = make_agent("llm", seed, llm=llm)
        result = run_game(agent, game, seed, time_limit=float("inf"), stop_when_decided=True)
        result.extra.update(model=agent.model, model_version=agent.model_version,
                            cost_usd=round(agent.cost_usd, 4),
                            run_spent_usd=round(agent.spent_usd, 4),
                            calls=agent.calls, error=agent.error, notes=agent.notes,
                            level_log=list(agent.level_log), refusals=agent.refusals,
                            unreadable=agent.unreadable, fallback_acts=agent.fallback_acts)
        finish(i, result)

    if llm_runs:
        with ThreadPoolExecutor(max_workers=max(1, llm_jobs)) as pool:
            for future in [pool.submit(play_llm, job) for job in llm_runs]:
                future.result()
    return [r for r in slots if r is not None]
